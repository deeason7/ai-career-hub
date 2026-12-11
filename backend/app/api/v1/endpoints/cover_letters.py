"""Cover letter generation, status polling, and PDF download endpoints."""

import io
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.config import settings
from app.core.db import get_async_session, sync_engine
from app.core.limiter import rate_limit
from app.core.utils import _sanitize_jd_for_prompt, sanitize_text
from app.models.cover_letter import CoverLetter, CoverLetterCreate, CoverLetterRead
from app.models.cover_letter_revision import (
    CoverLetterRevision,
    CoverLetterRevisionCreate,
    CoverLetterRevisionRead,
)
from app.models.resume import Resume
from app.models.user import User
from app.services import audit_logger
from app.services.cover_letter import generate_cover_letter, refine_cover_letter
from app.services.lifecycle import set_cover_letter_expiry
from app.services.pdf_generator import generate_cover_letter_pdf
from app.services.qa_service import HALLUCINATION_THRESHOLD
from app.services.saved_application import index_cover_letter

logger = logging.getLogger(__name__)


router = APIRouter()

# DB status values mapped to task-status names the frontend already understands.
_STATUS_MAP = {
    "processing": "STARTED",
    "pending": "PENDING",
    "success": "SUCCESS",
    "failure": "FAILURE",
}


