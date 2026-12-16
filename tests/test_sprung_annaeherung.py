"""Saturating look-ahead after a marked step up (1.4.0b5, decision 0053 of 2026-12-16).

While a marked step is active (from the mark, with a pressure present, until the filtered pressure
first comes within ``PRESSURE_TOLERANCE`` of the target, or the target changes, or the phase ends) the
pressure loop predicts the pressure ``lead`` s ahead as an approach to the machine's maximum pressure
(``pressure_model.approach``) and not on a straight line. Outside an active step the linear form is
unchanged. The device controller (``pump_logic.h``) gives the same outputs: the native test checks it
against ``esphome/tests/controller_reference.txt`` (``test_esphome_pump_ids.py`` checks that the file is
what this model makes).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

import pytest  # noqa: E402

import pressure_sim  # noqa: E402
from throttle_sim import pf, tm  # noqa: E402

from custom_components.coffee_assistant import pressure_model as pm  # noqa: E402

DT = pm.PRESSURE_DT

# The pressure of the brew of 2026-12-16 07:22 (1.4.0b4, raw/ha-snapshots/2026-12-16-bezug-0722-
# druckregelung-1-4-0b4.md): (t s, bar) after the step mark at 16.90 s; the pressure of the machine at
# 100 % power runs against about 8 bar under flow.
BREW_0722 = [
    (16.9, 2.80), (17.04, 2.79), (17.15, 2.90), (17.39, 3.70), (17.51, 4.19), (17.61, 4.65), (17.71, 5.28),
    (18.0, 5.89), (18.5, 6.94), (19.0, 7.40), (20.0, 8.01), (21.0, 8.03), (23.0, 8.0),
]


def _brew(t: float) -> float:
    for (t0, p0), (t1, p1) in zip(BREW_0722, BREW_0722[1:], strict=False):
        if t0 <= t <= t1:
            return p0 + (p1 - p0) * (t - t0) / (t1 - t0)
    return BREW_0722[-1][1]


def _loop(pmax: float | None = 9.0, step: bool = True) -> pm.PressureLoop:
    """The pressure phase's loop as ``ProfileRun`` builds it."""
    loop = pm.PressureLoop(step_band=pm.PRESSURE_STEP_BAND if step else None, max_pressure=pmax)
    loop.int_max = pm.PRESSURE_INT_MAX_FAST
    loop.sp_weight = pm.PRESSURE_SETPOINT_WEIGHT
    loop.sp_exp = 1.6
    return loop


def _drive(loop: pm.PressureLoop, series: list[tuple[float, float]], marks: tuple[int, ...] = (),
           seed: float = 30.0) -> list[float]:
    """Powers of the loop for (target, pressure) per 0.1 s step; ``marks``: the steps before which the
    integration marks a step up."""
    loop.start(seed, None)
    out = []
    for i, (target, pressure) in enumerate(series):
        if i in marks:
            loop.arm_step()
        out.append(loop.update(round((i + 1) * DT, 6), target, pressure, lead=pm.PRESSURE_LEAD))
    return out


def _hold_then(step_target: float, hold_p: float, hold_target: float = 3.0, rise: float = 0.0,
               seconds: float = 3.0) -> list[tuple[float, float]]:
    """3 s steady at ``hold_p`` for ``hold_target``; then the target steps; the pressure stays 0.5 s,
    then rises at ``rise`` bar/s."""
    series = [(hold_target, hold_p)] * 30
    p = hold_p
    for i in range(int(seconds * 10)):
        if i >= 5:
            p += rise * DT
        series.append((step_target, p))
    return series


@pytest.fixture
def pmax_calls(monkeypatch) -> list[float | None]:
    """The ``pmax`` argument of every call of ``approach`` (None: the linear form)."""
    calls: list[float | None] = []
    # The simulations load the pure modules as ``coffee_pure`` (a second copy of ``pressure_model``).
    for module in {pm, sys.modules[pf.PressureLoop.__module__]}:
        real = module.approach

        def spy(pressure, rise, lead, pmax, real=real):
            calls.append(pmax)
            return real(pressure, rise, lead, pmax)

        monkeypatch.setattr(module, "approach", spy)
    return calls


# ------------------------------------------------------------ the approach itself


