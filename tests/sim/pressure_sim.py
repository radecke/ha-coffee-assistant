"""Pressure control simulation (1.2.0a1): pressure phases, caps, flow limit.

A closed-loop model of the machine: pump power (the profile run's command,
applied after a dead time) -> pump drive (first-order lag, dead zone at the
pump minimum) -> pressure in the puck:

    Q_pump = Q0 * drive * (1 - P / P0)        (a vibration pump delivers less
                                               against more pressure)
    Q_puck = P / R                            (the puck's resistance, bar per mL/s)
    C dP/dt = Q_pump - Q_puck                 (compliance of the line and puck)

The cup's weight is the integral of Q_puck (1 mL = 1 g), the scale delivers it
like ``throttle_sim`` (delay, noise, rounding, 0.2-0.35 s frames, outlier
frames) into the integration's own filter and flow estimator. The pressure
sensor reports at 16 Hz with noise (0.05 bar) and pump vibration (0.25 bar,
aliased, so random per sample). ``ProfileRun`` is updated with every sensor
sample, every scale frame and every 0.25 s tick, as ``ProfileControl`` does.

1.3.1 (calibrated plant): the line and sensor numbers are fitted to recorder
data of the target machine (2026-12-12 14:12, 18:11, 21:21: the pump at 100 % into a
closed line; 2026-12-13 08:42: a capped shot), see ``decisions.md`` D9 of the run
and ``CALIBRATED`` below: compliance 0.57 mL/bar, pump lag 0.185 s, a pressure
reading that is the mean of the last 3 values 0.1 s apart (the device averages 3 values), pump
8 mL/s at 0 bar, 15 bar at no flow. The pucks (9 / 6 / 3.5 bar per mL/s: fine /
medium / coarse) and the dead time of the command (0.1-0.3 s; the fit of the
08:42 shot says 0.4-0.6 s through Home Assistant) are still assumptions.
``STIFF`` is the plant of 1.2.0 to 1.3.0 (compliance 0.25 mL/bar, lag 0.15 s,
no averaging): 20-30 bar/s at the start, about 3 times faster than the machine.

    python3 tests/sim/pressure_sim.py run out.json
    python3 tests/sim/pressure_sim.py capm out.json   # the multi-seed cap runs of the acceptance test
    python3 tests/sim/pressure_sim.py table out.json > tables.md
"""

from __future__ import annotations

import inspect
import json
from multiprocessing import Pool
import math
from pathlib import Path
import random
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from throttle_sim import pf, sm, tm  # noqa: E402

# 1.3.1: the plant fitted to the machine (module doc); ``STIFF``: the one before.
# ``SEAL``: the gradual seal of the puck of the 2026-12-13 08:42 shot (r0, Vs, k:
# resistance r0 / (1 - V / Vs) ** k up to the puck's own, V the pumped volume).
CALIBRATED = {"compliance": 0.57, "pump_lag": 0.185, "sensor_avg": 0.2}
STIFF = {"compliance": 0.25, "pump_lag": 0.15, "sensor_avg": 0.0}
SEAL = (0.013, 78.5, 1.85)
# Which puck the runs use when no ``fill`` is given: "seal" (the fitted gradual
# seal, up to the puck's resistance) or "instant" (the puck holds from the first
# mL: 1.2.0 to 1.3.0, a stress case the recorded shots do not show).
PUCK_MODEL = "seal"
# Length of the step runs (s): the fitted puck needs about 15 s of pumping to seal, the
# 14-30 s of 1.2.x ended before the pressure was steady.
SHOT_SECONDS = 45.0
PUCKS = {"fine": 9.0, "medium": 6.0, "coarse": 3.5}
DEAD_TIMES = (0.1, 0.2, 0.3)
TARGETS = (3.0, 6.0, 9.0)
SEEDS = (1, 2, 3)
PUMP_MIN = 10.0  # physical %, the pump delivers nothing at or below it
STEP = 1.0  # the pump entity's step (% of its maximum)
SENSOR_DT = 1.0 / 16.0  # s
BAND = 0.3  # bar, the settling band
TICK = 0.25
# Machine and sensor variants (review round 1, F4/F5): name -> ``simulate``
# keywords. ``c0.40``: compliance 0.40 mL/bar (a stiff line: below the 0.46-0.62
# the three closed-line shots fit singly, the fit as a whole 0.57; 1.2.0 had 0.08
# beside its 0.25), ``q11``: pump
# 11 mL/s at 0 bar, ``hz4`` / ``hz1``: the sensor reports at 4 / 1 Hz.
VARIANTS = {
    "c0.40": {"machine": {"compliance": 0.40}},
    "q11": {"machine": {"q0": 11.0}},
    "hz4": {"sensor_dt": 0.25},
    "hz1": {"sensor_dt": 1.0},
    "hz10": {"sensor_dt": 0.1},
}
FILLS = (5, 15, 30)
# 1.2.0a3: the sensor rates of the dry puck scenario (10 Hz, 5 Hz).
DRY_RATES = {"hz10": 0.1, "hz5": 0.2}


