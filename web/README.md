# Career Hub web

Next.js frontend for the existing FastAPI service. This first slice covers sign-in, session refresh, sign-out, and the job tracker.

## Development

Use Node.js 24. Copy `.env.example` to `.env.local` and start the existing local FastAPI and database services. Run `npm ci` and `npm run dev` from this directory. Use a synthetic account in the local database.

Use `npm test`, `npm run typecheck`, and `npm run build` to check a change.

## Preview

The [protected develop preview](https://ai-career-hub-git-develop-deeason.vercel.app) uses the live API for read-only readiness. Vercel tracks `main` for Production. The public app still runs on Streamlit. [Current deployment and release gates](../DEPLOYMENT.md#vercel-web)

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

Before production, verify session rotation and revocation with the deployed API, account isolation, and per-client limits through the deployed proxy. The API currently keys some limits by source IP, and this frontend does not authoritatively establish client identity at that proxy boundary.

The same-origin proxy exposes read-only readiness, sign-in, refresh, sign-out, profile and tracker routes. Access and refresh tokens use HttpOnly cookies. The refresh cookie is scoped to `/api/session`, and personalized responses use `private, no-store`.

## API recovery

The browser checks readiness when session recovery needs it or when a user retries. It distinguishes process startup from a responding API with unhealthy dependencies and stops waiting after 90 seconds. It refreshes tracker data after an uncertain write and leaves resubmission to the user. The public landing page needs no upstream request when a visitor has no session.

CI also opens Chrome against the production Next.js build and the same commit's
hosted FastAPI image with PostgreSQL, Redis and Qdrant. It checks MiniLM inference through the web proxy, creates two synthetic accounts, checks tracker ownership,
renews an expired access session across a page reload and verifies sign-out.
To repeat the check, start a disposable local API on 127.0.0.1:8000 with
PostgreSQL, Redis, Qdrant and a healthy MiniLM model, point a production web build on 127.0.0.1:3000 at that
API, install Google Chrome, then run `npm run test:browser`.
