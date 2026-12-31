"""Flow feed-forward (1.5.0b1, decision 0089) at the ``ProfileRun`` level.

No Home Assistant needed. The Home Assistant level is in
``test_flow_feedforward_ha.py``.

Time runs in steps of 1/8 s and the sensor gives a value every 1/4 s, so all
times are exact binary fractions and the pressure filter can be computed again
in the test without rounding noise.

Stage 2 (pump control without a pressure sensor) must stay byte-identical to
1.4.3. ``fixtures/flow_stage2_golden.json`` holds the output of fixed
simulations made by ``tools/make_flow_stage2_golden.py`` in the base tree
(release 1.4.3, commit e6a6bff); the test re-runs them here and compares with
``==``. To make the file again: copy the generator into a checkout of
e6a6bff and run it there with ``--write <path>``.
"""

from __future__ import annotations

import functools
import importlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from throttle_sim import Shot, pf, run_profile, tm  # noqa: E402

fm = importlib.import_module("coffee_pure.flow_model")

import make_flow_stage2_golden as golden  # noqa: E402

GOLDEN = Path(__file__).parent / "fixtures" / "flow_stage2_golden.json"
DT = 0.125  # s between updates
SENSOR_DT = 0.25  # s between sensor values

# Two machines (and a third with an entity minimum): (id, params, pump minimum, grid).
MACHINES = [
    ("a5.4-f10-step1", fm.FlowParams(a=5.4, f_m=10.0, f=10.0), 10.0, (0.0, 100.0, 1.0)),
    ("a10-f0-step2", fm.FlowParams(a=10.0, f_m=0.0, f=0.0), 0.0, (0.0, 100.0, 2.0)),
    (
        "a5.4-f20-entity-min-20",
        fm.FlowParams(a=5.4, slope=0.06, s_lo=1.1, s_hi=0.9, gamma=1.3, f_m=15.0, f=20.0),
        20.0,
        (20.0, 100.0, 2.0),
    ),
]
MACHINE_IDS = [m[0] for m in MACHINES]


# ------------------------------------------------------------------ helpers


@pytest.fixture
def no_drive(monkeypatch) -> None:
    """The feed-forward alone: without the drive at a flow phase start (1.7.0b1, decision 0094),
    which has its own tests (``test_flow_drive.py``)."""
    monkeypatch.setattr(pf, "DRIVE_NEAR", 0.0)


def _profile(*phases) -> pf.Profile:
    return pf.parse_profile({"label": "T", "type": "pro", "phases": list(phases)}, pressure=True)


def _flow(target: float, duration: float = 10.0, **pump) -> dict:
    return {"name": "Flow", "duration": duration, "pump": {"target": "flow", "flow": target, **pump}}


def _power(power: float, duration: float, name: str = "P") -> dict:
    return {"name": name, "duration": duration, "pump": power}


def _pressure_phase(pressure: float, duration: float, flow: float | None = None) -> dict:
    pump: dict = {"target": "pressure", "pressure": pressure}
    if flow is not None:
        pump["flow"] = flow
    return {"name": "Press", "duration": duration, "pump": pump}


