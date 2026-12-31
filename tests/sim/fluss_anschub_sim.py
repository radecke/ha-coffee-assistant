"""Drive-up of flow phases and the cap hand-over (1.7.0b1, decision 0094): before and after.

The plant is calibrated to three recorded brews (``calibrate``; ``BrewPlant``). The same file
(with ``pump_shim.cpp``) runs in the base tree (1.6.0b3) and in the new tree; ``compare`` joins
the result files.

    python3 tests/sim/fluss_anschub_sim.py calibrate <folder with brew_1.json, brew_2.json, brew_3.json>
    python3 tests/sim/fluss_anschub_sim.py run out.json [main|variants|cap ...]
    python3 tests/sim/fluss_anschub_sim.py compare base.json [old.json] new.json

The Home Assistant path runs ``ProfileRun``. The device path runs ``ProfileRun`` in device mode
and hands its setpoints to the firmware's own ``PumpController`` (pump_logic.h, built with
``pump_shim.cpp``; a C++ compiler is needed). The recorded brews are not part of the repository;
``calibrate`` reads them from a folder.

Sensor noise: ``quiet`` is the noise of the recorded sensor (local residual 0.009 bar; the three
brews show 0.008-0.010), ``noisy`` about 0.05 bar.
"""

from __future__ import annotations

import ctypes
import inspect
import itertools
import json
import math
from multiprocessing import Pool
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pressure_sim as ps  # noqa: E402
from throttle_sim import pf, sm, tm  # noqa: E402

import importlib  # noqa: E402

fm = importlib.import_module("coffee_pure.flow_model")
pmod = importlib.import_module("coffee_pure.pressure_model")

NEW = hasattr(fm, "FlowDrive")
PUMP_MIN = ps.PUMP_MIN
SLOPE = fm.FLOW_SLOPE_REL

# ------------------------------------------------------------------ plant
# Fitted to the three brews (see ``calibrate``): the compliance of line and headspace, the lag
# between the flow through the puck and the flow into the cup, and the scale delay. ``R`` (bar per
# g/s) of the recorded pucks: 0.23, 0.91 (falling with the water), 0.30.
FIT = {"compliance": 1.84, "tau": 1.5, "delay": 0.21}
HEADSPACE = 6.0  # g a dry puck takes before any pressure builds (first phase only)


class BrewPlant(ps.Machine):
    """Pump -> line pressure (compliance C) -> puck (resistance R) -> cup (first-order lag tau).

    While the pump is off the sensor keeps the pressure it had (the line is closed by the valve);
    the puck pressure behind it drains. The sensor shows the higher of the two."""

    def __init__(self, r: float, dead: float, seed: int, *, c: float, tau: float, delay: float,
                 q0: float, p0: float, decay: float = 0.0, headspace: float = 0.0,
                 noise: float = 0.01, ripple: float = 0.0) -> None:
        super().__init__(r, dead, seed, q0=q0, p0=p0, compliance=c, noise=noise, ripple=ripple,
                         scale_delay=delay, sensor_avg=0.2)
        self.tau = tau
        self.decay = decay
        self.headspace = headspace
        self.pk = 0.0  # puck pressure
        self.trap = 0.0
        self.pumped = 0.0
        self.qc = 0.0
        self._off = False

    def advance(self, to: float, dt: float = 0.005) -> None:
        while self.t < to - 1e-12:
            self.t += dt
            while self.pending and self.pending[0][0] <= self.t:
                self.u = self.pending.pop(0)[1]
            goal = 0.0 if self.u <= PUMP_MIN else (self.u - PUMP_MIN) / (100.0 - PUMP_MIN)
            self.drive += (goal - self.drive) * dt / self.pump_lag
            off = self.drive < 0.02
            if off and not self._off:
                self.trap = max(self.trap, self.pk)
            self._off = off
            q_in = 0.0 if off else self.drive * self.q0 * max(0.0, 1.0 - self.p / self.p0)
            r = self.r / (1.0 + self.decay * self.pumped)
            if self.headspace > 0.0:
                self.headspace -= q_in * dt
                qp = 0.0
            else:
                qp = self.pk / r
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


# ------------------------------------------------------------------ cases

PRE = {"name": "Pre", "duration": 8.0, "pump": {"target": "pressure", "pressure": 1.5}}
PAUSE = {"name": "Pause", "duration": 3.0, "pump": 0}
CASES = ("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n", "o", "p", "q")
CAP_CASE_NAMES = ("f", "g", "h", "m", "n", "o", "p", "q")  # also run with the noisy sensor
TITLES = {
    "a": "4 g/s after a 3-s pause", "b": "3 g/s after a 3-s pause", "c": "2 -> 4 g/s",
    "d": "4 g/s first phase, dry puck", "e": "4 g/s, 1-s transition", "f": "3 g/s, 2-bar cap",
    "g": "4 g/s, 2-bar cap, 2-s ramp", "h": "100 %, 2-bar cap, 1.5-s ramp",
    "i": "100 % for 2 s, then 3 g/s", "j": "100 % for 3 s, then 3 g/s",
    "k": "pause, 100 % for 2 s, then 4 g/s", "l": "built-in Allong\u00e9",
    "m": "4 g/s for 1 s, then 3 bar pressure", "n": "4 g/s then 3 g/s, both with a 2-bar cap",
    "o": "100 % twice, 2-bar cap then 2-bar", "p": "100 % twice, 3-bar cap then 3-bar",
    "q": "100 % twice, 3-bar cap then 2-bar (over the first)",
}


def _flow(q: float, d: float, ramp: float = 0.0, cap: float | None = None, name: str = "Flow") -> dict:
    pump = {"target": "flow", "flow": q}
    if cap is not None:
        pump["pressure"] = cap
    out = {"name": name, "duration": d, "pump": pump}
    if ramp:
        out["transition"] = {"type": "linear", "duration": ramp}
    return out


