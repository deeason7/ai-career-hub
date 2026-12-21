# Project status and evidence

[Documentation](README.md) / Status · [Try the sample journey](DEMO.md)

Choose **Request demo** in the [Streamlit app](https://deeason-career.streamlit.app)
to try Job Match with fictional data. If the host shows a sleep page, use its
wake control. See the [latest release](https://github.com/deeason7/ai-career-hub/releases/latest)
for source changes and the [main deployment runs](https://github.com/deeason7/ai-career-hub/actions/workflows/pipeline.yml?query=branch%3Amain+event%3Apush)
for the backend, Streamlit runtime and public browser results.

## Current checkpoint

The [combined Tracker, availability and authentication checks](https://github.com/deeason7/ai-career-hub/actions/runs/50674659316)
exercised desktop and mobile guest matching and a signed-in session against
disposable services. The signed-in test reopens the application in a fresh
session and checks the saved details. Browser CI uses fixed model responses.

The [December 20 staging run](https://github.com/deeason7/ai-career-hub/actions/runs/50638054746)
generated a cover letter but could not verify its review scores. It stopped
before the guest checks. The later diagnostics distinguish generation and
review failures. Real-model verification remains open.

During the [December 14–20 observation window](KEEPALIVE.md#december-1420-2026-observations),
the API responded successfully even when Streamlit showed a sleep screen.
Recovery after prolonged inactivity can still require a manual wake.

## December 14 production checkpoint

PR #240 released `2a666a3` from `main` on December 14, 2026. The deployment
verified backend tree `a62545f25955abecd03a749931a70253ec85cd47`, the database
schema, PostgreSQL, Redis, Qdrant, and MiniLM inference. An initial viewer check
found Streamlit asleep. A manual wake restored the runtime. At 15:19 UTC, the
production Chromium job opened **Request demo** in a fresh browser and
completed live Job Match on its first attempt after that wake.
[Production Pipeline](https://github.com/deeason7/ai-career-hub/actions/runs/49318554252) ·
[Public browser check](https://github.com/deeason7/ai-career-hub/actions/runs/49318554252/job/151760606439)

## Earlier checkpoints

PR #237 merged into `main` on December 14, 2026 at 01:06 UTC. The deployment
verified backend tree `8379df0c268a1f01f0820b18e78e178a176544cf`, the current
database schema, Redis, Qdrant and MiniLM. At 01:14 UTC, the public Chromium
check opened the guest demo and completed Job Match on its first visit. The
signed-in journey passed in disposable browser CI with fixed model replies.
The live model smoke and longer public availability measurement remain open.
[Production Pipeline](https://github.com/deeason7/ai-career-hub/actions/runs/49189415009) ·
[Public browser check](https://github.com/deeason7/ai-career-hub/actions/runs/49189415009/job/151323755351)

PR #232 merged into `main` on December 13, 2026. At 04:20 UTC, the
Hugging Face API served the expected backend tree
`54510d81e497a4a5b9a6da50a98f93fe3fc3853a`, passed the database schema check,
and reported healthy Redis, Qdrant and MiniLM inference. The Streamlit runtime
check passed separately. The signed-in Streamlit browser walkthrough is pending.
[Deployment pipeline](https://github.com/deeason7/ai-career-hub/actions/runs/49065309384) ·
[Sample walkthrough](DEMO.md)

[PR #224](https://github.com/deeason7/ai-career-hub/pull/224) merged the consolidated
work into `main` on December 4 at 03:13 UTC. The [main deployment run](https://github.com/deeason7/ai-career-hub/actions/runs/47257615108)
rebuilt the Hugging Face Space and passed strict API/dependency checks, including
semantic inference, plus the Streamlit runtime check at 03:22 UTC.
The [morning Keep Warm run](https://github.com/deeason7/ai-career-hub/actions/runs/47291030381)
passed again at 07:40 UTC. A [later run](https://github.com/deeason7/ai-career-hub/actions/runs/47420030886)
at **20:35 UTC** passed API/dependency checks but failed the frontend check:
Streamlit reported itself asleep on all three attempts. Open the app and use its
wake control if prompted.

On December 5, the [main pipeline for `702a395`](https://github.com/deeason7/ai-career-hub/actions/runs/47533683718)
passed its tests and mirrored the backend to Hugging Face. Its combined hosted
readiness step failed. The [December 10 monitor](https://github.com/deeason7/ai-career-hub/actions/runs/48608990190)
reported healthy API dependencies and successful lifecycle cleanup. The Streamlit
runtime check failed. The serving backend revision and browser journey remain
unverified after the December 5 mirror.

On December 12, [both runtime checks passed at 05:36 UTC](https://github.com/deeason7/ai-career-hub/actions/runs/48937097510).
The [21:53 UTC monitor](https://github.com/deeason7/ai-career-hub/actions/runs/49030991844)
passed API and datastore readiness and failed the Streamlit runtime check.

The December 13 merge retained the existing version markers. The Release
workflow found the existing `v4.4.3` tag. The December 14 v4.5.0 release adds
its own changelog entry and version markers.
[Release run](https://github.com/deeason7/ai-career-hub/actions/runs/49065309408)

| Surface | Current evidence | What a visitor can use |
|---|---|---|
| [Streamlit](https://deeason-career.streamlit.app) | Four scheduled visits completed guest Job Match on December 20 after a manual wake | Guest demo and signed-in workspace. Use the wake control if prompted. |
| Hugging Face API | All 18 API jobs in the December 14–20 observation window passed | Backend health and application services |
| Protected Vercel preview | Work is paused. Anonymous root requests redirect to Vercel sign-in. | Readiness diagnostics |
| Public Vercel alias | December 4 root GET still returned HTML titled `expo-app` | Old build, not the advertised Career Hub demo |

### What the Vercel JSON means

`{"status":"ready","semantic":"legacy-unverified"}` is a diagnostic response.
It means the preview accepted basic readiness while the upstream did not supply
semantic-inference evidence. It neither demonstrates a usable frontend nor proves
that scoring works. It described the older API response; current direct API probes
now include semantic health. An old preview URL or deployment can still show older
behavior. No new authenticated Vercel browser check was performed for this update.

The default hosted preview restricts the proxy to readiness. A protected preview
with a separate API is required to test applicant workflows before promotion.
[Preview setup](../web/README.md#preview) · [Operating plan](VERCEL_IMPLEMENTATION_PLAN.md)

### Application changes in the December 13 deployment

The candidate merged in [PR #231](https://github.com/deeason7/ai-career-hub/pull/231).
It adds account, résumé, scoring and tracker fixes to Streamlit. The Next.js
workspace includes registration, résumé management, job match and
interview feedback, saved cover letters with review, revisions and PDF export,
and the tracker. URL-based Quick Apply saves a draft with a linked wishlist
entry. Pasted postings use Job Match and the manual drafting flow.
[Feature matrix](../web/README.md#why-vercel-is-being-considered)

The candidate also removes vectors after document deletion and expiry, filters
retrieval through current SQL records, and consumes refresh tokens atomically
while Redis is healthy. Local Node 24 build, TypeScript and 32 web tests passed.
The Streamlit suite passed 85 tests. Local retention and refresh tests used
isolated SQLite, vector adapters and a Redis test double.

At `e74284c`, the Linux Pipeline passed 426 PostgreSQL-backed tests with eight
expected live-provider failures, the Streamlit suite, the hosted image audit,
and offline model scoring. The browser run passed against disposable PostgreSQL,
Redis and Qdrant. It used deterministic responses for generation and refinement.
[Linux Pipeline](https://github.com/deeason7/ai-career-hub/actions/runs/49050278615) ·
[Browser workflow](https://github.com/deeason7/ai-career-hub/actions/runs/49050278753)

The deployed Streamlit workflow awaits its signed-in browser walkthrough.
Next.js promotion is paused. Its remaining
acceptance checks are in the [Vercel operating plan](VERCEL_IMPLEMENTATION_PLAN.md).

### Deployment baseline verification

| Check | Result | Scope |
|---|---|---|
| Backend regression suite | **372 passed, 8 expected live-provider failures** | PostgreSQL-backed CI on `e4364e7`; external generation uses test doubles |
| Streamlit tests | **63 passed** | Session, configuration and display regressions; framework tests are not a complete browser journey |
| Maintenance checks | **73 passed** | Documentation/release helpers and HTTP readiness checks, including socket tests on the runner |
| Hosted Python dependency audit | No known vulnerabilities reported, without advisory exclusions | Installed Qdrant-image Python packages; not an OS, frontend or live-container inventory audit |
| Offline MiniLM evaluation | **7/7 gates, 20 synthetic pairs**; minimum strong/weak gap **34.2 points**, strong/related **29.6 points**, boilerplate drift **0** | Hosted image, network disabled; small corpus used for calibration |
| Next.js build and browser integration | **22 checks**, plus two-account session/tracker journey | Disposable API, PostgreSQL, Redis and Qdrant; not full hosted feature parity |
| Production readiness | Deployment and 07:40 checks passed; at 20:35 the API passed and Streamlit was asleep | Readiness is time-specific; no new account, generation or PDF journey performed after this deployment |

Application/image evidence: [main deployment run](https://github.com/deeason7/ai-career-hub/actions/runs/47257615108).
Web evidence: [PR #224 browser run](https://github.com/deeason7/ai-career-hub/actions/runs/47256057239).
The earlier implementation baseline `fc0b082` also passed
[combined checks](https://github.com/deeason7/ai-career-hub/actions/runs/47133499287)
and [browser integration](https://github.com/deeason7/ai-career-hub/actions/runs/47133499437).

### Housekeeping delivered

PRs [#221](https://github.com/deeason7/ai-career-hub/pull/221),
[#222](https://github.com/deeason7/ai-career-hub/pull/222), and
[#223](https://github.com/deeason7/ai-career-hub/pull/223) consolidated deployment
checks, CI updates, session/security fixes and product documentation.
At the December 3 checkpoint, GitHub branches fell from **22 to 3** after ancestry
or patch-equivalence review, with restorable history retained. The Redis 8 proposal
remains separate; shared dependencies use Redis 7.4.1.

## Historical evidence

The core job-application workspace, Streamlit redesign, and first ATS evaluation
suite have shipped. The October evidence below records the earlier documentation/security
checkpoint; it is retained with its original dates and test scope. The
[product brief](PRODUCT.md) explains the user value; the
[refactoring plan](REFACTORING_PLAN.md) sets the next priorities.

## Deployed behavior verified on 2026-10-26

| Area | Evidence | What this establishes |
|---|---|---|
| Frontend availability | Streamlit was asleep; viewer wake returned 204, then runtime state was `RUNNING`, its health route returned `200 ok`, and the app shell returned 200 | The serving runtime recovered; browser interactions were not exercised |
| Account and résumé | Synthetic registration, login, upload, and structured parsing succeeded | The live account-to-résumé API path worked for one test account |
| Match feedback | Composite 72.8; semantic 78.8; weights 0.5/0.3/0.2 | All three scoring channels participated in this sample; August's semantic fallback was not reproduced |
| Saved application material | A 1,672-character letter was generated, then refined to 899 characters; export produced a valid PDF | Generation, refinement, and export completed through the saved-letter API path |
| Application tracking | Saved generation created a tracker entry; updating its status to `applied` succeeded | The saved-letter-to-tracker handoff worked for this sample |

The generated letter received model QA scores of 10/10 and its revision 10/8.
Those are the model's judgments, not independently established factual accuracy.
Synthetic documents and tracker records were deleted afterward; an empty smoke-test
account remains because the product has no account-deletion API.

The frontend outage was hidden by a monitor that accepted the provider's HTTP 200
sleep page. Keep Warm was still active, so GitHub schedule inactivity was not the
cause of this incident. Recovery instructions are in [DEPLOYMENT.md](../DEPLOYMENT.md).

## Released behavior and proposed improvements

The recovery and housekeeping changes are now on `main`, and the December 4
deployment verified the rebuilt backend. The code includes runtime monitoring,
semantic readiness, an offline model bundle, session recovery, QA sanitization,
actual scoring weights and frontend CI. A complete hosted browser journey after
that deployment remains unrun.

Earlier v4.4.3 builds omitted semantic health. The newer build supplies it while
retaining the same version string; historical `legacy-unverified` results must not
be presented as current inference failures or current proof of readiness.

AWS is a deprovisioned reference deployment and its custom domain is parked.
Current AWS billing has not been reconciled; retained DNS and snapshots may cost money.

## Verification record

**Historical October checkpoint.** The backend and production image were verified on **2026-10-29** at commit
`6398697`, after the PyJWT and LangGraph/SDK updates. The owner executed the isolated
Docker script; the saved logs and exit metadata confirm that both verification and
cleanup exited zero. The unchanged frontend retains its **2026-10-27** result.

| Check | Result | Limit |
|---|---|---|
| Full backend suite in Docker/PostgreSQL, 2026-10-29 | **363 passed, 8 expected failures** | Includes graph execution, task submission/polling and all four JWT regressions; external generation and Redis task storage use test doubles |
| Full frontend suite in Docker, 2026-10-27 | **63 passed** | Real framework imports with mocked session/network behavior; no interactive browser journey |
| Maintenance-script suite, 2026-10-28 | **29 passed** | Readiness, docs drift and release preflight regression checks |
| Lint, formatting, documentation | Passed; **28 Markdown files**, five matching current version markers | Static checks do not prove hosted behavior |
| Production image build, 2026-10-29 | Passed, `linux/amd64`; PyJWT **2.15.0**, LangGraph **1.2.14**, SDK **0.4.6** verified | Candidate image remains local and unreleased |
| Bundled model inference, 2026-10-29 | Passed offline as the non-root serving user | Verifies packaged model loading rather than deployed-host behavior |
| Model-backed scoring evaluation, 2026-10-29 | **7/7 gates passed, 20 pairs**, container network disabled | Synthetic corpus; model details and limits below |
| Interactive hosted-browser journey | Not run | Runtime/API smoke is separate evidence |
| Dependency review, 2026-10-28 | 177 package/version records queried; findings in six backend packages | Review of Docker installation logs, not a complete installed-image or deployed-environment audit |

The frontend's first full run exposed a smoke test that patched configuration after
Python had cached its imported module. The corrected test loads an isolated namespace
and covers both default and configured API URLs; the full rerun passed. Test containers,
network and disposable volumes were removed after verification.

The [cleanup checkpoint](CHECKPOINT.md) records scope and remaining release gates.
A local image and passing tests do not establish that unreleased code serves users.

The [dependency review](DEPENDENCY_REVIEW.md) reproduced a JWT parsing failure on
Python 3.11. The updated Docker suite confirms that PyJWT 2.15.0 rejects deeply
nested headers through both token helpers and returns HTTP 401 from the profile
and refresh routes. The production image separately verified the installed version
and non-root user. The October suite totals were **455 passed**, with eight expected
failures; the eight focused helper checks and four local graph checks overlap and
are not added to that total.
The current hosted-image audit supersedes the October audit gap; legacy/OS/frontend coverage and production release gates remain separate.

## Measured quality and operating results

| Result | Measurement | Method and limit |
|---|---|---|
| More consistent résumé-fit feedback | Employer-boilerplate movement fell **3.5 → 0 points across 20 labeled pairs**, 2026-08-21 | Filtering before both semantic and keyword scoring; synthetic offline corpus, not an employer acceptance result |
| Repeatable scoring evaluation | **7 gating checks**; strong/weak separation **34.2 points**, strong/related **29.6 points**, reproduced **2026-12-04** | Real MiniLM model; four synthetic résumés × five postings; not an independent test set |
| Smaller inference container | **3.38 GB → 662 MB (about 80%)**, 2026-06-05 | Historical CPU-only PyTorch build; current image size, startup improvement, and billing savings were not measured |

The [evaluation guide](../backend/evals/README.md) documents the corpus, thresholds,
and reproduction command. Preserve model, corpus, version, date, and sample size
with any reported measurement.

## What the evidence does not yet cover

- The full hosted signed-in Streamlit walkthrough and an unattended return
  from a confirmed sleep state.
- Preparation time saved, reduced review effort, user adoption, conversion, or hiring outcomes.
- Human calibration of the cover-letter judge and claim-level groundedness.
- The structure-scoring channel across varied résumé layouts; the current corpus
  deliberately holds structure constant.
- The candidate's registration-to-application journey in a protected hosted
  browser, including saved Quick Apply, PDF export and the résumé upload boundary.
- Reliable persisted failure states for refinements and reconciliation of legacy
  old-text placeholders.
- Hosted verification of the new Tracker details editor and Quick Apply import
  for postings that supply descriptions only in structured JSON-LD.
  [Walkthrough](DEMO.md)

The next product work should close these workflow and measurement gaps. The
[product measurement plan](PRODUCT.md#measuring-user-value) defines how to collect
business evidence without treating model scores or feature counts as user impact.
