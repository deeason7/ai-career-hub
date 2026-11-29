# Career Hub web

Next.js frontend for the existing FastAPI service. This first slice covers sign-in, session refresh, sign-out, and the job tracker.

## Development

Use Node.js 24. Copy `.env.example` to `.env.local` and start the existing local FastAPI and database services. Run `npm ci` and `npm run dev` from this directory. Use a synthetic account in the local database.

Use `npm test`, `npm run typecheck`, and `npm run build` to check a change.

## Preview

Set the Vercel root directory to `web/` and enable Vercel Authentication for
Preview. Set `CAREER_HUB_API_ORIGIN=https://deeason-careerhub.hf.space` in the
read-only Preview environment. The preview homepage links to `/api/readiness`,
and the server blocks account and tracker routes. To exercise the full UI, set
the Preview-only `CAREER_HUB_PREVIEW_API_ORIGIN` to a separate HTTPS FastAPI
deployment with disposable data and credentials. The preview serves that API
for both readiness and user requests. Keep `CAREER_HUB_API_ORIGIN` set to the
production API origin so the proxy can reject it as a write-test target.

In Production set `CAREER_HUB_API_ORIGIN` and the exact browser origin in
`CAREER_HUB_WEB_ORIGIN`. Hosted previews use their Vercel deployment origin
by default. Configure the exact preview origin when using a fixed alias.

Before production, verify session rotation and revocation with the deployed API, account isolation, and [per-client limits](#per-client-limits-on-vercel) through the deployed proxy.

The same-origin proxy exposes read-only readiness, sign-in, refresh, sign-out, profile and tracker routes. Access and refresh tokens use HttpOnly cookies. The refresh cookie is scoped to `/api/session`, and personalized responses use `private, no-store`.

## API recovery

The browser checks readiness when session recovery needs it or when a user retries. It distinguishes process startup from a responding API with unhealthy dependencies and stops waiting after 90 seconds. It refreshes tracker data after an uncertain write and leaves resubmission to the user. The public landing page needs no upstream request when a visitor has no session.

CI also opens Chrome against the production Next.js build and the same commit's
hosted FastAPI image with PostgreSQL, Redis and Qdrant. It checks MiniLM inference through the web proxy, creates two synthetic accounts, checks tracker ownership,
renews an expired access session across a page reload and verifies sign-out.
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
