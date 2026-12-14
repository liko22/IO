"""Starts the real `rw-engine` process exactly the way Electron does (E0.2 / E0.4 contract)."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest


def _spawn(env_overrides: dict[str, str], tmp_path: Path) -> subprocess.Popen[str]:
    env = {**os.environ, "PYTHONUTF8": "1", "RW_DATA_DIR": str(tmp_path / "dane ąę"), **env_overrides}
    return subprocess.Popen(
        [sys.executable, "-m", "rw_engine.cli", "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )


@pytest.mark.timeout(30)
def test_engine_prints_port_and_serves_health(tmp_path: Path) -> None:
    token = secrets.token_urlsafe(32)
    proc = _spawn({"RW_SESSION_TOKEN": token}, tmp_path)
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        port = json.loads(line)["port"]
        assert isinstance(port, int) and port > 0

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/health", headers={"Authorization": f"Bearer {token}"}
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert json.load(resp)["status"] == "ok"

        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
        assert err.value.code == 401
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.mark.timeout(30)
def test_engine_refuses_to_start_without_token(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "RW_SESSION_TOKEN"}
    proc = subprocess.run(
        [sys.executable, "-m", "rw_engine.cli", "--port", "0"],
        capture_output=True,
        text=True,
        env={**env, "RW_DATA_DIR": str(tmp_path)},
        timeout=20,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == ""
