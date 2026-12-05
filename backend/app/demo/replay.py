"""Replays a recording as a new run (PLAN.md §16).

The replay run is an ordinary run record (`replay_of` set) whose events are re-published through
the event bus with the recorded timing, so the UI is exactly the live one: steps, streaming code,
renders, scores. Assets are served from the recording folder; nothing is copied, no LLM is called.
"""

import asyncio
import logging
import shutil
from datetime import timedelta

from fastapi import FastAPI

from app.demo.recordings import Recording, RecordingStore
from app.runs.events import EventBus
from app.runs.models import RunRecord, now
from app.runs.store import RunStore

log = logging.getLogger(__name__)


def delays(recording_events, speed: float, max_gap: float) -> list[float]:  # noqa: ANN001
    """Seconds to wait before each event: the recorded gap / speed, capped at `max_gap` (long
    waits such as provider retries would otherwise dominate the replay)."""
    out, prev = [], None
    for event in recording_events:
        gap = 0.0 if prev is None else (event.ts - prev).total_seconds() / speed
        out.append(min(max(gap, 0.0), max_gap))
        prev = event.ts
    return out


async def replay(
    store: RunStore,
    bus: EventBus,
    recordings: RecordingStore,
    run_id: str,
    recording: Recording,
    *,
    speed: float,
    max_gap: float,
) -> None:
    events = recordings.events(recording.slug)
    waits = delays(events, speed, max_gap)
    started = now()
    record = store.load_record(run_id)
    try:
        for event, wait in zip(events, waits, strict=True):
            if event.seq == 1:
                continue  # run_started was published when the replay was created
            if wait:
                await asyncio.sleep(wait)
            if event.type == "run_finished":
                record.status = event.data.get("status", "succeeded")
                record.score = event.data.get("score", recording.score)
                record.best_iteration = event.data.get("best_iteration")
                record.stop_reason = event.data.get("stop_reason")
                record.iterations = recording.iterations
                record.active_seconds = (now() - started).total_seconds()
                record.finished_at = now()
                store.save_record(record)
            bus.publish(run_id, event.type, event.data)
    except asyncio.CancelledError:
        close(store, bus, record, "The replay was stopped (server shutdown).")
        raise
    except Exception as e:
        log.exception("Replay %s failed", run_id)
        close(store, bus, record, f"The replay failed: {e}")


def close(store: RunStore, bus: EventBus, record: RunRecord, message: str) -> None:
    record.status = "failed"
    record.error = message
    record.finished_at = now()
    store.save_record(record)
    bus.publish(record.run_id, "error", {"step": "replay", "kind": "replay", "message": message})
    bus.publish(record.run_id, "run_finished", {"status": "failed", "total_cost_usd": 0.0})


def start_replay(app: FastAPI, run_id: str, recording: Recording, speed: float, max_gap: float):
    task = asyncio.create_task(
        replay(
            app.state.store,
            app.state.bus,
            app.state.recordings,
            run_id,
            recording,
            speed=speed,
            max_gap=max_gap,
        ),
        name=f"replay-{run_id}",
    )
    app.state.tasks.add(task)
    task.add_done_callback(app.state.tasks.discard)
    return task


def prune_replays(store: RunStore, retention_hours: int) -> int:
    """Deletes finished replay runs older than the retention (they are cheap to recreate)."""
    cutoff = now() - timedelta(hours=retention_hours)
    removed = 0
    for record in store.list_records():
        if record.replay_of and record.status not in ("running",) and record.created_at < cutoff:
            shutil.rmtree(store.run_dir(record.run_id), ignore_errors=True)
            removed += 1
    return removed
