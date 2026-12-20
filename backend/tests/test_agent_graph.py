"""Tests for the agentic workflow graph, tool wrappers, and analyze endpoint."""

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

# --- Tool wrapper tests ---
# All tools use lazy imports inside each function body, so we patch at the
# SOURCE module rather than at agent_tools (where the names don't exist as
# module-level attributes).


class TestToolScrapeJob:
    def test_success_returns_job_description(self):
        from app.services.agent_tools import tool_scrape_job

        mock_result = {
            "success": True,
            "job_description": "We are looking for a Python developer...",
            "source": "json_ld",
            "warning": None,
        }

        # tool_scrape_job runs the async fetch via asyncio.run(); patch it so the
        # test neither spins a real event loop nor hits the network.
        with patch("app.services.job_scraper.fetch_job_description", new=MagicMock()):
            with patch("asyncio.run", return_value=mock_result):
                result = tool_scrape_job({"job_url": "https://example.com/job/123"})

        assert result["job_description"] == "We are looking for a Python developer..."
        assert result["steps_completed"][0]["status"] == "success"
        assert result["steps_completed"][0]["name"] == "scrape_job"

    def test_failure_returns_error(self):
        from app.services.agent_tools import tool_scrape_job
        from app.services.job_scraper import JobFetchError

        with patch("app.services.job_scraper.fetch_job_description", new=MagicMock()):
            with patch("asyncio.run", side_effect=JobFetchError("Timed out")):
                result = tool_scrape_job({"job_url": "https://example.com/bad"})

        assert "job_description" not in result
        assert len(result["errors"]) == 1
        assert "Timed out" in result["errors"][0]
        assert result["steps_completed"][0]["status"] == "failed"


class TestToolExtractMetadata:
    def test_success_extracts_company_and_role(self):
        from app.services.agent_tools import tool_extract_metadata

        mock_metadata = {"company": "Acme Corp", "role": "ML Engineer"}
        with patch(
            "app.services.job_tracker_service.extract_job_metadata",
            return_value=mock_metadata,
        ):
            result = tool_extract_metadata(
                {"job_description": "We need an ML engineer at Acme Corp..."}
            )

        assert result["job_metadata"]["company"] == "Acme Corp"
        assert result["job_metadata"]["role"] == "ML Engineer"
        assert result["steps_completed"][0]["status"] == "success"

    def test_skipped_when_no_jd(self):
        from app.services.agent_tools import tool_extract_metadata

        result = tool_extract_metadata({"job_description": None})
        assert result["steps_completed"][0]["status"] == "skipped"


class TestToolScoreAts:
    def test_success_returns_score(self):
        from app.services.agent_tools import tool_score_ats

        mock_result = MagicMock()
        mock_result.score = 75.5
        mock_result.semantic_score = 80.0
        mock_result.keyword_score = 65.0
        mock_result.structure_score = 85.0
        mock_result.matched_keywords = ["python", "fastapi"]
        mock_result.missing_keywords = ["kubernetes"]
        mock_result.recommendations = ["Add Docker experience"]
        mock_result.breakdown = {"semantic_weight": 0.5, "keyword_weight": 0.3}

        with patch(
            "app.services.ats_scorer.calculate_ats_score",
            return_value=mock_result,
        ):
            result = tool_score_ats(
                {
                    "resume_text": "Python developer with FastAPI experience",
                    "job_description": "Looking for Python + K8s engineer",
                }
            )

        assert result["ats_result"]["score"] == 75.5
        assert result["ats_result"]["breakdown"] == mock_result.breakdown
        assert result["steps_completed"][0]["status"] == "success"

    def test_skipped_when_missing_input(self):
        from app.services.agent_tools import tool_score_ats

        result = tool_score_ats({"resume_text": None, "job_description": None})
        assert result["steps_completed"][0]["status"] == "skipped"


