"""Design systems (upload, list, inspect, delete) and a test search over any knowledge library."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import get_knowledge
from app.core.config import Settings, get_settings
from app.designsys.components import ComponentError
from app.designsys.service import DesignSystemService
from app.designsys.tokens import TokenError
from app.rag.service import Knowledge

router = APIRouter()

MAX_TOKENS_BYTES = 200_000


def _service(knowledge: Knowledge) -> DesignSystemService:
    if knowledge.design_systems is None:
        raise HTTPException(
            status_code=503,
            detail=f"Design systems are unavailable ({knowledge.status['design_systems']}).",
        )
    return knowledge.design_systems


@router.get("/design-systems")
async def list_design_systems(
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
) -> list[dict]:
    if knowledge.design_systems is None:
        return []
    return await knowledge.design_systems.list()


@router.post("/design-systems", status_code=201)
async def create_design_system(
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    tokens: Annotated[UploadFile, File(description="tokens.json")],
    components: Annotated[list[UploadFile] | None, File(description=".tsx components")] = None,
    name: Annotated[str | None, Form(max_length=80)] = None,
) -> dict:
    service = _service(knowledge)
    raw = await tokens.read(MAX_TOKENS_BYTES + 1)
    if len(raw) > MAX_TOKENS_BYTES:
        raise HTTPException(status_code=413, detail="tokens.json is larger than 200 KB.")
    files: dict[str, str] = {}
    for upload in components or []:
        data = await upload.read(200_001)
        try:
            files[upload.filename or "component.tsx"] = data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=422, detail=f"'{upload.filename}' is not UTF-8 text."
            ) from None
    try:
        ds = await service.create(raw, files, name=name)
    except (TokenError, ComponentError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return ds.detail()


def _samples(settings: Settings) -> dict[str, Path]:
    root = settings.design_systems_dir
    if not root.is_dir():
        return {}
    return {d.name: d for d in sorted(root.iterdir()) if (d / "tokens.json").is_file()}


@router.get("/design-systems/samples")
async def list_samples(settings: Annotated[Settings, Depends(get_settings)]) -> list[str]:
    """Sample design systems bundled in data/design-systems, installable with one click."""
    return list(_samples(settings))


@router.post("/design-systems/samples/{name}", status_code=201)
async def install_sample(
    name: str,
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    folder = _samples(settings).get(name)
    if folder is None:
        raise HTTPException(status_code=404, detail="Sample not found.")
    files = {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("components/*.ts*"))}
    try:
        ds = await _service(knowledge).create((folder / "tokens.json").read_bytes(), files)
    except (TokenError, ComponentError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return ds.detail()


@router.get("/design-systems/{ds_id}")
async def get_design_system(
    ds_id: str, knowledge: Annotated[Knowledge, Depends(get_knowledge)]
) -> dict:
    ds = await _service(knowledge).get(ds_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Design system not found.")
    return {**ds.detail(), "files_content": ds.files}


@router.delete("/design-systems/{ds_id}", status_code=204)
async def delete_design_system(
    ds_id: str, knowledge: Annotated[Knowledge, Depends(get_knowledge)]
) -> Response:
    if not await _service(knowledge).delete(ds_id):
        raise HTTPException(status_code=404, detail="Design system not found.")
    return Response(status_code=204)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    library: str = Field(default="shadcn", pattern=r"^(shadcn|lucide|ds:[a-f0-9]{12})$")
    mode: Literal["vector", "text", "hybrid", "rerank"] = "rerank"
    k: int = Field(default=5, ge=1, le=20)


@router.post("/kb/search")
async def search_knowledge(
    body: SearchRequest, knowledge: Annotated[Knowledge, Depends(get_knowledge)]
) -> list[dict]:
    """Debug/test search over one library (PLAN.md §11), with the per-retriever ranks."""
    if knowledge.search is None:
        raise HTTPException(status_code=503, detail="Search needs Postgres.")
    hits = await knowledge.search.search(
        body.query, k=body.k, libraries=[body.library], mode=body.mode
    )
    return [
        {
            "id": h.id,
            "component": h.component,
            "section": h.section,
            "title": h.title,
            "score": round(h.score, 4),
            "ranks": h.ranks,
            "preview": h.content[:400],
        }
        for h in hits
    ]
