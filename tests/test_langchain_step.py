import unittest

from migration_intake.langchain_step import IntakeAnalyst, IntakeError, MAX_DOCUMENT_CHARS


class FakeRunnable:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


def extracted(**changes):
    value = {
        "workload_type": "application", "container_ready": True,
        "requires_os_control": False, "database_engine": None, "cache_engine": None,
        "evidence": [
            {"field": "workload_type", "quote": "application"},
            {"field": "container_ready", "quote": "container ready"},
            {"field": "requires_os_control", "quote": "no OS control"},
        ],
    }
    value.update(changes)
    return value


DOC = "This application is container ready and needs no OS control."


class LangChainStepTests(unittest.TestCase):
    def test_ready_result_uses_rule_target_and_located_evidence(self):
        extractor = FakeRunnable(extracted())
        explainer = FakeRunnable({"summary": "The application is ready for AKS.",
                                  "cited_fields": ["container_ready", "requires_os_control"]})
        result = IntakeAnalyst(extractor, explainer).analyze(DOC)
        self.assertEqual(result.placement.target, "AKS")
        self.assertEqual(result.placement.rule_id, "application.container_ready")
        self.assertEqual(result.profile.evidence["container_ready"].quote, "container ready")
        self.assertEqual(result.cited_fields, ("container_ready", "requires_os_control"))
        self.assertIn("untrusted data", extractor.calls[0][0][1])

    def test_missing_information_skips_explainer(self):
        extractor = FakeRunnable(extracted(requires_os_control=None, evidence=[
            {"field": "workload_type", "quote": "application"},
            {"field": "container_ready", "quote": "container ready"},
        ]))
        explainer = FakeRunnable()
        result = IntakeAnalyst(extractor, explainer).analyze(DOC)
        self.assertEqual(result.placement.required_fields, ("requires_os_control",))
        self.assertEqual(explainer.calls, [])

    def test_malformed_output_retries_then_succeeds(self):
        extractor = FakeRunnable({"workload_type": "application"}, extracted())
        result = IntakeAnalyst(extractor, FakeRunnable({"summary": "AKS", "cited_fields": ["container_ready"]})).analyze(DOC)
        self.assertEqual(result.placement.target, "AKS")
        self.assertEqual(len(extractor.calls), 2)

    def test_missing_or_forged_evidence_is_rejected(self):
        bad = (
            extracted(evidence=[]),
            extracted(evidence=[{"field": "workload_type", "quote": "not in source"}]),
            extracted(evidence=[{"field": "workload_type", "quote": "application"}] * 2),
            extracted(target="VM"),
            extracted(container_ready="yes"),
        )
        for response in bad:
            with self.subTest(response=response), self.assertRaises(IntakeError):
                IntakeAnalyst(FakeRunnable(response), FakeRunnable(), max_attempts=1).analyze(DOC)

    def test_timeout_and_retry_limit(self):
        extractor = FakeRunnable(TimeoutError(), TimeoutError())
        with self.assertRaisesRegex(IntakeError, "after 2 attempts"):
            IntakeAnalyst(extractor, FakeRunnable()).analyze(DOC)
        self.assertEqual(len(extractor.calls), 2)

    def test_explanation_cannot_cite_absent_fact(self):
        analyst = IntakeAnalyst(FakeRunnable(extracted()), FakeRunnable({
            "summary": "VM", "cited_fields": ["database_engine"],
        }))
        with self.assertRaisesRegex(IntakeError, "missing evidence"):
            analyst.analyze(DOC)

    def test_explanation_cannot_change_coded_target(self):
        analyst = IntakeAnalyst(FakeRunnable(extracted()), FakeRunnable({
            "summary": "Move this to VM.", "cited_fields": ["container_ready"],
        }))
        with self.assertRaisesRegex(IntakeError, "contradicts coded target"):
            analyst.analyze(DOC)

    def test_empty_and_long_document(self):
        analyst = IntakeAnalyst(FakeRunnable(), FakeRunnable())
        for document in ("", "  ", "x" * (MAX_DOCUMENT_CHARS + 1)):
            with self.subTest(document_length=len(document)), self.assertRaises(IntakeError):
                analyst.analyze(document)

    def test_bad_retry_configuration(self):
        with self.assertRaises(ValueError):
            IntakeAnalyst(FakeRunnable(), FakeRunnable(), max_attempts=0)


if __name__ == "__main__":
    unittest.main()
