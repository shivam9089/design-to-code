"""Benchmark results and spend (PLAN.md §13, §7.3). Evals are started from the CLI
(`python -m app.evals.run`); the API only reads what they wrote."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_store
from app.core.config import Settings, get_settings
from app.evals.report import build_report, latest_rows
from app.evals.runner import EvalStore
from app.runs.costs import cost_report, spent_today
from app.runs.store import RunStore

router = APIRouter()


def get_evals(settings: Annotated[Settings, Depends(get_settings)]) -> EvalStore:
    return EvalStore(settings.data_dir)


LIST_KEYS = (
    "id",
    "name",
    "description",
    "status",
    "started_at",
    "finished_at",
    "provider",
    "model",
    "planned",
    "done",
    "stop_reason",
    "total_cost_usd",
    "total_list_cost_usd",
)


def list_item(meta: dict) -> dict:
    return {k: meta.get(k) for k in LIST_KEYS} | {
        "variants": [v["name"] for v in meta["variants"]],
        "samples": len(meta["samples"]),
    }


def eval_detail(evals: EvalStore, eval_id: str) -> dict:
    meta = evals.load_meta(eval_id)
    rows = latest_rows(evals.rows(eval_id))
    return {"eval": meta, "report": build_report(meta, rows), "rows": rows}


@router.get("/evals")
async def list_evals(evals: Annotated[EvalStore, Depends(get_evals)]) -> list[dict]:
    return [list_item(m) for m in evals.list()]


@router.get("/evals/{eval_id}")
async def get_eval(eval_id: str, evals: Annotated[EvalStore, Depends(get_evals)]) -> dict:
    try:
        return eval_detail(evals, eval_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Eval not found.") from None


@router.get("/costs")
async def costs(
    store: Annotated[RunStore, Depends(get_store)],
    settings: Annotated[Settings, Depends(get_settings)],
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> dict:
    report = cost_report(store, days)
    report["caps"] = {
        "max_run_cost_usd": settings.max_run_cost_usd,
        "max_daily_cost_usd": settings.max_daily_cost_usd,
        "spent_today_usd": spent_today(store),
    }
    report["provider"] = {
        "name": settings.llm_provider,
        "model": settings.resolved_llm_model,
        "free_tier": settings.llm_provider == "gemini" and settings.gemini_tier == "free",
    }
    return report
