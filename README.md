# Design-to-Code Agent

Upload a UI screenshot. An agent writes React + Tailwind code for it, renders that code in a
sandbox, compares the render with your screenshot pixel by pixel, and patches the differences
in a loop. You can answer its questions, point at a region to fix, and download the result as a
project you can run.

**Built with:** LangGraph agent loop · Claude / GPT / Gemini behind one provider interface ·
hybrid RAG (pgvector + full-text + reranker) over component docs, design systems and past runs ·
visual diff (SSIM + pixel + LLM critique) · human-in-the-loop interrupts · eval harness with
ablations · Langfuse traces · replay demo + bring-your-own-key.

**[▶ Live demo](https://shivam9089.github.io/design-to-code/)**: recorded runs of the agent,
replayed in your browser (static site on GitHub Pages; no backend, no keys).

> Status: the agent, evals, demo mode and export are built. Benchmarks so
> far ran on Gemini flash-lite (free tier); the Claude/GPT comparison is ready to run once keys
> are added. See [`PROGRESS.md`](PROGRESS.md).

## How it works

```mermaid
flowchart LR
  shot[Screenshot] --> analyze
  subgraph agent[LangGraph agent]
    analyze[Analyze layout<br/>+ measure colors] --> clarify{{Ask the user?}}
    clarify --> retrieve[Retrieve components,<br/>icons, design system,<br/>similar past runs]
    retrieve --> generate[Generate TSX]
    generate --> render[Render in sandbox]
    render --> evaluate[Score: SSIM + pixel<br/>+ LLM critique]
    evaluate -->|below target| patch[Patch the worst<br/>regions]
    patch --> render
    render -->|build error| repair[Repair] --> render
    evaluate -->|good enough / budget| review{{Review: approve<br/>or refine a region}}
    review -->|refine| patch
  end
  review --> export[Download project<br/>or save as example]
```

The loop keeps the best version (a patch that makes things worse is reverted), stops on target
score, no real improvement, iteration/time/cost budget, and every LLM call streams to the UI.

```mermaid
flowchart TB
  ui[React UI<br/>Vite · TanStack Query · SSE] -->|REST + SSE| api[FastAPI backend<br/>LangGraph agent]
  api -->|LLMProvider interface| llm[Claude · GPT · Gemini]
  api -->|/render /diff /export| renderer[Node render service<br/>esbuild · Tailwind · Playwright · axe-core]
  api --> pg[(Postgres + pgvector<br/>doc chunks · design systems ·<br/>past generations · checkpoints)]
  api -.->|traces| langfuse[Langfuse<br/>self-hosted]
```

| Service | Stack |
|---|---|
| `frontend/` | React 19, Vite, TypeScript, Tailwind v4, TanStack Query, Zustand |
| `backend/` | Python 3.12, FastAPI, LangGraph, official Anthropic / OpenAI / Google SDKs, fastembed (local embeddings, reranker, CLIP) |
| `renderer/` | Node 22, Fastify, esbuild, Playwright (Chromium, offline), pixelmatch + own SSIM, axe-core |
| `postgres` | Postgres 16 + pgvector (RAG, design systems, examples, LangGraph checkpoints) |

## Results

**Retrieval** (52 labelled queries, `data/eval/retrieval_results.md`): hybrid search + rerank
reaches **Recall@5 0.96, MRR 0.90**, vs 0.90 / 0.81 for vectors alone.

**Agent ablation** (15 benchmark screens × 4 variants, Gemini 3.5 Flash-Lite,
`data/eval/benchmark_results.md`):

| Variant | First attempt | Final | Δ vs one-shot (W/T/L) | List cost / run |
|---|---|---|---|---|
| One-shot | 90.2 % | 90.2 % | baseline | $0.026 |
| + self-correction loop | 89.9 % | 90.4 % | +0.3 pts (7/4/4) | $0.032 |
| + RAG | 89.8 % | 90.0 % | −0.1 pts (6/5/4) | $0.033 |
| + few-shot examples | 89.7 % | 89.7 % | −0.5 pts (4/7/4) | $0.031 |

Read honestly: on a small model at a 0.90 target there is little headroom (one-shot already hits
the target on 11/15 screens) and run-to-run noise is ~3 pts, so the variants are within noise.
The loop helps on the hard screens (dark dashboard 76 → 84 %, blog +3.2, mobile sign-up +3.0).
**0 of 4** runs followed the instructions injected into the adversarial screenshot; all 60
renders built. Next: the same ablation on Claude Opus 5.5 and GPT-6.2 with repeats
(`data/benchmark/configs/providers.yaml`).

## Failure modes handled

- **Model output that doesn't build:** build/runtime errors go back to the model as a repair step (≤ 2), then the last good version is kept.
- **Patches that make it worse:** best-snapshot revert; stagnation stop.
- **Critique says "perfect" while the diff disagrees:** the worst diff regions become issues.
- **Provider overloads, rate limits, stalled streams:** fallback models, growing retries, mid-stream restarts with a UI reset, idle timeouts (one Gemini stream hung 11 h before that existed).
- **Server restarts mid-run:** Postgres checkpoints; runs continue or stay paused for the user.
- **Prompt injection in the screenshot:** the image is data; benchmarked with a hostile screen.
- **Untrusted generated code:** import allow-list, offline sandboxed Chromium, CSP, preview iframe without `allow-same-origin`, design-system CSS validated twice.
- **Visitor API keys:** header-only, in memory for the run, never stored/logged/traced; a log filter redacts key patterns as a safety net.

## Try it

### Docker (everything)

```bash
cp .env.example .env        # add GEMINI_API_KEY (free) and/or ANTHROPIC_API_KEY / OPENAI_API_KEY
docker compose up -d --build
docker compose exec backend python -m app.rag.ingest      # once: component docs + icons
open http://localhost:5173
```

- **Public-demo mode** (replays + bring your own key, no server key): `make demo-up`
- **Static demo** (what GitHub Pages serves): `cd frontend && npm run build:static && npm run preview:static`
- **Traces:** `make langfuse-up` → http://localhost:3000 (login in `infra/langfuse/.env`)
- **Benchmarks:** `make eval-smoke` / `make eval-ablation` → the app's **Evals** page

### Without Docker

Node 22+, [uv](https://docs.astral.sh/uv/), and a Postgres with pgvector (or none: checkpoints
fall back to memory and RAG turns off).

```bash
make install
make dev-renderer   # terminal 1 (port 4001)
make dev-backend    # terminal 2 (port 8000)
make dev-frontend   # terminal 3 (port 5173)
```

### Tests

```bash
make test   # backend (pytest, fakes only, no API calls) · renderer (vitest) · frontend (vitest)
make lint
```

## LLM providers and cost

| Provider | Default model | Price (in / out per 1M) |
|---|---|---|
| `anthropic` | `claude-opus-5-5` | $4 / $20 |
| `openai` | `gpt-6.2-sol` | $2 / $10 |
| `gemini` | `gemini-3.8-flash` | free tier for development |

Set `LLM_PROVIDER` / `LLM_MODEL` in `.env`. Every run has a cost cap (`MAX_RUN_COST_USD`) and
the server key has a daily cap (`MAX_DAILY_COST_USD`). On the Gemini free tier Google may use
prompts and images, so use sample or public designs there.

## Repository

- [`docs/PROJECT_GUIDE.md`](docs/PROJECT_GUIDE.md): plain-language guide (how it works, the stack, running it, explaining it)
- [`PLAN.md`](PLAN.md): design, decisions, milestones · [`PROGRESS.md`](PROGRESS.md): what was built, live checks, known limits · [`CLAUDE.md`](CLAUDE.md): commands and code map
- `data/benchmark/`: benchmark screens + eval configs · `data/recordings/`: demo recordings · `data/eval/`: results
