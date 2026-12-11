import uuid
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Annotated, Literal, Optional, get_args

from pydantic import StringConstraints, field_validator
from sqlalchemy import Column, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from app.models.cover_letter import CoverLetter
    from app.models.user import User


JobStatus = Literal[
    "wishlist", "applied", "phone_screen", "interview", "offer", "rejected", "accepted"
]
JOB_STATUSES = get_args(JobStatus)
_NAME_MAX_LENGTH = 255
_URL_MAX_LENGTH = 500
_RequiredName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=_NAME_MAX_LENGTH)
]


class JobApplicationBase(SQLModel):
    company: str = Field(max_length=_NAME_MAX_LENGTH)
    role: str = Field(max_length=_NAME_MAX_LENGTH)
    job_url: str | None = Field(default=None, max_length=_URL_MAX_LENGTH)
    status: str = Field(default="wishlist", max_length=50)
    notes: str | None = Field(default=None)
    applied_at: datetime | None = Field(default=None)
    deadline: date | None = Field(default=None)


class JobApplication(JobApplicationBase, table=True):
    __tablename__ = "job_applications"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    cover_letter_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            PGUUID(as_uuid=True),
            ForeignKey("cover_letters.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
    )
    source: str = Field(
        default="manual",
        sa_column=Column(String(50), nullable=False, server_default="manual"),
    )
    notes: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    user: Optional["User"] = Relationship(back_populates="job_applications")
    cover_letter: Optional["CoverLetter"] = Relationship()


class JobApplicationCreate(JobApplicationBase):
    company: _RequiredName
    role: _RequiredName
    status: JobStatus = "wishlist"


class JobApplicationUpdate(SQLModel):
    company: _RequiredName | None = None
    role: _RequiredName | None = None
    job_url: str | None = Field(default=None, max_length=_URL_MAX_LENGTH)
    status: JobStatus | None = None
    notes: str | None = None
    applied_at: datetime | None = None
    deadline: date | None = None

    @field_validator("company", "role", "status")
    @classmethod
    def reject_null(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Must not be null")
        return value


class JobApplicationRead(JobApplicationBase):
    id: uuid.UUID
    user_id: uuid.UUID
    cover_letter_id: uuid.UUID | None = None
    source: str
    created_at: datetime
    updated_at: datetime