class Rig:
    """A profile run fed like the integration does: an update every ``DT`` s,
    a sensor value every ``SENSOR_DT`` s (its age on the ticks between), the
    command in effect at once, optionally scale frames (weight and flow)."""

    def __init__(
        self,
        profile: pf.Profile,
        machine: tuple = MACHINES[0],
        *,
        model: bool = True,
        pressure_enabled: bool = True,
        pressure=lambda t: 4.0,
        flow=None,
        weight=None,
        apply: bool = True,
        device_power=None,
        **kwargs,
    ) -> None:
        _id, params, pump_min, grid = machine
        self.params = params
        self.run = pf.ProfileRun(
            profile,
            pump_min=pump_min,
            grid=tm.PowerGrid(*grid),
            model=tm.ThrottleModel(),
            dose=18.0,
            pressure_enabled=pressure_enabled,
            max_pressure=9.0,
            fast_flow=True,
            flow_model=params if model else None,
            **kwargs,
        )
        self.pressure_fn = pressure
        self.device_power_fn = device_power  # device mode: the device's real power (None: not read)
        self.flow_fn = flow  # None: no scale frames
        self.weight_fn = weight  # None: the integral of ``flow_fn``
        self.apply = apply
        self.n = -1  # the first update is at t = 0
        self.t = -DT
        self.power = 100.0
        self.w = 0.0
        self.offset = 0.0  # a jump of the weight (g)
        self.reading: float | None = None
        self.read_t = 0.0
        self.silence = False  # no new sensor value (the old one is passed on)
        self.lost = False
        self.commands: list[tuple[float, float]] = []
        self.filtered: float | None = None  # the pressure filter, computed again here
        self._f_t = 0.0
        self.new_reading = False
        self.updates = 0

    def step(self) -> float | None:
        self.n += 1
        self.t = self.n * DT
        self.new_reading = False
        if self.n % round(SENSOR_DT / DT) == 0 and not self.silence:
            self.reading = self.pressure_fn(self.t)
            self.read_t = self.t
            self.new_reading = True
            if self.filtered is None:
                self.filtered = self.reading
            else:
                dt = self.t - self._f_t
                self.filtered += dt / (fm.PRESSURE_TAU + dt) * (self.reading - self.filtered)
            self._f_t = self.t
        kw: dict = {}
        weight = flow = None
        if self.flow_fn is not None:
            flow = self.flow_fn(self.t)
            if self.weight_fn is not None:
                weight = self.weight_fn(self.t)
            else:
                self.w += flow * DT
                weight = round(self.w + self.offset, 3)
            kw = {"flow_fast": flow, "flow_span": 1.0}
        if self.device_power_fn is not None:
            kw["device_power"] = self.device_power_fn(self.t)
        new = self.run.update(
            self.t, weight, flow, self.power if self.apply else 100.0,
            fresh=self.flow_fn is not None,
            pressure=self.reading,
            pressure_age=self.t - self.read_t if self.reading is not None else None,
            pressure_lost=self.lost,
            **kw,
        )
        self.updates += 1
        if new is not None:
            self.commands.append((self.t, new))
            if self.apply:
                self.power = new
        return new

    def until(self, t_end: float) -> None:
        while self.t < t_end - 1e-9:
            self.step()

    def at(self, t_end: float) -> None:
        """Advance to ``t_end`` and stop (the last update ran at ``t_end``)."""
        self.until(t_end)

    def expected(self, target: float) -> float:
        """The quantised feed-forward power for ``target`` at the filtered
        pressure now, from the run's current parameters."""
        assert self.filtered is not None
        return self.run.quantize(self.run.flow_params.power_for(target, self.filtered))

    def commands_between(self, lo: float, hi: float) -> list[tuple[float, float]]:
        return [c for c in self.commands if lo - 1e-9 <= c[0] <= hi + 1e-9]


def _trim_times(rig: Rig) -> list[float]:
    """The times of the trim updates (a change of ``flow_params.trim``)."""
    times = []
    last = rig.run.flow_params.trim
    while rig.t < rig._end - 1e-9:  # noqa: SLF001
        rig.step()
        trim = rig.run.flow_params.trim
        if abs(trim - last) > 1e-12:
            times.append(rig.t)
            last = trim
    return times


def _run_trim(rig: Rig, seconds: float) -> list[float]:
    rig._end = seconds  # noqa: SLF001
    return _trim_times(rig)


def _scale(q: float, start: float = 3.0):
    """No flow until ``start``, then ``q`` g/s (the weight is its integral)."""
    return lambda t: 0.0 if t < start else q


