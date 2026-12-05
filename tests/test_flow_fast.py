"""Fast flow estimate, controller wait and flow exits (1.2.0a3, decision 0072).

Pure tests (no Home Assistant): ``FastFlowEstimator``, ``ThrottleModel``'s
additive store fields, ``ProfileRun(fast_flow=True)`` on the simulated machine
of ``tests/throttle_sim.py``. The before/after tables are
``tests/sim/flow_latency_sim.py``.
"""

from __future__ import annotations

import json
import random
import statistics
from pathlib import Path

import pytest

from throttle_sim import Shot, pf, run_profile, sm, tm

FRAME_RANGES = {"10Hz": (0.08, 0.12), "5Hz": (0.18, 0.22), "3.6Hz": (0.2, 0.35)}


def _frames(flow: float, seconds: float, frame: tuple[float, float], seed: int = 1,
            noise: float = 0.08, start: float = 0.0):
    """Scale frames of a steady pour: (t, weight rounded to 0.1 g)."""
    rng = random.Random(seed)
    t, out = start, []
    while t < start + seconds:
        out.append((round(t, 3), round(flow * (t - start) + rng.gauss(0.0, noise), 1)))
        t += rng.uniform(*frame)
    return out


def test_estimator_needs_its_frames_and_reads_a_steady_pour() -> None:
    est = sm.FastFlowEstimator()
    values = [est.feed(t, w) for t, w in _frames(2.0, 4.0, FRAME_RANGES["5Hz"])]
    assert values[: sm.FAST_FLOW_MIN_FRAMES - 1] == [None] * (sm.FAST_FLOW_MIN_FRAMES - 1)
    steady = [v for v in values[10:] if v is not None]
    assert abs(statistics.fmean(steady) - 2.0) < 0.15
    assert est.noise is not None and 0.0 < est.noise < 0.3


def test_estimator_follows_a_step_faster_than_the_two_second_estimate() -> None:
    """A flow step at t = 5 s: the fast estimate is within 0.3 g/s of the new
    flow earlier than the 2 s Theil-Sen estimate (the point of the change)."""
    fast, slow = sm.FastFlowEstimator(), sm.FlowEstimator()
    rng = random.Random(3)
    t, w = 0.0, 0.0
    reached = {"fast": None, "slow": None}
    while t < 12.0:
        dt = rng.uniform(0.18, 0.22)
        w += (1.0 if t < 5.0 else 3.0) * dt
        t += dt
        f = fast.feed(t, round(w + rng.gauss(0, 0.05), 1))
        s = slow.feed(t, round(w + rng.gauss(0, 0.05), 1))
        for key, value in (("fast", f), ("slow", s)):
            if t > 5.0 and reached[key] is None and value is not None and abs(value - 3.0) < 0.3:
                reached[key] = t - 5.0
    assert reached["fast"] is not None and reached["slow"] is not None
    assert reached["slow"] - reached["fast"] >= 0.3, reached


def test_a_timer_button_spike_does_not_reach_the_flow_the_run_acts_on() -> None:
    """Operator event (decision: real recorder shape): pressing the scale's timer
    button puts a spike of 3-4 g on the weight for two frames. The tighter
    filter (``FAST_FLOW_JUMP``) holds the frames back; the estimate stays on
    the pour's flow."""
    filt = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    est = sm.FastFlowEstimator()
    flows = []
    for i, (t, w) in enumerate(_frames(2.0, 8.0, FRAME_RANGES["5Hz"], noise=0.05)):
        if i in (22, 23):
            w = round(w + 3.4, 1)  # the press: two frames up
        for ft, fw, shift in filt.feed(t, w):
            value = est.feed(ft, fw, shift)
            if i >= 20 and value is not None:
                flows.append(value)
    assert flows and max(flows) < 2.9 and min(flows) > 1.2, (min(flows), max(flows))


