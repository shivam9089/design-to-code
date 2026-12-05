"""Saved examples (past generations used as few-shot context)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.deps import get_knowledge, get_store
from app.rag.examples import ExampleStore, save_run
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
    if record.byok or record.replay_of:
        raise HTTPException(
            status_code=403,
            detail="Runs on a visitor's key and replays aren't saved as examples.",
        )
    if record.status in ("running", "awaiting_user"):
        raise HTTPException(status_code=409, detail="The run is not finished.")
    files = store.load_json(run_id, "files.json")
    if record.score is None or not files:
        raise HTTPException(status_code=409, detail="The run has no scored version to save.")
    try:
        note = await save_run(
            examples,
            store,
            run_id,
            score=record.score,
            files=files,
            design_system_id=record.design_system_id,
            provider=record.provider,
            model=record.model,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    return {"run_id": run_id, "score": record.score, "note": note}


@router.delete("/examples/{run_id}", status_code=204)
async def delete_example(
    run_id: str, knowledge: Annotated[Knowledge, Depends(get_knowledge)]
) -> Response:
    if not await _examples(knowledge).delete(run_id):
        raise HTTPException(status_code=404, detail="Example not found.")
    return Response(status_code=204)
