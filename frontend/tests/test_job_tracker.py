"""Exercise the tracker interactions with a local Streamlit runner."""

from unittest.mock import Mock

import pytest
import requests
from streamlit.testing.v1 import AppTest

from careerhub_frontend.views import job_tracker


def _response(status, body=None):
    return Mock(status_code=status, json=Mock(return_value=body))


def _tracker():
    return AppTest.from_string(
        "from careerhub_frontend.views.job_tracker import page_job_tracker\npage_job_tracker()"
    ).run()


def test_tracker_can_page_through_results_and_reset_after_delete_or_filter(monkeypatch):
    rows = [
        {"id": str(i), "company": "Example", "role": f"Role {i}", "status": "wishlist"}
        for i in range(21)
    ]

    def tracker_api(method, path, **kwargs):
        if method == "delete":
            assert path == "/jobs/20"
            rows.pop()
            return _response(204)
        if path == "/jobs/stats":
            return _response(200, {"total": len(rows), "by_status": {"wishlist": len(rows)}})
        params = kwargs["params"]
        filtered = [job for job in rows if job["status"] == params.get("status_filter", "wishlist")]
        return _response(200, filtered[params["skip"] : params["skip"] + params["limit"]])

    monkeypatch.setattr(job_tracker, "api", tracker_api)
    app = _tracker()
    assert not app.exception
    assert not any(button.key == "del_20" for button in app.button)

    next(button for button in app.button if button.label == "Next").click().run()
    assert not app.exception
    assert app.session_state["tracker_page"] == 1
    assert app.button(key="del_20")

    app.selectbox(key="tracker_filter").select("interview").run()
    assert app.session_state["tracker_page"] == 0
    assert any(info.value == "No applications match this status." for info in app.info)

    app.selectbox(key="tracker_filter").select("All").run()
    next(button for button in app.button if button.label == "Next").click().run()
    app.button(key="del_20").click().run()
    assert not app.exception
    assert app.session_state["tracker_page"] == 0
    assert not any(button.label == "Next" for button in app.button)


def test_tracker_clear_deadline_sends_only_null_deadline(monkeypatch):
    row = {
        "id": "job",
        "company": "Example",
        "role": "Engineer",
        "status": "applied",
        "deadline": "2027-01-15",
    }

    def tracker_api(method, path, **kwargs):
        if method == "patch":
            assert path == "/jobs/job"
            assert kwargs["json"] == {"deadline": None}
            row.update(kwargs["json"])
            return _response(200, row)
        if path == "/jobs/stats":
            return _response(200, {"total": 1, "by_status": {"applied": 1}})
        return _response(200, [row])

    monkeypatch.setattr(job_tracker, "api", tracker_api)
    app = _tracker()
    app.button(key="clear_deadline_job").click().run()
    assert not app.exception
    assert row["deadline"] is None
    assert not any(button.key == "clear_deadline_job" for button in app.button)


def test_tracker_saves_only_changed_details_and_can_clear_notes(monkeypatch):
    row = {
        "id": "job",
        "company": "Example",
        "role": "Engineer",
        "status": "wishlist",
        "deadline": "2027-01-15",
        "notes": "Initial notes",
        "updated_at": "2026-12-14T00:00:00+00:00",
    }
    patches = []

    def tracker_api(method, path, **kwargs):
        if method == "patch":
            assert path == "/jobs/job"
            patches.append(kwargs["json"])
            row.update(kwargs["json"])
            row["updated_at"] = f"2026-12-14T00:00:0{len(patches)}+00:00"
            return _response(200, row)
        if path == "/jobs/stats":
            return _response(200, {"total": 1, "by_status": {"wishlist": 1}})
        return _response(200, [row])

    monkeypatch.setattr(job_tracker, "api", tracker_api)
    app = _tracker()
    next(field for field in app.text_input if field.value == "Example").set_value(" Northwind ")
    next(field for field in app.text_input if field.value == "Engineer").set_value(" Analyst ")
    next(field for field in app.text_area if field.value == "Initial notes").set_value("New notes")
    next(button for button in app.button if button.label == "Save details").click().run()

    assert not app.exception
    assert patches == [{"company": "Northwind", "role": "Analyst", "notes": "New notes"}]
    assert any("Northwind" in card.label and "Analyst" in card.label for card in app.expander)

    next(field for field in app.text_area if field.value == "New notes").set_value("  ")
    next(button for button in app.button if button.label == "Save details").click().run()

    assert not app.exception
    assert patches[-1] == {"notes": None}
    assert row["deadline"] == "2027-01-15"
    assert row["status"] == "wishlist"


def test_tracker_rejects_blank_company_without_sending_patch(monkeypatch):
    row = {"id": "job", "company": "Example", "role": "Engineer", "status": "wishlist"}

    def tracker_api(method, path, **kwargs):
        assert method == "get"
        if path == "/jobs/stats":
            return _response(200, {"total": 1, "by_status": {"wishlist": 1}})
        return _response(200, [row])

    monkeypatch.setattr(job_tracker, "api", tracker_api)
    app = _tracker()
    next(field for field in app.text_input if field.value == "Example").set_value("   ")
    next(button for button in app.button if button.label == "Save details").click().run()

    assert not app.exception
    assert any("Enter a company and role before saving." in error.value for error in app.error)


@pytest.mark.parametrize("transport_error", [False, True])
def test_tracker_read_failure_is_retryable_without_empty_state(monkeypatch, transport_error):
    def tracker_api(method, path, **kwargs):
        if path == "/jobs/stats":
            return _response(200, {"total": 2, "by_status": {"applied": 2}})
        if transport_error:
            raise requests.ConnectionError
        return _response(503)

    monkeypatch.setattr(job_tracker, "api", tracker_api)
    app = _tracker()
    assert not app.exception
    assert any(button.label == "Retry applications" for button in app.button)
    assert not any(button.label == "Open Cover Letter" for button in app.button)
