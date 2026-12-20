"""Flow feed-forward simulation (1.5.0b1, decision 0089): before and after.

Runs flow profiles on ``pressure_sim.Machine`` (pump, puck with line
compliance, scale, pressure sensor) with the integration's pipeline
(SampleFilter, FlowEstimator, FastFlowEstimator, ``ProfileRun``). The same
file runs in the base tree (1.4.3: the scale controller) and in the new
tree (the feed-forward when a pressure sensor works); ``compare`` joins the
two result files into ``fluss_vorsteuerung.md``.

    python3 tests/sim/fluss_vorsteuerung_sim.py run out.json [variant]
    python3 tests/sim/fluss_vorsteuerung_sim.py learn out.json
    python3 tests/sim/fluss_vorsteuerung_sim.py compare base.json new.json > tables.md

Plant variants (``plant_space``): pump curve affine q0 6/8/10 g/s with p0 12/15
bar, plus one concave curve from the Ulka E5 data sheet; puck resistance low
1.0 / medium 2.0 / high 3.0 bar per g/s and channelling (medium, R falls by
40 % at 15 s); HA dead time 0.3 / 0.6 s; scale 4.5 or 10 Hz with a lag of 1.0 or
1.5 s; start slope of the model wrong by -40 %, 0, +40 %. Each case draws 27 of
the 672 combinations (fixed seed, the same for base and new).
"""

from __future__ import annotations

import inspect
import itertools
import json
from multiprocessing import Pool
import math
from pathlib import Path
import random
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pressure_sim as ps  # noqa: E402
from throttle_sim import pf, sm, tm  # noqa: E402

NEW = hasattr(pf, "FlowParams") or "flow_model" in inspect.signature(pf.ProfileRun).parameters
if NEW:
    import importlib

    fm = importlib.import_module("coffee_pure.flow_model")

PUMP_MIN = ps.PUMP_MIN
SECONDS = 45.0
BAND = 0.2
HOLD_S = 1.5
ULKA_P = (0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0)
ULKA_Q = (10.8, 8.7, 7.0, 5.8, 5.0, 3.5, 2.3, 0.0)
PUCK_R = {"low": 1.0, "medium": 2.0, "high": 3.0, "channel": 2.0}


class Plant(ps.Machine):
    """``Machine`` with a choice of pump curve and channelling."""

    def __init__(self, *a, curve="affine", channel_at=None, channel_drop=0.4, **kw):
        super().__init__(*a, **kw)
        self.curve = curve
        self.channel_at, self.channel_drop = channel_at, channel_drop

    def pump_q(self, p: float) -> float:
        if self.curve == "ulka":
            xs, ys = ULKA_P, ULKA_Q
            if p >= xs[-1]:
                return 0.0
            for i in range(len(xs) - 1):
                if xs[i] <= p < xs[i + 1]:
                    y = ys[i] + (ys[i + 1] - ys[i]) * (p - xs[i]) / (xs[i + 1] - xs[i])
                    return self.q0 * y / ys[0]
        return self.q0 * max(0.0, 1.0 - p / self.p0)

    def advance(self, to: float, dt: float = 0.005) -> None:
        while self.t < to - 1e-12:
            self.t += dt
            while self.pending and self.pending[0][0] <= self.t:
                self.u = self.pending.pop(0)[1]
            goal = 0.0 if self.u <= PUMP_MIN else (self.u - PUMP_MIN) / (100.0 - PUMP_MIN)
            self.drive += (goal - self.drive) * dt / self.pump_lag
            q_in = self.drive * self.pump_q(self.p)
            r = self.r
            if self.channel_at is not None and self.t >= self.channel_at:
                r = r * (1.0 - self.channel_drop)
            if self.seal is not None:
                r0, vs, k = self.seal
                r = min(r, r0 / max(1e-3, 1.0 - min(self.volume / vs, 0.999)) ** k)
            self.q = max(0.0, self.p) / r
            self.volume += self.q * dt
            self.p = max(0.0, self.p + (q_in - self.q) * dt / self.c)
            self._ph.append(self.p)
            self.history.append((self.t, self.volume))