class Machine:
    """Pump, puck, scale and sensor; time in s since the relay."""

    def __init__(
        self, resistance: float, dead: float, seed: int, *, fill: float | None = None,
        erosion: float = 0.0, q0: float = 8.0, p0: float = 15.0, compliance: float = 0.57,
        pump_lag: float = 0.185, noise: float = 0.05, ripple: float = 0.25,
        scale_delay: float = 0.4, scale_noise: float = 0.08, sensor_avg: float = 0.2,
        seal: tuple[float, float, float] | None = None,
    ) -> None:
        self.r = resistance
        self.dead = dead
        self.rng = random.Random(seed)
        self.q0, self.p0, self.c = q0, p0, compliance
        self.pump_lag = pump_lag
        self.noise, self.ripple = noise, ripple
        self.scale_delay, self.scale_noise = scale_delay, scale_noise
        self.fill = fill  # mL until the puck holds back (None: from the start)
        # The reading is the mean of the pressure now, 0.5 x and 1 x ``sensor_avg`` ago
        # (the device: the mean of 3 values 0.1 s apart, ``sensor_avg`` 0.2).
        self.sensor_avg = sensor_avg
        self._ph: list[float] = []
        # A puck that seals gradually (fitted to the 2026-12-13 08:42 shot):
        # (r0, Vs, k): resistance r0 / (1 - V / Vs) ** k up to ``resistance``.
        self.seal = seal
        self.erosion = erosion  # share of the resistance lost per s
        self.p = 0.0
        self.drive = 0.0
        self.t = 0.0
        self.u = 0.0  # physical % at the pump (after the dead time)
        self.pending: list[tuple[float, float]] = []
        self.volume = 0.0
        self.history: list[tuple[float, float]] = [(0.0, 0.0)]
        self.q = 0.0

    def command(self, at: float, percent: float) -> None:
        self.pending.append((at + self.dead, percent))

    def advance(self, to: float, dt: float = 0.005) -> None:
        while self.t < to - 1e-12:
            self.t += dt
            while self.pending and self.pending[0][0] <= self.t:
                self.u = self.pending.pop(0)[1]
            goal = 0.0 if self.u <= PUMP_MIN else (self.u - PUMP_MIN) / (100.0 - PUMP_MIN)
            self.drive += (goal - self.drive) * dt / self.pump_lag
            q_in = self.q0 * self.drive * max(0.0, 1.0 - self.p / self.p0)
            r = self.r * max(0.2, 1.0 - self.erosion * self.t)
            if self.seal is not None:
                r0, vs, k = self.seal
                r = min(r, r0 / max(1e-3, 1.0 - min(self.volume / vs, 0.999)) ** k)
            elif self.fill is not None and self.volume < self.fill:
                r = 0.25  # water runs through a dry puck almost freely
            elif self.fill is not None:
                # The wet puck holds back within 1 s of the fill.
                r = 0.25 + (r - 0.25) * min(1.0, (self.volume - self.fill) / 1.0 + 0.02)
            self.q = max(0.0, self.p) / r
            self.volume += self.q * dt
            self.p = max(0.0, self.p + (q_in - self.q) * dt / self.c)
            # The cup gets only what runs through the wet puck (after the fill).
            self._ph.append(self.p)
            self.history.append((self.t, max(0.0, self.volume - (self.fill or 0.0))))

    def _p_ago(self, seconds: float) -> float:
        k = len(self._ph) - 1 - int(round(seconds / 0.005))
        return self._ph[k] if 0 <= k < len(self._ph) else (self._ph[0] if self._ph else 0.0)

    def sensor(self) -> float:
        if self.sensor_avg > 0.0 and self._ph:
            mean = (self.p + self._p_ago(0.5 * self.sensor_avg) + self._p_ago(self.sensor_avg)) / 3.0
        else:
            mean = self.p
        return mean + self.rng.gauss(0.0, self.noise) + self.ripple * math.sin(
            self.rng.uniform(0.0, 2 * math.pi)
        )

    def scale(self) -> float:
        seen = self.t - self.scale_delay
        w = next((hw for hs, hw in reversed(self.history) if hs <= seen), 0.0)
        return round(w + self.rng.gauss(0.0, self.scale_noise), 1)


