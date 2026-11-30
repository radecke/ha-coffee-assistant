"""Fix round 2 of the pour-over feedback run (1.1.0b3): in the countdown only a
rise that holds starts the run (the knock of the scale's timer key and a tap
do not), the countdown's level is the weight that stands after the timer
start, and the no-water backstop looks at the water counted."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402

CD = pv.COUNTDOWN_SECONDS

# Recorder sequences around real timer starts (sensor.kuche_kaffeewaage_weight,
# 2026-11-30): (the weight that stood, [(seconds relative to the status frame
# "timing", weight)]). Test cases, not thresholds.
PRESS = {
    "26.7 g stood": (26.7, [(-0.2, 46.9), (0.1, 41.9), (0.4, 26.8)]),
    "0 g, 87 g knock": (0.0, [(-0.2, 87.1), (0.2, 3.0), (0.3, 0.0)]),
    "0 g, 10 g knock": (0.0, [(-0.1, 10.0), (0.2, 0.0)]),
}


def _press(base, seq, pour=False):
    """The weight stands at ``base``, the timer starts at ``seq``'s zero; with
    ``pour`` 45 g go in from 1.5 s after the start (7.5 g/s)."""
    s = Stream(ONE)
    s.hold(4.0, base)
    t_timer = round(s.t + 0.5, 3)
    started = False
    last = base
    while s.t < t_timer + CD + (12.0 if pour else 1.0):
        rel = s.t - t_timer
        if not started and rel >= -1e-9:
            s.session.timer(s.t, True)
            started = True
        w = base
        for r, v in seq:
            if rel >= r - 1e-9:
                w = v
        if pour and rel >= 1.5:
            w = seq[-1][1] + min(45.0, (rel - 1.5) * 7.5)
        last = w
        s.w = w
        s.frame(7.5 if pour and rel >= 1.5 and w < seq[-1][1] + 45.0 else 0.0)
        if started and abs(rel - 1.0) < 0.05:
            state = s.state()
            assert state["countdown"] is True and state["phase"] in ("ready", "dose"), (
                "the key press is no pour: the countdown goes on"
            )
    return s, t_timer, last


@pytest.mark.parametrize("name", list(PRESS))
def test_the_knock_of_the_timer_key_neither_ends_the_countdown_nor_is_water(name) -> None:
    base, seq = PRESS[name]
    s, t_timer, _ = _press(base, seq)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running" and state["countdown"] is False
    assert run.t0 == pytest.approx(t_timer + CD, abs=0.001), "t0 is the countdown's end"
    assert state["water"] == pytest.approx(0.0, abs=0.2)
    assert state["steps"][0]["actual_start"] is None


@pytest.mark.parametrize("name", list(PRESS))
def test_the_knock_of_the_timer_key_followed_by_a_pour_counts_exactly_the_pour(name) -> None:
    base, seq = PRESS[name]
    s, t_timer, _ = _press(base, seq, pour=True)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running"
    assert run.t0 == pytest.approx(t_timer + 1.5, abs=0.3), "t0 is where the pour began"
    assert state["water"] == pytest.approx(45.0, abs=0.4)


def _tap(s, grams, seconds):
    s.w += grams
    s.hold(seconds)
    s.w -= grams
    s.hold(0.2)


def test_a_tap_in_the_countdown_is_no_run_and_no_water() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0)
    _tap(s, 4.0, 0.2)
    assert s.state()["countdown"] is True and s.session._run is None  # noqa: SLF001
    s.hold(CD)
    state = s.state()
    assert state["phase"] == "running" and state["water"] == pytest.approx(0.0, abs=0.2)
    assert state["steps"][0]["actual_start"] is None


def test_a_tap_does_not_keep_a_run_alive_past_the_no_water_backstop() -> None:
    """The backstop looks at the water counted, not at a first-pour mark."""
    s = Stream(ONE)
    s.weigh(15.0)
    t_timer = s.t
    s.session.timer(s.t, True)
    s.hold(1.0)
    _tap(s, 6.0, 0.2)
    s.hold(CD)
    assert s.state()["phase"] == "running"
    s.hold(t_timer + CD + pv.NO_WATER_TIMEOUT - 1.0 - s.t)  # frames keep coming
    assert s.state()["phase"] == "running"
    s.hold(1.5)
    assert s.session.phase != "running"
    ended = s.session.take_ended()
    assert ended["end_reason"] == "timeout" and ended["discard"] == "low_yield"


def test_a_run_with_real_water_is_not_ended_by_the_backstop() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0)
    s.pour(45, 7.5)
    s.hold(pv.NO_WATER_TIMEOUT + 10.0)  # the 1 h limit is not reached
    assert s.session.phase == "running" and s.state()["water"] == pytest.approx(45.0, abs=0.3)


def test_a_kettle_resting_on_the_scale_for_two_seconds_is_a_gain_that_holds() -> None:
    """+40 g that stay for 2 s are a sustained gain: from the timer start every
    gain is water (D230), so the run starts where it began and counts the
    40 g; the 45 g poured after come on top."""
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0)
    t_kettle = s.t
    s.w += 40.0
    s.hold(2.0)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running" and state["countdown"] is False
    assert run.t0 == pytest.approx(t_kettle, abs=0.15) and state["water"] == pytest.approx(40.0, abs=0.2)
    s.pour(45, 7.5)
    assert s.state()["water"] == pytest.approx(85.0, abs=0.5)


@pytest.mark.parametrize("grams", [0.8, 1.5, 2.9])
def test_a_small_gain_in_the_countdown_leaves_t0_at_its_end(grams) -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    t_timer = s.t
    s.session.timer(s.t, True)
    s.hold(0.5)
    s.pour(grams, 4.0)  # below START_RISE, stands
    s.hold(CD)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running"
    assert run.t0 == pytest.approx(t_timer + CD, abs=0.001), "no back-dating for a gain that starts nothing"
    assert state["water"] == pytest.approx(grams, abs=0.15)
    first = state["steps"][0]["actual_start"]
    assert (first is None) if grams < pv.ACTUAL_START_RISE else (first == pytest.approx(0.0, abs=0.01))


def test_a_spike_still_standing_when_the_countdown_ends_is_judged_before_the_run_begins() -> None:
    """The key is knocked 0.3 s before the end and the weight is back 0.5 s
    later: no run is begun on top of the spike, so nothing is left behind."""
    s = Stream(ONE)
    s.weigh(15.0)
    t_timer = s.t
    s.session.timer(s.t, True)
    s.hold(CD - 0.3)
    _tap(s, 30.0, 0.5)
    s.hold(1.5)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running" and run.t0 == pytest.approx(t_timer + CD, abs=0.001)
    assert state["water"] == pytest.approx(0.0, abs=0.2)
    s.hold(3.0)
    assert s.state()["water"] == pytest.approx(0.0, abs=0.2)


def test_a_pour_is_recognised_after_the_hold_and_loses_nothing() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0)
    t_pour = s.t
    s.pour(45, 7.5)
    state = s.state()
    run = s.session._run  # noqa: SLF001
    assert state["phase"] == "running" and state["countdown"] is False
    assert run.t0 == pytest.approx(t_pour, abs=0.15)
    assert state["water"] == pytest.approx(45.0, abs=0.3)
    assert s.session.take_ended() is None


# ------------------------------- F2-2: no plateau known at the timer start


def test_an_untared_dripper_gives_the_countdown_its_level_from_the_standing_weight() -> None:
    s = Stream(ONE)
    s.hold(4.0, 350.0)  # no dose, no zero: no plateau is known
    assert s.session._base is None  # noqa: SLF001
    s.session.timer(s.t, True)
    s.hold(2.0)
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["water"] == pytest.approx(45.0, abs=0.3)
    assert s.session._run.t0 < s.t - 4.0  # noqa: SLF001 back-dated to the pour


def test_a_source_that_writes_only_on_change_counts_the_countdown_too() -> None:
    """Basic mode: the entity writes on a change, ticks keep time. The 350 g
    were sent once, long before the timer start."""
    session = pv.PourSession()
    session.frames_expected = False
    from test_pourover_flow import config

    session.configure(config(ONE))
    t = 1000.0
    session.feed(t, 350.0, None)
    t += 600.0
    session.tick(t)
    session.timer(t, True)
    t_timer = t
    for _ in range(8):  # 2 s, only ticks
        t += 0.25
        session.tick(t)
    t_pour = t
    w = 350.0
    for _ in range(60):  # a change per 0.1 s while pouring
        t = round(t + 0.1, 3)
        w += 0.75
        session.feed(t, round(w, 2), None)
        session.tick(t)
    state = session.state(t)
    assert state["phase"] == "running"
    assert state["water"] == pytest.approx(45.0, abs=0.5)
    assert session._run.t0 == pytest.approx(t_pour + 0.1, abs=0.3)  # noqa: SLF001
    assert t_timer < session._run.t0  # noqa: SLF001
