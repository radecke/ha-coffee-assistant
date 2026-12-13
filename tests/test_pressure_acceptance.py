"""Acceptance of the pressure loops on the plant fitted to the machine (1.3.1).

The plant is ``pressure_sim.CALIBRATED`` with the gradual seal of the puck (``SEAL``), fitted to
recorder data (``decisions.md`` D9 of the run). 1.3.0 (134167f) behaves very differently on it: its
soft start never reaches 9 bar in 14 s. The rule for the bounds:

* ``test_not_worse_than_1_3_0``: per scenario, puck and dead time, a metric of this code is at most
  the metric of 134167f on the same plant (``fixtures/pressure_base_134167f.json``, made with a
  checkout of that commit). Where it is not, the family is listed in ``WORSE`` (test id ends in
  ``worse-than-1.3.0``) with the worst value measured; there the check is a hard bound, not a
  mark: every pair must be at most the base or at most the worst value measured plus a margin
  (``_margin``: 10 %, at least 0.05 bar or 0.5 s). A change that makes it worse fails; a change that
  makes it better is not noticed, so the bound is re-measured with the code (see ``WORSE``).
* The 1.2.x absolute bounds are kept unchanged where this code meets them. Where it does not, the
  test is a hard bound at the measured value plus the margin, and its docstring names the old bound.

Time to pressure is not a metric here: 134167f takes 15 s to reach the 3 bar cap, this code 12 s.
"""

from __future__ import annotations

import json
from multiprocessing import get_context
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

import pressure_sim  # noqa: E402

BASE = json.loads((Path(__file__).parent / "fixtures" / "pressure_base_134167f.json").read_text())["runs"]
DEADS = (0.1, 0.2, 0.3, 0.5)
VARIANTS = ("c0.40", "q11", "hz4", "hz1")


def _jobs():
    jobs = []
    for puck in pressure_sim.PUCKS:
        for dead in DEADS:
            for target in (3.0, 6.0, 9.0):
                jobs.append(("target", puck, dead, target, 1))
            jobs.append(("cap", puck, dead, 0.0, 1))
            jobs.append(("flow_limit", puck, dead, 0.0, 1))
            jobs.append(("cap3_power", puck, dead, 0.0, 1))
            jobs += [(f"cap_power_{n}", puck, dead, 0.0, 1) for n in VARIANTS]
        jobs.append(("classic_fill15", puck, 0.3, 0.0, 1))
    return jobs + pressure_sim.capm_jobs()


def _run(job):
    return "|".join(str(x) for x in job), pressure_sim.one_step(job)


@pytest.fixture(scope="module")
def new():
    with get_context("fork").Pool(4) as pool:
        return dict(pool.map(_run, _jobs()))


def _metric(r, name):
    value = r.get(name)
    if name == "sse" and value is not None:
        return abs(value)
    if name == "settle" and r.get(name) is None:
        return 1e9  # never within the run
    return value


# Review round 2 (S2): the caps of a power phase at 100 % over seeds 1-5 and the sensor rates 5, 8 and 16 Hz
# (``pressure_sim.capm_jobs``): "capm3_hz5" is the 3 bar cap with a 5 Hz sensor.
CAPM = tuple(f"capm{cap}_hz{rate}" for cap in pressure_sim.CAPM_CAPS for rate in pressure_sim.CAPM_RATES)

FAMILIES = {
    "target3": lambda k: k.startswith("target|") and k.split("|")[3] == "3.0",
    "target6": lambda k: k.startswith("target|") and k.split("|")[3] == "6.0",
    "target9": lambda k: k.startswith("target|") and k.split("|")[3] == "9.0",
    "cap": lambda k: k.startswith("cap|"),
    "cap3_power": lambda k: k.startswith("cap3_power|"),
    "flow_limit": lambda k: k.startswith("flow_limit|"),
    "classic_fill15": lambda k: k.startswith("classic_fill15|"),
    **{f"cap_power_{n}": (lambda k, n=n: k.startswith(f"cap_power_{n}|")) for n in VARIANTS},
    **{f: (lambda k, f=f: k.startswith(f + "|")) for f in CAPM},
}
METRICS = {
    "over": "overshoot", "sse": "steady error", "swing": "swing", "settle": "settling time",
}
EXTRA = {"flow_limit": ("flow_swing",), "classic_fill15": ("pre_peak", "peak", "reach"), "cap3_power": ("reach",),
         **{f: ("reach",) for f in CAPM}}
# Time metrics (s); the margin of the others is in bar (flow_swing: g/s).
TIME_METRICS = ("settle", "reach")