def plant_space() -> list[dict]:
    out = []
    curves = [(q0, p0, "affine") for q0 in (6.0, 8.0, 10.0) for p0 in (12.0, 15.0)] + [(8.0, 15.0, "ulka")]
    for (q0, p0, curve), slope, puck, dead, (hz, lag) in itertools.product(
        curves, (-0.4, 0.0, 0.4), PUCK_R, (0.3, 0.6), ((4.5, 1.0), (4.5, 1.5), (10.0, 1.0), (10.0, 1.5))
    ):
        out.append(dict(q0=q0, p0=p0, curve=curve, slope_err=slope, puck=puck, dead=dead, hz=hz, lag=lag))
    return out


NOMINAL = dict(q0=8.0, p0=15.0, curve="affine", slope_err=0.0, puck="medium", dead=0.3, hz=4.5, lag=1.0)

# ------------------------------------------------------------------ cases
# name -> (profile phases, evaluation: (start s, end s, target g/s, band basis))
PRE3 = {"name": "Pre", "duration": 8.0, "pump": {"target": "pressure", "pressure": 3.0}}
PAUSE3 = {"name": "Pause", "duration": 3.0, "pump": 0}


def case_spec(name: str) -> dict:
    flow = lambda q, d=30.0, **kw: {"name": "Flow", "duration": d, "pump": {"target": "flow", "flow": q, **kw}}  # noqa: E731
    if name == "a2":
        return dict(phases=[PRE3, PAUSE3, flow(2.0)], start=11.0, end=41.0, target=2.0)
    if name == "a3":
        return dict(phases=[PRE3, PAUSE3, flow(3.0)], start=11.0, end=41.0, target=3.0)
    if name == "b":
        return dict(phases=[PRE3, flow(1.5)], start=8.0, end=38.0, target=1.5)
    if name == "c":
        return dict(phases=[PRE3, PAUSE3, flow(2.0, 14.0), flow(4.0, 18.0)], start=25.0, end=43.0,
                    target=4.0, before=2.0)
    if name == "d":
        return dict(
            phases=[PRE3, {"name": "Press", "duration": 36.0, "pump": {"target": "pressure", "pressure": 9.0, "flow": 2.5}}],
            start=8.0, end=44.0, target=2.5, limit=True, cap=None, pmax=9.0)
    if name == "e":
        return dict(phases=[flow(3.0, 40.0, pressure=2.0)], start=0.0, end=40.0, target=3.0, cap=2.0,
                    pair=(100.0, 3.0))
    if name == "f":
        return dict(phases=[PRE3, PAUSE3, flow(4.5)], start=11.0, end=41.0, target=4.5)
    raise KeyError(name)


CASES = ("a2", "a3", "b", "c", "d", "e", "f")


def build_profile(spec: dict):
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": spec["phases"]}, pressure=True)


def feasible(p: dict, target: float) -> bool:
    """The plant can deliver ``target`` g/s at 100 % (the pump meets the puck below the relief)."""
    r = PUCK_R[p["puck"]] * (0.6 if p["puck"] == "channel" else 1.0)
    m = Plant(r, 0.0, 1, q0=p["q0"], p0=p["p0"], curve=p["curve"])
    best = 0.0
    for i in range(1, 400):
        pr = i * 0.05
        q = pr / r
        if m.pump_q(pr) >= q:
            best = q
    return best >= target + 0.25


