"""A signed-out workspace for comparing fictional applications."""

import json
from functools import lru_cache
from html import escape
from pathlib import Path
from time import monotonic

import requests
import streamlit as st

from careerhub_frontend.api_client import API_URL, safe_json
from careerhub_frontend.views.demo_tracker import render_demo_tracker, reset_demo_tracker_widgets
from careerhub_frontend.views.job_match import render_match_overview
from careerhub_frontend.views.resumes import render_analysis

ACTIVE_KEY = "_public_demo_active"
_STATE_KEY = "_public_demo"
_CATALOG_TTL = 60
_RESUME_SECTIONS = {"SUMMARY", "SKILLS", "EXPERIENCE", "PROJECTS", "EDUCATION", "CERTIFICATIONS"}
_SAVED_REASONS = {
    "budget_disabled": "Live sample generation is disabled for this deployment.",
    "budget_unavailable": "The service could not verify its demo model quota.",
    "busy": "Another live demo request is in progress.",
    "daily_limit": "The shared demo has reached its daily model quota.",
    "provider_unavailable": "The model provider did not complete the request.",
    "api_version": "The API and this page are serving different demo versions.",
    "unreachable": "The demo API could not be reached.",
    "rate_limited": "The API is receiving too many demo requests.",
    "response_invalid": "The API response did not include the expected demo data.",
}


@lru_cache(maxsize=1)
def _reference() -> dict:
    return json.loads(
        (Path(__file__).resolve().parents[1] / "demo_reference.json").read_text(encoding="utf-8")
    )


def _reset_demo() -> None:
    st.session_state.pop(_STATE_KEY, None)
    st.session_state.pop("public_demo_job", None)
    reset_demo_tracker_widgets()


def _request(
    method: str, path: str, *, job_id: str | None = None, read_timeout: int = 10
) -> tuple[dict | None, str]:
    payload = {"job_id": job_id} if job_id else None
    try:
        response = requests.request(
            method,
            f"{API_URL}/demo{path}",
            json=payload,
            timeout=(4, read_timeout),
            allow_redirects=False,
        )
    except requests.RequestException:
        return None, "unreachable"
    if response.status_code == 200:
        body = safe_json(response)
        if isinstance(body, dict):
            return body, ""
        return None, "response_invalid"
    if response.status_code in {404, 409}:
        return None, "api_version"
    if response.status_code == 429:
        return None, "rate_limited"
    failure = "unreachable" if response.status_code >= 500 else "response_invalid"
    return None, failure


def _has_output(path: str, data: dict) -> bool:
    if path == "/match":
        return (
            isinstance(data.get("score"), (int, float))
            and isinstance(data.get("matched_keywords"), list)
            and isinstance(data.get("missing_keywords"), list)
        )
    if data.get("mode") not in {"live", "saved"}:
        return False
    if path == "/resume":
        # A partial live extraction keeps its omissions visible.
        return "parse_failed" in data or "full_name" in data
    return isinstance(data.get("text"), str) and bool(data["text"].strip())


def _get_output(state: dict, path: str, saved: dict, *, job_id: str | None = None) -> dict:
    fixture = _reference()["catalog"]["fixture_id"]
    # Show the bundled sample immediately. Confirm the API fixture before
    # running it so an independently deployed older API cannot mix samples.
    if monotonic() >= state.get("fixture_verified_until", 0):
        catalog, failure = _request("GET", "")
        if not catalog or catalog.get("fixture_id") != fixture:
            return {**saved, "mode": "saved", "reason": failure or "api_version"}
        state["fixture_verified_until"] = monotonic() + _CATALOG_TTL

    data, failure = _request(
        "POST", path, job_id=job_id, read_timeout=25 if path == "/match" else 55
    )
    if data and data.get("fixture_id") != fixture:
        failure = "api_version"
    elif data and _has_output(path, data):
        return data
    if failure in {"api_version", "unreachable"}:
        state.pop("fixture_verified_until", None)
    return {**saved, "mode": "saved", "reason": failure or "response_invalid"}


def _show_saved_note(result: dict, label: str) -> None:
    if result.get("mode") == "saved":
        reason = _SAVED_REASONS.get(result.get("reason"), "The live result was unavailable.")
        st.info(f"{label} shown. {reason}")


def _render_resume(text: str) -> None:
    """Give the source and tailored text the same readable document layout."""
    lines = text.strip().splitlines()
    with st.container(border=True):
        st.subheader(lines[0])
        for line in lines[1:]:
            if line in _RESUME_SECTIONS:
                st.markdown(f"**{line.title()}**")
            elif line.startswith("- "):
                st.html(f'<p style="margin-left:1rem">• {escape(line[2:])}</p>')
            elif line.strip():
                st.html(f'<p style="white-space:pre-wrap">{escape(line)}</p>')


