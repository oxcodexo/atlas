SHELL := /bin/bash
COMPOSE := docker compose
COMPOSE_DEV := $(COMPOSE) -f compose.yaml -f compose.dev.yaml
COURSE ?= ada

.PHONY: init up down logs ps dev dev-migrate migrate test e2e lint typecheck fmt compose-config smoke-ada smoke-atlas sandbox-build golden-set golden-set-check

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

sandbox-build:
	$(COMPOSE) build sandbox

dev: init sandbox-build
	npm --prefix frontend run build
	$(COMPOSE_DEV) up -d --no-build
	@echo
	@echo "Dev stack updated from the working tree: http://127.0.0.1:8000"
	@echo "Rebuild the SPA with: npm --prefix frontend run build"

dev-migrate:
	$(COMPOSE_DEV) run --rm migrate

migrate:
	$(COMPOSE) run --rm migrate

test:
	uv run pytest

e2e:
	cd frontend && npm ci && npm run build
	cd frontend && npx playwright install chromium
	cd frontend && npx playwright test

lint:
	uv run ruff check src tests migrations scripts
	uv run ruff format --check src tests migrations scripts
	cd frontend && npm run typecheck

typecheck:
	uv run mypy src
	cd frontend && npm run typecheck

fmt:
	uv run ruff check --fix src tests migrations scripts
	uv run ruff format src tests migrations scripts

smoke-ada:
	uv run python scripts/smoke_ada_tutor.py
	node scripts/smoke_openclaw_control_ui.cjs

smoke-atlas:
	uv run python scripts/smoke_atlas_delegation.py

golden-set-check:
	uv run python scripts/evaluate_golden_set.py check --course $(COURSE)

golden-set:
	uv run python scripts/evaluate_golden_set.py run --course $(COURSE)

compose-config: init
	$(COMPOSE) config --quiet
	@echo "compose.yaml is valid"
