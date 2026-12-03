"""Flow phase simulation: start power (1.1.3b5, decision 0067).

Runs a profile with one flow phase on the simulated machine of
``tests/throttle_sim.py`` over a grid of pumps, dead times, pucks, target
flows and phases before, and prints the result of every run as JSON. Run it
in the tree under test (it imports that tree's ``custom_components``);
``compare`` joins two result files into the tables of
``flow_phase_1_1_3b5.md``.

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
PAUSE_S = 4.0
PRES = (1.0, 6.0)  # s of full power before: no history / a flow history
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
    gamma, dead, puck, target, pause, seed, pump, learned_model, pre = args
    floor, dead_zone = PUMPS[pump]
    start = pre + (PAUSE_S if pause else 0.0)
    shot = Shot(
        seed=seed, gamma_true=gamma, pump_dead_time=dead, floor=floor, dead_zone=dead_zone,
        pump_min=floor, step=1.0, target=None, max_time=start + PHASE_S, **PUCKS[puck],
    )
    model = tm.ThrottleModel()
    if learned_model:
        model.gamma, model.count = gamma, 6
    res = run_profile(shot, _profile(target, pause, pre), model=model, full_flow=FULL_FLOW)
    flows = [(t, q) for t, q in res.true_flows if start <= t <= start + PHASE_S]
    reached = next(
        (
            t - start
            for t, q in flows
            if all(abs(q2 - target) <= BAND for t2, q2 in flows if t <= t2 <= t + HOLD_S)
            and t + HOLD_S <= start + PHASE_S
        ),
        None,
    )
    # Over- and undershoot from the time the first command can show in the
    # flow (dead time + the pump's lag) on, not the flow left over from the
    # phase before.
    settle = start + dead + 1.5
    late = [q for t, q in flows if t >= settle]
    over = max([q - target for q in late] + [0.0])
    under = max([target - q for q in late] + [0.0])
    last = [abs(q - target) for t, q in flows if t >= start + PHASE_S - 5.0]
    powers = [p for t, p in res.applied if t >= start - 1e-6]
    entry = res.run.flow_phases[0] if getattr(res.run, "flow_phases", None) else {}
    return {
        "key": [gamma, dead, puck, target, pause, pump, seed, pre],
        "learned_model": learned_model,
        "reach": reached, "over": over, "under": under,
        "err5": statistics.fmean(last) if last else None,
        "pmin": min(powers) if powers else None, "pmax": max(powers) if powers else None,
        "source": entry.get("source"), "floored": entry.get("start_floored"),
        "unreliable": entry.get("flow_unreliable"),
    }


def run_all(out: str) -> None:
    jobs = []
    for pump in PUMPS:
        for gamma in GAMMAS:
            for dead in DEAD_TIMES:
                for puck in PUCKS:
                    for target in TARGETS:
                        for pause, pre in [(p, r) for p in (False, True) for r in PRES]:
                            for seed in SEEDS:
                                for lm in (False, True):
                                    if lm and pump != "F10":
                                        continue
                                    jobs.append((gamma, dead, puck, target, pause, seed, pump, lm, pre))
    with Pool() as pool:
        rows = pool.map(one, jobs, chunksize=8)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "runs ->", out)


def _agg(rows, field, fn=statistics.fmean):
    vals = [r[field] for r in rows if r[field] is not None]
    return fn(vals) if vals else None


def _fmt(v, nd=1):
    return "-" if v is None else f"{v:.{nd}f}"


def compare(old_path: str, new_path: str) -> None:
    old = json.loads(Path(old_path).read_text())
    new = json.loads(Path(new_path).read_text())

    def group(rows, lm, keyfn, pump, keep=None):
        out = {}
        for r in rows:
            if r["learned_model"] != lm or r["key"][5] != pump:
                continue
            if keep is not None and not keep(r["key"]):
                continue
            out.setdefault(keyfn(r["key"]), []).append(r)
        return out

    def before(k):
        return ("pause " if k[4] else "") + f"{k[7]:g} s full power"

    def table(title, keyname, keyfn, pump, lm=False, keep=None):
        print(f"\n### {title}\n")
        print(
            f"| {keyname} | n | reach s old / new | no-reach old / new | over g/s old / new | "
            "under g/s old / new | err last 5 s old / new | power span % old / new |"
        )
        print("|---|---|---|---|---|---|---|---|")
        go, gn = group(old, lm, keyfn, pump, keep), group(new, lm, keyfn, pump, keep)
        for k in sorted(gn):
            o, n = go.get(k, []), gn[k]
            if not o:
                continue

            def nr(rows):
                return sum(1 for r in rows if r["reach"] is None)

            def span(rows):
                return f"{_fmt(_agg(rows, 'pmin', min), 0)}-{_fmt(_agg(rows, 'pmax', max), 0)}"

            print(
                f"| {k} | {len(n)} | {_fmt(_agg(o, 'reach'))} / {_fmt(_agg(n, 'reach'))} | "
                f"{nr(o)} / {nr(n)} | {_fmt(_agg(o, 'over'), 2)} / {_fmt(_agg(n, 'over'), 2)} | "
                f"{_fmt(_agg(o, 'under'), 2)} / {_fmt(_agg(n, 'under'), 2)} | "
                f"{_fmt(_agg(o, 'err5'), 2)} / {_fmt(_agg(n, 'err5'), 2)} | {span(o)} / {span(n)} |"
            )

    for pump in PUMPS:
        label = f"pump minimum {PUMPS[pump][0]:g} %"
        table(f"{label}: by puck and what comes before the flow phase", "puck / before",
              lambda k: f"{k[2]} / {before(k)}", pump)
        table(f"{label}: espresso puck, targets it can deliver (1.5 and 2 g/s)", "before", before,
              pump, keep=lambda k: k[2] == "espresso" and k[3] <= 2.0)
        table(f"{label}: by true gamma", "gamma", lambda k: k[0], pump)
        table(f"{label}: by dead time (s)", "dead", lambda k: k[1], pump)
        table(f"{label}: by target flow (g/s)", "target", lambda k: k[3], pump)
    table("pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)",
          "gamma", lambda k: k[0], "F10", lm=True)
    print("\n### Start power source (new, fresh model)\n")
    print("| pump | before | puck | source | floored | scale flow not used | runs |")
    print("|---|---|---|---|---|---|---|")
    rows = [r for r in new if not r["learned_model"]]
    keys = sorted({(r["key"][5], before(r["key"]), r["key"][2], r["source"], bool(r["floored"]),
                    r["unreliable"] or "-") for r in rows})
    for k in keys:
        n = sum(1 for r in rows if (r["key"][5], before(r["key"]), r["key"][2], r["source"],
                                    bool(r["floored"]), r["unreliable"] or "-") == k)
        print(f"| {k[0]} | {k[1]} | {k[2]} | {k[3]} | {k[4]} | {k[5]} | {n} |")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2])
    else:
        compare(sys.argv[2], sys.argv[3])
