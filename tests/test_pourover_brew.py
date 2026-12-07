"""Pour-over brew in the station (1.1.0, decision 0061): the chosen pour-over
recipe takes the scale's frames, the Brew switch only starts and ends the
flow, nothing is switched (machine, pump), the run is stored as a brew that
counts like an espresso, the event and the websocket carry the new fields,
the live channel carries ``live_pour``, a reload does not lose the run."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import Bench, _setup as _setup_basic, basic_clock  # noqa: E402, F401
from test_brew_switch import mock_machine, press, shown  # noqa: E402
from test_integration import OPTIONS, PLUG, PLUG_ATTRS, _setup, mock_plug  # noqa: E402
from test_recipes import _eid, _select  # noqa: E402

from homeassistant.core import HomeAssistant, callback  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: E402

from custom_components.coffee_assistant.const import (  # noqa: E402
    DOMAIN,
    EVENT_BREW_COMPLETED,
    SIGNAL_LIVE,
)
from custom_components.coffee_assistant.station import TIMER_INITIAL_WINDOW  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

BREW = "switch.microbalance_brew"
SWITCH_DOMAINS = {"switch", "number", "button", "light", "climate", "fan", "valve"}


class Pour:
    """Drives the station like a hand pour on a DiFluid-like scale: frames
    at 10 Hz, the pour-over tick (0.25 s) by hand."""

    def __init__(self, scale: Scale, clock, station) -> None:
        self.scale, self.clock, self.station = scale, clock, station
        self.w = 0.0
        self.t_pour: float | None = None
        self.next_tick = clock.t

    def frame(self, flow: float = 0.0, *, timer: int = 0) -> None:
        self.scale.emit(self.w, flow, timer)
        self.clock.t = round(self.clock.t + 0.1, 3)
        while self.clock.t >= self.next_tick:
            self.next_tick = round(self.next_tick + 0.25, 3)
            self.station._async_pour_tick(None)  # noqa: SLF001

    def hold(self, seconds: float, weight: float | None = None) -> None:
        if weight is not None:
            self.w = weight
        for _ in range(round(seconds * 10)):
            self.frame()

    def pour(self, grams: float, rate: float) -> None:
        if self.t_pour is None:
            self.t_pour = self.clock.t
            # A run starts only with the scale's timer (ADR 0065).
            if not self.station.pour.running and not self.station.pour.counting:
                # The timer start of a test is no state found at setup (D241).
                self.station._created -= TIMER_INITIAL_WINDOW + 1  # noqa: SLF001
                if self.station._timer_running:  # noqa: SLF001
                    self.scale.status(DeviceState.TIMER_READY)  # stopped before
                self.scale.status(DeviceState.TIMING)
        for _ in range(round(grams / (rate / 10))):
            self.w += rate / 10
            self.frame(rate)

    def weigh(self, dose: float = 15.0) -> None:
        self.hold(2.0, 0.0)
        for i in range(1, 11):
            self.w = dose * i / 10
            self.frame()
        self.hold(3.5)  # the espresso detection needs 3 s of a stable weight

    def one_and_done(self) -> None:
        self.weigh()
        self.pour(45, 7.5)
        self.hold(30 - (self.clock.t - self.t_pour))
        self.pour(45, 7.5)
        self.hold(60 - (self.clock.t - self.t_pour))
        self.pour(135, 9.5)
        self.hold(40)


def _collect_live(hass: HomeAssistant, entry) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    unsub = async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda msg: messages.append(msg))
    )
    entry.async_on_unload(unsub)
    return messages


def _service_calls(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Every service call from now on."""
    calls: list[tuple[str, str]] = []
    hass.bus.async_listen(
        "call_service",
        callback(lambda event: calls.append((event.data["domain"], event.data["service"]))),
    )
    return calls


async def _setup_station(
    hass: HomeAssistant, entry, recipe: str | None = "One and Done", **options
):
    """A station on the fake provider with a machine switch; the pour-over
    profile ``recipe`` is chosen (1.1.0b2: a brew profile, no recipe).
    ``options``: more entry options (Two and Done's 30 g needs a wider
    ``dose_max`` than the espresso default of 25 g, D323)."""
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    hass.config_entries.async_update_entry(
        entry, options=dict(OPTIONS, stop_switch=PLUG, **options)
    )
    await _setup(hass, entry)
    if recipe is not None:
        await _select(hass, _eid(hass, "select", "pump_profile"), recipe)
    return entry.runtime_data


