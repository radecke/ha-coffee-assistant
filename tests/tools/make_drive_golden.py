"""Golden output of everything the drive and the free cap (1.7.0b1, decision 0094) must not touch.

``tests/test_flow_drive.py`` runs ``scenarios()`` again and compares with
``tests/fixtures/drive_unchanged_golden.json``, made in the base tree (1.6.0b3, commit d4b39a6):

    python3 tests/tools/make_drive_golden.py --write tests/fixtures/drive_unchanged_golden.json

Covered: every stage without a pressure sensor (with and without the setting *Flow at 100 %*),
pressure phases with a sensor (plain, with a flow limit = "Max. flow", marked steps up, the built-in
lever), flow phases with a transition and no cap, and the device's cap loop as it runs a marked step.
It imports only what the base has. Outputs are stored as SHA-256 of their rounded JSON.
"""

from __future__ import annotations

import functools
import hashlib
import importlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_flow_stage2_golden as stage2  # noqa: E402
import pressure_sim as ps  # noqa: E402
from throttle_sim import pf  # noqa: E402

fm = importlib.import_module("coffee_pure.flow_model")
pm = importlib.import_module("coffee_pure.pressure_model")

_PARAMS = fm.FlowParams(a=8.0, f_m=10.0, f=10.0)


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(stage2._round(value), sort_keys=True).encode()).hexdigest()  # noqa: SLF001


def _press(pressure: float, duration: float, **pump) -> dict:
    return {"name": "Press", "duration": duration, "pump": {"target": "pressure", "pressure": pressure, **pump}}


def _bloom() -> dict:
    return {"name": "Bloom", "duration": 3.0, "pump": 0}


def _ramped_flow(flow: float, duration: float, ramp: float) -> dict:
    return {
        "name": "Flow", "duration": duration, "pump": {"target": "flow", "flow": flow},
        "transition": {"type": "linear", "duration": ramp},
    }


PRESSURE_PROFILES = {
    "pressure 9": [_press(9.0, 40.0)],
    "max flow": [{"name": "Fill", "duration": 3.0, "pump": 100}, _press(9.0, 30.0, flow=2.5)],
    "marked step": [_press(3.0, 10.0), _bloom(), _press(9.0, 15.0)],
    "marked step with max flow": [_press(3.0, 10.0), _press(9.0, 20.0, flow=2.0)],
    "flow with transition": [_press(2.0, 8.0), _ramped_flow(2.0, 20.0, 2.0)],
}


def _no_sensor() -> dict:
    """The stage 2 scenarios of the flow feed-forward, again with a flow model set."""
    out = {f"stage2 {k}": _digest(v) for k, v in stage2.scenarios().items()}
    original = pf.ProfileRun
    pf.ProfileRun = functools.partial(original, flow_model=_PARAMS)
    try:
        for kind, scenario in stage2.PROFILES.items():
            if not scenario.get("pressure"):
                out[f"stage2 with model {kind}"] = _digest(stage2.run_scenario(scenario, 2))
    finally:
        pf.ProfileRun = original
    return out


def _with_sensor() -> dict:
    out: dict = {}
    original = pf.ProfileRun
    for label, extra in (("", {}), (" with model", {"flow_model": _PARAMS})):
        pf.ProfileRun = functools.partial(original, **extra) if extra else original
        try:
            profiles = {
                **{k: pf.parse_profile({"label": "G", "type": "pro", "phases": v}, pressure=True)
                   for k, v in PRESSURE_PROFILES.items()},
                "lever": pf.builtin(pf.PROFILE_LEVER_9_6),
            }
            for kind, profile in profiles.items():
                for seed, puck in ((1, "medium"), (2, "coarse")):
                    res = ps.simulate(profile, ps.PUCKS[puck], 0.3, seed, seconds=35.0, fill=None)
                    out[f"pressure {kind}{label} {puck}"] = _digest(
                        {"rows": res["rows"], "phases": res["phases"], "pressure": res["pressure_phases"]}
                    )
        finally:
            pf.ProfileRun = original
    return out


def _device_marked_step() -> dict:
    """The device's cap loop with a step mark (a pressure phase with a flow limit)."""
    loop = pm.CapLoop(**pm.DEVICE_CAP, max_pressure=9.0)
    out = []
    for i in range(800):
        t = i * 0.01
        pressure = min(9.5, 2.0 + 2.0 * t + 0.1 * ((i % 7) - 3))
        if i == 100:
            loop.arm_step()
        out.append(loop.update(t, 9.0, pressure, 60.0))
    return {"device cap marked step": _digest(out)}


def scenarios() -> dict:
    return {**_no_sensor(), **_with_sensor(), **_device_marked_step()}


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--write":
        raise SystemExit("usage: make_drive_golden.py --write <path>")
    Path(sys.argv[2]).write_text(json.dumps(scenarios(), sort_keys=True, indent=1) + "\n")
