"""Start the localhost-only authenticated intake API."""

import argparse
import os
from pathlib import Path

from migration_intake.api import create_server
from workflow_cli import LazyAnalyst


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the local migration intake API")
    parser.add_argument("--state-dir", type=Path, default=Path(".local_state"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    key = os.environ.get("INTAKE_API_KEY", "")
    if len(key) < 24:
        parser.exit(2, "INTAKE_API_KEY must contain at least 24 characters\n")
    server = create_server("127.0.0.1", args.port, args.state_dir, key, LazyAnalyst)
    print(f"Intake API listening at http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
