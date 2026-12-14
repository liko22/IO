"""Error codes returned by the API. The UI translates codes to Polish (AGENTS.md §7)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    AUTH_TOKEN_MISSING = "AUTH_TOKEN_MISSING"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    REQUEST_INVALID = "REQUEST_INVALID"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ApiError(Exception):
    """Raise from services/routers; rendered as `{"code", "params"}` with the given HTTP status."""

    def __init__(self, status: int, code: ErrorCode, params: dict[str, Any] | None = None) -> None:
        super().__init__(code.value)
        self.status = status
        self.code = code
        self.params = params or {}


def error_body(code: ErrorCode, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"code": code.value, "params": params or {}}
