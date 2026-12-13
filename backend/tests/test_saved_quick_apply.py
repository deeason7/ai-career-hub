"""Keep Quick Apply saves atomic and idempotent through both API paths."""

import uuid
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.api.v1.endpoints import agent
from app.models import CoverLetter, JobApplication, Resume, User
from app.services import saved_application
from app.services.llm_schemas import QAVerdict
from app.services.saved_application import ApplicationRequest, complete_application

_URL = "https://example.com/jobs/backend"
_RESUME = "Built a metrics pipeline with Python."
_DRAFT = "I built a metrics pipeline with Python and can help your platform team."
_POSTING = "Backend Engineer\nBuild and maintain data pipelines."


def _result(status="completed", draft=_DRAFT):
    return {
        "status": status,
        "steps": [],
        "summary": {"company": "Example Inc", "role": "Backend Engineer", "ats_score": 81.2},
        "full_results": {
            "job_description": _POSTING,
            "cover_letter": {"cover_letter": draft},
        },
        "errors": [] if status == "completed" else ["Interview questions unavailable"],
        "total_duration_ms": 12,
    }


@pytest.fixture
def application_db(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(engine)
    user = User(email="sample@example.com", hashed_password="unused")
    resume = Resume(
        user_id=user.id, name="Resume", original_filename="resume.txt", raw_text=_RESUME
    )
    with Session(engine, expire_on_commit=False) as session:
        session.add(user)
        session.add(resume)
        session.commit()
    monkeypatch.setattr(saved_application, "sync_engine", engine)
    monkeypatch.setattr(
        saved_application,
        "review_cover_letter",
        Mock(
            return_value=QAVerdict(
                honesty_score=9, tone_score=8, reasoning="Supported by the résumé."
            )
        ),
    )
    monkeypatch.setattr(saved_application, "index_cover_letter", Mock())
    yield engine, user, resume
    engine.dispose()


def _request(user, resume):
    return ApplicationRequest(user.id, resume.id, _URL, uuid.uuid4())


def test_persists_the_draft_posting_tracker_and_qa(application_db):
    engine, user, resume = application_db
    request = _request(user, resume)
    output = complete_application(request, _result("partial"), resume.raw_text)
    assert output["status"] == "partial"
    assert output["application"] == request.ids()

    with Session(engine) as session:
        letter = session.get(CoverLetter, request.cover_letter_id)
        tracker = session.get(JobApplication, request.application_id)
        assert letter.generated_text == _DRAFT
        assert letter.job_description == _POSTING
        assert letter.ats_score == 81.2
        assert letter.resume_id == resume.id and letter.user_id == user.id
        assert letter.qa_score_honesty == 9 and letter.expires_at is not None
        assert tracker.user_id == user.id and tracker.cover_letter_id == letter.id
        assert (tracker.company, tracker.role) == ("Example Inc", "Backend Engineer")
        assert (tracker.job_url, tracker.status, tracker.source) == (
            _URL,
            "wishlist",
            "quick_apply",
        )


def test_failed_tracker_insert_rolls_back_the_letter(application_db):
    engine, user, resume = application_db
    request = _request(user, resume)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TRIGGER reject_tracker BEFORE INSERT ON job_applications "
                "BEGIN SELECT RAISE(ABORT, 'test persistence failure'); END"
            )
        )
    output = complete_application(request, _result(), resume.raw_text)
    assert "application" not in output
    assert output["save_error"] == "The application could not be saved. Retry Quick Apply."
    with Session(engine) as session:
        assert session.get(CoverLetter, request.cover_letter_id) is None
        assert session.get(JobApplication, request.application_id) is None
    saved_application.index_cover_letter.assert_not_called()


def test_missing_draft_and_wrong_owner_leave_no_records(application_db):
    engine, user, resume = application_db
    request = _request(user, resume)
    assert "application" not in complete_application(request, _result(draft=" "), _RESUME)
    saved_application.review_cover_letter.assert_not_called()

    other = User(email="other@example.com", hashed_password="unused")
    foreign_request = replace(request, user_id=other.id)
    with Session(engine) as session:
        session.add(other)
        session.commit()
    denied = complete_application(foreign_request, _result(), _RESUME)
    assert denied["save_error"] == "The selected résumé is no longer available."
    with Session(engine) as session:
        assert session.get(CoverLetter, foreign_request.cover_letter_id) is None


