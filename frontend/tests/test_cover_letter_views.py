"""Saved-letter previews, downloads, and history in a Streamlit runner."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import Mock
from uuid import UUID

import requests
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import cover_letter

_CREATED = "2026-12-10T12:00:00Z"


def _response(status, body=None, content=b""):
    return Mock(status_code=status, json=Mock(return_value=body), content=content)


def _saved_letter(letter_id, text):
    return {"id": letter_id, "generated_text": text, "created_at": _CREATED, "status": "success"}


def test_activated_revision_updates_read_only_previews_and_exports(monkeypatch):
    letter = _saved_letter("letter", "Original saved text")
    letter.update(qa_score_honesty=8, qa_score_tone=7)
    revision = {
        "id": "revision",
        "version_number": 2,
        "generated_text": "Revised saved text\n\nSecond paragraph",
        "created_at": _CREATED,
        "user_command": "Improve the opening",
        "qa_score_honesty": 9,
        "qa_score_tone": 8,
    }
    download = DeltaGenerator.download_button
    downloads = {}

    def track_download(self, label, data, **kwargs):
        downloads[kwargs["key"]] = data
        return download(self, label, data, **kwargs)

    def api(method, path, **kwargs):
        if path == "/resumes/":
            return _response(503)
        if path == "/cover-letters/":
            return _response(200, [letter])
        if path == "/cover-letters/letter":
            return _response(200, letter)
        if path == "/cover-letters/letter/revisions":
            return _response(200, [revision])
        if path == "/cover-letters/letter/revisions/2/activate":
            assert method == "post"
            for field in ("generated_text", "qa_score_honesty", "qa_score_tone"):
                letter[field] = revision[field]
            return _response(200, letter)
        assert path == "/cover-letters/letter/pdf"
        assert kwargs["params"] == {
            "draft_digest": sha256(letter["generated_text"].encode()).hexdigest()
        }
        return _response(200, content=b"%PDF-1.4\n" + letter["generated_text"].encode())

    monkeypatch.setattr(cover_letter, "api", api)
    monkeypatch.setattr(DeltaGenerator, "download_button", track_download)
    app = AppTest.from_string(
        "from careerhub_frontend.views.cover_letter import page_cover_letter\npage_cover_letter()"
    )
    app.session_state["active_cl_id"] = "letter"
    app.run()

    assert not app.exception
    assert app.text_area(key="cl_generated_letter").value == "Original saved text"
    revision_text = revision["generated_text"]
    assert app.text_area(key="rev_text_revision").value == revision_text
    assert downloads["rev_dl_revision"] == revision_text

    app.button(key="activate_rev_revision").click().run()

    assert not app.exception
    for key in ("cl_generated_letter", "hist_letter", "rev_text_revision"):
        preview = app.text_area(key=key)
        assert preview.proto.disabled
        assert preview.value == revision_text
    assert downloads["active_letter_txt"] == downloads["history_letter_txt"] == revision_text

    app.button(key="active_letter_pdf").click().run()
    assert not app.exception
    assert downloads["active_letter_pdf_save"] == b"%PDF-1.4\n" + revision_text.encode()


def test_export_requires_acknowledgement_for_each_unreviewed_or_flagged_draft(monkeypatch):
    letter = _saved_letter("letter", "Saved draft without review")
    downloads = []
    download = DeltaGenerator.download_button

    def track_download(self, label, data, **kwargs):
        downloads.append(data)
        return download(self, label, data, **kwargs)

    monkeypatch.setattr(cover_letter, "api", Mock(return_value=_response(200, letter)))
    monkeypatch.setattr(DeltaGenerator, "download_button", track_download)
    app = AppTest.from_string(
        "from careerhub_frontend.views.cover_letter import _render_active_letter\n"
        "_render_active_letter()"
    )
    app.session_state["active_cl_id"] = "letter"
    app.run()

    assert not app.exception
    assert any("QA review unavailable" in warning.value for warning in app.warning)
    assert not downloads
    app.checkbox[0].check().run()
    assert downloads == [letter["generated_text"]]

    letter.update(
        generated_text="A different draft with a flagged claim",
        qa_score_honesty=9,
        qa_score_tone=8,
        qa_flags='["Moved a technology to the wrong role"]',
    )
    app.run()

    assert not app.exception
    assert any("QA flagged" in warning.value for warning in app.warning)
    assert any("wrong role" in message.value for message in app.text)
    assert not app.checkbox[0].value
    assert downloads == ["Saved draft without review"]


def test_saved_letter_history_paginates_and_recovers_when_the_last_page_expires(monkeypatch):
    rows = [_saved_letter(f"letter-{i}", "Saved text") for i in range(6)]
    offsets = []

    def api(method, path, *, params):
        assert (method, path) == ("get", "/cover-letters/")
        skip, limit = params["skip"], params["limit"]
        assert limit == 6
        offsets.append(skip)
        return _response(200, rows[skip : skip + limit])

    monkeypatch.setattr(cover_letter, "api", api)
    app = AppTest.from_string(
        "from careerhub_frontend.views.cover_letter import _render_saved_letter_history\n_render_saved_letter_history()"
    ).run()

    assert not app.exception
    assert len(app.text_area) == 5
    next(button for button in app.button if button.label == "Next").click().run()
    assert not app.exception
    assert len(app.text_area) == 1
    assert app.text_area(key="hist_letter-5").value == "Saved text"
    assert offsets == [0, 5]

    rows.pop()
    app.run()
    assert not app.exception
    assert offsets[-2:] == [5, 0]
    assert len(app.text_area) == 5
    assert not any(button.label == "Next" for button in app.button)


def test_saved_letter_history_distinguishes_errors_from_an_empty_list(monkeypatch):
    api = Mock(side_effect=[_response(503), requests.ConnectionError, _response(200, [])])
    monkeypatch.setattr(cover_letter, "api", api)
    app = AppTest.from_string(
        "from careerhub_frontend.views.cover_letter import _render_saved_letter_history\n_render_saved_letter_history()"
    ).run()

    for _ in range(2):
        assert not app.exception
        assert any("Could not load saved cover letters" in error.value for error in app.error)
        assert not any("No cover letters generated" in info.value for info in app.info)
        next(button for button in app.button if button.label == "Retry saved letters").click().run()

    assert not app.exception
    assert not app.error
    assert any("No cover letters generated" in info.value for info in app.info)


def test_unfinished_revision_is_safe_after_reload_and_timeout(monkeypatch):
    revision = {
        "id": "revision",
        "version_number": 1,
        "generated_text": "",
        "created_at": datetime.now(UTC).isoformat(),
        "user_command": "Make it shorter",
    }
    monkeypatch.setattr(cover_letter, "api", Mock(return_value=_response(200, [revision])))
    page = """from careerhub_frontend.views.cover_letter import _render_revision_history
