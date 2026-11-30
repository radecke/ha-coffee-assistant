"""Pour-over countdown (1.1.0b3, decision 0063, D201 reading B): starting the
scale's timer before the first pour gives COUNTDOWN_SECONDS to get ready. The
brew time begins with the end of the countdown, also without water (the first
pour is then behind its start); a pour in the countdown ends it and its start
is t0. Stopping or resetting the timer ends it (like a stop before the first
pour, D11). A reload keeps it and does not start it again.

First the pure session (two profiles), then the station with the live channel
and a reload."""

from __future__ import annotations

import copy
import json

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv
from custom_components.coffee_assistant.station import TIMER_INITIAL_WINDOW
from scale_sim import DeviceState, Scale  # noqa: E402
from test_pourover_brew import Pour, _collect_live, _setup_station as _setup_fresh  # noqa: E402
from test_recipes import _eid, _number  # noqa: E402
from test_pourover_flow import ONE, TWO, Stream, config, wide  # noqa: E402

CD = pv.COUNTDOWN_SECONDS


async def _setup_station(hass, entry, recipe="One and Done"):
    """A station that has been set up a while: its first timer state is the
    user's start, not the state found at setup (D241)."""
    station = await _setup_fresh(hass, entry, recipe)
    station._created -= TIMER_INITIAL_WINDOW + 1  # noqa: SLF001
    return station


def _countdown(state: dict) -> tuple[bool, float | None, float | None]:
    return state["countdown"], state["countdown_left"], state["countdown_total"]


# ------------------------------------------------------------ the session


def test_the_constant_is_five_seconds() -> None:
    assert CD == 5.0


@pytest.mark.parametrize("recipe", [ONE, TWO])
@pytest.mark.parametrize("weighed", [True, False])
def test_the_timer_start_begins_the_countdown_and_the_run_begins_when_it_is_over(recipe, weighed) -> None:
    """Both phases before the first pour (ready: nothing weighed, dose: a dose
    on the scale). D201: the brew time begins with the end of the countdown,
    with no water: running, elapsed from 0, the first pour is due."""
    s = Stream(recipe, doses=wide())  # Two and Done's 30 g: a wider espresso range
    if weighed:
        s.weigh(recipe["dose"])
    else:
        s.hold(3.0, 0.0)
    before = s.state()
    assert before["phase"] == ("dose" if weighed else "ready")
    assert _countdown(before) == (False, None, None)
    s.session.timer(s.t, True)
    started = s.t
    assert _countdown(s.state()) == (True, CD, CD)
    s.hold(2.0)
    state = s.state()
    assert state["countdown"] is True and state["countdown_left"] == pytest.approx(3.0, abs=0.15)
    assert state["phase"] == before["phase"] and "elapsed" not in state
    s.hold(3.0 + 0.5)
    state = s.state()
    assert _countdown(state) == (False, None, None)
    assert state["phase"] == "running" and state["pour"] == 1 and state["water"] == 0.0
    assert s.session._run.t0 == pytest.approx(started + CD, abs=0.001)  # noqa: SLF001
    assert state["elapsed"] == pytest.approx(s.t - started - CD, abs=0.05)
    assert state["steps"][0]["state"] == "current" and state["steps"][0]["actual_start"] is None
    assert state["dose_known"] is weighed


def test_pouring_in_the_countdown_ends_it_at_once_and_loses_nothing() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(1.0)
    assert s.state()["countdown"] is True
    s.pour(25, 7.5)  # recognised ~2.5 s after the first rise (t0 is the first rise)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    assert state["countdown_left"] is None and state["countdown_total"] is None
    assert state["water"] == pytest.approx(25.0, abs=0.3)
    assert s.session._run.t0 == pytest.approx(s.t_pour, abs=0.35)  # noqa: SLF001
    assert state["elapsed"] == pytest.approx(s.t - s.t_pour, abs=0.35)
    first = state["profile"] if "profile" in state else s.session.profile_points()
    assert first and first[0][0] <= 0.5  # the curve starts at t0


def test_the_switch_while_the_timer_counts_down_changes_nothing() -> None:
    """D321: the switch starts the countdown, never a second one or an
    immediate run; one that already counts goes on."""
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(2.0)
    left = s.state()["countdown_left"]
    assert s.session.start_manual(s.t, s.w)
    state = s.state()
    assert state["phase"] == "dose" and state["countdown"] is True
    assert state["countdown_left"] == left and s.session.start_source == "timer"


