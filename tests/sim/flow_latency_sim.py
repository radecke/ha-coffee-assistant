"""Flow controller and flow exit latency (1.2.0a3, decision 0072).

Two scenarios on the simulated machine of ``tests/throttle_sim.py`` at three
scale frame rates (10 Hz: the old comments' assumption; 5 Hz and the 0.2-0.35 s
range: what the recorder shows, 4-5 frames per s):

- ``step``: espresso puck, 6 s full power, flow phase A, flow phase B. Metrics
  from the step at the start of B, judged on the TRUE flow: settling time (all
  within BAND of B for HOLD_S), overshoot, and the swing of the last 5 s.
- ``exit``: a flow exit (``gte`` while the puck's flow rises, ``lte`` while the
  flow falls after a power drop); latency = exit time minus the time the TRUE
  flow crossed the threshold.

``old`` is the 2 s estimate with the controller's 3.5 s wait and the 1 s exit
hold (what 1.2.0a2 does), ``new`` the fast estimate with the learned lag.
Run in a tree and compare:

    python3 tests/sim/flow_latency_sim.py run out.json [old|new]
    python3 tests/sim/flow_latency_sim.py table old.json new.json > tables.md
"""

from __future__ import annotations

import json
from multiprocessing import Pool
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from throttle_sim import Shot, pf, run_profile, tm  # noqa: E402

RATES = {"10Hz": (0.08, 0.12), "5Hz": (0.18, 0.22), "3.6Hz": (0.2, 0.35)}
GAMMAS = (0.7, 1.0, 1.5, 2.2)
DEAD_TIMES = (0.3, 1.0, 2.0)
STEPS = {"up 1.0->2.2": (1.0, 2.2), "down 2.2->1.0": (2.2, 1.0)}
SEEDS = (1, 2, 3)
PUCK = dict(puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=3.0)
PRE_S = 6.0
A_S = 14.0
B_S = 14.0
BAND = 0.3
# The flow after the step is the puck's at 100 % times the pump (up to ~2.9 g/s).
HOLD_S = 2.0
SHOT_SHOTS = 3  # shots in a row with one model (new: the lag is learned)


def _step_profile(a: float, b: float):
    return pf.parse_profile({
        "label": "Step", "type": "pro",
        "phases": [
            {"name": "P1", "duration": PRE_S, "pump": 100},
            {"name": "A", "duration": A_S, "pump": {"target": "flow", "flow": a}},
            {"name": "B", "duration": B_S, "pump": {"target": "flow", "flow": b}},
        ],
    })


def _shot(seed, gamma, dead, rate, **kw):
    return Shot(
        seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=10.0, dead_zone=10.0,
        pump_min=10.0, step=1.0, target=None, frame=RATES[rate],
        max_time=PRE_S + A_S + B_S, **PUCK, **kw,
    )


def step_one(args):
    mode, gamma, dead, rate, stepname, seed = args
    a, b = STEPS[stepname]
    model = tm.ThrottleModel()
    out = []
    # The shots of a row: with ``new`` the lag is learned across them; the
    # last one is judged (``old`` has nothing to learn: same as one shot).
    for n in range(SHOT_SHOTS if mode == "new" else 1):
        shot = _shot(seed + 10 * n, gamma, dead, rate)
        res = run_profile(shot, _step_profile(a, b), model=model, full_flow=5.4,
                          fast_flow=(mode == "new"))
        start = PRE_S + A_S
        flows = [(t, q) for t, q in res.true_flows if start <= t <= start + B_S]
        reach = next(
            (t - start for t, q in flows
             if all(abs(q2 - b) <= BAND for t2, q2 in flows if t <= t2 <= t + HOLD_S)
             and t + HOLD_S <= start + B_S),
            None,
        )
        settle = start + dead + 1.5
        late = [q for t, q in flows if t >= settle]
        sign = 1.0 if b > a else -1.0
        over = max([sign * (q - b) for q in late] + [0.0])  # past the target
        last = [q - b for t, q in flows if t >= start + B_S - 5.0]
        powers = [p for t, p in res.applied if t >= start + B_S - 8.0]
        flips = sum(
            1 for x, y, z in zip(powers, powers[1:], powers[2:])  # noqa: B905
            if (y - x) * (z - y) < 0 and abs(y - x) >= 1.0 and abs(z - y) >= 1.0
        )
        out = {
            "key": [mode, gamma, dead, rate, stepname, seed],
            "reach": reach, "over": over,
            "swing": (max(last) - min(last)) if last else None,
            "flips": flips,
            "lag": getattr(model, "flow_lag", None),
            "commands": sum(1 for t, p in res.applied if start <= t <= start + B_S),
        }
    return out


