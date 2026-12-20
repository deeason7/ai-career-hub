"""Job application tracker page."""

from datetime import date

import requests
import streamlit as st

from careerhub_frontend.api_client import api, detail, safe_json
from careerhub_frontend.ui import (
    empty_state,
    error_state,
    nav_to,
    page_header,
    show_error,
    show_success,
    status_icon,
)

_PAGE_SIZE = 20

# UI order for the add-form and filter; promotion follows _STATUS_ORDER below.
_STATUSES = ["wishlist", "applied", "phone_screen", "interview", "offer", "rejected", "accepted"]

_STATUS_ORDER = [
    "wishlist",
    "applied",
    "phone_screen",
    "interview",
    "offer",
    "accepted",
]


def _deadline_badge(deadline_str: str | None) -> str:
    if not deadline_str:
        return ""
    try:
        dl = date.fromisoformat(deadline_str)
    except ValueError:
        return ""
    days = (dl - date.today()).days
    if days < 0:
        return f"  🔴 **Overdue** ({abs(days)}d ago)"
    elif days == 0:
        return "  🔴 **Due Today!**"
    elif days == 1:
        return "  🟡 **Due Tomorrow**"
    elif days <= 7:
        return f"  🟠 **Due in {days}d**"
    else:
        return f"  🗓️ Due {dl.strftime('%b %d')}"


def _next_status(current: str) -> str | None:
    try:
        idx = _STATUS_ORDER.index(current)
        return _STATUS_ORDER[idx + 1] if idx + 1 < len(_STATUS_ORDER) else None
    except ValueError:
        return None


def _set_page(page: int) -> None:
    st.session_state["tracker_page"] = page


def _save_change(method: str, path: str, expected: int, message: str, **kwargs) -> bool:
    try:
        response = api(method, path, **kwargs)
    except requests.RequestException:
        show_error("We couldn't confirm the change. Check the tracker before retrying.")
        return False
    if response.status_code == expected:
        return True
    show_error(detail(response, message))
    return False


def _edit_details(app: dict) -> None:
    # A refreshed record starts with the saved values, even when Streamlit has
    # kept the form widgets across reruns.
    notes_before = app.get("notes") or ""
    with st.form(f"job_details_{app['id']}_{app.get('updated_at', '')}"):
        st.subheader("Application details")
        company = st.text_input("Company", value=app["company"], max_chars=255).strip()
        role = st.text_input("Role / Title", value=app["role"], max_chars=255).strip()
        notes = st.text_area("Notes", value=notes_before, height=80)
        if not st.form_submit_button("Save details"):
            return

        patch = {
            field: value
            for field, value in (("company", company), ("role", role))
            if value != app[field].strip()
        }
        if "" in patch.values():
            show_error("Enter a company and role before saving.")
            return
        if notes != notes_before:
            patch["notes"] = notes if notes.strip() else None
        if not patch:
            st.caption("No changes to save.")
        elif _save_change(
            "patch", f"/jobs/{app['id']}", 200, "Could not save details.", json=patch
        ):
            st.toast("Application details saved.")
            st.rerun()


