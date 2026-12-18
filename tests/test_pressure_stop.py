"""Pressure metrics end at the timer stop (1.4.0b6): the metrics of a brew with
points after ``duration`` (the sensor then measures against the valve)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.coffee_assistant import pressure as pressure_mod  # noqa: E402
from custom_components.coffee_assistant.brews import BrewHistory, apply_pressure  # noqa: E402

# [t, bar]: 6 bar to the stop at 30 s, 9.5 bar after it (the valve).
POINTS = [[float(t), 6.0] for t in range(0, 31)] + [[float(t), 9.5] for t in range(31, 43)]
# [t, weight, flow]: a weight curve whose main phase reaches past the stop.
PROFILE = [[float(t), min(40.0, max(0.0, (t - 5) * 1.3)), 1.3] for t in range(0, 43)]


def _brew(**extra: Any) -> dict[str, Any]:
    return {"id": "b1", "duration": 30.0, "profile": [list(p) for p in PROFILE], **extra}


def test_apply_pressure_passes_the_duration() -> None:
    brew = _brew()
    apply_pressure(brew, {"pressure": [list(p) for p in POINTS]})
    assert brew["metrics"]["peak_pressure"] == 6.0
    assert brew["metrics"]["mean_pressure"] == 6.0
    # The stored points stay as they are.
    assert brew["pressure"][-1] == [42.0, 9.5]


def test_the_stop_boundary_is_inclusive() -> None:
    pts = [[29.0, 5.0], [30.0, 7.0], [30.01, 9.0]]
    assert pressure_mod.pressure_metrics([], pts, None, 30.0)["peak_pressure"] == 7.0
    assert pressure_mod.pressure_metrics([], pts, None, 30.01)["peak_pressure"] == 9.0


def test_old_stored_metrics_are_recomputed_on_load() -> None:
    old = _brew(
        pressure=[list(p) for p in POINTS],
        metrics={"first_drop": 6.0, "peak_pressure": 9.5, "mean_pressure": 8.1},
    )
    pour = {"id": "p1", "method": "pourover", "duration": 30.0, "pressure": [list(p) for p in POINTS]}
    plain = _brew(id="b2", metrics={"first_drop": 6.0})
    history = object.__new__(BrewHistory)

    class _Store:
        async def async_load(self) -> dict[str, Any]:
            return {"brews": [old, plain, pour], "brew_count": 3, "coffee_total": 0}

    history._store = _Store()  # type: ignore[attr-defined]
    asyncio.run(history.async_load())
    brew = history.brews[0]
    assert brew["metrics"]["peak_pressure"] == 6.0
    assert brew["metrics"]["mean_pressure"] == 6.0
    assert brew["metrics"]["first_drop"] == 6.0, "other metrics stay"
    assert "peak_pressure" not in history.brews[1]["metrics"], "no pressure, none added"
    assert "metrics" not in history.brews[2] or "peak_pressure" not in history.brews[2]["metrics"]


def test_a_damaged_point_does_not_fail_the_load() -> None:
    bad = _brew(pressure=[{"t": 1}, [2.0, 3.0]], metrics={"first_drop": 6.0, "peak_pressure": 9.0})
    history = object.__new__(BrewHistory)

    class _Store:
        async def async_load(self) -> dict[str, Any]:
            return {"brews": [bad], "brew_count": 1, "coffee_total": 0}

    history._store = _Store()  # type: ignore[attr-defined]
    asyncio.run(history.async_load())
    assert history.brews[0]["metrics"]["peak_pressure"] == 9.0, "kept"
