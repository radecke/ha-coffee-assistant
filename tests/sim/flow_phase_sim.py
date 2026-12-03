"""Flow phase simulation: start power and learning (1.1.3b5, decision 0067).

Runs a profile with one flow phase on the simulated machine of
``tests/throttle_sim.py`` over a grid of pumps, dead times, pucks, target
flows, with and without a pause before and with and without learning, and
prints one JSON line per run. Run it in the tree under test (it imports
that tree's ``custom_components``); ``compare`` joins two result files
into the tables of ``flow_phase_1_1_3b5.md``.

    python3 tests/sim/flow_phase_sim.py run out.json
    python3 tests/sim/flow_phase_sim.py compare old.json new.json > tables.md
"""

from __future__ import annotations

import json
from multiprocessing import Pool
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from throttle_sim import Shot, pf, run_profile, tm  # noqa: E402

GAMMAS = (0.7, 1.0, 1.5, 2.2)
DEAD_TIMES = (1.0, 1.5, 2.5)
TARGETS = (1.5, 2.0, 3.0, 4.5)
PUCKS = {
    # No puck: the flow at 100 % is ~5.4 g/s from the first second.
    "free": dict(puck_p=1.0, w_detect=10.8, first_drop=1.0, q_max=6.0),
    # Espresso: the flow at 100 % rises to ~2.5-3 g/s.
    "espresso": dict(puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=3.0),
}
FULL_FLOW = 5.4  # g/s measured without coffee (the "Flow at 100 %")
PHASE_S = 15.0
PRES = (1.0, 6.0)  # s of full power before: no history / a flow history
PAUSE_S = 4.0
BAND = 0.3  # g/s
HOLD_S = 2.0  # s within the band to count as reached
SEEDS = (1, 2, 3)
# Pumps: (pump minimum F in physical %, the pump's dead zone).
PUMPS = {"F10": (10.0, 10.0), "F0": (0.0, 0.0)}


def _profile(target: float, pause: bool, pre: float):
    phases = [{"name": "P1", "duration": pre, "pump": 100}]
    if pause:
        phases.append({"name": "Pause", "duration": PAUSE_S, "pump": 0})
    phases.append({"name": "Flow", "duration": PHASE_S, "pump": {"target": "flow", "flow": target}})
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": phases})


def one(args):
    gamma, dead, puck, target, pause, learn, seed, pump, learned_model, pre = args
    floor, dead_zone = PUMPS[pump]
    start = pre + (PAUSE_S if pause else 0.0)
    shot = Shot(
        seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=floor, dead_zone=dead_zone,
        pump_min=floor, step=1.0, target=None, max_time=start + PHASE_S, **PUCKS[puck],
    )
    model = tm.ThrottleModel()
    if learned_model:
        model.gamma, model.count = gamma, 6
    res = run_profile(
        shot, _profile(target, pause, pre), model=model, learn=learn, full_flow=FULL_FLOW
    )
    flows = [(t, q) for t, q in res.true_flows if start <= t <= start + PHASE_S]
    # Reached: the flow is within the band for HOLD_S in a row (passing
    # through it on the way up does not count).
    reached = next(
        (
            t - start
            for t, q in flows
            if all(abs(q2 - target) <= BAND for t2, q2 in flows if t <= t2 <= t + HOLD_S)
            and t + HOLD_S <= start + PHASE_S
        ),
        None,
    )
    # Over- and undershoot: from the time the first command can show in the
    # flow (dead time + the pump's lag) on, not the flow left over from the
    # phase before.
    settle = start + dead + 1.5
    late = [q for t, q in flows if t >= settle]
    over = max([q - target for q in late] + [0.0])
    under = max([target - q for q in late] + [0.0])
    last = [abs(q - target) for t, q in flows if t >= start + PHASE_S - 5.0]
    powers = [p for t, p in res.applied if t >= start - 1e-6] or [None]
    entry = next((e for e in getattr(res.run, "flow_phases", [])), None)
    first = next(((t, p) for t, p in res.applied if t >= start - 1e-6), (None, None))
    return {
        "key": [gamma, dead, puck, target, pause, pump, seed, pre],
        "learn": learn, "learned_model": learned_model,
        "reach": reached, "over": over, "under": under,
        "err5": statistics.fmean(last) if last else None,
        "pmin": min(p for p in powers if p is not None) if powers[0] is not None else None,
        "pmax": max(p for p in powers if p is not None) if powers[0] is not None else None,
        "p0": first[1],
        "source": entry.get("source") if entry else None,
        "sample": (entry or {}).get("sample") is not None,
        "reason": (entry or {}).get("sample_reason"),
        "learned": bool((entry or {}).get("learned")),
    }


def run_all(out: str) -> None:
    has_learn = hasattr(tm, "FlowStepMeter")
    jobs = []
    for pump in PUMPS:
        for gamma in GAMMAS:
            for dead in DEAD_TIMES:
                for puck in PUCKS:
                    for target in TARGETS:
                        for pause, pre in [(p, r) for p in (False, True) for r in PRES]:
                            for seed in SEEDS:
                                for learn in ((False, True) if has_learn else (None,)):
                                    for lm in (False, True):
                                        if lm and pump != "F10":
                                            continue
                                        jobs.append(
                                            (gamma, dead, puck, target, pause, learn, seed, pump, lm, pre)
                                        )
    with Pool() as pool:
        rows = pool.map(one, jobs, chunksize=8)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "runs ->", out)