@pytest.mark.xfail(strict=True, reason="S4 follow-up (D85): guard needs real recorder sequences with marked timer-button presses")
def test_a_two_frame_timer_button_event_of_2_5_to_3_5_g_does_not_move_the_acted_on_flow() -> None:
    """Operator event, real recorder shape (review S4): the timer button puts
    2-3.5 g on the weight for TWO frames at 4-5 frames per s. Both frames pass
    the filters (a rise inside 2 g + 5 g/s x dt) or the first is dropped and
    the second passes alone after a longer gap; the median slope of six frames
    (breakdown 29 %) went to 0-5 g/s for 1-2 frames (2.0 g at 3.6 Hz still leaves 2 of 252 runs outside, not claimed). Judged on the flow the run
    acts on (None counts as holding): within 1.2-2.8 g/s of the pour's 2.0."""
    bad = []
    for rate in ("10Hz", "5Hz", "3.6Hz"):
        for grams in (2.5, 3.0, 3.5):
            for seed in range(1, 8):
                for start in (20, 22, 25):
                    filt = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
                    est = sm.FastFlowEstimator()
                    for i, (t, w) in enumerate(
                        _frames(2.0, 8.0, FRAME_RANGES[rate], seed=seed, noise=0.05)
                    ):
                        if start <= i < start + 2:
                            w = round(w + grams, 1)
                        for ft, fw, shift in filt.feed(t, w):
                            value = est.feed(ft, fw, shift)
                            if i >= 15 and value is not None and not 1.2 <= value <= 2.8:
                                bad.append((rate, grams, seed, start, round(value, 2)))
    assert not bad, (len(bad), bad[:5])


def test_a_confirmed_level_change_restarts_the_fast_window() -> None:
    """A cup placed (the first filter confirms the new level): the older frames
    say nothing about the flow now; the window restarts and reads the pour's
    flow again after its frames (no step of the level left in it)."""
    filt = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    est = sm.FastFlowEstimator()
    values = []
    for i, (t, w) in enumerate(_frames(2.0, 8.0, FRAME_RANGES["5Hz"], noise=0.05)):
        if i >= 20:
            w = round(w + 30.0, 1)  # the cup is placed: the level stays
        for ft, fw, shift in filt.feed(t, w):
            values.append(est.feed(ft, fw, shift))
    assert all(v is None or 1.2 <= v <= 2.8 for v in values), values
    assert values[-1] is not None and abs(values[-1] - 2.0) < 0.5


def test_a_vibration_fall_back_is_left_out() -> None:
    filt = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    est = sm.FastFlowEstimator()
    out = []
    for i, (t, w) in enumerate(_frames(2.0, 8.0, FRAME_RANGES["5Hz"], noise=0.05)):
        if i % 9 == 4:
            w = round(w - 2.6, 1)  # the pump's vibration (0.3-3.2 g falls)
        for ft, fw, shift in filt.feed(t, w):
            value = est.feed(ft, fw, shift)
            if i >= 15 and value is not None:
                out.append(value)
    assert abs(statistics.fmean(out) - 2.0) < 0.25 and max(out) < 2.7


def test_clumped_frames_after_a_backlog_make_no_flow() -> None:
    est = sm.FastFlowEstimator()
    for t, w in _frames(2.0, 3.0, FRAME_RANGES["5Hz"]):
        est.feed(t, w)
    before = est.flow
    now = 3.2
    # Six frames arriving at the same instant (a BLE backlog), weights from
    # the pour's own line: no pair closer than FAST_FLOW_MIN_DT counts.
    for i in range(6):
        est.feed(now, round(2.0 * (3.0 + 0.2 * (i + 1)), 1))
    assert est.flow is not None and abs(est.flow - (before or 0.0)) < 1.0


