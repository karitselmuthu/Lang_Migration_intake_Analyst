import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from migration_intake.api import create_server
from migration_intake.langchain_step import IntakeError
from test_workflow import FakeAnalyst


KEY = "local-test-key-with-at-least-24-chars"


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = create_server("127.0.0.1", 0, Path(self.temp.name) / "state", KEY, FakeAnalyst)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, method, path, body=None, key=KEY, content_type="application/json"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Content-Type": content_type}
        if key is not None:
            headers["Authorization"] = "Bearer " + key
        connection.request(method, path, body=json.dumps(body).encode() if isinstance(body, (dict, list)) else body,
                           headers=headers)
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result

    def test_auth_and_local_bind(self):
        self.assertEqual(self.request("POST", "/runs", {"document": "application"}, None)[0], 401)
        self.assertEqual(self.request("POST", "/runs", {"document": "application"}, "wrong")[0], 401)
        with self.assertRaises(ValueError):
            create_server("0.0.0.0", 0, Path(self.temp.name), KEY, FakeAnalyst)

    def test_start_status_clarify_approve_and_recovery(self):
        code, started = self.request("POST", "/runs", {"document": "database engine unknown"})
        self.assertEqual(code, 200)
        self.assertEqual(started["status"], "waiting_information")
        run_id = started["run_id"]
        self.assertEqual(self.request("GET", f"/runs/{run_id}")[1]["status"], "waiting_information")
        code, waiting = self.request("POST", f"/runs/{run_id}/resume",
                                     {"response": {"information": "Engine: PostgreSQL"}})
        self.assertEqual(code, 200)
        self.assertEqual(waiting["status"], "waiting_approval")
        code, final = self.request("POST", f"/runs/{run_id}/resume", {"response": {"action": "approve"}})
        self.assertEqual(code, 200)
        self.assertEqual(final["decision"]["target"], "PostgreSQL")
        self.assertEqual(self.request("GET", f"/runs/{run_id}")[1]["decision"], final["decision"])

    def test_override_and_invalid_actions(self):
        run_id = self.request("POST", "/runs", {"document": "application"})[1]["run_id"]
        self.assertEqual(self.request("POST", f"/runs/{run_id}/resume",
                                      {"response": {"action": "override", "target": "VM"}})[0], 400)
        self.assertEqual(self.request("GET", f"/runs/{run_id}")[1]["status"], "waiting_approval")
        code, final = self.request("POST", f"/runs/{run_id}/resume",
                                   {"response": {"action": "override", "target": "VM", "reason": "Vendor"}})
        self.assertEqual(code, 200)
        self.assertEqual(final["decision"]["target"], "VM")

    def test_bad_payloads_and_paths(self):
        self.assertEqual(self.request("POST", "/runs", {"file": "../../etc/passwd"})[0], 400)
        self.assertEqual(self.request("POST", "/runs", {"document": 7})[0], 400)
        self.assertEqual(self.request("POST", "/runs", b"{broken")[0], 400)
        self.assertEqual(self.request("POST", "/runs", {"document": "x" * 50001})[0], 413)
        self.assertEqual(self.request("POST", "/runs", b"{}", content_type="text/plain")[0], 415)
        self.assertEqual(self.request("GET", "/runs/../../etc/passwd")[0], 404)
        self.assertEqual(self.request("POST", "/runs/../resume", {"response": {}})[0], 404)

    def test_model_failure_returns_a_clear_response(self):
        class FailingAnalyst:
            def analyze(self, _document):
                raise IntakeError("simulated model timeout")

        server = create_server("127.0.0.1", 0, Path(self.temp.name) / "failed-state",
                               KEY, FailingAnalyst)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
            body = json.dumps({"document": "synthetic application"}).encode()
            connection.request("POST", "/runs", body=body,
                               headers={"Authorization": "Bearer " + KEY,
                                        "Content-Type": "application/json"})
            response = connection.getresponse()
            self.assertEqual(response.status, 502)
            self.assertIn("model analysis failed", json.loads(response.read())["error"])
            connection.close()
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_model_failure_returns_json_and_server_recovers(self):
        with patch.object(FakeAnalyst, "analyze", side_effect=RuntimeError("private detail")):
            code, body = self.request("POST", "/runs", {"document": "application"})
        self.assertEqual(code, 503)
        self.assertEqual(body, {"error": "workflow unavailable"})
        self.assertEqual(self.request("POST", "/runs", {"document": "application"})[0], 200)


if __name__ == "__main__":
    unittest.main()
