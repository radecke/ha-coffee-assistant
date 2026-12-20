"""Reference values of the flow feed-forward for the native test.

The device mode ``flow`` (components/psm_pump/pump_logic.h ``FlowFeedForward``) is a mirror of
``FlowParams.power_for`` in ``custom_components/coffee_assistant/flow_model.py``. This script
evaluates the Python model on a grid of (machine, pump factors, trim, power curve, pressure,
target flow) and writes the numbers the device gets (``FlowParams.device_values()``, the trim
folded into the two levels) and the power the model gives. The native test
(test_pump_logic.cpp) feeds the same numbers to the C++ code and requires the same power, and the
same whole percent after the device's rounding (``psm_quantise``: half up).

    python3 esphome/tests/gen_flow_reference.py > esphome/tests/flow_reference.txt

Columns: target P a b level_lo level_hi gamma f_m f power quantised
"""

from __future__ import annotations

import importlib
import itertools
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "sim"))
sys.path.insert(0, str(ROOT / "tests"))

import pressure_sim  # noqa: E402,F401  (sets up the import path of the pure modules)

fm = importlib.import_module("coffee_pure.flow_model")

A = (6.0, 10.0)
SLOPE = (0.054, 0.065, 0.074)
FACTORS = ((1.0, 1.0, 1.0), (0.8, 1.2, 1.1), (1.3, 0.7, 0.9))  # s_lo, s_hi, trim
GAMMA = (0.7, 1.0, 1.5)
MINIMUM = ((0.0, 0.0), (10.0, 10.0), (6.0, 12.0))  # f_m, f
PRESSURE = (0.0, 1.0, 3.0, 4.5, 5.0, 6.0, 7.25, 8.0, 9.0, 12.0, 14.5)
TARGET = (0.0, 0.3, 1.0, 2.0, 3.5, 8.0)


def quantised(power: float) -> int:
    """psm_quantise: whole percent, half up (lroundf for the non-negative values here)."""
    return int(math.floor(min(100.0, max(0.0, power)) + 0.5))


def trace() -> str:
    rows = []
    for a, slope, (s_lo, s_hi, trim), gamma, (f_m, f) in itertools.product(A, SLOPE, FACTORS, GAMMA, MINIMUM):
        params = fm.FlowParams(a=a, slope=slope, s_lo=s_lo, s_hi=s_hi, trim=trim, gamma=gamma, f_m=f_m, f=f)
        dev = params.device_values()
        for pressure, target in itertools.product(PRESSURE, TARGET):
            power = params.power_for(target, pressure)
            rows.append(
                f"{target!r} {pressure!r} {dev['a']!r} {dev['b']!r} {dev['level_lo']!r} {dev['level_hi']!r} "
                f"{dev['gamma']!r} {dev['f_m']!r} {dev['f']!r} {power:.9g} {quantised(power)}"
            )
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    sys.stdout.write(trace())