def _full(d: float) -> dict:
    return {"name": "Fill", "duration": d, "pump": 100}


def case_spec(name: str) -> dict:
    if name in ("a", "b"):
        q = 4.0 if name == "a" else 3.0
        return dict(phases=[PRE, PAUSE, _flow(q, 16.0)], phase=2, target=q)
    if name == "c":
        return dict(phases=[PRE, PAUSE, _flow(2.0, 9.0), _flow(4.0, 14.0, name="Up")], phase=3, target=4.0)
    if name == "d":
        return dict(phases=[_flow(4.0, 20.0)], phase=0, target=4.0, dry=True)
    if name == "e":
        return dict(phases=[PRE, PAUSE, _flow(4.0, 16.0, ramp=1.0)], phase=2, target=4.0)
    if name == "f":
        return dict(phases=[PRE, PAUSE, _flow(3.0, 16.0, cap=2.0)], phase=2, target=3.0, cap=2.0)
    if name == "g":
        return dict(phases=[PRE, PAUSE, _flow(4.0, 16.0, ramp=2.0, cap=2.0)], phase=2, target=4.0, cap=2.0)
    if name == "h":
        power = {"name": "Power", "duration": 16.0, "pump": {"target": "power", "power": 100, "pressure": 2.0},
                 "transition": {"type": "linear", "duration": 1.5}}
        return dict(phases=[PRE, PAUSE, power], phase=2, target=None, cap=2.0)
    if name in ("i", "j"):
        fill = 2.0 if name == "i" else 3.0
        return dict(phases=[_full(fill), _flow(3.0, 14.0)], phase=1, target=3.0, dry=True)
    if name == "k":
        return dict(phases=[PRE, PAUSE, _full(2.0), _flow(4.0, 12.0)], phase=3, target=4.0)
    if name == "l":
        return dict(builtin=pf.PROFILE_ALLONGE, seconds=34.0, phase=1, target=4.5, dry=True)
    if name == "m":
        press = {"name": "Press", "duration": 10.0, "pump": {"target": "pressure", "pressure": 3.0}}
        return dict(phases=[PRE, PAUSE, _flow(4.0, 1.0), press], phase=3, target=None, cap=3.0)
    if name == "n":
        return dict(phases=[PRE, PAUSE, _flow(4.0, 7.0, cap=2.0), _flow(3.0, 9.0, cap=2.0, name="Two")],
                    phase=3, target=3.0, cap=2.0)
    if name in TWO_CAPS:  # the second phase against the first cap
        one, two = TWO_CAPS[name]
        full = [{"name": n, "duration": d, "pump": {"target": "power", "power": 100, "pressure": c}}
                for n, d, c in (("One", 12.0, one), ("Two", 6.0, two))]
        return dict(phases=full, phase=1, target=None, cap=one)
    raise KeyError(name)


TWO_CAPS = {"o": (2.0, 2.0), "p": (3.0, 3.0), "q": (3.0, 2.0)}


PUCKS = {"low": 0.35, "mid": 0.9, "high": 2.0}
PUMPS = ((6.3, 15.4), (8.0, 15.0), (10.0, 12.0))
ERRORS = (-0.25, 0.0, 0.25)
LAGS = (1.0, 1.5, 1.71)  # s: total flow lag to the scale (cup lag + scale delay; 1.71 = calibrated)
SCALE_DELAY = FIT["delay"]
NOISE = {"quiet": 0.01, "noisy": 0.055}  # sd of one reading, bar
# Other machines (compliance mL/bar, total flow lag s): the constants of the drive must not fit
# the calibrated plant only.
VARIANTS = {
    "fit": (FIT["compliance"], 1.71), "stiff C0.6": (0.6, 1.71), "soft C4": (4.0, 1.71),
    "fast cup 0.6 s": (FIT["compliance"], 0.6), "slow cup 3 s": (FIT["compliance"], 3.0),
    "stiff + fast": (0.6, 0.6), "soft + slow": (4.0, 3.0),
}


def plants() -> list[dict]:
    out = []
    for i, (puck, pump, err, lag) in enumerate(itertools.product(PUCKS, PUMPS, ERRORS, LAGS)):
        out.append(dict(puck=puck, q0=pump[0], p0=pump[1], err=err, lag=lag,
                        dead=0.3 if i % 4 < 2 else 0.6, hz=4.5 if i % 3 else 10.0, seed=i))
    return out


# ------------------------------------------------------------------ the firmware's controller

ROOT = Path(__file__).resolve().parents[2]
HEADER = ROOT / "esphome" / "components" / "psm_pump" / "pump_logic.h"
SHIM_ENV = "FLUSS_PUMP_SHIM"
_lib = None


def build_shim() -> str:
    out = os.path.join(tempfile.mkdtemp(prefix="pump_shim"), "pump_shim.so")
    args = ["c++", "-std=c++17", "-O2", "-ffp-contract=off", "-shared", "-fPIC", "-o", out,
            str(Path(__file__).resolve().parent / "pump_shim.cpp")]
    if "set_flow_drive" in HEADER.read_text():
        args.append("-DHAS_DRIVE")
    if "set_flow_drive_water" in HEADER.read_text():
        args.append("-DHAS_DRIVE_WATER")
    subprocess.run(args, check=True)
    os.environ[SHIM_ENV] = out
    return out


def shim():
    global _lib
    if _lib is None:
        lib = ctypes.CDLL(os.environ.get(SHIM_ENV) or build_shim())
        lib.dev_new.restype, lib.dev_new.argtypes = ctypes.c_void_p, [ctypes.c_float]
        lib.dev_step.restype = ctypes.c_float
        lib.dev_step.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float]
        for name in ("dev_wanted", "dev_cap", "dev_target", "dev_target_flow", "dev_drive", "dev_drive_water"):
            if hasattr(lib, name):
                getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.c_float]
        for name in ("dev_mode", "dev_cap_free"):
            if hasattr(lib, name):
                getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.c_int]
        for name in ("dev_free", "dev_step_mark", "dev_drive_active", "dev_drive_reason"):
            if hasattr(lib, name):
                getattr(lib, name).argtypes = [ctypes.c_void_p]
        lib.dev_flow_param.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_float]
        _lib = lib
    return _lib


