"""Every route is public or declares exactly one permission, and every role gets exactly what the
matrix grants (TODO.md E3.4, AGENTS.md §6.8)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from rw_engine.api.app import ROUTERS
from rw_engine.api.permissions import PARTIAL_SESSION_ROUTES, PUBLIC_ROUTES, require
from rw_engine.api.session_deps import SESSION_HEADER
from rw_engine.auth import sessions
from rw_engine.auth.rbac import MATRIX, Permission
from rw_engine.auth.sessions import AuthContext, SessionPolicy
from rw_engine.enums import Role, SessionStage
from rw_engine.storage.models import User
from tests.frozen_clock import FrozenClock


@dataclass(frozen=True)
class RouteInfo:
    method: str
    path: str
    permissions: tuple[Permission, ...]
    partial: tuple[bool, ...]


def _markers(dependant: Any) -> Iterator[Any]:
    for dep in dependant.dependencies:
        if hasattr(dep.call, "required_permission"):
            yield dep.call
        yield from _markers(dep)


def _routes(app: FastAPI) -> list[RouteInfo]:
    """App-level routes plus every registered router's own routes (full paths, public API)."""
    candidates = [r for r in app.router.routes if isinstance(r, APIRoute)]
    candidates += [r for router in ROUTERS for r in router.routes if isinstance(r, APIRoute)]
    found = []
    for route in candidates:
        markers = list(_markers(route.dependant))
        for method in sorted(route.methods or ()):
            found.append(
                RouteInfo(
                    method,
                    route.path,
                    tuple(m.required_permission for m in markers),
                    tuple(m.allow_partial for m in markers),
                )
            )
    return found


def _openapi_operations(app: FastAPI) -> set[tuple[str, str]]:
    return {(m.upper(), path) for path, ops in app.openapi()["paths"].items() for m in ops}


@pytest.fixture
def app(client: TestClient) -> FastAPI:
    application: FastAPI = client.app  # type: ignore[assignment]
    return application


# --- introspection ------------------------------------------------------------------------------


def test_route_walk_sees_every_served_operation(app: FastAPI) -> None:
    """Fails if a router is included without being registered in ROUTERS."""
    walked = {(r.method, r.path) for r in _routes(app)}
    assert walked == _openapi_operations(app)


def test_every_route_is_public_or_requires_exactly_one_permission(app: FastAPI) -> None:
    problems = []
    for r in _routes(app):
        key = (r.method, r.path)
        if key in PUBLIC_ROUTES:
            if r.permissions:
                problems.append(f"{key} is public but declares {r.permissions}")
        elif len(r.permissions) != 1:
            problems.append(f"{key} must declare exactly one require(...), has {r.permissions}")
    assert problems == []


def test_public_routes_take_no_session(app: FastAPI) -> None:
    schema = app.openapi()["paths"]
    for method, path in PUBLIC_ROUTES:
        params = schema[path][method.lower()].get("parameters", [])
        assert not any(p["name"] == SESSION_HEADER for p in params), (method, path)


def test_listed_routes_exist_and_partial_routes_match(app: FastAPI) -> None:
    served = _openapi_operations(app)
    assert served >= PUBLIC_ROUTES
    assert served >= PARTIAL_SESSION_ROUTES
    partial = {(r.method, r.path) for r in _routes(app) if any(r.partial)}
    assert partial == PARTIAL_SESSION_ROUTES


# --- behaviour ----------------------------------------------------------------------------------


def _session_for(
    client: TestClient, clock: FrozenClock, role: Role, stage: SessionStage = SessionStage.FULL
) -> str:
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    policy: SessionPolicy = client.app.state.session_policy  # type: ignore[attr-defined]
    with Session(engine) as db, db.begin():
        user = User(login=f"user.{role.value.lower()}", display_name=role.value, password_hash="x", role=role)
        db.add(user)
        db.flush()
        return sessions.create(db, user_id=user.id, stage=stage, now=clock(), policy=policy)


