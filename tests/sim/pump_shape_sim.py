"""Measured pump curve shape (*Flow at 50 %*, 1.7.0b7): before and after.

The pump delivers its MEASURED free flow at each power (times ``1 - P / 15.4``
against the pressure); the integration knows only the pump values a user enters:
*Flow at 100 %*, *Flow at pump minimum* and - in the tree that has it - *Flow at
50 %*. Without a pressure sensor the machine is ``throttle_sim``, with one the
calibrated plant of ``fluss_anschub_sim`` (the device path runs the firmware's
controller, needs a C++ compiler). The same file runs in the base tree and in
the new one:

    python3 tests/sim/pump_shape_sim.py run out.json
    python3 tests/sim/pump_shape_sim.py compare base.json new.json > tables.md

``trim`` instead of ``run`` adds the cells that judge the in-shot trim beyond
the ``run`` grid (compare the files the same way): a check set of other seeds,
pucks, line compliances, cup lags and a dead time (``check``), and on both sets
a wrong model - *Flow at 100 %* entered 20 % too high or too low without the
*Flow at 50 %* value, or a pump whose flow falls differently with the pressure
than the model's slope says (its zero-flow pressure ``p0``).

``PUMP_SHAPE_NO_TRIM=1`` with ``run`` switches the in-shot trim off (both
trees): what the pump model alone gives, without the correction from the scale.

Columns: ``bias`` mean of flow - target (g/s), ``mae`` mean of its absolute
value, ``over`` the highest flow above the target (g/s), ``settle`` seconds until
the flow stays within 0.3 g/s for 1.5 s (``-``: never in any run), ``never`` runs
that never get there. Target time: ``end`` shot time of the cut (s) and its
absolute distance from the target time.
"""

from __future__ import annotations

import itertools
import json
import math
from multiprocessing import Pool
import os
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fluss_anschub_sim as fa  # noqa: E402
import throttle_sim as ts  # noqa: E402
from throttle_sim import pf, tm  # noqa: E402

fm = fa.fm
NEW = hasattr(tm, "start_gamma")
if os.environ.get("PUMP_SHAPE_NO_TRIM"):
    fm.TRIM_GAIN = fm.TRIM_GAIN_UP = fm.TRIM_GAIN_DOWN = 0.0

# Free flow (g/s) by power (%), measured: ULKA EX5 (one staircase), OLAB Silent
# Green K09541 (mean of two rounds and a staircase). "linear": flow ~ power.
CURVES = {
    "ulka": {0: 0.0, 10: 1.1, 20: 2.2, 30: 3.1, 40: 4.1, 50: 4.9, 60: 6.2, 70: 7.0, 80: 7.9, 90: 8.0, 100: 9.0},
    "olab": {0: 0.0, 10: 0.8, 20: 1.3, 30: 1.9, 40: 2.4, 50: 2.8, 60: 3.7, 70: 4.1, 80: 4.7, 90: 5.2, 100: 5.4},
    "linear": {0: 0.0, 100: 9.0},
}


def curve(name: str, u: float) -> float:
    """The pump's free flow at ``u`` % (linear between the measured points)."""
    points = sorted(CURVES[name].items())
    u = min(100.0, max(0.0, u))
    for (u0, q0), (u1, q1) in zip(points, points[1:]):
        if u <= u1:
            return q0 + (q1 - q0) * (u - u0) / (u1 - u0)
    return points[-1][1]


def settings(pump: str, floor: float) -> dict:
    """What the integration makes of the entered values."""
    q100, q50 = curve(pump, 100.0), curve(pump, 50.0)
    rest = curve(pump, floor) if floor > 0 else None
    fmin = tm.model_minimum(floor, q100, rest)
    gamma = tm.start_gamma(q100, q50, fmin)[0] if NEW else tm.GAMMA_PRIOR
    return {"q100": q100, "floor": floor, "fmin": fmin, "gamma": gamma}


# ------------------------------------------------------------ with a sensor


