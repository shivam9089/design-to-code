"""Spend tracking across runs (PLAN.md §7.3, §16 budget controls).

Costs come from each run's llm_calls.jsonl. `cost_usd` is what was billed (0 on a free tier);
`list_cost_usd` is the same work at the paid list price, so free-tier development still shows
what a run would cost. Days are UTC and follow the run's start time.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from app.runs.store import RunStore


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def spent_today(store: RunStore) -> float:
    """Billed cost of today's runs on the server key (the global daily cap counts this; runs on
    a visitor's key are billed to the visitor)."""
    today = _today()
    return round(
        sum(
            r.total_cost_usd
            for r in store.list_records()
            if r.created_at.date().isoformat() == today and not r.byok
        ),
        6,
    )


def _bucket() -> dict[str, float]:
    return {
        "cost_usd": 0.0,
        "list_cost_usd": 0.0,
        "calls": 0,
        "runs": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
    }


def cost_report(store: RunStore, days: int = 14) -> dict[str, Any]:
    since = (datetime.now(UTC) - timedelta(days=days - 1)).date()
    by_day: dict[str, dict] = defaultdict(_bucket)
    by_model: dict[str, dict] = defaultdict(_bucket)
    by_step: dict[str, dict] = defaultdict(_bucket)
    by_kind: dict[str, dict] = defaultdict(_bucket)  # app / benchmark / visitor-key runs
    total = _bucket()

    for record in store.list_records():
        day = record.created_at.date()
        if day < since or record.replay_of:  # replays make no LLM calls
            continue
        calls = store.load_jsonl(record.run_id, "llm_calls.jsonl")
        kind = "benchmark" if record.eval else "byok" if record.byok else "app"
        for bucket in (by_day[day.isoformat()], by_kind[kind], total):
            bucket["runs"] += 1
        for c in calls:
            usage = c.get("usage", {})
            for bucket in (
                by_day[day.isoformat()],
                by_model[c.get("model", "?")],
                by_step[c.get("step", "?")],
                by_kind[kind],
                total,
            ):
                bucket["cost_usd"] += c.get("cost_usd") or 0.0
                bucket["list_cost_usd"] += c.get("list_cost_usd") or 0.0
                bucket["calls"] += 1
                bucket["input_tokens"] += usage.get("input_tokens", 0)
                bucket["output_tokens"] += usage.get("output_tokens", 0)
                bucket["cache_read_tokens"] += usage.get("cache_read_input_tokens", 0)

    def rows(groups: dict[str, dict], key: str) -> list[dict]:
        out = [{key: k, **{f: round(v, 6) for f, v in b.items()}} for k, b in groups.items()]
        return sorted(out, key=lambda r: (-r["list_cost_usd"], r[key]))

    daily = []
    for i in range(days):
        d = (since + timedelta(days=i)).isoformat()
        b = by_day.get(d, _bucket())
        daily.append({"day": d, **{f: round(v, 6) for f, v in b.items()}})
    return {
        "days": days,
        "today": _today(),
        "total": {f: round(v, 6) for f, v in total.items()},
        "daily": daily,
        "by_model": rows(by_model, "model"),
        "by_step": rows(by_step, "step"),
        "by_kind": rows(by_kind, "kind"),
    }
