"""Step up with pressure present (1.4.0b4): simulation table, base against new.

Cases of the fix run ``druckphase-anlauf`` in the repo's plant (``pressure_sim.Machine``, the
calibrated line, 16 Hz sensor with noise and ripple, scale into the run's own filter):

    (a) Lever 9->6 from a 3 bar preinfusion (the peak phase starts with the pressure present)
    (b) Classic 9 bar from 0 bar
    (c) 3 bar preinfusion from 0 bar
    (d) step 2 -> 6 bar on a wet puck
    (e) linear transition 9 -> 6 bar
    (f) 3 bar cap (power phase of 100 % with a 3 bar cap)
    (g) Classic 9 bar (ease-in 3 -> 9 bar over 2 s) at a 5 Hz, 2 Hz and 1 Hz sensor

Columns: time to 100 % power, time to 90 % of the target (both from the start of the phase
looked at), overshoot (bar above the target), steady error (mean of the last 3 s of the
phase against its target; case (e): the overshoot is measured against the final target only after the
transition has ended, 15 s into the phase). ``hash`` is the hash of the true pressure and the commands of the
whole shot: equal hashes mean an identical run.

    python3 tests/sim/druckphase_anlauf_sim.py run out.json     # in a tree (base or new)
    python3 tests/sim/druckphase_anlauf_sim.py table base.json new.json
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pressure_sim as ps  # noqa: E402
from throttle_sim import pf  # noqa: E402

PUCKS = {"fine": 9.0, "medium": 6.0, "coarse": 3.5}
DEADS = (0.1, 0.2, 0.3)
SEEDS = (1, 2, 3)
LONG = 40.0


def _prof(phases: list[dict]):
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": phases}, pressure=True)


def _p(pressure, duration=None, **extra):
    return {"name": "p", "duration": duration if duration is not None else 120.0,
            "pump": {"target": "pressure", "pressure": pressure}, **extra}


_CLASSIC = _prof([{"name": "brew", "duration": 120, "pump": {"target": "pressure", "pressure": 9},
                   "transition": {"type": "ease-in", "duration": 2}}])

# case -> (profile, shot seconds, index of the phase looked at, its target, fill, window end s,
#          sensor interval, overshoot from s after the phase start)
CASES = {
    "a": (_prof([
        {"name": "pre", "duration": 12, "pump": {"target": "pressure", "pressure": 3}},
        _p(9, 8),
        _p(6, 120.0, transition={"type": "linear", "duration": 15}),
    ]), LONG, 1, 9.0, None, 8.0, ps.SENSOR_DT, 0.0),
    "b": (_prof([_p(9)]), LONG, 0, 9.0, None, LONG, ps.SENSOR_DT, 0.0),
    "c": (_prof([_p(3)]), LONG, 0, 3.0, None, LONG, ps.SENSOR_DT, 0.0),
    "d": (_prof([_p(2, 10), _p(6)]), LONG, 1, 6.0, 2.0, LONG, ps.SENSOR_DT, 0.0),
    "e": (_prof([_p(9, 10), _p(6, 120.0, transition={"type": "linear", "duration": 15})]),
          LONG, 1, 6.0, None, LONG, ps.SENSOR_DT, 15.0),
    "f": (_prof([{"name": "p", "duration": 120.0,
                  "pump": {"target": "power", "power": 100, "pressure": 3.0}}]),
          LONG, 0, 3.0, None, LONG, ps.SENSOR_DT, 0.0),
    "g5": (_CLASSIC, LONG, 0, 9.0, None, LONG, 0.2, 0.0),
    "g2": (_CLASSIC, LONG, 0, 9.0, None, LONG, 0.5, 0.0),
    "g1": (_CLASSIC, LONG, 0, 9.0, None, LONG, 1.0, 0.0),
}


def one(case: str, puck: str, dead: float, seed: int) -> dict:
    prof, seconds, idx, target, fill, end, sdt, over_from = CASES[case]
    res = ps.simulate(prof, PUCKS[puck], dead, seed, seconds=seconds, fill=fill, sensor_dt=sdt)
    t0 = next((p[0] for p in res["phases"] if p[1] == idx), 0.0)
    rows = [r for r in res["rows"] if t0 <= r[0] <= t0 + end]
    t100 = next((t - t0 for t, _, _, cmd, _ in rows if cmd >= 99.5), None)
    t90 = next((t - t0 for t, p, *_ in rows if p >= 0.9 * target), None)
    over = max(p for t, p, *_ in rows if t >= t0 + over_from) - target
    tail = [p for t, p, *_ in rows if t >= rows[-1][0] - 3.0]
    blob = json.dumps([[r[0], round(r[1], 6), round(r[3], 6)] for r in res["rows"]]).encode()
    return {"t100": t100, "t90": t90, "over": round(over, 3), "sse": round(statistics.fmean(tail) - target, 3),
            "t0": t0, "hash": hashlib.sha1(blob).hexdigest()[:12]}


def run(out: str) -> None:
    data = {}
    for case in CASES:
        for puck in PUCKS:
            for dead in DEADS:
                for seed in SEEDS:
                    data[f"{case}|{puck}|{dead}|{seed}"] = one(case, puck, dead, seed)
    Path(out).write_text(json.dumps(data, indent=1))


def _fmt(v):
    return "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))


def table(base_f: str, new_f: str) -> None:
    base, new = json.loads(Path(base_f).read_text()), json.loads(Path(new_f).read_text())
    print("| case | state | time to 100 % (s) | time to 90 % (s) | overshoot (bar) | steady error (bar) |")
    print("|---|---|---|---|---|---|")
    for case in CASES:
        key = f"{case}|medium|0.2|1"
        for name, d in (("base", base), ("new", new)):
            m = d[key]
            print(f"| {case} | {name} | {_fmt(m['t100'])} | {_fmt(m['t90'])} | {_fmt(m['over'])} | {_fmt(m['sse'])} |")
    print()
    for case in CASES:
        keys = [k for k in base if k.startswith(case + "|")]
        same = sum(1 for k in keys if base[k]["hash"] == new[k]["hash"])
        print(f"case {case}: {same} of {len(keys)} runs identical (puck x dead time x seed)")
    # Over all pucks for the cases that change: the mean of the columns.
    for case in ("a", "d"):
        for name, d in (("base", base), ("new", new)):
            ms = [v for k, v in d.items() if k.startswith(case + "|")]
            print(f"case {case} {name}: mean t100 {_mean([m['t100'] for m in ms])}, t90 {_mean([m['t90'] for m in ms])}, "
                  f"over {_mean([m['over'] for m in ms])}, sse {_mean([m['sse'] for m in ms])}")


def _mean(vals):
    v = [x for x in vals if x is not None]
    return f"{statistics.fmean(v):.2f} ({len(v)}/{len(vals)})" if v else "-"


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        table(sys.argv[2], sys.argv[3])
