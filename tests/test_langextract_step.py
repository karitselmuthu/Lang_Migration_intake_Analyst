"""LangExtract location and fixed-rule contract without live model calls."""

import unittest
from types import SimpleNamespace

from langextract.core.data import CharInterval, Extraction

from migration_intake.langchain_step import IntakeError
from migration_intake.langextract_step import LangExtractAnalyst, profile_from_extractions


SOURCE = "Application can deploy as a container. No host OS access is required."


def item(name, quote, value, *, start=None):
    pos = SOURCE.index(quote) if start is None else start
    return Extraction(name, quote, char_interval=CharInterval(pos, pos + len(quote)),
                      attributes={"value": value})


class LangExtractStepTests(unittest.TestCase):
    def test_located_facts_use_same_schema_and_coded_target(self):
        extractions = [item("workload_type", "Application", "application"),
                       item("container_ready", "can deploy as a container", "true"),
                       item("requires_os_control", "No host OS access is required", "false")]
        profile = profile_from_extractions(SOURCE, extractions)
        self.assertEqual(profile.evidence["container_ready"].start, SOURCE.index("can deploy"))
        class Explainer:
            def invoke(self, _messages):
                return {"summary": "AKS follows from container_ready.",
                        "cited_fields": ["container_ready"]}
        analyst = LangExtractAnalyst(Explainer(), extract=lambda **_: SimpleNamespace(extractions=extractions))
        result = analyst.analyze(SOURCE)
        self.assertEqual((result.placement.status, result.placement.target), ("ready", "AKS"))

    def test_unlocated_or_mismatched_quote_is_rejected(self):
        missing = Extraction("workload_type", "Application", attributes={"value": "application"})
        with self.assertRaisesRegex(IntakeError, "source location"):
            profile_from_extractions(SOURCE, [missing])
        with self.assertRaisesRegex(IntakeError, "source location"):
            profile_from_extractions(SOURCE, [item("workload_type", "Application", "application", start=3)])

    def test_duplicate_and_invalid_values_are_rejected(self):
        one = item("workload_type", "Application", "application")
        with self.assertRaisesRegex(IntakeError, "duplicate"):
            profile_from_extractions(SOURCE, [one, one])
        with self.assertRaisesRegex(IntakeError, "boolean"):
            profile_from_extractions(SOURCE, [item("container_ready", "can deploy", "maybe")])

    def test_unknown_facts_stay_null(self):
        profile = profile_from_extractions(SOURCE, [item("workload_type", "Application", "application")])
        self.assertIsNone(profile.container_ready)
        self.assertIsNone(profile.requires_os_control)


if __name__ == "__main__":
    unittest.main()
