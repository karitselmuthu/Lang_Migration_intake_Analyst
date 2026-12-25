"""Run only the ten tuning documents through the live step 1 pipeline."""

import argparse
import json
from pathlib import Path

from migration_intake.langchain_step import IntakeError, MODEL_ID, openai_analyst
from migration_intake.schema import FACT_FIELDS

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate step 1 against the ten tuning cases")
    parser.add_argument("--output", type=Path, help="optional JSON report path")
    args = parser.parse_args()
    try:
        analyst = openai_analyst()
    except IntakeError as exc:
        parser.exit(2, f"Evaluation unavailable: {exc}\n")

    cases = [json.loads(line) for line in (ROOT / "data" / "tuning.jsonl").read_text(encoding="utf-8").splitlines()]
    results = []
    for case in cases:
        try:
            actual = analyst.analyze(case["document"])
            expected = case["expected_profile"]
            field_misses = {name: {"expected": expected.get(name), "actual": getattr(actual.profile, name)}
                            for name in FACT_FIELDS if expected.get(name) != getattr(actual.profile, name)}
            results.append({
                "id": case["id"], "valid_profile": True, "field_misses": field_misses,
                "expected_status": case["expected_status"], "actual_status": actual.placement.status,
                "expected_target": case["expected_target"], "actual_target": actual.placement.target,
            })
        except IntakeError as exc:
            results.append({"id": case["id"], "valid_profile": False, "error": str(exc)})
    report = {"model": MODEL_ID, "cases": len(cases),
              "valid_profiles": sum(item["valid_profile"] for item in results), "results": results}
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
