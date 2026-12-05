.DEFAULT_GOAL := help

BACKEND := backend
FRONTEND := frontend
PIP := $(BACKEND)/.venv/bin/pip

.PHONY: help setup backend-setup frontend-setup db-up db-down migrate dev-api dev-web test test-api test-web test-e2e lint build

help: ## Show available commands
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-16s %s\n", $$1, $$2}'

setup: backend-setup frontend-setup ## Install backend and frontend dependencies

backend-setup: ## Create venv and install backend dependencies
	python3 -m venv $(BACKEND)/.venv
	$(PIP) install --upgrade pip
	$(PIP) install -r $(BACKEND)/requirements-dev.txt

frontend-setup: ## Install frontend dependencies
	cd $(FRONTEND) && npm install

db-up: ## Start local MySQL 8 (Docker)
	docker compose up -d mysql

db-down: ## Stop local MySQL 8
	docker compose down

migrate: ## Apply database migrations
	cd $(BACKEND) && .venv/bin/alembic upgrade head

dev-api: ## Run the API with reload
	cd $(BACKEND) && .venv/bin/uvicorn app.main:app --reload --port 8000

dev-web: ## Run the web console
	cd $(FRONTEND) && npm run dev

test: test-api test-web ## Run all tests

test-api: ## Run backend tests (requires MySQL)
	cd $(BACKEND) && .venv/bin/python -m pytest

test-web: ## Run frontend tests
	cd $(FRONTEND) && npm test

test-e2e: ## Run browser E2E tests (starts API and Vite)
	cd $(FRONTEND) && npx playwright test

lint: ## Lint the backend
	cd $(BACKEND) && .venv/bin/ruff check .

build: ## Build the static frontend
	cd $(FRONTEND) && npm run build