# ------------------------------------------- (b) stage 3: acts at once


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_start_and_target_change_use_the_model_without_a_scale(machine, no_drive) -> None:
    """The start power of a flow phase comes from the model (source ``model``),
    with no scale frame at all. A phase with a new target gets the model power
    for it in the same update, whatever the size of the step."""
    _id, params, _min, _grid = machine
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 6.0), _flow(4.0, 6.0)), machine)
    rig.until(1.875)
    assert rig.run.flow_phases == []
    rig.step()  # t = 2.0: the flow phase starts
    assert rig.t == 2.0
    first = rig.run.flow_phases[0]
    assert first["source"] == "model"
    assert first["start_floored"] is False and first["flow_unreliable"] is None
    assert rig.power == rig.expected(2.0) == first["start_power"]
    rig.until(7.875)
    assert [c for c in rig.commands if 2.0 < c[0] < 8.0] == [], "a steady pressure: no command"
    before = rig.power
    new = rig.step()  # t = 8.0: the second flow phase
    assert rig.t == 8.0 and new is not None
    assert rig.run.flow_phases[1]["source"] == "model"
    assert rig.power == rig.expected(4.0)
    assert abs(rig.power - before) > pf.FLOW_STEP_MAX, "no step limit"
    assert rig.run.ff_active and rig.run.flow_params is not None


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_a_new_pressure_value_moves_the_power_at_once(machine) -> None:
    """A step of the pressure: the power follows at the first new value and at
    every new value after it, as ``power_for(target, filtered pressure)``. The
    ticks between two values (old reading) change nothing."""
    pressure = lambda t: 4.0 if t < 6.0 else 6.5  # noqa: E731
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 12.0)), machine, pressure=pressure)
    rig.until(5.875)
    steady = rig.power
    assert steady == rig.expected(2.0)
    new = rig.step()  # t = 6.0: the first new value
    assert rig.t == 6.0 and new is not None and new != steady
    assert new == rig.expected(2.0)
    changes = 1
    while rig.t < 10.0:
        rig.step()
        if rig.new_reading:
            assert rig.power == rig.expected(2.0), rig.t
        else:
            assert rig.commands[-1][0] != rig.t, "no new value: no command"
        changes += rig.commands[-1][0] == rig.t
    assert changes >= 2, "the filter converges over several values, each one acts"
    # The higher the pressure, the lower the flow at the same power: more power.
    assert rig.power > steady


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_the_1_4_3_controller_waits_for_the_scale_the_model_does_not(machine) -> None:
    """The same step of the pressure with a scale that shows the flow 1.5 s late:
    the feed-forward acts in the update of the first new value, the controller
    of 1.4.3 (no model) only after its flow shows the change."""
    _id, params, pump_min, grid = machine
    plant = fm.FlowParams(a=params.a, slope=params.slope, s_lo=params.s_lo, s_hi=params.s_hi,
                          gamma=params.gamma, f_m=params.f_m, f=params.f)
    results = {}
    for model in (True, False):
        state = {"power": 100.0}
        history: list[tuple[float, float]] = []
        pressure = lambda t: 4.0 if t < 6.0 else 6.5  # noqa: E731

        def flow(t: float, state=state, history=history) -> float:
            true = plant.flow(state["power"], pressure(t)) if t >= 2.0 else 0.0
            history.append((t, true))
            seen = [q for ts, q in history if ts <= t - 1.5]
            return seen[-1] if seen else 0.0

        rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 14.0)), machine, model=model,
                  pressure=pressure, flow=flow)
        # The true flow follows the power at once; the scale shows it 1.5 s late.
        while rig.t < 12.0:
            state["power"] = rig.power
            rig.step()
        results[model] = rig
    new, old = results[True], results[False]
    assert new.run.flow_phases[0]["source"] == "model"
    assert old.run.flow_phases[0]["source"] != "model"
    assert any(abs(t - 6.0) < 1e-9 for t, _ in new.commands), "the model acts at t = 6.0"
    later_old = [t for t, _ in old.commands if t > 6.0]
    assert later_old and later_old[0] >= 6.0 + 1.0, "1.4.3 waits for the scale"


# ------------------------------------------------------------- (c) the cap


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_cap_gives_the_lower_of_feed_forward_and_cap_loop(machine) -> None:
    """A flow phase with a pressure cap: far below the cap the command is the
    feed-forward value; above the cap it is lower than that."""
    pressure = lambda t: 0.5 if t < 3.0 else 4.0  # noqa: E731
    rig = Rig(_profile(_flow(3.0, 20.0, pressure=2.0)), machine, pressure=pressure)
    rig.until(2.875)
    assert rig.run.ff_active
    ff = rig.expected(3.0)
    assert rig.power == ff, "pressure far below the cap: the feed-forward value"
    assert rig.run.flow_phases[0]["source"] == "model"
    low = []
    while rig.t < 8.0:
        rig.step()
        if rig.t >= 3.0 and rig.new_reading:
            low.append((rig.power, rig.expected(3.0)))
        assert rig.power <= rig.expected(3.0) + 1e-9, "never above the feed-forward value"
    assert low and all(power < ff_power for power, ff_power in low), "above the cap: below it"
    assert rig.power >= rig.run.quantize(0.0) and rig.power >= machine[2]


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_cap_below_the_feed_forward_value_is_a_ceiling_not_a_wait(machine) -> None:
    """With the pressure over the cap the cap loop acts on every new value (no
    wait for the scale): the command falls within one second."""
    rig = Rig(_profile(_flow(3.0, 20.0, pressure=2.0)), machine, pressure=lambda t: 3.5)
    rig.until(1.0)
    assert rig.power < rig.expected(3.0)
    assert len(rig.commands) >= 2


# ----------------------------------------------------- (d) the in-shot trim


def test_no_trim_before_the_first_drops() -> None:
    """With a scale flow shown but no weight yet (``drop_t`` not set) the trim
    stays at 1; it starts only after the first drops."""
    weight = lambda t: 0.0 if t < 10.0 else 0.4 * (t - 10.0)  # noqa: E731
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 60.0)), flow=lambda t: 3.0, weight=weight)
    times = _run_trim(rig, 9.5)
    assert rig.run.drop_t is None and times == []
    assert rig.run.flow_model_record()["phases"][0]["trim_end"] == 1.0
    rig._end = 30.0  # noqa: SLF001
    times = _trim_times(rig)
    assert rig.run.drop_t is not None and rig.run.drop_t >= 10.0
    assert times and times[0] > rig.run.drop_t
    assert rig.run.flow_params.trim > 1.0, "the scale shows more than the model: trim up"


