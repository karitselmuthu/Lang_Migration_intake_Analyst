"""Keep untrusted intake content out of LangSmith trace payloads."""

from contextlib import contextmanager
from functools import lru_cache
import os
from typing import Iterator

from langsmith import Client, get_tracing_context, tracing_context


def _redact_trace_values(value):
    """Fail closed for free-text error fields that may contain intake content."""
    if isinstance(value, dict):
        return {key: _redact_trace_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_trace_values(item) for item in value]
    if isinstance(value, str):
        return "[REDACTED]"
    return value


@lru_cache(maxsize=4)
def _private_client(api_key: str, endpoint: str | None, workspace_id: str | None) -> Client:
    return Client(api_key=api_key, api_url=endpoint or None, workspace_id=workspace_id or None,
                  hide_inputs=True, hide_outputs=True, hide_metadata=True,
                  anonymizer=_redact_trace_values)


@contextmanager
def private_trace_scope() -> Iterator[None]:
    """Use redacted traces, or disable tracing if a safe client cannot start."""
    current = get_tracing_context()
    api_key = os.environ.get("LANGSMITH_API_KEY")
    if not api_key:
        with tracing_context(**{**current, "enabled": False}):
            yield
        return
    try:
        client = _private_client(api_key, os.environ.get("LANGSMITH_ENDPOINT"),
                                 os.environ.get("LANGSMITH_WORKSPACE_ID"))
    except Exception:
        with tracing_context(**{**current, "enabled": False}):
            yield
        return
    with tracing_context(**{**current, "client": client}):
        yield
