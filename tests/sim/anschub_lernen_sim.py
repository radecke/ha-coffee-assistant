"""Learning the strength of the flow drive from the pulls people make (decision 0094, item 7).

The plant and the runtime are those of ``fluss_anschub_sim.py``; the weight curve gets the noise
of recorded brews. ``--old`` names a copy of the earlier ``flow_model.py`` to compare with:

    git show <base>:custom_components/coffee_assistant/flow_model.py > /tmp/flow_model_old.py
    python3 tests/sim/anschub_lernen_sim.py measure out.pkl            # brews at fixed strengths
    python3 tests/sim/anschub_lernen_sim.py judge out.pkl [--old F]    # verdicts against the truth
    python3 tests/sim/anschub_lernen_sim.py sequence out.json --old F  # 20 brews, learning
    python3 tests/sim/anschub_lernen_sim.py replay brew.json ... [--old F]

``--prev F`` adds a second earlier rule (judge, sequence, replay).

``--held-out`` (measure, sequence): other noise seeds. Variants (measure): ``variants`` (other
line and cup), ``glitches`` (two -102 g frames and bumped frames), ``device`` (the pump device).
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import inspect
import json
from multiprocessing import Pool
from pathlib import Path
import pickle
import random
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fluss_anschub_sim as fa  # noqa: E402

fm = fa.fm
pf = fa.pf

SCALE_NOISE = 0.2  # g, sd of one frame: the recorded brews show about 0.22
TARGET = 4.0
FALL = fa._flow(2.0, 10.0, ramp=10.0, name="Down")  # noqa: SLF001


def _pull(seconds: float, exit_flow: float | None = None) -> dict:
    phase = fa._flow(TARGET, seconds, name="Pull")  # noqa: SLF001
    if exit_flow:
        phase["targets"] = [{"type": "flow", "operator": "gte", "value": exit_flow}]
    return phase


SHAPES = {
    "3 s": _pull(3.0), "4 s": _pull(4.0), "5 s": _pull(5.0),
    "exit 3 g/s": _pull(30.0, 3.0), "8 s": _pull(8.0), "12 s": _pull(12.0),
}
SHORT = ("3 s", "4 s", "5 s", "exit 3 g/s")
LONG_REFERENCE = [fa._flow(TARGET, 20.0, name="Pull")]  # noqa: SLF001


class NoisyPlant(fa.BrewPlant):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.scale_noise = SCALE_NOISE


fa.BrewPlant = NoisyPlant


def run(plant: dict, phases: list, tau: float, seed: int, *, device: bool = False,
        variant: str | None = None, glitches: bool = False) -> dict:
    """One shot, as a stored brew (plus the true cup flow ``rows``)."""
    spec = dict(phases=[fa.PRE, fa.PAUSE, *phases], phase=2, target=TARGET)
    original = fa.case_spec
    fa.case_spec = lambda _case: spec
    try:
        res = fa.simulate("learn", {**plant, "seed": seed}, device=device, variant=variant, tau=tau,
                          bumps=glitches)
    finally:
        fa.case_spec = original
    prun, rows = res["prun"], res["rows"]
    rng = random.Random(seed + 7000)
    curve = res["curve"]
    if plant["hz"] < 6:  # the recorded scale: about 3 frames per second
        kept: list = []
        due = 0.0
        for point in curve:
            if point[0] >= due:
                kept.append(point)
                due = max(due + 0.3, point[0])
        curve = kept
    start = next((e[0] for e in prun.phases if e[1] == 2), None)
    if glitches and start is not None and curve:
        for offset in (rng.uniform(2.0, 5.0), rng.uniform(5.0, 9.0)):
            i = min(range(len(curve)), key=lambda i: abs(curve[i][0] - start - offset))
            curve[i] = [curve[i][0], -102.0, curve[i][2]]
    power, pressure = [], []
    for i, (t, p, _qc, u) in enumerate(rows):
        if not power or power[-1][1] != u:
            power.append([t, u])
        if i % 2 == 0:
            pressure.append([t, round(max(0.0, p + rng.gauss(0.0, 0.01)), 2)])
    record = {
        "controlled": True, "flow_drives": [dict(d) for d in prun.flow_drives],
        "phases": [list(x) for x in prun.phases], "flow_model": prun.flow_model_record(),
        "power": [list(x) for x in prun.trace], "power_measured": power,
        "flow_phases": [dict(e) for e in prun.flow_phases],
    }
    return {"record": record, "profile": curve, "pressure": pressure, "duration": res["seconds"],
            "start": start, "rows": [(t, qc) for t, _p, qc, _u in rows]}


# ------------------------------------------------------------------ the truth


def truth(brew: dict) -> dict | None:
    """From the true cup flow of a long pull at this strength: how much of the settled flow is
    missing soon after the drive, and how far the peak passes it."""
    drives = brew["record"]["flow_drives"]
    if not drives or "end" not in drives[0]:
        return None
    start, end = drives[0]["start"], drives[0]["end"]

    def flows(lo: float, hi: float) -> list:
        return [q for t, q in brew["rows"] if lo <= t <= hi]

    settled = statistics.fmean(flows(start + 12.0, start + 16.0))
    if settled < 0.5:
        return None
    return {
        "deficit": 1.0 - statistics.fmean(flows(end + 1.5, end + 3.5)) / settled,
        "excess": max(flows(start, start + 8.0)) / settled - 1.0,
    }


def state(value: dict | None, weakest: dict | None, strongest: dict | None) -> str | None:
    """weak / right / strong, None where there is no clear truth. A drive is only too strong
    (or too weak) if the weakest (strongest) strength on the same machine does better: else the
    overshoot (the missing flow) is not the drive's."""
    if value is None or weakest is None or strongest is None:
        return None
    if value["excess"] > 0.10:
        return "strong" if value["excess"] - weakest["excess"] > 0.05 else None
    if value["deficit"] > 0.15 and value["excess"] < 0.05:
        return "weak" if value["deficit"] - strongest["deficit"] > 0.07 else None
    if value["deficit"] < 0.10 and value["excess"] < 0.08:
        return "right"
    return None


