import hashlib
import json
import unittest
from pathlib import Path

from migration_intake import Evidence, WorkloadProfile, recommend

ROOT = Path(__file__).resolve().parents[1]


class SchemaTests(unittest.TestCase):
    def test_profile_round_trip_and_located_evidence(self):
        document = "PostgreSQL database"
        profile = WorkloadProfile.from_dict({
            "workload_type": "database", "database_engine": "postgresql",
            "evidence": {"database_engine": {"quote": "PostgreSQL", "start": 0, "end": 10}},
        }, document)
        self.assertEqual(WorkloadProfile.from_dict(profile.to_dict(), document), profile)

    def test_invalid_schema_values(self):
        invalid = [
            {"unknown": "value"}, {"workload_type": "server"},
            {"container_ready": "yes"}, {"requires_os_control": 1},
            {"database_engine": "oracle"}, {"cache_engine": "memcached"},
            {"evidence": []}, {"evidence": {"unknown": {"quote": "x"}}},
            {"evidence": {"cache_engine": {"quote": "Redis"}}},
            {"evidence": {"workload_type": {}}},
            {"evidence": {"workload_type": {"quote": "x", "extra": 1}}},
        ]
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                WorkloadProfile.from_dict(raw)

    def test_invalid_evidence(self):
        for item in (
            Evidence(""), Evidence("x", 0), Evidence("x", -1, 0),
            Evidence("x", 2, 1), Evidence("x", 0, 1), Evidence("x", True, 1),
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                item.validate("y")


class PlacementTests(unittest.TestCase):
    def check(self, expected_status, expected_target, **facts):
        result = recommend(WorkloadProfile(**facts))
        self.assertEqual((result.status, result.target), (expected_status, expected_target))
        return result

    def test_application_boundaries(self):
        self.assertEqual(self.check("ready", "AKS", workload_type="application", container_ready=True,
                                    requires_os_control=False).rule_id, "application.container_ready")
        self.check("ready", "VM", workload_type="application", container_ready=True, requires_os_control=True)
        self.check("ready", "VM", workload_type="application", container_ready=False, requires_os_control=False)
        self.check("ready", "VM", workload_type="application", container_ready=False)
        self.check("ready", "VM", workload_type="application", requires_os_control=True)
        self.assertEqual(self.check("needs_information", None, workload_type="application", container_ready=True)
                         .required_fields, ("requires_os_control",))
        self.assertEqual(self.check("needs_information", None, workload_type="application", requires_os_control=False)
                         .required_fields, ("container_ready",))

    def test_database_and_cache_rules(self):
        for engine, target in (("sql_server", "Azure SQL"), ("postgresql", "PostgreSQL")):
            self.check("ready", target, workload_type="database", database_engine=engine)
        self.check("unsupported", None, workload_type="database", database_engine="other")
        self.check("needs_information", None, workload_type="database")
        self.check("ready", "Azure Redis", workload_type="cache", cache_engine="redis")
        self.check("unsupported", None, workload_type="cache", cache_engine="other")
        self.check("needs_information", None, workload_type="cache")
        self.check("needs_information", None)

    def test_conflicting_facts_never_place(self):
        profiles = (
            dict(workload_type="application", database_engine="sql_server"),
            dict(workload_type="application", cache_engine="redis"),
            dict(workload_type="database", container_ready=True),
            dict(workload_type="database", cache_engine="redis"),
            dict(workload_type="cache", requires_os_control=True),
            dict(workload_type="cache", database_engine="postgresql"),
        )
        for facts in profiles:
            with self.subTest(facts=facts):
                self.assertTrue(self.check("conflict", None, **facts).conflicts)

    def test_fixed_dataset_is_complete_and_consistent(self):
        ids = []
        manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
        for name, count in (("tuning", 10), ("holdback", 20), ("holdback-v2", 20)):
            source = (ROOT / "data" / f"{name}.jsonl").read_bytes()
            self.assertEqual(hashlib.sha256(source).hexdigest(), manifest[name]["sha256"])
            self.assertEqual(manifest[name]["count"], count)
            lines = source.decode("utf-8").splitlines()
            self.assertEqual(len(lines), count)
            for line in lines:
                item = json.loads(line)
                ids.append(item["id"])
                self.assertTrue(item["document"].strip())
                profile = WorkloadProfile.from_dict(item["expected_profile"], item["document"])
                decision = recommend(profile)
                self.assertEqual((decision.status, decision.target),
                                 (item["expected_status"], item["expected_target"]), item["id"])
        self.assertEqual(len(set(ids)), 50)


if __name__ == "__main__":
    unittest.main()
