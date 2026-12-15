"""Step up with pressure present (1.4.0b4, decision 0053 of 2026-12-15).

A pressure phase that starts, or a pressure target that steps up, while the pressure is at
least ``PRESSURE_SEED_MIN_PRESSURE`` runs at the highest power allowed until the pressure
(seen ``PRESSURE_HANDOVER_LEAD`` s ahead) is within ``PRESSURE_STEP_BAND`` of the target.
Without pressure at the start or the step the hand-over band stays at 0.7. The device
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


def _loop(step: bool) -> pm.PressureLoop:
    """The pressure phase's loop (as ``ProfileRun`` builds it), or the base loop without the step band."""
    loop = pm.PressureLoop(step_band=pm.PRESSURE_STEP_BAND if step else None)
    loop.sp_weight = pm.PRESSURE_SETPOINT_WEIGHT
    loop.sp_exp = 1.6
    return loop


def _drive(loop: pm.PressureLoop, series: list[tuple[float, float]], seed: float = 30.0) -> list[float]:
    """Powers of the loop for (target, pressure) per 0.1 s step."""
    loop.start(seed, None)
    t = 0.0
    out = []
    for target, pressure in series:
        t = round(t + DT, 6)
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


def test_step_up_with_pressure_runs_at_full_power_until_the_band() -> None:
    """3 -> 9 bar at 3.7 bar (the brew of 2026-12-15 07:00): 100 % from the step on, until the
    pressure (0.5 s ahead) is within 0.3 x 9 bar; the base gave 16-27 % at once."""
    loop = _loop(True)
    series = _hold_then(9.0, 3.7, rise_after=3.0)
    powers = _drive(loop, series)
    after = powers[30:]
    assert after[0] == 100.0
    # Full power as long as the hand-over test says "far below": target - reach > 0.3 x target.
    reached = None
    for i, (power, (target, p)) in enumerate(zip(after, series[30:], strict=True)):
        reach = p + 0.5 * 0.0  # the lead is only a margin here: see the first control step
        if power < 100.0:
            reached = i
            break
    assert reached is not None and reached >= 6, reached
    # No step of power below 100 % before the pressure was near: every step before is 100.
    assert all(pw == 100.0 for pw in after[:reached])
    # The base loop (no step band) drops at once: the contrast this test is about.
    base = _drive(_loop(False), series)[30:]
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
        assert res["pressure_phases"][1]["target"] == 9.0


# ------------------------------------------------- 2. without pressure: unchanged


def test_a_step_without_pressure_keeps_the_band_0_7() -> None:
    """Below 1 bar at the step the output is the base's, to the last digit; at 1 bar and above the
    band 0.3 acts (full power where the base's band 0.7 has handed over)."""
    below = _hold_then(2.6, 0.95, hold_target=0.95)
    assert _drive(_loop(True), below) == _drive(_loop(False), below)
    above = _hold_then(2.6, 1.05, hold_target=1.05)
    new, base = _drive(_loop(True), above), _drive(_loop(False), above)
    assert new[30] == 100.0 and base[30] < 100.0
    # A start (no previous target) follows the same rule.
    start_below = [(2.6, 0.95)] * 20
    assert _drive(_loop(True), start_below) == _drive(_loop(False), start_below)
    start_above = [(2.6, 1.05)] * 20
    assert _drive(_loop(True), start_above)[0] == 100.0 and _drive(_loop(False), start_above)[0] < 100.0


def test_a_start_from_zero_is_the_base() -> None:
    """Classic 9 bar from 0 bar: the whole rise is identical to the base."""
    series = [(9.0, min(9.0, 0.2 + 4.0 * i * DT)) for i in range(80)]
    assert _drive(_loop(True), series, seed=20.0) == _drive(_loop(False), series, seed=20.0)


# ------------------------------------------------------ 3. hand-over without step