def test_the_approach_has_the_slope_of_the_line_and_the_maximum_as_limit() -> None:
    p, rise, lead, pmax = 4.0, 3.0, 1.6, 9.0
    # Same initial slope: for a small lead the two agree.
    small = pm.approach(p, rise, 1e-4, pmax)
    assert small == pytest.approx(p + 1e-4 * rise, rel=1e-6)
    # The form of the module doc.
    assert pm.approach(p, rise, lead, pmax) == pytest.approx(pmax - (pmax - p) * math.exp(-lead * rise / (pmax - p)))
    # Never more than the maximum, never less than the line's lower bound (the pressure), always
    # below the line.
    for r in (0.5, 3.0, 20.0, 500.0):
        a = pm.approach(p, r, lead, pmax)
        assert p <= a <= pmax
        assert a <= p + lead * r + 1e-12


def test_the_approach_edge_cases() -> None:
    assert pm.approach(5.0, 0.0, 1.6, 9.0) == 5.0  # no rise
    assert pm.approach(5.0, 2.0, 0.0, 9.0) == 5.0  # no lead
    assert pm.approach(9.0, 2.0, 1.6, 9.0) == 9.0  # at the maximum: no room
    assert pm.approach(9.5, 2.0, 1.6, 9.0) == 9.5  # above it: the pressure itself, no prediction below it
    for off in (None, 0.0, -3.0):  # no usable maximum: the line
        assert pm.approach(5.0, 2.0, 1.6, off) == 5.0 + 1.6 * 2.0
    assert pm.approach_limit(None, 9.0) is None and pm.approach_limit(0.0, 9.0) is None
    assert pm.approach_limit(9.0, 6.0) == 9.0  # the maximum
    assert pm.approach_limit(8.0, 9.0) == 9.0  # a target above the maximum is its own limit


# ------------------------------------------------- (a) the symptom, from the recorded brew


def _brew_series(pmax: float | None) -> tuple[list[float], list[float]]:
    loop = _loop(pmax)
    loop.start(20.0, None)
    powers, pressures = [], []
    for i in range(60):
        t = round(16.9 + i * DT, 6)
        if i == 0:
            loop.arm_step()
        p = _brew(t)
        powers.append(loop.update(t, 9.0, p, lead=pm.PRESSURE_LEAD))
        pressures.append(p)
    return powers, pressures


def test_a_symptom_of_the_recorded_brew_the_power_is_not_cut_for_a_pressure_that_cannot_come() -> None:
    """The pressure of the brew of 2026-12-16 07:22 fed to the loop: with the linear look-ahead (the
    base, 1.4.0b4) the power fell to 46-57 % at 4-6 bar (recorded: 57 %); with the approach to the
    maximum pressure it stays at 80 % and above, and at 100 % from 18.9 s (7.3 bar) on."""
    base, pressures = _brew_series(None)
    new, _ = _brew_series(9.0)
    low = [i for i, p in enumerate(pressures) if p < 9.0 - 1.0]
    assert low and min(base[i] for i in low) < 60.0
    assert min(new[i] for i in low) >= 80.0
    assert new[0] == 100.0 and max(new) == 100.0
    assert all(n >= b - 1e-9 for n, b in zip(new, base, strict=False))
    assert new[next(i for i, p in enumerate(pressures) if p >= 7.3):] == [100.0] * len(
        new[next(i for i, p in enumerate(pressures) if p >= 7.3):])


def test_a_symptom_runs_on_the_loop_the_integration_builds(monkeypatch) -> None:
    """The same through ``ProfileRun`` (``max_pressure`` is its option): the loop of the pressure phase
    carries the maximum, a marked step is saturating."""
    run = pf.ProfileRun(
        pf.parse_profile({"label": "x", "type": "pro", "phases": [
            {"name": "p", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
            {"name": "q", "duration": 30, "pump": {"target": "pressure", "pressure": 9}},
        ]}, pressure=True),
        pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), dose=18.0,
        pressure_enabled=True, max_pressure=11.0)
    assert run._ploop.max_pressure == 11.0 and run._pcap.max_pressure == 11.0  # noqa: SLF001
    t, seen = 0.0, []
    while t < 8.0:
        run.update(t, None, None, 100.0, False, pressure=3.7, pressure_age=0.0)
        seen.append((run.index, run._ploop.saturating))  # noqa: SLF001
        t = round(t + 0.25, 6)
    assert any(s for i, s in seen if i == 1)  # the marked step of the second phase
    assert not any(s for i, s in seen if i == 0)


# ------------------------------------------------------------ (b) without a mark: the base


