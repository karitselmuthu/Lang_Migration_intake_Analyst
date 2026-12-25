"""Trace failures cannot stop decisions, and trace payloads cannot carry intake text."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from langsmith import Client, get_tracing_context, traceable, tracing_context

from migration_intake.langchain_step import IntakeAnalyst
from migration_intake.tracing import _redact_trace_values, private_trace_scope
from migration_intake.workflow import MigrationWorkflow
from tests.test_workflow import FakeAnalyst


DOCUMENT = "This application is container ready and needs no OS control. Owner: Jane Doe, jane@example.test."
FAKE_KEY = "sk-test-secret-1234567890"


class TracedRunnable:
    def __init__(self, response):
        self.response = response

    @traceable(name="fake-model")
    def invoke(self, messages):
        return self.response


def analyst():
    extracted = {
        "workload_type": "application", "container_ready": True,
        "requires_os_control": False, "database_engine": None, "cache_engine": None,
        "evidence": [{"field": "workload_type", "quote": "application"},
                     {"field": "container_ready", "quote": "container ready"},
                     {"field": "requires_os_control", "quote": "no OS control"}],
    }
    explanation = {"summary": "AKS follows the coded rule.", "cited_fields": ["container_ready"]}
    return IntakeAnalyst(TracedRunnable(extracted), TracedRunnable(explanation))


class TracingTests(unittest.TestCase):
    def test_private_scope_preserves_project_and_fails_closed(self):
        client = Client(api_url="http://127.0.0.1:9", api_key="fake", auto_batch_tracing=False,
                        hide_inputs=True, hide_outputs=True, hide_metadata=True,
                        anonymizer=_redact_trace_values)
        with patch.dict(os.environ, {"LANGSMITH_API_KEY": "fake", "LANGSMITH_TRACING": "true"}), \
             tracing_context(project_name="chosen-project", enabled=True):
            with patch("migration_intake.tracing._private_client", return_value=client):
                with private_trace_scope():
                    self.assertEqual(get_tracing_context()["project_name"], "chosen-project")
                    self.assertIs(get_tracing_context()["client"], client)
            with patch("migration_intake.tracing._private_client", side_effect=RuntimeError("setup failed")):
                with private_trace_scope():
                    self.assertFalse(get_tracing_context()["enabled"])

    def test_langsmith_payload_redacts_marked_name_email_and_key_before_send(self):
        client = Client(api_url="http://127.0.0.1:9", api_key="fake", auto_batch_tracing=False,
                        hide_inputs=True, hide_outputs=True, hide_metadata=True,
                        anonymizer=_redact_trace_values)
        sent = []

        def capture(_client, payload, **_):
            sent.append(payload)

        with patch.object(Client, "_create_run", capture):
            client.create_run(name="intake", run_type="chain", project_name="test",
                              id=uuid4(), start_time=datetime.now(timezone.utc),
                              end_time=datetime.now(timezone.utc),
                              inputs={"document": DOCUMENT + " Key: " + FAKE_KEY},
                              outputs={"explanation": DOCUMENT},
                              extra={"metadata": {"contact": "Jane Doe"}},
                              error="Request failed for jane@example.test " + FAKE_KEY)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["inputs"], {})
        self.assertEqual(sent[0]["outputs"], {})
        self.assertEqual(sent[0]["extra"]["metadata"], {})
        payload = json.dumps(sent[0], default=str)
        for secret in ("Jane Doe", "jane@example.test", FAKE_KEY):
            self.assertNotIn(secret, payload)

    def test_analysis_and_graph_continue_when_langsmith_write_fails(self):
        client = Client(api_url="http://127.0.0.1:9", api_key="fake", auto_batch_tracing=False,
                        hide_inputs=True, hide_outputs=True, hide_metadata=True,
                        anonymizer=_redact_trace_values)

        def offline(*_args, **_kwargs):
            raise ConnectionError("LangSmith unavailable")

        with patch.dict(os.environ, {"LANGSMITH_API_KEY": "fake", "LANGSMITH_TRACING": "true"}), \
             patch("migration_intake.tracing._private_client", return_value=client), \
             patch.object(Client, "_create_run", offline), \
             patch.object(Client, "update_run", offline):
            result = analyst().analyze(DOCUMENT)
            self.assertEqual(result.placement.target, "AKS")
            with tempfile.TemporaryDirectory() as directory:
                with MigrationWorkflow(Path(directory) / "state", FakeAnalyst()) as workflow:
                    started = workflow.start("application container ready no OS control")
                    self.assertEqual(started["status"], "waiting_approval")
                    finished = workflow.resume(started["run_id"], {"action": "approve"})
                    self.assertEqual(finished["decision"]["target"], "AKS")


if __name__ == "__main__":
    unittest.main()
