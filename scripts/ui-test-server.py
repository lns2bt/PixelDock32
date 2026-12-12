#!/usr/bin/env python3
"""Local UI fixture: isolated temporary data, mock LEDs, no network/sensor polls."""

import os
from pathlib import Path
import socket
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with tempfile.TemporaryDirectory(prefix="pixeldock-ui-") as directory:
        os.environ.update(
            LED_TRANSPORT="mock", DHT_ENABLED="false",
            DATABASE_URL="sqlite+aiosqlite:///" + directory + "/test.db",
            ASSET_DIRECTORY=directory + "/assets", MAPPING_STATE_FILE=directory + "/mapping.json",
            SECRET_KEY="local-ui-test-only", ADMIN_USERNAME="admin", ADMIN_PASSWORD="local-ui-test-only",
        )
        # Exercise the separate HTTPS service on loopback with an ephemeral
        # identity. Never load a real Connect key or bind to a LAN interface.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            os.environ.update(CONNECT_BIND="127.0.0.1/32", CONNECT_PORT=str(sock.getsockname()[1]),
                              CONNECT_DIRECTORY=directory + "/connect")
        import app.main as app_main
        from app.connect import initialize
        import uvicorn

        initialize(app_main.settings)

        class ExternalFixture:
            def __init__(self, settings):
                self.cache = {}
                self.settings = settings
                self._tasks = []
                self._running = False

            async def start(self):
                self._running = True

            async def stop(self):
                self._running = False

        app_main.ExternalDataService = ExternalFixture
        uvicorn.run(app_main.app, host="127.0.0.1", port=8765, log_level="warning")


if __name__ == "__main__":
    main()
