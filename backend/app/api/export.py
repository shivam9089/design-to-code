"""Download a run's code as a project you can run (Phase 10, PLAN.md §17).

`GET /api/runs/{id}/export` → zip of a standalone Vite + React + Tailwind v4 project (the best
version's files, the vendored shadcn/ui components it imports, design-system components and
tokens when the run used them). `?format=json` returns the same files as JSON, which the UI
posts to StackBlitz when the visitor asks for it.
"""

import io
import json
import re
import zipfile
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from app.api.deps import get_knowledge, get_renderer, get_store
from app.rag.service import Knowledge
from app.renderer_client import RendererClient, RendererError
from app.runs.models import ACTIVE_STATUSES
from app.runs.store import RunNotFoundError, RunStore

router = APIRouter()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "generated-ui"


@router.get("/runs/{run_id}/export")
async def export_run(
    run_id: str,
    request: Request,
    store: Annotated[RunStore, Depends(get_store)],
    renderer: Annotated[RendererClient, Depends(get_renderer)],
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    format: Annotated[Literal["zip", "json"], Query()] = "zip",
) -> Response:
    try:
        record = store.load_record(run_id)
    except RunNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found.") from None
    if record.status in ACTIVE_STATUSES:
        raise HTTPException(status_code=409, detail="The run is not finished yet.")

    title, ds_id = f"Generated UI {run_id[:8]}", record.design_system_id
    if record.replay_of:
        recordings = request.app.state.recordings
        recording = recordings.get(record.replay_of)
        files = recordings.load_json(record.replay_of, "files.json") if recording else None
        if recording:
            title = recording.title
            started = recordings.events(record.replay_of)[0].data
            ds_id = (started.get("design_system") or {}).get("id")
    else:
        files = store.load_json(run_id, "files.json")  # the best version once finished
    if not files:
        raise HTTPException(status_code=409, detail="The run has no code to export.")

    theme_css = None
    if ds_id and knowledge.design_systems is not None:
        ds = await knowledge.design_systems.get(ds_id)
        if ds is not None:
            files = {**files, **ds.mounted_files}
            theme_css = ds.theme_css

    try:
        project = await renderer.export(files, theme_css=theme_css, title=title)
    except RendererError as e:
        raise HTTPException(status_code=502, detail=f"Could not build the project: {e}") from None

    name = _slug(title)
    if format == "json":
        return Response(
            content=json.dumps({"title": title, "name": name, "files": project}),
            media_type="application/json",
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in project.items():
            zf.writestr(f"{name}/{path}", content)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )
