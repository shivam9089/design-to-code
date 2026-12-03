"""In-process event bus for run progress, with persistence to events.jsonl.

Subscribers get the full history first (so a page refresh or reconnect shows everything),
then live events until the run finishes. After a server restart, history comes from disk, and
a run that is still active (paused for the user, or resumed) keeps numbering from there.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

from app.runs.models import ACTIVE_STATUSES, TERMINAL_EVENT, EventType, RunEvent
from app.runs.store import RunNotFoundError, RunStore


class EventBus:
    def __init__(self, store: RunStore):
        self._store = store
        self._history: dict[str, list[RunEvent]] = defaultdict(list)
        self._subscribers: dict[str, set[asyncio.Queue[RunEvent]]] = defaultdict(set)

    def _loaded(self, run_id: str) -> list[RunEvent]:
        """In-memory history, loaded from disk the first time (e.g. after a restart)."""
        if run_id not in self._history:
            self._history[run_id] = self._store.load_events(run_id)
        return self._history[run_id]

    def _active(self, run_id: str) -> bool:
        try:
            return self._store.load_record(run_id).status in ACTIVE_STATUSES
        except RunNotFoundError:
            return False

    def publish(self, run_id: str, type: EventType, data: dict[str, Any] | None = None) -> RunEvent:
        history = self._loaded(run_id)
        event = RunEvent(seq=len(history) + 1, type=type, data=data or {})
        history.append(event)
        self._store.append_jsonl(run_id, "events.jsonl", event.model_dump_json())
        for queue in self._subscribers[run_id]:
            queue.put_nowait(event)
        return event

    def history(self, run_id: str) -> list[RunEvent]:
        if run_id not in self._history:
            return self._store.load_events(run_id)
        return list(self._history[run_id])

    async def subscribe(self, run_id: str, after_seq: int = 0) -> AsyncIterator[RunEvent]:
        queue: asyncio.Queue[RunEvent] = asyncio.Queue()
        self._subscribers[run_id].add(queue)
        try:
            last_seq = after_seq
            for event in self.history(run_id):
                if event.seq > last_seq:
                    last_seq = event.seq
                    yield event
                    if event.type == TERMINAL_EVENT:
                        return
            if run_id not in self._history and not self._active(run_id):
                return  # finished (possibly before a restart): history is all there is
            self._loaded(run_id)
            while True:
                event = await queue.get()
                if event.seq <= last_seq:
                    continue
                last_seq = event.seq
                yield event
                if event.type == TERMINAL_EVENT:
                    return
        finally:
            self._subscribers[run_id].discard(queue)