# 1.2.0a3: the run takes the age of the reading; older code does not.
_AGE = "pressure_age" in inspect.signature(pf.ProfileRun.update).parameters


def _age(age: float) -> dict:
    return {"pressure_age": age} if _AGE else {}


def simulate(
    profile, resistance: float, dead: float, seed: int, *, seconds: float,
    fill: float | None = None, erosion: float = 0.0, dose: float | None = 18.0,
    lose_at: float | None = None, max_pressure: float = 9.0,
    sensor_dt: float = SENSOR_DT, machine: dict | None = None,
    model: object | None = None,
) -> dict:
    """One shot of ``profile``; the series of the true pressure and flow.
    ``sensor_dt``: the sensor's report interval; ``machine``: overrides of
    ``Machine`` (compliance, q0, ...)."""
    kw = dict(machine or {})
    if fill is None and PUCK_MODEL == "seal":
        kw.setdefault("seal", SEAL)
    m = Machine(resistance, dead, seed, fill=fill, erosion=erosion, **kw)
    grid = tm.PowerGrid(0.0, 100.0, STEP)
    model = model if model is not None else tm.ThrottleModel()
    prun = pf.ProfileRun(
        profile, pump_min=PUMP_MIN, grid=grid, model=model, dose=dose,
        pressure_enabled=True, max_pressure=max_pressure,
    )
    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    rng = random.Random(seed + 1000)
    last_scale: tuple[float, float] | None = None
    last_p: float | None = None
    last_p_t = 0.0  # when the sensor last reported (1.2.0a3: the run gets its age)
    last_cmd = 100.0
    next_sensor, next_tick, next_frame = 0.0, 0.0, rng.uniform(0.0, 0.3)
    rows: list[tuple[float, float, float, float, float]] = []  # t, P, Q, cmd, target
    flows: list[tuple[float, float]] = []

    def push(t: float, new: float | None) -> None:
        nonlocal last_cmd
        if new is not None:
            last_cmd = new
            m.command(t, new)

    def feed(t: float, fresh: bool) -> None:
        lost = lose_at is not None and t >= lose_at
        reading = None if lost else last_p
        w, f = (None, None) if last_scale is None else last_scale
        push(t, prun.update(t, w, f, last_cmd, fresh, pressure=reading, pressure_lost=lost,
                            **_age(t - last_p_t)))

    t = 0.0
    while t < seconds:
        t = round(t + 0.005, 6)
        m.advance(t)
        if t >= next_sensor:
            next_sensor += sensor_dt
            if not (lose_at is not None and t >= lose_at):
                last_p = m.sensor()
                last_p_t = t
            feed(t, False)
        if t >= next_tick:
            next_tick += TICK
            feed(t, False)
        if t >= next_frame:
            next_frame = t + rng.uniform(0.2, 0.35)
            w = m.scale()
            for ft, fw, shift in filt.feed(t, w):
                flow = est.feed(ft, fw, shift)
                last_scale = (fw, flow)
                flows.append((round(t, 2), flow))
                push(t, prun.update(t, fw, flow, last_cmd, True,
                                    pressure=None if (lose_at is not None and t >= lose_at) else last_p,
                                    pressure_lost=lose_at is not None and t >= lose_at,
                                    **_age(t - last_p_t)))
        if abs(t / 0.05 - round(t / 0.05)) < 0.05:
            target = prun._ptarget_now if prun.phase is not None else None  # noqa: SLF001
            rows.append((round(t, 3), m.p, m.q, last_cmd, target if target is not None else 0.0))
    prun.finish(t)
    return {"rows": rows, "flows": flows, "phases": prun.phases, "drop": prun.drop_t,
            "pressure_phases": prun.pressure_phases}


def _profile(phase: dict):
    phases = [{"name": "p", "duration": 120.0, **phase}]
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": phases}, pressure=True)


