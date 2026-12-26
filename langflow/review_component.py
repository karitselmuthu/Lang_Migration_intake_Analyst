"""Source for the Langflow review component; exported flow embeds this code."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from lfx.custom import Component
from lfx.io import MessageTextInput, Output
from lfx.schema.message import Message


FACT_FIELDS = ("workload_type", "container_ready", "requires_os_control", "database_engine", "cache_engine")


def render_review(result: dict) -> str:
    """Present the API result in the review order, with source text kept inert."""
    def safe(value: object) -> str:
        text = str(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("\n", " ")
        # Langflow reads \( \) and \[ \] as math. Escaping only "]" still disables links and images.
        for character in ("\\", "`", "*", "_", "]", "#", "!", "|", "$"):
            text = text.replace(character, "\\" + character)
        return text

    profile = result.get("profile") or {}
    placement = result.get("placement") or {}
    pending = result.get("pending") or {}
    decision = result.get("decision") or {}
    target = placement.get("target") or decision.get("target")
    missing = pending.get("required_fields") or placement.get("required_fields") or []
    missing_lines = [safe(", ".join(missing)) if missing else "None required"]
    if placement.get("conflicts"):
        missing_lines.append("Conflicts: " + safe("; ".join(placement["conflicts"])))
    if pending.get("question"):
        missing_lines.append("Question: " + safe(pending["question"]))
    evidence = profile.get("evidence") or {}
    present = [name for name in FACT_FIELDS if profile.get(name) is not None]
    evidence_lines = []
    if not present:
        evidence_lines.append("No extracted facts")
    for name in present:
        source = evidence.get(name)
        value = profile[name]
        if source:
            quote = json.dumps(source.get("quote", ""), ensure_ascii=False)
            evidence_lines.append(f"- {safe(name)} = {safe(value)}; source: {safe(quote)}")
        else:
            evidence_lines.append(f"- {safe(name)} = {safe(value)}; source: none")
    status_lines = [f"Status: {safe(result.get('status') or 'error')}"]
    if result.get("run_id"):
        status_lines.append(f"Run ID: {safe(result['run_id'])}")
    if result.get("explanation"):
        status_lines.append(f"Explanation: {safe(result['explanation'])}")
    if decision:
        status_lines.append(f"Decision: {safe(decision.get('action', 'recorded'))}")
        if decision.get("reason") and decision["reason"] != result.get("explanation"):
            status_lines.append(f"Decision reason: {safe(decision['reason'])}")
    if result.get("error"):
        status_lines.append(f"Error: {safe(result['error'])}")
        status_lines.append("Next step: " + safe(result.get("next_step") or "Check the local API and request, then retry."))
    next_step = ""
    responses = {
        "waiting_information": ("replace YOUR ANSWER, then submit this command",
                                {"information": "; ".join(f"{name}: YOUR ANSWER" for name in missing) or "YOUR ANSWER"}),
        "waiting_approval": ("to approve, submit this command", {"action": "approve"}),
    }
    if result.get("run_id") and result.get("status") in responses:
        instruction, response = responses[result["status"]]
        command = json.dumps({"action": "resume", "run_id": result["run_id"], "response": response})
        # Inline code wraps at 200% zoom. Langflow's fenced blocks drop keyboard focus on their copy button.
        next_step = f"\n\nNext step: {instruction}:\n\n`{command}`"
    sections = [
        "**Recommendation**\n\n" + f"Target: {safe(target or 'No target yet')}  \nRule: {safe(placement.get('rule_id') or 'None')}",
        "**Missing information**\n\n" + "  \n".join(missing_lines),
        "**Evidence**\n\n" + "\n".join(evidence_lines),
        "**Rejected alternatives**\n\nNot recorded by the coded rule engine.",
        "**Review status**\n\n" + "  \n".join(status_lines) + next_step,
    ]
    return "\n\n".join(sections)


class IntakeReviewComponent(Component):
    display_name = "Migration Intake Review"
    description = "Start, inspect, or resume one local architect review."
    icon = "ClipboardCheck"
    name = "IntakeReview"

    inputs = [MessageTextInput(name="command", display_name="Review command",
                               info="JSON: start with document, status with run_id, or resume with run_id and response")]
    outputs = [Output(name="result", display_name="Review result", method="review")]

    def review(self) -> Message:
        try:
            command = json.loads(self.command or "")
        except json.JSONDecodeError:
            problem = "The message is not a valid command" if (self.command or "").strip() else "The message was empty"
            return Message(text=render_review({
                "error": f"{problem}. Nothing was sent, so any review in progress is unchanged.",
                "next_step": "Copy the full command from the last reply that shows one, from { to }, and submit it. "
                             'To begin a review, submit {"action": "start", "document": "YOUR INTAKE TEXT"}',
            }))
        try:
            if not isinstance(command, dict):
                raise ValueError("command must be a JSON object")
            action = command.get("action")
            if action == "start" and set(command) == {"action", "document"} and isinstance(command["document"], str):
                method, path, body = "POST", "/runs", {"document": command["document"]}
            elif action == "status" and set(command) == {"action", "run_id"}:
                run_id = str(UUID(command["run_id"]))
                method, path, body = "GET", f"/runs/{run_id}", None
            elif action == "resume" and set(command) == {"action", "run_id", "response"} and isinstance(command["response"], dict):
                run_id = str(UUID(command["run_id"]))
                method, path, body = "POST", f"/runs/{run_id}/resume", {"response": command["response"]}
            else:
                raise ValueError("use start, status, or resume with the required fields")
            key = os.environ.get("INTAKE_API_KEY", "")
            if len(key) < 24:
                raise ValueError("INTAKE_API_KEY is not configured")
            request = Request("http://127.0.0.1:8765" + path,
                              data=json.dumps(body).encode("utf-8") if body is not None else None,
                              headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                              method=method)
            with urlopen(request, timeout=120) as response:
                result = json.load(response)
        except HTTPError as exc:
            if exc.code == 401:
                problem = "Local API authentication failed; check INTAKE_API_KEY in both processes"
            elif exc.code == 413:
                problem = "Intake document is too large for the local API"
            elif exc.code == 404:
                problem = "Run ID was not found in the local API"
            elif exc.code == 502:
                problem = "Model analysis failed in the local API; check the model connection and retry"
            else:
                problem = f"Local API rejected the request (HTTP {exc.code})"
            result = {"error": problem}
        except (URLError, TimeoutError):
            result = {"error": "Local intake API is unavailable"}
        except (ValueError, TypeError, KeyError) as exc:
            result = {"error": str(exc)}
        return Message(text=render_review(result))
