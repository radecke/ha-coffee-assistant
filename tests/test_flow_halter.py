"""Flow controller 1.1.4b1: after a pause the power is raised only when the
flow estimate is flat (a 3 s window), at the latest 9 s after the phase start.

Pure tests (no Home Assistant). The real brews of 2026-12-04 run through the
integration's signal path (sample filter, flow estimator, profile run); the
rest is synthetic frames, also with the scale's timer key and with a scale
that sends its first frames late (start sequence: unknown, then a value).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_flow_regler_t1 import Feed, _after_pause_run, _ramp  # noqa: E402
from throttle_sim import pf, sm, tm  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
DATA = json.loads((FIXTURES / "flow_halter_2026-12-04.json").read_text())


# ------------------------------------------------------------- the constants


def test_the_constants_and_the_steady_pair_keep_their_values() -> None:
    assert (pf.FLOW_FLAT_WINDOW, pf.FLOW_FLAT_MIN_SPAN) == (3.0, 2.5)
    assert (pf.FLOW_FLAT_RANGE_MAX, pf.FLOW_FLAT_SLOPE_MAX) == (0.6, 0.3)
    assert pf.FLOW_RISE_MAX == 9.0
    # The steady pair keeps its 4 s values.
    assert (tm.PAIR_LONG, tm.PAIR_LONG_MIN_SPAN, tm.PAIR_LONG_RANGE_MAX, tm.PAIR_SLOPE_MAX) == (
        4.0, 3.5, 0.8, 0.3,
    )


def _pts(values, t0=0.0, dt=0.3):
    return [(t0 + i * dt, v) for i, v in enumerate(values)]


def test_flat_flow_is_one_function_for_the_pair_and_the_hold() -> None:
    flat = _pts([2.0, 2.1, 2.0, 1.9, 2.0, 2.1, 2.0, 2.0, 1.9, 2.0, 2.0])  # 3 s
    args_pair = (tm.PAIR_LONG_MIN_SPAN, tm.PAIR_LONG_RANGE_MAX, tm.PAIR_SLOPE_MAX)
    args_hold = (pf.FLOW_FLAT_MIN_SPAN, pf.FLOW_FLAT_RANGE_MAX, pf.FLOW_FLAT_SLOPE_MAX)
    assert tm.flat_flow(flat, *args_hold)
    assert not tm.flat_flow(flat, *args_pair)  # 3.0 s span < 3.5 s: the pair needs 4 s
    assert pf.flat_flow is tm.flat_flow


def test_a_standing_estimate_after_a_run_up_is_not_flat() -> None:
    """The estimate of the brew of 15:49: a run-up, then 0.8 s still."""
    run_up = [0.6, 0.9, 1.2, 1.5, 1.8, 2.03, 2.08, 2.08, 2.08, 2.08]
    assert not tm.flat_flow(_pts(run_up), 2.5, 0.6, 0.3)


def test_a_valley_or_few_points_are_not_flat() -> None:
    valley = [2.5, 2.3, 2.1, 2.0, 2.0, 2.0, 2.1, 2.3, 2.5, 2.6]
    # The range of this one is 0.6000000000000001: the range check alone rejects it.
    assert not tm.flat_flow(_pts(valley, dt=0.3), 2.5, 0.6, 0.3)
    assert not tm.flat_flow(_pts([2.0] * 7, dt=0.45), 2.5, 0.6, 0.3)  # 7 < 2 x 4 points
    assert not tm.flat_flow([], 2.5, 0.6, 0.3)
    assert tm.flat_flow(_pts([2.0] * 10, dt=0.3), 2.5, 0.6, 0.3)


def test_a_valley_inside_the_range_is_not_flat_because_of_its_halves() -> None:
    """Range 0.5 g/s (inside the 0.6 limit) and a slope of 0 over the whole
    window: only the slopes of the two halves (-0.33 and +0.33 g/s^2) reject
    it. A valley of half the depth (halves at +-0.17) is flat."""

    def v(depth: float) -> list[tuple[float, float]]:
        down = [2.0 - depth * i / 5 for i in range(6)]
        return _pts(down + down[-2::-1], dt=0.3)  # 11 points over 3.0 s

    deep, shallow = v(0.5), v(0.25)
    values = [f for _, f in deep]
    assert max(values) - min(values) <= 0.6
    assert abs(tm.ls_slope(deep)) < 1e-9
    assert not tm.flat_flow(deep, 2.5, 0.6, 0.3)
    assert tm.flat_flow(shallow, 2.5, 0.6, 0.3)


# ------------------------------------------- the brew of 15:49 (real frames)


def _replay(name: str, tick: float = 0.25):
    """A real brew through the signal path: frames at their times, the clock
    ticks of the integration in between; the commands are not fed back
    (open loop: the recorded flow stays the recorded one)."""
    brew = DATA["brews"][name]
    kw = {"pump_min": DATA["pump_min"], "grid": tm.PowerGrid(0.0, 100.0, 1.0),
          "model": tm.ThrottleModel(), "dose": DATA["dose"], "full_flow": DATA["full_flow"]}
    if brew["recipe_pair"]:
        kw["recipe_pair"] = tuple(brew["recipe_pair"])
        kw["model_min"] = brew["model_min"]
    run = pf.ProfileRun(pf.parse_profile(DATA["profile"]), **kw)
    real = brew["power_v113"]
    first_tick = real[1][0] + 0.005  # the pause entry is a tick of the integration
    events = [(t, "f", w) for t, w in brew["frames"]]
    events += [(first_tick + tick * k, "t", None) for k in range(-40, int(40 / tick))]
    events.sort(key=lambda e: (e[0], e[1]))
    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    out, power, last, flow = [], 100.0, None, None
    for t, kind, w in events:
        if t > real[-1][0] - 0.2:
            break
        if t < real[0][0] - 0.001:
            continue
        if kind == "f":
            for a, b, shift in filt.feed(t, w):
                flow, last = est.feed(a, b, shift), (a, b)
            new = run.update(t, last[1] if last else None, flow, power, fresh=True)
        else:
            new = run.update(t, last[1] if last else None, flow, power, fresh=False)
        if new is not None:
            out.append((round(t, 2), new))
            power = new
    return out, run


def test_the_brew_of_1549_is_not_raised_the_first_correction_lowers() -> None:
    """1.1.3 raised 52 -> 66 % at 12.90 s (the estimate stood at 2.08 for
    0.8 s, its slope fell to 0.36). Now nothing is raised in the first 9 s of
    the phase; the first correction lowers the power: 52 -> 50 % at 15.2 s."""
    out, run = _replay("stall")
    assert run.flow_phases[0]["source"] == pf.FLOW_START_RECIPE
    start = [c for c in out if c[0] >= 8.0][0]
    assert start == pytest.approx((8.75, 52.0), abs=0.01)
    after = [c for c in out if c[0] > start[0]]
    first = after[0]
    assert first[1] < start[1]
    assert first[0] == pytest.approx(15.2, abs=0.3)
    assert first[1] == 50.0
    phase_start = start[0]
    assert all(p <= start[1] for t, p in out if start[0] <= t < phase_start + pf.FLOW_RISE_MAX)


def test_a_brew_without_the_stall_is_corrected_as_before() -> None:
    """The brew of 14:15 (no recipe pair, flow from 100 %): the first
    correction is a lowering in both versions, at the same time."""
    out, _run = _replay("clean")
    start = [c for c in out if c[0] >= 8.0][0]
    assert start[1] == 60.0
    after = [c for c in out if c[0] > start[0]]
    assert after[0] == pytest.approx((14.54, 59.0), abs=0.01)


# ----------------------------------------------------- synthetic estimates


def _stall(t: float) -> float:
    """A run-up of 0.6 g/s^2 from 4.0 s to 2.0 g/s, 1.3 s still, then on to 3.0."""
    if t <= 1.0:
        return 4.0
    if t < 4.0:
        return 0.0
    if t < 7.33:
        return 0.6 * (t - 4.0)
    if t < 8.6:
        return 2.0
    return min(3.0, 2.0 + 0.6 * (t - 8.6))


def test_a_standing_estimate_holds_the_raise() -> None:
    """The estimate stands still at 2.0 for 1.3 s (slope 0 over 1.2 s: 1.1.3
    raised at 8.5 s); the window of 3 s still holds the run-up."""
    r = _after_pause_run(3.0)
    feed = Feed(r, _stall)
    feed.until(6.0)
    start_power = feed.power
    feed.until(10.3)
    assert feed.power == start_power
    feed.until(14.0)
    assert feed.power == start_power  # the flow reached 3.0 g/s: nothing to raise


def test_a_flat_flow_releases_the_raise_at_once() -> None:
    """A flow that settles at 2.0 g/s from 6.0 s (target 3.0): the window is
    flat at about 8.6 s, long before the backstop (13.0 s)."""
    r = _after_pause_run(3.0)
    feed = Feed(r, _ramp(4.0, 1.0, 2.0))
    feed.until(6.0)
    start_power = feed.power
    feed.until(8.0)
    assert feed.power == start_power  # 1.1.3: raised at 7.5 s
    feed.until(11.0)
    assert feed.power > start_power
    first = min(t for t, p in feed.commands if p > start_power)
    assert 8.0 < first < 10.5


def test_the_backstop_releases_after_nine_seconds() -> None:
    """A flow that never settles (it rises all the time): the raise comes at
    13.0 s, 9 s after the phase start."""
    r = _after_pause_run(8.0)
    feed = Feed(r, _ramp(4.0, 0.3, 20.0))
    feed.until(6.0)
    start_power = feed.power
    feed.until(12.75)
    assert feed.power == start_power
    feed.until(14.0)
    first = min(t for t, p in feed.commands if p > start_power)
    assert first == pytest.approx(13.0, abs=0.3)


def test_a_lowering_works_while_the_raise_is_held() -> None:
    """Target 1.0 g/s, the estimate runs up and stands still: lowered at 7.5 s."""
    r = _after_pause_run(1.0)
    feed = Feed(r, _stall)
    feed.until(6.0)
    start_power = feed.power
    feed.until(9.0)
    assert feed.power < start_power
    assert min(t for t, p in feed.commands if t > 6.0 and p < start_power) == pytest.approx(7.5, abs=0.3)


def test_without_a_pause_a_standing_estimate_is_not_held() -> None:
    prof = pf.parse_profile({"label": "T", "type": "pro", "phases": [
        {"name": "P", "duration": 4, "pump": 100},
        {"name": "F", "duration": 40, "pump": {"target": "flow", "flow": 8.0}}]})
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=15.0)
    feed = Feed(r, _ramp(1.5, 0.6, 2.0))  # runs up, then stands at 2.0 from 2.8 s
    feed.until(9.0)
    start = [c for c in feed.commands if c[0] >= 4.0 - 1e-9][0]
    raised = [c for c in feed.commands if c[0] > start[0] and c[1] > start[1]]
    assert raised and raised[0][0] == pytest.approx(start[0] + pf.FLOW_WAIT, abs=0.3)


# ------------------------------------- the timer key and the start sequence


def _signal_run(flow_fn, step=None, spike=None, first_frame=0.0, dt=0.3, t_end=20.0):
    """Frames through the sample filter and the flow estimator; ``step``:
    (time, grams) the weight jumps for good (the timer key), ``spike``: the
    same for two frames only. Returns the commands and the flow estimates."""
    prof = pf.parse_profile({"label": "T", "type": "pro", "phases": [
        {"name": "S", "duration": 1, "pump": 100},
        {"name": "P", "duration": 3, "pump": 0},
        {"name": "F", "duration": 40, "pump": {"target": "flow", "flow": 3.0}}]})
    r = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0),
                      model=tm.ThrottleModel(), full_flow=15.0)
    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    power, w, t = 100.0, 0.0, 0.0
    cmds, estimates = [], []
    r.update(0.0, None, None, power)  # the start sequence: nothing known yet
    while t < t_end:
        t = round(t + dt, 3)
        w += flow_fn(t) * dt
        if t < first_frame:
            new = r.update(t, None, None, power, fresh=False)
        else:
            shown = w
            if step and t >= step[0]:
                shown += step[1]
            if spike and spike[0] <= t < spike[0] + 2 * dt:
                shown += spike[1]
            new = None
            for a, b, shift in filt.feed(t, round(shown, 2)):
                f = est.feed(a, b, shift)
                estimates.append((a, f))
                new = r.update(a, b, f, power)
        if new is not None:
            power = new
            cmds.append((t, new))
    return cmds, estimates


def _raises(cmds, lo=4.5, hi=13.0):
    prev = None
    out = []
    for t, p in cmds:
        if prev is not None and p > prev and lo < t < hi:
            out.append(t)
        prev = p
    return out


@pytest.mark.parametrize(
    "kw",
    [
        {},
        {"step": (7.0, 3.5)},
        {"step": (7.0, -3.5)},
        {"step": (5.5, 3.5)},
        {"spike": (7.0, 4.0)},
    ],
    ids=["no-key", "key+3.5@7", "key-3.5@7", "key+3.5@5.5", "spike+4@7"],
)
def test_timer_key_during_the_hold_a_raise_follows_only_a_flat_window(kw) -> None:
    """The timer key makes a step of 3.5 g or a spike of two frames in the
    weight; the estimate then is no flat flow for 3 s. Every raise in the
    first 9 s after the pause finds the estimates of the last 3 s inside a
    range of 0.6 g/s, and a raise follows before the backstop is over.
    (The case key+3.5@7 runs as in 1.1.3: the step first lowers the power;
    it is a case of "unchanged", not of the hold.)"""
    cmds, estimates = _signal_run(_ramp(4.0, 1.0, 2.0), **kw)
    raises = _raises(cmds)
    assert raises, "the controller releases when the key's disturbance has left the window"
    for t in raises:
        window = [f for ft, f in estimates if t - 3.0 - 1e-9 <= ft <= t]
        assert max(window) - min(window) <= pf.FLOW_FLAT_RANGE_MAX + 1e-9, (t, window)
    assert raises[0] < 13.0 + 0.4


@pytest.mark.parametrize(
    ("step", "lowest"),
    [((7.0, 3.5), 37.0), ((7.0, -3.5), 50.0), ((5.5, 3.5), 50.0)],
    ids=["key+3.5@7", "key-3.5@7", "key+3.5@5.5"],
)
def test_a_step_of_the_timer_key_is_raised_only_after_it_left_the_window(step, lowest) -> None:
    """A step of the weight that is still inside the 3 s window holds the
    raise: the first raise comes at least FLOW_FLAT_WINDOW s after the step
    (1.1.3 raised at 7.8 s in two of the three cases). The key moves the
    power down at most by one correction step (key+3.5@7: 50 -> 37 %, as in
    1.1.3), and the lowest value does not fall further."""
    cmds, _estimates = _signal_run(_ramp(4.0, 1.0, 2.0), step=step)
    raises = _raises(cmds)
    assert raises
    assert raises[0] >= step[0] + 3.0 - 1e-9  # the window of the hold
    start = [p for t, p in cmds if t > 4.0][0]
    low = min(p for t, p in cmds if t > 4.0)
    assert low == lowest
    assert start - low <= pf.FLOW_STEP_MAX


def test_the_start_sequence_unknown_then_a_value() -> None:
    """The scale sends nothing for the first 6.5 s of the shot (state
    unknown), then frames: a flow known for less than 2.5 s is not flat, so
    the raise waits (1.1.3 raised at the first estimate after the wait)."""
    cmds, estimates = _signal_run(_ramp(4.0, 1.0, 2.0), first_frame=6.5)
    first_estimate = estimates[0][0]
    raises = _raises(cmds)
    assert raises
    assert raises[0] >= first_estimate + pf.FLOW_FLAT_MIN_SPAN - 1e-9
    assert raises[0] < 13.0 + 0.4


# --------------- the three checks of ``flat_flow`` through the hold itself


def _polyline(points):
    """A flow that is 4 g/s in the first second, 0 until the first point,
    then the line through ``points`` (time, g/s), constant after the last."""

    def fn(t: float) -> float:
        if t <= 1.0:
            return 4.0
        if t < points[0][0]:
            return 0.0
        for (t1, v1), (t2, v2) in zip(points, points[1:]):  # noqa: B905
            if t < t2:
                return v1 + (v2 - v1) * (t - t1) / (t2 - t1)
        return points[-1][1]

    return fn


def _first_raise(flow_fn, shown=None) -> float:
    """The first raise (shot time s) after the phase start (target 3.0 g/s,
    the estimate stays below it)."""
    feed = Feed(_after_pause_run(3.0), flow_fn)
    if shown is not None:
        feed.flow_shown = shown
    feed.until(6.0)
    start_power = feed.power
    feed.until(18.0)
    return min(t for t, p in feed.commands if p > start_power)


def test_a_valley_in_the_estimate_holds_the_raise() -> None:
    """After a run-up the estimate dips by 0.55 g/s and comes back (a
    range inside 0.6 g/s, a slope of 0 over the 3 s): only the slopes of the
    halves hold the raise until the valley has left the window. Without the
    check of the halves the raise comes at 8.5 s, with it at 9.25 s."""
    first = _first_raise(_polyline([(4.0, 0.0), (6.0, 2.0), (6.5, 2.0), (7.25, 1.45), (8.0, 2.0), (30.0, 2.0)]))
    assert first >= 9.0


def test_a_run_up_that_slows_down_holds_the_raise_by_its_slope() -> None:
    """The estimate runs up by 1.0 g/s^2 to 2.0 g/s and then creeps up by
    0.38 g/s^2 for 1.5 s (range inside 0.6 g/s, slope of the 3 s inside 0.3
    g/s^2): the half-window slope of 0.38 is above the limit of 0.3 and holds
    the raise until 9.5 s (a limit of 0.45 raises at 9.0 s)."""
    first = _first_raise(_polyline([(4.0, 0.0), (6.0, 2.0), (7.5, 2.0 + 0.38 * 1.5), (30.0, 2.57)]))
    assert first >= 9.25


def test_an_estimate_known_for_less_than_the_minimum_span_holds_the_raise() -> None:
    """The scale sends no value until 6.0 s (start sequence), then a flat 2.0
    g/s: 8 frames over 1.75 s would do for the count, but the span must be
    2.5 s. The first raise comes at 8.5 s (a minimum span of 1.5 s raises at
    7.75 s)."""
    first = _first_raise(lambda t: 4.0 if t <= 1.0 else (0.0 if t < 4.0 else 2.0), shown=lambda t: None if t < 6.0 else 2.0)
    assert first >= 6.0 + 2.5 - 1e-9
