"""Tests for resume upload, deletion, and background cleanup."""

import io
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.api.v1.endpoints import resumes
from app.services.resume_parser import ParsedResume


@pytest.mark.asyncio
async def test_upload_passes_utf8_resume_text_to_parser(
    client: AsyncClient, auth_headers: dict, monkeypatch
):
    # The first multibyte character straddles the old 512-byte validation window.
    resume_text = "x" * 511 + "Åsa Núñez\n经历\nDéveloppement Python"
    content = resume_text.encode("utf-8")
    monkeypatch.setattr(resumes, "MAX_FILE_SIZE_BYTES", len(content))
    with (
        patch(
            "app.api.v1.endpoints.resumes.parse_resume",
            return_value=ParsedResume(full_name="Åsa Núñez"),
        ) as parse_resume,
        patch("app.api.v1.endpoints.resumes._embed_resume_bg"),
    ):
        response = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("resume.txt", content, "text/plain")},
            data={"name": "UTF-8 résumé"},
            headers=auth_headers,
        )

    assert response.status_code == 201
    parse_resume.assert_called_once_with(resume_text)


@pytest.mark.asyncio
async def test_upload_rejects_a_file_one_byte_over_the_limit(
    client: AsyncClient, auth_headers: dict, monkeypatch
):
    monkeypatch.setattr(resumes, "MAX_FILE_SIZE_BYTES", 4)
    with patch("app.api.v1.endpoints.resumes.parse_resume") as parse_resume:
        response = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("resume.txt", b"12345", "text/plain")},
            data={"name": "Large résumé"},
            headers=auth_headers,
        )

    assert response.status_code == 413
    parse_resume.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content",
    [b"x" * 512 + b"\xff", b"x" * 512 + b"\x00", b"GIF89a fake text"],
    ids=["invalid-utf8", "embedded-nul", "binary-signature"],
)
async def test_upload_rejects_non_text_disguised_as_txt(
    client: AsyncClient, auth_headers: dict, content: bytes
):
    with patch("app.api.v1.endpoints.resumes.parse_resume") as parse_resume:
        response = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("resume.txt", content, "text/plain")},
            data={"name": "Invalid résumé"},
            headers=auth_headers,
        )

    assert response.status_code == 415
    parse_resume.assert_not_called()


@pytest.mark.asyncio
async def test_delete_resume_returns_204_and_queues_cleanup(
    client: AsyncClient, auth_headers: dict
):
    content = b"Python developer with FastAPI and PostgreSQL experience."
    upload = await client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.txt", io.BytesIO(content), "text/plain")},
        data={"name": "Delete Me"},
        headers=auth_headers,
    )
    assert upload.status_code == 201
    resume_id = upload.json()["id"]

    with patch("app.api.v1.endpoints.resumes.delete_document_embeddings") as mock_cleanup:
        resp = await client.delete(f"/api/v1/resumes/{resume_id}", headers=auth_headers)

    assert resp.status_code == 204
    mock_cleanup.assert_called_once()


@pytest.mark.asyncio
async def test_delete_resume_cascades_to_cover_letters(
    client: AsyncClient, auth_headers: dict, active_resume: str
):
    """A resume with letters attached deletes cleanly — resume_id is NOT NULL,
    so the ORM has to remove the letters rather than try to unlink them."""
    import uuid
    from datetime import UTC, datetime, timedelta

    from sqlmodel import Session

    from app.core.db import sync_engine
    from app.models.cover_letter import CoverLetter
    from app.models.resume import Resume

    resume_id = uuid.UUID(active_resume)
    with Session(sync_engine) as session:
        owner_id = session.get(Resume, resume_id).user_id
        letter = CoverLetter(
            user_id=owner_id,
            resume_id=resume_id,
            job_description="attached to the resume under test",
            expires_at=datetime.now(UTC) + timedelta(days=15),
        )
        session.add(letter)
        session.commit()
        letter_id = letter.id

    def check_delete_committed(user_id, source_ids):
        assert set(source_ids) == {resume_id, letter_id}
        assert user_id == owner_id
        with Session(sync_engine) as session:
            assert session.get(Resume, resume_id) is None
            assert session.get(CoverLetter, letter_id) is None

    with patch(
        "app.api.v1.endpoints.resumes.delete_document_embeddings",
        side_effect=check_delete_committed,
    ) as cleanup:
        resp = await client.delete(f"/api/v1/resumes/{resume_id}", headers=auth_headers)

    assert resp.status_code == 204
    cleanup.assert_called_once()
    with Session(sync_engine) as session:
        assert session.get(CoverLetter, letter_id) is None
