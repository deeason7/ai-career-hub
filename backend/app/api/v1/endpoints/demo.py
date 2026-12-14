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

router = APIRouter()


class SampleSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: Literal["platform", "applied-ai"]


@router.get("")
@rate_limit("30/minute")
async def catalog(request: Request):
    return {
        "resume": demo.resume_text(),
        "jobs": [
            {"id": job_id, "label": f"{job.title} · {job.company}", "description": job.posting}
            for job_id, job in demo.JOBS.items()
        ],
    }


@router.post("/resume")
@rate_limit("10/minute")
async def analyze_resume(request: Request):
    return await demo.run_sample(demo.live_analysis, demo.saved_analysis, cost=1)


@router.post("/match")
@rate_limit("20/minute")
async def match(request: Request, payload: SampleSelection):
    job = demo.JOBS[payload.job_id]
    result = await run_in_threadpool(calculate_ats_score, demo.resume_text(), job.posting)
    return asdict(result)


@router.post("/letter")
@rate_limit("10/minute")
async def letter(request: Request, payload: SampleSelection):
    job = demo.JOBS[payload.job_id]
    return await demo.run_sample(partial(demo.live_letter, job), partial(demo.saved_letter, job), 2)


@router.post("/tailored-resume")
@rate_limit("10/minute")
async def tailored_resume(request: Request, payload: SampleSelection):
    job = demo.JOBS[payload.job_id]
    return await demo.run_sample(
        partial(demo.live_resume, job), lambda: {"text": demo.resume_text()}, 1
    )
