"""Pour-over: the scale timer drives "Prepare brew" before the first pour.

Starting it arms "Prepare brew" (the card shows the ready view), stopping or
resetting it before the first pour disarms it. A running pour-over, an
espresso recipe and ``unavailable`` are untouched."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_pourover_brew import Pour, _collect_live, _setup_station  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402


def _last_ready(live: list[dict]) -> bool | None:
    ready = [m for m in live if m["type"] == "live_ready"]
    return ready[-1]["ready"] if ready else None


async def test_starting_the_timer_arms_prepare_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    assert station.brew_ready is False
    scale.status(DeviceState.TIMING)
    assert station.brew_ready is True
    assert _last_ready(live) is True
    assert station.pour.state(clock.t)["phase"] in ("ready", "dose")


@pytest.mark.parametrize("stop", [DeviceState.TIMER_PAUSE, DeviceState.TIMER_READY])
async def test_stopping_or_resetting_before_the_pour_disarms(
    hass: HomeAssistant, entry, clock, stop: int
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    scale.status(DeviceState.TIMING)
    assert station.brew_ready is True
    scale.status(stop)
    assert station.brew_ready is False
    assert _last_ready(live) is False


async def test_an_espresso_recipe_or_none_leaves_prepare_brew_alone(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, recipe=None)
    scale = Scale(station, clock)
    scale.status(DeviceState.TIMING)
    assert station.brew_ready is False
    scale.status(DeviceState.TIMER_PAUSE)
    assert station.brew_ready is False


async def test_the_timer_start_during_a_running_pour_does_nothing(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    await station.async_start_brew()  # the Brew switch: countdown, then the run
    pour.hold(5.3)
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["phase"] == "running"
    assert station._cancel_ready_timeout is None  # noqa: SLF001
    scale.status(DeviceState.TIMING)
    assert station.pour.state(clock.t)["phase"] == "running"
    assert station.pour.start_source == "switch"
    assert station._cancel_ready_timeout is None  # noqa: SLF001


async def test_the_timer_stop_in_a_run_ends_it_as_before(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    assert station.brew_ready is True
    pour.pour(45, 7.5)
    pour.hold(20)
    assert station.pour.state(clock.t)["phase"] == "running"
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert station.pour.state(clock.t)["phase"] != "running"
    assert station.brew_ready is False
    assert len(station.brews.brews) == 1


async def test_unavailable_timer_states_are_no_start_or_stop(
    hass: HomeAssistant, entry, clock
) -> None:
    """The station only hears valid on/off; a repeated ``off`` without a
    running timer or reset leaves a manually armed switch alone."""
    station = await _setup_station(hass, entry)
    station.async_set_brew_ready(True)
    station.on_timer_state(False, False)
    assert station.brew_ready is True
