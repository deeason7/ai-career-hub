# Career Hub web

The public demo is the [Streamlit app](https://deeason-career.streamlit.app).
Try the application workflows with the fictional documents in the
[sample walkthrough](../docs/DEMO.md).

This directory implements the Next.js frontend for the existing FastAPI service.
The default hosted preview exposes **readiness only**. Applicant workflows are
available in development and in a protected preview connected to a separate test API.

## Why Vercel is being considered

Next.js adds control over navigation, responsive layouts and session handling
while reusing the same API and records. The table describes the release candidate.

| Workflow | Next.js candidate |
|---|---|
| Account | Register, sign in, renew a session and sign out |
| Résumés | Upload PDF, DOCX or TXT, preview extracted text, select an active résumé and delete a résumé |
| Job Match | Compare a résumé with a pasted posting, inspect fit feedback and interview questions, and start a cover-letter draft |
| Quick Apply | Analyze a supported job URL, save a cover letter and linked wishlist entry, and open the saved letter |
| Cover Letters | Generate a saved draft, read its AI review, refine and activate revisions, and download TXT or PDF |
| Tracker | List, create, edit and delete application records |

Promotion requires a browser run against the matching protected hosted API,
verification of résumé uploads near the 5 MiB boundary, and the remaining
[release checks](../docs/VERCEL_IMPLEMENTATION_PLAN.md). The candidate's serving
status and verification evidence are tracked in [Project status](../docs/PROJECT_STATUS.md).

## Understanding the readiness response

Opening `/api/readiness` returns JSON, for example:

```json
{"status":"ready","semantic":"legacy-unverified"}
```

That older result means the proxy accepted basic readiness while the upstream
omitted its semantic-inference check. Verify `ready` with `semantic: "ok"` on the
candidate deployment before testing workflows. The protected diagnostic preview
may require Vercel sign-in. The last documented public alias check returned an
old Expo build. [Current deployment evidence](../docs/PROJECT_STATUS.md)

## Development

Use Node.js 24. Copy `.env.example` to `.env.local` and start the
[local FastAPI and database services](../CONTRIBUTING.md#running-locally).
Run `npm ci` and `npm run dev` from this directory. Use synthetic accounts and
documents.

Use `npm test`, `npm run typecheck`, and `npm run build` to check a change.

## Preview

The [protected diagnostic preview](https://ai-career-hub-git-develop-deeason.vercel.app)
uses the live API for read-only readiness. Vercel tracks `main` for Production.
Domain assignment and hosted acceptance checks are separate release steps.
[Deployment and release gates](../DEPLOYMENT.md#vercel-web)

Set the Vercel root directory to `web/` and enable Vercel Authentication for
Preview. Set `CAREER_HUB_API_ORIGIN=https://deeason-careerhub.hf.space` in the
read-only Preview environment. The preview homepage links to `/api/readiness`.
To exercise the applicant workspace, configure the disposable backend below.
The preview then sends both readiness and applicant requests through the staging
gateway. Keep `CAREER_HUB_API_ORIGIN` set to the production API origin so the
proxy can reject it as a write-test target.

In Production set `CAREER_HUB_API_ORIGIN` and the exact browser origin in
`CAREER_HUB_WEB_ORIGIN`. Hosted previews use their Vercel deployment origin
by default. Configure the exact preview origin when using a fixed alias.

Before production, verify deployed session rotation and revocation, account
isolation and [per-client limits](#per-client-limits-on-vercel) through the proxy.

The same-origin proxy serves the workflow routes in the table above. Access and
refresh tokens use HttpOnly cookies. The refresh cookie is scoped to
`/api/session`, and personalized responses use `private, no-store`.

### Test the applicant workflow from a protected hosted preview

This test uses the same `hosted` Docker image as Hugging Face, with disposable
PostgreSQL, Redis and Qdrant services. A temporary tunnel provides HTTPS for the
test. The gateway requires a random token and allows readiness and the applicant
workflow routes. Docker Compose and `cloudflared` run on the test machine.
[Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

1. Start Docker. In the checkout for the preview commit, run these commands from
   the repository root. Generate new keys for each test. The gateway is the only
   service published on the host.

   ```bash
   export PREVIEW_SIGNING_KEY="$(openssl rand -hex 32)"
   export CAREER_HUB_PREVIEW_API_TOKEN="$(openssl rand -hex 32)"
   export CAREER_HUB_PROXY_KEY="$(openssl rand -hex 32)"
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml up --build -d
   ```

   For live generation, start the stack with a separate test Groq credential
   supplied in the shell as `GROQ_API_KEY`. Add a temporary Compose override
   outside the checkout as a second `-f` argument placed before `up`.

   ```yaml
   services:
     api:
       environment:
         GROQ_API_KEY: ${GROQ_API_KEY:?Provide a test Groq credential}
   ```

2. Wait for Alembic to report the current migration head.

   ```bash
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml exec -T api alembic current --check-heads
   ```

3. Run `cloudflared tunnel --url http://127.0.0.1:18000` in a second terminal.
   The generated `https://…trycloudflare.com/health` URL should return HTTP 403
   when opened directly. The tunnel URL lasts until the process stops.
   [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
4. In the Vercel project's Environment Variables, set these values for **Preview**
   and select the test branch only. Redeploy that branch and open its generated
   deployment URL with Vercel Authentication. When using the branch alias instead,
   set `CAREER_HUB_WEB_ORIGIN` for that same branch to the exact HTTPS alias.
   [Vercel branch environment variables](https://vercel.com/docs/environment-variables#preview-environment-variables)

   | Variable | Value |
   |---|---|
   | `CAREER_HUB_PREVIEW_API_ORIGIN` | Generated `https://…trycloudflare.com` origin |
   | `CAREER_HUB_PREVIEW_API_TOKEN` | `CAREER_HUB_PREVIEW_API_TOKEN` from step 1, stored as a Secret |
   | `CAREER_HUB_PROXY_KEY` | `CAREER_HUB_PROXY_KEY` from step 1, stored as a Secret |

5. Confirm `/api/readiness` reports `ready` with `semantic` set to `ok`. Register
   two synthetic accounts in separate browser profiles and use one as the owner.

   - Upload two synthetic résumés as the owner. View the extracted text, activate
     the second résumé and delete it after reactivating the first.
   - Run Job Match with a fictional posting. With the test generation provider
     configured, generate a cover letter, review it, refine it, activate a
     completed revision and open the exported PDF. Run Quick Apply with a
     public test posting URL and verify the linked draft and wishlist entry.
   - Create and edit a tracker item. Remove only `careerhub_access`, reload and
     verify the tracker still loads. Verify the second account cannot see the
     owner's résumé, letter or tracker item. Delete the tracker item as the
     owner, sign out, and check that both session cookies clear.
   - Exercise the [résumé upload boundary](#résumé-upload-on-vercel) on the
     same deployment and record the results with its web and API revisions.

6. Stop `cloudflared`, remove the branch variables added in step 4, and redeploy
   to restore read-only readiness. Remove the disposable stack from the checkout
   and terminal that started it.

   ```bash
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml down --volumes
   unset PREVIEW_SIGNING_KEY CAREER_HUB_PREVIEW_API_TOKEN CAREER_HUB_PROXY_KEY
   ```

   If used, remove the temporary Compose override and clear the test Groq
   credential from the shell.

### Résumé upload on Vercel

The application accepts a 5 MiB file. Its local proxy and preview gateway allow
extra room for the multipart fields. Vercel Functions have a default **4.5 MB
request-body limit** on the complete request, including those fields. Vercel
can return HTTP 413 before Next.js receives the upload. Test valid PDF, DOCX
and TXT uploads, near-limit files and oversized rejection on the actual preview
before promoting. [Vercel request body limits](https://vercel.com/docs/functions/limitations#request-body-size)

Retaining the 5 MiB file limit requires verified hosting support. Vercel's
20 MiB request-body beta requires Pro or Enterprise, Fluid Compute, Performance
function memory and `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1` for the environment.
With Hobby, evaluate a dedicated authenticated upload path that bypasses the
Function or host Next.js on infrastructure that accepts the multipart request.
An alternate path must retain ownership checks, file validation and isolation.
[Vercel request body configuration](https://vercel.com/docs/functions/limitations#request-body-size)

## API recovery

The browser checks readiness when session recovery needs it or when a user retries. It distinguishes process startup from a responding API with unhealthy dependencies and stops waiting after 90 seconds. It refreshes tracker data after an uncertain write and leaves resubmission to the user. The public landing page needs no upstream request when a visitor has no session.

CI starts the disposable Compose stack, verifies the gateway rejects
unauthenticated requests, and probes its dependencies with the test token. The
Chrome integration test uses the production Next.js build and hosted FastAPI
image. It covers semantic readiness, registration, résumé management, account
isolation, session renewal across a page reload, tracker editing and sign-out.
The same browser suite exercises the analysis-to-draft handoff, refinement,
activation and PDF download with deterministic provider-dependent responses.
To repeat the check, start a disposable local API on 127.0.0.1:8000 with
PostgreSQL, Redis, Qdrant and a healthy MiniLM model, point a production web build on 127.0.0.1:3000 at that
API, install Google Chrome, then run `npm run test:browser`.

## Per-client limits on Vercel

Generate a server-only `CAREER_HUB_PROXY_KEY` with `openssl rand -hex 32`.
Set the same value in the Hugging Face Space secrets and Vercel Production
environment. For a hosted Preview test, set a distinct key on the disposable API
and on that Preview deployment. The Vercel server signs an opaque client ID
derived from its ingress IP. FastAPI verifies the signature before selecting the
rate-limit bucket. Direct API clients continue to use their existing limits.
The production `/api/readiness` check also requires FastAPI to verify a signature,
so the staged build reports `misconfigured` when the shared keys differ.

With a disposable Preview API and `TESTING=false`, check sign-in from two
separate networks. Once intentionally unsuccessful sign-ins from the first
network hit the login limit and receive 429, a valid synthetic login from the
second network should still succeed. Check this before promoting a build.
