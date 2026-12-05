SHELL := /bin/bash
COMPOSE := docker compose

.PHONY: init up down logs ps migrate test e2e lint typecheck fmt compose-config

init:
	./scripts/init-secrets.sh

up: init
	$(COMPOSE) up --build -d
	@echo
	@echo "ATLAS is starting. Open http://127.0.0.1:8000"
	@echo "Initial password: secrets/admin_password.txt"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=200

ps:
	$(COMPOSE) ps

migrate:
	$(COMPOSE) run --rm migrate

test:
	uv run pytest

e2e:
	cd frontend && npm ci && npm run build
	cd frontend && npx playwright install chromium
	cd frontend && npx playwright test

lint:
	uv run ruff check src tests migrations
	uv run ruff format --check src tests migrations
	cd frontend && npm run typecheck

typecheck:
	uv run mypy src
	cd frontend && npm run typecheck

fmt:
	uv run ruff check --fix src tests migrations
	uv run ruff format src tests migrations

compose-config: init
	$(COMPOSE) config --quiet
	@echo "compose.yaml is valid"