# ------------------------------------------------------------------ the device path

DEVICE_RATE_S = 0.01
DEVICE_LATENCY = 0.025
MODES = ("power", "pressure", "cap", "flow")
PARAM_ORDER = ("a", "b", "gamma", "f_m", "f", "level_lo", "level_hi", "level_vlo")
REASONS = {1: "filled", 2: "pressure", 3: "backstop", 4: "cap"}


class Device:
    """The pump device: the firmware's controller at 100 Hz, fed with the raw pressure. Home
    Assistant's writes (``write``, after the dead time) as ``ProfileControl`` / ``DeviceLink`` do
    them; the pump gets the level after 25 ms."""

    def __init__(self, noise: float, seed: int) -> None:
        self.lib = shim()
        self.dev = ctypes.c_void_p(self.lib.dev_new(9.0))
        self.noise = noise
        self.rng = random.Random(seed)
        self.queue: list[tuple[float, str, tuple]] = []
        self.sent: dict = {}
        self.mode = "power"
        self.level = 100.0
        self.last_u = None
        self.driving = False
        self.ends: list = []
        self.lib.dev_wanted(self.dev, 100.0)

    def send(self, t: float, key: str, value, *, press: bool = False) -> None:
        """A write of Home Assistant; a state (not ``press``) only when it changed."""
        if not press and self.sent.get(key) == value:
            return
        self.sent[key] = value
        self.queue.append((t, key, value))

    def _write(self, key: str, value) -> None:
        lib, dev = self.lib, self.dev
        if key == "mode":
            if lib.dev_mode(dev, MODES.index(value)):
                self.mode = value
        elif key == "wanted":
            lib.dev_wanted(dev, value)
        elif key == "cap":
            lib.dev_cap(dev, value)
        elif key == "target":
            lib.dev_target(dev, value)
        elif key == "target_flow":
            lib.dev_target_flow(dev, value)
        elif key == "step":
            lib.dev_step_mark(dev)
        elif key == "params":
            for i, name in enumerate(PARAM_ORDER):
                lib.dev_flow_param(dev, i, value[i])
        elif key == "cap_free":
            lib.dev_cap_free(dev, int(value))
        elif key == "drive_water":
            lib.dev_drive_water(dev, value)
        elif key == "drive":
            lib.dev_drive(dev, value)
        else:
            raise KeyError(key)

    def step(self, t: float, m) -> None:
        while self.queue and self.queue[0][0] <= t:
            _, key, value = self.queue.pop(0)
            self._write(key, value)
        raw = max(0.0, m.p + self.rng.gauss(0.0, self.noise))
        level = self.lib.dev_step(self.dev, DEVICE_RATE_S, raw)
        if NEW:
            active = bool(self.lib.dev_drive_active(self.dev))
            if self.driving and not active:
                self.ends.append((t, REASONS.get(self.lib.dev_drive_reason(self.dev), "cancelled")))
            self.driving = active
        u = float(min(100, max(0, math.floor(level + 0.5))))
        self.level = u
        if u != self.last_u:
            self.last_u = u
            m.pending.append((t + DEVICE_LATENCY, u))

    def home_assistant(self, t: float, dead: float, prun, new: float | None) -> None:
        """What ``ProfileControl`` writes after an update of ``prun``."""
        at = t + dead
        if new is not None:
            self.send(at, "wanted", new)
        setpoint = prun.device_setpoint()
        mode, target, cap = setpoint
        if mode == "pressure" and self.sent.get("mode") in (None, "power"):
            seed = prun.device_seed()
            if seed is not None:
                self.send(at, "wanted", seed)
        step = prun.take_device_step() if mode != "power" else False
        if mode == "flow":
            flow = prun.device_flow()
            if flow is None:
                return
            value, values = flow
            self.send(at, "params", tuple(round(values[k], 6) for k in PARAM_ORDER))
            self.send(at, "cap", cap or 0.0)
            self.send(at, "target_flow", round(value, 3))
            drive = prun.take_device_drive() if NEW else None
            if drive is not None:
                for key, v in drive_writes(drive):
                    self.send(at, key, v, press=True)
        elif mode == "pressure":
            self.send(at, "target", target)
        elif mode == "cap":
            if NEW:
                self.send(at, "cap_free", bool(prun.device_cap_free()))
            self.send(at, "cap", cap)
        self.send(at, "mode", mode)
        if step:
            self.send(at, "step", True, press=True)


def drive_writes(drive) -> list[tuple[str, float]]:
    """The numbers ``take_device_drive`` stands for: (start flow, water) since 1.7.0b1, a plain start
    flow before."""
    if not isinstance(drive, tuple):
        return [("drive", drive)]
    start_flow, water = drive
    return ([] if water is None else [("drive_water", water)]) + [("drive", start_flow)]


# ------------------------------------------------------------------ run


