"""Fix round 2 of the pour-over release (decisions D385ff): the level of the
countdown when a fall of the weight is still provisional at its end (R3-1)
and, a known limit, a tare from a low level followed by water (R3-5)."""

from __future__ import annotations

import pytest

from custom_components.coffee_assistant import pourover as pv
from test_pourover_flow import ONE, config


def _session(level: float, **changes) -> pv.PourSession:
    s = pv.PourSession()
    s.configure(config(ONE, dose_source="setting", **changes))
    return s


def _stream(level, steps, *, tick=0.25, after=8.0, ramp=None, onchange=False, **changes):
    """A scale at 10 Hz on ``level`` g; the timer starts at ``T``; ``steps`` is
    ``[(seconds after the start, weight)]`` (the last one reached holds);
    ``ramp`` = (start s, g/s, grams) of water on top. Returns (session, T)."""
    s = _session(level, **changes)
    s.frames_expected = not onchange
    t, last = 1000.0, None

    def step(w):
        nonlocal t, last
        w = round(w, 1)
        if not onchange or w != last:
            s.feed(t, w, 0.0)
            last = w
        t = round(t + 0.1, 3)

    nxt = None
    for _ in range(40):
        step(level)
    T = t
    s.timer(t, True)
    nxt = T + tick if tick else None
    while t < T + after:
        rel = round(t - T, 3)
        while nxt is not None and nxt <= t:
            s.tick(nxt)
            nxt = round(nxt + tick, 3)
        w = level
        for r, v in steps:
            if rel >= r - 1e-9:
                w = v
        if ramp and rel >= ramp[0] - 1e-9:
            w += min(ramp[2], (rel - ramp[0]) * ramp[1])
        step(w)
    return s, T


# A source that writes only on a change needs the station's tick to end the
# countdown (D379): it is part of that case.
@pytest.mark.parametrize("onchange, tick", [(False, 0.25), (False, 0), (True, 0.25)])
@pytest.mark.parametrize(
    "at, depth, dur",
    [(4.9, 4.0, 0.1), (4.9, 20.0, 0.1), (4.5, 4.0, 0.5), (4.7, 4.0, 0.5), (4.9, 4.0, 0.5)],
)
def test_a_dip_that_is_still_open_when_the_countdown_ends_is_not_the_level(
    at, depth, dur, onchange, tick
) -> None:
    # A frame (or half a second) under the level of a dripper on the scale,
    # right at the end of the countdown: the weight comes back, so the level
    # is the one before the dip and the return is no water (R3-1).
    s, T = _stream(350.0, [(at, 350.0 - depth), (at + dur, 350.0)], tick=tick, onchange=onchange)
    state = s.state(s._t)
    assert state["phase"] == pv.PHASE_RUNNING
    run = s._run
    assert run is not None
    assert run.baseline == 350.0
    assert state["water"] == 0.0
    assert run.t0 == pytest.approx(T + pv.COUNTDOWN_SECONDS, abs=1e-6)


def test_a_dip_that_lasts_past_the_end_is_the_level_and_the_water_counts_from_it() -> None:
    # A real tare in the last half second: the run waits for the decision
    # (TARE_CONFIRM at most), then the tared weight is the level; t0 stays
    # the end of the countdown.
    s, T = _stream(350.0, [(4.7, 0.0)], ramp=(6.5, 6.0, 45.0), after=15.0)
    run = s._run
    assert run is not None
    assert run.baseline == 0.0
    assert run.t0 == pytest.approx(T + pv.COUNTDOWN_SECONDS, abs=1e-6)
    assert s.state(s._t)["water"] == pytest.approx(45.0, abs=0.2)


def test_the_run_waits_for_an_open_dip_but_never_longer_than_the_confirmation() -> None:
    s, T = _stream(350.0, [(4.7, 0.0)], tick=0.25, after=5.3)
    # 0.3 s after the end the dip is 0.6 s old: still waiting, no run.
    assert s._run is None
    assert s.state(s._t)["phase"] in (pv.PHASE_READY, pv.PHASE_DOSE)
    s2, T2 = _stream(350.0, [(4.7, 0.0)], tick=0.25, after=5.8)
    assert s2._run is not None  # 1.1 s after the dip: decided


