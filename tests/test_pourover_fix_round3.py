"""Fix round 3 of the pour-over release (decisions D392ff): the return of a
provisional dip in the countdown (R4-1), t0 when the end waited for a dip
(R4-7), a discarded run that the timer counts on (R4-3), the lift after a
reload (R4-4), the continued run in the store (R4-2), at session level."""

from __future__ import annotations

import json

import pytest

from custom_components.coffee_assistant import pourover as pv
from test_pourover_fix_round2 import _session, _stream
from test_pourover_flow import ONE, Stream, config, wide

CD = pv.COUNTDOWN_SECONDS
WINDOW = pv.BrewConfig().resume_window_seconds

# (name, the weights after the timer start: ``(seconds, weight)``, the last holds)
_DIPS = {
    "flat dip, back over 2 frames": [(2.0, 346.0), (2.3, 348.0), (2.4, 350.0)],
    "flat dip of 3.5 g, back over 4 frames": [
        (2.0, 346.5), (2.3, 347.4), (2.4, 348.3), (2.5, 349.1), (2.6, 350.0)],
    "dripper lifted, smooth return": [
        (2.0, 200.0), (2.1, 0.0), (2.6, 300.0), (2.7, 340.0), (2.8, 346.0),
        (2.9, 348.5), (3.0, 349.6), (3.1, 350.0)],
}


# A source that writes only on a change needs the station's tick (D379).
@pytest.mark.parametrize("onchange, tick", [(False, 0.25), (False, 0), (True, 0.25)])
@pytest.mark.parametrize("name", list(_DIPS))
def test_a_dip_that_comes_back_in_steps_is_no_level_and_no_water(name, onchange, tick) -> None:
    # R4-1: a reading under the dripper's level that returns over several
    # frames (a key press, the dripper lifted a moment): the return is no
    # water, no start before the countdown's end, the level stays the old one.
    steps = _DIPS[name]
    s, T = _stream(350.0, steps, tick=tick, onchange=onchange, after=4.9)
    assert s._run is None and s.state(s._t)["phase"] in (pv.PHASE_READY, pv.PHASE_DOSE), name
    s, T = _stream(350.0, steps, tick=tick, onchange=onchange, after=9.0)
    run = s._run
    assert run is not None, name
    assert run.baseline == pytest.approx(350.0, abs=0.3) and run.t0 == pytest.approx(T + CD, abs=1e-6), name
    assert s.state(s._t)["water"] == pytest.approx(0.0, abs=0.3), name
    # With the pour that follows: all of it counts, nothing of the return.
    s, T = _stream(350.0, steps, tick=tick, onchange=onchange, after=14.0, ramp=(5.5, 6.0, 45.0))
    assert s._run is not None and s._run.baseline == pytest.approx(350.0, abs=0.3), name
    assert s.state(s._t)["water"] == pytest.approx(45.0, abs=0.3), name


# ------------------------------------------------------------------ R4-7


def test_a_pour_that_begins_while_the_end_waits_for_a_dip_keeps_t0_at_the_end() -> None:
    # A real tare in the last half second: the end waits for the decision. The
    # pour begins in that second: the brew time began at the countdown's end
    # (D201, D385), not where the pour began; its start is measured from it.
    s, T = _stream(350.0, [(4.7, 0.0)], ramp=(5.2, 6.0, 45.0), after=14.0)
    run = s._run
    assert run is not None
    assert run.t0 == pytest.approx(T + CD, abs=1e-6)
    assert s.state(s._t)["water"] == pytest.approx(45.0, abs=0.2)
    assert run.records[0]["actual_start"] == pytest.approx(0.4, abs=0.15)  # measured, from the end


def test_a_pour_that_begins_before_the_end_while_a_dip_is_open_keeps_its_own_t0() -> None:
    # The tare at 4.4 s is still open at the end (5.0 s), the pour began at
    # 4.6 s: before the end, so t0 is where it began (as before).
    s, T = _stream(350.0, [(4.4, 0.0)], ramp=(4.5, 6.0, 45.0), after=14.0)
    run = s._run
    assert run is not None
    assert run.t0 == pytest.approx(T + 4.6, abs=0.15)
    assert s.state(s._t)["water"] == pytest.approx(45.0, abs=0.2)


