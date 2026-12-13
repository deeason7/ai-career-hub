.PHONY: up down config test test-frontend test-probes docs-check lint build logs shell evals

ENV_FILE ?= backend/.env
COMPOSE = CAREERHUB_ENV_FILE="$(ENV_FILE)" docker compose --env-file "$(ENV_FILE)"
PYTEST_PIN := $(shell sed -n '/^pytest==/p' backend/requirements.dev.txt)
RUFF_PIN := $(shell sed -n '/^ruff==/p' backend/requirements.dev.txt)

# Start all services (db, redis, ollama, api, frontend, nginx)
up:
	$(COMPOSE) up -d

# Stop development and test services
down:
	$(COMPOSE) --profile test down

# Validate the local Compose configuration without starting services
config:
	$(COMPOSE) config --quiet

# Build/rebuild all images
build:
	$(COMPOSE) --profile test build

# Run backend lint and tests against the isolated test database
test:
	$(COMPOSE) run --rm test

# Framework tests run in the frontend image with the existing pytest pin.
test-frontend:
	$(COMPOSE) run --rm --no-deps frontend sh -c "pip install -q '$(PYTEST_PIN)' && python -m pytest tests/ -v --tb=short"

test-probes:
	python3 -m unittest discover -s .github/scripts/tests -v

docs-check:
	python3 .github/scripts/check_docs.py

# Lint only (no tests) — backend via the test image, frontend via its own image
lint:
	$(COMPOSE) run --rm --no-deps test sh -c "ruff check app/ tests/ evals/ && ruff format --check app/ tests/ evals/"
	$(COMPOSE) run --rm --no-deps frontend sh -c "pip install -q '$(RUFF_PIN)' && ruff check . && ruff format --check ."

# Tail API logs
logs:
	$(COMPOSE) logs -f api

# Shell into the running API container
shell:
	$(COMPOSE) exec api bash

# Run an eval suite against the labeled corpus. Loads the sentence-transformers
# model, so the first run downloads ~80MB.
evals:
	$(COMPOSE) run --rm --no-deps test python -m evals.runner