@pytest.mark.parametrize("onchange", [False, True])
def test_a_tare_from_a_wet_filter_followed_at_once_by_water_is_a_known_limit(onchange) -> None:
    # R3-5, a known limit (D386 undone by D392): 4.5 g on the scale, tared, 45 g
    # poured at 6 g/s from 1.3 s. The water climbs through the band under the
    # old level and is taken for a reading that springs back: the level is
    # 1.8 g instead of 0 and 1.8 g of the water are lost. No detection for this
    # corner (a rule against it broke the return of a dip in steps, R4-1).
    s, T = _stream(4.5, [(1.0, 0.0)], ramp=(1.3, 6.0, 45.0), onchange=onchange, after=9.0)
    run = s._run
    assert run is not None
    assert run.baseline == pytest.approx(1.8, abs=0.05)
    assert s.state(s._t)["water"] == pytest.approx(43.2, abs=0.1)


def test_a_reading_that_springs_back_in_one_step_is_still_a_glitch() -> None:
    s, T = _stream(4.5, [(1.0, 0.0), (1.1, 4.5)], after=9.0)
    run = s._run
    assert run is not None
    assert run.baseline == 4.5
    assert s.state(s._t)["water"] == 0.0


# ----------------------------------------------------- pause and resume (R3-2)
# D383: a stored run that the scale's timer stopped goes on when the timer
# counts on without a reset (the espresso's pause and resume, session level).

from test_pourover_flow import Stream  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
WINDOW = pv.BrewConfig().resume_window_seconds


def _stopped(**kw) -> tuple[Stream, dict]:
    """A weighed dose, a run started by the timer, 225 g poured, the timer
    stopped: the stored result is up (phase done) and ``take_ended`` taken."""
    s = Stream(**kw)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended is not None and "discard" not in ended and not ended.get("updated")
    assert s.state()["phase"] == pv.PHASE_DONE
    return s, ended


def test_a_timer_that_counts_on_after_a_stop_continues_the_same_run() -> None:
    s, first = _stopped()
    t_stop = s.t
    s.hold(20.0)  # the pause
    s.session.timer(s.t, True)  # counts on, no reset
    state = s.state()
    assert state["phase"] == pv.PHASE_RUNNING and state["countdown"] is False
    assert s.session.start_source == "timer"
    s.pour(30, 7.5)
    s.hold(2.0)
    s.session.timer(s.t, False)
    second = s.session.take_ended()
    assert second is not None and second["updated"] is True
    assert second["start"] == first["start"]  # the same run
    assert second["dose"] == first["dose"]
    assert second["water"] == pytest.approx(first["water"] + 30, abs=0.6)
    # The clock never stopped: the pause is part of the duration.
    assert second["duration"] == pytest.approx(first["duration"] + (s.t - t_stop), abs=0.3)
    assert s.state()["phase"] == pv.PHASE_DONE


def test_the_second_stop_can_be_continued_again() -> None:
    s, first = _stopped()
    s.hold(5.0)
    s.session.timer(s.t, True)
    s.hold(2.0)
    s.session.timer(s.t, False)
    assert s.session.take_ended()["updated"] is True
    s.hold(5.0)
    s.session.timer(s.t, True)
    s.hold(2.0)
    s.session.timer(s.t, False)
    third = s.session.take_ended()
    assert third["updated"] is True and third["start"] == first["start"]


