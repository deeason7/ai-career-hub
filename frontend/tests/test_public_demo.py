"""Guest access uses the normal app entry point and isolated session state."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import demo


def _button(app, label):
    return next(button for button in app.button if button.label == label)


def _app(monkeypatch):
    monkeypatch.setattr("streamlit_cookies_controller.CookieController", Mock())
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["_ignore_auth_cookie"] = True
    return app.run()


def test_guest_can_analyze_match_and_return_to_login(monkeypatch):
    fixture = demo._reference()["catalog"]
    fixture_id = fixture["fixture_id"]
    request = Mock(
        side_effect=[
            (fixture, ""),
            (
                {
                    "mode": "live",
                    "fixture_id": fixture_id,
                    "full_name": "Maya Calder",
                    "missing_fields": ["phone"],
                },
                "",
            ),
            (
                {
                    "fixture_id": fixture_id,
                    "score": 65,
                    "matched_keywords": ["Python"],
                    "missing_keywords": ["Redis"],
                },
                "",
            ),
            (
                {
                    "fixture_id": fixture_id,
                    "mode": "live",
                    "text": "A fixture letter",
                    "qa_status": "unavailable",
                },
                "",
            ),
        ]
    )
    monkeypatch.setattr(demo, "_request", request)
    app = _app(monkeypatch)

    assert {"Request demo", "Login"} <= {button.label for button in app.button}
    request.assert_not_called()
    app.button(key="hero-demo-entry").click().run()
    assert any("Maya Calder" in paragraph.value for paragraph in app.markdown)
    request.assert_not_called()
    _button(app, "Analyze résumé").click().run()
    assert any("Live extraction omitted: phone" in caption.value for caption in app.caption)
    _button(app, "Run Job Match").click().run()
    assert "Job Match Results" in {heading.value for heading in app.subheader}
    _button(app, "Generate cover letter").click().run()
    assert any("AI review was unavailable" in warning.value for warning in app.warning)
    app.selectbox(key="public_demo_job").select("applied-ai").run()
    assert "Job Match Results" not in {heading.value for heading in app.subheader}

    _button(app, "Return to sign-in").click().run()
    assert "Login" in {button.label for button in app.button}
    assert not app.exception
    assert "_public_demo" not in app.session_state
    assert "token" not in app.session_state


@pytest.mark.parametrize("failure", ["unreachable", "api_version", "stale_response"])
def test_demo_uses_matching_saved_results_during_backend_skew(monkeypatch, failure):
    fixture = demo._reference()["catalog"]
    replies = {
        "unreachable": [(None, "unreachable")],
        "api_version": [({"fixture_id": "previous"}, "")],
        "stale_response": [(fixture, ""), ({"fixture_id": "previous", "score": 99}, "")],
    }
    request = Mock(side_effect=replies[failure])
    monkeypatch.setattr(demo, "_request", request)
    app = _app(monkeypatch)
    app.button(key="showcase-demo-entry").click().run()
    request.assert_not_called()
    _button(app, "Run Job Match").click().run()

    headings = {heading.value for heading in app.subheader}
    assert "Saved Job Match Results" in headings
    assert "Job Match Results" not in headings
    result = app.session_state[demo._STATE_KEY]["platform"]["match"]
    assert result["score"] == demo._reference()["saved_scores"]["platform"]["score"]
    assert request.call_count == len(replies[failure])


def test_guest_tracker_saves_independent_postings_and_resets(monkeypatch):
    request = Mock(return_value=(None, "unreachable"))
    monkeypatch.setattr(demo, "_request", request)
    app = _app(monkeypatch)
    app.button(key="hero-demo-entry").click().run()
    _button(app, "Add to tracker").click().run()
    app.selectbox(key="public_demo_tracker_stage_platform").select("applied").run()
    app.button(key="save-demo-stage-platform").click().run()
    app.selectbox(key="public_demo_job").select("applied-ai").run()
    _button(app, "Add to tracker").click().run()
    app.selectbox(key="public_demo_tracker_stage_applied-ai").select("interview").run()
    app.button(key="save-demo-stage-applied-ai").click().run()
    assert app.session_state[demo._STATE_KEY]["tracker"] == {
        "platform": "applied",
        "applied-ai": "interview",
    }
    assert _button(app, "Add to tracker").disabled
    request.assert_not_called()

    _button(app, "Start over").click().run()
    assert app.session_state[demo._STATE_KEY]["tracker"] == {}
    assert "public_demo_tracker_stage_platform" not in app.session_state
