from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest

from migration_intake.langchain_step import AnalystResult, IntakeError
from migration_intake.placement import recommend
from migration_intake.schema import WorkloadProfile
from migration_intake.workflow import MAX_CLARIFICATIONS, MigrationWorkflow, WorkflowError


class FakeAnalyst:
    def analyze(self, document, clarified_from=None):
        if "SQL Server conflict" in document:
            profile = WorkloadProfile(workload_type="application", database_engine="sql_server")
        elif "other engine" in document:
            profile = WorkloadProfile(workload_type="database", database_engine="other")
        elif "application" in document:
            profile = WorkloadProfile(workload_type="application", container_ready=True,
                                      requires_os_control=False)
        elif "PostgreSQL" in document:
            profile = WorkloadProfile(workload_type="database", database_engine="postgresql")
        else:
            profile = WorkloadProfile(workload_type="database")
        placement = recommend(profile)
        return AnalystResult(profile, placement, "Coded placement explanation", ())


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.temp.name) / "state"

    def tearDown(self):
        self.temp.cleanup()

    def workflow(self):
        return MigrationWorkflow(self.state_dir, FakeAnalyst())

    def test_missing_information_restart_approve_and_no_duplicate(self):
        with self.workflow() as workflow:
            self.assertIsNot(workflow.conn, workflow.checkpointer.conn)
            started = workflow.start("database engine unknown")
            run_id = started["run_id"]
            self.assertEqual(started["status"], "waiting_information")
            self.assertEqual(started["pending"]["required_fields"], ["database_engine"])
            self.assertIsNone(started["decision"])
            workflow._verify()

        with self.workflow() as workflow:
            self.assertEqual(workflow.status(run_id)["status"], "waiting_information")
            waiting = workflow.resume(run_id, {"information": "Engine: PostgreSQL"})
            self.assertEqual(waiting["status"], "waiting_approval")
            self.assertEqual(waiting["pending"]["target"], "PostgreSQL")
            self.assertIsNone(waiting["decision"])

        with self.workflow() as workflow:
            result = workflow.resume(run_id, {"action": "approve"})
            self.assertEqual(result["status"], "approved")
            self.assertEqual(result["decision"]["target"], "PostgreSQL")
            self.assertTrue(result["decision"]["reason"])
            repeated = workflow.resume(run_id, {"action": "approve"})
            self.assertEqual(repeated["decision"], result["decision"])
            count = workflow.conn.execute("SELECT COUNT(*) FROM decisions WHERE run_id = ?", (run_id,)).fetchone()[0]
            self.assertEqual(count, 1)

    def test_override_requires_reason_and_records_it(self):
        with self.workflow() as workflow:
            run_id = workflow.start("application container ready no OS control")["run_id"]
            self.assertEqual(workflow.status(run_id)["status"], "waiting_approval")
            with self.assertRaises(WorkflowError):
                workflow.resume(run_id, {"action": "override", "target": "VM"})
            with self.assertRaises(WorkflowError):
                workflow.resume(run_id, {"action": "approve", "reason": 3})
            self.assertEqual(workflow.status(run_id)["status"], "waiting_approval")
            result = workflow.resume(run_id, {"action": "override", "target": "VM",
                                              "reason": "Required vendor support"})
            self.assertEqual(result["status"], "overridden")
            self.assertEqual(result["decision"]["reason"], "Required vendor support")

    def test_architect_can_request_more_information(self):
        with self.workflow() as workflow:
            run_id = workflow.start("application container ready no OS control")["run_id"]
            waiting = workflow.resume(run_id, {"action": "request_information",
                                               "question": "Which team owns support?"})
            self.assertEqual(waiting["status"], "waiting_information")
            self.assertEqual(waiting["pending"]["question"], "Which team owns support?")
            waiting = workflow.resume(run_id, {"information": "Platform team owns support."})
            self.assertEqual(waiting["status"], "waiting_approval")
            self.assertIsNone(waiting["decision"])

    def test_loop_limit_fails_without_decision(self):
        with self.workflow() as workflow:
            run_id = workflow.start("database engine unknown")["run_id"]
            for index in range(MAX_CLARIFICATIONS):
                result = workflow.resume(run_id, {"information": f"Still unknown {index}"})
            self.assertEqual(result["status"], "failed")
            self.assertIsNone(result["decision"])
            with self.assertRaises(WorkflowError):
                workflow.resume(run_id, {"action": "approve"})

    def test_model_failure_while_answering_can_be_retried(self):
        class Flaky(FakeAnalyst):
            fail = False
            seen = []

            def analyze(self, document, clarified_from=None):
                self.seen.append((document, clarified_from))
                if self.fail:
                    raise IntakeError("simulated outage")
                return super().analyze(document)

        cases = (("database engine unknown", None, "waiting_approval"),
                 ("application container ready no OS control",
                  {"action": "request_information", "question": "Who owns it?"}, "waiting_approval"))
        for number, (document, first, final) in enumerate(cases):
            with self.subTest(document=document):
                analyst = Flaky()
                state = Path(self.temp.name) / f"retry-{number}"
                with MigrationWorkflow(state, analyst) as workflow:
                    run_id = workflow.start(document)["run_id"]
                    if first:
                        workflow.resume(run_id, first)
                    before = workflow.status(run_id)
                    analyst.fail = True
                    for _ in range(MAX_CLARIFICATIONS + 1):  # failures must not use up attempts
                        with self.assertRaises(IntakeError):
                            workflow.resume(run_id, {"information": "Engine: PostgreSQL"})
                        self.assertEqual(workflow.status(run_id), before)
                analyst.fail = False
                with MigrationWorkflow(state, analyst) as workflow:
                    self.assertEqual(workflow.resume(run_id, {"information": "Engine: PostgreSQL"})["status"], final)
                    sent, clarified_from = analyst.seen[-1]
                    self.assertEqual(sent[:clarified_from], document)
                    self.assertEqual(sent.count("Engine: PostgreSQL"), 1)

    def test_unknown_run_and_invalid_action(self):
        with self.workflow() as workflow:
            with self.assertRaisesRegex(WorkflowError, "unknown run"):
                workflow.status("missing")
            run_id = workflow.start("application container ready no OS control")["run_id"]
            with self.assertRaises(WorkflowError):
                workflow.resume(run_id, {"action": "approve this"})
            self.assertIsNone(workflow.status(run_id)["decision"])

    def test_conflict_and_unsupported_routes(self):
        with self.workflow() as workflow:
            conflict = workflow.start("SQL Server conflict")
            self.assertEqual(conflict["status"], "waiting_information")
            self.assertTrue(conflict["pending"]["conflicts"])
            unsupported = workflow.start("database with other engine")
            self.assertEqual(unsupported["status"], "failed")
            self.assertIsNone(unsupported["decision"])

    def test_process_lock_and_approval_information_limit(self):
        with self.workflow() as workflow:
            with self.assertRaisesRegex(WorkflowError, "in use"):
                self.workflow()
            run_id = workflow.start("application container ready no OS control")["run_id"]
            for index in range(MAX_CLARIFICATIONS):
                workflow.resume(run_id, {"action": "request_information", "question": f"Question {index}?"})
                waiting = workflow.resume(run_id, {"information": f"Answer {index}."})
                self.assertEqual(waiting["status"], "waiting_approval")
            with self.assertRaisesRegex(WorkflowError, "limit"):
                workflow.resume(run_id, {"action": "request_information", "question": "One more?"})
            self.assertEqual(workflow.status(run_id)["status"], "waiting_approval")

    def test_private_files_and_tamper_detection(self):
        with self.workflow() as workflow:
            workflow.start("application container ready no OS control")
            for path in (workflow.state_dir, workflow.db_path, workflow.key_path, workflow.signature_path):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700 if path.is_dir() else 0o600)
        conn = sqlite3.connect(self.state_dir / "runs.sqlite3")
        try:
            conn.execute("UPDATE runs SET status = 'approved'")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(WorkflowError, "integrity"):
            self.workflow()


if __name__ == "__main__":
    unittest.main()
