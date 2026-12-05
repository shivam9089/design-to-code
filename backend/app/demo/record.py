"""Turns a finished run into a demo recording (PLAN.md §16).

    uv run python -m app.demo.record <run_id> --slug pricing --title "Pricing page" \
        [--description "..."] [--category pricing] [--overwrite]
    uv run python -m app.demo.record --list

Only record runs on sample or public designs: recordings are committed and shown publicly.
"""

import argparse
import sys

from app.core.config import get_settings
from app.demo.recordings import RecordingError, RecordingStore
from app.runs.store import RunNotFoundError, RunStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--slug")
    parser.add_argument("--title")
    parser.add_argument("--description", default="")
    parser.add_argument("--category", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--list", action="store_true", help="list recordings and exit")
    args = parser.parse_args(argv)

    settings = get_settings()
    recordings = RecordingStore(settings.recordings_dir)
    if args.list:
        for r in recordings.all():
            score = f"{r.first_score:.1%} → {r.score:.1%}" if r.first_score and r.score else "–"
            print(f"{r.slug:24} {r.title:32} {r.model:24} {score:18} {r.iterations} it")
        return 0
    if not (args.run_id and args.slug and args.title):
        parser.error("run_id, --slug and --title are required")
    try:
        rec = recordings.record(
            RunStore(settings.data_dir),
            args.run_id,
            slug=args.slug,
            title=args.title,
            description=args.description,
            category=args.category,
            overwrite=args.overwrite,
        )
    except (RecordingError, RunNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(
        f"recorded {rec.slug}: {rec.events} events, {rec.iterations} iterations, "
        f"score {rec.score}, {rec.duration_ms / 1000:.0f} s → {recordings.dir(rec.slug)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
