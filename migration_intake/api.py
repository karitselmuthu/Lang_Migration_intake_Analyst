"""Authenticated localhost HTTP adapter for the durable review workflow."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
from pathlib import Path
import re
from typing import Callable

from .langchain_step import IntakeError, MAX_DOCUMENT_CHARS
from .workflow import MigrationWorkflow, WorkflowError

MAX_BODY_BYTES = 65536
RUN_PATH = re.compile(r"/runs/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(/resume)?")


def make_handler(state_dir: Path, api_key: str, analyst_factory: Callable):
    if not api_key or len(api_key) < 24:
        raise ValueError("API key must contain at least 24 characters")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            # Request paths can contain user-controlled text; never log them.
            return

        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied, "Bearer " + api_key):
                self._send(401, {"error": "unauthorized"})
                return False
            return True

        def _body(self) -> dict | None:
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self._send(415, {"error": "application/json required"})
                return None
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self._send(400, {"error": "Content-Length required"})
                return None
            if length < 1 or length > MAX_BODY_BYTES:
                self._send(413, {"error": "request body size invalid"})
                return None
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeError, ValueError):
                self._send(400, {"error": "invalid JSON"})
                return None
            if not isinstance(data, dict):
                self._send(400, {"error": "JSON object required"})
                return None
            return data

        def _route(self):
            if "?" in self.path or "#" in self.path:
                return None
            return RUN_PATH.fullmatch(self.path)

        def do_GET(self) -> None:
            if not self._authorized():
                return
            route = self._route()
            if route is None or route.group(2):
                self._send(404, {"error": "not found"})
                return
            try:
                with MigrationWorkflow(state_dir, analyst_factory()) as workflow:
                    result = workflow.status(route.group(1))
            except WorkflowError as exc:
                self._send(404 if str(exc) == "unknown run" else 409, {"error": str(exc)})
                return
            except Exception:
                self._send(503, {"error": "workflow unavailable"})
                return
            self._send(200, result)

        def do_POST(self) -> None:
            if not self._authorized():
                return
            route = self._route()
            if self.path != "/runs" and (route is None or not route.group(2)):
                self._send(404, {"error": "not found"})
                return
            data = self._body()
            if data is None:
                return
            if self.path == "/runs":
                if set(data) != {"document"} or not isinstance(data["document"], str):
                    self._send(400, {"error": "document text required"})
                    return
                if not data["document"].strip() or len(data["document"]) > MAX_DOCUMENT_CHARS:
                    self._send(413, {"error": "document size invalid"})
                    return
            elif set(data) != {"response"} or not isinstance(data["response"], dict):
                self._send(400, {"error": "response object required"})
                return
            try:
                with MigrationWorkflow(state_dir, analyst_factory()) as workflow:
                    result = (workflow.start(data["document"]) if self.path == "/runs"
                              else workflow.resume(route.group(1), data["response"]))
            except WorkflowError as exc:
                self._send(404 if str(exc) == "unknown run" else 400, {"error": str(exc)})
                return
            except IntakeError:
                self._send(502, {"error": "model analysis failed; check the model connection and retry"})
                return
            except Exception:
                self._send(503, {"error": "workflow unavailable"})
                return
            self._send(200, result)

    return Handler


def create_server(host: str, port: int, state_dir: Path, api_key: str,
                  analyst_factory: Callable) -> HTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("API must bind to localhost")
    return HTTPServer((host, port), make_handler(state_dir, api_key, analyst_factory))
