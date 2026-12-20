"""Job posting extraction tests using fictional HTML and mocked HTTP responses."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services import job_scraper

_POSTING_URL = "https://jobs.example.test/platform-engineer"
_LINKEDIN_URL = "https://www.linkedin.com/jobs/view/123"
_DESCRIPTION = (
    "Build Python services with the platform team. Maintain PostgreSQL and improve monitoring."
)
_META_DESCRIPTION = (
    "View this platform engineering role. Create an account to read the complete job posting."
)


def _json_ld_script(value):
    return f'<script type="application/ld+json">{json.dumps(value)}</script>'


def _meta_description():
    return f'<meta property="og:description" content="{_META_DESCRIPTION}">'


async def _fetch_page(monkeypatch, html, url=_POSTING_URL, status_code=200):
    response = httpx.Response(status_code, text=html)
    monkeypatch.setattr(job_scraper, "_get_validated", AsyncMock(return_value=response))
    return await job_scraper.fetch_job_description(url)


@pytest.mark.parametrize(
    ("url", "source"), [(_POSTING_URL, "json_ld"), (_LINKEDIN_URL, "linkedin")]
)
async def test_structured_posting_takes_priority_over_meta(monkeypatch, url, source):
    posting = {
        "@type": "JobPosting",
        "title": "Platform Engineer",
        "hiringOrganization": {"name": "Example Labs"},
        "description": f"<p>{_DESCRIPTION}</p><ul><li>Write integration tests.</li></ul>",
    }
    html = _json_ld_script(posting) + _meta_description()

    result = await _fetch_page(monkeypatch, html, url)

    assert result == {
        "success": True,
        "job_description": (
            f"Job Title: Platform Engineer\n\nCompany: Example Labs\n\n{_DESCRIPTION}"
            "\nWrite integration tests."
        ),
        "source": source,
        "warning": None,
    }


async def test_structured_graph_skips_malformed_and_unusable_nodes(monkeypatch):
    html = '<script type="application/ld+json">{broken</script>' + _json_ld_script(
        [
            None,
            {"@type": "JobPosting", "description": {"text": _DESCRIPTION}},
            {
                "@graph": [
                    {"@type": "JobPosting", "title": "No description"},
                    {
                        "@type": ["Thing", "https://schema.org/JobPosting"],
                        "description": _DESCRIPTION,
                    },
                ]
            },
        ]
    )

    result = await _fetch_page(monkeypatch, html)

    assert result["source"] == "json_ld"
    assert result["job_description"] == _DESCRIPTION


async def test_short_structured_description_falls_back_to_meta(monkeypatch):
    posting = {
        "@type": "JobPosting",
        "title": "Senior Platform Engineering and Developer Infrastructure Lead",
        "description": "<p>Apply now</p>",
    }
    html = _json_ld_script(posting) + _meta_description()

    result = await _fetch_page(monkeypatch, html)

    assert result["source"] == "meta"
    assert result["job_description"] == _META_DESCRIPTION


async def test_page_paragraph_fallback_excludes_noise(monkeypatch):
    body = _DESCRIPTION + " Document testing procedures for the teams that operate the services."
    html = f"<nav><p>{body} Navigation text.</p></nav><main><p>{body}</p></main>"

    result = await _fetch_page(monkeypatch, html)

    assert result["source"] == "html"
    assert result["job_description"] == body


async def test_linkedin_description_fallback_takes_priority_over_meta(monkeypatch):
    html = f'<div class="description__text">{_DESCRIPTION}</div>' + _meta_description()

    result = await _fetch_page(monkeypatch, html, _LINKEDIN_URL)

    assert result["source"] == "linkedin"
    assert result["job_description"] == _DESCRIPTION
    assert result["warning"] is None


async def test_linkedin_meta_fallback_suggests_pasting_the_posting(monkeypatch):
    result = await _fetch_page(monkeypatch, _meta_description(), _LINKEDIN_URL)

    assert result["source"] == "meta"
    assert result["job_description"] == _META_DESCRIPTION
    assert "pasting the job description manually" in result["warning"]


@pytest.mark.parametrize("status_code", [200, 403, 999])
async def test_unavailable_linkedin_posting_suggests_pasting_the_posting(monkeypatch, status_code):
    with pytest.raises(job_scraper.JobFetchError, match=r"(?i)please paste .* manually"):
        await _fetch_page(monkeypatch, "<h1>Log in</h1>", _LINKEDIN_URL, status_code)