def test_the_trim_moves_the_model_flow_toward_the_scale_flow() -> None:
    """An upward trim update applies 0.75 of the relative error (``TRIM_GAIN_UP``,
    1.7.0b7; half of it before), the power for the target then follows the new trim.
    Pressure and scale flow are constant here: nothing is stored or lagging."""
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 60.0)), flow=_scale(3.0))
    rig.until(5.875)
    assert rig.run.flow_params.trim == 1.0
    rig.until(7.0)
    trim = rig.run.flow_params.trim
    # the scale shows 3.0 g/s, the model 2.0: 1 + 0.75 * (3.0 / 2.0 - 1) = 1.375
    assert trim == pytest.approx(1.0 + 0.75 * (3.0 / 2.0 - 1.0), abs=0.01)
    rig.until(8.0)
    assert rig.power == rig.expected(2.0)
    assert rig.power < rig.run.quantize(rig.params.power_for(2.0, rig.filtered)), "a higher trim: less power"


def test_no_trim_after_a_weight_jump_in_the_window() -> None:
    """A jump of the weight (the scale's timer button) keeps the trim from
    updating while it is in the estimate's window; without it the update comes."""
    def make(jump: bool) -> tuple[Rig, list[float]]:
        rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 60.0)), flow=_scale(3.0))
        times: list[float] = []
        last = 1.0
        while rig.t < 16.0:
            if jump and abs(rig.t + DT - 9.5) < 1e-9:
                rig.offset = 6.0  # +6 g in one frame
            rig.step()
            if abs(rig.run.flow_params.trim - last) > 1e-12:
                times.append(rig.t)
                last = rig.run.flow_params.trim
        return rig, times

    plain, plain_times = make(False)
    jumped, jumped_times = make(True)
    assert any(abs(t - 10.0) < 1e-9 for t in plain_times), "control run: an update at 10 s"
    # The pair of frames (9.375, 9.5) is in the window (1 s span + 0.3 s) until 9.375 + 1.3.
    window = [t for t in jumped_times if 9.5 <= t <= 9.375 + 1.3]
    assert window == [], jumped_times
    assert jumped_times, "the trim resumes after the window"
    assert any(9.375 + 1.3 < t < 11.5 for t in jumped_times), "and resumes right after it"


@pytest.mark.parametrize(
    ("name", "flow", "pressure", "until"),
    [
        ("scale flow below the gate", lambda t: 0.0 if t < 3.0 else 0.4, lambda t: 4.0, 30.0),
        # The flow ramps 0.4 g/s per s: never flat.
        ("flow moving", lambda t: 0.0 if t < 3.0 else 1.0 + 0.4 * (t - 3.0), lambda t: 4.0, 14.0),
        # The pressure ramps 1 bar/s: the model power and pressure move.
        ("pressure moving", lambda t: 0.0 if t < 3.0 else 3.0, lambda t: min(8.0, 1.0 + (t - 2.0)), 9.0),
    ],
)
def test_no_trim_outside_steady_windows(name, flow, pressure, until) -> None:
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 60.0)), flow=flow, pressure=pressure)
    times = _run_trim(rig, until)
    assert rig.run.drop_t is not None, name
    assert times == [], (name, times)
    assert rig.run.flow_params.trim == 1.0
    assert sum(rig.run._ff_skips.values()) > 0  # noqa: SLF001


@pytest.mark.parametrize(
    ("scale_flow", "bound"), [(5.0, fm.TRIM_MAX), (0.7, fm.TRIM_MIN)], ids=["upper", "lower"]
)
def test_the_trim_stays_inside_its_bounds(scale_flow, bound) -> None:
    """A scale flow far from the model (2.5 or 0.35 times the target) drives the
    trim to its bound and no further, in the record as well."""
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 100.0)), flow=_scale(scale_flow))
    seen = []
    while rig.t < 60.0:
        rig.step()
        seen.append(rig.run.flow_params.trim)
    assert all(fm.TRIM_MIN - 1e-12 <= trim <= fm.TRIM_MAX + 1e-12 for trim in seen)
    assert rig.run.flow_params.trim == bound
    record = rig.run.flow_model_record()
    assert record["phases"][0]["trim_end"] == round(bound, 4)
    assert record["params"]["trim"] == round(bound, 4)
    assert record["params"]["trim_updates"] >= 1


def test_record_shows_the_trim_at_start_and_end_of_each_phase() -> None:
    """Per flow phase ``trim_start`` and ``trim_end``; the second phase starts
    with the trim the first one ended with."""
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 14.0), _flow(2.5, 14.0)), flow=_scale(3.0))
    rig.until(30.0)
    phases = rig.run.flow_model_record()["phases"]
    assert [p["phase"] for p in phases] == [1, 2]
    assert phases[0]["trim_start"] == 1.0
    assert phases[0]["trim_end"] > 1.0
    assert phases[1]["trim_start"] == phases[0]["trim_end"]
    assert phases[1]["trim_end"] >= phases[1]["trim_start"]
    assert {p["path"] for p in phases} == {"ff_ha"}


