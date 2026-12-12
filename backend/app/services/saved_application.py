"""Persistence and indexing for saved application material."""

import hashlib
import logging
import uuid
from dataclasses import dataclass

from sqlmodel import Session, and_, or_, select

from app.core.db import sync_engine
from app.core.utils import sanitize_text
from app.models.cover_letter import CoverLetter
from app.models.job_application import JobApplication
from app.models.resume import Resume
from app.models.user import User
from app.services.lifecycle import index_document_embeddings, set_cover_letter_expiry
from app.services.qa_service import review_cover_letter

logger = logging.getLogger(__name__)

_REQUEST_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "ai-career-hub/quick-apply")


class SavedApplicationConflict(Exception):
    """The request identifies an existing application with different inputs or missing records."""


@dataclass(frozen=True)
class ApplicationRequest:
    user_id: uuid.UUID
    resume_id: uuid.UUID
    job_url: str
    request_id: uuid.UUID

    @property
    def cover_letter_id(self) -> uuid.UUID:
        return uuid.uuid5(_REQUEST_NAMESPACE, f"{self.user_id}:{self.request_id}:letter")

    @property
    def application_id(self) -> uuid.UUID:
        return uuid.uuid5(_REQUEST_NAMESPACE, f"{self.user_id}:{self.request_id}:tracker")

    @property
    def fingerprint(self) -> str:
        # The tracker URL may be edited. Keep the original request identity on the letter.
        inputs = f"{self.resume_id}:{self.job_url}".encode()
        return f"quick-apply:{self.request_id}:{hashlib.sha256(inputs).hexdigest()}"

    def ids(self) -> dict[str, str]:
        return {
            "cover_letter_id": str(self.cover_letter_id),
            "application_id": str(self.application_id),
        }


def saved_application_result(
    request: ApplicationRequest,
    letter: CoverLetter | None,
    application: JobApplication | None,
) -> dict | None:
    """Recover the saved draft for a completed request or reject a conflicting reuse."""
    if letter is None and application is None:
        return None
    if (
        letter is None
        or application is None
        or letter.user_id != request.user_id
        or application.user_id != request.user_id
        or application.cover_letter_id != letter.id
    ):
        raise SavedApplicationConflict(
            "The saved application is no longer available. Start a new Quick Apply run."
        )
    if letter.task_id != request.fingerprint:
        raise SavedApplicationConflict("This request ID belongs to a different Quick Apply run.")

    return {
        "status": "saved",
        "steps": [],
        "summary": {
            "company": application.company,
            "role": application.role,
            "ats_score": letter.ats_score,
        },
        "full_results": {
            "job_description": letter.job_description,
            "cover_letter": {"cover_letter": letter.generated_text},
        },
        "errors": [],
        "total_duration_ms": 0,
        "application": request.ids(),
    }


def saved_application_query(request: ApplicationRequest):
    """Read the draft and tracker entry from one database snapshot."""
    return (
        select(CoverLetter, JobApplication)
        .select_from(User)
        .outerjoin(
            CoverLetter,
            and_(CoverLetter.id == request.cover_letter_id, CoverLetter.user_id == User.id),
        )
        .outerjoin(
            JobApplication,
            and_(JobApplication.id == request.application_id, JobApplication.user_id == User.id),
        )
        .where(
            User.id == request.user_id,
            or_(CoverLetter.id.is_not(None), JobApplication.id.is_not(None)),
        )
    )


def complete_application(request: ApplicationRequest, result: dict, resume_text: str) -> dict:
    """Save a generated draft and linked tracker record as a single transaction."""
    full = result["full_results"]
    posting = full.get("job_description") or ""
    posting = sanitize_text(posting, preserve_newlines=True)
    draft = ((full.get("cover_letter") or {}).get("cover_letter") or "").strip()
    if result["status"] not in ("completed", "partial") or not posting or not draft:
        return {**result, "save_error": "No cover letter draft was available to save."}

    try:
        verdict = review_cover_letter(draft, resume_text, posting)
    except Exception as exc:
        logger.warning("Quick Apply letter review unavailable: %s", type(exc).__name__)
        verdict = None

    summary = result["summary"]
    company = sanitize_text(summary.get("company") or "")[:255] or "Unknown Company"
    role = sanitize_text(summary.get("role") or "")[:255] or "Unknown Role"
    try:
        with Session(sync_engine) as session, session.begin():
            # Serialize saves for this account, including retries that changed the résumé.
            owner = session.exec(
                select(User.id).where(User.id == request.user_id).with_for_update()
            )
            if owner.first() is None:
                raise SavedApplicationConflict(
                    "The account for this Quick Apply run is unavailable."
                )

            existing = saved_application_result(
                request,
                session.get(CoverLetter, request.cover_letter_id),
                session.get(JobApplication, request.application_id),
            )
            if existing is not None:
                return existing

            resume = session.get(Resume, request.resume_id)
            if resume is None or resume.user_id != request.user_id:
                raise SavedApplicationConflict("The selected résumé is no longer available.")

            letter = CoverLetter(
                id=request.cover_letter_id,
                user_id=request.user_id,
                resume_id=request.resume_id,
                job_description=posting,
                generated_text=draft,
                ats_score=summary.get("ats_score"),
                task_id=request.fingerprint,
                status="success",
            )
            set_cover_letter_expiry(letter)
            if verdict is not None:
                letter.qa_score_honesty = verdict.honesty_score
                letter.qa_score_tone = verdict.tone_score
                letter.set_qa_flags(verdict.flags)
            session.add(letter)
            session.flush()
            session.add(
                JobApplication(
                    id=request.application_id,
                    user_id=request.user_id,
                    cover_letter_id=request.cover_letter_id,
                    company=company,
                    role=role,
                    job_url=request.job_url,
                    status="wishlist",
                    source="quick_apply",
                )
            )
    except SavedApplicationConflict as exc:
        return {**result, "save_error": str(exc)}
    except Exception as exc:
        logger.warning("Quick Apply save failed: %s", type(exc).__name__)
        return {**result, "save_error": "The application could not be saved. Retry Quick Apply."}

    index_cover_letter(request.user_id, request.cover_letter_id, draft, posting)
    if verdict is None:
        result = {
            **result,
            "status": "partial",
            "errors": result["errors"]
            + ["The draft was saved, but its QA review was unavailable."],
        }
    return {**result, "application": request.ids()}


def index_cover_letter(
    user_id: uuid.UUID,
    cover_letter_id: uuid.UUID,
    generated_text: str,
    job_description: str,
) -> None:
    """Index the generated cover letter and its posting."""
    try:
        index_document_embeddings(
            sync_engine,
            CoverLetter,
            user_id,
            cover_letter_id,
            {"cover_letter": generated_text, "job_description": job_description},
        )
    except Exception as exc:
        logger.warning("Cover letter indexing failed: %s", type(exc).__name__)
