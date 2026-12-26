"""Strict, JSON-friendly facts extracted from an untrusted intake document."""

from dataclasses import dataclass, field
from typing import Literal

WorkloadType = Literal["application", "database", "cache"]
DatabaseEngine = Literal["sql_server", "postgresql", "other"]
CacheEngine = Literal["redis", "other"]

FACT_FIELDS = ("workload_type", "container_ready", "requires_os_control", "database_engine", "cache_engine")


@dataclass(frozen=True)
class Evidence:
    quote: str
    start: int | None = None
    end: int | None = None

    def validate(self, document: str | None = None) -> None:
        if not isinstance(self.quote, str) or not self.quote.strip():
            raise ValueError("evidence quote must be nonempty text")
        if (self.start is None) != (self.end is None):
            raise ValueError("evidence offsets must be supplied together")
        if self.start is not None:
            if type(self.start) is not int or type(self.end) is not int or self.start < 0 or self.end < self.start:
                raise ValueError("invalid evidence offsets")
            if document is not None and document[self.start:self.end] != self.quote:
                raise ValueError("evidence quote does not match document offsets")


@dataclass(frozen=True)
class WorkloadProfile:
    workload_type: WorkloadType | None = None
    container_ready: bool | None = None
    requires_os_control: bool | None = None
    database_engine: DatabaseEngine | None = None
    cache_engine: CacheEngine | None = None
    evidence: dict[str, Evidence] = field(default_factory=dict)
    contradictions: dict[str, tuple[str, ...]] = field(default_factory=dict)  # fact name -> quotes that disagree

    def validate(self, document: str | None = None) -> None:
        if self.workload_type not in (None, "application", "database", "cache"):
            raise ValueError("invalid workload_type")
        for name in ("container_ready", "requires_os_control"):
            if getattr(self, name) is not None and type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean or null")
        if self.database_engine not in (None, "sql_server", "postgresql", "other"):
            raise ValueError("invalid database_engine")
        if self.cache_engine not in (None, "redis", "other"):
            raise ValueError("invalid cache_engine")
        if not isinstance(self.evidence, dict):
            raise ValueError("evidence must be a mapping")
        for name, item in self.evidence.items():
            if name not in FACT_FIELDS or not isinstance(item, Evidence):
                raise ValueError("evidence contains an invalid field or value")
            if getattr(self, name) is None:
                raise ValueError("evidence cannot refer to an absent fact")
            item.validate(document)
        if not isinstance(self.contradictions, dict):
            raise ValueError("contradictions must be a mapping")
        for name, quotes in self.contradictions.items():
            if name not in FACT_FIELDS or getattr(self, name) is not None:
                raise ValueError("a contradicted fact must be a known field without a value")
            if not isinstance(quotes, tuple) or not quotes:
                raise ValueError("a contradiction needs a quote")
            for quote in quotes:
                Evidence(quote).validate()
                if document is not None and quote not in document:
                    raise ValueError("contradiction quote not found in document")

    @classmethod
    def from_dict(cls, raw: dict, document: str | None = None) -> "WorkloadProfile":
        if not isinstance(raw, dict) or set(raw) - set(FACT_FIELDS) - {"evidence", "contradictions"}:
            raise ValueError("profile must be an object with known fields")
        evidence = raw.get("evidence", {})
        if not isinstance(evidence, dict):
            raise ValueError("evidence must be a mapping")
        for item in evidence.values():
            if not isinstance(item, dict) or set(item) - {"quote", "start", "end"} or "quote" not in item:
                raise ValueError("evidence entry must contain quote and optional offsets")
        contradictions = raw.get("contradictions", {})
        if not isinstance(contradictions, dict) or not all(
                isinstance(quotes, (list, tuple)) and all(isinstance(quote, str) for quote in quotes)
                for quotes in contradictions.values()):
            raise ValueError("contradictions must map facts to lists of quotes")
        profile = cls(**{name: raw.get(name) for name in FACT_FIELDS},
                      evidence={name: Evidence(**item) for name, item in evidence.items()},
                      contradictions={name: tuple(quotes) for name, quotes in contradictions.items()})
        profile.validate(document)
        return profile

    def to_dict(self) -> dict:
        return {**{name: getattr(self, name) for name in FACT_FIELDS},
                "evidence": {name: {"quote": item.quote, "start": item.start, "end": item.end}
                             for name, item in self.evidence.items()},
                **({"contradictions": {name: list(quotes) for name, quotes in self.contradictions.items()}}
                   if self.contradictions else {})}
