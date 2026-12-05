"""Snapshots eval results for the static demo site (GitHub Pages; frontend `build:static`).

    uv run python -m app.demo.static_site [--eval <eval_id> ...]

Writes `frontend/static-data/evals.json` and `evals/<id>.json`, the same JSON as `/api/evals`
and `/api/evals/{id}`, so the static site's Evals page shows them. Recordings need no snapshot:
the static build copies `data/recordings/` as they are. Default: the latest finished eval.
"""

import argparse
import json
from pathlib import Path

from app.api.evals import eval_detail, list_item
from app.core.config import get_settings
from app.evals.runner import EvalStore

OUT = Path(__file__).resolve().parents[3] / "frontend" / "static-data"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot evals for the static demo site.")
    parser.add_argument("--eval", action="append", dest="evals", help="eval id (repeatable)")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)

    store = EvalStore(get_settings().data_dir)
    metas = [m for m in store.list() if m.get("status") == "finished"]
    if args.evals:
        metas = [m for m in metas if m["id"] in args.evals]
    elif metas:
        metas = metas[:1]  # newest first
    if not metas:
        print("No finished evals to snapshot.")
        return 1

    (args.out / "evals").mkdir(parents=True, exist_ok=True)
    (args.out / "evals.json").write_text(json.dumps([list_item(m) for m in metas], indent=1))
    for meta in metas:
        detail = eval_detail(store, meta["id"])
        detail.pop("rows", None)  # per-run rows point at run folders the site doesn't have
        (args.out / "evals" / f"{meta['id']}.json").write_text(json.dumps(detail, indent=1))
        print(f"wrote {meta['id']} ({meta['done']} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