def states(rows: list) -> list:
    """The true state of every row (same order)."""
    found = {(r["index"], r["variant"], r["tau"]): r["truth"] for r in rows}
    return [state(r["truth"], found[r["index"], r["variant"], TAUS[0]], found[r["index"], r["variant"], TAUS[-1]])
            for r in rows]


# ------------------------------------------------------------------ brews at fixed strengths

TAUS = (0.4, 0.8, 1.2, 1.6, 2.0)


def measure_one(job: dict) -> dict:
    index, tau = job["index"], job["tau"]
    plant = fa.plants()[index]
    seed = (20000 if job["held_out"] else 100) + index
    kw = {"device": job["device"], "variant": job["variant"], "glitches": job["glitches"]}
    reference = run(plant, LONG_REFERENCE, tau, seed, device=job["device"], variant=job["variant"])
    brews = {}
    for name, shape in SHAPES.items():
        brew = run(plant, [shape, FALL], tau, seed, **kw)
        brew.pop("rows")
        brews[name] = brew
    return {**job, "err": plant["err"], "truth": truth(reference), "brews": brews}


def measure_jobs(held_out: bool, what: str) -> list[dict]:
    base = dict(held_out=held_out, device=False, variant=None, glitches=False)
    if what == "plants":
        return [dict(base, index=i, tau=tau) for i in range(81) for tau in TAUS]
    if what == "glitches":
        return [dict(base, index=i, tau=tau, glitches=True) for i in range(81) for tau in TAUS]
    if what == "device":
        return [dict(base, index=i, tau=tau, device=True) for i in range(0, 81, 2) for tau in TAUS]
    lag = [i for i, p in enumerate(fa.plants()) if p["lag"] == 1.71]
    return [dict(base, index=i, tau=tau, variant=v) for v in fa.VARIANTS if v != "fit" for i in lag for tau in TAUS]


def measure(out: str, what: str, held_out: bool) -> None:
    fa.build_shim()
    with Pool() as pool:
        rows = pool.map(measure_one, measure_jobs(held_out, what), chunksize=1)
    Path(out).write_bytes(pickle.dumps(rows))
    print(len(rows), "plant/strength pairs ->", out)


# ------------------------------------------------------------------ verdicts


def load_old(path: str):
    name = "coffee_pure." + "".join(c if c.isalnum() else "_" for c in Path(path).stem)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def evaluate(module, brew: dict) -> dict | None:
    args = (brew["record"], brew["profile"], brew["duration"])
    if "pressure" in inspect.signature(module.drive_result).parameters:  # 1.7.0b1 took none
        args = (*args, brew["pressure"])
    return module.drive_result(*args)


