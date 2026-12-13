"""Tests for the RAG search endpoint."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlmodel import Session, SQLModel, create_engine

# rag_search imports retrieve_context lazily inside the handler, so patch the
# definition site rather than the endpoint module.
_RETRIEVE_PATCH = "app.services.embedding_service.retrieve_context"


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