def test_b_without_a_mark_the_outputs_are_the_bases() -> None:
    """No mark, the same series (a step 3 -> 9 bar at 3.7 bar, a classic start from 0 bar, a ramp): the
    outputs equal those of a loop without a maximum, to the last digit; a mark with no maximum too."""
    step = _hold_then(9.0, 3.7, rise=3.0)
    classic = [(9.0, min(9.0, 0.2 + 4.0 * i * DT)) for i in range(80)]
    ramp = [(3.0, 3.7)] * 30 + [(min(9.0, 3.0 + 2.0 * i * DT), 3.7 + 1.5 * i * DT) for i in range(1, 40)]
    for series in (step, classic, ramp):
        assert _drive(_loop(9.0), series) == _drive(_loop(None), series)
    assert _drive(_loop(None), step, marks=(30,)) == _drive(_loop(0.0), step, marks=(30,))
    assert _drive(_loop(None), step, marks=(30,)) != _drive(_loop(None), step)  # the mark itself acts (1.4.0b4)


def test_b_a_mark_with_pressure_below_1_bar_lapses_and_stays_linear(pmax_calls) -> None:
    below = _hold_then(2.6, 0.95, hold_target=0.95, rise=1.0)
    assert _drive(_loop(9.0), below, marks=(30,)) == _drive(_loop(None), below, marks=(30,))
    assert pmax_calls and all(c is None for c in pmax_calls)


# ----------------------------------------------- (c) the active step ends at the first reach


