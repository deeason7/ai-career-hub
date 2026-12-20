"""Tests for the cover letter service dual-path fallback."""

import uuid
from unittest.mock import Mock, patch

import pytest
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from app.services import cover_letter
from app.services.llm_schemas import CoverLetterOutput


def test_generate_falls_back_to_ollama_on_validation_error():
    """A Groq-path ValidationError must fall back to the Ollama/LangChain path."""
    sentinel = {"cover_letter": "fallback text", "chunks_used": 0}
    user_id, resume_id = uuid.uuid4(), uuid.uuid4()
    resume_text = "Jane Doe, Python engineer with FastAPI experience."
    posting = "We are hiring a Python backend engineer with FastAPI and PostgreSQL."

    def _raise(*args, **kwargs):
        raise ValidationError.from_exception_data(title="CoverLetterOutput", line_errors=[])

    with (
        patch("app.core.config.settings") as mock_settings,
        patch("app.services.llm_client.call_structured", side_effect=_raise),
        patch("app.services.embedding_service.retrieve_context", return_value=[]),
        patch(
            "app.services.cover_letter._generate_via_ollama", return_value=sentinel
        ) as mock_ollama,
    ):
        mock_settings.USE_GROQ = True
        result = cover_letter.generate_cover_letter(
            resume_text, posting, user_id=user_id, resume_id=resume_id
        )

    assert result == sentinel
    mock_ollama.assert_called_once_with(resume_text, posting, user_id=user_id, resume_id=resume_id)


def test_injected_model_uses_structured_generation_without_a_provider_fallback():
    draft = CoverLetterOutput(cover_letter="A tailored letter from the supplied evidence. " * 5)
    resume, posting = "Analyst at Helix. Built reports.", "Reporting engineer at Meridian."
    invalid = ValidationError.from_exception_data(title="CoverLetterOutput", line_errors=[])
    callback = Mock(side_effect=[draft, invalid])
    with (
        patch("app.core.config.settings") as settings,
        patch("app.services.cover_letter._generate_via_ollama") as ollama,
        patch("app.services.llm_client.call_structured") as default_model,
    ):
        settings.USE_GROQ = False
        result = cover_letter.generate_cover_letter(resume, posting, call_model=callback)
        assert result["cover_letter"] == draft.cover_letter
        with pytest.raises(ValidationError):
            cover_letter.generate_cover_letter(resume, posting, call_model=callback)

    ollama.assert_not_called()
    default_model.assert_not_called()


@pytest.mark.parametrize("indexed", [True, False])
@pytest.mark.parametrize("use_groq", [True, False])
def test_generation_uses_only_the_selected_resume_on_both_provider_paths(indexed, use_groq):
    user_id, resume_id = uuid.uuid4(), uuid.uuid4()
    resume_text = "Automated Python data pipelines."
    selected_chunk = "Built a monitoring dashboard for Acme."
    posting = "Looking for a backend engineer."
    indexed_chunks = [{"chunk_text": selected_chunk}] if indexed else []

    seen_prompts = []

    def capture_prompt(prompt):
        seen_prompts.append(prompt.to_string())
        return "Dear Hiring Manager"

    with (
        patch("app.core.config.settings") as settings,
        patch(
            "app.services.embedding_service.retrieve_context", return_value=indexed_chunks
        ) as retrieve,
        patch("app.services.llm_client.call_structured") as structured,
        patch(
            "app.services.cover_letter._build_ollama_llm",
            return_value=RunnableLambda(capture_prompt),
        ),
        patch("app.services.cover_letter._rag_retrieve", return_value=(resume_text, 1)) as rag,
    ):
        settings.USE_GROQ = use_groq
        structured.return_value.cover_letter = "Dear Hiring Manager"
        result = cover_letter.generate_cover_letter(
            resume_text, posting, user_id=user_id, resume_id=resume_id
        )

    retrieve.assert_called_once_with(
        user_id=user_id, query=posting, source_types=["resume"], source_id=resume_id
    )
    if use_groq:
        seen_prompts.append(structured.call_args.kwargs["user_prompt"])
    if indexed or use_groq:
        rag.assert_not_called()
    else:
        rag.assert_called_once_with(resume_text, posting)
    assert result["cover_letter"] == "Dear Hiring Manager"
    assert len(seen_prompts) == 1
    assert (selected_chunk if indexed else resume_text) in seen_prompts[0]
