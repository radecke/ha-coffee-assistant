"""Flow controller 1.1.6b1 (decision 0071): in a flow phase entered after a
pause the first raise is capped at FLOW_FIRST_RAISE_MAX profile % points when
the flow is below FLOW_FIRST_RAISE_SHARE of the target.

Pure tests (no Home Assistant), synthetic frames through ``Feed``.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_flow_regler_t1 import Feed, _after_pause_run  # noqa: E402
from throttle_sim import pf, tm  # noqa: E402

TARGET = 3.0
CAP = 4.0  # profile % points (decision 0071); literal so the tests run on the base


def _trickle(level: float, start: float = 4.0):
    """4 g/s in the first second, nothing until ``start``, then a flat
    ``level`` (the residual trickle before the water front arrives)."""

    def fn(t: float) -> float:
        if t <= 1.0:
            return 4.0
        return 0.0 if t < start else level

    return fn


def _raises(feed: Feed, lo: float = 4.0, f: float = 0.0):
    """(time, step in profile %) of every raise from ``lo`` on (``f``: pump minimum)."""
    out, prev = [], None
    for t, p in feed.commands:
        if prev is not None and t > lo and p > prev + 1e-9:
            out.append((t, pf.profile_percent(p, f) - pf.profile_percent(prev, f)))
        prev = p
    return out


def test_the_constants() -> None:
    assert pf.FLOW_FIRST_RAISE_MAX == CAP
    assert pf.FLOW_FIRST_RAISE_SHARE == 0.6


def test_after_a_pause_a_flat_trickle_gives_a_first_raise_of_at_most_4_points() -> None:
    feed = Feed(_after_pause_run(TARGET), _trickle(0.5))
    feed.until(12.0)
    raises = _raises(feed)
    assert raises
    assert 0 < raises[0][1] <= CAP + 1e-6


def test_a_flow_at_or_above_06_of_the_target_is_not_capped() -> None:
    # 2.0 g/s = 0.67 x target; the cap would give 4 points.
    feed = Feed(_after_pause_run(TARGET), _trickle(2.0))
    feed.until(12.0)
    raises = _raises(feed)
    assert raises
    assert raises[0][1] > CAP + 1e-6


def test_the_second_raise_is_not_capped() -> None:
    feed = Feed(_after_pause_run(TARGET), _trickle(0.5))
    feed.until(16.0)
    raises = _raises(feed)
    assert len(raises) >= 2
    assert raises[0][1] <= CAP + 1e-6
    assert raises[1][1] > CAP + 1e-6


def test_a_phase_without_a_pause_before_it_is_not_capped() -> None:
    prof = pf.parse_profile({"label": "T", "type": "pro", "phases": [
        {"name": "P", "duration": 4, "pump": 30},
        {"name": "F", "duration": 40, "pump": {"target": "flow", "flow": TARGET}}]})
    run = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0),
                        model=tm.ThrottleModel())
    feed = Feed(run, _trickle(1.0, start=1.0))  # a flat flow of 1.0 g/s (< 0.6 x target)
    feed.power = 30.0  # the power phase's command is in effect
    feed.until(14.0)
    raises = _raises(feed)
    assert raises
    assert raises[0][1] > CAP + 1e-6


def test_the_cap_resets_on_the_next_phase_entry() -> None:
    """Two flow phases, each after a pause: the first raise of each is capped
    (the second raise of the first phase is not)."""
    prof = pf.parse_profile({"label": "T", "type": "pro", "phases": [
        {"name": "S", "duration": 1, "pump": 100},
        {"name": "P1", "duration": 3, "pump": 0},
        {"name": "F1", "duration": 14, "pump": {"target": "flow", "flow": TARGET}},
        {"name": "P2", "duration": 3, "pump": 0},
        {"name": "F2", "duration": 30, "pump": {"target": "flow", "flow": TARGET}}]})
    run = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0),
                        model=tm.ThrottleModel(), full_flow=15.0)

    def flow(t: float) -> float:
        if t <= 1.0:
            return 4.0
        if t < 4.0:
            return 0.0
        if t < 18.0:
            return 0.5  # first phase: a trickle
        if t < 21.0:
            return 0.0  # the second pause
        return 0.5

    feed = Feed(run, flow)
    feed.until(32.0)
    first_phase = [s for t, s in _raises(feed) if t < 18.0]
    second_phase = [s for t, s in _raises(feed, lo=21.0)]
    assert len(first_phase) >= 2 and second_phase
    assert first_phase[0] <= CAP + 1e-6
    assert first_phase[1] > CAP + 1e-6
    assert second_phase[0] <= CAP + 1e-6


def _run(pump_min: float, step: float, low: float = 0.0, target: float = TARGET):
    prof = pf.parse_profile({"label": "T", "type": "pro", "phases": [
        {"name": "S", "duration": 1, "pump": 100},
        {"name": "P", "duration": 3, "pump": {"target": "pause"}},
        {"name": "F", "duration": 40, "pump": {"target": "flow", "flow": target}}]})
    return pf.ProfileRun(prof, pump_min=pump_min, grid=tm.PowerGrid(low, 100.0, step),
                         model=tm.ThrottleModel(), full_flow=15.0)


@pytest.mark.parametrize("pump_min, step, low", [(0.0, 10.0, 0.0), (40.0, 5.0, 0.0), (10.0, 5.0, 0.0)])
def test_on_a_coarse_grid_the_first_raise_is_one_step_not_nothing_and_not_uncapped(
    pump_min: float, step: float, low: float
) -> None:
    feed = Feed(_run(pump_min, step, low), _trickle(0.5))
    feed.until(18.0)
    raises = _raises(feed, f=pump_min)
    assert len(raises) >= 2
    step_profile = step / (100.0 - pump_min) * 100.0
    # exactly one grid step (each case: a step is larger than the 4-point cap);
    # never nothing and never the uncapped 15 points
    assert raises[0][1] == pytest.approx(step_profile, abs=1e-6)
    assert 0 < raises[0][1] < pf.FLOW_STEP_MAX - 1e-6
    assert raises[1][1] > raises[0][1]  # the second raise is the full one


def test_the_cap_is_4_profile_points_with_a_pump_minimum() -> None:
    """Step 1: the cap is 4 profile points (not 4 physical points) at F = 40 and 10."""
    for f in (40.0, 10.0):
        feed = Feed(_run(f, 1.0), _trickle(0.5))
        feed.until(12.0)
        first = _raises(feed, f=f)[0][1]
        assert first == pytest.approx(CAP, abs=0.5 / (100.0 - f) * 100.0 + 1e-6)


def test_an_uncapped_first_raise_also_ends_the_cap() -> None:
    """A first raise at 0.6 x the target or more is uncapped and ends the cap:
    a later raise with a flow below 0.6 x the target is not capped."""
    run = _run(0.0, 1.0)
    feed = Feed(run, _trickle(2.0))  # 0.67 x target: uncapped
    feed.until(12.0)
    assert _raises(feed)[0][1] > CAP + 1e-6
    assert run._flow_first_raise_done  # noqa: SLF001
    before = run.command
    t = feed.t + 10.0
    run.last_change_t = None
    out = run._flow_control(run.phase, t, 30.0, 0.5, before)  # noqa: SLF001
    assert pf.profile_percent(out, 0.0) - pf.profile_percent(before, 0.0) > CAP + 1e-6


@pytest.mark.parametrize("share, capped", [(0.6 - 0.01, True), (0.6, False)])
def test_the_boundary_at_06_of_the_target(share: float, capped: bool) -> None:
    run = _run(0.0, 1.0)
    feed = Feed(run, _trickle(0.5))
    feed.until(4.0)
    run.command, run.last_change_t = 30.0, None
    flow = round(share * TARGET, 6)
    out = run._flow_control(run.phase, 40.0, 30.0, flow, 30.0)  # noqa: SLF001
    step = pf.profile_percent(out, 0.0) - 30.0
    assert (step <= CAP + 1e-6) is capped
