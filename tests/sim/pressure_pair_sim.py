"""A learned pressure pair from another puck (1.2.0a3, review S6, decision 0072).

Shot 1 holds 3 bar on a very coarse puck (0.8 bar per mL/s: the steady power of the
pair is high, a coarse puck needs much power for little pressure); shot 2 asks 9 bar on a
fine, DRY puck (15 mL fill) with that pair in the model. Judged: the source and
the start power of the pressure phase, the true pressure's peak above 9 bar and
the rise time to 8.7 bar. Run in a tree and compare:

    python3 tests/sim/pressure_pair_sim.py run out.json
    python3 tests/sim/pressure_pair_sim.py table before.json after.json
"""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pressure_sim as ps  # noqa: E402
from throttle_sim import tm  # noqa: E402

RATES = {"10 Hz": 0.1, "5 Hz": 0.2}
DEADS = (0.1, 0.3)
SEEDS = (1, 2, 3)
COARSE = 0.8  # bar per mL/s
FIRST_BAR = 3.0
SECOND_BAR = 9.0


def one(rate: str, dead: float, seed: int) -> dict:
    model = tm.ThrottleModel()
    dt = RATES[rate]
    ps.simulate(ps._profile({"pump": {"target": "pressure", "pressure": FIRST_BAR}}),  # noqa: SLF001
                COARSE, dead, seed, seconds=25.0, fill=5.0, model=model, sensor_dt=dt)
    pair = model.pressure_pair
    res = ps.simulate(ps._profile({"pump": {"target": "pressure", "pressure": SECOND_BAR}}),  # noqa: SLF001
                      ps.PUCKS["fine"], dead, seed + 10, seconds=25.0, fill=15.0, model=model,
                      sensor_dt=dt)
    entry = res["pressure_phases"][0]
    rows = res["rows"]
    rise = next((t for t, p, *_ in rows if p >= SECOND_BAR - 0.3), None)
    return {
        "key": [rate, dead, seed], "pair": list(pair) if pair else None, "source": entry["source"],
        "start": entry["start_power"], "peak": max(p for _, p, *_ in rows) - SECOND_BAR, "rise": rise,
    }


def run(out: str) -> None:
    rows = [one(r, d, s) for r in RATES for d in DEADS for s in SEEDS]
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "runs ->", out)


def table(before: str, after: str) -> None:
    old, new = json.loads(Path(before).read_text()), json.loads(Path(after).read_text())
    print("| sensor | n | pair (power %, bar) | source before / after | start power % before / after "
          "| peak above 9 bar before / after (mean / max) | rise to 8.7 bar s before / after |")
    print("|---|---|---|---|---|---|---|")
    for rate in RATES:
        o = [r for r in old if r["key"][0] == rate]
        n = [r for r in new if r["key"][0] == rate]

        def agg(rows, field):
            vals = [r[field] for r in rows if r[field] is not None]
            return f"{statistics.fmean(vals):.2f} / {max(vals):.2f}" if vals else "-"

        def mean(rows, field):
            vals = [r[field] for r in rows if r[field] is not None]
            return f"{statistics.fmean(vals):.1f}" if vals else "-"

        pairs = sorted({tuple(r["pair"]) for r in n if r["pair"]})
        print(f"| {rate} | {len(n)} | {pairs[0] if pairs else '-'} .. {pairs[-1] if pairs else '-'} | "
              f"{'+'.join(sorted({r['source'] for r in o}))} / {'+'.join(sorted({r['source'] for r in n}))} | {mean(o, 'start')} / {mean(n, 'start')} | "
              f"{agg(o, 'peak')} / {agg(n, 'peak')} | {mean(o, 'rise')} / {mean(n, 'rise')} |")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        table(sys.argv[2], sys.argv[3])
