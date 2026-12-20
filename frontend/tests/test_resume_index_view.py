"""The cover-letter workspace reports the selected résumé's vector status."""

from unittest.mock import Mock

import requests
from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import cover_letter

_VIEW = """from careerhub_frontend.views.cover_letter import _show_rag_context
_show_rag_context("selected")"""
_STATUS = "/rag/resumes/selected/status"


def _response(status, body=None):
    return Mock(status_code=status, json=Mock(return_value=body))


def test_unavailable_index_is_distinct_from_missing_vectors(monkeypatch):
    api = Mock(side_effect=[_response(503), requests.ConnectionError])
    monkeypatch.setattr(cover_letter, "api", api)
    app = AppTest.from_string(_VIEW).run()

    for _ in range(2):
        assert not app.exception
        assert any("index status is unavailable" in warning.value for warning in app.warning)
        assert not app.info
        assert not any(button.label == "Rebuild résumé index" for button in app.button)
        if api.call_count == 1:
            app.button(key="refresh_index_selected").click().run()
    api.assert_called_with("get", _STATUS, timeout=8)


def test_rebuild_uses_only_the_selected_resume(monkeypatch):
    missing = _response(200, {"state": "missing", "chunks": 0})
    indexed = _response(200, {"state": "indexed", "chunks": 5})
    api = Mock(side_effect=[missing, missing, indexed, indexed])
    monkeypatch.setattr(cover_letter, "api", api)

    app = AppTest.from_string(_VIEW).run()
    assert any("empty for this résumé" in info.value for info in app.info)
    app.button(key="reindex_selected").click().run()

    assert not app.exception
    api.assert_any_call("post", "/rag/resumes/selected/reindex", timeout=60)
    assert app.metric[0].label == "Indexed résumé chunks"
    assert app.metric[0].value == "5"
