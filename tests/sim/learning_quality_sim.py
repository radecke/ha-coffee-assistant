"""How well do flow phases (and Target time) learn the pump exponent?

One shot with a fresh pump model (gamma 1, nothing learned) and pump
throttle learning on; the result is the model's gamma after the shot, to be
compared with the pump's true gamma. Run in two trees (before / after) and
``compare``; Target time is the reference (it is the same code in both).

    python3 tests/sim/learning_quality_sim.py run out.json
    python3 tests/sim/learning_quality_sim.py compare before.json after.json
"""

from __future__ import annotations

import json
from multiprocessing import Pool
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import Shot, pf, run, run_profile, tm  # noqa: E402

GAMMAS = (0.7, 1.0, 1.5, 2.2)
DEADS = (1.0, 1.5, 2.5)
TARGETS = (1.5, 2.0, 3.0)
SEEDS = (1, 2, 3)
PUMPS = {"F10": 10.0, "F0": 0.0}
# Pucks: espresso (flow rises, exponent 1.55 as installed), mid (constant
# 4 g/s, exponent 1), free (water from the first second: late timer).
PUCKS = {
    "espresso": (dict(puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=3.5), 1.55),
    # Espresso with a freer puck: the flow at 100 % rises to ~5 g/s.
    "espresso_hi": (dict(puck_p=1.55, w_detect=3.0, first_drop=5.0, q_max=6.0), 1.55),
    "mid": (dict(puck_p=1.0, w_detect=8.0, first_drop=5.0, q_max=6.0), 1.0),
    "free": (dict(puck_p=1.0, w_detect=10.8, first_drop=1.0, q_max=6.0), 1.55),
}
PRES = (6.0, 10.0)  # s at full power before the flow phase


def _flow_profile(target: float, pre: float):
    return pf.parse_profile({"label": "Q", "type": "pro", "phases": [
        {"name": "Fill", "duration": pre, "pump": 100},
        {"name": "Flow", "duration": 15, "pump": {"target": "flow", "flow": target}},
    ]})


def one(args):
    kind, gamma, dead, puck, pump, target, pre, seed = args
    floor = PUMPS[pump]
    shape, exponent = PUCKS[puck]
    model = tm.ThrottleModel()
    if kind == "target_time":
        shot = Shot(
            seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=floor,
            dead_zone=floor, pump_min=floor, learn=True, target=36.0, target_time=22.0,
            exponent=exponent, **shape,
        )
        res = run(shot, model=model)
        got = res.sample is not None and tm.throttle_update(model, res.sample, floor)
        reason = res.sample_reason
    else:
        shot = Shot(
            seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=floor, dead_zone=floor,
            pump_min=floor, step=1.0, target=None, max_time=pre + 15.0, exponent=exponent,
            outliers=False, **shape,
        )
        res = run_profile(shot, _flow_profile(target, pre), model=model, learn=True, full_flow=5.4)
        entry = res.run.flow_phases[0] if res.run.flow_phases else {}
        got = bool(entry.get("learned"))
        reason = entry.get("sample_reason")
    return {
        "key": [kind, gamma, dead, puck, pump, target, pre, seed],
        "learned": got, "gamma": model.gamma if got else None, "reason": reason,
    }


def run_all(out: str) -> None:
    jobs = []
    for pump in PUMPS:
        for gamma in GAMMAS:
            for dead in DEADS:
                for puck in PUCKS:
                    for seed in SEEDS:
                        jobs.append(("target_time", gamma, dead, puck, pump, 0.0, 0.0, seed))
                        for target in TARGETS:
                            for pre in PRES:
                                jobs.append(("flow", gamma, dead, puck, pump, target, pre, seed))
    with Pool() as pool:
        rows = pool.map(one, jobs, chunksize=8)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "shots ->", out)


def _cell(rows, truth):
    got = [r["gamma"] for r in rows if r["learned"]]
    if not got:
        return f"0/{len(rows)} learned"
    err = statistics.fmean(abs(g - truth) for g in got)
    return (
        f"{len(got)}/{len(rows)} learned, mean {statistics.fmean(got):.2f} "
        f"[{min(got):.2f}-{max(got):.2f}], mean |error| {err:.2f}"
    )


def compare(before_path: str, after_path: str) -> None:
    before = json.loads(Path(before_path).read_text())
    after = json.loads(Path(after_path).read_text())
    print("| pump | puck | phase before | true gamma | Target time | flow phase before | flow phase after |")
    print("|---|---|---|---|---|---|---|")
    for pump in PUMPS:
        for puck in PUCKS:
            for pre in (None, *PRES):
                for gamma in GAMMAS:
                    def sel(rows, kind):
                        return [
                            r for r in rows
                            if r["key"][0] == kind and r["key"][4] == pump and r["key"][3] == puck
                            and r["key"][1] == gamma
                            and (kind == "target_time" or r["key"][6] == pre)
                        ]
                    if pre is None:
                        continue
                    tt = _cell(sel(after, "target_time"), gamma)
                    print(
                        f"| {pump} | {puck} | {pre:g} s | {gamma} | {tt} | "
                        f"{_cell(sel(before, 'flow'), gamma)} | {_cell(sel(after, 'flow'), gamma)} |"
                    )
    tt_b = [r for r in before if r["key"][0] == "target_time"]
    tt_a = [r for r in after if r["key"][0] == "target_time"]
    print(f"\nTarget time before = after: {tt_b == tt_a} ({len(tt_a)} shots)")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2])
    else:
        compare(sys.argv[2], sys.argv[3])
