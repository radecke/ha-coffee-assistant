"""Fix round 3 of the pour-over release, in the station (decisions D392ff): a
reload inside a continued run keeps its update (R4-2), a discarded run that
the timer counts on goes on and is stored once (R4-3), a lift after a reload
in the pause ends the possibility (R4-4), and what the update stores (R4-5)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_pourover_brew import BREW, Pour, _collect_live, _events, _setup_station  # noqa: E402
from test_pourover_pause_resume import _first_run  # noqa: E402
from test_recipes import _eid  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from scale_sim import DeviceState, Scale  # noqa: E402


async def _reload(hass: HomeAssistant, entry, clock):
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    scale = Scale(station, clock)
    return station, scale, Pour(scale, clock, station)


async def test_a_reload_inside_a_continued_run_keeps_the_update(
    hass: HomeAssistant, entry, clock
) -> None:
    # R4-2: the run was continued (``resumed``), the integration reloaded in the
    # middle of it: at its end the stored brew is updated, no second brew.
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    first = dict(station.brews.brews[0])
    pour.hold(10.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert station.pour.running
    pour.pour(20, 7.5)
    events = _events(hass)
    station, scale, pour = await _reload(hass, entry, clock)
    pour.w = 15.0 + 225.0 + 20.0
    scale.status(DeviceState.TIMING)  # the running timer is reported again
    pour.hold(1.0)
    pour.pour(10, 7.5)
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    history = station.brews
    assert history.brew_count == 1 and len(history.brews) == 1
    assert history.coffee_total == 15.0
    assert history.brews[0]["id"] == first["id"]
    assert history.brews[0]["yield"] == pytest.approx(first["yield"] + 30, abs=1.0)
    assert [e["updated"] for e in events] == [True]


async def test_a_discarded_run_that_the_timer_counts_on_is_stored_once(
    hass: HomeAssistant, entry, clock
) -> None:
    # R4-3 (P1): ``min_duration`` 15 s, the scale's timer stops after the bloom
    # (8 s), counts on 20 s later: the same run goes on, stored new at its end,
    # the dose counts once.
    station = await _setup_station(hass, entry)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "min_duration": 15.0})
    await hass.async_block_till_done()
    station = entry.runtime_data
    events = _events(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert not station.brews.brews and not events
    assert not station.pour.running and not station.brew_ready
    pour.hold(20.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert station.pour.running and not station.pour.counting
    pour.pour(180, 7.5)
    pour.hold(3.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    history = station.brews
    assert history.brew_count == 1 and len(history.brews) == 1
    assert history.coffee_total == 15.0
    brew = history.brews[0]
    assert brew["yield"] == pytest.approx(225.0, abs=1.0) and brew["dose"] == 15.0
    assert [e["updated"] for e in events] == [False]


async def test_a_lift_after_a_reload_in_the_pause_ends_the_possibility(
    hass: HomeAssistant, entry, clock
) -> None:
    # R4-4 (P2): the dripper and the server lifted after the reload: the timer
    # counting on is a new start (countdown), not the stored run.
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    pour.hold(10.0)
    station, scale, pour = await _reload(hass, entry, clock)
    events = _events(hass)
    pour.w = 240.0
    pour.hold(2.0)
    scale.status(DeviceState.TIMER_PAUSE)  # the setup state: stopped, not reset
    pour.hold(2.0, -300.0)
    pour.hold(3.0, 0.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    assert not station.pour.running
    assert len(station.brews.brews) == 1 and not events


# ------------------------------------------------- what the update stores (R4-5)


async def test_the_update_stores_the_new_pours_profile_and_the_id_of_the_ended_message(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    history = station.brews
    before = dict(history.brews[0])
    before_pours = [dict(p) for p in before["pours"]]
    before_profile = [list(p) for p in before["profile"]]
    live = _collect_live(hass, entry)
    pour.hold(20.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    pour.pour(30, 7.5)
    pour.hold(3.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    brew = history.brews[0]
    assert brew["pours"] != before_pours
    assert brew["pours"][-1]["end_weight"] == pytest.approx(brew["yield"], abs=0.6)
    assert brew["profile"] != before_profile
    assert brew["profile"][-1][1] == pytest.approx(brew["yield"], abs=0.6)
    assert brew["profile"][-1][0] > before_profile[-1][0] + 20.0
    # The card learns which stored brew the result belongs to.
    done = [m for m in live if m.get("phase") == "done"]
    assert done and done[-1]["brew_id"] == brew["id"]


async def test_done_in_a_continued_run_answers_with_the_id_of_the_updated_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale, pour = await _first_run(hass, station, clock)
    brew_id = station.brews.brews[0]["id"]
    pour.hold(5.0)
    scale.status(DeviceState.TIMING)
    await hass.async_block_till_done()
    pour.pour(10, 7.5)
    assert await station.async_finish_pour() == brew_id
    assert len(station.brews.brews) == 1
