"""RAG management endpoints: stats, semantic search, and reindex."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_async_session, sync_engine
from app.core.limiter import rate_limit
from app.models.cover_letter import CoverLetter
from app.models.resume import Resume
from app.models.user import User
from app.services.lifecycle import (
    current_cover_letter_filter,
    current_resume_filter,
    delete_document_embeddings,
    index_document_embeddings,
)

router = APIRouter()
logger = logging.getLogger(__name__)


class RAGSearchRequest(BaseModel):
    query: str = Field(..., max_length=2000)
    top_k: int = Field(default=6, ge=1, le=20)
    source_types: list[str] | None = None


class RAGSearchResult(BaseModel):
    chunk_text: str
    source_type: str
    source_id: str
    chunk_index: int
    distance: float


class ResumeIndexStatus(BaseModel):
    state: Literal["indexed", "missing", "no_text", "expired"]
    chunks: int = 0


async def _owned_resume_for_index(
    session: AsyncSession, user_id: uuid.UUID, resume_id: uuid.UUID
) -> tuple[str, bool]:
    row = (
        await session.exec(
            select(Resume.raw_text, current_resume_filter(user_id, datetime.now(UTC))).where(
                Resume.id == resume_id, Resume.user_id == user_id
            )
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    raw_text, is_current = row
    return raw_text, is_current


@router.get("/resumes/{resume_id}/status")
async def rag_resume_status(
    resume_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> ResumeIndexStatus:
    """Report the current vector index for one owned resume, including older uploads."""
    from app.services.embedding_service import get_embedding_stats  # noqa: PLC0415

    raw_text, is_current = await _owned_resume_for_index(session, current_user.id, resume_id)
    if not is_current:
        return ResumeIndexStatus(state="expired")
    if not raw_text.strip():
        return ResumeIndexStatus(state="no_text")

    try:
        stats = await asyncio.to_thread(
            get_embedding_stats, current_user.id, owned_sources={"resume": {str(resume_id)}}
        )
    except Exception as exc:
        logger.warning("Resume index lookup failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Resume index unavailable."
        ) from exc
    chunks = stats["total_chunks"]
    return ResumeIndexStatus(state="indexed" if chunks else "missing", chunks=chunks)


@router.post("/resumes/{resume_id}/reindex")
@rate_limit("3/minute")
async def rag_resume_reindex(
    request: Request,
    resume_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> ResumeIndexStatus:
    """Rebuild one resume's index. Retries replace the same chunk IDs."""
    user_id = current_user.id
    raw_text, is_current = await _owned_resume_for_index(session, user_id, resume_id)
    if not is_current:
        return ResumeIndexStatus(state="expired")
    if not raw_text.strip():
        return ResumeIndexStatus(state="no_text")
    # The indexing helper uses its own sessions. Release the request's read transaction first.
    await session.rollback()

    try:
        chunks = await asyncio.to_thread(
            index_document_embeddings, sync_engine, Resume, user_id, resume_id, {"resume": raw_text}
        )
    except Exception as exc:
        logger.warning("Resume reindex failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Resume reindex unavailable."
        ) from exc
    _, is_current = await _owned_resume_for_index(session, user_id, resume_id)
    if not is_current:
        return ResumeIndexStatus(state="expired")
    return ResumeIndexStatus(state="indexed" if chunks else "missing", chunks=chunks)


async def _owned_sources(session: AsyncSession, user_id: uuid.UUID) -> dict[str, set[str]]:
    cutoff = datetime.now(UTC)
    resumes = await session.exec(select(Resume.id).where(current_resume_filter(user_id, cutoff)))
    letters = await session.exec(
        select(CoverLetter.id).where(current_cover_letter_filter(user_id, cutoff))
    )
    letter_ids = {str(letter_id) for letter_id in letters.all()}
    return {
        "resume": {str(resume_id) for resume_id in resumes.all()},
        "cover_letter": letter_ids,
        "job_description": letter_ids,
    }