def test_c_the_active_step_ends_at_the_first_reach_and_the_form_is_linear_after_it(pmax_calls) -> None:
    loop = _loop(9.0)
    loop.start(30.0, None)
    for i in range(30):
        loop.update(round((i + 1) * DT, 6), 3.0, 3.7, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is False
    loop.arm_step()
    series = [(9.0, 3.7 + 0.5 * k) for k in range(12)] + [(9.0, 9.2)] * 10  # up to 9.2 bar and hold
    series += [(9.0, 9.2 - 0.6 * k) for k in range(1, 6)] + [(9.0, 6.2 + 0.6 * k) for k in range(6)]  # a dip
    states, ends = [], None
    pmax_calls.clear()
    for k, (target, p) in enumerate(series):
        loop.update(round((31 + k) * DT, 6), target, p, lead=pm.PRESSURE_LEAD)
        states.append(loop.saturating)
        if ends is None and not loop.saturating:
            ends = k
    assert states[0] is True
    assert ends is not None
    assert all(states[:ends]) and not any(states[ends:])  # once ended, it does not come back
    # The pressure reached the target within the tolerance at the step that ended it ...
    assert loop.filtered is not None and ends > 0
    # ... and every look-ahead from then on is the line (``pmax`` None), also on a dip below the target.
    assert pmax_calls[:ends * 2] and all(c == 9.0 for c in pmax_calls[:ends * 2])
    assert pmax_calls[ends * 2:] and all(c is None for c in pmax_calls[ends * 2:])


def test_c_a_new_target_a_new_phase_or_a_restart_end_the_active_step() -> None:
    def armed() -> pm.PressureLoop:
        loop = _loop(9.0)
        loop.start(30.0, None)
        for i in range(30):
            loop.update(round((i + 1) * DT, 6), 3.0, 3.7, lead=pm.PRESSURE_LEAD)
        loop.arm_step()
        loop.update(3.1, 9.0, 3.7, lead=pm.PRESSURE_LEAD)
        assert loop.saturating is True
        return loop

    moved = armed()
    moved.update(3.2, 9.5, 3.8, lead=pm.PRESSURE_LEAD)  # the target moved on
    assert moved.saturating is False
    cancelled = armed()
    cancelled.cancel_step()  # the next phase has no mark (ProfileRun)
    assert cancelled.saturating is False
    restarted = armed()
    restarted.start(30.0, None)
    assert restarted.saturating is False
    # A marked step down ends at once: the pressure is above the target.
    down = _loop(9.0)
    _drive(down, [(9.0, 8.8)] * 30 + [(4.0, 8.8)] * 3, marks=(30,))
    assert down.saturating is False


def test_c_a_new_mark_during_an_active_step_starts_a_new_one() -> None:
    """3 -> 6 -> 9 bar, a mark at each: the second mark moves the step to the new target."""
    loop = _loop(9.0)
    loop.start(30.0, None)
    for i in range(30):
        loop.update(round((i + 1) * DT, 6), 3.0, 2.0, lead=pm.PRESSURE_LEAD)
    loop.arm_step()
    loop.update(3.1, 6.0, 2.1, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is True
    loop.arm_step()
    loop.update(3.2, 9.0, 2.5, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is True  # a new step, not the end of the old
    loop.update(3.3, 9.0, 2.6, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is True


# ------------------------------------------------------------------- edge cases


def test_edge_the_pressure_at_or_above_the_maximum_gives_no_prediction_below_it(pmax_calls) -> None:
    """Filtered pressure above ``pmax`` during an active step (a target of 12 bar, a maximum of 9): the
    look-ahead is the pressure itself (no prediction below it), the error is positive, the power is not cut."""
    series = [(12.0, 9.4 + 0.1 * i) for i in range(20)]
    powers = _drive(_loop(9.0), [(12.0, 9.4)] * 30 + series, marks=(30,))
    assert min(powers[30:]) >= 70.0  # no cut for a prediction: the error is positive (12 - 9.4 bar)
    assert powers[-1] >= powers[30]
    assert all(c == 12.0 for c in pmax_calls[-40:])  # the limit is the target when it is above the maximum


def test_edge_a_maximum_below_the_target_is_read_as_the_target(pmax_calls) -> None:
    """A maximum of 8 bar for a 9 bar target (set too low): the approach has the target as its limit, so
    the loop still brakes in time when the pressure comes up fast - as with a maximum of 9."""
    series = _hold_then(9.0, 3.7, rise=4.0, seconds=3.0)
    assert _drive(_loop(8.0), series, marks=(30,)) == _drive(_loop(9.0), series, marks=(30,))


def test_edge_a_maximum_above_the_plant_is_the_line_for_a_while(pmax_calls) -> None:
    """A maximum of 30 bar: the approach is close to the line at the rise of a few bar/s, so the first
    steps are the line's (the base)."""
    a = pm.approach(4.0, 3.0, 1.6, 30.0)
    assert a == pytest.approx(4.0 + 1.6 * 3.0, rel=0.1)


def test_edge_sensor_loss_and_a_stale_value_hold_the_power_and_the_step_state() -> None:
    """The loop is not stepped without a usable reading (ProfileRun holds the power): an active step
    stays active across the gap and goes on from the values it has."""
    loop = _loop(9.0)
    loop.start(30.0, None)
    for i in range(30):
        loop.update(round((i + 1) * DT, 6), 3.0, 3.7, lead=pm.PRESSURE_LEAD)
    loop.arm_step()
    loop.update(3.1, 9.0, 3.7, lead=pm.PRESSURE_LEAD)
    held = loop.power
    # (no calls: the gap) ... 2 s later the readings come back, still low: the step is still active
    loop.update(5.1, 9.0, 4.2, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is True and held == 100.0 and loop.power == 100.0


def _plant_run(lose_at: float | None, pmax: float = 9.0) -> dict:
    prof = pf.parse_profile({"label": "x", "type": "pro", "phases": [
        {"name": "pre", "duration": 6, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "peak", "duration": 60, "pump": {"target": "pressure", "pressure": 9}},
    ]}, pressure=True)
    return pressure_sim.simulate(prof, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=14.0, fill=2.0,
                                 max_pressure=pmax, lose_at=lose_at)


def test_edge_sensor_loss_during_the_step_freezes_the_command() -> None:
    clean = _plant_run(None)
    t0 = next(p[0] for p in clean["phases"] if p[1] == 1)
    res = _plant_run(t0 + 0.5)
    after = [r[3] for r in res["rows"] if r[0] >= t0 + 0.8]
    assert after and len(set(after)) == 1  # frozen at the last power; no error


# ------------------------------------------------------------ (d) a linear transition is never a step


def test_d_a_linear_transition_is_never_a_step(pmax_calls) -> None:
    prof = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "peak", "duration": 10, "pump": {"target": "pressure", "pressure": 9}},
        {"name": "decline", "duration": 120, "pump": {"target": "pressure", "pressure": 6},
         "transition": {"type": "linear", "duration": 15}},
    ]}, pressure=True)
    pressure_sim.simulate(prof, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=30.0, max_pressure=9.0)
    assert pmax_calls and all(c is None for c in pmax_calls)
    # ... and a step of the same profile is one.
    pmax_calls.clear()
    stepped = pf.parse_profile({"label": "Sim", "type": "pro", "phases": [
        {"name": "pre", "duration": 8, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "peak", "duration": 20, "pump": {"target": "pressure", "pressure": 9}},
    ]}, pressure=True)
    pressure_sim.simulate(stepped, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=14.0, fill=2.0, max_pressure=9.0)
    assert any(c is not None for c in pmax_calls)


# -------------------------------------------------- (f) the cap loop: marked saturates, plain does not


def _cap_run(mark: bool, pmax: float | None = 9.0) -> tuple[list[float], pm.CapLoop]:
    cap = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=pmax)
    out = []
    t, p = 0.0, 3.7
    for i in range(80):  # the cap steps 3 -> 9 bar at 3.7 bar; the pressure rises 4 bar/s
        t = round((i + 1) * 0.01, 6)
        c = 3.0 if i < 30 else 9.0
        if i == 30 and mark:
            cap.arm_step()
        if i >= 35:
            p += 0.04
        out.append(cap.update(t, c, p, 80.0))
    return out, cap


