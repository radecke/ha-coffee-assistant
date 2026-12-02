"""Sensor "Next dose" (1.1.2b1): the dose of the next brew and where it comes
from. Weighed (``auto``), else the number "Dose" (``set``), else ``unknown``;
independent of "Prepare brew"; a running brew shows its own dose; the weighed
dose ends with the lookback (no new weight needed) or with the brew that uses
it. State is written only when value or source change."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.const import EVENT_STATE_CHANGED  # noqa: E402
from homeassistant.core import HomeAssistant, callback  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    async_fire_time_changed,
)

from test_integration import DETECTION, OPTIONS, _finish_brew, _setup  # noqa: E402
from test_recipes import _eid, _number  # noqa: E402

from scale_sim import DeviceState, Scale  # noqa: E402

NEXT = "sensor.microbalance_next_dose"

# Two setups: other dose range and other lookback.
SETUPS = [
    pytest.param(dict(DETECTION), id="range-12-25-lookback-30"),
    pytest.param(
        {**DETECTION, "dose_min": 8, "dose_max": 22, "dose_lookback_minutes": 10},
        id="range-8-22-lookback-10",
    ),
]


async def _start(hass: HomeAssistant, entry, detection: dict[str, Any]) -> Any:
    hass.config_entries.async_update_entry(
        entry, options={**OPTIONS, **detection}
    )
    await _setup(hass, entry)
    return entry.runtime_data


def _next(hass: HomeAssistant) -> tuple[str, Any]:
    state = hass.states.get(NEXT)
    assert state is not None
    return state.state, state.attributes.get("dose_source")


async def _later(hass: HomeAssistant, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def test_entity_description(hass: HomeAssistant, entry, clock) -> None:
    await _setup(hass, entry)
    state = hass.states.get(NEXT)
    assert state is not None
    assert state.attributes["unit_of_measurement"] == "g"
    assert state.attributes["device_class"] == "weight"
    assert state.attributes["friendly_name"] == "Microbalance Next dose"
    assert _eid(hass, "sensor", "next_dose") == NEXT


@pytest.mark.parametrize("detection", SETUPS)
async def test_neither_is_unknown(
    hass: HomeAssistant, entry, clock, detection
) -> None:
    station = await _start(hass, entry, detection)
    assert _next(hass) == ("unknown", None)
    # A weight outside the range and no set dose: still nothing.
    scale = Scale(station, clock)
    scale.run(6, 373.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("unknown", None)


@pytest.mark.parametrize("detection", SETUPS)
async def test_weighed_dose_is_auto_without_prepare_brew(
    hass: HomeAssistant, entry, clock, detection
) -> None:
    station = await _start(hass, entry, detection)
    scale = Scale(station, clock)
    assert not station.brew_ready
    scale.weigh_dose(18.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")
    # Same logic as the ready view, which needs "Prepare brew" for a set dose.
    assert station.next_dose_state() == (18.0, "auto")
    assert station.ready_dose() == 18.0
    # A weighed dose wins over the number.
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    assert _next(hass) == ("18.0", "auto")


@pytest.mark.parametrize("detection", SETUPS)
async def test_set_dose_without_weighed_dose_and_without_prepare_brew(
    hass: HomeAssistant, entry, clock, detection
) -> None:
    station = await _start(hass, entry, detection)
    dose = _eid(hass, "number", "fallback_dose")
    assert not station.brew_ready
    await _number(hass, dose, 17)
    assert _next(hass) == ("17.0", "set")
    assert station.ready_dose() is None  # the ready view needs the switch
    # The number and a recipe change follow.
    await _number(hass, dose, 19.5)
    assert _next(hass) == ("19.5", "set")
    station.autostop.recipes.set_dose(16.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("16.0", "set")
    station.autostop.recipes.set_dose(None)
    await hass.async_block_till_done()
    assert _next(hass) == ("unknown", None)


@pytest.mark.parametrize("detection", SETUPS)
async def test_dripper_weight_outside_the_range_changes_nothing(
    hass: HomeAssistant, entry, clock, detection
) -> None:
    station = await _start(hass, entry, detection)
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    scale = Scale(station, clock)
    scale.run(6, 373.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("17.0", "set")
    scale.weigh_dose(18.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")
    scale.run(6, 373.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")


async def test_writes_only_on_change(hass: HomeAssistant, entry, clock) -> None:
    station = await _start(hass, entry, dict(DETECTION))
    changes: list[Any] = []
    hass.bus.async_listen(
        EVENT_STATE_CHANGED,
        callback(
            lambda e: changes.append(e.data["new_state"].state)
            if e.data["entity_id"] == NEXT
            else None
        ),
    )
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)  # about 150 weight samples
    scale.run(20, 18.0)
    await hass.async_block_till_done()
    assert changes == ["18.0"]


@pytest.mark.parametrize("detection", SETUPS)
async def test_lookback_expires_without_a_new_weight(
    hass: HomeAssistant, entry, clock, detection
) -> None:
    station = await _start(hass, entry, detection)
    lookback = detection["dose_lookback_minutes"] * 60
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")
    # Inside the lookback: nothing changes, no weight arrives.
    clock.t += lookback - 120
    await _later(hass, lookback - 120)
    assert _next(hass) == ("18.0", "auto")
    # Past it: back to the number *Dose*, still without a weight value.
    clock.t += 130
    await _later(hass, lookback + 10)
    assert _next(hass) == ("17.0", "set")
    # Without the number the sensor is unknown.
    station.autostop.recipes.set_dose(None)
    await hass.async_block_till_done()
    assert _next(hass) == ("unknown", None)


async def test_lookback_expiry_is_cancelled_on_unload(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _start(hass, entry, dict(DETECTION))
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await hass.async_block_till_done()
    assert station._cancel_next_dose_expiry is not None  # noqa: SLF001
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert station._cancel_next_dose_expiry is None  # noqa: SLF001


async def test_brew_shows_its_dose_and_consumes_it(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _start(hass, entry, dict(DETECTION))
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    assert _next(hass) == ("18.0", "auto")
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), 1.8)
    await hass.async_block_till_done()
    assert station.brew_tracker.active
    # The running brew: its own dose.
    assert _next(hass) == ("18.0", "auto")
    _finish_brew(scale)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1
    assert station.brews.last["dose"] == 18.0
    # Used by that brew: back to the number *Dose*.
    assert _next(hass) == ("17.0", "set")


async def test_running_brew_without_weighed_dose_shows_set_dose(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _start(hass, entry, dict(DETECTION))
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    station.async_set_brew_ready(True)
    scale = Scale(station, clock)
    scale.run(3, 0.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), 1.8)
    await hass.async_block_till_done()
    assert station.brew_tracker.active
    assert _next(hass) == ("17.0", "set")
    # A change of the number during the brew does not touch that brew.
    station.autostop.recipes.set_dose(20.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("17.0", "set")
