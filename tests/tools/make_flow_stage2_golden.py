"""Golden output of the stage 2 simulations (pump control, no pressure sensor).

Stage 2 of the flow feed-forward (1.5.0b1, decision 0089) must give the same
commands as release 1.4.3. This script runs fixed, deterministic simulations
and writes their full output to ``tests/fixtures/flow_stage2_golden.json``:
``run_profile`` of ``tests/throttle_sim.py`` (8 profiles, seeds 1 to 3) and the
functions ``one`` of ``tests/sim/flow_phase_sim.py`` and ``step_one`` of
``tests/sim/flow_latency_sim.py``.

It imports only what 1.4.3 has. The golden file was made by running it in the
base tree (release 1.4.3, commit e6a6bff):

    python3 tests/tools/make_flow_stage2_golden.py --write out.json

``tests/test_flow_feedforward.py`` runs ``scenarios()`` again in the new tree
and compares the result with the file (``==``). Numbers are rounded to 6 digits.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))

import flow_latency_sim  # noqa: E402
import flow_phase_sim  # noqa: E402
from throttle_sim import Shot, pf, run_profile, tm  # noqa: E402

ESPRESSO = dict(puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=3.0)
FREE = dict(puck_p=1.0, w_detect=10.8, first_drop=1.0, q_max=6.0)


def _flow(target: float, duration: float, **pump) -> dict:
    return {"name": "Flow", "duration": duration, "pump": {"target": "flow", "flow": target, **pump}}


def _power(power: float, duration: float) -> dict:
    return {"name": "P", "duration": duration, "pump": power}


# kind -> profile phases, shot arguments, run_profile arguments.
PROFILES: dict[str, dict] = {
    "flow after pause": dict(
        phases=[_power(100, 4.0), _power(0, 3.0), _flow(2.0, 15.0)],
        shot=dict(floor=10.0, dead_zone=10.0, pump_min=10.0, step=1.0, max_time=22.0, **ESPRESSO),
        run=dict(full_flow=5.4, fast_flow=True),
    ),
    "flow after pause slow": dict(
        phases=[_power(100, 1.0), _power(0, 4.0), _flow(3.0, 15.0)],
        shot=dict(floor=0.0, step=1.0, gamma_true=0.7, pump_dead_time=1.0, max_time=20.0, **FREE),
        run=dict(full_flow=5.4),
    ),
    "flow with cap": dict(
        phases=[_power(100, 3.0), _flow(3.0, 20.0, pressure=2.0)],
        shot=dict(floor=0.0, step=2.0, gamma_true=1.5, max_time=23.0, **ESPRESSO),
        run=dict(fast_flow=True),
    ),
    "step": dict(
        phases=[_power(100, 5.0), _flow(2.0, 12.0), _flow(4.0, 12.0)],
        shot=dict(floor=20.0, dead_zone=20.0, pump_min=20.0, grid=(20.0, 100.0, 2.0), max_time=29.0, **ESPRESSO),
        run=dict(full_flow=5.4, fast_flow=True),
    ),
    "step down": dict(
        phases=[_power(100, 5.0), _flow(4.0, 12.0), _flow(2.0, 12.0)],
        shot=dict(floor=10.0, dead_zone=10.0, pump_min=10.0, step=1.0, max_time=29.0,
                  frame=(0.08, 0.12), **ESPRESSO),
        run=dict(full_flow=5.4, fast_flow=True),
    ),
    "flow limit": dict(
        phases=[_power(100, 3.0), {"name": "Press", "duration": 15.0,
                                   "pump": {"target": "pressure", "pressure": 9.0, "flow": 2.5}}],
        shot=dict(floor=10.0, dead_zone=10.0, pump_min=10.0, step=1.0, max_time=18.0, **ESPRESSO),
        run=dict(fast_flow=True),
        pressure=True,
    ),
    "flow limit and cap": dict(
        phases=[_power(100, 2.0), _flow(2.5, 8.0, pressure=6.0),
                {"name": "Press", "duration": 8.0, "pump": {"target": "pressure", "pressure": 6.0, "flow": 2.0}}],
        shot=dict(floor=0.0, step=1.0, max_time=18.0, **ESPRESSO),
        run=dict(),
        pressure=True,
    ),
    "power": dict(
        phases=[_power(100, 3.0), _power(60, 6.0), _power(80, 6.0)],
        shot=dict(floor=10.0, dead_zone=10.0, pump_min=10.0, step=2.0, max_time=16.0, **ESPRESSO),
        run=dict(),
    ),
}


def _round(value):
    """Rounded to 6 digits, tuples as lists, so the output is JSON."""
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {str(k): _round(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_round(v) for v in value]
    return value


def run_scenario(scenario: dict, seed: int, runs: list | None = None) -> dict:
    """One ``run_profile`` shot; ``runs`` collects the profile run."""
    profile = pf.parse_profile(
        {"label": "Golden", "type": "pro", "phases": scenario["phases"]},
        pressure=bool(scenario.get("pressure")),
    )
    shot = Shot(seed=seed, target=None, **scenario["shot"])
    res = run_profile(shot, profile, model=tm.ThrottleModel(), **scenario["run"])
    if runs is not None:
        runs.append(res.run)
    return _round(
        {
            "end": res.end,
            "applied": res.applied,
            "true_flows": res.true_flows,
            "flows": res.flows,
            "weights": res.weights,
            "fast_flows": res.fast_flows,
            "trace": res.trace,
            "phases": res.phases,
            "flow_phases": res.run.flow_phases,
            "final_weight": res.final_weight,
            "stopped_at": res.stopped_at,
            "profile_end": res.profile_end,
        }
    )


def scenarios() -> dict:
    out: dict = {}
    for kind, scenario in PROFILES.items():
        for seed in (1, 2, 3):
            out[f"run_profile {kind} seed {seed}"] = run_scenario(scenario, seed)
    for i, args in enumerate(
        [
            (1.0, 1.0, "espresso", 2.0, True, 1, "F10", False, 6.0),
            (1.5, 1.5, "free", 3.0, False, 2, "F0", True, 1.0),
            (0.7, 2.5, "espresso", 4.5, True, 3, "F10", True, 6.0),
            (2.2, 1.0, "free", 1.5, True, 1, "F0", False, 1.0),
        ]
    ):
        out[f"flow_phase_one {i} {args[2]} {args[3]}"] = _round(flow_phase_sim.one(args))
    for i, args in enumerate(
        [
            ("old", 1.0, 1.0, "5Hz", "up 1.0->2.2", 1),
            ("new", 1.0, 0.3, "10Hz", "up 1.0->2.2", 2),
            ("old", 1.5, 2.0, "3.6Hz", "down 2.2->1.0", 3),
            ("new", 0.7, 1.0, "5Hz", "down 2.2->1.0", 1),
        ]
    ):
        out[f"flow_latency_step_one {i} {args[0]} {args[4]}"] = _round(flow_latency_sim.step_one(args))
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--write":
        raise SystemExit("usage: make_flow_stage2_golden.py --write <path>")
    Path(sys.argv[2]).write_text(json.dumps(scenarios(), sort_keys=True, indent=None) + "\n")
