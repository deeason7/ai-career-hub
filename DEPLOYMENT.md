# Deployment and recovery

[Documentation](docs/README.md) · [Configuration](docs/CONFIGURATION.md) · [Verified status](docs/PROJECT_STATUS.md)

The public demo runs on **Streamlit Community Cloud + Hugging Face Spaces**, with
Neon PostgreSQL, Upstash Redis and Qdrant Cloud. AWS is a standby reference.
For the [latest main deployment](https://github.com/deeason7/ai-career-hub/actions/workflows/pipeline.yml?query=branch%3Amain+event%3Apush),
check the backend tree and dependencies, the Streamlit runtime and the
public guest browser result separately. Release tags identify source code.
The deployment jobs verify the serving build.
[Deployment evidence](docs/PROJECT_STATUS.md)

## Active topology

```mermaid
flowchart LR
    user[Job seeker] --> frontend[Streamlit website]
    frontend --> api[FastAPI on Hugging Face]
    api --> db[(Neon records)]
    api --> redis[(Upstash task and session state)]
    api --> vectors[(Qdrant retrieval)]
    api --> groq[Groq generation and QA]
    api --> model[Local MiniLM matching]
```

| Surface | Address / source |
|---|---|
| Website | https://deeason-career.streamlit.app |
| API | https://deeason-careerhub.hf.space |
| Backend source | `backend/`, synced to the Space by GitHub Actions |
| Frontend source | `main`, entrypoint `frontend/app.py` |
| Next.js work | Paused. The hosted preview serves readiness diagnostics by default. [Scope and setup](web/README.md) |
| Workflow | [pipeline.yml](.github/workflows/pipeline.yml) |

Free service plans can sleep, impose quotas or suspend resources. No uptime or
zero-bill guarantee is implied. The old AWS custom domain is parked.

## Vercel web

The protected Vercel preview defaults to read-only diagnostics. The release
candidate includes registration, résumé management, job analysis, cover-letter
revisions and exports, and tracker operations. Use an isolated API and synthetic
data for a protected browser run. The public `ai-career-hub.vercel.app` alias
still returned old Expo HTML in the December 4 check.
[Candidate scope and preview setup](web/README.md)

Keep Streamlit as the public demo until the protected browser run, hosted upload
boundary, session and isolation checks, and release-pair verification pass.
The default Vercel Function payload limit is 4.5 MB, including multipart
overhead. Preserving the 5 MiB file limit requires a verified upload path.
[Upload options](web/README.md#résumé-upload-on-vercel) · [Promotion checks](docs/VERCEL_IMPLEMENTATION_PLAN.md)

## Release flow

1. Work on a short-lived branch; PR into `develop` with the required checks.
2. Finish release notes and use the release workflow/script to update the five
   version carriers: settings, API example, changelog, latest README release and
   infrastructure banner. The script does not write product outcomes for you.
3. Merge the reviewed release from `develop` into `main`. This is the deployment
   trigger; production migrations run during backend startup.
4. Verify the serving backend tree, release version, dependency readiness and
   the user journey. The Release workflow publishes the corresponding GitHub tag
   and notes. The Pipeline run records the deployment outcome.

The pipeline runs on PRs to `main`/`develop`, pushes to `main`, and manual dispatch.
Pushing a feature or housekeeping branch publishes its commits; an open PR runs
the validation pipeline and Vercel can build a protected preview. Production
remains on `main`.
Its explicit deploy jobs depend on backend and frontend CI:

| Target | GitHub environment | Repository switch |
|---|---|---|
| Hugging Face backend | `free-prod` | `FREE_DEPLOY_ENABLED=true` |
| AWS API/frontend images | `production` | `AWS_DEPLOY_ENABLED=true` |

Streamlit independently redeploys from `main`. After the Hugging Face deployment
attempt, **Check public Streamlit runtime** reports frontend availability in its
own job, even if the API deployment failed. A sleeping Streamlit app fails that
check. Use **Deploy (free-tier)** to see whether the API passed its release and
dependency checks. Require passing PR checks before merging.

## Hosted configuration

Create a Docker Space using [backend/README.md](backend/README.md)'s front matter:
`app_port: 8000` matches uvicorn. CI mirrors the tracked `backend/` tree with a
`SOURCE_TREE` stamp and the Space builds
[backend/Dockerfile](backend/Dockerfile)'s `hosted` target, which excludes ChromaDB
and sets `VECTOR_BACKEND=qdrant`. The hosted target is the Dockerfile's final stage, so a default Space build selects it.
Use `HF_TOKEN` in `free-prod`. Optional repository variables `HF_SPACE` and
`FREE_API_BASE` select the API target. `FREE_FRONTEND_URL` selects the public
Streamlit URL. Pipeline and Keep Warm use the same URL variables and default to
the addresses in [Active topology](#active-topology). Keep Warm also uses
`FREE_API_BASE` for scheduled document cleanup.

Configure database, signing, LLM and vector credentials in **Space secrets**. Use
`DB_SSLMODE=require`, `REDIS_SSL=true`, and both Redis logical database indexes `0`
for the current managed providers. Set `PRODUCTION=true`, the allowed frontend origin,
and the admin secret required for cleanup. The complete setting reference and
placeholder template are in [CONFIGURATION](docs/CONFIGURATION.md).

The image bundles MiniLM and verifies offline inference as its serving user.
`ATS_MODEL_PATH` selects the saved model directory; local development can use the
Hub cache. CI builds the hosted image, audits its installed Python packages without
advisory exclusions, and runs the model evaluation with networking disabled. The
`legacy` target adds Chroma for local/AWS use and is audited before an armed AWS release.
These checks do not prove deployed availability. See [HF API recovery](docs/HF_API_RECOVERY.md).

For Streamlit, select the repository, `main`, and `frontend/app.py`; configure
`API_URL=https://deeason-careerhub.hf.space/api/v1` through its supported settings.
Its dependencies live in `frontend/requirements.txt`. Confirm the host's Python
version matches the version exercised by frontend CI.

## Readiness and incident recovery

```sh
python3 .github/scripts/readiness.py \
  --api-base https://deeason-careerhub.hf.space \
  --frontend-url https://deeason-career.streamlit.app \
  --require-redis --report-version \
  --attempts 3
```

This read-only command requires Redis and semantic inference, and checks Streamlit's
runtime state **and** runtime health. For a Hugging Face release, also pass
`--expected-version X.Y.Z` and `--expected-source-tree "$(git rev-parse HEAD:backend)"`
from the release checkout. The API verifies dependencies and reports the serving
tree in the same `/health/warm` response. A release that leaves `backend/` unchanged
can reuse the existing mirror and still passes the source identity check. Keep the
GitHub commit and backend tree ID with the deployment record.

| Symptom | Check and recovery |
|---|---|
| Website shows a sleep page | Open the website and use Streamlit's wake control; verify runtime health afterward |
| Outer page returns 200 but app fails | Inspect Streamlit runtime status/logs; the hosting wrapper is not the application |
| Streamlit shows an import error after a source update | Inspect the traceback in **Manage app**, reboot the app from the Cloud logs menu, then confirm the sign-in screen renders in a private window |
| API edge fails | Inspect the Space build/runtime/logs; distinguish provider error pages from API errors |
| API dependency is down | Inspect the named provider and configured connection; a suspended service may require console recovery |
| API reports `SchemaRevisionMismatch` | Check the startup migration logs and compare `alembic current` with `alembic heads` from the running build before promoting the release |
| API source tree is missing or mismatched | Check whether the Space is serving the expected build, and compare the returned `source_tree` with the tree ID in the Pipeline run |
| Model unavailable | Inspect server logs and the saved model bundle; a healthy vector database does not prove inference |
| Sign-in temporarily fails | Check API/Redis readiness; avoid clearing valid sessions during service errors |

Older v4.4.3 deployments omitted semantic health. The backend deployed on December 4
now reports it and passed inference checks, while retaining that same version number.
A missing field is missing evidence, not proof the old model is broken.

Scheduled readiness and release validation require healthy semantic inference.
For historical v4.4.3 diagnosis, the checker can label an absent semantic field
as unverified after independently confirming that version. See the
[keepalive health contract](docs/KEEPALIVE.md#health-contract).

## Monitoring and document cleanup

Keep Warm checks API readiness and runs the guest Job Match in Chromium at
minute 17 every four hours in UTC. A separate daily **03:00 UTC** cleanup calls
`POST /api/v1/admin/lifecycle/run` with the `free-prod` admin secret. Check
both jobs when reviewing an incident.
[Keep Warm workflow](.github/workflows/keepwarm.yml) · [Monitoring guide](docs/KEEPALIVE.md)

Manual dispatch is read-only by default. Cleanup runs only from `main`; choose
`run-cleanup=true` only when document deletion is intended. Cleanup passes the admin secret through an environment variable,
rejects redirects, and reports only HTTP status, validated counts and safe error classes.
It sends one POST without automatic retries. A failed warm job does not skip frontend
verification; each surface has independent bounded retries and execution time limits.

Scheduled Actions can be disabled after repository inactivity. The duplicate
[Cloudflare Worker source was retired](infra/keep-warm/README.md) because it accepted
empty API bodies and frontend redirects as healthy. The Python checker is the single
readiness authority. Existing remote worker deployments were not inspected or removed.
A scheduler is not a guarantee against provider suspension. Monitor actual run results
and app behavior. See the [keepalive diagnosis and verification guide](docs/KEEPALIVE.md).

Expired SQL documents are eligible for cleanup after the configured TTL. Derived
vectors, account records, backups and logs have separate retention concerns;
[SECURITY](SECURITY.md) documents incomplete deletion coverage.

## Validate before calling a release ready

Run local/CI checks from [CONTRIBUTING](CONTRIBUTING.md), build the production image,
run the real-model evaluation, and verify the intended release version. Then run
**Live Smoke** in Actions. Open Streamlit in a private window and confirm the
sign-in screen renders. Exercise the browser with synthetic data: login,
upload, match, generation/refinement, PDF export and tracker update.

Live Smoke uses a staging model key and a disposable PostgreSQL, Redis and Qdrant
stack. It verifies signed-in draft QA and the live public sample model routes, then
removes the test stack. Configure `GROQ_API_KEY` in the `streamlit-staging` Actions
environment before dispatching it. A Space secret applies only to that Space.
The public browser monitor runs separately.

The signed-in checks run first. A generated letter can be saved even if the
reviewer is unavailable. The probe reports that case separately from missing
or invalid scores. On failure, the workflow looks for a signed-in review
warning and prints only its category. When a step fails, later samples remain
untested.

The staging probe waits 60 seconds before each of its three guest samples to
reduce bursts against per-minute provider limits. This adds up to three minutes
inside the existing ten-minute probe deadline. The probe never repeats a POST
after a timeout or redirect. A live letter and its review are separate results. Both a
passed and a flagged verdict confirm that review ran. A saved fallback or
missing verdict fails the check. On failure the workflow extracts only known
error categories from the disposable API log before cleanup. An unknown
category leaves the provider cause unresolved. Inspect quota and provider
status before authorizing another model run.

## AWS standby

The AWS target remains disabled until restored and validated. Resource references
are in [INFRASTRUCTURE](INFRASTRUCTURE.md); operating and restoration procedures are
in [AWS operations](docs/deployment/AWS.md). Enabling a variable alone does not
restore deleted resources. No AWS mutation is part of routine local housekeeping.
