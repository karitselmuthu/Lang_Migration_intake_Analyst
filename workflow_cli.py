"""Local step 2 runner; each command reopens the durable LangGraph state."""

import argparse
import json
from pathlib import Path

from migration_intake.langchain_step import IntakeError, openai_analyst
from migration_intake.workflow import MigrationWorkflow, WorkflowError


class LazyAnalyst:
    def __init__(self):
        self._analyst = None

    def analyze(self, document):
        if self._analyst is None:
            self._analyst = openai_analyst(trace_langfuse=False)
        return self._analyst.analyze(document)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local migration intake review")
    parser.add_argument("--state-dir", type=Path, default=Path(".local_state"))
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("document", type=Path)
    status = commands.add_parser("status")
    status.add_argument("run_id")
    respond = commands.add_parser("respond")
    respond.add_argument("run_id")
    respond.add_argument("response", help="JSON object, such as '{\"action\":\"approve\"}'")
    args = parser.parse_args()

    try:
        with MigrationWorkflow(args.state_dir, LazyAnalyst()) as workflow:
            if args.command == "start":
                result = workflow.start(args.document.read_text(encoding="utf-8"))
            elif args.command == "status":
                result = workflow.status(args.run_id)
            else:
                result = workflow.resume(args.run_id, json.loads(args.response))
    except (OSError, UnicodeError, ValueError, IntakeError, WorkflowError) as exc:
        parser.exit(2, f"Workflow failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
