"""Target time simulation, to show it is unchanged (1.1.3b5, decision 0067).

Runs ``throttle_sim.run`` over a grid of pumps, dead times, pucks and
seeds with learning on and off and stores the result of every shot; run it
in two trees and ``compare`` the files: every value must be equal.

    python3 tests/sim/target_time_sim.py run out.json
    python3 tests/sim/target_time_sim.py compare old.json new.json
"""

from __future__ import annotations

import json
from multiprocessing import Pool
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from throttle_sim import Shot, run, tm  # noqa: E402

GAMMAS = (0.7, 1.0, 1.5, 2.2)
DEAD_TIMES = (0.3, 1.0, 1.5, 2.5)
PUCKS = {
    "fast": dict(first_drop=3.0, puck_p=1.8, q_max=8.0),
    "medium": dict(first_drop=5.0, puck_p=1.55),
    "slow": dict(first_drop=8.0, puck_p=1.3),
}
PUMPS = {"F40": (40.0, 40.0), "F10": (10.0, 10.0), "F0": (0.0, 0.0)}
SEEDS = (1, 2, 3, 4)


def one(args):
    gamma, dead, puck, pump, learn, seed = args
    floor, dead_zone = PUMPS[pump]
    shot = Shot(
        seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=floor, dead_zone=dead_zone,
        pump_min=floor, learn=learn, target=36.0, target_time=22.0, **PUCKS[puck],
    )
    model = tm.ThrottleModel()
    res = run(shot, model=model)
    return {
        "key": [gamma, dead, puck, pump, learn, seed],
        "end": res.end, "triggered": res.triggered, "trigger_at": res.trigger_at,
        "unreachable": res.unreachable, "too_late": res.too_late,
        "powers": res.powers, "sample": res.sample, "reason": res.sample_reason,
        "predicted": res.predicted_at_trigger,
    }


def run_all(out: str) -> None:
    jobs = [
        (g, d, p, pump, learn, s)
        for g in GAMMAS for d in DEAD_TIMES for p in PUCKS for pump in PUMPS
        for learn in (False, True) for s in SEEDS
    ]
    with Pool() as pool:
        rows = pool.map(one, jobs, chunksize=8)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "shots ->", out)


def compare(old_path: str, new_path: str) -> None:
    old = json.loads(Path(old_path).read_text())
    new = json.loads(Path(new_path).read_text())
    assert [r["key"] for r in old] == [r["key"] for r in new]
    equal = sum(1 for a, b in zip(old, new) if a == b)  # noqa: B905
    print(f"{equal} of {len(old)} shots identical (end, trigger, powers, sample, reason)\n")
    print("| pump | learning | shots | triggered | mean end s old / new | samples old / new | identical |")
    print("|---|---|---|---|---|---|---|")
    for pump in PUMPS:
        for learn in (False, True):
            a = [r for r in old if r["key"][3] == pump and r["key"][4] is learn]
            b = [r for r in new if r["key"][3] == pump and r["key"][4] is learn]
            ends = lambda rows: statistics.fmean(r["end"] for r in rows if r["end"] is not None)  # noqa: E731
            same = sum(1 for x, y in zip(a, b) if x == y)  # noqa: B905
            print(
                f"| {pump} | {'on' if learn else 'off'} | {len(a)} | "
                f"{sum(1 for r in a if r['triggered'])}/{sum(1 for r in b if r['triggered'])} | "
                f"{ends(a):.2f} / {ends(b):.2f} | "
                f"{sum(1 for r in a if r['sample'])}/{sum(1 for r in b if r['sample'])} | "
                f"{same}/{len(a)} |"
            )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2])
    else:
        compare(sys.argv[2], sys.argv[3])
