import re
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Column, DateTime
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from app.models.cover_letter import CoverLetter
    from app.models.job_application import JobApplication
    from app.models.resume import Resume

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


class UserBase(SQLModel):
    email: str = Field(unique=True, index=True, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    is_active: bool = Field(default=True)


class User(UserBase, table=True):
    __tablename__ = "users"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            onupdate=lambda: datetime.now(UTC),
            nullable=False,
        ),
    )

    # Every child carries a NOT NULL user_id, so deleting an account has to take
    # the rows with it rather than trying to orphan them.
    resumes: list["Resume"] = Relationship(
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete"}
    )
    cover_letters: list["CoverLetter"] = Relationship(
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete"}
    )
    job_applications: list["JobApplication"] = Relationship(
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete"}
    )


class UserCreate(UserBase):
    password: str = Field(
        min_length=12, description="At least 12 characters, at most 72 UTF-8 bytes"
    )

    def model_post_init(self, __context) -> None:  # noqa: ANN001
        if not _EMAIL_RE.match(self.email):
            raise ValueError(f"Invalid email address: {self.email!r}")
        pwd = self.password
        if not any(c.isdigit() for c in pwd):
            raise ValueError("Password must contain at least one digit.")
        if not any(c.isupper() or not c.isalnum() for c in pwd):
            raise ValueError("Password must contain at least one uppercase letter or symbol.")
        if pwd.lower() == self.email.lower():
            raise ValueError("Password must not match your email address.")


class UserRead(UserBase):
    id: uuid.UUID
    created_at: datetime
