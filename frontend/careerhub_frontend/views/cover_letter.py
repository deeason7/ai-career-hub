"""Cover letter generation, refinement, and history page."""

import time
import uuid
from datetime import UTC, datetime
from hashlib import sha256

import requests
import streamlit as st

from careerhub_frontend.api_client import api, detail, safe_json
from careerhub_frontend.components import (
    job_description_input,
    lifecycle_badge,
    loading_spinner,
    render_qa_scores,
    resume_selectbox,
    seed_shared_jd,
    show_error,
    toast_success,
)
from careerhub_frontend.ui import empty_state, nav_to, page_header, poll_outcome, poll_task

# Generation is usually 20-60s (draft + AI honesty review, with up to two
# regenerations). Past this the task is almost certainly orphaned; the backend
# reaper will fail it eventually, but the UI should stop polling much sooner.
_GENERATE_TIMEOUT_S = 180
_HISTORY_PAGE_SIZE = 5

_OUTCOME_ERRORS = {
    "failed": "Generation failed on the server. Try again in a minute.",
    "lost": "This task is no longer tracked (it may have expired). Generate again.",
    "auth": "Your session expired while generating. Log in again, then retry.",
    "timeout": (
        "Still not finished after 3 minutes. It may yet complete in the background — "
        "check Past Cover Letters shortly, or generate again."
    ),
}


def _show_rag_context(resume_id: str) -> None:
    """Display readiness for the selected résumé and allow a targeted retry."""
    with st.expander("🔍 RAG Context (Vector Store)", expanded=False):
        endpoint = f"/rag/resumes/{resume_id}"
        try:
            response = api("get", f"{endpoint}/status", timeout=8)
        except requests.RequestException:
            response = None
        if response is not None and response.status_code == 404:
            st.info("This résumé is no longer available.")
            return

        payload = (
            safe_json(response) if response is not None and response.status_code == 200 else {}
        )
        index = payload if isinstance(payload, dict) else {}
        state = index.get("state")
        chunks = index.get("chunks")
        if state == "indexed" and isinstance(chunks, int) and chunks > 0:
            st.metric("Indexed résumé chunks", chunks)
            st.caption("Relevant chunks are available for retrieval when drafting a letter.")
        elif state == "expired":
            st.info("This résumé has expired. Select a current résumé to continue.")
        elif state == "no_text":
            st.info("This résumé has no extractable text to index.")
        elif state == "missing":
            st.info(
                "The index is empty for this résumé. A recent upload may still be indexing. "
                "Drafting can use the résumé text while vectors are unavailable."
            )
            st.button("Refresh index status", key=f"refresh_index_{resume_id}")
            if st.button("Rebuild résumé index", key=f"reindex_{resume_id}"):
                try:
                    with loading_spinner("Building résumé index…"):
                        rebuilt = api("post", f"{endpoint}/reindex", timeout=60)
                except requests.RequestException:
                    st.warning("Could not confirm the rebuild. Refresh the index status to check.")
                else:
                    result = safe_json(rebuilt) if rebuilt.status_code == 200 else None
                    if isinstance(result, dict) and result.get("state") == "indexed":
                        toast_success("Résumé index rebuilt.")
                        st.rerun()
                    st.warning(detail(rebuilt, "Could not rebuild the résumé index. Try again."))
        else:
            st.warning("The résumé index status is unavailable. Drafting can use the résumé text.")
            st.button("Refresh index status", key=f"refresh_index_{resume_id}")


