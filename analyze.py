"""Analyze one synthetic plain-text intake document using OpenAI through LangChain."""

import argparse
import json
from pathlib import Path

from migration_intake.langchain_step import IntakeError, openai_analyst


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze a synthetic migration intake document")
    parser.add_argument("--extractor", choices=("langchain", "langextract"), default="langchain")
    parser.add_argument("document", type=Path, help="path to a UTF-8 plain-text document")
    args = parser.parse_args()
    try:
        document = args.document.read_text(encoding="utf-8")
        if args.extractor == "langextract":
            from migration_intake.langextract_step import openai_langextract_analyst
            analyst = openai_langextract_analyst()
        else:
            analyst = openai_analyst()
        result = analyst.analyze(document)
    except (OSError, UnicodeError, IntakeError) as exc:
        parser.exit(2, f"Analysis failed: {exc}\n")
    print(json.dumps({
        "profile": result.profile.to_dict(),
        "status": result.placement.status,
        "target": result.placement.target,
        "rule_id": result.placement.rule_id,
        "required_fields": result.placement.required_fields,
        "conflicts": result.placement.conflicts,
        "explanation": result.explanation,
        "cited_fields": result.cited_fields,
    }, indent=2))


if __name__ == "__main__":
    main()