def _exit_profile(kind: str):
    if kind == "gte":
        phases = [
            {"name": "P1", "duration": 25.0, "pump": 100,
             "targets": [{"type": "flow", "operator": "gte", "value": 1.8}]},
            {"name": "End", "duration": 3.0, "pump": 100},
        ]
    else:
        phases = [
            {"name": "P1", "duration": 9.0, "pump": 100},
            {"name": "Low", "duration": 20.0, "pump": 30,
             "targets": [{"type": "flow", "operator": "lte", "value": 0.8}]},
            {"name": "End", "duration": 3.0, "pump": 100},
        ]
    return pf.parse_profile({"label": "Exit", "type": "pro", "phases": phases})


# The disturbance: one flow phase at DIST_FLOW, the puck's flow steps at
# DIST_AT by a factor (pure control loop response, no new start power).
DIST_FLOW = 2.0
DIST_AT = 20.0
DISTURBANCES = {"flow x0.65": 0.65, "flow x1.5": 1.5}


def _dist_profile():
    return pf.parse_profile({
        "label": "Dist", "type": "pro",
        "phases": [
            {"name": "P1", "duration": 8.0, "pump": 100},
            {"name": "Flow", "duration": 40.0, "pump": {"target": "flow", "flow": DIST_FLOW}},
        ],
    })


def dist_one(args):
    mode, gamma, dead, rate, dname, seed = args
    model = tm.ThrottleModel()
    out = {}
    for n in range(SHOT_SHOTS if mode == "new" else 1):
        shot = _shot(seed + 10 * n, gamma, dead, rate, flow_step=(DIST_AT, DISTURBANCES[dname]))
        shot.max_time = DIST_AT + 20.0
        res = run_profile(shot, _dist_profile(), model=model, full_flow=5.4, fast_flow=(mode == "new"))
        flows = [(t, q) for t, q in res.true_flows if DIST_AT <= t <= DIST_AT + 20.0]
        reach = next(
            (t - DIST_AT for t, q in flows
             if all(abs(q2 - DIST_FLOW) <= BAND for t2, q2 in flows if t <= t2 <= t + HOLD_S)
             and t + HOLD_S <= DIST_AT + 20.0),
            None,
        )
        late = [q - DIST_FLOW for t, q in flows if t >= DIST_AT + dead + 1.5]
        sign = 1.0 if DISTURBANCES[dname] < 1.0 else -1.0  # the correction goes up for x0.65
        over = max([sign * (q) for q in late] + [0.0])  # past the target after the correction
        last = [q - DIST_FLOW for t, q in flows if t >= DIST_AT + 15.0]
        powers = [p for t, p in res.applied if t >= DIST_AT + 8.0]
        flips = sum(
            1 for x, y, z in zip(powers, powers[1:], powers[2:])  # noqa: B905
            if (y - x) * (z - y) < 0 and abs(y - x) >= 1.0 and abs(z - y) >= 1.0
        )
        out = {
            "key": [mode, gamma, dead, rate, dname, seed],
            "reach": reach, "over": over,
            "swing": (max(last) - min(last)) if last else None, "flips": flips,
            "lag": getattr(model, "flow_lag", None),
        }
    return out


# The operator event: the scale's timer button gives a spike of SPIKE_GRAMS on
# SPIKE_FRAMES shown frames while the flow phase holds DIST_FLOW (pure control
# loop, no step). Judged over SPIKE_JUDGE_S after the spike on the TRUE flow and
# the fast estimate; the power move is the largest change of the applied power
# from its value at the spike (a clean run moves it by the loop's own dither).
SPIKES = {"control (no event)": (2, 0.0), "2 frames +2.5 g": (2, 2.5), "2 frames +3.0 g": (2, 3.0), "2 frames +3.5 g": (2, 3.5)}
SPIKE_AT = 20.0
SPIKE_JUDGE_S = 8.0