# ------------------------------------------------- (f) the sensor is lost


def _after_loss(rig: Rig, lost_at: float):
    rig.until(lost_at - DT)
    rig.lost = True
    return rig.step()


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_lost_sensor_holds_the_power_and_the_pressure_is_ignored(machine) -> None:
    """After a loss the last feed-forward power is held, and later values of
    the pressure do not move it. The record changes to ``scale`` with the time."""
    pressure = lambda t: 4.0 if t < 8.0 else 7.0  # noqa: E731
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 20.0)), machine, pressure=pressure)
    rig.until(5.0)
    held = rig.power
    assert held == rig.expected(2.0)
    assert rig.run.flow_model_record()["phases"][0]["path"] == "ff_ha"
    assert _after_loss(rig, 6.0) is None
    assert not rig.run.ff_active
    rig.until(15.0)
    assert rig.power == held
    assert rig.commands_between(6.0, 15.0) == []
    record = rig.run.flow_model_record()["phases"][0]
    assert record["path"] == "scale" and record["sensor_lost_t"] == 6.0


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_after_a_loss_only_the_scale_controller_changes_the_power(machine) -> None:
    """The scale shows 1 g/s for a target of 2 g/s. After the loss the old
    controller continues from the held power, after its wait, step by step."""
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 40.0)), machine, flow=_scale(1.0, 0.0))
    rig.until(5.0)
    held_before = rig.power
    rig.until(7.0)
    held = rig.power
    last_change = rig.commands[-1][0] if rig.commands else 0.0
    lost = rig.t + DT
    assert _after_loss(rig, lost) is None
    assert rig.power == held
    wait = rig.run._flow_wait()  # noqa: SLF001
    rig.until(25.0)
    after = [c for c in rig.commands if c[0] >= lost]
    assert after, "the scale controller acts on the error"
    assert after[0][0] >= last_change + wait - 1e-9, "only after its wait"
    previous = held
    for _t, power in after:
        assert abs(power - previous) <= pf.FLOW_STEP_MAX + max(2.0, rig.run.grid.step) + 1e-9
        previous = power
    assert after[0][1] > held, "no jump back to a start power: it continues from the held power"
    assert held_before > 0


def test_lost_sensor_without_a_scale_holds_forever() -> None:
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 40.0)), pressure=lambda t: 3.0 + 0.2 * t)
    rig.until(6.0)
    assert _after_loss(rig, 6.5) is None
    held = rig.power
    rig.until(30.0)
    assert rig.power == held and rig.commands_between(6.5, 30.0) == []


def test_stale_pressure_holds_the_power_until_a_fresh_value() -> None:
    """A value that is too old to act on (``pressure_age``) holds the power, a
    new phase included; the next fresh value gives the model power again."""
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 6.0), _flow(4.0, 12.0)),
              pressure=lambda t: 4.0 if t < 6.0 else 7.5)
    rig.until(6.0)
    held = rig.power
    rig.silence = True  # the sensor stays quiet, its last value (4 bar at 5.75 s) is passed on
    rig.reading = 4.0
    rig.until(7.5)
    assert rig.run.pressure_stale and rig.run.ff_active
    assert rig.power == held and rig.commands_between(6.125, 7.5) == []
    rig.until(8.5)  # the second flow phase starts at 8.0 with a stale value
    assert rig.run.pressure_stale
    assert rig.power == held, "held: the phase change does not act on a stale value"
    assert rig.run.flow_phases[1]["source"] != "model"
    rig.silence = False
    rig.until(8.75)  # a fresh value
    assert not rig.run.pressure_stale
    assert rig.power == rig.expected(4.0) and rig.power != held


# ------------------------------------------------------ (g) stage 2: no change


def test_stage_1_scale_only_has_no_model() -> None:
    """Stage 1 (a scale, no pump entity, no sensor): nothing of the feed-forward."""
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 6.0)), model=False, pressure_enabled=False,
              pressure=lambda t: None, flow=_scale(2.0, 0.0))
    rig.until(8.0)
    run = rig.run
    assert not run.ff_active and run.flow_params is None and run.flow_model_record() is None
    assert run.flow_phases[0]["source"] != "model"
    assert set(run.flow_phases[0]) == {
        "phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable"}


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_a_model_without_a_pressure_sensor_is_inactive(machine) -> None:
    """``flow_model`` given but ``pressure_enabled`` False: no feed-forward, no
    record, and the same commands as a run without a model."""
    def commands(model: bool) -> list[tuple[float, float]]:
        rig = Rig(
            _profile(_power(100, 2.0), _flow(2.0, 8.0, pressure=3.0), _flow(3.0, 8.0)),
            machine, model=model, pressure_enabled=False, pressure=lambda t: 4.0 + (t > 7),
            flow=lambda t: 0.0 if t < 3.0 else 2.0 + 0.1 * (t % 3),
        )
        rig.until(18.0)
        if model:
            assert not rig.run.ff_active and rig.run.flow_model_record() is None
            assert rig.run.flow_params is None
            assert all(e["source"] != "model" for e in rig.run.flow_phases)
        return rig.commands

    assert commands(True) == commands(False)
    assert commands(True), "the control run did act"


