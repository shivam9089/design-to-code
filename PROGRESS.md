# Progress Tracker

> **Resume point.** If a session is lost, read this file first, then `PLAN.md`.
> Update it at the end of every work session and every completed phase.

## Current status

- **Current phase:** Phase 10 🟡 in progress: export, README and a free static demo site (GitHub Pages) done; enabling Pages on the repo (user) and the demo video remain; a live server deploy is optional. Phase 9 is built and tested with fakes, not run live (no OpenAI key).
- **Next step:** see "Next up" below
- **Blockers:**
  - None for local work. OrbStack installed 2026-12-03 (Docker 29.8.2, Compose 5.5.0); pgvector 0.8.7 is enabled in the `d2c` database.
  - No `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`: needed for the Claude/GPT live checks, the provider comparison (`providers.yaml`) and Opus demo recordings.

## Phase checklist

| Phase | Status |
|---|---|
| 0. Setup | ✅ done |
| 1. One-shot generation (+ LLM provider interface) | ✅ done (live on Gemini; Claude adapter not yet run live) |
| 2. Diff and scoring | ✅ done |
| 3. Agent loop (LangGraph) | ✅ done |
| 4. RAG (component docs) | ✅ done |
| 5. Design systems + past generations | ✅ done |
| 6. Human-in-the-loop | ✅ done |
| 7. Evals and observability | ✅ done (ablation on Gemini flash-lite; Claude run pending a key) |
| 8. Demo mode (replay) + BYOK | ✅ done |
| 9. OpenAI adapter | 🟡 built, tested with fakes; live run + comparison table need OpenAI/Anthropic keys |
| 10. Polish and ship | 🟡 export, README, static Pages demo done; demo video to do |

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
- [x] Verify `docker compose up --build` (2026-12-03: all 4 services healthy)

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
- [x] Live run on Gemini free tier: `pricing.png` → build OK, render OK, no console errors, $0, ~116 s. `gemini-3.8-flash` returned 503 "high demand", so `gemini-3.5-flash-lite` handled both calls via the new fallback.
- [x] Gemini resilience: both SDK error families mapped (503 → `LLMUnavailableError`), SDK retries capped at 2, fallback models (`GEMINI_FALLBACK_MODELS`, only before any output streams), 5-minute cooldown for a failing model (13 Gemini tests)
- [ ] Live run with Claude (later, when there is an Anthropic key)

**First live result vs original:** layout, all text, colors, icons and the featured card match. Differences: cards wider/taller (the original uses a ~1040 px container), page background white instead of slate-50, nav "Pricing" bold. These are what the Phase 2 diff and the Phase 3 loop should catch.

### Phase 2 tasks