@pytest.mark.parametrize("how", ["reset", "window", "lift", "dose", "recipe", "unobserved"])
def test_every_other_start_after_a_stop_is_a_new_one_with_the_countdown(how) -> None:
    s, first = _stopped()
    if how == "reset":
        s.session.timer(s.t, False, True)  # back at 0
        s.hold(2.0)
    elif how == "window":
        s.hold(WINDOW + 1.0)
    elif how == "lift":
        s.hold(2.0, -300.0)  # the dripper and the cup taken off
        s.hold(3.0, 0.0)
        s.session.timer(s.t, False)  # seen stopped, still nothing to continue
    elif how == "dose":
        s.hold(2.0, 0.0)
        s.hold(6.0, 16.0)  # the next coffee weighed meanwhile
    elif how == "recipe":
        s.session.configure(config(ONE, name="Another", dose_source="setting"))
        s.hold(2.0)
    elif how == "unobserved":
        s.session.connection(s.t, False)  # a reset could have gone unseen
        s.session.connection(s.t, True)
        s.hold(2.0)
    s.session.timer(s.t, True)
    state = s.state()
    assert state["phase"] in (pv.PHASE_READY, pv.PHASE_DOSE) and state["countdown"] is True, how
    assert s.session.take_ended() is None


def test_a_state_that_says_stopped_not_reset_makes_an_unobserved_run_valid_again() -> None:
    s, _ = _stopped()
    s.session.connection(s.t, False)
    s.session.connection(s.t, True)
    s.session.timer(s.t, False)  # the scale answers: paused, not reset
    s.session.timer(s.t, True)
    assert s.state()["phase"] == pv.PHASE_RUNNING


def test_a_run_that_the_hand_ended_is_not_continued() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    s.session.finish(s.t)  # "Done" in the card
    s.session.take_ended()
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    state = s.state()
    assert state["phase"] in (pv.PHASE_READY, pv.PHASE_DOSE) and state["countdown"] is True


def test_a_run_of_the_brew_switch_is_not_continued() -> None:
    s = Stream()
    s.weigh()
    assert s.session.start_manual(s.t, s.session.weight)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, True)
    s.session.timer(s.t, False)  # the timer's stop ends it, but it was the switch's
    s.session.take_ended()
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


def test_no_dose_after_the_window_neither_continues_nor_starts() -> None:
    s, _ = _stopped(dose_source="range")
    s.hold(WINDOW + 1.0)
    s.session.timer(s.t, True)
    state = s.state()
    # The weighed dose is used up and none is set: no countdown, the result stays.
    assert state["phase"] == pv.PHASE_DONE and state["countdown"] is False


def test_the_stopped_run_survives_a_reload_but_is_valid_only_once_seen_stopped() -> None:
    s, first = _stopped()
    s.hold(10.0)
    exported = s.session.export(s.t)
    assert exported is not None and "resume" in exported
    import json
    exported = json.loads(json.dumps(exported))  # the store is JSON
    # A new instance: restored, the weights come again.
    n = Stream(t=s.t + 5.0)
    assert n.session.restore(exported, n.t) is True
    n.hold(2.0, 316.0)
    n.session.timer(n.t, True)  # a start with nothing seen: a new one
    assert n.state()["countdown"] is True
    m = Stream(t=s.t + 5.0)
    assert m.session.restore(exported, m.t) is True
    m.hold(2.0, 316.0)
    m.session.timer(m.t, False, initial=True)  # the setup state: stopped, not reset
    m.session.timer(m.t, True)
    assert m.state()["phase"] == pv.PHASE_RUNNING
    m.hold(2.0)
    m.session.timer(m.t, False)
    second = m.session.take_ended()
    assert second["updated"] is True and second["start"] == first["start"]
    # Basic mode: its timer count does not survive a reload (like the espresso's).
    b = Stream(t=s.t + 5.0)
    assert b.session.restore(exported, b.t, resumable=False) is False
    # Too old: not taken over.
    old = Stream(t=s.t + WINDOW + 10.0)
    assert old.session.restore(exported, old.t) is False


def test_a_discarded_run_without_any_water_is_not_continued() -> None:
    # D393: with water it is (``test_pourover_fix_round3``); without there is
    # nothing to go on with and the next start is a new countdown.
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)  # no water at all: too short / light to keep
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended is not None and ended.get("discard")
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


# ------------------------------------------------- mutants that survived (R3-7)


