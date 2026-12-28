"""Aggregates dependency health probes into one report."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class HealthProbe(Protocol):
    """Port: one dependency that can report whether it is reachable."""

    @property
    def name(self) -> str: ...

    def is_healthy(self) -> bool: ...


class ComponentStatus(StrEnum):
    UP = "UP"
    DOWN = "DOWN"


class OverallStatus(StrEnum):
    OK = "OK"
    DEGRADED = "DEGRADED"


@dataclass(frozen=True, slots=True)
class HealthReport:
    status: OverallStatus
    components: dict[str, ComponentStatus]


class HealthService:
    def __init__(self, probes: Sequence[HealthProbe]) -> None:
        self._probes = tuple(probes)

    def check(self) -> HealthReport:
        components = {
            probe.name: ComponentStatus.UP if probe.is_healthy() else ComponentStatus.DOWN
            for probe in self._probes
        }
        all_up = all(status is ComponentStatus.UP for status in components.values())
        return HealthReport(
            status=OverallStatus.OK if all_up else OverallStatus.DEGRADED,
            components=components,
        )