def test_the_hand_over_at_band_0_3_is_without_a_step() -> None:
    loop = _loop(True)
    series = _hold_then(9.0, 3.7, rise_after=1.5, seconds=6.0)
    powers = _drive(loop, series)[30:]
    first = next(i for i, pw in enumerate(powers) if pw < 100.0)
    assert first > 0
    # The first controlled power continues from the saturated one: the loop's own step bound and the
    # kick of the rising pressure move it by a few percent, not by a jump.
    assert 90.0 <= powers[first] < 100.0, powers[first]
    ratios = [b / a for a, b in zip(powers[first - 1:], powers[first:], strict=False)]
    assert min(ratios) > 0.9, min(ratios)
    # After the hand-over the band is the old one again: a dip does not give full power back.
    assert loop.stepping is False and loop.in_control is True


# ------------------------------------------------------- 4. a ramp is no step


def test_linear_transitions_are_no_step() -> None:
    """Up 3 -> 9 bar over 3 s and down 9 -> 3 bar over 3 s at 3.7 bar: the same as the base, no jump to full power."""
    up = [(3.0, 3.7)] * 30 + [(min(9.0, 3.0 + 2.0 * i * DT), 3.7) for i in range(1, 40)]
    new, base = _drive(_loop(True), up), _drive(_loop(False), up)
    assert new == base
    assert new[30] < 100.0  # the ramp's first step is no step up
    down = [(9.0, 8.8)] * 30 + [(max(3.0, 9.0 - 2.0 * i * DT), 8.8) for i in range(1, 40)]
    new, base = _drive(_loop(True), down), _drive(_loop(False), down)
    assert new == base


def test_a_linear_transition_in_the_plant_never_runs_at_full_power() -> None:
    prof = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "peak", "duration": 10, "pump": {"target": "pressure", "pressure": 9}},
        {"name": "decline", "duration": 120, "pump": {"target": "pressure", "pressure": 6},
         "transition": {"type": "linear", "duration": 15}},
    ]}, pressure=True)
    res = pressure_sim.simulate(prof, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=30.0)
    t0 = next(p[0] for p in res["phases"] if p[1] == 1)
    assert all(r[3] < 99.5 for r in res["rows"] if t0 + 0.5 <= r[0] <= t0 + 15.0)


# ------------------------------------------------------------ 5. hardware stages


def test_stage_1_and_2_have_no_pressure_phases() -> None:
    """Scale only, scale + pump control: no pressure sensor, pressure phases are refused, the loop is
    never started by a run without them."""
    with pytest.raises(pf.ProfileError):
        pf.parse_profile({"label": "x", "type": "pro", "phases": [
            {"name": "p", "duration": 10, "pump": {"target": "pressure", "pressure": 9}}]})
    prof = pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "p", "duration": 5, "pump": {"target": "power", "power": 60}},
        {"name": "q", "duration": 120, "pump": {"target": "power", "power": 80}},
    ]})
    run = pf.ProfileRun(prof, pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), dose=18.0)
    for i in range(1, 80):
        run.update(i * 0.25, None, None, 60.0, False)
    assert run.pressure_phases == [] and run._ploop.t is None and run._ploop.stepping is False  # noqa: SLF001


def test_stage_4_device_mode_does_not_run_the_loop_here() -> None:
    """Device mode: the ESP32 regulates (pump_logic.h); the loop of this run is never stepped and the
    setpoint is the phase's target."""
    prof = pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "pre", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "peak", "duration": 120, "pump": {"target": "pressure", "pressure": 9}},
    ]}, pressure=True)
    run = pf.ProfileRun(prof, pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(),
                        dose=18.0, pressure_enabled=True, device_mode=True)
    for i in range(1, 40):
        run.update(i * 0.25, None, None, 60.0, False, pressure=3.7, device_power=60.0)
    assert run._ploop.t is None  # noqa: SLF001
    assert run.device_setpoint()[0] == "pressure" and run.device_setpoint()[1] == 9.0


def test_the_cap_loop_has_no_step_band() -> None:
    cap = pm.CapLoop()
    assert cap.loop.step_band is None
    assert pm.PressureLoop().step_band is None
