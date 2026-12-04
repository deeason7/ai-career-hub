# Deployment and recovery

[Documentation](docs/README.md) · [Configuration](docs/CONFIGURATION.md) · [Verified status](docs/PROJECT_STATUS.md)

The public demo runs on **Streamlit Community Cloud + Hugging Face Spaces**, with
Neon PostgreSQL, Upstash Redis and Qdrant Cloud. AWS is a standby reference.
This guide describes the current checkout. The December 4 backend deployment from
`e4364e7` passed; it still reports v4.4.3 because the merge did not bump the version.
Source revisions and remaining checks are recorded in [project status](docs/PROJECT_STATUS.md).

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
| Next.js work | `web/` is on `main` and `develop`; hosted preview is diagnostic-only by default; [scope and setup](web/README.md) |
| Workflow | [pipeline.yml](.github/workflows/pipeline.yml) |

Free service plans can sleep, impose quotas or suspend resources. No uptime or
zero-bill guarantee is implied. The old AWS custom domain is parked.

## Vercel web

The protected Vercel preview is configured for read-only diagnostics. Session and
tracker operations exist in the code but require an isolated API for preview writes.
A `ready` JSON response is not the application. The public
`ai-career-hub.vercel.app` alias still returned old Expo HTML on December 4.

Vercel is intended to host a new interface to the same product and API. Keep
Streamlit as the demo until registration, uploads, analysis, saved letters and
exports reach parity and the [promotion checks](docs/VERCEL_IMPLEMENTATION_PLAN.md)
pass. [Current feature matrix](web/README.md#why-vercel-is-being-considered)

## Release flow

1. Work on a short-lived branch; PR into `develop` with the required checks.
2. Finish release notes and use the release workflow/script to update the five
   version carriers: settings, API example, changelog, latest README release and
   infrastructure banner. The script does not write product outcomes for you.
3. Merge the reviewed release from `develop` into `main`. This is the deployment
   trigger; production migrations run during backend startup.
4. Verify the expected version, dependency readiness and the user journey.

The pipeline runs on PRs to `main`/`develop`, pushes to `main`, and manual dispatch.
Pushing a feature or housekeeping branch publishes its commits; an open PR runs
the validation pipeline and Vercel can build a protected preview. Production
remains on `main`.
Its explicit deploy jobs depend on backend and frontend CI:

| Target | GitHub environment | Repository switch |
|---|---|---|
| Hugging Face backend | `free-prod` | `FREE_DEPLOY_ENABLED=true` |
| AWS API/frontend images | `production` | `AWS_DEPLOY_ENABLED=true` |

Streamlit independently redeploys from `main`; it does not wait for an Actions job.
Require passing PR checks before merging. A green backend upload alone cannot
establish that either frontend or API actually serves the new release.

## Hosted configuration

Create a Docker Space using [backend/README.md](backend/README.md)'s front matter:
`app_port: 8000` matches uvicorn. CI mirrors `backend/` and the Space builds
[backend/Dockerfile](backend/Dockerfile)'s `hosted` target, which excludes ChromaDB
and sets `VECTOR_BACKEND=qdrant`. The hosted target is the Dockerfile's final stage, so a default Space build selects it.
Use `HF_TOKEN` in `free-prod` and optional
repository variables `HF_SPACE` and `FREE_API_BASE` to select the target.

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
runtime state **and** runtime health. For a release, also pass
`--expected-version X.Y.Z` and retain the deployment's source revision. The December 4
deployment still uses the August version number, so version equality alone cannot
distinguish those builds.

| Symptom | Check and recovery |
|---|---|
| Website shows a sleep page | Open the website and use Streamlit's wake control; verify runtime health afterward |
| Outer page returns 200 but app fails | Inspect Streamlit runtime status/logs; the hosting wrapper is not the application |
| API edge fails | Inspect the Space build/runtime/logs; distinguish provider error pages from API errors |
| API dependency is down | Inspect the named provider and configured connection; a suspended service may require console recovery |
| Model unavailable | Inspect server logs and the saved model bundle; a healthy vector database does not prove inference |
| Sign-in temporarily fails | Check API/Redis readiness; avoid clearing valid sessions during service errors |

Older v4.4.3 deployments omitted semantic health. The backend deployed on December 4
now reports it and passed inference checks, while retaining that same version number.
A missing field is missing evidence, not proof the old model is broken.

Scheduled warming still uses `--allow-missing-semantic` for legacy compatibility. This permits
only an absent semantic field after independently confirming API version **4.4.3**,
and reports it as unverified. A present failing semantic signal, missing datastore,
or newer release without semantic health still fails. Release validation remains
strict and cannot combine this option with `--expected-version`.

## Monitoring and document cleanup

[keepwarm.yml](.github/workflows/keepwarm.yml) configures six-hour warming and a
separate daily **03:00 UTC** cleanup. Cleanup calls
`POST /api/v1/admin/lifecycle/run` with the `free-prod` admin secret.
A failed warm job and a failed cleanup job are separate incidents; inspect both.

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
**Live Smoke** in Actions and exercise the browser with synthetic data: login,
upload, match, generation/refinement, PDF export and tracker update.

Live Smoke creates a synthetic account/documents and uses actual LLM calls. Its
current cleanup coverage is limited; remove probe records or inspect lifecycle
results afterward. Do not run it repeatedly as a free health ping.

## AWS standby

The AWS target remains disabled until restored and validated. Resource references
are in [INFRASTRUCTURE](INFRASTRUCTURE.md); operating and restoration procedures are
in [AWS operations](docs/deployment/AWS.md). Enabling a variable alone does not
restore deleted resources. No AWS mutation is part of routine local housekeeping.
