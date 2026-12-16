"""Saturating look-ahead after a marked step up (1.4.0b5): simulation table, base against new.

Cases (the repo's plant, ``pressure_sim.Machine``: 16 Hz sensor with noise and ripple, scale into the
run's own filter, command dead time 0.1 / 0.2 / 0.3 s):

    (a)  Lever 9->6 after a 3 bar preinfusion and a 2 s bloom at 0 %; the step comes at about 2.9 bar
         on a wet puck. The plant is calibrated to the brew of 2026-12-16 07:22 (``PlantNL``): pump
         8 mL/s at 0 bar, 15 bar at no flow, a puck that lets through ``Q = A x P^K`` (K 2.9, A so that
         the pressure at 100 % settles at the plant limit, about 8 bar under flow).
    (a2) as (a), without the bloom, the pressure at the step about 3.7 bar (the brew of 2026-12-15).
    (d)  step 2 -> 6 bar, wet puck (linear plant, as in 1.4.0b4).
    (h)  step to 9 bar, maximum pressure 9, plant dead-head 9.2.
    (i1) maximum pressure 8 (set too low), plant limit 10.
    (i2) maximum pressure 12 (set too high), plant limit 9.2.
    (b)(c)(e)(f)(g)  as in 1.4.0b4 (``druckphase_anlauf_sim.py``): they must be identical to the base.

Every case runs 27 times (3 pucks or plant limits x 3 dead times x 3 noise seeds). Columns: time to
100 % power, time to 90 % of the goal, overshoot (bar above the goal), steady error (mean of the last 3 s
of the window against the goal), minimum power from the first 100 % to the 90 % point. The goal is
min(target, plant limit): the pressure the plant can reach. Times are from the start of the phase looked
at. ``hash`` identifies the true pressure and the commands of a whole shot: equal hashes, identical run.

    python3 tests/sim/sprung_annaeherung_sim.py run out.json       # in a tree (base or new)
    python3 tests/sim/sprung_annaeherung_sim.py table base.json new.json
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import druckphase_anlauf_sim as old  # noqa: E402
import pressure_sim as ps  # noqa: E402
from throttle_sim import pf  # noqa: E402

DEADS = (0.1, 0.2, 0.3)
SEEDS = (1, 2, 3)
K = 2.9  # exponent of the puck: Q = A x P^K (fitted: 3 bar holds at 12 % power, 8 bar at 100 %)


class PlantNL(ps.Machine):
    """``Machine`` with a puck that lets through ``Q = A x P^K`` (low flow at low pressure)."""

    def __init__(self, *args, a: float = 0.01, k: float = K, opv: float | None = None, kv: float = 6.0,
                 **kw) -> None:
        self._a, self._k = a, k
        self.opv, self.kv = opv, kv  # overpressure valve: opens above ``opv`` bar (mL/s per bar over it)
        super().__init__(*args, **kw)

    @property
    def r(self) -> float:  # the resistance P / Q at the pressure now
        p = max(self.p, 1e-3)
        return p ** (1.0 - self._k) / self._a

    @r.setter
    def r(self, value: float) -> None:  # the base class sets it; the puck's law replaces it
        pass

    def advance(self, to: float, dt: float = 0.005) -> None:
        """``Machine.advance`` with an overpressure valve: it drains ``kv x (P - opv)`` mL/s above ``opv``
        (the cup does not get it). Without ``opv`` the base's own step."""
        if self.opv is None:
            super().advance(to, dt)
            return
        while self.t < to - 1e-12:
            self.t += dt
            while self.pending and self.pending[0][0] <= self.t:
                self.u = self.pending.pop(0)[1]
            goal = 0.0 if self.u <= ps.PUMP_MIN else (self.u - ps.PUMP_MIN) / (100.0 - ps.PUMP_MIN)
            self.drive += (goal - self.drive) * dt / self.pump_lag
            q_in = self.q0 * self.drive * max(0.0, 1.0 - self.p / self.p0)
            r = self.r
            if self.fill is not None and self.volume < self.fill:
                r = 0.25
            elif self.fill is not None:
                r = 0.25 + (r - 0.25) * min(1.0, (self.volume - self.fill) / 1.0 + 0.02)
            self.q = max(0.0, self.p) / r
            self.volume += self.q * dt
            bypass = self.kv * max(0.0, self.p - self.opv)
            self.p = max(0.0, self.p + (q_in - self.q - bypass) * dt / self.c)
            self._ph.append(self.p)
            self.history.append((self.t, max(0.0, self.volume - (self.fill or 0.0))))


