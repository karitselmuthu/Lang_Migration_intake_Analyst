"""Deterministic foundation for the Migration Intake Analyst."""

from .placement import Placement, recommend
from .schema import Evidence, WorkloadProfile

__all__ = ["Evidence", "Placement", "WorkloadProfile", "recommend"]
