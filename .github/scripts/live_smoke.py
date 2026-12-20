"""Verify the signed-in and guest model paths on a disposable stack."""

import argparse
import sys
import time
import uuid

import requests
from readiness import ats_problems, dependency_problems

RESUME = """Jordan Reyes
Austin, TX | jordan.reyes@example.com | (512) 555-0193

SUMMARY
Backend engineer with four years building Python web services and data pipelines.

EXPERIENCE
Software Engineer, Larkspur Analytics - 2022 to present
- Built FastAPI microservices backed by PostgreSQL and Redis serving 40k daily requests
- Cut p95 latency 38% by moving report generation onto async workers with Redis caching
- Containerized the stack with Docker Compose and wired GitHub Actions CI around pytest

Junior Developer, Bellwether Systems - 2020 to 2022
- Maintained Django REST endpoints and wrote ETL jobs in Python and SQL
- Added integration tests that caught three production regressions in the first quarter

SKILLS
Python, FastAPI, Django, PostgreSQL, Redis, Docker, GitHub Actions, pytest, SQL, REST APIs

EDUCATION
B.S. Computer Science, Texas State University, 2020
"""

JOB_DESCRIPTION = """Backend Engineer

We are hiring a backend engineer to build and operate Python services.

Responsibilities:
- Design REST APIs with FastAPI and keep them fast and reliable
- Model data in PostgreSQL and manage caching with Redis
- Ship through Docker and CI/CD pipelines with solid pytest coverage

Requirements:
- 3+ years of Python backend experience
- Production experience with FastAPI or Django, PostgreSQL, and Docker
- Comfort owning services end to end, from schema to deploy
"""


def fail(step: str, detail: str = "") -> None:
    print(f"\nFAIL at {step}: {str(detail)[:400]}")
    sys.exit(1)


