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
- Evals: `make eval-smoke` / `make eval-ablation` (or `cd backend && uv run python -m app.evals.run --config ../data/benchmark/configs/<name>.yaml [--samples a,b] [--variants x] [--resume <eval_id> --retry-failed] [--dry-run]`); results in `data/evals/<eval_id>/report.md` and the app's Evals page (`#evals`). `EVAL_ENV` in the Makefile pins one Gemini model without fallbacks.
- Benchmark screenshots: `data/benchmark/designs/*.tsx` → `cd renderer && npm run snapshot -- ../data/benchmark/designs/<id>.tsx 1280 800 ../data/benchmark/<id>.png`
- Demo recordings: `cd backend && uv run python -m app.demo.record <run_id> --slug <slug> --title "…" [--description …] [--overwrite]` (sample/public designs only; committed in `data/recordings/`) · `--list`
- Static demo site (GitHub Pages, `.github/workflows/pages.yml`): `cd frontend && npm run build:static` → `dist-static/` (frontend with `VITE_STATIC=true` + `data/recordings/` + `frontend/static-data/`); refresh the eval snapshot with `cd backend && uv run python -m app.demo.static_site`; the in-browser stand-in for /api is `frontend/src/static/staticApi.ts`
- Public demo setup (replays + BYOK, no server key): `make demo-up` (`docker-compose.demo.yml`); back to normal: `docker compose up -d backend`
- Langfuse (self-hosted traces): `make langfuse-up` → http://localhost:3000 (login in `infra/langfuse/.env`); the backend traces when `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` are in `.env`