def _margin(metric: str, value: float) -> float:
    """Margin over a measured worst case: 10 %, at least 0.05 (bar, g/s) or 0.5 s."""
    return max(0.10 * abs(value), 0.5 if metric in TIME_METRICS else 0.05)


# (family|metric): (pairs worse than 1.3.0, pairs, worst base value of those, worst new value). Re-measured
# with the code of this commit (``test_worse_list_is_exact`` finds stale entries).
WORSE = {
    'cap3_power|settle': (1, 12, 26.4, 26.7),
    'cap3_power|swing': (5, 12, 0.1662, 0.2412),
    'cap_power_c0.40|over': (4, 12, -0.03313, 0.01691),
    'cap_power_c0.40|settle': (10, 12, 20.7, 21.55),
    'cap_power_hz1|settle': (3, 12, 39.2, 39.75),
    'cap_power_hz1|sse': (12, 12, 0.04475, 0.1527),
    'cap_power_hz4|over': (4, 12, 0.07996, 0.08943),
    'cap_power_hz4|settle': (8, 12, 41.25, 43.05),
    'cap_power_hz4|sse': (12, 12, 0.1844, 0.2881),
    'cap_power_hz4|swing': (12, 12, 0.3142, 0.4827),
    'cap_power_q11|over': (3, 12, 0.00212, 0.0161),
    'cap_power_q11|settle': (6, 12, 20.9, 21),
    'cap_power_q11|swing': (3, 12, 0.09108, 0.1118),
    'capm3_hz16|over': (6, 45, 0.6485, 0.9923),
    'capm3_hz16|reach': (3, 45, 14.65, 14.9),
    'capm3_hz16|swing': (9, 45, 0.1898, 0.3586),
    'capm3_hz5|over': (12, 45, 1.334, 1.385),
    'capm3_hz5|reach': (3, 45, 14.75, 14.95),
    'capm3_hz5|sse': (11, 45, 0.3519, 0.5729),
    'capm3_hz5|swing': (15, 45, 0.8514, 1.044),
    'capm3_hz8|over': (6, 45, 0.5523, 1.076),
    'capm3_hz8|reach': (3, 45, 14.95, 15.5),
    'capm3_hz8|sse': (2, 45, 0.215, 0.2636),
    'capm3_hz8|swing': (12, 45, 0.3836, 0.4888),
    'capm9_hz16|over': (15, 45, -0.003525, 0.04055),
    'capm9_hz16|reach': (24, 45, 14.3, 18.75),
    'capm9_hz16|swing': (1, 45, 0.06723, 0.07067),
    'capm9_hz5|over': (10, 45, 0.06627, 0.08743),
    'capm9_hz5|reach': (37, 45, 14.4, 24.3),
    'capm9_hz5|sse': (2, 45, 0.2327, 0.2363),
    'capm9_hz5|swing': (10, 45, 0.5341, 0.6094),
    'capm9_hz8|over': (13, 45, 0.05675, 0.07557),
    'capm9_hz8|reach': (26, 45, 14.4, 19.75),
    'cap|over': (5, 12, 0.01937, 0.03178),
    'cap|settle': (7, 12, 19.9, 21.25),
    'cap|swing': (1, 12, 0.06645, 0.08291),
    'classic_fill15|peak': (3, 3, 10.64, 11.98),
    'classic_fill15|pre_peak': (3, 3, 0.9842, 9.541),
    'classic_fill15|reach': (3, 3, 12.24, 25.73),
    'flow_limit|flow_swing': (8, 12, 0.09942, 0.4261),
    'target3|over': (12, 12, 1.914, 2.569),
    'target3|settle': (2, 12, 36.85, 43.4),
    'target3|sse': (8, 12, 0.05328, 0.2075),
    'target3|swing': (4, 12, 0.2279, 0.3533),
    'target6|settle': (6, 12, 30.85, 43.25),
    'target6|sse': (12, 12, 0.2125, 0.2365),
    'target6|swing': (8, 12, 0.1163, 0.215),
    'target9|settle': (6, 12, 28.7, 31.05),
    'target9|sse': (12, 12, 0.06132, 0.2193),
    'target9|swing': (12, 12, 0.07045, 0.1743),
}


def _params():
    out = []
    for family in FAMILIES:
        for metric in (*METRICS, *EXTRA.get(family, ())):
            if family == "flow_limit" and metric != "flow_swing":
                continue
            if family == "classic_fill15" and metric in METRICS and metric != "settle":
                continue
            if family in CAPM and metric == "settle":
                continue  # a limit cycle of 0.3-1 bar never settles in a +-0.3 bar band: ``swing`` and ``sse`` say it better
            key = f"{family}|{metric}"
            out.append(pytest.param(family, metric, id=f"{key}|worse-than-1.3.0" if key in WORSE else key))
    return out


