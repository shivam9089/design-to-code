.PHONY: install dev-backend dev-renderer dev-frontend test lint up down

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