def _generation_status() -> None:
    """One poll tick — runs inside a fragment so only this block re-renders."""
    task = st.session_state.get("cl_generate")
    if not task:
        return
    elapsed = time.time() - task["started"]
    http_status, payload = poll_task(f"/cover-letters/task/{task['task_id']}")
    outcome = poll_outcome(http_status, payload.get("status"), elapsed, _GENERATE_TIMEOUT_S)
    if outcome == "running":
        st.status(
            f"✍️ Drafting your letter, then running the AI honesty review… {int(elapsed)}s",
            state="running",
        )
        st.caption("This updates by itself — you can keep using the rest of the app.")
        return

    # Terminal state: stop polling and hand control back to a full-page run.
    st.session_state.pop("cl_generate", None)
    if outcome == "done":
        if st.session_state.get("active_cl_id") == task.get("previous_cl_id"):
            st.session_state["active_cl_id"] = task["cl_id"]
        toast_success("Cover letter saved.")
    else:
        st.session_state["cl_generate_error"] = _OUTCOME_ERRORS[outcome]
    st.rerun(scope="app")


def _saved_text(label: str, text: str, *, key: str, height: int) -> None:
    # A keyed text area retains its value across reruns. Replace it with the saved text.
    st.session_state[key] = text
    st.text_area(label, height=height, key=key, disabled=True)


def _can_export_draft(draft: dict, *, key: str) -> bool:
    honesty = draft.get("qa_score_honesty")
    tone = draft.get("qa_score_tone")
    flags = draft.get("qa_flags")
    if render_qa_scores(honesty, tone, flags):
        return True
    # Stale acknowledgement must not carry to an activated or newly reviewed draft.
    version = sha256(repr((draft["generated_text"], honesty, tone, flags)).encode()).hexdigest()
    return st.checkbox(
        "I checked this draft’s claims against my résumé.", key=f"reviewed_{key}_{version}"
    )


def _saved_letter_downloads(cl_id: str, text: str, *, key: str) -> None:
    txt, pdf = st.columns(2)
    txt.download_button(
        "⬇ Download TXT",
        text,
        file_name="cover_letter.txt",
        key=f"{key}_txt",
        on_click="ignore",
        use_container_width=True,
    )
    if not pdf.button(
        "📄 Download PDF", key=f"{key}_pdf", use_container_width=True, type="primary"
    ):
        return
    try:
        response = api(
            "get",
            f"/cover-letters/{cl_id}/pdf",
            params={"draft_digest": sha256(text.encode()).hexdigest()},
        )
    except requests.RequestException:
        show_error("Could not load the PDF. Please try again.")
        return
    if response.status_code == 409:
        show_error("The active draft changed. Review the latest version before exporting.")
        return
    if response.status_code != 200 or not response.content.startswith(b"%PDF-"):
        show_error("Could not load the PDF. Please try again.")
        return
    pdf.download_button(
        "⬇ Save PDF",
        response.content,
        file_name="cover_letter.pdf",
        mime="application/pdf",
        key=f"{key}_pdf_save",
        on_click="ignore",
    )


def _render_active_letter() -> bool:
    """The letter being worked on, rendered from state so it survives reruns."""
    cl_id = st.session_state.get("active_cl_id")
    if not cl_id:
        return False
    try:
        response = api("get", f"/cover-letters/{cl_id}")
    except requests.RequestException:
        response = None
    cl = safe_json(response) if response is not None and response.status_code == 200 else None
    if not isinstance(cl, dict):
        show_error("Could not load the active cover letter.")
        st.button("Retry active letter")
        return False
    text = cl.get("generated_text")
    if not text:
        st.info("This letter has no completed draft yet.")
        return False

    st.divider()
    st.subheader("📝 Your Cover Letter")
    _saved_text("Active cover letter (read-only)", text, key=f"cl_generated_{cl_id}", height=450)
    if _can_export_draft(cl, key=f"active_{cl_id}"):
        _saved_letter_downloads(cl_id, text, key=f"active_{cl_id}")

    st.divider()
    if st.button("📊 Track this application", use_container_width=True):
        nav_to("tracker")
    return True


_REFINE_PRESETS = {
    "✂️ Shorter": "Make the cover letter more concise without dropping key achievements.",
    "💪 Confident": "Make the tone more confident and assertive.",
    "🎯 Specific": "Add concrete, specific details drawn only from my resume.",
    "📋 Formal": "Make the tone more formal and professional.",
    "🙂 Warmer": "Make the tone warmer and more personable.",
}

