# AI Career Hub documentation

[Project home](../README.md) · [Try the demo](https://deeason-career.streamlit.app)

**From a job posting to a reviewed application and a clear next step.**

New here? [Try the guided demo](DEMO.md) with a fictional résumé and posting.
It includes downloads, a refinement prompt, expected results, and recovery tips. For a local workspace, start with
[setup and troubleshooting](../CONTRIBUTING.md#running-locally).

Each topic below has one primary guide. The status and checkpoint pages distinguish
deployed source, tagged releases, isolated tests and unfinished work; the changelog
preserves history. Deployment evidence was reviewed on **December 4, 2026**.

## Understand the product

| Document | Use it to |
|---|---|
| [Guided demo](DEMO.md) | Try the actual Streamlit product with fictional data; understand what to expect and what remains incomplete |
| [Product brief](PRODUCT.md) | Understand the candidate's problem, current workflow, product boundaries, and how user value will be measured |
| [Project status](PROJECT_STATUS.md) | Check what was verified, which release is deployed, and what remains before a new release |
| [Cleanup checkpoint](CHECKPOINT.md) | Review the cleaned baseline, verification results, and unresolved gates |
| [Refactoring plan](REFACTORING_PLAN.md) | Connect the next engineering changes to completed application workflows and measurable user value |
| [Changelog](../CHANGELOG.md) | Read the versioned history without treating old deployment details as current instructions |

## Build and integrate

| Document | Use it to |
|---|---|
| [Contributing](../CONTRIBUTING.md) | Set up the local stack, run checks, and follow the branch/review workflow |
| [Backend guide](../backend/README.md) | Navigate the API implementation and its development entry points |
| [Architecture](ARCHITECTURE.md) | Trace requests, asynchronous work, application data, and model dependencies |
| [API reference](API.md) | Find routes, payloads, authentication, task polling, and response contracts |
| [Configuration](CONFIGURATION.md) | Configure the database, model providers, storage, and runtime flags |
| [Architecture decisions](adr/README.md) | Understand the tradeoffs behind the established design |
| [Evaluation guide](../backend/evals/README.md) | Reproduce scoring benchmarks and interpret their limits |

## Operate and protect

| Document | Use it to |
|---|---|
| [Next.js preview operations](../web/README.md) | Understand why the hosted preview is diagnostic-only; configure isolated session/tracker tests |
| [Deployment and recovery](../DEPLOYMENT.md) | Run the active hosted deployment, verify readiness, and recover sleeping services |
| [Security](../SECURITY.md) | Review controls, known limitations, and vulnerability-reporting instructions |
| [Dependency review](DEPENDENCY_REVIEW.md) | Review dated package findings, the JWT fix, and the remaining security release gate |
| [AWS infrastructure reference](../INFRASTRUCTURE.md) | Understand the deprovisioned AWS target before a separately planned restoration |
| [AWS operating procedures](deployment/AWS.md) | Consult the retained deployment and wake/sleep procedures when working on that optional target |
| [Keepalive diagnosis](KEEPALIVE.md) | Distinguish provider outages from probe defects, reproduce regressions, and verify the active schedule |
| [Retired alternative scheduler](../infra/keep-warm/README.md) | Understand why the duplicate worker was removed and use the canonical checker |

## Hosting plans and historical assessments

These guides describe proposed work and dated provider research. They are not
evidence that the Vercel interface is complete. Recheck provider limits and pricing
before making a hosting decision.

- [Vercel implementation plan](VERCEL_IMPLEMENTATION_PLAN.md): intended frontend parity and promotion gates.
- [Vercel hosting assessment](VERCEL_HOBBY_READINESS.md): November 27 feasibility research.
- [API reliability plan](HF_API_RELIABILITY_PLAN.md): recovery design and remaining observation work.
- [API recovery runbook](HF_API_RECOVERY.md): current troubleshooting commands.

## Keep references current

Product capabilities belong in the product brief; measurements need a date, method,
and sample size in the status/evaluation documents. Endpoint or environment changes
must update the corresponding API/configuration reference. Release notes record
historical behavior; operating guides describe the current deployment.

Run `make docs-check` from the repository root after editing. It checks local Markdown
links, heading anchors, and the five current release markers. Keep the latest release
summary in the root README and the complete history in CHANGELOG.
