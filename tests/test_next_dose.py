"""Sensor "Next dose" (1.1.2b1): the dose of the next brew and where it comes
from. Weighed (``auto``), else the number "Dose" (``set``), else ``unknown``;
independent of "Prepare brew"; a running brew shows its own dose; the weighed
dose ends with the lookback (no new weight needed) or with the brew that uses
it. State is written only when value or source change."""

from __future__ import annotations

import asyncio
import dataclasses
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
from test_pourover_brew import Pour, _setup_station  # noqa: E402
from test_recipes import _eid, _number, _select  # noqa: E402

import custom_components.coffee_assistant.station as station_module  # noqa: E402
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
    assert station._cancel_next_dose_expiry is None  # noqa: SLF001
    assert station._next_dose_expiry_at is None  # noqa: SLF001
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


async def test_writes_only_on_change_counted_at_the_station(
    hass: HomeAssistant, entry, clock
) -> None:
    """HA drops a write of the same state, so count the calls at the station:
    with a stable weight over many frames the listener runs once per change."""
    station = await _start(hass, entry, dict(DETECTION))
    station._refresh_next_dose()  # noqa: SLF001  (the first value is shown)
    calls: list[tuple[float | None, str | None]] = []
    station.async_add_next_dose_listener(lambda: calls.append(station.next_dose_state()))
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)  # about 150 weight samples
    scale.run(20, 18.0)
    await hass.async_block_till_done()
    assert calls == [(18.0, "auto")]


async def test_lookback_set_shorter_live_replaces_a_late_expiry(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _start(hass, entry, dict(DETECTION))
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await hass.async_block_till_done()
    long_expiry = station._next_dose_expiry_at  # noqa: SLF001
    assert long_expiry is not None
    tracker = station.brew_tracker
    tracker.set_config(dataclasses.replace(tracker.config, dose_lookback_minutes=5))
    scale.run(1, 0.0)  # the next frame re-checks the callback
    await hass.async_block_till_done()
    short_expiry = station._next_dose_expiry_at  # noqa: SLF001
    assert short_expiry is not None
    assert short_expiry < long_expiry
    assert _next(hass) == ("18.0", "auto")
    # The new, shorter lookback ends the weighed dose without a new weight.
    clock.t += 6 * 60
    await _later(hass, 6 * 60 + 5)
    assert _next(hass) == ("17.0", "set")


async def test_brew_ended_by_the_tick_falls_back(
    hass: HomeAssistant, entry, clock
) -> None:
    """The brew ends with no further frame (the scale went quiet): the tick
    ends it, and the refresh at the end of the brew result drops the dose."""
    station = await _start(hass, entry, dict(DETECTION))
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), 1.8)
    await hass.async_block_till_done()
    assert station.brew_tracker.active
    assert _next(hass) == ("18.0", "auto")
    # No frame any more: only the tick of the station can end the brew.
    for _ in range(40):
        if not station.brew_tracker.active:
            break
        clock.t += 5
        station._async_brew_tick(None)  # noqa: SLF001
    await hass.async_block_till_done()
    assert not station.brew_tracker.active
    assert station.brews.brew_count == 1
    assert _next(hass) == ("17.0", "set")


# ---------------------------------------------------------------- pour-over


