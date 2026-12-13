import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_async_session
from app.models.job_application import (
    JOB_STATUSES,
    JobApplication,
    JobApplicationCreate,
    JobApplicationRead,
    JobApplicationUpdate,
)
from app.models.user import User

router = APIRouter()


@router.post("/", response_model=JobApplicationRead, status_code=status.HTTP_201_CREATED)
async def create_application(
    payload: JobApplicationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Create a new job application entry."""
    job_app = JobApplication(user_id=current_user.id, **payload.model_dump())
    if job_app.status == "applied" and job_app.applied_at is None:
        job_app.applied_at = datetime.now(UTC)
    session.add(job_app)
    await session.commit()
    await session.refresh(job_app)
    return job_app


@router.get("/", response_model=list[JobApplicationRead])
async def list_applications(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
    status_filter: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    """List job applications. Optionally filter by status. Paginated (default 20)."""
    query = select(JobApplication).where(JobApplication.user_id == current_user.id)
    if status_filter:
        query = query.where(JobApplication.status == status_filter)
    query = (
        query.order_by(JobApplication.created_at.desc(), JobApplication.id.desc())
        .offset(skip)
        .limit(limit)
    )
    result = await session.exec(query)
    return result.all()


@router.get("/stats")
async def application_stats(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Return a breakdown of job applications by status."""
    # Aggregate queries return multi-column Row tuples that sqlmodel.exec()
    # can't handle — use the raw SQLAlchemy execute path instead.
    conn = await session.connection()
    total_result = await conn.execute(
        select(func.count()).where(JobApplication.user_id == current_user.id)
    )
    total = total_result.scalar_one()

    breakdown_result = await conn.execute(
        select(JobApplication.status, func.count())
        .where(JobApplication.user_id == current_user.id)
        .group_by(JobApplication.status)
    )
    breakdown = dict.fromkeys(JOB_STATUSES, 0)
    for row_status, count in breakdown_result.all():
        breakdown[row_status] = count

    return {"total": total, "by_status": breakdown}


@router.patch("/{app_id}", response_model=JobApplicationRead)
async def update_application(
    app_id: uuid.UUID,
    payload: JobApplicationUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Update any field on a job application (partial update)."""
    # Serialize updates to the same row so a concurrent status change sees its applied date.
    result = await session.exec(
        select(JobApplication)
        .where(JobApplication.id == app_id, JobApplication.user_id == current_user.id)
        .with_for_update()
    )
    job_app = result.one_or_none()
    if not job_app:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
    update_data = payload.model_dump(exclude_unset=True)
    now = datetime.now(UTC)
    if (
        update_data.get("status") == "applied"
        and job_app.status != "applied"
        and job_app.applied_at is None
    ):
        update_data.setdefault("applied_at", now)
    for key, value in update_data.items():
        setattr(job_app, key, value)
    job_app.updated_at = now
    session.add(job_app)
    await session.commit()
    await session.refresh(job_app)
    return job_app


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_application(
    app_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Delete a job application."""
    job_app = await session.get(JobApplication, app_id)
    if not job_app or job_app.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
    await session.delete(job_app)
    await session.commit()