def _render_posting(job: dict) -> None:
    details = job["details"]
    with st.container(border=True):
        st.subheader(job["title"])
        st.caption(
            " · ".join(
                (
                    job["company"],
                    details["location"],
                    details["work_model"],
                    details["employment_type"],
                )
            )
        )
        st.write(details["team"])
        with st.expander("Read the full job description"):
            st.text(job["description"])


def _render_draft(result: dict, *, letter: bool) -> None:
    if letter:
        st.subheader("Cover letter")
        _show_saved_note(result, "Saved sample letter")
        if result.get("mode") == "live":
            status = result.get("qa_status")
            if status == "passed":
                st.success("Passed AI review. Check the draft against the résumé before using it.")
            else:
                message = (
                    "Review flagged claims in this draft."
                    if status == "flagged"
                    else "AI review was unavailable for this draft."
                )
                st.warning(message)
                for flag in result.get("qa_flags", []):
                    st.text(flag)
        with st.container(border=True):
            st.html(f'<div style="white-space:pre-wrap">{escape(result["text"])}</div>')
        return

    st.subheader("Tailored résumé preview")
    _show_saved_note(result, "Saved résumé")
    if evidence := result.get("priority_evidence"):
        with st.expander("What moved up for this role?", expanded=True):
            for item in evidence:
                st.caption(f"{item['role']} · {item['company']}")
                st.text(item["bullet"])
    elif result.get("mode") == "live":
        st.caption("The résumé already had these bullets in priority order within each role.")
    _render_resume(result["text"])
    st.download_button("Download résumé preview", result["text"], "sample-resume.txt", "text/plain")


def page_demo() -> None:
    st.title("AI Career Hub demo")
    st.caption("Compare two fictional jobs, prepare a draft, and track your next step.")
    sign_in, reset = st.columns(2)
    if sign_in.button("Return to sign-in"):
        st.session_state.pop(ACTIVE_KEY, None)
        _reset_demo()
        st.rerun()
    if reset.button("Start over"):
        _reset_demo()
        st.rerun()

    state = st.session_state.setdefault(_STATE_KEY, {})
    reference = _reference()
    catalog = reference["catalog"]
    analysis_reference = catalog["reference_analysis"]
    st.header("Sample résumé")
    st.markdown(f"**{escape(analysis_reference['full_name'])}**")
    st.caption(analysis_reference["summary"])
    with st.expander("View the sample résumé"):
        _render_resume(catalog["resume"])
    if st.button("Analyze résumé"):
        with st.spinner("Analyzing the sample résumé…"):
            state["analysis"] = _get_output(state, "/resume", analysis_reference)
    if analysis := state.get("analysis"):
        _show_saved_note(analysis, "Saved sample analysis")
        missing = analysis.get("missing_fields") or []
        review = analysis.get("review_fields") or []
        if missing:
            st.caption("Live extraction omitted: " + ", ".join(missing))
        if review:
            st.warning("Compare these extracted values with the sample: " + ", ".join(review))
        render_analysis(analysis)
        if missing or review:
            with st.expander("View complete reference analysis"):
                render_analysis(analysis_reference, show_json=False)

    st.header("Job Match")
    jobs = {job["id"]: job for job in catalog["jobs"]}
    job_id = st.selectbox(
        "Sample job posting",
        list(jobs),
        format_func=lambda key: jobs[key]["label"],
        key="public_demo_job",
    )
    job = jobs[job_id]
    _render_posting(job)
    outputs = state.setdefault(job_id, {})
    if st.button("Run Job Match", type="primary"):
        with st.spinner("Scoring the match…"):
            outputs["match"] = _get_output(
                state, "/match", reference["saved_scores"][job_id], job_id=job_id
            )
    if match := outputs.get("match"):
        saved = match.get("mode") == "saved"
        st.subheader("Saved Job Match Results" if saved else "Job Match Results")
        _show_saved_note(match, "Saved keyword and structure score")
        render_match_overview(match, saved=saved)

    st.header("Application drafts")
    st.caption("Drafts use the fictional résumé and the selected posting.")
    for label, path, saved_key in (
        ("Generate cover letter", "/letter", "saved_letters"),
        ("Generate tailored résumé", "/tailored-resume", "saved_resumes"),
    ):
        if st.button(label):
            with st.spinner("Preparing a draft from the sample résumé…"):
                outputs[path] = _get_output(
                    state, path, reference[saved_key][job_id], job_id=job_id
                )
        if result := outputs.get(path):
            _render_draft(result, letter=path == "/letter")

    render_demo_tracker(state, selected_job=job, jobs=catalog["jobs"])