@pytest.mark.parametrize(
    "profile_kind", ["flow after pause", "flow with cap", "step", "flow limit", "power"]
)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_model_without_a_pressure_sensor_gives_the_same_shot(monkeypatch, profile_kind, seed) -> None:
    """``run_profile`` with ``flow_model`` given to every run but no pressure
    sensor: the same applied commands as without a model, for several profiles."""
    scenario = golden.PROFILES[profile_kind]
    base = golden.run_scenario(scenario, seed)
    # A partial keeps the signature (the simulator looks for ``full_flow`` in it).
    with_model = functools.partial(pf.ProfileRun, flow_model=fm.FlowParams(a=5.4, f_m=10.0, f=10.0))
    monkeypatch.setattr(pf, "ProfileRun", with_model)
    created: list = []
    modelled = golden.run_scenario(scenario, seed, created)
    assert created and all(r.flow_params is None and not r.ff_active for r in created)
    assert modelled == base
    assert base["applied"] or profile_kind == "power", "the control profile commanded something"


def test_golden_stage_2_is_identical_to_1_4_3() -> None:
    """No pressure sensor, new code: the output of the fixed simulations equals
    the golden file made in the base tree (1.4.3, commit e6a6bff)."""
    stored = json.loads(GOLDEN.read_text())
    now = json.loads(json.dumps(golden.scenarios()))
    assert sorted(now) == sorted(stored)
    for name in stored:
        assert now[name] == stored[name], name


def test_golden_file_has_the_scenarios_the_spec_names() -> None:
    stored = json.loads(GOLDEN.read_text())
    names = " ".join(stored)
    for kind in ("flow after pause", "flow with cap", "step", "flow limit"):
        assert kind in names
    assert any(name.startswith("flow_phase_one") for name in stored)
    assert any(name.startswith("flow_latency_step_one") for name in stored)
    assert sum(1 for name in stored if name.startswith("run_profile")) >= 8


# ------------------------------------------------------------ (i) observe


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_observe_run_still_traces_the_model_power(machine, no_drive) -> None:
    """The caller does not write the commands (observe: the power in effect
    stays 100 %): the run still computes the feed-forward and its trace holds
    the model power points, the same as those of a run that applies them."""
    pressure = lambda t: 4.0 if t < 6.0 else 6.0  # noqa: E731
    profile = _profile(_power(100, 2.0), _flow(2.0, 6.0), _flow(3.0, 6.0))
    seen = Rig(profile, machine, pressure=pressure, apply=False)
    seen.until(14.0)
    applied = Rig(_profile(_power(100, 2.0), _flow(2.0, 6.0), _flow(3.0, 6.0)), machine, pressure=pressure)
    applied.until(14.0)
    assert seen.power == 100.0, "nothing was written"
    trace = seen.run.trace
    flow_points = [p for p in trace if p[0] >= 2.0]
    assert len(flow_points) >= 4
    assert flow_points[0] == [2.0, seen.run.quantize(seen.params.power_for(2.0, 4.0))]
    assert trace == applied.run.trace
    assert any(p[0] >= 8.0 and p[1] != flow_points[0][1] for p in trace), "the second phase's power"
    assert seen.run.flow_phases[0]["source"] == "model"


# ------------------------------------------ (4a) device mode, firmware without flow entities


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_device_mode_without_flow_entities_keeps_the_device_in_power_mode(machine, no_drive) -> None:
    """A pump device with the five pressure entities only: the feed-forward runs
    in Home Assistant, the device stays in mode ``power``, or ``cap`` where the
    phase has a cap, and the command follows the feed-forward."""
    rig = Rig(_profile(_power(100, 2.0), _flow(2.0, 6.0), _flow(3.0, 8.0, pressure=2.5)),
              machine, device_mode=True, pressure=lambda t: 1.0)
    rig.until(1.875)
    assert rig.run.device_setpoint() == ("power", None, None)
    rig.until(2.0)
    assert rig.run.ff_active and rig.run.flow_phases[0]["source"] == "model"
    assert rig.run.device_setpoint() == ("power", None, None)
    assert rig.power == rig.expected(2.0)
    rig.until(7.875)
    assert rig.run.device_setpoint() == ("power", None, None)
    rig.until(8.0)
    assert rig.run.device_setpoint() == ("cap", None, 2.5)
    assert rig.power == rig.expected(3.0), "the device caps the pressure; the command is the feed-forward"
    rig.until(12.0)
    assert rig.run.device_setpoint() == ("cap", None, 2.5)
    assert rig.run.flow_model_record()["phases"][0]["path"] == "ff_ha"


