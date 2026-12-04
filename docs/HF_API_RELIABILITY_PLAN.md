# Hugging Face API reliability plan

> **December 4 status:** PR #224 reached `main` and the backend deployment passed,
> including semantic inference and Streamlit runtime checks. The version still reads
> 4.4.3. Vercel's hosted preview remains diagnostic-only by default; the public alias
> still served old Expo HTML. Documentation is the current priority before more
> Vercel implementation. Use [current evidence](PROJECT_STATUS.md) and the
> [feature matrix](../web/README.md#why-vercel-is-being-considered).
>
> The dated research and observations below are historical. Provider prices and
> limits require a fresh check before a hosting decision. Proposed capabilities
> and promotion criteria are not completed product features.

**Approved approach.** Keep the existing Hugging Face Space and make the Vercel frontend recover when the API is cold. Pair that with validated dependency monitoring and a manual recovery procedure. This approach uses the current compute, database, Redis, vector store, and model. [Vercel wake flow](https://github.com/deeason7/ai-career-hub/pull/217) · [Monitoring and recovery runbook](https://github.com/deeason7/ai-career-hub/pull/218)

## What the evidence shows

On November 27, 2026, the Hugging Face API returned a healthy PostgreSQL, Redis and Qdrant result from `/health/warm`. The live v4.4.3 response lacks the semantic readiness field present on the checkpoint branch. The current symptom to plan for is intermittent loss of readiness, which can include API sleep, a provider error, or a cold dependency. The earlier observed asleep website was Streamlit. A green scheduled run or an HTTP 200 by itself is insufficient evidence that the API and browser flow both work. [Live dependency endpoint](https://deeason-careerhub.hf.space/health/warm) · [Project verification history](PROJECT_STATUS.md) · [Current scheduler run](https://github.com/deeason7/ai-career-hub/actions/runs/46067048110)

Hugging Face documents a 48-hour inactivity timeout for CPU Basic and says a visitor opening a sleeping Space can start it again. Owners can manually restart a paused or stuck Space. CPU Basic has no hourly hardware cost, but creating a new Docker Space requires a paid plan. Keep the existing Space and verify which public URL wakes this specific Docker deployment when it next sleeps naturally. [Manage a Space](https://huggingface.co/docs/huggingface_hub/guides/manage-spaces) · [Spaces and hardware](https://huggingface.co/docs/hub/spaces-overview)

## Options

| Option | Cost and behavior | Decision |
| --- | --- | --- |
| Existing Space with user-triggered wake and verified retries | Uses existing services. The first user after inactivity may need to wait for the API and its dependencies. | Implement first. Keeps the existing deployment, sessions, uploads and background jobs on the known API host. |
| Existing GitHub Actions monitoring | The repository already checks the stack every six hours and has a separate daily cleanup. Scheduled runs can be delayed, and public-repo schedules can disable after 60 days of inactivity. | Keep the cadence for health checks and cleanup. Improve the checks and add manual verification through the existing workflow. [GitHub schedule behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) |
| Oracle Always Free Ampere VM | Eligible instances can run a long-lived container. Capacity, Arm compatibility and idle-instance reclamation are constraints. Requires VM patching, HTTPS, backups and operational ownership. | Evaluate as a contingency if the current Space regularly misses availability targets. Prove PyTorch, FAISS, file parsing and real MiniLM inference on ARM64 before deciding. [Oracle Always Free limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| Cloud Run free allowance | The container can scale to zero and usage above the allowance can incur charges. With request-based CPU, the app's existing post-response tasks can stall. | A staging or redesign option if billing is approved, after making tasks durable or changing the billing and runtime model. [Cloud Run pricing](https://cloud.google.com/run/pricing) · [Background execution guidance](https://docs.cloud.google.com/run/docs/tips/general#avoid_background_activities_if_using_request-based_billing) |
| Render Free | Free instances spin down after 15 minutes without traffic. The free instance has 512 MB RAM. | Low priority for this PyTorch-backed API. It would need a measured memory fit and would introduce a shorter idle timeout. [Free service behavior](https://render.com/docs/free) · [Instance sizes](https://render.com/pricing) |

## Proposed implementation

1. **Start recovery only when a user needs the API.** Keep the public page independent of the API. When a user opens an authenticated workflow or selects Retry, issue a bounded, read-only check to the known API origin. Distinguish a valid API response from HTML, redirects, an empty body, a timeout, and provider 502/503/504 responses. On a cold response, show “Waking the API” and retry with backoff and jitter for up to 90 seconds. Cancel when the user leaves. After the deadline, show when to retry and preserve what the user was doing. Measure the real cold start before tuning the allowance.
2. **Check dependencies before routing user work.** Use `/health` for process liveness and validate `/health/warm` for PostgreSQL, Redis and Qdrant readiness. Distinguish a dependency failure from a sleeping process, and distinguish the legacy missing semantic field from a failed MiniLM check. Reuse the checkpoint's version-aware readiness logic for operations. Use short per-request deadlines and reuse a recent successful readiness result briefly so multiple tabs do not stampede ML inference. Keep AI evaluation in release checks and sample it after suspected model failures.
3. **Protect sessions and writes.** Refresh a pending authenticated session only when the API can respond. Keep a valid session during temporary provider or network failures. Return a clear sign-in error only for an actual authentication response. Retry safe reads. For uploads, tracker mutations or generation requests with an uncertain outcome, ask the API for the resulting record or task before offering a second submission. Any future idempotency changes should be tested separately from waking the Space.
4. **Release stronger checks in their own PR.** Compare the already-tested checkpoint changes with the code on `main` and bring over the scoped readiness and safe lifecycle diagnostics after they pass on the release candidate. Record distinct outcomes for frontend availability, API dependencies, and cleanup. Keep cleanup authenticated and separate from wake checks. Record stage, elapsed time, version and failure class. Keep credentials, document text and response bodies with personal data out of logs. [Readiness implementation](../.github/scripts/readiness.py) · [Keepalive verification](KEEPALIVE.md) · [Cleanup workflow](../.github/workflows/keepwarm.yml)
5. **Recover by failure class.** On a naturally sleeping Space, try a normal public request and verify the next real API response. If the Space is paused, in a build failure or repeatedly fails readiness, inspect the Hugging Face runtime state and logs. An owner may restart a stuck Space once after checking the cause, or redeploy the last known-good backend revision after a bad release. PostgreSQL, Redis, Qdrant and Groq incidents go to the affected provider. Recheck the exact API revision and dependency results after recovery. Keep the Vercel maintenance message available if the API stays down.

## Acceptance and approval

Exercise synthetic warm and cold responses, fake HTML with status 200, upstream timeouts, degraded Redis or PostgreSQL, expired sessions, and an interrupted tracker or AI submission. Validate the deployed browser path against an isolated backend, then observe at least one naturally cold start on the existing Space without pausing production to create a test. Record wake-to-ready latency, successful session recovery, and whether the same request was written twice. Confirm unchanged warm-path behavior and a separately successful cleanup run. Compare results during a one-week observation period before deciding whether another host is worth testing.

**November 28 release status.** The monitoring, hosted API dependency fixes and
web recovery code merged into `develop`. The protected Vercel preview reports
the live 4.4.3 API ready and semantic inference as `legacy-unverified`.
The updated hosted image passed all seven offline scoring gates and the
separate browser integration with disposable services. Streamlit reported
itself asleep during the earlier monitoring check. The new monitoring
schedule awaits the normal production release. The older `main` workflow can issue a cleanup request on manual dispatch. For read-only production verification, run the GET-only script from `develop`. The latest recheck found healthy PostgreSQL, Redis and Qdrant and a sleeping Streamlit viewer (status 12). The next naturally cold wake
and one week of observation remain open.
[Deployment verification](VERCEL_IMPLEMENTATION_PLAN.md) · [Read-only monitoring](https://github.com/deeason7/ai-career-hub/actions/runs/46106348140)