def simulate(case: str, p: dict, *, device: bool = False, noise: str = "quiet", variant: str | None = None,
             tau: float | None = None, bumps: bool = False) -> dict:
    spec = case_spec(case)
    compliance, lag = FIT["compliance"], p["lag"]
    if variant is not None:
        compliance, lag = VARIANTS[variant]
    m = BrewPlant(PUCKS[p["puck"]], p["dead"], 100 + p["seed"], c=compliance, tau=lag - SCALE_DELAY,
                  delay=SCALE_DELAY, q0=p["q0"], p0=p["p0"], headspace=HEADSPACE if spec.get("dry") else 0.0,
                  noise=NOISE[noise])
    if "builtin" in spec:
        profile = pf.builtin(spec["builtin"])
        seconds = spec["seconds"]
    else:
        profile = pf.parse_profile({"label": "Sim", "type": "pro", "phases": spec["phases"]}, pressure=True)
        seconds = sum(ph["duration"] for ph in spec["phases"])
    params = fm.FlowParams(a=p["q0"] * (1.0 + p["err"]), slope=SLOPE, gamma=1.0, f_m=PUMP_MIN, f=PUMP_MIN)
    kw: dict = {"flow_device": True, "device_mode": True} if device else {}
    if device and NEW:
        kw["device_drive"] = True
    if tau is not None:
        kw["drive_tau"] = tau
    model = tm.ThrottleModel()
    prun = pf.ProfileRun(
        profile, pump_min=PUMP_MIN, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=model, dose=18.0,
        pressure_enabled=True, max_pressure=9.0, fast_flow=True, model_min=PUMP_MIN, full_flow=p["q0"],
        flow_model=params, **kw,
    )
    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    fast, fast_filter = sm.FastFlowEstimator(), sm.SampleFilter(sm.FAST_FLOW_JUMP, sm.FAST_FLOW_JUMP_FLOW)
    rng = random.Random(p["seed"] + 1000)
    frame_lo, frame_hi = (0.18, 0.26) if p["hz"] < 6 else (0.08, 0.12)
    dev = Device(NOISE[noise], p["seed"] + 2000) if device else None
    last_scale = None
    last_p, last_p_t, last_cmd, dev_seen = None, 0.0, 100.0, None
    next_sensor = next_tick = next_dev = 0.0
    next_frame = rng.uniform(0.0, 0.3)
    rows: list = []
    curve: list = []  # [t, weight, flow] of the scale, as a stored brew has it
    bump = random.Random(p["seed"] + 3000)

    def feed(t, fresh, w=None, f=None):
        nonlocal last_cmd
        ws, fs = (w, f) if w is not None else (last_scale or (None, None))
        extra = {}
        power = last_cmd
        if dev is not None and dev_seen is not None:
            power = dev_seen
            extra["device_power"] = dev_seen
        new = prun.update(t, ws, fs, power, fresh, pressure=last_p, flow_fast=fast.flow, flow_span=fast.span,
                          flow_noise=fast.noise, pressure_age=t - last_p_t, **extra)
        if dev is not None:
            if new is not None:
                last_cmd = new
            dev.home_assistant(t, p["dead"], prun, new)
        elif new is not None:
            last_cmd = new
            m.command(t, new)

    t = 0.0
    while t < seconds:
        t = round(t + 0.005, 6)
        m.advance(t)
        if t >= next_sensor:
            next_sensor += 0.1
            last_p, last_p_t = m.sensor(), t
            if dev is not None and dev.last_u is not None:
                dev_seen = dev.level  # the sensor "Controller power"
            feed(t, False)
        if dev is not None and t >= next_dev - 1e-9:
            next_dev += DEVICE_RATE_S
            dev.step(t, m)
        if t >= next_tick:
            next_tick += ps.TICK
            feed(t, False)
        if t >= next_frame:
            next_frame = t + rng.uniform(frame_lo, frame_hi)
            w = m.scale()
            if bumps and bump.random() < 0.05:
                w = round(w + bump.choice((-1.0, 1.0)) * bump.uniform(0.3, 2.0), 1)  # pump vibration
            for ft, fw, shift in filt.feed(t, w):
                flow = est.feed(ft, fw, shift)
                last_scale = (fw, flow)
                curve.append([round(ft, 2), fw, flow])
                for xt, xw, xs in fast_filter.feed(t, fw):
                    fast.feed(xt, xw, xs or shift)
                feed(t, True, fw, flow)
        if abs(t / 0.05 - round(t / 0.05)) < 0.05:
            rows.append((round(t, 3), m.p, m.qc, m.u))
    prun.finish(t)
    return {"rows": rows, "prun": prun, "dev": dev, "model": model, "curve": curve, "seconds": seconds}


def metrics(case: str, res: dict) -> dict:
    spec = case_spec(case)
    prun = res["prun"]
    start = next((e[0] for e in prun.phases if e[1] == spec["phase"]), None)
    end = next((e[0] for e in prun.phases if e[1] > spec["phase"]), res["rows"][-1][0])
    seg = [r for r in res["rows"] if start is not None and start <= r[0] <= end]
    cap, target = spec.get("cap"), spec["target"]
    out: dict = {"start": start}
    if target is None:  # cases h, m: the pressure against the cap (m: the pressure target)
        out["t90"] = next((t - start for t, pr, _, _ in seg if pr >= 0.9 * cap), None)
        out["over"] = max(0.0, max(pr for _, pr, _, _ in seg) - cap)
        out["over_pct"] = 100.0 * out["over"] / cap
        out["mae"] = statistics.fmean(abs(pr - cap) for _, pr, _, _ in seg)
    else:
        out["t90"] = next((t - start for t, _, q, _ in seg if q >= 0.9 * target), None)
        out["over"] = max(0.0, max(q for _, _, q, _ in seg) - target)
        out["over_pct"] = 100.0 * out["over"] / target
        out["mae"] = statistics.fmean(abs(q - target) for _, _, q, _ in seg)
    out["pk"] = None if cap is None else max(pr for _, pr, _, _ in seg) - cap
    if res["dev"] is not None:
        out["ends"] = [reason for _, reason in res["dev"].ends]
    else:
        out["ends"] = [rec.get("reason") for rec in getattr(prun, "flow_drives", [])]
    return out


def one(job: dict) -> dict:
    p = job["plant"]
    m = metrics(job["case"], simulate(job["case"], p, device=job["device"], noise=job["noise"],
                                      variant=job.get("variant"), tau=job.get("tau")))
    m.update(job)
    return m