# ------------------------------------------------------ (4b) the device hook


def test_flow_device_hook_marks_the_path_and_hands_out_the_params() -> None:
    """``flow_device=True``: the path of the record is ``ff_device`` and
    ``flow_params`` is the model as it stands, the in-shot trim included."""
    rig = Rig(_profile(_power(100, 1.0), _flow(2.0, 40.0)), flow=_scale(3.0), flow_device=True)
    assert rig.run.flow_device
    start = rig.run.flow_params
    assert isinstance(start, fm.FlowParams) and start.trim == 1.0 and start.a == rig.params.a
    rig.until(30.0)
    now = rig.run.flow_params
    assert now.trim > 1.0 and now.trim == rig.run._ff.params.trim  # noqa: SLF001
    assert (now.a, now.slope, now.gamma, now.f_m, now.f) == (
        start.a, start.slope, start.gamma, start.f_m, start.f)
    record = rig.run.flow_model_record()
    assert [p["path"] for p in record["phases"]] == ["ff_device"]
    assert record["phases"][0]["trim_end"] == round(now.trim, 4)
    # The run still computes the power (trace, hold after a lost sensor).
    assert rig.run.trace and rig.run.flow_phases[0]["source"] == "model"


def test_flow_device_needs_a_model() -> None:
    rig = Rig(_profile(_flow(2.0, 5.0)), model=False, flow_device=True)
    assert not rig.run.flow_device and rig.run.flow_params is None


# ---------------------------------------------- the flow limit of a pressure phase


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_flow_limit_is_a_ceiling_at_the_feed_forward_power(machine) -> None:
    """The flow limit of a pressure phase becomes a power ceiling: the feed-forward
    power for the limit, computed at every new pressure value."""
    _id, params, pump_min, _grid = machine
    rig = Rig(_profile(_power(100, 1.0), _pressure_phase(9.0, 20.0, flow=2.0)), machine,
              pressure=lambda t: 5.0 if t < 8.0 else 6.5)
    rig.until(6.0)
    ceiling = rig.run._flim  # noqa: SLF001
    assert ceiling is not None
    ff = params.power_for(2.0, rig.filtered)
    assert ceiling == pytest.approx(pf.profile_percent(ff, pump_min), abs=1e-6)
    assert rig.power <= rig.run.quantize(ff) + 1e-9
    rig.until(12.0)
    assert rig.run._flim > ceiling  # noqa: SLF001 - more pressure, more power for the same flow


# ------------------------------- fix round 1 (R1, R7, R8): the power in effect is the device's


def _capped_device_rig(real: float, pressure: float, *, with_power: bool = True, machine=MACHINES[0]):
    """Device mode flow, a phase with a cap: the device's cap loop holds the real power at ``real``
    % (the pressure at the cap); the plant follows the model exactly at that real power."""
    params = machine[1]
    q = params.flow(real, pressure)
    rig = Rig(
        _profile(_power(100, 2.0), _flow(3.0, 40.0, pressure=pressure)), machine,
        pressure=lambda t: pressure, flow=lambda t: 0.0 if t < 3 else q,
        device_mode=True, flow_device=True,
        device_power=(lambda t: real) if with_power else None,
    )
    return rig, q


def test_r1_device_flow_with_an_acting_cap_the_history_holds_the_device_power() -> None:
    """The device caps the pump (40 % real) below the feed-forward the run computes: the model history,
    the trim and the levels go by the real power, not by the run's own uncapped power."""
    rig, _q = _capped_device_rig(40.0, 2.0)
    rig.until(40.0)
    run = rig.run
    history = {round(h[1], 6) for h in run._ff._history}  # noqa: SLF001
    assert history == {40.0}, "the power in effect is the device's real power"
    assert run.flow_params.trim == pytest.approx(1.0, abs=0.02)
    levels = {k: v for k, v in run.device_flow()[1].items() if k.startswith("level")}
    assert levels and all(v > 0.9 for v in levels.values()), levels  # not driven to the clamp 0.5


def test_r1_without_the_real_power_the_run_would_wind_the_trim_down() -> None:
    """The control: the same plant without the device's number (the old behaviour of mode flow) drives
    the trim to its clamp - the reason the real power is read in mode flow."""
    rig, _q = _capped_device_rig(40.0, 2.0, with_power=False)
    rig.until(40.0)
    assert rig.run.flow_params.trim < 0.8


def test_r1_the_power_trace_follows_the_device_in_mode_flow() -> None:
    rig, _q = _capped_device_rig(40.0, 2.0)
    rig.until(20.0)
    flow_part = [p for t, p in rig.run.trace if t >= 2.0]
    assert flow_part and set(flow_part) == {40.0}, "the trace shows the device's power, not the run's wish"


