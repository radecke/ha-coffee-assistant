"""Fix round 3 of the pour-over feedback run (1.1.0b3): no jump to the ready
table while a pour that began at the end of the countdown is judged (D260), a
small standing offset in the countdown does not back-date the clock of the pour
that follows (D261), and the first frame of an excursion at the countdown's end
is judged like any other (D262)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402

CD = pv.COUNTDOWN_SECONDS


def _started() -> tuple[Stream, float]:
    s = Stream(ONE)
    s.weigh(15.0)
    t = s.t
    s.session.timer(s.t, True)
    return s, t


@pytest.mark.parametrize("lead", [0.0, 0.3, 0.6, 0.9])
def test_a_pour_beginning_just_before_the_end_never_shows_the_ready_phase(lead) -> None:
    """D260: while the excursion at the end is judged the state is still the
    countdown (at 0), never ``ready`` without one; then the run, no gap."""
    s, t_timer = _started()
    s.hold(CD - lead)
    seen = []
    for _ in range(40):
        s.w += 1.0 if s.w < 60.0 else 0.0
        s.frame(7.5)
        st = s.state()
        seen.append((st["phase"], st["countdown"], st["countdown_left"]))
    assert seen[-1][0] == "running"
    for phase, countdown, left in seen:
        assert phase == "running" or (countdown is True and left is not None and left >= 0.0), seen
        assert left is None or left >= 0.0
    waiting = [x for x in seen if x[0] != "running"]
    assert all(x[2] == 0.0 for x in waiting if x[2] is not None and x[2] < 0.1)


@pytest.mark.parametrize("off", [0.8, 2.0])
def test_a_standing_offset_does_not_back_date_the_pour_that_follows(off) -> None:
    """D261: 0.8 / 2.0 g stand from 1 s; the pour begins 3.5 s after the start:
    t0 is there (not at the offset), and the offset stays in the water."""
    s, t_timer = _started()
    s.hold(1.0)
    s.hold(2.5, 15.0 + off)
    t_pour = s.t
    s.pour(45, 7.5)
    s.hold(1.0)
    run = s.session._run  # noqa: SLF001
    assert run is not None and s.state()["phase"] == "running"
    assert run.t0 == pytest.approx(t_pour, abs=0.25)
    assert s.state()["water"] == pytest.approx(45.0 + off, abs=0.4)  # D230


def test_a_standing_offset_alone_leaves_the_water_in_the_run() -> None:
    s, t_timer = _started()
    s.hold(1.0)
    s.hold(CD + 2.0, 17.0)
    state = s.state()
    assert state["phase"] == "running"
    assert state["water"] == pytest.approx(2.0, abs=0.2)


def test_a_source_that_writes_on_change_dates_the_pour_after_the_offset() -> None:
    """The offset frame is held until the pour's first frame (no frame in
    between): the clock still starts with the pour, not with the offset."""
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    t_timer = s.t
    s.session.feed(round(t_timer + 1.0, 3), 17.0)
    s.session.tick(round(t_timer + 2.0, 3))
    s.session.tick(round(t_timer + 3.0, 3))
    t_pour = round(t_timer + 3.5, 3)
    w = 17.0
    for i in range(1, 51):
        w += 0.75
        s.session.feed(round(t_pour + i * 0.1, 3), w)
    run = s.session._run  # noqa: SLF001
    assert run is not None
    assert run.t0 == pytest.approx(t_pour + 0.1, abs=0.15)


def _feed(s, seconds, weight):
    """Frames only (no tick in between: a tick on the end of the countdown
    would begin the run before the spike's first frame)."""
    for _ in range(round(seconds * 10)):
        s.session.feed(s.t, weight, None)
        s.t = round(s.t + 0.1, 3)


@pytest.mark.parametrize("grams,seconds", [(20.0, 0.3), (35.0, 0.3), (6.0, 0.5), (3.0, 0.3)])
def test_the_first_frame_of_a_spike_right_at_the_end_is_no_phantom_water(grams, seconds) -> None:
    """D262: the excursion's first frame is the first one after the countdown
    ends: it is judged first, and its return is no tare."""
    s, t_timer = _started()
    _feed(s, CD, 15.0)  # the frames up to the end: the next one is the first after it
    assert s.t == pytest.approx(t_timer + CD, abs=1e-6)
    _feed(s, seconds, 15.0 + grams)
    _feed(s, 3.0, 15.0)
    state = s.state()
    assert state["phase"] == "running"
    assert state["water"] == pytest.approx(0.0, abs=0.2)
    assert s.session._run.t0 == pytest.approx(t_timer + CD, abs=0.15)  # noqa: SLF001