def test_a_pour_just_after_the_end_without_an_open_dip_keeps_its_own_t0() -> None:
    # Nothing waited for a dip: the pour that began a moment after the end
    # (the timer started between two frames) is the run's start as before.
    s = _session(350.0)
    s.frames_expected = True
    t = 1000.0
    for _ in range(40):
        s.feed(t, 350.0, 0.0)
        t = round(t + 0.1, 3)
    T = t
    s.timer(T + 0.04, True)
    nxt = T + 0.25
    while t < T + 14.0:
        while nxt <= t:
            s.tick(nxt)
            nxt = round(nxt + 0.25, 3)
        rel = t - T
        s.feed(t, round(350.0 + (min(45.0, (rel - 5.0) * 6.0) if rel >= 5.0 else 0.0), 1), 0.0)
        t = round(t + 0.1, 3)
    run = s._run
    assert run is not None
    assert run.t0 == pytest.approx(T + 5.1, abs=0.02)
    assert s.state(s._t)["water"] == pytest.approx(45.0, abs=0.2)


def test_a_pour_that_begins_before_the_countdown_ends_keeps_its_own_t0() -> None:
    s, T = _stream(350.0, [], ramp=(2.0, 6.0, 45.0), after=12.0)
    run = s._run
    assert run is not None
    assert run.t0 == pytest.approx(T + 2.0, abs=0.15)


# ------------------------------------------------------------------ R4-3


def _short_run(**kw) -> Stream:
    """A weighed dose, the timer started, a bloom of 45 g and the timer
    stopped after 8 s of a run, under ``min_duration`` 15 s: discarded."""
    s = Stream(doses=wide(min_duration=15.0), **kw)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(2.0)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended is not None and ended["discard"] == pv.DISCARD_SHORT
    assert s.state()["phase"] in (pv.PHASE_READY, pv.PHASE_DOSE)
    return s


def test_a_discarded_run_that_the_timer_counts_on_goes_on_and_is_stored_new() -> None:
    s = _short_run()
    s.hold(20.0)
    s.session.timer(s.t, True)  # no reset: the same run goes on
    state = s.state()
    assert state["phase"] == pv.PHASE_RUNNING and state["countdown"] is False
    s.pour(180, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert ended is not None and "discard" not in ended
    # Nothing was stored before: a new brew, not an update (like the espresso's
    # unaccepted candidate, ``brew.py`` ``_reopen`` / ``_finish``).
    assert not ended.get("updated")
    assert ended["dose"] == 15.0 and ended["dose_known"] is True
    assert ended["water"] == pytest.approx(225.0, abs=0.6)
    assert ended["duration"] > 15.0
    # The dose counts once: it is used up now.
    assert s.session.weighed(s.t) is None


@pytest.mark.parametrize("how", ["reset", "window", "lift", "recipe"])
def test_after_a_reset_the_window_a_lift_or_another_recipe_a_discarded_run_is_gone(how) -> None:
    s = _short_run()
    if how == "reset":
        s.session.timer(s.t, False, True)
        s.hold(2.0)
    elif how == "window":
        s.hold(WINDOW + 1.0)
    elif how == "lift":
        s.hold(2.0, -300.0)
        s.hold(3.0, 0.0)
        s.hold(2.0, 15.0)
        s.hold(6.0, 15.0)
    else:
        s.session.configure(config(ONE, name="Another", dose_source="setting"))
        s.hold(2.0)
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True, how


def test_a_discarded_run_by_hand_is_not_continued() -> None:
    s = Stream(doses=wide(min_duration=15.0))
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(1.0)
    s.session.finish(s.t)  # "Done" while it is too short
    assert s.session.take_ended()["discard"]
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


def test_a_discarded_run_of_the_brew_switch_is_not_continued() -> None:
    s = Stream(doses=wide(min_duration=15.0))
    s.weigh()
    assert s.session.start_manual(s.t, s.session.weight)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(2.0)
    s.session.timer(s.t, True)
    s.session.timer(s.t, False)  # the timer's stop ends it, but it was the switch's
    assert s.session.take_ended()["discard"]
    s.session.timer(s.t, True)
    assert s.state()["countdown"] is True


def test_a_discarded_run_that_survives_a_reload_is_stored_new_not_as_an_update() -> None:
    n = _restored(_short_run())
    n.hold(2.0, 60.0)
    n.session.timer(n.t, False, initial=True)
    n.session.timer(n.t, True)
    assert n.state()["phase"] == pv.PHASE_RUNNING
    n.pour(180, 7.5)
    n.hold(3.0)
    n.session.timer(n.t, False)
    ended = n.session.take_ended()
    assert ended is not None and "discard" not in ended and not ended.get("updated")


# ------------------------------------------------------------------ R4-4


def _restored(s: Stream) -> Stream:
    exported = json.loads(json.dumps(s.session.export(s.t)))
    n = Stream(t=s.t + 5.0, doses=wide(min_duration=15.0))
    assert n.session.restore(exported, n.t) is True
    return n


def _stopped_run() -> Stream:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, False)
    assert s.session.take_ended() is not None
    return s