def test_the_switch_starts_the_countdown_and_the_run_begins_with_its_end() -> None:
    s = Stream()
    s.weigh()
    assert s.session.start_manual(s.t, s.w)
    assert _countdown(s.state()) == (True, CD, CD) and s.session.start_source == "switch"
    s.hold(CD + 0.3)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    assert state["elapsed"] == pytest.approx(0.3, abs=0.2) and state["water"] == 0.0
    assert s.session.start_source == "switch"


def test_cancelling_the_countdown_drops_it_whoever_started_it() -> None:
    for start in ("switch", "timer"):
        s = Stream()
        s.weigh()
        if start == "switch":
            s.session.start_manual(s.t, s.w)
        else:
            s.session.timer(s.t, True)
        s.hold(2.0)
        assert s.session.counting and s.session.cancel_countdown()
        assert s.session.start_source is None and not s.session.cancel_countdown()
        s.hold(CD + 1)
        assert s.state()["phase"] == "dose" and not s.session.running


def test_the_timer_stopping_or_resetting_leaves_the_switchs_countdown() -> None:
    """The switch's countdown is the switch's: only the switch ends it."""
    s = Stream()
    s.weigh()
    s.session.start_manual(s.t, s.w)
    s.session.timer(s.t, False, reset=True)
    s.hold(CD + 0.3)
    assert s.state()["phase"] == "running" and s.session.start_source == "switch"


def test_a_countdown_that_holds_a_rise_starts_the_run_with_the_source_that_began_it() -> None:
    for start in ("switch", "timer"):
        s = Stream()
        s.weigh()
        if start == "switch":
            s.session.start_manual(s.t, s.w)
        else:
            s.session.timer(s.t, True)
        s.pour(20, 7.0)  # water before the countdown ends (D230)
        assert s.session.running and s.session.start_source == start
        assert s.state()["water"] == pytest.approx(20.0, abs=0.5)


def test_without_the_dose_the_switch_starts_no_countdown_and_losing_it_drops_it() -> None:
    s = Stream(dose_source="range")
    assert s.session.start_manual(s.t, 0.0) is False and not s.session.counting
    s = Stream(dose_source="setting")
    assert s.session.start_manual(s.t, 0.0) is True and s.session.counting
    # T1-5: the dose number goes away: the countdown is dropped at once, not
    # at the next tick.
    s.session.configure({**config(dose_source="range")})
    assert not s.session.counting and s.state()["countdown"] is False
    assert s.state()["dose_missing"] is True


@pytest.mark.parametrize("reset", [False, True])
def test_stopping_or_resetting_the_timer_ends_the_countdown(reset) -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(2.0)
    assert s.state()["countdown"] is True
    s.session.timer(s.t, False, reset)
    state = s.state()
    assert _countdown(state) == (False, None, None) and state["phase"] == "dose"
    # A new start counts again from 5 s.
    s.hold(1.0)
    s.session.timer(s.t, True)
    assert _countdown(s.state()) == (True, CD, CD)


def test_a_repeated_start_does_not_restart_the_countdown_and_none_runs_elsewhere() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(3.0)
    s.session.timer(s.t, True)  # the same state again
    assert s.state()["countdown_left"] == pytest.approx(2.0, abs=0.15)
    # A running pour: a timer start counts nothing.
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.session.timer(s.t, True)
    assert s.state()["phase"] == "running" and s.state()["countdown"] is False
    # A result that the hand ended ("Done"): the timer's next start is a new
    # start with the countdown (D383; only a stop by the timer can be continued).
    s.hold(6)
    s.session.finish(s.t)
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    assert s.state()["phase"] in ("ready", "dose") and s.state()["countdown"] is True
    # No recipe chosen: nothing to follow, nothing to count.
    idle = pv.PourSession()
    idle.timer(1000.0, True)
    assert idle.state(1000.0) == {"phase": "idle"}
    idle.configure(copy.deepcopy(ONE))
    assert idle.state(1001.0)["countdown"] is False


def test_unchoosing_the_recipe_drops_the_countdown() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.session.configure(None)
    s.session.configure(copy.deepcopy(ONE))
    assert s.state()["countdown"] is False


