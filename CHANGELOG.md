# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [4.7.0] - 2026-12-21

### Added
- Edit the company, role, and notes on an existing application in Streamlit Tracker.
- Read service metadata at `/api/v1/meta` and the running version at `/health/warm`.

### Changed
- Measure time to the first usable demo control separately from live scoring. Report navigation status and Streamlit connection activity.
- Distinguish cover-letter generation from review failures in the staging smoke test. Report only recognized warning categories.
- Update langchain-ollama to 1.2.0 and bcrypt to 5.1.0.

### Fixed
- Import public job postings whose description appears only in structured JSON-LD.
- Reject new passwords over 72 UTF-8 bytes with a clear message and preserve sign-in for existing accounts after the bcrypt upgrade.

## [4.6.0] - 2026-12-14

### Changed
- Expand the public demo with realistic fictional postings, complete sample analysis, and a formatted tailored résumé preview.
- Restore the product showcase to the landing page with a second demo entry and turn the guest tracker into editable application cards.
- Present Job Match around ranked qualification evidence and preserve the fit score when an optional model step needs a retry.

### Fixed
- Keep the public demo sample and saved match usable while the frontend and API deploy independently. Require live scoring in the hosted browser check.

## [4.5.0] - 2026-12-14

The December 4 checkpoint reached `main` through
[PR #224](https://github.com/deeason7/ai-career-hub/pull/224) and deployed with the
existing 4.4.3 version. The entries here include changes awaiting a release version.
[Deployment evidence](docs/PROJECT_STATUS.md)

### Documentation checkpoint
- Add a fictional-candidate walkthrough with downloadable sample inputs, a review prompt, expected results and recovery guidance.
- Explain the actual demo and diagnostic-only Vercel preview; update deployment, API, security and evaluation references with December 4 evidence.

### Added
- Add a public Streamlit demo with a fictional résumé, live parsing and draft generation, and Job Match on sample postings.
- Run guest and signed-in Streamlit browser checks against a disposable API stack and probe the deployed app every four hours.
- Save Quick Apply drafts and linked wishlist entries in one transaction. Retries of a saved request recover the existing records.
- Add registration, résumé management, job analysis, saved drafts, revisions and TXT/PDF downloads to the Next.js workspace.
- Added the protected Next.js preview, same-origin session and tracker routes, bounded API wake retries and a two-account browser integration check. [PR #217](https://github.com/deeason7/ai-career-hub/pull/217)
- Added independent API and Streamlit runtime checks and explicit manual cleanup controls. [PR #218](https://github.com/deeason7/ai-career-hub/pull/218)
- Split the hosted Qdrant and legacy ChromaDB images. CI audits installed hosted packages and runs the bundled MiniLM scorecard offline. [PR #219](https://github.com/deeason7/ai-career-hub/pull/219)

### Fixed
- Isolate Streamlit imports from cached modules retained after a reload.
- Report retrieval and rebuild options for the selected résumé. Show unavailable and flagged draft reviews separately and confirm the reviewed draft before export.
- Keep unfinished refinements out of draft activation and branching. Accept a retry key to prevent duplicate revisions when the initial response is lost.
- Delete résumé and letter vector chunks after their SQL records are removed. Scope semantic search to current SQL records so stale vectors stay out of results.
- Consume refresh tokens atomically while Redis is healthy and preserve a concurrent browser refresh's cookies.
- Index cover letters and job descriptions under distinct vector identities and preserve those identities when updating one document.
- Clear account-specific Streamlit state before signing in as a different user.
- Select résumés by ID, preserve the posting and résumé from Job Match when opening Cover Letter, and restrict generation retrieval to the selected résumé.
- Accept valid UTF-8 résumé text and pass the résumé contents to the fallback parser.
- Preserve posting lines through ATS scoring and normalize weighted keyword coverage so missing skills cannot produce a perfect keyword score.
- Paginate Streamlit tracker and saved-letter history. Make saved-letter previews read-only and export the displayed active text. Validate tracker updates and stamp applied dates on the API.
- Verify the mirrored backend tree and current Alembic schema during API deployment. Report Streamlit availability in a separate check.
- Update Transformers to 5.10.1 after PyPI yanked 5.10.0.
- Update LangGraph to 1.2.14 and its SDK to 0.4.6 for upstream authorization-filter and remote-streaming path fixes; verify graph/task regressions, installed production versions and offline scoring in Docker.
- Update PyJWT to 2.15.0 so deeply nested token headers are rejected through the normal invalid-credential path; add access/refresh and HTTP rejection regressions, verified in the full PostgreSQL-backed Docker suite.
- Frontend API-configuration smoke tests load an isolated module so cached imports cannot make results depend on test order or the configured host URL.
- Preserve the rotated refresh cookie in the frontend so repeated silent renewal does not reuse a revoked token.
- Public dependency health failures expose exception classes instead of connection details; local Compose ports bind to localhost and AWS Compose requires a nonempty Redis password, loaded consistently by deploy, rollback and boot commands.
- Deployment and keep-warm probes check the actual Streamlit runtime and semantic encoder, catching sleeping hosting pages and degraded ATS scoring that previously passed health checks.
- Production images export the embedding model to an explicit local directory and verify offline inference as the serving user during the build.
- A valid zero semantic similarity retains the normal scoring weights. Job Match and Quick Apply display the weights actually used and explain when scoring falls back to keywords and structure.
- Temporary profile and token-refresh failures preserve the sign-in session and offer a retry instead of clearing credentials or crashing startup.
- Job descriptions are sanitized before cover-letter QA review, matching the generation path.

### Changed
- Add a dated dependency review, distinguish the tested package inventory from GitHub's default-branch alerts, and prioritize remaining security remediation before release.
- Refresh all six README guides with a product overview, sample application walkthrough, verified setup commands, and clearer navigation. Retire the duplicate Cloudflare scheduler source and separate branch publication from deployment.
- Product-first documentation now separates fit review, saved applications and tracking, with a housekeeping checkpoint and an evidence-driven refactoring plan. API polling and retention documentation match the current implementation.
- Remove unused frontend PDF/DOCX parsers and redundant source scaffolding; align hooks and tooling pins.
- CI checks local documentation links, heading anchors and five release markers. Release preparation validates all edits before writing and keeps only the latest summary in README.
- Frontend tests now run in CI and gate both deployment targets alongside backend tests.
- The evaluation workflow fails on calibrated scoring regressions by default; measurement-only runs remain opt-in.
- Hosting, privacy, deployment and project-status documentation reflects the active managed-provider stack and separates measured outcomes from unverified claims.

## [4.4.3] - 2026-08-22

### Added
- An offline evaluation harness (`backend/evals/`) measures the ATS scorer against a labeled corpus of resume/job pairs — ranking separation, monotonicity when a required skill is added, invariance to presentation changes, and a check that the semantic channel is active. `make evals` prints a scorecard; the `Evals` workflow runs the same suite on dispatch.

### Fixed
- The image pins the sentence-transformers cache to a writable path and includes the model weights. Local image checks passed, but the post-release hosted smoke still reported keyword-only fallback; production semantic-model loading remained unresolved.
- Recruiting boilerplate no longer affects a score. EEO statements and benefits lists were stripped before keyword matching but not before semantic scoring; both channels now score the same cleaned posting.

## [4.4.2] - 2026-08-21

### Fixed
- Deleting a resume or a cover letter no longer fails on its own child rows. Both `cover_letters.resume_id` and `cover_letter_revisions.cover_letter_id` are `NOT NULL`, but the relationships carried no delete cascade, so the ORM's default behaviour — detach the children by nulling their foreign key — raised a not-null violation. The relationships now declare the cascade explicitly, deferring to the database's `ON DELETE CASCADE` where one is already defined. This left the nightly lifecycle cleanup failing every run once the first documents reached their 15-day TTL, and returned HTTP 500 from `DELETE /resumes/{resume_id}` whenever the resume had a cover letter attached.
- The lifecycle endpoint reports the failing exception class in its response and logs the traceback, instead of returning a bare 500 that told the nightly job nothing about what went wrong.

### Changed
- Documentation points the live deployment at the free tier; the AWS environment is documented as hibernated — deprovisioned to $0/month and fully recreatable from `infra/scripts/`.
- The keep-warm workflow keeps the lifecycle endpoint's response body in its run log rather than discarding it.

## [4.4.1] - 2026-07-17

### Changed
- Default Groq model is now `openai/gpt-oss-20b` — Groq is decommissioning `llama-3.1-8b-instant` on 2026-08-16, and this is its recommended replacement (same JSON-mode structured-output support the app relies on).
- Deploys are per-target switches: the AWS job runs only when the `AWS_DEPLOY_ENABLED` repository variable is `true` (mirroring `FREE_DEPLOY_ENABLED`), and the pipeline accepts manual `workflow_dispatch` runs — either target can be paused or re-armed without editing the workflow.
- The free-tier deploy verifies itself: after uploading to the Space it waits for the rebuild to reach a running state, then requires a healthy `/health/warm` (db and vector ok, redis ok or disabled) before the job goes green — an upload that never becomes a working deployment now fails the pipeline instead of passing silently.

### Fixed
- Rate limiting fails open instead of failing closed: if the limiter's Redis storage dies, slowapi now falls back to per-process in-memory counting (`in_memory_fallback_enabled` + `swallow_errors`) rather than raising on every decorated route — a dead Redis used to turn login, register, and every other rate-limited endpoint into HTTP 500s while `/health` stayed green. A regression test drives requests against a dead store and asserts they keep answering 200/429, never 500.
- Per-IP rate limits key on the real client behind proxies: uvicorn now trusts `X-Forwarded-For` (`--proxy-headers`, safe because the app is only ever reachable through nginx or the Space router), and nginx sends `$remote_addr` — replacing the client-appendable `$proxy_add_x_forwarded_for` — so limits and hashed audit-log IPs track the visitor instead of collapsing every user into the proxy hop's single bucket.

## [4.4.0] - 2026-07-06

### Added
- Guided product tour: a Back/Next rail that walks every page of the live app in journey order, re-syncs if you wander, can seed a sample job description, and restarts from the sidebar; Home offers it to newcomers.
- Animated feature showcase on the sign-in screen — the landing now tells the whole product story (resumes + retrieval, ATS scoring, judged cover letters, skill gap, the Quick Apply agent, and the tracker) in pure CSS, with scroll-driven reveals where the browser supports them.

## [4.3.2] - 2026-07-06

### Added
- Scheduled keep-warm + daily lifecycle cron via GitHub Actions (`.github/workflows/keepwarm.yml`); the Cloudflare Worker under `infra/keep-warm/` remains as a documented alternative scheduler.
- Boot-time warning when a configured Redis is unreachable — each client's database is probed once at startup, so a dead or misconfigured Redis is one log line instead of a surprise on the first request that needs it.

### Changed
- `/health/warm` reports `db` and `redis` as `{status, detail}` objects like the vector block — a failing dependency now names its exception instead of a bare `"down"`. Both keep-warm schedulers accept the old and new shapes.
- The shared Redis clients verify connections idle for more than 30 seconds before reusing them (`health_check_interval`), so provider-reaped idle connections reconnect instead of failing the first command after a quiet gap.
- `VECTOR_BACKEND` is validated against the supported set (`chroma`, `qdrant`) at startup, and `/health/warm` now reports the vector store that was actually selected rather than the configured string, so a typo fails fast instead of silently falling back to Chroma.
- Resume parsing runs through the same schema-validated structured-output path as the other AI features, so a malformed model response is caught and marked instead of slipping through as raw text.
- Bumped `qdrant-client` to 1.18.0 to match the managed cluster and clear the client/server version-skew warning.

### Fixed
- The keep-warm probe retries before alerting: free-tier datastores can drop idle connections between pings and read "down" for a single sample, which turned one 2-second Redis blip into a failure email.
- The Resumes page no longer crashes when the backend is unreachable or cold — it now shows an honest "couldn't reach the server / still waking up" state with a retry, matching the dashboard.

## [4.3.1] - 2026-07-03

### Fixed
- Redis clients now work on single-database providers: the task-store and token-deny-list DB indexes are overridable via `REDIS_DB_TASKS` / `REDIS_DB_DENYLIST` (Upstash rejects `SELECT` above database 0), and passwords are URL-quoted in every connection URL so special characters can't corrupt the parse.

## [4.3.0] - 2026-07-02

Managed-provider portability: a pluggable vector backend, TLS datastores, and a keep-warm probe.

### Added
- Pluggable vector store: `VECTOR_BACKEND=qdrant` selects a Qdrant backend alongside the default ChromaDB, using a single collection with a mandatory per-user payload filter for tenant isolation and deterministic point ids for idempotent re-embedding (`QDRANT_URL` · `QDRANT_API_KEY` · `QDRANT_COLLECTION`).
- `GET /health/warm` — a deep warm-up probe that exercises Postgres, Redis, and the vector store; unauthenticated, rate-limited, and always `200` with per-dependency status, for keeping managed free-tier services resident.
- TLS options for hosted datastores: `DB_SSLMODE` appends a Postgres `sslmode`, and `REDIS_SSL` switches Redis connections to `rediss://` (e.g. Neon, Upstash).
- Free-tier deployment guide (Hugging Face Spaces + Streamlit Community Cloud) alongside the existing AWS path.

### Changed
- Migrated the LLM stack to langchain-core / langgraph 1.x, moving the Ollama fallback onto the split-out `langchain-ollama` package.

### Security
- Cleared outstanding dependency advisories surfaced by `pip-audit` through the langchain 1.x upgrade.

## [4.2.0] - 2026-06-15

Async analysis, resilience under rate limits, and refine branching.

### Added
- Async job-match analysis: `POST /api/v1/analysis/job-match` returns `202` with a task id, and `GET /api/v1/analysis/task/{task_id}` polls status with live per-step progress. State is held in a Redis task store with one hash field per step, so parallel workers never clobber a shared blob.
- Async agentic analysis: `POST /api/v1/agent/analyze` returns `202`, and `GET /api/v1/agent/task/{task_id}` streams a live step checklist. The seven-step pipeline runs as a background task; the UI renders from polled state and survives navigating away mid-run.
- Refine a cover letter from any past revision via an optional `base_version`; revision lineage is tracked through a self-referencing parent link (migration `011`).
- `LLMRateLimitedError` plus an `on_busy` callback that surfaces a "model busy — retrying" status in the UI.
- Resume parse failures persist a `parse_failed` marker that surfaces an honest warning instead of an empty analysis.

### Changed
- `POST /api/v1/agent/analyze` is now rate-limited to 5/min and runs on an async session.
- The job-match fan-out is serialised to fit the provider token-per-minute budget (parallel calls would trip the limiter).
- ATS keyword extraction strips EEO/benefits boilerplate, applies a tech-term whitelist (`ai`, `ml`, `ci`…), and de-duplicates phrase n-grams, so matched and missing keywords read like real skills rather than posting noise.
- `call_structured` backs off on provider `429`s with capped exponential retry, honouring the server `Retry-After`.

### Fixed
- The session no longer drops on reload or in a duplicate tab — a bounded wait-for-hydration gate restores the cookie-bridged session before concluding logged-out.

## [4.1.0] - 2026-06-05

Agentic pipeline, RAG, and a release-hardening sweep.

### Added
- Agentic analysis pipeline (LangGraph): one job URL drives scrape → company research → ATS score → skill-gap → cover letter → interview questions in a single run (`POST /api/v1/agent/analyze`).
- Retrieval-augmented generation (ChromaDB): persistent per-user vector collections; resumes auto-embed on upload, cover letters and job descriptions are indexed after generation, with a FAISS fallback (`/api/v1/rag/stats` · `/search` · `/reindex`).

### Changed
- Content-Security-Policy scoped so the strict `default-src 'none'` no longer breaks the API docs in development.

### Security
- Prompt-injection guard broadened: role labels matched at any line start, LLaMA 3 chat-template tokens, and "ignore previous instructions" override phrases — on both the local and n8n dispatch paths.
- Constant-time secret comparison (`hmac.compare_digest`) for the admin and n8n webhook shared secrets.
- SSRF hardening on job-URL import: resolve and validate the target host IP, reject private/loopback/link-local/metadata ranges, and re-validate every redirect hop.

### Fixed
- Stuck-generation reaper: a `started_at` timestamp plus a watchdog that fails cover letters orphaned in `processing` by a restart or instance sleep.
- Refinement version numbers are assigned under a row lock; the generation poll returns `404` for an unknown or expired task; a job-description minimum length is enforced.
- Frontend: access-token refresh on `401` to prevent silent logouts, dashboard cold-start handling with honest error states, and login/register timeouts.
- Widened the `alembic_version` column so a fresh-from-empty migration run succeeds.

## [4.0.2] - 2026-06-02

Code cleanup and security hardening.

### Security
- Password minimum raised from 8 to 12 characters.
- Three new security headers: `X-Permitted-Cross-Domain-Policies`, `Cross-Origin-Resource-Policy`, `Cross-Origin-Opener-Policy`.
- Audit log expanded: `auth.register` and `auth.login.failed` events are now captured (brute-force detection).
- Prompt-injection regex expanded to cover LLaMA 2 / Mixtral delimiters: `[INST]`, `[/INST]`, `<<SYS>>`, `<</SYS>>`, `<|im_end|>`.

### Added
- New test files: `test_security_headers.py`, `test_password_policy.py`.

### Changed
- Consolidated comments and multi-line docstrings to concise one-line summaries across seven backend files.

## [4.0.1] - 2026-05-31

Authentication fix and branch sync.

### Fixed
- `verify_token` tuple unpack in `deps.py` (a production `AttributeError`).
- Seven frontend bugs: cookie `TypeError` crash, sidebar visible to guests, logout token revocation, PDF N+1 requests, a 502 crash, the register hint, and a stray component banner.

### Changed
- Synced `develop` with `main` (it had fallen five commits behind after v4.0.0).

## [4.0.0] - 2026-05-20

OWASP hardening, auto-tracker, the refinement system, and a modular frontend.

### Added
- 15-day document lifecycle with expiry badges and nightly cleanup.
- Application tracker auto-populated from cover-letter generation via LLM metadata extraction.
- Cover-letter refinement: targeted edit commands, full revision history, one-click rollback.
- Streamlit frontend refactored from a 1,235-line monolith into a modular `pages/` architecture, with toast notifications and a shared `components.py` layer.

### Security
- OWASP A03/A07/A09 hardening: prompt-injection sanitisation, rate limiting, and audit logging with SHA-256 IP hashing.
- SSRF protection on the job-URL import endpoint.
- Dependency scanning via `pip-audit` in CI.

## [3.0.0] - 2026-04-13

Structured output and orchestration.

### Added
- Structured LLM output via `instructor` + Pydantic v2 (typed, validated contracts).
- AI-as-a-Judge QA layer — honesty/tone scoring with auto-regeneration (up to 2× retries).
- n8n Cloud workflow orchestration — event-driven webhooks with graceful fallback to local `BackgroundTasks`.
- Automated CD: GitHub Actions → ECR → EC2 via SSM.

## [2.6.0] - 2026-04-11

Business-hours scheduling and CI.

### Added
- EventBridge Scheduler: start 9 AM / stop 6 PM ET, Mon–Fri.
- Pre-commit hooks: ruff lint + format plus file hygiene.
- CI: ruff check + format + pytest in GitHub Actions.

## [2.5.0] - 2026-04-11

Performance and reliability.

### Changed
- Lambda EC2 + RDS status checks parallelised (~400 ms versus ~1.3 s).
- gzip compression on nginx for JS/CSS/JSON.
- Streamlit starts on `service_started` for an earlier warm-up.

### Added
- Wake page: DNS poll with a manual button fallback.

## [2.0.0] - 2026-04-11

AWS production deployment.

### Changed
- Migrated from Render/Supabase to AWS EC2 + RDS.
- Replaced Celery with FastAPI `BackgroundTasks`.

### Added
- Secrets managed via AWS SSM Parameter Store.
- Wake-on-Visit infrastructure (Route 53 failover → CloudFront → Lambda).

### Security
- Hardened IAM — least-privilege policies, MFA, IMDSv2.

[Unreleased]: https://github.com/deeason7/ai-career-hub/compare/v4.4.3...develop
[4.2.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v4.2.0
[4.1.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v4.1.0
[4.0.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v4.0.0
[3.0.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v3.0.0
[2.6.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v2.6.0
[2.5.0]: https://github.com/deeason7/ai-career-hub/releases/tag/v2.5.0
