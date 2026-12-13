"""The guest demo accepts only fixtures and reserves its model budget first."""

from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from redis.exceptions import ConnectionError

from app.services import demo


@pytest.mark.asyncio
async def test_public_match_runs_real_scorer_with_distinct_sample_postings(client, monkeypatch):
    from app.services import ats_scorer

    monkeypatch.setattr(ats_scorer, "_score_semantic", Mock(return_value=(40, {})))
    catalog = (await client.get("/api/v1/demo")).json()
    assert "Maya Calder" in catalog["resume"]
    assert len(catalog["jobs"]) == 2

    platform = await client.post("/api/v1/demo/match", json={"job_id": "platform"})
    applied_ai = await client.post("/api/v1/demo/match", json={"job_id": "applied-ai"})
    assert platform.status_code == applied_ai.status_code == 200
    assert "fastapi" in platform.json()["matched_keywords"]
    assert "qdrant" in applied_ai.json()["matched_keywords"]
    assert platform.json()["matched_keywords"] != applied_ai.json()["matched_keywords"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["match", "letter", "tailored-resume"])
async def test_demo_rejects_real_input_and_unknown_jobs(client, path):
    for payload in ({"job_id": "other"}, {"job_id": "platform", "resume_text": "outside data"}):
        response = await client.post(f"/api/v1/demo/{path}", json=payload)
        assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["busy", "quota", "redis"])
async def test_demo_uses_saved_sample_without_budget(monkeypatch, failure):
    live = Mock(return_value={"text": "live"})
    redis = AsyncMock()
    redis.set.return_value = failure != "busy"
    if failure == "redis":
        redis.set.side_effect = ConnectionError("fixture failure")
    pipe = MagicMock()
    pipe.incrby.return_value = pipe.expire.return_value = pipe
    pipe.execute = AsyncMock(return_value=[demo.settings.DEMO_DAILY_MODEL_CALLS + 1, True])
    redis.pipeline = MagicMock()
    redis.pipeline.return_value.__aenter__.return_value = pipe
    monkeypatch.setattr(demo, "_budget_client", lambda: redis)

    result = await demo.run_sample(live, lambda: {"text": "fallback"}, 1)

    assert result == {"mode": "saved", "text": "fallback"}
    live.assert_not_called()
    assert redis.eval.await_count == (1 if failure == "quota" else 0)


def test_tailoring_orders_facts_without_rewriting_them(monkeypatch):
    call_model = Mock(return_value=demo.BulletPriority(order=[4, 3, 2, 1, 0]))
    monkeypatch.setattr(demo, "call_demo_structured", call_model)
    result = demo.live_resume(demo.JOBS["platform"])["text"]
    assert set(result.splitlines()) == set(demo.resume_text().splitlines())
    assert result.index("Added Docker builds") < result.index("Built an internal FastAPI")

    call_model.return_value = demo.BulletPriority(order=[0, 1, 2, 3, 9])
    with pytest.raises(ValueError, match="invalid order"):
        demo.live_resume(demo.JOBS["platform"])
