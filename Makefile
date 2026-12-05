.PHONY: install dev-backend dev-renderer dev-frontend test lint up down eval-smoke eval-ablation langfuse-up langfuse-down demo-up

install:
	cd backend && uv sync
	cd renderer && npm install
	cd frontend && npm install

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-renderer:
	cd renderer && npm run dev

dev-frontend:
	cd frontend && npm run dev

test:
	cd backend && uv run pytest
	cd renderer && npm test
	cd frontend && npm test

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd renderer && npm run typecheck
	cd frontend && npm run lint && npx tsc -b

up:
	docker compose up --build

down:
	docker compose down

# ---- Evals (PLAN.md §13): data/benchmark, results in data/evals/<eval_id>/ and the app's Evals page.
# EVAL_ENV pins one model without fallbacks so every run in an eval uses the same model.
EVAL_ENV ?= LLM_MODEL=gemini-3.5-flash-lite GEMINI_FALLBACK_MODELS= GEMINI_BUSY_RETRIES=4
eval-smoke:
	cd backend && $(EVAL_ENV) uv run python -m app.evals.run --config ../data/benchmark/configs/smoke.yaml

eval-ablation:
	cd backend && $(EVAL_ENV) uv run python -m app.evals.run --config ../data/benchmark/configs/ablation.yaml

# ---- Public demo setup: replays + bring-your-own-key, no server key (http://localhost:5173)
demo-up:
	docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build

# ---- Langfuse (self-hosted traces, http://localhost:3000)
langfuse-up:
	./infra/langfuse/setup.sh
	docker compose -f infra/langfuse/docker-compose.yml --env-file infra/langfuse/.env up -d

langfuse-down:
	docker compose -f infra/langfuse/docker-compose.yml --env-file infra/langfuse/.env down
