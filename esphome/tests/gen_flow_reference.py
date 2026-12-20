"""Reference values of the flow feed-forward for the native test.

The device mode ``flow`` (components/psm_pump/pump_logic.h ``FlowFeedForward``) is a mirror of
``FlowParams.power_for`` in ``custom_components/coffee_assistant/flow_model.py``. This script
evaluates the Python model on a grid of (machine, pump factors, trim, power curve, pressure,
target flow) and writes the numbers the device gets (``FlowParams.device_values()``, the trim
folded into the three levels) and the power the model gives. The native test
(test_pump_logic.cpp) feeds the same numbers to the C++ code and requires the same power, and the
same whole percent after the device's rounding (``psm_quantise``: half up).

    python3 esphome/tests/gen_flow_reference.py > esphome/tests/flow_reference.txt

Columns: target P a b level_vlo level_lo level_hi gamma f_m f power quantised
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


def _load_const():
    """const.py on its own (the package import would need Home Assistant)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("ca_const", ROOT / "custom_components" / "coffee_assistant" / "const.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_CONST = _load_const()
# device_values() key -> (min, max, step) of the number Home Assistant writes it to
_SPEC = {
    key: next(spec for spec in _CONST.PRESSURE_DEVICE_FLOW_PARAMS if spec[0] == oid)[2:]
    for key, oid in _CONST.PRESSURE_DEVICE_FLOW_KEYS.items()
}


def as_written(key: str, value: float) -> float:
    """The value as Home Assistant writes it (pressure_device.py ``_clean``): inside the range of the
    number, rounded to its step."""
    lo, hi, step = _SPEC[key]
    return round(min(hi, max(lo, value)), max(0, round(-math.log10(step))))

A = (6.0, 10.0)
SLOPE = (0.054, 0.065, 0.074)
FACTORS = ((1.0, 1.0, 1.0, 1.0), (0.7, 0.8, 1.2, 1.1), (1.2, 1.3, 0.7, 0.9))  # s_vlo, s_lo, s_hi, trim
GAMMA = (0.7, 1.0, 1.5)
MINIMUM = ((0.0, 0.0), (10.0, 10.0), (6.0, 12.0))  # f_m, f
# 12.1 and 13.75 bar sit where Q_full / a is just above 0.1 (0.105 and 0.106 for the slopes
# 0.074 and 0.065): a stall share a little too high (0.11) gives 100 % there and fails.
PRESSURE = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.5, 5.0, 6.0, 7.25, 8.0, 9.0, 12.0, 12.1, 13.75, 14.5)
TARGET = (0.0, 0.3, 1.0, 2.0, 3.5, 8.0)


def quantised(power: float) -> int:
    """psm_quantise: whole percent, half up (lroundf for the non-negative values here)."""
    return int(math.floor(min(100.0, max(0.0, power)) + 0.5))


def trace() -> str:
    rows = []
    for a, slope, (s_vlo, s_lo, s_hi, trim), gamma, (f_m, f) in itertools.product(A, SLOPE, FACTORS, GAMMA, MINIMUM):
        params = fm.FlowParams(a=a, slope=slope, s_vlo=s_vlo, s_lo=s_lo, s_hi=s_hi, trim=trim, gamma=gamma, f_m=f_m, f=f)
        # What the device receives: every number rounded to the step of its entity. The expected
        # power comes from a model with exactly these numbers.
        dev = {key: as_written(key, value) for key, value in params.device_values().items()}
        params = fm.FlowParams(
            a=dev["a"], slope=-dev["b"] / dev["a"], s_vlo=dev["level_vlo"], s_lo=dev["level_lo"], s_hi=dev["level_hi"],
            gamma=dev["gamma"], f_m=dev["f_m"], f=dev["f"],
        )
        for pressure, target in itertools.product(PRESSURE, TARGET):
            power = params.power_for(target, pressure)
            rows.append(
                f"{target!r} {pressure!r} {dev['a']!r} {dev['b']!r} {dev['level_vlo']!r} {dev['level_lo']!r} {dev['level_hi']!r} "
                f"{dev['gamma']!r} {dev['f_m']!r} {dev['f']!r} {power:.9g} {quantised(power)}"
            )
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    sys.stdout.write(trace())
