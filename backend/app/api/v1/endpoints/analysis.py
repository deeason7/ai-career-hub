import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, Literal

import redis
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_async_session
from app.core.limiter import rate_limit
from app.core.utils import _sanitize_jd_for_prompt, sanitize_text
from app.models.resume import Resume
from app.models.user import User
from app.services import task_state
from app.services.ats_scorer import calculate_ats_score
from app.services.cover_letter import generate_interview_questions, generate_skill_gap_analysis
from app.services.llm_client import LLMRateLimitedError

router = APIRouter()
logger = logging.getLogger(__name__)

_SERVICE_ERROR = "AI service temporarily unavailable. Please try again."
_BUSY_ERROR = (
    "The AI model is at its rate limit right now. "
    "The analysis was retried but couldn't get through — try again in a minute."
)

# Step names surfaced live in the frontend while the analysis runs.
_STEPS = ("ats", "skill_gap", "interview")

_OnBusy = Callable[[float], None] | None


class JobMatchRequest(BaseModel):
    resume_id: uuid.UUID
    job_description: str = Field(..., max_length=10_000)


def _ats_part(resume_text: str, jd: str, on_busy: _OnBusy = None) -> dict:
    # on_busy is unused here — ATS scoring is local, no model to be busy.
    return asdict(calculate_ats_score(resume_text, jd))


def _skill_gap_part(
    resume_text: str, jd: str, on_busy: _OnBusy = None, *, ats_result: dict | None = None
) -> dict:
    return generate_skill_gap_analysis(resume_text, jd, on_busy=on_busy, ats_result=ats_result)


def _interview_part(resume_text: str, jd: str, on_busy: _OnBusy = None) -> list[str]:
    return generate_interview_questions(resume_text, jd, on_busy=on_busy)


_OPTIONAL_STAGES = {
    "skill_gap": (_skill_gap_part, "skill_gap", "Skill guidance"),
    "interview": (_interview_part, "interview_questions", "Interview prep"),
}


def _stage_message(label: str, *, busy: bool = False) -> str:
    if busy:
        return f"{label} reached the model's rate limit. Retry this step in a minute."
    return f"{label} could not finish. Retry this step to keep the same posting and résumé."


async def _match_parts(resume_text: str, jd: str, task_id: str | None = None) -> dict:
    async def tracked(step: str, fn, **kwargs):
        if task_id:
            await task_state.set_step(task_id, step, "running")

        def on_busy(_delay: float) -> None:
            # Fires inside the worker thread, so it must use the sync client.
            if task_id:
                task_state.set_step_sync(task_id, step, "waiting")

        try:
            out = await asyncio.to_thread(fn, resume_text, jd, on_busy, **kwargs)
        except Exception:
            if task_id:
                await task_state.set_step(task_id, step, "failed")
            raise
        if task_id:
            await task_state.set_step(task_id, step, "done")
        return out

    ats = await tracked("ats", _ats_part)
    result = {"ats": ats, "skill_gap": {}, "interview_questions": []}
    errors = {}
    busy = False
    for stage, (fn, key, label) in _OPTIONAL_STAGES.items():
        if busy:
            errors[stage] = _stage_message(label, busy=True)
            continue
        try:
            kwargs = {"ats_result": ats} if stage == "skill_gap" else {}
            result[key] = await tracked(stage, fn, **kwargs)
        except LLMRateLimitedError:
            busy = True
            errors[stage] = _stage_message(label, busy=True)
        except Exception as exc:
            logger.warning("Optional Job Match stage %s failed: %s", stage, type(exc).__name__)
            errors[stage] = _stage_message(label)
    if errors:
        result["stage_errors"] = errors
    return result


async def _run_job_match_bg(task_id: str, resume_text: str, jd: str) -> None:
    """Save ATS results even when an optional provider stage fails."""
    await task_state.set_status(task_id, "STARTED")
    try:
        result = await _match_parts(resume_text, jd, task_id)
    except Exception as exc:
        logger.error("job-match task %s failed: %s", task_id, exc, exc_info=True)
        await task_state.set_status(task_id, "FAILURE", error=_SERVICE_ERROR)
        return

    await task_state.set_result(task_id, result)


async def _match_inputs(payload: JobMatchRequest, owner_id: uuid.UUID, session: AsyncSession):
    resume = await session.get(Resume, payload.resume_id)
    if not resume or resume.user_id != owner_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    jd = _sanitize_jd_for_prompt(sanitize_text(payload.job_description, preserve_newlines=True))
    return resume.raw_text, jd


@router.post("/job-match")
@rate_limit("20/minute")
async def job_match(
    request: Request,
    payload: JobMatchRequest,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Queue ATS score, skill gap, and interview questions for one JD (202 + poll).

    Falls back to the old blocking single-response mode (200) if the Redis
    task store is unavailable — slower, but the feature stays up.
    """
    resume_text, jd = await _match_inputs(payload, current_user.id, session)

    task_id = await task_state.create("job_match", current_user.id, steps=list(_STEPS))
    if task_id:
        background_tasks.add_task(_run_job_match_bg, task_id, resume_text, jd)
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={"task_id": task_id, "status": "PENDING"},
        )

    logger.warning("job-match running inline — Redis task store unavailable")
    try:
        return await _match_parts(resume_text, jd)
    except LLMRateLimitedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_BUSY_ERROR,
            headers={"Retry-After": "60"},
        ) from exc
    except Exception as exc:
        logger.error("job-match fan-out failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_SERVICE_ERROR,
        ) from exc


@router.post("/job-match/retry/{stage}")
@rate_limit("10/minute")
async def retry_job_match_stage(
    request: Request,
    stage: Literal["skill_gap", "interview"],
    payload: JobMatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_async_session)],
):
    """Retry one optional stage for the same owned résumé and posting."""
    resume_text, jd = await _match_inputs(payload, current_user.id, session)
    fn, key, label = _OPTIONAL_STAGES[stage]
    try:
        return {key: await asyncio.to_thread(fn, resume_text, jd)}
    except LLMRateLimitedError as exc:
        raise HTTPException(
            status_code=503, detail=_stage_message(label, busy=True), headers={"Retry-After": "60"}
        ) from exc
    except Exception as exc:
        logger.warning("Job Match retry for %s failed: %s", stage, type(exc).__name__)
        raise HTTPException(status_code=502, detail=_stage_message(label)) from exc


@router.get("/task/{task_id}")
async def poll_analysis_task(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Poll an async analysis task — same status contract as the cover-letter poll."""
    try:
        task = await task_state.get(task_id)
    except redis.RedisError as exc:
        logger.warning("task store unreachable while polling %s: %s", task_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Task status is temporarily unavailable. Retry shortly.",
        ) from exc

    # A foreign task reads as missing — don't reveal that the id exists.
    if not task or task.get("user_id") != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown or expired task.",
        )

    return {
        "task_id": task_id,
        "status": task["status"],
        "steps": task["steps"],
        "result": task["result"] if task["status"] == "SUCCESS" else None,
        "error": task.get("error"),
    }
