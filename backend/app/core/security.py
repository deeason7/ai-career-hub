import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import bcrypt
import jwt
import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import settings

ALGORITHM = "HS256"
REFRESH_TOKEN_EXPIRE_DAYS = 7
BCRYPT_MAX_BYTES = 72

logger = logging.getLogger(__name__)


def get_password_hash(password: str) -> str:
    """Return a bcrypt hash of the given plaintext password."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Return True if plaintext matches the stored bcrypt hash."""
    # bcrypt 4 used only the first 72 bytes. Reproduce that behavior on login
    # for existing accounts, including a UTF-8 character split at the boundary.
    candidate = plain_password.encode("utf-8")[:BCRYPT_MAX_BYTES]
    return bcrypt.checkpw(candidate, hashed_password.encode())


def create_access_token(subject: Any, expires_delta: timedelta | None = None) -> str:
    """Mint a short-lived HS256 access token (default: ACCESS_TOKEN_EXPIRE_MINUTES)."""
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "type": "access",
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(subject: Any) -> str:
    """Mint a 7-day refresh token with a unique JTI for revocation tracking."""
    expire = datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "type": "refresh",
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def verify_token(token: str, token_type: str = "access") -> tuple[str, str] | None:
    """Decode and validate a JWT; return (subject, jti) or None."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != token_type:
            return None
        sub = payload.get("sub")
        jti = payload.get("jti")
        if not sub or not jti:
            return None
        return sub, jti
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


def verify_refresh_token(token: str) -> tuple[str, str] | None:
    """Decode a refresh token; return (user_id, jti) or None."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "refresh":
            return None
        sub = payload.get("sub")
        jti = payload.get("jti")
        if not sub or not jti:
            return None
        return sub, jti
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


_redis: aioredis.Redis | None = None


def _redis_url() -> str | None:
    host = os.getenv("REDIS_HOST", "")
    if not host:
        return None
    port = int(os.getenv("REDIS_PORT", "6379"))
    password = os.getenv("REDIS_PASSWORD") or None
    auth = f":{quote(password, safe='')}@" if password else ""
    ssl = os.getenv("REDIS_SSL", "false").lower() in {"1", "true", "yes"}
    scheme = "rediss" if ssl else "redis"
    # Deny-list sits in DB 1 on a real Redis; single-database providers like
    # Upstash only allow DB 0.
    db = os.getenv("REDIS_DB_DENYLIST", "1")
    return f"{scheme}://{auth}{host}:{port}/{db}"


def _get_redis() -> aioredis.Redis | None:
    """Return the module-level Redis client, initialised lazily on first call."""
    global _redis
    if _redis is not None:
        return _redis
    url = _redis_url()
    if url is None:
        return None
    _redis = aioredis.from_url(
        url,
        encoding="utf-8",
        decode_responses=True,
        max_connections=5,
        health_check_interval=30,
    )
    return _redis


async def revoke_token(jti: str, ttl_seconds: int) -> None:
    client = _get_redis()
    if not client:
        return
    try:
        await client.setex(f"revoked:{jti}", ttl_seconds, "1")
    except (RedisError, OSError) as exc:
        # Fail open to match is_token_revoked: a Redis hiccup shouldn't 500 a
        # logout. The token simply stays valid until it expires on its own.
        logger.warning("could not revoke jti=%s; it will expire naturally: %s", jti, exc)


async def consume_refresh_token(jti: str, ttl_seconds: int) -> bool:
    """Revoke a refresh token only if it has not already been revoked."""
    client = _get_redis()
    if not client:
        return True
    try:
        return bool(await client.set(f"revoked:{jti}", "1", ex=ttl_seconds, nx=True))
    except (RedisError, OSError) as exc:
        logger.warning(
            "refresh denylist unavailable; allowing token rotation: %s", type(exc).__name__
        )
        return True


async def is_token_revoked(jti: str) -> bool:
    client = _get_redis()
    if not client:
        return False
    try:
        return await client.exists(f"revoked:{jti}") == 1
    except (RedisError, OSError) as exc:
        # Fail open: a Redis outage must not lock out every authenticated user.
        # A revoked token may be honored until its short TTL lapses; log it.
        logger.warning("revocation check failed for jti=%s; allowing request: %s", jti, exc)
        return False
