# Design-to-Code Agent

A screenshot → React/Tailwind code agent. Python (FastAPI + LangGraph) backend, React (Vite) frontend, Node render service.

## Start of every session
1. Read `PROGRESS.md` (current phase, checklist, next step, blockers).
2. Read the relevant phase in `PLAN.md` (milestones are in §17).
3. At the end of a session or phase: update `PROGRESS.md` (checklist, session log, next up) and commit.

## Layout
- `backend/`: FastAPI app (`app/`), tests in `tests/`. Python 3.12, managed with `uv`.
- `frontend/`: React 19 + Vite + TypeScript + Tailwind.
- `renderer/`: Node + Fastify + TypeScript (esbuild bundling + Playwright screenshots from Phase 1 on).

## Commands
- Backend: `cd backend && uv run uvicorn app.main:app --reload --port 8000` · tests `uv run pytest` · lint `uv run ruff check .`
- Renderer: `cd renderer && npm run dev` (port 4001) · tests `npm test` · types `npm run typecheck`
- Frontend: `cd frontend && npm run dev` (port 5173, proxies `/api` to 8000) · tests `npm test` · lint `npm run lint` · build `npm run build`
- Everything: `make dev-*`, `make test` (see `Makefile`)
- Sample screenshot from TSX: `cd renderer && npm run snapshot -- ../data/samples/pricing.tsx 1280 800`
- Compare two images: `cd renderer && npm run diff -- original.png render.png [heatmap.png]`
- RAG: `cd renderer && npm run vendor-ui` (re-vendor shadcn/ui + regenerate `data/kb/`) · `cd backend && uv run python -m app.rag.ingest` (idempotent; `--rebuild` after a model change) · `uv run python -m app.rag.evaluate` (Recall@5/MRR per search mode → `data/eval/retrieval_results.md`)
- In Docker: `docker compose exec backend python -m app.rag.ingest`
- Design systems: upload in the app (Library) or `curl -X POST localhost:8000/api/design-systems/samples/acme`; format in `data/design-systems/README.md`
- Open a past run in the UI: `http://localhost:5173/#run/<run_id>`

## Where things are
- Diff and regions: `renderer/src/diff.ts`; combined score: `backend/app/agent/scoring.py`
- Human in the loop: `clarify` / `review` nodes in `graph.py` (LangGraph `interrupt()`), resume endpoints in `app/api/runs.py`, start/resume/restart recovery in `app/runs/launcher.py`; UI in `frontend/src/features/hitl/`
- Agent loop (LangGraph): `backend/app/agent/graph.py` (nodes, routing, stop rules); `pipeline.py` runs it; `context.py` per-run deps; `checkpoint.py` Postgres/memory checkpointer; `edits.py` applies search/replace edits; prompts: `backend/app/agent/prompts/*.v<N>.md` (versions in `graph.py` `PROMPT_VERSION`; v1 = plain-Tailwind baseline)
- RAG: `backend/app/rag/` (`chunking.py` kb → chunks, `store.py` pgvector + tsvector, `search.py` hybrid + RRF + rerank, `retrieval.py` queries from the analysis → prompt context, `service.py` startup, `ingest.py`, `evaluate.py`); labelled queries in `data/eval/`
- Design systems: `backend/app/designsys/` (`tokens.py` tokens.json → theme CSS, `colors.py` CSS colors + CIEDE2000, `palette.py` measured colors + token mapping, `components.py` uploaded components → chunks, `adherence.py` token use in code, `service.py` Postgres); API `app/api/design_systems.py`
- Past generations: `backend/app/rag/examples.py` (CLIP + text embeddings, `generations` table); API `app/api/examples.py`. Startup of RAG + DS + examples: `app/rag/service.py` `open_knowledge()`
- Vendored UI for generated code: `renderer/ui/` (shadcn/ui components, `theme.css` hand-written); import policy in `renderer/src/policy.ts` + `bundle.ts`
- Claude adapter: `backend/app/llm/anthropic_provider.py`; prices: `backend/app/llm/pricing.py`
- Run data on disk: `data/runs/<run_id>/` (images, `analysis.json`, `files.json`, `events.jsonl`, `llm_calls.jsonl`, `iterations/<n>/`), gitignored
- Backend tests use fakes from `backend/tests/fakes.py`; they never call the real API

## Rules
- LLM calls go through `backend/app/llm/` (provider interface). Agent nodes never import a vendor SDK directly.
- Providers: `anthropic` (default model `claude-opus-5-5`) and `gemini` (default `gemini-3.8-flash`, free tier, used for development). Set `LLM_PROVIDER` / `LLM_MODEL` in `.env`.
- Gemini free tier: Google may use the content, so only sample or public designs go there.
  - Opus 5.5: omit `thinking` (always on); set `output_config.effort` explicitly (default is `medium`).
  - No forced `tool_choice` (`any`/`tool`); use structured outputs instead.
  - No assistant prefill.
- Never log, store or trace visitor API keys (BYOK).
- Generated code only runs in the render service or a sandboxed iframe (no `allow-same-origin`).
- Generated code may import only: react, `@/components/ui/<vendored>`, `@/lib/utils`, `lucide-react`, and its own relative files (including design-system components mounted at `./ds/`).
- Design-system tokens end up as CSS in the sandbox: validate every value (`tokens.py`); the renderer re-checks `theme_css`.
- Graph nodes that call `interrupt()` re-run from the top on resume: no side effects before the interrupt.
- Backend tests use `FakeEmbedder` / `FakeReranker` / `FakeRag` / `FakeImageEmbedder` / `FakeDesignSystems` / `FakeExamples`; RAG store tests use a throwaway Postgres schema (skipped without Postgres).
