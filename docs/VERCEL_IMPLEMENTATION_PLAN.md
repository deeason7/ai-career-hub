# AI Career Hub Vercel operating plan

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

**November 27, 2026.** Make Next.js on Vercel Hobby the primary AI Career Hub frontend for at least a year. Keep it in `web/` in the existing GitHub repository and use the existing FastAPI container on Hugging Face Spaces as the production API. Switch the primary URL after verifying feature parity. Limit backend work to release verification, session security, and fixes needed to operate the app safely. [Readiness report](VERCEL_HOBBY_READINESS.md) · [Vercel project roots](https://vercel.com/docs/builds/configure-a-build#root-directory)

## Verified implementation on November 28

The hosted dependency fix merged to `develop` in [PR #219](https://github.com/deeason7/ai-career-hub/pull/219).
GitHub built the Hugging Face Docker target, checked its installed Python packages
with zero advisory exclusions, and reported no known vulnerabilities. All seven
offline MiniLM scoring checks passed. The application suite had 353 passes and
eight expected failures. The embedded Chroma profile remains available to local
development and AWS standby. Its open advisories still gate an AWS release.
[Image and application checks](https://github.com/deeason7/ai-career-hub/actions/runs/46107059926)

The frontend, monitoring and dependency PRs all merged into `develop` at
`49e8aed228794317c7c99666e8706fa654de53b0`. All 18 web checks passed.
Chrome exercised the production web build with the same revision's hosted
FastAPI image, disposable PostgreSQL, Redis and Qdrant, and offline MiniLM.
It checked sign-in, session renewal, tracker creation, editing, deletion,
account isolation and sign-out. [Browser CI](https://github.com/deeason7/ai-career-hub/actions/runs/46156962312) · [Monitoring PR](https://github.com/deeason7/ai-career-hub/pull/218)

The `deeason` Hobby team's `ai-career-hub` project uses the Next.js preset,
Node 24 and the `web/` root. Automatic assignment of production domains is off.
Vercel classified its first upload as Production. That build was canceled before
alias assignment. The subsequent deployment of the merged web source is Ready
in Preview. An anonymous request redirected to Vercel sign-in. The protected
homepage and readiness route returned HTTP 200. The tracker returned HTTP 403
with `read_only_preview`. The temporary verification credential was revoked.
[Protected preview](https://ai-career-newqlybtz-deeason.vercel.app) · [Deployment details](https://vercel.com/deeason/ai-career-hub/8vdiJshS9fgo3gxNh3jjKusbuxsp)

The upstream Space runs API `4.4.3` on CPU Basic at revision
`1617873b7fd91fa5590ae3bb5d78cd9fcac8b207`. Hosted readiness passed for
PostgreSQL, Redis and Qdrant and returned `legacy-unverified` for semantic
inference. A later preview built directly from GitHub at the same `develop`
SHA. The protected branch URL returned HTTP 200 for readiness and HTTP 403 for
the tracker. The temporary verification credential was revoked. The owner confirmed that
`deeason7/ai-career-hub` is connected and Production tracks `main`. Vercel
subsequently completed automatic Git previews for updates to the two Dependabot
branches. [PR #215 deployment](https://vercel.com/deeason/ai-career-hub/GweKWXJLmMSeh6oym7v2yCvXVQ6u) · [PR #216 deployment](https://vercel.com/deeason/ai-career-hub/GCmdebppTp2iUmfXaWnZfG9oyGcS)

The public application still uses Streamlit. Production `main` at `695a753`
lacks `web/`. The documentation corrections are available in
[PR #220](https://github.com/deeason7/ai-career-hub/pull/220). A writable
hosted pilot still needs isolated data and an API. Natural cold-start measurement
and public cutover are pending.
[Develop preview](https://ai-career-hub-git-develop-deeason.vercel.app) · [Git deployment](https://vercel.com/deeason/ai-career-hub/BYHshckKNRq7jrWMn5Nz9NLj5FqC) · [Space runtime](https://huggingface.co/api/spaces/Deeason/careerhub)

## Repository and hosting

| Surface | Decision for the year |
| --- | --- |
| GitHub | Use short-lived branches such as `feat/vercel-web` and the existing protected `develop` → `main` release flow. `main` is the long-term source of truth and Vercel's production build source. Give `web/` its own manifest, lockfile and CI checks. Keeping the API and both clients in one repo allows contract changes and their tests to be reviewed together. [Existing release flow](../DEPLOYMENT.md#release-flow) |
| Vercel Hobby | Link a dedicated Next.js project with `web/` as its root. Use the built-in Preview and Production environments with separate configuration and Standard Protection for previews. Start with the project's stable Vercel URL. Turn off automatic production domain assignment so a successful build can be verified before it serves users. Keep account onboarding separate from project linking. [Vercel onboarding](https://vercel.com/get-started.md) · [Vercel environments](https://vercel.com/docs/deployments/environments) · [Preview protection](https://vercel.com/docs/deployment-protection) · [Staged promotion](https://vercel.com/docs/deployments/promoting-a-deployment) |
| FastAPI and data | Keep the existing Hugging Face Space, Neon PostgreSQL, Upstash Redis, Qdrant and Groq. Users can access their existing accounts and records through the shared API and database. The Space is an upstream dependency for signed-in features. CPU Basic can sleep, and creating a new Docker Space requires a paid plan. CPU Basic hardware itself has no hourly charge. Plan test hosting and recovery around the existing Space. [Existing topology](../DEPLOYMENT.md#active-topology) · [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) |
| Streamlit and AWS | Keep the Streamlit URL as a checked fallback during rollout. It shares the API, so it can cover a frontend regression when its own runtime is healthy. Use a maintenance state during an API outage. Review whether to retire the live legacy UI after the first stable month. AWS is a deprovisioned standby reference and requires restoration before use. [Runtime monitoring](KEEPALIVE.md) · [AWS runbook](deployment/AWS.md) |

## Implementation order

1. **Prepare the release baseline.** Onboard the existing Hobby account using the Vercel guide and verify CLI identity and MCP access before linking. Start development in an isolated worktree. Inventory the live API revision, routes, credentials by environment, provider quotas and recovery settings. Release the reviewed backend dependency fixes through their own PRs. Check the known refresh-token rotation and revocation behavior and the résumé/vector retention gaps before exposing the new UI to real documents. [Vercel onboarding](https://vercel.com/get-started.md) · [Dependency review](DEPENDENCY_REVIEW.md) · [Security and retention](../SECURITY.md)
2. **Build and prove one complete browser workflow.** Implement sign-in, refresh across reloads, sign-out, and tracker list/create/update/delete. Validate locally and in a protected Vercel preview. Use the existing Compose/PostgreSQL setup with disposable data in CI. A hosted write-test preview needs a reachable isolated API with separate signing and provider credentials, plus separate PostgreSQL, Redis and Qdrant data. Provision a small isolated test API when there is an approved host and budget. While that endpoint is pending, run write tests in CI and use the protected Vercel preview for environment and read-only checks. [Local development](../CONTRIBUTING.md#running-locally) · [Current smoke test scope](../DEPLOYMENT.md#validate-before-calling-a-release-ready)
3. **Complete the product before switching the primary URL.** Use the current UI as the checklist for registration, dashboard, Quick Apply, résumé upload and activation, job match, cover-letter generation and refinement, PDF export, tracker, navigation, and relevant onboarding and disclosures. Exercise the 5 MiB upload boundary on the real Vercel route and verify the AI workflows with synthetic documents. A protected pilot can exercise the full flow before public rollout. Existing users sign in on the new hostname and should see their saved records. [Current navigation](../frontend/app.py) · [API contract](API.md) · [Privacy and AI disclosures](../frontend/views/legal.py)
4. **Cut over with a tested release pair.** Verify the backend actually serving production, stage the Vercel build from the approved SHA with production configuration, and test the staged URL before assigning the production domain. Verify the public hostname immediately after promotion. Preserve the previous frontend build and a recovery link during the initial observation period. The project owner reviews any required provider spend or feature scope change before rollout. [Vercel staged promotion](https://vercel.com/docs/deployments/promoting-a-deployment) · [Vercel Hobby rollback](https://vercel.com/docs/instant-rollback)

## Release workflow and compatibility

- **One tested API contract.** Generate web request and response types from FastAPI's OpenAPI schema and check for drift in CI. Cover behavior that the schema alone cannot guarantee, including form-encoded sign-in, refresh cookies, tracker `PATCH`, errors, response bodies, and both `202` task IDs and `200` inline results. Record the web Git SHA, deployed Space revision and API contract revision together. The current release and checkpoint both declare `4.4.3`, so a version string alone cannot verify the running code. [Auth routes](../backend/app/api/v1/endpoints/auth.py) · [Tracker endpoints](../backend/app/api/v1/endpoints/job_tracker.py) · [Match task contract](../backend/app/api/v1/endpoints/analysis.py) · [Project status](PROJECT_STATUS.md)
- **Independent builds with a coordinated release.** Keep the required PR check reporting on every relevant PR. At the job level, select work based on changes to `web/`, `backend/`, shared contracts, build inputs and workflow files. After validating the deployment paths, gate the Hugging Face sync on backend-related changes or an explicit redeploy. Today a merge to `main` can redeploy the backend even for web-only work. Probe Hugging Face and Streamlit separately so a sleeping legacy UI does not block a healthy API release. Vercel's Git rules and production promotion handle the web release. [Current pipeline](../.github/workflows/pipeline.yml) · [GitHub required-check behavior](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) · [Vercel Git configuration](https://vercel.com/docs/project-configuration/git-configuration)
- **Backward-compatible changes first.** Add compatible API and schema changes before moving either frontend to them. Test the current and candidate clients with the candidate backend where an API contract changes. Apply reviewed database migrations in a serialized release step before a schema-changing activation, using a verified recovery point. Remove old fields or routes after the deployed clients and immediate rollback targets have stopped using them. [Current migration flow](../DEPLOYMENT.md#release-flow) · [AWS rollback caveat](deployment/AWS.md#deployment-and-rollback)

## Browser integration and production checks

| Risk | Design and acceptance check |
| --- | --- |
| Wrong backend or cross-origin breakage | Use a fixed upstream API origin per deployment and an allowlisted same-origin Next.js route for JSON and session requests. Validate that the configured origin and release match the intended environment. Preserve canonical resource paths, status codes and request IDs. Verify tracker edits through the browser because the current API's CORS allowlist omits `PATCH`. [CORS configuration](../backend/app/main.py) · [Tracker endpoints](../backend/app/api/v1/endpoints/job_tracker.py) |
| Session or user data exposure | Use host-scoped, Secure, HttpOnly session cookies and protect cookie-backed mutations with origin checks. Disable shared caching on personalized routes. Keep credentials, tokens and document content out of client bundles and diagnostic logs. Test refresh in concurrent requests and tabs, logout and revoked tokens, account isolation with two synthetic users, and per-client throttling through the actual proxy. Resolve the existing refresh race and define behavior during Redis outages before accepting real user data on the new UI. [Auth implementation](../backend/app/api/v1/endpoints/auth.py) · [Security record](../SECURITY.md) |
| Large uploads and downloads | Keep 5 MiB résumé support. Test a dedicated authenticated external rewrite using the real payload and the 120-second proxy limit. If it fails, use a direct bearer-authenticated `POST` to the API with exact allowed web origins and validate the same limits and ownership there. Vercel Functions themselves cap request bodies at 4.5 MB on Hobby. Verify PDF/DOCX/TXT near the limit, oversized rejection, and PDF streaming/download. [Résumé upload](../backend/app/api/v1/endpoints/resumes.py) · [Function payload limits](https://vercel.com/docs/functions/limitations#request-body-size) · [External rewrite limit](https://vercel.com/docs/limits#proxied-request-timeout) |
| Cold starts and interrupted work | Test upstream sleep/unavailability, provider HTML errors, rate limits and expired sessions. Keep temporary outages distinct from invalid credentials. Retry safe reads with bounds and check for an existing result before resubmitting an uncertain write. Verify task polling can recover after a page reload, backs off, stops at completion and handles lost tasks. Keep execution and model inference on the API host. [Agent task contract](../backend/app/api/v1/endpoints/agent.py) · [Match task contract](../backend/app/api/v1/endpoints/analysis.py) |

## Operating the service for a year

| Cadence | Owner actions |
| --- | --- |
| Every release | Run build, contract and browser checks. Record the frontend and API revisions, smoke-test the public URL, and keep a known-good Git release and Vercel deployment ID. Hobby Instant Rollback covers the immediately previous production deployment and restores its older environment settings. Redeploy an older Git release with reviewed configuration if needed. An API or schema rollback needs its own recovery decision. [Vercel rollback](https://vercel.com/docs/instant-rollback) · [Deployment retention](https://vercel.com/changelog/hobby-projects-now-retain-fewer-deployments-to-free-up-storage) |
| First month and ongoing | Monitor frontend reachability, API dependency readiness and the user-facing proxy separately. Track errors, warm latency, cold-start recovery, and failure rates for uploads and AI tasks. Send actionable failures to the repo owner. Keep scheduled document cleanup and verify it runs independently. Use sanitized probe results for incident history because Hobby runtime logs are short-lived. Set internal reliability targets once there is a baseline. [Current monitoring](KEEPALIVE.md) · [Vercel logs](https://vercel.com/docs/limits#logs) · [Google SRE on service objectives](https://sre.google/workbook/implementing-slos/) |
| Monthly | Review Vercel usage, backend uptime, provider quotas, dependency updates, and whether scheduled Actions are still running. Review capacity when forecast usage approaches the cap. Vercel Hobby is for personal, non-commercial use. If cold starts or availability repeatedly miss the project's targets, evaluate always-on container hosting for the API first. If usage or commercial scope changes at the web layer, review Vercel plan eligibility separately. [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Hugging Face lifecycle](https://huggingface.co/docs/hub/spaces-overview#lifecycle-management) · [GitHub scheduled workflow inactivity](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows) |
| Before launch and quarterly | Test a database restore into an isolated environment and verify account, tracker and document consistency. Verify the actual recovery window in the Neon console. Neon currently advertises a six-hour instant restore window on Free. If the needed recovery window exceeds what the account provides, agree on encrypted, access-controlled backups or a longer restore tier. Document how vector data is rebuilt and how expired or deleted content is handled after a restore. [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project) · [Current deletion coverage](../SECURITY.md#data-handling) |

**Public cutover criteria.** Exercise the real API from a protected hosted Vercel preview using isolated data. Verify session, tracker and upload behavior, close the pending release findings, and rehearse recovery. Hosted staging capacity, production browser behavior and provider account quotas remain unverified. The implementation and integration merges were approved on November 28. Public release requires separate verification.
