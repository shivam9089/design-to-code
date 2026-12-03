"""Saved examples (past generations used as few-shot context)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from app.agent.schemas import LayoutAnalysis
from app.api.deps import get_knowledge, get_store
from app.rag.examples import ExampleStore
from app.rag.service import Knowledge
from app.runs.store import RunNotFoundError, RunStore

router = APIRouter()


def _examples(knowledge: Knowledge) -> ExampleStore:
    if knowledge.examples is None:
        raise HTTPException(
            status_code=503, detail=f"Examples are unavailable ({knowledge.status['examples']})."
        )
    return knowledge.examples


@router.get("/examples")
async def list_examples(knowledge: Annotated[Knowledge, Depends(get_knowledge)]) -> dict:
    if knowledge.examples is None:
        return {"examples": [], "min_score": None, "min_similarity": None}
    return {
        "examples": await knowledge.examples.list(),
        "min_score": knowledge.examples.min_score,
        "min_similarity": knowledge.examples.min_similarity,
    }


@router.post("/runs/{run_id}/example", status_code=201)
async def save_example(
    run_id: str,
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    store: Annotated[RunStore, Depends(get_store)],
) -> dict:
    """Saves a finished run's best version as an example for similar future screenshots."""
    examples = _examples(knowledge)
    try:
        record = store.load_record(run_id)
    except RunNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found.") from None
    if record.status == "running":
        raise HTTPException(status_code=409, detail="The run is still running.")
    analysis = store.load_json(run_id, "analysis.json")
    files = store.load_json(run_id, "files.json")
    image = store.load_bytes(run_id, "reference.png")
    if record.score is None or not files or not analysis or image is None:
        raise HTTPException(status_code=409, detail="The run has no scored version to save.")
    await examples.save(
        run_id=run_id,
        image_png=image,
        analysis=LayoutAnalysis.model_validate(analysis),
        files=files,
        score=record.score,
        design_system_id=record.design_system_id,
        provider=record.provider,
        model=record.model,
    )
    note = (
        None
        if record.score >= examples.min_score
        else f"Saved, but runs are only used as examples from a score of "
        f"{round(examples.min_score * 100)}% (this one: {round(record.score * 100)}%)."
    )
    return {"run_id": run_id, "score": record.score, "note": note}


@router.delete("/examples/{run_id}", status_code=204)
async def delete_example(
    run_id: str, knowledge: Annotated[Knowledge, Depends(get_knowledge)]
) -> Response:
    if not await _examples(knowledge).delete(run_id):
        raise HTTPException(status_code=404, detail="Example not found.")
    return Response(status_code=204)
