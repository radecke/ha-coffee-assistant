"""Release run ``pourover-release`` (1.1.0, ADR 0064, ADR 0065): a source that
writes only on a change does not hold the countdown at 0 (T4-1), nothing in the
weight starts a run (timer or Brew switch only, each with the countdown),
without a dose there is no guidance, the hand choice of a bean in the pour-over
mode sets the bean only, the brew-profile select is named "Brew profile" and
keeps its entity id."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import basic_entry, set_scale_entities  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from custom_components.coffee_assistant.beans import migrate_bean_ratios  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402
from test_basic_mode import Bench, _setup as _setup_basic  # noqa: E402
from test_bean_profiles import BEAN, OLD, PROFILE, RATIO, _setup_beans  # noqa: E402
from test_brew_switch import press, shown  # noqa: E402
from test_integration import PLUG, PLUG_ATTRS, _state  # noqa: E402
from test_pourover_brew import BREW, Pour, _setup_station  # noqa: E402
from test_pourover_feedback_fix_r2 import PRESS  # noqa: E402
from test_pourover_flow import ONE, TWO, Stream  # noqa: E402
from test_recipes import _eid, _number, _select  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
HOLD = pv.COUNTDOWN_HOLD
RECIPES = [(ONE, 15.0), (TWO, 30.0)]


_ids = ["One and Done", "Two and Done"]


def _ticks(s: Stream, seconds: float, step: float = 0.1) -> None:
    """Time passes without a frame (a source that writes only on a change)."""
    for _ in range(round(seconds / step)):
        s.t = round(s.t + step, 3)
        s.session.tick(s.t)


# ------------------------------------------------------------------ T4-1


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
@pytest.mark.parametrize("frames_expected", [False, True])
def test_a_gain_before_the_timer_and_no_frame_after_starts_the_run_one_second_after_the_end(
    recipe, dose, frames_expected
) -> None:
    """Plateau, a last write 0.8 g above it, the timer starts, then only ticks
    (the entity writes nothing while the weight stands): the countdown ends
    and the excursion is judged for COUNTDOWN_HOLD s at most."""
    s = Stream(recipe)
    s.session.frames_expected = frames_expected
    s.weigh(dose)
    s.w = dose + 0.8
    s.frame()  # the last write; the source writes nothing after it
    s.session.timer(s.t, True)
    start = s.t
    _ticks(s, CD - 0.2)
    assert s.state()["countdown"] is True and s.state()["phase"] != "running"
    _ticks(s, 0.2 + HOLD - 0.3)  # inside the judging time after the end
    state = s.state()
    assert state["phase"] != "running"
    assert state["countdown"] is True and state["countdown_left"] == 0.0  # D260
    _ticks(s, 0.5)  # past end + COUNTDOWN_HOLD
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    assert s.session._run.t0 == pytest.approx(start + CD, abs=0.001)  # noqa: SLF001
    assert state["water"] == pytest.approx(0.8, abs=0.05)
    assert state["dose"] == dose and state["dose_known"] is True


def test_with_the_onset_known_the_wait_is_unchanged() -> None:
    """A frame after the end that leaves the level is still judged for its own
    COUNTDOWN_HOLD (D251/D262): the wait is not cut to the end + HOLD."""
    s = Stream(ONE)
    s.weigh()
    s.session.timer(s.t, True)
    _ticks(s, CD - 0.1)
    s.w = 15.0 + 8.0  # a rise just before the end, then it goes back
    s.frame()
    s.w = 15.0
    s.frame()
    _ticks(s, 2.0)
    state = s.state()
    assert state["phase"] == "running" and state["water"] == pytest.approx(0.0, abs=0.2)


async def test_basic_mode_entity_that_writes_on_change_does_not_hang_at_zero(
    hass: HomeAssistant, clock
) -> None:
    """The entity adapter (Basic mode) end to end: the weight is written once
    (15.8 g over the 15.0 g plateau), the timer entity goes on, nothing is
    written after it."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.5 * i)
    await bench.hold(3, 15.0)
    await bench.frame(15.8)  # the last write
    assert station.pour.state(clock.t)["dose"] == 15.0
    station.pour.timer(station._now(), True)  # noqa: SLF001 - the timer entity's start
    started = clock.t

    def quiet(seconds: float) -> None:
        for _ in range(round(seconds / 0.25)):
            clock.t = round(clock.t + 0.25, 3)
            station._async_pour_tick(None)  # noqa: SLF001

    quiet(CD - 0.5)
    assert station.pour.state(clock.t)["countdown"] is True
    quiet(HOLD + 1.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["countdown"] is False, (
        "the countdown must not stay at 0 (T4-1)"
    )
    assert clock.t - started < CD + HOLD + 1.0 + 0.5


# ------------------------------------------- No start from the weight (ADR 0065)


def _water(s: Stream, grams: float, rate: float = 22.0) -> float:
    """Water poured with neither the timer nor the switch: a quick pour (a
    bloom), then the weight stands."""
    start = s.t
    step = rate / 10
    for _ in range(round(grams / step)):
        s.w += step
        s.frame(rate)
    return start


def _knock(s: Stream, name: str) -> None:
    """The recorder's key-press sequence around a stood weight (D250)."""
    base, seq = PRESS[name]
    t_press = round(s.t + 0.5, 3)
    s.hold(0.5)
    while s.t < t_press + 3.0:
        rel = s.t - t_press
        w = base
        for r, v in seq:
            if rel >= r - 1e-9:
                w = v
        s.w = w
        s.frame()


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
@pytest.mark.parametrize("how", ["weighed", "remembered", "number"])
def test_water_without_the_timer_or_the_switch_never_starts_a_run(recipe, dose, how) -> None:
    """The dose is weighed, remembered over a tare or a number, and 33 g, a
    long pour or an untared dripper go on the scale: no run, nothing stored."""
    s = Stream(recipe, **({"dose_source": "setting"} if how == "number" else {}))
    if how == "weighed":
        s.weigh(dose)
    elif how == "remembered":
        s.weigh(dose)
        s.hold(1.0, 0.0)  # tared
        assert s.state()["dose_source"] == "remembered"
    else:
        s.hold(2.5, 0.0)
    _water(s, 33.0)
    s.hold(5.0)
    _water(s, 120.0, 8.0)
    s.hold(10.0)
    s.hold(5.0, 350.0)  # the dripper put on
    state = s.state()
    assert state["phase"] in ("ready", "dose") and state["countdown"] is False
    assert not s.session.running and s.session.take_ended() is None


@pytest.mark.parametrize("name", list(PRESS))
@pytest.mark.parametrize("how", ["weighed", "number"])
def test_the_recorder_key_presses_never_start_a_run_without_the_timer(name, how) -> None:
    """The real sequences around a key press (47/87/10 g for 0.3-0.6 s): no
    start, no water, with a dose weighed or set."""
    base, _ = PRESS[name]
    s = Stream(ONE, **({"dose_source": "setting"} if how == "number" else {}))
    if how == "weighed":
        s.weigh(base if base > 0 else 15.0)
        if base == 0.0:
            s.hold(1.0, 0.0)  # tared: the dose is remembered
    else:
        s.hold(4.0, base)
    _knock(s, name)
    assert not s.session.running and s.session.take_ended() is None
    # The same sequence with the timer in a countdown is no water either
    # (test_pourover_feedback_fix_r2); a pour after it counts exactly.
    s.session.timer(s.t, True)
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(45.0, abs=0.5)


def test_a_bloom_that_stands_is_still_the_dose_while_none_is_known() -> None:
    s = Stream(ONE)
    s.hold(2.5, 0.0)  # a zero plateau: no dose weighed
    _water(s, 26.4)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(26.4, abs=0.2)
    assert state["dose_source"] == "measured"


def test_a_few_beans_more_are_still_more_coffee_with_a_dose_known() -> None:
    s = Stream(ONE)
    s.weigh()
    _water(s, 2.5, 2.0)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(17.5, abs=0.2)


@pytest.mark.parametrize("seconds", [0.3, 0.6, 0.9])
def test_a_spike_that_goes_back_is_no_water_in_the_countdown(seconds) -> None:
    """T2-1/D250: a knock on the scale is no pour."""
    s = Stream(ONE)
    s.weigh()
    s.w = 15.0 + 40.0
    s.hold(seconds)
    s.hold(3.0, 15.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0 and not s.session.running
    s.session.timer(s.t, True)
    s.hold(0.5)
    s.w = 15.0 + 40.0
    s.hold(seconds)
    s.hold(0.2, 15.0)
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running"
    assert state["water"] == pytest.approx(45.0, abs=0.5)  # the spike is no water


def test_a_gain_that_holds_is_water_only_after_a_start() -> None:
    s = Stream(ONE)
    s.weigh()
    s.w = 15.0 + 40.0
    s.hold(1.5)  # the kettle rests on the dripper: no start without the timer
    assert s.state()["phase"] != "running"
    s = Stream(ONE)
    s.weigh()
    s.session.timer(s.t, True)
    s.w = 15.0 + 40.0
    s.hold(1.5)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(40.0, abs=0.3)


async def test_pouring_without_the_timer_in_the_station_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, "Two and Done")
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(30.0)
    pour.t_pour = clock.t  # no timer press: only water
    pour.pour(33, 22.0)
    pour.hold(8.0)
    state = station.pour.state(clock.t)
    assert state["phase"] in ("ready", "dose") and not station.pour.running
    assert state["countdown"] is False
    assert shown(hass, BREW) == "off" and station.brews.brews == []
    # The Brew switch: the countdown first, the run begins with its end (D321).
    pour.hold(2.0, 0.0)
    pour.weigh(30.0)
    await press(hass, BREW, True)
    assert shown(hass, BREW) == "on" and station.pour.state(clock.t)["countdown"] is True
    pour.pour(33, 22.0)  # a bloom in the countdown is water
    pour.hold(2.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 30.0
    assert state["water"] == pytest.approx(33.0, abs=0.4)
    assert hass.states.get(BREW).attributes["start_source"] == "switch"


async def test_pouring_without_the_switch_in_the_station_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    """No timer entity: only the Brew switch starts a run, with the countdown."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "Two and Done")
    bench = Bench(hass, clock, station)

    async def ticks(seconds: float) -> None:
        for _ in range(round(seconds / 0.25)):
            clock.t = round(clock.t + 0.25, 3)
            station._async_pour_tick(None)  # noqa: SLF001

    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(3.0 * i)
    await bench.hold(3, 30.0)
    assert station.pour.state(clock.t)["dose"] == 30.0
    for i in range(1, 12):
        await bench.frame(30.0 + 3.0 * i)  # 33 g, then the entity writes nothing
    await ticks(8.0)
    assert station.pour.state(clock.t)["phase"] == "dose" and not station.pour.running
    await bench.hold(2, 30.0)
    await press(hass, "switch.kitchen_brew", True)
    assert station.pour.state(clock.t)["countdown"] is True
    for i in range(1, 12):
        await bench.frame(30.0 + 3.0 * i)  # a bloom in the countdown
    await ticks(3.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose_known"] is True
    assert state["water"] == pytest.approx(33.0, abs=0.2)
    assert hass.states.get("switch.kitchen_brew").attributes["start_source"] == "switch"


# ------------------------------------------------ Without a dose, no guidance


def _range(recipe=ONE, **changes) -> Stream:
    return Stream(recipe, dose_source="range", **changes)


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
def test_without_a_dose_the_state_has_no_plan_and_a_hint(recipe, dose) -> None:
    s = _range(recipe)
    state = s.state()
    assert state["dose_missing"] is True and state["steps"] == [] and state["total"] is None
    assert state["dose"] is None and state["armed"] is False
    s.hold(3.0, 0.0)
    assert s.state()["dose_missing"] is True


@pytest.mark.parametrize("source", [None, "setting", "recipe"])
def test_with_a_dose_number_or_no_statement_there_is_guidance(source) -> None:
    s = Stream(ONE, **({} if source is None else {"dose_source": source}))
    state = s.state()
    assert state["dose_missing"] is False and len(state["steps"]) == 3
    assert state["total"] == 225.0


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
def test_without_a_dose_the_timer_start_has_no_countdown_and_no_run(recipe, dose) -> None:
    s = _range(recipe)
    s.hold(3.0, 0.0)
    s.session.timer(s.t, True)
    state = s.state()
    assert state["countdown"] is False and state["dose_missing"] is True
    _ticks(s, CD + 3.0)
    assert s.state()["phase"] != "running" and s.session._run is None  # noqa: SLF001
    assert s.session.take_ended() is None


def test_without_a_dose_pouring_starts_no_run_and_stores_nothing() -> None:
    s = _range()
    s.hold(3.0, 0.0)
    s.pour(45, 7.5)
    s.hold(5.0)
    assert s.state()["phase"] != "running" and s.session.take_ended() is None
    assert s.session.start_manual(s.t, s.w) is False  # the Brew switch


def test_a_weighed_dose_ends_the_hint_and_the_guidance_returns() -> None:
    s = _range()
    assert s.state()["dose_missing"] is True
    s.weigh(15.0)
    state = s.state()
    assert state["dose_missing"] is False and state["dose"] == 15.0
    assert [p["target"] for p in state["steps"]] == [45.0, 90.0, 225.0]
    s.session.timer(s.t, True)  # a countdown now
    assert s.state()["countdown"] is True


def test_a_remembered_dose_after_a_tare_is_a_dose_too() -> None:
    s = _range()
    s.weigh(15.0)
    s.hold(1.0, 0.0)
    assert s.state()["dose_missing"] is False
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


def test_a_dose_that_is_forgotten_brings_the_hint_back() -> None:
    s = _range()
    s.weigh(15.0)
    s.hold(2.5, 0.0)
    s.t += pv.DEFAULT_DOSE_MEMORY + 1
    s.hold(0.5)
    assert s.state()["dose_missing"] is True


def test_a_dose_set_while_the_countdown_runs_does_not_matter_and_one_removed_ends_it() -> None:
    s = Stream(ONE, dose_source="setting")
    s.hold(3.0, 0.0)
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True
    cfg = json.loads(json.dumps(s.session.config))
    cfg["dose_source"] = "range"
    s.session.configure(cfg)  # the dose number was cleared
    assert s.state()["countdown"] is False and not s.session.counting  # at once (T1-5)
    _ticks(s, CD + 2.0)
    assert s.session._run is None and s.state()["countdown"] is False  # noqa: SLF001


def test_the_dose_number_going_away_in_a_run_does_not_touch_the_run() -> None:
    """T1-4: the run goes on, is stored with the dose it began with, and only
    afterwards the ready view asks for a dose again."""
    s = Stream(ONE, dose_source="setting")
    s.hold(2.5, 0.0)
    s.session.timer(s.t, True)
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["dose_missing"] is False
    s.session.configure({**s.session.config, "dose_source": "range"})  # the number was cleared
    s.hold(8.0)
    state = s.state()
    assert state["phase"] == "running" and state["dose_missing"] is False
    assert state["dose"] == 15.0 and state["water"] == pytest.approx(45.0, abs=0.5)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["dose"] == 15.0 and ended["dose_known"] is False and "discard" not in ended
    assert s.state()["phase"] == "done" and s.state()["dose_missing"] is False
    s.session.reset()
    state = s.state()
    assert state["phase"] == "ready" and state["dose_missing"] is True and state["steps"] == []


async def test_the_brew_switch_without_a_dose_is_refused(hass: HomeAssistant, entry, clock) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.hold(3.0, 0.0)
    assert station.pour.state(clock.t)["dose_missing"] is True
    with pytest.raises(HomeAssistantError) as err:
        await press(hass, BREW, True)
    assert "no dose" in str(err.value)
    assert shown(hass, BREW) == "off" and not station.pour.running
    pour.pour(45, 7.5)  # and pouring starts nothing
    pour.hold(5)
    assert not station.pour.running
    assert station.brews.brews == [] and station.brews.brew_count == 0
    # A dose number set: the switch starts the countdown, then the run.
    await _number(hass, _eid(hass, "number", "dose"), 15)
    await press(hass, BREW, True)
    assert shown(hass, BREW) == "on" and station.pour.state(clock.t)["countdown"] is True
    pour.hold(CD + 0.3)
    assert station.pour.running


async def test_the_timer_start_without_a_dose_has_no_countdown_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.hold(3.0, 0.0)
    scale.status(DeviceState.TIMING)
    pour.hold(CD + 2.0)
    state = station.pour.state(clock.t)
    assert state["countdown"] is False and state["phase"] != "running"
    assert state["dose_missing"] is True and state["steps"] == []


async def test_the_timer_start_without_a_dose_has_no_countdown_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    station.pour.timer(station._now(), True)  # noqa: SLF001
    for _ in range(round((CD + 2.0) / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["countdown"] is False and state["phase"] != "running"
    assert state["dose_missing"] is True


# --------------------------------------------------------------- Bean choice


async def test_the_hand_choice_of_a_bean_in_the_pour_over_mode_sets_the_bean_only(
    hass: HomeAssistant, entry, clock
) -> None:
    beans = migrate_bean_ratios(OLD)["beans"]
    beans[0] = {**beans[0], "profile": "standard"}
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    # Espresso: unchanged, the bean sets its pump profile and its ratio.
    await _select(hass, BEAN, "Kenia")
    assert _state(hass, PROFILE) == "allonge" and _state(hass, RATIO) == "2.2"
    # A pour-over profile is the brew profile: the machine settings stay.
    await _select(hass, PROFILE, "One and Done")
    assert autostop.recipes.pour_profile_id is not None
    assert autostop.throttle.profiles.active.id == "allonge"
    before_ratio = _state(hass, RATIO)
    await _select(hass, BEAN, "Pacandé")  # its profile is Standard, its ratio 2.7
    assert _state(hass, BEAN) == "Pacandé" and autostop.active_bean_name == "Pacandé"
    assert autostop.throttle.profiles.active.id == "allonge"
    assert _state(hass, RATIO) == before_ratio
    assert _state(hass, PROFILE) == "One and Done"  # still the pour-over mode
    # Back to an espresso profile: the choice of a bean applies again.
    await _select(hass, PROFILE, "standard")
    assert autostop.recipes.pour_profile_id is None
    await _select(hass, BEAN, "Kenia")
    assert _state(hass, PROFILE) == "allonge" and _state(hass, RATIO) == "2.2"


async def test_the_service_path_of_a_bean_choice_in_the_pour_over_mode_sets_the_bean_only(
    hass: HomeAssistant, entry, clock
) -> None:
    """T1-6: ``add_bean`` activates the new bean through the same place as the
    hand choice; with a pour-over profile chosen the machine settings stay."""
    beans = migrate_bean_ratios(OLD)["beans"]
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Kenia")
    await _select(hass, PROFILE, "One and Done")
    assert autostop.recipes.pour_profile_id is not None
    before = (autostop.throttle.profiles.active.id, _state(hass, RATIO))
    resp = await hass.services.async_call(
        "coffee_assistant", "add_bean",
        {"name": "Guji", "ratio": 2.4, "profile": "allonge"},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    assert resp["active"] is True and autostop.active_bean_name == "Guji"
    assert (autostop.throttle.profiles.active.id, _state(hass, RATIO)) == before
    assert _state(hass, PROFILE) == "One and Done"
    # Espresso again: the same service takes over the bean's profile and ratio.
    await _select(hass, PROFILE, "standard")
    resp = await hass.services.async_call(
        "coffee_assistant", "add_bean",
        {"name": "Sidamo", "ratio": 2.1, "profile": "allonge"},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    assert autostop.active_bean_name == "Sidamo"
    assert autostop.throttle.profiles.active.id == "allonge" and _state(hass, RATIO) == "2.1"


# ---------------------------------------------------------- Select name


async def test_the_brew_profile_select_is_named_brew_profile_with_the_old_ids(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_station(hass, entry, None)
    registry = er.async_get(hass)
    item = next(e for e in registry.entities.values() if e.unique_id.endswith("_pump_profile"))
    assert item.entity_id == "select.microbalance_pump_profile"  # a new install keeps the id
    assert item.unique_id == f"{entry.entry_id}_pump_profile"
    assert hass.states.get(item.entity_id).name == "Microbalance Brew profile" or (
        hass.states.get(item.entity_id).attributes["friendly_name"].endswith("Brew profile")
    )


def test_the_select_name_is_in_all_translation_files_with_the_same_keys() -> None:
    root = Path(__file__).parents[1] / "custom_components" / "coffee_assistant"

    def keys(node, prefix=""):
        out = set()
        for k, v in node.items():
            out |= keys(v, f"{prefix}{k}.") if isinstance(v, dict) else {f"{prefix}{k}"}
        return out

    files = {n: json.loads((root / n).read_text()) for n in ("strings.json", "translations/en.json", "translations/de.json")}
    assert files["strings.json"]["entity"]["select"]["pump_profile"]["name"] == "Brew profile"
    assert files["translations/en.json"]["entity"]["select"]["pump_profile"]["name"] == "Brew profile"
    assert files["translations/de.json"]["entity"]["select"]["pump_profile"]["name"] == "Brühprofil"
    assert keys(files["strings.json"]) == keys(files["translations/en.json"]) == keys(files["translations/de.json"])


# ------------------------------ The dose number with the timer or the switch


def _set_stream(recipe=TWO, source="setting") -> Stream:
    s = Stream(recipe, dose_source=source)
    s.hold(2.5, 0.0)
    return s


@pytest.mark.parametrize("source", ["setting", "recipe"])
@pytest.mark.parametrize("start", ["timer", "switch"])
def test_a_bloom_in_the_countdown_is_water_and_the_dose_is_the_number(source, start) -> None:
    s = _set_stream(source=source)
    assert s.state()["dose"] is None and s.state()["dose_missing"] is False
    if start == "timer":
        s.session.timer(s.t, True)
    else:
        assert s.session.start_manual(s.t, s.w)
    begin = _water(s, 33.0)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running" and s.session.start_source == start
    assert s.session._run.t0 == pytest.approx(begin, abs=0.15)  # noqa: SLF001
    assert state["dose"] == 30.0 and state["dose_known"] is False  # the number, not the bloom
    assert state["water"] == pytest.approx(33.0, abs=0.3)
    assert state["steps"][0]["target"] == 90.0


def test_without_a_dose_number_the_stand_rule_is_the_dose() -> None:
    s = _set_stream(ONE, source="range")
    assert s.state()["dose_missing"] is True
    _water(s, 26.4)
    s.hold(2.0)
    assert s.state()["phase"] == "dose" and s.state()["dose"] == pytest.approx(26.4, abs=0.2)


async def test_the_dose_number_in_the_station_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, "Two and Done")
    await _number(hass, _eid(hass, "number", "dose"), 20)
    pour = Pour(Scale(station, clock), clock, station)
    pour.hold(3.0, 0.0)
    pour.t_pour = clock.t  # water without the timer: nothing
    pour.pour(22, 22.0)
    pour.hold(8.0)
    assert not station.pour.running
    pour.hold(2.0, -160.0)  # the dripper lifted: nothing is remembered
    pour.hold(3.0, 0.0)
    await press(hass, BREW, True)
    start = clock.t
    pour.pour(22, 22.0)
    pour.hold(2.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 20.0
    assert station.pour._run.t0 == pytest.approx(start, abs=0.2)  # noqa: SLF001
    assert state["water"] == pytest.approx(22.0, abs=0.4)


async def test_the_dose_number_in_the_station_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "Two and Done")
    await _number(hass, _eid(hass, "number", "dose"), 20)
    bench = Bench(hass, clock, station)
    await bench.hold(3, 0.0)
    await press(hass, "switch.kitchen_brew", True)
    start = clock.t
    for i in range(1, 12):
        await bench.frame(2.0 * i)  # 22 g, then the entity writes nothing
    for _ in range(round(3.0 / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 20.0
    assert station.pour._run.t0 == pytest.approx(start, abs=0.5)  # noqa: SLF001
    assert state["water"] == pytest.approx(22.0, abs=0.3)


def test_an_untared_dripper_put_on_after_the_start_is_water() -> None:
    """A gain of 3 g or more that holds after the start is the first pour,
    whatever is put on the scale; before the start nothing counts."""
    s = _set_stream(ONE)
    s.hold(1.5, 350.0)
    assert not s.session.running
    s.hold(3.0, 0.0)
    s.session.timer(s.t, True)
    s.hold(1.5, 350.0)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(350.0, abs=0.5)


# -------------------------------- D322: the remembered dose follows the lookback option


def test_the_remembered_dose_expires_by_the_configured_memory_alone() -> None:
    """Two values in the config: the period is ``dose_memory`` s, not a
    constant; a dose that stands on the scale is measured and needs none."""
    for memory, kept, gone in ((1800.0, 1700.0, 1900.0), (120.0, 100.0, 140.0)):
        s = Stream(dose_memory=memory)
        s.weigh()
        s.hold(2.5, 0.0)  # tared: remembered from here on
        mark = s.t
        s.t = mark + kept
        s.hold(0.5)
        assert s.state()["dose"] == 15.0 and s.state()["dose_source"] == "remembered"
        s.t = mark + gone
        s.hold(0.5)
        assert s.state()["dose"] is None and s.state()["phase"] == "ready"
    # A tick alone (a source that writes on change) forgets it too.
    s = Stream(dose_memory=120.0)
    s.weigh()
    s.hold(2.5, 0.0)
    _ticks(s, 125.0, step=5.0)
    assert s.state()["dose"] is None
    # Still forgotten by the other rules: the dripper lifted, a recipe change.
    s = Stream(dose_memory=1800.0)
    s.weigh()
    s.hold(2.5, 0.0)
    s.hold(1.0, -160.0)
    assert s.state()["dose"] is None


async def test_the_station_hands_the_lookback_option_to_the_pour_session_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    assert station.pour_config()["dose_memory"] == 30.0 * 60  # the espresso default
    assert station.pour.config["dose_memory"] == 30.0 * 60
    pour.weigh()
    pour.hold(2.5, 0.0)
    clock.t += 25 * 60
    pour.hold(0.5)
    assert station.pour.state(clock.t)["dose"] == 15.0  # 25 min: still remembered
    clock.t += 6 * 60
    pour.hold(0.5)
    assert station.pour.state(clock.t)["dose"] is None  # 31 min: gone
    # An option changed at run time applies to the next frames, no reload.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "dose_lookback_minutes": 5.0}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is station
    assert station.pour.config["dose_memory"] == 5.0 * 60
    pour.weigh()
    pour.hold(2.5, 0.0)
    clock.t += 4 * 60
    pour.hold(0.5)
    assert station.pour.state(clock.t)["dose"] == 15.0
    clock.t += 2 * 60
    pour.hold(0.5)
    assert station.pour.state(clock.t)["dose"] is None


async def test_the_station_hands_the_lookback_option_to_the_pour_session_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    assert station.pour.config["dose_memory"] == 30.0 * 60
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "dose_lookback_minutes": 5.0}
    )
    await hass.async_block_till_done()
    assert station.pour.config["dose_memory"] == 5.0 * 60
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.5 * i)
    await bench.hold(3, 15.0)
    await bench.hold(2.5, 0.0)  # tared
    assert station.pour.state(clock.t)["dose"] == 15.0
    for _ in range(round(4 * 60 / 0.25)):  # 4 min: kept
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    assert station.pour.state(clock.t)["dose"] == 15.0
    for _ in range(round(2 * 60 / 0.25)):  # 6 min: gone, by the tick alone
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    assert station.pour.state(clock.t)["dose"] is None
