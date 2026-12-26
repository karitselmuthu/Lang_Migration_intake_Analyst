"""Durable, single-reviewer LangGraph workflow for clarification and approval."""

from __future__ import annotations

import fcntl
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
import threading
from typing import Any, Protocol, TypedDict
from uuid import uuid4

os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .langchain_step import AnalystResult, IntakeError, MAX_DOCUMENT_CHARS
from .langfuse_step import langfuse_handler
from .tracing import private_trace_scope

MAX_CLARIFICATIONS = 3
TARGETS = frozenset(("AKS", "VM", "Azure SQL", "PostgreSQL", "Azure Redis"))


class WorkflowError(ValueError):
    """A run, action, or saved state is invalid."""


class Analyst(Protocol):
    def analyze(self, document: str, clarified_from: int | None = None) -> AnalystResult: ...


class RunState(TypedDict, total=False):
    run_id: str
    document: str
    original_length: int
    clarification_count: int
    profile: dict[str, Any]
    placement: dict[str, Any]
    explanation: str
    cited_fields: list[str]
    approval_action: str
    final_target: str
    approval_reason: str
    requested_question: str
    status: str
    decision: dict[str, Any]


class MigrationWorkflow:
    """One process owns a private state directory and its SQLite checkpoints."""

    def __init__(self, state_dir: Path, analyst: Analyst):
        self.state_dir = Path(state_dir)
        self.analyst = analyst
        self._mutex = threading.RLock()
        self.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.state_dir, 0o700)
        self.db_path = self.state_dir / "runs.sqlite3"
        self.key_path = self.state_dir / "runs.sqlite3.key"
        self.signature_path = self.state_dir / "runs.sqlite3.hmac"
        self.lock_path = self.state_dir / "runs.sqlite3.run.lock"
        self._lock_fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.chmod(self.lock_path, 0o600)
        try:
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(self._lock_fd)
            raise WorkflowError("state directory is in use by another process") from exc

        try:
            fresh = not self.db_path.exists()
            if fresh:
                if self.key_path.exists() or self.signature_path.exists():
                    raise WorkflowError("saved state is incomplete")
                fd = os.open(self.db_path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
                os.close(fd)
                key_fd = os.open(self.key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(key_fd, "wb") as stream:
                    stream.write(secrets.token_bytes(32))
            else:
                self._verify()
            os.chmod(self.db_path, 0o600)
            os.chmod(self.key_path, 0o600)
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode=DELETE")
            self.conn.execute("PRAGMA synchronous=FULL")
            self.conn.execute("""CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY, status TEXT NOT NULL, error TEXT
            )""")
            self.conn.execute("""CREATE TABLE IF NOT EXISTS decisions (
                run_id TEXT PRIMARY KEY, action TEXT NOT NULL, target TEXT NOT NULL,
                reason TEXT NOT NULL, FOREIGN KEY(run_id) REFERENCES runs(run_id)
            )""")
            self.conn.commit()
            # LangGraph writes checkpoints from worker threads. Keep its transactions
            # separate from the runs and decisions written by graph nodes.
            self.checkpoint_conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self.checkpoint_conn.execute("PRAGMA synchronous=FULL")
            self.checkpointer = SqliteSaver(self.checkpoint_conn)
            self.checkpointer.setup()
            self.graph = self._build_graph()
            self._seal()
        except BaseException:
            if hasattr(self, "checkpoint_conn"):
                self.checkpoint_conn.close()
            if hasattr(self, "conn"):
                self.conn.close()
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            raise

    def close(self) -> None:
        try:
            self._verify()
            self.checkpoint_conn.close()
            self.conn.close()
            self._write_signature()
        finally:
            self.checkpoint_conn.close()
            self.conn.close()
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)

    def __enter__(self) -> MigrationWorkflow:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _digest(self) -> str:
        return hmac.new(self.key_path.read_bytes(), self.db_path.read_bytes(), hashlib.sha256).hexdigest()

    def _verify(self) -> None:
        if not self.db_path.exists() or not self.key_path.exists() or not self.signature_path.exists():
            raise WorkflowError("saved state is incomplete")
        try:
            valid = hmac.compare_digest(self.signature_path.read_text(encoding="ascii"), self._digest())
        except (OSError, UnicodeError, ValueError) as exc:
            raise WorkflowError("saved state failed integrity verification") from exc
        if not valid:
            raise WorkflowError("saved state failed integrity verification")

    def _seal(self) -> None:
        self.conn.commit()
        self._write_signature()

    def _write_signature(self) -> None:
        temporary = self.signature_path.with_suffix(".hmac.tmp")
        fd = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(self._digest())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.signature_path)
        os.chmod(self.signature_path, 0o600)

    def _build_graph(self):
        builder = StateGraph(RunState)
        builder.add_node("analyze", self._analyze)
        builder.add_node("request_information", self._request_information)
        builder.add_node("approval", self._approval)
        builder.add_node("record", self._record)
        builder.add_node("fail", self._fail)
        builder.add_edge(START, "analyze")
        builder.add_conditional_edges("analyze", self._route_after_analysis)
        builder.add_edge("request_information", "analyze")
        builder.add_conditional_edges("approval", self._route_after_approval)
        builder.add_edge("record", END)
        builder.add_edge("fail", END)
        return builder.compile(checkpointer=self.checkpointer)

    def _analyze(self, state: RunState) -> RunState:
        # Runs saved before original_length existed keep their earlier behaviour.
        clarified = state["clarification_count"] > 0 and "original_length" in state
        result = self.analyst.analyze(state["document"], *([state["original_length"]] if clarified else []))
        return {
            "profile": result.profile.to_dict(),
            "placement": {
                "status": result.placement.status,
                "target": result.placement.target,
                "rule_id": result.placement.rule_id,
                "required_fields": list(result.placement.required_fields),
                "conflicts": list(result.placement.conflicts),
            },
            "explanation": result.explanation,
            "cited_fields": list(result.cited_fields),
        }

    @staticmethod
    def _route_after_analysis(state: RunState) -> str:
        status = state["placement"]["status"]
        if status == "ready":
            return "approval"
        if status in ("needs_information", "conflict") and state["clarification_count"] < MAX_CLARIFICATIONS:
            return "request_information"
        return "fail"

    @staticmethod
    def _request_information(state: RunState) -> RunState:
        placement = state["placement"]
        response = interrupt({
            "kind": "information", "required_fields": placement["required_fields"],
            "conflicts": placement["conflicts"], "question": state.get("requested_question", ""),
            "attempt": state["clarification_count"] + 1,
        })
        information = response.get("information") if isinstance(response, dict) else None
        if not isinstance(information, str) or not information.strip():
            raise WorkflowError("information must be nonempty text")
        document = state["document"] + "\n\nArchitect clarification:\n" + information.strip()
        if len(document) > MAX_DOCUMENT_CHARS:
            raise WorkflowError("combined intake document is too long")
        return {
            "document": document,
            "clarification_count": state["clarification_count"] + 1,
            "requested_question": "",
        }

    @staticmethod
    def _approval(state: RunState) -> RunState:
        response = interrupt({
            "kind": "approval", "target": state["placement"]["target"],
            "rule_id": state["placement"]["rule_id"], "profile": state["profile"],
            "explanation": state["explanation"], "cited_fields": state["cited_fields"],
        })
        if not isinstance(response, dict):
            raise WorkflowError("approval response must be an object")
        action = response.get("action")
        if action == "approve":
            reason = response.get("reason")
            if reason is not None and (not isinstance(reason, str) or not reason.strip()):
                raise WorkflowError("approval reason must be nonempty text when supplied")
            return {"approval_action": action, "final_target": state["placement"]["target"],
                    "approval_reason": reason.strip() if reason is not None else state["explanation"]}
        if action == "override":
            target, reason = response.get("target"), response.get("reason")
            if target not in TARGETS or not isinstance(reason, str) or not reason.strip():
                raise WorkflowError("override requires a valid target and nonempty reason")
            return {"approval_action": action, "final_target": target, "approval_reason": reason.strip()}
        if action == "request_information":
            question = response.get("question")
            if not isinstance(question, str) or not question.strip():
                raise WorkflowError("information request requires a question")
            if state["clarification_count"] >= MAX_CLARIFICATIONS:
                raise WorkflowError("clarification limit reached")
            return {"approval_action": action, "requested_question": question.strip()}
        raise WorkflowError("unknown approval action")

    @staticmethod
    def _route_after_approval(state: RunState) -> str:
        return "request_information" if state["approval_action"] == "request_information" else "record"

    def _record(self, state: RunState) -> RunState:
        action = state["approval_action"]
        if action not in ("approve", "override") or state["final_target"] not in TARGETS:
            raise WorkflowError("a valid architect action is required before recording")
        expected = (action, state["final_target"], state["approval_reason"])
        self.conn.execute("INSERT OR IGNORE INTO decisions (run_id, action, target, reason) VALUES (?, ?, ?, ?)",
                          (state["run_id"], *expected))
        actual = self.conn.execute("SELECT action, target, reason FROM decisions WHERE run_id = ?",
                                   (state["run_id"],)).fetchone()
        if tuple(actual) != expected:
            raise WorkflowError("decision already recorded with different values")
        self.conn.commit()
        return {"status": "approved" if action == "approve" else "overridden",
                "decision": {"action": action, "target": actual["target"], "reason": actual["reason"]}}

    @staticmethod
    def _fail(state: RunState) -> RunState:
        return {"status": "failed"}

    @staticmethod
    def _config(run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}}

    @staticmethod
    def _invoke_config(run_id: str) -> dict[str, Any]:
        config = MigrationWorkflow._config(run_id)
        handler = langfuse_handler()
        if handler is not None:
            config["callbacks"] = [handler]
        return config

    def _row(self, run_id: str):
        row = self.conn.execute("SELECT status, error FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise WorkflowError("unknown run")
        return row

    def _status_unlocked(self, run_id: str) -> dict[str, Any]:
        row = self._row(run_id)
        snapshot = self.graph.get_state(self._config(run_id))
        values = snapshot.values or {}
        pending = None
        for task in snapshot.tasks:
            if task.interrupts:
                pending = task.interrupts[0].value
                break
        decision_row = self.conn.execute("SELECT action, target, reason FROM decisions WHERE run_id = ?",
                                         (run_id,)).fetchone()
        decision = dict(decision_row) if decision_row else None
        return {"run_id": run_id, "status": row["status"], "profile": values.get("profile"),
                "placement": values.get("placement"), "explanation": values.get("explanation"),
                "cited_fields": values.get("cited_fields", []), "pending": pending,
                "decision": decision, "error": row["error"]}

    def start(self, document: str) -> dict[str, Any]:
        if not isinstance(document, str) or not document.strip() or len(document) > MAX_DOCUMENT_CHARS:
            raise WorkflowError("document must be nonempty text within the size limit")
        with self._mutex:
            self._verify()
            run_id = str(uuid4())
            self.conn.execute("INSERT INTO runs (run_id, status) VALUES (?, 'running')", (run_id,))
            self.conn.commit()
            try:
                with private_trace_scope():
                    self.graph.invoke({"run_id": run_id, "document": document,
                                       "original_length": len(document), "clarification_count": 0},
                                      config=self._invoke_config(run_id))
                status = self._pending_status(run_id)
                self.conn.execute("UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))
            except Exception as exc:
                self.conn.execute("UPDATE runs SET status = 'failed', error = ? WHERE run_id = ?",
                                  (type(exc).__name__, run_id))
                raise
            finally:
                self._seal()
            return self._status_unlocked(run_id)

    def _reopen_question(self, run_id: str, before: dict[str, Any]) -> None:
        """Return a run to the question it was waiting on, so a failed model call costs no attempt."""
        config = self._config(run_id)
        # The question came from the architect or from the rules; pick the node that leads back to it.
        source = "approval" if before.get("requested_question") else "analyze"
        self.graph.update_state(config, {key: before[key] for key in ("document", "clarification_count")}
                                | {"requested_question": before.get("requested_question", "")}, as_node=source)
        self.graph.invoke(None, config=config)

    def _pending_status(self, run_id: str) -> str:
        snapshot = self.graph.get_state(self._config(run_id))
        for task in snapshot.tasks:
            if task.interrupts:
                return "waiting_information" if task.interrupts[0].value["kind"] == "information" else "waiting_approval"
        return snapshot.values.get("status", "failed")

    def status(self, run_id: str) -> dict[str, Any]:
        with self._mutex:
            self._verify()
            return self._status_unlocked(run_id)

    def resume(self, run_id: str, response: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(response, dict):
            raise WorkflowError("resume response must be an object")
        with self._mutex:
            self._verify()
            status = self._row(run_id)["status"]
            if status in ("approved", "overridden"):
                return self._status_unlocked(run_id)
            if status not in ("waiting_information", "waiting_approval"):
                raise WorkflowError("run is not waiting for a response")
            state = self.graph.get_state(self._config(run_id)).values
            if status == "waiting_information":
                information = response.get("information")
                if not isinstance(information, str) or not information.strip():
                    raise WorkflowError("information must be nonempty text")
                if len(state["document"]) + len(information.strip()) + len("\n\nArchitect clarification:\n") > MAX_DOCUMENT_CHARS:
                    raise WorkflowError("combined intake document is too long")
            else:
                action = response.get("action")
                if action not in ("approve", "override", "request_information"):
                    raise WorkflowError("unknown approval action")
                if action == "override" and (response.get("target") not in TARGETS or
                                             not isinstance(response.get("reason"), str) or
                                             not response["reason"].strip()):
                    raise WorkflowError("override requires a valid target and nonempty reason")
                if action == "approve" and response.get("reason") is not None and (
                    not isinstance(response["reason"], str) or not response["reason"].strip()
                ):
                    raise WorkflowError("approval reason must be nonempty text when supplied")
                if action == "request_information" and (not isinstance(response.get("question"), str) or
                                                        not response["question"].strip()):
                    raise WorkflowError("information request requires a question")
                if action == "request_information" and state["clarification_count"] >= MAX_CLARIFICATIONS:
                    raise WorkflowError("clarification limit reached")
            self.conn.execute("UPDATE runs SET status = 'running' WHERE run_id = ?", (run_id,))
            self.conn.commit()
            try:
                with private_trace_scope():
                    self.graph.invoke(Command(resume=response), config=self._invoke_config(run_id))
                self.conn.execute("UPDATE runs SET status = ? WHERE run_id = ?",
                                  (self._pending_status(run_id), run_id))
            except Exception as exc:
                if status == "waiting_information" and isinstance(exc, IntakeError):
                    with private_trace_scope():
                        self._reopen_question(run_id, state)
                    self.conn.execute("UPDATE runs SET status = ? WHERE run_id = ?",
                                      (self._pending_status(run_id), run_id))
                    raise
                self.conn.execute("UPDATE runs SET status = 'failed', error = ? WHERE run_id = ?",
                                  (type(exc).__name__, run_id))
                raise
            finally:
                self._seal()
            return self._status_unlocked(run_id)
