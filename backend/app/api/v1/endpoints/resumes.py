import asyncio
import json
import os
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_async_session
from app.models.resume import Resume, ResumeRead, ResumeReadWithText
from app.models.user import User
from app.services import audit_logger
from app.services.file_extractor import extract_text_from_upload
from app.services.lifecycle import set_resume_expiry
from app.services.resume_parser import parse_resume

router = APIRouter()

MAX_RESUMES_PER_USER = 10
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

_PDF_MAGIC = b"%PDF"
_ZIP_MAGIC = b"PK\x03\x04"  # DOCX is an Open XML ZIP archive

# Known binary magic sequences that must be rejected even if they contain no null bytes.
_BINARY_SIGNATURES = (
    b"\x89PNG",  # PNG
    b"\xff\xd8",  # JPEG
    b"GIF8",  # GIF
    b"MZ",  # PE/EXE (Windows executable)
    b"\x7fELF",  # ELF binary (Linux executable)
    b"BM",  # BMP
    b"\x1f\x8b",  # gzip
    b"Rar!",  # RAR
)


def _embed_resume_bg(user_id: uuid.UUID, resume_id: uuid.UUID, raw_text: str) -> None:
    """Index resume text into ChromaDB (non-blocking background task)."""
    import logging  # noqa: PLC0415

    from app.services.embedding_service import embed_document  # noqa: PLC0415

    logger = logging.getLogger(__name__)
    try:
        chunks = embed_document(user_id, "resume", resume_id, raw_text)
        logger.info("Embedded resume %s: %d chunks", str(resume_id)[:8], chunks)
    except Exception as exc:
        logger.warning("Resume embedding failed (non-fatal): %s", exc)


def _delete_embeddings_bg(user_id: uuid.UUID, resume_id: uuid.UUID) -> None:
    """Remove resume embeddings from ChromaDB."""
    import logging  # noqa: PLC0415

    from app.services.embedding_service import delete_embeddings  # noqa: PLC0415

    logger = logging.getLogger(__name__)
    try:
        count = delete_embeddings(user_id, resume_id)
        logger.info("Deleted %d embedding chunks for resume %s", count, str(resume_id)[:8])
    except Exception as exc:
        logger.warning("Embedding deletion failed (non-fatal): %s", exc)


def _is_allowed_file_type(content: bytes) -> bool:
    """Validate file type from magic bytes — client Content-Type is untrusted."""
    head = content[:8]
    if head[:4] == _PDF_MAGIC:
        return True
    if head[:4] == _ZIP_MAGIC:
        return True
    # Reject known binary signatures before checking whether this is UTF-8 text.
    if any(head.startswith(sig) for sig in _BINARY_SIGNATURES):
        return False
    if b"\x00" in content:
        return False
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


@router.post("/upload", response_model=ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    name: Annotated[str, Form(max_length=100)],
    file: Annotated[UploadFile, File()],
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Upload a resume (PDF, DOCX, or TXT). Extracts text and runs LLM-based structured parsing."""
    result = await session.exec(select(Resume).where(Resume.user_id == current_user.id))
    existing = result.all()
    if len(existing) >= MAX_RESUMES_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum of {MAX_RESUMES_PER_USER} resumes per user. Delete one first.",
        )

    contents = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(contents) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File too large. Maximum size is 5 MB.",
        )

    if not _is_allowed_file_type(contents):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Please upload a PDF, DOCX, or TXT file.",
        )

    await file.seek(0)

    try:
        raw_text = await extract_text_from_upload(file)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)) from e

    parsed = await asyncio.to_thread(parse_resume, raw_text)
    parsed_json = parsed.model_dump_json()
    existing_count = len(existing)
    is_first = existing_count == 0

    safe_filename = os.path.basename(file.filename or "resume")[:255]

    resume = Resume(
        user_id=current_user.id,
        name=name.strip(),
        original_filename=safe_filename,
        raw_text=raw_text,
        parsed_json=parsed_json,
        is_active=is_first,
    )
    set_resume_expiry(resume, existing_count)
    session.add(resume)
    await session.commit()
    await session.refresh(resume)
    audit_logger.emit(
        "resume.upload",
        user_id=current_user.id,
        request=None,
        metadata={"resume_id": str(resume.id)},
    )
    background_tasks.add_task(_embed_resume_bg, current_user.id, resume.id, raw_text)
    return resume


@router.get("/", response_model=list[ResumeRead])
async def list_resumes(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    """List resumes for the current user. Paginated (default 20)."""
    result = await session.exec(
        select(Resume)
        .where(Resume.user_id == current_user.id)
        .order_by(Resume.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.all()


@router.get("/{resume_id}", response_model=ResumeReadWithText)
async def get_resume(
    resume_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Get a specific resume including full raw text and parsed JSON."""
    resume = await session.get(Resume, resume_id)
    if not resume or resume.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    return resume


@router.put("/{resume_id}/activate", response_model=ResumeRead)
async def activate_resume(
    resume_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Set a resume as the active one (deactivates all others)."""
    target = await session.get(Resume, resume_id)
    if not target or target.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")

    await session.execute(
        update(Resume).where(Resume.user_id == current_user.id).values(is_active=False)
    )
    await session.execute(update(Resume).where(Resume.id == resume_id).values(is_active=True))
    await session.commit()
    await session.refresh(target)
    return target


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resume(
    resume_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Delete a resume."""
    resume = await session.get(Resume, resume_id)
    if not resume or resume.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    await session.delete(resume)
    await session.commit()
    background_tasks.add_task(_delete_embeddings_bg, current_user.id, resume_id)


@router.get("/{resume_id}/analysis")
async def get_resume_analysis(
    resume_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Return the structured parsed analysis of a resume."""
    resume = await session.get(Resume, resume_id)
    if not resume or resume.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    if not resume.parsed_json:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No analysis available.")
    return json.loads(resume.parsed_json)
