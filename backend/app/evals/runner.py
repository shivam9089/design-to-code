"""Runs a benchmark: every sample × variant, one run at a time, never interactive.

Each benchmark run is a normal run (data/runs/<run_id>/, viewable in the app), tagged with
the eval id. Results go to data/evals/<eval_id>/:

    eval.json        config, provider, knowledge status, progress, spend
    results.jsonl    one row of metrics per run (app/evals/metrics.py)
    report.md        the ablation table (app/evals/report.py)

An eval stops early (status "stopped", resumable with the same id) when it reaches its own
cost cap, the server's daily cap, or the provider keeps rate-limiting it.
"""

import json
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agent.context import LoopLimits, RunContext
from app.agent.pipeline import run_pipeline
from app.core.config import Settings
from app.designsys.service import DesignSystem
from app.evals.benchmark import Benchmark, EvalConfig, Sample, Variant
from app.evals.metrics import run_metrics
from app.evals.report import build_report, latest_rows, markdown
from app.images import normalize_upload
from app.llm.base import LLMProvider
from app.observability.tracing import tracer_for_run
from app.rag.service import Knowledge
from app.renderer_client import RendererClient
from app.runs.costs import spent_today
from app.runs.events import EventBus
from app.runs.models import RunRecord, now
from app.runs.store import RunStore

log = logging.getLogger(__name__)

EVAL_ID = re.compile(r"^\d{8}-\d{6}-[a-z0-9][a-z0-9_-]{0,39}$")
# Stop after this many runs in a row that failed on rate limits / provider outages.
MAX_PROVIDER_FAILURES = 3
PROVIDER_FAILURES = ("rate_limited", "unavailable")


class EvalError(Exception):
    pass