async def test_pour_over_profile_chosen_weighed_dose_is_auto(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    assert station._pour_owns()  # noqa: SLF001
    await _number(hass, _eid(hass, "number", "fallback_dose"), 15)
    assert _next(hass) == ("15.0", "set")
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(18.0)
    await hass.async_block_till_done()
    assert station.next_dose_state() == (18.0, "auto")
    assert _next(hass) == ("18.0", "auto")
    # The expiry callback is armed on the pour-over path, too.
    assert station._cancel_next_dose_expiry is not None  # noqa: SLF001


async def test_pour_over_profile_writes_only_on_change(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    calls: list[Any] = []
    station.async_add_next_dose_listener(lambda: calls.append(1))
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(18.0)
    pour.hold(20.0)
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_pour_over_lookback_expires_without_a_new_weight(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "fallback_dose"), 15)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(18.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")
    clock.t += 31 * 60
    await _later(hass, 31 * 60 + 5)
    assert _next(hass) == ("15.0", "set")
    assert station._cancel_next_dose_expiry is None  # noqa: SLF001
    assert station._next_dose_expiry_at is None  # noqa: SLF001


async def test_pour_over_run_consumes_the_dose(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, recipe=None)
    await _number(hass, _eid(hass, "number", "fallback_dose"), 15)
    scale = Scale(station, clock)
    scale.run(2, 0.0)
    scale.run(5, 18.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("18.0", "auto")  # espresso mode weighed it
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    assert station._pour_owns()  # noqa: SLF001
    pour = Pour(scale, clock, station)
    pour.w = 18.0
    pour.hold(1.0, 0.0)
    pour.pour(45, 7.5)
    await hass.async_block_till_done()
    assert station.pour.running
    assert _next(hass) == ("18.0", "auto")  # the run's own dose
    pour.hold(6.0)
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1
    assert station.brews.last["dose"] == 18.0
    assert _next(hass) == ("15.0", "set")


async def test_running_pour_over_run_shows_its_own_dose_past_the_lookback(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, dose_lookback_minutes=1)
    await _number(hass, _eid(hass, "number", "fallback_dose"), 15)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(18.0)
    pour.pour(45, 7.5)
    await hass.async_block_till_done()
    assert station.pour.running
    assert _next(hass) == ("18.0", "auto")
    # The lookback ends during the run: the run keeps its dose.
    pour.hold(75.0)
    await hass.async_block_till_done()
    assert station.pour.running
    assert station.pour.weighed(clock.t) is not None
    assert station.next_dose_state() == (18.0, "auto")
    assert _next(hass) == ("18.0", "auto")


async def test_no_rearm_loop_after_the_lookback(
    hass: HomeAssistant, entry, clock, monkeypatch
) -> None:
    """The detection keeps an expired plateau (it only hides it): after the
    lookback nothing may be armed again (a delay of 0 would spin)."""
    station = await _start(hass, entry, dict(DETECTION))
    await _number(hass, _eid(hass, "number", "fallback_dose"), 17)
    Scale(station, clock).weigh_dose(18.0)
    await hass.async_block_till_done()
    armed: list[float] = []
    original = station_module.async_call_later

    def spy(hass_: Any, delay: Any, action: Any) -> Any:
        armed.append(delay)
        return original(hass_, delay, action)

    monkeypatch.setattr(station_module, "async_call_later", spy)
    refreshes: list[int] = []
    refresh = station._refresh_next_dose  # noqa: SLF001

    def count_refresh() -> None:
        refreshes.append(1)
        refresh()

    monkeypatch.setattr(station, "_refresh_next_dose", count_refresh)
    clock.t += 31 * 60
    for step in range(8):
        await _later(hass, 31 * 60 + 5 + step)
    await asyncio.sleep(0.3)  # a re-arm with delay 0 would spin here
    await hass.async_block_till_done()
    assert _next(hass) == ("17.0", "set")
    assert station._cancel_next_dose_expiry is None  # noqa: SLF001
    assert armed == [], armed
    assert len(refreshes) <= 2, len(refreshes)


async def test_pour_over_run_keeps_its_set_dose(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "fallback_dose"), 15)
    pour = Pour(Scale(station, clock), clock, station)
    pour.hold(2.0, 0.0)
    pour.pour(45, 7.5)
    await hass.async_block_till_done()
    assert station.pour.running
    assert _next(hass) == ("15.0", "set")
    station.autostop.recipes.set_dose(20.0)
    await hass.async_block_till_done()
    assert _next(hass) == ("15.0", "set")
    pour.hold(6.0)
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert station.brews.last["dose"] == 15.0
    assert _next(hass) == ("20.0", "set")
