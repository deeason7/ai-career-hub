"""AI Agent page — autonomous multi-step job analysis workflow."""

import time
from uuid import uuid4

import requests
import streamlit as st

from careerhub_frontend.api_client import api, safe_json
from careerhub_frontend.components import resume_selectbox
from careerhub_frontend.ui import (
    chip_row,
    empty_state,
    error_state,
    loading,
    nav_to,
    page_header,
    pipeline_progress,
    poll_outcome,
    poll_task,
    render_ats_score,
)

# The submit normally returns 202 in milliseconds; the generous timeout only
# matters for the degraded inline mode (no task store), where the whole
# pipeline rides the one request.
_SUBMIT_TIMEOUT_S = 120
# Poll cap — seven steps usually finish in 30–90s, but a busy model adds
# backoff waits; past this the run is treated as stuck even if it might
# still finish server-side.
_RUN_TIMEOUT_S = 360

# Pipeline checklist, in execution order, keyed by the backend step names.
_STEP_LABELS = {
    "scrape_job": "Scrape the job posting",
    "extract_metadata": "Extract role & company",
    "search_company": "Research the company",
    "score_ats": "Score your ATS match",
    "analyze_gaps": "Analyze skill gaps",
    "write_cover_letter": "Draft a cover letter",
    "generate_questions": "Prepare interview questions",
}
_STEP_ICONS = {
    "success": "✅",
    "failed": "❌",
    "skipped": "⏭️",
    "running": "⏳",
    "pending": "⬜",
}
# Short labels + icons for the pipeline strip (mirrors the landing vignette).
_STEP_NODES = {
    "scrape_job": ("🔗", "scrape"),
    "extract_metadata": ("🏷️", "extract"),
    "search_company": ("🔎", "research"),
    "score_ats": ("🎯", "score"),
    "analyze_gaps": ("🧩", "gaps"),
    "write_cover_letter": ("✉️", "letter"),
    "generate_questions": ("🎤", "questions"),
}
# Backend step statuses → the strip's visual states.
_NODE_STATES = {
    "success": "done",
    "failed": "failed",
    "skipped": "skipped",
    "running": "running",
    "pending": "pending",
}

_OUTCOME_ERRORS = {
    "failed": "The agent run failed on the server. Try again in a minute.",
    "lost": "This run is no longer tracked (it may have expired). Run it again.",
    "auth": "Your session expired during the run. Log in again, then retry.",
    "timeout": "Still running after 6 minutes — the job site or model may be slow. Try again.",
}

# Real postings run 1,500+ chars; login-wall stubs (LinkedIn's authwall
# especially) are a few hundred. Below this, warn that the scrape looks partial.
_SHORT_JD_CHARS = 800


def _read_line(meta: dict) -> str:
    """Live caption of what the scraper got — a login-wall stub shows up early."""
    chars = meta.get("read_chars", 0)
    line = f"📄 Read {chars:,} characters"
    if meta.get("company"):
        line += f" — {meta.get('role') or '?'} @ {meta['company']}"
    if chars < _SHORT_JD_CHARS:
        line += " · ⚠️ short for a posting (login wall?)"
    return line


def _step_states(steps: dict, running: bool) -> dict[str, str]:
    """Effective state per step in pipeline order; first pending becomes running."""
    states = {}
    current_marked = False
    for name in _STEP_LABELS:
        state = steps.get(name, "pending")
        if state == "pending" and running and not current_marked:
            state = "running"
            current_marked = True
        states[name] = state
    return states


def _agent_checklist(steps: dict, running: bool) -> list[str]:
    """Checklist lines in pipeline order; the first pending step shows as running."""
    return [
        f"{_STEP_ICONS.get(state, '⬜')} {_STEP_LABELS[name]}"
        for name, state in _step_states(steps, running).items()
    ]


def _pipeline_nodes(states: dict) -> list[dict]:
    """Map step states onto the strip's node dicts, in pipeline order."""
    return [
        {
            "icon": _STEP_NODES[name][0],
            "label": _STEP_NODES[name][1],
            "state": _NODE_STATES.get(state, "pending"),
        }
        for name, state in states.items()
        if name in _STEP_NODES
    ]


def _remember_result(result: object) -> bool:
    if not isinstance(result, dict) or result.get("status") not in (
        "completed",
        "partial",
        "failed",
        "saved",
    ):
        return False
    st.session_state["agent_result"] = result
    return True


