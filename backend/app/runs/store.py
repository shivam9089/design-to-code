"""File-based run storage: one folder per run under DATA_DIR/runs/<run_id>/.

Layout:
    run.json, events.jsonl, llm_calls.jsonl, analysis.json
    original.png, reference.png, llm.png         (the upload)
    iterations/<n>/files.json, render.png, render.html, diff.png, score.json
    files.json, render.png, render.html, diff.png, score.json
        (top level: the latest render while running, the best iteration once finished)

Agent state for pause/resume lives in the LangGraph checkpointer, not here. The same folder
is what the Phase 8 recorder packages for replay.
"""

import json
import re
from pathlib import Path
from typing import Any

from app.runs.models import RUN_ID_PATTERN, RunEvent, RunRecord

# Only these files can be served by the assets endpoint.
PUBLIC_ASSETS = {
    "original.png": "image/png",
    "reference.png": "image/png",
    "render.png": "image/png",
    "diff.png": "image/png",  # heatmap: differing pixels over the faded original
    # Served as text, never as HTML: generated markup must not run on the app's origin.
    "render.html": "text/plain; charset=utf-8",
}


# Per-iteration copies of the render assets, e.g. "iterations/2/diff.png".
_ITERATION_ASSET = re.compile(r"^iterations/(\d{1,2})/(render\.png|render\.html|diff\.png)$")


def asset_media_type(name: str) -> str | None:
    """Media type for a servable asset name, or None if the name is not servable."""
    if name in PUBLIC_ASSETS:
        return PUBLIC_ASSETS[name]
    if match := _ITERATION_ASSET.match(name):
        return PUBLIC_ASSETS[match.group(2)]
    return None


def iteration_path(iteration: int, name: str) -> str:
    return f"iterations/{iteration}/{name}"


class RunNotFoundError(KeyError):
    pass


class RunStore:
    def __init__(self, data_dir: Path):
        self.root = data_dir / "runs"
        self.root.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: str) -> Path:
        if not RUN_ID_PATTERN.match(run_id):
            raise RunNotFoundError(run_id)
        return self.root / run_id

    def exists(self, run_id: str) -> bool:
        try:
            return (self.run_dir(run_id) / "run.json").exists()
        except RunNotFoundError:
            return False

    # --- run record -------------------------------------------------------
    def create(self, record: RunRecord) -> None:
        self.run_dir(record.run_id).mkdir(parents=True, exist_ok=False)
        self.save_record(record)

    def save_record(self, record: RunRecord) -> None:
        self._write_text(record.run_id, "run.json", record.model_dump_json(indent=2))

    def load_record(self, run_id: str) -> RunRecord:
        path = self.run_dir(run_id) / "run.json"
        if not path.exists():
            raise RunNotFoundError(run_id)
        return RunRecord.model_validate_json(path.read_text())

    def list_records(self) -> list[RunRecord]:
        """Every run on disk (skips folders without a readable run.json)."""
        records = []
        for path in sorted(self.root.glob("*/run.json")):
            try:
                records.append(RunRecord.model_validate_json(path.read_text()))
            except ValueError:
                continue
        return records

    # --- files ------------------------------------------------------------
    def save_bytes(self, run_id: str, name: str, data: bytes) -> None:
        path = self.run_dir(run_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def load_bytes(self, run_id: str, name: str) -> bytes | None:
        path = self.run_dir(run_id) / name
        return path.read_bytes() if path.exists() else None

    def save_json(self, run_id: str, name: str, data: Any) -> None:
        self._write_text(run_id, name, json.dumps(data, indent=2))

    def load_json(self, run_id: str, name: str) -> Any | None:
        path = self.run_dir(run_id) / name
        return json.loads(path.read_text()) if path.exists() else None

    def save_files(self, run_id: str, files: dict[str, str]) -> None:
        self.save_json(run_id, "files.json", files)

    def append_jsonl(self, run_id: str, name: str, line: str) -> None:
        with (self.run_dir(run_id) / name).open("a", encoding="utf-8") as f:
            f.write(line.rstrip("\n") + "\n")

    def load_jsonl(self, run_id: str, name: str) -> list[dict[str, Any]]:
        path = self.run_dir(run_id) / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def load_events(self, run_id: str) -> list[RunEvent]:
        path = self.run_dir(run_id) / "events.jsonl"
        if not path.exists():
            return []
        return [
            RunEvent.model_validate_json(line) for line in path.read_text().splitlines() if line
        ]

    def asset_path(self, run_id: str, name: str) -> Path | None:
        if asset_media_type(name) is None:
            return None
        path = self.run_dir(run_id) / name
        return path if path.exists() else None

    def _write_text(self, run_id: str, name: str, text: str) -> None:
        path = self.run_dir(run_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)  # atomic on POSIX