## Where things are
- Diff and regions: `renderer/src/diff.ts`; combined score: `backend/app/agent/scoring.py`
- Human in the loop: `clarify` / `review` nodes in `graph.py` (LangGraph `interrupt()`), resume endpoints in `app/api/runs.py`, start/resume/restart recovery in `app/runs/launcher.py`; UI in `frontend/src/features/hitl/`
- Agent loop (LangGraph): `backend/app/agent/graph.py` (nodes, routing, stop rules); `pipeline.py` runs it; `context.py` per-run deps; `checkpoint.py` Postgres/memory checkpointer; `edits.py` applies search/replace edits; prompts: `backend/app/agent/prompts/*.v<N>.md` (versions in `graph.py` `PROMPT_VERSION`; v1 = plain-Tailwind baseline)
- RAG: `backend/app/rag/` (`chunking.py` kb → chunks, `store.py` pgvector + tsvector, `search.py` hybrid + RRF + rerank, `retrieval.py` queries from the analysis → prompt context, `service.py` startup, `ingest.py`, `evaluate.py`); labelled queries in `data/eval/`
- Design systems: `backend/app/designsys/` (`tokens.py` tokens.json → theme CSS, `colors.py` CSS colors + CIEDE2000, `palette.py` measured colors + token mapping, `components.py` uploaded components → chunks, `adherence.py` token use in code, `service.py` Postgres); API `app/api/design_systems.py`
- Past generations: `backend/app/rag/examples.py` (CLIP + text embeddings, `generations` table); API `app/api/examples.py`. Startup of RAG + DS + examples: `app/rag/service.py` `open_knowledge()`
- Vendored UI for generated code: `renderer/ui/` (shadcn/ui components, `theme.css` hand-written); import policy in `renderer/src/policy.ts` + `bundle.ts`
- Adapters: `backend/app/llm/anthropic_provider.py`, `openai_provider.py`, `gemini_provider.py`; provider/model resolution + BYOK models: `registry.py`; prices: `pricing.py`
- Provider comparison: `data/benchmark/configs/providers.yaml` (variants set `provider` + `model`; needs each provider's key)
- Run data on disk: `data/runs/<run_id>/` (images, `analysis.json`, `files.json`, `events.jsonl`, `llm_calls.jsonl`, `iterations/<n>/`), gitignored
- Evals: `backend/app/evals/` (`benchmark.py` YAML benchmark + configs/variants, `runner.py` sample × variant runs + `EvalStore`, `metrics.py` per-run metrics from the run folder, `report.py` summary/paired deltas/Markdown, `run.py` CLI); API `app/api/evals.py` (`/evals`, `/costs`); UI `frontend/src/features/evals/`; data `data/benchmark/` (benchmark.yaml, configs/, designs/)
- Observability: `backend/app/observability/tracing.py` (Langfuse: trace id = run id, span per step, generation per LLM call via `TracingProvider`, scores); spend: `app/runs/costs.py` (daily cap `MAX_DAILY_COST_USD`, `list_cost_usd` = paid list price even on free tiers); accessibility: axe-core in `renderer/src/screenshot.ts` (`a11y: true` on /render)
- Export: renderer `src/export.ts` (`POST /export`: generated files → standalone Vite + React + Tailwind v4 project with only the vendored components/packages used, via esbuild metafile); backend `app/api/export.py` (`GET /api/runs/{id}/export` zip, `?format=json`); UI `frontend/src/features/run/ExportCode.tsx`
- Demo + BYOK: `backend/app/demo/` (`recordings.py` record/serve, `replay.py` re-publishes recorded events with timing, `record.py` CLI); API `app/api/demo.py` (`/demo`, `/recordings`, `/recordings/{slug}/replay`); BYOK + limits in `app/api/runs.py` (`X-Provider-Key`), `app/llm/registry.py` (`BYOK_MODELS`), `app/core/ratelimit.py`, `app/core/redact.py` (log filter); UI `frontend/src/features/demo/`
- Backend tests use fakes from `backend/tests/fakes.py`; they never call the real API

## Rules
- LLM calls go through `backend/app/llm/` (provider interface). Agent nodes never import a vendor SDK directly.
- Providers: `anthropic` (default model `claude-opus-5-5`), `openai` (default `gpt-6.2-sol`, Responses API) and `gemini` (default `gemini-3.8-flash`, free tier, used for development). Set `LLM_PROVIDER` / `LLM_MODEL` in `.env`. Every provider implements `check_key()` (free call, used before BYOK runs); every model a visitor can pick (`BYOK_MODELS`) needs a price in `pricing.py`.
- Gemini free tier: Google may use the content, so only sample or public designs go there.
  - Opus 5.5: omit `thinking` (always on); set `output_config.effort` explicitly (default is `medium`).
  - No forced `tool_choice` (`any`/`tool`); use structured outputs instead.
  - No assistant prefill.
- Never log, store or trace visitor API keys (BYOK): the key lives only in the run task's provider object; a paused BYOK run resumes only when the key is sent again; BYOK runs never use or become few-shot examples and are traced without content. Langfuse gets prompt/output text only with `LANGFUSE_CAPTURE_CONTENT=true`, never images.
- Recordings are public: record only sample/public designs; `recordings.py` strips eval tags, trace links, LLM call logs and HITL pauses.
- Benchmark runs (`RunRecord.eval` set) belong to the eval CLI: restart recovery skips them; a resumed eval closes its own interrupted runs.
- Generated code only runs in the render service or a sandboxed iframe (no `allow-same-origin`).
- Generated code may import only: react, `@/components/ui/<vendored>`, `@/lib/utils`, `lucide-react`, and its own relative files (including design-system components mounted at `./ds/`).
- Design-system tokens end up as CSS in the sandbox: validate every value (`tokens.py`); the renderer re-checks `theme_css`.
- Graph nodes that call `interrupt()` re-run from the top on resume: no side effects before the interrupt.
- Backend tests use `FakeEmbedder` / `FakeReranker` / `FakeRag` / `FakeImageEmbedder` / `FakeDesignSystems` / `FakeExamples`; RAG store tests use a throwaway Postgres schema (skipped without Postgres).