class CurvePlant(fa.BrewPlant):
    """``BrewPlant`` with a measured pump curve."""

    def __init__(self, *args, pump: str, **kw):
        super().__init__(*args, **kw)
        self.pump = pump

    def advance(self, to: float, dt: float = 0.005) -> None:
        # ``BrewPlant.advance`` turns the power into a drive with a dead zone at
        # fa.PUMP_MIN; here the drive follows the measured curve instead.
        while self.t < to - 1e-12:
            self.t += dt
            while self.pending and self.pending[0][0] <= self.t:
                self.u = self.pending.pop(0)[1]
            goal = curve(self.pump, self.u) / curve(self.pump, 100.0)
            self.drive += (goal - self.drive) * dt / self.pump_lag
            q_in = self.drive * self.q0 * max(0.0, 1.0 - self.p / self.p0)
            off = self.drive < 0.02
            if off and not self._off:
                self.trap = max(self.trap, self.pk)
            self._off = off
            if off:
                q_in = 0.0
            if self.headspace > 0.0:
                self.headspace -= q_in * dt
                qp = 0.0
            else:
                qp = self.pk / self.r
                self.pk = max(0.0, self.pk + (q_in - qp) * dt / self.c)
                self.pumped += q_in * dt
            if off:
                self.trap *= math.exp(-dt / 30.0)
            elif self.pk >= self.trap - 0.01:
                self.trap = 0.0
            else:
                self.trap *= math.exp(-dt / 2.0)
            self.p = max(self.pk, self.trap)
            self.qc += (qp - self.qc) * dt / self.tau
            self.q = self.qc
            self.volume += self.qc * dt
            self._ph.append(self.p)
            self.history.append((self.t, self.volume))


PRE = {"name": "Pre", "duration": 8.0, "pump": {"target": "pressure", "pressure": 1.5}}
PAUSE = {"name": "Pause", "duration": 3.0, "pump": 0}


def _flow(q: float, d: float, ramp: float = 0.0, name: str = "Flow") -> dict:
    out = {"name": name, "duration": d, "pump": {"target": "flow", "flow": q}}
    if ramp:
        out["transition"] = {"type": "linear", "duration": ramp}
    return out


RAMP = 14.0
# name -> (phases, index of the judged phase, target from, target to, dry puck)
CASES = {
    "step": ([PRE, PAUSE, _flow(2.0, 9.0), _flow(4.0, 16.0, name="Up")], 3, 4.0, 4.0, False),
    "ramp down": ([PRE, PAUSE, _flow(4.5, 9.0), _flow(2.0, 18.0, RAMP, "Down")], 3, 4.5, 2.0, False),
    "start boost after a pause": ([PRE, PAUSE, _flow(3.0, 16.0)], 2, 3.0, 3.0, False),
    "start boost, dry puck": ([_flow(3.0, 20.0)], 0, 3.0, 3.0, True),
}
PUCKS = {"soft": 0.4, "dense": 1.5}  # bar per g/s
CHECK_PUCKS = {"vsoft": 0.25, "mid": 0.9, "vdense": 2.5}
LAG = 1.71  # s, total flow lag to the scale (calibrated)


def frames(hz: float) -> tuple[float, float]:
    """The scale's frame interval (s) for a rate of ``hz``."""
    return (0.18, 0.26) if hz < 6 else (0.08, 0.12)