def test_model_store_is_additive_and_old_stores_load() -> None:
    model = tm.ThrottleModel()
    assert model.to_dict() == {"gamma": model.gamma, "p": model.p, "count": 0}  # nothing measured
    assert model.flow_lag == tm.FLOW_LAG_START == 1.5
    for delay in (0.8, 1.0, 1.2):
        assert model.learn_flow_delay(delay)
    assert abs(model.flow_lag - (1.0 + tm.FLOW_LAG_ALLOWANCE)) < 1e-9
    model.learn_dead_time(1.3)
    data = model.to_dict()
    assert data["flow_delays"] == [0.8, 1.0, 1.2] and data["dead_time"] == 1.3
    again = tm.ThrottleModel.from_dict(data)
    assert again.flow_delays == [0.8, 1.0, 1.2] and again.dead_time == 1.3
    assert again.copy().flow_delays == [0.8, 1.0, 1.2]
    # An old store (no new fields) loads with the start values.
    old = tm.ThrottleModel.from_dict({"gamma": 1.4, "p": 0.5, "count": 5})
    assert old.gamma == 1.4 and old.flow_lag == 1.5 and old.dead_time is None
    # Junk is ignored, implausible delays are refused, only the last 7 count.
    junk = tm.ThrottleModel.from_dict(
        {"gamma": 1.4, "p": 0.5, "count": 5, "flow_delays": ["x", None, 1.0], "dead_time": "no"}
    )
    assert junk.flow_delays == [1.0] and junk.dead_time is None
    assert not model.learn_flow_delay(-0.1) and not model.learn_flow_delay(float("nan"))
    for _ in range(20):
        model.learn_flow_delay(3.9)
    assert len(model.flow_delays) == tm.FLOW_LAG_SAMPLES
    assert model.flow_lag == tm.FLOW_LAG_MAX  # clamped
    model.reset()
    assert model.flow_lag == 1.5 and model.dead_time is None


def test_the_next_throttle_shot_starts_from_the_learned_dead_time() -> None:
    model = tm.ThrottleModel()
    shot = tm.ShotThrottle(target_time=30.0, floor=10.0, pump_min=10.0, model=model,
                           stop_model=sm.StopModel(), grid=tm.PowerGrid(0.0, 100.0, 1.0))
    assert not shot.dead_time_known and shot._dead_capped() == tm.DEAD_TIME_MAX  # noqa: SLF001
    model.learn_dead_time(0.9)
    later = tm.ShotThrottle(target_time=30.0, floor=10.0, pump_min=10.0, model=model,
                            stop_model=sm.StopModel(), grid=tm.PowerGrid(0.0, 100.0, 1.0))
    assert later.dead_time_known and later._dead_capped() == 0.9  # noqa: SLF001


# ---------------------------------------------------------------- the run


def _exit_run(kind: str, rate: str, fast: bool, seed: int):
    if kind == "gte":
        phases = [
            {"name": "P1", "duration": 25.0, "pump": 100,
             "targets": [{"type": "flow", "operator": "gte", "value": 1.8}]},
            {"name": "End", "duration": 3.0, "pump": 100},
        ]
    else:
        phases = [
            {"name": "P1", "duration": 9.0, "pump": 100},
            {"name": "Low", "duration": 20.0, "pump": 30,
             "targets": [{"type": "flow", "operator": "lte", "value": 0.8}]},
            {"name": "End", "duration": 3.0, "pump": 100},
        ]
    profile = pf.parse_profile({"label": "Exit", "type": "pro", "phases": phases})
    shot = Shot(seed=seed, gamma_true=1.0, pump_dead_time=0.3, floor=10.0, dead_zone=10.0,
                pump_min=10.0, step=1.0, target=None, frame=FRAME_RANGES[rate], max_time=36.0,
                puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=3.0)
    res = run_profile(shot, profile, model=tm.ThrottleModel(), full_flow=5.4, fast_flow=fast)
    idx = 1 if kind == "gte" else 2
    exited = next((p[0] for p in res.phases if p[1] == idx and p[3] == "flow"), None)
    limit = 1.8 if kind == "gte" else 0.8
    t_from = 0.0 if kind == "gte" else 9.0
    cross = next(
        (t for t, q in res.true_flows
         if t >= t_from and ((q >= limit) if kind == "gte" else (q <= limit and t > 11.0))),
        None,
    )
    return exited, cross


def test_the_flow_exit_comes_at_least_half_a_second_earlier() -> None:
    """The fast estimate and the 0.5 s hold: the exit follows the true
    crossing at least 0.5 s earlier than with the 2 s estimate and the 1 s hold,
    at the scale's real 4-5 frames per s. 5 Hz: at least 0.5 s; the slow end
    (0.2-0.35 s frames, 3.6 Hz) gains less (0.50 s over the whole table of
    ``flow_latency_sim.py``, this small sample at least 0.35 s)."""
    for rate, least in (("5Hz", 0.5), ("3.6Hz", 0.35)):
        gains = []
        for kind in ("gte", "lte"):
            for seed in (1, 2, 3, 4, 5, 6):
                old_exit, old_cross = _exit_run(kind, rate, False, seed)
                new_exit, new_cross = _exit_run(kind, rate, True, seed)
                if None in (old_exit, new_exit, old_cross, new_cross):
                    continue
                gains.append((old_exit - old_cross) - (new_exit - new_cross))
        assert len(gains) >= 3
        assert statistics.fmean(gains) >= least, (rate, gains)


