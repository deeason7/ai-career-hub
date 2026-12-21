# Keepalive diagnosis and verification

[Deployment guide](../DEPLOYMENT.md) · [Workflow](../.github/workflows/keepwarm.yml) · [Checker](../.github/scripts/readiness.py)

## Four-hour browser monitoring

The scheduled workflow checks API readiness and opens the real Streamlit app
in a clean Chromium session. It runs at minute 17 every four hours in UTC.
The browser visits the normal app link, enters the guest demo and runs the
sample match. This path uses zero generation calls and creates no account or
document records. The workflow reports a sleep screen, startup failure or
failed match separately from the API dependency check. Use the visible wake
control if Streamlit hibernates. The first result and any retry appear separately.
A sleep page ends the visit without a retry or a wake action. Other failures
get one fresh session after five seconds. Scheduled checks require first-visit
success. Post-deploy checks also accept a successful second visit.

The browser reports elapsed time to a usable demo control separately from
total elapsed time through scoring. The HTTP status belongs to the first page
navigation. A different final top-level origin fails the check. The socket
label records whether a same-origin Streamlit connection delivered a frame.
No frame payloads, cookies or redirect URLs are reported. An unobserved socket
is inconclusive on an embedded host. The live match remains the functional gate.

Scheduled and post-deploy checks require the demo and a live match. A saved
score is available to visitors during a temporary outage and produces a distinct
browser check failure. Use **Keep Warm** with **Require demo** enabled to run the
same check manually. Keep the cleanup option off for this dispatch. Daily
lifecycle cleanup has its own job. Review one week of first visits and recovery
results before describing availability.

### December 14–20, 2026 observations

