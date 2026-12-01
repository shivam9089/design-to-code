# Design-to-Code Agent

Upload a UI screenshot. An AI agent generates React + Tailwind code, renders it, compares the render with your screenshot, and fixes the differences in a loop until it matches.

**Skills showcased:** LLMs (Claude Opus 5.5) · RAG (hybrid + multimodal retrieval) · Gen AI · Agentic AI (LangGraph, tools, human-in-the-loop) · React

> 🚧 Work in progress. See [`PLAN.md`](PLAN.md) for the design and [`PROGRESS.md`](PROGRESS.md) for current status.

## Architecture

| Service | Stack | Port |
|---|---|---|
| `frontend/` | React 19, Vite, TypeScript, Tailwind, TanStack Query | 5173 |
| `backend/` | Python 3.12, FastAPI, LangGraph (agent), Anthropic SDK | 8000 |
| `renderer/` | Node 22, Fastify, esbuild + Playwright (render & visual diff) | 4001 |
| `postgres` | Postgres 16 + pgvector | 5432 |

## Quick start

### With Docker

```bash
cp .env.example .env   # add ANTHROPIC_API_KEY
docker compose up --build
```

Open http://localhost:5173.

### Without Docker

Requirements: Node 22+, [uv](https://docs.astral.sh/uv/). Postgres is optional until Phase 1; the status page reports it as unavailable.

```bash
cp .env.example .env
make install
make dev-renderer   # terminal 1
make dev-backend    # terminal 2
make dev-frontend   # terminal 3
```

### Tests and lint

```bash
make test
make lint
```

## Cost

Development uses Claude Haiku 5.5 (~$0.02–0.05 per run). The public demo uses replay mode (recorded runs, $0) or the visitor's own API key. See `PLAN.md` §16.