def page_job_tracker() -> None:
    page_header("📊", "Tracker")

    with st.expander("➕ Add New Application"):
        with st.form("add_job_form"):
            col1, col2 = st.columns(2)
            company = col1.text_input("Company", max_chars=255)
            role = col2.text_input("Role / Title", max_chars=255)
            status = st.selectbox("Status", _STATUSES)
            job_url = st.text_input("Job URL (optional)", max_chars=500)
            deadline = st.date_input("Application Deadline (optional)", value=None)
            notes = st.text_area("Notes", height=80)
            if st.form_submit_button("Add Application", type="primary"):
                if _save_change(
                    "post",
                    "/jobs/",
                    201,
                    "Could not add the application.",
                    json={
                        "company": company,
                        "role": role,
                        "status": status,
                        "job_url": job_url or None,
                        "notes": notes or None,
                        "deadline": deadline.isoformat() if deadline else None,
                    },
                ):
                    _set_page(0)
                    st.session_state["tracker_filter"] = "All"
                    show_success("Application added!")
                    st.rerun()

    try:
        stats_resp = api("get", "/jobs/stats")
        stats = safe_json(stats_resp, {}) if stats_resp.status_code == 200 else {}
    except requests.RequestException:
        stats = {}
    if (
        isinstance(stats, dict)
        and isinstance(stats.get("by_status"), dict)
        and isinstance(stats.get("total"), int)
    ):
        st.subheader(f"📈 Pipeline — {stats['total']} Applications")
        cols = st.columns(7)
        # cols is fixed at 7; tolerate a server payload with fewer statuses.
        for col, (s, count) in zip(cols, stats["by_status"].items(), strict=False):
            col.metric(f"{status_icon(s)} {s.replace('_', ' ').title()}", count)
    else:
        st.caption("The pipeline summary is temporarily unavailable.")

    st.divider()
    filter_status = st.selectbox(
        "Filter by Status",
        ["All"] + _STATUSES,
        key="tracker_filter",
        on_change=_set_page,
        args=(0,),
    )
    page = st.session_state.get("tracker_page", 0)
    params = {"skip": page * _PAGE_SIZE, "limit": _PAGE_SIZE + 1}
    if filter_status != "All":
        params["status_filter"] = filter_status
    try:
        apps_resp = api("get", "/jobs/", params=params)
    except requests.RequestException as exc:
        error_state(exc.response if exc.response is not None else "network")
        st.button("Retry applications")
        return
    if apps_resp.status_code != 200:
        error_state(apps_resp)
        st.button("Retry applications")
        return
    apps = safe_json(apps_resp)
    if not isinstance(apps, list):
        show_error("The server returned an unreadable application list.")
        st.button("Retry applications")
        return

    if not apps:
        if page > 0:
            _set_page(page - 1)
            st.rerun()
        elif filter_status != "All":
            st.info("No applications match this status.")
        elif empty_state(
            "📊",
            "No applications tracked yet",
            "Add an application above. Generating a saved cover letter can also add one here.",
            cta="Open Cover Letter",
        ):
            nav_to("cover_letter")
        return

    for app in apps[:_PAGE_SIZE]:
        emoji = status_icon(app["status"])
        badge = _deadline_badge(app.get("deadline"))
        is_auto = app.get("source") == "auto"
        auto_tag = "  🤖 Auto" if is_auto else ""
        with st.expander(
            f"{emoji} **{app['company']}** — {app['role']}  |  `{app['status']}`{badge}{auto_tag}"
        ):
            col1, col2 = st.columns([3, 1])
            with col1:
                if is_auto:
                    st.caption("🤖 Auto-created when your cover letter was generated.")
                if app.get("applied_at"):
                    st.markdown(f"**Applied:** {str(app['applied_at'])[:10]}")
                if app.get("deadline"):
                    st.markdown(
                        f"**Deadline:** `{app['deadline']}`{_deadline_badge(app['deadline'])}"
                    )
                if app.get("job_url"):
                    st.markdown(f"**URL:** [{app['job_url']}]({app['job_url']})")
                if app.get("cover_letter_id"):
                    if st.button("✉️ View cover letter", key=f"view_cl_{app['id']}"):
                        st.session_state["active_cl_id"] = app["cover_letter_id"]
                        nav_to("cover_letter")
                _edit_details(app)
                next_st = _next_status(app["status"])
                if next_st and app["status"] != "rejected":
                    next_label = (
                        f"{status_icon(next_st)} Advance → {next_st.replace('_', ' ').title()}"
                    )
                    if st.button(next_label, key=f"promote_{app['id']}"):
                        if _save_change(
                            "patch",
                            f"/jobs/{app['id']}",
                            200,
                            "Could not update status.",
                            json={"status": next_st},
                        ):
                            st.rerun()
            with col2:
                deadline = app.get("deadline")
                new_status = st.selectbox(
                    "Update Status",
                    _STATUSES,
                    index=_STATUSES.index(app["status"]) if app["status"] in _STATUSES else None,
                    key=f"status_{app['id']}",
                )
                new_deadline = st.date_input(
                    "Deadline",
                    value=date.fromisoformat(deadline) if deadline else None,
                    key=f"dl_{app['id']}_{deadline}",
                )
                patch = {}
                if new_status and new_status != app["status"]:
                    patch["status"] = new_status
                if new_deadline and new_deadline.isoformat() != deadline:
                    patch["deadline"] = new_deadline.isoformat()
                if st.button("Save", key=f"save_{app['id']}", disabled=not patch):
                    if _save_change(
                        "patch", f"/jobs/{app['id']}", 200, "Could not save changes.", json=patch
                    ):
                        st.rerun()
                if deadline and st.button("Clear deadline", key=f"clear_deadline_{app['id']}"):
                    if _save_change(
                        "patch",
                        f"/jobs/{app['id']}",
                        200,
                        "Could not clear the deadline.",
                        json={"deadline": None},
                    ):
                        st.rerun()
                if st.button("🗑️ Delete", key=f"del_{app['id']}"):
                    if _save_change("delete", f"/jobs/{app['id']}", 204, "Could not delete."):
                        st.rerun()

    has_next = len(apps) > _PAGE_SIZE
    if page > 0 or has_next:
        previous, current, forward = st.columns(3)
        previous.button("Previous", disabled=page == 0, on_click=_set_page, args=(page - 1,))
        current.caption(f"Page {page + 1}")
        forward.button("Next", disabled=not has_next, on_click=_set_page, args=(page + 1,))
