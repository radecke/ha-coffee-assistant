"""Step up with pressure present (1.4.0b4, decision 0053 of 2026-12-15).

``ProfileRun`` marks (``PressureLoop.arm_step``) a pressure phase that starts after another phase
of the brew, or a pressure target that steps up without a transition (never the first phase of a
brew, never a step down). At the next control step, with the filtered pressure at least
``PRESSURE_SEED_MIN_PRESSURE``, the loop runs at the highest power allowed until the pressure
(seen ``PRESSURE_HANDOVER_LEAD`` s ahead) is within ``PRESSURE_STEP_BAND`` of the target.
Without a mark, or without pressure, the hand-over band stays at 0.7. The device
controller (``pump_logic.h``) is checked against this model by the native test
(``esphome/tests/test_pump_logic.cpp``, ``controller_reference.txt``).
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

import pytest  # noqa: E402

import pressure_sim  # noqa: E402
from throttle_sim import pf, tm  # noqa: E402

from custom_components.coffee_assistant import pressure_model as pm  # noqa: E402

DT = pm.PRESSURE_DT
PLAIN = dict(sp_weight=pm.PRESSURE_SETPOINT_WEIGHT)


def _loop(step: bool = True) -> pm.PressureLoop:
    """The pressure phase's loop as ``ProfileRun`` builds it (``step`` False: no step band, the base)."""
    loop = pm.PressureLoop(step_band=pm.PRESSURE_STEP_BAND if step else None)
    loop.sp_weight = pm.PRESSURE_SETPOINT_WEIGHT
    loop.sp_exp = 1.6
    return loop


def _drive(loop: pm.PressureLoop, series: list[tuple[float, float]], marks: tuple[int, ...] = (),
           seed: float = 30.0) -> list[float]:
    """Powers of the loop for (target, pressure) per 0.1 s step; ``marks``: the steps before which
    the integration marks a step up."""
    loop.start(seed, None)
    t = 0.0
    out = []
    for i, (target, pressure) in enumerate(series):
        t = round(t + DT, 6)
        if i in marks:
            loop.arm_step()
        out.append(loop.update(t, target, pressure, lead=pm.PRESSURE_LEAD))
    return out


def _hold_then(step_target: float, hold_p: float, hold_target: float = 3.0, rise_after: float = 0.0,
               seconds: float = 3.0) -> list[tuple[float, float]]:
    """3 s steady at ``hold_p`` for ``hold_target``; then the target steps; the pressure stays 0.5 s, then rises."""
    series = [(hold_target, hold_p)] * 30
    p = hold_p
    for i in range(int(seconds * 10)):
        if i >= 5:
            p += rise_after * DT
        series.append((step_target, p))
    return series


# ------------------------------------------------------------- 1. the symptom


def test_a_marked_step_runs_at_full_power_until_the_band() -> None:
    """3 -> 9 bar at 3.7 bar (the brew of 2026-12-15 07:00), marked: 100 % from the step on, until
    the pressure seen ahead is within 0.3 x 9 bar; the base gave 16-27 % at once."""
    series = _hold_then(9.0, 3.7, rise_after=3.0)
    powers = _drive(_loop(), series, marks=(30,))
    after = powers[30:]
    assert after[0] == 100.0
    reached = next((i for i, power in enumerate(after) if power < 100.0), None)
    assert reached is not None and reached >= 6, reached
    assert all(pw == 100.0 for pw in after[:reached])
    base = _drive(_loop(False), series, marks=(30,))[30:]  # no step band: a mark does nothing
    assert base[0] < 50.0


def test_the_brew_of_the_symptom_in_the_plant_runs_at_full_power() -> None:
    """Lever 9->6 from a 3 bar preinfusion in the repo's plant: the peak phase starts at 4.6 bar and the
    pump gets 100 % at once (base: 31 %); on three pucks."""
    prof = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "pre", "duration": 12, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "peak", "duration": 8, "pump": {"target": "pressure", "pressure": 9}},
        {"name": "decline", "duration": 120, "pump": {"target": "pressure", "pressure": 6},
         "transition": {"type": "linear", "duration": 15}},
    ]}, pressure=True)
    for puck in ("fine", "medium", "coarse"):
        res = pressure_sim.simulate(prof, pressure_sim.PUCKS[puck], 0.2, 1, seconds=20.0)
        t0 = next(p[0] for p in res["phases"] if p[1] == 1)
        window = [r for r in res["rows"] if t0 + 0.05 <= r[0] <= t0 + 0.6]
        assert window and all(r[1] >= pm.PRESSURE_SEED_MIN_PRESSURE for r in window)
        assert all(r[3] >= 99.5 for r in window), (puck, [r[3] for r in window])


