"""The selected résumé and posting stay attached to the applicant's results."""

from unittest.mock import MagicMock, Mock

import pytest

from careerhub_frontend import components, ui
from careerhub_frontend.views import cover_letter, job_match

_RESUMES = [
    {
        "id": resume_id,
        "name": "Software Engineer",
        "original_filename": "resume.txt",
        "created_at": "2026-12-10T12:00:00Z",
        "is_active": is_active,
    }
    for resume_id, is_active in (("first", False), ("second", True))
]
_ANALYSIS = {"ats": {}, "skill_gap": {}, "interview_questions": []}


class _SessionState(dict):
    __getattr__ = dict.__getitem__


class _Rerun(Exception):
    """Stop the current render when it requests a Streamlit rerun."""


@pytest.fixture
def app(monkeypatch):
    streamlit = MagicMock()
    streamlit.session_state = _SessionState(token="signed-in")
    streamlit.selectbox.side_effect = lambda *args, key, **kwargs: streamlit.session_state[key]
    streamlit.text_area.side_effect = lambda *args, key, **kwargs: streamlit.session_state[key]
    streamlit.button.return_value = False
    streamlit.rerun.side_effect = _Rerun
    for module in (components, ui, job_match, cover_letter):
        monkeypatch.setattr(module, "st", streamlit)
    return streamlit


def _response(status, body):
    return Mock(status_code=status, json=Mock(return_value=body))


def test_resume_picker_keeps_duplicate_labels_selectable(app):
    assert components.resume_selectbox(_RESUMES, key="resume") == "second"
    _, options = app.selectbox.call_args.args
    label = app.selectbox.call_args.kwargs["format_func"]
    assert options == ["first", "second"]
    assert label("first") != label("second")
    assert all("Software Engineer (resume.txt)" in label(option) for option in options)

    app.session_state["resume"] = "first"
    assert components.resume_selectbox(_RESUMES, key="resume") == "first"
    assert components.resume_selectbox(_RESUMES[1:], key="resume") is None


@pytest.mark.parametrize("queued", [False, True])
def test_job_match_handoff_uses_submitted_inputs(queued, app, monkeypatch):
    app.session_state["job_match_resume_id"] = "first"
    app.session_state["shared_jd"] = "Original role requirements"
    app.button.side_effect = lambda label, **kwargs: label == "🔍 Analyze"
    response = _response(202, {"task_id": "match-task"}) if queued else _response(200, _ANALYSIS)
    match_api = Mock(side_effect=[_response(200, _RESUMES), response, _response(200, _RESUMES)])
    monkeypatch.setattr(job_match, "api", match_api)
    monkeypatch.setattr(job_match, "_render_analysis", Mock())
    navigate = Mock()
    monkeypatch.setattr(job_match, "nav_to", navigate)

    if queued:
        with pytest.raises(_Rerun):
            job_match.page_job_match()
    else:
        job_match.page_job_match()

    submitted = {"resume_id": "first", "job_description": "Original role requirements"}
    assert match_api.call_args_list[1].kwargs["json"] == submitted
    app.session_state["job_match_resume_id"] = "second"
    app.session_state["jd_input_job_match"] = "Changed job description"
    if queued:
        poll = Mock(return_value=(200, {"status": "SUCCESS", "result": _ANALYSIS}))
        monkeypatch.setattr(job_match, "poll_task", poll)
        with pytest.raises(_Rerun):
            job_match._analysis_status()
        poll.assert_called_once_with("/analysis/task/match-task")

    app.button.side_effect = lambda label, **kwargs: label == "✉️ Write a cover letter for this JD"
    job_match.page_job_match()
    navigate.assert_called_once_with("cover_letter")
    assert app.session_state["cover_letter_match"] == submitted

    app.session_state["cover_letter_resume_id"] = "second"
    app.session_state["jd_input_cover_letter"] = "Older draft in this form"
    app.button.side_effect = lambda label, **kwargs: label == "🚀 Generate Cover Letter"
    draft_api = Mock(
        side_effect=[
            _response(200, _RESUMES),
            _response(200, {"state": "indexed", "chunks": 2}),
            _response(202, {"task_id": "draft", "id": "letter"}),
        ]
    )
    monkeypatch.setattr(cover_letter, "api", draft_api)
    with pytest.raises(_Rerun):
        cover_letter.page_cover_letter()
    draft_api.assert_any_call("get", "/rag/resumes/first/status", timeout=8)
    draft_api.assert_called_with("post", "/cover-letters/generate", json=submitted)
    assert "cover_letter_match" not in app.session_state


def test_cover_letter_waits_for_selection_if_analyzed_resume_was_deleted(app, monkeypatch):
    app.session_state["cover_letter_match"] = {
        "resume_id": "first",
        "job_description": "Original role requirements",
    }
    draft_api = Mock(side_effect=[_response(200, _RESUMES[1:]), _response(200, [])])
    monkeypatch.setattr(cover_letter, "api", draft_api)

    cover_letter.page_cover_letter()

    assert app.session_state["cover_letter_resume_id"] is None
    assert app.session_state["jd_input_cover_letter"] == "Original role requirements"
    app.button.assert_any_call("🚀 Generate Cover Letter", type="primary", disabled=True)
