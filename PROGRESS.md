# Progress Tracker

> **Resume point.** If a session is lost, read this file first, then `PLAN.md`.
> Update it at the end of every work session and every completed phase.

## Current status

- **Current phase:** Phase 0 (Setup) done, except the Docker verification. Phase 1 is next.
- **Next step:** see "Next up" below
- **Blockers:** Docker is not installed on the development machine (needed for Postgres from Phase 1 on, and to verify `docker compose up`). Install Docker Desktop or OrbStack.

## Phase checklist

| Phase | Status |
|---|---|
| 0. Setup | ✅ done (Docker build unverified) |
| 1. One-shot generation (+ LLM provider interface) | ⬜ |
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

## Session log

### 2026-12-02: Session 1
- Wrote `PLAN.md`; removed a leftover Next.js scaffold from an interrupted command.
- Added multi-provider, BYOK, cost and demo-mode sections to the plan.
- Phase 0 built and verified locally (backend 3 tests, renderer 1, frontend 2; lint and build clean).
- The health endpoint reports Postgres as unavailable (expected: no Docker yet).

## Next up
1. Install Docker Desktop or OrbStack, then run `docker compose up --build` and tick the last Phase 0 box.
2. Create `.env` from `.env.example` with `ANTHROPIC_API_KEY` and `LLM_MODEL=claude-haiku-5-5` for development.
3. Phase 1: `backend/app/llm/` (provider interface, Anthropic adapter, pricing, usage logging) → upload endpoint → `analyze` + `generate` → renderer `/render` (esbuild + Tailwind + Playwright) → preview iframe.
