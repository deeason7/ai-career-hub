"""Central rate-limiter instance shared across all routers.

Uses Redis-backed storage in live environments so that rate counts survive
container restarts and are shared across replicas. Falls back gracefully to
in-memory when Redis is not configured (local dev without Redis).
"""

import os
from collections.abc import Callable
from urllib.parse import quote

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.proxy_client import trusted_proxy_client


def rate_limit_key(request: Request) -> str:
    return trusted_proxy_client(request) or get_remote_address(request)


# TESTING=true (CI): bypass per-endpoint limits so slowapi doesn't interfere with assertions.
_testing = os.getenv("TESTING", "false").lower() == "true"

# Redis storage URI assembled from env vars to avoid circular import with config.py.
_redis_host = os.getenv("REDIS_HOST", "")
_redis_port = os.getenv("REDIS_PORT", "6379")
_redis_password = os.getenv("REDIS_PASSWORD", "")
# TLS-only providers (e.g. Upstash) need the rediss:// scheme instead of redis://.
_redis_ssl = os.getenv("REDIS_SSL", "false").lower() in {"1", "true", "yes"}
_redis_scheme = "rediss" if _redis_ssl else "redis"

if _redis_host and not _testing:
    # Build authenticated URI when password is set, plain URI otherwise.
    if _redis_password:
        _storage_uri = (
            f"{_redis_scheme}://:{quote(_redis_password, safe='')}@{_redis_host}:{_redis_port}/0"
        )
    else:
        _storage_uri = f"{_redis_scheme}://{_redis_host}:{_redis_port}/0"
    # Fail open: if Redis dies, slowapi's default is to raise on every decorated
    # route — login and register included — while /health (no limiter) keeps
    # reporting ok. Fall back to per-process in-memory counting instead, and
    # swallow anything the fallback itself can't handle.
    limiter = Limiter(
        key_func=rate_limit_key,
        storage_uri=_storage_uri,
        in_memory_fallback_enabled=True,
        swallow_errors=True,
    )
else:
    # Local dev (no Redis) or CI — use in-memory storage.
    limiter = Limiter(key_func=rate_limit_key)


def rate_limit(limit_string: str) -> Callable:
    """Apply a slowapi rate limit; full no-op when TESTING=true."""
    if _testing:
        return lambda f: f  # pass-through, no rate limit applied
    return limiter.limit(limit_string)