def _agg(rows, field, fn=statistics.fmean, missing=None):
    vals = [r[field] for r in rows if r[field] is not None]
    return fn(vals) if vals else missing


def _fmt(v, nd=1):
    return "-" if v is None else f"{v:.{nd}f}"


def compare(old_path: str, new_path: str) -> None:
    old = json.loads(Path(old_path).read_text())
    new = json.loads(Path(new_path).read_text())

    def group(rows, learn, lm, keyfn, pump, keep=None):
        out = {}
        for r in rows:
            if r["learned_model"] != lm or (r["learn"] not in (learn, None)) or r["key"][5] != pump:
                continue
            if keep is not None and not keep(r["key"]):
                continue
            out.setdefault(keyfn(r["key"]), []).append(r)
        return out

    def table(title, keyname, keyfn, pump, lm=False, keep=None):
        print(f"\n### {title}\n")
        print(
            f"| {keyname} | n | reach s old | reach s new (no learn) | reach s new (learn) | "
            "no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | "
            "err last 5 s old / new / new-L | power span % old / new-L |"
        )
        print("|---|---|---|---|---|---|---|---|---|---|")
        go, gn0, gn1 = (
            group(old, True if any(r['learn'] is not None for r in old) else None, lm, keyfn, pump, keep), group(new, False, lm, keyfn, pump, keep),
            group(new, True, lm, keyfn, pump, keep),
        )
        for k in sorted(gn1):
            o, a, b = go.get(k, []), gn0.get(k, []), gn1[k]
            if not o:
                continue

            def nr(rows):
                return sum(1 for r in rows if r["reach"] is None)

            def span(rows):
                lo, hi = _agg(rows, "pmin", min), _agg(rows, "pmax", max)
                return f"{_fmt(lo, 0)}-{_fmt(hi, 0)}"

            print(
                f"| {k} | {len(b)} | {_fmt(_agg(o, 'reach'))} | {_fmt(_agg(a, 'reach'))} | "
                f"{_fmt(_agg(b, 'reach'))} | {nr(o)}/{nr(a)}/{nr(b)} | "
                f"{_fmt(_agg(o, 'over'), 2)} / {_fmt(_agg(a, 'over'), 2)} / {_fmt(_agg(b, 'over'), 2)} | "
                f"{_fmt(_agg(o, 'under'), 2)} / {_fmt(_agg(a, 'under'), 2)} / {_fmt(_agg(b, 'under'), 2)} | "
                f"{_fmt(_agg(o, 'err5'), 2)} / {_fmt(_agg(a, 'err5'), 2)} / {_fmt(_agg(b, 'err5'), 2)} | "
                f"{span(o)} / {span(b)} |"
            )

    for pump in PUMPS:
        label = f"pump minimum {PUMPS[pump][0]:g} %"
        table(f"{label}: by true gamma", "gamma", lambda k: k[0], pump)
        table(f"{label}: by dead time (s)", "dead", lambda k: k[1], pump)
        table(f"{label}: by puck", "puck", lambda k: k[2], pump)
        table(f"{label}: by target flow (g/s)", "target", lambda k: k[3], pump)
        table(f"{label}: by puck and what comes before the flow phase", "puck / before",
              lambda k: f"{k[2]} / " + ("pause " if k[4] else "") + f"{k[7]:g} s full power", pump)
        table(f"{label}: by what comes before the flow phase", "before",
              lambda k: ("pause " if k[4] else "") + f"{k[7]:g} s full power", pump)
    table("pump minimum 10 %: espresso puck, targets the puck can deliver (1.5 and 2 g/s), "
          "by what comes before", "before",
          lambda k: ("pause " if k[4] else "") + f"{k[7]:g} s full power", "F10",
          keep=lambda k: k[2] == "espresso" and k[3] <= 2.0)
    table("pump minimum 10 %: free flow (no puck), by what comes before", "before",
          lambda k: ("pause " if k[4] else "") + f"{k[7]:g} s full power", "F10",
          keep=lambda k: k[2] == "free")
    table("pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)",
          "gamma", lambda k: k[0], "F10", lm=True)
    print("\n### Start power source and samples (new, learning on, fresh model)\n")
    print("| pump | before | puck | source | runs | with sample | learned | top reasons |")
    print("|---|---|---|---|---|---|---|---|")
    rows = [r for r in new if r["learn"] is True and not r["learned_model"]]
    def kk(r):
        return (r["key"][5], ("pause " if r["key"][4] else "") + f"{r['key'][7]:g} s", r["key"][2], r["source"])

    for k in sorted({kk(r) for r in rows}):
        sel = [r for r in rows if kk(r) == k]
        reasons: dict[str, int] = {}
        for r in sel:
            if r["reason"]:
                reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        top = ", ".join(f"{a} {b}" for a, b in sorted(reasons.items(), key=lambda x: -x[1])[:4])
        print(
            f"| {k[0]} | {k[1]} | {k[2]} | {k[3]} | {len(sel)} | "
            f"{sum(1 for r in sel if r['sample'])} | {sum(1 for r in sel if r['learned'])} | {top} |"
        )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2])
    else:
        compare(sys.argv[2], sys.argv[3])