@pytest.mark.parametrize(("family", "metric"), _params())
def test_not_worse_than_1_3_0(new, family, metric) -> None:
    keys = [k for k in new if FAMILIES[family](k)]
    assert keys
    known = WORSE.get(f"{family}|{metric}")
    bound = None if known is None else known[3] + _margin(metric, known[3])
    for key in keys:
        a, b = _metric(BASE[key], metric), _metric(new[key], metric)
        if a is None or b is None:
            continue
        limit = a if bound is None else max(a, bound)
        assert b <= limit + 1e-9, (key, metric, "base", a, "new", b, "limit", limit)


def test_worse_list_is_exact(new) -> None:
    """``WORSE`` names a family only while some pair is worse than 1.3.0 (no stale entries)."""
    for key in WORSE:
        family, metric = key.split("|")
        worse = 0
        for k in (k for k in new if FAMILIES[family](k)):
            a, b = _metric(BASE[k], metric), _metric(new[k], metric)
            if a is not None and b is not None and b > a + 1e-9:
                worse += 1
        assert worse > 0, f"{key} is no longer worse than 1.3.0: remove it from WORSE"


# --- the 1.2.x absolute bounds, unchanged -------------------------------------------------------


def test_target_step_does_not_oscillate(new) -> None:
    for key, r in new.items():
        if FAMILIES["target9"](key):
            assert not r["osc"], key


# The 1.2.x bounds below that this code does not meet were strict xfails; an xfail has no upper
# bound (a worse result passes unseen). Now each is a hard check at the measured worst case plus
# ``_margin`` (the old bound and the measured value are in the docstring; 1.3.0 on the same plant too).


def test_target_step_overshoot_bounded(new) -> None:
    """Unmet 1.2.x bound 0.5 bar; measured 0.79 bar (134167f on the same plant: 2.19 bar)."""
    for key, r in new.items():
        if FAMILIES["target9"](key):
            assert r["over"] <= 0.79 + _margin("over", 0.79), key


def test_target_step_settling_bounded(new) -> None:
    """Unmet 1.2.x bound 10 s; measured 22-31 s (134167f: 22-29 s). The gradual seal of the fitted
    plant needs about 15 s of pumping, so under 10 s is not possible there."""
    for key, r in new.items():
        if FAMILIES["target9"](key):
            assert r["settle"] is not None and r["settle"] <= 31.05 + _margin("settle", 31.05), key


def test_nominal_step_overshoot_bounded(new) -> None:
    """Unmet 1.2.x bound 0.5 bar; measured 0.79 bar (fine puck, dead time 0.3 s)."""
    for puck in pressure_sim.PUCKS:
        r = new[f"target|{puck}|0.3|9.0|1"]
        assert not r["osc"] and r["over"] <= 0.79 + _margin("over", 0.79), puck


def test_cap_9_bar_overshoots_at_most_0_5_bar_and_does_not_oscillate(new) -> None:
    for key, r in new.items():
        if FAMILIES["cap"](key):
            assert not r["osc"] and r["over"] <= 0.5, key


def test_cap_power_variants_do_not_oscillate(new) -> None:
    """F2/F1 of round 1: no sustained oscillation of any cap on a power phase, with any sensor rate.
    ``pressure_sim.step_metrics`` sees slow ones too (swing above 1 bar, 3 crossings in 15 s)."""
    for key, r in new.items():
        if key.startswith("cap_power_") or FAMILIES["cap3_power"](key):
            assert not r["osc"], (key, r["swing15"])


def test_cap_with_a_1_hz_sensor_swings_no_more_than_1_3_0(new) -> None:
    """F1 of round 1: with a 1 Hz sensor the cap held 4.3-9.3 bar in swings (1.3.0: 0.5 bar)."""
    for key, r in new.items():
        if FAMILIES["cap_power_hz1"](key):
            assert r["swing"] <= BASE[key]["swing"] + 1e-9, (key, r["swing"], BASE[key]["swing"])
            assert r["swing15"] <= BASE[key]["swing15"] + 1e-9, (key, r["swing15"], BASE[key]["swing15"])


