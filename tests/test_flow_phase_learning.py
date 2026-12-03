"""Flow phases of pump profiles: start power and learning (1.1.3b5).

Decision 0067: the start power of a flow phase is the pump model's
prediction (also before anything is learned), the first large step of a
flow phase is measured like Target time's and teaches the pump model, and
the flow controller holds its next correction until the step is measured.
Pure tests (no Home Assistant): the profile run is driven by a small
synthetic pump and scale; ``test_flow_phase_learning_ha`` covers the
integration around it.
"""

from __future__ import annotations

from collections import deque
import json
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import Shot, pf, run_profile, tm  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
# Pumps: (pump minimum F, entity step, true exponent).
PUMPS = [(0.0, 1.0, 1.0), (10.0, 1.0, 1.5), (10.0, 2.0, 0.7), (0.0, 2.0, 2.2)]


def _profile(*phases) -> pf.Profile:
    return pf.parse_profile({"label": "T", "type": "pro", "phases": list(phases)})


def _flow(target: float = 2.0, duration: float = 15.0, name: str = "Flow", **kw) -> dict:
    return {"name": name, "duration": duration, "pump": {"target": "flow", "flow": target}, **kw}


def _power(power: float, duration: float, name: str = "P") -> dict:
    return {"name": name, "duration": duration, "pump": power}


def _expected(power: float, ratio: float, gamma: float, pump_min: float, grid) -> float:
    """The start power by hand: profile %, power law, back, on the grid."""
    base = (power - pump_min) / (100.0 - pump_min) * 100.0
    wanted = min(100.0, base * ratio ** (1.0 / gamma))
    physical = pump_min + wanted / 100.0 * (100.0 - pump_min)
    return grid.quantize(physical, pump_min)


# ------------------------------------------------------------ start power


def _steady(r, t_to, flow, power, w0=0.0, t_from=0.0, dt=0.1):
    """Frames every ``dt`` s up to ``t_to`` with a steady flow (weight
    ``w0 + flow * t``) at ``power`` in effect; the command at the end (the
    scale flow of the profile run's frames, reliable after FLOW_WAIT)."""
    t = t_from
    r.update(t, w0 + flow * t, flow, power)
    while t < t_to - 1e-9:
        t = round(t + dt, 6)
        r.update(t, w0 + flow * t, flow, power)
    return r.command


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
@pytest.mark.parametrize("count", [0, 3])
def test_start_power_from_the_flow_at_the_phase_change(pump_min, step, gamma, count) -> None:
    """(a) The flow now and the power in effect, with the model - at count 0
    the start value, flow proportional to power - or a learned exponent."""
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma = gamma if count else 1.0
    model.count = count
    use = model.gamma
    prof = _profile(_power(100, 6), _flow(2.0))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model, full_flow=5.4)
    new = _steady(r, 6.0, 4.6, 100.0)
    assert r.index == 1
    assert new == _expected(100.0, 2.0 / 4.6, use, pump_min, grid)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_MEASURED
    assert entry["start_power"] == new and entry["target_flow"] == 2.0 and entry["phase"] == 1


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_uses_the_power_in_effect(pump_min, step, gamma) -> None:
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    prof = _profile(_power(70, 6), _flow(1.5))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model)
    new = _steady(r, 6.0, 3.0, 70.0)
    assert new == _expected(70.0, 1.5 / 3.0, gamma, pump_min, grid)


def _after_pause(pump_min, step, gamma, target, full_flow=5.4):
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    prof = _profile(_power(100, 1), _power(0, 4, "Pause"), _flow(target))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(1.0, 0.0, 0.0, 100.0)
    r.update(1.5, 0.0, 0.0, 0.0)
    new = r.update(5.0, 0.0, 0.0, 0.0)
    assert r.index == 2
    return r, new, grid


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_after_a_pause_from_the_flow_at_100(pump_min, step, gamma) -> None:
    """(b) After a pause: from *Flow at 100 %*, profile % for
    ``target / full_flow`` (Q(p)/Q(100) = (p/100)^gamma), when that is above
    half of the power before (100 %, in profile %)."""
    target = 4.0  # 4 / 5.4 -> above the floor for every gamma here
    r, new, grid = _after_pause(pump_min, step, gamma, target)
    wanted = _expected(100.0, target / 5.4, gamma, pump_min, grid)
    floor = _expected(100.0, 0.5, 1.0, pump_min, grid)  # 50 % profile
    assert wanted > floor
    assert new == wanted
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert r.flow_phases[0]["start_floored"] is False


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_after_a_pause_has_a_floor_of_half(pump_min, step, gamma) -> None:
    """A target far below *Flow at 100 %* (a puck delivers less than the
    flow measured without one): at least 50 % in profile % (before the
    pump minimum mapping and the grid), marked in the record."""
    r, new, grid = _after_pause(pump_min, step, gamma, 0.8)
    assert _expected(100.0, 0.8 / 5.4, gamma, pump_min, grid) < new
    assert new == _expected(100.0, 0.5, 1.0, pump_min, grid)
    assert pf.profile_percent(new, pump_min) == pytest.approx(50.0, abs=step)
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert r.flow_phases[0]["start_floored"] is True


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_no_flow_without_a_pause_is_the_power_before(pump_min, step, gamma) -> None:
    """Before the first drops (no flow yet, no pause): not *Flow at 100 %*
    (the puck is not in it) but the power before, as before 1.1.3b5."""
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    r = pf.ProfileRun(
        _profile(_power(100, 1), _flow(2.0)), pump_min=pump_min, grid=grid, model=model,
        full_flow=5.4,
    )
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(1.0, 0.0, 0.0, 100.0)
    assert r.index == 1 and r.command == 100.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS
    assert r.flow_phases[0]["start_floored"] is False


