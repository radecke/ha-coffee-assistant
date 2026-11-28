"""Brew switch, fix round 1 (A3, A4, A5, A8, A9, A10, A12): the safety paths
of the machine switch around a brew that the switch started, the start only
with a scale that delivers weight, and the tare button.

Several tests are the technical and functional review's probes turned into
regression tests."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import (  # noqa: E402
    TARE,
    WEIGHT,
    FakeProvider,
    basic_entry,
    set_scale_entities,
)
from scale_sim import Scale  # noqa: E402
from test_basic_mode import (  # noqa: E402,F401
    WEIGHT_ATTRS,
    Bench,
    _setup,
    basic_clock,
    put,
)
from test_brew_switch import (  # noqa: E402
    BASIC_SWITCH,
    PROVIDER_SWITCH,
    mock_machine,
    no_timer_entry,
    pour,
    press,
    shown,
    weigh,
)
from test_integration import DETECTION, OPTIONS, PLUG, PLUG_ATTRS  # noqa: E402

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    async_fire_time_changed,
)

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import autostop as autostop_mod  # noqa: E402
from custom_components.coffee_assistant.brew import BrewTracker  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from custom_components.coffee_assistant.source import SourceState  # noqa: E402
from custom_components.coffee_assistant.stop_model import Cut  # noqa: E402

BUTTON_TARE = "button.kitchen_tare"


async def _later(hass: HomeAssistant, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


def _key(err: HomeAssistantError) -> str:
    return err.translation_key


async def _turn_on_error(hass: HomeAssistant, entity_id: str) -> HomeAssistantError:
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": entity_id}, blocking=True
        )
    return err.value


# --------------------------------------------------------------------- A3


@pytest.mark.parametrize("failure", ["service", "timeout"])
async def test_a3_failed_turn_on_switches_the_machine_off_again(
    hass: HomeAssistant, clock: Clock, monkeypatch, failure: str
) -> None:
    """The turn_on call failed or ran into the timeout: it may still have
    reached the machine, so the machine switch is told to go off, and never
    turned on a second time."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data

    async def _fail(call: ServiceCall) -> None:
        if failure == "timeout":
            await asyncio.sleep(5)
        raise OSError("relay unreachable")

    on_calls, off_calls = mock_machine(hass, _fail)
    monkeypatch.setattr(autostop_mod, "CUT_CALL_TIMEOUT", 0.05)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    err = await _turn_on_error(hass, BASIC_SWITCH)
    assert _key(err) == "machine_switch_on_failed"
    await hass.async_block_till_done()
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    assert len(on_calls) == 1
    assert shown(hass) == "off" and not station.brew_tracker.running
    await bench.hold(3, 0.0)
    assert len(on_calls) == 1


async def test_a3_late_turn_on_does_not_leave_the_machine_on(
    hass: HomeAssistant, clock: Clock, monkeypatch
) -> None:
    """Probe of the technical review: the call is slower than the timeout but
    works (the plug is on afterwards). Without the fix the machine stayed on
    with no brew; now it is switched off again, also after the late result."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data

    async def _slow(call: ServiceCall) -> None:
        await asyncio.sleep(0.2)
        hass.states.async_set(PLUG, "on", PLUG_ATTRS)

    on_calls, off_calls = mock_machine(hass, _slow)
    monkeypatch.setattr(autostop_mod, "CUT_CALL_TIMEOUT", 0.05)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    assert _key(await _turn_on_error(hass, BASIC_SWITCH)) == "machine_switch_on_failed"
    await asyncio.sleep(0.4)
    await hass.async_block_till_done()
    await pour(bench, 10)  # the scale data goes on
    assert hass.states.get(PLUG).state == "off"
    assert shown(hass) == "off" and station.brew_tracker.state == "idle"
    assert len(on_calls) == 1 and len(off_calls) >= 2  # now, and after the late on


async def test_a3_the_switch_off_is_retried_on_a_timer(
    hass: HomeAssistant, clock: Clock, monkeypatch
) -> None:
    """The off after a failed start fails too: the cut's retry machinery
    (timed attempts, the repair) takes over; the on is never repeated."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data

    async def _fail(call: ServiceCall) -> None:
        # The relay did switch on, but the call reports an error.
        hass.states.async_set(PLUG, "on", PLUG_ATTRS)
        raise OSError("relay unreachable")

    on_calls, _off = mock_machine(hass, _fail)
    off_calls: list[ServiceCall] = []

    async def _off(call: ServiceCall) -> None:
        off_calls.append(call)
        if len(off_calls) < 3:
            raise OSError("relay unreachable")
        hass.states.async_set(PLUG, "off", PLUG_ATTRS)

    hass.services.async_register("switch", "turn_off", _off)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await _turn_on_error(hass, BASIC_SWITCH)
    await hass.async_block_till_done()
    assert off_calls and station.autostop.cut_retry_pending
    for _ in range(6):  # the timed attempts (the first ones a second apart)
        if not station.autostop.cut_retry_pending:
            break
        await _later(hass, 6)
    assert not station.autostop.cut_retry_pending
    assert len(off_calls) == 3  # two failures, then it went off
    assert hass.states.get(PLUG).state == "off"
    assert len(on_calls) == 1