async def _dispatch_to_n8n(cover_letter_id: str, resume_text: str, job_description: str) -> bool:
    """POST to n8n Cloud webhook to trigger the cover letter workflow.

    Returns True if n8n accepted the request, False if unreachable
    (caller will fall back to local BackgroundTasks).
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                settings.N8N_WEBHOOK_URL,
                json={
                    "cover_letter_id": cover_letter_id,
                    "resume_text": resume_text[:8000],  # Limit payload size
                    "job_description": job_description[:4000],
                    "callback_url": f"{settings.BASE_URL}{settings.API_V1_STR}/webhooks/n8n/cover-letters/{cover_letter_id}/callback",
                },
                headers={"X-Webhook-Secret": settings.N8N_WEBHOOK_SECRET},
            )
            if response.status_code < 300:
                logger.info("Dispatched to n8n: %s", cover_letter_id)
                return True
            logger.warning(
                "n8n returned %d for %s — falling back to local",
                response.status_code,
                cover_letter_id,
            )
    except (httpx.RequestError, httpx.TimeoutException) as exc:
        logger.warning(
            "n8n unreachable for %s (%s) — falling back to local",
            cover_letter_id,
            type(exc).__name__,
        )
    return False


def _run_cover_letter_bg(
    cover_letter_id: str,
    user_id: str,
    resume_text: str,
    job_description: str,
    *,
    resume_id: uuid.UUID,
) -> None:
    """Generate a cover letter, run QA review, and persist the result."""
    from app.services.qa_service import (  # noqa: PLC0415
        HALLUCINATION_THRESHOLD,
        MAX_QA_RETRIES,
        passes_qa,
        review_cover_letter,
    )

    logger.info("Background: generating cover letter %s", cover_letter_id)
    try:
        cover_letter_text = None
        verdict = None
        retries = 0

        for attempt in range(1 + MAX_QA_RETRIES):
            result = generate_cover_letter(
                resume_text, job_description, user_id=uuid.UUID(user_id), resume_id=resume_id
            )
            cover_letter_text = result["cover_letter"]

            try:
                verdict = review_cover_letter(
                    cover_letter=cover_letter_text,
                    resume_text=resume_text,
                    job_description=job_description,
                )
            except Exception as qa_exc:
                logger.warning(
                    "QA review failed for %s (attempt %d): %s",
                    cover_letter_id,
                    attempt + 1,
                    qa_exc,
                )
                verdict = None
                break

            if passes_qa(verdict):
                logger.info(
                    "QA passed for %s on attempt %d (honesty=%d)",
                    cover_letter_id,
                    attempt + 1,
                    verdict.honesty_score,
                )
                break

            retries = attempt + 1
            if retries <= MAX_QA_RETRIES:
                logger.info(
                    "QA below threshold for %s (honesty=%d < %d), regenerating (attempt %d/%d)",
                    cover_letter_id,
                    verdict.honesty_score,
                    HALLUCINATION_THRESHOLD,
                    retries,
                    MAX_QA_RETRIES,
                )

        with Session(sync_engine) as session:
            cl = session.get(CoverLetter, uuid.UUID(cover_letter_id))
            if cl:
                cl.generated_text = cover_letter_text
                cl.status = "success"
                cl.qa_retries = retries

                if verdict:
                    cl.qa_score_honesty = verdict.honesty_score
                    cl.qa_score_tone = verdict.tone_score
                    cl.set_qa_flags(verdict.flags)

                session.add(cl)
                session.commit()
                logger.info(
                    "Cover letter saved: %s (honesty=%s, retries=%d)",
                    cover_letter_id,
                    verdict.honesty_score if verdict else "N/A",
                    retries,
                )
                _create_tracker_entry_bg(
                    user_id=uuid.UUID(user_id),
                    cover_letter_id=uuid.UUID(cover_letter_id),
                    job_description=job_description,
                )
                index_cover_letter(
                    user_id=uuid.UUID(user_id),
                    cover_letter_id=uuid.UUID(cover_letter_id),
                    generated_text=cover_letter_text,
                    job_description=job_description,
                )

    except Exception as exc:
        logger.error("Cover letter background task failed: %s", exc, exc_info=True)
        try:
            with Session(sync_engine) as session:
                cl = session.get(CoverLetter, uuid.UUID(cover_letter_id))
                if cl:
                    cl.status = "failure"
                    session.add(cl)
                    session.commit()
        except Exception as inner_exc:
            logger.error("Failed to persist failure status for %s: %s", cover_letter_id, inner_exc)


def _create_tracker_entry_bg(
    user_id: uuid.UUID,
    cover_letter_id: uuid.UUID,
    job_description: str,
) -> None:
    """Auto-create a JobApplication row in wishlist state after a cover letter is generated.

    Deduplicates by (user_id, company, role) within 7 days.
    Failures are logged and swallowed — must not affect CL generation result.
    """
    from app.models.job_application import JobApplication  # noqa: PLC0415
    from app.services.job_tracker_service import extract_job_metadata  # noqa: PLC0415

    try:
        meta = extract_job_metadata(job_description)
        company = meta["company"]
        role = meta["role"]
        cutoff = datetime.now(UTC) - timedelta(days=7)

        with Session(sync_engine) as session:
            existing = session.exec(
                select(JobApplication).where(
                    JobApplication.user_id == user_id,
                    JobApplication.company == company,
                    JobApplication.role == role,
                    JobApplication.created_at >= cutoff,
                )
            ).first()

            if existing:
                if existing.cover_letter_id is None:
                    existing.cover_letter_id = cover_letter_id
                    session.add(existing)
                    session.commit()
                logger.info(
                    "Tracker dedup hit for user=%s company=%r role=%r — linked CL %s",
                    user_id,
                    company,
                    role,
                    cover_letter_id,
                )
                return

            job_app = JobApplication(
                user_id=user_id,
                company=company,
                role=role,
                status="wishlist",
                source="auto",
                cover_letter_id=cover_letter_id,
            )
            session.add(job_app)
            session.commit()
            logger.info(
                "Auto-created tracker entry for user=%s company=%r role=%r",
                user_id,
                company,
                role,
            )
    except Exception as exc:
        logger.warning("_create_tracker_entry_bg failed (non-fatal): %s", exc)


@router.post("/generate", response_model=CoverLetterRead, status_code=status.HTTP_202_ACCEPTED)
@rate_limit("5/minute")
async def generate_cover_letter_endpoint(
    request: Request,
    payload: CoverLetterCreate,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Dispatch cover letter generation (async, returns 202).

    Uses n8n webhook when configured, falls back to in-process BackgroundTasks.
    """
    if payload.resume_id:
        resume = await session.get(Resume, payload.resume_id)
        if not resume or resume.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    else:
        result = await session.exec(
            select(Resume).where(Resume.user_id == current_user.id, Resume.is_active.is_(True))
        )
        resume = result.first()
        if not resume:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active resume found. Please upload and activate a resume first.",
            )

    task_id = str(uuid.uuid4())
    sanitized_jd = sanitize_text(payload.job_description)
    cover_letter = CoverLetter(
        user_id=current_user.id,
        resume_id=resume.id,
        job_description=sanitized_jd,
        task_id=task_id,
        status="processing",
        started_at=datetime.now(UTC),
    )
    set_cover_letter_expiry(cover_letter)
    session.add(cover_letter)
    await session.commit()
    await session.refresh(cover_letter)

    audit_logger.emit(
        "cover_letter.generate",
        user_id=current_user.id,
        request=request,
        metadata={"cover_letter_id": str(cover_letter.id)},
    )

    dispatched = False
    if settings.N8N_ENABLED:
        dispatched = await _dispatch_to_n8n(
            cover_letter_id=str(cover_letter.id),
            resume_text=resume.raw_text,
            job_description=_sanitize_jd_for_prompt(sanitized_jd),
        )

    if not dispatched:
        background_tasks.add_task(
            _run_cover_letter_bg,
            str(cover_letter.id),
            str(current_user.id),
            resume.raw_text,
            sanitized_jd,
            resume_id=resume.id,
        )

    return cover_letter


