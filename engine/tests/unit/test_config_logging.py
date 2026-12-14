from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from rw_engine.config import Settings
from rw_engine.logging_setup import RedactingJsonFormatter, redact


def test_settings_read_env_with_polish_diacritics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "Pulpit" / "Materiały źródłowe ąęś"
    monkeypatch.setenv("RW_DATA_DIR", str(data_dir))
    monkeypatch.setenv("RW_PORT", "0")
    monkeypatch.setenv("RW_LOG_LEVEL", "DEBUG")
    settings = Settings()
    assert settings.data_dir == data_dir
    assert settings.log_level == "DEBUG"
    assert settings.host == "127.0.0.1"


def test_settings_reject_invalid_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RW_PORT", "70000")
    with pytest.raises(ValueError, match="port"):
        Settings()


def test_session_token_is_not_shown_in_repr() -> None:
    settings = Settings(session_token="s" * 40)  # type: ignore[arg-type]
    assert "s" * 40 not in repr(settings)


@pytest.mark.parametrize(
    "text",
    [
        "PESEL 44051401359",
        "tel. +48 600 700 800",
        "konto 61 1090 1014 0000 0712 1981 2874",
        "mail jan.kowalski@example.com",
        "Authorization: Bearer abc.def-ghi",
    ],
)
def test_redact_masks_sensitive_patterns(text: str) -> None:
    out = redact(text)
    assert "[REDACTED]" in out
    assert not any(ch.isdigit() for ch in out.split("[REDACTED]")[-1].strip())


def test_redact_keeps_ordinary_numbers() -> None:
    assert redact("job 42 took 1234 ms") == "job 42 took 1234 ms"


def test_formatter_redacts_secrets_extras_and_exceptions() -> None:
    formatter = RedactingJsonFormatter(secrets=("tok-secret-value",))
    try:
        raise ValueError("bad PESEL 44051401359")
    except ValueError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "token=%s", ("tok-secret-value",), None)
        import sys

        record.exc_info = sys.exc_info()
    record.job_id = 7
    line = formatter.format(record)
    payload = json.loads(line)
    assert "tok-secret-value" not in line
    assert "44051401359" not in line
    assert payload["job_id"] == 7
    assert payload["level"] == "ERROR"
