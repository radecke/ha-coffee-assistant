"""Pour-over countdown (1.1.0b3, decision 0063): starting the scale's timer
before the first pour gives COUNTDOWN_SECONDS to get ready. The countdown only
announces the start: the run's clock still starts with the first pour, so
pouring during the countdown ends it and loses nothing. Stopping or resetting
the timer ends it (like a stop before the first pour, D11). A reload keeps it
and does not start it again.

First the pure session (two profiles), then the station with the live channel
and a reload."""

from __future__ import annotations

import copy
import json

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv
from scale_sim import DeviceState, Scale  # noqa: E402
from test_pourover_brew import Pour, _collect_live, _setup_station  # noqa: E402
from test_pourover_flow import ONE, TWO, Stream  # noqa: E402

CD = pv.COUNTDOWN_SECONDS


def _countdown(state: dict) -> tuple[bool, float | None, float | None]:
    return state["countdown"], state["countdown_left"], state["countdown_total"]


# ------------------------------------------------------------ the session


def test_the_constant_is_five_seconds() -> None:
    assert CD == 5.0


@pytest.mark.parametrize("recipe", [ONE, TWO])
@pytest.mark.parametrize("weighed", [True, False])
def test_the_timer_start_begins_the_countdown_and_it_runs_out(recipe, weighed) -> None:
    """Both phases before the first pour (ready: nothing weighed, dose: a dose
    on the scale); no run starts by itself when the countdown is over."""
    s = Stream(recipe)
    if weighed:
        s.weigh(recipe["dose"])
    else:
        s.hold(3.0, 0.0)
    before = s.state()
    assert before["phase"] == ("dose" if weighed else "ready")
    assert _countdown(before) == (False, None, None)
    s.session.timer(s.t, True)
    assert _countdown(s.state()) == (True, CD, CD)
    s.hold(2.0)
    state = s.state()
    assert state["countdown"] is True and state["countdown_left"] == pytest.approx(3.0, abs=0.15)
    assert state["phase"] == before["phase"] and "elapsed" not in state
    s.hold(3.2)
    state = s.state()
    assert _countdown(state) == (False, None, None)
    assert state["phase"] == before["phase"] and "elapsed" not in state  # no run, no clock
    s.hold(10.0)  # waiting for the pour as ever
    assert s.state()["phase"] == before["phase"]


def test_the_countdown_does_not_move_the_clock_of_the_run() -> None:
    """Brew time starts with the first pour (D58), countdown or not: same
    t0, same water, same starts as without the timer (D200 in the run)."""
    def run(with_timer: bool, pour_after: float):
        s = Stream()
        s.weigh()
        if with_timer:
            s.session.timer(s.t, True)
        s.hold(pour_after)
        s.pour(45, 7.5)
        s.hold(35)
        state = s.state()
        return s, state

    for pour_after in (0.0, 1.5, 4.0, 8.0):  # in the countdown and after it
        base, base_state = run(False, pour_after)
        timed, state = run(True, pour_after)
        assert state["phase"] == "running" and _countdown(state) == (False, None, None)
        assert state["elapsed"] == pytest.approx(base_state["elapsed"], abs=0.01)
        assert state["water"] == pytest.approx(base_state["water"], abs=0.01)
        assert state["pour"] == base_state["pour"] == 2
        assert timed.session._run.t0 == pytest.approx(timed.t_pour, abs=0.35)  # noqa: SLF001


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


def test_the_manual_start_ends_the_countdown() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True
    assert s.session.start_manual(s.t, s.w)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False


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
    # A shown result: no countdown either (the result stays until the weight is lifted).
    s.hold(6)
    s.session.finish(s.t)
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    assert s.state()["phase"] == "done" and s.state()["countdown"] is False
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


def test_a_countdown_over_during_the_reload_is_dropped_but_the_timer_stays_known() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(1.0)
    data = s.session.export(s.t)
    other = pv.PourSession()
    assert other.restore(data, s.t + 8.0)
    other.configure(copy.deepcopy(ONE))
    assert other.state(s.t + 8.0)["countdown"] is False
    other.timer(s.t + 8.2, True)  # the running timer is reported again after the reload
    assert other.state(s.t + 8.2)["countdown"] is False
    # Stopped and started later: a new countdown.
    other.timer(s.t + 20.0, False)
    other.timer(s.t + 30.0, True)
    assert other.state(s.t + 30.0)["countdown"] is True


def test_the_timer_seen_running_after_the_countdown_is_handed_over_too() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 2.0)
    data = s.session.export(s.t)
    assert data == {"wait": {"timer_on": True, "countdown": None, "exported": s.t}} or (
        data["wait"]["timer_on"] is True
    )
    other = pv.PourSession()
    assert other.restore(data, s.t + 1.0)
    other.configure(copy.deepcopy(ONE))
    other.timer(s.t + 1.2, True)
    assert other.state(s.t + 1.2)["countdown"] is False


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
    assert last["phase"] == "ready" and station.pour.state(clock.t)["countdown"] is False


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
