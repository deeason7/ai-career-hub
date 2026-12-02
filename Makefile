.PHONY: up down test test-probes lint build logs shell evals

# Start all services (db, redis, ollama, api, frontend, nginx)
up:
	docker compose up -d

# Stop all services
down:
	docker compose down

# Build/rebuild all images
build:
	docker compose build

# Run full lint + test suite inside Docker
test:
	docker compose run --rm test

# Lint only (no tests) — backend via the test image, frontend via its own image
lint:
	docker compose run --rm --no-deps test sh -c "ruff check app/ tests/ evals/ && ruff format --check app/ tests/ evals/"
	docker compose run --rm --no-deps frontend sh -c "pip install -q ruff==0.15.13 && ruff check . && ruff format --check ."

# Tail API logs
logs:
	docker compose logs -f api

# Shell into the running API container
shell:
	docker compose exec api bash

# Run an eval suite against the labeled corpus. Loads the sentence-transformers
# model, so the first run downloads ~80MB.
evals:
	docker compose run --rm --no-deps test python -m evals.runner

# Read-only monitoring and cleanup-client regression tests.
test-probes:
	python3 -m unittest discover -s .github/scripts/tests -v