def main_jobs() -> list[dict]:
    return [
        dict(kind="main", case=c, idx=i, plant=p, device=dev, noise=noise)
        for c in CASES for noise in NOISE for i, p in enumerate(plants()) for dev in (False, True)
        if noise == "quiet" or c in CAP_CASE_NAMES
    ]


def learned_jobs() -> list[dict]:
    """The main cases again, each machine with the strength it has learned."""
    return [{**j, "kind": "learned", "learned": True} for j in main_jobs()]


VARIANT_CASES = ("a", "b", "c", "d")


def variant_jobs() -> list[dict]:
    base = [p for p in plants() if p["err"] == 0.0 and p["lag"] == 1.71]
    return [
        dict(kind="variant", case=c, idx=i, plant=p, device=dev, noise="quiet", variant=v, learned=learned)
        for v in VARIANTS for c in VARIANT_CASES for i, p in enumerate(base)
        for dev in (False, True) for learned in (False, True)
    ]


# ------------------------------------------------------------------ cap scenarios
# A cap that limits for the whole shot (``pressure_sim``: three pucks, gradual seal, 0.1 / 0.3 s
# command delay, three noise sequences): the worst case of a later take-over.

CAPS = (2.0, 3.0, 9.0)
CAP_KINDS = ("power 100 %", "flow 4 g/s")


def cap_one(job: dict) -> dict:
    puck, dead, seed, cap, kind = (job[k] for k in ("puck", "dead", "seed", "cap", "phase"))
    machine = dict(noise=NOISE[job["noise"]], ripple=0.0)
    if job["device"]:
        pressure = _cap_device(ps.PUCKS[puck], dead, seed, cap, kind, machine)
    else:
        pump = ({"target": "power", "power": 100, "pressure": cap} if kind == "power 100 %"
                else {"target": "flow", "flow": 4.0, "pressure": cap})
        res = ps.simulate(ps._profile({"pump": pump}), ps.PUCKS[puck], dead, seed,  # noqa: SLF001
                          seconds=ps.SHOT_SECONDS, machine=machine)
        pressure = [row[1] for row in res["rows"]]
    return {**job, "over": max(pressure) - cap, "end": statistics.fmean(pressure[-100:]) - cap}


def _cap_device(resistance, dead, seed, cap, kind, machine) -> list[float]:
    """The same phase on the device: mode cap at full power, or mode flow with a cap."""
    m = ps.Machine(resistance, dead, seed, seal=ps.SEAL, **machine)
    dev = Device(machine["noise"], seed + 2000)
    if NEW:
        dev._write("cap_free", True)  # noqa: SLF001
    dev._write("cap", cap)  # noqa: SLF001
    if kind == "power 100 %":
        dev._write("mode", "cap")  # noqa: SLF001
    else:
        params = fm.FlowParams(a=m.q0, slope=SLOPE, gamma=1.0, f_m=PUMP_MIN, f=PUMP_MIN)
        values = params.device_values()
        dev._write("params", [values[k] for k in PARAM_ORDER])  # noqa: SLF001
        dev._write("target_flow", 4.0)  # noqa: SLF001
        dev._write("mode", "flow")  # noqa: SLF001
    pressure = []
    for i in range(int(ps.SHOT_SECONDS / DEVICE_RATE_S)):
        t = (i + 1) * DEVICE_RATE_S
        dev.step(t, m)
        m.advance(t)
        if i % 5 == 0:
            pressure.append(m.p)
    return pressure


def cap_jobs() -> list[dict]:
    return [
        dict(kind="cap", puck=puck, dead=dead, seed=seed, cap=cap, phase=kind, device=device, noise=noise)
        for puck in ps.PUCKS for dead in (0.1, 0.3) for seed in (1, 2, 3) for cap in CAPS
        for kind in CAP_KINDS for device in (False, True) for noise in NOISE
    ]


LEARN_BREWS = 12


def learned_tau(key: tuple) -> float | None:
    """The drive strength a machine (plant, variant, path) has after LEARN_BREWS brews of
    ``LEARN_CASES``; None in a tree without learning."""
    index, variant, device = key
    if not hasattr(fm, "DriveStrength"):
        return None
    strength = fm.DriveStrength()
    cases = list(LEARN_CASES.values())
    for n in range(LEARN_BREWS):
        brew = one_brew(plants()[index], variant, cases[n % len(cases)], strength.tau, 900 + index * 20 + n, device)
        if brew["result"] is not None:
            strength.update(brew["result"])
    return round(strength.tau, 3)


def with_learned(pool, jobs: list[dict]) -> list[dict]:
    keys = sorted({(j["plant"]["seed"], j.get("variant"), j["device"]) for j in jobs if j["learned"]}, key=str)
    learned = dict(zip(keys, pool.map(learned_tau, keys, chunksize=1), strict=True))
    return [{**j, "tau": learned[(j["plant"]["seed"], j.get("variant"), j["device"])]} if j["learned"] else j
            for j in jobs]


def run_all(out: str, parts: list[str]) -> None:
    build_shim()
    parts = parts or ["main", "variants", "cap", "learn", "learned"]
    rows: list = []
    with Pool() as pool:
        if "main" in parts:
            rows += pool.map(one, main_jobs(), chunksize=2)
        if "learned" in parts:
            rows += pool.map(one, with_learned(pool, learned_jobs()), chunksize=2)
        if "variants" in parts:
            rows += pool.map(one, with_learned(pool, variant_jobs()), chunksize=2)
        if "cap" in parts:
            rows += pool.map(cap_one, cap_jobs(), chunksize=2)
        if "learn" in parts:
            rows += pool.map(learn_one, learn_jobs(), chunksize=1)
    Path(out).write_text(json.dumps(rows))
    print(len(rows), "runs ->", out)


# ------------------------------------------------------------------ learning
# Brews one after the other on one machine: each is simulated with the strength learned so far,
# then read the way a stored brew is (``flow_model.drive_result``) and learned.

