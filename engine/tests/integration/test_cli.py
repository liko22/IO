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

from rw_engine.storage import migrate
from rw_engine.storage.db import create_db_engine

# keyring's own "fail" backend: any keyring use in the child raises instead of reaching the real
# Windows Credential Manager. Keys are injected instead.
FAIL_KEYRING = {"PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"}


def _isolated_env(tmp_path: Path, **overrides: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("RW_")}
    return {
        **env,
        **FAIL_KEYRING,
        "PYTHONUTF8": "1",
        "RW_DATA_DIR": str(tmp_path / "dane ąę"),
        "RW_DB_KEY": secrets.token_bytes(32).hex(),
        "RW_FIELD_KEY": secrets.token_bytes(32).hex(),
        **overrides,
    }


def _spawn(env_overrides: dict[str, str], tmp_path: Path, *extra: str) -> subprocess.Popen[str]:
    env = _isolated_env(tmp_path, **env_overrides)
    return subprocess.Popen(
        [sys.executable, "-m", "rw_engine.cli", "--port", "0", *extra],
        stdin=subprocess.PIPE,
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
        ready = json.loads(line)
        port = ready["port"]
        assert isinstance(port, int) and port > 0
        # On Windows the venv python.exe is a launcher that spawns the real interpreter, so the
        # reported pid can differ from proc.pid. It must still be a real process id.
        assert isinstance(ready["pid"], int) and ready["pid"] > 0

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
    proc = subprocess.run(
        [sys.executable, "-m", "rw_engine.cli", "--port", "0"],
        capture_output=True,
        text=True,
        env=_isolated_env(tmp_path),
        timeout=20,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == ""


@pytest.mark.timeout(30)
def test_engine_exits_when_stdin_closes(tmp_path: Path) -> None:
    proc = _spawn({"RW_SESSION_TOKEN": secrets.token_urlsafe(32)}, tmp_path, "--exit-on-stdin-eof")
    try:
        assert proc.stdout is not None and proc.stdin is not None
        json.loads(proc.stdout.readline())  # wait until ready
        proc.stdin.close()  # what happens when Electron dies
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def _run_once(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "rw_engine.cli", "--port", "0"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20,
        check=False,
    )


@pytest.mark.timeout(60)
def test_engine_creates_and_migrates_the_database(tmp_path: Path) -> None:
    env = _isolated_env(tmp_path, RW_SESSION_TOKEN=secrets.token_urlsafe(32))
    proc = _spawn(env, tmp_path, "--exit-on-stdin-eof")
    try:
        assert proc.stdout is not None and proc.stdin is not None
        json.loads(proc.stdout.readline())  # ready => DB opened and migrated
        proc.stdin.close()
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:
            proc.kill()

    db_file = Path(env["RW_DATA_DIR"]) / "rw.db"
    assert db_file.exists()
    assert not db_file.read_bytes().startswith(b"SQLite format 3")

    engine = create_db_engine(db_file, bytes.fromhex(env["RW_DB_KEY"]))
    assert migrate.current_revision(engine) == migrate.head_revision()
    engine.dispose()


@pytest.mark.timeout(60)
def test_wrong_db_key_refuses_to_start_with_the_code_only(tmp_path: Path) -> None:
    env = _isolated_env(tmp_path, RW_SESSION_TOKEN=secrets.token_urlsafe(32))
    first = _spawn(env, tmp_path, "--exit-on-stdin-eof")
    assert first.stdout is not None and first.stdin is not None
    json.loads(first.stdout.readline())
    first.stdin.close()
    assert first.wait(timeout=15) == 0

    wrong_key = secrets.token_bytes(32).hex()
    proc = _run_once({**env, "RW_DB_KEY": wrong_key})
    assert proc.returncode == 3
    assert proc.stdout == ""  # no port line: the supervisor reports a failed start
    assert "DB_KEY_INVALID" in proc.stderr
    assert wrong_key not in proc.stderr and env["RW_DB_KEY"] not in proc.stderr
    assert env["RW_DATA_DIR"] not in proc.stderr


@pytest.mark.timeout(30)
def test_without_injected_keys_the_keyring_is_used_and_failures_are_reported(tmp_path: Path) -> None:
    env = _isolated_env(tmp_path, RW_SESSION_TOKEN=secrets.token_urlsafe(32))
    del env["RW_DB_KEY"], env["RW_FIELD_KEY"]  # keyring path, but with the fail backend
    proc = _run_once(env)
    assert proc.returncode == 3
    assert "KEYSTORE_UNAVAILABLE" in proc.stderr
