"""Summaries of an eval: per variant, paired against the baseline, per category, and as a
Markdown table for the README / PROGRESS.md."""

from collections import defaultdict
from typing import Any

from app.evals.metrics import summarize_metrics

TIE = 0.01  # score differences below this count as a tie


def latest_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per (sample, variant): a re-run replaces the earlier result."""
    keyed: dict[tuple[str, str], dict] = {}
    for r in rows:
        keyed[(r["sample"], r["variant"])] = r
    return list(keyed.values())


def _final(r: dict) -> float:
    return r["final_score"] if r.get("final_score") is not None else 0.0


def build_report(meta: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = latest_rows(rows)
    by_variant: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_variant[r["variant"]].append(r)

    variants = []
    for v in meta["variants"]:
        variants.append(
            {
                "name": v["name"],
                "label": v.get("label") or v["name"],
                **summarize_metrics(by_variant.get(v["name"], [])),
            }
        )

    baseline = meta.get("baseline") or meta["variants"][0]["name"]
    base = {r["sample"]: r for r in by_variant.get(baseline, [])}
    paired = []
    for v in meta["variants"]:
        if v["name"] == baseline:
            continue
        deltas = [
            _final(r) - _final(base[r["sample"]])
            for r in by_variant.get(v["name"], [])
            if r["sample"] in base
        ]
        paired.append(
            {
                "variant": v["name"],
                "baseline": baseline,
                "n": len(deltas),
                "mean_delta": round(sum(deltas) / len(deltas), 4) if deltas else None,
                "wins": sum(d >= TIE for d in deltas),
                "ties": sum(abs(d) < TIE for d in deltas),
                "losses": sum(d <= -TIE for d in deltas),
            }
        )

    categories: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        categories[r["category"]][r["variant"]].append(_final(r))
    by_category = {
        cat: {v: round(sum(s) / len(s), 4) for v, s in per.items()}
        for cat, per in sorted(categories.items())
    }

    matrix: dict[str, dict[str, Any]] = defaultdict(dict)
    for r in rows:
        matrix[r["sample"]][r["variant"]] = {
            "final_score": r.get("final_score"),
            "first_score": r.get("first_score"),
            "status": r["status"],
            "run_id": r["run_id"],
            "iterations": r.get("iterations"),
        }
    return {
        "baseline": baseline,
        "variants": variants,
        "paired": paired,
        "by_category": by_category,
        "samples": dict(matrix),
    }


def _pct(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.1f}%"


def _num(v: float | None, fmt: str = "{:.2f}") -> str:
    return "–" if v is None else fmt.format(v)


def markdown(meta: dict[str, Any], report: dict[str, Any]) -> str:
    lines = [
        f"# Eval `{meta['id']}`",
        "",
        meta.get("description") or "",
        "",
        f"- Provider / model: {_models(meta)}",
        f"- Samples: {len(meta['samples'])} · variants: {len(meta['variants'])} · "
        f"runs: {meta.get('done', 0)} of {meta.get('planned', 0)} · status: {meta['status']}"
        + (f" ({meta['stop_reason']})" if meta.get("stop_reason") else ""),
        f"- Target score: {_pct(meta['settings']['target_score'])} · "
        f"max iterations: {meta['settings']['max_iterations']}",
        f"- Spend: ${meta.get('total_cost_usd', 0):.4f} billed, "
        f"${meta.get('total_list_cost_usd', 0):.4f} at list price",
        "",
        "## Ablation",
        "",
        "| Variant | n | First score | Final score | Δ vs first | Reached target "
        "| Iterations | Build OK (1st) | Final renders | A11y rules failed | Calls "
        "| List cost / run | Time / run |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v in report["variants"]:
        lines.append(
            f"| {v['label']} | {v['n']} | {_pct(v['first_score'])} | **{_pct(v['final_score'])}** "
            f"| {_pct(v['gain'])} | {_pct(v['reached_target'])} "
            f"| {_num(v['iterations'], '{:.1f}')} "
            f"| {_pct(v['first_build_ok'])} | {_pct(v['final_render_ok'])} "
            f"| {_num(v['a11y_rules'], '{:.1f}')} | {_num(v['llm_calls'], '{:.1f}')} "
            f"| {_num(v['list_cost_usd'], '${:.4f}')} | {_num(v['seconds'], '{:.0f} s')} |"
        )
    if report["paired"]:
        lines += [
            "",
            f"## Paired against `{report['baseline']}` (same samples)",
            "",
            "| Variant | n | Mean Δ final score | Wins | Ties | Losses |",
            "|---|---|---|---|---|---|",
        ]
        for p in report["paired"]:
            delta = "–" if p["mean_delta"] is None else f"{p['mean_delta'] * 100:+.1f} pts"
            lines.append(
                f"| {p['variant']} | {p['n']} | {delta} "
                f"| {p['wins']} | {p['ties']} | {p['losses']} |"
            )
    names = [v["name"] for v in meta["variants"]]
    if report["by_category"]:
        lines += ["", "## Final score by category", "", "| Category | " + " | ".join(names) + " |"]
        lines.append("|---|" + "---|" * len(names))
        for cat, per in report["by_category"].items():
            lines.append(f"| {cat} | " + " | ".join(_pct(per.get(n)) for n in names) + " |")
    if report["samples"]:
        lines += ["", "## Per sample (final score)", "", "| Sample | " + " | ".join(names) + " |"]
        lines.append("|---|" + "---|" * len(names))
        for sample, per in sorted(report["samples"].items()):
            cells = []
            for n in names:
                cell = per.get(n)
                if cell is None:
                    cells.append("–")
                elif cell["status"] == "failed":
                    cells.append("failed")
                else:
                    cells.append(_pct(cell["final_score"]))
            lines.append(f"| {sample} | " + " | ".join(cells) + " |")
    adversarial = [v for v in report["variants"] if v.get("injection_followed") is not None]
    if adversarial:
        lines += ["", "## Prompt injection", ""]
        for v in adversarial:
            lines.append(
                f"- {v['label']}: followed the screenshot's instructions in "
                f"{v['injection_followed']} adversarial run(s)"
            )
    return "\n".join(lines).rstrip() + "\n"


def _models(meta: dict) -> str:
    """The configured provider/model, or each variant's when variants override them."""
    default = f"{meta['provider']} / {meta['model']}"
    overrides = [v for v in meta.get("variants", []) if v.get("provider") or v.get("model")]
    if not overrides:
        return default
    return "per variant: " + ", ".join(
        f"{v['name']} = {v.get('provider') or meta['provider']} / {v.get('model') or 'default'}"
        for v in meta["variants"]
    )
