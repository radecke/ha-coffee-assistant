"""Flow phases at the Home Assistant level: start power (1.1.3b5, decision 0067).

Same harness as ``test_profiles_ha``: scale frames at 10 Hz on a controlled
clock, a fake pump ``number``. The profile is a flow phase after a phase at
full power; the cup is tared, the first drops come after the pump start.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from collections.abc import Generator  # noqa: E402
from unittest.mock import patch  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from test_integration import Scale, mock_plug  # noqa: E402
from test_profiles_ha import _call, _setup_profiles, _tare  # noqa: E402
from test_throttle_ha import Pump, ThrottleClock, _shot  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import throttle as throttle_mod  # noqa: E402

PUMP_MIN = 10.0
PROFILE = {
    "label": "Flow test",
    "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 10, "pump": 100},
        {"name": "Flow", "duration": 40, "pump": {"target": "flow", "flow": 1.2},
         "targets": [{"type": "volumetric", "operator": "gte", "value": 40}]},
    ],
}
TWO_FLOWS = {
    "label": "Two flows",
    "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 10, "pump": 100},
        {"name": "Flow", "duration": 8, "pump": {"target": "flow", "flow": 1.2}},
        {"name": "Open", "duration": 6, "pump": 100},
        {"name": "Flow 2", "duration": 40, "pump": {"target": "flow", "flow": 1.2},
         "targets": [{"type": "volumetric", "operator": "gte", "value": 95}]},
    ],
}


@pytest.fixture
def tclock(clock: Clock) -> Generator[Clock]:
    with patch.object(throttle_mod, "time", ThrottleClock(clock)):
        yield clock


async def _prepare(
    hass: HomeAssistant, entry, tclock, *, mode: str = "throttle",
    profile: dict | None = None,
):
    await _setup_profiles(hass, entry, mode=mode, pump_min=PUMP_MIN)
    mock_plug(hass)
    station = entry.runtime_data
    throttle = station.autostop.throttle
    await _call(hass, "import_profile", {"profile": profile or PROFILE}, response=False)
    throttle.select_profile((profile or PROFILE)["label"])
    throttle.set_full_flow(5.4)
    pump = Pump(hass)
    scale = Scale(station, tclock)
    _tare(scale)
    return station, throttle, pump, scale


async def _brew(hass, scale, tclock, pump, **kw) -> dict[str, Any]:
    kw.setdefault("qa", 1.2)
    kw.setdefault("seconds", 40.0)
    return await _shot(hass, scale, tclock, pump=pump, **kw)


async def test_a_flow_phase_starts_at_a_computed_power_and_records_it(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    await _brew(hass, scale, tclock, pump)
    record = station.brews.last["throttle"]
    phases = record["flow_phases"]
    assert len(phases) == 1
    first = phases[0]
    # The start power is not the power before (100 %): the pump model's
    # start value (flow ~ power) from the flow at the phase change.
    assert first["phase"] == 1 and first["source"] == "measured_flow"
    assert first["target_flow"] == 1.2 and first["start_power"] < 90.0
    assert first["start_floored"] is False and first["flow_unreliable"] is None
    assert record["power"][0][1] == 100.0
    assert any(abs(p[1] - first["start_power"]) < 0.51 for p in record["power"][1:])
    assert set(first) == {
        "phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable",
    }
    # Nothing is learned from a flow phase (decision 0067, O8).
    assert throttle.model.count == 0 and len(throttle.journal) == 0
    assert record["learned"] is False
    json.dumps(record)


async def test_observe_mode_computes_but_never_writes(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock, mode="observe")
    await _brew(hass, scale, tclock, pump)
    assert pump.calls == []
    first = station.brews.last["throttle"]["flow_phases"][0]
    assert first["source"] in ("measured_flow", "previous", "full_flow")
    assert throttle.model.count == 0 and len(throttle.journal) == 0


async def test_two_flow_phases_are_two_records(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock, profile=TWO_FLOWS)
    await _brew(hass, scale, tclock, pump, seconds=60.0)
    phases = station.brews.last["throttle"]["flow_phases"]
    assert [p["phase"] for p in phases] == [1, 3]
    assert all(p["start_power"] < 100.0 for p in phases)
    assert throttle.model.count == 0
