# Career Hub web

Next.js frontend for the existing FastAPI service. This first slice covers sign-in, session refresh, sign-out, and the job tracker.

## Development

Use Node.js 24. Copy `.env.example` to `.env.local` and start the existing local FastAPI and database services. Run `npm ci` and `npm run dev` from this directory. Use a synthetic account in the local database.

Use `npm test`, `npm run typecheck`, and `npm run build` to check a change.

## Preview

Set Vercel's root directory to `web/`. Configure a separate `CAREER_HUB_API_ORIGIN` for Preview and Production. Use an isolated API and synthetic data for preview writes. Set `CAREER_HUB_WEB_ORIGIN` to the exact browser origin for the production deployment. Hosted previews accept their Vercel deployment origin by default. Configure the exact preview origin when using a fixed preview alias.

Before production, verify session rotation and revocation with the deployed API, account isolation, and per-client limits through the deployed proxy. The API currently keys some limits by source IP, and this frontend does not authoritatively establish client identity at that proxy boundary.

The same-origin proxy exposes read-only readiness, sign-in, refresh, sign-out, profile and tracker routes. Access and refresh tokens use HttpOnly cookies. The refresh cookie is scoped to `/api/session`, and personalized responses use `private, no-store`.

## API recovery

The browser checks readiness when session recovery needs it or when a user retries. It distinguishes process startup from a responding API with unhealthy dependencies and stops waiting after 90 seconds. It refreshes tracker data after an uncertain write and leaves resubmission to the user. The public landing page needs no upstream request when a visitor has no session.

CI also opens Chrome against the production Next.js build and the same commit's
FastAPI server. It creates two synthetic accounts, checks tracker ownership,
renews an expired access session across a page reload and verifies sign-out.
To repeat the check, start a disposable local API on 127.0.0.1:8000 with
PostgreSQL and Redis, point a production web build on 127.0.0.1:3000 at that
API, install Google Chrome, then run `npm run test:browser`.
