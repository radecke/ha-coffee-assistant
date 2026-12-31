"""The in-shot trim and the water that is still on its way (1.7.0b7).

No Home Assistant needed. The rule (``FlowFeedForward.sample``): of the difference between the
scale flow and the model flow, the trim does not learn the part that

    0.5 mL/bar * dp/dt  +  0.7 * half-response delay * dq/dt

explains (water stored by a rising pressure, and the cup lagging a rising flow; both mirrored
when falling). That part can bring the error down to 0, never past it. One update then applies
0.75 of the remaining relative error upward and 0.5 downward. The numbers are written out here on
purpose: a change of the rule has to show up in these calculations.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

from test_flow_feedforward import MACHINES, Rig, _flow, _power, _profile  # noqa: E402

fm = importlib.import_module("coffee_pure.flow_model")

DELAY, SPAN = 1.0, 1.0  # half-response delay of the machine: DELAY - SPAN / 2 = 0.5 s
NOW = 12.0
POWER = 60.0


def _ff(pressure=lambda t: 6.0):
    """A feed-forward with 12 s of history at 60 % power."""
    ff = fm.FlowFeedForward(fm.FlowParams(a=10.0, f=0.0, f_m=0.0))
    for i in range(121):
        t = i * 0.1
        ff.observe_pressure(t, pressure(t))
        ff.record(t, POWER)
    return ff


def _model(ff) -> float:
    """The model flow the scale is compared with: the window of one span before ``NOW - DELAY``."""
    values = [
        ff.params.flow(power, pressure)
        for t, power, pressure in ff.samples()
        if NOW - DELAY - SPAN <= t <= NOW - DELAY
    ]
    return sum(values) / len(values)


def _sample(ff, t: float, flow: float, **kw):
    kw.setdefault("phase", 0)
    return ff.sample(t, flow, DELAY, SPAN, learn=True, **kw)


RISING = lambda t: 4.0 + 0.2 * t  # noqa: E731  (bar; dp/dt = +0.2)
FALLING = lambda t: 7.0 - 0.2 * t  # noqa: E731  (dp/dt = -0.2)
STORED = 0.5 * 0.2  # g/s that a pressure slope of 0.2 bar/s explains


@pytest.mark.parametrize(
    ("pressure", "difference"), [(RISING, -0.06), (FALLING, +0.06)], ids=["filling", "releasing"]
)
def test_a_difference_the_pressure_explains_teaches_nothing(pressure, difference) -> None:
    """A right model: the cup reads low while the puck fills (high while it releases) by less
    than the stored water - the trim stays exactly 1, it is not turned the other way."""
    ff = _ff(pressure)
    _sample(ff, NOW, _model(ff) + difference)
    assert ff.params.trim == 1.0 and ff.trim_updates == 0


@pytest.mark.parametrize(
    ("pressure", "sign", "gain"), [(RISING, -1.0, 0.5), (FALLING, 1.0, 0.75)], ids=["low", "high"]
)
def test_only_the_rest_of_a_larger_difference_is_learned(pressure, sign, gain) -> None:
    ff = _ff(pressure)
    mean = _model(ff)
    _sample(ff, NOW, mean + sign * 0.3)
    rest = sign * (0.3 - STORED)  # g/s the pressure does not explain
    assert ff.params.trim == pytest.approx(1.0 + gain * rest / mean, abs=1e-3)


@pytest.mark.parametrize(
    ("pressure", "sign", "gain"), [(FALLING, -1.0, 0.5), (RISING, 1.0, 0.75)], ids=["low", "high"]
)
def test_a_difference_against_the_pressure_is_learned_in_full(pressure, sign, gain) -> None:
    """The cup reads low although the line releases water (high although it stores some): the
    pressure explains nothing of it and takes nothing off."""
    ff = _ff(pressure)
    mean = _model(ff)
    _sample(ff, NOW, mean + sign * 0.3)
    assert ff.params.trim == pytest.approx(1.0 + gain * sign * 0.3 / mean)


@pytest.mark.parametrize(("error", "trim"), [(0.2, 1.0 + 0.75 * 0.2), (-0.2, 1.0 - 0.5 * 0.2)])
def test_a_steady_flow_corrects_a_wrong_model(error, trim) -> None:
    ff = _ff()
    _sample(ff, NOW, _model(ff) * (1.0 + error))
    assert ff.params.trim == pytest.approx(trim)


def _readings_before(ff, flow: float, slope: float) -> None:
    """Scale readings of the last 1.5 s that change by ``slope`` g/s per s up to ``flow``; they are
    rejected for the trim themselves (flow not steady) and still give the cup's slope."""
    for back in (1.5, 1.0, 0.5):
        assert _sample(ff, NOW - back, flow - slope * back, flow_steady=False) == "flow_moving"


