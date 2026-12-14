"""The guest demo accepts only fixtures and reserves its model budget first."""

from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from redis.exceptions import ConnectionError

from app.services import demo
from app.services.demo_fixtures import BULLET_COUNT, FIXTURE_ID, JOBS, catalog, resume_text
from app.services.llm_schemas import JobExtraction, ResumeExtraction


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
    assert platform.json()["fixture_id"] == applied_ai.json()["fixture_id"] == FIXTURE_ID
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

    reasons = {"busy": "busy", "quota": "daily_limit", "redis": "budget_unavailable"}
    assert result == {"mode": "saved", "text": "fallback", "reason": reasons[failure]}
    live.assert_not_called()
    assert redis.eval.await_count == (1 if failure == "quota" else 0)


def test_tailoring_orders_facts_without_rewriting_them(monkeypatch):
    order = list(reversed(range(BULLET_COUNT)))
    call_model = Mock(return_value=demo.BulletPriority(order=order))
    monkeypatch.setattr(demo, "call_demo_structured", call_model)
    tailored = demo.live_resume(JOBS["platform"])
    result = tailored["text"]
    assert sorted(result.splitlines()) == sorted(resume_text().splitlines())
    assert result.index("Added Docker builds") < result.index("Built an internal FastAPI")
    assert all(item["company"] in resume_text() for item in tailored["priority_evidence"])

    call_model.return_value = demo.BulletPriority(order=order[:-1] + [BULLET_COUNT])
    with pytest.raises(ValueError, match="invalid order"):
        demo.live_resume(JOBS["platform"])


def test_fictional_fixture_populates_the_full_resume_and_posting_contract():
    reference = catalog()
    parsed = reference["reference_analysis"]
    assert all(parsed[field] for field in ResumeExtraction.model_fields)
    assert len(reference["resume"]) <= 4000
    for job in reference["jobs"]:
        assert all(job["reference_job"][field] for field in JobExtraction.model_fields)
        assert "Required qualifications" in job["description"]
        assert "Preferred qualifications" in job["description"]


def test_live_analysis_reports_omissions_and_unsourced_metrics(monkeypatch):
    from app.services.resume_parser import ParsedResume

    monkeypatch.setattr(
        demo,
        "parse_resume",
        Mock(
            return_value=ParsedResume(
                full_name="Maya Calder",
                experience=[
                    {
                        "title": "Engineer",
                        "company": "Cedar Transit Research",
                        "description": "Processed 999 tickets.",
                    }
                ],
            )
        ),
    )
    output = demo.live_analysis()
    assert output["phone"] is None and "phone" in output["missing_fields"]
    assert "experience[0].duration" in output["missing_fields"]
    assert "experience[0].title" in output["review_fields"]
    assert "experience[0].description" in output["review_fields"]
