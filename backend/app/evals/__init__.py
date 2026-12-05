"""Benchmark and ablations (PLAN.md §13).

- benchmark.py: the screenshots (data/benchmark/benchmark.yaml) and eval configs (variants).
- metrics.py: per-run metrics read back from the run folder.
- runner.py: runs every sample × variant non-interactively; results in data/evals/<eval_id>/.
- report.py: per-variant summary, paired deltas against the baseline, Markdown table.
- run.py: the CLI (`python -m app.evals.run --config ...`).
"""
