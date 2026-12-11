# Career Hub web

**Development preview, not the public product demo.** Use the
[Streamlit app](https://deeason-career.streamlit.app) and [sample walkthrough](../docs/DEMO.md)
to try Career Hub's application workflows.

This directory implements a Next.js frontend for the existing FastAPI service.
Sign-in, session refresh, sign-out and tracker operations have been tested against
disposable services. The protected hosted preview defaults to **readiness only**:
account and tracker routes are disabled without a separate test API.

## Why Vercel is being considered

The intended benefit is a browser interface with more control over navigation,
responsive layouts and session handling, while reusing the same API and records.
It must let a visitor complete the same application tasks before replacing Streamlit.
A second URL or a successful health response does not deliver that benefit.

| Workflow | Streamlit implementation | Next.js implementation |
|---|---|---|
| Registration | Available | Not implemented |
| Sign-in, renewal, sign-out | Available | Tested with an isolated API; disabled in the read-only hosted preview |
| Tracker list/create/edit/delete | Available | Tested with an isolated API; disabled in the read-only hosted preview |
| Résumé upload and selection | Available | Not implemented |
| Job match and interview preparation | Available | Not implemented |
| Saved letters, QA, revisions and PDF | Available | Not implemented |
| Quick Apply analysis | Available in the hosted demo. The local candidate adds saved drafts and linked tracker entries. | Not implemented |

These are implementation boundaries, not a fresh full-browser certification.
The backend remains on Hugging Face, so Vercel alone cannot resolve backend or
provider outages. See [current deployment evidence](../docs/PROJECT_STATUS.md).

## Understanding the readiness response

Opening `/api/readiness` returns JSON, for example:

```json
{"status":"ready","semantic":"legacy-unverified"}
```

That older result means basic readiness was accepted without semantic-inference
evidence. It does not mean the product is ready to use. The current API supplies
semantic health; old preview deployments can still differ. The preview root may
require Vercel sign-in, and the public alias still served old Expo HTML in the
December 4 check. Do not share either as a complete Career Hub demo.

## Development

Use Node.js 24. Copy `.env.example` to `.env.local` and start the existing local FastAPI and database services. Run `npm ci` and `npm run dev` from this directory. Use a synthetic account in the local database.

Use `npm test`, `npm run typecheck`, and `npm run build` to check a change.

## Preview

The [protected diagnostic preview](https://ai-career-hub-git-develop-deeason.vercel.app) uses the live API for read-only readiness. Vercel tracks `main` for Production, but a Git merge does not establish a working public alias or feature parity. [Current deployment and release gates](../DEPLOYMENT.md#vercel-web)

Set the Vercel root directory to `web/` and enable Vercel Authentication for
Preview. Set `CAREER_HUB_API_ORIGIN=https://deeason-careerhub.hf.space` in the
read-only Preview environment. The preview homepage links to `/api/readiness`,
and the server blocks account and tracker routes. To exercise sign-in and the
tracker, use the disposable backend below. The preview sends both readiness and
user requests to the staging gateway when its distinct HTTPS origin and gateway
token are configured. Keep `CAREER_HUB_API_ORIGIN` set to the production API
origin so the proxy can reject it as a write-test target.

In Production set `CAREER_HUB_API_ORIGIN` and the exact browser origin in
`CAREER_HUB_WEB_ORIGIN`. Hosted previews use their Vercel deployment origin
by default. Configure the exact preview origin when using a fixed alias.

Before production, verify session rotation and revocation with the deployed API, account isolation, and [per-client limits](#per-client-limits-on-vercel) through the deployed proxy.

The same-origin proxy exposes read-only readiness, sign-in, refresh, sign-out, profile and tracker routes. Access and refresh tokens use HttpOnly cookies. The refresh cookie is scoped to `/api/session`, and personalized responses use `private, no-store`.

### Test sign-in and tracking from a protected hosted preview

This test uses the same `hosted` Docker image as Hugging Face, with disposable
PostgreSQL, Redis and Qdrant services. A temporary tunnel provides HTTPS for the
test. The gateway permits only readiness, session and tracker paths and requires
a random token. Docker Compose and [`cloudflared`](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) run on the test machine.

1. Start Docker. In the checkout for the preview commit, run these commands from
   the repository root. Generate new keys for each test. The gateway is the only
   service published on the host.

   ```bash
   export PREVIEW_SIGNING_KEY="$(openssl rand -hex 32)"
   export CAREER_HUB_PREVIEW_API_TOKEN="$(openssl rand -hex 32)"
   export CAREER_HUB_PROXY_KEY="$(openssl rand -hex 32)"
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml up --build -d
   ```

2. Wait for Alembic to report the current migration head, then create two
   synthetic accounts inside the running API container.

   ```bash
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml exec -T api alembic current --check-heads
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml exec -T api python - <<'PY'
   import json
   from secrets import token_urlsafe
   from urllib.request import Request, urlopen
   from uuid import uuid4

   for name in ("Preview Owner", "Preview Observer"):
       email = f"preview-{uuid4().hex}@example.com"
       password = token_urlsafe(18) + "Aa1!"
       request = Request(
           "http://127.0.0.1:8000/api/v1/auth/register",
           data=json.dumps({"email": email, "password": password, "full_name": name}).encode(),
           headers={"content-type": "application/json"},
       )
       with urlopen(request, timeout=10) as response:
           if response.status != 201:
               raise RuntimeError(f"Account registration returned {response.status}")
       print(name, email, password)
   PY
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

5. Confirm `/api/readiness` reports `ready` with `semantic` set to `ok`. Sign in
   as the owner account, then create and edit a tracker item. Remove only
   `careerhub_access` in the browser's cookie inspector, then reload and verify
   the tracker still loads. Sign out and check that both session cookies clear.
   Sign in as the observer and verify the owner's item is absent. Sign in again
   as the owner and delete the item.
6. Stop `cloudflared`, remove the branch variables added in step 4, and redeploy
   to restore read-only readiness. Remove the disposable stack from the checkout
   and terminal that started it.

   ```bash
   docker compose --env-file /dev/null -p careerhub-preview -f docker-compose.preview.yml down --volumes
   unset PREVIEW_SIGNING_KEY CAREER_HUB_PREVIEW_API_TOKEN CAREER_HUB_PROXY_KEY
   ```

## API recovery

The browser checks readiness when session recovery needs it or when a user retries. It distinguishes process startup from a responding API with unhealthy dependencies and stops waiting after 90 seconds. It refreshes tracker data after an uncertain write and leaves resubmission to the user. The public landing page needs no upstream request when a visitor has no session.

CI starts the disposable Compose stack, verifies the gateway rejects unauthenticated
requests, and probes its dependencies with the test token. Chrome also checks
MiniLM through the production Next.js build and the same commit's hosted FastAPI
image, creates two synthetic accounts, checks tracker ownership, renews an expired
access session across a page reload and verifies sign-out.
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
