"""`rw-engine` entry point.

Contract with the Electron main process (apps/desktop/src/main/engine.ts):
- the launch token arrives in env `RW_SESSION_TOKEN`;
- `--port 0` picks a free port; once the server is accepting connections, exactly one line
  `{"port": N, "pid": P}` is written to stdout. All logging goes to stderr;
- on startup the encrypted DB is opened and migrated; if that fails (wrong/missing key, keyring
  unavailable) the error code is logged to stderr and the process exits with status 3;
- with `--exit-on-stdin-eof` the engine shuts down when its stdin closes. Electron keeps the write
  end of that pipe open, so if Electron dies for any reason (even a hard crash), the engine follows
  instead of lingering as an orphan.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading

import uvicorn

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.errors import EngineError
from rw_engine.logging_setup import configure_logging

log = logging.getLogger(__name__)


class _EngineServer(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, *, exit_on_stdin_eof: bool) -> None:
        super().__init__(config)
        self._exit_on_stdin_eof = exit_on_stdin_eof

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if not sockets or self.should_exit:
            return
        port = sockets[0].getsockname()[1]
        sys.stdout.write(json.dumps({"port": port, "pid": os.getpid()}) + "\n")
        sys.stdout.flush()
        if self._exit_on_stdin_eof:
            threading.Thread(target=self._watch_stdin, name="stdin-watchdog", daemon=True).start()

    def _watch_stdin(self) -> None:
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except OSError:
            pass
        log.info("stdin closed; shutting down")
        self.should_exit = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rw-engine")
    parser.add_argument("--port", type=int, default=None, help="0 = pick a free port")
    parser.add_argument(
        "--exit-on-stdin-eof", action="store_true", help="shut down when stdin closes (parent died)"
    )
    args = parser.parse_args(argv)

    overrides = {"port": args.port} if args.port is not None else {}
    settings = Settings(**overrides)
    if settings.session_token is None:
        sys.stderr.write("RW_SESSION_TOKEN is not set; refusing to start.\n")
        return 2

    token = settings.session_token.get_secret_value()
    configure_logging(settings.log_level, secrets=(token,))
    try:
        app = create_app(settings)
    except EngineError as exc:
        # Only the code: never paths, keys or exception text (AGENTS.md §6.4). No port line follows,
        # so the Electron supervisor reports a failed start.
        log.error("engine startup failed", extra={"code": exc.code.value})
        return 3

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((settings.host, settings.port))
    config = uvicorn.Config(app, log_config=None, access_log=False, lifespan="on", ws="auto")
    _EngineServer(config, exit_on_stdin_eof=args.exit_on_stdin_eof).run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