class TestToolSearchCompany:
    def test_success_returns_research(self):
        from app.services.agent_tools import tool_search_company

        mock_results = [
            {"title": "Acme Corp", "body": "Leading tech company", "href": "https://example.com"},
        ]

        with patch("ddgs.DDGS") as MockDDGS:
            mock_ddgs = MagicMock()
            mock_ddgs.__enter__ = MagicMock(return_value=mock_ddgs)
            mock_ddgs.__exit__ = MagicMock(return_value=False)
            mock_ddgs.text.return_value = mock_results
            MockDDGS.return_value = mock_ddgs

            result = tool_search_company(
                {
                    "job_metadata": {"company": "Acme Corp", "role": "Engineer"},
                }
            )

        assert result["steps_completed"][0]["status"] == "success"
        assert "Acme Corp" in result["company_research"]

    def test_skipped_when_unknown_company(self):
        from app.services.agent_tools import tool_search_company

        result = tool_search_company(
            {
                "job_metadata": {"company": "Unknown Company", "role": "Engineer"},
            }
        )
        assert result["steps_completed"][0]["status"] == "skipped"


class TestToolWriteCoverLetter:
    def test_success_generates_letter(self):
        from app.services.agent_tools import tool_write_cover_letter

        user_id, resume_id = str(uuid.uuid4()), uuid.uuid4()
        resume_text = "Experienced developer..."
        posting = "Looking for a developer..."
        mock_result = {"cover_letter": "Dear Hiring Manager...", "chunks_used": 1}
        with patch(
            "app.services.cover_letter.generate_cover_letter",
            return_value=mock_result,
        ) as generate:
            result = tool_write_cover_letter(
                {
                    "user_id": user_id,
                    "resume_id": resume_id,
                    "resume_text": resume_text,
                    "job_description": posting,
                }
            )

        generate.assert_called_once_with(resume_text, posting, user_id=user_id, resume_id=resume_id)
        assert result["cover_letter"]["cover_letter"] == "Dear Hiring Manager..."
        assert result["steps_completed"][0]["status"] == "success"


class TestToolGenerateQuestions:
    def test_success_generates_questions(self):
        from app.services.agent_tools import tool_generate_questions

        mock_questions = ["Tell me about your Python experience", "Describe a difficult bug"]
        with patch(
            "app.services.cover_letter.generate_interview_questions",
            return_value=mock_questions,
        ):
            result = tool_generate_questions(
                {
                    "resume_text": "Python developer...",
                    "job_description": "Senior Python role...",
                }
            )

        assert result["interview_questions"] == mock_questions
        assert result["steps_completed"][0]["status"] == "success"


# --- Graph integration tests ---