def test_the_band_is_0_3_of_the_target() -> None:
    """Target 9 bar, a steady filtered pressure (no rise: reach = the pressure): the gap is above
    0.3 x 9 = 2.7 bar at 6.2 bar (full power) and below it at 6.4 bar (the loop acts)."""
    full = _drive(_loop(), [(9.0, 6.2)] * 3, marks=(0,))
    acts = _drive(_loop(), [(9.0, 6.4)] * 3, marks=(0,))
    assert full[0] == 100.0
    assert acts[0] < 100.0


# ------------------------------------------------- 2. without mark or pressure: unchanged


def test_a_step_without_a_mark_keeps_the_band_0_7() -> None:
    """The same step 3 -> 9 bar at 3.7 bar without a mark: the output is the base's, to the last digit,
    and also a mark with a loop that has no step band changes nothing."""
    series = _hold_then(9.0, 3.7, rise_after=3.0)
    assert _drive(_loop(), series) == _drive(_loop(False), series)
    assert _drive(_loop(False), series, marks=(30,)) == _drive(_loop(False), series)


def test_a_mark_without_pressure_lapses() -> None:
    """Below 1 bar at the marked step the output is the base's; it does not act later when the
    pressure has come up; at 1.05 bar the band 0.3 acts."""
    below = _hold_then(2.6, 0.95, hold_target=0.95)
    lapse = _drive(_loop(), below, marks=(30,))
    assert lapse == _drive(_loop(), below)
    later = below[:31] + [(2.6, 1.5)] * 20  # the pressure comes up after the lapsed mark
    assert _drive(_loop(), later, marks=(30,)) == _drive(_loop(), later)
    above = _hold_then(2.6, 1.05, hold_target=1.05)
    new, base = _drive(_loop(), above, marks=(30,)), _drive(_loop(), above)
    assert new[30] == 100.0 and base[30] < 100.0


def test_a_start_from_zero_is_the_base() -> None:
    """Classic 9 bar from 0 bar (no mark: the first phase): the whole rise is identical to the base."""
    series = [(9.0, min(9.0, 0.2 + 4.0 * i * DT)) for i in range(80)]
    assert _drive(_loop(), series, seed=20.0) == _drive(_loop(False), series, seed=20.0)


# ------------------------------------------------------ 3. hand-over without step, cancel


def test_the_hand_over_at_band_0_3_is_without_a_step() -> None:
    loop = _loop()
    series = _hold_then(9.0, 3.7, rise_after=1.5, seconds=6.0)
    powers = _drive(loop, series, marks=(30,))[30:]
    first = next(i for i, pw in enumerate(powers) if pw < 100.0)
    assert first > 0
    assert 90.0 <= powers[first] < 100.0, powers[first]
    ratios = [b / a for a, b in zip(powers[first - 1:], powers[first:], strict=False)]
    assert min(ratios) > 0.9, min(ratios)
    assert loop.stepping is False and loop.in_control is True


def test_a_new_target_cancels_a_waiting_step() -> None:
    """The step waits for the hand-over; a change of the target (a step down, a new phase) ends it."""
    loop = _loop()
    loop.start(30.0, None)
    for i in range(30):
        loop.update(round((i + 1) * DT, 6), 3.0, 3.7, lead=pm.PRESSURE_LEAD)
    loop.arm_step()
    loop.update(3.1, 9.0, 3.7, lead=pm.PRESSURE_LEAD)
    assert loop.stepping is True
    loop.update(3.2, 4.0, 3.7, lead=pm.PRESSURE_LEAD)  # stepped down before the hand-over
    assert loop.stepping is False
    # An arm that was never taken is dropped by a phase without a mark.
    loop.arm_step()
    loop.cancel_step()
    loop.update(3.3, 9.0, 3.7, lead=pm.PRESSURE_LEAD)
    assert loop.stepping is False


def test_a_marked_step_down_is_no_full_power() -> None:
    series = [(9.0, 8.8)] * 30 + [(4.0, 8.8)] * 20
    marked = _drive(_loop(), series, marks=(30,))
    assert all(pw < 100.0 for pw in marked[30:])


# ------------------------------------------------------- 4. a ramp is no step


def test_linear_transitions_are_no_step() -> None:
    """Up 3 -> 9 bar over 3 s and down 9 -> 3 bar over 3 s at 3.7 bar, no mark: the same as the base."""
    up = [(3.0, 3.7)] * 30 + [(min(9.0, 3.0 + 2.0 * i * DT), 3.7) for i in range(1, 40)]
    assert _drive(_loop(), up) == _drive(_loop(False), up)
    assert _drive(_loop(), up)[30] < 100.0
    down = [(9.0, 8.8)] * 30 + [(max(3.0, 9.0 - 2.0 * i * DT), 8.8) for i in range(1, 40)]
    assert _drive(_loop(), down) == _drive(_loop(False), down)


