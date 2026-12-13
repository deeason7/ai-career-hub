"""Document lifecycle: 15-day TTL for resumes (except newest) and cover letters."""

import logging
import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.models.cover_letter import CoverLetter
from app.models.resume import Resume

logger = logging.getLogger(__name__)

LIFECYCLE_DAYS = 15
# A cover letter still "processing" after this long was orphaned mid-generation
# (deploy/restart or EC2 sleep) — the reaper fails it so clients stop polling forever.
MAX_PROCESSING_MINUTES = 15


def set_resume_expiry(resume, existing_count: int) -> None:
    """Mark resume permanent if it is the user's first; otherwise set a 15-day expiry."""
    if existing_count == 0:
        resume.is_permanent = True
        resume.expires_at = None
    else:
        resume.is_permanent = False
        resume.expires_at = datetime.now(UTC) + timedelta(days=LIFECYCLE_DAYS)


def promote_to_permanent(resume_id, user_id, engine) -> bool:
    """Mark a resume as permanent and clear its expiry.

    Returns True if the resume was found and updated.
    """
    with Session(engine) as session:
        resume = session.get(Resume, resume_id)
        if not resume or resume.user_id != user_id:
            return False
        resume.is_permanent = True
        resume.expires_at = None
        session.add(resume)
        session.commit()
    return True


def set_cover_letter_expiry(cover_letter) -> None:
    """Set a 15-day expiry on a newly created cover letter."""
    cover_letter.expires_at = datetime.now(UTC) + timedelta(days=LIFECYCLE_DAYS)


def current_resume_filter(user_id: uuid.UUID, cutoff: datetime):
    return (Resume.user_id == user_id) & (
        Resume.is_permanent.is_(True) | Resume.expires_at.is_(None) | (Resume.expires_at > cutoff)
    )


def current_cover_letter_filter(user_id: uuid.UUID, cutoff: datetime):
    return (
        (CoverLetter.user_id == user_id)
        & (CoverLetter.expires_at.is_(None) | (CoverLetter.expires_at > cutoff))
        & CoverLetter.resume_id.in_(select(Resume.id).where(current_resume_filter(user_id, cutoff)))
    )


def delete_document_embeddings(user_id: uuid.UUID, source_ids: Iterable[uuid.UUID]) -> None:
    """Remove all indexed document types for each source after SQL deletion."""
    from app.services.embedding_service import delete_embeddings  # noqa: PLC0415

    for source_id in source_ids:
        try:
            delete_embeddings(user_id, source_id)
        except Exception as exc:
            logger.warning("Document vector cleanup failed: %s", type(exc).__name__)


def _source_is_current(
    engine: Engine,
    source_model: type[Resume] | type[CoverLetter],
    user_id: uuid.UUID,
    source_id: uuid.UUID,
) -> bool:
    cutoff = datetime.now(UTC)
    current_filter = (
        current_resume_filter if source_model is Resume else current_cover_letter_filter
    )
    with Session(engine) as session:
        source = session.exec(
            select(source_model.id).where(
                source_model.id == source_id, current_filter(user_id, cutoff)
            )
        ).first()
        return source is not None


def index_document_embeddings(
    engine: Engine,
    source_model: type[Resume] | type[CoverLetter],
    user_id: uuid.UUID,
    source_id: uuid.UUID,
    texts: Mapping[str, str],
) -> int:
    """Index a current source and clear vectors if it is removed during indexing."""
    if not _source_is_current(engine, source_model, user_id, source_id):
        return 0

    from app.services.embedding_service import embed_document  # noqa: PLC0415

    try:
        return sum(
            embed_document(user_id, source_type, source_id, text)
            for source_type, text in texts.items()
        )
    finally:
        if not _source_is_current(engine, source_model, user_id, source_id):
            delete_document_embeddings(user_id, (source_id,))


def run_lifecycle_cleanup(engine) -> dict:
    """Delete expired resumes and cover letters. Returns counts of deleted rows."""
    now = datetime.now(UTC)
    deleted_resumes = 0
    deleted_cover_letters = 0
    sources_by_owner: dict[uuid.UUID, set[uuid.UUID]] = {}

    with Session(engine) as session:
        expired_resumes = session.exec(
            select(Resume)
            .where(
                Resume.is_permanent.is_(False),
                Resume.expires_at <= now,
            )
            .with_for_update()
        ).all()
        resume_ids = {resume.id for resume in expired_resumes}
        removed_letters = session.exec(
            select(CoverLetter).where(
                (CoverLetter.expires_at <= now) | CoverLetter.resume_id.in_(resume_ids)
            )
        ).all()
        for letter in removed_letters:
            sources_by_owner.setdefault(letter.user_id, set()).add(letter.id)
            if letter.resume_id not in resume_ids:
                session.delete(letter)
                deleted_cover_letters += 1
        for resume in expired_resumes:
            sources_by_owner.setdefault(resume.user_id, set()).add(resume.id)
            session.delete(resume)
            deleted_resumes += 1

        session.commit()

    for user_id, source_ids in sources_by_owner.items():
        delete_document_embeddings(user_id, source_ids)

    logger.info(
        "Lifecycle cleanup complete: %d resume(s), %d cover letter(s) deleted.",
        deleted_resumes,
        deleted_cover_letters,
    )
    return {"deleted_resumes": deleted_resumes, "deleted_cover_letters": deleted_cover_letters}


def reap_stuck_cover_letters(engine, max_age_minutes: int = MAX_PROCESSING_MINUTES) -> int:
    """Fail cover letters stuck in 'processing' past the cutoff. Returns the count reaped."""
    cutoff = datetime.now(UTC) - timedelta(minutes=max_age_minutes)
    reaped = 0

    with Session(engine) as session:
        stuck = session.exec(
            select(CoverLetter).where(
                CoverLetter.status == "processing",
                CoverLetter.started_at < cutoff,
            )
        ).all()
        for cl in stuck:
            cl.status = "failure"
            session.add(cl)
            reaped += 1
        session.commit()

    if reaped:
        logger.info("Reaped %d cover letter(s) stuck in processing.", reaped)
    return reaped