def test_another_recipe_during_the_countdown_keeps_it() -> None:
    s = Stream()
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0)
    s.session.configure(copy.deepcopy(TWO))
    assert s.state()["countdown"] is True


# ----------------------------------------------- the countdown and a reload


def test_the_countdown_survives_a_reload_and_is_not_started_again() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(2.0)
    data = json.loads(json.dumps(s.session.export(s.t)))  # JSON-safe
    assert set(data) == {"wait"}
    other = pv.PourSession()
    assert other.restore(data, s.t + 1.0)  # the reload took a second
    other.configure(copy.deepcopy(ONE))
    state = other.state(s.t + 1.0)
    assert state["countdown"] is True and state["countdown_left"] == pytest.approx(2.0, abs=0.15)
    # The source reports the running timer again: no new countdown.
    other.timer(s.t + 1.5, True)
    assert other.state(s.t + 1.5)["countdown_left"] == pytest.approx(1.5, abs=0.15)
    other.tick(s.t + 3.5)
    assert other.state(s.t + 3.5)["countdown"] is False


def test_a_countdown_over_during_the_reload_starts_its_run_at_its_end() -> None:
    """D201: the brew time began at the end of the countdown, reload or not."""
    s = Stream()
    s.weigh()
    started = s.t
    s.session.timer(s.t, True)
    s.hold(1.0)
    data = s.session.export(s.t)
    other = pv.PourSession()
    assert other.restore(data, s.t + 8.0)
    other.configure(copy.deepcopy(ONE))
    other.tick(s.t + 8.0)
    state = other.state(s.t + 8.0)
    assert state["phase"] == "running" and state["countdown"] is False
    assert other._run.t0 == pytest.approx(started + CD, abs=0.001)  # noqa: SLF001
    assert state["elapsed"] == pytest.approx(s.t + 8.0 - started - CD, abs=0.01)
    other.timer(s.t + 8.2, True)  # the running timer is reported again after the reload
    assert other.state(s.t + 8.2)["phase"] == "running"
    # Stopped without a pour: nothing is kept, no notice.
    other.timer(s.t + 9.0, False)
    ended = other.take_ended()
    assert ended["discard"] and other.state(s.t + 9.0)["discarded"] is None
    assert other.state(s.t + 9.0)["phase"] in ("ready", "dose")
    other.timer(s.t + 30.0, True)  # a later start: a new countdown
    assert other.state(s.t + 30.0)["countdown"] is True


def test_the_run_after_the_countdown_is_handed_over_as_a_run() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 2.0)
    data = s.session.export(s.t)
    assert "config" in data  # the run began with the countdown's end: it is handed over as a run
    other = pv.PourSession()
    assert other.restore(data, s.t + 1.0)
    other.timer(s.t + 1.2, True)
    state = other.state(s.t + 1.2)
    assert state["countdown"] is False and state["phase"] == "running"
    assert state["elapsed"] == pytest.approx(s.state()["elapsed"] + 1.2, abs=0.05)


def test_nothing_to_hand_over_without_a_timer_or_countdown() -> None:
    s = Stream()
    s.weigh()
    assert s.session.export(s.t) is None
    s.session.timer(s.t, True)
    s.session.timer(s.t, False)
    assert s.session.export(s.t) is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d, t: d["wait"].update(exported=t - 3600.0),  # a stale memory (> TIMER_MEMORY)
        lambda d, t: d["wait"].update(exported=t + 100.0),  # from the future
        lambda d, t: d["wait"].update(exported="x"),
        lambda d, t: d["wait"].update(countdown=t - 100.0),  # not within the countdown span
        lambda d, t: d["wait"].pop("timer_on"),
        lambda d, t: d.update(wait=None),
        lambda d, t: d.update(wait=[1]),
    ],
)
def test_a_damaged_or_stale_wait_is_dropped_whatever_is_wrong(mutate) -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    data = copy.deepcopy(s.session.export(s.t))
    mutate(data, s.t)
    other = pv.PourSession()
    assert other.restore(data, s.t + 1.0) is False
    other.configure(copy.deepcopy(ONE))
    state = other.state(s.t + 1.0)
    assert state["countdown"] is False
    other.timer(s.t + 1.0, True)  # nothing was taken over: it counts as a start
    assert other.state(s.t + 1.0)["countdown"] is True