def sensor_run(case: str, pump: str, floor: float, puck: str, dead: float, hz: float, seed: int,
               device: bool, *, p0: float = 15.4, err: float = 0.0, measured: bool = True,
               compliance: float = fa.FIT["compliance"], lag: float = LAG) -> dict:
    """``err``: the relative error of the entered *Flow at 100 %*; ``measured``
    False: no *Flow at 50 %* value; ``p0``: the plant's zero-flow pressure."""
    phases, index, q_from, q_to, dry = CASES[case]
    s = settings(pump, floor)
    real_q100 = s["q100"]
    s["q100"] = real_q100 * (1.0 + err)
    if not measured:
        s["gamma"] = tm.GAMMA_PRIOR
    m = CurvePlant(
        {**PUCKS, **CHECK_PUCKS}[puck], dead, 100 + seed, pump=pump, c=compliance, tau=lag - fa.SCALE_DELAY,
        delay=fa.SCALE_DELAY, q0=real_q100, p0=p0, headspace=fa.HEADSPACE if dry else 0.0,
        noise=fa.NOISE["quiet"],
    )
    # ``fa.simulate`` with the pump curve, the settings and this case.
    saved = fa.BrewPlant, fa.case_spec
    profile = {"phases": phases, "phase": index, "target": q_to, "dry": dry}
    original_params, original_run, original_model = fm.FlowParams, pf.ProfileRun, tm.ThrottleModel

    def params(**kw):
        kw.update(a=s["q100"], gamma=s["gamma"], f_m=s["fmin"], f=floor)
        return original_params(**kw)

    def prun(prof, **kw):
        kw.update(pump_min=floor, model_min=s["fmin"], full_flow=s["q100"])
        return original_run(prof, **kw)

    def model():
        out = original_model()
        out.gamma = s["gamma"]
        return out

    fa.BrewPlant = lambda *a, **kw: m
    fa.case_spec = lambda name: profile
    fm.FlowParams, pf.ProfileRun, tm.ThrottleModel = params, prun, model
    try:
        res = fa.simulate(case, {"puck": "mid", "q0": s["q100"], "p0": 15.4, "err": 0.0, "lag": lag,
                                 "dead": dead, "hz": hz, "seed": seed}, device=device)
    finally:
        fa.BrewPlant, fa.case_spec = saved
        fm.FlowParams, pf.ProfileRun, tm.ThrottleModel = original_params, original_run, original_model
    start = next(e[0] for e in res["prun"].phases if e[1] == index)
    end = start + phases[index]["duration"]

    def target(t: float) -> float:
        if q_from == q_to:
            return q_to
        x = min(1.0, max(0.0, (t - start - fa.FIT["tau"]) / RAMP))
        return q_from + (q_to - q_from) * x

    # The cup lags the pump: the first seconds still show the phase before.
    begin = start + (fa.FIT["tau"] if q_from != q_to else 0.0)
    return _metrics([(t - start, r[2], target(t)) for r in res["rows"] for t in [r[0]] if begin <= t <= end],
                    skip=0.0 if q_from != q_to else 3.0)


def _metrics(rows: list, skip: float) -> dict:
    """``rows``: (s since the phase start, true flow, target). ``skip``: the
    time left out of bias, mae and over (the rise towards a new target)."""
    late = [(t, q, w) for t, q, w in rows if t >= skip]
    settle = next(
        (t for t, _, _ in rows
         if t + 1.5 <= rows[-1][0] and all(abs(q - w) <= 0.3 for t2, q, w in rows if t <= t2 <= t + 1.5)),
        None,
    )
    return {
        "bias": statistics.fmean(q - w for _, q, w in late),
        "mae": statistics.fmean(abs(q - w) for _, q, w in late),
        "over": max(0.0, max(q - w for _, q, w in late)),
        "settle": settle,
    }


# --------------------------------------------------------- without a sensor


def _curve_g(pump: str):
    def g(shot, d: float) -> float:
        return curve(pump, d) / curve(pump, 100.0)

    return g


