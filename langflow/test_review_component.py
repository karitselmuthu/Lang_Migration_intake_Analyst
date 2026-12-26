"""Review display order and inert rendering of untrusted source text."""

import json
import unittest

from review_component import IntakeReviewComponent, render_review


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

    def test_unreadable_command_says_what_to_submit(self):
        for command, problem in (("", "The message was empty"), (" \n", "The message was empty"),
                                 ("yes", "The message is not a valid command")):
            with self.subTest(command=command):
                text = IntakeReviewComponent(command=command).review().text
                self.assertIn(problem, text)
                self.assertIn("Next step: Copy the full command", text)
                self.assertNotIn("Expecting value", text)

    def test_source_text_does_not_become_math(self):
        text = render_review({"error": "Oracle (19c) [prod] costs $$5$$"})
        self.assertIn("Oracle (19c) [prod\\] costs \\$\\$5\\$\\$", text)
        for delimiter in ("\\(", "\\)", "\\[", "$$"):
            self.assertNotIn(delimiter, text)

    def test_waiting_replies_show_next_command(self):
        def command(result):
            return json.loads(render_review(result).split("`")[1])

        self.assertEqual(
            command({"run_id": "example-run", "status": "waiting_information",
                     "pending": {"required_fields": ["database_engine"]}}),
            {"action": "resume", "run_id": "example-run",
             "response": {"information": "database_engine: YOUR ANSWER"}})
        self.assertEqual(command({"run_id": "example-run", "status": "waiting_approval"}),
                         {"action": "resume", "run_id": "example-run", "response": {"action": "approve"}})
        self.assertNotIn("`", render_review({"run_id": "example-run", "status": "approved"}))


if __name__ == "__main__":
    unittest.main()