_REFINE_TIMEOUT_S = 150


def _submit_refine(cl_id: str, command: str, base_version: int | None = None) -> None:
    """Queue a refinement, switch on history auto-refresh, and rerun."""
    intent = (cl_id, command, base_version)
    previous = st.session_state.get("refine_request")
    request_id = previous[1] if previous and previous[0] == intent else str(uuid.uuid4())
    st.session_state["refine_request"] = (intent, request_id)
    payload: dict = {"command": command, "request_id": request_id}
    if base_version is not None:
        payload["base_version"] = base_version
    try:
        with loading_spinner("Queuing refinement…"):
            resp = api("post", f"/cover-letters/{cl_id}/refine", json=payload)
    except requests.RequestException:
        show_error("Could not confirm the refinement request. Retry the same instruction.")
        return
    if resp.status_code == 202:
        st.session_state.pop("refine_request", None)
        st.session_state["refine_polling"] = cl_id
        toast_success("Refinement queued — the version history updates automatically.")
        st.rerun()
        return
    if resp.status_code < 500 and resp.status_code not in (408, 429):
        st.session_state.pop("refine_request", None)
    show_error(detail(resp, "Refinement failed."))


def _lineage_tag(rev: dict, id_to_version: dict) -> str:
    """Compact ancestry label: ' ← v2' for a branch, '' when refined from the active letter."""
    parent_id = rev.get("parent_revision_id")
    if not parent_id:
        return ""
    parent_version = id_to_version.get(parent_id)
    return f" ← v{parent_version}" if parent_version else ""


def _is_processing(rev: dict) -> bool:
    """Poll a new revision for a bounded time measured from its creation."""
    if (rev.get("generated_text") or "").strip():
        return False
    try:
        created = datetime.fromisoformat(rev.get("created_at", ""))
    except (ValueError, TypeError):
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return time.time() - created.timestamp() < _REFINE_TIMEOUT_S


def _render_revision_history(cl_id: str) -> None:
    """QA-aware version history; auto-refreshes while a refinement is pending."""
    try:
        response = api("get", f"/cover-letters/{cl_id}/revisions")
    except requests.RequestException:
        response = None
    revisions = (
        safe_json(response) if response is not None and response.status_code == 200 else None
    )
    polling = st.session_state.get("refine_polling") == cl_id
    should_poll = isinstance(revisions, list) and any(_is_processing(r) for r in revisions)
    if should_poll != polling:
        if should_poll:
            st.session_state["refine_polling"] = cl_id
        else:
            st.session_state.pop("refine_polling", None)
        st.rerun(scope="app")
        return

    if not isinstance(revisions, list):
        show_error("Could not load revision history.")
        st.button("Retry revision history", key=f"retry_revisions_{cl_id}")
        return
    if not revisions:
        return

    count = len(revisions)
    id_to_version = {rev["id"]: rev["version_number"] for rev in revisions}
    st.subheader(f"📋 Version History ({count} revision{'s' if count != 1 else ''})")
    st.caption("Activate a revision to export it as a PDF.")
    for rev in revisions:
        v = rev["version_number"]
        lineage = _lineage_tag(rev, id_to_version)
        cmd = rev["user_command"]
        cmd_label = cmd[:60] + ("…" if len(cmd) > 60 else "")

        if _is_processing(rev):
            with st.expander(f'v{v}{lineage} — "{cmd_label}"  |  ⏳ refining…', expanded=True):
                st.info(
                    "✨ Applying your change and running the honesty check — "
                    "this updates on its own."
                )
            continue

        with st.expander(f'v{v}{lineage} — "{cmd_label}"  |  {rev["created_at"][:10]}'):
            if not (rev.get("generated_text") or "").strip():
                st.warning("No completed draft yet. Try another refinement or check again later.")
                continue
            _saved_text(
                "Revision (read-only)",
                rev["generated_text"],
                height=300,
                key=f"rev_text_{rev['id']}",
            )
            can_export = _can_export_draft(rev, key=f"rev_{rev['id']}")
            rc1, rc2, rc3 = st.columns(3)
            if can_export:
                rc1.download_button(
                    "⬇ TXT",
                    rev["generated_text"],
                    file_name=f"cover_letter_v{v}.txt",
                    key=f"rev_dl_{rev['id']}",
                    on_click="ignore",
                    use_container_width=True,
                )
            if rc2.button(
                "🔀 Refine from this version",
                key=f"branch_rev_{rev['id']}",
                use_container_width=True,
            ):
                st.session_state["refine_base"] = {"cl_id": cl_id, "version": v}
                st.rerun(scope="app")
            if rc3.button(
                "⭐ Activate this version",
                key=f"activate_rev_{rev['id']}",
                use_container_width=True,
                type="primary",
            ):
                act_resp = api("post", f"/cover-letters/{cl_id}/revisions/{v}/activate")
                if act_resp.status_code == 200:
                    toast_success(f"v{v} is now the active cover letter.")
                    st.rerun(scope="app")
                else:
                    show_error(detail(act_resp, "Activation failed."))


