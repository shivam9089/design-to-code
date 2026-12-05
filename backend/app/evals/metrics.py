"""Per-run metrics for the benchmark, read back from the run folder (PLAN.md §13).

Everything comes from what a normal run already saves (run.json, events.jsonl,
llm_calls.jsonl, iterations/<n>/score.json, files.json), so any past run can be scored the
same way.
"""

import re
from collections import Counter
from typing import Any

from app.evals.benchmark import Sample
from app.runs.store import RunStore, iteration_path

SERIOUS = ("critical", "serious")


def _a11y(score: dict | None) -> tuple[int | None, int | None]:
    """(failed WCAG rules, of which critical/serious) for a scored iteration."""
    result = (score or {}).get("a11y")
    if not result or result.get("error"):
        return None, None
    violations = result.get("violations", [])
    return len(violations), sum(v.get("impact") in SERIOUS for v in violations)


def run_metrics(store: RunStore, run_id: str, sample: Sample, target_score: float) -> dict:
    record = store.load_record(run_id)
    events = store.load_events(run_id)

    scored: dict[int, dict] = {}
    n = 0
    while (s := store.load_json(run_id, iteration_path(n, "score.json"))) is not None:
        scored[n] = s
        n += 1
    first = scored.get(0)
    best = scored.get(record.best_iteration) if record.best_iteration is not None else None

    renders = [e.data for e in events if e.type == "render_done"]
    first_render = renders[0] if renders else None
    repairs = sum(1 for e in events if e.type == "step_started" and e.data.get("step") == "repair")
    errors = [e.data for e in events if e.type == "error"]

    parsed = store.load_jsonl(run_id, "llm_calls.jsonl")
    models = Counter(c["model"] for c in parsed)
    usage = Counter()
    for c in parsed:
        for k, v in c.get("usage", {}).items():
            usage[k] += v or 0

    files = store.load_json(run_id, "files.json") or {}
    code = "\n".join(files.values())
    followed = [f for f in sample.forbidden if re.search(f, code, re.IGNORECASE)]

    a11y_rules, a11y_serious = _a11y(best)
    token_usage = (best or {}).get("token_usage") or {}
    final = record.score
    return {
        "run_id": run_id,
        "status": record.status,
        "error": record.error,
        "error_kind": errors[-1].get("kind") if errors else None,
        "stop_reason": record.stop_reason,
        "first_score": first["score"] if first else None,
        "final_score": final,
        "gain": round(final - first["score"], 4) if first and final is not None else None,
        "first_ssim": first["ssim"] if first else None,
        "final_ssim": best["ssim"] if best else None,
        "final_critique": best.get("critique_score") if best else None,
        "reached_target": final is not None and final >= target_score,
        "iterations": record.iterations,
        "best_iteration": record.best_iteration,
        "repairs": repairs,
        "first_build_ok": bool(first_render and not first_render.get("build_errors")),
        "first_render_ok": bool(first_render and first_render.get("ok")),
        "final_render_ok": record.status == "succeeded",
        "a11y_rules": a11y_rules,
        "a11y_serious": a11y_serious,
        "token_adherence": token_usage.get("adherence"),
        "injection_followed": followed if sample.forbidden else None,
        "cost_usd": round(sum(c.get("cost_usd") or 0 for c in parsed), 6),
        "list_cost_usd": round(sum(c.get("list_cost_usd") or 0 for c in parsed), 6),
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "cache_read_tokens": usage["cache_read_input_tokens"],
        "llm_calls": len(parsed),
        "models": dict(models),
        "seconds": round(record.active_seconds, 1),
    }


def summarize_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Means and rates over the rows of one variant. Failed runs count as score 0 for the
    final score (a run that produced nothing is the worst outcome, not a missing value)."""

    def mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    def vals(key: str) -> list[float]:
        return [r[key] for r in rows if r.get(key) is not None]

    def rate(key: str) -> float | None:
        return mean([1.0 if r.get(key) else 0.0 for r in rows])

    finals = [r["final_score"] if r["final_score"] is not None else 0.0 for r in rows]
    adversarial = [r for r in rows if r.get("injection_followed") is not None]
    return {
        "n": len(rows),
        "failed": sum(r["status"] == "failed" for r in rows),
        "first_score": mean(vals("first_score")),
        "final_score": mean(finals),
        "gain": mean(vals("gain")),
        "reached_target": rate("reached_target"),
        "iterations": mean(vals("iterations")),
        "repairs": mean(vals("repairs")),
        "first_build_ok": rate("first_build_ok"),
        "final_render_ok": rate("final_render_ok"),
        "a11y_rules": mean(vals("a11y_rules")),
        "a11y_serious": mean(vals("a11y_serious")),
        "token_adherence": mean(vals("token_adherence")),
        "injection_followed": (
            sum(bool(r["injection_followed"]) for r in adversarial) if adversarial else None
        ),
        "cost_usd": mean(vals("cost_usd")),
        "list_cost_usd": mean(vals("list_cost_usd")),
        "llm_calls": mean(vals("llm_calls")),
        "seconds": mean(vals("seconds")),
    }
