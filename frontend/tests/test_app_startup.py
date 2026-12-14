"""Exercise the Streamlit entry point with modules retained from an older run."""

import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest


def test_startup_ignores_stale_unqualified_modules(monkeypatch):
    # Earlier builds used these top-level names. The app must load its own
    # modules even when Streamlit has kept the older modules in memory.
    previous_client = ModuleType("api_client")
    previous_client.API_URL = "https://old-api.example.test/api/v1"
    previous_client.current_user = Mock()
    previous_auth = ModuleType("auth")
    previous_auth.page_auth = Mock()
    monkeypatch.setitem(sys.modules, "api_client", previous_client)
    monkeypatch.setitem(sys.modules, "auth", previous_auth)
    monkeypatch.setitem(sys.modules, "session", ModuleType("session"))
    monkeypatch.setitem(sys.modules, "views", ModuleType("views"))
    monkeypatch.setattr("streamlit_cookies_controller.CookieController", Mock())

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["_ignore_auth_cookie"] = True
    app.run()

    assert not app.exception
    assert any(button.label == "Login" for button in app.button)