From December 14 at 15:12 UTC through the end of December 20 UTC, the
[scheduled workflow history](https://github.com/deeason7/ai-career-hub/actions/workflows/keepwarm.yml?query=event%3Aschedule)
showed 18 first browser visits across 38 scheduled four-hour slots. Five
completed guest matching and 13 reached the sleep screen. The API check
passed alongside all 18. Seven cleanup-only runs are counted separately.
The longest gap between browser workflow starts was 22 h 37 min 49 s.
These samples leave gaps in coverage and cannot establish continuous uptime.

After a manual wake, four checks on December 20 completed guest matching.
Recovery from unattended sleep still needs a separate test.

| First visit (UTC) | Time through scoring |
|---|---:|
| [05:05](https://github.com/deeason7/ai-career-hub/actions/runs/50584106953) | 14.3 s |
| [14:35](https://github.com/deeason7/ai-career-hub/actions/runs/50638227653) | 7.5 s |
| [20:06](https://github.com/deeason7/ai-career-hub/actions/runs/50673635654) | 8.3 s |
| [23:35](https://github.com/deeason7/ai-career-hub/actions/runs/50695588381) | 9.7 s |

### December 19, 2026 incident

The [23:04 UTC scheduled visit](https://github.com/deeason7/ai-career-hub/actions/runs/50551438646)
reached the Community Cloud sleep page in 3.92 seconds. The API job passed
for v4.6.0, including PostgreSQL, Redis, Qdrant and semantic inference.
The [08:57 UTC run](https://github.com/deeason7/ai-career-hub/actions/runs/50467926150)
completed lifecycle cleanup only. Exclude cleanup jobs when counting successful
browser visits. A four-hour schedule does not guarantee four-hour delivery or
prevent hibernation.

[Browser probe](../.github/scripts/streamlit_browser.mjs) ·
[GitHub schedule behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) ·
[Streamlit hibernation](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app#app-hibernation)

## December 4, 2026 checkpoint

The corrected workflow is now on `main` after PR #224.
The [07:40 UTC run](https://github.com/deeason7/ai-career-hub/actions/runs/47291030381)
passed API, database, Redis, Qdrant, semantic inference and Streamlit runtime checks.
The [20:35 UTC run](https://github.com/deeason7/ai-career-hub/actions/runs/47420030886)
later passed the API but found Streamlit asleep on three attempts. The checker
correctly failed even though the hosting page returned HTTP 200; this guide does
not establish a subsequent recovery.
The December 4 backend supplied semantic health while serving v4.4.3.
Historical missing-semantic warnings below describe earlier builds.
[Current release evidence](PROJECT_STATUS.md)
Manual checks default to read-only; daily lifecycle cleanup has its own job.

## Diagnosis, 2026-11-15

Career Hub had multiple failure classes. A healthy hosting edge did not establish
a healthy application, and a failed scheduled run did not identify a single recurring
application defect. The scheduled workflow still used default-branch commit
`695a753`; the stronger checker existed only on the housekeeping branch.

| Evidence | What it establishes |
|---|---|
| [Successful November 15 run](https://github.com/deeason7/ai-career-hub/actions/runs/43720641697) | API, Neon, Upstash and Qdrant reported healthy. Frontend HTTP 303 passed the old `<500` check; frontend runtime was unverified. |
| October 26 recovery | Streamlit viewer status was 12 (asleep) while the outer page returned 200 and scheduled checks remained green. Normal provider wake restored status 5 and runtime `200 ok`. Repository inactivity was not the cause. |
| [Failed September 29 run](https://github.com/deeason7/ai-career-hub/actions/runs/36525306460) | First two samples contained Hugging Face's 500 error page; the third was actual API JSON with Redis down/ConnectionError and healthy DB/vector. The API failure also skipped frontend probing. |
| [Failed July 25 run](https://github.com/deeason7/ai-career-hub/actions/runs/30136396348) | Provider error pages and cleanup HTTP 500. A provider control plane reporting RUNNING did not establish serving readiness. |
| July cleanup defect, fixed in `aa1e4b5` | Expired parent documents caused non-null child FK errors during deletion. PostgreSQL reproduction and cascade regressions belong to that earlier application fix. |

The old cookie-less redirect-following check exhausted redirects. Stopping redirect
following removed that false alarm but introduced false greens by accepting 3xx/4xx.
The duplicate Cloudflare worker also returned healthy for API `{}` plus frontend 303;
that false green was reproduced directly with its JavaScript implementation.

Career Hub has no WebSocket keepalive probe. HTTP 101 is a protocol upgrade, not
success for these HTTP health endpoints. Curl's process exit code and HTTP response
code are separate signals; neither should be appended to the other. The corrected
checker uses structured HTTP responses and typed transport errors instead of shell
status parsing. Unexpected upgrades fail. See [curl's status and exit documentation](https://curl.se/docs/manpage.html).

The failed September run used Ubuntu 24.04; the sampled successful November run used
Ubuntu 26.04. There is no evidence that a runner transition caused Career Hub's
failure. The runner label is now pinned to Ubuntu 24.04 to avoid unplanned major OS
changes, and the workflow records Python/OpenSSL versions. Image patch updates still occur.

## Health contract

- API HTTP status must be 200 and its JSON must report `api=ok`, DB/vector `ok`,
  and Redis `ok` or explicitly `disabled`. Missing signals fail.
- Semantic inference must be `ok` for scheduled checks, deployment, and live smoke.
  The diagnostic option `--allow-missing-semantic` labels an absent signal as
  unverified only for an independently confirmed v4.4.3 response.
- Community Cloud must report viewer status 5 and runtime HTTP `200 ok` at
  `/~/+/_stcore/health`. Cookie-aware bounded redirects preserve provider sessions.
  Local Streamlit uses `/_stcore/health`.
- Every required surface is checked even when another fails. The readiness CLI defaults to
  three attempts 30 seconds apart. Scheduled API checks request five attempts
  15 seconds apart within 150 seconds. Healthy services are retained. Workflow steps
  impose total execution limits in addition to request timeouts.
- Oversized, incomplete, malformed and unexpected responses fail. Logs contain safe
  status/error labels, never raw provider bodies, redirect URLs or cookies.

The [duplicate worker was retired](../infra/keep-warm/README.md), leaving one readiness
implementation shared by scheduled checks and release validation. Its historical
configuration does not establish whether a remote worker exists; any deployed copy
would require a separate authorized retirement.

## Reproduce and verify

From the repository root:

```bash
make test-probes
make docs-check
python3 .github/scripts/readiness.py \
  --api-base https://deeason-careerhub.hf.space \
  --frontend-url https://deeason-career.streamlit.app \
  --require-redis --report-version
```

The regression suite covers success, every dependency failure, legacy compatibility,
asleep/error wrappers, cookie redirects, loops, HTTP 401/403/404/429/5xx, unexpected 101,
timeouts, disconnections, truncated/oversized bodies, bounded retries and redaction.
HTTP-byte tests run without listeners; loopback-server tests exercise actual sockets.
`CAREERHUB_REQUIRE_NETWORK_TESTS=1` makes inability to bind those sockets a failure
in the workflow. Restricted local environments report that suite as unavailable.

Use a manual **Keep Warm** dispatch against the reviewed branch to run the exact
workflow without cleanup. Do not select `run-cleanup` for read-only verification.
Inspect the API dependency labels and frontend result separately. Daily cleanup keeps
its existing UTC schedule; explicit cleanup uses `free-prod` and a single authenticated
POST, rejects redirects and validates returned counts without printing response bodies.

Scheduled runs execute the default branch. Publishing a feature branch or passing a
manual run does not activate its schedule. Activation requires the normal authorized
review/merge path; application deployment and release gates remain separate.

## Verified corrected workflow

Two manual runs used the identical fix commit `e20d0c7` on
`chore/housekeeping-checkpoint`, with `run-cleanup=false`. They ran November 16 UTC
(November 15 in America/Chicago):

| Run | Observed result |
|---|---|
| [43783949619](https://github.com/deeason7/ai-career-hub/actions/runs/43783949619) | 67 tests passed. API/DB/Redis/Qdrant passed. Frontend correctly failed after three viewer responses reporting asleep, although HTTP was 200. |
| Normal viewer recovery | Same-site session plus CSRF-protected resume returned 204. Viewer then reported status 5 and runtime health returned `200 ok`. No application release or document cleanup occurred. |
| [43784385225](https://github.com/deeason7/ai-career-hub/actions/runs/43784385225) | 67 tests passed without skips. Live API, Neon, Upstash, Qdrant and frontend runtime passed on the first attempt. Cleanup was skipped. Semantic readiness was explicitly unverified on v4.4.3. |

The successful runner used Ubuntu 24.04 image `20261111.370.1`, Python 3.11.18 and
OpenSSL 3.0.13. Local Python 3.11.16 passed 55 tests; its separate 12-method socket
suite was unavailable under local sandbox binding restrictions and passed on the
runner. Lint/format, documentation links and five release markers passed. Application
runtime code and dependencies were unchanged; no database/Docker suite was repeated.

The checker intentionally reports a sleeping app as unavailable; it does not promise
to prevent Community Cloud sleep or automatically invoke provider recovery controls.
The ordinary viewer wake restored this sample. Both scheduled activation and any
long-term hosting/availability change require the normal authorized review path.

Readiness checks do not prove browser login, generation/QA, vector retrieval quality,
complete document deletion, or continuous uptime. Sleeping/suspended providers may
require account-console or viewer recovery. Missing semantic telemetry was an explicitly reported limitation of the older
v4.4.3 deployment. The December 4 source now supplies it; retain commit and run
evidence because the version string did not change.
