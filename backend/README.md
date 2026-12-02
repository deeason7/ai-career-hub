---
title: AI Career Hub API
emoji: 🚀
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 8000
pinned: false
---

# AI Career Hub — API

FastAPI backend for AI Career Hub. This directory is also the build context for
the Hugging Face Space (Docker SDK): the Space builds `Dockerfile` and serves
the app on port `8000`. The front-matter above is what the Space reads — it is
ignored everywhere else.

The Space builds the default `hosted` Docker target, which uses Qdrant and bundles MiniLM for offline inference. Local ChromaDB and standby AWS use the `legacy` target. Configure PostgreSQL, Redis and the vector store for each environment. See `DEPLOYMENT.md` and `docs/CONFIGURATION.md` in the source repository.

Health endpoints: `GET /health` (liveness) and `GET /health/warm` (deep probe
that reports Postgres, Redis, the vector store and, on the updated image, local MiniLM inference). Inspect the response body for dependency failures.
