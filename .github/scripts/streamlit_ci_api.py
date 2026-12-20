"""Serve the real application with deterministic model responses in browser CI."""

from types import SimpleNamespace

from app.main import app as app
from app.services import llm_client

_BASE_DRAFT = (
    "Dear Northwind Labs team,\n\nI am applying for the Backend Engineer role. I built "
    "an internal FastAPI service backed by PostgreSQL and added Docker builds and automated "
    "tests. I would welcome the opportunity to discuss how I can contribute to your team."
)
_REVISED_DRAFT = "Revised fixture for Northwind Labs. " + _BASE_DRAFT


def _complete(*, response_model, messages, **_):
    prompt = messages[-1]["content"]
    match response_model.__name__:
        case "ResumeExtraction":
            return response_model(
                full_name="Maya Calder",
                summary="Built an internal FastAPI service backed by PostgreSQL.",
                skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
            )
        case "JobExtraction":
            return response_model(
                company="Northwind Labs",
                title="Backend Engineer",
                description_summary="Python API",
            )
        case "SkillGapResult":
            return response_model(
                recommendations=[
                    {
                        "skill": "Redis",
                        "resource": "Redis documentation",
                        "platform": "Redis",
                        "timeline": "One week",
                    }
                ]
            )
        case "InterviewQuestions":
            return response_model(
                questions=[
                    "How did you design the API?",
                    "How did you test database changes?",
                    "What deployment checks did you add?",
                    "How would you monitor worker failures?",
                    "How would you diagnose a slow query?",
                ]
            )
        case "CoverLetterOutput":
            return response_model(
                cover_letter=_REVISED_DRAFT
                if "=== EDIT REQUEST ===" in prompt
                else _BASE_DRAFT
            )
        case "QAVerdict":
            return response_model(
                honesty_score=9,
                tone_score=8,
                flags=[],
                reasoning="The claims match the fixture.",
            )
        case _:
            raise AssertionError(f"Unexpected model result: {response_model.__name__}")


_client = SimpleNamespace(
    chat=SimpleNamespace(completions=SimpleNamespace(create=_complete))
)
llm_client._get_client = lambda: (_client, "browser-fixture")
