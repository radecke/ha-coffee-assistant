"""Flow feed-forward simulation (1.5.0b1, decision 0089): before and after.

Runs flow profiles on ``pressure_sim.Machine`` (pump, puck with line
compliance, scale, pressure sensor) with the integration's pipeline
(SampleFilter, FlowEstimator, FastFlowEstimator, ``ProfileRun``). The same
file runs in the base tree (1.4.3: the scale controller) and in the new
tree (the feed-forward when a pressure sensor works); ``compare`` joins the
two result files into ``fluss_vorsteuerung.md``.

    python3 tests/sim/fluss_vorsteuerung_sim.py run out.json [variant]
    python3 tests/sim/fluss_vorsteuerung_sim.py learn out.json
    python3 tests/sim/fluss_vorsteuerung_sim.py low out.json        # low-pressure learning ("Slow soup")
    python3 tests/sim/fluss_vorsteuerung_sim.py low-table base_low.json new_low.json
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
    pmod = importlib.import_module("coffee_pure.pressure_model")

PUMP_MIN = ps.PUMP_MIN
SECONDS = 45.0
BAND = 0.2
HOLD_S = 1.5
# Ulka E5 pump curve (230 V / 50 Hz data sheet, raw/community/2026-12-20-pumpenmodell-vorsteuerung-recherche.md
# section A "Kennlinie"): 0 bar 10.8, 2 bar 8.7, 4 bar 7.0, 6 bar 5.8, 8 bar 5.0, 10 bar 3.5, 12 bar 2.3, 15 bar 0 ml/s.
# The data sheet points are not concave (the slope per 2 bar is -1.05, -0.85, -0.60, -0.40, then -0.75, -0.60,
# -0.77 per bar between 12 and 15 bar). The contract wants ONE concave Ulka-like curve: ``_concave`` is a concave
# regression (pool adjacent violators on the interval slopes, weighted by the interval width: the slope must not
# rise with the pressure); it keeps the end points 10.8 at 0 bar and 0 at 15 bar. Result: -0.708 per bar from 0 to
# 12 bar (pooled over the first six intervals), -0.767 per bar from 12 to 15 bar; the largest distance to a data
# sheet point is 0.97 ml/s (at 4 bar). ``pump_q`` scales it to ``q0`` (the free flow at 0 bar): ``q0 * y / ys[0]``
# with ``ys[0]`` = 10.8, so ``pump_q(0)`` = ``q0`` as for the affine curve.
_ULKA_DATA = ((0.0, 10.8), (2.0, 8.7), (4.0, 7.0), (6.0, 5.8), (8.0, 5.0), (10.0, 3.5), (12.0, 2.3), (15.0, 0.0))


def _concave(points):
    """Least-squares concave fit of a decreasing curve (pool adjacent violators on the slopes)."""
    blocks = []  # [width, drop]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        blocks.append([x1 - x0, y0 - y1])
        # concave: the drop per bar must not fall with the pressure; pool a block with its predecessor otherwise
        while len(blocks) > 1 and blocks[-2][1] / blocks[-2][0] > blocks[-1][1] / blocks[-1][0]:
            w, d = blocks.pop()
            blocks[-1][0] += w
            blocks[-1][1] += d
    xs, ys = [points[0][0]], [points[0][1]]
    for w, d in blocks:
        xs.append(xs[-1] + w)
        ys.append(ys[-1] - d)
    return tuple(xs), tuple(ys)


ULKA_P, ULKA_Q = _concave(_ULKA_DATA)
assert all(
    (ULKA_Q[i] - ULKA_Q[i + 1]) / (ULKA_P[i + 1] - ULKA_P[i]) <= (ULKA_Q[i + 1] - ULKA_Q[i + 2]) / (ULKA_P[i + 2] - ULKA_P[i + 1])
    for i in range(len(ULKA_P) - 2)
), "the Ulka curve must be concave"
PUCK_R = {"low": 1.0, "medium": 2.0, "high": 3.0, "channel": 2.0}


# ---------------------------------------------------------------- device model
# The pump device (esphome/components/psm_pump) computes mode ``flow`` itself. Constants and where they come from
# (line numbers of esphome/components/psm_pump/pump_logic.h unless named):
#  * control and sampling rate 100 Hz: ``sample_period_us_{10000}`` (psm_pump.h:205), YAML ``sample_rate`` default
#    "100Hz", allowed 50-100 Hz (__init__.py:206-208); ``control_tick_`` reads the ADC and calls ``ctrl_.step`` once per
#    sample (psm_pump.cpp:192-203). 10 Hz is the PUBLISH rate to Home Assistant (``publish_period_ms_{100}``,
#    psm_pump.h:206; __init__.py:209), not what the controller reads.
#  * pressure low pass: tau 0.15 s, ``SensorCal.filter_tau{0.15f}`` (pump_logic.h:127), ``ControlParams.filter_tau``
#    (209), YAML default "150ms" (__init__.py:213); ``filtered += (raw - filtered) * (1 - exp(-dt / tau))`` (161-162).
#    ``control_tick_`` gives the FILTERED value to the feed-forward and the RAW value to ``CapLoop`` (psm_pump.cpp:200;
#    pump_logic.h:880-886). (The old idealised model, 0.4 per 20 ms, was tau 0.04 s: wrong by a factor of 4.)
#  * ``FlowFeedForward::power`` (pump_logic.h:771-787): stall ``Qf <= 0.1 a`` -> 100 %; ``target <= 0`` -> F_pump;
#    share >= 1 -> 100 %; else ``F_m + (100 - F_m) share^(1/gamma)`` clamped to [F_pump, 100]; no ramp or slew here.
#  * min(FF, cap loop): with a cap ``level = cap_loop_.update(t, dt, cap, raw, ff)`` = min(ff, ceiling)
#    (pump_logic.h:881-884, 653); ``CapLoop`` (584-651) is mirrored by ``pressure_model.CapLoop(**DEVICE_CAP)``: lead 1.5 s
#    = ``cap_lead`` (242), ki_over 3.0 = ``cap_ki_over`` (240), band 0.7 = ``cap_handover_band`` (226), no rise noise
#    = ``cap_rise_noise`` (228); kp 1.5, ki 1.5 = ``cap_kp`` / ``cap_ki`` (238-239), step max 8 per s = 0.8 per 0.1 s
#    (241), headroom 0.12 = ``cap_headroom`` (237).
#  * level -> pump: ``psm_quantise`` = whole percent, half up (pump_logic.h:102-110; psm_pump.cpp:40-46), written at once
#    to ``store_.core.value``; the PSM decides at the next zero crossing (a half wave, 10 ms). The 10 ms control step is
#    the 100 Hz loop below; DEVICE_LATENCY = 0.025 s is the "command path of 25 ms" of the device (pressure_model.py,
#    docstring of ``CapLoop`` and comment above ``DEVICE_CAP``). It is NOT Home Assistant's command path
#    (``p['dead']``, 0.3-0.6 s): the device writes locally, so device commands go into the plant's pending list with
#    this latency, outside HA's dead time.
#  * the target and the model numbers (incl. the trim folded into the two levels) are written by Home Assistant
#    through the API like any command: they arrive ``p['dead']`` s after ``prun.device_flow()`` changed.
DEVICE_RATE_S = 0.01
DEVICE_TAU = 0.15
DEVICE_LATENCY = 0.025
DEVICE_CAP_MAX_PRESSURE = 9.0  # ControlParams.max_pressure{9.0f} (pump_logic.h:213)


def device_power(v: dict, target: float, pressure: float) -> float:
    """``FlowFeedForward::power`` (pump_logic.h:771-787) with the numbers of ``FlowParams.device_values()``."""
    a, b = v["a"], v["b"]
    qf = a + b * max(0.0, pressure)
    if qf <= fm.STALL_SHARE * a:
        return 100.0
    if target <= 0.0:
        return v["f"]
    w = min(1.0, max(0.0, (pressure - fm.BAND_LO_CENTRE) / (fm.BAND_HI_CENTRE - fm.BAND_LO_CENTRE)))
    wv = 0.0
    if "level_vlo" in v:  # three levels (fix round 2); the earlier tree has two
        wv = min(1.0, max(0.0, (fm.BAND_LO_CENTRE - pressure) / (fm.BAND_LO_CENTRE - fm.BAND_VLO_CENTRE)))
    sc = (v["level_lo"] * (1.0 - w - wv) + v["level_hi"] * w + v.get("level_vlo", 0.0) * wv) * qf
    if sc <= 0.0:
        return v["f"]
    share = target / sc
    if share >= 1.0:
        return 100.0
    u = v["f_m"] + (100.0 - v["f_m"]) * share ** (1.0 / v["gamma"])
    return min(100.0, max(v["f"], u))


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
        # Case e is the open point "the start pair is at 100 % and the cap limits". A 2-bar cap and a puck of
        # R bar per g/s deliver at most 2 / R g/s (q = p / R), so 3 g/s (the old target) needed R <= 0.67 and
        # no plant of the space could deliver it. The target is 1.5 g/s: the low puck (R = 1.0) delivers up to
        # 2 g/s under the cap, so the target is reachable at p <= cap there (``feasible`` checks it with the
        # cap and 0.25 g/s margin); medium and high pucks cannot and are not counted. The start pair stays at
        # 100 % (the base starts at full power at the recipe's flow), now for the target flow.
        # ``seal=False``: the puck holds from the first mL. The gradual seal of the other cases (R grows from
        # 0.013 to the puck's R over about 70 g) keeps the pressure at about 0.2 bar for the whole 40 s of this
        # dry shot at 1.5 g/s, so the cap would never act; case e is about the cap, so the puck has its full R.
        return dict(phases=[flow(1.5, 40.0, pressure=2.0)], start=0.0, end=40.0, target=1.5, cap=2.0,
                    pair=(100.0, 1.5), seal=False)
    if name == "f":
        return dict(phases=[PRE3, PAUSE3, flow(4.5)], start=11.0, end=41.0, target=4.5)
    raise KeyError(name)


CASES = ("a2", "a3", "b", "c", "d", "e", "f")


def build_profile(spec: dict):
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": spec["phases"]}, pressure=True)


def feasible(p: dict, target: float, cap: float | None = None) -> bool:
    """The plant can deliver ``target`` g/s (+ 0.25 g/s margin) at 100 % (the pump meets the puck below the
    relief) and, with a pressure ``cap``, at a pressure p <= cap (q = p / R, so cap / R >= target + 0.25).
    A channelling puck must deliver it both before (R) and after channelling (0.6 R, lower pressure for the
    same flow): both resistances are checked and both must pass."""
    resistances = [PUCK_R[p["puck"]]]
    if p["puck"] == "channel":
        resistances.append(PUCK_R["channel"] * 0.6)
    for r in resistances:
        m = Plant(r, 0.0, 1, q0=p["q0"], p0=p["p0"], curve=p["curve"])
        best = 0.0
        for i in range(1, 400):
            pr = i * 0.05
            if cap is not None and pr > cap + 1e-9:
                break
            q = pr / r
            if m.pump_q(pr) >= q:
                best = q
        if best < target + 0.25:
            return False
    return True


def _device_step(t: float, m, prun, p: dict, dev: dict, rng) -> None:
    """One 10 ms control step of the pump device in mode ``flow`` (see the constants above)."""
    # Home Assistant hands over the target and the model numbers (``prun.device_flow``) when they change; they
    # reach the device after HA's dead time.
    df = prun.device_flow()
    key = None if df is None else (df[0], tuple(sorted(df[1].items())))
    if key != dev["sent"]:
        dev["sent"] = key
        if df is not None:
            dev["queue"].append((t + p["dead"], df[0], dict(df[1])))
    while dev["queue"] and dev["queue"][0][0] <= t:
        _, dev["tgt"], dev["vals"] = dev["queue"].pop(0)
    # The raw ADC reading: the plant's pressure with the sensor noise and the pump ripple of ``Machine.sensor``,
    # without its 3-value mean (the device low-passes itself, tau 0.15 s), and its own low pass.
    raw = max(0.0, m.p + rng.gauss(0.0, m.noise) + m.ripple * math.sin(rng.uniform(0.0, 2 * math.pi)))
    f = dev["filt"]
    dev["filt"] = raw if f is None else f + (raw - f) * (1.0 - math.exp(-DEVICE_RATE_S / DEVICE_TAU))
    phase = prun.phase
    now = (
        df is not None and dev["vals"] is not None and prun._device_flow_now(phase)  # noqa: SLF001
    )
    if now and not dev["active"]:
        # mode flow requested: the device resets its loops; commands of Home Assistant still in flight are
        # superseded (HA writes no more power from here on)
        m.pending = []
        dev["cap_loop"], dev["cap"], dev["last_u"] = None, None, None
    dev["active"] = now
    if not now:
        return
    cap = phase.pressure_cap or 0.0
    if cap > 0.0 and (dev["cap_loop"] is None or dev["cap"] != cap):
        dev["cap_loop"] = pmod.CapLoop(**pmod.DEVICE_CAP, max_pressure=DEVICE_CAP_MAX_PRESSURE)
    dev["cap"] = cap
    ff = device_power(dev["vals"], dev["tgt"], dev["filt"])
    level = dev["cap_loop"].update(t, cap, raw, ff) if cap > 0.0 else ff
    u = float(min(100, max(0, math.floor(level + 0.5))))  # psm_quantise
    if u != dev["last_u"]:
        dev["last_u"] = u
        m.pending.append((t + DEVICE_LATENCY, u))


def simulate(case: str, p: dict, seed: int, *, factors=(1.0, 1.0, 1.0), compliance=0.0, device=False,
             consts: dict | None = None) -> dict:
    """One shot. ``consts``: overrides of ``flow_model`` / ``profiles`` constants (tuning runs)."""
    for name, value in (consts or {}).items():
        mod = fm if hasattr(fm, name) else pf
        setattr(mod, name, value)
    spec = case_spec(case)
    r = PUCK_R[p["puck"]]
    # ``plant_q0``: the pump's real flow at 0 bar when it differs from the model's ``a`` (= q0): a model error.
    m = Plant(
        r, p["dead"], seed, curve=p["curve"], q0=p.get("plant_q0", p["q0"]), p0=p["p0"],
        seal=ps.SEAL if p.get("seal", True) and spec.get("seal", True) else None,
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
    if NEW and device:
        kw["flow_device"] = True  # decisions.md D10: the device computes the feed-forward of the flow phases
    if NEW:
        params = fm.FlowParams(
            a=p["q0"], slope=fm.FLOW_SLOPE_REL * (1.0 + p["slope_err"]), s_lo=factors[0], s_hi=factors[1],
            gamma=1.0, f_m=PUMP_MIN, f=PUMP_MIN, compliance=compliance,
            **({"s_vlo": factors[2]} if "s_vlo" in fm.FlowParams.__dataclass_fields__ else {}),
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

    dev = {"active": False, "vals": None, "tgt": None, "sent": None, "queue": [], "cap_loop": None, "cap": None,
           "filt": None, "last_u": None}

    def push(t, new):
        nonlocal last_cmd
        if dev["active"]:
            return  # mode flow on the device: Home Assistant writes no power (T2, D10)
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
    rng_dev = random.Random(seed + 2000)
    while t < SECONDS:
        t = round(t + 0.005, 6)
        m.advance(t)
        if t >= next_sensor:
            next_sensor += sensor_dt
            last_p = m.sensor()
            last_p_t = t
            feed(t, False)
        if device and NEW and t >= next_dev - 1e-9:
            next_dev += DEVICE_RATE_S
            _device_step(t, m, prun, p, dev, rng_dev)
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
        "pk_over": (max((pr for _, pr, _, _ in seg), default=0.0) - pcap) if pcap is not None else None,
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
    m.update({"case": case, "idx": idx, "plant": p, "feasible": feasible(p, case_spec(case)["target"], case_spec(case).get("cap"))})
    return m


# Case e: only the low puck (a quarter of the space) can deliver 1.5 g/s under the 2-bar cap, so it draws three
# times as many plants (81) to keep about 20 feasible runs; the other cases draw 27.
DRAWS = {"e": 81}


def draw(case: str, n: int | None = None) -> list[dict]:
    n = n or DRAWS.get(case, 27)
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
    # One gain before 1.7.0b7 (``TRIM_GAIN``), up and down since; ``gain`` 0: no trim in either tree.
    gains = {"TRIM_GAIN": gain, "TRIM_GAIN_UP": 1.5 * gain, "TRIM_GAIN_DOWN": gain}
    res = simulate(case, p, 300 + seed, consts=gains)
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
        res = simulate("a3", p, 100 + n, factors=(factors.s_lo, factors.s_hi, factors.s_vlo))
        m = metrics("a3", p, res)
        entry = res["prun"]._ff.entry()  # noqa: SLF001
        learned = entry is not None and factors.update(entry, q0)
        out.append({"shot": n + 1, "s_lo": factors.s_lo, "s_hi": factors.s_hi,
                    "s_vlo": getattr(factors, "s_vlo", 1.0), "mae": m["mae"],
                    "err10": m["err10"], "learned": bool(learned), "never": m["never"]})
    return {"key": [slope_err, puck, q0, p0, curve], "shots": out}


# ------------------------------------------- learning at low pressure ("Slow soup")
# A flow profile of 3 g/s after the preinfusion and the pause on a puck that lets 3 g/s through at 1.4 bar
# (R = 1.4 / 3 bar per g/s): the user's profile runs at 0.7-1.6 bar in all 8 stored shots (fixture
# shots_pressure_flow_2026-12-20.json). ``x`` is the model error at 1.4 bar: the pump's real flow there is
# model * (1 + x) (the plant's q0 is set so that it is), ``slope_err`` is the start slope error as in the other
# learning table. Base 1.4.3 has no model: it is run once for the reference MAE.
LOW_R = 1.4 / 3.0
LOW_P = 1.4


def low_plant(x: float, slope_err: float = 0.0, seal: bool = True) -> dict:
    a, p0 = 8.0, 15.0
    k = 0.065  # the model's slope without its error (fm.FLOW_SLOPE_REL in the new tree)
    q0_real = (1.0 - k * LOW_P) * a * (1.0 + x) / (1.0 - LOW_P / p0)
    return dict(NOMINAL, puck="low", q0=a, plant_q0=q0_real, p0=p0, slope_err=slope_err, seal=seal)


def low_learn_one(args):
    x, slope_err, shots = args
    PUCK_R["low"] = LOW_R
    p = low_plant(x, slope_err)
    factors = fm.FlowFactors() if NEW else None
    out = []
    for n in range(shots):
        fac = (factors.s_lo, factors.s_hi, getattr(factors, "s_vlo", 1.0)) if NEW else (1.0, 1.0, 1.0)
        res = simulate("a3", p, 100 + n, factors=fac)
        m = metrics("a3", p, res)
        learned = False
        if NEW:
            entry = res["prun"]._ff.entry()  # noqa: SLF001
            learned = entry is not None and factors.update(entry, p["q0"])
        out.append({"shot": n + 1, "s_vlo": getattr(factors, "s_vlo", 1.0) if NEW else 1.0, "mae_all": m["mae_all"], "mae": m["mae"],
                    "err10": m["err10"], "learned": bool(learned), "never": m["never"],
                    "bias": None})
    return {"key": [x, slope_err], "shots": out}


LOW_CASES = [(x, 0.0) for x in (-0.25, -0.10, 0.0, 0.10, 0.25)] + [(0.0, -0.4), (0.0, 0.4)]


def run_low(out: str, shots: int = 10) -> None:
    with Pool() as pool:
        rows = pool.map(low_learn_one, [(x, se, shots) for x, se in LOW_CASES])
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "low-pressure learning rows ->", out)


def low_table(base_path: str, new_path: str, prev_path: str | None = None) -> None:
    base = {tuple(r["key"]): r for r in json.loads(Path(base_path).read_text())}
    prev = {tuple(r["key"]): r for r in json.loads(Path(prev_path).read_text())} if prev_path else {}
    new = json.loads(Path(new_path).read_text())
    print("| model error at 1.4 bar / slope err | 1.4.3: MAE whole phase / after band / last 10 s | c963dec (no learning below 4 bar), mean of 10 shots | new shot 1: s_vlo, MAE whole / after band / last 10 s "
          "| shot 3 | shot 5 | shot 10 | shots that learned (of 10) |")
    print("|---|---|---|---|---|---|---|---|")
    for r in new:
        k = tuple(r["key"])
        b = base[k]["shots"]
        bm = lambda key: _f(statistics.fmean(s[key] for s in b if s[key] is not None))  # noqa: E731
        cells = []
        for i in (0, 2, 4, 9):
            s = r["shots"][i]
            cells.append(f"{s['s_vlo']:.2f}, {_f(s['mae_all'])} / {_f(s['mae'])} / {_f(s['err10'])}{' L' if s['learned'] else ''}")
        label = f"{k[0]:+.0%}" if k[1] == 0 else f"slope {k[1]:+.0%}"
        pv = prev.get(k, {}).get("shots", [])
        pm = lambda key: _f(statistics.fmean(s[key] for s in pv if s[key] is not None)) if pv else "-"  # noqa: E731
        print(f"| {label} | {bm('mae_all')} / {bm('mae')} / {bm('err10')} | {pm('mae_all')} / {pm('mae')} / {pm('err10')} | " + " | ".join(cells)
              + f" | {sum(1 for s in r['shots'] if s['learned'])} |")


# Learning plants: a3 (3 g/s) must be deliverable, ``feasible(p, 3.0)``. The old "high" puck (R = 3.0) cannot (it
# needs about 9 bar, above the 8.5-bar band limit, and learned rarely or never). Low and medium puck with the
# affine pumps q0 8 / p0 15 and q0 10 / p0 12, and the concave Ulka curve; rows that are not feasible are dropped.
LEARN_PUMPS = ((8.0, 15.0, "affine"), (10.0, 12.0, "affine"), (8.0, 15.0, "ulka"), (10.0, 15.0, "ulka"))


def learn_jobs():
    jobs = []
    for se in (-0.4, 0.4):
        for puck in ("low", "medium"):
            for q0, p0, curve in LEARN_PUMPS:
                if feasible(dict(NOMINAL, puck=puck, q0=q0, p0=p0, curve=curve), 3.0):
                    jobs.append((se, puck, q0, p0, curve))
    return jobs


def run_learn(out: str) -> None:
    jobs = learn_jobs()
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


def _pk(rows):
    """Peak pressure over the phase's cap (or the pressure limit of case d), bar: mean (max) over the runs."""
    vals = [r["pk_over"] for r in rows if r.get("pk_over") is not None]
    return f"{statistics.fmean(vals):.2f} ({max(vals):.2f})" if vals else "-"