def step_metrics(rows, target: float, start: float = 0.0) -> dict:
    """Settling time, overshoot, steady-state error, oscillation of the true
    pressure towards ``target`` from ``start``."""
    series = [(t, p) for t, p, *_ in rows if t >= start]
    end = series[-1][0]
    over = max(p for _, p in series) - target
    settle = next(
        (t - start for i, (t, _) in enumerate(series)
         if all(abs(p2 - target) <= BAND for _, p2 in series[i:])),
        None,
    )
    last = [p for t, p in series if t >= end - 5.0]
    mean = statistics.fmean(last)
    swing = max(last) - min(last)
    # Sustained oscillation: the pressure keeps crossing its own mean with a
    # swing above 0.5 bar in the last 5 s (a fast limit cycle), or with a swing above
    # 1 bar and at least 2 crossings in the last 15 s, one cycle (a slow one: a 1 Hz sensor made the
    # cap swing 4-9 bar with a period of 6 s, which has 1-2 crossings in 5 s and was missed).
    crossings = sum(1 for a, b in zip(last, last[1:], strict=False) if (a - mean) * (b - mean) < 0)
    long = [p for t, p in series if t >= end - 15.0]
    long_mean = statistics.fmean(long)
    long_swing = max(long) - min(long)
    # Crossings of the long window count only past a margin of a quarter of its swing on each side
    # (a slow drift through the mean with some ripple is not an oscillation).
    margin = 0.25 * long_swing
    long_crossings, side = 0, 0
    for p in long:
        now = 1 if p > long_mean + margin else -1 if p < long_mean - margin else 0
        if now != 0 and side != 0 and now != side:
            long_crossings += 1
        if now != 0:
            side = now
    return {
        "over": over, "settle": settle, "sse": mean - target, "swing": swing, "swing15": long_swing,
        "osc": bool((swing > 0.5 and crossings >= 4) or (long_swing > 1.0 and long_crossings >= 2)),
    }


# ----------------------------------------------------------------- scenarios