def _agent_status() -> None:
    """One poll tick — runs inside a fragment so only this block re-renders."""
    task = st.session_state.get("agent_task")
    if not task:
        return
    elapsed = time.time() - task["started"]
    http_status, payload = poll_task(f"/agent/task/{task['task_id']}")
    if not isinstance(payload, dict):
        payload = {}
    outcome = poll_outcome(http_status, payload.get("status"), elapsed, _RUN_TIMEOUT_S)

    if outcome == "running":
        states = _step_states(payload.get("steps") or {}, running=True)
        with st.status(f"🤖 Agent working… {int(elapsed)}s", state="running", expanded=True):
            pipeline_progress(_pipeline_nodes(states))
            current = next((n for n, s in states.items() if s == "running"), None)
            if current:
                st.caption(f"⏳ {_STEP_LABELS[current]}…")
            meta = payload.get("meta") or {}
            if meta.get("read_chars"):
                st.caption(_read_line(meta))
        st.caption("Runs in the background — switching pages won't cancel it.")
        return

    # Terminal state: stop polling and hand control back to a full-page run.
    st.session_state.pop("agent_task", None)
    if outcome == "done":
        if not _remember_result(payload.get("result")):
            st.session_state["agent_error"] = "The agent returned an unreadable result. Try again."
    elif outcome == "failed":
        st.session_state["agent_error"] = payload.get("error") or _OUTCOME_ERRORS["failed"]
    else:
        st.session_state["agent_error"] = _OUTCOME_ERRORS[outcome]
    st.rerun(scope="app")


def page_agent() -> None:
    page_header("✨", "Quick Apply")
    st.caption(
        "Paste a job URL and select your resume. Quick Apply analyzes the match and saves "
        "any draft it generates to your cover letters and tracker."
    )

    if not st.session_state.get("token"):
        st.warning("Please log in to use the AI Agent.")
        return

    resumes = safe_json(api("get", "/resumes/"), [])
    if not resumes:
        if empty_state(
            "📄",
            "Upload a resume to get started",
            "Quick Apply analyzes your resume against a job posting — upload one first.",
            cta="Upload a resume",
        ):
            nav_to("resumes")
        return

    col1, col2 = st.columns([3, 1])
    with col1:
        job_url = st.text_input(
            "Job Posting URL",
            placeholder="https://linkedin.com/jobs/view/...",
            help="Paste any job listing URL — the agent will scrape it automatically.",
        ).strip()
    with col2:
        resume_id = resume_selectbox(resumes, key="agent_resume_id")

    st.caption(
        "⚠️ Login-walled sites (LinkedIn especially) can return partial text — the run "
        "shows exactly what was read, so check it before trusting the scores."
    )

    in_flight = bool(st.session_state.get("agent_task"))
    if st.button(
        "Analyze and save draft",
        type="primary",
        use_container_width=True,
        disabled=not job_url or not resume_id or in_flight,
    ):
        request_ids = st.session_state.setdefault("agent_request_ids", {})
        inputs = (job_url, resume_id)
        if inputs not in request_ids:
            request_ids[inputs] = str(uuid4())
        st.session_state.pop("agent_result", None)
        st.session_state.pop("agent_error", None)
        with loading("Starting the agent…"):
            try:
                resp = api(
                    "post",
                    "/agent/analyze",
                    json={
                        "job_url": job_url,
                        "resume_id": resume_id,
                        "save_application": True,
                        "request_id": request_ids[inputs],
                    },
                    timeout=_SUBMIT_TIMEOUT_S,
                )
            except requests.exceptions.Timeout:
                st.error("The request timed out. Retry with the same URL and resume.")
                return
            except requests.RequestException:
                error_state("network")
                return

        if resp.status_code == 202:
            accepted = safe_json(resp, {})
            task_id = accepted.get("task_id") if isinstance(accepted, dict) else None
            if not isinstance(task_id, str) or not task_id:
                st.error("Could not read the task ID. Try again.")
                return
            st.session_state["agent_task"] = {"task_id": task_id, "started": time.time()}
            st.rerun()
        elif resp.status_code == 200:
            # Inline execution and saved retries return the result directly.
            if not _remember_result(safe_json(resp)):
                st.error("The agent returned an unreadable result. Try again.")
                return
        else:
            if resp.status_code == 409:
                # An explicit conflict rejects this retry ID. Other submissions retain theirs.
                request_ids.pop(inputs, None)
            error_state(resp)
            return

    if in_flight:
        # Poll inside a fragment: only the checklist re-runs every 2s, so the
        # page stays responsive and navigation never cancels the run.
        st.fragment(_agent_status, run_every="2s")()

    agent_error = st.session_state.pop("agent_error", None)
    if agent_error:
        st.error(agent_error)

    # Rendered from state, outside the click branch, so the report survives
    # reruns (editing the URL or switching resumes no longer wipes it).
    result = st.session_state.get("agent_result")
    if result:
        _render_results(result)


