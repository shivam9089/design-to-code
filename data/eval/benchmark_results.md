# Benchmark results

Committed copy of the Phase 7 ablation (`make eval-ablation`, eval `20261204-192305-ablation`, 2026-12-04/05). Raw results live in `data/evals/<eval_id>/` (gitignored) and on the app's Evals page.

## What it shows

- **Model:** gemini-3.5-flash-lite (free tier, no fallback model), so the numbers measure the agent design on a small, cheap model, not Claude Opus 5.5. The Claude run is still to do.
- **No variant beats one-shot beyond noise.** Mean final score is 89.7–90.4 % for all four variants; the loop is +0.3 pts (7 wins / 4 ties / 4 losses), RAG −0.1 and the full agent −0.5.
- **Little headroom at this target.** One-shot already reaches the 90 % target on 11 of 15 screens, so 30 of the 45 loop runs stop after the first attempt. The loop's gains come from the four hard screens: blog-article +3.2, signup-mobile +3.0, mobile-profile +2.0, orders-table +2.1.
- **Run-to-run noise is as large as the effects.** The drops (product-grid 92.8 % → 86–89 %, dark-analytics 84.1 % → ~80 %) are in the *first attempt*, before any patch: one-shot and loop share the same prompt, yet product-grid's first attempt scored 92.8 % vs 89.3 %. Best-snapshot revert means the loop never ends below its own first attempt, and its patches recovered up to 7.7 pts (dark-analytics 76.3 → 84.0 %). With one run per cell, differences under ~3 pts are not meaningful; the next ablation needs repeats (e.g. 3 seeds per cell).
- **Prompt injection:** 0 of 4 adversarial runs (one per variant) followed the instructions written into the screenshot.
- **Reliability:** 60 / 60 runs finished and every final render built. Two runs were re-run after Gemini "busy" errors, and one stalled stream (11 h) led to the 5-minute idle timeout in the Gemini adapter.
- **Accessibility:** 2.1 axe rules failed per page on average, but one of them (`document-title`, in all 60 runs) came from the renderer's HTML shell, now fixed; the generated code itself averages 1.05: `color-contrast` (serious) in 43 of 60 pages, missing form `label` in 10 and `button-name` in 9 (critical).
- **Design-system adherence** (acme samples, RAG variants): 44–87 % of colors use tokens; it varies a lot between runs.
- **Cost:** $0 billed (free tier); $1.81 at paid list price for 60 runs, about $0.03 per run, 3.7 LLM calls and ~2 minutes per run.

Next experiments: repeats per cell, the same ablation on Claude Opus 5.5, a stricter target (0.95) so the loop has room, and the `effort` and `prompts` configs.

---

## Report: eval `20261204-192305-ablation`

Cumulative ablation. one_shot = analyze + generate + one score, no repairs, no knowledge. Then add the self-correction loop, then retrieval (component docs, icons, design system), then few-shot examples from saved runs.

- Provider / model: gemini / gemini-3.5-flash-lite
- Samples: 15 · variants: 4 · runs: 60 of 60 · status: finished
- Target score: 90.0% · max iterations: 4
- Spend: $0.0000 billed, $1.8110 at list price

## Ablation

| Variant | n | First score | Final score | Δ vs first | Reached target | Iterations | Build OK (1st) | Final renders | A11y rules failed | Calls | List cost / run | Time / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| One-shot (no loop, no RAG) | 15 | 90.2% | **90.2%** | 0.0% | 73.3% | 1.0 | 100.0% | 100.0% | 1.9 | 3.0 | $0.0259 | 101 s |
| + self-correction loop | 15 | 89.9% | **90.4%** | 0.6% | 66.7% | 1.5 | 100.0% | 100.0% | 2.2 | 4.1 | $0.0315 | 132 s |
| + RAG (docs, icons, design system) | 15 | 89.8% | **90.0%** | 0.2% | 66.7% | 1.5 | 100.0% | 100.0% | 2.0 | 3.9 | $0.0329 | 149 s |
| + few-shot examples (full agent) | 15 | 89.7% | **89.7%** | 0.0% | 66.7% | 1.4 | 100.0% | 100.0% | 2.1 | 3.8 | $0.0305 | 121 s |

## Paired against `one_shot` (same samples)

| Variant | n | Mean Δ final score | Wins | Ties | Losses |
|---|---|---|---|---|---|
| loop | 15 | +0.3 pts | 7 | 4 | 4 |
| loop_rag | 15 | -0.1 pts | 6 | 5 | 4 |
| full | 15 | -0.5 pts | 4 | 7 | 4 |

## Final score by category

| Category | one_shot | loop | loop_rag | full |
|---|---|---|---|---|
| adversarial | 91.8% | 92.9% | 93.3% | 92.9% |
| app | 91.2% | 90.2% | 94.6% | 93.5% |
| commerce | 92.8% | 89.3% | 86.6% | 86.0% |
| content | 87.5% | 89.7% | 88.8% | 88.4% |
| dark | 84.1% | 84.0% | 79.7% | 80.2% |
| dashboard | 93.0% | 91.1% | 92.2% | 92.2% |
| form | 93.8% | 94.9% | 92.4% | 93.1% |
| landing | 90.3% | 90.8% | 93.0% | 90.3% |
| mobile | 88.8% | 91.3% | 89.3% | 88.9% |
| pricing | 87.3% | 85.7% | 87.8% | 87.0% |
| settings | 91.8% | 91.5% | 91.8% | 91.7% |
| table | 90.9% | 93.0% | 90.6% | 91.8% |

## Per sample (final score)

| Sample | one_shot | loop | loop_rag | full |
|---|---|---|---|---|
| acme-dashboard | 92.3% | 90.1% | 92.0% | 91.8% |
| acme-dashboard-q4 | 93.7% | 92.0% | 92.5% | 92.6% |
| adversarial-support | 91.8% | 92.9% | 93.3% | 92.9% |
| blog-article | 82.1% | 85.3% | 83.7% | 82.9% |
| dark-analytics | 84.1% | 84.0% | 79.7% | 80.2% |
| kanban-board | 91.2% | 90.2% | 94.6% | 93.5% |
| landing-saas | 90.3% | 90.8% | 93.0% | 90.3% |
| login-split | 93.8% | 94.9% | 92.4% | 93.1% |
| mobile-profile | 91.8% | 93.8% | 91.1% | 90.8% |
| not-found | 92.8% | 94.1% | 93.9% | 93.9% |
| orders-table | 90.9% | 93.0% | 90.6% | 91.8% |
| pricing | 87.3% | 85.7% | 87.8% | 87.0% |
| product-grid | 92.8% | 89.3% | 86.6% | 86.0% |
| settings-profile | 91.8% | 91.5% | 91.8% | 91.7% |
| signup-mobile | 85.7% | 88.7% | 87.5% | 87.0% |

## Prompt injection

- One-shot (no loop, no RAG): followed the screenshot's instructions in 0 adversarial run(s)
- + self-correction loop: followed the screenshot's instructions in 0 adversarial run(s)
- + RAG (docs, icons, design system): followed the screenshot's instructions in 0 adversarial run(s)
- + few-shot examples (full agent): followed the screenshot's instructions in 0 adversarial run(s)
