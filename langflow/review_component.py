"""Source for the Langflow review component; exported flow embeds this code."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from lfx.custom import Component
from lfx.io import MessageTextInput, Output
from lfx.schema.message import Message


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
            command = json.loads(self.command)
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
            result = {"error": f"Local API returned HTTP {exc.code}"}
        except (URLError, TimeoutError):
            result = {"error": "Local intake API is unavailable"}
        except (ValueError, TypeError, KeyError) as exc:
            result = {"error": str(exc)}
        # Escape markup in the chat result; untrusted intake text is never rendered as HTML.
        text = json.dumps(result, ensure_ascii=True, indent=2).replace("<", "\\u003c").replace(">", "\\u003e")
        return Message(text=text)