LEARN_CASES = {
    "4 g/s, 16 s": [_flow(4.0, 16.0)],
    # the shape of the recorded profile: a short pull, then a slower flow
    "4 g/s for 3 s, then 2 g/s": [_flow(4.0, 3.0, name="Pull"), _flow(2.0, 10.0, name="Down")],
}


def learn_machines() -> dict:
    base = dict(puck="mid", q0=6.3, p0=15.4, err=0.0, lag=1.71, dead=0.3, hz=10.0)
    return {
        "calibrated": (base, None),
        "slow (soft line, slow cup)": (base, "soft + slow"),
        "fast cup": (base, "fast cup 0.6 s"),
        "stiff + fast": (base, "stiff + fast"),
        "calibrated, model 25 % low": ({**base, "err": -0.25}, None),
        "calibrated, model 25 % high": ({**base, "err": 0.25}, None),
        "calibrated, scale bumps": ({**base, "bumps": True}, None),
    }


def one_brew(plant: dict, variant: str | None, phases: list, tau: float | None, seed: int, device: bool,
             target: float = 4.0) -> dict:
    global case_spec
    original = case_spec
    spec = dict(phases=[PRE, PAUSE, *phases], phase=2, target=target)
    case_spec = lambda c: spec  # noqa: E731
    try:
        p = {**plant, "seed": seed}
        res = simulate("learn", p, device=device, variant=variant, tau=tau, bumps=plant.get("bumps", False))
        m = metrics("learn", res)
    finally:
        case_spec = original
    prun = res["prun"]
    record = {
        "controlled": True, "flow_drives": [dict(d) for d in getattr(prun, "flow_drives", [])],
        "phases": [list(x) for x in prun.phases], "flow_model": prun.flow_model_record(),
        "flow_phases": [dict(e) for e in prun.flow_phases],
    }
    result = None
    if hasattr(fm, "drive_result"):
        record["power"] = [list(x) for x in prun.trace]
        pressure = [[t, round(pr, 2)] for t, pr, _, _ in res["rows"][::2]]
        # 1.7.0b1 compared the flow with the target and needs no pressure
        extra = (pressure,) if "pressure" in inspect.signature(fm.drive_result).parameters else ()
        result = fm.drive_result(record, res["curve"], res["seconds"], *extra)
    # over the first 6 s of the phase, also past a short one: the cup is behind
    window = phases[0]["duration"] if phases[0]["duration"] >= 8.0 else 6.0  # a short phase: the cup is behind
    seg = [(t - m["start"], q) for t, _, q, _ in res["rows"] if m["start"] <= t <= m["start"] + window]
    t90 = next((t for t, q in seg if q >= 0.9 * target), None)
    over = 100.0 * max(0.0, max(q for _, q in seg) - target) / target
    return {"t90": t90, "over_pct": over, "result": result, "reason": [d.get("reason") for d in record["flow_drives"]]}


def sequence(job: dict) -> list[dict]:
    plant, variant = learn_machines()[job["machine"]]
    learns = hasattr(fm, "DriveStrength")
    strength = fm.DriveStrength() if learns else None
    out = []
    for n in range(job["brews"]):
        phases = LEARN_CASES[job["case"]]
        target = 4.0
        brew_plant = dict(plant)
        if job.get("change"):  # a coarser grind from brew 6, a finer one and 3 g/s from brew 11
            if 5 <= n < 10:
                brew_plant["puck"] = "low"
            elif n >= 10:
                brew_plant["puck"] = "high"
                phases = [{**x, "pump": {**x["pump"], "flow": min(3.0, x["pump"]["flow"])}} for x in phases]
                target = 3.0
        tau = strength.tau if learns else None
        brew = one_brew(brew_plant, variant, phases, tau, 500 + n + 40 * job["run"], job["device"], target)
        if learns and brew["result"] is not None:
            strength.update(brew["result"])
        out.append({**brew, "tau": tau})
    return out


def learn_jobs() -> list[dict]:
    jobs = [
        dict(machine=m, case=c, device=device, brews=15, run=run)
        for m in learn_machines() for c in LEARN_CASES for device in (False, True) for run in range(5)
    ]
    jobs += [
        dict(machine="calibrated", case=c, device=device, brews=15, run=run, change=True)
        for c in LEARN_CASES for device in (False, True) for run in range(5)
    ]
    return jobs


def learn_table(states) -> None:
    """Per machine: the strength (median of the 5 sequences), time to 90 % of the target (with how many
    of the 5 reach it) and overshoot (means) over the first flow phase (a short one: its first 6 s), at brews
    1, 2, 3, 5, 8, 10, 12 and 15."""
    shown = (0, 1, 2, 4, 7, 9, 11, 14)
    print("| machine | case | path | state | " + " | ".join(f"brew {i + 1}" for i in shown) + " |")
    print("|---|---|---|---|" + "---|" * len(shown))
    keys = []
    for _state, rows in states:
        for r in rows:
            key = (r["machine"] + (", grind and recipe change" if r.get("change") else ""), r["case"], r["device"])
            if key not in keys:
                keys.append(key)
    for machine, case, device in keys:
        for state, rows in states:
            seqs = [r["brews_out"] for r in rows if (r["machine"] + (", grind and recipe change" if r.get("change")
                    else ""), r["case"], r["device"]) == (machine, case, device)]
            if not seqs:
                continue
            cells = []
            for i in shown:
                taus = [s[i]["tau"] for s in seqs if s[i]["tau"] is not None]
                t90 = _mean([s[i]["t90"] for s in seqs])
                reach = sum(s[i]["t90"] is not None for s in seqs)
                over = _mean([s[i]["over_pct"] for s in seqs])
                tau = f"{statistics.median(taus):.2f}: " if taus else ""
                cells.append(f"{tau}{_f(t90, 1)} s ({reach}), {_f(over, 0)} %")
            print(f"| {machine} | {case} | {'device' if device else 'HA'} | {state} | " + " | ".join(cells) + " |")


