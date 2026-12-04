# Housekeeping checkpoint

**Reviewed: 2026-12-04.** The housekeeping changes reached `main` through
[PR #224](https://github.com/deeason7/ai-career-hub/pull/224), and the backend
deployment passed. The API still identifies as **v4.4.3** because no version bump
accompanied that merge. [Project status](PROJECT_STATUS.md) records the deployed
revision, dated evidence and outstanding product checks.

## What changed

| Area | Cleanup |
|---|---|
| Product presentation | Shorter README, applicant journey diagram, outcome definitions and documentation map |
| Current references | Hosting topology, async contracts, refresh/session behavior, scoring and retention limits |
| Dependency hygiene | Shared hosted constraints, separate Qdrant/legacy Chroma images, unused frontend parsers removed |
| Security fixes | Rotated refresh tokens retained; QA job text sanitized; public health errors redacted; local ports bound to loopback |
| Verification | Frontend tests gate deployment; local Markdown links and five version markers checked; release preflight validates edits |
| Branch cleanup | Reviewed merged and equivalent work consolidated; obsolete branches removed with restorable history preserved |

## Keep, remove and defer

| Decision | Reason |
|---|---|
| Remove frontend `PyPDF2`, `python-docx` | Uploads and PDF generation belong to the backend |
| Keep backend parsers and migration history | They implement document handling and upgrade paths |
| Keep AWS, n8n, Ollama, Chroma and legacy FAISS paths | Supported optional paths still have implementation references |
| Keep the Redis 8 dependency proposal separate | The shared manifest currently uses Redis 7.4.1 with the limiter's supported storage extra |
| Retain dated benchmark and incident evidence | Results describe their tested source and runtime, not every later revision |

## Verification and release gates

| Gate | Latest established evidence |
|---|---|
| Hosted integration baseline | PR #221: 359 backend passes, eight expected live-provider failures, installed-image audit and offline seven-gate scoring passed |
| Next.js preview | 22 checks, production build and two-account Chrome journey against disposable services passed again for PR #223 |
| CI action consolidation | PR #222: combined Pipeline, browser and on-demand scoring workflows passed |
| Housekeeping changes | PR #223 at `fc0b082`: 372 backend, 63 frontend and 73 maintenance tests passed, with eight expected live-provider failures |
| Live service | December 4 deployment and monitoring passed API, database, Redis, Qdrant, semantic inference and Streamlit runtime checks |
| Public Vercel cutover | Pending: the public alias serves the previous Expo application; protected previews are separate |
| Production release | Backend deployed from `e4364e7`; version/changelog finalization and a full post-deploy browser journey remain pending |
| Security coverage | Hosted Python audit passed without exclusions; legacy profile, OS packages, frontend inventory and default-branch alerts need separate reconciliation |

The older synthetic API journey covered upload, analysis, saved-letter generation,
refinement, PDF and tracking. The newer browser test covers session and tracker
behavior against disposable data. Neither establishes full Next.js feature parity
or continuous hosted availability. See [verification history](PROJECT_STATUS.md).

## Known issues carried forward

Quick Apply's transient draft remains separate from saved letters, QA, revisions,
PDF and tracker handoff. Refinement lacks an explicit failure state. SQL expiry
does not fully remove derived vectors, and letter/job-description indexing can
reuse a source ID. Streamlit access cookies remain browser-readable; revocation
fails open and is not atomic. Route quotas and outbound URL controls have limits.
See [Security](../SECURITY.md).

## Next checkpoint

Finish the documentation checkpoint before further Vercel work. Then address
release identity and hosted validation, complete frontend parity before promotion,
and use the [product-led refactoring plan](REFACTORING_PLAN.md) to connect Quick Apply
to a saved application. Measure task completion and review effort before claiming time savings
or hiring impact. No schema change is part of this consolidation.
