"""Fictional fixtures and bounded, ephemeral public demo operations."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache

from pydantic import BaseModel, Field
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.services.cover_letter import generate_cover_letter
from app.services.llm_client import call_demo_structured
from app.services.qa_service import passes_qa, review_cover_letter
from app.services.resume_parser import parse_resume

logger = logging.getLogger(__name__)

NAME = "Maya Calder"
SUMMARY = "Early-career engineer focused on Python services and applied AI."
SKILLS = ["Python", "FastAPI", "PostgreSQL", "Docker", "GitHub Actions", "Qdrant", "n8n"]
EDUCATION = {"degree": "B.S. Information Science", "institution": "Aster College", "year": "2025"}
EXPERIENCE = (
    (
        "Data Engineering Intern",
        "Cedar Transit Research",
        "2025",
        (
            "Combined two review workflows into one n8n pipeline for 180 weekly support tickets.",
            "Added deterministic Python checks and measured a 16% drop in model requests on a test set.",
            "Wrote regression tests for ticket routing and documented the handoff to support staff.",
        ),
    ),
    (
        "Software Engineering Intern",
        "Juniper Atlas Studio",
        "2024",
        (
            "Built an internal FastAPI service that tracks review jobs in PostgreSQL.",
            "Added Docker builds and GitHub Actions checks for API and database changes.",
        ),
    ),
)
PROJECT = (
    "Trailnote",
    "Built a document assistant that retrieves evidence from Qdrant and validates model responses.",
)


@dataclass(frozen=True)
class SampleJob:
    title: str
    company: str
    description: str

    @property
    def posting(self) -> str:
        return f"{self.title}\n{self.company}\n\n{self.description}"


JOBS = {
    "platform": SampleJob(
        "Backend Engineer",
        "Northwind Labs",
        "Build Python REST APIs using FastAPI and PostgreSQL. Test schema changes and ship "
        "through Docker and CI/CD. Operate Redis queues and maintain services on AWS.",
    ),
    "applied-ai": SampleJob(
        "Applied AI Engineer",
        "Harbor Signal",
        "Build document retrieval and evaluation tools in Python. Experience with Qdrant, "
        "RAG, structured model outputs, and workflow automation helps. Use Terraform to "
        "maintain repeatable infrastructure.",
    ),
}


def resume_text(priority: list[int] | None = None) -> str:
    """Render only verified fixture facts, optionally ordered within each role."""
    rank = {bullet_id: position for position, bullet_id in enumerate(priority or [])}
    sections = [NAME, f"SUMMARY\n{SUMMARY}", "SKILLS\n" + ", ".join(SKILLS)]
    roles = []
    offset = 0
    for title, company, year, bullets in EXPERIENCE:
        ordered = sorted(enumerate(bullets, offset), key=lambda pair: rank.get(pair[0], len(rank)))
        roles.append(f"{title} — {company} ({year})\n" + "\n".join(f"- {v}" for _, v in ordered))
        offset += len(bullets)
    sections.extend(
        [
            "EXPERIENCE\n" + "\n\n".join(roles),
            f"PROJECTS\n{PROJECT[0]} — {PROJECT[1]}",
            "EDUCATION\n" + " — ".join(EDUCATION.values()),
        ]
    )
    return "\n\n".join(sections)


def saved_analysis() -> dict:
    return {
        "full_name": NAME,
        "summary": SUMMARY,
        "skills": SKILLS,
        "experience": [
            {"title": title, "company": company, "duration": duration, "description": " ".join(v)}
            for title, company, duration, v in EXPERIENCE
        ],
        "education": [EDUCATION],
    }


def live_analysis() -> dict:
    return parse_resume(resume_text(), call_model=call_demo_structured).model_dump()


def saved_letter(job: SampleJob) -> dict:
    return {
        "text": (
            f"Dear {job.company} hiring team,\n\n"
            f"I'm applying for the {job.title} role. At Juniper Atlas Studio, I built an "
            "internal FastAPI service that tracked review jobs in PostgreSQL. I also added "
            "Docker builds and GitHub Actions checks for changes to the API and database.\n\n"
            "At Cedar Transit Research, I combined two ticket review workflows into one n8n "
            "pipeline. My Trailnote project gave me practice retrieving documents from Qdrant "
            "and validating structured model responses. I'd like to bring that experience to "
            f"{job.company}.\n\nSincerely,\n{NAME}"
        )
    }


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
    order: list[int] = Field(min_length=5, max_length=5)


def live_resume(job: SampleJob) -> dict:
    bullets = [bullet for _, _, _, role in EXPERIENCE for bullet in role]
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
    if set(ranked.order) != set(range(len(bullets))):
        raise ValueError("Model returned an invalid order")
    return {"text": resume_text(ranked.order)}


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
        return {"mode": "saved", **saved()}
    redis = _budget_client()
    lock_token = uuid.uuid4().hex
    locked = False
    try:
        locked = bool(await redis.set(_LOCK_KEY, lock_token, nx=True, ex=90))
        if locked:
            day_key = f"demo:provider:calls:{datetime.now(UTC).date()}"
            async with redis.pipeline(transaction=True) as budget:
                used, _ = await budget.incrby(day_key, cost).expire(day_key, 172_800).execute()
            if used <= settings.DEMO_DAILY_MODEL_CALLS:
                return {"mode": "live", **await run_in_threadpool(live)}
    except RedisError as exc:
        logger.warning("Demo model budget unavailable: %s", type(exc).__name__)
    except Exception as exc:
        logger.warning("Demo operation unavailable: %s", type(exc).__name__)
    finally:
        if locked:
            try:
                await redis.eval(_RELEASE_LOCK, 1, _LOCK_KEY, lock_token)
            except RedisError:
                logger.warning("Demo model lock release failed; it will expire")
    return {"mode": "saved", **saved()}
