"""Guest access uses the normal app entry point and isolated session state."""

from pathlib import Path
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import demo


def test_guest_can_analyze_match_and_return_to_login(monkeypatch):
    fixture = {
        "resume": "Maya Calder\nPython, PostgreSQL",
        "jobs": [
            {"id": "platform", "label": "Backend Engineer", "description": "Python and Redis"},
            {"id": "applied-ai", "label": "AI Engineer", "description": "Qdrant and RAG"},
        ],
    }
    fetch = Mock(
        side_effect=[
            fixture,
            {"mode": "saved", "summary": "Sample analysis", "skills": ["Python"]},
            {"score": 65, "matched_keywords": ["Python"], "missing_keywords": ["Redis"]},
            {"mode": "live", "text": "A fixture letter", "qa_status": "unavailable"},
        ]
    )
    monkeypatch.setattr(demo, "_fetch", fetch)
    monkeypatch.setattr("streamlit_cookies_controller.CookieController", Mock())

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["_ignore_auth_cookie"] = True
    app.run()

    assert {"Request demo", "Login"} <= {button.label for button in app.button}
    fetch.assert_not_called()
    next(button for button in app.button if button.label == "Request demo").click().run()
    assert "Maya Calder" in app.code[0].value
    next(button for button in app.button if button.label == "Analyze résumé").click().run()
    assert any("Saved sample analysis" in caption.value for caption in app.caption)
    next(button for button in app.button if button.label == "Run Job Match").click().run()
    assert "Job Match Results" in {heading.value for heading in app.subheader}
    next(button for button in app.button if button.label == "Generate cover letter").click().run()
    assert any("AI review was unavailable" in warning.value for warning in app.warning)
    app.selectbox(key="public_demo_job").select("applied-ai").run()
    assert "Job Match Results" not in {heading.value for heading in app.subheader}

    next(button for button in app.button if button.label == "Return to sign-in").click().run()
    assert "Login" in {button.label for button in app.button}
    assert not app.exception
    assert "_public_demo" not in app.session_state
    assert "token" not in app.session_state