def scale_run(case: str, pump: str, floor: float, puck: str, dead: float, hz: float, seed: int) -> dict:
    """A flow phase steered by the scale only (no pressure sensor)."""
    s = settings(pump, floor)
    spec = {"soft": dict(puck_p=1.0, w_detect=2 * s["q100"], first_drop=1.0, q_max=s["q100"]),
            "dense": dict(puck_p=1.55, w_detect=1.5, first_drop=5.0, q_max=0.55 * s["q100"])}[puck]
    target_from, target_to = (4.0, 4.0) if case == "step" else (4.5, 2.0)
    if pump == "olab":
        target_from, target_to = (3.0, 3.0) if case == "step" else (3.2, 1.5)
    if puck == "dense":
        target_from, target_to = 0.7 * target_from, 0.7 * target_to
    phases = [{"name": "Fill", "duration": 6.0, "pump": 100}, {"name": "Pause", "duration": 3.0, "pump": 0}]
    if case == "step":
        phases.append(_flow(target_to, 20.0))
    else:
        phases += [_flow(target_from, 9.0), _flow(target_to, 18.0, RAMP, "Down")]
    index = len(phases) - 1
    profile = pf.parse_profile({"label": "Sim", "type": "pro", "phases": phases})
    model = tm.ThrottleModel()
    model.gamma = s["gamma"]
    total = sum(p["duration"] for p in phases)
    shot = ts.Shot(seed=seed, pump_dead_time=dead, floor=floor, pump_min=floor, model_min=s["fmin"],
                   step=1.0, target=None, max_time=total, frame=frames(hz), **spec)
    saved = ts._g
    ts._g = _curve_g(pump)
    try:
        res = ts.run_profile(shot, profile, model=model, full_flow=s["q100"], fast_flow=True)
    finally:
        ts._g = saved
    start = next(e[0] for e in res.run.phases if e[1] == index) + shot.timer_offset

    def target(t: float) -> float:
        if case == "step":
            return target_to
        x = min(1.0, max(0.0, (t - start - 1.0) / RAMP))
        return target_from + (target_to - target_from) * x

    begin = start + (1.0 if case != "step" else 0.0)
    return _metrics([(t - start, q, target(t)) for t, q in res.true_flows if begin <= t <= total],
                    skip=3.0 if case == "step" else 0.0)


def target_run(pump: str, floor: float, puck: str, dead: float, hz: float, seed: int, learn: bool) -> dict:
    """The Target time throttle."""
    s = settings(pump, floor)
    spec = {"soft": dict(puck_p=1.3, first_drop=4.0, q_max=4.0), "dense": dict(puck_p=1.7, first_drop=6.0, q_max=2.5)}
    model = tm.ThrottleModel()
    model.gamma = s["gamma"]
    shot = ts.Shot(seed=seed, pump_dead_time=dead, floor=max(floor, 10.0), pump_min=max(floor, 10.0),
                   model_min=s["fmin"], step=1.0, target=40.0, target_time=32.0, learn=learn,
                   frame=frames(hz), **spec[puck])
    saved = ts._g
    ts._g = _curve_g(pump)
    try:
        res = ts.run(shot, model=model)
    finally:
        ts._g = saved
    end = res.end if res.end is not None else shot.max_time
    return {"end": end, "off": abs(end - shot.target_time)}


# ------------------------------------------------------ the in-shot trim's cells

# (dead time s, scale Hz, seed, line compliance mL/bar, cup lag s)
_C = fa.FIT["compliance"]
TUNE_WRONG_RUNS = [(d, hz, seed, _C, LAG) for d, hz in ((0.3, 4.5), (0.6, 10.0)) for seed in (1, 2, 3)]
CHECK_RUNS = [(0.45, hz, seed, c, lag) for seed, hz in ((11, 4.5), (12, 10.0), (13, 4.5))
              for c in (0.6, 3.5) for lag in (1.0, 2.5)]
CHECK_WRONG_RUNS = [(0.45, hz, seed, c, LAG) for seed, hz in ((21, 4.5), (22, 10.0), (23, 4.5))
                    for c in (1.0, 2.6)]


def _wrong(p_low: float, p_high: float) -> dict:
    return {
        "+20 %": {"err": 0.2, "measured": False}, "-20 %": {"err": -0.2, "measured": False},
        f"p0 {p_low:g}": {"p0": p_low}, f"p0 {p_high:g}": {"p0": p_high},
    }


