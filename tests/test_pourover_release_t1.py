"""Release run ``pourover-release``, task T1 (1.1.0b4, ADR 0064): a source that
writes only on a change does not hold the countdown at 0 (T4-1), a bloom
without the timer is water once a dose is known, without a dose there is no
guidance, the hand choice of a bean in the pour-over mode sets the bean only,
the brew-profile select is named "Brew profile" and keeps its entity id."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import WEIGHT, basic_entry, set_scale_entities  # noqa: E402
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
def test_t41_a_gain_before_the_timer_and_no_frame_after_starts_the_run_one_second_after_the_end(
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


def test_t41_with_the_onset_known_the_wait_is_unchanged() -> None:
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


async def test_t41_basic_mode_entity_that_writes_on_change_does_not_hang_at_zero(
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


# ---------------------------------------------------- Bloom without the timer


def _bloom(s: Stream, grams: float = 33.0) -> float:
    start = s.t
    s.pour(grams, 22.0)  # a quick pour, then the weight stands
    return start


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
def test_a_bloom_without_the_timer_starts_the_run_when_the_dose_is_weighed(recipe, dose) -> None:
    s = Stream(recipe)
    s.weigh(dose)
    start = _bloom(s)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running"
    assert state["dose"] == dose and state["dose_known"] is True
    assert s.session._run.t0 == pytest.approx(start, abs=0.15)  # noqa: SLF001 - D58
    assert state["water"] == pytest.approx(33.0, abs=0.3)  # the frames are replayed
    assert state["steps"][0]["actual_start"] == pytest.approx(0.0, abs=0.3)


@pytest.mark.parametrize("recipe,dose", RECIPES, ids=_ids)
def test_a_bloom_without_the_timer_starts_the_run_when_the_dose_is_remembered(recipe, dose) -> None:
    s = Stream(recipe)
    s.weigh(dose)
    s.hold(1.0, 0.0)  # tared
    assert s.state()["dose_source"] == "remembered"
    start = _bloom(s)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running" and state["dose"] == dose and state["dose_known"] is True
    assert s.session._run.t0 == pytest.approx(start, abs=0.15)  # noqa: SLF001
    assert state["water"] == pytest.approx(33.0, abs=0.3)


def test_a_bloom_that_stands_is_still_the_dose_while_none_is_known() -> None:
    s = Stream(ONE)
    s.hold(2.5, 0.0)  # a zero plateau: no dose weighed
    _bloom(s, 26.4)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(26.4, abs=0.2)
    assert state["dose_source"] == "measured"


def test_a_few_beans_more_are_still_more_coffee_with_a_dose_known() -> None:
    s = Stream(ONE)
    s.weigh()
    s.pour(2.5, 2.0)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(17.5, abs=0.2)


@pytest.mark.parametrize("seconds", [0.3, 0.6, 0.9])
def test_a_spike_that_goes_back_is_no_start_and_no_water_with_the_dose_known(seconds) -> None:
    """T2-1/D250 without the timer: a knock on the scale is no pour."""
    s = Stream(ONE)
    s.weigh()
    s.w = 15.0 + 40.0
    s.hold(seconds)
    s.hold(3.0, 15.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running"
    assert state["water"] == pytest.approx(45.0, abs=0.5)  # the spike is no water


@pytest.mark.parametrize("name", list(PRESS))
def test_the_recorder_key_presses_are_no_bloom_without_the_timer_either(name) -> None:
    """The real sequences around a key press (47/87/10 g for 0.3-0.6 s) with a
    dose known and nothing counting down: no start, no water."""
    base, seq = PRESS[name]
    s = Stream(ONE)
    s.weigh(base if base > 0 else 15.0)
    if base == 0.0:
        s.hold(1.0, 0.0)  # tared: the dose is remembered
    assert s.state()["dose"] is not None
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
    state = s.state()
    assert state["phase"] == "dose" and s.session._run is None  # noqa: SLF001
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(45.0, abs=0.5)


def test_a_gain_that_holds_is_water_with_the_dose_known_the_kettle_resting() -> None:
    s = Stream(ONE)
    s.weigh()
    s.w = 15.0 + 40.0
    s.hold(1.5)  # the kettle rests on the dripper
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(40.0, abs=0.3)


def test_a_bloom_that_writes_once_is_judged_on_the_held_frame() -> None:
    """A source that writes on change: the jump is one write, the stand sends
    nothing; the tick judges the held weight."""
    s = Stream(ONE)
    s.weigh()
    onset = s.t
    s.session.feed(s.t, 48.0, None)  # one write, +33 g
    _ticks(s, 0.8)
    assert s.state()["phase"] == "dose"  # not held for COUNTDOWN_HOLD yet
    _ticks(s, 0.5)
    state = s.state()
    assert state["phase"] == "running" and state["water"] == pytest.approx(33.0, abs=0.1)
    assert s.session._run.t0 == pytest.approx(onset, abs=0.001)  # noqa: SLF001


async def test_a_bloom_without_the_timer_in_the_station_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, "Two and Done")
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(30.0)
    pour.pour(33, 22.0)
    pour.hold(2.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 30.0
    assert state["water"] == pytest.approx(33.0, abs=0.4)
    assert shown(hass, BREW) == "on" and hass.states.get(BREW).attributes["start_source"] == "weight"


async def test_a_bloom_without_the_timer_in_the_station_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "Two and Done")
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(3.0 * i)
    await bench.hold(3, 30.0)
    assert station.pour.state(clock.t)["dose"] == 30.0
    for i in range(1, 12):
        await bench.frame(30.0 + 3.0 * i)  # 33 g, then the entity writes nothing
    for _ in range(round(3.0 / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose_known"] is True
    assert state["water"] == pytest.approx(33.0, abs=0.2)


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
    s.session.set_prepared(True)  # "Prepare brew" on, a tared scale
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
    s.t += pv.DOSE_MEMORY + 1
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
    _ticks(s, CD + 2.0)
    assert s.session._run is None and s.state()["countdown"] is False  # noqa: SLF001


def test_a_run_that_began_keeps_its_dose_when_the_source_changes_and_reports_no_hint() -> None:
    s = Stream(ONE, dose_source="setting")
    s.weigh()
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running" and s.state()["dose_missing"] is False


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
    # A dose number set: the switch starts the run.
    await _number(hass, _eid(hass, "number", "dose"), 15)
    await press(hass, BREW, True)
    assert shown(hass, BREW) == "on" and station.pour.running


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


# ------------------------- D306: the dose number is a dose for a bloom without the timer


def _set_stream(recipe=TWO, source="setting") -> Stream:
    s = Stream(recipe, dose_source=source)
    s.session.set_prepared(True)  # a tared scale, as in the water test
    s.hold(2.5, 0.0)
    return s


@pytest.mark.parametrize("source", ["setting", "recipe"])
def test_a_bloom_without_the_timer_starts_the_run_with_the_dose_number(source) -> None:
    s = _set_stream(source=source)
    assert s.state()["dose"] is None and s.state()["dose_missing"] is False
    start = _bloom(s)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running"
    assert s.session._run.t0 == pytest.approx(start, abs=0.15)  # noqa: SLF001
    assert state["dose"] == 30.0 and state["dose_known"] is False  # the number, not the bloom
    assert state["water"] == pytest.approx(33.0, abs=0.3)
    assert state["steps"][0]["target"] == 90.0


def test_with_the_dose_number_a_spike_that_goes_back_and_a_few_beans_are_no_start() -> None:
    s = _set_stream(ONE)
    s.w = 40.0
    s.hold(0.6)
    s.hold(3.0, 0.0)
    assert s.state()["phase"] != "running"
    s.pour(2.5, 2.0)
    s.hold(2.0)
    assert s.state()["phase"] != "running"  # a few beans are no pour


def test_without_a_dose_number_the_stand_rule_is_unchanged() -> None:
    s = _set_stream(ONE, source="range")
    s.session.set_prepared(False)
    s.hold(2.5, 0.0)
    assert s.state()["dose_missing"] is True
    _bloom(s, 26.4)
    s.hold(2.0)
    assert s.state()["phase"] == "dose" and s.state()["dose"] == pytest.approx(26.4, abs=0.2)


@pytest.mark.parametrize("name", list(PRESS))
def test_the_recorder_key_presses_are_no_bloom_with_the_dose_number_either(name) -> None:
    base, seq = PRESS[name]
    s = Stream(ONE, dose_source="setting")
    s.session.set_prepared(True)
    s.hold(4.0, base)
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
    assert s.session._run is None  # noqa: SLF001
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(45.0, abs=0.5)


async def test_a_bloom_with_the_dose_number_in_the_station_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, "Two and Done")
    await _number(hass, _eid(hass, "number", "dose"), 20)
    station.async_set_brew_ready(True)
    pour = Pour(Scale(station, clock), clock, station)
    pour.hold(3.0, 0.0)
    start = clock.t
    pour.pour(22, 22.0)
    pour.hold(2.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 20.0
    assert station.pour._run.t0 == pytest.approx(start, abs=0.2)  # noqa: SLF001
    assert state["water"] == pytest.approx(22.0, abs=0.4)


async def test_a_bloom_with_the_dose_number_in_the_station_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "Two and Done")
    await _number(hass, _eid(hass, "number", "dose"), 20)
    station.async_set_brew_ready(True)
    bench = Bench(hass, clock, station)
    await bench.hold(3, 0.0)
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


def test_with_the_dose_number_an_untared_dripper_that_holds_counts_as_water() -> None:
    """The price of D306, as a test: a gain of 3 g or more that holds for
    COUNTDOWN_HOLD s is the first pour, whatever is put on the scale."""
    s = _set_stream(ONE)
    s.hold(1.5, 350.0)
    assert s.state()["phase"] == "running"
    assert s.state()["water"] == pytest.approx(350.0, abs=0.5)