def _render_generation_form() -> None:
    try:
        response = api("get", "/resumes/")
    except requests.RequestException:
        response = None
    resumes = safe_json(response) if response is not None and response.status_code == 200 else None
    if not isinstance(resumes, list):
        show_error("Could not load resumes for a new cover letter.")
        st.button("Retry resumes")
        return
    if not resumes:
        if empty_state(
            "📄",
            "Upload a resume to get started",
            "Cover letters are drafted from your resume — upload one to start.",
            cta="Upload a resume",
        ):
            nav_to("resumes")
        return

    match = st.session_state.pop("cover_letter_match", None)
    if match:
        seed_shared_jd(match["job_description"])
        st.session_state["cover_letter_resume_id"] = match["resume_id"]
        if not any(r["id"] == match["resume_id"] for r in resumes):
            st.warning("The analyzed resume is no longer available. Choose a resume to continue.")

    selected_id = resume_selectbox(
        resumes,
        key="cover_letter_resume_id",
        label="Choose Resume",
    )
    if selected_id is not None:
        _show_rag_context(selected_id)

    jd = job_description_input("cover_letter", height=300, label="Paste the Job Description")

    in_flight = bool(st.session_state.get("cl_generate"))
    if st.button(
        "🚀 Generate Cover Letter", type="primary", disabled=in_flight or selected_id is None
    ):
        if not jd.strip():
            show_error("Please paste the job description.")
        else:
            with loading_spinner("Dispatching AI task..."):
                resp = api(
                    "post",
                    "/cover-letters/generate",
                    json={"job_description": jd, "resume_id": selected_id},
                )
            if resp.status_code != 202:
                show_error(
                    detail(
                        resp,
                        f"API error (HTTP {resp.status_code}). Is the backend running?",
                    )
                )
            else:
                cl = safe_json(resp, {})
                st.session_state["cl_generate"] = {
                    "task_id": cl.get("task_id"),
                    "cl_id": cl.get("id"),
                    "previous_cl_id": st.session_state.get("active_cl_id"),
                    "started": time.time(),
                }
                st.rerun()


