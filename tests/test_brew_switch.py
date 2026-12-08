"""The station's Brew switch (ADR 0059): a brew starts without the scale
timer, ends by hand or by the auto-stop, and the machine switch follows."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import Bench, _setup, basic_clock, put  # noqa: E402, F401
from test_integration import (  # noqa: E402
    DETECTION,
    OPTIONS,
    PLUG,
    PLUG_ATTRS,
    mock_plug,
)

from unittest.mock import patch  # noqa: E402

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import autostop as autostop_mod  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_SCALE_MODE,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
)
from custom_components.coffee_assistant.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from custom_components.coffee_assistant.issues import stop_switch_issue_id  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402
from test_throttle_ha import PUMP, Pump, ThrottleClock  # noqa: E402
from custom_components.coffee_assistant import throttle as throttle_mod  # noqa: E402

BASIC_SWITCH = "switch.kitchen_brew"
PROVIDER_SWITCH = "switch.microbalance_brew"


def no_timer_entry(**extra: Any) -> MockConfigEntry:
    """Basic mode, weight sensor only: the Brew switch is the only start."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Kitchen",
        options={CONF_SCALE_MODE: "basic", CONF_WEIGHT_ENTITY: WEIGHT, **extra},
    )


def mock_machine(
    hass: HomeAssistant,
    on_handler: Any = None,
) -> tuple[list[ServiceCall], list[ServiceCall]]:
    """The machine plug's ``switch.turn_on`` (``on_handler`` replaces the
    default one: sets it on) and ``turn_off`` (``mock_plug``). Both services
    are shared with the station's own switches: every other entity goes to
    the real handler."""
    originals = {
        name: hass.services.async_services_internal()["switch"][name]
        for name in ("turn_on", "turn_off")
    }
    on_calls: list[ServiceCall] = []

    async def _turn_on(call: ServiceCall) -> None:
        on_calls.append(call)
        if on_handler is not None:
            await on_handler(call)
            return
        hass.states.async_set(call.data["entity_id"], "on", PLUG_ATTRS)

    hass.services.async_register("switch", "turn_on", _turn_on)
    off_calls = mock_plug(hass)
    mocks = {
        name: hass.services.async_services_internal()["switch"][name]
        for name in ("turn_on", "turn_off")
    }

    def _route(name: str):
        async def _router(call: ServiceCall) -> None:
            ids = call.data.get("entity_id")
            ids = [ids] if isinstance(ids, str) else list(ids or [])
            if ids == [PLUG]:
                target, data = mocks[name], dict(call.data)
            else:
                orig = originals[name]
                target = orig
                data = orig.schema(dict(call.data)) if orig.schema else dict(call.data)
            result = hass.async_run_hass_job(
                target.job, ServiceCall(hass, "switch", name, data, call.context)
            )
            if result is not None:
                await result

        return _router

    for name in ("turn_on", "turn_off"):
        hass.services.async_register("switch", name, _route(name))
    return on_calls, off_calls


async def press(hass: HomeAssistant, entity_id: str, on: bool) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


def shown(hass: HomeAssistant, entity_id: str = BASIC_SWITCH) -> str:
    return hass.states.get(entity_id).state


async def weigh(bench: Bench) -> None:
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await bench.hold(2, 118.0)
    await bench.hold(2, 0.0)


async def pour(bench: Bench, seconds: float, weight: float = 0.0) -> float:
    """1.8 g/s from second 3; returns the weight."""
    for i in range(round(seconds / 0.2)):
        if i * 0.2 > 3:
            weight += 1.8 * 0.2
        await bench.frame(weight, 1.8)
    return weight


