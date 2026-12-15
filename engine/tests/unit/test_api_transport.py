from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from fastapi.testclient import TestClient

from rw_engine import __version__
from rw_engine.api.app import create_app
from rw_engine.config import Settings


def test_health_with_token(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": __version__}


def test_health_without_token_is_401(anon_client: TestClient) -> None:
    resp = anon_client.get("/health")
    assert resp.status_code == 401
    assert resp.json() == {"code": "AUTH_TOKEN_MISSING", "params": {}}


def test_wrong_token_is_401(anon_client: TestClient) -> None:
    resp = anon_client.get("/health", headers={"Authorization": "Bearer " + "x" * 43})
    assert resp.status_code == 401
    assert resp.json()["code"] == "AUTH_TOKEN_INVALID"


def test_non_bearer_scheme_is_rejected(anon_client: TestClient, token: str) -> None:
    resp = anon_client.get("/health", headers={"Authorization": f"Basic {token}"})
    assert resp.status_code == 401


def test_unknown_route_is_404_with_code(client: TestClient) -> None:
    resp = client.get("/nope")
    assert resp.status_code == 404
    assert resp.json()["code"] == "NOT_FOUND"


def test_declared_body_over_limit_is_413(client: TestClient) -> None:
    resp = client.post("/health", content=b"x" * 2048)
    assert resp.status_code == 413
    assert resp.json()["code"] == "REQUEST_TOO_LARGE"


def test_streamed_body_over_limit_is_413(settings: Settings, token: str) -> None:
    app = create_app(settings)

    @app.post("/echo-size")
    async def echo_size(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    def chunks() -> Iterator[bytes]:
        for _ in range(4):
            yield b"x" * 512

    assert client.post("/echo-size", content=b"x" * 512).json() == {"size": 512}
    resp = client.post("/echo-size", content=chunks())
    assert resp.status_code == 413
    assert resp.json()["code"] == "REQUEST_TOO_LARGE"


def test_cors_preflight_from_renderer_origin_needs_no_token(anon_client: TestClient) -> None:
    resp = anon_client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_foreign_origin(anon_client: TestClient) -> None:
    resp = anon_client.options(
        "/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in resp.headers


def test_cors_allows_the_user_session_header(anon_client: TestClient) -> None:
    # The launch token uses Authorization; the user session token travels in X-RW-Session.
    resp = anon_client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization, x-rw-session",
        },
    )
    assert resp.status_code == 200
    allowed = resp.headers["access-control-allow-headers"].lower()
    assert "x-rw-session" in allowed
