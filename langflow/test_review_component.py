"""Review display order and inert rendering of untrusted source text."""

import unittest

from review_component import render_review


class ReviewDisplayTests(unittest.TestCase):
    def test_order_and_source_text_escaping(self):
        report = {
            "run_id": "example-run", "status": "waiting_approval",
            "profile": {"workload_type": "application", "container_ready": True,
                        "evidence": {"workload_type": {"quote": "<script>alert(1)</script>"},
                                     "container_ready": {"quote": "[click](https://example.test)"}}},
            "placement": {"target": "AKS", "rule_id": "application.container_ready",
                          "required_fields": []},
            "explanation": "Fixed coded target.",
        }
        text = render_review(report)
        headings = ("**Recommendation**", "**Missing information**", "**Evidence**",
                    "**Rejected alternatives**", "**Review status**")
        self.assertEqual([text.index(heading) for heading in headings],
                         sorted(text.index(heading) for heading in headings))
        self.assertIn("Target: AKS", text)
        self.assertIn("Status: waiting\\_approval", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("[click](https://example.test)", text)

    def test_error_has_next_action(self):
        text = render_review({"error": "Local intake API is unavailable"})
        self.assertIn("Status: error", text)
        self.assertIn("Next step:", text)


if __name__ == "__main__":
    unittest.main()