def _marks_of(monkeypatch) -> list[float]:
    calls: list[float] = []
    real = pm.PressureLoop.arm_step

    def spy(self) -> None:
        calls.append(0.0)
        real(self)

    monkeypatch.setattr(pm.PressureLoop, "arm_step", spy)
    return calls


@pytest.mark.parametrize("sensor_dt", [0.2, 0.5, 1.0])
def test_a_fast_ease_in_is_no_step_at_slow_sensors(monkeypatch, sensor_dt: float) -> None:
    """Built-in Classic 9 bar (ease-in 3 -> 9 bar over 2 s) at 5 Hz, 2 Hz and 1 Hz: the loop is never
    marked, the first phase of a brew has no mark, and the command never jumps to full power at a
    pressure above 3 bar because of it."""
    calls = _marks_of(monkeypatch)
    prof = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "pre", "duration": 12, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "brew", "duration": 120, "pump": {"target": "pressure", "pressure": 9},
         "transition": {"type": "ease-in", "duration": 2}}]}, pressure=True)
    for puck in ("fine", "medium", "coarse"):
        res = pressure_sim.simulate(prof, pressure_sim.PUCKS[puck], 0.2, 1, seconds=25.0, sensor_dt=sensor_dt)
        assert res["pressure_phases"][1]["target"] == 9.0
        t0 = next(p[0] for p in res["phases"] if p[1] == 1)
        # No jump to full power at the start of the eased phase: the pressure is present (>= 1 bar)
        # and the target moves from the preinfusion's 3 bar; a step would give 100 % at once.
        window = [r for r in res["rows"] if t0 + 0.05 <= r[0] <= t0 + 0.6]
        assert window and all(r[1] >= pm.PRESSURE_SEED_MIN_PRESSURE for r in window)
        assert all(r[3] < 99.5 for r in window), (puck, [r[3] for r in window])
    assert calls == []


def test_a_linear_transition_in_the_plant_never_runs_at_full_power() -> None:
    prof = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "peak", "duration": 10, "pump": {"target": "pressure", "pressure": 9}},
        {"name": "decline", "duration": 120, "pump": {"target": "pressure", "pressure": 6},
         "transition": {"type": "linear", "duration": 15}},
    ]}, pressure=True)
    res = pressure_sim.simulate(prof, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=30.0)
    t0 = next(p[0] for p in res["phases"] if p[1] == 1)
    assert all(r[3] < 99.5 for r in res["rows"] if t0 + 0.5 <= r[0] <= t0 + 15.0)


# ------------------------------------------- 5. what ProfileRun marks (the product rule)


def _run(phases: list[dict], device: bool = False) -> pf.ProfileRun:
    prof = pf.parse_profile({"label": "x", "type": "pro", "phases": phases}, pressure=True)
    return pf.ProfileRun(prof, pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(),
                         dose=18.0, pressure_enabled=True, device_mode=device)


def _p(pressure, duration=3, flow=None, **extra):
    pump = {"target": "pressure", "pressure": pressure}
    if flow is not None:
        pump["flow"] = flow
    return {"name": "p", "duration": duration, "pump": pump, **extra}


def _marked(monkeypatch, phases: list[dict], pressure: float = 3.5, seconds: float = 12.0) -> list[int]:
    """The phase indexes at which ``ProfileRun`` marked a step."""
    marks: list[int] = []
    run = _run(phases)
    real = run._ploop.arm_step  # noqa: SLF001

    def spy() -> None:
        marks.append(run.index)
        real()

    monkeypatch.setattr(run._ploop, "arm_step", spy)  # noqa: SLF001
    t = 0.0
    while t < seconds:
        run.update(t, None, None, 100.0, False, pressure=pressure, pressure_age=0.0)
        t = round(t + 0.25, 6)
    return marks


def test_the_first_phase_of_a_brew_is_never_marked_even_with_residual_pressure(monkeypatch) -> None:
    assert _marked(monkeypatch, [_p(9, 120)], pressure=1.2) == []
    assert _marked(monkeypatch, [_p(3, 120)], pressure=1.2) == []


def test_a_pressure_phase_after_another_phase_is_marked(monkeypatch) -> None:
    pre, peak = _p(3, 3), _p(9, 120)
    assert _marked(monkeypatch, [pre, peak]) == [1]
    # After a power or a flow phase too (the mark is for the phase change).
    power = {"name": "w", "duration": 3, "pump": 60}
    flow = {"name": "f", "duration": 3, "pump": {"target": "flow", "flow": 2.0}}
    assert _marked(monkeypatch, [power, peak]) == [1]
    assert _marked(monkeypatch, [flow, peak]) == [1]


