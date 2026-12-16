"""Reference trace of the integration's pressure controller for the native test.

The device controller (components/psm_pump/pump_logic.h) is a port of
``PressureLoop`` / ``CapLoop`` / ``RiseEstimator`` in
``custom_components/coffee_assistant/pressure_model.py``. This script runs the
Python controller closed-loop against the Python plant (``tests/sim/pressure_sim.py``
``Machine``, with sensor noise and pump ripple) at one sample per 10 ms, the
device's step, and writes every step: time, the raw sensor value the loop saw,
the target (or cap and wanted power) and the power it returned.
The native test (test_pump_logic.cpp) feeds the same raw values and targets to
the C++ controller and requires the same power at every step.

Differences to the integration's own run, none in the maths:
``PRESSURE_DT`` is set to the 10 ms step, and the per-step bounds that the
integration gives per 0.1 s (``step_max`` 0.35, the cap's 0.8) are given per 10 ms
(0.035, 0.08), as the device does.

    python3 esphome/tests/gen_controller_reference.py > esphome/tests/controller_reference.txt
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "sim"))
sys.path.insert(0, str(ROOT / "tests"))

import importlib  # noqa: E402

import pressure_sim  # noqa: E402

# The integration's pure modules, as the simulations load them (no Home Assistant).
pm = importlib.import_module("coffee_pure.pressure_model")

DT = 0.01
# name: (kind, puck, dead, fill, seconds, target(t) or (cap, wanted(t)), pre seconds, pre level, mark times)
# ``mark times``: the control steps (s) at which the integration's step mark (``arm_step``, button
# "Pressure step" on the device) is set before the step; the last column of every row is 1 there.
SCENARIOS = {
    "A": ("pressure", 6.0, 0.2, None, 8.0, lambda t: 9.0, 0.0, 0.0, ()),
    "B": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, ()),
    "C": ("pressure", 3.5, 0.0, None, 8.0, lambda t: min(9.0, 2.0 + 7.0 * (int(t / 0.2) * 0.2) / 4.0), 0.0, 0.0, ()),
    "D": ("cap", 9.0, 0.1, 15.0, 8.0, lambda t: (9.0, 100.0), 0.0, 0.0, ()),
    "E": ("cap", 6.0, 0.3, None, 8.0, lambda t: (5.0, 80.0 if t < 4.0 else 50.0), 0.0, 0.0, ()),
    # 1.4.0b4, step up with pressure present: 3 -> 9 bar at 3 s, marked. At the step the pressure is
    # about 2.7 bar: 9 - 2.7 is above 0.3 x 9 (band 0.3: full power) and below 0.7 x 9 (the old band,
    # scenario B has the same step without the mark).
    "F": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
    # A phase starts after another phase (the pump ran at 40 % for 2 s): marked, the pressure is present.
    "G": ("pressure", 6.0, 0.1, None, 8.0, lambda t: 9.0, 2.0, 40.0, (2.01,)),
    # Marked with the pressure below 1 bar (5 % for 0.2 s only): the mark lapses, the old band.
    "H": ("pressure", 6.0, 0.1, None, 8.0, lambda t: 9.0, 0.2, 5.0, (0.21,)),
    # A fast linear ramp (3 -> 9 bar over 1.2 s in 0.2 s steps) has no mark: never a step.
    "I": ("pressure", 9.0, 0.1, 15.0, 9.0,
          lambda t: 3.0 if t < 3.0 else min(9.0, 3.0 + 5.0 * (int((t - 3.0) / 0.2) * 0.2)), 0.0, 0.0, ()),
    # A marked step down (9 -> 4 bar): the pressure is above the target, no full power.
    "J": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 9.0 if t < 3.0 else 4.0, 0.0, 0.0, (3.0,)),
    # The cap's loop (a pressure phase with a flow limit on the device): the cap 3 -> 9 bar at 3 s,
    # with the mark (band 0.3) and without it (the cap's own band, as before).
    "K": ("cap", 9.0, 0.1, 15.0, 9.0, lambda t: (3.0 if t < 3.0 else 9.0, 80.0), 0.0, 0.0, (3.0,)),
    "L": ("cap", 9.0, 0.1, 15.0, 9.0, lambda t: (3.0 if t < 3.0 else 9.0, 80.0), 0.0, 0.0, ()),
    # 1.4.0b5, saturating look-ahead after a marked step (maximum pressure per scenario, ``PMAX``):
    # M a lever peak after a preinfusion (the pressure is 2.7 bar at the step, plant limit about 8 bar
    # under flow: puck 6), N the maximum below the target (8 bar for a 9 bar target: the approach limit is the target), O the maximum
    # far above the plant (12 bar on a 9 bar puck), P a second mark during an active step (3 -> 6 -> 9
    # bar), Q a marked step in a cap's loop with the maximum above the cap, R a marked step to a target
    # above the maximum with a stiff puck, S the maximum off (0: linear look-ahead).
    "M": ("pressure", 6.0, 0.2, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
    "N": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
    "O": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
    "P": ("pressure", 9.0, 0.1, 15.0, 9.0,
          lambda t: 3.0 if t < 3.0 else 6.0 if t < 4.2 else 9.0, 0.0, 0.0, (3.0, 4.2)),
    "Q": ("cap", 6.0, 0.1, 15.0, 9.0, lambda t: (3.0 if t < 3.0 else 6.0, 80.0), 0.0, 0.0, (3.0,)),
    "R": ("pressure", 3.5, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
    "S": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0, 0.0, 0.0, (3.0,)),
}
# The maximum pressure (bar) the controller gets per scenario (``ControlParams.max_pressure``);
# default 9. The header line of the scenario carries it.
PMAX = {"M": 9.0, "N": 8.0, "O": 12.0, "Q": 12.0, "R": 7.0, "S": 0.0}


def run(name: str) -> list[str]:
    kind, puck, dead, fill, seconds, goal, pre_s, pre_level, marks = SCENARIOS[name]
    pmax = PMAX.get(name, 9.0)
    saved = pm.PRESSURE_DT
    pm.PRESSURE_DT = DT
    try:
        m = pressure_sim.Machine(puck, dead, 1, fill=fill)
        rows = []
        if kind == "pressure":
            loop = pm.PressureLoop(step_max=pm.PRESSURE_STEP_MAX * DT / 0.1, step_band=pm.PRESSURE_STEP_BAND,
                                   max_pressure=pmax)
            loop.int_max = pm.PRESSURE_INT_MAX_FAST
            loop.sp_weight = pm.PRESSURE_SETPOINT_WEIGHT
            loop.sp_exp = 1.6
            seed = pm.PRESSURE_SEED_SHARE * 100.0 * goal(0.0) / 9.0
            loop.start(seed, None)
            m.command(0.0, pre_level)
            k = 1
            while k * DT <= pre_s + 1e-9:  # the plant alone (the loop starts later)
                m.advance(k * DT)
                k += 1
            rows.append(f"# {name} pressure seed {seed:.9f} pmax {pmax:.9f}")
            level = 0.0
            while k * DT <= seconds + 1e-9:
                t = k * DT
                m.advance(t)
                raw = max(0.0, m.sensor())
                loop.observe(t, raw)
                target = goal(t)
                mark = 1 if round(t, 2) in marks else 0
                if mark:
                    loop.arm_step()
                out = loop.update(t, target, hi=100.0, lead=pm.PRESSURE_LEAD)
                rows.append(f"{name} {t:.2f} {raw:.9f} {target:.9f} 0 {out:.9f} {mark}")
                level = float(round(out))
                m.command(t, level)
                k += 1
        else:
            cap = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=pmax)
            cap.loop.step_max = pm.CAP_STEP_MAX * DT / 0.1
            rows.append(f"# {name} cap pmax {pmax:.9f}")
            m.command(0.0, 0.0)
            k = 1
            while k * DT <= seconds + 1e-9:
                t = k * DT
                m.advance(t)
                raw = max(0.0, m.sensor())
                cap_bar, wanted = goal(t)
                mark = 1 if round(t, 2) in marks else 0
                if mark:
                    cap.arm_step()
                out = cap.update(t, cap_bar, raw, wanted, 9.0)
                rows.append(f"{name} {t:.2f} {raw:.9f} {cap_bar:.9f} {wanted:.9f} {out:.9f} {mark}")
                m.command(t, float(round(out)))
                k += 1
        return rows
    finally:
        pm.PRESSURE_DT = saved


def trace() -> str:
    lines: list[str] = []
    for name in SCENARIOS:
        lines.extend(run(name))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(trace())