def expect(resp: requests.Response, step: str, codes: tuple[int, ...]) -> dict:
    if resp.status_code not in codes:
        fail(step, f"HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError:
        fail(step, "non-JSON response")
    if not isinstance(data, dict):
        fail(step, "expected a JSON object")
    return data


def wait_for_health(base: str) -> None:
    # First hit doubles as the wake-up call on a suspended free tier; only give
    # up if the stack stays unhealthy across three spaced attempts.
    for attempt in range(1, 4):
        if attempt > 1:
            time.sleep(30)
        try:
            resp = requests.get(f"{base}/health/warm", timeout=60)
            body = resp.json()
            problems = dependency_problems(body, require_redis=True)
            if resp.status_code == 200 and not problems:
                print("health: all required dependencies ready")
                return
            print(f"attempt {attempt}: unhealthy — {problems}")
        except (requests.RequestException, ValueError) as exc:
            print(f"attempt {attempt}: {type(exc).__name__}")
    fail("health gate", "stack stayed unhealthy across 3 attempts")


def check_demo(api: str, pause: int = 0) -> None:
    for path, payload, field in (
        ("resume", None, "full_name"),
        ("letter", {"job_id": "platform"}, "text"),
        ("tailored-resume", {"job_id": "platform"}, "text"),
    ):
        # Each operation consumes its own budget. Never replay an uncertain POST.
        if pause:
            time.sleep(pause)
        try:
            resp = requests.post(
                f"{api}/demo/{path}", json=payload, timeout=65, allow_redirects=False
            )
        except requests.RequestException:
            fail(f"demo {path}", "connection failed or timed out")
        output = expect(resp, f"demo {path}", (200,))
        if output.get("mode") == "saved":
            reason = output.get("reason")
            if reason not in (
                "busy",
                "budget_disabled",
                "daily_limit",
                "budget_unavailable",
                "provider_unavailable",
            ):
                reason = "unknown"
            fail(f"demo {path}", f"saved fallback ({reason})")
        value = output.get(field)
        if (
            output.get("mode") != "live"
            or not isinstance(value, str)
            or not value.strip()
        ):
            fail(f"demo {path}", "missing live model output")
        print(f"demo {path}: live output available")
        if path == "letter":
            verdict = output.get("qa_status")
            if verdict not in ("passed", "flagged"):
                fail("demo letter QA", "review verdict unavailable")
            print(f"demo letter QA: {verdict}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", required=True, help="Disposable API stack base URL"
    )
    parser.add_argument("--letter-timeout", type=int, default=300)
    parser.add_argument("--check-demo", action="store_true")
    parser.add_argument(
        "--demo-pause", type=int, default=0, help="seconds before each sample request"
    )
    args = parser.parse_args()
    if not 0 <= args.demo_pause <= 60:
        parser.error("--demo-pause must be between 0 and 60 seconds")

    base = args.base_url.rstrip("/")
    api = f"{base}/api/v1"
    started = time.monotonic()

    print("probing the disposable API")
    wait_for_health(base)

    tag = uuid.uuid4().hex[:10]
    email = f"smoke-{tag}@example.com"
    password = f"Probe-{uuid.uuid4().hex[:12]}9"  # 12+ chars, digit, uppercase, symbol

    resp = requests.post(
        f"{api}/auth/register",
        allow_redirects=False,
        json={"email": email, "password": password, "full_name": "Smoke Probe"},
        timeout=60,
    )
    expect(resp, "register", (200, 201))
    print("registered fixture account")

    resp = requests.post(
        f"{api}/auth/login",
        allow_redirects=False,
        data={"username": email, "password": password},
        timeout=60,
    )
    token = expect(resp, "login", (200,)).get("access_token")
    if not token:
        fail("login", "no access_token in response")
    auth = {"Authorization": f"Bearer {token}"}
    print("logged in")

    resp = requests.post(
        f"{api}/resumes/upload",
        allow_redirects=False,
        data={"name": "Smoke Probe Resume"},
        files={"file": ("resume.txt", RESUME.encode(), "text/plain")},
        headers=auth,
        timeout=240,
    )
    resume = expect(resp, "resume upload", (200, 201))
    resume_id = resume.get("id")
    if not resume_id:
        fail("resume upload", "missing resume id")
    print("resume uploaded")

    resp = requests.post(
        f"{api}/ai/ats-score",
        allow_redirects=False,
        json={"resume_id": resume_id, "job_description": JOB_DESCRIPTION},
        headers=auth,
        timeout=120,
    )
    ats = expect(resp, "ats score", (200,))
    score = ats.get("score")
    problems = ats_problems(ats)
    if problems:
        fail("ats score", "; ".join(problems))
    print(f"ats score {score}")

    resp = requests.post(
        f"{api}/cover-letters/generate",
        allow_redirects=False,
        json={"resume_id": resume_id, "job_description": JOB_DESCRIPTION},
        headers=auth,
        timeout=60,
    )
    letter = expect(resp, "generate", (202,))
    task_id = letter.get("task_id")
    if not task_id:
        fail("generate", "missing task id")
    print("generation accepted")

    # Completion requires a nonempty result. The deadline also bounds failed or
    # interrupted runs that never produce one.
    deadline = time.monotonic() + args.letter_timeout
    body = {}
    while time.monotonic() < deadline:
        time.sleep(5)
        resp = requests.get(
            f"{api}/cover-letters/task/{task_id}", headers=auth, timeout=60
        )
        body = expect(resp, "poll", (200,))
        if body.get("status") == "FAILURE":
            fail("letter generation", "worker reported failure")
        if body.get("result"):
            break
    else:
        fail("letter wait", f"no completed draft after {args.letter_timeout}s")

    text = body["result"]
    if not isinstance(text, str) or len(text.strip()) < 200:
        fail("letter content", "missing or short letter")
    print("signed-in letter: live output available")
    check_review(body.get("qa"), body.get("qa_review_status"))

    if args.check_demo:
        check_demo(api, args.demo_pause)

    print(
        f"\nPASS — {len(text)}-char letter in {time.monotonic() - started:.0f}s total"
    )


def check_review(qa: object, status: object = None) -> None:
    if status == "unavailable":
        fail("letter QA", "review reported unavailable by API")
    if status not in ("passed", "flagged", None):
        fail("letter QA", "invalid review status")
    if qa is None:
        fail("letter QA", "review scores missing")
    if not isinstance(qa, dict) or not all(
        type(qa.get(key)) is int and 1 <= qa[key] <= 10
        for key in ("honesty_score", "tone_score")
    ):
        fail("letter QA", "invalid review scores")
    print(f"qa honesty {qa['honesty_score']}/10, tone {qa['tone_score']}/10")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException:
        fail("transport", "connection failed or timed out")