def trim_jobs() -> list[tuple]:
    sets = [(f"tune {name}", options, PUCKS, TUNE_WRONG_RUNS) for name, options in _wrong(12.0, 20.0).items()]
    sets.append(("check", {}, CHECK_PUCKS, CHECK_RUNS))
    sets += [(f"check {name}", options, CHECK_PUCKS, CHECK_WRONG_RUNS)
             for name, options in _wrong(13.0, 19.0).items()]
    return [
        (name, options, path, case, pump, floor, puck, *r)
        for name, options, pucks, runs in sets for path in ("ha", "device") for case in CASES
        for pump in CURVES for floor in (0.0, 10.0) for puck in pucks for r in runs
    ]


def trim_one(job: tuple) -> dict:
    name, options, path, case, pump, floor, puck, dead, hz, seed, compliance, lag = job
    out = sensor_run(case, pump, floor, puck, dead, hz, seed, path == "device",
                     compliance=compliance, lag=lag, **options)
    return {"key": [f"{path}, {name}", case, pump, floor, puck], **out}


# ------------------------------------------------------------------ driver


def one(job: tuple) -> dict:
    path, case, pump, floor, puck, dead, hz, seed = job
    if path == "target":
        out = target_run(pump, floor, puck, dead, hz, seed, case == "learning on")
    elif path == "scale":
        out = scale_run(case, pump, floor, puck, dead, hz, seed)
    else:
        out = sensor_run(case, pump, floor, puck, dead, hz, seed, path == "device")
    return {"key": [path, case, pump, floor, puck], **out}


def jobs() -> list[tuple]:
    pumps = [(p, f) for p in CURVES for f in (0.0, 10.0)]
    runs = list(itertools.product(PUCKS, (0.3, 0.6), (4.5, 10.0), (1, 2, 3)))
    cases = [(path, c) for path in ("ha", "device") for c in CASES]
    cases += [("scale", "step"), ("scale", "ramp down"), ("target", "learning off"), ("target", "learning on")]
    return [(path, case, pump, floor, *r) for path, case in cases for pump, floor in pumps for r in runs]


def compare(base: str, new: str) -> None:
    def grouped(file: str) -> dict:
        out: dict = {}
        for row in json.loads(Path(file).read_text()):
            out.setdefault(tuple(row["key"]), []).append(row)
        return out

    a, b = grouped(base), grouped(new)

    def mean(rows, key):
        values = [r[key] for r in rows if r.get(key) is not None]
        return "-" if not values else f"{statistics.fmean(values):+.2f}" if key == "bias" else f"{statistics.fmean(values):.2f}"

    for path in dict.fromkeys(k[0] for k in a):
        keys = [k for k in a if k[0] == path]
        columns = ("end", "off") if path == "target" else ("bias", "mae", "over", "settle")
        print(f"\n## {path}\n")
        print("| case | pump | F | puck | " + " | ".join(f"{c} base → new" for c in columns)
              + ("" if path == "target" else " | never base → new") + " |")
        print("|" + "---|" * (4 + len(columns) + (path != "target")))
        for k in keys:
            _, case, pump, floor, puck = k
            cells = [f"{mean(a[k], c)} → {mean(b[k], c)}" for c in columns]
            if path != "target":
                cells.append(" → ".join(str(sum(r["settle"] is None for r in x[k])) for x in (a, b)))
            print(f"| {case} | {pump} | {floor:.0f} | {puck} | " + " | ".join(cells) + " |")
    same = [k for k in a if k[2] == "linear" and a[k] != b[k]]
    print(f"\nLinear pump: {sum(k[2] == 'linear' for k in a)} cells, {len(same)} differ: {same}")


if __name__ == "__main__":
    if sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        work, todo = (trim_one, trim_jobs()) if sys.argv[1] == "trim" else (one, jobs())
        if any(j[2 if work is trim_one else 0] == "device" for j in todo):
            fa.build_shim()
        with Pool() as pool:
            rows = pool.map(work, todo, chunksize=4)
        Path(sys.argv[2]).write_text(json.dumps(rows))
        print(len(rows), "runs ->", sys.argv[2])