def test_a_running_pour_still_hands_over_like_before() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.pour(45, 7.5)
    data = s.session.export(s.t)
    assert "config" in data and "wait" not in data
    other = pv.PourSession()
    assert other.restore(data, s.t + 1)
    state = other.state(s.t + 1)
    assert state["phase"] == "running" and state["countdown"] is False


# ----------------------------------------------------------- the station


def _pour_msgs(live: list[dict]) -> list[dict]:
    return [m for m in live if m["type"] == "live_pour"]


async def test_today_the_timer_start_only_arms_the_ready_view_no_run_no_clock(
    hass: HomeAssistant, entry, clock
) -> None:
    """The finding behind the countdown (D200): the timer start arms "Prepare
    brew" and the card shows the pour-over view at once; no run, no clock, and
    the first rise starts the run. The countdown now rides on that message."""
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "dose"), 15)  # D300: a dose to guide by
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.hold(2, 0.0)
    seen = len(live)
    scale.status(DeviceState.TIMING)
    assert station.brew_ready is True and station.pour._run is None  # noqa: SLF001
    sent = live[seen:]
    assert [m["type"] for m in sent] == ["live_ready", "live_pour"]
    ready = sent[1]
    assert ready["phase"] == "ready" and "elapsed" not in ready
    assert ready["countdown"] is True and ready["countdown_total"] == CD
    assert ready["countdown_left"] == pytest.approx(CD, abs=0.3)


async def test_the_countdown_counts_down_on_the_live_channel_and_ends(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "dose"), 15)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.hold(2, 0.0)
    seen = len(live)
    scale.status(DeviceState.TIMING)
    pour.hold(CD + 1.0)
    msgs = _pour_msgs(live[seen:])
    lefts = [m["countdown_left"] for m in msgs if m["countdown"]]
    assert lefts[0] > lefts[-1] > 0 and lefts == sorted(lefts, reverse=True)
    assert lefts[0] == pytest.approx(CD, abs=0.3) and lefts[-1] < 0.5
    last = msgs[-1]
    assert last["countdown"] is False and last["countdown_left"] is None
    assert last["phase"] == "running" and last["water"] == 0.0 and last["elapsed"] <= 1.1
    assert station.pour.state(clock.t)["countdown"] is False


