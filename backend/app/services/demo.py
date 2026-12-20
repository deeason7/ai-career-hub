"""Fictional fixtures and bounded, ephemeral public demo operations."""

import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache

from pydantic import BaseModel, Field
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.services.cover_letter import generate_cover_letter
from app.services.demo_fixtures import (
    BULLET_COUNT,
    EXPERIENCE,
    SampleJob,
    resume_text,
    saved_analysis,
)
from app.services.llm_client import call_demo_structured
from app.services.qa_service import passes_qa, review_cover_letter
from app.services.resume_parser import parse_resume

logger = logging.getLogger(__name__)

_CONTACT_FIELDS = ("full_name", "email", "phone", "location", "linkedin_url", "github_url")
_RECORDS = {
    "experience": ("company", ("title", "company", "duration")),
    "education": ("institution", ("degree", "institution", "year", "gpa")),
    "projects": ("name", ("name",)),
}
_METRICS = re.compile(r"\d+(?:[.,]\d+)*(?:\s*%)?")


def _fact_key(value: object) -> str:
    return "".join(ch for ch in str(value).casefold() if ch.isalnum())


def _numbers(value: object) -> set[str]:
    return {n.replace(",", "").replace(" ", "") for n in _METRICS.findall(str(value))}


def _analysis_issues(output: dict, reference: dict) -> tuple[list[str], list[str]]:
    missing = [field for field, value in reference.items() if value and not output.get(field)]
    review = [
        field
        for field in _CONTACT_FIELDS
        if output.get(field) and _fact_key(output[field]) != _fact_key(reference[field])
    ]
    for section, (identity, fixed_fields) in _RECORDS.items():
        if not output.get(section):
            continue
        expected = {_fact_key(entry[identity]): entry for entry in reference[section]}
        present = set()
        for index, entry in enumerate(output[section]):
            prefix = f"{section}[{index}]"
            identity_key = _fact_key(entry.get(identity, ""))
            source = expected.get(identity_key)
            missing.extend(f"{prefix}.{key}" for key in reference[section][0] if not entry.get(key))
            if not source:
                if entry.get(identity):
                    review.append(f"{prefix}.{identity}")
                continue
            present.add(identity_key)
            review.extend(
                f"{prefix}.{field}"
                for field in fixed_fields
                if entry.get(field) and _fact_key(entry[field]) != _fact_key(source[field])
            )
            if _numbers(entry.get("description", "")) - _numbers(source):
                review.append(f"{prefix}.description")
        missing.extend(
            f"{section} ({expected[key][identity]})" for key in expected if key not in present
        )
    return missing, review


def live_analysis() -> dict:
    output = parse_resume(resume_text(), call_model=call_demo_structured).model_dump()
    missing, review = _analysis_issues(output, saved_analysis())
    return {**output, "missing_fields": missing, "review_fields": review}


def live_letter(job: SampleJob) -> dict:
    text = generate_cover_letter(resume_text(), job.posting, call_model=call_demo_structured)[
        "cover_letter"
    ]
    try:
        verdict = review_cover_letter(
            text, resume_text(), job.posting, call_model=call_demo_structured
        )
    except Exception as exc:
        logger.warning("Demo letter review unavailable: %s", type(exc).__name__)
        return {"text": text, "qa_status": "unavailable"}
    return {
        "text": text,
        "qa_status": "passed" if passes_qa(verdict) else "flagged",
        "qa_flags": verdict.flags,
    }


class BulletPriority(BaseModel):
    order: list[int] = Field(min_length=BULLET_COUNT, max_length=BULLET_COUNT)


def live_resume(job: SampleJob) -> dict:
    bullets = [bullet for role in EXPERIENCE for bullet in role.bullets]
    facts = "\n".join(f"{i}: {bullet}" for i, bullet in enumerate(bullets))
    ranked = call_demo_structured(
        response_model=BulletPriority,
        system_prompt=(
            "Rank the candidate's numbered resume bullets from most to least relevant to the "
            "position. Return each supplied ID exactly once in the order array."
        ),
        user_prompt=f"Posting:\n{job.posting}\n\nEvidence:\n{facts}",
        temperature=0.0,
    )
    if set(ranked.order) != set(range(BULLET_COUNT)):
        raise ValueError("Model returned an invalid order")
    priority_evidence = []
    offset = 0
    for role in EXPERIENCE:
        first = next(i for i in ranked.order if offset <= i < offset + len(role.bullets))
        if first != offset:
            priority_evidence.append(
                {"role": role.title, "company": role.company, "bullet": bullets[first]}
            )
        offset += len(role.bullets)
    return {
        "text": resume_text(ranked.order),
        "job_title": job.title,
        "priority_evidence": priority_evidence,
    }


@lru_cache(maxsize=1)
def _budget_client() -> Redis:
    return Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        password=settings.REDIS_PASSWORD or None,
        ssl=settings.REDIS_SSL,
        socket_timeout=2,
        socket_connect_timeout=2,
    )


_LOCK_KEY = "demo:provider:lock"
_RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


async def run_sample(live: Callable[[], dict], saved: Callable[[], dict], cost: int) -> dict:
    """Reserve the model call budget before generation; fail closed if Redis is unavailable."""
    if settings.DEMO_DAILY_MODEL_CALLS < cost:
        return {"mode": "saved", "reason": "budget_disabled", **saved()}
    redis = _budget_client()
    lock_token = uuid.uuid4().hex
    locked = False
    reason = "busy"
    try:
        locked = bool(await redis.set(_LOCK_KEY, lock_token, nx=True, ex=90))
        if locked:
            day_key = f"demo:provider:calls:{datetime.now(UTC).date()}"
            async with redis.pipeline(transaction=True) as budget:
                used, _ = await budget.incrby(day_key, cost).expire(day_key, 172_800).execute()
            if used <= settings.DEMO_DAILY_MODEL_CALLS:
                return {"mode": "live", **await run_in_threadpool(live)}
            reason = "daily_limit"
    except RedisError as exc:
        reason = "budget_unavailable"
        logger.warning("Demo model budget unavailable: %s", type(exc).__name__)
    except Exception as exc:
        reason = "provider_unavailable"
        logger.warning("Demo operation unavailable: %s", type(exc).__name__)
    finally:
        if locked:
            try:
                await redis.eval(_RELEASE_LOCK, 1, _LOCK_KEY, lock_token)
            except RedisError:
                logger.warning("Demo model lock release failed; it will expire")
    return {"mode": "saved", "reason": reason, **saved()}
