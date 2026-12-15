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
# name: (kind, puck, dead, fill, seconds, target(t) or (cap, wanted(t)), seed)
SCENARIOS = {
    "A": ("pressure", 6.0, 0.2, None, 8.0, lambda t: 9.0),
    "B": ("pressure", 9.0, 0.1, 15.0, 9.0, lambda t: 3.0 if t < 3.0 else 9.0),
    "C": ("pressure", 3.5, 0.0, None, 8.0, lambda t: min(9.0, 2.0 + 7.0 * (int(t / 0.2) * 0.2) / 4.0)),
    "D": ("cap", 9.0, 0.1, 15.0, 8.0, lambda t: (9.0, 100.0)),
    "E": ("cap", 6.0, 0.3, None, 8.0, lambda t: (5.0, 80.0 if t < 4.0 else 50.0)),
    # 1.4.0b4, step up with pressure present: 3 -> 9 bar at 3 s (the pressure is above 1 bar by then).
    "F": ("pressure", 6.0, 0.1, None, 9.0, lambda t: 3.0 if t < 3.0 else 9.0),
    # The loop starts with the pressure present (the pump ran at 40 % for 2 s before): band 0.3 from the start.
    "G": ("pressure", 6.0, 0.1, None, 8.0, lambda t: 9.0, 2.0, 40.0),
    # The same without pressure (30 % for 0.2 s only: below 1 bar): band 0.7 as before.
    "H": ("pressure", 6.0, 0.1, None, 8.0, lambda t: 9.0, 0.2, 5.0),
    # A linear transition up (2 -> 8 bar over 3 s, 0.1 s ticks) is no step; a step down and a new step up follow.
    "I": ("pressure", 6.0, 0.1, None, 12.0,
          lambda t: 3.0 if t < 2.0 else (min(8.0, 3.0 + 5.0 * (int(t * 10) / 10.0 - 2.0) / 3.0) if t < 6.0
                                         else (4.0 if t < 8.0 else 9.0))),
}


def run(name: str) -> list[str]:
    kind, puck, dead, fill, seconds, goal, *pre = SCENARIOS[name]
    pre_s, pre_level = pre if pre else (0.0, 0.0)
    saved = pm.PRESSURE_DT
    pm.PRESSURE_DT = DT
    try:
        m = pressure_sim.Machine(puck, dead, 1, fill=fill)
        rows = []
        if kind == "pressure":
            loop = pm.PressureLoop(step_max=pm.PRESSURE_STEP_MAX * DT / 0.1, step_band=pm.PRESSURE_STEP_BAND)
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
            rows.append(f"# {name} pressure seed {seed:.9f}")
            level = 0.0
            while k * DT <= seconds + 1e-9:
                t = k * DT
                m.advance(t)
                raw = max(0.0, m.sensor())
                loop.observe(t, raw)
                target = goal(t)
                out = loop.update(t, target, hi=100.0, lead=pm.PRESSURE_LEAD)
                rows.append(f"{name} {t:.2f} {raw:.9f} {target:.9f} 0 {out:.9f}")
                level = float(round(out))
                m.command(t, level)
                k += 1
        else:
            cap = pm.CapLoop(**pm.DEVICE_CAP)
            cap.loop.step_max = pm.CAP_STEP_MAX * DT / 0.1
            rows.append(f"# {name} cap")
            m.command(0.0, 0.0)
            k = 1
            while k * DT <= seconds + 1e-9:
                t = k * DT
                m.advance(t)
                raw = max(0.0, m.sensor())
                cap_bar, wanted = goal(t)
                out = cap.update(t, cap_bar, raw, wanted, 9.0)
                rows.append(f"{name} {t:.2f} {raw:.9f} {cap_bar:.9f} {wanted:.9f} {out:.9f}")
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
