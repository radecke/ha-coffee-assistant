"""Flow phases at the Home Assistant level (1.1.3b5, decision 0067).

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
from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.throttle_model import ThrottleModel  # noqa: E402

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
    hass: HomeAssistant, entry, tclock, *, mode: str = "throttle", learning: bool = True,
    profile: dict | None = None,
):
    await _setup_profiles(hass, entry, mode=mode, pump_min=PUMP_MIN)
    mock_plug(hass)
    station = entry.runtime_data
    throttle = station.autostop.throttle
    await _call(hass, "import_profile", {"profile": profile or PROFILE}, response=False)
    throttle.select_profile((profile or PROFILE)["label"])
    throttle.set_learning(learning)
    throttle.set_full_flow(5.4)
    pump = Pump(hass)
    scale = Scale(station, tclock)
    _tare(scale)
    return station, throttle, pump, scale


async def _brew(hass, scale, tclock, pump, **kw) -> dict[str, Any]:
    kw.setdefault("qa", 1.2)
    kw.setdefault("seconds", 40.0)
    return await _shot(hass, scale, tclock, pump=pump, **kw)


async def test_a_flow_phase_starts_at_a_computed_power_and_teaches_the_pump(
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
    assert record["power"][0][1] == 100.0
    assert any(abs(p[1] - first["start_power"]) < 0.51 for p in record["power"][1:])
    # One sample, learned: the model, the journal (brew id, phase), the flag.
    assert first["sample"] is not None and first["sample_reason"] is None, first
    assert first["learned"] is True and record["learned"] is True
    assert throttle.model.count == 1
    entries = throttle.journal.entries
    assert len(entries) == 1 and entries[0]["phase"] == 1
    assert entries[0]["brew_id"] == station.brews.last["id"]
    assert station.autostop.learned(station.brews.last)
    json.dumps(record)


async def test_deleting_the_brew_takes_the_flow_phase_samples_out(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock, profile=TWO_FLOWS)
    await _brew(hass, scale, tclock, pump, seconds=60.0)
    brew = station.brews.last
    phases = brew["throttle"]["flow_phases"]
    assert [p["phase"] for p in phases] == [1, 3]
    learned = [p for p in phases if p["learned"]]
    assert len(learned) == 2, phases  # two phases, two samples, one brew
    assert throttle.model.count == 2
    assert [e["brew_id"] for e in throttle.journal.entries] == [brew["id"]] * 2
    assert [e["phase"] for e in throttle.journal.entries] == [1, 3]
    response = await hass.services.async_call(
        "coffee_assistant", "delete_brew", {"brew_id": brew["id"]}, blocking=True,
        return_response=True,
    )
    assert response["removed_from_learning"] is True
    assert throttle.model.count == 0 and len(throttle.journal) == 0
    assert throttle.model.to_dict() == ThrottleModel().to_dict()


async def test_learning_off_measures_nothing_into_the_model(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock, learning=False)
    await _brew(hass, scale, tclock, pump)
    first = station.brews.last["throttle"]["flow_phases"][0]
    assert first["source"] == "measured_flow" and first["learned"] is False
    assert throttle.model.count == 0 and len(throttle.journal) == 0
    assert station.brews.last["throttle"]["learned"] is False


async def test_observe_mode_computes_but_never_writes_or_learns(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock, mode="observe")
    await _brew(hass, scale, tclock, pump)
    assert pump.calls == []
    first = station.brews.last["throttle"]["flow_phases"][0]
    assert first["sample"] is None and first["sample_reason"] is None and not first["learned"]
    assert throttle.model.count == 0 and len(throttle.journal) == 0


async def test_a_late_scale_timer_teaches_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The scale timer starts after the first drops (a test shot with water
    from the start, weight already rising when the timer starts): no first
    drop after the start, no value - even though the step itself is clean."""
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    await _brew(hass, scale, tclock, pump, first_drop=0.5, qa=1.0)
    run = throttle.profiles.current or throttle.profiles.last_run
    phases = run.run.flow_phases
    assert phases and phases[0]["sample"] is None and not phases[0]["learned"]
    assert phases[0]["sample_reason"] == "timer_after_first_drop", phases
    assert throttle.model.count == 0 and len(throttle.journal) == 0


async def test_a_cup_not_tared_teaches_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The cup (150 g) is still on the scale when the timer starts: there is
    no baseline for the first drop, no value."""
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    run = scale.run

    def on_the_cup(seconds: float, weight: float) -> None:
        run(seconds, weight + 150.0)

    scale.run = on_the_cup  # type: ignore[method-assign]
    await _brew(hass, scale, tclock, pump)
    run = throttle.profiles.current or throttle.profiles.last_run
    phases = run.run.flow_phases
    assert phases and phases[0]["sample"] is None and not phases[0]["learned"]
    assert phases[0]["sample_reason"] == "no_first_drop", phases
    assert throttle.model.count == 0 and len(throttle.journal) == 0


async def test_a_pump_that_does_not_get_the_step_teaches_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    # A failing entity: every command fails, the pump keeps its state.
    pump.fail = True
    await _brew(hass, scale, tclock, pump)
    phases = station.brews.last["throttle"]["flow_phases"]
    assert all(not p["learned"] for p in phases)
    assert throttle.model.count == 0


async def test_journal_and_model_survive_a_reload(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    await _brew(hass, scale, tclock, pump)
    await hass.async_block_till_done()
    assert throttle.model.count == 1
    expected = throttle.model.to_dict()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    again = entry.runtime_data.autostop.throttle
    assert again.model.to_dict() == expected
    assert len(again.journal) == 1 and again.journal.entries[0]["phase"] == 1
    assert again.journal.replay().to_dict() == expected
    stored = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]
    assert stored["journal"]["entries"][0]["phase"] == 1