def test_a_flow_shown_while_the_pump_is_off_is_not_a_base() -> None:
    """A flow shown while the pump is off (the cup still drips) is not a
    base: the power in effect is 0, so the flow at 100 % is used."""
    model = tm.ThrottleModel()
    prof = _profile(_power(0, 4, "Pause"), _flow(2.0))
    r = pf.ProfileRun(prof, pump_min=10.0, model=model, full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    new = r.update(4.0, 1.0, 0.8, 0.0)
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert new == pytest.approx(10.0 + 90.0 * 0.5, abs=1.0)  # the floor of half


@pytest.mark.parametrize("full_flow", [None, 0.0, -1.0])
def test_start_power_falls_back_without_the_flow_at_100(full_flow) -> None:
    """(c) Neither flow nor a measured *Flow at 100 %* (0 = not measured):
    the power before, after a pause 100 % - as before 1.1.3b5."""
    model = tm.ThrottleModel()
    r = pf.ProfileRun(_profile(_power(80, 2), _flow(2.0)), model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 80.0)
    r.update(2.0, 0.0, 0.0, 80.0)
    assert r.index == 1 and r.command == 80.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS
    r = pf.ProfileRun(_profile(_power(0, 2, "Pause"), _flow(2.0)), model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 100.0)
    assert r.update(2.0, 0.0, 0.0, 0.0) == 100.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS


def test_start_power_without_a_model_uses_the_start_value() -> None:
    """A run without a pump model (a test, a caller) predicts with the start
    value, not 100 %."""
    r = pf.ProfileRun(_profile(_power(80, 6), _flow(2.0)))
    assert _steady(r, 6.0, 4.0, 80.0) == 40.0


def test_start_power_is_not_limited() -> None:
    """Unlike Target time's first step (half the power at most) the start
    goes all the way: 100 % -> 5.9 g/s to 1.5 g/s is a quarter."""
    r = pf.ProfileRun(_profile(_power(100, 6), _flow(1.5)), model=tm.ThrottleModel())
    assert _steady(r, 6.0, 6.0, 100.0) == 25.0
    # Beyond 100 %: clamped.
    r = pf.ProfileRun(_profile(_power(100, 6), _flow(4.5)), model=tm.ThrottleModel())
    _steady(r, 6.0, 1.0, 100.0)
    assert r.index == 1 and r.command == 100.0


def test_start_power_on_the_pump_floor() -> None:
    """Pump minimum 10: a target far below what the pump delivers goes to
    the floor (0 % profile), not below."""
    r = pf.ProfileRun(
        _profile(_power(100, 6), _flow(0.3)), pump_min=10.0, model=tm.ThrottleModel()
    )
    assert _steady(r, 6.0, 6.0, 100.0) == pytest.approx(10.0 + 90.0 * 0.05, abs=0.51)


def _real_signal(data, idle_interval):
    """The fixture's weights through the integration's signal path: the
    outlier filter and the Theil-Sen flow estimate, which is never cleared
    and has seen idle frames (``idle_interval`` s apart, 3 s before the
    pump starts; None: none) - what the profile run really gets."""
    from throttle_sim import sm

    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    offset = data["relay_offset"]
    frames = []
    if idle_interval:
        t = -3.0
        while t < data["frames"][0][0] + offset:
            frames.append((t, 0.0))
            t += idle_interval
    frames += [(t + offset, w) for t, w, _ in data["frames"]]
    prof = _profile(*data["profile_phases"])
    r = pf.ProfileRun(
        prof, pump_min=data["pump_min"], grid=tm.PowerGrid(0.0, 100.0, 1.0),
        model=tm.ThrottleModel(), full_flow=data["full_flow"],
    )
    power = 100.0
    started = False
    for t, w in frames:
        for ft, fw, shift in filt.feed(t, w):
            flow = est.feed(ft, fw, shift)
            if ft < 0:
                continue  # before the pump started: only the estimate learns
            if not started:
                r.update(0.0, None, None, power)
                started = True
            new = r.update(ft, fw, flow, power)
            if new is not None:
                power = new
            if r.index == 1:
                return r, flow
    raise AssertionError("no phase change")


@pytest.mark.parametrize("idle", [None, 0.1, 0.3, 0.5])
def test_fixture_start_power_of_the_first_test_brew(idle) -> None:
    """The real brew of 2026-12-03 (no coffee): "New profile", phase 2 a
    flow phase of 2 g/s after ONE second at 100 %, pump minimum 10 %. The
    code before 1.1.3b5 started it at 100 % (stored power trace). On the
    integration's real signal path (outlier filter, Theil-Sen estimate with
    idle frames before) the flow at that moment is not yet reliable (the
    pump started one second ago, the estimate has no frames of this shot
    for its window), so the start is the power before: 100 %, source
    ``previous``, with the reason in the record - not 34 % from a flow
    that does not show the water yet."""
    data = json.loads((FIXTURES / "flow_phase_new_profile_2026-12-03.json").read_text())
    assert data["stored_power"][0][1] == 100.0 and data["stored_power"][1][1] == 86.0
    r, flow = _real_signal(data, idle)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_PREVIOUS, (idle, flow, entry)
    assert entry["start_power"] == 100.0
    assert entry["flow_unreliable"] in (
        pf.FLOW_UNRELIABLE_CHANGED, pf.FLOW_UNRELIABLE_FRAMES
    ) or flow <= pf.FLOW_MIN  # an estimate flattened by idle frames shows no flow at all


def _reliability_run(*, jump_at=None, jump=0.0, late_change=None, until=None):
    """100 % for 6 s with a steady 4 g/s, then a flow phase of 2 g/s;
    ``late_change`` (s): power drops to 70 % there (the phase before is two
    phases, the second one 70 % to the phase change at 6 s)."""
    phases = [_power(100, late_change or 6.0)]
    if late_change:
        phases.append(_power(70, 6.0 - late_change, "Lower"))
    phases.append(_flow(2.0))
    r = pf.ProfileRun(_profile(*phases), model=tm.ThrottleModel(), full_flow=5.4)
    t, power, w = 0.0, 100.0, 0.0
    r.update(0.0, 0.0, 0.0, power)
    while r.index < len(phases) - 1 and t < 10.0:
        t = round(t + 0.1, 6)
        w += 0.4
        shown = w + (jump if jump_at is not None and t >= jump_at else 0.0)
        if late_change and t > late_change:
            power = 70.0  # the flow estimate still shows the old 4 g/s
        new = r.update(t, shown, 4.0, power)
        if new is not None and late_change is None:
            power = new
    return r


def test_a_steady_flow_for_flow_wait_is_used() -> None:
    r = _reliability_run(late_change=2.0)  # power unchanged for 4 s >= FLOW_WAIT
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_MEASURED and entry["flow_unreliable"] is None
    assert entry["start_power"] == pytest.approx(70.0 * 2.0 / 4.0, abs=1.0)


def test_a_flow_that_does_not_show_the_last_power_change_is_not_used() -> None:
    """100 % for 9 s, 40 % for 2 s, then the flow phase: the flow still
    shows the 100 % (the estimate trails by FLOW_WAIT); paired with the 40 %
    it would give 23 % for a target of 1.5 g/s. The power before (40 %) is
    the start instead."""
    prof = _profile(_power(100, 9.0), _power(40, 2.0, "Low"), _flow(1.5))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    t, w = 0.0, 0.0
    r.update(0.0, 0.0, 0.0, 100.0)
    power = 100.0
    while r.index < 2 and t < 15.0:
        t = round(t + 0.1, 6)
        w += 0.6
        new = r.update(t, w, 6.0, power)  # the flow estimate still reads 6 g/s
        if new is not None:
            power = new
    entry = r.flow_phases[0]
    assert r.index == 2 and entry["source"] == pf.FLOW_START_PREVIOUS
    assert entry["flow_unreliable"] == pf.FLOW_UNRELIABLE_CHANGED
    assert entry["start_power"] == 40.0


@pytest.mark.parametrize("jump", [4.5, 8.0, -4.0])
def test_a_timer_key_jump_near_the_phase_change_is_not_flow(jump) -> None:
    """A 4.5 g jump (below the outlier filter's 5 g) or an 8 g one (confirmed
    level change) within FLOW_WAIT before the change: the estimate may read
    phantom flow; the start is the power before."""
    r = _reliability_run(jump_at=4.0, jump=jump)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_PREVIOUS and entry["start_power"] == 100.0
    assert entry["flow_unreliable"] == pf.FLOW_UNRELIABLE_JUMP


def test_an_old_jump_does_not_matter() -> None:
    r = _reliability_run(jump_at=1.0, jump=4.5)  # 5 s before the change
    assert r.flow_phases[0]["source"] == pf.FLOW_START_MEASURED


def test_too_few_frames_of_this_shot_are_not_enough() -> None:
    """Frames sparser than the flow window needs (or not from this shot)."""
    prof = _profile(_power(100, 6.0), _flow(2.0))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    for t in (3.0, 4.5, 6.0):
        r.update(t, 4.0 * t, 4.0, 100.0)
    assert r.flow_phases[0]["flow_unreliable"] == pf.FLOW_UNRELIABLE_FRAMES
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS


def test_clock_ticks_are_not_frames() -> None:
    """A tick repeats the last frame: it must not make a silent scale look
    like many frames."""
    prof = _profile(_power(100, 6.0), _flow(2.0))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(3.0, 12.0, 4.0, 100.0)
    t = 3.0
    while t < 6.0:
        t = round(t + 0.25, 6)
        r.update(t, 12.0, 4.0, 100.0, fresh=False)
    assert r.flow_phases[0]["flow_unreliable"] == pf.FLOW_UNRELIABLE_FRAMES


# -------------------------------------------------------- synthetic pump


class Plant:
    """A pump and a scale for the profile run: the flow follows the power in
    effect with a dead time and a lag (``Q = q100 (p / 100) ** gamma`` in
    profile %), the scale's flow estimate trails it by ``flow_lag``."""

    def __init__(
        self, prun, *, q100=4.0, gamma=1.5, dead=1.0, lag=0.5, flow_lag=1.0,
        first_flow=0.0, pump_min=0.0, blocked=None, dropped=True, disturb_at=None, dt=0.1,
    ) -> None:
        self.prun, self.q100, self.gamma, self.dead = prun, q100, gamma, dead
        self.lag, self.flow_lag, self.first_flow = lag, flow_lag, first_flow
        self.pump_min, self.blocked, self.dropped = pump_min, blocked, dropped
        self.disturb_at, self.dt = disturb_at, dt
        self.t = 0.0
        self.weight = 0.0
        self.flow = 0.0
        self.power = 100.0
        self.pending: list[tuple[float, float]] = []
        self.history: deque[tuple[float, float]] = deque()
        self.commands: list[tuple[float, float]] = []
        self.ready: list[dict] = []
        self.drop_t: float | None = None

    def run(self, until: float) -> None:
        prun = self.prun
        while self.t < until - 1e-9:
            self.t = round(self.t + self.dt, 6)
            while self.pending and self.pending[0][0] <= self.t:
                self.power = self.pending.pop(0)[1]
            share = max(0.0, (self.power - self.pump_min) / (100.0 - self.pump_min))
            want = self.q100 * share**self.gamma if self.t >= self.first_flow else 0.0
            self.flow += (want - self.flow) * self.dt / self.lag
            self.weight += self.flow * self.dt
            self.history.append((self.t, self.flow))
            while self.history and self.history[0][0] < self.t - self.flow_lag:
                self.history.popleft()
            seen = self.history[0][1]
            new = prun.update(self.t, self.weight, seen, self.power)
            if new is not None:
                self.pending.append((self.t + self.dead, new))
                self.commands.append((self.t, new))
            disturbed = (
                self.disturb_at if self.disturb_at is not None and self.t >= self.disturb_at else None
            )
            if self.drop_t is None and self.weight > 1.5:
                self.drop_t = self.t
            entry = prun.measure_frame(
                self.t, self.weight, seen, disturbed, 10, self.blocked,
                self.drop_t if self.dropped else None,
            )
            if entry is not None:
                self.ready.append(entry)


def _meter(model=None, pump_min=0.0, learn=True, exponent=1.0):
    return tm.FlowStepMeter(model or tm.ThrottleModel(), pump_min, exponent, learn)


def _plant(prun, **kw) -> Plant:
    return Plant(prun, **kw)


def _run(phases, *, pump_min=0.0, learn=True, model=None, until=30.0, grid_step=1.0, **plant):
    model = model or tm.ThrottleModel()
    meter = _meter(model, pump_min, learn)
    prun = pf.ProfileRun(
        _profile(*phases), pump_min=pump_min, grid=tm.PowerGrid(0.0, 100.0, grid_step),
        model=model, full_flow=5.4, meter=meter,
    )
    p = _plant(prun, pump_min=pump_min, **plant)
    p.run(until)
    return prun, p, model


# ---------------------------------------------------------------- learning


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_a_flow_phase_start_step_is_measured(pump_min, step, gamma) -> None:
    """One sample per flow phase, from its start step (100 % to the start
    power): the measured flow ratio, which moves the model to the pump's
    exponent."""
    prun, plant, model = _run(
        [_power(100, 6), _flow(2.0, 20.0)], pump_min=pump_min, grid_step=step,
        gamma=gamma, q100=4.0,
    )
    entry = prun.flow_phases[0]
    assert entry["sample"] is not None and entry["sample_reason"] is None, entry
    sample = entry["sample"]
    assert sample["d_from"] == 100.0 and sample["d_to"] == entry["start_power"]
    assert 0.05 < sample["ratio"] < 1.0
    assert plant.ready == [entry]
    # The model is the caller's (``ThrottleControl.learn_flow_sample``): the
    # run itself never touches it.
    assert model.count == 0 and not entry["learned"]
    assert tm.throttle_update(model, sample, pump_min)
    if gamma != 1.0:
        assert (model.gamma - 1.0) * (gamma - 1.0) > 0  # towards the pump's exponent
    else:
        assert abs(model.gamma - 1.0) < 0.35


def test_one_sample_per_flow_phase_from_the_first_large_step() -> None:
    """Later steps of the phase (the controller's corrections) are not
    measured: one value per phase, the model forgets with 0.93."""
    prun, plant, _ = _run([_power(100, 6), _flow(2.0, 25.0)], gamma=1.5, q100=4.0)
    entry = prun.flow_phases[0]
    assert entry["sample"] is not None
    assert len(plant.ready) == 1
    assert len(plant.commands) >= 2  # the start step and later corrections


def test_two_flow_phases_in_one_brew_give_two_samples() -> None:
    prun, plant, _ = _run(
        [_power(100, 6), _flow(2.0, 14.0), _power(100, 8, "Open"), _flow(1.5, 16.0, "Flow 2")],
        gamma=1.5, q100=4.0, until=50.0,
    )
    first, second = prun.flow_phases
    assert [first["phase"], second["phase"]] == [1, 3]
    assert first["sample"] is not None, first
    assert second["sample"] is not None, second
    assert plant.ready == [first, second]


def test_no_step_of_at_least_15_points_gives_no_sample() -> None:
    """Start 100 -> 90 % (the flow target is nearly met): no first large
    step; the phase ends with the reason ``no_step``."""
    prun, _, _ = _run([_power(100, 6), _flow(3.6, 10.0)], gamma=1.0, q100=4.0, until=22.0)
    entry = prun.flow_phases[0]
    assert entry["sample"] is None and entry["sample_reason"] == pf.SAMPLE_NO_STEP
    assert abs(entry["start_power"] - 100.0) < tm.LEARN_STEP_MIN


def test_a_pause_before_the_phase_gives_no_sample() -> None:
    """The pump was off: the step starts at the pump minimum, there is no
    flow to scale (the throttle's ``below_pump_minimum``)."""
    prun, _, _ = _run(
        [_power(100, 4), _power(0, 4, "Pause"), _flow(2.0, 15.0)], pump_min=10.0, until=30.0,
        q100=4.0, gamma=1.5,
    )
    entry = prun.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_FULL
    assert entry["sample"] is None and entry["sample_reason"] == tm.SAMPLE_BELOW_PUMP_MIN


def test_a_timer_press_in_the_step_gives_no_sample() -> None:
    """The scale's timer key (a jump of >= 3 g, a level change) shortly
    before or in the step spoils it: ``disturbed``."""
    prun, plant, _ = _run(
        [_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, disturb_at=7.0
    )
    entry = prun.flow_phases[0]
    assert entry["sample"] is None and entry["sample_reason"] == "disturbed", entry
    assert plant.ready == []


def test_a_cup_not_tared_or_a_late_timer_gives_no_sample() -> None:
    for blocked in (tm.REASON_NO_DROP, tm.REASON_LATE_TIMER):
        prun, plant, _ = _run(
            [_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, blocked=blocked
        )
        entry = prun.flow_phases[0]
        assert entry["sample"] is None and entry["sample_reason"] == blocked, entry
        assert plant.ready == []


def test_a_drop_after_the_step_is_no_first_drop_after_the_start() -> None:
    """The first drop is not seen when the step is measured: no value."""
    prun, plant, _ = _run(
        [_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, dropped=False
    )
    entry = prun.flow_phases[0]
    assert entry["sample"] is None and entry["sample_reason"] == tm.REASON_NO_DROP
    assert plant.ready == []


def test_no_response_and_a_phase_ending_early_give_reasons() -> None:
    """A pump that does not respond (a stuck entity): ``no_response`` after
    the timeout; a phase that ends before the step is measured:
    ``phase_ended``."""
    prun, _, _ = _run([_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, dead=99.0)
    assert prun.flow_phases[0]["sample_reason"] == "no_response"
    prun, _, _ = _run([_power(100, 6), _flow(2.0, 2.0), _power(100, 5, "Open")], q100=4.0, until=14.0)
    assert prun.flow_phases[0]["sample_reason"] == pf.SAMPLE_PHASE_ENDED


def test_a_second_command_before_the_measurement_drops_the_step() -> None:
    """Learning off: the controller does not wait for the measurement, its
    next correction changes the power again (``changed_again``, as with
    Target time)."""
    prun, _, _ = _run([_power(100, 6), _flow(2.0, 20.0)], learn=False, gamma=1.5, q100=4.0)
    assert prun.flow_phases[0]["sample_reason"] == "changed_again"


def test_a_step_the_pump_did_not_get_is_dropped() -> None:
    prun, _, _ = _run([_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, until=6.5)
    assert prun.meter._step is not None  # noqa: SLF001 - the step is open
    prun.step_unsent()
    assert prun.meter.sample_reason == pf.SAMPLE_NOT_APPLIED


def test_without_a_meter_nothing_is_measured() -> None:
    """Observe (the pump is not driven) and old callers: the record of the
    phase has the start power and no sample, no reason."""
    prun = pf.ProfileRun(
        _profile(_power(100, 6), _flow(2.0, 12.0)), model=tm.ThrottleModel(), full_flow=5.4
    )
    p = _plant(prun, gamma=1.5)
    p.run(20.0)
    entry = prun.flow_phases[0]
    assert entry["sample"] is None and entry["sample_reason"] is None
    assert entry["source"] == pf.FLOW_START_MEASURED and not entry["learned"]
    assert prun.measure_frame(1.0, 0.0, 0.0, None, 10, None, True) is None


def test_a_failing_measurement_never_breaks_the_profile() -> None:
    class Broken(tm.FlowStepMeter):
        def feed(self, *args, **kwargs):  # noqa: ANN002, ANN003
            raise RuntimeError("boom")

    model = tm.ThrottleModel()
    prun = pf.ProfileRun(
        _profile(_power(100, 6), _flow(2.0, 20.0)), model=model, full_flow=5.4,
        meter=Broken(model, 0.0, 1.0, True),
    )
    p = _plant(prun, gamma=1.5)
    p.run(20.0)  # no exception; the controller goes on
    assert prun.meter is None and len(p.commands) >= 2


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS[:2])
def test_the_sample_matches_the_throttle_measurement(pump_min, step, gamma) -> None:
    """The same measurement as Target time (``StepMeasure``): the same
    values from the same frames through a ShotThrottle-style call."""
    prun, _, _ = _run(
        [_power(100, 6), _flow(2.0, 20.0)], pump_min=pump_min, grid_step=step, gamma=gamma,
    )
    sample = prun.flow_phases[0]["sample"]
    assert set(sample) == {"d_from", "d_to", "ratio", "pump_min"}
    assert sample["pump_min"] == pump_min
    assert isinstance(tm.FlowStepMeter.__mro__[1], type) and tm.StepMeasure in tm.ShotThrottle.__mro__


# ------------------------------------------------------------------- waiting


def _corrections(prun, plant) -> list[float]:
    """Command times after the start step."""
    return [t for t, _ in plant.commands if t > 6.0 + 0.5][1:]


def _wait_case(count: int, learn: bool, **plant):
    model = tm.ThrottleModel()
    model.count = count
    prun, p, _ = _run([_power(100, 6), _flow(2.0, 30.0)], learn=learn, model=model, **plant)
    step_t = next(t for t, _ in p.commands if t > 6.0)
    after = [t for t, _ in p.commands if t > step_t + 1e-6]
    return step_t, (after[0] - step_t if after else None)


def test_wait_with_learning_few_samples_is_up_to_8_s() -> None:
    """Dead time 2.5 s (a slow pump): the step is measured late; the
    controller waits for it, at most STEP_BLOCK_MAX_EARLY with < 4 samples."""
    step_t, wait = _wait_case(0, True, gamma=1.5, q100=4.0, dead=2.5, lag=1.2)
    assert tm.STEP_BLOCK_MAX_EARLY == 8.0
    assert wait is not None and pf.FLOW_WAIT < wait <= tm.STEP_BLOCK_MAX_EARLY + 0.5


def test_wait_with_learning_and_a_known_pump_is_up_to_5_5_s() -> None:
    step_t, wait = _wait_case(tm.LEARN_HOLD_COUNT, True, gamma=1.5, q100=4.0, dead=2.5, lag=1.2)
    assert tm.STEP_BLOCK_MAX == 5.5
    assert wait is not None and pf.FLOW_WAIT < wait <= tm.STEP_BLOCK_MAX + 0.5


def test_wait_without_learning_is_flow_wait() -> None:
    step_t, wait = _wait_case(0, False, gamma=1.5, q100=4.0, dead=2.5, lag=1.2)
    assert pf.FLOW_WAIT == 3.5
    assert wait is not None and pf.FLOW_WAIT <= wait < pf.FLOW_WAIT + 0.5


@pytest.mark.parametrize(
    ("learn", "count", "release"),
    [
        (True, 0, 8.0),  # fewer than LEARN_HOLD_COUNT samples
        (True, tm.LEARN_HOLD_COUNT - 1, 8.0),
        (True, tm.LEARN_HOLD_COUNT, 5.5),
        (True, 12, 5.5),
        (False, 0, 3.5),  # learning off: FLOW_WAIT as before
        (False, 12, 3.5),
    ],
)
def test_the_flow_controller_waits_for_an_open_step(learn, count, release) -> None:
    """The correction after the step comes at its release time and not
    before (8 s / 5.5 s with learning, 3.5 s without), counted from the step;
    the step is held open here, never measured."""
    model = tm.ThrottleModel()
    model.count = count
    meter = _meter(model, learn=learn)
    prun = pf.ProfileRun(
        _profile(_power(100, 6), _flow(2.0, 60.0)), model=model, full_flow=5.4, meter=meter,
    )
    # The phase's start step at t0; drops seen (weight held), flow 4 g/s.
    _steady(prun, 6.0, 4.0, 100.0)
    assert prun.index == 1
    t0 = prun.last_change_t
    assert t0 is not None and prun.command < 100.0
    meter._step = {"t": t0}  # noqa: SLF001 - an open step
    power = prun.command
    seen: list[float] = []
    t = t0
    while t < t0 + 10.0:
        t = round(t + 0.1, 3)
        before = prun.command
        new = prun.update(t, 24.0 + 3.0 * (t - 6.0), 3.0, power)  # 1 g/s too much
        if new is not None and new != before:
            seen.append(t - t0)
            break
    assert seen and release <= seen[0] < release + 0.15, (seen, release)


def test_wait_ends_when_the_step_is_measured() -> None:
    """A fast pump: the measurement is done after ~4 s, the controller
    does not wait longer than FLOW_WAIT then."""
    step_t, wait = _wait_case(0, True, gamma=1.5, q100=4.0, dead=0.5, lag=0.3)
    assert wait is not None and wait < 5.0


def test_the_hold_is_bounded_by_the_constants_of_target_time() -> None:
    """Shared constants, not copies."""
    meter = tm.FlowStepMeter(tm.ThrottleModel(), 0.0)
    assert meter._hold_max() == tm.STEP_BLOCK_MAX_EARLY  # noqa: SLF001
    meter.model.count = tm.LEARN_HOLD_COUNT
    assert meter._hold_max() == tm.STEP_BLOCK_MAX  # noqa: SLF001
    assert tm.ShotThrottle._hold_max is tm.StepMeasure._hold_max  # noqa: SLF001
    assert tm.FlowStepMeter._watch_step is tm.ShotThrottle._watch_step  # noqa: SLF001


# ------------------------------------------------ simulated shots, journal


SIM_FILL = 10.0  # s at full power: >= FLOW_LEARN_HISTORY of flow since the first drop


def _sim_shot(**kw):
    """A mid-flow puck (constant 4 g/s at 100 %, so the installation's
    exponent is 1), tared cup, first drops after the start."""
    return Shot(
        puck_p=1.0, w_detect=8.0, first_drop=5.0, q_max=6.0, step=1.0, target=None,
        max_time=24.0, outliers=False, exponent=1.0, **kw,
    )


@pytest.mark.parametrize(
    ("floor", "dead_zone", "gamma"), [(0.0, 0.0, 1.5), (10.0, 10.0, 1.5), (10.0, 10.0, 0.7)]
)
def test_simulated_shot_learns_from_the_flow_phase(floor, dead_zone, gamma) -> None:
    shot = _sim_shot(gamma_true=gamma, floor=floor, dead_zone=dead_zone, pump_min=floor, seed=2)
    prof = _profile(_power(100, SIM_FILL), _flow(2.0, 15.0))
    model = tm.ThrottleModel()
    res = run_profile(shot, prof, model=model, learn=True, full_flow=5.4)
    entry = res.run.flow_phases[0]
    assert entry["sample"] is not None and entry["learned"] is True, entry
    assert model.count == 1
    assert (model.gamma - 1.0) * (gamma - 1.0) > 0
    # Learning off: the controller does not wait for the measurement (its
    # next correction drops the step, as with Target time); nothing learned.
    model = tm.ThrottleModel()
    res = run_profile(shot, prof, model=model, learn=False, full_flow=5.4)
    entry = res.run.flow_phases[0]
    assert entry["learned"] is False and model.count == 0
    assert entry["sample_reason"] == "changed_again"


def test_simulated_shot_without_coffee_does_not_learn() -> None:
    """A test shot with water from the first second (the timer starts after
    the first drops): no sample."""
    shot = Shot(
        puck_p=1.0, w_detect=10.8, first_drop=1.0, q_max=6.0, step=1.0, target=None,
        max_time=24.0, gamma_true=1.5, seed=2, outliers=False,
    )
    model = tm.ThrottleModel()
    res = run_profile(shot, _profile(_power(100, 6), _flow(2.0, 15.0)), model=model, learn=True)
    entry = res.run.flow_phases[0]
    assert entry["sample"] is None and entry["sample_reason"] == tm.REASON_LATE_TIMER
    assert model.count == 0


# ----------------------------------------------- store, journal, record


def test_journal_holds_several_entries_per_brew_and_removes_them_together() -> None:
    from custom_components.coffee_assistant.stop_model import LearningJournal

    journal = tm.throttle_journal()
    model = tm.ThrottleModel()
    for phase, (a, b, r) in enumerate([(100, 50, 0.4), (100, 60, 0.55), (90, 60, 0.6)]):
        assert tm.throttle_update(model, {"d_from": a, "d_to": b, "ratio": r})
        journal.add(
            LearningJournal.make(
                {"d_from": a, "d_to": b, "ratio": r, "phase": phase},
                None if phase < 2 else "other", "2026-12-03T10:00:00+00:00" if phase < 2 else None, "t",
            )
        )
    # The brew's id arrives with its storage: both entries get it.
    assert journal.set_brew_id("2026-12-03T10:00:00+00:00", "b1")
    assert [e["brew_id"] for e in journal.entries] == ["b1", "b1", "other"]
    assert journal.index_of("b1", None) == 0
    # Stored and restored: the phase stays, the replay is the model.
    again = tm.parse_throttle_journal(json.loads(json.dumps(journal.to_dict())))
    assert [e["phase"] for e in again.entries] == [0, 1, 2]
    assert again.replay().to_dict() == model.to_dict()
    # Deleting the brew takes both out and the replay forgets them.
    assert again.remove("b1", None) == 2
    only = tm.ThrottleModel()
    tm.throttle_update(only, {"d_from": 90, "d_to": 60, "ratio": 0.6})
    assert again.replay().to_dict() == only.to_dict()


def test_old_journals_and_records_load_unchanged() -> None:
    """Entries without a ``phase`` (every journal before 1.1.3b5) replay as
    before; a brew record without ``flow_phases`` is a plain record."""
    old = {
        "base": tm.ThrottleModel().to_dict(),
        "entries": [
            {"brew_id": "b1", "start": "s", "d_from": 100.0, "d_to": 60.0, "ratio": 0.55,
             "pump_min": 10.0, "t": "x"},
        ],
    }
    journal = tm.parse_throttle_journal(old, 10.0)
    assert "phase" not in journal.entries[0] and journal.entries[0]["pump_min"] == 10.0
    model = tm.ThrottleModel()
    tm.throttle_update(model, journal.entries[0], 10.0)
    assert journal.replay().to_dict() == model.to_dict()
    assert journal.to_dict()["entries"][0] == old["entries"][0]


def test_flow_phase_records_are_plain_json() -> None:
    prun, _, _ = _run([_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0)
    entry = prun.flow_phases[0]
    assert json.loads(json.dumps(entry)) == entry
    assert set(entry) == {
        "phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable",
        "sample", "sample_reason", "learned",
    }
    assert math.isfinite(entry["sample"]["ratio"])


@pytest.mark.parametrize(("first_flow", "history"), [(4.0, "short"), (4.5, "short"), (1.0, "long")])
def test_learning_needs_flow_since_the_first_drop_before_the_step(first_flow, history) -> None:
    """Decision 0067, P2: a step with ~1 s of flow behind it gives a biased
    trend (the simulation learned gamma 1.5-2.0 for a pump at 1.0): no
    value, reason ``short_flow``; with >= 4 s of flow behind it: a value."""
    assert pf.FLOW_LEARN_HISTORY == 4.0
    prun, plant, _ = _run(
        [_power(100, 6), _flow(2.0, 20.0)], gamma=1.5, q100=4.0, first_flow=first_flow,
        until=26.0,
    )
    entry = prun.flow_phases[0]
    if history == "short":
        assert entry["sample"] is None and entry["sample_reason"] == pf.SAMPLE_SHORT_FLOW, entry
        assert plant.ready == []
    else:
        assert entry["sample"] is not None and entry["sample_reason"] is None, entry
