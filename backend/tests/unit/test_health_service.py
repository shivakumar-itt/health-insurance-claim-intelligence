from __future__ import annotations

from dataclasses import dataclass

from app.services.health_service import ComponentStatus, HealthService, OverallStatus


@dataclass
class StubProbe:
    name: str
    healthy: bool

    def is_healthy(self) -> bool:
        return self.healthy


def test_all_components_up_gives_ok() -> None:
    report = HealthService([StubProbe("database", True), StubProbe("vector", True)]).check()
    assert report.status is OverallStatus.OK
    assert report.components == {"database": ComponentStatus.UP, "vector": ComponentStatus.UP}


def test_any_component_down_gives_degraded() -> None:
    report = HealthService([StubProbe("database", True), StubProbe("vector", False)]).check()
    assert report.status is OverallStatus.DEGRADED
    assert report.components["vector"] is ComponentStatus.DOWN


def test_no_probes_is_ok() -> None:
    assert HealthService([]).check().status is OverallStatus.OK