def test_a_run_without_fast_flow_keeps_its_old_wait_and_hold() -> None:
    """Without ``fast_flow`` (every caller before 1.2.0a3) nothing changed."""
    run = pf.ProfileRun(pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "a", "duration": 10, "pump": {"target": "flow", "flow": 2.0}}]}))
    assert run._flow_wait() == pf.FLOW_WAIT  # noqa: SLF001
    fast = pf.ProfileRun(pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "a", "duration": 10, "pump": {"target": "flow", "flow": 2.0}}]}), fast_flow=True)
    assert fast._flow_wait() == tm.FLOW_LAG_START + sm.FAST_FLOW_WINDOW  # noqa: SLF001
    assert fast._flow_wait() < pf.FLOW_WAIT  # noqa: SLF001


def test_a_jump_of_the_weight_holds_the_controller_and_the_exits() -> None:
    """A jump above FLOW_JUMP_GRAMS in the estimate's window (a stray frame
    that passed the filters): no flow to act on until it has left the window."""
    profile = pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "a", "duration": 30, "pump": {"target": "flow", "flow": 2.0},
         "targets": [{"type": "flow", "operator": "gte", "value": 1.0}]}]})
    run = pf.ProfileRun(profile, fast_flow=True)
    t, w = 0.0, 0.0
    run.update(0.0, 0.0, 0.0, 100.0, flow_fast=None)
    for _ in range(8):
        t += 0.2
        w += 0.1
        run.update(t, w, 0.0, 100.0, flow_fast=0.5, flow_span=1.25)
    # a frame that jumps 4 g down (the timer button's return from a spike)
    t += 0.2
    run.update(t, w - 4.0, 0.0, 100.0, flow_fast=3.0, flow_span=1.25)
    assert run._ctl_flow(t) is None  # noqa: SLF001
    assert run.index == 0  # the exit's 3.0 g/s reading was not acted on
    for _ in range(12):
        t += 0.2
        w += 0.1
        run.update(t, w - 4.0, 0.0, 100.0, flow_fast=0.5, flow_span=1.25)
    assert run._ctl_flow(t) == 0.5  # noqa: SLF001 - the jump left the window


FIXTURES = Path(__file__).parent / "fixtures"


def _real_brews() -> dict[str, list[tuple[float, float]]]:
    live = json.loads((FIXTURES / "live_2026-11-21.json").read_text())
    out = {
        f"live{i}": [(p[0], p[1]) for p in b["profile"]]
        for i, b in enumerate(live["brews_store"]["data"]["brews"])
    }
    halter = json.loads((FIXTURES / "flow_halter_2026-12-04.json").read_text())
    for name, b in halter["brews"].items():
        out[f"halter_{name}"] = [(t, w) for t, w in b["frames"]]
    return out


@pytest.mark.parametrize("name", ["live0", "live1", "halter_stall", "halter_clean"])
def test_the_fast_flow_has_an_estimate_on_every_frame_of_real_brews(name: str) -> None:
    """D85: real scale frames (stair-steps of 2 g, single-frame rises and
    returns) through the filter and the estimator. From 1.5 s after the weight
    leaves zero every frame has an estimate (a guard that withholds it on such
    frames holds the controller and restarts the exit hold; c7c0633 had none
    on 9 of 52 frames of live0 and 2 of 61 of live1)."""
    frames = _real_brews()[name]
    filt = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    est = sm.FastFlowEstimator()
    start = next(t for t, w in frames if w > 1)
    missing = []
    for t, w in frames:
        for ft, fw, shift in filt.feed(t, w):
            value = est.feed(ft, fw, shift)
            if ft > start + 1.5 and value is None:
                missing.append(round(ft, 1))
    assert not missing, missing