def plant(limit: float, opv: float | None = None, q0: float = 8.0, k: float = K) -> dict:
    """Machine overrides: the pressure ``limit`` the puck and the pump (15 bar at no flow) settle at under
    flow at 100 % power; ``opv``: the overpressure valve (the dead-head pressure of the machine, bar)."""
    a = q0 * (1.0 - limit / 15.0) / limit ** k
    return {"q0": q0, "a": a, "k": k, "opv": opv}


_BASE_MACHINE = ps.Machine


def _prof(phases: list[dict]):
    return pf.parse_profile({"label": "Sim", "type": "pro", "phases": phases}, pressure=True)


def _p(pressure, duration, **extra):
    return {"name": "p", "duration": duration, "pump": {"target": "pressure", "pressure": pressure}, **extra}


_BLOOM = {"name": "bloom", "duration": 2, "pump": {"target": "power", "power": 0}}

# case -> (profile, shot s, index of the phase looked at, target, plant limit (None: = target), window s,
#          max_pressure option, plant variants (puck limit, valve) of the 3 variants, fill mL)
NEW_CASES = {
    "a": (_prof([_p(3, 12), _BLOOM, _p(9, 8), _p(6, 120, transition={"type": "linear", "duration": 15})]),
          30.0, 2, 9.0, 8.0, 8.0, 9.0, ((7.6, None), (8.0, None), (8.4, None)), 1.5),
    "a2": (_prof([_p(3.7, 12), _p(9, 8), _p(6, 120, transition={"type": "linear", "duration": 15})]),
           30.0, 1, 9.0, 8.0, 8.0, 9.0, ((7.6, None), (8.0, None), (8.4, None)), 1.5),
    "h": (_prof([_p(3, 12), _p(9, 20)]), 36.0, 1, 9.0, 9.2, 20.0, 9.0,
          ((9.8, 9.2), (10.0, 9.2), (10.2, 9.2)), 1.5),
    "i1": (_prof([_p(3, 12), _p(9, 20)]), 36.0, 1, 9.0, 10.0, 20.0, 8.0,
           ((10.6, 10.0), (10.8, 10.0), (11.0, 10.0)), 1.5),
    "i2": (_prof([_p(3, 12), _p(9, 20)]), 36.0, 1, 9.0, 9.0, 20.0, 12.0,
           ((9.6, 9.0), (9.8, 9.0), (10.0, 9.0)), 1.5),
}
# The linear plant of 1.4.0b4 for case (d) (and the cases (b)(c)(e)(f)(g) of the old table).
OLD_CASES = ("b", "c", "d", "e", "f", "g5", "g2", "g1")  # the plant of 1.4.0b4 (no minimum power column)


def _metrics(res: dict, t0: float, window: float, goal: float) -> dict:
    rows = [r for r in res["rows"] if t0 <= r[0] <= t0 + window]
    t100 = next((t - t0 for t, _, _, cmd, _ in rows if cmd >= 99.5), None)
    t90 = next((t - t0 for t, p, *_ in rows if p >= 0.9 * goal), None)
    over = max(p for _, p, *_ in rows) - goal
    tail = [p for t, p, *_ in rows if t >= rows[-1][0] - 3.0]
    minp = None
    if t100 is not None and t90 is not None and t90 >= t100:
        seg = [cmd for t, _, _, cmd, _ in rows if t0 + t100 <= t <= t0 + t90 + 1e-9]
        minp = min(seg) if seg else None
    blob = json.dumps([[r[0], round(r[1], 6), round(r[3], 6)] for r in res["rows"]]).encode()
    return {"t100": t100, "t90": t90, "over": round(over, 3), "sse": round(statistics.fmean(tail) - goal, 3),
            "minp": None if minp is None else round(minp, 1), "hash": hashlib.sha1(blob).hexdigest()[:12],
            "t0": t0}


def one_new(case: str, variant: int, dead: float, seed: int) -> dict:
    prof, seconds, idx, target, _limit, window, pmax, variants, fill = NEW_CASES[case]
    limit, opv = variants[variant]
    goal = min(target, opv if opv is not None else limit)
    ps.Machine = PlantNL  # type: ignore[misc]
    try:
        res = ps.simulate(prof, 1.0, dead, seed, seconds=seconds, fill=fill, max_pressure=pmax,
                          machine=plant(limit, opv))
    finally:
        ps.Machine = _BASE_MACHINE  # type: ignore[misc]
    t0 = next((p[0] for p in res["phases"] if p[1] == idx), 0.0)
    out = _metrics(res, t0, window, goal)
    # Calibration columns (case a): seconds from the step to 6.3 / 7.0 bar, the peak.
    rows = [r for r in res["rows"] if r[0] >= t0]
    out["t63"] = next((t - t0 for t, p, *_ in rows if p >= 6.3), None)
    out["t70"] = next((t - t0 for t, p, *_ in rows if p >= 7.0), None)
    out["pmax"] = round(max(r[1] for r in rows if r[0] <= t0 + window), 3)
    out["p0"] = round(next((p for t, p, *_ in res["rows"] if t >= t0), 0.0), 2)
    return out


