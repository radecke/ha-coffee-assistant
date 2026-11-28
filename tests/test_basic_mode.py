"""Basic mode: a scale made of plain entities (the entity adapter).

Fixtures follow the Acaia integration: weight sensor in g (device class
weight, ~5 Hz), ``flow_rate`` in mL/s, ``timer_running`` binary sensor, tare
button. A second device (ounces, no timer, no flow sensor) covers a scale the
fixtures do not model.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import (  # noqa: E402
    FLOW,
    TARE,
    TIMER,
    WEIGHT,
    basic_entry,
    set_scale_entities,
)
from test_integration import DETECTION, PLUG, PLUG_ATTRS, mock_plug  # noqa: E402

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import basic as basic_mod  # noqa: E402
from custom_components.coffee_assistant.basic import (  # noqa: E402
    BasicScale,
    mass_flow_to_g_s,
    mass_to_grams,
)
from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_FLOW_ENTITY,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
)
from custom_components.coffee_assistant.provider_api import check_provider  # noqa: E402

WEIGHT_ATTRS = {"unit_of_measurement": "g", "device_class": "weight"}
FLOW_ML = {"unit_of_measurement": "mL/s"}
FLOW_G = {"unit_of_measurement": "g/s"}

# A second scale, no Acaia: ounces, no flow sensor, no timer, no tare button.
OZ_WEIGHT = "sensor.kitchen_scale_weight"
OZ_ATTRS = {"unit_of_measurement": "oz", "device_class": "weight"}


@pytest.fixture(autouse=True)
def basic_clock(clock: Clock):
    """The adapter reads the same test clock as the station."""
    from unittest.mock import patch

    with patch.object(basic_mod, "time", clock):
        yield clock


class Recorder:
    """A scale listener that keeps what it is told."""

    def __init__(self) -> None:
        self.samples: list[tuple[Any, ...]] = []
        self.timer: list[tuple[bool, bool]] = []
        self.connection: list[bool] = []

    def on_sample(self, weight, flow, count, mono, wall) -> None:
        self.samples.append((weight, flow, count, mono, wall))

    def on_timer_state(self, running, reset) -> None:
        self.timer.append((running, reset))

    def on_connection(self, connected) -> None:
        self.connection.append(connected)

    @property
    def weights(self) -> list[float | None]:
        return [s[0] for s in self.samples]


async def put(hass: HomeAssistant, entity_id: str, state: str, attrs=None) -> None:
    hass.states.async_set(entity_id, state, attrs)
    await hass.async_block_till_done()


async def start(
    hass: HomeAssistant, **options: Any
) -> tuple[BasicScale, Recorder]:
    """An adapter on the Acaia-like entities, started."""
    options = {
        CONF_WEIGHT_ENTITY: WEIGHT,
        CONF_FLOW_ENTITY: FLOW,
        CONF_TARE_ENTITY: TARE,
        CONF_TIMER_ENTITY: TIMER,
        **options,
    }
    scale = BasicScale(hass, {k: v for k, v in options.items() if v})
    recorder = Recorder()
    scale.add_listener(recorder)
    scale.async_start()
    return scale, recorder


# ------------------------------------------------------------ pure helpers


@pytest.mark.parametrize(
    ("value", "unit", "grams"),
    [
        (18.0, "g", 18.0),
        (0.5, "oz", 14.17476),
        (1.0, "lb", 453.59237),
        (0.036, "kg", 36.0),
        (36000.0, "mg", 36.0),
    ],
)
def test_mass_units_convert_to_grams(value, unit, grams) -> None:
    assert mass_to_grams(value, unit) == pytest.approx(grams, rel=1e-4)


@pytest.mark.parametrize("unit", [None, "", "mL", "%", "fl. oz.", "s", "banana"])
def test_not_a_mass_is_not_grams(unit) -> None:
    assert mass_to_grams(5.0, unit) is None


@pytest.mark.parametrize(
    ("unit", "grams_s"),
    [("g/s", 1.5), ("kg/s", 1500.0), ("oz/s", 42.5243), ("mg/s", 0.0015)],
)
def test_mass_flow_units(unit, grams_s) -> None:
    assert mass_flow_to_g_s(1.5, unit) == pytest.approx(grams_s, rel=1e-4)


@pytest.mark.parametrize("unit", [None, "mL/s", "L/min", "g/min", "g", "gal/s", "oz"])
def test_other_flows_are_ignored(unit) -> None:
    assert mass_flow_to_g_s(1.5, unit) is None


# ------------------------------------------------------------------ weight


async def test_every_write_is_a_frame_also_unchanged_state_reported(
    hass: HomeAssistant, clock
) -> None:
    """state_changed carries a new value, state_reported the same value again
    (both exist in HA 2026.5.4 and 2026.11.3): both are frames."""
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, WEIGHT, "18.0", WEIGHT_ATTRS)  # changed
    clock.t += 0.2
    await put(hass, WEIGHT, "18.0", WEIGHT_ATTRS)  # reported (unchanged)
    clock.t += 0.2
    await put(hass, WEIGHT, "18.0", WEIGHT_ATTRS)  # reported
    assert rec.weights == [18.0, 18.0, 18.0]
    # Arrival times follow the frames (the station places samples by them).
    assert [round(s[3] - rec.samples[0][3], 1) for s in rec.samples] == [0.0, 0.2, 0.4]
    assert all(s[4] == s[3] for s in rec.samples)  # test clock: wall == mono
    scale.async_stop()


async def test_ounce_sensor_is_converted(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    _, rec = await start(hass)
    await put(hass, WEIGHT, "0.5", OZ_ATTRS)
    await put(hass, WEIGHT, "0.64", OZ_ATTRS)
    assert rec.weights == [pytest.approx(14.17, abs=0.01), pytest.approx(18.14, abs=0.01)]


@pytest.mark.parametrize(
    ("state", "attrs"),
    [
        ("unavailable", WEIGHT_ATTRS),
        ("unknown", WEIGHT_ATTRS),
        ("", WEIGHT_ATTRS),
        ("abc", WEIGHT_ATTRS),
        ("nan", WEIGHT_ATTRS),
        ("inf", WEIGHT_ATTRS),
        ("12.0", {"unit_of_measurement": "mL"}),  # a volume: no gram conversion
        ("12.0", {"device_class": "weight"}),  # no unit: never guessed
    ],
)
async def test_nothing_unusable_is_ever_a_weight(
    hass: HomeAssistant, state, attrs
) -> None:
    """D6: a frame without a usable weight is ``None``, never a number."""
    set_scale_entities(hass)
    _, rec = await start(hass)
    await put(hass, WEIGHT, "10.0", WEIGHT_ATTRS)
    await put(hass, WEIGHT, state, attrs)
    assert rec.weights == [10.0, None]


async def test_unavailable_is_a_lost_scale_and_back(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    _, rec = await start(hass)
    assert rec.connection == [True]  # the weight is known at start
    await put(hass, WEIGHT, "unavailable")
    await put(hass, WEIGHT, "unavailable")  # nothing new about the link
    assert rec.connection == [True, False]
    await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    assert rec.connection == [True, False, True]
    assert rec.weights == [None, None, 0.0]


async def test_unknown_says_nothing_about_the_connection(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    await put(hass, WEIGHT, "unknown", WEIGHT_ATTRS)
    _, rec = await start(hass)
    assert rec.connection == []
    await put(hass, WEIGHT, "unknown")
    assert rec.connection == [] and rec.weights == [None]


async def test_startup_sequence_unknown_then_value(hass: HomeAssistant) -> None:
    """Nothing is reported for a state the adapter did not see change: no
    fake frame at start, the first real value is the first sample."""
    await put(hass, WEIGHT, "unknown", WEIGHT_ATTRS)
    await put(hass, TIMER, "unknown")
    _, rec = await start(hass)
    assert rec.samples == [] and rec.timer == [] and rec.connection == []
    await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    assert rec.weights == [0.0] and rec.connection == [True]


async def test_valid_start_reports_no_frame(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    await put(hass, WEIGHT, "12.3", WEIGHT_ATTRS)
    _, rec = await start(hass)
    assert rec.samples == []  # a stored state is not a frame
    assert rec.connection == [True]


# -------------------------------------------------------------------- flow


async def test_flow_sensor_in_grams_per_second_is_used(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    await put(hass, FLOW, "1.5", FLOW_G)
    scale, rec = await start(hass)
    assert scale.capabilities.flow is True
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, FLOW, "0.0015", {"unit_of_measurement": "kg/s"})
    await put(hass, WEIGHT, "5.3", WEIGHT_ATTRS)
    assert [s[1] for s in rec.samples] == [pytest.approx(1.5), pytest.approx(1.5)]


async def test_volume_flow_sensor_is_ignored_and_flow_derived(
    hass: HomeAssistant, clock
) -> None:
    """Acaia reports mL/s: not a mass flow, so the flow comes from the weight
    (the sensor says 9.9, the weight ramps 2 g/s)."""
    set_scale_entities(hass)
    scale, rec = await start(hass)
    assert scale.capabilities.flow is False
    for i in range(20):
        await put(hass, FLOW, "9.9", FLOW_ML)
        await put(hass, WEIGHT, f"{i * 0.4:.1f}", WEIGHT_ATTRS)
        clock.t += 0.2
    flows = [s[1] for s in rec.samples]
    assert all(f is not None for f in flows)
    assert flows[0] == 0.0  # one frame: no slope yet
    assert flows[-1] == pytest.approx(2.0, abs=0.05)
    assert max(flows) < 2.5  # never the 9.9 of the sensor


async def test_flow_from_weight_when_the_sensor_has_no_value(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    await put(hass, FLOW, "unavailable", FLOW_G)  # right unit, no value
    scale, rec = await start(hass)
    assert scale.capabilities.flow is True
    for i in range(12):
        await put(hass, WEIGHT, f"{i * 0.4:.1f}", WEIGHT_ATTRS)
        clock.t += 0.2
    assert rec.samples[-1][1] == pytest.approx(2.0, abs=0.05)


async def test_no_flow_entity_derives_the_flow(hass: HomeAssistant, clock) -> None:
    await put(hass, OZ_WEIGHT, "0.0", OZ_ATTRS)
    scale = BasicScale(hass, {CONF_WEIGHT_ENTITY: OZ_WEIGHT})
    rec = Recorder()
    scale.add_listener(rec)
    scale.async_start()
    assert scale.capabilities.flow is False
    for i in range(12):
        await put(hass, OZ_WEIGHT, f"{i * 0.4 / 28.349523125:.4f}", OZ_ATTRS)
        clock.t += 0.2
    assert rec.samples[-1][1] == pytest.approx(2.0, abs=0.1)


# ------------------------------------------------------------------- timer


async def test_timer_entity_gives_state_and_a_count(hass: HomeAssistant, clock) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    assert rec.timer == [(False, False)]  # at start: what the entity says
    assert rec.timer and rec.samples == []
    await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    assert rec.samples[-1][2] == 0

    await put(hass, TIMER, "on")
    assert rec.timer[-1] == (True, False)  # never a reset: entities cannot say
    for _ in range(3):
        clock.t += 1.0
        await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    assert [s[2] for s in rec.samples] == [0, 1, 2, 3]

    await put(hass, TIMER, "off")
    assert rec.timer[-1] == (False, False)
    clock.t += 5.0
    await put(hass, WEIGHT, "30.0", WEIGHT_ATTRS)
    assert rec.samples[-1][2] == 3  # held at the stop value

    # Continued: the count goes on from the stop value, never back to 0.
    await put(hass, TIMER, "on")
    clock.t += 2.0
    await put(hass, WEIGHT, "30.0", WEIGHT_ATTRS)
    assert rec.samples[-1][2] == 5
    assert scale.diagnostics()["timer_count_source"] == "host_clock"


async def test_timer_unavailable_holds_the_count_and_says_nothing(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, TIMER, "on")
    clock.t += 4.0
    await put(hass, TIMER, "unavailable")
    clock.t += 10.0
    await put(hass, WEIGHT, "1.0", WEIGHT_ATTRS)
    assert rec.samples[-1][2] == 4  # not counting while the entity is gone
    assert rec.timer == [(False, False), (True, False)]
    await put(hass, TIMER, "on")
    clock.t += 1.0
    await put(hass, WEIGHT, "1.0", WEIGHT_ATTRS)
    assert rec.samples[-1][2] == 5
    assert rec.timer == [(False, False), (True, False)]  # no new edge
    scale.async_stop()


async def test_request_timer_state_answers_from_the_entity(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    rec.timer.clear()
    await put(hass, TIMER, "on")
    rec.timer.clear()
    await scale.async_request_timer_state()
    assert rec.timer == [(True, False)]
    rec.timer.clear()
    await put(hass, TIMER, "unavailable")
    await scale.async_request_timer_state()
    assert rec.timer == []  # no answer from an entity without a value


async def test_without_timer_entity_there_is_no_timer(hass: HomeAssistant) -> None:
    await put(hass, OZ_WEIGHT, "0.0", OZ_ATTRS)
    scale = BasicScale(hass, {CONF_WEIGHT_ENTITY: OZ_WEIGHT})
    rec = Recorder()
    scale.add_listener(rec)
    scale.async_start()
    caps = check_provider(scale)
    assert (caps.timer_count, caps.timer_state, caps.tare, caps.flow) == (
        False, False, False, False,
    )
    assert caps.auto_stop_timing is None
    await put(hass, OZ_WEIGHT, "0.5", OZ_ATTRS)
    assert rec.samples[0][2] is None  # no count: the station runs without one
    await scale.async_request_timer_state()
    assert rec.timer == []


# ------------------------------------------------------------ commands


async def test_capabilities_and_contract_with_all_entities(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    scale, _ = await start(hass)
    caps = check_provider(scale)  # a valid contract provider
    assert caps.timer_count and caps.timer_state and caps.tare
    assert caps.flow is False  # the Acaia flow is mL/s
    assert caps.auto_stop_timing is None


async def test_tare_presses_the_button(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    calls: list[ServiceCall] = []

    async def _press(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("button", "press", _press)
    scale, _ = await start(hass)
    await scale.async_tare()
    assert [c.data for c in calls] == [{"entity_id": TARE}]


async def test_tare_without_button_is_an_error(hass: HomeAssistant) -> None:
    await put(hass, OZ_WEIGHT, "0.0", OZ_ATTRS)
    scale = BasicScale(hass, {CONF_WEIGHT_ENTITY: OZ_WEIGHT})
    with pytest.raises(HomeAssistantError):
        await scale.async_tare()


async def test_stop_timer_is_not_possible(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    scale, _ = await start(hass)
    with pytest.raises(HomeAssistantError) as err:
        await scale.async_stop_timer()
    assert err.value.translation_key == "basic_mode_no_timer_stop"


async def test_stop_removes_every_subscription(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    before = hass.bus.async_listeners()
    scale, rec = await start(hass)
    during = hass.bus.async_listeners()
    scale.async_stop()
    await hass.async_block_till_done()
    after = hass.bus.async_listeners()
    for event in ("state_changed", "state_reported"):
        assert during.get(event, 0) >= before.get(event, 0)
        assert after.get(event, 0) == before.get(event, 0)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    assert rec.samples == []  # nobody is told any more


# ----------------------------------------------------------------- station


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_station_marks_basic_mode(hass: HomeAssistant) -> None:
    from custom_components.coffee_assistant.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    set_scale_entities(hass)
    entry = basic_entry()
    await _setup(hass, entry)
    station = entry.runtime_data
    assert station.basic_mode is True
    assert station.scale_auto_stop_timing is None  # no scale setting known
    # The card learns it from the live stream.
    assert station.ready_snapshot()["basic_mode"] is True
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["scale"]["basic_mode"] is True
    assert diag["scale"]["basic"]["flow_source"] == "derived"
    assert diag["scale"]["capabilities"]["timer_count"] is True


async def test_station_startup_unknown_makes_no_sample_and_no_brew(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    await put(hass, WEIGHT, "unknown", WEIGHT_ATTRS)
    await put(hass, TIMER, "unknown")
    entry = basic_entry()
    await _setup(hass, entry)
    station = entry.runtime_data
    assert station.brew_tracker.last_sample is None
    assert station.brew_tracker.state == "idle"
    await put(hass, WEIGHT, "unknown", WEIGHT_ATTRS)  # still not a value
    assert station.brew_tracker.last_sample is None
    await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    assert station.brew_tracker.last_sample[1] == 0.0
    assert station.brews.brew_count == 0
    assert station.connected is True


async def test_station_unload_and_reload_listen_once(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    before = hass.bus.async_listeners()
    entry = basic_entry()
    await _setup(hass, entry)
    seen: list[float] = []
    original = entry.runtime_data.autostop.feed_sample

    def _spy(now, weight, placed):
        seen.append(weight)
        return original(now, weight, placed)

    entry.runtime_data.autostop.feed_sample = _spy
    await put(hass, WEIGHT, "1.0", WEIGHT_ATTRS)
    assert seen == [1.0]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    seen.clear()
    original = station.autostop.feed_sample
    station.autostop.feed_sample = _spy
    await put(hass, WEIGHT, "2.0", WEIGHT_ATTRS)
    assert seen == [2.0]  # one subscription, not two

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    seen.clear()
    await put(hass, WEIGHT, "3.0", WEIGHT_ATTRS)
    assert seen == []
    after = hass.bus.async_listeners()
    for event in ("state_changed", "state_reported"):
        assert after.get(event, 0) == before.get(event, 0)


async def test_station_on_oz_scale_without_timer_or_flow(
    hass: HomeAssistant, clock
) -> None:
    """A second device: ounces, no timer, no flow, no tare button. The
    station loads and takes frames (without a timer no brew starts: see
    ``basic.py``)."""
    await put(hass, OZ_WEIGHT, "0.0", OZ_ATTRS)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bar",
        options={"scale_mode": "basic", CONF_WEIGHT_ENTITY: OZ_WEIGHT},
    )
    await _setup(hass, entry)
    station = entry.runtime_data
    caps = station.source.capabilities
    assert caps is not None and not (caps.timer_count or caps.timer_state or caps.tare)
    await put(hass, OZ_WEIGHT, "0.5", OZ_ATTRS)
    t, weight, _flow, timer = station.brew_tracker.last_sample
    assert weight == pytest.approx(14.17, abs=0.01) and timer is None
    assert station.brew_tracker.state == "idle"
    assert await station.async_request_timer_running() is None


# ------------------------------------------------------------ simulated brew


class Bench:
    """Acaia-like scale: a weight frame every 0.2 s (5 Hz) written to the
    entities, the station's 0.25 s brew tick driven by hand."""

    def __init__(self, hass: HomeAssistant, clock: Clock, station) -> None:
        self.hass = hass
        self.clock = clock
        self.station = station
        self.next_tick = clock.t

    async def frame(self, weight: float, flow_ml: float = 0.0) -> None:
        await put(self.hass, WEIGHT, f"{weight:.1f}", WEIGHT_ATTRS)
        await put(self.hass, FLOW, f"{flow_ml:.1f}", FLOW_ML)
        self.clock.t = round(self.clock.t + 0.2, 3)
        while self.clock.t >= self.next_tick:
            self.next_tick = round(self.next_tick + 0.25, 3)
            if self.station._cancel_brew_tick:  # noqa: SLF001
                self.station._async_brew_tick(None)  # noqa: SLF001

    async def hold(self, seconds: float, weight: float) -> None:
        for _ in range(round(seconds / 0.2)):
            await self.frame(weight)