def one_step(args):
    scenario, puck, dead, target, seed = args
    key = scenario
    r = PUCKS[puck]
    if scenario == "target":
        prof = _profile({"pump": {"target": "pressure", "pressure": target}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS)
        out = step_metrics(res["rows"], target)
    elif scenario == "cap":
        # A flow phase of 4 g/s (more than the puck lets through at 9 bar)
        # with a cap of 9 bar: the cap, not the flow, sets the pressure.
        prof = _profile({"pump": {"target": "flow", "flow": 4.0, "pressure": 9.0}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS)
        out = step_metrics(res["rows"], 9.0)
    elif scenario == "cap_power":
        prof = _profile({"pump": {"target": "power", "power": 100, "pressure": 9.0}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS)
        out = step_metrics(res["rows"], 9.0)
    elif scenario == "cap_idle":
        # Flow target the puck lets through below the cap: the cap must not act.
        prof = _profile({"pump": {"target": "flow", "flow": 0.8, "pressure": 9.0}})
        res = simulate(prof, r, dead, seed, seconds=40.0)
        out = {
            "max_p": max(p for _, p, *_ in res["rows"]),
            "p_end": statistics.fmean(p for t, p, *_ in res["rows"] if t >= 35.0),
            "q_end": statistics.fmean(q for t, _, q, *_ in res["rows"] if t >= 35.0),
        }
    elif scenario == "cap3_power":
        # The cap of the real shot (2026-12-13): power 100 %, cap 3 bar.
        prof = _profile({"pump": {"target": "power", "power": 100, "pressure": 3.0}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS)
        out = step_metrics(res["rows"], 3.0)
        out["reach"] = next((t for t, p, *_ in res["rows"] if p >= 2.7), None)
    elif scenario.startswith("cap_power_"):
        # Variants of the cap on a power phase at 100 % (review F5): a
        # stiffer line (compliance), a stronger pump, a slow sensor.
        prof = _profile({"pump": {"target": "power", "power": 100, "pressure": 9.0}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS, **VARIANTS[scenario[len("cap_power_"):]])
        out = step_metrics(res["rows"], 9.0)
    elif scenario.startswith("target_"):
        # The pressure step with a slow sensor (review F5/F6).
        prof = _profile({"pump": {"target": "pressure", "pressure": target}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS, **VARIANTS[scenario[len("target_"):]])
        out = step_metrics(res["rows"], target)
    elif scenario.split("_fill")[0] in ("classic", "lever"):
        # The built-in profiles with a dry puck that holds back after 5 mL
        # (``classic_fill15``: after 15 mL, review F4).
        fill = float(scenario.split("_fill")[1]) if "_fill" in scenario else 5.0
        scenario = scenario.split("_fill")[0]
        prof = pf.builtin(pf.PROFILE_CLASSIC_9 if scenario == "classic" else pf.PROFILE_LEVER_9_6)
        res = simulate(prof, r, dead, seed, seconds=40.0, fill=fill)
        rows = res["rows"]
        pre_end = next((p[0] for p in res["phases"] if p[1] == 1), None)
        pre = [p for t, p, *_ in rows if pre_end is not None and t <= pre_end]
        out = {"pre_end": pre_end, "pre_peak": max(pre) if pre else None}
        if scenario == "classic":
            after = [(t, p) for t, p, *_ in rows if pre_end is not None and t >= pre_end]
            out["peak"] = max(p for _, p in after) if after else None
            out["reach"] = next(
                (t - pre_end for i, (t, _) in enumerate(after)
                 if all(abs(p2 - 9.0) <= BAND for _, p2 in after[i:])), None)
        else:
            ramp = [(t, p, tg) for t, p, q, c, tg in rows
                    if pre_end is not None and t >= pre_end + 10.0 and t <= pre_end + 25.0]
            out["track"] = max((abs(p - tg) for _, p, tg in ramp), default=None)
            out["peak"] = max(p for t, p, q, c, tg in rows if pre_end is not None and t >= pre_end)
            tail = [p for t, p, *_ in rows if t >= 35.0]
            out["end"] = statistics.fmean(tail)
    elif scenario.startswith("drylearned_"):
        # The same, the second shot of a row on the same puck (1.2.0a3: the
        # first learns the machine's power-to-pressure map into the model).
        _, rate, fillname = scenario.split("_")
        fill = float(fillname[len("fill"):])
        prof = _profile({"pump": {"target": "pressure", "pressure": 9.0}})
        model = tm.ThrottleModel()
        for n in range(2):
            res = simulate(prof, r, dead, seed + 10 * n, seconds=30.0, fill=fill,
                           sensor_dt=DRY_RATES[rate], model=model)
        out = step_metrics(res["rows"], 9.0)
        hold = next((t for t, p, *_ in res["rows"] if p > 0.5), None)
        reach = next((t for t, p, *_ in res["rows"] if p >= 9.0 - BAND), None)
        out["rise"] = None if reach is None else reach - (hold or 0.0)
        out["reach"] = reach
        out["hold"] = hold
        out["source"] = res["pressure_phases"][0]["source"] if res["pressure_phases"] else None
    elif scenario.startswith("dry_"):
        # 1.2.0a3: a pressure phase of 9 bar on a dry puck that holds back
        # after ``fill`` mL (``dry_hz10_fill10``): rise time to 9 bar (first
        # time within BAND of it), overshoot, settling, steady error, with the
        # sensor at 10 / 5 Hz.
        _, rate, fillname = scenario.split("_")
        fill = float(fillname[len("fill"):])
        prof = _profile({"pump": {"target": "pressure", "pressure": 9.0}})
        res = simulate(prof, r, dead, seed, seconds=30.0, fill=fill, sensor_dt=DRY_RATES[rate])
        out = step_metrics(res["rows"], 9.0)
        hold = next((t for t, p, *_ in res["rows"] if p > 0.5), None)  # the puck holds back
        reach = next((t for t, p, *_ in res["rows"] if p >= 9.0 - BAND), None)
        out["rise"] = None if reach is None else reach - (hold or 0.0)
        out["reach"] = reach
        out["hold"] = hold
    elif scenario == "flow_limit":
        limit = 1.2
        prof = _profile({"pump": {"target": "pressure", "pressure": 9.0, "flow": limit}})
        res = simulate(prof, r, dead, seed, seconds=40.0)
        drop = res["drop"]
        late = [(t, q) for t, p, q, *_ in res["rows"] if drop is not None and t >= 25.0]
        peak = max([q for t, p, q, *_ in res["rows"] if drop is not None and t >= drop + 3.0] or [0.0])
        qs = [q for _, q in late]
        out = {
            "drop": drop, "peak_after": peak, "flow_end": statistics.fmean(qs) if qs else None,
            "flow_swing": (max(qs) - min(qs)) if qs else None,
            "p_end": statistics.fmean(p for t, p, *_ in res["rows"] if t >= 35.0),
        }
    elif scenario.startswith("capm"):
        # Cap on a power phase at 100 % over seeds and sensor rates (``CAPM_*``): "capm3_hz5" is
        # the 3 bar cap with a 5 Hz sensor.
        cap_text, rate_text = scenario[len("capm"):].split("_hz")
        cap = float(cap_text)
        prof = _profile({"pump": {"target": "power", "power": 100, "pressure": cap}})
        res = simulate(prof, r, dead, seed, seconds=SHOT_SECONDS, sensor_dt=1.0 / float(rate_text))
        out = step_metrics(res["rows"], cap)
        out["reach"] = next((t for t, p, *_ in res["rows"] if p >= 0.9 * cap), None)
    else:
        raise ValueError(scenario)
    return {"key": [key, puck, dead, target, seed], **out}


# The multi-seed cap runs of the acceptance test (review round 2, S2): power 100 %, cap 3 and 9 bar,
# sensor rates 5, 8 and 16 Hz (the machine's own is 5-8 Hz), every puck, dead times 0.1 / 0.3 / 0.5 s,
# seeds 1-5. 270 runs.
CAPM_CAPS = (3, 9)
CAPM_RATES = (5, 8, 16)
CAPM_DEADS = (0.1, 0.3, 0.5)
CAPM_SEEDS = (1, 2, 3, 4, 5)


def capm_jobs() -> list[tuple]:
    return [
        (f"capm{cap}_hz{rate}", puck, dead, 0.0, seed)
        for cap in CAPM_CAPS for rate in CAPM_RATES for puck in PUCKS
        for dead in CAPM_DEADS for seed in CAPM_SEEDS
    ]


def run_capm(out: str) -> None:
    """The ``capm`` runs as ``{"runs": {"scenario|puck|dead|target|seed": metrics}}`` (the format of
    ``tests/fixtures/pressure_base_134167f.json``; ``python3 pressure_sim.py capm out.json``)."""
    with Pool() as pool:
        rows = pool.map(one_step, capm_jobs())
    runs = {}
    for row in rows:
        key = row.pop("key")
        runs["|".join(str(x) for x in key)] = row
    Path(out).write_text(json.dumps({"runs": runs}, indent=1, sort_keys=True))


def run_all(out: str) -> None:
    jobs = []
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            for seed in SEEDS:
                for target in TARGETS:
                    jobs.append(("target", puck, dead, target, seed))
                for scenario in ("cap", "cap_power", "cap_idle", "flow_limit", "classic", "lever"):
                    jobs.append((scenario, puck, dead, 0.0, seed))
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            for seed in SEEDS:
                for fill in FILLS:
                    jobs.append((f"classic_fill{fill}", puck, dead, 0.0, seed))
                for name in VARIANTS:
                    jobs.append((f"cap_power_{name}", puck, dead, 0.0, seed))
                    for target in TARGETS:
                        jobs.append((f"target_{name}", puck, dead, target, seed))
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            for seed in SEEDS:
                for rate in DRY_RATES:
                    for fill in (5, 15):
                        jobs.append((f"dry_{rate}_fill{fill}", puck, dead, 0.0, seed))
                        jobs.append((f"drylearned_{rate}_fill{fill}", puck, dead, 0.0, seed))
    with Pool() as pool:
        rows = pool.map(one_step, jobs, chunksize=4)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "runs ->", out)


def _agg(rows, field, fn=statistics.fmean):
    vals = [r[field] for r in rows if r.get(field) is not None]
    return fn(vals) if vals else None


def _f(v, nd=2):
    return "-" if v is None else f"{v:.{nd}f}"


def table(path: str) -> None:
    rows = json.loads(Path(path).read_text())

    def pick(scenario, puck, dead, target=0.0):
        return [r for r in rows if r["key"][:4] == [scenario, puck, dead, target]]

    def step_table(title, scenario, targets):
        print(f"\n### {title}\n")
        print("| target bar | puck | dead s | settle s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |")
        print("|---|---|---|---|---|---|---|---|")
        for target in targets:
            label = f"{target:g}" if target else "cap 9"
            for puck in PUCKS:
                for dead in DEAD_TIMES:
                    rs = pick(scenario, puck, dead, target)
                    never = sum(1 for r in rs if r["settle"] is None)
                    settle = _agg(rs, "settle")
                    print(
                        f"| {label} | {puck} | {dead:g} | "
                        f"{_f(settle, 1)}{f' ({never}/{len(rs)} never)' if never else ''} | "
                        f"{_f(_agg(rs, 'over', max))} | {_f(_agg(rs, 'sse'))} | "
                        f"{_f(_agg(rs, 'swing', max))} | "
                        f"{'yes' if any(r['osc'] for r in rs) else 'no'} |"
                    )

    step_table("Pressure phase: step to the target (14 s, wet puck, from rest)", "target", TARGETS)
    step_table("Cap: flow phase 4 g/s with a cap of 9 bar (30 s)", "cap", (0.0,))
    step_table("Cap: power phase 100 % with a cap of 9 bar", "cap_power", (0.0,))
    print("\n### Cap that does not limit in the end: flow phase 0.8 g/s (needs 7.2 / 4.8 / 2.8 bar), cap 9 bar (40 s)\n")
    print("| puck | dead s | highest pressure bar (the start at 100 % is capped) | mean pressure 35-40 s | mean flow 35-40 s |")
    print("|---|---|---|---|---|")
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            rs = pick("cap_idle", puck, dead)
            print(
                f"| {puck} | {dead:g} | {_f(_agg(rs, 'max_p', max))} | "
                f"{_f(_agg(rs, 'p_end'))} | {_f(_agg(rs, 'q_end'))} |"
            )
    print("\n### Flow limit 1.2 g/s in a pressure phase of 9 bar (40 s)\n")
    print("| puck | dead s | first drop s | highest flow after drop+3 s | mean flow 25-40 s | flow swing 25-40 s | mean pressure at 35-40 s |")
    print("|---|---|---|---|---|---|---|")
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            rs = pick("flow_limit", puck, dead)
            print(
                f"| {puck} | {dead:g} | {_f(_agg(rs, 'drop'), 1)} | {_f(_agg(rs, 'peak_after'))} | "
                f"{_f(_agg(rs, 'flow_end'))} | {_f(_agg(rs, 'flow_swing'))} | {_f(_agg(rs, 'p_end'))} |"
            )


    print("\n### Built-in Classic 9 bar (dry puck: holds back after 5 mL; 40 s)\n")
    print("| puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | peak after bar (target 9) | 9 bar reached (+-0.3) s after the preinfusion |")
    print("|---|---|---|---|---|---|")
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            rs = pick("classic", puck, dead)
            print(
                f"| {puck} | {dead:g} | {_f(_agg(rs, 'pre_end'), 1)} | {_f(_agg(rs, 'pre_peak', max))} | "
                f"{_f(_agg(rs, 'peak', max))} | {_f(_agg(rs, 'reach'), 1)} |"
            )
    print("\n### Built-in Lever 9->6 bar (dry puck; 40 s)\n")
    print("| puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | highest pressure after bar (target 9) | largest gap to the ramp 10-25 s after bar | mean pressure 35-40 s (target 6) |")
    print("|---|---|---|---|---|---|---|")
    for puck in PUCKS:
        for dead in DEAD_TIMES:
            rs = pick("lever", puck, dead)
            print(
                f"| {puck} | {dead:g} | {_f(_agg(rs, 'pre_end'), 1)} | {_f(_agg(rs, 'pre_peak', max))} | "
                f"{_f(_agg(rs, 'peak', max))} | {_f(_agg(rs, 'track', max))} | {_f(_agg(rs, 'end'))} |"
            )

    print("\n### Dry puck: Classic 9 bar after a fill of 5 / 15 / 30 mL (40 s)\n")
    print("| fill mL | puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | peak after bar (target 9) | 9 bar reached s after |")
    print("|---|---|---|---|---|---|---|")
    for fill in FILLS:
        for puck in PUCKS:
            for dead in DEAD_TIMES:
                rs = pick(f"classic_fill{fill}", puck, dead)
                print(
                    f"| {fill} | {puck} | {dead:g} | {_f(_agg(rs, 'pre_end'), 1)} | {_f(_agg(rs, 'pre_peak', max))} | "
                    f"{_f(_agg(rs, 'peak', max))} | {_f(_agg(rs, 'reach'), 1)} |"
                )
    print("\n### Cap 9 bar on a power phase at 100 %, machine and sensor variants (20 s)\n")
    print("| variant | puck | dead s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |")
    print("|---|---|---|---|---|---|---|")
    for name in VARIANTS:
        for puck in PUCKS:
            for dead in DEAD_TIMES:
                rs = pick(f"cap_power_{name}", puck, dead)
                print(
                    f"| {name} | {puck} | {dead:g} | {_f(_agg(rs, 'over', max))} | {_f(_agg(rs, 'sse'))} | "
                    f"{_f(_agg(rs, 'swing', max))} | {'yes' if any(r['osc'] for r in rs) else 'no'} |"
                )
    print("\n### Dry puck: pressure phase 9 bar, rise time after the puck holds back (30 s)\n")
    print("| sensor | fill mL | puck | dead s | rise to 9 bar (-0.3) s | overshoot bar | settle s | swing last 5 s bar | oscillation |")
    print("|---|---|---|---|---|---|---|---|---|")
    for rate in DRY_RATES:
        for fill in (5, 15):
            for puck in PUCKS:
                for dead in DEAD_TIMES:
                    rs = pick(f"dry_{rate}_fill{fill}", puck, dead)
                    never = sum(1 for r in rs if r["rise"] is None)
                    print(
                        f"| {rate} | {fill} | {puck} | {dead:g} | "
                        f"{_f(_agg(rs, 'rise'), 2)}{f' ({never}/{len(rs)} never)' if never else ''} | "
                        f"{_f(_agg(rs, 'over', max))} | {_f(_agg(rs, 'settle'), 1)} | "
                        f"{_f(_agg(rs, 'swing', max))} | {'yes' if any(r['osc'] for r in rs) else 'no'} |"
                    )
    print("\n### Pressure step to the target with other sensor rates (14 s)\n")
    print("| rate | target bar | puck | dead s | settle s | overshoot bar | swing last 5 s bar | oscillation |")
    print("|---|---|---|---|---|---|---|---|")
    for name in ("hz10", "hz4", "hz1"):
        for target in TARGETS:
            for puck in PUCKS:
                for dead in DEAD_TIMES:
                    rs = pick(f"target_{name}", puck, dead, target)
                    never = sum(1 for r in rs if r["settle"] is None)
                    print(
                        f"| {name} | {target:g} | {puck} | {dead:g} | "
                        f"{_f(_agg(rs, 'settle'), 1)}{f' ({never}/{len(rs)} never)' if never else ''} | "
                        f"{_f(_agg(rs, 'over', max))} | {_f(_agg(rs, 'swing', max))} | "
                        f"{'yes' if any(r['osc'] for r in rs) else 'no'} |"
                    )


def dry_compare(old_path: str, new_path: str) -> None:
    """The dry puck scenarios of two runs side by side (old tree / new tree)."""
    old = json.loads(Path(old_path).read_text())
    new = json.loads(Path(new_path).read_text())

    def pick(rows, scenario, puck, dead):
        return [r for r in rows if r["key"][:3] == [scenario, puck, dead]]

    print("| sensor | shot | fill mL | puck | rise to 9 bar s old / new | overshoot bar old / new | settle s old / new |")
    print("|---|---|---|---|---|---|---|")
    for rate in DRY_RATES:
        for kind, label in (("dry", "first"), ("drylearned", "learned map")):
            for fill in (5, 15):
                for puck in PUCKS:
                    o = [r for d in DEAD_TIMES for r in pick(old, f"dry_{rate}_fill{fill}", puck, d)]
                    n = [r for d in DEAD_TIMES for r in pick(new, f"{kind}_{rate}_fill{fill}", puck, d)]
                    print(
                        f"| {rate} | {label} | {fill} | {puck} | {_f(_agg(o, 'rise'))} / {_f(_agg(n, 'rise'))} | "
                        f"{_f(_agg(o, 'over', max))} / {_f(_agg(n, 'over', max))} | "
                        f"{_f(_agg(o, 'settle'), 1)} / {_f(_agg(n, 'settle'), 1)} |"
                    )
    print()
    for rate in DRY_RATES:
        for kind, label in (("dry", "first"), ("drylearned", "learned map")):
            o = [r for r in old if r["key"][0].startswith(f"dry_{rate}")]
            n = [r for r in new if r["key"][0].startswith(f"{kind}_{rate}")]
            print(
                f"{rate} {label}: rise {_f(_agg(o, 'rise'))} -> {_f(_agg(n, 'rise'))} s, "
                f"overshoot (max) {_f(_agg(o, 'over', max))} -> {_f(_agg(n, 'over', max))} bar, "
                f"overshoot (mean) {_f(_agg(o, 'over'))} -> {_f(_agg(n, 'over'))} bar"
            )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_all(sys.argv[2])
    elif sys.argv[1] == "capm":
        run_capm(sys.argv[2])
    elif sys.argv[1] == "dry":
        dry_compare(sys.argv[2], sys.argv[3])
    else:
        table(sys.argv[2])