def simulate(case: str, p: dict, seed: int, *, factors=(1.0, 1.0), compliance=0.0, device=False,
             consts: dict | None = None) -> dict:
    """One shot. ``consts``: overrides of ``flow_model`` / ``profiles`` constants (tuning runs)."""
    for name, value in (consts or {}).items():
        mod = fm if hasattr(fm, name) else pf
        setattr(mod, name, value)
    spec = case_spec(case)
    r = PUCK_R[p["puck"]]
    m = Plant(
        r, p["dead"], seed, curve=p["curve"], q0=p["q0"], p0=p["p0"],
        seal=ps.SEAL if p.get("seal", True) else None,
        scale_delay=p["lag"], channel_at=15.0 if p["puck"] == "channel" else None,
    )
    profile = build_profile(spec)
    grid = tm.PowerGrid(0.0, 100.0, 1.0)
    model = tm.ThrottleModel()
    kw: dict = {}
    if "full_flow" in inspect.signature(pf.ProfileRun).parameters:
        kw["full_flow"] = p["q0"]
    if "pair" in spec:
        kw["recipe_pair"] = spec["pair"]
    if NEW:
        params = fm.FlowParams(
            a=p["q0"], slope=fm.FLOW_SLOPE_REL * (1.0 + p["slope_err"]), s_lo=factors[0], s_hi=factors[1],
            gamma=1.0, f_m=PUMP_MIN, f=PUMP_MIN, compliance=compliance,
        )
        kw["flow_model"] = params
    prun = pf.ProfileRun(
        profile, pump_min=PUMP_MIN, grid=grid, model=model, dose=18.0, pressure_enabled=True,
        max_pressure=9.0, fast_flow=True, model_min=PUMP_MIN, **kw,
    )
    filt = sm.SampleFilter()
    est = sm.FlowEstimator()
    fast = sm.FastFlowEstimator()
    fast_filter = sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    rng = random.Random(seed + 1000)
    frame_lo, frame_hi = (0.18, 0.26) if p["hz"] < 6 else (0.08, 0.12)
    sensor_dt = 0.1
    last_scale = None
    last_p = None
    last_p_t = 0.0
    last_cmd = 100.0
    next_sensor, next_tick, next_frame = 0.0, 0.0, rng.uniform(0.0, 0.3)
    rows = []
    cmds = []
    pf_dev = {"p": None}

    def push(t, new):
        nonlocal last_cmd
        if new is not None:
            last_cmd = new
            m.command(t, new)

    def feed(t, fresh, w=None, f=None):
        ws, fs = (w, f) if w is not None else (last_scale if last_scale else (None, None))
        age = {"pressure_age": t - last_p_t}
        push(t, prun.update(t, ws, fs, last_cmd, fresh, pressure=last_p, flow_fast=fast.flow,
                            flow_span=fast.span, flow_noise=fast.noise, **age))

    t = 0.0
    next_dev = 0.0
    while t < SECONDS:
        t = round(t + 0.005, 6)
        m.advance(t)
        if t >= next_sensor:
            next_sensor += sensor_dt
            last_p = m.sensor()
            last_p_t = t
            feed(t, False)
        if device and NEW and t >= next_dev:
            # the device path (idealised): the same formula on the device with the fresh pressure
            next_dev = t + 0.02
            ph = prun.phase
            if ph is not None and ph.flow is not None and prun.flow_params is not None and last_p is not None:
                pf_dev["p"] = last_p if pf_dev["p"] is None else pf_dev["p"] + 0.4 * (last_p - pf_dev["p"])
                u = prun.flow_params.power_for(ph.flow, pf_dev["p"])
                u = prun.quantize(max(PUMP_MIN, u))
                if abs(u - last_cmd) >= 1.0:
                    last_cmd = u
                    m.pending.append((t + 0.05, u))
        if t >= next_tick:
            next_tick += ps.TICK
            feed(t, False)
        if t >= next_frame:
            next_frame = t + rng.uniform(frame_lo, frame_hi)
            w = m.scale()
            for ft, fw, shift in filt.feed(t, w):
                flow = est.feed(ft, fw, shift)
                last_scale = (fw, flow)
                for xt, xw, xs in fast_filter.feed(t, fw):
                    fast.feed(xt, xw, xs or shift)
                feed(t, True, fw, flow)
        if abs(t / 0.05 - round(t / 0.05)) < 0.05:
            rows.append((round(t, 3), m.p, m.q, m.u))
    prun.finish(t)
    out = {"rows": rows}
    out["prun"] = prun
    return out