@pytest.mark.parametrize("role", list(Role))
def test_each_role_on_each_protected_route(client: TestClient, clock: FrozenClock, role: Role) -> None:
    token = _session_for(client, clock, role)
    app: FastAPI = client.app  # type: ignore[assignment]
    protected = [r for r in _routes(app) if (r.method, r.path) not in PUBLIC_ROUTES]
    assert protected
    for r in protected:
        if r.path == "/auth/logout":
            continue  # would end the session the loop uses; covered in test_auth_api
        resp = client.request(
            r.method, r.path.replace("{", "").replace("}", ""), headers={SESSION_HEADER: token}, json={}
        )
        if role in MATRIX[r.permissions[0]]:
            assert resp.status_code != 403, (role, r, resp.text)
        else:
            assert resp.status_code == 403, (role, r, resp.text)
            assert resp.json() == {"code": "AUTH_FORBIDDEN", "params": {"permission": r.permissions[0].value}}


@pytest.mark.parametrize("role", list(Role))
def test_me_for_every_role(client: TestClient, clock: FrozenClock, role: Role) -> None:
    resp = client.get("/auth/me", headers={SESSION_HEADER: _session_for(client, clock, role)})
    assert resp.status_code == 200
    assert resp.json()["role"] == role.value


def _probe_router() -> APIRouter:
    """One route per permission, to exercise require() for permissions whose real routes come later."""
    router = APIRouter(prefix="/_probe")
    for permission in Permission:
        router.add_api_route(f"/{permission.value}", _probe_handler(permission), methods=["GET"])
    return router


def _probe_handler(permission: Permission) -> Any:
    # Default-value Depends: string annotations can't see this function's local `permission`.
    def handler(context: AuthContext = Depends(require(permission))) -> dict[str, str]:
        return {"role": context.role.value}

    return handler


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("permission", list(Permission))
def test_every_role_permission_pair_matches_the_matrix(
    client: TestClient, clock: FrozenClock, role: Role, permission: Permission
) -> None:
    client.app.include_router(_probe_router())  # type: ignore[attr-defined]
    resp = client.get(
        f"/_probe/{permission.value}", headers={SESSION_HEADER: _session_for(client, clock, role)}
    )
    if role in MATRIX[permission]:
        assert resp.status_code == 200, resp.text
    else:
        assert resp.status_code == 403
        assert resp.json()["code"] == "AUTH_FORBIDDEN"


def test_checks_happen_in_order(client: TestClient, clock: FrozenClock) -> None:
    client.app.include_router(_probe_router())  # type: ignore[attr-defined]
    url = "/_probe/users.manage"
    assert client.get(url).json()["code"] == "AUTH_SESSION_REQUIRED"  # 401 before 403
    partial = _session_for(client, clock, Role.OPERATOR, SessionStage.PASSWORD_OK)
    assert client.get(url, headers={SESSION_HEADER: partial}).json()["code"] == "AUTH_SECOND_FACTOR_REQUIRED"


def test_role_changes_take_effect_on_the_next_request(client: TestClient, clock: FrozenClock) -> None:
    client.app.include_router(_probe_router())  # type: ignore[attr-defined]
    token = _session_for(client, clock, Role.ADMIN)
    url, headers = "/_probe/users.manage", {SESSION_HEADER: token}
    assert client.get(url, headers=headers).status_code == 200
    engine: Engine = client.app.state.db  # type: ignore[attr-defined]
    with Session(engine) as db, db.begin():
        db.query(User).filter(User.login == "user.admin").one().role = Role.OPERATOR
    assert client.get(url, headers=headers).status_code == 403


#: WebSocket routes check their session and permission themselves (headers can't carry tokens);
#: each one listed here has its own auth tests. A new WebSocket route fails this test until it is
#: reviewed and added.
REVIEWED_WEBSOCKET_ROUTES = {"/ws/events"}  # tests/integration/test_events_ws.py


def test_every_websocket_route_is_reviewed(app: FastAPI) -> None:
    from fastapi.routing import APIWebSocketRoute
    from starlette.routing import WebSocketRoute

    candidates = [*app.router.routes, *(r for router in ROUTERS for r in router.routes)]
    found = {r.path for r in candidates if isinstance(r, APIWebSocketRoute | WebSocketRoute)}
    assert found == REVIEWED_WEBSOCKET_ROUTES
