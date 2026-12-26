"""Auditable placement rules. No model output can select a target directly."""

from dataclasses import dataclass
from typing import Literal

from .schema import WorkloadProfile

Target = Literal["AKS", "VM", "Azure SQL", "PostgreSQL", "Azure Redis"]
Status = Literal["ready", "needs_information", "conflict", "unsupported"]


# Facts that do not apply to each workload type. Stating one raises a conflict.
MISFITS = {
    "application": ("database_engine", "cache_engine"),
    "database": ("container_ready", "requires_os_control", "cache_engine"),
    "cache": ("container_ready", "requires_os_control", "database_engine"),
}


@dataclass(frozen=True)
class Placement:
    status: Status
    target: Target | None
    rule_id: str | None
    required_fields: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()


def recommend(profile: WorkloadProfile) -> Placement:
    profile.validate()
    if profile.contradictions:
        return Placement("conflict", None, None, conflicts=tuple(
            f"{name} has different values: " + " / ".join(f'"{" ".join(quote.split())}"' for quote in quotes)
            for name, quotes in profile.contradictions.items()))
    if profile.workload_type is None:
        return Placement("needs_information", None, None, ("workload_type",))

    conflicts: list[str] = []
    if profile.workload_type == "application":
        if profile.database_engine is not None:
            conflicts.append("database_engine applies to database workloads")
        if profile.cache_engine is not None:
            conflicts.append("cache_engine applies to cache workloads")
    elif profile.workload_type == "database":
        if profile.container_ready is not None or profile.requires_os_control is not None:
            conflicts.append("application hosting facts apply only to applications")
        if profile.cache_engine is not None:
            conflicts.append("cache_engine applies to cache workloads")
    else:
        if profile.container_ready is not None or profile.requires_os_control is not None:
            conflicts.append("application hosting facts apply only to applications")
        if profile.database_engine is not None:
            conflicts.append("database_engine applies to database workloads")
    if conflicts:
        return Placement("conflict", None, None, conflicts=tuple(conflicts))

    if profile.workload_type == "database":
        if profile.database_engine is None:
            return Placement("needs_information", None, None, ("database_engine",))
        if profile.database_engine == "sql_server":
            return Placement("ready", "Azure SQL", "database.sql_server")
        if profile.database_engine == "postgresql":
            return Placement("ready", "PostgreSQL", "database.postgresql")
        return Placement("unsupported", None, "database.other")

    if profile.workload_type == "cache":
        if profile.cache_engine is None:
            return Placement("needs_information", None, None, ("cache_engine",))
        if profile.cache_engine == "redis":
            return Placement("ready", "Azure Redis", "cache.redis")
        return Placement("unsupported", None, "cache.other")

    if profile.requires_os_control is True:
        return Placement("ready", "VM", "application.os_control")
    if profile.container_ready is False:
        return Placement("ready", "VM", "application.not_container_ready")
    if profile.container_ready is None:
        return Placement("needs_information", None, None, ("container_ready",))
    if profile.requires_os_control is None:
        return Placement("needs_information", None, None, ("requires_os_control",))
    return Placement("ready", "AKS", "application.container_ready")
