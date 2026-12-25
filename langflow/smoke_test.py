"""Run the exported Langflow graph against a disposable local API state."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from migration_intake.api import create_server  # noqa: E402
from test_workflow import FakeAnalyst  # noqa: E402


def main() -> None:
    key = "smoke-test-key-at-least-24-characters"
    with tempfile.TemporaryDirectory() as directory:
        server = create_server("127.0.0.1", 8765, Path(directory) / "state", key, FakeAnalyst)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            env = {**os.environ, "INTAKE_API_KEY": key}
            def run(command):
                result = subprocess.run(
                    [str(ROOT / "langflow/.venv/bin/python"), "-m", "lfx", "run",
                     str(ROOT / "langflow/migration-intake-review.json"), json.dumps(command)],
                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=120, check=False)
                if result.returncode:
                    raise AssertionError(f"Langflow run failed: {result.returncode}\n{result.stdout[-1500:]}\n{result.stderr[-1500:]}")
                payload = json.loads(result.stdout)
                if not payload.get("success") or "Error:" in payload.get("result", ""):
                    raise AssertionError(f"Langflow returned an error: {payload}")
                return payload["result"].replace("\\_", "_")

            started = run({"action": "start", "document": "application container ready no OS control"})
            if "waiting_approval" not in started or "AKS" not in started:
                raise AssertionError("Langflow did not return the pending AKS review")
            match = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", started)
            if match is None:
                raise AssertionError("Langflow did not return a run ID")
            run_id = match.group()
            if "waiting_approval" not in run({"action": "status", "run_id": run_id}):
                raise AssertionError("Langflow status failed")
            final = run({"action": "resume", "run_id": run_id, "response": {"action": "approve"}})
            if "approved" not in final or "AKS" not in final:
                raise AssertionError("Langflow approval failed")
            print("Langflow export started, inspected, and approved a disposable AKS review")
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == "__main__":
    main()
