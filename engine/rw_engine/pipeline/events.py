"""Job events from the worker thread to WebSocket clients (TODO.md E6.3).

`EventHub.publish` is called from the runner's thread; each subscriber lives on the asyncio loop
that serves its WebSocket, so events are handed over with `call_soon_threadsafe`.

A slow client can't make memory grow: a progress event replaces that job's still-undelivered
progress event (only the newest matters). Status changes are never dropped or merged.
"""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class JobEvent:
    job_id: int
    owner_id: int  # who created the job: decides who may receive it
    status_change: bool  # True: QUEUED/RUNNING/DONE/…; False: progress within a stage
    payload: dict[str, Any]  # the job as the API shows it (no paths, no content)


class Subscription:
    """One WebSocket's event queue. Methods other than `get` run on the subscriber's loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self._pending: deque[JobEvent] = deque()
        self._ready = asyncio.Event()

    def put(self, event: JobEvent) -> None:
        if not event.status_change:
            stale = [e for e in self._pending if not e.status_change and e.job_id == event.job_id]
            for old in stale:
                self._pending.remove(old)
        self._pending.append(event)
        self._ready.set()

    def pending(self) -> int:
        return len(self._pending)

    async def get(self) -> JobEvent:
        while not self._pending:
            self._ready.clear()
            await self._ready.wait()
        return self._pending.popleft()


class EventHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[Subscription] = set()

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> Subscription:
        subscription = Subscription(loop)
        with self._lock:
            self._subscribers.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            self._subscribers.discard(subscription)

    def publish(self, event: JobEvent) -> None:
        """Thread-safe; never blocks the caller."""
        with self._lock:
            subscribers = list(self._subscribers)
        for subscription in subscribers:
            try:
                subscription.loop.call_soon_threadsafe(subscription.put, event)
            except RuntimeError:  # that loop has closed: the client is gone
                self.unsubscribe(subscription)