def test_a_reading_that_springs_back_above_the_level_does_not_keep_the_rise_of_the_dip() -> None:
    # The dip's second frame is a little up (346.6 over the 346 of the dip):
    # a rise is noted. The weight then springs back to 354, 4 g over the old
    # level: the dip was a glitch, its rise is dropped and the pour that
    # really begins now starts at 354, not at the frame of the dip.
    s, T = _stream(
        350.0, [(2.0, 346.0), (2.1, 346.6), (2.2, 354.0)], tick=0.25, after=9.0
    )
    run = s._run
    assert run is not None and run.baseline == 350.0
    assert run.t0 == pytest.approx(T + 2.2, abs=1e-6)


def test_a_dip_that_was_settled_when_it_sprang_back_is_judged_again_at_the_new_level() -> None:
    # 0.7 s low (long enough to count as a standing level), then back 2 g
    # over the old level: that level stands now, the water counts from it.
    s, T = _stream(350.0, [(2.0, 340.0), (2.7, 352.0)], tick=0.25, after=9.0)
    run = s._run
    assert run is not None
    assert run.baseline == 352.0
    assert s.state(s._t)["water"] == 0.0


def test_a_gap_in_the_scale_data_starts_the_weighed_dose_again() -> None:
    # 1.5 s on 15 g, the scale gone for 0.3 s, 1.5 s on 15 g: no plateau of
    # 3 s (the espresso detection starts again after a gap).
    s = pv.PourSession()
    s.configure(config(ONE, dose_source="setting"))
    t = 1000.0
    for i in range(16):
        s.feed(round(t + i * 0.1, 3), 15.0, 0.0)
    s.connection(1001.6, False)
    s.connection(1001.9, True)
    for i in range(16):
        s.feed(round(1002.0 + i * 0.1, 3), 15.0, 0.0)
    assert s.weighed(1003.6) is None
    # Without the gap the same 3.5 s are a weighed dose.
    s2 = pv.PourSession()
    s2.configure(config(ONE, dose_source="setting"))
    for i in range(36):
        s2.feed(round(t + i * 0.1, 3), 15.0, 0.0)
    assert s2.weighed(1003.6) is not None


# ------------------------------------------- pause and resume, the finer points


def test_a_stop_and_a_reset_in_one_state_leave_nothing_to_continue() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, False, True)  # stopped and back at 0 in one state
    assert s.session.take_ended() is not None
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


def test_a_reset_that_comes_after_a_reload_ends_the_possibility() -> None:
    import json

    s, _ = _stopped()
    exported = json.loads(json.dumps(s.session.export(s.t)))
    n = Stream(t=s.t + 5.0)
    assert n.session.restore(exported, n.t) is True
    n.session.timer(n.t, False, True)  # the setup state: reset
    n.session.timer(n.t, False)
    n.session.timer(n.t, True)
    assert n.state()["phase"] != pv.PHASE_RUNNING


def test_a_new_dose_weighed_without_lifting_the_cup_ends_the_possibility() -> None:
    # A small run (final weight 43 g, just over the dose range), the weight
    # settles 4 g lower inside the range: no lift (under RESET_DROP), but a
    # new plateau after the stop, like the espresso's interrupted brew.
    s = Stream()
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(28, 7.0)
    s.hold(3.0)
    s.session.timer(s.t, False)
    assert s.session.take_ended() is not None
    s.hold(1.0)  # still out of the range (the detection is free again)
    s.hold(4.0, s.w - 4.0)
    s.session.timer(s.t, True)
    assert s.state()["phase"] != pv.PHASE_RUNNING


def test_a_new_start_forgets_the_run_that_could_have_been_continued() -> None:
    import json

    s, _ = _stopped()
    exported = json.loads(json.dumps(s.session.export(s.t)))
    n = Stream(t=s.t + 5.0)
    assert n.session.restore(exported, n.t) is True
    n.hold(2.0, 316.0)
    n.session.timer(n.t, True)  # unobserved: a new start
    assert n.state()["countdown"] is True
    n.session.timer(n.t, False)  # the countdown dropped, the timer seen stopped
    n.session.timer(n.t, True)
    state = n.state()
    assert state["phase"] != pv.PHASE_RUNNING and state["countdown"] is True
