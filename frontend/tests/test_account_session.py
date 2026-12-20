"""Account changes clear workspace data while retries preserve the signed-in session."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from careerhub_frontend.session import bind_account, end_session, start_session


@pytest.fixture
def workspace():
    return {
        "token": "access-token",
        "refresh_token": "refresh-token",
        "user": {"id": "first-user", "email": "first@example.com"},
        "landing_story_seen": True,
        "_restore_tries": 5,
        "shared_jd": "sample posting",
        "job_match_result": {"result": "sample analysis"},
        "agent_task": {"task_id": "sample-task"},
        "cover_letter_match": {"resume_id": "sample-resume"},
        "disclaimer_accepted": True,
        "future_workspace_key": "new state is account-scoped by default",
    }


def test_logout_clears_account_state_and_suppresses_stale_cookie_restore(workspace):
    end_session(workspace)

    assert workspace == {
        "landing_story_seen": True,
        "_restore_tries": 5,
        "_ignore_auth_cookie": True,
        "_remove_auth_cookie": True,
    }


def test_login_starts_with_only_new_credentials_and_browser_preferences(workspace):
    profile = {"id": "second-user", "email": "second@example.com"}
    end_session(workspace)
    start_session(workspace, "new-access-token", "new-refresh-token")
    bind_account(workspace, profile)

    assert workspace == {
        "landing_story_seen": True,
        "_restore_tries": 5,
        "token": "new-access-token",
        "refresh_token": "new-refresh-token",
        "user": profile,
    }


def test_verified_identity_change_discards_workspace(workspace):
    profile = {"id": "second-user", "email": "second@example.com"}
    workspace["token"] = "second-user-access-token"

    bind_account(workspace, profile)

    assert workspace == {
        "landing_story_seen": True,
        "_restore_tries": 5,
        "token": "second-user-access-token",
        "user": profile,
    }


def test_verified_profile_update_keeps_the_same_accounts_workspace(workspace):
    profile = {"id": "first-user", "email": "updated@example.com"}
    before = workspace.copy()

    bind_account(workspace, profile)

    assert workspace == {**before, "user": profile}


def test_rejected_session_reruns_before_returning_to_the_workspace(monkeypatch, workspace):
    import requests
    import streamlit as st

    from careerhub_frontend.api_client import api

    rejected = requests.Response()
    rejected.status_code = 401
    rerun = Mock()
    monkeypatch.setattr(st, "session_state", workspace)
    monkeypatch.setattr(st, "rerun", rerun)
    monkeypatch.setattr(requests, "get", Mock(return_value=rejected))
    monkeypatch.setattr(requests, "post", Mock(return_value=rejected))

    api("get", "/jobs/")

    rerun.assert_called_once_with()
    assert workspace == {
        "landing_story_seen": True,
        "_restore_tries": 5,
        "_ignore_auth_cookie": True,
        "_remove_auth_cookie": True,
    }


def test_refresh_outage_preserves_workspace(monkeypatch, workspace):
    import requests
    import streamlit as st

    from careerhub_frontend.api_client import api

    expected = workspace.copy()
    rejected, unavailable = requests.Response(), requests.Response()
    rejected.status_code = 401
    unavailable.status_code = 503
    monkeypatch.setattr(st, "session_state", workspace)
    monkeypatch.setattr(requests, "get", Mock(return_value=rejected))
    monkeypatch.setattr(requests, "post", Mock(return_value=unavailable))

    with pytest.raises(requests.HTTPError):
        api("get", "/jobs/")

    assert workspace == expected


def test_logout_and_sign_in_start_a_clean_workspace(monkeypatch, workspace):
    import requests
    from streamlit.testing.v1 import AppTest

    bridge = Mock()
    bridge.get.return_value = workspace["token"]
    monkeypatch.setattr("streamlit_cookies_controller.CookieController", Mock(return_value=bridge))
    profile = {"id": "second-user", "email": "second@example.com"}

    def backend_post(url, **kwargs):
        if url.endswith("/auth/logout"):
            assert kwargs["headers"] == {"Authorization": "Bearer access-token"}
            assert kwargs["cookies"] == {"refresh_token": "refresh-token"}
            raise requests.Timeout
        assert url.endswith("/auth/login")
        assert kwargs["data"]["username"] == profile["email"]
        reply = Mock(status_code=200, cookies={"refresh_token": "new-refresh-token"})
        reply.json.return_value = {"access_token": "new-access-token"}
        return reply

    def backend_get(url, **kwargs):
        reply = Mock(status_code=200)
        if url.endswith("/auth/me"):
            assert kwargs["headers"] == {"Authorization": "Bearer new-access-token"}
            reply.json.return_value = profile
        else:
            reply.json.return_value = {} if url.endswith("/jobs/stats") else []
        return reply

    monkeypatch.setattr(requests, "post", backend_post)
    monkeypatch.setattr(requests, "get", backend_get)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    for key, value in workspace.items():
        app.session_state[key] = value

    app.run()
    assert not app.exception
    next(button for button in app.button if "Logout" in button.label).click().run()
    assert not app.exception
    assert "shared_jd" not in app.session_state
    assert "user" not in app.session_state
    bridge.remove.assert_called_once_with("auth_token")
    bridge.get.assert_not_called()

    app.text_input[0].input(profile["email"])
    app.text_input[1].input("sample-password")
    next(button for button in app.button if button.label == "Login").click().run()

    assert not app.exception
    assert app.session_state["user"] == profile
    assert app.session_state["refresh_token"] == "new-refresh-token"
    assert "shared_jd" not in app.session_state
