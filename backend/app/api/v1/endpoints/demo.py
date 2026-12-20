"""Anonymous demo routes for bundled fixtures only."""

from dataclasses import asdict
from functools import partial
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from app.core.limiter import rate_limit
from app.services import demo
from app.services.ats_scorer import calculate_ats_score
from app.services.demo_fixtures import (
    FIXTURE_ID,
    JOBS,
    catalog,
    resume_text,
    saved_analysis,
    saved_letter,
    saved_resume,
)

router = APIRouter()


class SampleSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: Literal["platform", "applied-ai"]


@router.get("")
@rate_limit("30/minute")
async def get_catalog(request: Request):
    return catalog()


@router.post("/resume")
@rate_limit("10/minute")
async def analyze_resume(request: Request):
    return {
        "fixture_id": FIXTURE_ID,
        **await demo.run_sample(demo.live_analysis, saved_analysis, cost=1),
    }


@router.post("/match")
@rate_limit("20/minute")
async def match(request: Request, payload: SampleSelection):
    job = JOBS[payload.job_id]
    result = await run_in_threadpool(calculate_ats_score, resume_text(), job.posting)
    return {"fixture_id": FIXTURE_ID, **asdict(result)}


@router.post("/letter")
@rate_limit("10/minute")
async def letter(request: Request, payload: SampleSelection):
    job = JOBS[payload.job_id]
    result = await demo.run_sample(partial(demo.live_letter, job), partial(saved_letter, job), 2)
    return {"fixture_id": FIXTURE_ID, **result}


@router.post("/tailored-resume")
@rate_limit("10/minute")
async def tailored_resume(request: Request, payload: SampleSelection):
    job = JOBS[payload.job_id]
    result = await demo.run_sample(partial(demo.live_resume, job), partial(saved_resume, job), 1)
    return {"fixture_id": FIXTURE_ID, **result}
