from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    agent,
    ai_tools,
    analysis,
    auth,
    cover_letters,
    demo,
    job_tracker,
    n8n_webhook,
    rag,
    resumes,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(demo.router, prefix="/demo", tags=["Demo"])
api_router.include_router(resumes.router, prefix="/resumes", tags=["Resumes"])
api_router.include_router(cover_letters.router, prefix="/cover-letters", tags=["Cover Letters"])
api_router.include_router(ai_tools.router, prefix="/ai", tags=["AI Tools"])
api_router.include_router(analysis.router, prefix="/analysis", tags=["Analysis"])
api_router.include_router(job_tracker.router, prefix="/jobs", tags=["Job Tracker"])
api_router.include_router(n8n_webhook.router, prefix="/webhooks/n8n", tags=["n8n Webhooks"])
api_router.include_router(admin.router, prefix="/admin", tags=["Admin"])
api_router.include_router(agent.router, prefix="/agent", tags=["Agent"])
api_router.include_router(rag.router, prefix="/rag", tags=["RAG"])
