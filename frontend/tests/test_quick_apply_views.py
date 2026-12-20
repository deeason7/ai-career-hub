"""Quick Apply sends retry IDs and opens the persisted letter on success."""

from unittest.mock import Mock
from uuid import UUID

import pytest
import requests
from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import agent

_JOB_URL = "https://jobs.example.com/job-1"
_RESUME_ID = "sample-resume"
_LETTER = "Sample generated cover letter."
_RESUMES = [
    {
        "id": _RESUME_ID,
        "name": "Sample resume",
        "original_filename": "resume.txt",
        "created_at": "2026-12-11T12:00:00Z",
        "is_active": True,
    }
]


def _response(status, body):
    return Mock(status_code=status, json=Mock(return_value=body))


def _app():
    app = AppTest.from_string("from careerhub_frontend.views.agent import page_agent\npage_agent()")
    app.session_state["token"] = "sample-session"
    return app.run()


def _submit(app, url):
    app.text_input[0].set_value(url).run()
    next(button for button in app.button if button.label == "Analyze and save draft").click()
    app.run()
    assert not app.exception


@pytest.mark.parametrize("queued", [False, True])
def test_quick_apply_opens_the_saved_cover_letter(monkeypatch, queued):
    result = {
        "status": "partial" if queued else "saved",
        "errors": ["Interview preparation unavailable"] if queued else [],
        "summary": {"ats_score": 71.5},
        "application": {"cover_letter_id": "saved-letter", "application_id": "saved-tracker"},
        "full_results": {"cover_letter": {"cover_letter": _LETTER}},
    }

    def api(method, path, **options):
        if path == "/resumes/":
            return _response(200, _RESUMES)
        assert (method, path) == ("post", "/agent/analyze")
        payload = options["json"]
        assert payload["save_application"] is True
        assert (payload["job_url"], payload["resume_id"]) == (_JOB_URL, _RESUME_ID)
        assert UUID(payload["request_id"]).version == 4
        return _response(202, {"task_id": "agent-run"}) if queued else _response(200, result)

    poll = Mock(return_value=(200, {"status": "STARTED"}))
    navigate = Mock()
    monkeypatch.setattr(agent, "api", api)
    monkeypatch.setattr(agent, "poll_task", poll)
    monkeypatch.setattr(agent, "nav_to", navigate)

    app = _app()
    _submit(app, _JOB_URL)
    if queued:
        poll.assert_called_once_with("/agent/task/agent-run")
        poll.return_value = (200, {"status": "SUCCESS", "result": result})
        app.run()
        assert not app.exception
        assert any("1 error(s)" in alert.value for alert in app.warning)
    else:
        poll.assert_not_called()
        assert all("Analysis completed" not in alert.value for alert in app.success)
    assert app.metric[0].value == "71.5/100"

    app.button(key="open_quick_apply_letter").click().run()
    assert app.session_state["active_cl_id"] == "saved-letter"
    navigate.assert_called_once_with("cover_letter")


def test_quick_apply_keeps_retry_ids_and_allows_export_when_save_fails(monkeypatch):
    submissions = []
    downloads = []
    save_error = "Could not save the application. Try again."
    conflict = "The saved application is no longer available. Start a new Quick Apply run."
    download_button = agent.st.download_button

    def download(label, data, **kwargs):
        downloads.append((label, data))
        return download_button(label, data, **kwargs)

    def api(method, path, **options):
        if path == "/resumes/":
            return _response(200, _RESUMES)
        assert (method, path) == ("post", "/agent/analyze")
        submissions.append(options["json"])
        if len(submissions) == 1:
            raise requests.Timeout
        if len(submissions) == 5:
            return _response(409, {"detail": conflict})
        return _response(
            200,
            {
                "status": "completed",
                "save_error": save_error,
                "full_results": {"cover_letter": {"cover_letter": _LETTER}},
            },
        )

    monkeypatch.setattr(agent, "api", api)
    monkeypatch.setattr(agent.st, "download_button", download)
    app = _app()
    for url in (_JOB_URL, f" {_JOB_URL} ", "https://jobs.example.com/job-2", _JOB_URL):
        _submit(app, url)

    first, retry, changed, returned = (submission["request_id"] for submission in submissions)
    assert first == retry == returned
    assert first != changed
    assert any(alert.value == save_error for alert in app.warning)
    assert not any(button.key == "open_quick_apply_letter" for button in app.button)
    assert downloads[-1] == ("Download draft TXT", _LETTER)

    _submit(app, _JOB_URL)
    assert conflict in app.error[0].value
    _submit(app, _JOB_URL)
    assert submissions[-1]["request_id"] != first
    _submit(app, "https://jobs.example.com/job-2")
    assert submissions[-1]["request_id"] == changed
