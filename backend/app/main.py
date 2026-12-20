import asyncio
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path

import sentry_sdk
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.db import async_engine, create_db_and_tables
from app.core.limiter import limiter, rate_limit
from app.core.proxy_client import trusted_proxy_client
from app.services.llm_client import check_ollama_model

logger = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG_PATH = BACKEND_ROOT / "alembic.ini"


def _read_source_tree(path: Path) -> str | None:
    try:
        with path.open("rb") as source:
            tree = source.read(66).removesuffix(b"\n")
    except OSError:
        return None
    if re.fullmatch(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})", tree):
        return tree.decode("ascii")
    return None


BUILD_SOURCE_TREE = _read_source_tree(BACKEND_ROOT / "SOURCE_TREE")

if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        traces_sample_rate=0.1,
        send_default_pii=False,
    )

# Warn at startup if admin endpoint will be permanently locked (misconfiguration guard).
if settings.PRODUCTION and not settings.ADMIN_SECRET:
    logger.warning(
        "[startup] ADMIN_SECRET is not set — /admin/* endpoints will reject all requests. "
        "Set ADMIN_SECRET via SSM if lifecycle management is required."
    )


@cache
def _expected_migration_heads() -> frozenset[str]:
    return frozenset(ScriptDirectory.from_config(AlembicConfig(ALEMBIC_CONFIG_PATH)).get_heads())


async def _run_migrations_when_db_ready() -> None:
    """Wait for the DB then run alembic upgrade head; retries every 5s for up to 10 min."""
    from alembic import command as alembic_command

    MAX_ATTEMPTS = 120  # 120 × 5s = 10 minutes max wait
    loop = asyncio.get_running_loop()
    attempt = 0

    while attempt < MAX_ATTEMPTS:
        try:
            async with async_engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                # Existing databases created alembic_version with a VARCHAR(32)
                # version_num (alembic's old default), too short for the 33-char
                # "008_add_tracker_automation_fields" id — stamping it truncates and
                # upgrade halts at 008. Widen it before upgrading so the chain can
                # reach head. Idempotent; no-op on a fresh DB (table not created yet).
                await conn.execute(
                    text(
                        "ALTER TABLE IF EXISTS alembic_version "
                        "ALTER COLUMN version_num TYPE VARCHAR(255)"
                    )
                )
                await conn.commit()
            logger.info(
                "[startup] DB reachable after %d attempt(s) — running alembic upgrade head",
                attempt + 1,
            )
            cfg = AlembicConfig(ALEMBIC_CONFIG_PATH)
            await loop.run_in_executor(None, alembic_command.upgrade, cfg, "head")
            logger.info("[startup] alembic upgrade head: OK")
            return
        except Exception as exc:
            attempt += 1
            logger.info(
                "[startup] DB not ready (%s, attempt %d/%d) — retrying in 5s",
                type(exc).__name__,
                attempt,
                MAX_ATTEMPTS,
            )
            await asyncio.sleep(5)

    logger.error(
        "[startup] DB unreachable after %d attempts (10 min) — giving up on migrations",
        MAX_ATTEMPTS,
    )


