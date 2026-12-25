"""Re-score the frozen 20 cases with LangExtract replacing extraction only."""

import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace

from evaluate_holdback import build_report, load_cases
from migration_intake.langchain_step import IntakeError, MODEL_ID
from migration_intake.langextract_step import openai_langextract_analyst


def evaluate(cases: list[dict], digest: str, analyst) -> dict:
    rows = []
    for case in cases:
        try:
            result = analyst.analyze(case["document"])
            output = {"profile": result.profile.to_dict(), "status": result.placement.status,
                      "target": result.placement.target, "rule_id": result.placement.rule_id}
        except IntakeError as exc:
            output = {"profile": None, "status": "error", "target": None,
                      "error": str(exc)}
        rows.append({"example": SimpleNamespace(inputs={"id": case["id"], "document": case["document"]},
                                                outputs={"profile": case["expected_profile"],
                                                         "status": case["expected_status"],
                                                         "target": case["expected_target"]}),
                     "run": SimpleNamespace(outputs=output, error=output.get("error"))})
    report = build_report(rows, f"data/holdback.jsonl@{digest[:12]}", digest,
                          f"langextract-{MODEL_ID}-{digest[:12]}", "")
    report["provider"] = "langextract"
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate LangExtract on frozen holdback cases")
    parser.add_argument("--output", type=Path, help="optional local JSON report path")
    args = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        parser.exit(2, "Evaluation unavailable: OPENAI_API_KEY is not configured\n")
    cases, digest = load_cases()
    report = evaluate(cases, digest, openai_langextract_analyst())
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
