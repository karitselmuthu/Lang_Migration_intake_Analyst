"""Run the frozen held-back set as a LangSmith experiment, without tuning it."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from langsmith import Client
from langsmith.utils import LangSmithNotFoundError

from migration_intake.langchain_step import IntakeError, MODEL_ID, openai_analyst
from migration_intake.schema import FACT_FIELDS, WorkloadProfile

ROOT = Path(__file__).resolve().parent


def load_cases(name: str = "holdback") -> tuple[list[dict], str]:
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))[name]
    source = (ROOT / "data" / manifest["file"]).read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    if digest != manifest["sha256"]:
        raise ValueError("held-back dataset hash differs from data/manifest.json")
    cases = [json.loads(line) for line in source.splitlines() if line.strip()]
    if len(cases) != manifest["count"] or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("held-back dataset count or IDs differ from manifest")
    return cases, digest


def dataset_examples(cases: list[dict]) -> list[dict]:
    return [{"inputs": {"id": case["id"], "document": case["document"]},
             "outputs": {"profile": case["expected_profile"],
                         "status": case["expected_status"], "target": case["expected_target"]}}
            for case in cases]


def ensure_dataset(client: Client, name: str, examples: list[dict], digest: str) -> None:
    try:
        dataset = client.read_dataset(dataset_name=name)
    except LangSmithNotFoundError:
        dataset = client.create_dataset(name, description="Frozen synthetic migration intake holdback",
                                        metadata={"source_sha256": digest, "purpose": "evaluation_only"})
        client.create_examples(dataset_id=dataset.id, examples=examples)
    actual = list(client.list_examples(dataset_id=dataset.id))
    expected_by_id = {item["inputs"]["id"]: item for item in examples}
    actual_by_id = {item.inputs.get("id"): item for item in actual}
    if len(actual) != len(examples) or set(actual_by_id) != set(expected_by_id):
        raise ValueError("LangSmith dataset does not match frozen held-back cases")
    for case_id, expected in expected_by_id.items():
        item = actual_by_id[case_id]
        if item.inputs != expected["inputs"] or item.outputs != expected["outputs"]:
            raise ValueError(f"LangSmith dataset differs for {case_id}")


def profile_valid(outputs: dict, document: str) -> bool:
    try:
        profile = WorkloadProfile.from_dict(outputs["profile"], document)
    except (KeyError, TypeError, ValueError):
        return False
    return all(getattr(profile, name) is None or name in profile.evidence for name in FACT_FIELDS)


def field_misses(outputs: dict, reference: dict) -> dict:
    profile = outputs.get("profile") or {}
    return {name: {"expected": reference["profile"].get(name), "actual": profile.get(name)}
            for name in FACT_FIELDS if reference["profile"].get(name) != profile.get(name)}


def valid_profile_score(inputs: dict, outputs: dict) -> dict:
    return {"key": "valid_profile", "score": profile_valid(outputs, inputs["document"])}


def exact_fields_score(outputs: dict, reference_outputs: dict) -> dict:
    return {"key": "exact_fields", "score": outputs.get("profile") is not None
            and not field_misses(outputs, reference_outputs)}


def status_score(outputs: dict, reference_outputs: dict) -> dict:
    return {"key": "status_match", "score": outputs.get("status") == reference_outputs["status"]}


def target_score(outputs: dict, reference_outputs: dict) -> dict:
    return {"key": "target_match", "score": outputs.get("target") == reference_outputs["target"]
            and outputs.get("status") != "error"}


def build_report(rows: list[dict], dataset_name: str, digest: str, experiment_name: str, url: str) -> dict:
    results = []
    for row in rows:
        example, run = row["example"], row["run"]
        outputs = run.outputs or {}
        reference = example.outputs
        results.append({"id": example.inputs["id"],
                        "valid_profile": profile_valid(outputs, example.inputs["document"]),
                        "field_misses": field_misses(outputs, reference),
                        "expected_status": reference["status"], "actual_status": outputs.get("status"),
                        "expected_target": reference["target"], "actual_target": outputs.get("target"),
                        "error": outputs.get("error") or run.error})
    results.sort(key=lambda item: item["id"])
    return {"model": MODEL_ID, "dataset": dataset_name, "dataset_sha256": digest,
            "experiment": experiment_name, "experiment_url": url, "cases": len(results),
            "valid_profiles": sum(item["valid_profile"] for item in results),
            "exact_fields": sum(not item["field_misses"] and item["valid_profile"] for item in results),
            "status_matches": sum(item["actual_status"] == item["expected_status"] for item in results),
            "target_matches": sum(item["actual_status"] != "error" and item["actual_target"] == item["expected_target"] for item in results),
            "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate 20 frozen cases in LangSmith")
    parser.add_argument("--output", type=Path, help="optional local JSON report path")
    parser.add_argument("--dataset", choices=("holdback", "holdback-v2"), default="holdback",
                        help="frozen case set to run")
    args = parser.parse_args()
    if not os.getenv("LANGSMITH_API_KEY"):
        parser.exit(2, "Evaluation unavailable: LANGSMITH_API_KEY is not configured\n")
    if not os.getenv("OPENAI_API_KEY"):
        parser.exit(2, "Evaluation unavailable: OPENAI_API_KEY is not configured\n")
    cases, digest = load_cases(args.dataset)
    analyst = openai_analyst()
    client = Client()
    dataset_name = f"migration-intake-holdback-{digest[:12]}"
    ensure_dataset(client, dataset_name, dataset_examples(cases), digest)

    def candidate(inputs: dict) -> dict:
        try:
            result = analyst.analyze(inputs["document"])
            return {"profile": result.profile.to_dict(), "status": result.placement.status,
                    "target": result.placement.target, "rule_id": result.placement.rule_id}
        except IntakeError as exc:
            return {"profile": None, "status": "error", "target": None, "error": str(exc)}

    experiment = client.evaluate(candidate, data=dataset_name,
                                 evaluators=[valid_profile_score, exact_fields_score,
                                             status_score, target_score],
                                 experiment_prefix="migration-intake-langchain-holdback",
                                 metadata={"model": MODEL_ID, "dataset_sha256": digest},
                                 max_concurrency=1, blocking=True)
    report = build_report(list(experiment), dataset_name, digest,
                          experiment.experiment_name, experiment.url)
    if report["cases"] != len(cases):
        raise RuntimeError("LangSmith returned fewer results than held-back cases")
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