def one_old(case: str, puck: str, dead: float, seed: int) -> dict:
    out = old.one(case, puck, dead, seed)
    out["minp"] = None
    return out


def run(out_file: str) -> None:
    data: dict[str, dict] = {}
    for case in NEW_CASES:
        for variant in range(3):
            for dead in DEADS:
                for seed in SEEDS:
                    data[f"{case}|{variant}|{dead}|{seed}"] = one_new(case, variant, dead, seed)
    for case in old.CASES:
        if case == "a":  # the old case (a) is replaced by the cases (a) and (a2) above
            continue
        for puck in old.PUCKS:
            for dead in DEADS:
                for seed in SEEDS:
                    data[f"{case}|{puck}|{dead}|{seed}"] = one_old(case, puck, dead, seed)
    Path(out_file).write_text(json.dumps(data, indent=1))


def _m(vals, nd=2):
    v = [x for x in vals if x is not None]
    return "-" if not v else (f"{statistics.fmean(v):.{nd}f}" + ("" if len(v) == len(vals) else f" ({len(v)}/{len(vals)})"))


def _mx(vals):
    v = [x for x in vals if x is not None]
    return "-" if not v else f"{max(v):.2f}"


def _mn(vals):
    v = [x for x in vals if x is not None]
    return "-" if not v else f"{min(v):.0f}"


def table(base_f: str, new_f: str) -> None:
    base, new = json.loads(Path(base_f).read_text()), json.loads(Path(new_f).read_text())
    order = ["a", "a2", "d", "h", "i1", "i2", "b", "c", "e", "f", "g5", "g2", "g1"]
    print("| case | state | runs | time to 100 % (s) | time to 90 % of goal (s) | overshoot mean / max (bar) | "
          "steady error (bar) | min power 100 % to 90 % (%) mean / min | identical runs |")
    print("|---|---|---|---|---|---|---|---|---|")
    for case in order:
        keys = [k for k in new if k.split("|")[0] == case]
        same = sum(1 for k in keys if base[k]["hash"] == new[k]["hash"])
        for name, d in (("base", base), ("new", new)):
            ms = [d[k] for k in keys]
            minp = [m.get("minp") for m in ms]
            print(f"| {case} | {name} | {len(ms)} | {_m([m['t100'] for m in ms])} | {_m([m['t90'] for m in ms])} | "
                  f"{_m([m['over'] for m in ms])} / {_mx([m['over'] for m in ms])} | {_m([m['sse'] for m in ms])} | "
                  f"{'-' if case in OLD_CASES else _m(minp, 0) + ' / ' + _mn(minp)} | "
                  f"{same} of {len(keys)} |" if name == "new" else
                  f"| {case} | {name} | {len(ms)} | {_m([m['t100'] for m in ms])} | {_m([m['t90'] for m in ms])} | "
                  f"{_m([m['over'] for m in ms])} / {_mx([m['over'] for m in ms])} | {_m([m['sse'] for m in ms])} | "
                  f"{'-' if case in OLD_CASES else _m(minp, 0) + ' / ' + _mn(minp)} | |")
    print()
    print("Case (a) against the brew of 2026-12-16 07:22 (seconds from the start of the peak phase):")
    print("| | to 6.3 bar | to 7.0 bar | peak (bar) | pressure at the step (bar) | min power (%) |")
    print("|---|---|---|---|---|---|")
    print("| recorded, 1.4.0b4 | 1.3 | 1.65 | 8.03 | 2.8 | 57 |")
    for name, d in (("sim base", base), ("sim new", new)):
        ms = [v for k, v in d.items() if k.split("|")[0] == "a" and k.split("|")[1] == "1"]
        print(f"| {name} (mean of {len(ms)}) | {_m([m['t63'] for m in ms])} | {_m([m['t70'] for m in ms])} | "
              f"{_m([m['pmax'] for m in ms])} | {_m([m['p0'] for m in ms])} | {_m([m['minp'] for m in ms], 0)} |")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        table(sys.argv[2], sys.argv[3])