def _events(hass: HomeAssistant) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    hass.bus.async_listen(EVENT_BREW_COMPLETED, callback(lambda e: events.append(dict(e.data))))
    return events


async def test_pour_over_run_is_stored_counted_and_switches_nothing(
    hass: HomeAssistant, entry, clock
) -> None:
    plug_calls = mock_plug(hass)
    station = await _setup_station(hass, entry)
    machine_on, machine_off = mock_machine(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    events = _events(hass)
    live = _collect_live(hass, entry)
    calls = _service_calls(hass)
    pump_writes = len(scale.client.written)

    pour.weigh()
    assert station.pour.state(clock.t)["phase"] == "dose"
    # The scale's timer runs along (the user starts it with the first pour).
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    pour.pour(45, 7.5)
    assert shown(hass, BREW) == "on"
    assert hass.states.get(BREW).attributes["start_source"] == "timer"
    pour.hold(30 - (clock.t - pour.t_pour))
    pour.pour(45, 7.5)
    pour.hold(60 - (clock.t - pour.t_pour))
    pour.pour(135, 9.5)
    pour.hold(40)
    scale.status(DeviceState.TIMER_PAUSE)  # the scale's timer stopped: the end
    await hass.async_block_till_done()

    assert shown(hass, BREW) == "off"
    history = station.brews
    assert history.brew_count == 1 and len(history.brews) == 1
    brew = history.brews[0]
    # 1.1.0b2: "One and Done" is a profile; ``recipe`` is the chosen recipe's
    # name (none here), ``profile_name`` the profile (``profile`` is the curve).
    assert brew["method"] == "pourover" and brew["recipe"] is None
    assert brew["profile_name"] == "One and Done"
    assert brew["dose"] == 15.0 and brew["dose_source"] == "auto"
    assert brew["yield"] == pytest.approx(225.0, abs=0.6)
    assert brew["ratio"] == pytest.approx(15.0, abs=0.05)
    assert brew["duration"] == pytest.approx(clock.t - pour.t_pour - 0.0, abs=1.0)
    assert brew["temperature"] == 93.0
    assert brew["time_window"] == {"min": 120.0, "max": 150.0}
    assert [p["target"] for p in brew["pours"]] == [45.0, 90.0, 225.0]
    assert [p["start"] for p in brew["pours"]] == [0.0, 30.0, 60.0]
    assert brew["pours"][0]["actual_start"] == 0.0
    assert brew["pours"][0]["end_weight"] == pytest.approx(45.0, abs=0.5)
    assert brew["pours"][2]["flow_mean"] == pytest.approx(9.5, abs=0.3)
    assert brew["profile"] and brew["target"] is None and brew["throttle"] is None
    # Counts like an espresso: the number of brews and the coffee used.
    assert hass.states.get(_eid(hass, "sensor", "brew_count")).state == "1"
    assert float(hass.states.get(_eid(hass, "sensor", "coffee_total")).state) == 15.0

    # The event: the existing fields and the new ones.
    assert len(events) == 1
    event = events[0]
    assert event["method"] == "pourover" and event["recipe"] is None
    assert event["profile"] == "One and Done"
    assert event["temperature"] == 93.0 and event["time_window"] == {"min": 120.0, "max": 150.0}
    assert event["pours"] == brew["pours"]
    assert event["dose"] == 15.0 and event["ratio"] == brew["ratio"]
    assert event["yield"] == brew["yield"] and event["duration"] == brew["duration"]
    assert event["updated"] is False and event["brew_id"] == brew["id"]
    for key in ("entry_id", "device_id", "start", "dose_source", "bean", "recipe_modified",
                "grind", "grind_step", "target", "target_source", "metrics", "relay_offset"):
        assert key in event, key

    # Nothing was switched, no pump, no power, no machine, no stop command.
    assert len(plug_calls) == 0 and machine_on == [] and machine_off == []
    assert [c for c in calls if c[0] in SWITCH_DOMAINS - {"switch"}] == []
    assert scale.client.written == scale.client.written[:pump_writes] + [
        w for w in scale.client.written[pump_writes:] if w == "get_status"
    ]
    assert scale.client.stopped == 0
    assert station.autostop._cut is None  # noqa: SLF001

    # Live: only live_pour (no live_start / live_points / live_end).
    kinds = {m["type"] for m in live}
    assert "live_pour" in kinds and not kinds & {"live_start", "live_points", "live_end"}
    phases = [m["phase"] for m in live if m["type"] == "live_pour"]
    assert phases[0] in ("ready", "dose") and "dose" in phases
    assert phases.index("running") > phases.index("dose") and phases[-1] == "done"
    done = [m for m in live if m["type"] == "live_pour"][-1]
    assert done["brew_id"] == brew["id"] and done["end_reason"] == "timer"


async def test_the_pour_over_flow_holds_the_machine_and_pump_logic_off(
    hass: HomeAssistant, entry, clock
) -> None:
    """With a pour-over recipe the espresso tracker sees nothing: no brew,
    no auto-stop target, no pump relay timing in the stored brew."""
    mock_plug(hass)
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    pour.pour(60, 8.0)
    assert not station.brew_tracker.active and station.brew_tracker.last_sample is None
    assert station.live_snapshot()["type"] == "live_idle"
    assert station.pour_snapshot()["phase"] == "running"
    pour.hold(5)
    await station.async_finish_pour()
    brew = station.brews.brews[0]
    assert brew["relay_offset"] is None and brew["shot_time"] is None


async def test_brew_switch_starts_and_ends_only_the_flow(
    hass: HomeAssistant, entry, clock
) -> None:
    plug_calls = mock_plug(hass)
    station = await _setup_station(hass, entry)
    machine_on, machine_off = mock_machine(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    events = _events(hass)
    pour.weigh()
    await press(hass, BREW, True)
    # The switch is on from the countdown on (D330); the brew time begins
    # with its end (D321).
    assert shown(hass, BREW) == "on"
    assert hass.states.get(BREW).attributes["start_source"] == "switch"
    state = station.pour.state(clock.t)
    assert state["dose"] == 15.0 and state["countdown"] is True and not station.pour.running
    pour.hold(5.3)
    assert station.pour.state(clock.t)["phase"] == "running"
    assert shown(hass, BREW) == "on"
    assert hass.states.get(BREW).attributes["start_source"] == "switch"
    pour.pour(45, 7.5)
    pour.hold(20)
    await press(hass, BREW, False)
    assert shown(hass, BREW) == "off"
    assert machine_on == [] and machine_off == [] and len(plug_calls) == 0
    assert len(events) == 1 and events[0]["method"] == "pourover"
    assert station.brews.brews[0]["yield"] == pytest.approx(45.0, abs=0.5)
    assert station.pour.state(clock.t)["end_reason"] == "switch"
    # Another run (the result is cleared by the start): the dose of the last
    # run is gone, so a dose is weighed again (D300: none, no run).
    pour.weigh()
    await press(hass, BREW, True)
    pour.hold(5.3)
    assert shown(hass, BREW) == "on" and station.pour.state(clock.t)["phase"] == "running"
    await press(hass, BREW, False)  # no water: not kept
    assert len(station.brews.brews) == 1 and station.brews.brew_count == 1


async def test_brew_switch_off_in_the_countdown_drops_it(
    hass: HomeAssistant, entry, clock
) -> None:
    """D330: the switch is on during the countdown; off there drops it: no
    run, nothing stored, the switch and "Prepare brew" go off."""
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    events = _events(hass)
    pour.weigh()
    await press(hass, BREW, True)
    assert shown(hass, BREW) == "on" and station.pour.state(clock.t)["countdown"] is True
    assert station.brew_ready is True
    pour.hold(2)
    await press(hass, BREW, False)
    state = station.pour.state(clock.t)
    assert shown(hass, BREW) == "off" and state["countdown"] is False
    assert state["phase"] == "dose" and not station.pour.running
    assert station.brew_ready is False
    pour.hold(6)  # the end of the old countdown passes: still no run
    assert not station.pour.running and shown(hass, BREW) == "off"
    assert events == [] and station.brews.brews == []
    # The dose stays: the next press counts down again.
    await press(hass, BREW, True)
    assert station.pour.state(clock.t)["countdown"] is True
    await press(hass, BREW, True)  # a second press changes nothing
    assert station.pour.state(clock.t)["countdown"] is True
    pour.hold(5.3)
    assert station.pour.running


async def test_brew_switch_needs_a_scale_that_delivers_weight(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    Scale(station, clock)
    with pytest.raises(HomeAssistantError):
        await station.async_start_brew()  # no frame yet
    assert not station.pour.running


async def test_finish_command_and_live_snapshot(
    hass: HomeAssistant, entry, clock, hass_ws_client
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    ws = await hass_ws_client(hass)

    async def send(i: int, payload: dict[str, Any]) -> dict[str, Any]:
        await ws.send_json({"id": i, "entry_id": entry.entry_id, **payload})
        while True:
            msg = await ws.receive_json()
            if msg.get("id") == i and msg.get("type") == "result":
                return msg

    # Not running: an error with its translation key.
    msg = await send(1, {"type": f"{DOMAIN}/pourover/finish"})
    assert msg["success"] is False and msg["error"]["code"] == "pour_not_running"

    pour.weigh()
    pour.pour(60, 8.0)
    pour.hold(10)
    # A late subscriber: idle snapshot, ready, then live_pour with the state.
    await ws.send_json({"id": 2, "type": f"{DOMAIN}/subscribe_live", "entry_id": entry.entry_id})
    assert (await ws.receive_json())["success"]
    kinds = []
    for _ in range(3):
        event = (await ws.receive_json())["event"]
        kinds.append(event["type"])
    assert kinds == ["live_idle", "live_ready", "live_pour"]
    assert event["phase"] == "running" and event["water"] == pytest.approx(60.0, abs=0.5)
    assert event["steps"][0]["state"] == "current" and event["recipe"] is None

    msg = await send(3, {"type": f"{DOMAIN}/pourover/finish"})
    assert msg["success"], msg
    brew_id = msg["result"]["brew_id"]
    assert brew_id == station.brews.brews[0]["id"]
    msg = await send(4, {"type": f"{DOMAIN}/pourover/finish"})
    assert msg["success"] is False

    # The brew list and the single brew carry the new fields.
    msg = await send(5, {"type": f"{DOMAIN}/brews"})
    brew = msg["result"]["brews"][0]
    assert brew["method"] == "pourover" and brew["temperature"] == 93.0
    assert len(brew["pours"]) == 3 and "profile" not in brew and brew["points"] > 0
    msg = await send(6, {"type": f"{DOMAIN}/brew", "brew_id": brew_id})
    assert msg["result"]["brew"]["method"] == "pourover"
    assert msg["result"]["brew"]["profile"]

    # A too short run through the command is not kept: brew_id null.
    await _select(hass, _eid(hass, "select", "pump_profile"), "Two and Done")
    pour.hold(1, 0.0)
    pour.weigh(20.0)  # in the espresso dose range (12-25 g, D323)
    await press(hass, BREW, True)
    pour.hold(5.3)
    msg = await send(7, {"type": f"{DOMAIN}/pourover/finish"})
    assert msg["success"] and msg["result"]["brew_id"] is None


async def test_choosing_a_pump_profile_clears_the_view_once(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    select = _eid(hass, "select", "pump_profile")
    await _select(hass, select, "standard")
    assert not station.pour.engaged and station.pour_snapshot() is None
    assert [m["phase"] for m in live if m["type"] == "live_pour"][-1] == "idle"
    n = len(live)
    pour.hold(2)
    assert len(live) == n  # espresso mode: nothing more from the flow


async def test_espresso_recipe_and_no_recipe_are_unchanged(
    hass: HomeAssistant, entry, clock
) -> None:
    mock_plug(hass)
    station = await _setup_station(hass, entry, recipe=None)
    scale = Scale(station, clock)
    events = _events(hass)
    scale.weigh_dose(18.0)
    scale.shot()
    await hass.async_block_till_done()
    assert not station.pour.engaged
    brew = station.brews.brews[-1]
    assert "method" not in brew and "pours" not in brew
    assert len(events) == 1 and events[0]["method"] == "espresso"
    assert events[0]["pours"] is None and events[0]["temperature"] is None
    assert events[0]["time_window"] is None


async def test_a_lost_link_mid_run_and_the_scale_back(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    scale.disconnect()
    assert shown(hass, BREW) == "on"
    for _ in range(40 * 4):  # 40 s by the tick
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["pour"] == 2 and state["signal"] is False
    scale.connect()
    pour.w += 45.0
    pour.hold(1)
    state = station.pour.state(clock.t)
    assert state["water"] == pytest.approx(90.0, abs=0.5) and state["signal"]
    assert station.brews.brew_count == 0
    await station.async_finish_pour()
    assert station.brews.brew_count == 1


async def _run_one_and_done(clock, station) -> dict[str, Any]:
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.one_and_done()
    await station.async_finish_pour()
    await station.hass.async_block_till_done()
    return station.brews.brews[-1]


async def test_a_pour_over_recipe_names_recipe_and_profile_an_espresso_recipe_next_to_it_does_not(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, recipe=None)
    recipes = station.autostop.recipes
    espresso, _ = recipes.save("Espresso A")
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    assert recipes.active is not None and not recipes.is_pour(recipes.active)
    events = _events(hass)
    brew = await _run_one_and_done(clock, station)
    # An espresso recipe is no recipe of a pour-over brew.
    assert brew["recipe"] is None and brew["profile_name"] == "One and Done"
    assert brew["recipe_id"] is None  # 1.2.0a6
    assert "recipe_modified" not in brew
    assert events[-1]["recipe"] is None and events[-1]["profile"] == "One and Done"
    # A pour-over recipe: its name, and the profile it brews with.
    saved, _ = recipes.save("Morning V60")
    assert recipes.is_pour(saved)
    recipes.select(saved["id"])
    brew = await _run_one_and_done(clock, station)
    assert brew["recipe"] == "Morning V60" and brew["profile_name"] == "One and Done"
    assert brew["recipe_id"] == saved["id"]  # 1.2.0a6: the id of the start
    assert events[-1]["recipe"] == "Morning V60" and events[-1]["profile"] == "One and Done"
    assert events[-1]["method"] == "pourover"
    assert espresso["name"] == "Espresso A"


async def test_a_reload_hands_the_run_to_the_next_instance(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    pour.hold(8)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert station.pour.running and shown(hass, BREW) == "on"
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.w = 15.0 + 45.0
    pour.hold(1)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["water"] == pytest.approx(45.0, abs=0.5)
    assert state["steps"][0]["state"] == "current"
    await station.async_finish_pour()
    brew = station.brews.brews[0]
    assert brew["recipe"] is None and brew["method"] == "pourover"
    assert station.brews.brew_count == 1


# -------------------------------------------------------------- basic mode


async def test_basic_mode_without_a_flow_sensor(hass: HomeAssistant, clock) -> None:
    """A scale of plain entities (weight only, no timer, no flow sensor): the
    flow comes from the weight, the Brew switch ends the run."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    machine_on, machine_off = mock_machine(hass)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    events = _events(hass)

    async def tick() -> None:
        station._async_pour_tick(None)  # noqa: SLF001

    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.5 * i)
    await bench.hold(3, 15.0)
    await tick()
    assert station.pour.state(clock.t)["phase"] == "dose"
    # No timer entity: only the Brew switch starts a run, with the countdown.
    await press(hass, "switch.kitchen_brew", True)
    assert station.pour.state(clock.t)["countdown"] is True
    water = 0.0
    for _ in range(28):  # 5.6 s at 7.5 g/s, a frame every 0.2 s
        water += 1.5
        await bench.frame(15.0 + water)
        await tick()
    state = station.pour.state(clock.t)
    assert state["phase"] == "running"
    assert state["flow"] == pytest.approx(7.5, abs=1.0)
    await bench.hold(5, 15.0 + water)
    await press(hass, "switch.kitchen_brew", False)
    assert len(events) == 1 and events[0]["method"] == "pourover"
    assert events[0]["yield"] == pytest.approx(42.0, abs=0.6)
    assert machine_on == [] and machine_off == []
    # An unavailable weight is no 0: the dose of the next run is not lost.
    await bench.hold(1, 0.0)
    await bench.hold(5, 15.0)
    await put_unavailable(hass)
    assert station.pour.state(clock.t)["phase"] == "dose"
    assert station.pour.state(clock.t)["dose"] == 15.0


async def put_unavailable(hass: HomeAssistant) -> None:
    hass.states.async_set(WEIGHT, "unavailable")
    await hass.async_block_till_done()
