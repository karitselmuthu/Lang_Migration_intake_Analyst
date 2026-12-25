"""Optional Langfuse tracing with client-side redaction of intake content."""

from functools import lru_cache
import os

from langfuse import Langfuse
from langfuse.langchain import CallbackHandler
from langfuse.types import MaskOtelSpansParams, MaskOtelSpansResult, OtelSpanPatch


SAFE_STRING_ATTRIBUTES = frozenset({
    "langfuse.experiment.id", "langfuse.experiment.name",
    "langfuse.experiment.dataset.id", "langfuse.experiment.item.id",
    "langfuse.experiment.item.version", "langfuse.experiment.item.root_observation_id",
    "langfuse.observation.type", "langfuse.observation.level",
    "langfuse.observation.model.name", "gen_ai.request.model", "gen_ai.response.model",
    "langfuse.observation.usage_details", "langfuse.observation.cost_details",
})


def mask_otel_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    """Preserve structural and usage fields; remove untrusted free-text values."""
    patches = {}
    for identifier, span in params.spans.items():
        replacements = {}
        for key, value in span.attributes.items():
            if key in SAFE_STRING_ATTRIBUTES:
                continue
            if isinstance(value, str):
                replacements[key] = "[REDACTED]"
            elif isinstance(value, (list, tuple)) and value and all(isinstance(item, str) for item in value):
                replacements[key] = ["[REDACTED]"]
        if replacements:
            patches[identifier] = OtelSpanPatch(set_attributes=replacements)
    return MaskOtelSpansResult(span_patches=patches)


def langfuse_config() -> tuple[str, str, str] | None:
    public = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret = os.environ.get("LANGFUSE_SECRET_KEY")
    base_url = os.environ.get("LANGFUSE_BASE_URL") or os.environ.get("LANGFUSE_HOST")
    if not public or not secret or not base_url:
        return None
    return public, secret, base_url


@lru_cache(maxsize=2)
def _private_langfuse(public: str, secret: str, base_url: str) -> Langfuse:
    return Langfuse(public_key=public, secret_key=secret, base_url=base_url,
                   mask_otel_spans=mask_otel_spans)


def private_langfuse() -> Langfuse | None:
    config = langfuse_config()
    if config is None:
        return None
    try:
        return _private_langfuse(*config)
    except Exception:
        return None


def langfuse_handler() -> CallbackHandler | None:
    config = langfuse_config()
    if config is None or private_langfuse() is None:
        return None
    try:
        return CallbackHandler(public_key=config[0])
    except Exception:
        return None
