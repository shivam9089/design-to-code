# Progress Tracker

> **Resume point.** If a session is lost, read this file first, then `PLAN.md`.
> Update it at the end of every work session and every completed phase.

## Current status

- **Current phase:** Phase 1 built and verified end to end with a scripted LLM. A live Claude run is still pending (needs an API key). Phase 2 is next.
- **Next step:** see "Next up" below
- **Blockers:**
  - No `ANTHROPIC_API_KEY` yet. Create `.env` from `.env.example` to run a real model call.
  - Docker is not installed (needed for Postgres from Phase 3, and to verify `docker compose up`). Install Docker Desktop or OrbStack.

## Phase checklist

| Phase | Status |
|---|---|
| 0. Setup | ✅ done (Docker build unverified) |
| 1. One-shot generation (+ LLM provider interface) | ✅ done (live LLM run unverified) |
| 2. Diff and scoring | ⬜ |
| 3. Agent loop (LangGraph) | ⬜ |
| 4. RAG (component docs) | ⬜ |
| 5. Design systems + past generations | ⬜ |
| 6. Human-in-the-loop | ⬜ |
| 7. Evals and observability | ⬜ |
| 8. Demo mode (replay) + BYOK | ⬜ |
| 9. OpenAI adapter | ⬜ |
| 10. Polish and ship | ⬜ |

### Phase 0 tasks

- [x] Project folder + `PLAN.md`
- [x] Plan updates: multi-provider design (§7.4), BYOK (§7.5), cost and demo mode (§16)
- [x] `PROGRESS.md` + `CLAUDE.md` for session continuity
- [x] Root files: `.gitignore`, `.env.example`, `README.md`, `Makefile`
- [x] Backend skeleton (FastAPI, uv, Python 3.12): config, `/api/health` (DB + renderer checks, config summary without secrets), 3 tests, ruff
- [x] Renderer skeleton (Node 22, Fastify 5, TS): `/health`, test, build
- [x] Frontend skeleton (React 19, Vite 8, TS, Tailwind 4, TanStack Query): status page calling `/api/health`, 2 tests, oxlint
- [x] `docker-compose.yml` (postgres+pgvector, backend, renderer, frontend/nginx) + Dockerfiles. **Not yet verified** (no Docker on the machine).
- [x] CI workflow (`.github/workflows/ci.yml`). Runs once the repo is pushed to GitHub.
- [x] Git repo initialized + Phase 0 commit
- [x] Verified locally: all tests pass; backend ↔ renderer health check works; frontend proxy `/api` → backend works
- [ ] Verify `docker compose up --build` once Docker is installed

### Phase 1 tasks

- [x] Renderer `POST /render`: esbuild bundle (virtual files, import allow-list), Tailwind inlined, offline Chromium screenshot, build/runtime errors returned as data (12 tests)
- [x] Renderer `npm run snapshot` script + sample design `data/samples/pricing.{tsx,png}`
- [x] `backend/app/llm/`: `LLMProvider` interface, Anthropic adapter (streaming, structured outputs, effort, prompt caching, refusal fallbacks, typed errors), pricing, registry
- [x] Image upload: validation, retina detection, viewport inference, reference/LLM copies
- [x] Pipeline: analyze (structured `LayoutAnalysis`) → generate (streamed TSX) → render; per-call cost logging; per-run cost cap
- [x] Run storage on disk (`data/runs/<id>/`) + event bus + SSE with Last-Event-ID resume
- [x] API: `POST /api/runs`, `GET /api/runs/{id}`, `GET /api/runs/{id}/events`, `GET /api/runs/{id}/assets/{name}` (27 backend tests)
- [x] Frontend: upload panel, live agent steps (time, cost, tokens, cache), Preview (sandboxed iframe, scaled), Original, streaming Code, Analysis tabs (7 tests)
- [x] End-to-end check in Chrome with real backend + renderer + frontend and a scripted LLM
- [x] Gemini adapter (`backend/app/llm/gemini_provider.py`) + provider default models + `GEMINI_TIER` (9 tests; request validated against the SDK's own request model)
- [ ] Live run with a real model: Gemini free tier first (needs `GEMINI_API_KEY` in `.env`), Claude later

## Decisions log

| Date | Decision |
|---|---|
| 2026-12-02 | Stack: React (Vite+TS) frontend, Python FastAPI + LangGraph backend, Node render service |
| 2026-12-02 | LLM: Claude Opus 5.5 (`claude-opus-5-5`) default; Haiku 5.5 for development; provider interface for OpenAI/Ollama later |
| 2026-12-02 | RAG corpus: component docs + user design system + past generations |
| 2026-12-02 | Input v1: screenshots only (Figma later) |
| 2026-12-02 | Embeddings: local bge/CLIP by default (free) |
| 2026-12-02 | Public demo: replay mode (recorded runs) + bring-your-own-key live runs |
| 2026-12-02 | Langfuse deferred to Phase 7 (self-hosted v3 needs several extra containers; Langfuse Cloud free tier is an option) |
| 2026-12-02 | Phase 1 stores runs as files (`data/runs/<id>/`: images, analysis, code, `events.jsonl`, `llm_calls.jsonl`) instead of Postgres. Postgres arrives with the LangGraph checkpointer in Phase 3. `events.jsonl` doubles as the Phase 8 replay recording. |
| 2026-12-02 | Phase 1 pipeline is plain async Python; LangGraph replaces it in Phase 3 when the loop arrives |
| 2026-12-02 | Every Claude request uses the beta endpoint with `fallbacks="default"` (server-side refusal fallback); models without fallback support run the request alone |
| 2026-12-02 | Generated HTML is served as `text/plain` and previewed only in an iframe without `allow-same-origin` |
| 2026-12-02 | No Anthropic key yet, and Claude Pro can't be used as an API key. Added a **Gemini adapter** for free development (`LLM_PROVIDER=gemini`, default `gemini-3.8-flash`, free tier). Claude stays the target for benchmarks and demo recordings. |
| 2026-12-02 | Gemini adapter uses the SDK's Interactions API (`client.aio.interactions.create`, google-genai 3.6.1), the API Google's docs now use. Free-tier calls are costed at $0; Google may use free-tier content, so only sample designs go there. |

## Session log

### 2026-12-02: Session 1
- Wrote `PLAN.md`; removed a leftover Next.js scaffold from an interrupted command.
- Added multi-provider, BYOK, cost and demo-mode sections to the plan.
- Phase 0 built and verified locally (backend 3 tests, renderer 1, frontend 2; lint and build clean).
- The health endpoint reports Postgres as unavailable (expected: no Docker yet).

### 2026-12-02: Session 1 (continued)
- Built Phase 1 end to end; all 46 tests pass (27 backend, 12 renderer, 7 frontend).
- Verified in Chrome with a scripted LLM: upload → live steps → scaled preview. Fixed a preview-scaling bug found there.
- No API key is configured yet, so a real Claude call has not run.

- Added the Gemini adapter so development can run on the free tier (46 → 55 tests).

## Next up
1. Get a free Gemini key at https://aistudio.google.com/api-keys, create `.env` from `.env.example` (`LLM_PROVIDER=gemini` is already the default) and paste it after `GEMINI_API_KEY=`. Then run `data/samples/pricing.png` through the app and tick the last Phase 1 box. A first real run may reveal differences from the SDK fakes in `tests/test_gemini.py`; fix those first.
2. Install Docker Desktop or OrbStack; run `docker compose up --build`.
3. Phase 2: renderer `POST /diff` (pixelmatch + SSIM + worst regions, using sharp), backend scoring after render, Overlay and Diff tabs in the UI.