def metrics(case: str, p: dict, res: dict) -> dict:
    spec = case_spec(case)
    rows = res["rows"]
    t0, t1, target = spec["start"], spec["end"], spec["target"]
    seg = [(t, pr, q, u) for t, pr, q, u in rows if t0 <= t <= t1]
    # the step case judges from the step on: before = the target before
    limit = spec.get("limit", False)
    band = None
    for i, (t, _, q, _) in enumerate(seg):
        if all(abs(q2 - target) <= BAND for t2, _, q2, _ in seg if t <= t2 <= t + HOLD_S) and t + HOLD_S <= t1:
            band = t - t0
            break
    if limit:  # a flow limit: reached = the flow stays at or below limit + band after the pressure phase has pushed it
        pass
    post = [(t, pr, q, u) for t, pr, q, u in seg if band is not None and t >= t0 + band]
    settle = t0 + 1.0
    late = [q for t, _, q, _ in seg if t >= settle]
    over = max([q - target for q in late] + [0.0])
    mae = statistics.fmean(abs(q - target) for _, _, q, _ in post) if post else None
    ripple = None
    if len(post) > 4:
        # the power's scatter around its own 2 s moving mean (not the slow drift of the puck)
        dev = []
        for i, (t, _, _, u) in enumerate(post):
            near = [u2 for t2, _, _, u2 in post if abs(t2 - t) <= 1.0]
            dev.append(u - statistics.fmean(near))
        ripple = statistics.pstdev(dev)
    cap = spec.get("cap")
    viol = 0.0
    pcap = cap if cap is not None else spec.get("pmax", 9.5 if limit else None)
    if pcap is not None:
        viol = sum(0.05 for _, pr, _, _ in seg if pr > pcap + 0.3)
    last10 = [abs(q - target) for t, _, q, _ in seg if t >= t1 - 10.0]
    prun = res["prun"]
    changes = sum(1 for a, b in zip(seg, seg[1:]) if abs(a[3] - b[3]) > 1e-9)
    out = {
        "band": band, "never": band is None, "over": over, "mae": mae, "ripple": ripple,
        "mae_all": statistics.fmean(abs(q - target) for _, _, q, _ in seg),
        "pk_over": (max((pr for _, pr, _, _ in seg), default=0.0) - cap) if cap is not None else None,
        "viol": viol, "err10": statistics.fmean(last10) if last10 else None,
        "changes": changes / max(1e-6, t1 - t0),
        "max_p": max((pr for _, pr, _, _ in seg), default=0.0),
    }
    if NEW and prun._ff is not None:  # noqa: SLF001
        ff = prun._ff  # noqa: SLF001
        out["trim"] = ff.params.trim
        out["trim_updates"] = ff.trim_updates
        out["entry"] = ff.entry()
    return out


def one(args):
    case, idx, p, opts = args
    res = simulate(case, p, 1 + idx, **opts)
    m = metrics(case, p, res)
    m.update({"case": case, "idx": idx, "plant": p, "feasible": feasible(p, case_spec(case)["target"])})
    return m


def draw(case: str, n: int = 27) -> list[dict]:
    space = plant_space()
    rng = random.Random(7000 + CASES.index(case))
    return [dict(NOMINAL)] + rng.sample(space, n - 1)


def run_all(out: str, variant: str = "default") -> None:
    opts = {}
    if variant == "device":
        opts = {"device": True}
    elif variant.startswith("comp"):
        opts = {"compliance": float(variant[4:])}
    elif variant.startswith("{"):
        opts = {"consts": json.loads(variant)}
    jobs = [(c, i, p, opts) for c in CASES for i, p in enumerate(draw(c))]
    with Pool() as pool:
        rows = pool.map(one, jobs, chunksize=4)
    Path(out).write_text(json.dumps(rows, default=str))
    print(len(rows), "runs ->", out)


# ------------------------------------------------------------ trim stress


