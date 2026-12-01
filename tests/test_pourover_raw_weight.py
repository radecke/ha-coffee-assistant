"""Pour-over graph = the scale's weight (1.1.0b5, D500ff): in the run the
water is the weight minus the level of the start, always. A lifted dripper is
a dip that comes back, a tare is a step down; nothing is carried on. Like an
espresso, a lift that is still on at the stop is cut off (yield = the weight
before it). Real recorder sequence of 2026-12-01 (45.8 -> -67.8 g for about
2 s -> 46.4 g), synthetic variants, DiFluid-like and basic-mode sources."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_basic_mode import put  # noqa: E402
from test_pourover_brew import Pour, _events, _setup_station  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402
from test_pourover_pause_resume import _basic, _basic_run  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from fakes import TIMER  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

CD = pv.COUNTDOWN_SECONDS


def _source(kind: str) -> Stream:
    """``difluid``: frames and flow from the scale; ``basic``: weight only (no
    flow), a source that writes on change (no frame is no lost link)."""
    s = Stream(flow=(kind == "difluid"))
    s.session.frames_expected = kind == "difluid"
    return s


def _poured(s: Stream, grams: float = 45.0) -> float:
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(grams, 7.5)
    s.hold(5)
    return s.state()["water"]


def _profile(s: Stream) -> list[list[float]]:
    return s.session.profile_points() or []


@pytest.mark.parametrize("kind", ["difluid", "basic"])
def test_the_recorder_sequence_of_2026_12_01_is_a_dip_that_comes_back(kind) -> None:
    """45.8 g stands, the dripper is lifted (-67.8 g for about 2 s, 7.4 g on
    the way back) and put back (46.4 g, then 45.8-46.0 g): the curve goes
    down and up again, no jump above the 45.8 g, no second pour."""
    s = _source(kind)
    before = _poured(s, 45.8)
    level = s.w
    s.w = level - 113.6  # -67.8 g of water
    s.hold(2.1)
    s.hold(0.3, level - 38.4)  # 7.4 g
    s.hold(0.3, level + 0.6)  # 46.4 g
    s.hold(7.0, level)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)
    points = _profile(s)
    assert max(p[1] for p in points) < before + 1.0
    assert min(p[1] for p in points) == pytest.approx(-67.8, abs=0.3)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert max(p[1] for p in ended["profile"]) < before + 1.0
    first = ended["pours"][0]
    assert first["end_weight"] == pytest.approx(before, abs=0.3)
    assert [p["actual_start"] is None for p in ended["pours"]][1:] == [True, True]
    assert "discard" not in ended


@pytest.mark.parametrize("kind", ["difluid", "basic"])
@pytest.mark.parametrize("seconds", [0.3, 0.8, 1.5, 4.0])
@pytest.mark.parametrize("depth", [20.0, 300.0])
def test_a_lift_of_any_length_returns_to_the_weight(kind, seconds, depth) -> None:
    """Shorter and longer than a second, a little and far below zero: the
    weight is shown as it is and is back after it."""
    s = _source(kind)
    before = _poured(s)
    level = s.w
    s.hold(seconds, level - depth)
    assert s.state()["water"] == pytest.approx(before - depth, abs=0.2)  # shown, not hidden
    s.hold(3.0, level)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)
    assert max(p[1] for p in _profile(s)) < before + 0.5
    s.session.finish(s.t)
    assert s.session.take_ended()["water"] == pytest.approx(before, abs=0.2)


def test_a_dip_starts_no_pour_ends_nothing_and_discards_nothing() -> None:
    """Between two pours: the next pour begins by the clock while the
    dripper is up; the dip back is no start. In the last pour the pouring has
    not ended because the weight is down. Nothing is discarded."""
    s = _source("difluid")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(29.0 - (s.t - s.t_pour))
    level = s.w
    s.hold(3.0, level - 114.0)  # the second pour's step (30 s) comes up inside the dip
    s.hold(3.0, level)
    state = s.state()
    steps = state["steps"]
    assert state["pour"] == 2 and steps[1]["actual_start"] is None
    assert steps[0]["end_weight"] == pytest.approx(45.0, abs=0.3)  # not -69
    s.pour(45, 7.5)
    s.hold(1.0)
    assert s.state()["steps"][1]["actual_start"] is not None
    s.session.finish(s.t)
    assert s.session.take_ended()["pours"][1]["actual_start"] is not None


def test_a_dip_in_the_last_pour_is_no_end_of_pouring_and_no_early_end() -> None:
    s = _source("difluid")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(30 - (s.t - s.t_pour))
    s.pour(45, 7.5)
    s.hold(60 - (s.t - s.t_pour))
    s.pour(135, 9.5)
    s.hold(1.5)
    assert s.state()["pour_end"] is True
    level = s.w
    s.hold(3.0, level - 200.0)
    state = s.state()
    assert state["phase"] == "running"
    assert state["pour_end"] is True  # the water before the dip stays the water
    s.hold(2.0, level)
    assert s.state()["pour_end"] is True and s.state()["water"] == pytest.approx(225.0, abs=0.5)


def test_a_flow_spike_on_the_way_back_is_no_water_in_the_pour() -> None:
    """The scale's flow jumps when the dripper is put back: it counts neither
    for the mean flow of the pour nor as flowing water."""

    def run(lift: bool) -> dict:
        s = _source("difluid")
        s.weigh()
        s.session.timer(s.t, True)
        s.hold(CD)
        s.pour(45, 7.5)
        if lift:
            level = s.w
            s.hold(2.0, level - 100.0)
            s.w = level
            for _ in range(3):
                s.frame(40.0)  # the scale reports the jump as a flow
        s.hold(2.0)
        s.session.finish(s.t)
        return s.session.take_ended()

    assert run(True)["pours"][0]["flow_mean"] == pytest.approx(
        run(False)["pours"][0]["flow_mean"], abs=0.1
    )


@pytest.mark.parametrize("kind", ["difluid", "basic"])
def test_a_tare_in_the_middle_of_the_pour_steps_the_curve_down(kind) -> None:
    """The scale is tared mid-pour: no carrying on, the graph falls to the new
    zero and goes on from there (the scale's weight is what is shown)."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(5)
    top = s.state()["water"]
    s.w = 0.0  # tare: 60 g on the scale -> 0
    s.hold(12.0)  # longer than a lift is kept out of the measures
    assert s.state()["water"] == pytest.approx(-15.0, abs=0.3)
    s.pour(10, 7.5)
    s.hold(1)
    assert s.state()["water"] == pytest.approx(-5.0, abs=0.4)
    points = _profile(s)
    assert max(p[1] for p in points) == pytest.approx(top, abs=0.3)
    assert min(p[1] for p in points) < -14.0
    assert s.state()["phase"] == "running"


@pytest.mark.parametrize("kind", ["difluid", "basic"])
def test_a_pour_that_waited_through_a_tare_is_measured_from_the_new_level(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(30 - (s.t - s.t_pour) - 4.0)
    s.w = 0.0  # tared shortly before the second pour is due
    s.hold(20.0)
    s.pour(20, 7.5)
    s.hold(1.0)
    state = s.state()
    assert state["pour"] == 2 and state["steps"][1]["actual_start"] is not None


def test_no_water_backstop_is_not_fooled_by_a_dip_after_water() -> None:
    """A run with water that is under 5 g only because the scale was tared is
    no run nobody poured in."""
    s = _source("basic")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(2.0)
    s.w = 0.0
    s.hold(pv.NO_WATER_TIMEOUT + 5.0)
    assert s.state()["phase"] == "running"


@pytest.mark.parametrize("kind", ["difluid", "basic"])
@pytest.mark.parametrize("held", [0.5, 3.0])
def test_a_lift_still_on_at_the_stop_is_cut_like_the_espresso(kind, held) -> None:
    """The yield is the weight before the lift, the curve stops there, the
    run is not discarded (the espresso's ``_cut_at_lift``)."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.w = level - 200.0
    s.hold(held)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert "discard" not in ended
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert max(p[1] for p in ended["profile"]) < before + 0.5
    assert min(p[1] for p in ended["profile"]) > -1.0
    assert ended["duration"] < (s.t - s.session._resume.run.t0)  # noqa: SLF001
    # The continue-check compares with the weight before the lift (RESET_DROP).
    assert s.session._resume.run.last_raw == pytest.approx(level, abs=0.2)  # noqa: SLF001


@pytest.mark.parametrize("kind", ["difluid", "basic"])
def test_a_lift_after_the_stop_does_not_change_the_result(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended["water"] == pytest.approx(before, abs=0.2)
    s.hold(3.0, s.w - 300.0)
    assert s.session.state(s.t)["phase"] != "running"
    assert ended["water"] == pytest.approx(before, abs=0.2)


def test_a_lift_before_the_stop_that_lasted_long_is_the_weight_like_the_espresso() -> None:
    """Held for longer than ``LIFT_HOLD``: it is the level now (no way to tell
    a tare from a dripper put aside); the weight at the stop is the yield."""
    s = _source("difluid")
    _poured(s, 100.0)
    s.w -= 300.0
    s.hold(pv.LIFT_HOLD + 2.0)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended["discard"] == "low_yield"


def test_the_export_of_a_run_in_a_dip_comes_back_without_a_jump() -> None:
    s = _source("difluid")
    before = _poured(s)
    level = s.w
    s.hold(1.0, level - 100.0)
    other = pv.PourSession()
    assert other.restore(s.session.export(s.t), s.t + 1)
    other.feed(s.t + 1.2, level, None)
    assert other.state(s.t + 1.3)["water"] == pytest.approx(before, abs=0.2)


# ------------------------------------------------------------ the station


async def _stored_profile_is_the_scale(brew, before: float) -> None:
    profile = brew["profile"]
    assert max(p[1] for p in profile) < before + 1.0
    assert min(p[1] for p in profile) == pytest.approx(-67.8, abs=0.5)
    assert brew["yield"] == pytest.approx(before, abs=0.4)
    assert brew["pours"][0]["end_weight"] == pytest.approx(before, abs=0.4)


async def test_station_difluid_the_stored_profile_follows_the_lifted_dripper(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    events = _events(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(45.8, 7.5)
    pour.hold(5.0)
    level = pour.w
    pour.hold(2.1, level - 113.6)
    pour.hold(0.5, level)
    pour.hold(4.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert len(events) == 1
    await _stored_profile_is_the_scale(station.brews.brews[0], 45.8)


async def test_station_basic_mode_the_stored_profile_follows_the_lifted_dripper(
    hass: HomeAssistant, clock
) -> None:
    station, bench = await _basic(hass, clock)
    events = _events(hass)
    await put(hass, TIMER, "on")
    await bench.hold(CD + 1.0, 15.0)
    for i in range(1, round(45.8 / 1.5) + 1):
        await bench.frame(15.0 + 1.5 * i)
        station._async_pour_tick(None)  # noqa: SLF001
    level = bench_level = 15.0 + 1.5 * round(45.8 / 1.5)
    await bench.hold(5.0, level)
    await bench.hold(2.2, level - (bench_level + 52.0))
    await bench.hold(0.4, level)
    await bench.hold(4.0, level)
    await put(hass, TIMER, "off")
    assert len(events) == 1
    brew = station.brews.brews[0]
    water = level - 15.0
    assert max(p[1] for p in brew["profile"]) < water + 1.0
    assert min(p[1] for p in brew["profile"]) < -30.0
    assert brew["yield"] == pytest.approx(water, abs=0.5)
