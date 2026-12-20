from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.config import settings
from app.core.db import get_async_session
from app.core.limiter import rate_limit
from app.core.security import (
    BCRYPT_MAX_BYTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    consume_refresh_token,
    create_access_token,
    create_refresh_token,
    get_password_hash,
    revoke_token,
    verify_password,
    verify_refresh_token,
    verify_token,
)
from app.models.user import User, UserCreate, UserRead
from app.services import audit_logger

router = APIRouter()

_REFRESH_COOKIE = "refresh_token"


def _set_refresh_cookie(response: Response, token: str) -> None:
    """Attach the HttpOnly refresh-token cookie, scoped to the auth routes."""
    response.set_cookie(
        key=_REFRESH_COOKIE,
        value=token,
        httponly=True,
        secure=settings.PRODUCTION,
        samesite="lax",
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
        path="/api/v1/auth",
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
@rate_limit("3/minute")
async def register(
    request: Request,
    user_in: UserCreate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Register a new user account. Rate limited: 3 requests/min per IP."""
    if len(user_in.password.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Choose a password of at most {BCRYPT_MAX_BYTES} UTF-8 bytes.",
        )
    result = await session.exec(select(User).where(User.email == user_in.email))
    if result.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    user = User(
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=get_password_hash(user_in.password),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    audit_logger.emit("auth.register", user_id=user.id, request=request)
    return user


@router.post("/login")
@rate_limit("5/minute")
async def login(
    request: Request,
    response: Response,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Authenticate and return a JWT access token."""
    result = await session.exec(select(User).where(User.email == form_data.username))
    user = result.first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        audit_logger.emit("auth.login.failed", request=request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive.")

    access_token = create_access_token(subject=str(user.id))
    refresh_token = create_refresh_token(subject=str(user.id))
    _set_refresh_cookie(response, refresh_token)

    audit_logger.emit("auth.login", user_id=user.id, request=request)
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/refresh")
@rate_limit("20/minute")
async def refresh_access_token(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    refresh_token: Annotated[str | None, Cookie(alias=_REFRESH_COOKIE)] = None,
):
    """Rotate the refresh token and issue a fresh access token."""
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No refresh token provided.",
        )

    token_data = verify_refresh_token(refresh_token)
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token. Please log in again.",
        )

    user_id, jti = token_data

    result = await session.exec(select(User).where(User.id == user_id))
    user = result.first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
        )

    if not await consume_refresh_token(jti, REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked. Please log in again.",
        )

    new_refresh_token = create_refresh_token(subject=str(user.id))
    _set_refresh_cookie(response, new_refresh_token)

    new_access_token = create_access_token(subject=str(user.id))
    return {"access_token": new_access_token, "token_type": "bearer"}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=_REFRESH_COOKIE)] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    """Revoke the refresh token (and the presented access token) and clear the cookie."""
    if refresh_token:
        token_data = verify_refresh_token(refresh_token)
        if token_data:
            _, jti = token_data
            await revoke_token(jti, REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600)

    # Best-effort: deny-list the access token too. Its JTI is checked on every
    # authenticated request (deps.get_current_user), so this closes the window
    # where a token stays valid until expiry after logout. A missing or expired
    # header is fine — logout must still succeed and clear the cookie.
    if authorization and authorization.lower().startswith("bearer "):
        access_data = verify_token(authorization[7:], "access")
        if access_data:
            _, access_jti = access_data
            await revoke_token(access_jti, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)

    response.delete_cookie(key=_REFRESH_COOKIE, path="/api/v1/auth")


@router.get("/me", response_model=UserRead)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Return the currently authenticated user's profile."""
    return current_user