async def test_switch_without_timer_entity_brews_cuts_and_stores(
    hass: HomeAssistant, clock: Clock
) -> None:
    """Basic mode, no timer entity: on starts the machine and the brew, the
    auto-stop cuts at the target, the brew is stored, the switch goes off."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    on_calls, off_calls = mock_machine(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    bench = Bench(hass, clock, station)
    await weigh(bench)
    assert shown(hass) == "off"

    await press(hass, BASIC_SWITCH, True)
    assert [c.data["entity_id"] for c in on_calls] == [PLUG]
    assert shown(hass) == "on"
    assert hass.states.get(BASIC_SWITCH).attributes["start_source"] == "switch"
    assert station.brew_tracker.manual
    await press(hass, BASIC_SWITCH, True)  # a running brew: nothing
    assert len(on_calls) == 1

    weight, cut_t = 0.0, None
    for i in range(400):
        if cut_t is None and off_calls:
            cut_t = clock.t
        pumping = i * 0.2 > 3 and (cut_t is None or clock.t < cut_t + 1.2)
        if pumping:
            weight += 1.8 * 0.2
        await bench.frame(weight, 1.8 if pumping else 0.0)
        if cut_t is not None and shown(hass) == "off":
            break
    await hass.async_block_till_done()
    assert cut_t is not None and len(off_calls) == 1
    assert shown(hass) == "off"  # the auto-stop ended the brew
    assert station.brew_tracker.state in ("idle", "tail")
    await bench.hold(6, weight)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1
    brew = station.brews.last
    assert abs(brew["yield"] - 38.0) <= 1.5, brew
    assert brew["dose"] == pytest.approx(18.0, abs=0.2)
    assert station.brew_tracker.state == "idle"
    assert hass.states.get(PLUG).state == "off"


async def test_switch_with_difluid_like_scale_and_the_timer_starting_too(
    hass: HomeAssistant, clock: Clock, provider
) -> None:
    """Provider mode: the switch starts the brew; the scale timer starting
    afterwards makes no second brew and no reset; the auto-stop ends it."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = MockConfigEntry(
        domain=DOMAIN, title="Microbalance",
        options={**OPTIONS, "stop_switch": PLUG},
    )
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    on_calls, off_calls = mock_machine(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.microbalance_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await press(hass, PROVIDER_SWITCH, True)
    assert len(on_calls) == 1 and shown(hass, PROVIDER_SWITCH) == "on"
    start = station.brew_tracker.start
    scale.run(2, 0.0)
    # The scale's own timer starts later (key pressed on the scale).
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    done = False
    shot_t = clock.t
    for _ in range(60):
        scale.run(
            1, lambda r: min(36.0, max(0.0, round((clock.t - shot_t + r) * 1.8, 1))), 1.8
        )
        await hass.async_block_till_done()
        if station.brews.brew_count:
            done = True
            break
        assert station.brew_tracker.start == start  # one brew, never restarted
    assert done and station.brews.brew_count == 1
    assert len(off_calls) == 1
    assert shown(hass, PROVIDER_SWITCH) == "off"
    assert station.brew_tracker.state == "idle"
    assert station.brews.last["dose"] == pytest.approx(18.0, abs=0.2)


async def test_turning_off_by_hand_cuts_the_machine_and_keeps_the_tail(
    hass: HomeAssistant, clock: Clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    _on, off_calls = mock_machine(hass)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    weight = await pour(bench, 12)
    assert shown(hass) == "on" and not off_calls
    await press(hass, BASIC_SWITCH, False)
    assert shown(hass) == "off"
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    assert station.brew_tracker.state == "tail"  # drips are still recorded
    weight += 0.4
    await bench.hold(1, weight)
    assert station.brew_tracker.state == "tail"
    await bench.hold(4, weight + 0.3)
    await hass.async_block_till_done()
    assert station.brew_tracker.state == "idle" and station.brews.brew_count == 1
    assert station.brews.last["yield"] == pytest.approx(weight + 0.3, abs=0.2)
    # Off with no brew running: nothing is switched.
    await press(hass, BASIC_SWITCH, False)
    assert len(off_calls) == 1


async def test_no_machine_switch_configured_only_the_brew_starts(
    hass: HomeAssistant, clock: Clock
) -> None:
    set_scale_entities(hass)
    entry = no_timer_entry(**DETECTION)
    await _setup(hass, entry)
    on_calls, _off = mock_machine(hass)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    assert not on_calls and shown(hass) == "on"
    await pour(bench, 10)
    await press(hass, BASIC_SWITCH, False)
    assert shown(hass) == "off"


async def test_a_timer_started_brew_shows_on_and_off_ends_it(
    hass: HomeAssistant, clock: Clock
) -> None:
    """Timer entity present (basic mode): the scale timer starts a brew, the
    switch shows it (source timer); off ends it and the still running timer
    entity does not continue it."""
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await put(hass, TIMER, "on")
    await pour(bench, 10)
    assert shown(hass) == "on"
    assert hass.states.get(BASIC_SWITCH).attributes["start_source"] == "timer"
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["brew_switch"]["running"] is True
    assert diag["brew_switch"]["start_source"] == "timer"
    await press(hass, BASIC_SWITCH, False)
    assert shown(hass) == "off"
    await bench.hold(8, 17.0)  # the timer entity still runs
    await hass.async_block_till_done()
    assert station.brew_tracker.state == "idle" and station.brews.brew_count == 1
    assert shown(hass) == "off"
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["brew_switch"] == {
        "running": False, "start_source": None, "tracker_state": "idle",
    }


@pytest.mark.parametrize("failure", ["service", "timeout", "unavailable"])
async def test_machine_switch_failing_on_turn_on_is_safe(
    hass: HomeAssistant, clock: Clock, monkeypatch, failure: str
) -> None:
    """Any failure of the machine switch (service error, no answer in time,
    unavailable entity): one attempt, no retry, the brew is ended again, an
    error is raised, and an unavailable switch is reported as a repair."""
    set_scale_entities(hass)
    hass.states.async_set(
        PLUG, "unavailable" if failure == "unavailable" else "off", PLUG_ATTRS
    )
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data

    async def _fail(call: ServiceCall) -> None:
        if failure == "timeout":
            await asyncio.sleep(5)
        raise OSError("relay unreachable")  # not a HomeAssistantError

    calls, _off = mock_machine(hass, _fail)
    monkeypatch.setattr(autostop_mod, "CUT_CALL_TIMEOUT", 0.05)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": BASIC_SWITCH}, blocking=True
        )
    await hass.async_block_till_done()
    assert shown(hass) == "off" and not station.brew_tracker.running
    assert len(calls) == (0 if failure == "unavailable" else 1)  # no retry
    await bench.hold(3, 0.0)
    assert len(calls) == (0 if failure == "unavailable" else 1)
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, stop_switch_issue_id(entry.entry_id)
    )
    assert (issue is not None) == (failure == "unavailable")
    # The scale data goes on, nothing is stored from the aborted start.
    assert station.brews.brew_count == 0
    monkeypatch.undo()