def direction(module, result: dict | None) -> str:
    """up / down / stay / none: what the rule makes of one brew."""
    if result is None:
        return "none"
    strength = module.DriveStrength()
    strength.update(result)
    return "up" if strength.tau > 1.0 else "down" if strength.tau < 1.0 else "stay"


def shares(pairs: list) -> str:
    """pairs: (true state, direction). Share of none, of the wrong direction, and per state up/stay/down."""
    total = len(pairs)
    if not total:
        return "-"
    out = [f"n={total}", f"none {100 * sum(d == 'none' for _, d in pairs) / total:.0f} %"]
    for name, wrong in (("weak", "down"), ("right", None), ("strong", "up")):
        got = [d for s, d in pairs if s == name and d != "none"]
        if got:
            out.append(f"{name}({len(got)}) up/stay/down " + "/".join(
                f"{100 * got.count(x) / len(got):.0f}" for x in ("up", "stay", "down")))
    judged = [(s, d) for s, d in pairs if d != "none" and s is not None]
    wrong = sum((s, d) in (("weak", "down"), ("strong", "up")) for s, d in judged)
    out.append(f"WRONG {100 * wrong / total:.1f} %")
    return ", ".join(out)


def rules(old: str | None, prev: str | None) -> list:
    """The rules to compare: the earlier ones that are given, then the one of this tree."""
    return [(label, load_old(path)) for label, path in (("old", old), ("prev", prev)) if path] + [("new", fm)]


def judge(paths: list[str], old: str | None, prev: str | None = None) -> None:
    modules = rules(old, prev)
    for path in paths:
        rows = pickle.loads(Path(path).read_bytes())
        print(f"== {path}")
        for name in SHAPES:
            for label, module in modules:
                pairs = [(truth_, direction(module, evaluate(module, r["brews"][name])))
                         for r, truth_ in zip(rows, states(rows)) if r["brews"][name]["record"]["flow_drives"]]
                print(f"{name:11} {label}: {shares(pairs)}")


# ------------------------------------------------------------------ learning

BREWS = 20
ROWS = (*SHORT, "8 s", "12 s")


def sequence_one(job: dict) -> dict:
    index = job["index"]
    plant = fa.plants()[index]
    shape = [SHAPES[job["shape"]], FALL]
    module = load_old(job[job["rule"]]) if job["rule"] != "new" else fm
    strength = module.DriveStrength()
    out = []
    for n in range(BREWS):
        seed = (50000 if job["held_out"] else 3000) + index * 40 + n
        brew = run(plant, shape, strength.tau, seed, device=job["device"])
        result = evaluate(module, brew)
        if result is not None:
            strength.update(result)
        start = brew["start"]
        out.append({
            "after": strength.tau, "verdict": result is not None,
            "drive": bool(brew["record"]["flow_drives"]),
            "over": max(0.0, max(q for t, q in brew["rows"] if start <= t <= start + 6.0) - TARGET) / TARGET * 100.0,
        })
    # What the learned strength does, without noise: a long pull at the final strength, its time to
    # 90 % of the settled flow of this machine (at the start strength) and its true overshoot.
    def long_pull(tau: float) -> dict:
        return run(plant, LONG_REFERENCE, tau, 3000 + index, device=job["device"])

    def settled(brew: dict) -> float:
        return statistics.fmean(q for t, q in brew["rows"] if brew["start"] + 12.0 <= t <= brew["start"] + 16.0)

    base, final = long_pull(1.0), long_pull(strength.tau)
    flow = settled(base)
    t90 = next((t - final["start"] for t, q in final["rows"] if t >= final["start"] and q >= 0.9 * flow), None)
    found = truth(final)
    true_state = state(found, truth(long_pull(TAUS[0])), truth(long_pull(TAUS[-1])))
    return {**job, "err": plant["err"], "brews": out, "t90": t90, "state": true_state}


def sequence(out: str, old: str, held_out: bool, device: bool, shapes: list[str], prev: str | None = None) -> None:
    fa.build_shim()
    indices = range(0, 81, 3) if device else range(81)
    labels = ["old", *(["prev"] if prev else []), "new"]
    jobs = [dict(index=i, shape=s, rule=r, old=old, prev=prev, held_out=held_out, device=device)
            for s in shapes for r in labels for i in indices]
    with Pool() as pool:
        rows = pool.map(sequence_one, jobs, chunksize=1)
    Path(out).write_text(json.dumps(rows))
    table(rows)