def compare(base_path: str, new_path: str) -> None:
    base = json.loads(Path(base_path).read_text())
    new = json.loads(Path(new_path).read_text())
    print("| case | n | feasible | time to band s (base / new) | never in band | overshoot g/s | "
          "MAE after band g/s | MAE last 10 s g/s | ripple (std %) | cap violation s | peak over cap bar, mean (max) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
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
            f"{_f(_m(b, 'viol'), 1)} / {_f(_m(n, 'viol'), 1)} | {_pk(b)} / {_pk(n)} |"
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
    print("| slope err | puck | pump | shots that learned (of 10) | shot 1 | shot 3 | shot 5 | shot 10 | "
          "MAE g/s, mean of shots in band (1-10) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        se, puck, q0, p0, curve = r["key"]
        cells = []
        for k in (0, 2, 4, 9):
            s = r["shots"][k]
            # "L": this shot learned (its journal sample was accepted)
            cells.append(f"s {s['s_lo']:.2f}/{s['s_hi']:.2f}/{s.get('s_vlo', 1.0):.2f}, MAE {_f(s['mae'])}{' L' if s['learned'] else ''}")
        n_learned = sum(1 for s in r["shots"] if s["learned"])
        maes = [s["mae"] for s in r["shots"] if s["mae"] is not None]
        print(f"| {se:+.0%} | {puck} | {curve} q0 {q0:g} p0 {p0:g} | {n_learned} | " + " | ".join(cells)
              + f" | {_f(statistics.fmean(maes) if maes else None)} |")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        run_all(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "default")
    elif cmd == "learn":
        run_learn(sys.argv[2])
    elif cmd == "low":
        run_low(sys.argv[2])
    elif cmd == "low-table":
        low_table(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == "compare":
        compare(sys.argv[2], sys.argv[3])
    elif cmd == "stress":
        run_stress(sys.argv[2])
    elif cmd == "stress-table":
        stress_table(sys.argv[2])
    elif cmd == "learn-table":
        learn_table(sys.argv[2])