_render_revision_history("letter")"""
    pending = AppTest.from_string(page).run()

    assert not pending.exception
    assert pending.session_state["refine_polling"] == "letter"
    assert not pending.text_area
    assert not pending.button

    revision["created_at"] = (datetime.now(UTC) - timedelta(minutes=3)).isoformat()
    reloaded = AppTest.from_string(page).run()
    assert not reloaded.exception
    assert any("No completed draft yet" in warning.value for warning in reloaded.warning)
    assert not reloaded.text_area
    assert not reloaded.button

    revision["generated_text"] = "A finished draft with no QA score"
    reloaded.run()
    assert not reloaded.exception
    assert reloaded.text_area(key="rev_text_revision").value == revision["generated_text"]
    assert reloaded.button(key="activate_rev_revision")


def test_uncertain_refinement_retries_with_the_same_request_id(monkeypatch):
    api = Mock(side_effect=[requests.Timeout, _response(202)])
    monkeypatch.setattr(cover_letter, "api", api)
    app = AppTest.from_string(
        """import streamlit as st
from careerhub_frontend.views.cover_letter import _submit_refine
if st.button("Refine"):
    _submit_refine("letter", "Make it shorter", 1)
"""
    ).run()

    app.button[0].click().run()
    assert any("Could not confirm" in error.value for error in app.error)
    app.button[0].click().run()
    assert not app.exception
    first, retry = [call.kwargs["json"] for call in api.call_args_list]
    assert first == retry
    assert UUID(first["request_id"])
