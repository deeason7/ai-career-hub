"""Tests for the RAG search endpoint."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlmodel import Session, SQLModel, create_engine

# rag_search imports retrieve_context lazily inside the handler, so patch the
# definition site rather than the endpoint module.
_RETRIEVE_PATCH = "app.services.embedding_service.retrieve_context"
_STATS_PATCH = "app.services.embedding_service.get_embedding_stats"
_INDEX_PATCH = "app.api.v1.endpoints.rag.index_document_embeddings"


@pytest.mark.asyncio
async def test_rag_search_requires_auth(client: AsyncClient):
    resp = await client.post("/api/v1/rag/search", json={"query": "python"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_rag_search_rejects_empty_query(client: AsyncClient, auth_headers: dict):
    resp = await client.post("/api/v1/rag/search", json={"query": "   "}, headers=auth_headers)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_rag_search_returns_owned_results_only(
    client: AsyncClient, auth_headers: dict, active_resume: str
):
    fake = [
        {
            "chunk_text": "Python developer",
            "source_type": "resume",
            "source_id": active_resume,
            "chunk_index": 0,
            "distance": 0.12,
        },
        {
            "chunk_text": "Removed document",
            "source_type": "resume",
            "source_id": "abc123",
            "chunk_index": 0,
            "distance": 0.15,
        },
    ]
    with patch(_RETRIEVE_PATCH, return_value=fake) as retrieve:
        resp = await client.post(
            "/api/v1/rag/search",
            json={"query": "python", "top_k": 3},
            headers=auth_headers,
        )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["source_type"] == "resume"
    assert data[0]["source_id"] == active_resume
    assert retrieve.call_args.kwargs["owned_sources"]["resume"] == {active_resume}


@pytest.mark.asyncio
async def test_resume_index_counts_only_the_selected_resume(
    client: AsyncClient, auth_headers: dict, active_resume: str
):
    state_url = f"/api/v1/rag/resumes/{active_resume}/status"
    with patch(_STATS_PATCH, return_value={"total_chunks": 3}) as stats:
        response = await client.get(state_url, headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"state": "indexed", "chunks": 3}
    assert stats.call_args.kwargs["owned_sources"] == {"resume": {active_resume}}

    with patch(_STATS_PATCH, side_effect=[{"total_chunks": 0}, OSError]):
        missing = await client.get(state_url, headers=auth_headers)
        unavailable = await client.get(state_url, headers=auth_headers)
    assert missing.json() == {"state": "missing", "chunks": 0}
    assert unavailable.status_code == 503


@pytest.mark.asyncio
async def test_resume_reindex_targets_the_selected_resume(
    client: AsyncClient, auth_headers: dict, active_resume: str
):
    from app.api.v1.endpoints import rag
    from app.models import Resume

    user = await client.get("/api/v1/auth/me", headers=auth_headers)
    with patch(_INDEX_PATCH, return_value=4) as index:
        response = await client.post(
            f"/api/v1/rag/resumes/{active_resume}/reindex", headers=auth_headers
        )
    assert response.status_code == 200
    assert response.json() == {"state": "indexed", "chunks": 4}
    index.assert_called_once_with(
        rag.sync_engine,
        Resume,
        UUID(user.json()["id"]),
        UUID(active_resume),
        {"resume": "Experienced Python engineer with 5 years building APIs."},
    )


@pytest.mark.asyncio
async def test_expired_and_foreign_resumes_do_not_hit_vector_store(
    client: AsyncClient, auth_headers: dict
):
    from app.core.db import sync_engine
    from app.models import Resume, User

    profile = await client.get("/api/v1/auth/me", headers=auth_headers)
    other = User(email=f"{uuid4()}@example.com", hashed_password="unused")
    expired = Resume(
        user_id=UUID(profile.json()["id"]),
        name="Expired sample",
        original_filename="expired.txt",
        raw_text="Python",
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    foreign = Resume(
        user_id=other.id, name="Another sample", original_filename="another.txt", raw_text="SQL"
    )
    with Session(sync_engine, expire_on_commit=False) as session:
        session.add(other)
        session.flush()
        session.add_all([expired, foreign])
        session.commit()

    with patch(_STATS_PATCH) as stats, patch(_INDEX_PATCH) as index:
        for method, action in (("GET", "status"), ("POST", "reindex")):
            gone = await client.request(
                method, f"/api/v1/rag/resumes/{expired.id}/{action}", headers=auth_headers
            )
            hidden = await client.request(
                method, f"/api/v1/rag/resumes/{foreign.id}/{action}", headers=auth_headers
            )
            assert gone.json() == {"state": "expired", "chunks": 0}
            assert hidden.status_code == 404
    stats.assert_not_called()
    index.assert_not_called()


def test_reindex_reloads_owned_documents_and_cleans_a_concurrent_removal(monkeypatch):
    from app.api.v1.endpoints import rag
    from app.models import CoverLetter, Resume, User

    engine = create_engine("sqlite://")
    try:
        SQLModel.metadata.create_all(engine)
        owner = User(email="rag-owner@example.com", hashed_password="unused")
        other = User(email="rag-other@example.com", hashed_password="unused")
        current = Resume(
            user_id=owner.id, name="Current", original_filename="current.txt", raw_text="Python"
        )
        expired = Resume(
            user_id=owner.id,
            name="Expired",
            original_filename="expired.txt",
            raw_text="Old résumé",
            expires_at=datetime.now(UTC) - timedelta(days=1),
        )
        foreign = Resume(
            user_id=other.id, name="Foreign", original_filename="foreign.txt", raw_text="Other"
        )
        letter = CoverLetter(
            user_id=owner.id,
            resume_id=current.id,
            job_description="Active job",
            generated_text="Active draft",
        )
        expired_resume_letter = CoverLetter(
            user_id=owner.id, resume_id=expired.id, job_description="Expired job"
        )
        with Session(engine, expire_on_commit=False) as session:
            session.add_all(
                [owner, other, current, expired, foreign, letter, expired_resume_letter]
            )
            session.commit()

        def index(user_id, docs):
            assert user_id == owner.id
            assert {(doc["source_type"], doc["source_id"]) for doc in docs} == {
                ("resume", current.id),
                ("cover_letter", letter.id),
                ("job_description", letter.id),
            }
            with Session(engine) as session:
                session.delete(session.get(CoverLetter, letter.id))
                session.commit()
            return {"total_chunks": 3, "documents_processed": 3}

        monkeypatch.setattr(rag, "sync_engine", engine)
        with (
            patch("app.services.embedding_service.reindex_all_documents", side_effect=index) as run,
            patch("app.api.v1.endpoints.rag.delete_document_embeddings") as cleanup,
        ):
            rag._reindex_bg(owner.id)
        run.assert_called_once()
        cleanup.assert_called_once_with(owner.id, {letter.id})
    finally:
        engine.dispose()