async def test_a3_unavailable_switch_is_not_switched_off(
    hass: HomeAssistant, clock: Clock
) -> None:
    """No call was made, so nothing can be on: no off call, no retry."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "unavailable", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, off_calls = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await _turn_on_error(hass, BASIC_SWITCH)
    await hass.async_block_till_done()
    assert not on_calls and not off_calls
    assert not station.autostop.cut_retry_pending


# --------------------------------------------------------------------- A4


def test_a4_the_manual_flag_is_exported_and_restored() -> None:
    tracker = BrewTracker()
    tracker.feed_sample(100.0, 0.0, 0.0, None)
    tracker.start_manual(101.0)
    tracker.feed_sample(102.0, 5.0, 1.0, None)
    data = tracker.export_active(103.0)
    assert data is not None and data["manual"] is True
    other = BrewTracker()
    assert other.restore_active(data)
    assert other.manual and other.start_source == "switch" and other.running
    # Data written before the flag existed (and a timer brew): a timer brew.
    timer_brew = BrewTracker()
    timer_brew.feed_sample(100.0, 0.0, 0.0, 0)
    timer_brew.feed_sample(100.5, 1.0, 1.0, 1)
    timer_brew.feed_sample(101.5, 3.0, 1.0, 2)
    old = timer_brew.export_active(102.0)
    assert old is not None and old["manual"] is False
    old.pop("manual")
    restored = BrewTracker()
    assert restored.restore_active(old) and not restored.manual


async def test_a4_a_switch_brew_survives_a_reload_and_is_cut_at_the_target(
    hass: HomeAssistant, clock: Clock
) -> None:
    """Probe of the technical review: reload in the middle of a brew that the
    Brew switch started. It used to come back as a timer brew that was never
    ended (machine on for good); now it goes on and the auto-stop cuts it."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0}, blocking=True,
    )
    on_calls, off_calls = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    w = await pour(bench, 6)
    assert station.brew_tracker.state == "brewing" and hass.states.get(PLUG).state == "on"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert station.brew_tracker.manual and shown(hass) == "on"
    assert hass.states.get(BASIC_SWITCH).attributes["start_source"] == "switch"
    bench = Bench(hass, clock, station)
    w = await pour(bench, 60, w)
    await hass.async_block_till_done()
    assert hass.states.get(PLUG).state == "off"
    assert len(off_calls) == 1 and len(on_calls) == 1
    assert station.brew_tracker.state == "idle" and shown(hass) == "off"
    assert station.brews.brew_count == 1