# ----------------------------------------- "Prepare brew" and the Brew switch


@pytest.fixture
def tclock(clock: Clock):
    """The throttle's (and the profile run's) clock = the test clock."""
    with patch.object(throttle_mod, "time", ThrottleClock(clock)):
        yield clock


async def _profile_station(
    hass: HomeAssistant, clock: Clock, kind: str, *, switch_on: bool = True
):
    """A station with a machine switch, a pump entity, the throttle mode and
    a pump profile, its scale weighing a dose. ``kind``: ``basic`` (weight
    sensor only) or ``provider`` (a scale device). Returns the station, the
    Brew switch entity and a function that moves the scale one second."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    if kind == "basic":
        set_scale_entities(hass)
        entry = no_timer_entry(stop_switch=PLUG, pump_power=PUMP, **DETECTION)
        entry_switch = BASIC_SWITCH
    else:
        entry = MockConfigEntry(
            domain=DOMAIN, title="Microbalance",
            options={**OPTIONS, "stop_switch": PLUG, "pump_power": PUMP},
        )
        entry_switch = PROVIDER_SWITCH
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    station = entry.runtime_data
    throttle = station.autostop.throttle
    throttle.set_mode("throttle")
    throttle.select_profile("blooming")
    await hass.async_block_till_done()
    if kind == "basic":
        bench = Bench(hass, clock, station)
        await weigh(bench)

        async def settle() -> None:
            await bench.hold(1, 0.0)
    else:
        scale = Scale(station, clock)
        scale.weigh_dose(18.0)

        async def settle() -> None:
            scale.run(1, 0.0)
            await hass.async_block_till_done()

    return station, entry_switch, settle


@pytest.mark.parametrize("kind", ["basic", "provider"])
async def test_brew_switch_prepares_the_brew_so_the_profile_runs(
    hass: HomeAssistant, clock: Clock, tclock: Clock, provider, kind: str
) -> None:
    """"Prepare brew" is off, a pump profile is chosen: the Brew switch
    starts a real brew, so the profile runs at the relay start (it was
    skipped as ``not_prepared`` at full power before)."""
    station, switch, settle = await _profile_station(hass, clock, kind)
    Pump(hass)
    mock_machine(hass)  # the plug follows turn_on: the pump relay goes on
    profiles = station.autostop.throttle.profiles
    assert not station.brew_ready
    await press(hass, switch, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.attributes()["last_outcome"] == "applied"
    assert profiles.last_skip is None
    assert profiles.current is not None
    assert station.brew_tracker.running and station.brew_ready
    assert station.autostop._brew_prepared is True  # noqa: SLF001
    await settle()
    # The brew's end disarms "Prepare brew" again.
    await press(hass, switch, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(6):  # the capture tail (3 s) runs out
        await settle()
    assert not station.brew_tracker.active and not station.brew_ready


@pytest.mark.parametrize("kind", ["basic", "provider"])
async def test_refused_start_leaves_prepare_brew_off(
    hass: HomeAssistant, clock: Clock, tclock: Clock, provider, kind: str
) -> None:
    """A refused start (no scale weight) raises and does not turn "Prepare
    brew" on."""
    if kind == "basic":
        set_scale_entities(hass)
        hass.states.async_set(WEIGHT, "unavailable")
        entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
        switch = BASIC_SWITCH
    else:
        entry = MockConfigEntry(
            domain=DOMAIN, title="Microbalance",
            options={**OPTIONS, "stop_switch": PLUG},
        )
        switch = PROVIDER_SWITCH
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    on_calls, _off = mock_machine(hass)
    station = entry.runtime_data
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": switch}, blocking=True
        )
    await hass.async_block_till_done()
    assert not station.brew_ready and not station.brew_tracker.running
    assert not on_calls and shown(hass, switch) == "off"