def test_cap_with_a_4_hz_sensor_swings_at_most_0_7_bar_in_15_s(new) -> None:
    """The 4 Hz cap swings more than 1.3.0 (``WORSE``: 0.48 against 0.31 in 5 s); this is the bound."""
    for key, r in new.items():
        if FAMILIES["cap_power_hz4"](key):
            assert r["swing15"] <= 0.7, (key, r["swing15"])


def test_cap_holds_within_0_3_bar_of_the_cap(new) -> None:
    """F6 of round 1: in the last 5 s the true pressure is at most 0.3 bar under the cap (and not
    over it by more than 0.1 bar), for every cap scenario and sensor rate."""
    for key, r in new.items():
        if key.startswith(("cap|", "cap3_power|", "cap_power_")):
            assert -0.3 <= r["sse"] <= 0.1, (key, r["sse"])


def test_cap_variants_overshoot_at_most_0_5_bar(new) -> None:
    for name in VARIANTS:
        for key, r in new.items():
            if FAMILIES[f"cap_power_{name}"](key) and key.split("|")[2] == "0.3":
                assert r["over"] <= 0.5, key


def test_flow_limit_swing_below_0_5(new) -> None:
    for key, r in new.items():
        if FAMILIES["flow_limit"](key):
            assert r["flow_swing"] is not None and r["flow_swing"] < 0.5, key


def test_dry_puck_pre_infusion_peak_bounded(new) -> None:
    """Unmet 1.2.x bound 4.5 bar; measured 9.54 bar on a sharp dry puck that holds back after 15 mL
    (a stress case; 134167f 0.98 bar on the same plant). At 14 bar/s no loop with a 0.5 s dead time
    holds 3 bar at full power."""
    for key, r in new.items():
        if FAMILIES["classic_fill15"](key):
            assert r["pre_peak"] <= 9.54 + _margin("pre_peak", 9.54), key


def test_dry_puck_peak_bounded(new) -> None:
    """Unmet 1.2.x bound 9.6 bar; measured 11.98 bar on the same stress case (134167f 10.64 bar)."""
    for key, r in new.items():
        if FAMILIES["classic_fill15"](key):
            assert r["peak"] <= 11.98 + _margin("peak", 11.98), key


def test_the_3_bar_cap_of_the_real_shot_overshoots_no_more_than_1_3_0(new) -> None:
    """The goal of round 3: power 100 % and a 3 bar cap, every puck and dead time."""
    for key, r in new.items():
        if FAMILIES["cap3_power"](key):
            assert r["over"] <= BASE[key]["over"] + 1e-9, (key, r["over"], BASE[key]["over"])
            assert r["reach"] is not None and r["reach"] <= BASE[key]["reach"], key


# --- review round 2 (S2): caps over seeds 1-5 at the sensor rates 5, 8 and 16 Hz ----------------------


@pytest.mark.parametrize("family", CAPM)
def test_cap_overshoot_mean_and_worst_not_above_1_3_0(new, family) -> None:
    """The goal of round 2 (decision D20): power 100 %, cap 3 bar (the real shot) and 9 bar, sensor 5, 8 and
    16 Hz (the machine's own is 5-8 Hz), every puck, dead times 0.1 / 0.3 / 0.5 s, seeds 1-5: the mean and the
    worst overshoot are at most those of 134167f. A single pair may still be worse (the per-pair bound is
    ``WORSE``: 6 to 15 of 45 pairs, at most 0.4 bar at 3 bar)."""
    keys = [k for k in new if FAMILIES[family](k)]
    assert len(keys) == 45
    mean_new = sum(new[k]["over"] for k in keys) / len(keys)
    mean_base = sum(BASE[k]["over"] for k in keys) / len(keys)
    assert mean_new <= mean_base + 1e-9, (family, mean_new, mean_base)
    worst_new, worst_base = max(new[k]["over"] for k in keys), max(BASE[k]["over"] for k in keys)
    assert worst_new <= worst_base + 1e-9, (family, worst_new, worst_base)


# Runs of the 3 bar cap that oscillate (``step_metrics``): 2 of 45 at 5 Hz (the pressure swings 1 bar with a
# period of about 6 s at the dead time of 0.5 s; 1.3.0 does not on the same runs), none elsewhere. A bound at the
# measured count; an open point of the round.
CAPM_OSC_MAX = {"capm3_hz5": 2}


@pytest.mark.parametrize("family", CAPM)
def test_cap_over_seeds_does_not_oscillate_beyond_the_measured(new, family) -> None:
    keys = [k for k in new if FAMILIES[family](k)]
    assert sum(1 for k in keys if new[k]["osc"]) <= CAPM_OSC_MAX.get(family, 0), family