async def test_a4_backstop_turns_the_machine_off_when_the_brew_ends_without_a_cut(
    hass: HomeAssistant, clock: Clock
) -> None:
    """The scale goes away during a switch brew: after the park grace period
    the brew ends without a cut or hand stop; the machine switch goes off."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, off_calls = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    await pour(bench, 6)
    assert hass.states.get(PLUG).state == "on" and not off_calls
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)  # the scale is gone
    assert station.brew_tracker.state == "parked"
    for _ in range(round(35 / 0.25)):  # the park grace period (30 s)
        clock.t = round(clock.t + 0.25, 3)
        station._async_brew_tick(None)  # noqa: SLF001
    await hass.async_block_till_done()
    assert not station.brew_tracker.running
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    assert hass.states.get(PLUG).state == "off" and shown(hass) == "off"
    assert len(on_calls) == 1


async def test_a4_backstop_is_not_doubled_after_hand_stop_or_cut(
    hass: HomeAssistant, clock: Clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    _on, off_calls = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    w = await pour(bench, 10)
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(6, w)
    await hass.async_block_till_done()
    assert station.brew_tracker.state == "idle" and len(off_calls) == 1


# --------------------------------------------------------------------- A5


async def test_a5_start_refused_when_the_scale_is_not_connected_basic(
    hass: HomeAssistant, clock: Clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, _off = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)  # the scale switched off
    err = await _turn_on_error(hass, BASIC_SWITCH)
    assert _key(err) == "brew_start_scale_not_connected"
    assert not on_calls and shown(hass) == "off" and not station.brew_tracker.active


@pytest.mark.parametrize("state", ["unknown", "banana"])
async def test_a5_start_refused_without_a_usable_weight_basic(
    hass: HomeAssistant, clock: Clock, state: str
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    on_calls, _off = mock_machine(hass)
    bench = Bench(hass, clock, entry.runtime_data)
    await weigh(bench)
    await put(hass, WEIGHT, state, WEIGHT_ATTRS)
    err = await _turn_on_error(hass, BASIC_SWITCH)
    assert _key(err) == "brew_start_no_weight"
    assert not on_calls and shown(hass) == "off"


async def test_a5_start_allowed_with_a_quiet_sensor_basic(
    hass: HomeAssistant, clock: Clock
) -> None:
    """A sensor that only writes when the value changes can be quiet for a
    long time: the start needs a usable value now, not a recent frame."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    on_calls, _off = mock_machine(hass)
    bench = Bench(hass, clock, entry.runtime_data)
    await weigh(bench)
    clock.t += 600
    await press(hass, BASIC_SWITCH, True)
    assert len(on_calls) == 1 and shown(hass) == "on"


def _provider_entry(**extra: Any) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, title="Microbalance", options={**OPTIONS, **extra}
    )


async def test_a5_provider_start_needs_a_fresh_frame(
    hass: HomeAssistant, clock: Clock, provider
) -> None:
    """Connected, but no frame for longer than SCALE_FRESH_SECONDS (a silent
    scale, the review's hour-long brew): refused; a fresh frame: allowed."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = _provider_entry(stop_switch=PLUG)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, _off = mock_machine(hass)
    scale = Scale(station, clock)
    scale.run(2, 0.0)
    assert station.connected is True
    clock.t += 3600
    err = await _turn_on_error(hass, PROVIDER_SWITCH)
    assert _key(err) == "brew_start_no_weight"
    assert not on_calls and shown(hass, PROVIDER_SWITCH) == "off"
    scale.run(1, 0.0)
    await press(hass, PROVIDER_SWITCH, True)
    assert len(on_calls) == 1 and shown(hass, PROVIDER_SWITCH) == "on"


async def test_a5_provider_not_connected_at_attach_refuses_the_start(
    hass: HomeAssistant, clock: Clock, provider
) -> None:
    """Review probe (DiFluid with a sleeping scale): the provider reports
    ``connected = False`` when the station attaches (A9), the start is refused
    and the machine stays off."""
    provider.connected = False
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = _provider_entry(stop_switch=PLUG)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, _off = mock_machine(hass)
    assert station.connected is False
    err = await _turn_on_error(hass, PROVIDER_SWITCH)
    assert _key(err) == "brew_start_scale_not_connected"
    assert not on_calls and shown(hass, PROVIDER_SWITCH) == "off"
    # The scale wakes up: the provider says so, frames come.
    scale = Scale(station, clock)
    scale.run(1, 0.0)
    await press(hass, PROVIDER_SWITCH, True)
    assert len(on_calls) == 1


# --------------------------------------------------------------------- A8


async def test_a8_switching_the_machine_on_ends_a_cut_retry(
    hass: HomeAssistant, clock: Clock
) -> None:
    """A failed cut of an earlier brew is retried; starting a new brew would
    otherwise be undone by the next retry."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = no_timer_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, off_calls = mock_machine(hass)
    bench = Bench(hass, clock, station)
    await weigh(bench)
    cut = Cut(start=1.0, t=2.0, weight=30.0, flow=1.0, target=36.0, predicted=1.0)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)  # the earlier cut did not work
    station.autostop._start_retry(cut, PLUG)  # noqa: SLF001
    assert station.autostop.cut_retry_pending
    await press(hass, BASIC_SWITCH, True)
    assert not station.autostop.cut_retry_pending
    await _later(hass, 1.5)
    await _later(hass, 6)
    assert len(on_calls) == 1 and not off_calls  # nothing switched it off again
    assert hass.states.get(PLUG).state == "on"