def test_r1_the_band_sums_use_the_device_power() -> None:
    """Cap between 4 and 6 bar: the lower band is learned from the real power (scale flow / unit flow
    at the real power gives the band factor), not from the run's uncapped feed-forward."""
    machine = MACHINES[0]
    params = machine[1]
    rig, q = _capped_device_rig(40.0, 5.0)
    rig.until(40.0)
    sums = rig.run._ff.sums  # noqa: SLF001
    assert sums.seconds["lo"] > 3.0
    unit = sums.unit["lo"] / sums.seconds["lo"]
    scale = sums.scale["lo"] / sums.seconds["lo"]
    assert scale == pytest.approx(q, abs=1e-6)
    assert unit == pytest.approx(params.unit_flow(40.0, 5.0), abs=1e-6)


def test_r8_the_upper_limit_cuts_the_low_band_too() -> None:
    """A maximum pressure below 6.5 bar: nothing above max - 0.5 is learned, in neither band."""
    assert fm.BandSums.band_of(5.8, 5.5) is None
    assert fm.BandSums.band_of(5.4, 5.5) == "lo"
    assert fm.BandSums.band_of(4.5, 3.9) is None
    assert fm.BandSums.band_of(7.0, 8.0) == "hi" and fm.BandSums.band_of(8.2, 8.0) is None


def test_r7_a_sensor_lost_while_the_ha_cap_acts_continues_from_the_power_sent() -> None:
    """HA's own cap (no device) limits the feed-forward wish; when the sensor is lost the scale
    controller goes on from the capped power that was sent - no jump up to the wish."""
    machine = MACHINES[0]
    rig = Rig(
        _profile(_power(100, 2.0), _flow(3.0, 60.0, pressure=3.0)), machine,
        pressure=lambda t: 5.0, flow=lambda t: 0.0 if t < 3 else 1.5,
    )
    rig.until(12.0)
    run = rig.run
    assert run._wish is not None and run._wish > rig.power + 3.0, "the cap holds the power below the wish"  # noqa: SLF001
    sent = rig.power
    lost_at = rig.t + DT
    _after_loss(rig, lost_at)
    rig.until(lost_at + 12.0)
    after = [c for c in rig.commands if c[0] >= lost_at]
    assert after, "the scale controller acts (1.5 g/s for 3 g/s)"
    assert after[0][1] <= sent + pf.FLOW_STEP_MAX + max(2.0, run.grid.step), after[:3]


# ------------------- the lowest band learns only where the flow is steered


def _band_seconds(profile, pressure: float, until: float = 40.0) -> tuple[dict, float, Rig]:
    rig = Rig(profile, pressure=lambda t: pressure, flow=_scale(3.0))
    rig.until(until)
    ff = rig.run._ff  # noqa: SLF001
    assert ff is not None and rig.run.drop_t is not None
    return dict(ff.sums.seconds), ff.vlo_other_seconds, rig


@pytest.mark.parametrize("name", ["power", "bloom"])
def test_the_lowest_band_learns_nothing_from_a_power_phase(name) -> None:
    """Preinfusion, bloom and pause run on after the first drops (a steady scale
    flow at 1 to 3 bar): their ticks are not the pump delivering a steered flow."""
    seconds, other, rig = _band_seconds(_profile(_power(60, 60.0, name)), 2.0)
    assert seconds["vlo"] == 0.0 and other > 0.0
    record = rig.run.flow_model_record()
    assert record["entry"] is None and record["reason"] == "vlo_other_phase"


def test_the_lowest_band_learns_from_a_flow_phase_at_the_same_pressure() -> None:
    seconds, other, rig = _band_seconds(_profile(_flow(3.0, 60.0)), 2.0)
    assert seconds["vlo"] > 0.0 and other == 0.0
    assert rig.run.flow_model_record()["entry"] is not None


def test_the_lowest_band_learns_from_a_pressure_phase_only_with_a_flow_limit() -> None:
    # The sensor shows 2 bar under a target of 8 bar: the pump runs at its limit.
    free, other_free, _ = _band_seconds(_profile(_pressure_phase(8.0, 60.0)), 2.0)
    limited, other_limited, _ = _band_seconds(_profile(_pressure_phase(8.0, 60.0, flow=3.0)), 2.0)
    assert free["vlo"] == 0.0 and other_free > 0.0
    assert limited["vlo"] > 0.0 and other_limited == 0.0


@pytest.mark.parametrize("pressure,band", [(5.0, "lo"), (7.0, "hi")])
def test_the_upper_bands_learn_from_every_phase(pressure, band) -> None:
    for profile in (_profile(_power(60, 60.0)), _profile(_flow(3.0, 60.0))):
        seconds, other, _ = _band_seconds(profile, pressure)
        assert seconds[band] > 0.0 and other == 0.0