def test_no_mark_for_steps_down_linear_transitions_or_equal_targets(monkeypatch) -> None:
    lin = {"transition": {"type": "linear", "duration": 15}}
    assert _marked(monkeypatch, [_p(9, 3), _p(6, 120)]) == []  # step down
    assert _marked(monkeypatch, [_p(9, 3), _p(9, 120)]) == []  # no step
    assert _marked(monkeypatch, [_p(3, 3), _p(9, 120, **lin)]) == []  # linear up
    ease = {"transition": {"type": "ease-in", "duration": 2}}
    assert _marked(monkeypatch, [_p(3, 3), _p(9, 120, **ease)]) == []
    power = {"name": "w", "duration": 3, "pump": 60}
    assert _marked(monkeypatch, [power, _p(9, 120, **lin)]) == []


def test_a_pressure_phase_with_a_flow_limit_is_marked_like_any_other(monkeypatch) -> None:
    assert _marked(monkeypatch, [_p(3, 3), _p(9, 120, flow=2.0)]) == [1]


def test_device_mode_takes_the_mark_once_and_not_when_held() -> None:
    run = _run([_p(3, 3), _p(9, 120, flow=2.0)], device=True)
    seen = []
    t = 0.0
    while t < 8.0:
        run.update(t, None, None, 60.0, False, pressure=3.7, pressure_age=0.0, device_power=60.0)
        seen.append((run.index, run.take_device_step()))
        t = round(t + 0.25, 6)
    assert [i for i, s in seen if s] == [1]
    assert sum(1 for _, s in seen if s) == 1
    held = _run([_p(3, 3), _p(9, 120)], device=True)
    t = 0.0
    while t < 4.0:
        held.update(t, None, None, 60.0, False, pressure=3.7, pressure_age=0.0, device_power=60.0)
        if held.index == 0:
            held.device_refused(t)
        t = round(t + 0.25, 6)
    assert held.take_device_step() is False


# ------------------------------------------------------------ 6. hardware stages


def test_stage_1_and_2_run_as_before_and_never_arm(monkeypatch) -> None:
    """Scale only, scale + pump control: no pressure phases (they are refused without a sensor). A
    power and a flow profile run through the plant gives the output of the base (hash recorded on
    ebce58c) and never touches the step mark."""
    import hashlib
    import json

    calls = _marks_of(monkeypatch)
    with pytest.raises(pf.ProfileError):
        pf.parse_profile({"label": "x", "type": "pro", "phases": [_p(9, 10)]})
    prof = pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "a", "duration": 5, "pump": 60},
        {"name": "b", "duration": 120, "pump": {"target": "flow", "flow": 2.0}},
    ]}, pressure=True)
    digest = hashlib.sha1()
    for puck in ("fine", "medium"):
        res = pressure_sim.simulate(prof, pressure_sim.PUCKS[puck], 0.2, 1, seconds=25.0)
        digest.update(json.dumps([[r[0], round(r[3], 6)] for r in res["rows"]]).encode())
    assert calls == []
    assert digest.hexdigest() == STAGE_12_BASE_HASH


STAGE_12_BASE_HASH = "a4278e34c437ca37c5d219fe380e202190a2ace9"


def test_stage_4_device_mode_does_not_run_the_loop_here() -> None:
    """Device mode: the ESP32 regulates (pump_logic.h); the loop of this run is never stepped and the
    setpoint is the phase's target."""
    run = _run([_p(3, 3), _p(9, 120)], device=True)
    for i in range(1, 40):
        run.update(i * 0.25, None, None, 60.0, False, pressure=3.7, device_power=60.0)
    assert run._ploop.t is None  # noqa: SLF001
    assert run.device_setpoint()[0] == "pressure" and run.device_setpoint()[1] == 9.0


def test_a_plain_cap_is_never_armed(monkeypatch) -> None:
    """A pressure cap (power or flow phase with a cap) is no step: ProfileRun never arms a loop for it,
    and the cap's loop, armed or not, only has the band after a mark."""
    calls = _marks_of(monkeypatch)
    cap_calls: list[int] = []
    real = pm.CapLoop.arm_step
    monkeypatch.setattr(pm.CapLoop, "arm_step", lambda self: (cap_calls.append(1), real(self))[1])
    run = _run([
        {"name": "a", "duration": 3, "pump": {"target": "power", "power": 100, "pressure": 3.0}},
        {"name": "b", "duration": 120, "pump": {"target": "power", "power": 100, "pressure": 9.0}},
    ])
    t = 0.0
    while t < 10.0:
        run.update(t, None, None, 100.0, False, pressure=3.7, pressure_age=0.0)
        t = round(t + 0.25, 6)
    assert calls == [] and cap_calls == []
    cap = pm.CapLoop()
    cap.update(0.1, 3.0, 3.7, 80.0)
    assert cap.loop.stepping is False
    cap.arm_step()  # a mark (the device's phase with a flow limit) gives the band at the next step
    cap.update(0.2, 9.0, 3.7, 80.0)
    assert cap.loop.stepping is True
    assert pm.PressureLoop().step_band is None
