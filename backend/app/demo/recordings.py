"""Curated recordings of finished runs for the public demo (PLAN.md §16 replay mode).

A recording is a trimmed copy of a run folder under DATA_DIR/recordings/<slug>/:

    recording.json   title, description, model, scores, timing (shown in the gallery)
    events.jsonl     the run's events with their original timestamps (what replay streams)
    original.png, reference.png, iterations/<n>/{render.png,render.html,diff.png},
    analysis.json, files.json, score.json

It keeps nothing a visitor shouldn't see: no llm_calls.jsonl, no prompts, no eval tags, no
trace links. Recordings are made deliberately with `python -m app.demo.record`, never by the
server, and are committed so the demo ships with them.
"""

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.images import Viewport
from app.runs.models import RunEvent
from app.runs.store import RunStore, asset_media_type

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")

# Run files a recording keeps (besides events.jsonl and iteration assets).
KEEP_FILES = ("original.png", "reference.png", "analysis.json", "files.json", "score.json")
ITERATION_FILES = ("render.png", "render.html", "diff.png")

# Events that only make sense live: pauses for the user, and their answers.
DROP_EVENTS = {"awaiting_user", "resumed", "reviewed"}
# Keys removed from event data (internal or linking to things the visitor can't open).
DROP_KEYS = {"eval", "trace_url", "request_id"}


class RecordingError(Exception):
    pass


class Recording(BaseModel):
    slug: str
    title: str
    description: str = ""
    category: str = ""
    source_run_id: str
    provider: str
    model: str
    viewport: Viewport
    original_size: tuple[int, int]
    recorded_at: datetime
    first_score: float | None = None
    score: float | None = None
    iterations: int = 0
    duration_ms: int = 0  # the recorded run's active time
    list_cost_usd: float = 0.0  # what the run would cost at the paid list price
    events: int = 0


def _clean(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _clean(v) for k, v in data.items() if k not in DROP_KEYS}
    if isinstance(data, list):
        return [_clean(v) for v in data]
    return data


class RecordingStore:
    def __init__(self, root: Path):
        self.root = root

    def dir(self, slug: str) -> Path:
        if not SLUG_PATTERN.match(slug):
            raise RecordingError(f"Invalid recording name: {slug!r}")
        return self.root / slug

    def all(self) -> list[Recording]:
        if not self.root.exists():
            return []
        out = []
        for path in sorted(self.root.glob("*/recording.json")):
            try:
                out.append(Recording.model_validate_json(path.read_text()))
            except ValueError:
                continue
        return out

    def get(self, slug: str) -> Recording | None:
        try:
            path = self.dir(slug) / "recording.json"
        except RecordingError:
            return None
        return Recording.model_validate_json(path.read_text()) if path.exists() else None

    def events(self, slug: str) -> list[RunEvent]:
        path = self.dir(slug) / "events.jsonl"
        lines = path.read_text().splitlines()
        return [RunEvent.model_validate_json(line) for line in lines if line]

    def load_json(self, slug: str, name: str) -> Any | None:
        path = self.dir(slug) / name
        return json.loads(path.read_text()) if path.exists() else None

    def asset_path(self, slug: str, name: str) -> Path | None:
        if asset_media_type(name) is None:
            return None
        try:
            path = self.dir(slug) / name
        except RecordingError:
            return None
        return path if path.exists() else None

    def record(
        self,
        runs: RunStore,
        run_id: str,
        *,
        slug: str,
        title: str,
        description: str = "",
        category: str = "",
        overwrite: bool = False,
    ) -> Recording:
        """Copies a finished run into a recording."""
        record = runs.load_record(run_id)
        if record.status not in ("succeeded", "completed_with_errors"):
            raise RecordingError(f"Run {run_id} has not finished successfully ({record.status}).")
        if record.byok:
            raise RecordingError("Runs on a visitor's key are never recorded.")
        if record.replay_of:
            raise RecordingError("This run is itself a replay.")
        target = self.dir(slug)
        if target.exists():
            if not overwrite:
                raise RecordingError(f"Recording '{slug}' exists (use --overwrite).")
            shutil.rmtree(target)

        events = [e for e in runs.load_events(run_id) if e.type not in DROP_EVENTS]
        if not events or events[-1].type != "run_finished":
            raise RecordingError(f"Run {run_id} has no complete event log.")
        source = runs.run_dir(run_id)
        target.mkdir(parents=True)
        for name in KEEP_FILES:
            if (source / name).exists():
                shutil.copy2(source / name, target / name)
        for it_dir in sorted((source / "iterations").glob("*")):
            for name in ITERATION_FILES:
                if (it_dir / name).exists():
                    (target / "iterations" / it_dir.name).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(it_dir / name, target / "iterations" / it_dir.name / name)

        lines = []
        for seq, event in enumerate(events, start=1):
            data = _clean(event.data)
            if event.type == "run_started":
                data["interactive"] = False
            lines.append(RunEvent(seq=seq, type=event.type, ts=event.ts, data=data))
        (target / "events.jsonl").write_text("".join(e.model_dump_json() + "\n" for e in lines))

        first = next((e.data.get("score") for e in events if e.type == "scored"), None)
        list_cost = sum(
            float(c.get("list_cost_usd") or 0) for c in runs.load_jsonl(run_id, "llm_calls.jsonl")
        )
        recording = Recording(
            slug=slug,
            title=title,
            description=description,
            category=category,
            source_run_id=run_id,
            provider=record.provider,
            model=record.model,
            viewport=record.viewport,
            original_size=record.original_size,
            recorded_at=record.created_at,
            first_score=first,
            score=record.score,
            iterations=record.iterations,
            duration_ms=int(record.active_seconds * 1000),
            list_cost_usd=round(list_cost, 4),
            events=len(lines),
        )
        (target / "recording.json").write_text(recording.model_dump_json(indent=2))
        return recording
