"""Flow feed-forward model (decision 0089): the pump model and its inverse, the
in-shot trim, the band sums and the learned band factors.

No Home Assistant needed. Run with plain ``python3 tests/test_flow_model.py``
or via pytest.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from custom_components.coffee_assistant.flow_model import (  # noqa: E402
    BAND_VLO,
    BAND_VLO_CENTRE,
    FLOW_FIELDS,
    FLOW_FIELDS_ALL,
    FLOW_SLOPE_REL,
    S_MAX,
    S_MIN,
    STALL_SHARE,
    TRIM_MAX,
    TRIM_MIN,
    TRIM_QUIET,
    TRIM_TIMEOUT,
    BandSums,
    FlowFactors,
    FlowFeedForward,
    FlowParams,
    band_weight,
    band_weight_vlo,
    band_weights,
    flow_journal,
    parse_flow_journal,
)
from custom_components.coffee_assistant.stop_model import JOURNAL_MAX  # noqa: E402

# Two different machines and a third with a model minimum and an exponent.
DEVICES = [
    dict(a=5.4, f=10.0, f_m=0.0),
    dict(a=10.0, f=0.0, f_m=0.0),
    dict(a=7.2, f=12.0, f_m=8.0, gamma=1.3),
]
PRESSURES = [0.0, 2.0, 5.0, 6.5, 8.0, 9.0]
FACTORS = [(1.0, 1.0, 1.0), (0.8, 1.2, 1.0), (1.15, 0.9, 1.3)]


def _params(dev: dict, s_lo: float, s_hi: float, trim: float) -> FlowParams:
    return FlowParams(s_lo=s_lo, s_hi=s_hi, trim=trim, **dev)


# ------------------------------------------------------------ (a) the model


@pytest.mark.parametrize("dev", DEVICES)
@pytest.mark.parametrize("s_lo,s_hi,trim", FACTORS)
@pytest.mark.parametrize("pressure", PRESSURES)
@pytest.mark.parametrize("frac", [0.1, 0.5, 0.9])
def test_round_trip_flow_of_power_for(dev, s_lo, s_hi, trim, pressure, frac) -> None:
    """The inverse gives the power whose model flow is the target."""
    p = _params(dev, s_lo, s_hi, trim)
    low, high = p.flow(p.f, pressure), p.flow(100.0, pressure)
    target = low + frac * (high - low)
    power = p.power_for(target, pressure)
    assert p.f <= power <= 100.0
    assert p.flow(power, pressure) == pytest.approx(target, rel=1e-9, abs=1e-9)


@pytest.mark.parametrize("dev", DEVICES)
def test_clamps_to_pump_minimum_and_full_power(dev) -> None:
    p = FlowParams(**dev)
    for pressure in (0.0, 4.0, 8.0):
        below = 0.5 * p.flow(p.f, pressure)
        assert p.power_for(below, pressure) == p.f
        assert p.power_for(0.0, pressure) == p.f
        assert p.power_for(-1.0, pressure) == p.f
        assert p.power_for(p.flow(100.0, pressure) * 1.5, pressure) == 100.0
        assert p.power_for(p.flow(100.0, pressure), pressure) == 100.0
        assert p.f <= p.power_for(p.flow(100.0, pressure) * 0.7, pressure) <= 100.0


@pytest.mark.parametrize("dev", DEVICES)
def test_stall_threshold_gives_full_power(dev) -> None:
    """At or below 10 % of ``a`` at full power the pump is taken as stalled."""
    p = FlowParams(**dev)
    assert STALL_SHARE == 0.1
    stall = (1.0 - STALL_SHARE) / p.slope  # q_full == 0.1 * a
    assert p.q_full(stall) == pytest.approx(STALL_SHARE * p.a)
    for pressure in (stall, stall + 1.0, 20.0):
        assert p.power_for(0.01, pressure) == 100.0
    just_below = stall - 0.2
    assert p.power_for(0.01 * p.a, just_below) < 100.0


def test_slope_default_and_q_full() -> None:
    p = FlowParams(a=8.0)
    assert p.slope == FLOW_SLOPE_REL
    assert p.b == pytest.approx(-FLOW_SLOPE_REL * 8.0)
    assert p.q_full(0.0) == 8.0
    assert p.q_full(-3.0) == 8.0  # below 0 bar: 0 bar
    assert p.q_full(5.0) == pytest.approx(8.0 * (1 - 5 * FLOW_SLOPE_REL))


def test_relative_curve() -> None:
    p = FlowParams(a=5.0, f_m=20.0, gamma=2.0)
    assert p.relative(0.0) == 0.0 and p.relative(20.0) == 0.0
    assert p.relative(100.0) == 1.0 and p.relative(150.0) == 1.0
    assert p.relative(60.0) == pytest.approx(0.25)


def test_band_interpolation() -> None:
    """Three levels: constant below 2 bar, linear 2-5 and 5-7.25, constant above."""
    p = FlowParams(a=5.0, s_vlo=0.7, s_lo=0.8, s_hi=1.2)
    assert p.factor(0.0) == p.factor(1.0) == p.factor(2.0) == pytest.approx(0.7)
    assert p.factor(5.0) == pytest.approx(0.8)
    assert p.factor(3.5) == pytest.approx(0.75)  # half way between 2 and 5 bar
    assert p.factor(6.125) == pytest.approx(1.0)
    assert p.factor(7.25) == p.factor(9.0) == pytest.approx(1.2)
    steps = [p.factor(2.0 + 0.1 * i) for i in range(53)]
    assert all(b >= a for a, b in zip(steps, steps[1:], strict=False))
    assert band_weight(4.0) == 0.0 and band_weight(8.0) == 1.0
    assert band_weight_vlo(1.0) == 1.0 and band_weight_vlo(5.0) == 0.0
    assert band_weight_vlo(3.5) == pytest.approx(0.5)
    assert band_weights(3.5) == (pytest.approx(0.5), 0.0) and band_weights(6.125) == (0.0, pytest.approx(0.5))
    assert BAND_VLO_CENTRE == 2.0
    flat = FlowParams(a=5.0, s_lo=0.9, s_hi=0.9, s_vlo=0.9)
    assert {round(flat.factor(x), 12) for x in (0, 1, 3, 5, 6, 7.25, 9)} == {0.9}
    # Without a learned lowest level (1.0) the two-level curve of the earlier build is only changed below 5 bar.
    two = FlowParams(a=5.0, s_lo=0.8, s_hi=1.2)
    assert two.factor(6.125) == pytest.approx(1.0) and two.factor(5.0) == pytest.approx(0.8)
    assert two.factor(1.0) == pytest.approx(1.0)


def test_device_values_carry_the_three_levels_with_the_trim() -> None:
    p = FlowParams(a=6.0, s_vlo=0.9, s_lo=1.1, s_hi=1.3, trim=1.1)
    dev = p.device_values()
    assert dev["level_vlo"] == pytest.approx(0.99) and dev["level_lo"] == pytest.approx(1.21)
    assert dev["level_hi"] == pytest.approx(1.43)


def test_trim_scales_flow_and_with_trim() -> None:
    p = FlowParams(a=6.0, f=10.0)
    q = p.flow(70.0, 6.0)
    doubled = p.with_trim(2.0)
    assert doubled is not p and p.trim == 1.0 and doubled.trim == 2.0
    assert doubled.flow(70.0, 6.0) == pytest.approx(2.0 * q)
    assert doubled.power_for(2.0 * q, 6.0) == pytest.approx(70.0)
    assert doubled.power_for(q, 6.0) < 70.0
    with pytest.raises(AttributeError):
        p.trim = 3.0  # type: ignore[misc]


def test_compliance_adds_line_fill() -> None:
    p = FlowParams(a=6.0, compliance=0.5)
    base = p.power_for(2.0, 6.0)
    assert p.power_for(2.0, 6.0, dp_dt=1.0) > base
    assert p.power_for(2.0, 6.0, dp_dt=0.0) == base


# --------------------------------------------- (d) trim and shot sampling

DELAY, SPAN = 1.0, 1.0


def _ff(trim: float = 1.0, **kw) -> FlowFeedForward:
    dev = dict(a=10.0, f=0.0, f_m=0.0)
    return FlowFeedForward(FlowParams(trim=trim, **dev), **kw)


def _drive(ff: FlowFeedForward, t0: float, t1: float, pressure, power, dt: float = 0.1) -> None:
    """Feed the history from ``t0`` to ``t1``; pressure and power may be functions of t."""
    n = round((t1 - t0) / dt)
    for i in range(n + 1):
        t = t0 + i * dt
        ff.observe_pressure(t, pressure(t) if callable(pressure) else pressure)
        ff.record(t, power(t) if callable(power) else power)


def _model_flow(ff: FlowFeedForward, power: float, pressure: float) -> float:
    p = ff.params
    return p.factor(pressure) * p.trim * p.a * p.unit_flow(power, pressure)


def _sample(ff, t, flow, **kw):
    kw.setdefault("phase", 0)
    kw.setdefault("learn", True)
    return ff.sample(t, flow, DELAY, SPAN, **kw)


def test_trim_updates_in_a_steady_window() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    mean = _model_flow(ff, 60.0, 6.0)
    assert _sample(ff, 12.0, 1.2 * mean) is None
    # 20 % more in the cup at a steady pressure; upward a step applies 0.75 of it
    # (0.5 before 1.7.0b7): 1 + 0.75 * 0.2 = 1.15
    assert ff.params.trim == pytest.approx(1.0 + 0.75 * 0.2)
    assert ff.trim_updates == 1 and ff.trim_log[-1][1] == pytest.approx(1.15, abs=1e-4)


def test_trim_is_not_updated_when_the_flow_is_right() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    assert _sample(ff, 12.0, _model_flow(ff, 60.0, 6.0)) is None
    assert ff.params.trim == 1.0 and ff.trim_updates == 0


def test_no_update_when_scale_flow_is_low() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    assert _sample(ff, 12.0, 0.49) == "scale_flow_low"
    assert ff.params.trim == 1.0 and ff.sums.seconds["hi"] == 0.0


def test_no_update_when_the_model_flow_moves() -> None:
    ff = _ff()
    _drive(ff, 0.0, 10.5, 6.0, 40.0)
    _drive(ff, 10.6, 12.0, 6.0, 80.0)
    assert _sample(ff, 12.0, 3.0) == "power_moving"
    assert ff.params.trim == 1.0 and ff.sums.seconds["hi"] == 0.0


def test_no_update_when_the_pressure_moves() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, lambda t: 1.0 + 0.8 * t, 100.0)
    assert _sample(ff, 12.0, 3.0) == "pressure_moving"
    assert ff.params.trim == 1.0


def test_no_update_when_the_caller_says_flow_moves() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    assert _sample(ff, 12.0, 5.0, flow_steady=False) == "flow_moving"
    assert ff.params.trim == 1.0 and ff.sums.seconds["hi"] == 0.0


def test_no_update_without_history_or_model_flow() -> None:
    ff = _ff()
    assert _sample(ff, 5.0, 3.0) == "no_history"
    _drive(ff, 0.0, 12.0, 6.0, 1.0)  # model flow ~0.06 g/s
    assert _sample(ff, 12.0, 3.0) == "model_flow_low"


def test_trim_ok_false_blocks_the_trim_but_not_the_sums() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    assert _sample(ff, 12.0, 5.0, trim_ok=False) == "no_phase"
    assert ff.params.trim == 1.0 and ff.trim_updates == 0
    assert ff.sums.seconds["hi"] > 0.0


def test_trim_clamps() -> None:
    high = _ff(trim=1.5)
    _drive(high, 0.0, 12.0, 6.0, 60.0)
    assert _sample(high, 12.0, 1.5 * _model_flow(high, 60.0, 6.0)) is None
    assert high.params.trim == TRIM_MAX
    low = _ff(trim=0.55)
    _drive(low, 0.0, 12.0, 6.0, 60.0)
    assert _sample(low, 12.0, 0.3 * _model_flow(low, 60.0, 6.0)) is None
    assert low.params.trim == TRIM_MIN
    far = _ff()
    _drive(far, 0.0, 12.0, 6.0, 60.0)
    assert _sample(far, 12.0, 4.0 * _model_flow(far, 60.0, 6.0)) == "ratio_implausible"
    assert far.params.trim == 1.0


def _after_first_update(target: float | None) -> tuple[FlowFeedForward, float]:
    """A shot with one trim update at t = 12; the history goes on with the new trim."""
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 60.0)
    mean = _model_flow(ff, 60.0, 6.0)
    assert _sample(ff, 12.0, 1.1 * mean, target=target) is None
    power = ff.params.power_for(mean, 6.0) if target is not None else 60.0
    _drive(ff, 12.1, 20.0, 6.0, power)
    return ff, mean


def test_trim_waits_for_delay_span_and_quiet() -> None:
    ff, _ = _after_first_update(target=None)
    wait = DELAY + SPAN + TRIM_QUIET
    new_flow = _model_flow(ff, 60.0, 6.0)
    assert _sample(ff, 12.0 + wait - 0.1, 1.3 * new_flow) == "trim_waits"
    assert _sample(ff, 12.0 + wait + 0.1, 1.3 * new_flow) is None
    assert ff.trim_updates == 2


def test_trim_waits_for_the_scale_when_a_response_is_expected() -> None:
    ff, mean = _after_first_update(target=mean_target())
    wait = DELAY + SPAN + TRIM_QUIET
    # The scale shows no response yet: wait until the timeout.
    assert _sample(ff, 12.0 + wait + 0.2, 1.1 * mean) == "trim_waits"
    assert _sample(ff, 12.0 + TRIM_TIMEOUT - 0.1, 1.1 * mean) == "trim_waits"
    assert ff.trim_updates == 1
    assert _sample(ff, 12.0 + TRIM_TIMEOUT + 0.1, 1.1 * mean) in (None, "trim_changed")


def mean_target() -> float:
    return _model_flow(_ff(), 60.0, 6.0)


def test_trim_goes_on_when_the_scale_moved_half() -> None:
    ff, mean = _after_first_update(target=mean_target())
    wait = DELAY + SPAN + TRIM_QUIET
    # The first update (scale 10 % above the model) makes the trim 1 + 0.75 * 0.1 = 1.075
    # (1.05 before 1.7.0b7) and lowers the power for the same target. The run expects the
    # flow to fall from 1.1 * mean by the factor 1.075 twice (power and trim ratio):
    # 1.1 / 1.075**2 = 0.952 * mean. A bit more than half of that fall is seen.
    expected = 1.1 * mean / (1.0 + 0.75 * 0.1) ** 2
    seen = 1.1 * mean - 0.6 * (1.1 * mean - expected)
    assert _sample(ff, 12.0 + wait + 0.2, seen) is None
    assert ff.trim_updates == 2


def test_no_response_expected_at_the_clamp_of_the_power() -> None:
    """Where the power does not change (100 %), the next update does not wait."""
    ff = _ff()
    _drive(ff, 0.0, 12.0, 6.0, 100.0)
    mean = _model_flow(ff, 100.0, 6.0)
    assert _sample(ff, 12.0, 1.1 * mean, target=10.0) is None  # target above the pump
    _drive(ff, 12.1, 20.0, 6.0, 100.0)
    new = _model_flow(ff, 100.0, 6.0)
    assert _sample(ff, 12.0 + DELAY + SPAN + TRIM_QUIET + 0.1, 1.3 * new, target=10.0) is None
    assert ff.trim_updates == 2


# -------------------------------------------- (e) band sums, factors, journal


def test_band_assignment() -> None:
    of = BandSums.band_of
    assert BAND_VLO == (0.5, 4.0)
    assert of(0.49, 8.5) is None and of(0.0, 8.5) is None  # pre-wetting, the pressure near 0
    assert of(0.5, 8.5) == "vlo" and of(1.4, 8.5) == "vlo" and of(3.99, 8.5) == "vlo"
    assert of(4.0, 8.5) == "lo" and of(5.99, 8.5) == "lo"
    assert of(6.0, 8.5) == "hi" and of(8.5, 8.5) == "hi"
    assert of(8.51, 8.5) is None
    assert of(7.5, 7.5) == "hi" and of(7.6, 7.5) is None


@pytest.mark.parametrize(
    "max_pressure,upper", [(9.0, 8.5), (10.0, 8.5), (8.0, 7.5), (7.0, 6.5), (12.0, 8.5)]
)
def test_upper_limit_follows_the_machine(max_pressure: float, upper: float) -> None:
    ff = _ff(max_pressure=max_pressure)
    assert ff.upper == pytest.approx(upper)
    assert BandSums.band_of(upper, ff.upper) == "hi"
    assert BandSums.band_of(upper + 0.05, ff.upper) is None


def test_sums_from_a_shot_fill_the_band_of_the_pressure() -> None:
    for pressure, band in ((1.4, "vlo"), (5.0, "lo"), (7.0, "hi")):
        ff = _ff()
        _drive(ff, 0.0, 12.0, pressure, 60.0)
        for i in range(10):
            _sample(ff, 12.0 + 0.5 * i, 3.0, trim_ok=False)
        assert ff.sums.seconds[band] > 0
        assert all(ff.sums.seconds[o] == 0 for o in ("vlo", "lo", "hi") if o != band)
        assert ff.phase_sums[0].seconds[band] == ff.sums.seconds[band]
        assert ff.outside_seconds == 0.0
    low = _ff()
    _drive(low, 0.0, 20.0, 1.4, 60.0)  # below 2 bar: all of the model flow belongs to the lowest factor
    for i in range(14):
        _sample(low, 12.0 + 0.5 * i, 3.0, trim_ok=False)
    entry = low.entry()
    assert entry is not None and entry["vlo_vq"] == pytest.approx(entry["vlo_q"])
    assert set(entry) == set(FLOW_FIELDS_ALL) - {"vlo_wq", "hi_vq"}
    quiet = _ff()
    _drive(quiet, 0.0, 12.0, 0.3, 60.0)  # below 0.5 bar: no band, counted as outside
    for i in range(10):
        _sample(quiet, 12.0 + 0.5 * i, 3.0, trim_ok=False)
    assert quiet.entry() is None and quiet.outside_seconds > 0
    quiet = _ff()
    _drive(quiet, 0.0, 12.0, 3.0, 60.0)
    _sample(quiet, 12.0, 3.0)
    assert quiet.sums.seconds["lo"] == quiet.sums.seconds["hi"] == 0.0


def test_vlo_learn_false_counts_the_lowest_band_aside_and_not_the_others() -> None:
    for pressure, band in ((1.4, "vlo"), (5.0, "lo"), (7.0, "hi")):
        ff = _ff()
        _drive(ff, 0.0, 12.0, pressure, 60.0)
        for i in range(10):
            _sample(ff, 12.0 + 0.5 * i, 3.0, trim_ok=False, vlo_learn=False)
        if band == "vlo":
            assert ff.sums.seconds["vlo"] == 0.0 and ff.phase_sums == {}
            assert ff.vlo_other_seconds > 0 and ff.outside_seconds == 0.0
            assert ff.entry() is None
        else:
            assert ff.sums.seconds[band] > 0 and ff.vlo_other_seconds == 0.0


def test_learn_false_adds_no_sums() -> None:
    ff = _ff()
    _drive(ff, 0.0, 12.0, 5.0, 60.0)
    _sample(ff, 12.0, 3.0, learn=False)
    assert set(ff.sums.seconds.values()) == {0.0} and not ff.phase_sums


def test_a_band_under_three_seconds_is_empty() -> None:
    sums = BandSums()
    sums.add("lo", 2.9, 3.0, 0.5, 0.0)
    assert sums.entry() is None
    sums.add("hi", 3.0, 4.0, 0.4, 1.0)
    entry = sums.entry()
    assert entry is not None and set(entry) >= set(FLOW_FIELDS) and set(entry) <= set(FLOW_FIELDS_ALL)
    assert entry["lo_scale"] == entry["lo_q"] == entry["lo_wq"] == 0.0 == entry["vlo_scale"]
    assert entry["hi_scale"] == pytest.approx(12.0)
    assert entry["hi_q"] == pytest.approx(1.2) and entry["hi_wq"] == pytest.approx(1.2)
    assert sums.to_dict()["hi"]["s"] == 3.0
    assert BandSums().entry() is None


def _entry(a: float, ratio_lo: float, ratio_hi: float, wq: float = 0.0, secs: float = 5.0) -> dict:
    """A journal sample whose scale flow is ``ratio`` x the model flow at s = 1."""
    unit = 0.3 * secs
    out = {f: 0.0 for f in FLOW_FIELDS}
    if ratio_lo:
        out.update(lo_q=unit, lo_scale=ratio_lo * a * unit)
    if ratio_hi:
        out.update(hi_q=unit, hi_wq=unit, hi_scale=ratio_hi * a * unit)
    out["hi_wq"] = unit if ratio_hi else wq
    return out


@pytest.mark.parametrize("a", [5.4, 10.0])
def test_gain_is_a_quarter_of_the_error(a: float) -> None:
    f = FlowFactors()
    assert f.update(_entry(a, 1.2, 0.8), a)
    assert f.s_lo == pytest.approx(1.05) and f.s_hi == pytest.approx(0.95)
    assert f.count == 1


@pytest.mark.parametrize("ratio", [0.49, 0.1, 2.01, 5.0])
def test_ratio_outside_the_limits_is_not_learned(ratio: float) -> None:
    f = FlowFactors()
    assert not f.update(_entry(6.0, ratio, ratio), 6.0)
    assert (f.s_lo, f.s_hi, f.count) == (1.0, 1.0, 0)


@pytest.mark.parametrize("ratio,expected", [(0.5, 0.875), (2.0, 1.25)])
def test_ratio_limits_are_accepted(ratio: float, expected: float) -> None:
    f = FlowFactors()
    assert f.update(_entry(6.0, ratio, 0.0), 6.0)
    assert f.s_lo == pytest.approx(expected) and f.s_hi == 1.0


def test_one_band_only_and_bad_inputs() -> None:
    f = FlowFactors()
    assert f.update(_entry(6.0, 0.0, 1.4), 6.0)
    assert f.s_lo == 1.0 and f.s_hi == pytest.approx(1.1)
    assert not f.update(_entry(6.0, 1.2, 1.2), 0.0)
    assert not f.update(_entry(6.0, 1.2, 1.2), float("nan"))
    assert not f.update({k: 0.0 for k in FLOW_FIELDS}, 6.0)


def _entry_vlo(a: float, ratio: float, vq_share: float = 1.0, secs: float = 5.0) -> dict:
    unit = 0.3 * secs
    out = dict.fromkeys(FLOW_FIELDS_ALL, 0.0)
    out.update(vlo_q=unit, vlo_scale=ratio * a * unit, vlo_vq=vq_share * unit)
    return out


@pytest.mark.parametrize("a", [5.4, 10.0])
def test_the_lowest_band_learns_alone(a: float) -> None:
    f = FlowFactors()
    assert f.update(_entry_vlo(a, 1.2), a)
    assert f.s_vlo == pytest.approx(1.05) and (f.s_lo, f.s_hi) == (1.0, 1.0) and f.count == 1
    assert not FlowFactors().update(_entry_vlo(a, 2.5), a)  # outside the ratio limits
    g = FlowFactors(s_vlo=0.6)
    for _ in range(3):
        g.update(_entry_vlo(a, 0.3), a)
    assert g.s_vlo == S_MIN


def test_the_lowest_band_model_flow_uses_the_interpolated_factors() -> None:
    """A tick between the first and the middle centre: half of the model flow is the lowest factor,
    half the middle one. The scale flow equals the model with these factors, so the ratio is 1."""
    f = FlowFactors(s_lo=1.2, s_vlo=0.8)
    entry = _entry_vlo(6.0, 1.0, vq_share=0.5)
    entry["vlo_scale"] = 6.0 * entry["vlo_q"] * (0.5 * 0.8 + 0.5 * 1.2)
    f.update(entry, 6.0)
    assert f.s_vlo == pytest.approx(0.8) and f.s_lo == 1.2


def test_a_stored_entry_without_the_new_fields_reads_them_as_zero() -> None:
    """The earlier 1.5.0b1 build wrote only the six fields: the journal keeps and replays them."""
    a = 6.0
    old = _entry(a, 1.2, 0.8)
    assert set(old) == set(FLOW_FIELDS)
    f = FlowFactors()
    assert f.update(old, a) and f.s_vlo == 1.0
    journal = parse_flow_journal(
        {"base": {"s_lo": 1.0, "s_hi": 1.0, "count": 0},
         "entries": [{"brew_id": "b", "start": None, "t": None, **old}]}, a
    )
    assert journal is not None and len(journal) == 1
    assert journal.replay().to_dict() == {**f.to_dict()}
    assert FlowFactors.parse({"s_lo": 1.1, "s_hi": 0.9, "count": 2}).s_vlo == 1.0
    assert FlowFactors.parse({"s_lo": 1.1, "s_hi": 0.9, "s_vlo": "x"}) is None
    assert FlowFactors.parse({"s_lo": 1.1, "s_hi": 0.9, "s_vlo": 9.0}).s_vlo == S_MAX
    # a non-finite new field of a stored entry counts as 0, never as a number
    bad = {**old, "vlo_scale": float("nan"), "vlo_q": float("inf")}
    assert FlowFactors().update(bad, a)


def test_the_lowest_band_survives_the_journal() -> None:
    a = 6.0
    factors, journal = _incremental(a, [_entry_vlo(a, 1.2), _entry(a, 1.1, 0.9), _entry_vlo(a, 0.9)])
    assert len(journal) == 3
    assert journal.replay().to_dict() == factors.to_dict()
    journal.remove("b0", None)
    rest, _ = _incremental(a, [_entry(a, 1.1, 0.9), _entry_vlo(a, 0.9)])
    assert journal.replay().to_dict() == rest.to_dict()
    data = journal.to_dict()
    back = parse_flow_journal(data, a)
    assert back is not None and back.to_dict() == data


def test_clamp_of_the_factors() -> None:
    f = FlowFactors()
    for _ in range(5):
        f.update(_entry(6.0, 2.0, 2.0), 6.0)
    assert f.s_lo == S_MAX and f.s_hi == S_MAX
    g = FlowFactors(0.6, 0.6)
    for _ in range(3):
        g.update(_entry(6.0, 0.3, 0.3), 6.0)
    assert g.s_lo == S_MIN and g.s_hi == S_MIN


def test_ratio_uses_the_current_factors() -> None:
    """The model flow of a stored sample uses the factors at the time of learning."""
    f = FlowFactors(1.2, 1.2)
    f.update(_entry(6.0, 1.2, 0.0), 6.0)  # scale = 1.2 x model at s = 1 = model at 1.2
    assert f.s_lo == pytest.approx(1.2)


def _incremental(a: float, entries: list[dict]) -> tuple[FlowFactors, object]:
    factors, journal = FlowFactors(), flow_journal(a=a)
    for i, e in enumerate(entries):
        sample = {"brew_id": f"b{i}", "start": None, **e, "t": None}
        if factors.update(sample, a):
            journal.add(sample)
    return factors, journal


@pytest.mark.parametrize("a", [5.4, 10.0])
def test_journal_replay_equals_incremental(a: float) -> None:
    entries = [_entry(a, 1.1 + 0.05 * i, 0.9 + 0.03 * i) for i in range(8)]
    factors, journal = _incremental(a, entries)
    assert len(journal) == 8
    assert journal.replay().to_dict() == factors.to_dict()
    # Taking one out equals learning the others.
    journal.remove("b3", None)
    others, _ = _incremental(a, entries[:3])
    for e in entries[4:]:
        others.update(e, a)
    assert journal.replay().to_dict() == others.to_dict()


def test_folding_beyond_the_journal_cap_keeps_the_factors() -> None:
    a = 6.0
    entries = [_entry(a, 1.05 + 0.01 * (i % 5), 0.97 + 0.01 * (i % 7)) for i in range(JOURNAL_MAX + 12)]
    factors, journal = _incremental(a, entries)
    assert len(journal) == JOURNAL_MAX
    assert journal.base.count == 12
    assert journal.replay().to_dict() == factors.to_dict()


def test_journal_round_trip() -> None:
    a = 7.0
    factors, journal = _incremental(a, [_entry(a, 1.2, 0.9), _entry(a, 1.1, 1.3)])
    data = journal.to_dict()
    back = parse_flow_journal(data, a)
    assert back is not None and back.to_dict() == data
    assert back.replay().to_dict() == factors.to_dict()
    assert parse_flow_journal("junk", a) is None
    assert parse_flow_journal(None, a) is None
    assert FlowFactors.parse({"s_lo": "x", "s_hi": 1}) is None
    assert FlowFactors.parse({"s_lo": float("nan"), "s_hi": 1}) is None
    assert FlowFactors.parse({"s_lo": 9.0, "s_hi": 0.1}).to_dict()["s_lo"] == S_MAX
    assert math.isclose(FlowFactors.parse(factors.to_dict()).s_lo, round(factors.s_lo, 5))


def test_the_stored_slow_soup_shots_run_in_the_lowest_band() -> None:
    """The stored shots of the profile "Slow soup" (fixture, test data only) run at 0.7-1.6 bar: all
    their pressure points above 0.5 bar from 15 s into the shot (the flow phase; the preinfusion before
    it reaches higher) fall in the band below 4 bar (at least 90 % of them), none in the highest."""
    import json  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    data = json.loads((Path(__file__).parent / "fixtures" / "shots_pressure_flow_2026-12-20.json").read_text())
    shots = [b for b in data["brews"] if "Slow soup" in (b.get("recipe") or "")]
    assert len(shots) >= 8
    low: list[bool] = []
    for brew in shots:
        flow = [p for t, p in brew["pressure"] if t >= 15.0 and p >= 0.5]
        assert len(flow) > 20
        in_vlo = sum(1 for p in flow if BandSums.band_of(p, 8.5) == "vlo")
        assert in_vlo >= 0.9 * len(flow), brew["id"]  # one shot of the set ends above 4 bar
        assert not any(BandSums.band_of(p, 8.5) == "hi" for p in flow)
        low.append(max(flow) < 2.5)
    assert sum(low) >= 8  # the 8 shots the third band was designed for


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
