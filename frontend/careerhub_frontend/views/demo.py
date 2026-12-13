"""A signed-out workspace backed only by the public sample endpoints."""

import time

import requests
import streamlit as st

from careerhub_frontend.api_client import API_URL, safe_json
from careerhub_frontend.ui import chip_row, render_ats_score
from careerhub_frontend.views.resumes import render_analysis

ACTIVE_KEY = "_public_demo_active"
_STATE_KEY = "_public_demo"


def _reset_demo() -> None:
    for key in (_STATE_KEY, "public_demo_job", "public_demo_status"):
        st.session_state.pop(key, None)


def _fetch(method: str, path: str, *, job_id=None, retry=False) -> dict | None:
    payload = {"job_id": job_id} if job_id else None
    for attempt in range(2 if retry else 1):
        try:
            response = requests.request(
                method, f"{API_URL}/demo{path}", json=payload, timeout=(5, 12 if retry else 55)
            )
            if response.ok:
                body = safe_json(response)
                if isinstance(body, dict):
                    return body
            if response.status_code == 429:
                st.warning("The demo is busy. Wait a moment and try again.")
                return None
            if response.status_code < 500:
                break
        except requests.RequestException:
            pass
        if retry and attempt == 0:
            time.sleep(1)
    st.warning("The demo service is temporarily unavailable. Try again in a moment.")
    return None


def _render_draft(result: dict, *, letter: bool) -> None:
    if result.get("mode") == "saved":
        label = "Saved sample letter" if letter else "Sample résumé"
        st.info(f"{label} shown. Live generation is temporarily unavailable.")
    elif letter:
        status = result.get("qa_status")
        if status == "passed":
            st.success("Passed AI review. Check the draft against the résumé before using it.")
        else:
            message = (
                "Review flagged claims in this draft."
                if status == "flagged"
                else ("AI review was unavailable for this draft.")
            )
            st.warning(message)
            for flag in result.get("qa_flags", []):
                st.text(flag)
    else:
        st.caption(
            "The model prioritized existing bullets for this posting. Roles and facts are unchanged."
        )
    st.code(result["text"], language=None, wrap_lines=True)
    if not letter:
        st.download_button(
            "Download résumé preview", result["text"], "sample-resume.txt", "text/plain"
        )


def page_demo() -> None:
    st.title("AI Career Hub demo")
    st.caption("Work through an application using a fictional résumé and job posting.")
    sign_in, reset = st.columns(2)
    if sign_in.button("Return to sign-in"):
        st.session_state.pop(ACTIVE_KEY, None)
        _reset_demo()
        st.rerun()
    if reset.button("Start over"):
        _reset_demo()
        st.rerun()

    state = st.session_state.setdefault(_STATE_KEY, {})
    if "catalog" not in state:
        with st.spinner("Loading sample data…"):
            catalog = _fetch("GET", "", retry=True)
        if not catalog:
            if st.button("Retry loading sample data"):
                st.rerun()
            return
        state["catalog"] = catalog

    catalog = state["catalog"]
    st.header("Sample résumé")
    st.code(catalog["resume"], language=None, wrap_lines=True)
    if st.button("Analyze résumé"):
        with st.spinner("Analyzing the sample résumé…"):
            if analysis := _fetch("POST", "/resume"):
                state["analysis"] = analysis
    if analysis := state.get("analysis"):
        if analysis.get("mode") == "saved":
            st.caption("Saved sample analysis is available while live parsing recovers.")
        render_analysis(analysis)

    st.header("Job Match")
    jobs = {job["id"]: job for job in catalog["jobs"]}
    job_id = st.selectbox(
        "Sample job posting",
        list(jobs),
        format_func=lambda key: jobs[key]["label"],
        key="public_demo_job",
    )
    st.text(jobs[job_id]["description"])
    outputs = state.setdefault(job_id, {})
    if st.button("Run Job Match", type="primary"):
        with st.spinner("Scoring the match…"):
            if match := _fetch("POST", "/match", job_id=job_id, retry=True):
                outputs["match"] = match
    if match := outputs.get("match"):
        st.subheader("Job Match Results")
        render_ats_score(match)
        st.markdown("**Matched keywords**")
        chip_row(match["matched_keywords"], tone="good")
        st.markdown("**Missing keywords**")
        chip_row(match["missing_keywords"], tone="warn")

    st.header("Application drafts")
    st.caption("Drafts use the fictional résumé above and the selected posting.")
    for label, path in (
        ("Generate cover letter", "/letter"),
        ("Generate tailored résumé", "/tailored-resume"),
    ):
        if st.button(label):
            with st.spinner("Generating from the sample résumé…"):
                if result := _fetch("POST", path, job_id=job_id):
                    outputs[path] = result
        if result := outputs.get(path):
            _render_draft(result, letter=path == "/letter")

    if "/letter" in outputs:
        st.header("Tracker preview")
        st.selectbox(
            "Sample application status",
            ["Wishlist", "Applied", "Interview", "Offer"],
            key="public_demo_status",
        )
        st.caption("The preview is available for this demo session.")