def test_retry_reuses_the_saved_pair_without_overwriting_edits(application_db):
    engine, user, resume = application_db
    request = _request(user, resume)
    saved = complete_application(request, _result(), _RESUME)
    replay = complete_application(request, _result(draft="Different generated text"), _RESUME)
    assert replay["status"] == "saved"
    assert saved["application"] == replay["application"]
    assert replay["full_results"]["cover_letter"]["cover_letter"] == _DRAFT
    saved_application.index_cover_letter.assert_called_once()

    with Session(engine) as session:
        tracker = session.get(JobApplication, request.application_id)
        tracker.job_url = "https://example.com/roles/corrected"
        session.add(tracker)
        session.commit()
    assert complete_application(request, _result(), _RESUME)["application"] == request.ids()
    changed = replace(request, job_url="https://example.com/jobs/other")
    assert "save_error" in complete_application(changed, _result(), _RESUME)


@pytest.mark.asyncio
@pytest.mark.parametrize("queued", [False, True])
async def test_analyze_saves_and_replays_in_both_modes(application_db, monkeypatch, queued):
    from app.services import agent_graph

    engine, user, resume = application_db
    run = Mock(return_value=_result())
    monkeypatch.setattr(agent_graph, "run_agent", run)
    monkeypatch.setattr(
        agent.task_state, "create", AsyncMock(return_value="task" if queued else None)
    )
    monkeypatch.setattr(agent.task_state, "set_status_sync", Mock())
    store_result = Mock()
    monkeypatch.setattr(agent.task_state, "set_result_sync", store_result)
    monkeypatch.setattr(
        agent.task_state,
        "get",
        AsyncMock(
            side_effect=lambda _: {
                "kind": "agent",
                "user_id": str(user.id),
                "status": "SUCCESS",
                "steps": {},
                "result": store_result.call_args.args[1],
            }
        ),
    )

    async def session_dependency():
        with Session(engine) as session:

            async def execute(statement):
                return session.exec(statement)

            yield Mock(exec=execute, rollback=AsyncMock(side_effect=session.rollback))

    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.get_current_user] = lambda: user
    app.dependency_overrides[agent.get_async_session] = session_dependency
    payload = {
        "job_url": _URL,
        "resume_id": str(resume.id),
        "save_application": True,
        "request_id": str(uuid.uuid4()),
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        foreign_user = User(email="other@example.com", hashed_password="unused")
        foreign_resume = Resume(
            user_id=foreign_user.id,
            name="Other résumé",
            original_filename="other.txt",
            raw_text="Managed a different project in Go.",
        )
        with Session(engine, expire_on_commit=False) as session:
            session.add(foreign_user)
            session.add(foreign_resume)
            session.commit()
        foreign = await client.post(
            "/analyze", json={**payload, "resume_id": str(foreign_resume.id)}
        )
        assert foreign.status_code == 404
        run.assert_not_called()

        response = await client.post("/analyze", json=payload)
        assert response.status_code == (202 if queued else 200)
        if queued:
            poll = await client.get("/task/task")
            assert poll.status_code == 200
            result = poll.json()["result"]
        else:
            result = response.json()
        assert result["status"] == "completed" and result["application"]

        replay = await client.post("/analyze", json=payload)
        assert replay.status_code == 200
        assert replay.json()["status"] == "saved"
        assert replay.json()["application"] == result["application"]
        conflict = await client.post("/analyze", json={**payload, "job_url": _URL + "-other"})
        assert conflict.status_code == 409

        with Session(engine) as session:
            saved_ids = result["application"]
            tracker = session.get(JobApplication, uuid.UUID(saved_ids["application_id"]))
            if queued:
                # Simulate letter expiry with the tracker FK's ON DELETE SET NULL.
                tracker.cover_letter_id = None
                session.delete(session.get(CoverLetter, uuid.UUID(saved_ids["cover_letter_id"])))
            else:
                session.delete(tracker)
            session.commit()
        deleted = await client.post("/analyze", json=payload)
        assert deleted.status_code == 409
    run.assert_called_once()


@pytest.mark.asyncio
async def test_analyze_defaults_to_a_transient_result(application_db, monkeypatch):
    from app.services import agent_graph

    engine, user, resume = application_db
    run = Mock(return_value=_result())
    monkeypatch.setattr(agent_graph, "run_agent", run)
    monkeypatch.setattr(agent.task_state, "create", AsyncMock(return_value=None))
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.get_current_user] = lambda: user
    app.dependency_overrides[agent.get_async_session] = lambda: Mock(
        exec=AsyncMock(return_value=Mock(first=Mock(return_value=resume)))
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/analyze", json={"job_url": _URL, "resume_id": str(resume.id)}
        )

    assert response.status_code == 200
    assert response.json() == _result()
    saved_application.review_cover_letter.assert_not_called()
    saved_application.index_cover_letter.assert_not_called()


def test_saved_analysis_requires_a_stable_request_id():
    from pydantic import ValidationError

    payload = {"job_url": _URL, "resume_id": uuid.uuid4()}
    assert not agent.AgentRequest(**payload).save_application
    with pytest.raises(ValidationError, match="request_id is required"):
        agent.AgentRequest(**payload, save_application=True)