- [x] Renderer `POST /diff` (`renderer/src/diff.ts`): sharp decode + flatten, render fitted to the original (scale width, crop/pad height, reported as `size_mismatch`), pixelmatch pixel score + heatmap (red = render darker, blue = render lighter, yellow = anti-aliasing), Gaussian SSIM on downscaled grayscale, worst regions from a 16-column grid (seeded at the worst cell, max 3×3 cells per region, top 8). `npm run diff -- a.png b.png [heatmap.png]`. 18 renderer tests.
- [x] Backend: `RendererClient.diff`, `app/agent/scoring.py` (combined score; without the critique, SSIM 2/3 + pixel 1/3), new `evaluate` step after render, `scored` event, `score.json` + `diff.png` per run, `RunRecord.score`, snapshot includes `score`. A diff failure keeps the render (`completed_with_errors`). 47 backend tests.
- [x] Frontend: **Overlay** tab (swipe or fade between original and render), **Diff** tab (score cards, heatmap with numbered region boxes, region table with hover highlight), score in the steps panel and the tab label. 11 frontend tests.
- [x] End-to-end check in Chrome (real renderer + backend replaying the Gemini run's code): Diff tab shows 78% (SSIM 0.73, pixels 89%); regions point at the card bottoms/buttons and the headline.

**Live Gemini result scored:** 78% combined. Region boxes can overlap where a group isn't rectangular; fine for now, revisit if the critique step gets confused.

### Phase 3 tasks

- [x] LangGraph graph (`backend/app/agent/graph.py`): analyze → generate → render → (repair ≤ 2 per iteration) → evaluate → decide → patch → … → finalize
- [x] evaluate = pixel diff + SSIM + **LLM visual critique** (`Critique` schema: similarity + ranked issues with region, observed/expected, concrete fix); combined score 0.4 SSIM + 0.2 pixel + 0.4 critique
- [x] decide: best-snapshot tracking, **regression revert**, stop on target (0.90) / max iterations (4) / stagnation (< 0.01 gain twice) / no untried issues / time / 85 % of cost cap
- [x] patch: search/replace edits (`CodeEdits`) for the top 3 untried issues of the best iteration, original + best render as images; failed fixes are listed as "did not help"; `app/agent/edits.py` applies edits (exact, then whitespace-tolerant, never ambiguous)
- [x] repair: build or runtime errors → edits; gives up when no edit applies
- [x] Per-iteration artifacts `data/runs/<id>/iterations/<n>/` (files, render, html, diff, score) served at `/api/runs/{id}/assets/iterations/<n>/…`; top level = latest while running, best when done
- [x] Failure mid-loop keeps the best version (`completed_with_errors`)
- [x] Checkpointer (`app/agent/checkpoint.py`): `CHECKPOINTER=auto|postgres|memory`; auto uses Postgres when reachable; compose forces `postgres`; thread id = run id; `/api/health` reports it
- [x] Settings: `MAX_ITERATIONS`, `TARGET_SCORE`, `MAX_RUN_SECONDS`, `CHECKPOINTER`; compose reads `POSTGRES_PASSWORD` from `.env`
- [x] Gemini: in-stream "high demand" errors now map to `LLMUnavailableError` (fallback works for them); when every model is busy, wait 20 s and retry once
- [x] UI: iteration timeline (score, decision chip, targeted issues, per-step status/time/cost), click to view any iteration in Preview/Overlay/Diff/Code, Diff tab lists critique issues and highlights their region on hover
- [x] Tests: 65 backend (+1 Postgres test skipped without a database), 12 frontend
- [x] Live run on Gemini free tier (`pricing.png`, run `9977907a…`): 3 iterations in 2.8 min, $0. Scores 85.0 % → 85.6 % (improved) → 85.0 % (regressed, reverted); stopped on "no real improvement"; best = iteration 1. A first attempt failed because both free models were overloaded, which led to the in-stream error mapping + busy retry.
- [x] UI checked in Chrome with a scripted backend: timeline, "no change" iteration, stop reason, Diff tab critique list; no console errors
- [x] Verify the Postgres checkpointer test and `docker compose up` (2026-12-03: 66 backend tests pass, none skipped; a containerized live run wrote 12 checkpoints to Postgres)
- [ ] Resume interrupted runs after a backend restart (needs Postgres; planned with HITL in Phase 6)
- [ ] Benchmark "score improves across iterations on 3 sample screenshots" (only 1 sample design so far; more samples come with the Phase 7 benchmark)

**Live loop observations (flash-lite):** the critique is generous (0.95–0.98 while SSIM is ~0.73) and missed the biggest problem (cards too wide, ~1040 px container). Because the critique is 40 % of the score, this flattens the curve. To revisit in Phase 7 (benchmark + prompt tuning): ask the critique to measure container widths and element positions explicitly, and compare against Claude.

### Phase 4 tasks

- [x] Renderer: 31 shadcn/ui components vendored into `renderer/ui/` (MIT) + neutral theme (`ui/theme.css`); generated code may import `@/components/ui/<name>`, `@/lib/utils`, `lucide-react` (renderer 0.4.0). Unknown UI imports fail with the list of available components. Transitions/animations disabled in renders (a screenshot caught colors mid-fade).
- [x] `npm run vendor-ui`: fetches from the shadcn registry, writes the components and the knowledge base (`data/kb/shadcn/*.md`: visual description, usage/props, full source, up to 4 examples; `data/kb/lucide/icons.json`: 2,177 icons + tags)
- [x] pgvector schema `doc_chunks` (vector(384) HNSW + generated weighted `tsvector` GIN + library filter); idempotent ingestion CLI (content hash + model; stale chunks deleted; `--only`, `--rebuild`): 2,316 chunks in 74 s, re-run 0 s
- [x] Hybrid search: pgvector cosine top 20 + full-text (OR query, `ts_rank`) top 20 → RRF (k=60) → cross-encoder rerank of the fused top 20
- [x] Local models via fastembed/ONNX (no PyTorch): `bge-small-en-v1.5` + `ms-marco-MiniLM-L-6-v2`, ~150 MB in `data/models/`, warmed up in the background at startup
- [x] `retrieve` node (analyze → retrieve → generate): queries = component names + icon descriptions from the analysis; context = catalog + icon matches + per-component usage/source/example within 24k chars; saved as `retrieved.json` + `retrieved` event. Prompts v2 (analyze lists icons; generate/patch get docs + UI import rules). No knowledge base → v1 plain-Tailwind rules (`RAG=auto|on|off`).
- [x] Retrieval eval (`python -m app.rag.evaluate`, 52 labelled queries): **Recall@5 0.96, MRR 0.90** with rerank (vector 0.90/0.81, keyword 0.85/0.79, hybrid 0.96/0.88). shadcn 1.00/0.99, icons 0.89/0.75. Target was ≥ 0.80. Report: `data/eval/retrieval_results.md`.
- [x] UI: "Retrieving component docs" step; Context tab (chosen components and icons, every query's hits with vector/keyword/fused ranks and scores, the prompt context); `#run/<id>` links open any past run
- [x] Tests: 89 backend (RAG store/search tests run in a throwaway Postgres schema with fake embeddings), 23 renderer, 14 frontend
- [x] Live run (Gemini free, `pricing.png`, run `0336edc5…`): retrieve 1.6 s, picked badge/button/card (+ near misses checkbox, pagination) and Check icons; generated code imports `Button` and `Check` and built first time. Score 86.6 % (plain-Tailwind container run: 86.5 %): no measurable score change on this one simple sample; the RAG on/off ablation belongs to the Phase 7 benchmark.
- [x] Docker: images rebuilt; container renderer renders shadcn components, container backend loads models and searches (`docker compose exec backend python -m app.rag.ingest`)

**Reranker calibration (to revisit in Phase 7):** ms-marco logits for short visual phrases vs component docs do not separate well: "Starter Card" → card scores −5.8 (correct) while "footer links" → card scores −2.2 (wrong). The cut-off is permissive (−5) and the prompt says retrieved docs may be near misses. Options: a reranker trained for this kind of matching (bge-reranker-base, 1 GB), or let the analysis map components to the catalog. Reranker input is cut to 600 chars: same quality as 1,500 at a third of the latency (157 ms vs 513 ms per query).

**Deployment notes:** the backend image is 1.16 GB (onnxruntime), and models download to `DATA_DIR/models` on first start, so a deployment needs a persistent volume or a build step that bakes them in. Ingestion must run once per database.

### Phase 5 tasks

- [x] Renderer 0.5.0: `/render` takes optional `theme_css` (inlined after the base theme, so it overrides it); rejects `<`, `>`, backslashes, `@import`, `url()`
- [x] `app/designsys/`: `tokens.json` parser (nested groups or W3C `$value` leaves; color/font/radius/text/shadow + `semantic` shadcn overrides with token references; strict value validation) → Tailwind `@theme` + `:root` CSS; CSS color parsing (hex/rgb/hsl/oklch) + CIEDE2000; component upload checks (names, size, import allow-list, exports, `/** */` description, `…Props`)
- [x] Storage: `design_systems` table (tokens + files as JSONB); components and token groups indexed in `doc_chunks` under library `ds:<id>` (same hybrid search; KB re-ingest never touches them; `--rebuild` re-indexes them)
- [x] `extract_tokens` node (analyze → extract_tokens → retrieve), no LLM: exact-color histogram of the screenshot (NEAREST downscale, near-duplicates < 1 ΔE merged), analysis estimates snapped to measured colors (< 6 ΔE), each color mapped to the nearest token (exact ≤ 5 ΔE; close ≤ 15 ΔE with similar chroma; else "no token"). Saved as `tokens.json` + `tokens` event.
- [x] Runs take `design_system_id`: every render gets the theme CSS and the components mounted at `./ds/<File>`; prompts v3 (generate/patch) add the token summary + color mapping, a design-system styling rule, every DS component's usage/props, and DS components found by retrieval (preferred over shadcn within 2 rerank logits)
- [x] Token adherence: every color utility in the code classified as token / theme variable / arbitrary / stock Tailwind → `token_usage` in each score
- [x] Past generations: `generations` table (CLIP `Qdrant/clip-ViT-B-32-vision` image embedding 512-d + bge text embedding of the analysis, final code, score). "Save as example" (`POST /api/runs/{id}/example`); retrieve adds the top 2 with score ≥ 0.85 and similarity ≥ 0.85 (0.7 × image + 0.3 × text) as few-shot code. Works without the component KB too.
- [x] API: `/api/design-systems` (upload multipart, list, get, delete, `samples` + one-click install), `/api/kb/search` (test search over any library), `/api/examples` (list, delete); health reports `design_systems` and `examples`
- [x] Startup refactor: `open_knowledge()` opens one pool, embedder and reranker for RAG, design systems and examples, with a status for each
- [x] UI: Library page (design systems: upload, swatches, theme overrides, fonts/radii/shadows, component sources, test search, delete; saved examples grid), design-system picker on upload, "Measure colors / Mapping colors to … tokens" step, Context tab with the color → token table + token use + similar past runs (thumbnail, similarity, link), "Save as example" button
- [x] Sample design system `data/design-systems/acme` (35 tokens, PlanCard/Pill/StatCard) + format docs (`README.md`), sample design `data/samples/acme-dashboard.{tsx,png}`
- [x] Tests: 139 backend (+50: tokens, colors, palette, mapping, components, adherence, DS store/search/API, retrieval with a DS, examples store/API, agent loop with DS and examples), 25 renderer, 20 frontend

**Live results (Gemini free tier, $0):**

| Run | Setup | Score | Token use | Notes |
|---|---|---|---|---|
| `0f469a5b…` | acme-dashboard + Acme DS (first version of the step) | 93 % | 65 % | quantized palette blurred colors (#0d9488 → #2b857c); 9/12 colors mapped |
| `ca99567a…` | same, after the fixes below | 91 % | **96 %** | 11/12 colors mapped; 71 token classes, 1 arbitrary (red, not in the DS) |
| `745a154d…` | indigo variant of the same layout, no DS, after saving `ca99567a` | 93 % | – | retrieved `ca99567a` as an example (similarity 0.958: image 0.975, text 0.918) |

All three reached the 90 % target on the first version. Score differences of a few points between single runs are within noise; the proper comparison is the Phase 7 ablation (DS on/off, examples on/off).

**Fixes from the live runs:** median-cut quantization averaged colors, so the palette now uses an exact-color histogram; "close" widened to 15 ΔE (vision estimates are ~10 ΔE off) but only between colors of similar chroma (a cream badge was mapped to a grey); DS components listed in full in the prompt.

**CLIP calibration** (`Qdrant/clip-ViT-B-32-vision`, 1280×800 screenshots): same layout with different colors/text 0.975–0.985; different page types 0.58–0.79 (dashboard vs pricing 0.78, landing vs pricing 0.58). Combined threshold 0.85; pricing vs the saved dashboard scores 0.789 → correctly not used.

**Known limits:** matching short phrases ("metric card") to DS components fails with the local models: the reranker scored StatCard below PlanCard, and vector cosine does not separate either ("status badge" → StatCard 0.665 vs "Brand Logo" → Pill 0.683). Hence every DS component's usage goes into the prompt and the generating model picks. In the live run it still preferred shadcn `Badge` styled with tokens over the DS `Pill`. Colors of very small elements (sidebar active text) are below the measured palette's 0.1 % floor and stay vision estimates. Web fonts in tokens don't load (no network in the sandbox).

### Phase 6 tasks

- [x] Analysis v3 asks multiple-choice `questions` (options, default, impact, region) about ambiguities that would change the build
- [x] `clarify` node (interactive runs): LangGraph `interrupt()` with the high-impact questions (≤ 3); answers (or defaults) → `clarifications.json` and prompts v4 (generate/patch)
- [x] `review` node after finalize: interrupt → approve (saves the run as an example via the same `save_run` as the button), done, or refine (region + feedback → a region-scoped `patch` with close-ups of the region in the original and the render, then back to review). A refinement is kept even when it lowers the score; a broken one is reverted.
- [x] Pipeline: a paused run is `awaiting_user` with `pending` in the record + an `awaiting_user` event; resume with `Command(resume=…)`; active time excludes waiting; cost carries over
- [x] API: `interactive` form field; `POST /runs/{id}/answer`, `/refine`, `/approve` (409 unless the run waits for that; one resume at a time)
- [x] `app/runs/launcher.py`: one place builds a run's context for start / resume / restart; `recover_runs()` at startup continues runs a restart cut off (Postgres checkpoints), keeps paused ones waiting, and closes them with in-memory checkpoints
- [x] Event bus: keeps numbering from the events on disk after a restart; streams of paused runs stay open
- [x] UI: "Ask me and let me review" option (on by default); questions panel (region thumbnail, options, "Other", use suggestions); review bar (Approve and save / Refine a region / Done); drag-to-select region on the preview + feedback; "Refine" iterations and "your refinement" decisions in the timeline; paused state in the agent panel
- [x] Tests: 150 backend (+11: pause/answer/defaults, approve/done, refine keeps the user's version, endpoint state checks, restart continue/close, event numbering), 25 renderer, 28 frontend (+8)

**Live (Docker, Postgres checkpointer, Gemini free tier, $0):**
- Restart mid-run: `docker compose restart backend` while `generate` was running → startup log "continued: 1", the run resumed at `generate` (analysis not repeated) and finished at 89 %; 64 events, numbering unbroken.
- Review + refine (pricing.png, interactive): no questions (clear design) → review at 86 % → dragged a box on the headline, "Make the headline teal" → only the headline changed; kept as best at 85 % (user wins over score) → Approve and save → saved as an example. Active time 200 s (waiting excluded).
- Clarify (synthetic billing page with an open dropdown): analysis asked "Should the payment method dropdown be open by default?" → answered "closed" → rendered closed, 90 %.
- Paused across a restart: run waiting at clarify, backend restarted → "waiting: 1" → answered after the restart → reached review at 92 %.

**Bug found in Chrome:** the drag layer sat under the preview iframe (the iframe's CSS transform creates a stacking context), so selections did nothing; fixed with `z-10`.

**Known limits:** time spent in a step that a restart interrupts isn't counted in `active_seconds`; the step re-runs (one repeated LLM call). Starting a new run while one is paused is allowed and leaves the paused one waiting.

### Phase 7 tasks

- [x] Benchmark: 15 screens in `data/benchmark/` (TSX sources + rendered PNGs, 12 categories incl. 2 mobile, dark, 2 on the acme design system, 1 prompt-injection screen with forbidden-pattern regexes); `benchmark.yaml` + configs `ablation`, `smoke`, `prompts`, `effort`
- [x] Runner `app/evals/` (`python -m app.evals.run`): sample × variant, non-interactive, each run a normal run tagged `RunRecord.eval`; resume + `--retry-failed`; stops on 3 rate-limit/outage failures in a row, the eval's cost cap or the daily cap; SIGTERM saves it as "stopped"; results in `data/evals/<id>/` (`eval.json`, `results.jsonl`, `report.md`)
- [x] Variant knobs on the agent: `max_iterations`, `max_repairs`, rag, examples, design system, prompt versions, effort, model; example retrieval skips near-identical screenshots (CLIP sim > 0.995) so the benchmark can't copy its own answer
- [x] Metrics: first/final score, gain, SSIM, critique, target reached, iterations, repairs, build/render OK, axe-core violations (renderer 0.6.0, `a11y: true`), token adherence, prompt-injection followed, cost + list cost, tokens, calls, time; report with paired deltas (wins/ties/losses) and per-category/per-sample tables
- [x] Evals page (`#evals`): score chart (first tick + target line), ablation table with Δ vs baseline, sample × variant matrix linking to runs, spend panel (daily list cost, by model, by step); run pages link to their benchmark and Langfuse trace
- [x] Langfuse v4 self-hosted (`infra/langfuse`, `make langfuse-up`): trace id = run id, span per step, generation per LLM call (`TracingProvider`), scores `similarity`/`first_similarity`; text only with `LANGFUSE_CAPTURE_CONTENT=true`, never images or keys; a tracing failure never breaks a run
- [x] Cost tracking: `list_cost_usd` on every call (paid price even on the free tier), `/api/costs` (daily, by model/step/kind), daily cap `MAX_DAILY_COST_USD` (API returns 429)
- [x] Robustness found by the eval: Gemini busy retries with growing delay; structured calls retry after partial output; `generate` restarts a stream that failed mid-way (`code_delta` reset); 5-minute idle timeout on Gemini streams (one stalled 11 h); diff regions become issues when the critique finds none below target; restart recovery leaves eval runs to the eval CLI
- [x] Tests: 174 backend, 26 renderer, 30 frontend

**Ablation (gemini-3.5-flash-lite, 15 screens × 4 variants, $0 billed / $1.81 list):** full write-up in `data/eval/benchmark_results.md`.

| Variant | First | Final | Paired Δ vs one-shot (W/T/L) | Iterations | List cost / run |
|---|---|---|---|---|---|
| One-shot | 90.2 % | 90.2 % | baseline | 1.0 | $0.026 |
| + loop | 89.9 % | 90.4 % | +0.3 pts (7/4/4) | 1.5 | $0.032 |
| + RAG | 89.8 % | 90.0 % | −0.1 pts (6/5/4) | 1.5 | $0.033 |
| + examples (full) | 89.7 % | 89.7 % | −0.5 pts (4/7/4) | 1.4 | $0.031 |

Honest reading: on this model and a 0.90 target, nothing beats one-shot beyond noise. One-shot reaches the target on 11/15 screens, so the loop runs on only 15 of 45 runs; run-to-run noise on the first attempt is ~3 pts (same prompt). The loop helps on the hard screens (blog +3.2, signup-mobile +3.0, orders-table +2.1) and recovered dark-analytics from 76 → 84 %. Prompt injection followed in 0/4 runs. All 60 renders built.

**Known limits:** one run per cell (no repeats yet); Claude not benchmarked (no key); `sessionId` isn't set on child observations in Langfuse; the `document-title` axe failure in these results came from the renderer shell (fixed after the run); the CI smoke eval (§13) isn't wired up (needs a key in CI).

### Phase 8 tasks

- [x] Recordings (`app/demo/recordings.py`, CLI `python -m app.demo.record`): a trimmed copy of a finished run in `data/recordings/<slug>/` (events with timestamps, original/reference, per-iteration render/diff, analysis/files/score). Strips LLM call logs, eval tags, trace links, request ids and HITL pauses; refuses BYOK runs and replays. Committed (gitignore updated).
- [x] 7 recordings from the Phase 7 ablation (benchmark designs, Gemini flash-lite): dark analytics (76 → 84 %, 4 iterations), pricing (3), SaaS landing, kanban, acme design-system dashboard, mobile sign-up, prompt injection. 9.1 MB.
- [x] Replay (`app/demo/replay.py`): `POST /api/recordings/{slug}/replay` creates a run with `replay_of`; recorded events re-published through the event bus with the original gaps ÷ speed (2×), each capped at 1.5 s; assets served from the recording (the replay folder holds only `run.json` + `events.jsonl`). Old replays pruned after 24 h; a restart closes running replays; replays excluded from spend.
- [x] `APP_MODE=replay`: server-key runs refused (409); `GET /api/demo` tells the UI what's available (live / BYOK + models / recordings / caps)
- [x] BYOK: `X-Provider-Key` header + `provider`/`model` form fields, models from `BYOK_MODELS` (Opus/Sonnet/Haiku 5.5, Gemini 3.8 Flash / 3.5 Flash-Lite); key checked first with a free call (`check_key`: Anthropic `models.retrieve`, Gemini `models.get`) → 401/429 before anything is created. The key lives only in the run task's provider; a paused BYOK run resumes only with the key sent again; a restart closes running BYOK runs. BYOK runs: no few-shot examples in or out, Langfuse without content, not counted in the owner's daily cap, Gemini costed at paid list price so the per-run cap protects the visitor.
- [x] Abuse limits: per-IP sliding window for runs (10/h) and replays (60/h), max 3 concurrent live runs; client IP via `X-Forwarded-For` from nginx, trusted only from private networks (`FORWARDED_ALLOW_IPS`, `--proxy-headers`)
- [x] `app/core/redact.py`: log filter on every handler (root + uvicorn) redacting Anthropic/OpenAI/Google key patterns and `x-provider-key` values in messages and tracebacks
- [x] UI: recordings gallery on the empty workspace ("Watch the agent work"); replay banner (title, date, model, speed, "Watch another"); "Try live with your key" dialog (provider, model, password field, "remember for this tab" = sessionStorage, never localStorage), masked key + Change/Forget; upload hidden until a key is set in replay mode; "Save as example" hidden for replays and BYOK runs
- [x] `docker-compose.demo.yml` / `make demo-up`: replay mode + BYOK with server keys blanked
- [x] Tests: 187 backend (+13), 26 renderer, 35 frontend (+5)

**Live (Docker, `make demo-up`):** `/api/demo` → replay, BYOK, 7 recordings. No key → 409; made-up Anthropic and Gemini keys → 401 "key was rejected" (nothing created); unsupported provider → 400; logs show the visitor's address through nginx and no key text. Chrome: gallery → dark-analytics replay played all 4 iterations in ~40 s to 84 % with diff heatmaps from the recording, no console errors; key dialog → masked `sk-ant-…0000`, upload appears; Forget clears it. A real BYOK run (the Gemini key from `.env` sent as the header, signup-mobile sample, gemini-3.5-flash-lite) succeeded at 87.4 % in 3 iterations; the key appears in 0 run files and 0 log lines, `byok: true`, not saved as an example, costs listed under "byok" and $0 counted toward the daily cap.

**Known limits:** rate limits are in memory (one process; several replicas need Redis). Recordings come from Gemini flash-lite until a Claude key is available (re-record with Opus for the public demo). The design-system list is visible to visitors. Visitors' screenshots are kept in `data/runs/` like any run (needs a retention policy before a public deploy). A deployed image needs `data/recordings/` copied in (Compose mounts `./data`).

### Phase 9 tasks

- [x] `app/llm/openai_provider.py` (openai SDK 3.65, Responses API): `responses.stream`, structured outputs via `text_format=<pydantic model>` (all agent schemas pass the SDK's strict-schema conversion), text deltas streamed to the UI, screenshots as `input_image` data URLs (`detail: high`), `reasoning.effort` passed through (GPT-6 accepts low…max, our scale), `store: false`. Usage: cached input split out, reasoning tokens inside output. Refusal items / content filter → refusal; `max_output_tokens` → truncated; 5xx, timeouts, stream errors → unavailable; 429 `insufficient_quota` → key problem (no credit), other 429 → rate limit. Read timeout 300 s, so a silent stream can't hang a run.
- [x] Models and prices (developers.openai.com pricing, 2026-12-05): `gpt-6.2-sol` default ($2 / $10, cached $0.10), `gpt-6.2-astra` ($8 / $40), `gpt-6.1-terra` ($1 / $5), `gpt-6-luna` ($0.10 / $0.50)
- [x] `check_key()` via `models.retrieve`; BYOK: OpenAI in `BYOK_MODELS` and the "Try live" dialog
- [x] Evals: variants take `provider` + `model`; the runner checks each provider's key up front; the report lists models per variant. `data/benchmark/configs/providers.yaml`: Opus 5.5, Sonnet 5.5, GPT-6.2 Sol, GPT-6.2 Astra, Gemini 3.8 Flash.
- [x] Tests: 197 backend (+10 `test_openai.py`), 26 renderer, 35 frontend

**Not done (needs keys):** a live OpenAI run (the acceptance criterion "same run works on either provider") and the comparison table. Untested live: whether every GPT-6 model accepts `reasoning.effort` = `max` and strict structured outputs as documented, and the real cache-hit rate.

### Phase 10 tasks

- [x] Export: renderer `POST /export` (0.7.0) builds a standalone Vite 8 + React 19 + Tailwind v4 project from the generated files: one esbuild pass with the metafile picks only the vendored shadcn/ui files and npm packages the code uses (versions from the renderer's package.json); theme CSS + design-system tokens in `src/index.css`, DS components in `src/ds/`. Same import policy as rendering (422 on violations).
- [x] Backend `GET /api/runs/{id}/export` → zip named after the run (recording title for replays), `?format=json`; 409 while running; DS files/tokens added when the run used one. UI: "Download code (.zip)" after a run finishes.
- [x] README rewritten: diagrams (Mermaid), results tables, failure modes, quick start, providers/cost
- [x] Free deploy: static replay site on GitHub Pages. `npm run build:static` builds the frontend with `VITE_STATIC=true`; `src/static/staticApi.ts` answers /api from site files (recordings list, eval snapshot) and replaces EventSource with an in-browser player (recorded gaps ÷ 2, capped at 1.5 s). Replay run ids encode the slug (reload-safe); a recording's source run id (eval matrix links) plays that recording; other runs show "not part of the static demo". Library/status/export/upload hidden. Workflow `.github/workflows/pages.yml` (checkout v7, setup-node v7, configure-pages v6, upload-pages-artifact v5, deploy-pages v5). Eval snapshot: `python -m app.demo.static_site` → `frontend/static-data/` (committed, 18 KB). Site ≈ 9.5 MB. Verified in Chrome under a `/design-to-code-agent/` sub-path: gallery, replay with streaming code / preview / diff, Evals page, unknown and source run links; no console errors. Normal build carries no static code.
- [ ] Enable Pages: repo Settings → Pages → Source "GitHub Actions" (user)
- [ ] Optional live server: Oracle Always Free VM (2 OCPU / 12 GB Arm) with `docker-compose.demo.yml`, or Cloudflare Tunnel from the Mac
- [ ] 2–3 minute demo video (user records; replay mode makes it reproducible)
- [x] Tests: 201 backend (+4), 29 renderer (+3), 39 frontend (+4)

**Live:** replayed the acme design-system dashboard, downloaded the zip (button + 3 DS components + tokens, 8.8 KB), `npm install && npm run build` succeeded (118 packages, Vite 8), token utilities (`bg-sand-50`, `text-ink-900`) present in the CSS, and `vite preview` in Chrome looked like the original screenshot.

**Not done:** "Open in StackBlitz": its POST API documents only typescript / angular-cli / create-react-app / javascript templates, none for a Vite project, so it was left out rather than guessed.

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
| 2026-12-02 | Phase 2: SSIM is implemented in `renderer/src/diff.ts` (Gaussian window, per-pixel map) instead of `ssim.js`, because the per-pixel map is needed for per-region scores. |
| 2026-12-02 | Deployment target: **decide later** (Phase 10). Keep everything container-ready and portable. Renderer needs Chromium (no serverless). |
| 2026-12-02 | Local Docker: user installs **OrbStack**. Until then the checkpointer falls back to memory (`CHECKPOINTER=auto`). |
| 2026-12-02 | Phase 3: patch = structured search/replace edits (not a full rewrite); 3 issues per patch; a failed patch marks its issues as tried. Graph state holds only plain data; images live in the run folder. |
| 2026-12-03 | Phase 4: RAG corpus = shadcn/ui components **vendored into the renderer** (so retrieved APIs actually render) + lucide icon index. Docs generated from the same source by `npm run vendor-ui`. |
| 2026-12-03 | Embeddings + reranker run locally with fastembed (ONNX, CPU), not PyTorch or an API: free, private, smaller image. Behind `Embedder`/`Reranker` interfaces so they can be swapped. |
| 2026-12-03 | Prompt versions bumped to v2 for analyze/generate/patch; v1 kept as the plain-Tailwind baseline for the RAG ablation. |
| 2026-12-04 | Phase 5: design-system chunks live in `doc_chunks` (library `ds:<id>`) instead of a separate table, so one hybrid search covers shadcn and the DS; DS records (tokens, files) in `design_systems`. |
| 2026-12-04 | Token mapping is deterministic (pixel histogram + CIEDE2000), not an LLM call: free, exact, testable. |
| 2026-12-04 | Past generations are saved explicitly ("Save as example") until Phase 6 approval does it; only examples with score ≥ 0.85 are used. |
| 2026-12-04 | Prompts v3 for generate/patch (tokens, examples, DS styling rule); v2 kept for ablations. |
| 2026-12-04 | Phase 6: HITL is per run (`interactive`), on by default in the UI and off in the API, so scripted runs and the Phase 7 benchmark never wait. |
| 2026-12-04 | A user refinement overrides the score-based regression guard: the user's version is kept if it renders. |
| 2026-12-04 | Clarify questions come from the analysis call itself (structured `questions`), not an extra LLM call. |
| 2026-12-04 | Phase 7: eval results are files (`data/evals/<id>/`, gitignored) rather than DB tables, matching runs; headline results copied to `data/eval/benchmark_results.md`. |
| 2026-12-04 | Langfuse self-hosted v4 (separate compose project in `infra/langfuse`, only the web UI on 127.0.0.1:3000) rather than Langfuse Cloud, so prompts never leave the machine. |
| 2026-12-04 | Evals pin `gemini-3.5-flash-lite` with no fallback model: the free-tier default (3.8-flash) took 5 min per analyze and fell back mid-run, which mixes models inside one result. |
| 2026-12-05 | A benchmark run that fails counts as score 0 in the final-score mean; failures from provider outages are re-run with `--retry-failed` before reporting. |
| 2026-12-05 | Phase 8: recordings are made deliberately with a CLI from chosen runs, not by a `RECORD_RUNS` switch: run folders are already complete, and curation keeps private or failed runs out of a public demo. `RECORD_RUNS` removed. |
| 2026-12-05 | A replay is a normal run record (`replay_of`) fed by a timed re-publish of the recorded events, so the UI has no replay-specific code paths besides a banner; assets come from the recording, nothing is copied. |
| 2026-12-05 | BYOK keys are not kept while a run waits for the user; the browser re-sends the key on resume. Keys are never stored server-side, even in memory beyond the active task. |
| 2026-12-05 | Visitors may pick Gemini too (not just Anthropic), since the adapter exists; OpenAI joins in Phase 9. |
| 2026-12-05 | Free deploy = static replay site on GitHub Pages: free tiers that fit the full stack (Chromium + local models) were unreliable in 2026 (HF Spaces free CPU reportedly restricted, Oracle A1 halved). A live server stays optional. |
| 2026-12-05 | Phase 9: OpenAI default `gpt-6.2-sol` (balanced, priced like Sonnet 5.5) rather than the flagship Astra (2× Opus prices); Astra is a BYOK and benchmark option. Structured outputs through the SDK's `text_format` parsing instead of a hand-built strict schema. No explicit prompt-cache breakpoints (automatic caching), since they can't be checked without a key. |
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

- `.env` created by the user with a Gemini key (free tier). First live run succeeded after adding fallback handling for 503 "high demand" errors.

- Phase 2 built: `/diff`, scoring, evaluate step, Overlay and Diff tabs (76 tests total: 47 backend, 18 renderer, 11 frontend).

### 2026-12-02: Session 1 (continued, Phase 3)
- Asked the user: deployment target → decide later; local Docker → user installs OrbStack.
- Built the LangGraph loop, checkpointer selection, per-iteration artifacts, iteration timeline UI.
- Live Gemini run: loop works end to end (see Phase 3 notes). Tests: 65 backend (+1 skipped), 18 renderer, 12 frontend.

### 2026-12-03: Session 2 (OrbStack verification)
- OrbStack installed by the user. `docker compose up -d postgres` → healthy, pgvector 0.8.7.
- `uv run pytest`: 66 passed, 0 skipped (Postgres checkpointer test now runs).
- `docker compose up --build`: postgres, renderer, backend, frontend all healthy; backend reports `checkpointer: postgres`; frontend (nginx, :5173) proxies `/api`.
- Live run in containers (`194a206f…`, gemini-3.8-flash, $0): 2 iterations, best #1 at 86.5%, stopped "No issues left to try"; 12 checkpoints in Postgres for its thread.

### 2026-12-03: Session 2 (continued, Phase 4)
- Built the RAG pipeline end to end (see Phase 4 tasks). Fixed during the session: shadcn colors caught mid-transition in screenshots; `AsyncExitStack.callback` (not `push_callback`); Context tab marked components under every query that returned them.
- Tests: 89 backend, 23 renderer, 14 frontend; ruff/lint/typecheck/build clean.

### 2026-12-04: Session 3 (Phase 5)
- Built design systems, token mapping and past-generation examples end to end (see Phase 5 tasks). Calibrated CLIP on 6 screenshots; three live runs on Gemini ($0); fixed palette measurement and color matching from what the runs showed.
- Verified in Chrome (Library page, Context tab with token table and similar runs; no console errors) and in Docker (renderer 0.5.0 theme CSS, DS + examples in Postgres, CLIP search in the container).
- Tests: 139 backend, 25 renderer, 20 frontend; ruff/lint/typecheck/build clean.

### 2026-12-04: Session 3 (continued, Phase 6)
- Built clarify/review interrupts, region refinement, resume endpoints and restart recovery (see Phase 6 tasks). Verified in Chrome and with container restarts; fixed the drag layer stacking bug found there.
- Tests: 150 backend, 25 renderer, 28 frontend; ruff/lint/typecheck/build clean.

### 2026-12-04/05: Session 4 (Phase 7)
- Built the benchmark, eval runner, metrics, Evals page, Langfuse tracing and cost tracking (see Phase 7 tasks). Verified traces and the Evals page in Chrome.
- Ran the 60-run ablation on gemini-3.5-flash-lite (~2 h of run time over two sittings). Fixed what it exposed: busy retries, mid-stream generation restarts, a stream that stalled for 11 h (idle timeout), eval runs clobbered by restart recovery, the renderer's missing `<title>`.
- Tests: 174 backend, 26 renderer, 30 frontend; ruff/lint/build clean. Renderer container rebuilt.

### 2026-12-05: Session 4 (continued, Phase 8)
- Fixed the eval that hung 11 h on a silent Gemini stream (idle timeout), finished the ablation and wrote up Phase 7.
- Built recordings, replay, BYOK, limits and redaction (see Phase 8 tasks); recorded 7 demos; verified with `make demo-up` in Docker and Chrome.
- Tests: 187 backend, 26 renderer, 35 frontend; ruff/lint/build clean.

### 2026-12-05: Session 4 (continued, Phase 9)
- Built the OpenAI adapter, provider-aware eval variants and the comparison config (see Phase 9 tasks). Models and prices taken from OpenAI's docs. No live call (no key).
- Tests: 197 backend, 26 renderer, 35 frontend; ruff/lint/build clean.

### 2026-12-05: Session 4 (continued, Phase 10)
- Built project export end to end and verified an exported project installs, builds and renders; rewrote the README.
- Tests: 201 backend, 29 renderer, 36 frontend; ruff/lint/build clean. Containers rebuilt (renderer 0.7.0).

## Next up
1. Enable GitHub Pages (Source: GitHub Actions); the site is https://shivam9089.github.io/design-to-code/. Record the demo video from it.
2. With an OpenAI key: one live run (`LLM_PROVIDER=openai`, a sample design), then `providers.yaml` with the keys available.
3. Later, with an Anthropic key: re-run `make eval-ablation` on Claude Opus 5.5 with 3 repeats per cell and a 0.95 target; wire the CI smoke eval.
