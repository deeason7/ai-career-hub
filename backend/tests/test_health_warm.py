"""Warm-probe response shape and the boot-time Redis reachability warning."""

from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from app import main as app_main


@pytest.fixture(autouse=True)
def healthy_semantic_model():
    with patch(
        "app.services.ats_scorer.semantic_healthcheck",
        return_value={"status": "ok", "model": "all-MiniLM-L6-v2", "detail": None},
    ) as probe:
        yield probe


@pytest_asyncio.fixture(autouse=True)
async def _close_task_redis():
    """Close the lazily-created task-store client while the loop is still open."""
    # Left to the GC, the async client outlives the loop and spews
    # "Event loop is closed" at interpreter exit.
    yield
    from app.services import task_state

    if task_state._redis is not None:
        await task_state._redis.aclose()
        task_state._redis = None


async def test_warm_probe_reports_ok_dependencies(client):
    from app.services import embedding_service as es

    es.reset_client()

    # CI runs no Redis service, so stub a healthy client instead of leaning on a
    # live one — this test pins the probe's ok-shape, not real connectivity.
    healthy = AsyncMock()
    healthy.ping.return_value = True

    with patch("app.services.task_state._get_redis", return_value=healthy):
        res = await client.get("/health/warm")

    assert res.status_code == 200
    body = res.json()
    assert body["api"] == "ok"
    assert body["db"] == {"status": "ok", "detail": None}
    assert body["redis"] == {"status": "ok", "detail": None}
    assert body["vector"]["backend"] == "chroma"
    assert body["semantic"] == {"status": "ok", "model": "all-MiniLM-L6-v2", "detail": None}


async def test_warm_probe_reports_failed_semantic_inference(client, healthy_semantic_model):
    healthy_semantic_model.return_value = {
        "status": "down",
        "model": "all-MiniLM-L6-v2",
        "detail": "OSError",
    }
    with patch("app.services.task_state._get_redis", return_value=None):
        res = await client.get("/health/warm")
    assert res.status_code == 200
    assert res.json()["semantic"]["status"] == "down"
    assert res.json()["semantic"]["detail"] == "OSError"


async def test_warm_probe_hides_redis_failure_message(client, caplog):
    broken = AsyncMock()
    broken.ping.side_effect = ConnectionError("private-redis-host: connection reset")

    with patch("app.services.task_state._get_redis", return_value=broken):
        res = await client.get("/health/warm")

    assert res.status_code == 200
    body = res.json()
    assert body["redis"]["status"] == "down"
    assert body["redis"]["detail"] == "ConnectionError"
    assert "private-redis-host" not in res.text
    assert "Redis warm probe failed" in caplog.text


async def test_warm_probe_hides_database_failure_message(client, caplog):
    with (
        patch("app.main.async_engine") as engine,
        patch("app.services.task_state._get_redis", return_value=None),
    ):
        engine.connect.side_effect = ConnectionError("private-db-host: authentication failed")
        res = await client.get("/health/warm")

    assert res.status_code == 200
    assert res.json()["db"] == {"status": "down", "detail": "ConnectionError"}
    assert "private-db-host" not in res.text
    assert "Database warm probe failed" in caplog.text


async def test_warm_probe_hides_unexpected_vector_failure_message(client, caplog):
    with (
        patch(
            "app.services.embedding_service.vector_healthcheck",
            side_effect=RuntimeError("private-vector-host: provider response"),
        ),
        patch("app.services.task_state._get_redis", return_value=None),
    ):
        res = await client.get("/health/warm")

    assert res.status_code == 200
    assert res.json()["vector"] == {
        "backend": "unknown",
        "status": "down",
        "detail": "RuntimeError",
    }
    assert "private-vector-host" not in res.text
    assert "Vector warm probe failed" in caplog.text


async def test_warm_probe_hides_vector_adapter_failure_detail(client):
    with (
        patch(
            "app.services.embedding_service.vector_healthcheck",
            return_value={
                "backend": "qdrant",
                "status": "down",
                "detail": "private-vector-host: provider credential",
            },
        ),
        patch("app.services.task_state._get_redis", return_value=None),
    ):
        res = await client.get("/health/warm")

    assert res.status_code == 200
    assert res.json()["vector"] == {
        "backend": "qdrant",
        "status": "down",
        "detail": "VectorHealthError",
    }
    assert "private-vector-host" not in res.text
    assert "credential" not in res.text


async def test_warm_probe_reports_disabled_when_unconfigured(client):
    with patch("app.services.task_state._get_redis", return_value=None):
        res = await client.get("/health/warm")

    assert res.json()["redis"] == {"status": "disabled", "detail": None}


def test_boot_probe_warns_when_redis_unreachable(monkeypatch, caplog):
    dead = "redis://127.0.0.1:1/0"
    monkeypatch.setattr("app.services.task_state._redis_url", lambda: dead)
    monkeypatch.setattr("app.core.security._redis_url", lambda: dead)

    with caplog.at_level("WARNING"):
        app_main._check_redis_reachable()

    assert "unreachable" in caplog.text
    assert "task state" in caplog.text
    assert "token deny-list" in caplog.text


def test_boot_probe_silent_when_unconfigured(monkeypatch, caplog):
    monkeypatch.setattr("app.services.task_state._redis_url", lambda: None)
    monkeypatch.setattr("app.core.security._redis_url", lambda: None)

    with caplog.at_level("WARNING"):
        app_main._check_redis_reachable()

    assert "unreachable" not in caplog.text