def spike_one(args):
    mode, gamma, dead, rate, sname, seed = args
    frames, grams = SPIKES[sname]
    model = tm.ThrottleModel()
    out = {}
    for n in range(SHOT_SHOTS if mode == "new" else 1):
        shot = _shot(seed + 10 * n, gamma, dead, rate, spike=(SPIKE_AT + 0.37 * seed, frames, grams))
        shot.max_time = SPIKE_AT + 14.0
        res = run_profile(shot, _dist_profile(), model=model, full_flow=5.4, fast_flow=(mode == "new"))
        at = shot.spike[0]
        win = [(t, q) for t, q in res.true_flows if at <= t <= at + SPIKE_JUDGE_S]
        before = [p for t, p in res.applied if t <= at][-1:] or [0.0]
        moves = [abs(p - before[0]) for t, p in res.applied if at <= t <= at + SPIKE_JUDGE_S]
        fast = [f for t, f in res.fast_flows if at <= t <= at + SPIKE_JUDGE_S and f is not None]
        out = {
            "key": [mode, gamma, dead, rate, sname, seed],
            "dev": max(abs(q - DIST_FLOW) for t, q in win) if win else None,
            "move": max(moves) if moves else 0.0,
            "fast_dev": max((abs(f - DIST_FLOW) for f in fast), default=0.0),
        }
    return out


def exit_one(args):
    mode, gamma, dead, rate, kind, seed = args
    shot = _shot(seed, gamma, dead, rate)
    shot.max_time = 36.0
    res = run_profile(shot, _exit_profile(kind), model=tm.ThrottleModel(), full_flow=5.4,
                      fast_flow=(mode == "new"))
    idx = 0 if kind == "gte" else 1
    exited = next((p[0] for p in res.phases if p[1] == idx + 1 and p[3] == "flow"), None)
    limit = 1.8 if kind == "gte" else 0.8
    # The true crossing: first time the true flow is past the threshold (after
    # the first drop; for ``lte`` after the power drop at 9 s).
    t_from = 0.0 if kind == "gte" else 9.0
    cross = next(
        (t for t, q in res.true_flows
         if t >= t_from and ((q >= limit) if kind == "gte" else (q <= limit and t > 11.0))),
        None,
    )
    return {
        "key": [mode, gamma, dead, rate, kind, seed],
        "latency": None if exited is None or cross is None else exited - cross,
        "exited": exited is not None, "cross": cross,
    }


def run_all(out: str, mode: str) -> None:
    modes = ("old", "new") if mode == "both" else (mode,)
    step_jobs = [
        (m, g, d, r, s, seed)
        for m in modes for g in GAMMAS for d in DEAD_TIMES for r in RATES
        for s in STEPS for seed in SEEDS
    ]
    dist_jobs = [
        (m, g, d, r, s, seed)
        for m in modes for g in GAMMAS for d in DEAD_TIMES for r in RATES
        for s in DISTURBANCES for seed in SEEDS
    ]
    spike_jobs = [
        (m, g, d, r, s, seed)
        for m in modes for g in (0.7, 1.0, 1.5) for d in (0.3, 1.0) for r in RATES
        for s in SPIKES for seed in SEEDS
    ]
    exit_jobs = [
        (m, g, d, r, k, seed)
        for m in modes for g in (0.7, 1.0, 1.5) for d in (0.3, 1.0) for r in RATES
        for k in ("gte", "lte") for seed in SEEDS
    ]
    with Pool() as pool:
        steps = pool.map(step_one, step_jobs, chunksize=4)
        dists = pool.map(dist_one, dist_jobs, chunksize=4)
        exits = pool.map(exit_one, exit_jobs, chunksize=4)
        spikes = pool.map(spike_one, spike_jobs, chunksize=4)
    Path(out).write_text(json.dumps({"step": steps, "dist": dists, "exit": exits, "spike": spikes}))
    print(len(steps), "step,", len(dists), "disturbance,", len(exits), "exit,", len(spikes),
          "spike runs ->", out)


def _agg(rows, field, fn=statistics.fmean):
    vals = [r[field] for r in rows if r[field] is not None]
    return fn(vals) if vals else None


def _f(v, nd=2):
    return "-" if v is None else f"{v:.{nd}f}"


def table(old_path: str, new_path: str) -> None:
    old = json.loads(Path(old_path).read_text())
    new = json.loads(Path(new_path).read_text())

    def pick(data, part, mode, keyfn):
        out = {}
        for r in data[part]:
            if r["key"][0] != mode:
                continue
            out.setdefault(keyfn(r["key"]), []).append(r)
        return out

    for part, title in (
        ("dist", "Flow disturbance: the puck's flow steps by a factor inside one flow phase"),
        ("step", "Flow target step between two flow phases"),
    ):
        _step_table(old, new, part, title)
    _exit_table(old, new)
    if "spike" in new:
        _spike_table(new)


