"""CLI entrypoint for running the VaultStep POC server."""

from __future__ import annotations

import os
from app.server import create_server
from app.telemetry import configure_logging, get_logger, otel_status


def main() -> None:
    configure_logging()
    log = get_logger("main")
    host = os.environ.get("VAULTSTEP_HOST", "127.0.0.1")
    port = int(os.environ.get("VAULTSTEP_PORT", "8080"))
    server = create_server(host=host, port=port, quiet=False)
    status = otel_status()
    log.info(
        "VaultStep running at http://%s:%d (log_level=%s, log_format=%s, otel_enabled=%s)",
        host,
        port,
        status["log_level"],
        status["log_format"],
        status["otel_enabled"],
        extra={"event": "server.start"},
    )
    print(f"VaultStep running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down VaultStep...", extra={"event": "server.stop"})
        print("\nShutting down VaultStep...")
        server.server_close()


if __name__ == "__main__":
    main()
