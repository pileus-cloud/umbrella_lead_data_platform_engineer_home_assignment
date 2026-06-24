VENV := .venv
PY   := $(VENV)/bin/python
PIP  := $(VENV)/bin/pip

# Use `docker compose` (v2) if available, else fall back to `docker-compose`.
COMPOSE := $(shell docker compose version >/dev/null 2>&1 && echo "docker compose" || echo "docker-compose")

.DEFAULT_GOAL := help

.PHONY: help setup up down migrate data run test psql reset all

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

setup: ## Create venv and install dependencies
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip -q
	$(PIP) install -r requirements.txt
	@test -f .env || cp .env.example .env
	@echo "Setup complete. Next: make up && make migrate && make data && make run"

up: ## Start Postgres (waits until healthy)
	$(COMPOSE) up -d
	@echo "Waiting for Postgres to be healthy..."
	@until [ "$$($(COMPOSE) ps -q postgres | xargs docker inspect -f '{{.State.Health.Status}}')" = "healthy" ]; do sleep 1; done
	@echo "Postgres is ready on localhost:5433"

down: ## Stop Postgres (keeps data volume)
	$(COMPOSE) down

migrate: ## Apply database migrations (alembic upgrade head)
	$(PY) -m alembic upgrade head

data: ## Generate the synthetic raw billing files (deterministic)
	$(PY) -m scripts.generate_data

run: ## Run the full ETL pipeline (extract -> normalize -> load -> unify)
	$(PY) -m cloudcost.pipeline

test: ## Run the test suite
	$(PY) -m pytest -q

psql: ## Open a psql shell on the database
	$(COMPOSE) exec postgres psql -U postgres -d billing

reset: ## Drop everything and start clean (DESTROYS data volume)
	$(COMPOSE) down -v
	$(MAKE) up
	$(MAKE) migrate

all: up migrate data run ## Bring up DB, migrate, generate data, run pipeline
