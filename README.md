![AI Career Hub: understand your fit, prepare your application, and track the next step](docs/assets/careerhub-overview.svg)

# AI Career Hub

**Turn a job posting into an application you can stand behind.**

Bring your résumé and a role you're considering. Career Hub helps you understand
the fit, draft and review a tailored cover letter, prepare for interviews, and
keep the application on your radar—all in one workspace.

[**Open the app →**](https://deeason-career.streamlit.app) ·
[**Try it with sample data**](docs/DEMO.md) ·
[Run locally](#run-locally) · [Documentation](docs/README.md)

[![Pipeline](https://github.com/deeason7/ai-career-hub/actions/workflows/pipeline.yml/badge.svg?branch=main)](https://github.com/deeason7/ai-career-hub/actions/workflows/pipeline.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

*A working portfolio demo. Create an account to explore it; hosted services may
need time to wake up. The sample walkthrough uses fictional experience.*

## Less starting over, more informed preparation

Each application asks the same questions: which experience matters here, what
should the letter say, and what happens next? Career Hub keeps the source résumé,
role analysis, saved letters, and application records in one place.

| Your question | What you can do | What you leave with |
|---|---|---|
| **Where does my experience fit?** | Compare a résumé with a posting; inspect semantic, keyword and section feedback, skill gaps, and interview questions. | Specific points to investigate and experience to emphasize. |
| **How do I tell a relevant, accurate story?** | Generate a saved letter from résumé context, inspect its AI review, refine it, and export a PDF. | A draft and revision history you can check before submitting. |
| **What needs my attention next?** | Review the tracker entry created by saved-letter generation; update its status and deadline, or add a manual entry with notes. | A record of the application and its next step. |

You review the claims and submit through the employer's application process.
The app's “ATS score” is fit guidance, not an employer's screening result or a
prediction of getting an interview. Less preparation effort is the goal; time
savings and hiring improvements have not yet been measured.

## Try your first application

Open the app and choose **Request demo** to analyze a fictional résumé, compare
sample postings, and try letter generation or résumé tailoring without an account.
Choose **Sign in** for the saved workspace. [Open Career Hub](https://deeason-career.streamlit.app)

### Saved workspace

1. **[Open Career Hub](https://deeason-career.streamlit.app)** and register. If
   Streamlit shows a sleep page, use its wake button and wait for the workspace.
2. **Upload a résumé in Resumes.** Try the [fictional Python résumé](backend/evals/datasets/resumes/backend_python.txt)
   as a `.txt` file. PDF, DOCX and TXT uploads are supported, up to 5 MiB.
3. **Paste a role into Job Match.** The [sample Python posting](backend/evals/datasets/jobs/python_backend.txt)
   pairs with that résumé. Look at the breakdown, gaps, and interview questions.
4. **Create a saved draft in Cover Letter.** Check its facts against the résumé,
   request a focused refinement, activate the version you want, and export its PDF.
5. **Visit Tracker.** Check the company and role, then set a deadline or status.
   If automatic extraction missed the entry, create it manually.

The [guided demo](docs/DEMO.md) includes downloads, a refinement prompt, expected
results, and recovery tips. You can explore without uploading your own résumé.

Quick Apply starts research, fit analysis, drafting, and interview preparation
from a public job URL. **Analyze and save draft** creates a saved cover letter
and a linked wishlist entry. Use the pasted-posting workflow if a job site
blocks fetching.
[Quick Apply walkthrough](docs/DEMO.md#explore-quick-apply-separately)

## What works today

The December 13, 2026 deployment passed the API and Streamlit runtime checks.
The signed-in browser walkthrough is pending. If the demo opens to a sleep
screen, use its wake button. The sample walkthrough has fictional inputs you
can use while the app starts. [Deployment evidence](docs/PROJECT_STATUS.md) · [Sample walkthrough](docs/DEMO.md)

| Surface | What to expect |
|---|---|
| **Streamlit app** | The public product demo linked above; try the application workflows here. |
| **FastAPI on Hugging Face** | The shared backend. Health endpoints return diagnostic JSON, not an application screen. |
| **Next.js / Vercel work** | Paused while verification focuses on the public Streamlit demo. [Preview guide](web/README.md) |

The latest tagged release is **v4.4.3**. The API deployed from `c5ade8a` after
PR #232 merged and retains that version. [PR #232](https://github.com/deeason7/ai-career-hub/pull/232) ·
[Deployment pipeline](https://github.com/deeason7/ai-career-hub/actions/runs/49065309384)

## Evidence behind the project

- **A saved-application API journey:** synthetic upload → match → saved letter →
  refinement → PDF → tracker succeeded on October 26. A full hosted browser
  walkthrough after the latest deployment is still pending.
- **Scoring checked against a real model:** seven quality gates passed across
  20 synthetic résumé/job pairs in the December 4 hosted-image build. Irrelevant
  posting boilerplate caused **0 points of drift**, versus 3.5 before the fix.
- **Regression and isolation coverage:** 372 backend, 63 Streamlit, and 73
  maintenance checks passed on the deployed source; eight live-provider tests were
  expected failures. Separate Next.js checks exercised two-account tracker
  isolation and session renewal against disposable services.

These are engineering results, not adoption or hiring statistics. The
[evaluation guide](backend/evals/README.md) explains the small corpus and its limits;
the [product brief](docs/PRODUCT.md#measuring-user-value) defines the next measurements:
preparation time, review effort, and task completion.

## Run locally

You need Docker with Compose and either a Groq API key or local Ollama models.

```bash
git clone https://github.com/deeason7/ai-career-hub.git
cd ai-career-hub
git switch develop
cp backend/.env.example backend/.env
```

Edit `backend/.env`: choose local database credentials, replace `SECRET_KEY` with
an independently generated value, and add your Groq key or leave it blank for
Ollama. Follow the [setup guide](CONTRIBUTING.md#running-locally) for exact values.

```bash
make config
make up
```

For Ollama, pull its models after the service starts:

```bash
docker compose --env-file backend/.env exec ollama ollama pull llama3.2:3b
docker compose --env-file backend/.env exec ollama ollama pull nomic-embed-text
```

Open [the workspace](http://localhost:8501) or [local API docs](http://localhost:8000/docs).
The first build downloads dependencies and model weights. See
[test commands and troubleshooting](CONTRIBUTING.md#run-tests) for verification.

## How it is built

```mermaid
flowchart LR
    candidate["Job seeker"] --> workspace["Streamlit workspace"]
    workspace --> api["FastAPI"]
    api --> records[("PostgreSQL<br/>Records and revisions")]
    api --> tasks[("Redis<br/>Tasks, revocation, rate limits")]
    api --> model["Shared MiniLM<br/>Fit analysis and retrieval"]
    api --> llm["Groq / optional Ollama<br/>Drafting and review"]
    model --> vectors[("Qdrant / local Chroma")]
```

LangGraph coordinates Quick Apply; Instructor validates structured model responses.
The API runs on Hugging Face, with Neon, Upstash and Qdrant providing persistent
services. Docker and GitHub Actions exercise the app and the packaged model.
See the [architecture guide](docs/ARCHITECTURE.md) for design tradeoffs.
AWS is a retained, deprovisioned deployment reference.

## Before using personal documents

Start with the [fictional sample](docs/DEMO.md). The hosted app sends relevant
résumé and job text to Groq and stores records and embeddings with hosted providers.
AI review can miss incorrect claims, so check every draft yourself. Deleting or
expiring a record does not yet erase all derived vectors. Read the
[data-handling and security limits](SECURITY.md#data-handling).

## Explore further

| For… | Start here |
|---|---|
| Trying the product | [Sample walkthrough](docs/DEMO.md) |
| Understanding the value and next steps | [Product brief](docs/PRODUCT.md) · [Refactoring plan](docs/REFACTORING_PLAN.md) |
| Reviewing implementation and evidence | [Architecture](docs/ARCHITECTURE.md) · [Project status](docs/PROJECT_STATUS.md) |
| Running or contributing | [Contributing](CONTRIBUTING.md) · [API reference](docs/API.md) |
| Operating the deployment | [Deployment and recovery](DEPLOYMENT.md) |
| Finding another guide | [Documentation map](docs/README.md) |

## Release History

The complete history is in [CHANGELOG.md](CHANGELOG.md). Changes deployed after
the latest tag are identified there and in the status page.

### v4.5.0 — Public Streamlit demo and browser verification

- Try the Streamlit workspace from the normal app link with a fictional résumé, live Job Match, cover-letter generation and résumé tailoring.
- Check indexing for the selected résumé and distinguish saved drafts from drafts that passed QA.
- Verify the guest and signed-in browser journeys in CI and check the public app every four hours.

## License

[MIT](LICENSE) © 2026 [deeason7](https://github.com/deeason7).