@pytest.mark.parametrize(("sign", "gain"), [(-1.0, 0.5), (1.0, 0.75)], ids=["rising", "falling"])
def test_the_lag_of_a_moving_cup_flow_is_taken_off(sign, gain) -> None:
    """A cup flow that rises by 0.2 g/s per s reads 0.7 * 0.5 s * 0.2 = 0.07 g/s low (falling:
    high)."""
    slope, lag = -sign * 0.2, 0.7 * 0.5 * 0.2
    for difference, rest in ((0.05, 0.0), (0.27, 0.27 - lag)):
        ff = _ff()
        mean = _model(ff)
        flow = mean + sign * difference
        _readings_before(ff, flow, slope)
        _sample(ff, NOW, flow)
        assert ff.params.trim == pytest.approx(1.0 + gain * sign * rest / mean, abs=1e-6)


def test_the_cup_slope_spans_a_phase_change_and_a_pause() -> None:
    """The readings of the pause before (too low a flow to judge) belong to the slope."""
    ff = _ff()
    mean = _model(ff)
    for t, flow in ((10.5, 0.1), (11.0, 0.2), (11.5, 0.4)):
        assert _sample(ff, t, flow, phase=None, trim_ok=False) == "scale_flow_low"
    _sample(ff, NOW, mean - 0.3)  # a steeply rising cup: everything is explained
    assert ff.params.trim == 1.0


@pytest.mark.parametrize(
    "before",
    [(), ((11.5, 0.6),), ((8.0, 0.6), (8.5, 1.0), (9.0, 1.4))],
    ids=["no reading", "one reading", "readings older than 2 s"],
)
def test_without_enough_recent_readings_the_cup_slope_counts_as_0(before) -> None:
    ff = _ff()
    mean = _model(ff)
    for t, flow in before:
        _sample(ff, t, flow, flow_steady=False)
    _sample(ff, NOW, mean - 0.3)
    assert ff.params.trim == pytest.approx(1.0 - 0.5 * 0.3 / mean)


def test_nothing_is_taken_off_before_there_is_a_history() -> None:
    """Start of a brew, or no sensor value yet."""
    ff = fm.FlowFeedForward(fm.FlowParams(a=10.0))
    assert ff._unseen_flow(1.0, DELAY, SPAN) == 0.0  # noqa: SLF001
    for t in (0.9, 1.0):  # two pressure readings are no slope
        ff.observe_pressure(t, 2.0 + t)
        ff.record(t, POWER)
    assert ff._unseen_flow(1.0, DELAY, SPAN) == 0.0  # noqa: SLF001


@pytest.mark.parametrize("device", [False, True], ids=["sensor in HA", "device mode"])
def test_a_filling_puck_leaves_the_trim_of_both_paths_alone(device) -> None:
    """A whole profile run with a right model: the pressure rises by 0.15 bar/s, the pump follows
    the 3 g/s target and the cup gets 0.06 g/s less than it delivers. The stored water explains it
    (0.075 g/s). In device mode the power in effect is the device's own."""
    _id, params, _pump_min, _grid = MACHINES[0]
    pressure = lambda t: 2.0 + 0.15 * t  # noqa: E731
    rig = Rig(
        _profile(_power(100, 2.0), _flow(3.0, 40.0)), MACHINES[0], pressure=pressure,
        flow=lambda t: 0.0 if t < 3.0 else 2.94,
        **(
            {"device_mode": True, "flow_device": True,
             "device_power": lambda t: params.power_for(3.0, pressure(t))}
            if device else {}
        ),
    )
    rig.until(30.0)
    assert rig.run.drop_t is not None
    assert rig.run.flow_params.trim == pytest.approx(1.0, abs=0.004)
    if device:
        levels = [v for k, v in rig.run.device_flow()[1].items() if k.startswith("level")]
        assert levels == pytest.approx([1.0] * 3, abs=0.004)