def _check_redis_reachable() -> None:
    """Ping each configured Redis DB once at boot; WARN when one is unreachable."""
    # All the Redis clients are lazy, so a dead or misconfigured Redis stays
    # invisible until the first request needs it. Probe per DB index — Upstash
    # taught us a database can be rejected while the server itself is fine.
    import redis as redis_lib  # noqa: PLC0415

    from app.core.security import _redis_url as _denylist_url  # noqa: PLC0415
    from app.services.task_state import _redis_url as _tasks_url  # noqa: PLC0415

    for purpose, url in (("task state", _tasks_url()), ("token deny-list", _denylist_url())):
        if url is None:
            continue
        probe = redis_lib.Redis.from_url(url, socket_connect_timeout=5, socket_timeout=5)
        try:
            probe.ping()
        except Exception as exc:
            logger.warning(
                "[startup] Redis (%s) is configured but unreachable — %s: %s",
                purpose,
                type(exc).__name__,
                exc,
            )
        finally:
            probe.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create tables in dev; run migrations async in prod."""
    if not settings.PRODUCTION:
        await create_db_and_tables()
    else:
        asyncio.create_task(_run_migrations_when_db_ready())
    # Off the startup path: a broken Ollama fallback or an unreachable Redis
    # should be one boot-time warning, not a surprise mid-request later.
    asyncio.create_task(asyncio.to_thread(check_ollama_model))
    asyncio.create_task(asyncio.to_thread(_check_redis_reachable))
    yield


_docs_url = "/docs" if not settings.PRODUCTION else None
_redoc_url = "/redoc" if not settings.PRODUCTION else None

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description=(
        "AI Career Hub API — resume management, cover letter generation, "
        "ATS scoring, skill gap analysis, and job application tracking."
    ),
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
async def db_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
    """Convert SQLAlchemy connection errors into a user-friendly 503."""
    logger.warning(
        "[db] Connection error on %s %s: %s",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "Database is starting up. Please try again in 30 seconds."},
        headers={"Retry-After": "30"},
    )


@app.middleware("http")
async def add_request_id(request: Request, call_next) -> Response:
    """Pass through or generate a request correlation ID (X-Request-ID)."""
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


_STRICT_CSP = "default-src 'none'; frame-ancestors 'none'"
# Swagger UI and ReDoc pull their JS/CSS from the jsDelivr CDN and bootstrap with
# an inline script, which the strict policy blocks. These pages are dev-only
# (disabled when PRODUCTION), so the relaxed policy applies to just those paths.
_DOCS_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
    "font-src 'self' https://cdn.jsdelivr.net; "
    "worker-src 'self' blob:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'"
)
_DOCS_PATHS = frozenset({"/docs", "/redoc"})


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:
    """Inject security headers on every response."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if settings.PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    csp = _STRICT_CSP
    if not settings.PRODUCTION and request.url.path in _DOCS_PATHS:
        csp = _DOCS_CSP
    response.headers["Content-Security-Policy"] = csp
    return response


@app.get(f"{settings.API_V1_STR}/meta", tags=["Health"])
@app.get("/", tags=["Health"])
async def root():
    return {
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "status": "healthy",
        "docs": "/docs" if not settings.PRODUCTION else None,
    }


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok"}


@app.get("/health/warm", tags=["Health"])
@rate_limit("30/minute")
async def health_warm(request: Request):
    """Probe storage and semantic inference without blocking the event loop."""
    db_state = {"status": "ok", "detail": None}
    try:
        async with async_engine.connect() as conn:
            if settings.PRODUCTION:
                expected_heads = await asyncio.to_thread(_expected_migration_heads)
                current_heads = await conn.run_sync(
                    lambda sync_conn: set(MigrationContext.configure(sync_conn).get_current_heads())
                )
                if not expected_heads or current_heads != expected_heads:
                    logger.warning("Database schema does not match this build's migration heads")
                    db_state = {"status": "down", "detail": "SchemaRevisionMismatch"}
            else:
                await conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Database warm probe failed")
        db_state = {"status": "down", "detail": type(exc).__name__}

    # The task-state module already keeps a lazily-created async client around
    # for polling job progress — reuse it rather than opening a second pool
    # against the same Redis instance just to send a PING.
    redis_state = {"status": "disabled", "detail": None}
    try:
        from app.services.task_state import _get_redis

        redis_client = _get_redis()
        if redis_client is not None:
            await redis_client.ping()
            redis_state = {"status": "ok", "detail": None}
    except Exception as exc:
        # Provider messages stay in server logs; this endpoint is public.
        logger.exception("Redis warm probe failed")
        redis_state = {"status": "down", "detail": type(exc).__name__}

    try:
        from app.services.embedding_service import vector_healthcheck

        vector_result = await asyncio.to_thread(vector_healthcheck)
        backend = vector_result.get("backend")
        ready = vector_result.get("status") == "ok"
        # Older vector adapters return raw provider messages in detail.
        vector_state = {
            "backend": backend if backend in ("chroma", "qdrant") else "unknown",
            "status": "ok" if ready else "down",
            "detail": None if ready else "VectorHealthError",
        }
    except Exception as exc:
        logger.exception("Vector warm probe failed")
        vector_state = {"backend": "unknown", "status": "down", "detail": type(exc).__name__}

    from app.services.ats_scorer import semantic_healthcheck

    semantic_state = await asyncio.to_thread(semantic_healthcheck)

    body = {
        "api": "ok",
        "version": settings.VERSION,
        "db": db_state,
        "redis": redis_state,
        "vector": vector_state,
        "semantic": semantic_state,
        "web_proxy": "ok" if trusted_proxy_client(request) else "unverified",
        "ts": int(time.time()),
    }
    if settings.PRODUCTION and BUILD_SOURCE_TREE is not None:
        body["source_tree"] = BUILD_SOURCE_TREE
    return body
