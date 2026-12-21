# API Reference

HTTP API reference, reviewed against `e4364e7` on 2026-12-04. That source was deployed
while retaining v4.4.3; see [deployment evidence](PROJECT_STATUS.md) for the distinction
between the current deployment and the August tag.

For an interactive, always-current version, browse the auto-generated OpenAPI docs
at `/docs` (Swagger UI) when running locally. The raw schema is served at
`/api/v1/openapi.json`. In production the docs UI is disabled.

- [Base URL & versioning](#base-url--versioning)
- [Authentication](#authentication)
- [Conventions](#conventions)
- [Rate limits](#rate-limits)
- [Asynchronous jobs](#asynchronous-jobs)
- [Endpoints](#endpoints)
  - [Health & meta](#health--meta)
  - [Authentication](#authentication-auth)
  - [Resumes](#resumes-resumes)
  - [Cover letters](#cover-letters-cover-letters)
  - [AI tools](#ai-tools-ai)
  - [Analysis](#analysis-analysis)
  - [Agent](#agent-agent)
  - [Job tracker](#job-tracker-jobs)
  - [RAG](#rag-rag)
  - [Admin](#admin-admin)
  - [Webhooks](#webhooks-webhooksn8n)

---

## Base URL & versioning

All application endpoints are mounted under a versioned prefix:

```
https://deeason-careerhub.hf.space/api/v1   # live (free-tier deployment)
http://localhost:8000/api/v1                # local Docker
```

Health probes use `GET /health` and `GET /health/warm` outside the versioned
prefix. Service metadata is available at both `GET /` and `GET /api/v1/meta`.

The API is versioned in the URL path. Breaking changes are introduced under a new
prefix (`/api/v2`) rather than mutating `/api/v1`.

---

## Authentication

The [Next.js preview](../web/README.md) exposes selected same-origin session and
tracker routes. It keeps access and refresh tokens in HttpOnly cookies and signs
per-client rate-limit proofs server-side. Public previews default to readiness
reads only; this does not change the FastAPI bearer-token contract below.

The API uses **JWT bearer tokens** for stateless request authentication, plus an
**HttpOnly refresh cookie** for silent token renewal.

| Token | Transport | Lifetime | Purpose |
|---|---|---|---|
| Access token | `Authorization: Bearer <jwt>` header | 60 minutes by default | Authorises each API call |
| Refresh token | `refresh_token` HttpOnly cookie | 7 days | Mints new access tokens |

**Flow:**

1. `POST /auth/login` with form credentials → returns an access token in the body
   and sets the refresh cookie.
2. Send the access token as `Authorization: Bearer <token>` on every protected
   request.
3. When the access token expires, call `POST /auth/refresh` with the refresh cookie.
   Save both the new access token and the rotated refresh cookie for subsequent requests.
4. `POST /auth/logout` attempts to revoke the supplied access and refresh tokens
   through the Redis denylist, then clears the refresh cookie.

Protected requests check the token, user and revocation denylist. Revocation
deliberately fails open when Redis is unavailable; revoked tokens can remain usable
until expiry during that outage. Rotation is not atomic under concurrent requests.

The Streamlit client calls the API server-to-server. It retains the refresh cookie
in server-side session state and stores the access token separately in a JavaScript-
readable browser cookie. A fresh Streamlit session can restore only an unexpired
access token. See [Security](../SECURITY.md) for these session-storage limits.

Two machine-to-machine endpoints use a **shared secret header** instead of JWT:

| Endpoint | Header |
|---|---|
| `POST /admin/lifecycle/run` | `X-Admin-Secret` |
| `PUT /webhooks/n8n/cover-letters/{id}/callback` | `X-Webhook-Secret` |

---

## Conventions

- **Request bodies** are JSON (`Content-Type: application/json`) unless noted.
  Resume upload uses `multipart/form-data`; login uses
  `application/x-www-form-urlencoded` (OAuth2 password form).
- **IDs** are UUIDs.
- **Timestamps** are ISO 8601 (UTC).
- **Errors** follow FastAPI's shape:

  ```json
  { "detail": "Human-readable message" }
  ```

  Validation errors (`422`) return the standard FastAPI list of field errors.

| Status | Meaning |
|---|---|
| `200 OK` | Success |
| `201 Created` | Resource created |
| `202 Accepted` | Async job queued — poll for the result (see below) |
| `204 No Content` | Success, no body |
| `401 Unauthorized` | Missing / invalid / revoked token |
| `403 Forbidden` | Inactive user, or bad admin/webhook secret |
| `404 Not Found` | Resource not found or not owned by the caller |
| `422 Unprocessable Entity` | Request body or query failed validation |
| `429 Too Many Requests` | Rate limit exceeded |
| `502 Bad Gateway` | Upstream LLM call failed |
| `503 Service Unavailable` | Backing service (LLM / queue) temporarily busy |

All data endpoints are **scoped to the authenticated user**. Requesting another
user's resource returns `404`, not `403`, so the API never confirms the existence
of resources you do not own.

---

## Rate limits

Limits are enforced per client by `slowapi` (Redis-backed in production). Exceeding
a limit returns `429`. Limits are disabled in the test suite (`TESTING=true`).

| Endpoint | Limit |
|---|---|
| `POST /auth/register` | 3 / min |
| `POST /auth/login` | 5 / min |
| `POST /auth/refresh` | 20 / min |
| `POST /cover-letters/generate` | 5 / min |
| `POST /cover-letters/{id}/refine` | 5 / min |
| `POST /ai/ats-score` | 20 / min |
| `POST /ai/skill-gap` | 20 / min |
| `POST /ai/interview-questions` | 20 / min |
| `POST /ai/fetch-job` | 10 / min |
| `POST /analysis/job-match` | 20 / min |
| `POST /agent/analyze` | 5 / min |

---

## Asynchronous jobs

There are three distinct asynchronous contracts. Background execution runs in the
API process; stored status does not make work durable across a process restart.

| Operation | Accepted response | State and polling |
|---|---|---|
| `POST /analysis/job-match` | `202`, `task_id`, `status: PENDING` | Redis, one-hour TTL; `GET /analysis/task/{task_id}` |
| `POST /agent/analyze` | `202`, `task_id`, `status: PENDING` | Redis, one-hour TTL; `GET /agent/task/{task_id}` |
| `POST /cover-letters/generate` | `202`, saved letter with `task_id` and `status: processing` | PostgreSQL letter row; `GET /cover-letters/task/{task_id}` |
| `POST /cover-letters/{id}/refine` | `202`, revision row; **no task ID** | `GET /cover-letters/{id}/revisions`; inspect the returned revision's QA fields |

Task polling uses uppercase `PENDING`, `STARTED`, `SUCCESS`, `FAILURE`:

```json
{
  "task_id": "example-id",
  "status": "STARTED",
  "steps": {"ats": "done", "skill_gap": "running", "interview": "pending"},
  "result": null,
  "error": null
}
```

Analysis and agent routes fall back to an inline `200` result when Redis cannot
create task state. Their polling routes return `503` for a store outage and `404`
for unknown, expired or foreign tasks. Cover-letter polling reads SQL, maps the
letter's lowercase status to the uppercase task contract, and has no Redis TTL.

Refinement creates a revision with empty `generated_text`. The background work
fills in the draft and any available QA results together. A revision with an empty
draft remains unavailable for activation or branching. Clients stop polling after
a bounded wait and show the outstanding result. An explicit stored failure state
and reconciliation of older placeholder rows remain follow-up work.

---

## Endpoints

### Health & meta

#### `GET /`
Service metadata. **No auth.** The same JSON is available at `GET /api/v1/meta`.
Use the versioned route for clients that need service metadata independently of the homepage.
The example shows a development server. In production, `docs` is `null`.

```json
{ "service": "AI Career Hub", "version": "4.7.0", "status": "healthy", "docs": "/docs" }
```

#### `GET /health`
Liveness probe. **No auth.** Returns `{ "status": "ok" }`.

#### `GET /health/warm`

The response includes the running API `version` alongside the dependency checks.
Monitoring falls back to the root JSON only for older builds with no version field.
The response includes `web_proxy`: `ok` when a valid signed client proof
was verified, otherwise `unverified`. This signal is required by the Vercel
production readiness gate; it does not replace authentication or datastore checks.
Production Hugging Face builds stamped by Pipeline also report `source_tree`, the Git tree
ID of the mirrored `backend/` directory. Clients can omit that expectation for
local builds and routine monitoring.

Deep warm-up probe. **No auth.** · Rate limit: 30/min. Checks PostgreSQL, Redis (`PING`), the configured vector store, and the shared sentence-transformers encoder. PostgreSQL readiness requires the running build's exact Alembic heads in production and a `SELECT 1` in development. The semantic check performs inference and validates its 384-dimensional output. Blocking vector/model work runs outside the request event loop. The response is `200` with a status for each dependency, so monitors must inspect the body.

The following excerpt shows the dependency fields for a healthy request.

```json
{ "api": "ok", "db": { "status": "ok", "detail": null }, "redis": { "status": "ok", "detail": null }, "vector": { "backend": "qdrant", "status": "ok", "detail": null }, "semantic": { "status": "ok", "model": "all-MiniLM-L6-v2", "detail": null }, "web_proxy": "unverified", "ts": 1751457600 }
```

`db.status`, `vector.status`, and `semantic.status` are `ok` | `down`. Redis also permits `disabled` when unconfigured. Failure details contain sanitized error codes or exception class names. `SchemaRevisionMismatch` indicates the database has to reach the build's migration heads before it is ready. The December 4 deployment includes `semantic`. Earlier builds also labeled v4.4.3 omitted it, leaving semantic readiness unverified.

ATS results retain their actual weights in `breakdown`, including Quick Apply results. A model failure uses semantic/keyword/structure weights of `0/0.8/0.2`; successful inference, including a legitimate zero similarity, uses `0.5/0.3/0.2`. Reduced scores are not directly comparable to full scores.

---

### Authentication (`/auth`)

#### `POST /auth/register`
Create a user account. **No auth.** · Rate limit: 3/min

**Body**
```json
{ "email": "you@example.com", "password": "Example-only-123!", "full_name": "Jane Doe" }
```
Use at least 12 characters and at most 72 UTF-8 bytes, including a digit and an
uppercase letter or symbol. Registration returns `422` for an overlong password.

**Returns** `201` · `UserRead` (`id`, `email`, `full_name`, `is_active`).

#### `POST /auth/login`
Exchange credentials for an access token. **No auth.** · Rate limit: 5/min

**Body** (`application/x-www-form-urlencoded`): `username` (the email), `password`.

**Returns** `200` · `{ "access_token": "...", "token_type": "bearer" }` and sets the
`refresh_token` HttpOnly cookie.

#### `POST /auth/refresh`
Mint a new access token from the refresh cookie. **No auth header** (uses cookie). · Rate limit: 20/min

**Returns** `200` · `{ "access_token": "...", "token_type": "bearer" }`.

#### `POST /auth/logout`
Revoke the current access token and clear the refresh cookie. **Auth required.**

**Returns** `204`.

#### `GET /auth/me`
Return the current user. **Auth required.**

**Returns** `200` · `UserRead`.

---

### Resumes (`/resumes`)

#### `POST /resumes/upload`
Upload and parse a resume (PDF / DOCX / TXT). **Auth required.**

**Body** (`multipart/form-data`): `name` (string, ≤ 100 chars), `file` (the document).

On upload the file is text-extracted, LLM-parsed into structured JSON, and embedded
into the user's vector collection. The first resume is permanent; later resumes receive a 15-day expiry. There is no public pin/unpin endpoint. Scheduled SQL cleanup does not yet erase all derived vectors; see
[retention limits](../SECURITY.md#data-handling).

**Returns** `201` · `ResumeRead`.

#### `GET /resumes/`
List the caller's resumes. **Auth required.** → `200` · `list[ResumeRead]`.

#### `GET /resumes/{resume_id}`
Get one resume including its raw text. **Auth required.** → `200` · `ResumeReadWithText` · `404` if not found.

#### `PUT /resumes/{resume_id}/activate`
Mark a resume as the active one (used by default in generation). **Auth required.** → `200` · `ResumeRead`.

#### `DELETE /resumes/{resume_id}`
Delete a resume and cascade its SQL letter records; request best-effort deletion of
that resume’s vectors. Related letter/job-description vectors are not cleaned up. **Auth required.** → `204`.

#### `GET /resumes/{resume_id}/analysis`
Return the stored structured analysis of a resume. **Auth required.** → `200`.

---

### Cover letters (`/cover-letters`)

#### `POST /cover-letters/generate`
Queue cover-letter generation. **Auth required.** · Rate limit: 5/min · **Async**

**Body** (`CoverLetterCreate`)
```json
{ "job_description": "…(50–10000 chars)…", "resume_id": "uuid (optional)" }
```
If `resume_id` is omitted, the active resume is used. The pipeline generates the
letter, runs an AI-as-a-Judge QA pass (honesty/tone), auto-regenerates if honesty
scores low, and auto-creates a "wishlist" tracker entry.

**Returns** `202` · `CoverLetterRead` with `task_id` and `status: "processing"`.

#### `GET /cover-letters/task/{task_id}`
Poll **generation** status. **Auth required.** → `200` with `status` of
`PENDING` | `STARTED` | `SUCCESS` | `FAILURE`; `result` contains generated text on success.
This endpoint does not track refinement.

#### `GET /cover-letters/`
List the caller's cover letters. **Auth required.** → `200` · `list[CoverLetterRead]`.

#### `GET /cover-letters/{cover_letter_id}`
Get one cover letter, including QA scores. **Auth required.** → `200` · `CoverLetterRead` · `404`.

#### `GET /cover-letters/{cover_letter_id}/pdf`
Download the letter as a server-rendered PDF. **Auth required.** → `200` · `application/pdf`.

#### `POST /cover-letters/{cover_letter_id}/refine`
Queue a refinement, optionally branching from a specific prior version. **Auth required.** · Rate limit: 5/min · **Async**

**Body** (`CoverLetterRevisionCreate`)
```json
{ "command": "Make it more concise", "base_version": 2, "request_id": "optional UUID" }
```
`command` is 3–1000 characters. Omit `base_version` to refine the active letter or
provide a version number of at least 1. An unknown version returns `404`. A
version without a completed draft returns `409`. Use the same `request_id` to
retry the same command and base version. Reusing the key for different inputs
returns `409`.

**Returns** `202` · `CoverLetterRevisionRead` (poll the revisions list; there is no refinement task ID).

#### `GET /cover-letters/{cover_letter_id}/revisions`
List the revision history (lineage). **Auth required.** → `200` · `list[CoverLetterRevisionRead]`.

#### `POST /cover-letters/{cover_letter_id}/revisions/{version_number}/activate`
Promote a revision to the cover letter's active text and review. **Auth required.**
Returns `200` with `CoverLetterRead`, or `409` while the revision has no completed draft.

---

### AI tools (`/ai`)

All four require authentication. The three analysis routes accept a job description
and optional `resume_id`; they use the active resume when it is omitted. URL import
accepts only a URL and does not require a resume.

The shared body for `ats-score`, `skill-gap`, and `interview-questions` is:
```json
{ "job_description": "…(≤10000 chars)…", "resume_id": "uuid (optional)" }
```

#### `POST /ai/ats-score`
Hybrid ATS score (50% semantic + 30% keyword + 20% structure) with a section
breakdown. · Rate limit: 20/min → `200`.

#### `POST /ai/skill-gap`
Skill-gap analysis with recommendations. · Rate limit: 20/min → `200` · `502` if the LLM call fails.

#### `POST /ai/interview-questions`
Request ten tailored interview questions; the structured path validates 5–15 and
returns at most ten. The legacy fallback may return fewer parsed questions. · Rate limit: 20/min → `200` · `502` if the LLM call fails.

#### `POST /ai/fetch-job`
Scrape a job posting from a URL (LinkedIn / Greenhouse / Lever / Workday). · Rate limit: 10/min

**Body**
```json
{ "url": "https://… (http/https only, ≤2000 chars)" }
```
The URL is validated as an HTTP(S) URL (SSRF guard blocks `file://`, `ftp://`, and
internal addresses). → `200` · `422` for a malformed or disallowed URL.

---

### Analysis (`/analysis`)

#### `POST /analysis/job-match`
Combined ATS score + skill gap + interview questions in one async job. **Auth required.** · Rate limit: 20/min · **Async**

**Body** (`JobMatchRequest`)
```json
{ "resume_id": "uuid", "job_description": "…(≤10000 chars)…" }
```

**Returns** `202` with a `task_id`, or an inline `200` if the task store is unavailable.
In the async path, LLM errors appear as polling `FAILURE`; the inline path uses
`503` for model rate limits and `502` for other model failures.

#### `GET /analysis/task/{task_id}`
Poll the combined analysis. **Auth required.** → `200` with `status`, per-step
progress, and `result` only on `SUCCESS`; `404` for missing/foreign tasks and `503`
for task-store failure.

---

### Agent (`/agent`)

#### `POST /agent/analyze`
Run the full 7-step LangGraph pipeline from a single job URL:
scrape → extract metadata → research company → ATS score → skill gap → cover letter
→ interview questions. **Auth required.** · Rate limit: 5/min · **Async**

**Body** (`AgentRequest`)
```json
{
  "job_url": "https://example.com/jobs/backend",
  "resume_id": "owned resume UUID",
  "save_application": true,
  "request_id": "client-generated UUID"
}
```

**Returns** `202` with a `task_id`. The final result reports an overall `status` of
`completed` | `partial` | `failed`, plus per-step timing and any captured errors.
That result status is distinct from the task wrapper’s `SUCCESS`: a completed
worker can return a partial or failed product workflow. Redis failure at submission
falls back to an inline `200`.

With `save_application: true`, send an HTTP(S) job URL of at most 500 characters
without credentials and a `request_id`. When a draft is available, one transaction
saves the draft, posting text and ATS score with a linked wishlist tracker entry.
The result contains `application.cover_letter_id` and `application.application_id`.
Use the saved-letter routes to review, refine and export it. QA or other analysis
may be unavailable in a `partial` result. If saving fails, the result contains
`save_error`, and any draft remains in the analysis response. The default
`save_application: false` returns only the analysis.

Retry with the same `request_id` and inputs. A saved request returns `200` with
`status: "saved"`, the same IDs and the saved draft. Detailed analysis stays in the
original task result. Reusing a saved key with different inputs or a removed linked
record returns `409`. Concurrent retries may repeat analysis before one save wins.

#### `GET /agent/task/{task_id}`
Poll an owned agent run. **Auth required.** → `200` with `status` and accumulated
`steps` · `503` if the task store is unavailable · `404` for an unknown, expired or
unrelated task.

---

### Job tracker (`/jobs`)

> Mounted at `/jobs` (not `/tracker`).

#### `POST /jobs/`
Create an application entry. **Auth required.**

**Body** (`JobApplicationCreate`)
```json
{
  "company": "Acme",
  "role": "Backend Engineer",
  "job_url": "https://… (optional)",
  "status": "wishlist",
  "notes": "optional",
  "applied_at": "2026-06-15T00:00:00Z (optional)",
  "deadline": "2026-06-30 (optional)"
}
```
`status` defaults to `wishlist`. For an entry created as `applied`, the server sets
`applied_at` when no date is supplied. → `201` · `JobApplicationRead`.

#### `GET /jobs/`
List applications, newest first. **Auth required.** Optional query parameters are
`status_filter`, `skip` (default `0`), and `limit` (default `20`, maximum `100`).
→ `200` · `list[JobApplicationRead]`.

#### `GET /jobs/stats`
Aggregate counts by status for the dashboard. **Auth required.** → `200`.

#### `PATCH /jobs/{app_id}`
Partial update (any subset of fields). **Auth required.**

**Body** (`JobApplicationUpdate`) — all fields optional: `company`, `role`,
`job_url`, `status`, `notes`, `applied_at`, `deadline`.

`company`, `role`, and `status` require valid nonempty values when supplied.
Send `null` to clear `job_url`, `notes`, `applied_at`, or `deadline`. When an
entry first moves to `applied` with no saved or supplied application date, the
server sets `applied_at`. Subsequent updates keep the stored date unless a new
value is supplied.

→ `200` · `JobApplicationRead` · `404` · `422`.

#### `DELETE /jobs/{app_id}`
Delete an application. **Auth required.** → `204`.

---

### RAG (`/rag`)

#### `GET /rag/stats`
Embedding-collection stats for the caller (counts by source type). **Auth required.** → `200`.

#### `POST /rag/search`
Semantic search across the caller's indexed documents. **Auth required.**

**Body** (`RAGSearchRequest`)
```json
{ "query": "…(≤2000 chars)…", "top_k": 6, "source_types": ["resume", "cover_letter"] }
```
`top_k` is 1–20 (default 6); `source_types` is optional. → `200` · `list[RAGSearchResult]`.

#### `POST /rag/reindex`
Rebuild the caller's embeddings. **Auth required.** → `202`.

---

### Admin (`/admin`)

#### `POST /admin/lifecycle/run`
Trigger SQL cleanup of expired resumes and cover letters and reap stuck generation
records. Derived vectors are not purged by this job. The Keep Warm workflow calls
this endpoint daily at 03:00 UTC when its admin secret is configured. **Not a user endpoint** — authenticated by the `X-Admin-Secret`
header, not JWT. → `200` · `403` if the secret is missing or wrong.

---

### Webhooks (`/webhooks/n8n`)

#### `PUT /webhooks/n8n/cover-letters/{cover_letter_id}/callback`
Callback used by the n8n orchestration path to deliver a generated cover letter
back to the API. Authenticated by the `X-Webhook-Secret` header (constant-time
compared). → `200` · `401` on a bad secret · `404` if the cover letter is unknown ·
`503` if the webhook path is not configured.
