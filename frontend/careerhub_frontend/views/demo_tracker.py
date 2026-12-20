"""Track fictional applications within the current guest session."""

from collections import Counter

import streamlit as st

from careerhub_frontend.ui import status_pill

_STAGES = ("wishlist", "applied", "interview", "offer")
_STAGE_KEY_PREFIX = "public_demo_tracker_stage_"
_NOTICE_KEY = "tracker_notice"


def reset_demo_tracker_widgets() -> None:
    for key in list(st.session_state):
        if key.startswith(_STAGE_KEY_PREFIX):
            del st.session_state[key]


def _job_header(job: dict) -> tuple[str, str]:
    title, _, company = job["label"].partition(" · ")
    return job.get("title") or title, job.get("company") or company


def render_demo_tracker(state: dict, *, selected_job: dict, jobs: list[dict]) -> None:
    st.header("Demo tracker")
    st.caption("These sample applications stay in this demo session.")

    entries = state.setdefault("tracker", {})
    selected_id = selected_job["id"]
    if st.button("Add to tracker", disabled=selected_id in entries, key="add_demo_application"):
        entries.setdefault(selected_id, "wishlist")
        title, company = _job_header(selected_job)
        state[_NOTICE_KEY] = (
            f"Added {title} at {company} to Wishlist."
            if company
            else (f"Added {title} to Wishlist.")
        )
        st.rerun()

    if notice := state.pop(_NOTICE_KEY, None):
        st.success(notice)

    if not entries:
        return

    counts = Counter(entries.values())
    total = len(entries)
    statuses = [f"{counts[stage]} {stage.title()}" for stage in _STAGES if counts[stage]]
    noun = "application" if total == 1 else "applications"
    st.markdown(f"**{total} {noun}** · {' · '.join(statuses)}")

    for job in jobs:
        job_id = job["id"]
        if job_id not in entries:
            continue
        status = entries[job_id]
        title, company = _job_header(job)
        with st.container(border=True, key=f"demo-tracker-card-{job_id}"):
            st.subheader(title)
            if company:
                st.caption(company)
            status_pill(status)
            stage = st.selectbox(
                "Application stage",
                _STAGES,
                index=_STAGES.index(status),
                format_func=str.title,
                key=f"{_STAGE_KEY_PREFIX}{job_id}",
            )
            if st.button("Save status", key=f"save-demo-stage-{job_id}", disabled=stage == status):
                entries[job_id] = stage
                state[_NOTICE_KEY] = f"Saved {title} as {stage.title()}."
                st.rerun()
