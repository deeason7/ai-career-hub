# Refactoring plan: complete the application journey

[Product brief](PRODUCT.md) · [Cleanup checkpoint](CHECKPOINT.md) · [Current evidence](PROJECT_STATUS.md)

The product helps a candidate decide whether a role fits, prepare application
material they can review, and follow up on applications. This plan connects those
three outcomes and records the progress of the local release candidate. See the
status page for deployment evidence. [Project status](PROJECT_STATUS.md)

## Product narrative

| Outcome | What the product does today | Next improvement |
|---|---|---|
| Decide where to apply | Compares a resume with a posting, explains fit signals and skill gaps | Keep the source posting and evidence attached to the application |
| Prepare an application | Generates a letter with QA, revisions and PDF export | Verify the candidate Quick Apply handoff to the saved-letter workflow |
| Follow through | Tracks application status, notes and deadlines | Verify that saved Quick Apply drafts create linked tracker entries |

The portfolio story should follow this sequence. Technology explains **how** the
outcome was delivered; it does not substitute for evidence that the outcome improved.

## 0. Close the housekeeping and release gates

**December 4 priority: finish the visitor documentation before more Vercel work.**
A new visitor should know what Career Hub does, reach the working Streamlit demo,
try fictional data, and distinguish delivered capabilities from planned work.

