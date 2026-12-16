"""`rw-openapi` (E1.3): dumps the engine's OpenAPI spec for the desktop type generator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rw_engine.api import openapi_dump
from tests.keyring_memory import MemoryKeyring


def test_spec_covers_every_router_and_schema(tmp_path: Path) -> None:
    spec = openapi_dump.build_spec(scratch_parent=tmp_path)
    assert spec["info"]["title"] == "RW Anonimizator engine"
    for path in ("/health", "/setup/status", "/auth/login", "/auth/totp/verify", "/admin/users"):
        assert path in spec["paths"], path
    assert "HealthResponse" in spec["components"]["schemas"]


def test_spec_is_deterministic_and_leaves_nothing_behind(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    first = openapi_dump.build_spec(scratch_parent=tmp_path)
    second = openapi_dump.build_spec(scratch_parent=tmp_path)
    assert first == second
    # The throwaway DB dir is gone and no key went to the keyring: keys are injected.
    assert list(tmp_path.iterdir()) == []
    assert memory_keyring.store == {}


def test_main_prints_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert openapi_dump.main([]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["paths"]["/health"]
    assert out.endswith("\n")
