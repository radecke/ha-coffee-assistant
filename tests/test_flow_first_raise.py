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


def _raises(feed: Feed, lo: float = 4.0):
    """(time, step in profile %) of every raise from ``lo`` on."""
    out, prev = [], None
    for t, p in feed.commands:
        if prev is not None and t > lo and p > prev + 1e-9:
            out.append((t, pf.profile_percent(p, 0.0) - pf.profile_percent(prev, 0.0)))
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
        if t < 21.0 + 0.0:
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