@router.get("/", response_model=list[CoverLetterRead])
async def list_cover_letters(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    """Return generated cover letters for the current user. Paginated (default 20)."""
    result = await session.exec(
        select(CoverLetter)
        .where(CoverLetter.user_id == current_user.id)
        .order_by(CoverLetter.created_at.desc(), CoverLetter.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.all()


@router.get("/task/{task_id}")
async def poll_task_status(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Poll cover letter generation status by task_id — reads from DB, no Celery."""
    result = await session.exec(
        select(CoverLetter).where(
            CoverLetter.task_id == task_id,
            CoverLetter.user_id == current_user.id,
        )
    )
    cl = result.first()
    if not cl:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown or expired task.",
        )

    response = {
        "task_id": task_id,
        "status": _STATUS_MAP.get(cl.status, "PENDING"),
        "result": cl.generated_text if cl.status == "success" else None,
    }

    # Include QA data when available — frontend can display scores and warnings
    if cl.status == "success" and cl.qa_score_honesty is not None:
        response["qa"] = {
            "honesty_score": cl.qa_score_honesty,
            "tone_score": cl.qa_score_tone,
            "flags": cl.get_qa_flags(),
            "retries": cl.qa_retries,
            "passed": cl.qa_score_honesty >= HALLUCINATION_THRESHOLD,
        }

    return response


@router.get("/{cover_letter_id}", response_model=CoverLetterRead)
async def get_cover_letter(
    cover_letter_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Return a specific cover letter record."""
    cl = await session.get(CoverLetter, cover_letter_id)
    if not cl or cl.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover letter not found.")
    return cl


@router.get("/{cover_letter_id}/pdf")
async def download_cover_letter_pdf(
    cover_letter_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> StreamingResponse:
    """Stream a professionally formatted PDF of the cover letter."""
    cl = await session.get(CoverLetter, cover_letter_id)
    if not cl or cl.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover letter not found.")
    if not cl.generated_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cover letter has not been generated yet.",
        )

    user_name = current_user.full_name or ""
    pdf_bytes = generate_cover_letter_pdf(cl.generated_text, user_name=user_name)

    filename = f"cover_letter_{str(cover_letter_id)[:8]}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _run_refine_bg(
    revision_id: str,
    cover_letter_id: str,
    original_text: str,
    resume_text: str,
    job_description: str,
    user_command: str,
) -> None:
    from app.services.qa_service import review_cover_letter  # noqa: PLC0415

    logger.info("Background: refining cover letter %s (revision %s)", cover_letter_id, revision_id)
    try:
        result = refine_cover_letter(original_text, resume_text, job_description, user_command)
        refined_text = result["cover_letter"].strip()
        if not refined_text:
            raise ValueError("Refinement produced no text")

        try:
            verdict = review_cover_letter(
                cover_letter=refined_text,
                resume_text=resume_text,
                job_description=job_description,
            )
        except Exception as exc:
            logger.warning("QA review failed for revision %s: %s", revision_id, exc)
            verdict = None

        with Session(sync_engine) as session:
            rev = session.get(CoverLetterRevision, uuid.UUID(revision_id))
            if rev:
                rev.generated_text = refined_text
                if verdict:
                    rev.qa_score_honesty = verdict.honesty_score
                    rev.qa_score_tone = verdict.tone_score
                    rev.set_qa_flags(verdict.flags)
                session.add(rev)
                session.commit()
    except Exception as exc:
        logger.error(
            "Refine background task failed for revision %s: %s", revision_id, exc, exc_info=True
        )


@router.post(
    "/{cover_letter_id}/refine",
    response_model=CoverLetterRevisionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
@rate_limit("5/minute")
async def refine_cover_letter_endpoint(
    request: Request,
    cover_letter_id: uuid.UUID,
    payload: CoverLetterRevisionCreate,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Queue a targeted refinement of an existing cover letter. Returns the new revision (202)."""
    cl = await session.get(CoverLetter, cover_letter_id)
    if not cl or cl.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover letter not found.")
    if not cl.generated_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cover letter has not been generated yet.",
        )

    resume = await session.get(Resume, cl.resume_id)
    if not resume:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")

    # Branching: refine from a chosen revision's text instead of the active letter.
    base_text = cl.generated_text
    parent_id: uuid.UUID | None = None
    if payload.base_version is not None:
        base_result = await session.exec(
            select(CoverLetterRevision).where(
                CoverLetterRevision.cover_letter_id == cover_letter_id,
                CoverLetterRevision.version_number == payload.base_version,
            )
        )
        base_rev = base_result.first()
        if not base_rev:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Base revision not found."
            )
        if not base_rev.generated_text.strip():
            raise HTTPException(status_code=409, detail="Base revision has no completed draft.")
        base_text = base_rev.generated_text
        parent_id = base_rev.id

    # Lock the parent row so concurrent refines serialize — otherwise two requests can
    # read the same max version and assign a duplicate version_number.
    from sqlalchemy import func  # noqa: PLC0415

    conn = await session.connection()
    locked = await conn.execute(
        select(CoverLetter.id).where(CoverLetter.id == cover_letter_id).with_for_update()
    )
    if locked.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Cover letter not found.")
    command = sanitize_text(payload.command)
    revision_id = (
        uuid.uuid5(cover_letter_id, f"refinement:{payload.request_id}")
        if payload.request_id is not None
        else uuid.uuid4()
    )
    if payload.request_id is not None:
        existing = await session.get(CoverLetterRevision, revision_id)
        if existing:
            if existing.user_command != command or existing.parent_revision_id != parent_id:
                raise HTTPException(status_code=409, detail="Request ID already used.")
            return existing
    max_result = await conn.execute(
        select(func.max(CoverLetterRevision.version_number)).where(
            CoverLetterRevision.cover_letter_id == cover_letter_id
        )
    )
    next_version = (max_result.scalar_one() or 0) + 1

    revision = CoverLetterRevision(
        id=revision_id,
        cover_letter_id=cover_letter_id,
        version_number=next_version,
        parent_revision_id=parent_id,
        generated_text="",
        user_command=command,
    )
    session.add(revision)
    await session.commit()
    await session.refresh(revision)

    background_tasks.add_task(
        _run_refine_bg,
        str(revision.id),
        str(cover_letter_id),
        base_text,
        resume.raw_text,
        cl.job_description,
        command,
    )
    return revision


@router.get("/{cover_letter_id}/revisions", response_model=list[CoverLetterRevisionRead])
async def list_revisions(
    cover_letter_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """List all refinement revisions for a cover letter, newest first."""
    cl = await session.get(CoverLetter, cover_letter_id)
    if not cl or cl.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover letter not found.")

    result = await session.exec(
        select(CoverLetterRevision)
        .where(CoverLetterRevision.cover_letter_id == cover_letter_id)
        .order_by(CoverLetterRevision.version_number.desc())
    )
    return result.all()


@router.post(
    "/{cover_letter_id}/revisions/{version_number}/activate",
    response_model=CoverLetterRead,
)
async def activate_revision(
    cover_letter_id: uuid.UUID,
    version_number: int,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Promote a revision to the canonical cover letter text."""
    cl = await session.get(CoverLetter, cover_letter_id)
    if not cl or cl.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover letter not found.")

    result = await session.exec(
        select(CoverLetterRevision).where(
            CoverLetterRevision.cover_letter_id == cover_letter_id,
            CoverLetterRevision.version_number == version_number,
        )
    )
    revision = result.first()
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found.")
    if not revision.generated_text.strip():
        raise HTTPException(status_code=409, detail="Revision has no completed draft.")

    cl.generated_text = revision.generated_text
    cl.qa_score_honesty = revision.qa_score_honesty
    cl.qa_score_tone = revision.qa_score_tone
    cl.qa_flags = revision.qa_flags
    cl.qa_retries = 0
    session.add(cl)
    await session.commit()
    await session.refresh(cl)
    return cl
