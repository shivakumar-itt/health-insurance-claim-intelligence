# Task runner (GNU Make). Windows users without make: use ./tasks.ps1 <target> (same targets).
# All configuration lives in .env; nothing here hard-codes hosts, ports or credentials.

BACKEND  := backend
FRONTEND := frontend
UV       := uv
NPM      := npm
COMPOSE  := docker compose

.PHONY: help setup env up down migrate run run-api run-web test test-unit test-backend test-frontend lint format \
	plans-refresh plans-review plans-approve plans-restore

help:
	@echo "Targets: setup up down migrate run test test-unit lint format plans-refresh plans-review plans-approve plans-restore"

setup: env
	$(UV) sync --directory $(BACKEND)
	$(NPM) --prefix $(FRONTEND) ci

env:
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example")

up: env
	$(COMPOSE) up -d --wait

down:
	$(COMPOSE) down

migrate: up
	$(UV) run --directory $(BACKEND) alembic upgrade head

run: migrate
	$(MAKE) -j2 run-api run-web

run-api:
	$(UV) run --directory $(BACKEND) python -m app

run-web:
	$(NPM) --prefix $(FRONTEND) run dev

test: up test-backend test-frontend

test-unit:
	$(UV) run --directory $(BACKEND) pytest -m "not integration"
	$(NPM) --prefix $(FRONTEND) run test

test-backend:
	$(UV) run --directory $(BACKEND) pytest

test-frontend:
	$(NPM) --prefix $(FRONTEND) run test

lint:
	$(UV) run --directory $(BACKEND) ruff check .
	$(UV) run --directory $(BACKEND) black --check .
	$(UV) run --directory $(BACKEND) mypy
	$(NPM) --prefix $(FRONTEND) run typecheck
	$(NPM) --prefix $(FRONTEND) run lint
	$(NPM) --prefix $(FRONTEND) run format:check

format:
	$(UV) run --directory $(BACKEND) ruff check --fix .
	$(UV) run --directory $(BACKEND) black .
	$(NPM) --prefix $(FRONTEND) run format

# PLAN="care-supreme" picks a plan (refresh and review: all plans if left out).
# Approve only after checking that the insurer still sells it: make plans-approve PLAN=... SOLD=yes
plans-refresh plans-review plans-restore:
	$(UV) run --directory $(BACKEND) python -m app.plan_admin $(@:plans-%=%) $(PLAN)

plans-approve:
	$(UV) run --directory $(BACKEND) python -m app.plan_admin approve $(PLAN) $(if $(filter yes,$(SOLD)),--still-sold)
