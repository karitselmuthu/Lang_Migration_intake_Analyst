import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableLambda
from langfuse import Langfuse
from langfuse.langchain import CallbackHandler
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from evaluate_holdback import load_cases
from evaluate_langfuse import (experiment_data, exact_fields_evaluator,
                               result_report, status_evaluator, target_evaluator,
                               valid_profile_evaluator)
from migration_intake.langfuse_step import langfuse_handler, mask_otel_spans
from migration_intake.langchain_step import IntakeAnalyst
from migration_intake.workflow import MigrationWorkflow
from tests.test_workflow import FakeAnalyst


class FailingHandler(BaseCallbackHandler):
    def __init__(self):
        self.calls = 0

    def on_chain_start(self, *_args, **_kwargs):
        self.calls += 1
        raise ConnectionError("Langfuse unavailable")


class LangfuseStepTests(unittest.TestCase):
    def test_graph_callback_captures_nested_langchain_steps(self):
        exporter = InMemorySpanExporter()
        client = Langfuse(public_key="pk-lf-graph-test", secret_key="sk-lf-graph-test",
                          base_url="http://127.0.0.1:9", span_exporter=exporter,
                          mask_otel_spans=mask_otel_spans)
        handler = CallbackHandler(public_key="pk-lf-graph-test")
        document = "This application is container ready and needs no OS control."
        facts = {"workload_type": "application", "container_ready": True,
                 "requires_os_control": False, "database_engine": None, "cache_engine": None,
                 "evidence": [{"field": "workload_type", "quote": "application"},
                              {"field": "container_ready", "quote": "container ready"},
                              {"field": "requires_os_control", "quote": "no OS control"}]}
        explanation = {"summary": "AKS follows coded rules.", "cited_fields": ["container_ready"]}
        analyst = IntakeAnalyst(RunnableLambda(lambda _: facts), RunnableLambda(lambda _: explanation))
        with patch("migration_intake.workflow.langfuse_handler", return_value=handler):
            with tempfile.TemporaryDirectory() as directory:
                with MigrationWorkflow(Path(directory) / "state", analyst) as workflow:
                    self.assertEqual(workflow.start(document)["status"], "waiting_approval")
        client.flush()
        names = [span.name for span in exporter.get_finished_spans()]
        self.assertIn("LangGraph", names)
        self.assertIn("analyze", names)
        self.assertIn("approval", names)
        self.assertEqual(names.count("RunnableLambda"), 2)

    def test_actual_otel_export_masks_document_markers(self):
        exporter = InMemorySpanExporter()
        client = Langfuse(public_key="pk-lf-export-test", secret_key="sk-lf-export-test",
                          base_url="http://127.0.0.1:9", span_exporter=exporter,
                          mask_otel_spans=mask_otel_spans)
        marker = "Owner: Jane Doe; jane@example.test; sk-test-secret-1234567890"
        with client.start_as_current_observation(as_type="span", name="intake-check",
                                                 input={"document": marker}) as span:
            span.update(output={"summary": marker})
        client.flush()
        exported = exporter.get_finished_spans()
        self.assertEqual(len(exported), 1)
        payload = str(exported[0].attributes)
        for secret in ("Jane Doe", "jane@example.test", "sk-test-secret-1234567890"):
            self.assertNotIn(secret, payload)

    def test_callback_uses_the_masked_client_resources(self):
        client = Langfuse(public_key="pk-lf-mask-test", secret_key="sk-lf-mask-test",
                          base_url="http://127.0.0.1:9", tracing_enabled=False,
                          mask_otel_spans=mask_otel_spans)
        handler = CallbackHandler(public_key="pk-lf-mask-test")
        self.assertIs(handler._langfuse_client._resources, client._resources)
        self.assertIs(handler._langfuse_client._resources.mask_otel_spans, mask_otel_spans)

    def test_uses_exact_frozen_holdback_file_and_existing_scores(self):
        cases, digest = load_cases()
        items = experiment_data(cases)
        self.assertEqual(len(items), 20)
        self.assertEqual(digest, "972f67521a1d8560b71ae28bf8e47fdae9ce7d9cd2ac77cecdd4135e6454c0a9")
        self.assertEqual([item["input"]["id"] for item in items], [case["id"] for case in cases])
        self.assertEqual([item["input"]["document"] for item in items], [case["document"] for case in cases])
        good = {"profile": {**cases[0]["expected_profile"], "evidence": {
            "workload_type": {"quote": "tracking API"},
            "container_ready": {"quote": "ships as an OCI container"},
            "requires_os_control": {"quote": "no OS administration requirement"}}},
            "status": cases[0]["expected_status"], "target": cases[0]["expected_target"]}
        self.assertEqual(exact_fields_evaluator(output=good, expected_output=items[0]["expected_output"]).value, 1)
        self.assertEqual(status_evaluator(output=good, expected_output=items[0]["expected_output"]).value, 1)
        self.assertEqual(target_evaluator(output=good, expected_output=items[0]["expected_output"]).value, 1)
        self.assertEqual(valid_profile_evaluator(input=items[0]["input"], output=good).value, 1)
        invalid = {**good, "profile": {**good["profile"], "evidence": {}}}
        self.assertEqual(valid_profile_evaluator(input=items[0]["input"], output=invalid).value, 0)

        fake = SimpleNamespace(item_results=[SimpleNamespace(item=items[0], output=good, trace_id="trace-1")],
                               run_name="test-run", experiment_url="https://example.test/experiment", experiment_id="exp-1")
        report = result_report(fake, digest)
        self.assertEqual(report["cases"], 1)
        self.assertEqual(report["results"][0]["trace_id"], "trace-1")

    def test_mask_removes_free_text_but_keeps_experiment_links_and_usage(self):
        marker = "Owner: Jane Doe; jane@example.test; sk-test-secret-1234567890"
        identifier = (1, 2)
        span = SimpleNamespace(attributes={
            "langfuse.experiment.id": "exp-1",
            "langfuse.experiment.item.id": "H01",
            "langfuse.observation.model.name": "gpt-5.4-mini-2026-03-17",
            "langfuse.observation.usage_details": '{"input":12,"output":4}',
            "langfuse.observation.input": marker,
            "gen_ai.prompt.0.content": marker,
            "langfuse.observation.output": marker,
            "user.id": "Jane Doe",
            "error.message": marker,
            "langfuse.trace.tags": ["Jane Doe", "jane@example.test"],
            "gen_ai.usage.input_tokens": 12,
        })
        result = mask_otel_spans(params=SimpleNamespace(spans={identifier: span}))
        changes = result.span_patches[identifier].set_attributes
        self.assertEqual(changes["langfuse.observation.input"], "[REDACTED]")
        self.assertEqual(changes["langfuse.trace.tags"], ["[REDACTED]"])
        self.assertNotIn("langfuse.experiment.id", changes)
        self.assertNotIn("langfuse.observation.model.name", changes)
        self.assertNotIn("gen_ai.usage.input_tokens", changes)
        outgoing = dict(span.attributes)
        outgoing.update(changes)
        payload = json.dumps(outgoing)
        for secret in ("Jane Doe", "jane@example.test", "sk-test-secret-1234567890"):
            self.assertNotIn(secret, payload)

    def test_missing_or_failed_client_disables_langfuse_without_stopping_graph(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(langfuse_handler())
        with patch("migration_intake.langfuse_step.langfuse_config", return_value=("pk", "sk", "https://example.test")), \
             patch("migration_intake.langfuse_step._private_langfuse", side_effect=ConnectionError("offline")):
            self.assertIsNone(langfuse_handler())
        handler = FailingHandler()
        with patch("migration_intake.workflow.langfuse_handler", return_value=handler):
            with tempfile.TemporaryDirectory() as directory:
                with MigrationWorkflow(Path(directory) / "state", FakeAnalyst()) as workflow:
                    started = workflow.start("application container ready no OS control")
                    self.assertEqual(started["status"], "waiting_approval")
                    approved = workflow.resume(started["run_id"], {"action": "approve"})
                    self.assertEqual(approved["decision"]["target"], "AKS")
        self.assertGreater(handler.calls, 0)


if __name__ == "__main__":
    unittest.main()
