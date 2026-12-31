"""Reference traces of the drive and of the free cap (1.7.0, decision 0094) for the native test.

The pump device mirrors ``FlowDrive`` (flow_model.py) and ``CapLoop(free=True)`` (pressure_model.py).
This script runs the Python code on made-up pressure and power sequences; the native test
(test_pump_logic.cpp) feeds the same inputs to the C++ code and requires the same answers.

    python3 esphome/tests/gen_drive_reference.py > esphome/tests/drive_reference.txt

Lines: ``D a b level_vlo level_lo level_hi gamma f_m f target start_flow cap water`` opens a drive case
(``water`` -1: none written, the cautious tau),
``d dt pressure power alive reason`` is one step of it. ``C cap`` opens a cap case,
``c t dt pressure wanted out`` one step.
"""

from __future__ import annotations

import importlib
import itertools
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "sim"))
sys.path.insert(0, str(ROOT / "tests"))

import pressure_sim  # noqa: E402,F401  (sets up the import path of the pure modules)

fm = importlib.import_module("coffee_pure.flow_model")
pm = importlib.import_module("coffee_pure.pressure_model")

DT = 0.0103  # not a round 10 ms: no comparison falls exactly on a float boundary
REASONS = [None, fm.DRIVE_FILLED, fm.DRIVE_PRESSURE, fm.DRIVE_BACKSTOP, fm.DRIVE_CAP]

MODELS = (
    dict(a=6.3, slope=0.065, s_vlo=1.0, s_lo=1.0, s_hi=1.0, gamma=1.0, f_m=10.0, f=10.0),
    dict(a=10.0, slope=0.054, s_vlo=1.2, s_lo=0.9, s_hi=1.1, gamma=1.3, f_m=15.0, f=20.0),
)
# (start pressure, rise bar/s, plateau bar, pump power, ripple bar)
SHAPES = (
    (0.0, 0.0, 0.0, 100.0, 0.0),  # dry puck: no pressure at all (the backstop or the water ends it)
    (0.9, 0.4, 3.0, 100.0, 0.02),
    (1.5, 3.0, 9.0, 100.0, 0.05),
    (0.3, 1.0, 1.0, 100.0, 0.0),
    (1.0, 0.1, 1.2, 60.0, 0.0),
)
# (target, start flow, cap)
ASKS = ((4.0, 0.8, 0.0), (3.0, 0.0, 0.0), (2.0, 1.6, 0.0), (8.0, 0.1, 0.0), (4.0, 0.5, 2.0), (1.0, 0.95, 9.0))


# s of missing flow Home Assistant may send as water (the learned drive strength)
WATERS = (0.6, 1.0, 2.0)


def drive_cases() -> list[str]:
    out = []
    cases = itertools.product(MODELS, SHAPES, ASKS)
    for n, (model, (p0, rise, top, power, ripple), (target, start, cap)) in enumerate(cases):
        water = None if n % 2 else round(WATERS[n // 2 % len(WATERS)] * (target - start), 2)
        params = fm.FlowParams(**model)
        v = params.device_values()
        out.append(
            f"D {v['a']!r} {v['b']!r} {v['level_vlo']!r} {v['level_lo']!r} {v['level_hi']!r} {v['gamma']!r} "
            f"{v['f_m']!r} {v['f']!r} {target!r} {start!r} {cap!r} {-1.0 if water is None else water!r}"
        )
        drive = fm.FlowDrive(target, start, water)
        for i in range(250):
            pressure = min(top, p0 + rise * i * DT) + ripple * ((i % 5) - 2)
            pressure = round(max(0.0, pressure + 0.0013), 4)
            alive = drive.update(0.0 if i == 0 else DT, pressure, power, params, cap)
            out.append(f"d {0.0 if i == 0 else DT!r} {pressure!r} {power!r} {int(alive)} {REASONS.index(drive.reason)}")
            if not alive:
                break
    return out


# (cap, list of (seconds, pressure from, pressure to, wanted from, wanted to))
CAP_CASES = (
    # The pressure stands at 1 bar while the wish ramps up.
    (2.0, ((2.0, 1.0, 1.0, 11.0, 68.0), (1.0, 1.0, 1.1, 68.0, 68.0))),
    # A fast rise into the cap: the loop has to take over.
    (2.0, ((0.3, 0.0, 0.2, 100.0, 100.0), (1.5, 0.2, 2.6, 100.0, 100.0), (2.0, 2.6, 1.9, 100.0, 100.0))),
    (9.0, ((4.0, 0.0, 9.6, 100.0, 100.0), (3.0, 9.6, 8.4, 100.0, 70.0))),
    # A rise, then the pressure stands and the wish ramps: the loop keeps no memory of the rise.
    (2.0, ((1.0, 0.2, 0.9, 20.0, 20.0), (1.0, 0.9, 0.9, 20.0, 20.0), (2.0, 0.9, 0.9, 20.0, 80.0))),
    # A rising wish between CAP_TRACK_FULL and CAP_TRACK of the cap (the ceiling rises less) and above.
    (2.0, ((1.0, 1.2, 1.2, 30.0, 30.0), (2.0, 1.2, 1.2, 30.0, 90.0), (2.0, 1.5, 1.5, 20.0, 90.0))),
)


def cap_cases() -> list[str]:
    # As the device runs it (gen_controller_reference.py): a step every 10 ms, the per-step bound per 10 ms.
    saved, pm.PRESSURE_DT = pm.PRESSURE_DT, DT
    out = []
    for cap, parts in CAP_CASES:
        out.append(f"C {cap!r}")
        loop = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=9.0, free=True)
        loop.loop.step_max = pm.CAP_STEP_MAX * DT / 0.1
        t = 0.0
        i = 0
        for seconds, p_a, p_b, w_a, w_b in parts:
            steps = int(round(seconds / DT))
            for k in range(steps):
                x = k / steps
                t += DT
                i += 1
                pressure = round(p_a + (p_b - p_a) * x + 0.02 * ((i % 5) - 2), 4)
                wanted = round(w_a + (w_b - w_a) * x, 4)
                got = loop.update(t, cap, pressure, wanted)
                out.append(f"c {t!r} {DT!r} {pressure!r} {wanted!r} {got:.6f}")
    pm.PRESSURE_DT = saved
    return out


def trace() -> str:
    return "\n".join(drive_cases() + cap_cases()) + "\n"


if __name__ == "__main__":
    sys.stdout.write(trace())
