"""CLI entrypoint for running the VaultStep POC server."""

from __future__ import annotations

import os
from app.server import create_server


def main() -> None:
    host = os.environ.get("VAULTSTEP_HOST", "127.0.0.1")
    port = int(os.environ.get("VAULTSTEP_PORT", "8080"))
    server = create_server(host=host, port=port, quiet=False)
    print(f"VaultStep running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down VaultStep...")
        server.server_close()


if __name__ == "__main__":
    main()