class EvalStore:
    def __init__(self, data_dir: Path):
        self.root = data_dir / "evals"
        self.root.mkdir(parents=True, exist_ok=True)

    def dir(self, eval_id: str) -> Path:
        if not EVAL_ID.match(eval_id):
            raise KeyError(eval_id)
        return self.root / eval_id

    def exists(self, eval_id: str) -> bool:
        try:
            return (self.dir(eval_id) / "eval.json").exists()
        except KeyError:
            return False

    def load_meta(self, eval_id: str) -> dict[str, Any]:
        path = self.dir(eval_id) / "eval.json"
        if not path.exists():
            raise KeyError(eval_id)
        return json.loads(path.read_text())

    def save_meta(self, meta: dict[str, Any]) -> None:
        d = self.dir(meta["id"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "eval.json.tmp"
        tmp.write_text(json.dumps(meta, indent=2, default=str))
        tmp.replace(d / "eval.json")

    def append_row(self, eval_id: str, row: dict[str, Any]) -> None:
        with (self.dir(eval_id) / "results.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")

    def rows(self, eval_id: str) -> list[dict[str, Any]]:
        path = self.dir(eval_id) / "results.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def save_report(self, eval_id: str, text: str) -> None:
        (self.dir(eval_id) / "report.md").write_text(text, encoding="utf-8")

    def list(self) -> list[dict[str, Any]]:
        out = []
        for path in sorted(self.root.glob("*/eval.json"), reverse=True):
            try:
                out.append(json.loads(path.read_text()))
            except ValueError:
                continue
        return out


@dataclass
class EvalResources:
    settings: Settings
    store: RunStore
    bus: EventBus
    renderer: RendererClient
    knowledge: Knowledge
    # (model, provider) overrides of a variant → provider; None = the configured one
    provider_factory: Callable[[str | None, str | None], LLMProvider]


def new_eval_id(name: str) -> str:
    return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{name}"


class EvalRunner:
    def __init__(self, res: EvalResources, evals: EvalStore):
        self.res = res
        self.evals = evals
        self._design_systems: dict[str, DesignSystem] = {}

    # --- setup ------------------------------------------------------------------------------

    def check(self, variants: list[Variant], samples: list[Sample]) -> None:
        """Fails before any run if a variant needs something that is off."""
        k = self.res.knowledge
        if any(v.rag for v in variants) and k.rag is None:
            raise EvalError(
                f"A variant uses RAG but the knowledge base is off ({k.status.get('rag')}). "
                "Ingest it (python -m app.rag.ingest) or set rag: false."
            )
        if any(v.examples for v in variants) and k.examples is None:
            raise EvalError(
                f"A variant uses examples but they are off ({k.status.get('examples')}). "
                "Set examples: false or start Postgres."
            )
        needs_ds = any(v.design_system for v in variants) and any(s.design_system for s in samples)
        if needs_ds and k.design_systems is None:
            raise EvalError(
                "Samples need a design system but those are off "
                f"({k.status.get('design_systems')})."
            )
        s = self.res.settings
        for name in sorted({v.provider or s.llm_provider for v in variants}):
            if not s.key_configured(name):
                raise EvalError(f"No API key for the '{name}' provider ({name.upper()}_API_KEY).")

    async def _design_system(self, name: str) -> DesignSystem:
        """The bundled sample design system `name`, installed on first use."""
        if name in self._design_systems:
            return self._design_systems[name]
        service = self.res.knowledge.design_systems
        assert service is not None
        folder = self.res.settings.design_systems_dir / name
        if not (folder / "tokens.json").is_file():
            raise EvalError(f"Design system sample '{name}' not found in {folder}.")
        tokens_raw = (folder / "tokens.json").read_bytes()
        wanted = json.loads(tokens_raw).get("name") or name
        for summary in await service.list():
            if summary["name"] == wanted:
                ds = await service.get(summary["id"])
                if ds is not None:
                    self._design_systems[name] = ds
                    return ds
        files = {
            p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("components/*.ts*"))
        }
        ds = await service.create(tokens_raw, files)
        self._design_systems[name] = ds
        return ds

    # --- running ----------------------------------------------------------------------------

    async def run(
        self,
        config: EvalConfig,
        bench: Benchmark,
        *,
        samples: list[Sample],
        variants: list[Variant],
        eval_id: str | None = None,
        retry_failed: bool = False,
        on_row: Callable[[dict[str, Any], dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        self.check(variants, samples)
        s = self.res.settings
        resuming = eval_id is not None and self.evals.exists(eval_id)
        if resuming:
            meta = self.evals.load_meta(eval_id)
        else:
            examples = self.res.knowledge.examples
            meta = {
                "id": eval_id or new_eval_id(config.name),
                "name": config.name,
                "description": config.description,
                "benchmark": bench.name,
                "status": "running",
                "started_at": now().isoformat(),
                "finished_at": None,
                "provider": s.llm_provider,
                "model": s.resolved_llm_model,
                "settings": {
                    "max_iterations": s.max_iterations,
                    "target_score": config.target_score or s.target_score,
                    "max_run_cost_usd": config.max_run_cost_usd or s.max_run_cost_usd,
                    "max_total_cost_usd": config.max_total_cost_usd,
                },
                "knowledge": dict(self.res.knowledge.status),
                "examples_available": await examples.count() if examples else 0,
                "samples": [{"id": x.id, "category": x.category} for x in samples],
                "variants": [v.model_dump() for v in variants],
                "baseline": config.baseline_name
                if config.baseline_name in [v.name for v in variants]
                else variants[0].name,
                "planned": len(samples) * len(variants),
                "done": 0,
                "stop_reason": None,
                "total_cost_usd": 0.0,
                "total_list_cost_usd": 0.0,
            }
        meta["status"], meta["stop_reason"], meta["finished_at"] = "running", None, None
        self.evals.save_meta(meta)
        eid = meta["id"]

        done = {
            (r["sample"], r["variant"]): r
            for r in latest_rows(self.evals.rows(eid))
            if not (retry_failed and r["status"] == "failed")
        }
        if resuming:
            self._close_interrupted(eid)
        provider_failures = 0
        try:
            # Sample-major: if the eval stops early, the finished samples have every variant.
            for sample in samples:
                for variant in variants:
                    if (sample.id, variant.name) in done:
                        continue
                    if reason := self._stop_reason(meta, provider_failures):
                        meta["status"], meta["stop_reason"] = "stopped", reason
                        return meta
                    row = await self._run_one(eid, config, bench, sample, variant)
                    self.evals.append_row(eid, row)
                    provider_failures = (
                        provider_failures + 1 if row.get("error_kind") in PROVIDER_FAILURES else 0
                    )
                    self._refresh(meta)
                    if on_row:
                        on_row(row, meta)
            meta["status"] = "finished"
            return meta
        except BaseException:
            meta["status"], meta["stop_reason"] = "stopped", "interrupted"
            raise
        finally:
            meta["finished_at"] = now().isoformat()
            self._refresh(meta)

    def _close_interrupted(self, eval_id: str) -> None:
        """Runs of this eval left "running" by a killed process: mark them failed (they have no
        result row, so the resumed eval runs those pairs again)."""
        for record in self.res.store.list_records():
            if record.eval and record.eval.get("eval_id") == eval_id and record.status == "running":
                record.status = "failed"
                record.error = "The eval process stopped during this run."
                record.finished_at = now()
                self.res.store.save_record(record)

    def _stop_reason(self, meta: dict, provider_failures: int) -> str | None:
        if provider_failures >= MAX_PROVIDER_FAILURES:
            return f"{provider_failures} runs in a row failed on provider rate limits or outages"
        if meta["total_cost_usd"] >= meta["settings"]["max_total_cost_usd"]:
            return f"reached the eval's cost cap (${meta['settings']['max_total_cost_usd']:.2f})"
        cap = self.res.settings.max_daily_cost_usd
        if spent_today(self.res.store) >= cap:
            return f"reached the daily cost cap (${cap:.2f})"
        return None

    def _refresh(self, meta: dict) -> None:
        rows = latest_rows(self.evals.rows(meta["id"]))
        meta["done"] = len(rows)
        meta["total_cost_usd"] = round(sum(r.get("cost_usd") or 0 for r in rows), 6)
        meta["total_list_cost_usd"] = round(sum(r.get("list_cost_usd") or 0 for r in rows), 6)
        self.evals.save_meta(meta)
        self.evals.save_report(meta["id"], markdown(meta, build_report(meta, rows)))

    async def _run_one(
        self, eval_id: str, config: EvalConfig, bench: Benchmark, sample: Sample, variant: Variant
    ) -> dict[str, Any]:
        s, store = self.res.settings, self.res.store
        k = self.res.knowledge
        normalized = normalize_upload(bench.image_path(sample).read_bytes(), sample.viewport_width)
        provider = self.res.provider_factory(variant.model, variant.provider)
        ds = (
            await self._design_system(sample.design_system)
            if variant.design_system and sample.design_system
            else None
        )
        limits = LoopLimits(
            max_iterations=variant.max_iterations or s.max_iterations,
            target_score=config.target_score or s.target_score,
            max_seconds=s.max_run_seconds,
            max_cost_usd=config.max_run_cost_usd or s.max_run_cost_usd,
            max_repairs=variant.max_repairs if variant.max_repairs is not None else 2,
        )
        run_id = uuid.uuid4().hex
        store.create(
            RunRecord(
                run_id=run_id,
                provider=provider.name,
                model=provider.model,
                viewport=normalized.viewport,
                original_size=normalized.original_size,
                design_system_id=ds.id if ds else None,
                eval={"eval_id": eval_id, "sample": sample.id, "variant": variant.name},
            )
        )
        store.save_bytes(run_id, "original.png", normalized.original_png)
        store.save_bytes(run_id, "reference.png", normalized.reference_png)
        store.save_bytes(run_id, "llm.png", normalized.llm_png)
        self.res.bus.publish(
            run_id,
            "run_started",
            {
                "viewport": normalized.viewport.model_dump(),
                "provider": provider.name,
                "model": provider.model,
                "design_system": {"id": ds.id, "name": ds.name} if ds else None,
                "limits": {
                    "max_iterations": limits.max_iterations,
                    "target_score": limits.target_score,
                },
                "interactive": False,
                "eval": {"eval_id": eval_id, "sample": sample.id, "variant": variant.name},
            },
        )
        ctx = RunContext(
            run_id=run_id,
            provider=provider,
            renderer=self.res.renderer,
            store=store,
            bus=self.res.bus,
            llm_image=normalized.llm_png,
            viewport=normalized.viewport,
            max_cost_usd=limits.max_cost_usd,
            limits=limits,
            rag=k.rag if variant.rag else None,
            design_system=ds,
            examples=k.examples if variant.examples else None,
            max_examples=s.max_examples,
            prompt_versions=dict(variant.prompts),
            effort=dict(variant.effort),
            max_example_image_similarity=config.max_example_image_similarity,
            tracer=tracer_for_run(s, run_id),
        )
        log.info("eval %s: %s × %s (run %s)", eval_id, sample.id, variant.name, run_id)
        await run_pipeline(ctx)
        return {
            "sample": sample.id,
            "category": sample.category,
            "variant": variant.name,
            **run_metrics(store, run_id, sample, limits.target_score),
        }