async def test_pouring_in_the_countdown_starts_the_run_and_ends_it(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(1.0)
    pour.pour(30, 7.5)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["countdown"] is False
    assert state["water"] == pytest.approx(30.0, abs=0.5)
    assert station.pour._run.t0 == pytest.approx(pour.t_pour, abs=0.35)  # noqa: SLF001
    last = _pour_msgs(live)[-1]
    assert last["phase"] == "running" and last["countdown"] is False


@pytest.mark.parametrize("stop", [DeviceState.TIMER_PAUSE, DeviceState.TIMER_READY])
async def test_stopping_or_resetting_the_timer_in_the_countdown_disarms_and_ends_it(
    hass: HomeAssistant, entry, clock, stop: int
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(2.0)
    assert station.pour.state(clock.t)["countdown"] is True
    scale.status(stop)
    assert station.brew_ready is False  # like a stop before the first pour (D11)
    state = station.pour.state(clock.t)
    assert state["countdown"] is False and state["phase"] == "dose"
    assert _pour_msgs(live)[-1]["countdown"] is False
    assert [m for m in live if m["type"] == "live_ready"][-1]["ready"] is False
    pour.hold(CD)  # nothing comes back by itself
    assert station.pour.state(clock.t)["countdown"] is False


async def test_a_reload_in_the_countdown_keeps_it_and_does_not_start_it_again(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    station.autostop.recipes.set_dose(15.0)  # a weighed dose is not kept over a reload
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(2.0)
    assert station.pour.state(clock.t)["countdown"] is True
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    clock.t += 1.0  # the reload takes a second
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    state = station.pour.state(clock.t)
    assert state["countdown"] is True and state["countdown_left"] == pytest.approx(2.0, abs=0.3)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.w = 15.0
    scale.status(DeviceState.TIMING)  # the source reports the running timer again
    assert station.pour.state(clock.t)["countdown_left"] == pytest.approx(2.0, abs=0.3)
    pour.hold(CD)
    assert station.pour.state(clock.t)["countdown"] is False
    # The wait was handed over once: it is not there for the next reload.
    assert station.brews.take_pour_active() is None


async def test_a_reload_after_the_countdown_does_not_start_it_again(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(CD + 2.0)
    assert station.pour.state(clock.t)["countdown"] is False
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    scale = Scale(station, clock)
    Pour(scale, clock, station).w = 15.0
    scale.status(DeviceState.TIMING)
    assert station.pour.state(clock.t)["countdown"] is False


# ----------------------------------------- the run from the countdown's end


def _late(pour_at: float, recipe=ONE, grams=45.0, rate=7.5):
    """Timer start, the dose on the scale, the first pour ``pour_at`` s after
    the timer start (the countdown ends at CD)."""
    s = Stream(recipe)
    s.weigh(recipe["dose"])
    started = s.t
    s.session.timer(s.t, True)
    s.hold(pour_at)
    s.pour(grams, rate)
    return s, started


@pytest.mark.parametrize("recipe", [ONE, TWO])
def test_a_late_pour_is_behind_and_the_starts_count_from_the_countdowns_end(recipe) -> None:
    s, started = _late(CD + 4.0, recipe)
    t0 = started + CD
    run = s.session._run  # noqa: SLF001
    assert run.t0 == pytest.approx(t0, abs=0.001)
    first = s.state()["steps"][0]
    assert first["actual_start"] == pytest.approx(4.0, abs=0.35)  # 4 s behind
    plan = recipe["pours"]
    # The second pour is due by the clock from t0, not from the pour.
    gap = t0 + plan[1]["start"] - s.t
    s.hold(gap - 0.5)
    assert s.state()["pour"] == 1
    s.hold(1.0)
    state = s.state()
    assert state["pour"] == 2 and state["elapsed"] == pytest.approx(s.t - t0, abs=0.05)
    assert state["steps"][0]["end_weight"] == pytest.approx(45.0, abs=0.3)


def test_a_pour_at_the_end_of_the_countdown_is_on_time() -> None:
    s, started = _late(CD)
    state = s.state()
    assert state["phase"] == "running" and s.session._run.t0 == pytest.approx(started + CD, abs=0.001)  # noqa: SLF001
    assert state["steps"][0]["actual_start"] == pytest.approx(0.0, abs=0.35)
    assert state["water"] == pytest.approx(45.0, abs=0.3)


@pytest.mark.parametrize("before_end", [0.3, 0.8, 1.5])
def test_a_pour_just_before_the_end_starts_one_run_at_its_beginning(before_end) -> None:
    """The weight left the plateau ``before_end`` s before the countdown's end,
    the pour was not recognised yet: t0 is the pour's beginning, one run, no
    water lost."""
    s, started = _late(CD - before_end, grams=40)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    run = s.session._run  # noqa: SLF001
    assert run.t0 == pytest.approx(s.t_pour, abs=0.15) and run.t0 < started + CD
    assert state["water"] == pytest.approx(40.0, abs=0.3)
    assert state["steps"][0]["actual_start"] == 0.0
    s.hold(8.0)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["end_reason"] == "finish" and s.session.take_ended() is None  # one run only
    assert ended["water"] == pytest.approx(40.0, abs=0.3)
    assert ended["profile"][0][0] <= 0.5


def test_a_pour_in_the_countdown_recognised_before_its_end_is_as_before() -> None:
    s, started = _late(0.5, grams=40)
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    assert s.session._run.t0 == pytest.approx(s.t_pour, abs=0.35)  # noqa: SLF001


@pytest.mark.parametrize("stay", [2.0, 20.0])
@pytest.mark.parametrize("reset", [False, True])
def test_stopping_the_timer_after_the_countdown_without_water_keeps_nothing(stay, reset) -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + stay)
    assert s.state()["phase"] == "running"
    s.session.timer(s.t, False, reset)
    state = s.state()
    # A discarded run does not use up the weighed dose (D323).
    assert state["phase"] == "dose" and state["discarded"] is None
    assert state["dose"] == 15.0
    ended = s.session.take_ended()
    assert ended["discard"] in ("too_short", "low_yield") and ended["water"] == 0.0


def test_a_little_water_and_a_stop_is_still_noticed_as_discarded() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(3, 3.0)
    s.hold(5)
    s.session.timer(s.t, False)
    assert s.session.take_ended()["discard"] == "low_yield"
    assert s.state()["discarded"] == "low_yield"


def test_a_run_without_any_water_ends_by_itself_without_a_notice() -> None:
    s = Stream()
    s.session.frames_expected = False
    s.weigh()
    started = s.t
    s.session.timer(s.t, True)
    s.hold(CD + 2.0)
    assert s.state()["phase"] == "running"
    s.session.tick(started + CD + pv.NO_WATER_TIMEOUT - 1.0)
    assert s.session.state(started + CD + pv.NO_WATER_TIMEOUT - 1.0)["phase"] == "running"
    s.session.tick(started + CD + pv.NO_WATER_TIMEOUT)
    ended = s.session.take_ended()
    assert ended["end_reason"] == "timeout" and ended["discard"] == "low_yield"
    assert s.session.state(started + CD + pv.NO_WATER_TIMEOUT)["discarded"] is None


def test_a_run_from_the_countdown_survives_a_reload_and_keeps_its_clock() -> None:
    s, started = _late(CD + 4.0, grams=30)
    s.hold(3.0)
    data = json.loads(json.dumps(s.session.export(s.t)))
    other = pv.PourSession()
    assert other.restore(data, s.t + 1.0)
    state = other.state(s.t + 1.0)
    assert state["phase"] == "running" and state["water"] == pytest.approx(30.0, abs=0.3)
    assert state["elapsed"] == pytest.approx(s.t + 1.0 - started - CD, abs=0.05)
    assert state["steps"][0]["actual_start"] == pytest.approx(4.0, abs=0.35)
    # A run that has no water yet is restored too (and still counts as having none).
    s = Stream()
    s.weigh()
    started = s.t
    s.session.timer(s.t, True)
    s.hold(CD + 2.0)
    other = pv.PourSession()
    assert other.restore(copy.deepcopy(s.session.export(s.t)), s.t + 1.0)
    assert other.state(s.t + 1.0)["phase"] == "running"
    other.tick(started + CD + pv.NO_WATER_TIMEOUT)
    assert other.take_ended()["discard"]


async def test_the_timer_stop_after_the_countdown_without_water_stores_no_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(CD + 3.0)
    assert station.pour.state(clock.t)["phase"] == "running"
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert station.pour.state(clock.t)["phase"] != "running"
    assert station.brew_ready is False and len(station.brews.brews) == 0
    assert station.brews.brew_count == 0 and station.brews.coffee_total == 0
    assert _pour_msgs(live)[-1]["discarded"] is None


async def test_a_reload_right_after_the_countdown_continues_the_run(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    started = clock.t
    pour.hold(CD + 0.5)
    assert station.pour.state(clock.t)["phase"] == "running"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    clock.t += 1.0
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.w = 15.0
    scale.status(DeviceState.TIMING)
    pour.hold(1.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["countdown"] is False
    assert state["elapsed"] == pytest.approx(clock.t - started - CD, abs=0.3)
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["water"] == pytest.approx(45.0, abs=0.5)


def test_a_switch_countdown_and_a_switch_run_keep_their_source_over_a_reload() -> None:
    s = Stream()
    s.weigh()
    s.session.start_manual(s.t, s.w)
    s.hold(2.0)
    other = pv.PourSession()
    assert other.restore(json.loads(json.dumps(s.session.export(s.t))), s.t + 1)
    other.configure(copy.deepcopy(s.session.config))
    assert other.counting and other.start_source == "switch"
    s.hold(CD)
    assert s.session.running and s.session.start_source == "switch"
    third = pv.PourSession()
    assert third.restore(json.loads(json.dumps(s.session.export(s.t))), s.t + 1)
    assert third.start_source == "switch"


def test_an_export_of_a_run_from_a_beta_without_a_source_is_still_restored() -> None:
    s = Stream()
    s.weigh()
    s.session.start_manual(s.t, s.w)
    s.hold(CD + 1.0)
    data = json.loads(json.dumps(s.session.export(s.t)))
    del data["source"]
    data["manual"], data["by_timer"] = True, False
    other = pv.PourSession()
    assert other.restore(data, s.t + 1) and other.start_source == "switch"
    data["manual"] = False
    other = pv.PourSession()
    assert other.restore(data, s.t + 1) and other.start_source == "timer"
