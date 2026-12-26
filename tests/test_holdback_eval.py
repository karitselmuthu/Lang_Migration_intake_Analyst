import unittest
from types import SimpleNamespace

from evaluate_holdback import (build_report, dataset_examples, ensure_dataset, exact_fields_score,
                               field_misses, load_cases, profile_valid, status_score,
                               target_score, valid_profile_score)


class HoldbackEvaluationTests(unittest.TestCase):
    def test_frozen_cases_load_without_tuning_data(self):
        cases, digest = load_cases()
        self.assertEqual(len(cases), 20)
        self.assertEqual(digest, "972f67521a1d8560b71ae28bf8e47fdae9ce7d9cd2ac77cecdd4135e6454c0a9")
        self.assertEqual(len(dataset_examples(cases)), 20)

    def test_second_frozen_set_loads_by_name(self):
        cases, digest = load_cases("holdback-v2")
        self.assertEqual([case["id"] for case in cases], [f"V{number:02}" for number in range(1, 21)])
        self.assertEqual(digest, "9a13c0884727c3cd8d0ad4a6e8792167fbb8c928a3c11e25bd0e67806ecf54bc")

    def test_scores_reject_missing_evidence_and_report_every_miss(self):
        cases, digest = load_cases()
        expected = dataset_examples(cases)[0]
        reference = expected["outputs"]
        missing_evidence = {"profile": {**reference["profile"], "evidence": {}},
                            "status": reference["status"], "target": "VM"}
        self.assertFalse(profile_valid(missing_evidence, expected["inputs"]["document"]))
        self.assertFalse(valid_profile_score(expected["inputs"], missing_evidence)["score"])
        self.assertFalse(target_score(missing_evidence, reference)["score"])
        self.assertTrue(status_score(missing_evidence, reference)["score"])

        wrong_fields = {"profile": {**reference["profile"], "container_ready": False},
                        "status": "error", "target": None, "error": "extraction failed"}
        self.assertFalse(exact_fields_score(wrong_fields, reference)["score"])
        self.assertIn("container_ready", field_misses(wrong_fields, reference))
        row = {"example": SimpleNamespace(inputs=expected["inputs"], outputs=reference),
               "run": SimpleNamespace(outputs=wrong_fields, error=None)}
        report = build_report([row], "dataset", digest, "experiment", "https://example.test")
        self.assertEqual(report["cases"], 1)
        self.assertEqual(report["valid_profiles"], 0)
        self.assertEqual(report["target_matches"], 0)
        self.assertEqual(report["results"][0]["error"], "extraction failed")

    def test_existing_langsmith_dataset_must_match_frozen_cases(self):
        cases, digest = load_cases()
        examples = dataset_examples(cases)

        class FakeClient:
            def read_dataset(self, **_):
                return SimpleNamespace(id="dataset-id")

            def list_examples(self, **_):
                return [SimpleNamespace(inputs=item["inputs"], outputs=item["outputs"])
                        for item in examples]

        ensure_dataset(FakeClient(), "holdback", examples, digest)
        wrong = [*examples]
        wrong[0] = {**wrong[0], "outputs": {**wrong[0]["outputs"], "target": "VM"}}
        with self.assertRaisesRegex(ValueError, "differs for H01"):
            ensure_dataset(FakeClient(), "holdback", wrong, digest)


if __name__ == "__main__":
    unittest.main()