def stress_one(args):
    case, dead, lag, seed, gain, slope_err, static = args
    p = dict(NOMINAL, dead=dead, lag=lag, slope_err=slope_err, seal=not static)
    res = simulate(case, p, 300 + seed, consts={"TRIM_GAIN": gain})
    m = metrics(case, p, res)
    ff = res["prun"]._ff  # noqa: SLF001
    log = ff.trim_log if ff is not None else []
    spec = case_spec(case)
    steps = [b[1] - a[1] for a, b in zip(log, log[1:]) if a[0] <= spec["end"] and b[0] <= spec["end"]]
    flips = sum(1 for a, b in zip(steps, steps[1:]) if a * b < 0 and abs(a) > 0.05 and abs(b) > 0.05)
    late = [v for t, v in log if spec["end"] - 15.0 <= t <= spec["end"]]
    swing_trim = (max(late) - min(late)) if len(late) > 1 else 0.0
    tail = [(q, u) for t, _, q, u in res["rows"] if spec["end"] - 10.0 <= t <= spec["end"]]
    return {"key": [case, dead, lag, gain, slope_err, static], "flips": flips, "updates": len(log),
            "trim_end": ff.params.trim if ff else None, "swing_trim": swing_trim, "mae_all": m["mae_all"], "err10": m["err10"],
            "swing_q": max(q for q, _ in tail) - min(q for q, _ in tail),
            "std_u": statistics.pstdev([u for _, u in tail]), "trim_range": (max((x[1] for x in log), default=1.0),
                                                                        min((x[1] for x in log), default=1.0))}


def run_stress(out: str) -> None:
    jobs = [(c, d, 1.5, sd, g, se, st) for c in ("a3", "b", "c") for d in (0.6, 1.5, 2.5, 4.0)
            for g in (0.0, 0.5) for se in (-0.4, 0.4) for sd in (1, 2, 3) for st in (False, True)]
    with Pool() as pool:
        rows = pool.map(stress_one, jobs)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "stress runs ->", out)


def stress_table(path: str) -> None:
    rows = json.loads(Path(path).read_text())
    print("| puck | dead time s | trim | n | trim updates | reversals > 0.05 | trim swing last 15 s | flow swing last 10 s g/s | power std last 10 s % | MAE g/s |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for static, dead, gain in itertools.product((True, False), (0.6, 1.5, 2.5, 4.0), (0.0, 0.5)):
        if True:
            rs = [r for r in rows if r["key"][1] == dead and r["key"][3] == gain and r["key"][5] == static]
            lo = min(r["trim_range"][1] for r in rs)
            hi = max(r["trim_range"][0] for r in rs)
            print(f"| {'static' if static else 'sealing'} | {dead:g} | {'off' if gain == 0 else 'on'} | {len(rs)} | "
                  f"{_f(_m(rs, 'updates'), 1)} | {_f(_m(rs, 'flips'), 1)} (max {max(r['flips'] for r in rs)}) | "
                  f"{_f(_m(rs, 'swing_trim'))} (max {max(r['swing_trim'] for r in rs):.2f}) | {_f(_m(rs, 'swing_q'))} | {_f(_m(rs, 'std_u'), 1)} | {_f(_m(rs, 'mae_all'))} |")


# --------------------------------------------------------------- learning


def learn_one(args):
    slope_err, puck, q0, p0, curve = args
    p = dict(NOMINAL, slope_err=slope_err, puck=puck, q0=q0, p0=p0, curve=curve)
    factors = fm.FlowFactors()
    out = []
    for n in range(10):
        res = simulate("a3", p, 100 + n, factors=(factors.s_lo, factors.s_hi))
        m = metrics("a3", p, res)
        entry = res["prun"]._ff.entry()  # noqa: SLF001
        learned = entry is not None and factors.update(entry, q0)
        out.append({"shot": n + 1, "s_lo": factors.s_lo, "s_hi": factors.s_hi, "mae": m["mae"],
                    "err10": m["err10"], "learned": bool(learned), "never": m["never"]})
    return {"key": [slope_err, puck, q0, p0, curve], "shots": out}


def run_learn(out: str) -> None:
    jobs = [(se, puck, q0, p0, curve) for se in (-0.4, 0.4) for puck in ("medium", "high")
            for (q0, p0, curve) in ((8.0, 15.0, "affine"), (10.0, 12.0, "affine"), (8.0, 15.0, "ulka"))]
    with Pool() as pool:
        rows = pool.map(learn_one, jobs)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "learning rows ->", out)


