"""Fix round 1 of the pour-over feedback run (1.1.0b3): from the timer start
every gain is water (D230), the no-water backstop looks at all pours, an
unchosen recipe ends a run without water, a timer found running at setup is no
start, a run from the countdown names the timer as its start."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from custom_components.coffee_assistant.pourover_profiles import BUILTIN_PROFILES, run_config  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402
from test_pourover_brew import BREW, Pour, _setup_station as _setup_fresh, shown  # noqa: E402
from test_pourover_flow import ONE, TWO, Stream  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
FIXTURE = Path(__file__).parent / "fixtures" / "pourover_watertest_2026-11-29.json"


# ------------------------------------------- D230: every gain is water


@pytest.mark.parametrize("wait", [0.3, 1.0, 3.0])
def test_a_quick_jump_in_the_countdown_is_water_not_more_coffee(wait) -> None:
    s = Stream()
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(wait)
    start = s.t
    s.pour(33, 22.0)  # 33 g in 1.5 s, then the weight stands
    s.hold(2.0)
    state = s.state()
    assert state["phase"] == "running" and state["countdown"] is False
    assert state["water"] == pytest.approx(33.0, abs=0.3)
    assert state["dose"] == 15.0 and state["dose_known"] is True
    assert s.session._run.t0 == pytest.approx(start, abs=0.15)  # noqa: SLF001
    assert state["steps"][0]["actual_start"] == pytest.approx(0.0, abs=0.3)


def test_without_the_timer_a_standing_jump_is_the_dose_by_the_espresso_rule() -> None:
    """D323: the weight that stands for 3 s in the dose range is the dose,
    however it got there; a start needs the timer or the switch."""
    s = Stream()
    s.hold(2.5, 0.0)  # no dose known yet
    for _ in range(10):  # 22 g in 1 s, then the weight stands
        s.w += 2.2
        s.frame(22.0)
    s.hold(3.5)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(22.0, abs=0.2)
    assert not s.session.running


def test_a_small_gain_in_the_countdown_is_no_new_dose_and_counts_at_its_end() -> None:
    s = Stream()
    s.weigh(15.0)
    t_timer = s.t
    s.session.timer(s.t, True)
    s.hold(0.5)
    s.pour(2, 4.0)  # below the start rise, stands
    s.hold(CD)
    state = s.state()
    assert state["phase"] == "running" and state["dose"] == 15.0
    # Round 2 (T2-2): a gain that starts nothing does not back-date the clock.
    assert s.session._run.t0 == pytest.approx(t_timer + CD, abs=0.001)  # noqa: SLF001
    assert state["water"] == pytest.approx(2.0, abs=0.2)


def _fixture_10hz() -> list[tuple[float, float]]:
    raw = json.loads(FIXTURE.read_text())["frames"]
    raw = [[0.0, 68.0]] + [f for f in raw if f[0] >= 54.78]
    out, i, w, n = [], 0, raw[0][1], 0
    while n * 0.1 <= raw[-1][0]:
        t = n * 0.1
        while i < len(raw) and raw[i][0] <= t + 1e-9:
            w = raw[i][1]
            i += 1
        out.append((round(t, 3), w))
        n += 1
    return out


@pytest.mark.parametrize("timer_at", [58.2, 62.14, 64.14, 65.0, 66.0, 66.9])
@pytest.mark.parametrize("recipe", [ONE, run_config(BUILTIN_PROFILES[1], 30.0, recipe="Two and Done")])
def test_the_water_test_with_the_timer_started_anywhere_follows_the_scale(recipe, timer_at) -> None:
    session = pv.PourSession()
    session.frames_expected = False
    session.configure(json.loads(json.dumps(recipe)))
    base, nxt, done = 1000.0, 1000.0, False
    for t, w in _fixture_10hz():
        while nxt < base + t:
            session.tick(nxt)
            nxt += 0.25
        if not done and t >= timer_at:
            session.timer(base + timer_at, True)
            done = True
        session.feed(base + t, w, None)
    end = base + _fixture_10hz()[-1][0]
    session.finish(end)
    ended = session.take_ended()
    # The curve is the scale's weight (the history holds two real tares and a
    # reading of -257 g): the water at the end is what the scale shows, the
    # tares are steps down in the curve and nothing is carried on over them.
    # The result is the most that stood (D520): the pour the second tare cut
    # off at 114.1 g was still going on.
    assert ended["water"] == pytest.approx(114.1, abs=0.6)
    profile = ended["profile"]
    assert max(point[1] for point in profile) > 110  # the top before the tare
    assert min(point[1] for point in profile) == pytest.approx(-257.0, abs=0.1)  # the reading, shown
    top = max(profile, key=lambda point: point[1])
    # The tare (114 g -> 0 g on the scale) is a step far down, not carried on.
    assert any(point[0] > top[0] and -200 < point[1] < top[1] - 80 for point in profile)
    if timer_at >= 62.14:  # the first water (67.14 s) comes in the countdown or just after
        assert ended["pours"][0]["actual_start"] == pytest.approx(0.0, abs=0.3) or timer_at < 63.0


# ------------------------------------------------ the no-water backstop


def test_a_run_whose_first_water_came_in_a_later_pour_is_not_cut_at_five_minutes() -> None:
    s = Stream()
    s.session.frames_expected = False
    s.weigh()
    started = s.t
    s.session.timer(s.t, True)
    s.hold(CD + 32.0)  # nothing in pour 1, water only in the window of pour 2
    s.pour(40, 7.5)
    assert s.state()["phase"] == "running"
    late = started + CD + pv.NO_WATER_TIMEOUT + 1.0
    s.session.tick(late)
    assert s.session.state(late)["phase"] == "running"
    assert s.session.take_ended() is None


# --------------------------------------- an unchosen recipe ends a waiting run


def _waiting(recipe=ONE) -> Stream:
    s = Stream(recipe)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 2.0)
    assert s.state()["phase"] == "running"
    return s


def test_unchoosing_the_recipe_ends_a_run_without_water_quietly() -> None:
    s = _waiting()
    s.session.configure(None)
    state = s.state()
    assert state["phase"] == "idle" and state.get("discarded") is None
    ended = s.session.take_ended()
    assert ended["discard"] in ("too_short", "low_yield") and ended["water"] == 0.0
    assert s.session._run is None  # noqa: SLF001


def test_another_pour_over_profile_is_taken_over_when_a_waiting_run_ends() -> None:
    s = _waiting()
    s.session.configure(TWO)
    assert s.state()["phase"] == "running"  # kept; the new profile applies once it ended
    s.session.timer(s.t, False)
    # (the discarded run leaves the weighed dose: "dose", D323)
    assert s.state()["phase"] == "dose" and s.session.config["name"] == TWO["name"]


def test_a_run_with_water_keeps_running_when_the_recipe_is_unchosen() -> None:
    s = _waiting()
    s.pour(30, 7.5)
    s.session.configure(None)
    assert s.state()["phase"] == "running"


# ------------------------------------- a timer found running at setup


def test_a_timer_found_running_is_no_start_but_a_later_start_is() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True, initial=True)
    s.hold(CD + 5.0)
    assert s.state()["phase"] == "dose" and s.state()["countdown"] is False
    assert s.session.take_ended() is None
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


async def test_a_forgotten_running_timer_after_a_restart_starts_no_countdown_and_no_run(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_fresh(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)  # the first state the station sees
    pour.hold(CD + 6.0)
    state = station.pour.state(clock.t)
    assert state["phase"] != "running" and state["countdown"] is False
    assert shown(hass, BREW) == "off"
    # The user stops and starts it: that is a start.
    scale.status(DeviceState.TIMER_PAUSE)
    scale.status(DeviceState.TIMING)
    assert station.pour.state(clock.t)["countdown"] is True


async def test_the_countdown_run_names_the_timer_as_its_start(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_fresh(hass, entry)
    station._created -= 100  # noqa: SLF001
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    scale.status(DeviceState.TIMING)
    pour.hold(CD + 1.0)
    assert shown(hass, BREW) == "on"
    assert hass.states.get(BREW).attributes["start_source"] == "timer"
    pour.pour(45, 7.5)
    assert hass.states.get(BREW).attributes["start_source"] == "timer"


def test_the_run_from_the_countdown_keeps_its_start_source_over_a_reload() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    assert s.session.start_source == "timer"
    other = pv.PourSession()
    assert other.restore(json.loads(json.dumps(s.session.export(s.t))), s.t + 1)
    assert other.start_source == "timer"