@router.get("/stats")
async def rag_stats(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Return embedding chunk counts for the current user."""
    from app.services.embedding_service import get_embedding_stats  # noqa: PLC0415

    sources = await _owned_sources(session, current_user.id)
    return await asyncio.to_thread(get_embedding_stats, current_user.id, owned_sources=sources)


@router.post("/search", response_model=list[RAGSearchResult])
async def rag_search(
    payload: RAGSearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Semantic search across the user's embedded documents."""
    from app.services.embedding_service import retrieve_context  # noqa: PLC0415

    if not payload.query.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Query must not be empty.",
        )

    sources = await _owned_sources(session, current_user.id)
    results = await asyncio.to_thread(
        retrieve_context,
        user_id=current_user.id,
        query=payload.query,
        top_k=payload.top_k,
        source_types=payload.source_types,
        owned_sources=sources,
    )
    if not results:
        return []
    current_sources = await _owned_sources(session, current_user.id)
    return [
        result
        for result in results
        if result["source_id"] in current_sources.get(result["source_type"], ())
    ]


def _reindex_bg(user_id: uuid.UUID) -> None:
    """Background task: re-embed all user documents."""
    from app.services.embedding_service import reindex_all_documents  # noqa: PLC0415

    try:
        cutoff = datetime.now(UTC)
        with Session(sync_engine) as session:
            resumes = session.exec(
                select(Resume).where(current_resume_filter(user_id, cutoff))
            ).all()
            letters = session.exec(
                select(CoverLetter).where(current_cover_letter_filter(user_id, cutoff))
            ).all()
        documents = _collect_documents(resumes, letters)
        try:
            result = reindex_all_documents(user_id, documents)
        finally:
            # A concurrent deletion may have occurred while vectors were being written.
            cutoff = datetime.now(UTC)
            with Session(sync_engine) as session:
                resume_ids = session.exec(
                    select(Resume.id).where(current_resume_filter(user_id, cutoff))
                )
                letter_ids = session.exec(
                    select(CoverLetter.id).where(current_cover_letter_filter(user_id, cutoff))
                )
                current_ids = set(resume_ids.all()) | set(letter_ids.all())
            written_ids = {doc["source_id"] for doc in documents}
            delete_document_embeddings(user_id, written_ids - current_ids)
        logger.info(
            "Reindex complete for user=%s: %d chunks from %d docs",
            str(user_id)[:8],
            result["total_chunks"],
            result["documents_processed"],
        )
    except Exception as exc:
        logger.error("Reindex failed for user=%s: %s", str(user_id)[:8], exc, exc_info=True)


def _collect_documents(resumes, letters) -> list[dict]:
    documents: list[dict] = []
    for resume in resumes:
        if resume.raw_text:
            documents.append(
                {
                    "source_type": "resume",
                    "source_id": resume.id,
                    "text": resume.raw_text,
                }
            )

    for cl in letters:
        if cl.generated_text:
            documents.append(
                {
                    "source_type": "cover_letter",
                    "source_id": cl.id,
                    "text": cl.generated_text,
                }
            )
        if cl.job_description:
            documents.append(
                {
                    "source_type": "job_description",
                    "source_id": cl.id,
                    "text": cl.job_description,
                }
            )

    return documents


@router.post("/reindex", status_code=status.HTTP_202_ACCEPTED)
async def rag_reindex(
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Queue a reindex of the current user's available documents."""
    cutoff = datetime.now(UTC)
    resumes = await session.exec(
        select(Resume).where(current_resume_filter(current_user.id, cutoff))
    )
    letters = await session.exec(
        select(CoverLetter).where(current_cover_letter_filter(current_user.id, cutoff))
    )
    count = len(_collect_documents(resumes.all(), letters.all()))
    if not count:
        return {"status": "no_documents", "message": "No documents found to reindex."}

    background_tasks.add_task(_reindex_bg, current_user.id)
    return {
        "status": "reindexing",
        "documents_queued": count,
        "message": "Reindex started in background.",
    }