class TestAgentGraph:
    def test_graph_compiles(self):
        from app.services.agent_graph import build_agent_graph

        graph = build_agent_graph()
        assert graph is not None

    def test_full_run_with_structured_job_posting(self):
        from app.services.agent_graph import run_agent

        resume_id = uuid.uuid4()
        description = "Build and operate Python services for the ML engineering team at TestCo."
        posting = {
            "@type": "JobPosting",
            "title": "ML Engineer",
            "hiringOrganization": {"name": "TestCo"},
            "description": description,
        }
        response = httpx.Response(
            200, text=f'<script type="application/ld+json">{json.dumps(posting)}</script>'
        )
        expected_posting = f"Job Title: ML Engineer\n\nCompany: TestCo\n\n{description}"
        mock_extract = {
            "job_metadata": {"company": "TestCo", "role": "ML Engineer"},
            "steps_completed": [
                {
                    "name": "extract_metadata",
                    "status": "success",
                    "duration_ms": 50,
                    "detail": "ok",
                }
            ],
        }
        mock_search = {
            "company_research": "TestCo is a leading company",
            "steps_completed": [
                {
                    "name": "search_company",
                    "status": "success",
                    "duration_ms": 200,
                    "detail": "ok",
                }
            ],
        }
        mock_ats = {
            "ats_result": {"score": 80.0},
            "steps_completed": [
                {"name": "score_ats", "status": "success", "duration_ms": 300, "detail": "ok"}
            ],
        }
        mock_gaps = {
            "skill_gap": {"priority_gaps": ["kubernetes"]},
            "steps_completed": [
                {"name": "analyze_gaps", "status": "success", "duration_ms": 400, "detail": "ok"}
            ],
        }
        mock_cl = {
            "cover_letter": {"cover_letter": "Dear Hiring Manager..."},
            "steps_completed": [
                {
                    "name": "write_cover_letter",
                    "status": "success",
                    "duration_ms": 500,
                    "detail": "ok",
                }
            ],
        }
        mock_iq = {
            "interview_questions": ["Q1", "Q2"],
            "steps_completed": [
                {
                    "name": "generate_questions",
                    "status": "success",
                    "duration_ms": 200,
                    "detail": "ok",
                }
            ],
        }

        with (
            patch("app.services.job_scraper._get_validated", AsyncMock(return_value=response)),
            patch("app.services.agent_graph.tool_extract_metadata", return_value=mock_extract),
            patch("app.services.agent_graph.tool_search_company", return_value=mock_search),
            patch("app.services.agent_graph.tool_score_ats", return_value=mock_ats),
            patch("app.services.agent_graph.tool_analyze_gaps", return_value=mock_gaps),
            patch(
                "app.services.agent_graph.tool_write_cover_letter", return_value=mock_cl
            ) as write_cover_letter,
            patch("app.services.agent_graph.tool_generate_questions", return_value=mock_iq),
            patch("app.services.agent_graph._compiled_graph", None),
        ):
            result = run_agent(
                job_url="https://example.com/job/1",
                resume_text="Python developer with 5 years experience",
                user_id="test-user-id",
                resume_id=resume_id,
            )

        assert write_cover_letter.call_args.args[0]["resume_id"] == resume_id
        assert write_cover_letter.call_args.args[0]["job_description"] == expected_posting
        assert result["full_results"]["job_description"] == expected_posting
        assert result["status"] == "completed"
        assert len(result["steps"]) == 7
        assert result["summary"]["company"] == "TestCo"
        assert result["summary"]["ats_score"] == 80.0
        assert result["errors"] == []
        assert result["total_duration_ms"] > 0

    def test_scrape_failure_ends_early(self):
        from app.services.agent_graph import run_agent

        mock_scrape = {
            "job_description": None,
            "errors": ["scrape_job: timed out"],
            "steps_completed": [
                {
                    "name": "scrape_job",
                    "status": "failed",
                    "duration_ms": 100,
                    "detail": "timed out",
                }
            ],
        }

        with (
            patch("app.services.agent_graph.tool_scrape_job", return_value=mock_scrape),
            patch("app.services.agent_graph._compiled_graph", None),
        ):
            result = run_agent(
                job_url="https://example.com/bad",
                resume_text="Some resume",
                user_id="test-user-id",
            )

        assert result["status"] == "failed"
        assert len(result["steps"]) == 1
        assert result["steps"][0]["name"] == "scrape_job"
        assert len(result["errors"]) == 1

    def test_on_step_sees_progress_and_errors_do_not_break_the_run(self):
        from app.services.agent_graph import run_agent

        mock_scrape = {
            "job_description": None,
            "errors": ["scrape_job: timed out"],
            "steps_completed": [
                {"name": "scrape_job", "status": "failed", "duration_ms": 1, "detail": "x"}
            ],
        }

        seen: list[dict] = []

        def spy(state: dict) -> None:
            seen.append(state)
            raise ValueError("callback bug")  # progress is best-effort

        with (
            patch("app.services.agent_graph.tool_scrape_job", return_value=mock_scrape),
            patch("app.services.agent_graph._compiled_graph", None),
        ):
            result = run_agent(
                job_url="https://example.com/bad",
                resume_text="Some resume",
                user_id="test-user-id",
                on_step=spy,
            )

        # The run finished despite the broken callback, with the same outcome
        # invoke() would have produced.
        assert result["status"] == "failed"
        assert seen
        assert seen[-1]["steps_completed"][0]["name"] == "scrape_job"


# --- Analyze endpoint tests (run_agent itself is mocked) ---


_CANNED_RESULT = {
    "status": "completed",
    "steps": [{"name": "scrape_job", "status": "success", "duration_ms": 1, "detail": "ok"}],
    "summary": {"company": "TestCo"},
    "full_results": {},
    "errors": [],
    "total_duration_ms": 42,
}

# _run_agent_bg imports run_agent lazily at call time, so patching the source
# module works for both the background and the inline path.
_RUN_AGENT_PATCH = "app.services.agent_graph.run_agent"


