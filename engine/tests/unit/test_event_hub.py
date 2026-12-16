"""Job event hub (TODO.md E6.3): thread → asyncio delivery, coalescing of progress events."""

from __future__ import annotations

import asyncio
import threading

from rw_engine.pipeline.events import EventHub, JobEvent, Subscription


def _event(job_id: int, *, status: bool = False, progress: float = 0.0) -> JobEvent:
    return JobEvent(job_id, owner_id=1, status_change=status, payload={"id": job_id, "progress": progress})


def test_events_published_from_another_thread_arrive_in_order() -> None:
    async def scenario() -> list[JobEvent]:
        hub = EventHub()
        subscription = hub.subscribe(asyncio.get_running_loop())
        sent = [_event(1, status=True), _event(2, status=True), _event(1, status=True)]

        def publish_all() -> None:
            for event in sent:
                hub.publish(event)

        worker = threading.Thread(target=publish_all)
        worker.start()
        worker.join()
        return [await asyncio.wait_for(subscription.get(), 5) for _ in sent]

    received = asyncio.run(scenario())
    assert [e.job_id for e in received] == [1, 2, 1]


def test_undelivered_progress_is_replaced_by_newer_progress_of_the_same_job() -> None:
    async def scenario() -> list[JobEvent]:
        subscription = Subscription(asyncio.get_running_loop())
        for i in range(100):
            subscription.put(_event(1, progress=i / 100))
            subscription.put(_event(2, progress=i / 100))
        subscription.put(_event(1, status=True))
        assert subscription.pending() == 3
        return [await subscription.get() for _ in range(3)]

    received = asyncio.run(scenario())
    assert [(e.job_id, e.status_change, e.payload["progress"]) for e in received] == [
        (1, False, 0.99),
        (2, False, 0.99),
        (1, True, 0.0),
    ]


def test_status_changes_are_never_dropped() -> None:
    async def scenario() -> int:
        subscription = Subscription(asyncio.get_running_loop())
        for _ in range(50):
            subscription.put(_event(1, status=True))
            subscription.put(_event(1))
        return subscription.pending()

    assert asyncio.run(scenario()) == 51  # 50 status changes + the newest progress


def test_unsubscribed_clients_get_nothing() -> None:
    async def scenario() -> int:
        hub = EventHub()
        subscription = hub.subscribe(asyncio.get_running_loop())
        hub.unsubscribe(subscription)
        hub.publish(_event(1, status=True))
        await asyncio.sleep(0)
        return subscription.pending()

    assert asyncio.run(scenario()) == 0


def test_a_closed_loop_unsubscribes_itself() -> None:
    hub = EventHub()
    loop = asyncio.new_event_loop()
    hub.subscribe(loop)
    loop.close()
    hub.publish(_event(1, status=True))  # must not raise
    hub.publish(_event(1, status=True))
    assert not hub._subscribers
