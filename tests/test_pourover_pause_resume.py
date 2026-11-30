"""Pause and resume of a pour-over run in the station (D383, D387, D388): the
scale's timer stops a stored run and counts on without a reset within the
espresso's window - the same run goes on, its stored brew is updated in place
and the event fires again with ``updated: true``; after a reset or the window
a start is a new one with the countdown. A scale integration (DiFluid-like)
and basic mode (a timer entity)."""

from __future__ import annotations

from datetime import datetime

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import Bench, _setup as _setup_basic, basic_clock, put  # noqa: E402, F401
from test_brew_switch import mock_machine, press, shown  # noqa: E402
from test_integration import PLUG, PLUG_ATTRS  # noqa: E402
from test_pourover_brew import BREW, Pour, _collect_live, _events, _setup_station  # noqa: E402
from test_recipes import _eid, _select  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
WINDOW = 300.0


async def _first_run(hass, station, clock):
    """Weigh 15 g, timer start with the first pour, 225 g of water, the
    scale's timer stopped: the run is stored."""
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(225, 7.5)
    pour.hold(3.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    return scale, pour


async def test_a_timer_that_counts_on_continues_the_stored_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    events = _events(hass)
    scale, pour = await _first_run(hass, station, clock)
    history = station.brews
    assert history.brew_count == 1 and len(history.brews) == 1
    brew_id = history.brews[0]["id"]
    first = dict(history.brews[0])
    total = history.coffee_total
    assert len(events) == 1 and events[0]["updated"] is False
    assert shown(hass, BREW) == "off" and not station.brew_ready
    t_stop = clock.t
    first_t0 = datetime.fromisoformat(first["start"]).timestamp()

    live = _collect_live(hass, entry)
    pour.hold(20.0)  # the pause
    scale.status(DeviceState.TIMING)  # counts on from its stop value: no reset
    await hass.async_block_till_done()
    assert station.pour.running and shown(hass, BREW) == "on"
    # The card sees an ordinary start: running, the curve since t0 in the first
    # message (the pause on its time axis), no countdown.
    running = [m for m in live if m.get("phase") == "running"][0]
    assert running["countdown"] is False and isinstance(running["profile"], list)
    assert running["elapsed"] == pytest.approx(clock.t - first_t0, abs=0.6)
    assert hass.states.get(BREW).attributes["start_source"] == "timer"
    assert station.brew_ready
    pour.pour(30, 7.5)
    pour.hold(3.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()

    assert shown(hass, BREW) == "off" and not station.brew_ready
    assert history.brew_count == 1 and len(history.brews) == 1
    assert history.coffee_total == total  # not counted again
    brew = history.brews[0]
    assert brew["id"] == brew_id and brew["start"] == first["start"]
    assert brew["dose"] == first["dose"] and brew["dose_source"] == "auto"
    assert brew["yield"] == pytest.approx(first["yield"] + 30, abs=0.6)
    assert brew["duration"] == pytest.approx(first["duration"] + (clock.t - t_stop), abs=0.6)
    assert brew["ratio"] == pytest.approx(brew["yield"] / 15.0, abs=0.01)
    assert brew["method"] == "pourover" and brew["profile_name"] == "One and Done"
    assert len(events) == 2 and events[1]["updated"] is True
    assert events[1]["brew_id"] == brew_id and events[1]["yield"] == brew["yield"]
    assert hass.states.get(_eid(hass, "sensor", "brew_count")).state == "1"
    assert float(hass.states.get(_eid(hass, "sensor", "coffee_total")).state) == 15.0


async def test_a_deleted_brew_is_stored_again_when_the_run_goes_on(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    events = _events(hass)
    scale, pour = await _first_run(hass, station, clock)
    station.brews.async_delete(station.brews.brews[0]["id"])
    pour.hold(5.0)
    scale.status(DeviceState.TIMING)
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert len(station.brews.brews) == 1 and station.brews.brew_count == 2
    assert events[-1]["updated"] is False


@pytest.mark.parametrize("how", ["reset", "window", "lift"])
async def test_after_a_reset_the_window_or_a_lifted_cup_a_start_is_new(
    hass: HomeAssistant, entry, clock, how
) -> None:
    station = await _setup_station(hass, entry)
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": _eid(hass, "number", "dose"), "value": 15.0}, blocking=True,
    )  # a dose to guide by: nothing is weighed again, only the case differs
    events = _events(hass)
    scale, pour = await _first_run(hass, station, clock)
    if how == "reset":
        scale.status(DeviceState.TIMER_READY)
        pour.hold(3.0)
    elif how == "window":
        pour.hold(5.0)
        clock.t += WINDOW + 1.0
        pour.hold(1.0)
    else:
        pour.hold(2.0, -300.0)  # the dripper lifted
        pour.hold(3.0, 0.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert station.pour.counting and not station.pour.running, how
    assert shown(hass, BREW) == "on" and station.brew_ready
    assert len(station.brews.brews) == 1 and len(events) == 1
    scale.status(DeviceState.TIMER_PAUSE)  # stopped in the countdown: dropped
    await hass.async_block_till_done()
    assert not station.pour.counting and not station.brew_ready
    assert len(events) == 1


async def test_a_start_that_neither_continues_nor_starts_leaves_prepare_brew_off(
    hass: HomeAssistant, entry, clock
) -> None:
    """After the window with the dose used up and no dose set there is no
    dose to guide by: nothing starts, and "Prepare brew" must not be left on."""
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    assert station.pour.state(clock.t)["ref_dose_source"] == "range"
    pour.hold(5.0)
    clock.t += WINDOW + 1.0
    pour.hold(1.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert not station.pour.running and not station.pour.counting
    assert not station.brew_ready and shown(hass, BREW) == "off"
    assert station.pour.state(clock.t)["phase"] == "done"


async def test_a_reload_in_the_pause_keeps_the_run_to_continue(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    brew_id = station.brews.brews[0]["id"]
    pour.hold(10.0)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    events = _events(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.w = 15.0 + 225.0
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)  # the setup state: stopped, not reset
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert station.pour.running
    pour.pour(20, 7.5)
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1 and station.brews.brews[0]["id"] == brew_id
    assert len(events) == 1 and events[0]["updated"] is True


# -------------------------------------------------------------- basic mode


async def _basic(hass, clock):
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    mock_machine(hass)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    # The timer start of a test is no state found at setup (D241).
    from custom_components.coffee_assistant.station import TIMER_INITIAL_WINDOW

    station._created -= TIMER_INITIAL_WINDOW + 1  # noqa: SLF001
    await put(hass, TIMER, "off")
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.5 * i)
    await bench.hold(3.5, 15.0)
    return station, bench


async def _basic_run(hass, station, bench, clock, water=45.0):
    await put(hass, TIMER, "on")
    await bench.hold(CD + 1.0, 15.0)
    for i in range(1, round(water / 1.5) + 1):
        await bench.frame(15.0 + 1.5 * i)
        station._async_pour_tick(None)  # noqa: SLF001
    await bench.hold(3.0, 15.0 + water)
    await put(hass, TIMER, "off")


async def test_basic_mode_a_timer_entity_that_comes_on_again_continues_the_brew(
    hass: HomeAssistant, clock
) -> None:
    station, bench = await _basic(hass, clock)
    events = _events(hass)
    await _basic_run(hass, station, bench, clock)
    assert len(events) == 1 and events[0]["updated"] is False
    brew_id = station.brews.brews[0]["id"]
    await bench.hold(20.0, 60.0)
    await put(hass, TIMER, "on")  # within the window, no reset exists
    assert station.pour.running
    for i in range(1, 11):
        await bench.frame(60.0 + 1.5 * i)
        station._async_pour_tick(None)  # noqa: SLF001
    await bench.hold(2.0, 75.0)
    await put(hass, TIMER, "off")
    assert station.brews.brew_count == 1 and station.brews.brews[0]["id"] == brew_id
    assert len(events) == 2 and events[1]["updated"] is True
    assert station.brews.brews[0]["yield"] == pytest.approx(60.0, abs=0.8)


async def test_basic_mode_after_the_window_a_timer_entity_starts_a_new_run(
    hass: HomeAssistant, clock
) -> None:
    station, bench = await _basic(hass, clock)
    await _basic_run(hass, station, bench, clock)
    await bench.hold(5.0, 60.0)
    clock.t += WINDOW + 1.0
    await bench.hold(1.0, 60.0)
    # The weight of the cup stays: the dose is used up, none is set (no dose).
    await put(hass, TIMER, "on")
    assert not station.pour.running
    assert not station.pour.counting  # no dose to guide by
    assert not station.brew_ready
    assert len(station.brews.brews) == 1


async def test_basic_mode_after_the_window_with_a_dose_number_a_timer_entity_starts_with_the_countdown(
    hass: HomeAssistant, clock
) -> None:
    station, bench = await _basic(hass, clock)
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": _eid(hass, "number", "dose"), "value": 15.0}, blocking=True,
    )
    await _basic_run(hass, station, bench, clock)
    await bench.hold(5.0, 60.0)
    clock.t += WINDOW + 1.0
    await bench.hold(1.0, 60.0)
    await put(hass, TIMER, "on")
    assert station.pour.counting and not station.pour.running
    assert station.brew_ready and len(station.brews.brews) == 1


async def test_basic_mode_a_reload_does_not_keep_the_run_to_continue(
    hass: HomeAssistant, clock
) -> None:
    """The adapter's timer count does not survive a reload, so (like the
    espresso's) a stopped run is not taken over in basic mode."""
    station, bench = await _basic(hass, clock)
    await _basic_run(hass, station, bench, clock)
    entry = station.config_entry
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2.0, 60.0)
    await put(hass, TIMER, "on")
    assert not station.pour.running
    assert len(station.brews.brews) == 1