class TestAnalyzeEndpoint:
    @pytest.mark.asyncio
    async def test_requires_auth(self, client):
        resp = await client.post(
            "/api/v1/agent/analyze",
            json={"job_url": "https://example.com/job/1", "resume_id": str(uuid.uuid4())},
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_404_for_unknown_resume(self, client, auth_headers):
        resp = await client.post(
            "/api/v1/agent/analyze",
            json={"job_url": "https://example.com/job/1", "resume_id": str(uuid.uuid4())},
            headers=auth_headers,
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_returns_202_then_success(
        self, client, auth_headers, active_resume, fake_task_store
    ):
        with patch(_RUN_AGENT_PATCH, return_value=_CANNED_RESULT) as mock_run:
            resp = await client.post(
                "/api/v1/agent/analyze",
                json={"job_url": "https://example.com/job/1", "resume_id": active_resume},
                headers=auth_headers,
            )

        assert resp.status_code == 202
        body = resp.json()
        assert body["status"] == "PENDING"

        # The pipeline uses both the selected résumé's raw text and its ID.
        assert "Experienced Python engineer" in mock_run.call_args.kwargs["resume_text"]
        assert mock_run.call_args.kwargs["resume_id"] == uuid.UUID(active_resume)

        poll = await client.get(f"/api/v1/agent/task/{body['task_id']}", headers=auth_headers)
        assert poll.status_code == 200
        task = poll.json()
        assert task["status"] == "SUCCESS"
        assert task["result"]["status"] == "completed"
        # The full checklist is pre-registered; the mocked run never flips steps.
        assert task["steps"]["scrape_job"] == "pending"
        assert len(task["steps"]) == 7

    @pytest.mark.asyncio
    async def test_poll_surfaces_scrape_meta(
        self, client, auth_headers, active_resume, fake_task_store
    ):
        # The bg runner mirrors what the scraper read into task meta mid-run,
        # so the client can flag a login-wall stub before the run finishes.
        def fake_run(job_url, resume_text, user_id, on_step=None, *, resume_id):
            if on_step:
                on_step(
                    {
                        "steps_completed": [
                            {
                                "name": "scrape_job",
                                "status": "success",
                                "duration_ms": 1,
                                "detail": "ok",
                            }
                        ],
                        "job_description": "x" * 1200,
                        "job_metadata": {"company": "Acme", "role": "Dev"},
                    }
                )
            return _CANNED_RESULT

        with patch(_RUN_AGENT_PATCH, side_effect=fake_run):
            resp = await client.post(
                "/api/v1/agent/analyze",
                json={"job_url": "https://example.com/job/1", "resume_id": active_resume},
                headers=auth_headers,
            )

        poll = await client.get(
            f"/api/v1/agent/task/{resp.json()['task_id']}", headers=auth_headers
        )
        task = poll.json()
        assert task["meta"] == {"read_chars": 1200, "company": "Acme", "role": "Dev"}
        assert task["steps"]["scrape_job"] == "success"

    @pytest.mark.asyncio
    async def test_failure_reported_via_poll(
        self, client, auth_headers, active_resume, fake_task_store
    ):
        with patch(_RUN_AGENT_PATCH, side_effect=RuntimeError("boom")):
            resp = await client.post(
                "/api/v1/agent/analyze",
                json={"job_url": "https://example.com/job/1", "resume_id": active_resume},
                headers=auth_headers,
            )

        assert resp.status_code == 202
        poll = await client.get(
            f"/api/v1/agent/task/{resp.json()['task_id']}", headers=auth_headers
        )
        task = poll.json()
        assert task["status"] == "FAILURE"
        assert task["error"]
        assert task["result"] is None

    @pytest.mark.asyncio
    async def test_inline_when_store_unavailable(
        self, client, auth_headers, active_resume, no_task_store
    ):
        with patch(_RUN_AGENT_PATCH, return_value=_CANNED_RESULT) as mock_run:
            resp = await client.post(
                "/api/v1/agent/analyze",
                json={"job_url": "https://example.com/job/1", "resume_id": active_resume},
                headers=auth_headers,
            )

        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"
        assert mock_run.call_args.kwargs["resume_id"] == uuid.UUID(active_resume)

    @pytest.mark.asyncio
    async def test_poll_unknown_task_404(self, client, auth_headers, fake_task_store):
        resp = await client.get(f"/api/v1/agent/task/{uuid.uuid4()}", headers=auth_headers)
        assert resp.status_code == 404
