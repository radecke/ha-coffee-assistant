"""Guard for the in-shot trim (1.7.0b7) on the simulated machine of ``sim/pump_shape_sim.py``:
the overshoot of a flow step with a right model, and what a wrong model gets corrected. No Home
Assistant needed; the runs are deterministic. The limits lie just above the values of the rule as
it was introduced; with the trim of 1.7.0b6 the overshoot limits are broken. The whole grid:
``python3 tests/sim/pump_shape_sim.py run|trim out.json``.
"""

from __future__ import annotations

from pathlib import Path
import statistics
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

import pump_shape_sim as sim  # noqa: E402

# (dead time s, scale Hz, seed)
RUNS = ((0.3, 4.5, 1), (0.6, 10.0, 2), (0.3, 10.0, 3), (0.6, 4.5, 1))
TOO_HIGH = {"err": 0.2, "measured": False}  # *Flow at 100 %* 20 % above the pump's
TOO_LOW = {"err": -0.2, "measured": False}


def _runs(case: str, puck: str, **wrong) -> dict:
    rows = [sim.sensor_run(case, "ulka", 0.0, puck, *run, False, **wrong) for run in RUNS]
    return {
        "over": statistics.fmean(r["over"] for r in rows),
        "mae": statistics.fmean(r["mae"] for r in rows),
        "never": sum(r["settle"] is None for r in rows),
    }


# g/s above the target; 1.7.0b6: 0.24, 0.60, 0.25
@pytest.mark.parametrize(
    ("case", "puck", "limit"),
    [("step", "soft", 0.14), ("step", "dense", 0.52), ("start boost after a pause", "dense", 0.13)],
)
def test_a_step_does_not_overshoot_more_than_introduced(case, puck, limit) -> None:
    assert _runs(case, puck)["over"] <= limit


@pytest.mark.parametrize(
    ("puck", "wrong", "over", "mae"),
    [
        # entered too low: 1.7.0b6 overshoots by 0.46 and 0.68 g/s
        ("soft", TOO_LOW, 0.22, 0.14), ("dense", TOO_LOW, 0.50, 0.39),
        # entered too high: the trim has to come down while the pressure rises, the slow direction
        ("soft", TOO_HIGH, 0.03, 0.15), ("dense", TOO_HIGH, 0.15, 0.37),
    ],
)
def test_a_wrong_model_is_still_corrected(puck, wrong, over, mae) -> None:
    got = _runs("step", puck, **wrong)
    assert got["over"] <= over and got["mae"] <= mae and got["never"] == 0
