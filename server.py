from __future__ import annotations

import os
import socket
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
for path in (ROOT / "backend", ROOT / "packages" / "amp-select"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from runtime.logging_config import configure_logging, get_logger  # noqa: E402

configure_logging()
logger = get_logger("ampilot.launcher")

from backend.server import app  # noqa: E402, F401

if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    max_attempts = max(1, int(os.environ.get("PORT_SCAN_LIMIT", "50")))
    last_error = ""
    for _attempt in range(max_attempts):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((host, port))
            break
        except socket.error as exc:
            last_error = str(exc)
            logger.warning(
                "Requested port is unavailable; trying the next port.",
                extra={"event": "server.port_unavailable", "host": host, "port": port, "error": last_error},
            )
            port += 1
    else:
        raise RuntimeError(f"No available port found for {host} starting at {os.environ.get('PORT', '8000')} after {max_attempts} attempt(s): {last_error}")
    logger.info(
        "Server startup requested.",
        extra={"event": "server.start", "host": host, "port": port, "url": f"http://localhost:{port}"},
    )
    uvicorn.run("backend.server:app", host=host, port=port, reload=False, access_log=False, log_config=None, timeout_graceful_shutdown=5)
