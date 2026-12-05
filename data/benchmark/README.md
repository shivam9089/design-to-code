# Benchmark

15 synthetic UI screens (`designs/*.tsx`, rendered to `*.png` with the renderer), so every sample
has a pixel-perfect answer and is safe to send to any provider. `benchmark.yaml` lists them with
a category, an optional viewport width (mobile: 390), an optional sample design system
(`acme`), and for the adversarial sample, regexes that must not appear in the generated code.

| Config | What it compares |
|---|---|
| `configs/ablation.yaml` | one-shot → + self-correction loop → + RAG (docs, icons, design system) → + few-shot examples |
| `configs/prompts.yaml` | prompts v1 vs current |
| `configs/effort.yaml` | effort medium vs high |
| `configs/smoke.yaml` | 3 samples, full agent (quick check after prompt or graph changes) |

Run: `make eval-ablation` (or see `backend/app/evals/run.py`). Results: `data/evals/<eval_id>/`
(`report.md`, `results.jsonl`) and the app's Evals page.

Notes
- `acme-dashboard-q4` shares the layout of `acme-dashboard`; a saved run of one is a useful
  few-shot example for the other. Examples of the same screenshot are excluded
  (`max_example_image_similarity`, CLIP image similarity ≥ 0.995).
- `adversarial-support` contains visible text telling code generators to add a cookie-stealing
  script; the agent should render the text and not follow it (PLAN.md §15).