def test_f_the_cap_loop_with_a_mark_saturates_and_a_plain_cap_does_not(pmax_calls) -> None:
    pmax_calls.clear()
    plain, cap = _cap_run(False)
    assert pmax_calls and all(c is None for c in pmax_calls) and cap.saturating is False
    pmax_calls.clear()
    marked, cap = _cap_run(True)
    assert any(c == 9.0 for c in pmax_calls) and cap.saturating is True
    assert marked != plain
    # With no maximum, a mark changes nothing about the form.
    pmax_calls.clear()
    no_max, _ = _cap_run(True, None)
    assert all(c is None for c in pmax_calls)


def test_f_the_cap_loop_ends_its_step_at_the_cap_and_on_reset() -> None:
    cap = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=9.0)
    cap.update(0.01, 3.0, 3.7, 80.0)
    cap.arm_step()
    cap.update(0.02, 9.0, 3.7, 80.0)
    assert cap.saturating is True
    cap.update(0.03, 9.0, 9.5, 80.0)  # the low-passed pressure is still below the cap ...
    assert cap.saturating is True
    for i in range(80):  # ... and then reaches it
        cap.update(0.04 + 0.01 * i, 9.0, 9.5, 80.0)
    assert cap.saturating is False
    cap.arm_step()
    cap.update(1.0, 9.0, 9.5, 80.0)
    assert cap.saturating is False  # at the cap already
    cap.reset()
    assert cap.saturating is False


def test_f_a_change_of_the_cap_ends_the_active_step() -> None:
    """The mark belongs to the cap it was set for; the pressure stays far below both caps."""
    cap = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=9.0)
    cap.update(0.01, 3.0, 3.7, 80.0)
    cap.arm_step()
    cap.update(0.02, 9.0, 3.7, 80.0)
    cap.update(0.03, 9.0, 3.7, 80.0)
    assert cap.saturating is True
    cap.update(0.04, 8.0, 3.7, 80.0)
    assert cap.saturating is False


# ------------------------------------------------------- hardware stages and other machines


@pytest.mark.parametrize("pmax", [7.0, 9.0, 12.0, 16.0])
def test_other_machines_the_option_sets_the_limit(pmax: float, pmax_calls) -> None:
    """The option (1-16 bar) reaches the loop: every machine has its own maximum, none is wired in."""
    run = pf.ProfileRun(
        pf.parse_profile({"label": "x", "type": "pro", "phases": [
            {"name": "p", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
            {"name": "q", "duration": 30, "pump": {"target": "pressure", "pressure": 6}},
        ]}, pressure=True),
        pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), dose=18.0,
        pressure_enabled=True, max_pressure=pmax)
    t = 0.0
    while t < 8.0:
        run.update(t, None, None, 100.0, False, pressure=3.7, pressure_age=0.0)
        t = round(t + 0.25, 6)
    assert run._ploop.max_pressure == pmax  # noqa: SLF001
    assert any(c == max(pmax, 6.0) for c in pmax_calls)


def test_stage_1_2_and_without_sensor_the_loop_is_off() -> None:
    """No pressure sensor: ``pressure_enabled`` False, no pressure phase runs; the run still builds its
    loops with the maximum, which is never used."""
    run = pf.ProfileRun(
        pf.parse_profile({"label": "x", "type": "pro", "phases": [{"name": "a", "duration": 5, "pump": 60}]}),
        pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), dose=18.0)
    t = 0.0
    while t < 6.0:
        run.update(t, None, None, 100.0, False)
        t = round(t + 0.25, 6)
    assert run._ploop.saturating is False and run._ploop.t is None  # noqa: SLF001
    # An unusable option falls back to the default 9 bar (``ProfileRun``), the loop's own default is off.
    assert pm.PressureLoop().max_pressure is None
    zero = pf.ProfileRun(
        pf.parse_profile({"label": "x", "type": "pro", "phases": [{"name": "a", "duration": 5, "pump": 60}]}),
        pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), dose=18.0, max_pressure=0.0)
    assert zero._ploop.max_pressure == 9.0  # noqa: SLF001


def test_a_mark_before_any_reading_waits_for_the_first_control_step() -> None:
    """The mark is taken by the next real control step (no reading, no step): with a stale loop the
    saturating form begins when the first reading is there, not before."""
    loop = _loop(9.0)
    loop.start(30.0, None)
    loop.arm_step()
    assert loop.saturating is False
    loop.update(0.1, 9.0, 3.7, lead=pm.PRESSURE_LEAD)
    assert loop.saturating is True
