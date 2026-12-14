"""`rw-engine` entry point.

Contract with the Electron main process (apps/desktop/src/main/engine.ts):
- the launch token arrives in env `RW_SESSION_TOKEN`;
- `--port 0` picks a free port; once the server is accepting connections, exactly one line
  `{"port": N}` is written to stdout. All logging goes to stderr.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys

import uvicorn

from rw_engine.api.app import create_app
from rw_engine.config import Settings
from rw_engine.logging_setup import configure_logging


class _ReadySignallingServer(uvicorn.Server):
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if sockets and not self.should_exit:
            port = sockets[0].getsockname()[1]
            sys.stdout.write(json.dumps({"port": port}) + "\n")
            sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rw-engine")
    parser.add_argument("--port", type=int, default=None, help="0 = pick a free port")
    args = parser.parse_args(argv)

    overrides = {"port": args.port} if args.port is not None else {}
    settings = Settings(**overrides)
    if settings.session_token is None:
        sys.stderr.write("RW_SESSION_TOKEN is not set; refusing to start.\n")
        return 2

    token = settings.session_token.get_secret_value()
    configure_logging(settings.log_level, secrets=(token,))
    app = create_app(settings)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((settings.host, settings.port))
    config = uvicorn.Config(app, log_config=None, access_log=False, lifespan="on", ws="auto")
    _ReadySignallingServer(config).run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