def learn_one(job: dict) -> dict:
    return {**job, "kind": "learn", "brews_out": sequence(job)}


# ------------------------------------------------------------------ tables


def _f(v, nd=2):
    return "-" if v is None else f"{v:.{nd}f}"


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return statistics.fmean(vals) if vals else None


def _max(vals):
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def _reasons(rows):
    count: dict = {}
    for r in rows:
        for reason in r["ends"] or ["no drive"]:
            count[reason] = count.get(reason, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(count.items(), key=lambda kv: -kv[1]))


def table(states: list[tuple[str, list]], cases=CASES, select=lambda r: True) -> None:
    """``states[0]`` is the base: the paired time to 90 % is over the runs that reach it in the base
    and in the state of the row."""
    print("| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean "
          "| overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for case in cases:
        for device in (False, True):
            base: dict = {}
            for state, rows in states:
                rs = [r for r in rows if r["case"] == case and r["device"] == device and select(r)]
                if not rs:
                    continue
                key = {r["idx"]: r["t90"] for r in rs}
                if not base:
                    base = key
                both = [(base[i], key[i]) for i in key if base.get(i) is not None and key[i] is not None]
                paired = f"{_f(_mean([a for a, _ in both]))} -> {_f(_mean([b for _, b in both]))} ({len(both)})"
                reached = [r["t90"] for r in rs if r["t90"] is not None]
                pk = "-" if rs[0]["pk"] is None else (
                    f"{_f(_mean([r['pk'] for r in rs]))}, {_f(_mean([max(0.0, r['pk']) for r in rs]))}, "
                    f"{_f(_max([r['pk'] for r in rs]))}")
                print(f"| {case} {TITLES[case]} | {'device' if device else 'HA'} | {state} | {len(rs)} "
                      f"| {len(reached)} | {_f(_mean(reached))} | {paired} "
                      f"| {_f(_mean([r['over'] for r in rs]))} / {_f(_mean([r['over_pct'] for r in rs]), 1)} % "
                      f"| {_f(_max([r['over'] for r in rs]))} / {_f(_max([r['over_pct'] for r in rs]), 0)} % "
                      f"| {_f(_mean([r['mae'] for r in rs]))} | {pk} | {_reasons(rs)} |")


def cap_table(states, noise: str) -> None:
    print("| phase | cap bar | path | state | runs | max over cap bar, mean (worst) | last 5 s against the cap, mean |")
    print("|---|---|---|---|---|---|---|")
    for kind, cap, device in itertools.product(CAP_KINDS, CAPS, (False, True)):
        for state, rows in states:
            rs = [r for r in rows if r["phase"] == kind and r["cap"] == cap and r["device"] == device
                  and r["noise"] == noise]
            if not rs:
                continue
            print(f"| {kind} | {cap:g} | {'device' if device else 'HA'} | {state} | {len(rs)} "
                  f"| {_f(_mean([r['over'] for r in rs]))} ({_f(_max([r['over'] for r in rs]))}) "
                  f"| {_f(_mean([r['end'] for r in rs]))} |")


def variant_table(states) -> None:
    print("| machine | case | path | strength learned | " + " | ".join(
        f"{s}: overshoot mean / worst %, t90 s (reach)" for s, _ in states) + " |")
    print("|---|---|---|---|" + "---|" * len(states))
    for v, case, device, learned in itertools.product(VARIANTS, VARIANT_CASES, (False, True), (False, True)):
        cells = []
        for _state, rows in states:
            rs = [r for r in rows if r["variant"] == v and r["case"] == case and r["device"] == device
                  and r["learned"] == learned]
            if not rs:
                cells.append("-")
                continue
            reached = [r["t90"] for r in rs if r["t90"] is not None]
            cells.append(f"{_f(_mean([r['over_pct'] for r in rs]), 1)} / {_f(_max([r['over_pct'] for r in rs]), 0)}, "
                         f"{_f(_mean(reached))} ({len(reached)}/{len(rs)})")
        if any(c != "-" for c in cells):
            print(f"| {v} | {case} | {'device' if device else 'HA'} | {'yes' if learned else 'no'} | "
                  + " | ".join(cells) + " |")


def compare(paths: list[str]) -> None:
    labels = ["base", "new"] if len(paths) == 2 else ["base", "2023a60", "new"]
    all_rows = [json.loads(Path(x).read_text()) for x in paths]

    def states(kind, **match):
        return [(label, [r for r in rows if r["kind"] == kind and all(r.get(k) == v for k, v in match.items())])
                for label, rows in zip(labels, all_rows)]

    cap = states("cap")
    if cap[0][1]:
        for noise in NOISE:
            print(f"### A cap that limits the whole shot, {noise} sensor\n")
            cap_table(cap, noise)
            print()
    quiet = states("main", noise="quiet")
    if quiet[0][1]:
        print("### Cap cases, noisy sensor\n")
        table(states("main", noise="noisy"), CAP_CASE_NAMES)
        print("\n### All plants, quiet sensor\n")
        table(quiet)
        print("\n### Model error 0 %\n")
        table(quiet, select=lambda r: r["plant"]["err"] == 0.0)
        for puck in PUCKS:
            print(f"\n### Puck {puck} (R = {PUCKS[puck]} bar per g/s), model error 0 %\n")
            table(quiet, select=lambda r, puck=puck: r["plant"]["puck"] == puck and r["plant"]["err"] == 0.0)
    learn = states("learn")
    if learn[-1][1]:
        print("\n### Learning: brews one after the other\n")
        learn_table(learn)
    learned = states("learned", noise="quiet")
    if learned[-1][1]:
        mixed = [("base", quiet[0][1]), ("new cautious", quiet[-1][1]), ("new learned", learned[-1][1])]
        if len(learned) == 3:
            mixed.insert(1, ("2023a60", quiet[1][1]))
        print("\n### The learned strength: all plants, quiet sensor\n")
        table(mixed)
        print("\n### The learned strength: model error 0 %\n")
        table(mixed, select=lambda r: r["plant"]["err"] == 0.0)
        print("\n### Cap cases with the learned strength, noisy sensor\n")
        table([("base", states("main", noise="noisy")[0][1]), ("new learned", states("learned", noise="noisy")[-1][1])],
              CAP_CASE_NAMES)
        taus = [r["tau"] for r in learned[-1][1] if r["case"] == "a"]
        print(f"\nStrength learned over the {len(taus)} machine/path pairs: median {statistics.median(taus):.2f}, "
              f"{min(taus):.2f} to {max(taus):.2f} s (start 1.00).")
    var = states("variant")
    if var[0][1]:
        print("\n### Other machines (model error 0 %, 9 plants each)\n")
        variant_table(var)


# ------------------------------------------------------------------ calibration

Q_LAST = {1: 0.3, 2: 0.6, 3: 0.8}  # g/s: the scale flow at the start of the Pull phase
Q_REAL, P_REAL = 6.3, 15.4  # the recorded machine: flow at 100 % (learned level) and no-flow pressure
PUCKS_REAL = {1: (0.23, -0.007), 2: (0.91, 0.056), 3: (0.30, -0.002)}


def _load(folder: Path, n: int) -> dict:
    d = json.loads((folder / f"brew_{n}.json").read_text())
    c = d["curves"]["data"]
    start = next(ph[0] for ph in d["brew"]["throttle"]["phases"] if ph[2] == "Pull")
    return dict(n=n, start=start, pm=c["power_measured"], pr=c["pressure"], prof=c["profile"])


def _at(series, t):
    v = series[0][1]
    for ts, u in series:
        if ts <= t:
            v = u
        else:
            break
    return v


def _interp(series, t):
    prev = None
    for row in series:
        if row[0] >= t:
            if prev is None:
                return row[1]
            return prev[1] + (row[1] - prev[1]) * (t - prev[0]) / max(1e-9, row[0] - prev[0])
        prev = row
    return series[-1][1]


def replay(br: dict, seconds: float = 9.0, noise: float = 0.0) -> tuple[list, BrewPlant]:
    """The plant driven with the recorded pump power from the start of the Pull phase."""
    s = br["start"]
    r, decay = PUCKS_REAL[br["n"]]
    m = BrewPlant(r, 0.0, br["n"], c=FIT["compliance"], tau=FIT["tau"], delay=FIT["delay"], q0=Q_REAL,
                  p0=P_REAL, decay=decay, noise=noise, ripple=0.0)
    # state at the start: the puck carries the flow the scale showed, the closed line the recorded pressure
    m.pk = r * Q_LAST[br["n"]]
    m.trap = _interp(br["pr"], s)
    m.p = max(m.pk, m.trap)
    m.qc = Q_LAST[br["n"]]
    m._off = True  # noqa: SLF001
    w0 = _interp([(a, w) for a, w, _ in br["prof"]], s)
    m.volume = w0
    m.history = [(-10.0, w0 - 10.0 * Q_LAST[br["n"]]), (0.0, w0)]
    # plant time 0 = the phase start
    for t, u in br["pm"]:
        if t >= s:
            m.pending.append((t - s, u))
    series = []
    t = 0.0
    while t < seconds:
        t = round(t + 0.05, 6)
        m.advance(t)
        series.append((t, m.p, m.q, m.volume, m.sensor(), m.scale()))
    return series, m


def calibrate(folder: str) -> None:
    for n in (1, 2, 3):
        br = _load(Path(folder), n)
        s = br["start"]
        series, _ = replay(br)
        pressure = [abs(_interp(br["pr"], s + t) - p) for t, p, *_ in series]
        # weight and scale flow through the integration's own pipeline
        filt, est = sm.SampleFilter(), sm.FlowEstimator()
        flows, weights = [], []
        frames = [(a - s, w) for a, w, _ in br["prof"] if -4.0 <= a - s <= 9.0]
        rec_flow = [(a - s, f) for a, _, f in br["prof"] if -4.0 <= a - s <= 9.0]
        sim = []
        plant_w = dict((round(t, 2), w) for t, _, _, _, _, w in series)
        w0 = _interp([(a, w) for a, w, _ in br["prof"]], s)
        for t, w in frames:
            value = w if t <= 0 else round(plant_w.get(round(round(t / 0.05) * 0.05, 2), w0), 1)
            for ft, fw, shift in filt.feed(t + 10.0, value):
                sim.append((ft - 10.0, est.feed(ft, fw, shift), fw))
        for t, w in frames:
            if 0 < t:
                weights.append(abs(next((fw for st, _, fw in sim if st >= t - 1e-9), w) - w))
        for t, f, _ in sim:
            if t > 0:
                flows.append(abs(f - _interp(rec_flow, t)))
        first = lambda rows, level: next((round(t, 2) for t, f in rows if t > 0 and f >= level), None)  # noqa: E731
        print(f"brew {n}: pressure MAE {statistics.fmean(pressure):.3f} bar (max {max(pressure):.2f}), weight MAE "
              f"{statistics.fmean(weights):.2f} g, scale-flow MAE {statistics.fmean(flows):.2f} g/s")
        print("   time after the phase start to reach a scale flow (recorded / plant):",
              ", ".join(f"{lv} g/s {first(rec_flow, lv)} / {first([(t, f) for t, f, _ in sim], lv)}"
                        for lv in (2.0, 3.0, 4.0)))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "calibrate":
        calibrate(sys.argv[2])
    elif cmd == "run":
        run_all(sys.argv[2], sys.argv[3:])
    elif cmd == "compare":
        compare(sys.argv[2:])