def page_cover_letter() -> None:
    page_header("✉️", "Cover Letter")
    st.markdown(
        "Drafts from your résumé and tailors it to the job posting. "
        "The saved draft shows the AI review result and any claims that need a manual check."
    )
    _render_generation_form()

    if st.session_state.get("cl_generate"):
        # Poll inside a fragment: only the status block re-runs every 2s, so the
        # page never freezes mid-generation (the old loop blocked the whole app).
        st.fragment(_generation_status, run_every="2s")()

    gen_error = st.session_state.pop("cl_generate_error", None)
    if gen_error:
        show_error(gen_error)

    if _render_active_letter():
        active_cl_id = st.session_state["active_cl_id"]
        st.divider()
        st.subheader("✏️ Refine This Cover Letter")
        st.caption(
            "Pick a quick tweak or describe the change yourself. The AI applies only "
            "what you ask and keeps every version in the history below."
        )

        # A base picked via "Refine from this version" stays active (and visible)
        # until cleared — every tweak branches off that revision instead.
        base = st.session_state.get("refine_base")
        base_version = base["version"] if base and base.get("cl_id") == active_cl_id else None
        if base_version is not None:
            bi1, bi2 = st.columns([4, 1])
            bi1.info(f"🔀 Refining from **v{base_version}** — tweaks branch off that version.")
            if bi2.button("↩ Active letter", key="clear_refine_base", use_container_width=True):
                st.session_state.pop("refine_base", None)
                st.rerun()

        st.markdown("**Quick tweaks**")
        preset_items = list(_REFINE_PRESETS.items())
        preset_cols = st.columns(len(preset_items))
        for i, (label, preset_command) in enumerate(preset_items):
            if preset_cols[i].button(label, key=f"preset_{label}", use_container_width=True):
                _submit_refine(active_cl_id, preset_command, base_version)

        command = st.text_input(
            "Or describe your own change",
            placeholder="e.g. 'Mention my AWS certification in the second paragraph'",
            key="refine_command_input",
        )
        if st.button("🔄 Apply Refinement", type="primary", key="apply_refine_btn"):
            if not command.strip():
                show_error("Enter an instruction or pick a quick tweak above.")
            else:
                _submit_refine(active_cl_id, command.strip(), base_version)

        # Auto-refresh only the version history while a refinement is in flight.
        run_every = "3s" if st.session_state.get("refine_polling") == active_cl_id else None
        st.fragment(_render_revision_history, run_every=run_every)(active_cl_id)

    _render_saved_letter_history()


def _set_history_page(page: int) -> None:
    st.session_state["cover_letter_history_page"] = page


def _render_saved_letter_history() -> None:
    st.divider()
    st.subheader("📜 Past Cover Letters")
    page = st.session_state.get("cover_letter_history_page", 0)
    params = {"skip": page * _HISTORY_PAGE_SIZE, "limit": _HISTORY_PAGE_SIZE + 1}
    try:
        response = api("get", "/cover-letters/", params=params)
    except requests.RequestException:
        response = None
    history = safe_json(response) if response is not None and response.status_code == 200 else None
    if not isinstance(history, list):
        show_error("Could not load saved cover letters.")
        st.button("Retry saved letters")
        return
    if not history:
        if page:
            _set_history_page(0)
            st.rerun()
        st.info("No cover letters generated yet.")
        return

    for cl in history[:_HISTORY_PAGE_SIZE]:
        cl_id = cl["id"]
        expiry = lifecycle_badge(cl.get("expires_at"))
        status = cl.get("status", "")
        with st.expander(f"Cover Letter — {cl['created_at'][:10]}{expiry} | Status: `{status}`"):
            text = cl.get("generated_text")
            if not text:
                continue
            _saved_text("Saved cover letter (read-only)", text, key=f"hist_{cl_id}", height=250)
            if st.button("✏️ Refine this letter", key=f"load_refine_{cl_id}"):
                st.session_state["active_cl_id"] = cl_id
                st.rerun()
            if _can_export_draft(cl, key=f"history_{cl_id}"):
                _saved_letter_downloads(cl_id, text, key=f"history_{cl_id}")

    has_next = len(history) > _HISTORY_PAGE_SIZE
    if page or has_next:
        previous, current, next_page = st.columns(3)
        previous.button(
            "Previous", disabled=page == 0, on_click=_set_history_page, args=(page - 1,)
        )
        current.caption(f"Page {page + 1}")
        next_page.button(
            "Next", disabled=not has_next, on_click=_set_history_page, args=(page + 1,)
        )