def table(rows: list) -> None:
    """One line per pull, model error and rule. t90: a long pull at the learned strength, paired
    (machines that reach it under both rules). "too weak / too strong": the true state of the
    learned strength at the end."""
    labels = [x for x in ("old", "prev", "new") if any(r["rule"] == x for r in rows)]
    print("| pull | model error | rule | verdict share | tau after 5 | after 10 | after 20 | sd after 20 "
          "| scatter brews 11-20 | at 2.0 | end too weak / too strong | t90 s paired (n) | t90 reach "
          "| overshoot mean / worst % brews 11-20 |")
    print("|" + "---|" * 14)
    for shape in dict.fromkeys(r["shape"] for r in rows):
        for err in (-0.25, 0.0, 0.25, None):
            found = {rule: {r["index"]: r for r in rows if r["shape"] == shape and r["rule"] == rule
                            and (err is None or r["err"] == err)} for rule in labels}
            both = [i for i in found["new"] if all(i in found[x] and found[x][i]["t90"] is not None for x in labels)]
            for rule in labels:
                seqs = list(found[rule].values())
                if not seqs:
                    continue
                brews = [b for r in seqs for b in r["brews"] if b["drive"]]
                late = [b for r in seqs for b in r["brews"][10:]]
                taus = {n: [r["brews"][n - 1]["after"] for r in seqs] for n in (5, 10, 20)}
                label = "all" if err is None else f"{int(err * 100):+d} %"
                print(f"| {shape} | {label} | {rule} | {100 * sum(b['verdict'] for b in brews) / len(brews):.0f} % | "
                      + " | ".join(f"{statistics.fmean(taus[n]):.2f}" for n in (5, 10, 20))
                      + f" | {statistics.pstdev(taus[20]):.2f}"
                      f" | {statistics.fmean(statistics.pstdev(b['after'] for b in r['brews'][10:]) for r in seqs):.2f}"
                      f" | {sum(t > 1.99 for t in taus[20])}/{len(seqs)}"
                      f" | {sum(r['state'] == 'weak' for r in seqs)} / {sum(r['state'] == 'strong' for r in seqs)}"
                      f" | {statistics.fmean(found[rule][i]['t90'] for i in both):.2f} ({len(both)})"
                      f" | {100 * sum(r['t90'] is not None for r in seqs) / len(seqs):.0f} %"
                      f" | {statistics.fmean(b['over'] for b in late):.1f} / {max(b['over'] for b in late):.0f} |")


# ------------------------------------------------------------------ recorded brews


def replay(paths: list[str], old: str | None, prev: str | None = None) -> None:
    """Recorded brews ({"brew": .., "curves": {profile, pressure, power_measured}} or
    {"brew": .., "curves": {"data": ..}}), never part of the repository."""
    modules = rules(old, prev)
    for path in paths:
        data = json.loads(Path(path).read_text())
        brew, curves = data["brew"], data["curves"].get("data", data["curves"])
        record = dict(brew.get("throttle") or {})
        record.setdefault("power_measured", curves.get("power_measured"))
        item = {"record": record, "profile": curves["profile"], "pressure": curves.get("pressure"),
                "duration": brew["duration"]}
        for label, module in modules:
            result = evaluate(module, item)
            print(Path(path).name, label, result, direction(module, result), record.get("flow_drives"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("measure", "judge", "sequence", "replay"))
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--old")
    parser.add_argument("--prev", help="a second earlier flow_model.py to compare with")
    parser.add_argument("--what", default="plants", choices=("plants", "variants", "glitches", "device"))
    parser.add_argument("--shapes", default=",".join(ROWS))
    parser.add_argument("--held-out", action="store_true")
    parser.add_argument("--device", action="store_true")
    args = parser.parse_args()
    if args.command == "measure":
        measure(args.paths[0], args.what, args.held_out)
    elif args.command == "judge":
        judge(args.paths, args.old, args.prev)
    elif args.command == "sequence":
        sequence(args.paths[0], args.old, args.held_out, args.device, args.shapes.split(","), args.prev)
    else:
        replay(args.paths, args.old, args.prev)


if __name__ == "__main__":
    main()