@pytest.mark.parametrize("kind", ["basic", "provider"])
async def test_failed_machine_switch_leaves_prepare_brew_off(
    hass: HomeAssistant, clock: Clock, tclock: Clock, provider, kind: str
) -> None:
    """The machine switch cannot be turned on: the brew is ended again and
    "Prepare brew" is off afterwards (and its backstop timer is gone)."""
    station, switch, _settle = await _profile_station(hass, clock, kind)

    async def _fail(call: ServiceCall) -> None:
        raise HomeAssistantError("relay unreachable")

    mock_machine(hass, _fail)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": switch}, blocking=True
        )
    await hass.async_block_till_done()
    assert not station.brew_tracker.running and not station.brew_ready
    assert shown(hass, switch) == "off"
    assert station._cancel_ready_timeout is None  # noqa: SLF001


@pytest.mark.parametrize("kind", ["basic", "provider"])
async def test_restart_in_the_capture_tail_still_prepares_the_new_brew(
    hass: HomeAssistant, clock: Clock, tclock: Clock, provider, kind: str
) -> None:
    """A real shot is stopped with the Brew switch. Inside its capture tail
    the Brew switch starts the next brew: the old brew is stored, the new
    one is prepared (profile applied, set dose), not run at full power."""
    station, switch, _settle = await _profile_station(hass, clock, kind)
    Pump(hass)
    mock_machine(hass)
    profiles = station.autostop.throttle.profiles
    await press(hass, switch, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brew_ready
    if kind == "basic":
        bench = Bench(hass, clock, station)
        weight = await pour(bench, 20)
        await press(hass, switch, False)
        await hass.async_block_till_done(wait_background_tasks=True)
        await bench.hold(0.4, weight)
    else:
        scale = Scale(station, clock)
        scale.run(20, lambda r: r * 1.5, 1.5)
        await hass.async_block_till_done()
        await press(hass, switch, False)
        await hass.async_block_till_done(wait_background_tasks=True)
        scale.run(0.4, 30.0, 0.0)
        await hass.async_block_till_done()
    assert station.brew_tracker.active and not station.brew_tracker.running
    assert station.brews.brew_count == 0  # the old brew is still in its tail
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)  # the relay start is seen again
    await hass.async_block_till_done(wait_background_tasks=True)
    await press(hass, switch, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 1  # the old brew is stored
    assert station.brew_tracker.running and station.brew_ready
    assert station.autostop._brew_prepared is True  # noqa: SLF001
    assert profiles.attributes()["last_outcome"] == "applied"
    assert profiles.last_skip is None
