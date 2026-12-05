# Design-to-Code Agent: Implementation Plan

> **Status:** Plan only. Nothing is implemented yet.
> **Owner:** Shivam Rathore
> **Last updated:** 2026-12-02

---

## 1. Summary

A web app where a user uploads a **UI screenshot**. An **AI agent** then:

1. analyses the design with a vision LLM,
2. retrieves relevant knowledge using **RAG** (component docs, the user's design system, and similar past generations),
3. **generates** React + Tailwind code,
4. **renders** the code in a sandbox and screenshots it,
5. **compares** the render with the original (pixel/perceptual diff plus LLM visual critique),
6. **self-corrects** in a loop until the result matches or a budget is reached.

The user watches every step live, can scrub through iterations, overlay the original against the render, click a region to refine it, approve the result, and export the code.

### Decisions already made

| Decision | Choice |
|---|---|
| Stack | **React (Vite + TypeScript) frontend** + **Python FastAPI + LangGraph backend** + a small **Node render service** |
| LLM | **Claude Opus 5.5** (`claude-opus-5-5`) via the official Anthropic Python SDK, behind a **provider interface** so OpenAI/Ollama adapters can be added later (§7.4) |
| Model per environment | Haiku 5.5 for development, Opus 5.5 for benchmark runs and recorded demos (§16) |
| Public demo | **Replay mode** (recorded runs, $0) + **bring-your-own-key** live runs (§7.5, §16) |
| RAG corpus | Component library docs + user's design system + past generations (all three) |
| Input (v1) | Screenshots only (PNG/JPG/WebP); Figma comes later as an extension |
| Output | One React + Tailwind component tree (TSX), plus extracted design tokens |

---

## 2. Skills this project demonstrates

| Skill | Where it shows up |
|---|---|
| **LLM** | Vision analysis, code generation, visual critique, structured outputs, prompt caching, streaming, effort tuning, cost/latency tracking, refusal handling |
| **RAG** | 3 vector collections, hybrid search (BM25 + vectors), reranking, metadata filters, **multimodal retrieval** (image-to-image similarity for past generations), retrieval evals |
| **Gen AI** | Screenshot → working UI code; design token extraction; region-level regeneration |
| **Agentic AI** | LangGraph state machine with tools, a plan → act → observe → reflect loop, self-correction, stop conditions, human-in-the-loop interrupts, checkpointed/resumable runs |
| **ReactJS** | Streaming agent UI (SSE), sandboxed live preview, Monaco editor, iteration timeline, overlay/diff viewer, click-to-refine region selection |
| **Production / FDE** | Docker Compose, tracing (Langfuse), eval benchmark with ablations, CI, security sandboxing, cost controls |

---

## 3. Architecture

```
┌──────────────────────────── React Frontend (Vite + TS) ─────────────────────────────┐
│  Upload ▸ Run view (agent steps, live code) ▸ Preview | Overlay | Diff | Code tabs   │
│  Iteration timeline ▸ Click-to-refine ▸ Approve / Export ▸ Design-system manager    │
└───────────────▲─────────────────────────────────────────────────┬───────────────────┘
                │ SSE (agent events)                              │ REST (runs, uploads)
┌───────────────┴─────────────────────────────────────────────────▼───────────────────┐
│                         Python Backend (FastAPI)                                    │
│  ┌──────────────────────── LangGraph Agent ─────────────────────────┐               │
│  │ analyze → retrieve → plan → generate → render → evaluate ─┐      │               │
│  │                          ▲                                │      │               │
│  │                          └──── critique → patch ◄─────────┘      │               │
│  │                      (loop until score ≥ target or budget hit)   │               │
│  │  HITL interrupts: ambiguity questions, final approval            │               │
│  └──────────────────────────────────────────────────────────────────┘               │
│  LLM client (Anthropic SDK) │ RAG service │ Ingestion jobs │ Eval runner            │
└──────┬──────────────────────────────┬──────────────────────────────┬────────────────┘
       │                              │                              │
┌──────▼───────────┐   ┌──────────────▼──────────────┐   ┌───────────▼─────────────┐
│ Claude Opus 5.5  │   │ Postgres + pgvector         │   │ Render Service (Node)   │
│ (vision, code,   │   │  - doc_chunks (text)        │   │  esbuild bundle TSX     │
│  critique)       │   │  - design_system_items      │   │  + Tailwind → HTML      │
└──────────────────┘   │  - generations (img+code)   │   │  Playwright screenshot  │
                       │  - runs / iterations        │   │  console/build errors   │
                       └─────────────────────────────┘   └─────────────────────────┘
       Langfuse (tracing, cost, latency)  ·  Local object storage (screenshots, diffs)
```

**Why a separate Node render service?** Bundling TSX (esbuild) and Tailwind are Node-native, and Playwright screenshots belong in an isolated container. The Python agent calls it as a tool over HTTP. A clean microservice boundary is also a good talking point in FDE interviews.

---

## 4. Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, TypeScript, Tailwind CSS, shadcn/ui, Zustand (state), TanStack Query (server state), Monaco Editor, `react-dropzone` |
| Backend | Python 3.12, FastAPI, Pydantic v2, LangGraph (agent graph + checkpointer), `anthropic` SDK, `sse-starlette`, SQLAlchemy + Alembic, `uv` for packages |
| LLM | Claude Opus 5.5 (`claude-opus-5-5`), adaptive thinking (always on), `effort` set per node; provider interface with Anthropic (default), OpenAI and Ollama adapters |
| Embeddings (text) | **Local `bge-small` (sentence-transformers) by default (free)**, behind an `Embedder` interface; Voyage AI or OpenAI embeddings optional |
| Embeddings (image) | OpenCLIP (ViT-B/32) for screenshot-to-screenshot similarity |
| Reranker | Voyage rerank or `bge-reranker-base` (local) |
| Vector DB | Postgres 16 + pgvector (one DB for vectors and app data) + `tsvector` for BM25-style keyword search |
| Render service | Node 22, Fastify, esbuild, `@tailwindcss/browser`, Playwright (Chromium), sharp, pixelmatch, SSIM (own implementation, per-pixel map) |
| Observability | Langfuse (self-hosted via Docker) |
| Infra | Docker Compose (frontend, backend, renderer, postgres, langfuse), GitHub Actions CI |
| Testing | pytest, Vitest + React Testing Library, Playwright (E2E) |

---

## 5. Repository structure

```
design-to-code-agent/
├── PLAN.md
├── README.md
├── docker-compose.yml
├── PROGRESS.md                      # phase checklist + session log (resume point if a session is lost)
├── CLAUDE.md                        # instructions for future Claude Code sessions
├── .env.example                     # LLM_PROVIDER, LLM_MODEL, ANTHROPIC_API_KEY, OPENAI_API_KEY, DATABASE_URL, APP_MODE, BYOK_ENABLED, LANGFUSE_*
├── frontend/                        # React + Vite
│   └── src/
│       ├── api/                     # REST client + SSE hook (useRunStream)
│       ├── features/
│       │   ├── upload/              # Dropzone, image preview, viewport settings
│       │   ├── run/                 # AgentStepsPanel, LiveCodeStream, ScoreBadge
│       │   ├── viewer/              # PreviewFrame, OverlayView, DiffView, CodeView
│       │   ├── timeline/            # IterationTimeline (scrub attempts)
│       │   ├── refine/              # RegionSelector + refine prompt
│       │   ├── hitl/                # QuestionDialog, ApprovalBar
│       │   └── design-system/       # Upload tokens/components, browse KB
│       ├── store/                   # Zustand stores
│       └── components/ui/           # shadcn/ui
├── backend/                         # Python FastAPI
│   ├── app/
│   │   ├── main.py
│   │   ├── api/                     # routes: runs, uploads, design_systems, evals
│   │   ├── agent/
│   │   │   ├── graph.py             # LangGraph definition
│   │   │   ├── state.py             # AgentState (Pydantic/TypedDict)
│   │   │   ├── nodes/               # analyze, retrieve, plan, generate, render, evaluate, critique, patch, finalize
│   │   │   ├── tools/               # render_tool, diff_tool, kb_search, ask_user
│   │   │   └── prompts/             # versioned prompt templates
│   │   ├── llm/                     # provider interface + adapters (anthropic, openai, ollama), cost tracking
│   │   ├── replay/                  # record & replay runs for the free public demo
│   │   ├── rag/
│   │   │   ├── ingest/              # loaders, chunkers, embedders
│   │   │   ├── retrievers/          # hybrid, image-similarity, reranker
│   │   │   └── collections.py
│   │   ├── db/                      # SQLAlchemy models, Alembic migrations
│   │   └── core/                    # config, logging, tracing
│   ├── evals/                       # benchmark runner, metrics, ablation configs
│   └── tests/
├── renderer/                        # Node render + diff service
│   └── src/ (server.ts, bundle.ts, screenshot.ts, diff.ts, policy.ts)
├── data/
│   ├── kb/                          # component library docs (markdown/MDX)
│   ├── design-systems/              # sample design system (tokens JSON + components)
│   └── benchmark/                   # 40 screenshots + metadata
└── .github/workflows/ci.yml
```

---

## 6. Agent design (LangGraph)

### 6.1 State

```python
class AgentState(TypedDict):
    run_id: str
    image_ref: str                    # stored screenshot (normalized)
    viewport: Viewport                # width, height derived from image
    design_system_id: str | None
    analysis: LayoutAnalysis | None   # structured layout tree, text, colors
    tokens: DesignTokens | None       # colors, fonts, spacing, radii
    retrieved: RetrievedContext       # doc chunks, DS items, similar generations
    plan: ComponentPlan | None        # component breakdown + file layout
    files: dict[str, str]             # path -> TSX code (current best attempt)
    iterations: list[Iteration]       # code snapshot, screenshot, scores, critique
    best_iteration: int
    pending_question: str | None      # HITL
    user_feedback: list[Feedback]     # region refinements
    budget: Budget                    # max_iterations, max_cost_usd, max_seconds
    status: Literal["running","awaiting_user","done","failed"]
```

### 6.2 Nodes and flow

| # | Node | What it does | LLM? |
|---|---|---|---|
| 1 | `analyze` | Vision call. Returns a **structured** `LayoutAnalysis` (sections, hierarchy, components, visible text, approximate sizes) via structured outputs. Ambiguous elements are listed in `ambiguities`. | Opus 5.5 |
| 2 | `extract_tokens` | Deterministic: dominant colors (k-means), plus an LLM pass to name and map them to the design system. | Hybrid |
| 3 | `clarify` *(conditional)* | If ambiguities are high-impact, **interrupt** and ask the user (e.g. "Is this a dropdown or tabs?"). | — |
| 4 | `retrieve` | RAG over the 3 collections (see §8). Builds `RetrievedContext`. | — |
| 5 | `plan` | Component breakdown (Header, Hero, PricingCard…), props, which DS components to use, file layout. | Opus 5.5 |
| 6 | `generate` | Writes TSX files (streamed to the UI). | Opus 5.5 |
| 7 | `render` | Tool call to the render service: bundle → screenshot. Captures build and console errors. | — |
| 8 | `evaluate` | Pixel + perceptual (SSIM) scores, plus a **visual critique** LLM call that compares both images and returns ranked, structured issues with region boxes. | Opus 5.5 |
| 9 | `route` | Decides done / patch / repair / ask user (rules below). | — |
| 10 | `patch` | Targeted edits for the top issues only (region-scoped), as a search/replace diff instead of a full rewrite. | Opus 5.5 |
| 11 | `repair` | When the build fails: feeds the compiler error back and fixes it. | Opus 5.5 |
| 12 | `finalize` | Picks the best-scoring iteration, interrupts for **human approval**, then stores the generation in the "past generations" collection. | — |

### 6.3 Routing / stop conditions

- **Done:** combined score ≥ target (default 0.90), **or** `max_iterations` (default 5) reached, **or** cost or time budget hit.
- **Stagnation:** the score improved by less than 0.01 for 2 consecutive iterations → stop and keep the best.
- **Regression guard:** if a patch lowers the score, revert to the best snapshot and try the next issue instead.
- **Build failure:** go to `repair`, at most 2 times per iteration; then fail the iteration.
- **Combined score** = 0.4 × perceptual SSIM + 0.2 × pixel match + 0.4 × LLM critique score (weights tuned on the benchmark).

### 6.4 Tools (called by the agent's nodes)

| Tool | Input → Output |
|---|---|
| `render_component(files, viewport)` | → screenshot PNG, HTML, build errors, console errors |
| `visual_diff(original, render)` | → pixel score, SSIM, diff heatmap, worst regions (bounding boxes) |
| `search_components(query, filters)` | → component doc chunks (RAG) |
| `search_design_system(query, ds_id)` | → tokens/components from the user's design system |
| `find_similar_generations(image)` | → top-k past screenshot→code pairs (image embedding search) |
| `ask_user(question, options)` | → HITL interrupt; resumes with the answer |

### 6.5 Human-in-the-loop

- Uses LangGraph `interrupt()` with a **Postgres checkpointer**, so runs pause and resume, even across server restarts.
- 3 interrupt types: **clarify** (ambiguity), **refine** (the user selects a region and types feedback, and the graph jumps to `patch` with that region), **approve** (final acceptance before saving to the knowledge base).
- **As built (Phase 6):** two interrupt nodes, `clarify` (after analyze) and `review` (after finalize); refine and approve are the review's answers (refine → region-scoped `patch` → back to review). Runs opt in with `interactive`; paused runs are `awaiting_user` in the run record; a restart continues in-flight runs from their last Postgres checkpoint.

---

## 7. LLM layer (Claude Opus 5.5)

### 7.1 Model configuration rules

These follow current API behaviour for `claude-opus-5-5`:

- **Thinking is always on.** Omit the `thinking` parameter (sending `disabled` or `budget_tokens` returns a 400). Control depth with `output_config.effort`.
- **Set `effort` explicitly.** The default is `medium` on this model. Plan: `analyze`/`plan`/`generate` = `high`; `evaluate` critique = `medium`; `repair` = `medium`. Tune with the benchmark.
- **No forced `tool_choice` (`any`/`tool`).** It returns a 400. Use **structured outputs** (`output_config.format` with a JSON schema) for `analyze`, `plan` and `evaluate`, and `strict: true` tools where tools are used.
- **No assistant prefill.** Control format through the system prompt or structured outputs.
- **Streaming** for `generate`/`patch` (large outputs): stream text deltas to the UI over SSE and use the SDK's final-message helper.
- **Refusal handling:** check `stop_reason == "refusal"` before reading content. Enable server-side **fallbacks** (`fallbacks: "default"` with beta `server-side-fallback-2026-07-01`).
- **Prompt caching:** the system prompt + RAG context + original image are a stable prefix across loop iterations, so cache them (`cache_control`). Iterations then cost much less. Verify with `usage.cache_read_input_tokens`.
- **Images:** normalize uploads (resize so the long edge is ≤ ~1600px, PNG) before sending. Send the original and the render side by side for critique.

### 7.2 Prompts (versioned in `agent/prompts/`)

| Prompt | Output |
|---|---|
| `analyze.v1` | `LayoutAnalysis` JSON (schema-validated) |
| `plan.v1` | `ComponentPlan` JSON |
| `generate.v1` | TSX files. Rules: Tailwind only, imports only from `react` and allowed DS/shadcn components, no network calls or external images (use inline SVG/placeholders), match viewport W×H |
| `critique.v1` | `Critique` JSON: score 0–1 and up to 5 issues, each with `{region_bbox, category (layout/spacing/color/typography/content), severity, fix_hint}` |
| `patch.v1` | Search/replace edit blocks per file |

### 7.3 Cost and latency tracking

- Every call logs input/output/cache tokens, cost, latency, and node name into `llm_calls` and Langfuse.
- Per-run budget (`max_cost_usd`, default $1.50) is enforced in `route`.
- The UI shows the running cost and time per run.

### 7.4 Multi-provider design (OpenAI and others later)

Agent nodes never import a vendor SDK. They call a small interface, and each adapter uses that vendor's official SDK internally:

```
backend/app/llm/
├── base.py                 # LLMProvider protocol + shared types (Usage, LLMImage)
├── anthropic_provider.py   # default: Claude Opus/Sonnet/Haiku 5.5
├── gemini_provider.py      # Google Gemini (free tier for development), Interactions API
├── openai_provider.py      # added after Phase 3
├── ollama_provider.py      # optional, free/local (lower quality)
├── pricing.py              # per-model prices → cost per call
└── registry.py             # resolves provider + model from config or per-request (BYOK)
```

```python
class LLMProvider(Protocol):
    name: str
    async def generate_structured(self, *, system, messages, schema: type[BaseModel],
                                  images=(), effort="high") -> tuple[BaseModel, Usage]: ...
    def stream_text(self, *, system, messages, images=(), effort="high") -> AsyncIterator[str | Usage]: ...
```

- **Config:** `LLM_PROVIDER` / `LLM_MODEL` set the defaults. Optional per-node overrides (e.g. `CRITIQUE_PROVIDER`, `CRITIQUE_MODEL`) allow mixing models.
- **Each adapter translates provider-specific features:** prompt caching (Claude `cache_control` vs. automatic caching), reasoning control (Claude `effort` vs. the vendor's equivalent), structured outputs, refusal handling, and pricing.
- **Prompts:** shared templates, with per-provider overrides only where the benchmark shows they are needed.
- **Embeddings:** a matching `Embedder` interface (local bge, Voyage, OpenAI). Each collection stores the embedding model name, and switching models triggers a re-index, because vectors from different models aren't comparable.
- **Benchmark:** provider/model becomes one more ablation axis (quality vs. cost vs. latency).

### 7.5 Bring your own key (BYOK)

Visitors can run the agent live with their own API key, so live demo runs never cost the project owner anything.

- The "Try live" dialog asks for provider (Anthropic or, later, OpenAI) and API key, with an optional model choice.
- The key is sent once with `POST /api/runs` over HTTPS in a header (`X-Provider-Key`). It is held **in memory for that run only**: never written to the DB, logs, traces or checkpoints, and redacted by a logging filter.
- The frontend keeps the key in memory (optionally `sessionStorage` if the visitor ticks "remember for this tab"), never in `localStorage`.
- The server validates the key with a cheap call before starting the run, and returns a clear error for invalid or rate-limited keys.
- Without a key, the visitor gets **replay mode** (§16). When `BYOK_ENABLED=false`, the server uses only its own key (local development).
- Abuse limits: per-IP rate limit on run creation, max upload size, and max iterations/cost per run, which apply even with BYOK.

---

## 8. RAG design

### 8.1 Collections

| Collection | Source | Chunking | Embedding | Used for |
|---|---|---|---|---|
| `component_docs` | shadcn/ui docs + examples (MDX/markdown in `data/kb/`) | One chunk per component section (props, usage, example code); ~400–800 tokens; metadata: component, section, library | Text/code embeddings | Correct component APIs, usage patterns |
| `design_system_items` | User upload: `tokens.json` (colors, typography, spacing, radius) and component files/docs | Token groups as records; one chunk per component; metadata: `ds_id`, kind | Text/code embeddings | Mapping extracted colors to tokens, using the user's components |
| `generations` | Approved past runs: screenshot + final code + analysis | One record per generation (+ per-component chunks) | **Image** embedding (CLIP) + text embedding of the analysis | Few-shot examples from visually similar designs |

### 8.2 Retrieval pipeline

1. **Query building:** from `LayoutAnalysis`, create one query per planned component (e.g. "pricing card with toggle", "data table with sorting").
2. **Hybrid search:** pgvector cosine (top 20) + Postgres full-text `tsvector` (top 20), merged with **Reciprocal Rank Fusion**.
3. **Metadata filters:** library, `ds_id`, component type.
4. **Rerank:** cross-encoder reranker → top 5 per query.
5. **Image similarity:** CLIP embedding of the uploaded screenshot → top 2 past generations (only approved ones with score ≥ 0.85).
6. **Context assembly:** dedupe, token-budget (~8–12k tokens), ordered by relevance; place before the volatile parts of the prompt so it can be cached.

**As built (Phase 4):** the knowledge base covers 31 shadcn/ui components and 2,177 lucide icons. Those same components are vendored into the renderer, so generated code can really import them. Embeddings use `BAAI/bge-small-en-v1.5` and reranking uses `ms-marco-MiniLM-L-6-v2`; both run locally on CPU through fastembed/ONNX, so retrieval costs nothing per query. Queries come from the analysis's component names and icon descriptions. Results are in `data/eval/retrieval_results.md`.

**As built (Phase 5):** design-system components and token groups share the `doc_chunks` table under the library `ds:<id>`, so the same hybrid search covers them; the design system itself (tokens, files) is in `design_systems`. Because short phrases match DS components poorly with the local models, every DS component's usage goes into the prompt and retrieval adds the source of strong matches. Past generations use CLIP (`Qdrant/clip-ViT-B-32-vision`, local) for the image and bge for the analysis text: similarity = 0.7 × image + 0.3 × text, threshold 0.85 (calibrated: same layout 0.975+, different page types ≤ 0.79). Token mapping (`extract_tokens`) is deterministic: exact-color histogram + CIEDE2000, no LLM pass.

### 8.3 Ingestion

- CLI: `python -m app.rag.ingest components --path data/kb` (idempotent, content-hash based, only re-embeds changed chunks).
- API: `POST /design-systems` uploads tokens + components and runs a background ingestion job with status shown in the UI.
- Auto: `finalize` (after approval) writes to `generations`.

### 8.4 Retrieval quality evaluation

- A small labeled set (30 queries → expected chunks).
- Metrics: Recall@5 and MRR. Compare vector-only, hybrid, and hybrid + rerank.

---

## 9. Render and diff service (Node)

### Endpoints

- `POST /render` `{files, viewport}` → `{html, screenshot_png_b64, build_errors[], console_errors[], render_ms}`
- `POST /diff` `{original_png_b64, render_png_b64}` → `{pixel_score, ssim, heatmap_png_b64, regions[]}`

### Rendering pipeline

1. **Policy check:** only allowed imports (`react`, `react-dom`, allow-listed shadcn/DS components). Reject `fs`, `child_process`, network APIs, etc.
2. **Bundle with esbuild:** a virtual entry mounts `<App/>`, IIFE format, browser platform, React bundled.
3. **Build an HTML document:** bundle + `@tailwindcss/browser` inlined, so there is **no network** access.
4. **Playwright (Chromium):** set the viewport to match the original, **block all network requests**, `setContent`, wait for fonts and Tailwind to settle, screenshot, and collect `pageerror`/console errors.
5. **Diff:** normalize both images to the same size, flatten onto white, then compute:
   - pixelmatch → pixel score + heatmap,
   - SSIM on blurred grayscale → perceptual score,
   - grid-based (e.g. 8×8) worst-region detection → bounding boxes passed to the critique.

### Operational notes

- Reuse one browser instance with a context per request. Limit concurrency to 2–4 pages.
- Runs in its own container with no outbound network and CPU/memory limits.

---

## 10. Frontend (React)

### Screens

1. **Home / New run:** dropzone, choose a design system (optional), target score, max iterations.
2. **Run workspace (main screen):**
   - **Left:** *Agent steps panel.* A live, collapsible event log (Analyzing → Retrieved 12 docs → Planning 6 components → Generating `Header.tsx`… → Render #2 · score 0.84 → Fixing spacing in hero…), with token/cost counters.
   - **Center tabs:** **Preview** (sandboxed `<iframe sandbox="allow-scripts">` with `srcdoc`), **Overlay** (original vs render with opacity slider and swipe mode), **Diff** (heatmap + issue boxes), **Code** (Monaco, file tree, live streaming of tokens).
   - **Bottom:** *Iteration timeline.* Thumbnails with scores; click to view any attempt; "best" badge.
   - **Right drawer:** *Retrieved context.* Which docs, tokens and past generations were used (makes RAG visible and explainable).
3. **Click-to-refine:** drag a rectangle on Preview, type feedback ("increase padding, match font weight"), and the agent resumes with a region-scoped patch.
4. **HITL dialogs:** clarification question with options; final approval bar (Approve and save / Keep iterating / Discard).
5. **Export:** copy, download zip, open in StackBlitz.
6. **Design systems page:** upload `tokens.json` + components, see ingestion status, browse chunks, run a test search.
7. **Evals dashboard:** benchmark results table, ablation comparison charts.

### State and data flow

- `useRunStream(runId)` subscribes to SSE and pushes typed events into a Zustand store (`runStore`): `node_started`, `node_finished`, `token`, `file_updated`, `render_done`, `scores`, `question`, `approval_required`, `error`, `done`.
- TanStack Query for REST resources (runs list, design systems, eval results).
- Event types are generated from backend Pydantic models (OpenAPI → TypeScript) to keep them in sync.

---

## 11. Backend API

| Method & path | Purpose |
|---|---|
| `POST /api/runs` (multipart: image, options) | Start a run → `{run_id}` |
| `GET /api/runs/{id}/events` | SSE stream of agent events (supports reconnect via `Last-Event-ID`) |
| `GET /api/runs/{id}` | Run snapshot: state, iterations, best files |
| `POST /api/runs/{id}/answer` | Answer a clarification question (resumes the graph) |
| `POST /api/runs/{id}/refine` | `{region_bbox, feedback}` → resume at `patch` |
| `POST /api/runs/{id}/approve` | Approve/reject → finalize |
| `GET /api/runs/{id}/export` | Zip of the generated project |
| `POST /api/design-systems` | Upload a design system → ingestion job |
| `GET /api/design-systems/{id}` | Status + items |
| `POST /api/kb/search` | Debug/test RAG search |
| `POST /api/evals/run` / `GET /api/evals/{id}` | Run the benchmark / fetch results |

---

## 12. Data model (Postgres)

- `runs` (id, status, image_path, viewport, design_system_id, options, best_iteration, total_cost, created_at)
- `iterations` (id, run_id, index, files_json, screenshot_path, diff_path, pixel_score, ssim, critique_json, combined_score, created_at)
- `llm_calls` (id, run_id, node, model, input/output/cache tokens, cost_usd, latency_ms, stop_reason)
- `doc_chunks` (id, library, component, section, content, embedding vector, tsv tsvector, content_hash)
- `design_systems` / `design_system_items` (id, ds_id, kind, name, content, embedding, tsv)
- `generations` (id, run_id, image_embedding vector, analysis_embedding vector, code_json, score, approved_at)
- LangGraph checkpoint tables (managed by `langgraph-checkpoint-postgres`)

---

## 13. Evaluation

### Benchmark

40 screenshots across categories: landing pages, dashboards, forms, pricing pages, settings pages, mobile layouts, and dark themes. Use public templates you are licensed to use, or your own designs.

### Metrics per sample

- First-attempt score vs final score (pixel, SSIM, LLM critique, combined)
- Iterations to converge; success rate (≥ target)
- Build success rate; console error rate
- Accessibility (axe-core violations on the render)
- Cost per run and latency per run

### Ablations

These are the headline numbers for the resume and README:

| Config | Purpose |
|---|---|
| One-shot (no loop, no RAG) | Baseline |
| + loop (self-correction) | Value of agentic iteration |
| + RAG (component docs) | Value of retrieval |
| + RAG (past generations few-shot) | Value of the flywheel |
| Effort `medium` vs `high` | Cost/quality trade-off |

### Process

- The runner (`python -m evals.run --config ablation.yaml`) writes results to the DB.
- The evals dashboard shows a comparison.
- CI runs a **5-sample smoke eval** on PRs that touch prompts (only when an API key is present) and fails if the mean score drops by more than 0.05.

**As built (Phase 7):** 15 screens (not 40) in `data/benchmark/`, incl. a prompt-injection screen; runner `python -m app.evals.run` writes files to `data/evals/<id>/` (not the DB); the Evals page reads them via `/api/evals`. Metrics also cover token adherence and prompt-injection compliance. First ablation (Gemini flash-lite): all variants within noise of one-shot (≈90 %); results and caveats in `data/eval/benchmark_results.md`. Still open: repeats per cell, the Claude run, the CI smoke eval.

---

## 14. Observability

- Langfuse traces: one trace per run, one span per node, LLM generations with tokens and cost, and tool spans (render/diff timings).
- Structured JSON logs with `run_id`.
- A run detail page links to its Langfuse trace.

**As built (Phase 7):** self-hosted Langfuse v4 (`infra/langfuse`); trace id = run id, typed observations (agent / retriever / tool / evaluator / generation), similarity scores, eval id as session; prompt text only with `LANGFUSE_CAPTURE_CONTENT=true`. Spend: `list_cost_usd` per call, `/api/costs`, daily cap.

---

## 15. Security and safety

- Generated code **never runs in the main app origin**: the preview uses a sandboxed iframe without `allow-same-origin`.
- The render service sits in an isolated container with a network-blocking Playwright context, an import allow-list, and timeouts (build 10s, render 15s).
- Upload validation: type, size (≤ 10MB), dimensions; images are re-encoded via Pillow/sharp.
- Prompt-injection hardening: screenshot text is treated as data, and the system prompt says to ignore instructions inside the image. The benchmark includes 2 adversarial screenshots.
- API keys only in `.env` (git-ignored); `.env.example` is committed.
- Per-run cost cap and a global daily cap.

---

## 16. Cost and demo mode

The Claude API has no free tier. Everything else in the stack (Postgres, local embeddings, Playwright, Langfuse) is free, so LLM calls are the only real cost.

### Estimated cost per run (one screenshot, ~5 iterations)

| Model | Price (input/output per 1M tokens) | Approx. per run |
|---|---|---|
| Claude Opus 5.5 | $4 / $20 | $0.50–1.50 |
| Claude Sonnet 5.5 | $2 / $10 | $0.25–0.75 |
| Claude Haiku 5.5 | $0.10 / $0.50 | $0.02–0.05 |
| GPT-6.2 Sol (Phase 9) | $2 / $10 | ≈ Sonnet 5.5 |
| GPT-6.2 Astra | $8 / $40 | ≈ 2× Opus 5.5 |

These are estimates. Phase 1 logs real token usage per call, and this table gets replaced with measured numbers.

### Model per environment

| Environment | Model | Why |
|---|---|---|
| Development / debugging | `gemini-3.8-flash` on the Gemini **free tier** ($0, rate-limited; Google may use the content, so sample designs only), or `claude-haiku-5-5` | Free while building; Haiku is ~30× cheaper than Opus |
| Benchmark runs | `claude-opus-5-5` (+ Sonnet 5.5 as an ablation), via the **Batch API** (50% off) where calls are independent | Real quality numbers |
| Recording demos | `claude-opus-5-5` | Best-looking results |
| Visitor live runs | Visitor's own key and choice of model (BYOK, §7.5) | $0 to the owner |

### Replay mode (free public demo)

- **Record:** `python -m app.demo.record <run_id> --slug … --title …` copies a chosen finished run (events with timing, screenshots, diff images, code snapshots) into a bundle under `data/recordings/<slug>/`. *(As built: a CLI instead of `RECORD_RUNS=true`, so only curated runs on sample designs become public.)*
- **Replay:** with `APP_MODE=replay`, the visitor picks a recording from a gallery and `POST /api/recordings/{slug}/replay` streams its events back with their original timing, scaled by a speed setting (long waits capped). The UI is identical to a live run: steps panel, streaming code, timeline, scores.
- The demo ships 5–10 curated recordings (landing page, dashboard, pricing, form, mobile). A "Try live with your key" button switches to BYOK.
- No LLM calls and no API key are needed, so the public demo has no running cost and nothing to break.

### Budget controls

- Per-run caps on iterations and cost, a stagnation stop, and a global daily cap on server-key spend.
- Prompt caching of the stable prefix (system prompt + RAG context + original image).
- Benchmark size: 15–20 screenshots × 3 configurations by default.

### Estimated total project budget

| Activity | Cost |
|---|---|
| Development on Haiku 5.5 (~200 runs) | ~$5–10 |
| Benchmark (20 screens × 3 configs, Batch API) | ~$20–40 |
| Recording 5–10 demo runs on Opus 5.5 | ~$5–15 |
| **Total** | **~$30–65** |
| Public demo afterwards | $0 (replay + BYOK) |

---

## 17. Milestones

Each phase ends with something demoable.

| Phase | Scope | Acceptance criteria |
|---|---|---|
| **0. Setup** (0.5 day) | Monorepo, Docker Compose (Postgres+pgvector), FastAPI skeleton, Vite React skeleton, renderer skeleton, CI lint/test, `.env.example`, PROGRESS.md tracking | `docker compose up` starts everything (or each service runs locally); health checks pass |
| **1. One-shot generation** (2 days) | `LLMProvider` interface + Anthropic adapter + pricing/usage logging; upload → `analyze` + `generate` (no loop) → render service → preview iframe | Upload a screenshot and see the generated UI rendered in the app; per-call cost logged |
| **2. Diff and scoring** (1.5 days) | `/diff` endpoint, pixel + SSIM, heatmap; Overlay & Diff tabs in the UI | Score and heatmap shown for each render |
| **3. Agent loop** (3 days) | LangGraph graph: evaluate → critique → patch/repair → route; stop conditions; best-snapshot revert; SSE events; agent steps panel; iteration timeline | Score improves across iterations on 3 sample screenshots; the timeline shows each attempt |
| **4. RAG** (3 days) | pgvector schema, ingestion CLI for component docs, hybrid search + RRF + rerank, `retrieve` node, retrieved-context drawer | Generated code uses real component APIs; retrieval Recall@5 ≥ 0.8 on the labeled set |
| **5. Design systems + past generations** (2.5 days) | DS upload & ingestion, token mapping, CLIP image embeddings, similar-generation few-shot | Output uses the uploaded DS tokens; similar past runs appear in context |
| **6. HITL** (2 days) | Clarify interrupts, click-to-refine, approval → saves generation; Postgres checkpointer | A run can pause for a question, resume, and accept a region refinement |
| **7. Evals and observability** (2.5 days) | Benchmark set, runner, ablations, evals dashboard, Langfuse traces, cost tracking | Ablation table produced; traces visible |
| **8. Demo mode + BYOK** (2 days) | Run recorder, replay mode, curated recordings, "Try live with your key" flow, key redaction, rate limits | Public demo works with no server key; a visitor's key runs a live job and is never persisted |
| **9. OpenAI adapter** (1.5 days) | `openai_provider.py`, provider picker in BYOK dialog, provider ablation in the benchmark | Same run works on either provider; comparison table produced |
| **10. Polish and ship** (2 days) | Export (zip/StackBlitz), README with architecture diagram + results, 2–3 minute demo video, deploy (frontend on Vercel; backend + renderer on Railway/Fly) | Public demo link + repo ready for the resume |

**Total:** about 22–23 working days, or roughly 6–7 weeks part-time.

---

## 18. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Vision LLM is imprecise with exact pixel sizes | Combine deterministic measurement (color k-means, edge-based spacing estimates) with LLM analysis; allow Tailwind arbitrary values |
| Loop oscillation (fix A breaks B) | Region-scoped patches, best-snapshot revert, stagnation stop |
| Fonts/images cannot be recovered exactly | Font-matching heuristic to the closest system/Google font family (bundled locally); placeholders for images; the critique ignores image content |
| Pixel diff is too harsh for text anti-aliasing | Weight perceptual SSIM and the LLM critique higher than raw pixel match |
| Cost per run | Prompt caching of the stable prefix, effort tuning per node, budget caps, ablations to justify each LLM call |
| Responsiveness cannot be inferred from one screenshot | v1 targets the screenshot viewport; extension: ask for or generate mobile and desktop breakpoints |
| Untrusted generated code | Import allow-list, isolated render container, sandboxed iframe, no network |
| Visitor API keys leaking | In-memory only, header-based, redacting log filter, never stored in checkpoints or traces (§7.5) |
| Provider differences (OpenAI vs Claude) | Adapter translates features; benchmark per provider before claiming parity |

---

## 19. Extensions (post-v1)

- Figma frame import (Figma REST API) using real layer data as extra ground truth
- Multi-breakpoint generation (mobile, tablet, desktop)
- **OpenAPI → admin UI mode:** generate screens bound to a real API schema (strong FDE angle)
- Export as a PR to a GitHub repo
- Cheaper-model experiments for critique (measured against the benchmark before adopting)
- Gemini adapter
- MCP server exposing `design_to_code` as a tool for other agents and IDEs

---

## 20. Resume deliverables

- **Repo:** README with an architecture diagram, ablation results table, a "failure modes I handled" section, and a demo GIF.
- **Live demo** with sample screenshots preloaded.
- **Example bullet** (fill in real numbers after Phase 7):
  > Built a design-to-code agent (React, FastAPI, LangGraph, Claude Opus 5.5, pgvector) that converts UI screenshots into React/Tailwind components. It uses hybrid multimodal RAG over component docs, user design systems and past generations, and self-corrects through a render → visual-diff → critique → patch loop with human-in-the-loop review. It improved the combined similarity score from X to Y across a 40-screen benchmark in an average of Z iterations at $C per run.
- **Status after Phase 7:** X/Y/Z/C wait for the Claude run (the flash-lite ablation showed no loop gain beyond noise at a 0.90 target, so it isn't a headline). Bullet that is true today:
  > … evaluated with a 15-screen benchmark and 4-way ablation harness (paired deltas, axe-core accessibility, design-token adherence, prompt-injection checks) traced in self-hosted Langfuse; 60/60 benchmark runs rendered, 0 prompt injections followed, ~$0.03 per run at list price on Gemini flash-lite.

---

## 21. Open questions

1. ~~Embeddings provider~~ **Decided:** local bge/CLIP by default (free), with Voyage/OpenAI as optional adapters.
2. **Component library:** shadcn/ui as the default knowledge base? (Assumed yes.)
3. **Deployment target:** Is Vercel + Railway/Fly acceptable, or do you prefer a single VPS with Docker Compose?
4. ~~Budget~~ **Decided:** ~$30–65 total (§16); development on Haiku 5.5; public demo via replay + BYOK.
5. **Docker:** not installed on the development machine yet. Install Docker Desktop (or OrbStack) before Phase 1 needs Postgres; until then each service runs locally without Docker.