async def test_acaia_like_brew_is_detected_cut_at_the_target_and_stored(
    hass: HomeAssistant, clock
) -> None:
    """A shot on entities only: dose weighed, timer entity on, the auto-stop
    cuts at the target, the scale keeps weighing while the timer runs (no
    generic stop command: the "user" stops it), the brew is stored."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    bench = Bench(hass, clock, station)

    # Weigh the dose (the cup with 18 g, then lifted).
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await bench.hold(2, 118.0)
    await bench.hold(2, 0.0)

    # The shot: timer on at the start, 1.8 g/s from second 5, pump off 1.2 s
    # after the cut (switch + machine), 0.5 g still drip in.
    await put(hass, TIMER, "on")
    start_t = clock.t
    weight, dripped, cut_t = 0.0, 0.0, None
    while clock.t - start_t < 60:
        if cut_t is None and calls:
            cut_t = clock.t
        pumping = clock.t - start_t > 5 and (cut_t is None or clock.t < cut_t + 1.2)
        if pumping:
            weight += 1.8 * 0.2
        elif cut_t is not None:
            step = (0.5 - dripped) * 0.3
            dripped += step
            weight += step
        await bench.frame(weight, flow_ml=1.8 if pumping else 0.0)
        if cut_t is not None and clock.t >= cut_t + 9:
            break
    assert cut_t is not None, "the auto-stop never cut"
    assert len(calls) == 1 and calls[0].data == {"entity_id": PLUG}

    # A basic mode brew has no command to stop the timer entity, so the
    # auto-stop ends it like a switch brew (ADR 0059, fix round 1 A7): after
    # the cut, the settled weight and the tail the brew is stored although the
    # timer entity is still on. The timer counting on is no new brew.
    await bench.hold(8, weight)
    await hass.async_block_till_done()
    assert station.brew_tracker.state == "idle"
    assert station.brews.brew_count == 1
    await put(hass, TIMER, "off")
    await bench.hold(5, weight)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1

    assert station.brew_tracker.state == "idle"
    assert station.brews.brew_count == 1
    brew = station.brews.last
    last = station.autostop.last
    assert last is not None and last["accepted"], last
    # The first shot runs on the prior model (1.0 s * flow + 0.3 g ahead).
    # The tolerance is the frame spacing (0.2 s * 1.8 g/s = 0.36 g) plus the
    # prior's miss against the real 1.2 s + 0.5 g drip (about 0.6 g): the cut
    # is expected near 35.7 g, the yield within 1.5 g (4 %) of the 38 g target.
    assert 35.0 <= last["cut_weight"] <= 36.4, last
    assert abs(brew["yield"] - 38.0) <= 1.5, (brew, last)
    assert abs(brew["yield"] - last["final_yield"]) <= 0.1, (brew, last)
    assert brew["dose"] == pytest.approx(18.0, abs=0.2)
    # The duration is the timer's: cut at about 5 s + (35.7 / 1.8) s.
    assert 20 <= brew["duration"] <= 30, brew
    # The derived flow was recorded (the sensor said mL/s).
    assert max(p[2] for p in brew["profile"]) == pytest.approx(1.8, abs=0.4)
    assert hass.states.get(PLUG).state == "off"
