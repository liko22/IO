"""`WS /ws/events` (TODO.md E6.3): tokens as subprotocols, session checks, per-user filtering, and
live progress from a real job."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.enums import JobStatus, Role, SessionStage
from rw_engine.pipeline.events import EventHub, JobEvent
from rw_engine.pipeline.runner import JobRunner
from rw_engine.pipeline.stages import Pipeline
from tests.frozen_clock import FrozenClock
from tests.media import MediaFixtures
from tests.sessions_helper import login_headers, session_token

URL = "/ws/events"


@pytest.fixture
def live(settings: Settings, clock: FrozenClock) -> Iterator[TestClient]:
    """No default Authorization header: tokens travel as subprotocols, like from a browser."""
    with TestClient(create_app(settings, clock=clock, pipeline=Pipeline())) as client:
        yield client


def _protocols(launch: str | None, session: str | None) -> list[str]:
    offered = ["rw.v1"]
    if launch is not None:
        offered.append(f"rw.bearer.{launch}")
    if session is not None:
        offered.append(f"rw.session.{session}")
    return offered


def _hub(client: TestClient) -> EventHub:
    hub: EventHub = client.app.state.events  # type: ignore[attr-defined]
    return hub


def _event(job_id: int, owner: int, status: str = "RUNNING") -> JobEvent:
    return JobEvent(job_id, owner, True, {"id": job_id, "status": status})


@contextmanager
def _connect(client: TestClient, protocols: list[str]) -> Iterator[Any]:
    """Connects and waits for `ready`: from then on, published events are delivered."""
    with client.websocket_connect(URL, subprotocols=protocols) as ws:
        assert ws.receive_json() == {"type": "ready"}
        yield ws


def _closed_with(client: TestClient, protocols: list[str]) -> int:
    with (
        pytest.raises(WebSocketDisconnect) as info,
        client.websocket_connect(URL, subprotocols=protocols) as ws,
    ):
        ws.receive_json()
    return info.value.code


# --- authentication -----------------------------------------------------------------------------


def test_connects_with_both_tokens_as_subprotocols(live: TestClient, clock: FrozenClock, token: str) -> None:
    user_id, session = session_token(live, clock, Role.OPERATOR)
    with _connect(live, _protocols(token, session)) as ws:
        assert ws.accepted_subprotocol == "rw.v1"  # tokens are never echoed back
        _hub(live).publish(_event(1, user_id))
        assert ws.receive_json() == {"type": "job", "job": {"id": 1, "status": "RUNNING"}}


@pytest.mark.parametrize("launch", [None, "x" * 43])
def test_missing_or_wrong_launch_token(live: TestClient, clock: FrozenClock, launch: str | None) -> None:
    _, session = session_token(live, clock, Role.OPERATOR)
    assert _closed_with(live, _protocols(launch, session)) == 4401


def test_missing_or_bad_session(live: TestClient, token: str) -> None:
    assert _closed_with(live, _protocols(token, None)) == 4401
    assert _closed_with(live, _protocols(token, "nie-ma-takiej-sesji")) == 4401


def test_session_before_totp_is_refused(live: TestClient, clock: FrozenClock, token: str) -> None:
    _, session = session_token(live, clock, Role.ADMIN, stage=SessionStage.PASSWORD_OK)
    assert _closed_with(live, _protocols(token, session)) == 4403


def test_protocol_version_is_required(live: TestClient, clock: FrozenClock, token: str) -> None:
    _, session = session_token(live, clock, Role.OPERATOR)
    assert _closed_with(live, [f"rw.bearer.{token}", f"rw.session.{session}"]) == 4400


def test_header_bearer_still_works_for_websockets(live: TestClient, clock: FrozenClock, token: str) -> None:
    _, session = session_token(live, clock, Role.OPERATOR)
    headers = {"Authorization": f"Bearer {token}"}
    with live.websocket_connect(URL, subprotocols=_protocols(None, session), headers=headers) as ws:
        assert ws.accepted_subprotocol == "rw.v1"
        assert ws.receive_json() == {"type": "ready"}


def test_http_requests_ignore_the_subprotocol_header(live: TestClient, token: str) -> None:
    """The subprotocol bearer is for WebSocket upgrades only."""
    resp = live.get("/health", headers={"Sec-WebSocket-Protocol": f"rw.bearer.{token}"})
    assert resp.status_code == 401


# --- filtering and re-checks --------------------------------------------------------------------


def test_operators_receive_only_their_own_jobs(live: TestClient, clock: FrozenClock, token: str) -> None:
    me, session = session_token(live, clock, Role.OPERATOR, login="ja.sam")
    other, _ = session_token(live, clock, Role.OPERATOR, login="ktos.inny")
    with _connect(live, _protocols(token, session)) as ws:
        _hub(live).publish(_event(1, other))
        _hub(live).publish(_event(2, me))
        assert ws.receive_json()["job"]["id"] == 2


def test_editors_receive_every_job(live: TestClient, clock: FrozenClock, token: str) -> None:
    operator, _ = session_token(live, clock, Role.OPERATOR)
    _, session = session_token(live, clock, Role.EDITOR)
    with _connect(live, _protocols(token, session)) as ws:
        _hub(live).publish(_event(5, operator))
        assert ws.receive_json()["job"]["id"] == 5


def test_expired_session_closes_the_socket(live: TestClient, clock: FrozenClock, token: str) -> None:
    user_id, session = session_token(live, clock, Role.OPERATOR)
    with _connect(live, _protocols(token, session)) as ws:
        clock.advance(hours=13)  # past the absolute session lifetime
        _hub(live).publish(_event(1, user_id))
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4401


def test_watching_events_does_not_keep_a_session_alive(
    live: TestClient, clock: FrozenClock, token: str
) -> None:
    """Only user activity slides the idle window; events alone must let the session expire."""
    user_id, session = session_token(live, clock, Role.OPERATOR)
    with _connect(live, _protocols(token, session)) as ws:
        for _ in range(3):  # 12 min: still within the 15 min idle limit
            clock.advance(minutes=4)
            _hub(live).publish(_event(1, user_id))
            assert ws.receive_json()["job"]["id"] == 1
        clock.advance(minutes=4)  # 16 min with no request: past the 15 min idle limit
        _hub(live).publish(_event(1, user_id))
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4401


# --- a real job ---------------------------------------------------------------------------------


def test_live_progress_of_a_real_job(
    live: TestClient, clock: FrozenClock, token: str, media: MediaFixtures
) -> None:
    _, headers = login_headers(live, clock, Role.OPERATOR)
    session = headers["X-RW-Session"]
    received: list[dict[str, Any]] = []
    with _connect(live, _protocols(token, session)) as ws:
        resp = live.post(
            "/jobs",
            json={"path": str(media.path("tone_44k.mp3")), "settings": {"faces": False}},
            headers={**headers, "Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        while not received or received[-1]["status"] not in ("DONE", "FAILED", "CANCELLED"):
            message = ws.receive_json()
            assert message["type"] == "job"
            received.append(message["job"])
    runner: JobRunner = live.app.state.runner  # type: ignore[attr-defined]
    assert runner.join(30)
    assert received[0]["status"] == "RUNNING"
    assert received[-1]["status"] == JobStatus.DONE.value
    assert received[-1]["output_ready"] is True
    stages = [m["stage"] for m in received if m["stage"]]
    assert list(dict.fromkeys(stages)) == ["PROBE", "ANALYZE_VIDEO", "ANALYZE_AUDIO", "RENDER"]
    progress = [m["progress"] for m in received]
    assert progress == sorted(progress)  # never goes backwards
    assert all("Nagrania" not in str(m) and m["source_name"][:8] == "tone_44k" for m in received)
