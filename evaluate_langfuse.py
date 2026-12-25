"""Score the frozen held-back documents in Langfuse with the step 3 model."""

import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace

from langfuse import Evaluation

from evaluate_holdback import (build_report, dataset_examples, exact_fields_score,
                               load_cases, status_score, target_score, valid_profile_score)
from migration_intake.langchain_step import IntakeError, MODEL_ID, openai_analyst
from migration_intake.langfuse_step import langfuse_config, private_langfuse


def experiment_data(cases: list[dict]) -> list[dict]:
    """Build local Langfuse items from the exact same frozen file as LangSmith."""
    return [{"input": example["inputs"], "expected_output": example["outputs"],
             "metadata": {"case_id": example["inputs"]["id"]}}
            for example in dataset_examples(cases)]


def valid_profile_evaluator(*, input: dict, output: dict, **_: object) -> Evaluation:
    score = valid_profile_score(input, output or {})
    return Evaluation(name=score["key"], value=int(score["score"]))


def exact_fields_evaluator(*, output: dict, expected_output: dict, **_: object) -> Evaluation:
    score = exact_fields_score(output or {}, expected_output)
    return Evaluation(name=score["key"], value=int(score["score"]))


def status_evaluator(*, output: dict, expected_output: dict, **_: object) -> Evaluation:
    score = status_score(output or {}, expected_output)
    return Evaluation(name=score["key"], value=int(score["score"]))


def target_evaluator(*, output: dict, expected_output: dict, **_: object) -> Evaluation:
    score = target_score(output or {}, expected_output)
    return Evaluation(name=score["key"], value=int(score["score"]))


def result_report(experiment, digest: str) -> dict:
    rows = []
    trace_ids = {}
    for item_result in experiment.item_results:
        item = item_result.item
        outputs = item_result.output or {}
        rows.append({"example": SimpleNamespace(inputs=item["input"], outputs=item["expected_output"]),
                     "run": SimpleNamespace(outputs=outputs, error=outputs.get("error"))})
        trace_ids[item["input"]["id"]] = item_result.trace_id
    report = build_report(rows, f"data/holdback.jsonl@{digest[:12]}", digest,
                          experiment.run_name, experiment.experiment_url)
    report["provider"] = "langfuse"
    report["experiment_id"] = experiment.experiment_id
    for item in report["results"]:
        item["trace_id"] = trace_ids[item["id"]]
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the 20 frozen cases in Langfuse")
    parser.add_argument("--output", type=Path, help="optional local JSON report path")
    args = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        parser.exit(2, "Evaluation unavailable: OPENAI_API_KEY is not configured\n")
    if langfuse_config() is None:
        parser.exit(2, "Evaluation unavailable: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, and LANGFUSE_BASE_URL are required\n")
    client = private_langfuse()
    if client is None or not client.auth_check():
        parser.exit(2, "Evaluation unavailable: Langfuse authentication failed\n")
    cases, digest = load_cases()
    analyst = openai_analyst()

    def task(*, item: dict, **_: object) -> dict:
        try:
            result = analyst.analyze(item["input"]["document"])
            return {"profile": result.profile.to_dict(), "status": result.placement.status,
                    "target": result.placement.target, "rule_id": result.placement.rule_id}
        except IntakeError as exc:
            return {"profile": None, "status": "error", "target": None, "error": str(exc)}

    try:
        experiment = client.run_experiment(
            name="migration-intake-holdback",
            run_name=f"langfuse-{MODEL_ID}-{digest[:12]}",
            description="Frozen step 4 comparison with the LangSmith baseline",
            data=experiment_data(cases), task=task,
            evaluators=[valid_profile_evaluator, exact_fields_evaluator,
                        status_evaluator, target_evaluator],
            max_concurrency=1,
            metadata={"model": MODEL_ID, "dataset_sha256": digest},
        )
    finally:
        client.flush()
    report = result_report(experiment, digest)
    if report["cases"] != len(cases):
        raise RuntimeError("Langfuse returned fewer results than held-back cases")
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