# ----------------------------------------------------------------- A9, A10


@pytest.mark.parametrize(("connected", "expected"), [(True, True), (False, False)])
async def test_a9_attach_reads_the_connection_of_the_provider(
    hass: HomeAssistant, provider, connected, expected
) -> None:
    provider.connected = connected
    entry = _provider_entry()
    await _setup(hass, entry)
    assert entry.runtime_data.connected is expected


async def test_a9_a_provider_without_connected_stays_unknown(
    hass: HomeAssistant, provider
) -> None:
    entry = _provider_entry()
    await _setup(hass, entry)
    assert entry.runtime_data.connected is None


class _BrokenAdd(FakeProvider):
    def add_listener(self, listener: Any):
        raise RuntimeError("provider is broken")


class _BrokenCaps(FakeProvider):
    @property
    def capabilities(self) -> Any:
        raise RuntimeError("capabilities are broken")

    @capabilities.setter
    def capabilities(self, _value: Any) -> None:
        pass


class _BrokenConnected(FakeProvider):
    @property
    def connected(self) -> bool:
        raise RuntimeError("connected is broken")


@pytest.mark.parametrize("cls", [_BrokenAdd, _BrokenCaps, _BrokenConnected])
async def test_a10_a_foreign_provider_that_raises_does_not_break_the_station(
    hass: HomeAssistant, cls
) -> None:
    from conftest import PROVIDER_DEVICE
    from fakes import register_provider

    register_provider(hass, PROVIDER_DEVICE, cls())
    entry = _provider_entry()
    await _setup(hass, entry)
    assert entry.state.name == "LOADED"
    station = entry.runtime_data
    if cls is _BrokenConnected:
        assert station.source.state is SourceState.READY and station.connected is None
    else:
        assert station.source.state is SourceState.INCOMPATIBLE
        assert station.source.provider is None


# --------------------------------------------------------------------- A12


async def test_a12_tare_button_provider_mode(
    hass: HomeAssistant, provider
) -> None:
    tares: list[int] = []

    async def _tare() -> None:
        tares.append(1)

    provider.async_tare = _tare
    entry = _provider_entry()
    await _setup(hass, entry)
    state = hass.states.get("button.microbalance_tare")
    assert state is not None and state.state != "unavailable"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.microbalance_tare"}, blocking=True
    )
    assert tares == [1]


async def test_a12_tare_button_unavailable_without_the_capability(
    hass: HomeAssistant
) -> None:
    from conftest import PROVIDER_DEVICE
    from fakes import Caps, register_provider

    register_provider(hass, PROVIDER_DEVICE, FakeProvider(capabilities=Caps(tare=False)))
    entry = _provider_entry()
    await _setup(hass, entry)
    assert hass.states.get("button.microbalance_tare").state == "unavailable"
    assert _key(await _tare_error(entry.runtime_data)) == "tare_not_supported"


async def _tare_error(station) -> HomeAssistantError:
    with pytest.raises(HomeAssistantError) as err:
        await station.async_tare()
    return err.value


async def test_a12_tare_button_basic_mode(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    pressed: list[ServiceCall] = []

    async def _press(call: ServiceCall) -> None:
        if call.data["entity_id"] == TARE:  # the scale's own tare button
            pressed.append(call)
            return
        result = hass.async_run_hass_job(original.job, call)
        if result is not None:
            await result

    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    original = hass.services.async_services_internal()["button"]["press"]
    hass.services.async_register("button", "press", _press)
    state = hass.states.get(BUTTON_TARE)
    assert state is not None and state.state != "unavailable"
    await hass.services.async_call(
        "button", "press", {"entity_id": BUTTON_TARE}, blocking=True
    )
    assert [c.data["entity_id"] for c in pressed if c.data["entity_id"] == TARE] == [TARE]


async def test_a12_tare_button_basic_mode_without_a_tare_entity(
    hass: HomeAssistant,
) -> None:
    set_scale_entities(hass)
    entry = no_timer_entry(**DETECTION)
    await _setup(hass, entry)
    assert hass.states.get(BUTTON_TARE).state == "unavailable"
