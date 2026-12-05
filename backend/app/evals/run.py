"""Benchmark CLI.

    uv run python -m app.evals.run --config ../data/benchmark/configs/ablation.yaml
    uv run python -m app.evals.run --config ... --samples pricing,login --variants one_shot
    uv run python -m app.evals.run --config ... --resume 20261205-101500-ablation [--retry-failed]
    uv run python -m app.evals.run --config ... --dry-run
    uv run python -m app.evals.run --report 20261205-101500-ablation   # rebuild report.md

In Docker: `docker compose exec backend python -m app.evals.run --config /data/benchmark/...`.
Needs the renderer, and Postgres for RAG / design systems / examples.
"""

import argparse
import asyncio
import logging
import signal
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from app.core.config import get_settings
from app.evals.benchmark import load_config
from app.evals.report import build_report, markdown
from app.evals.runner import EvalError, EvalResources, EvalRunner, EvalStore
from app.llm.registry import get_provider
from app.rag.service import open_knowledge
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.store import RunStore


def _csv(value: str | None) -> list[str] | None:
    return [v.strip() for v in value.split(",") if v.strip()] if value else None


def _progress(row: dict, meta: dict) -> None:
    score = row["final_score"]
    print(
        f"[{meta['done']}/{meta['planned']}] {row['sample']:<22} {row['variant']:<14} "
        f"{row['status']:<22} final {'–' if score is None else f'{score:.3f}'} "
        f"iters {row['iterations']} calls {row['llm_calls']} {row['seconds']:.0f}s",
        flush=True,
    )


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.evals.run")
    parser.add_argument("--config", type=Path, help="eval config (YAML)")
    parser.add_argument("--samples", help="comma-separated sample ids (default: the config's)")
    parser.add_argument("--variants", help="comma-separated variant names (default: all)")
    parser.add_argument("--resume", metavar="EVAL_ID", help="continue an eval that stopped")
    parser.add_argument("--retry-failed", action="store_true", help="re-run failed runs too")
    parser.add_argument("--dry-run", action="store_true", help="list the runs and exit")
    parser.add_argument("--report", metavar="EVAL_ID", help="rebuild an eval's report.md")
    args = parser.parse_args(argv)

    settings = get_settings()
    evals = EvalStore(settings.data_dir)
    if args.report:
        meta = evals.load_meta(args.report)
        text = markdown(meta, build_report(meta, evals.rows(args.report)))
        evals.save_report(args.report, text)
        print(text)
        return 0
    if not args.config:
        parser.error("--config is required")

    config, bench = load_config(args.config)
    samples = bench.select(_csv(args.samples) or config.samples or None)
    variants = config.select(_csv(args.variants))
    print(
        f"{config.name}: {len(samples)} samples × {len(variants)} variants = "
        f"{len(samples) * len(variants)} runs on "
        f"{settings.llm_provider}/{settings.resolved_llm_model}"
    )
    if args.dry_run:
        for v in variants:
            print(f"  {v.name}: {v.model_dump(exclude_defaults=True)}")
        print("  samples:", ", ".join(s.id for s in samples))
        return 0

    async with AsyncExitStack() as stack:
        store = RunStore(settings.data_dir)
        res = EvalResources(
            settings=settings,
            store=store,
            bus=EventBus(store),
            renderer=RendererClient(settings.renderer_url, settings.renderer_timeout_s),
            knowledge=await open_knowledge(settings, stack),
            provider_factory=lambda model, provider: get_provider(
                settings, model=model, provider=provider
            ),
        )
        runner = EvalRunner(res, evals)
        # `kill` / Ctrl-C: cancel cleanly so the eval is saved as "stopped" (resumable).
        current = asyncio.current_task()
        loop = asyncio.get_running_loop()
        if current is not None:
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(sig, current.cancel)
        try:
            meta = await runner.run(
                config,
                bench,
                samples=samples,
                variants=variants,
                eval_id=args.resume,
                retry_failed=args.retry_failed,
                on_row=_progress,
            )
        except EvalError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        except asyncio.CancelledError:
            print("\nstopped; continue with --resume", file=sys.stderr)
            return 130
    print(f"\n{meta['status']}" + (f": {meta['stop_reason']}" if meta["stop_reason"] else ""))
    print(f"Report: {evals.dir(meta['id']) / 'report.md'}")
    return 0 if meta["status"] == "finished" else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(main(sys.argv[1:])))