The housekeeping baseline is merged into `main`. Its backend deployment and strict
readiness checks passed, including semantic inference. The merge retained v4.4.3,
so release identity and changelog finalization still need attention. A full hosted
browser journey and Vercel feature parity remain open. See the
[checkpoint gates](CHECKPOINT.md#verification-and-release-gates).

Acceptance for this documentation checkpoint:

- One clear demo link, a reproducible sample journey, and a navigable documentation map.
- Current deployment evidence separated from historical measurements and isolated tests.
- No invented adoption, preparation-time, savings or hiring claims.
- Vercel diagnostics never presented as a complete product.
- Local links, anchors and existing version markers pass documentation checks.

### Before returning to Vercel

The new frontend should provide the same core applicant tasks through the existing
FastAPI service. Its proposed benefit is control over the browser experience,
navigation and session handling. It does not require a duplicate backend and does
not remove the shared API's availability constraints.

Use the [feature matrix](../web/README.md#why-vercel-is-being-considered) as the
completion checklist. Demonstrate registration, résumé upload, fit review, saved
draft, review/refinement, PDF export and tracker behavior on an isolated hosted
preview before promoting the public URL. The read-only health page is an
engineering check, not acceptance of that user journey.

## 1. Connect Quick Apply to a saved application

**User value:** a candidate can return to the application, review its claims, revise
it and track it without copying a transient draft into a different tool.

The local release candidate saves the extracted posting, fit score, and generated
draft with a linked wishlist entry and the public job URL. It uses the existing
QA, revision, and PDF flows. A retry with the same request ID reuses the saved
letter and tracker IDs. After a reload, users can open the saved records in Cover
Letter and Tracker. Pasted postings go through the manual flow. Persisting the
full fit breakdown and interview results remains open. [API contract](API.md)

Acceptance:

- URL or pasted posting → selected resume → fit review → saved draft → QA → revision
  → PDF → tracker is a single navigable journey.
- Refreshing/reopening the page retrieves the saved work.
- Retrying a submission does not create duplicate letters or tracker entries.
- Partial analysis is visible and cannot masquerade as a completed application.
- Ownership checks cover every linked record and cross-user lookup.

Measure successful journey completion, manual copying steps and median preparation
time using the same scripted tasks before and after the change.

## 2. Make waiting, failure and recovery understandable

**User value:** candidates know whether work is running, finished or needs a retry,
and do not mistake old content for a newly refined letter.

New revisions start with empty draft text in the local release candidate. The
client polls for a bounded time and activation requires a completed draft. A
retry with the same request ID reuses the revision. An explicit stored failure
state, reconciliation of legacy placeholders, and recovery after a worker
interruption remain open. [API contract](API.md)

Acceptance: generation/refinement success, provider limits, process interruption,
expired task state and retry all produce bounded, actionable UI states. A placeholder
revision cannot be activated as a successful new result. Terminal failures survive
reload, and a retry produces at most one intended revision.

Measure failed/stuck run frequency, recovery success and time to a useful error message.

## 3. Complete privacy and document lifecycle behavior

**User value:** deleting or expiring an application removes its associated personal
material consistently and retrieval cannot resurrect stale document text.

The local release candidate scopes vector replacement to the owner, source ID,
and source type. New letter indexing and posting indexing retain both sets of
chunks. Reindexing from saved records is needed to recover previously overwritten
chunks. Manual résumé deletion and scheduled expiry now request vector cleanup after
SQL commit and preserve tracker history. Search and stats use current SQL records.
Reindexing and background writers recheck source eligibility. Durable cleanup after
store or worker outages and reconciliation of existing orphan chunks remain open.

Acceptance: explicit deletion and scheduled expiry remove all intended source chunks;
vector outage/retry is recoverable; repeated cleanup is safe; reindex does not recreate
deleted content; one user's deletion never affects another user's collection. Verify
the authenticated daily cleanup schedule and its reported results.

Measure cross-store deletion completeness and retry recovery using seeded fixtures.
These are controlled test results, not a claim about all provider backups or logs.

## 4. Strengthen sessions and reproducible delivery

**User value:** users retain an understandable session and the demo behaves consistently
across rebuilds, outages and releases.

The candidate consumes refresh tokens atomically with healthy Redis and retains the
outage policy. Verify behavior with real Redis. Review durable sessions, concurrent
sign-out and the fail-open policy. Review route quotas, upload and resource
limits and outbound URL controls. Inventory current backend audit exceptions and pin
frontend dependencies against a tested Python/Streamlit baseline. Remove further
optional packages only after an import inventory, clean image build and exercised
fallback path demonstrate they are unused.

Acceptance: threat-focused tests for ownership, replay, logout, outage and URL handling;
a reproducible image with offline model loading; dependency audit results including
accepted exceptions; actual frontend runtime and semantic inference checked after deploy.
Independent monitoring can follow if GitHub scheduling proves insufficient.

## 5. Gather evidence for three résumé bullets

Run a small, consented usability study or a clearly labeled controlled benchmark.
Use representative resume/posting pairs, the same task boundaries for the manual
baseline and product flow, and record sample size, failures and observation dates.
Avoid storing real resumes in analytics or public fixtures. Model QA scores are not
independent evidence of factual accuracy; human review must label unsupported claims.

| X: accomplishment | Y: evidence to collect | Z: method to explain |
|---|---|---|
| Helped candidates prioritize relevant roles | Fit-review completion and time; evaluation quality on a labeled corpus | Explainable semantic, keyword and section analysis linked to a saved posting |
| Reduced application preparation effort | Median end-to-end preparation time versus a manual baseline; completion rate and unsupported-claim rate | Unified drafting, claim review, revision and export |
| Improved application follow-through | Percentage of completed drafts linked to tracker records; duplicate and missing-record counts | Persistent application IDs and a direct draft-to-tracker handoff |

Use measured results in the final XYZ bullets only after collecting them. A truthful
current description may state demonstrated scope (one tested API journey, seven
agent steps, a 20-pair synthetic scoring corpus), but these counts are not user
adoption, hours saved, hiring improvements or revenue. See [Product](PRODUCT.md) for
three present-tense portfolio statements and [Status](PROJECT_STATUS.md) for dated evidence.

## Scope boundaries

Keep FastAPI, Streamlit, the shared encoder, existing deployment options and migration
history during this sequence. A visual refresh should improve the completed workflow
and accessibility after its states are coherent. A framework rewrite, model fine-tune,
new cloud stack or broad package upgrade requires its own measured problem and plan.
