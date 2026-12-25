"""Inspect a structured profile against the coded placement rules."""

import argparse
import json
from pathlib import Path

from migration_intake import WorkloadProfile, recommend


def main() -> None:
    parser = argparse.ArgumentParser(description="Recommend a target from extracted intake facts")
    parser.add_argument("profile", type=Path, help="JSON file containing a WorkloadProfile")
    args = parser.parse_args()
    try:
        profile = WorkloadProfile.from_dict(json.loads(args.profile.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        parser.exit(2, f"Invalid profile: {exc}\n")
    decision = recommend(profile)
    print(json.dumps({"status": decision.status, "target": decision.target,
                      "rule_id": decision.rule_id, "required_fields": decision.required_fields,
                      "conflicts": decision.conflicts}, indent=2))


if __name__ == "__main__":
    main()