@pytest.mark.parametrize("stored", [True, False])
def test_a_lift_after_a_reload_in_the_pause_ends_the_possibility(stored) -> None:
    # R4-4: the dripper lifted after the reload: a count on is a new start (the
    # espresso's ``_interrupted`` after its restore).
    s = _stopped_run() if stored else _short_run()
    n = _restored(s)
    n.hold(2.0, s.w)
    n.session.timer(n.t, False, initial=True)  # seen stopped, not reset
    n.hold(2.0, -300.0)  # dripper and server lifted
    n.hold(3.0, 0.0)
    n.session.timer(n.t, True)
    assert n.state()["countdown"] is True and n.session.running is False


def test_a_lift_of_a_few_grams_after_a_reload_ends_the_possibility_too() -> None:
    s = _stopped_run()
    n = _restored(s)
    n.hold(2.0, s.w)
    n.session.timer(n.t, False, initial=True)
    n.hold(2.0, s.w - 6.0)  # RESET_DROP is 5 g
    n.session.timer(n.t, True)
    assert n.state()["countdown"] is True


def test_a_restored_run_without_a_last_weight_survives_a_frame() -> None:
    s = _stopped_run()
    exported = json.loads(json.dumps(s.session.export(s.t)))
    exported["resume"]["run"]["last_raw"] = None
    n = Stream(t=s.t + 5.0)
    assert n.session.restore(exported, n.t) is True
    n.hold(1.0, 0.0)  # a frame: nothing to compare with, nothing breaks
    n.session.timer(n.t, False, initial=True)
    n.session.timer(n.t, True)
    assert n.state()["phase"] == pv.PHASE_RUNNING


@pytest.mark.parametrize("stored", [True, False])
def test_without_a_lift_the_restored_run_goes_on(stored) -> None:
    s = _stopped_run() if stored else _short_run()
    n = _restored(s)
    n.hold(2.0, s.w)
    n.session.timer(n.t, False, initial=True)
    n.session.timer(n.t, True)
    assert n.state()["phase"] == pv.PHASE_RUNNING


# ------------------------------------------------------------------ R4-2


def test_a_continued_run_keeps_its_update_through_a_reload() -> None:
    s = _stopped_run()
    s.hold(5.0)
    s.session.timer(s.t, True)
    s.pour(10, 7.5)
    exported = json.loads(json.dumps(s.session.export(s.t)))
    n = Stream(t=s.t + 4.0)
    assert n.session.restore(exported, n.t) is True
    n.w = s.w
    n.hold(1.0)
    n.session.timer(n.t, True, initial=True)
    n.hold(1.0)
    n.session.timer(n.t, False)
    ended = n.session.take_ended()
    assert ended is not None and ended["updated"] is True


def test_a_run_that_was_not_continued_is_not_an_update_after_a_reload() -> None:
    s = Stream()
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(100, 7.5)
    exported = json.loads(json.dumps(s.session.export(s.t)))
    n = Stream(t=s.t + 4.0)
    assert n.session.restore(exported, n.t) is True
    n.w = s.w
    n.hold(1.0)
    n.session.timer(n.t, True, initial=True)
    n.hold(1.0)
    n.session.timer(n.t, False)
    ended = n.session.take_ended()
    assert ended is not None and not ended.get("updated")


def test_the_flag_of_a_continued_run_survives_a_reload_in_the_next_pause_too() -> None:
    s = _stopped_run()
    s.hold(5.0)
    s.session.timer(s.t, True)
    s.hold(2.0)
    s.session.timer(s.t, False)
    assert s.session.take_ended()["updated"] is True
    n = _restored(s)
    n.hold(2.0, s.w)
    n.session.timer(n.t, False, initial=True)
    n.session.timer(n.t, True)
    n.hold(2.0)
    n.session.timer(n.t, False)
    assert n.session.take_ended()["updated"] is True


# ------------------------------------------------------------------ R4-8


def test_a_continued_step_does_not_carry_the_end_weight_of_the_stop() -> None:
    s = _stopped_run()
    s.hold(5.0)
    s.session.timer(s.t, True)
    state = s.state()
    assert state["phase"] == pv.PHASE_RUNNING
    current = [x for x in state["steps"] if x["state"] == "current"]
    assert current and current[0]["end_weight"] is None