def _render_results(result: dict) -> None:
    """Render the agent execution results."""
    status = result.get("status", "failed")
    steps = result.get("steps", [])
    duration = result.get("total_duration_ms", 0)
    errors = result.get("errors", [])
    if status == "completed":
        st.success(f"✅ Analysis completed — {len(steps)} steps in {duration}ms")
    elif status == "partial":
        st.warning(f"⚠️ Analysis completed with {len(errors)} error(s) — {duration}ms")
    elif status == "failed":
        st.error(f"❌ Analysis failed — {duration}ms")

    application = result.get("application") or {}
    saved = isinstance(application, dict) and all(
        isinstance(application.get(key), str) and application[key]
        for key in ("cover_letter_id", "application_id")
    )
    save_error = result.get("save_error")
    if saved:
        st.success("Draft saved and job added to your tracker.")
        if st.button("Open saved cover letter", type="primary", key="open_quick_apply_letter"):
            st.session_state["active_cl_id"] = application["cover_letter_id"]
            nav_to("cover_letter")
    elif isinstance(save_error, str) and save_error:
        st.warning(save_error)

    # The strip shows the whole run at a glance; steps the graph never reached
    # (an early exit) stay pending-gray rather than posing as skipped.
    if steps:
        ran = {s.get("name"): s.get("status", "pending") for s in steps}
        pipeline_progress(_pipeline_nodes({n: ran.get(n, "pending") for n in _STEP_LABELS}))

    # Show exactly what the scraper read before any conclusions — a login-walled
    # page yields a stub, and every score below is only as good as this text.
    jd_text = (result.get("full_results") or {}).get("job_description") or ""
    if jd_text:
        looks_short = len(jd_text) < _SHORT_JD_CHARS
        with st.expander(
            f"📄 What the agent read — {len(jd_text):,} characters", expanded=looks_short
        ):
            if looks_short:
                st.warning(
                    "That's short for a full posting — the site may have served a login "
                    "wall (LinkedIn often does). Every score and letter below is only as "
                    "good as this text. If it's incomplete, paste the posting into "
                    "Job Match manually."
                )
            st.text_area(
                "Scraped text",
                jd_text,
                height=220,
                disabled=True,
                label_visibility="collapsed",
            )

    # Step execution trace
    if steps:
        with st.expander("📊 Execution Trace", expanded=False):
            for step in steps:
                icon = {"success": "✅", "failed": "❌", "skipped": "⏭️"}.get(step["status"], "❓")
                st.markdown(
                    f"{icon} **{step['name']}** — {step['detail']} ({step['duration_ms']}ms)"
                )

    summary = result.get("summary", {})
    full = result.get("full_results", {})

    # Company & Role
    if summary.get("company") or summary.get("role"):
        st.subheader(
            f"🏢 {summary.get('role', 'Unknown Role')} @ {summary.get('company', 'Unknown')}"
        )

    # Company research
    if full.get("company_research"):
        with st.expander("🔍 Company Research"):
            st.markdown(full["company_research"])

    # ATS Score
    ats = full.get("ats_result")
    if ats:
        st.subheader("📊 ATS Score")
        render_ats_score(ats)

        if ats.get("matched_keywords"):
            st.markdown("**Matched:**")
            chip_row([str(kw) for kw in ats["matched_keywords"][:10]], tone="good")
        if ats.get("missing_keywords"):
            st.markdown("**Missing:**")
            chip_row([str(kw) for kw in ats["missing_keywords"][:10]], tone="bad")
        if ats.get("recommendations"):
            for rec in ats["recommendations"]:
                st.markdown(f"- {rec}")
    elif isinstance(summary.get("ats_score"), (int, float)):
        st.metric("ATS score at analysis", f"{summary['ats_score']:g}/100")

    # Skill Gaps
    gaps = full.get("skill_gap")
    if gaps and gaps.get("priority_gaps"):
        with st.expander("🎯 Skill Gaps & Learning Paths"):
            for gap in gaps["priority_gaps"]:
                st.markdown(f"- **{gap}**")
            recs = gaps.get("learning_recommendations", [])
            if recs:
                st.markdown("**Recommended Learning:**")
                for rec in recs:
                    if isinstance(rec, dict):
                        st.markdown(
                            f"- **{rec.get('skill', '')}**: {rec.get('resource', '')} "
                            f"on {rec.get('platform', '')} ({rec.get('timeline', '')})"
                        )
                    else:
                        st.markdown(f"- {rec}")

    # Cover Letter
    cl = full.get("cover_letter")
    if cl and cl.get("cover_letter"):
        with st.expander("✉️ Saved draft" if saved else "✉️ Unsaved draft", expanded=True):
            text = cl["cover_letter"]
            st.text_area("Cover Letter", text, height=300, disabled=True)
            if not saved:
                st.download_button(
                    "Download draft TXT",
                    text,
                    file_name="cover_letter.txt",
                    on_click="ignore",
                )

    # Interview Questions
    questions = full.get("interview_questions")
    if questions:
        with st.expander("🎤 Interview Questions"):
            for i, q in enumerate(questions, 1):
                st.markdown(f"**{i}.** {q}")

    # Errors
    if errors:
        with st.expander("⚠️ Errors"):
            for err in errors:
                st.error(err)

    st.divider()
    if st.button("📊 Open your tracker", use_container_width=True):
        nav_to("tracker")