def _spike_table(new):
    print("\n### Scale timer button: two disturbed frames inside one flow phase (new mode)\n")
    print("| group | n | worst true-flow deviation g/s (mean / max) | worst fast-estimate deviation g/s "
          "(mean / max) | applied power move % (mean / max) |")
    print("|---|---|---|---|---|")
    for gname, fn in {"rate": lambda k: k[3], "spike": lambda k: k[4], "all": lambda k: "all"}.items():
        groups = {}
        for r in new["spike"]:
            if r["key"][0] == "new":
                groups.setdefault(fn(r["key"]), []).append(r)
        for key in sorted(groups, key=str):
            rows = groups[key]
            col = lambda f: f"{statistics.fmean(r[f] for r in rows):.2f} / {max(r[f] for r in rows):.2f}"  # noqa: E731
            print(f"| {gname} {key} | {len(rows)} | {col('dev')} | {col('fast_dev')} | {col('move')} |")


def _step_table(old, new, part, title):
    def pick(data, part, mode, keyfn):
        out = {}
        for r in data[part]:
            if r["key"][0] != mode:
                continue
            out.setdefault(keyfn(r["key"]), []).append(r)
        return out

    print(f"### {title}: settling time (true flow, band 0.3 g/s, 2 s hold)\n")
    print("| group | n | settle s old / new | change | never old / new | overshoot g/s old / new | "
          "swing last 5 s old / new | power reversals last 8 s old / new | learned lag s |")
    print("|---|---|---|---|---|---|---|---|---|")
    groups = {
        "rate": lambda k: k[3], "dead time s": lambda k: k[2], "step": lambda k: k[4],
        "gamma": lambda k: k[1], "all": lambda k: "all",
    }
    groups = {**groups, "step": lambda k: k[4]}
    for gname, fn in groups.items():
        po, pn = pick(old, part, "old", fn), pick(new, part, "new", fn)
        for key in sorted(pn, key=str):
            o, n = po.get(key, []), pn[key]
            so, sn = _agg(o, "reach"), _agg(n, "reach")
            change = "-" if so is None or sn is None else f"{(sn - so) / so * 100:+.0f} %"
            nev = lambda rows: sum(1 for r in rows if r["reach"] is None)  # noqa: E731
            print(
                f"| {gname} {key} | {len(n)} | {_f(so, 1)} / {_f(sn, 1)} | {change} | "
                f"{nev(o)} / {nev(n)} | {_f(_agg(o, 'over'))} / {_f(_agg(n, 'over'))} | "
                f"{_f(_agg(o, 'swing'))} / {_f(_agg(n, 'swing'))} | "
                f"{_f(_agg(o, 'flips'), 1)} / {_f(_agg(n, 'flips'), 1)} | {_f(_agg(n, 'lag'), 2)} |"
            )
    print()


def _exit_table(old, new):
    def pick(data, part, mode, keyfn):
        out = {}
        for r in data[part]:
            if r["key"][0] != mode:
                continue
            out.setdefault(keyfn(r["key"]), []).append(r)
        return out

    print("\n### Flow exit: latency after the true flow crossed the threshold (s)\n")
    print("| group | n | latency s old / new | earlier by | no exit old / new |")
    print("|---|---|---|---|---|")
    for gname, fn in {"rate": lambda k: k[3], "kind": lambda k: k[4], "dead time s": lambda k: k[2],
                      "all": lambda k: "all"}.items():
        po, pn = pick(old, "exit", "old", fn), pick(new, "exit", "new", fn)
        for key in sorted(pn, key=str):
            o, n = po.get(key, []), pn[key]
            lo, ln = _agg(o, "latency"), _agg(n, "latency")
            gain = "-" if lo is None or ln is None else f"{lo - ln:.2f}"
            miss = lambda rows: sum(1 for r in rows if not r["exited"])  # noqa: E731
            print(f"| {gname} {key} | {len(n)} | {_f(lo)} / {_f(ln)} | {gain} | {miss(o)} / {miss(n)} |")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "both")
    else:
        table(sys.argv[2], sys.argv[3])