# ---------------------------------------------------------------- compare


def _m(rows, key, fn=statistics.fmean):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return fn(vals) if vals else None


def _f(v, nd=2):
    return "-" if v is None else f"{v:.{nd}f}"


def compare(base_path: str, new_path: str) -> None:
    base = json.loads(Path(base_path).read_text())
    new = json.loads(Path(new_path).read_text())
    print("| case | n | feasible | time to band s (base / new) | never in band | overshoot g/s | "
          "MAE after band g/s | MAE last 10 s g/s | ripple (std %) | cap violation s |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for case in CASES:
        b = [r for r in base if r["case"] == case and r["feasible"]]
        n = [r for r in new if r["case"] == case and r["feasible"]]
        nb = sum(1 for r in b if r["never"])
        nn = sum(1 for r in n if r["never"])
        print(
            f"| {case} | {len(n)} | {len(n)}/{sum(1 for r in new if r['case'] == case)} | "
            f"{_f(_m(b, 'band'), 1)} / {_f(_m(n, 'band'), 1)} | {nb} / {nn} | "
            f"{_f(_m(b, 'over'))} / {_f(_m(n, 'over'))} | {_f(_m(b, 'mae'))} / {_f(_m(n, 'mae'))} | "
            f"{_f(_m(b, 'err10'))} / {_f(_m(n, 'err10'))} | {_f(_m(b, 'ripple'), 1)} / {_f(_m(n, 'ripple'), 1)} | "
            f"{_f(_m(b, 'viol'), 1)} / {_f(_m(n, 'viol'), 1)} |"
        )
    print()
    for title, key in (("start slope error", "slope_err"), ("HA dead time s", "dead"),
                       ("scale Hz / lag", None), ("puck", "puck"), ("pump curve", None)):
        print(f"\n#### by {title}\n")
        print("| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |")
        print("|---|---|---|---|---|---|---|")

        def gk(r):
            pl = r["plant"]
            if title == "scale Hz / lag":
                return f"{pl['hz']:g} Hz / {pl['lag']:g} s"
            if title == "pump curve":
                return f"{pl['curve']} q0 {pl['q0']:g} p0 {pl['p0']:g}"
            return pl[key]

        groups = sorted({gk(r) for r in new}, key=str)
        for g in groups:
            b = [r for r in base if r["feasible"] and gk(r) == g]
            n = [r for r in new if r["feasible"] and gk(r) == g]
            if not n:
                continue
            nb, nn = sum(1 for r in b if r["never"]), sum(1 for r in n if r["never"])
            print(f"| {g} | {len(n)} | {_f(_m(b, 'band'), 1)} / {_f(_m(n, 'band'), 1)} | {nb} / {nn} | "
                  f"{_f(_m(b, 'over'))} / {_f(_m(n, 'over'))} | {_f(_m(b, 'mae'))} / {_f(_m(n, 'mae'))} | "
                  f"{_f(_m(b, 'err10'))} / {_f(_m(n, 'err10'))} |")


def learn_table(path: str) -> None:
    rows = json.loads(Path(path).read_text())
    print("| slope err | puck | pump | shot 1 | shot 3 | shot 5 | shot 10 |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        se, puck, q0, p0, curve = r["key"]
        cells = []
        for k in (0, 2, 4, 9):
            s = r["shots"][k]
            cells.append(f"s {s['s_lo']:.2f}/{s['s_hi']:.2f}, MAE {_f(s['mae'])}")
        print(f"| {se:+.0%} | {puck} | {curve} q0 {q0:g} p0 {p0:g} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        run_all(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "default")
    elif cmd == "learn":
        run_learn(sys.argv[2])
    elif cmd == "compare":
        compare(sys.argv[2], sys.argv[3])
    elif cmd == "stress":
        run_stress(sys.argv[2])
    elif cmd == "stress-table":
        stress_table(sys.argv[2])
    elif cmd == "learn-table":
        learn_table(sys.argv[2])
