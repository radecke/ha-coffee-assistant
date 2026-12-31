"""Flow feed-forward (1.5.0b1, decision 0089) at the Home Assistant level.

Same harness as ``test_pressure_profiles_ha`` (scale frames on a controlled
clock, a fake pump ``number``, the pressure sensor as a plain ``sensor`` state
with the start sequence ``unknown`` -> numbers of the derived ESPHome fixture).
The pure level is in ``test_flow_feedforward.py``.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import profiles as pf  # noqa: E402

from conftest import Clock  # noqa: E402
from scale_sim import DeviceState  # noqa: E402
from test_device_mode import Device, _register  # noqa: E402
from test_integration import Scale  # noqa: E402
from test_pressure import ATTRS, SENSOR, START_SEQUENCE  # noqa: E402
from test_pressure_profiles_ha import _call, _setup_p, _tare, tclock  # noqa: E402, F401
from test_profiles_ha import _setup_profiles  # noqa: E402
from test_throttle_ha import Pump, _relay  # noqa: E402

FLOW_PROFILE = {
    "label": "Fluss 2",
    "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 2, "pump": 100},
        {"name": "Flow", "duration": 30, "pump": {"target": "flow", "flow": 2.0}},
    ],
}
CAPPED_PROFILE = {
    "label": "Fluss 2 Deckel",
    "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 2, "pump": 100},
        {"name": "Flow", "duration": 30, "pump": {"target": "flow", "flow": 2.0, "pressure": 3.0}},
    ],
}
# The keys of an entry of ``flow_phases`` in 1.4.3 (the record is additive).
FLOW_PHASE_KEYS = {"phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable"}
FULL_FLOW = 5.4
PUMP_MIN = 10.0


@pytest.fixture
def no_drive(monkeypatch) -> None:
    """The feed-forward alone: without the drive at a flow phase start (1.7.0b1, decision 0094),
    which has its own tests (``test_flow_drive_device.py``)."""
    monkeypatch.setattr(pf, "DRIVE_NEAR", 0.0)


def _put(hass: HomeAssistant, value: float | str) -> None:
    """A sensor state; ``force_update`` so that an equal value is an event too
    (a real sensor reports every sample)."""
    state = value if isinstance(value, str) else f"{value:.1f}"
    hass.states.async_set(SENSOR, state, dict(ATTRS), force_update=True)


async def _values(
    hass: HomeAssistant, clock: Clock, station, values, dt: float = 0.25, ticks: bool = True
) -> None:
    """One sensor value every ``dt`` s on the controlled clock and, after it, the
    clock tick of the run (``ticks``; the station's 0.25 s timer does not run
    in the test). No scale frame."""
    profiles = station.autostop.throttle.profiles
    for value in values:
        clock.t = round(clock.t + dt, 3)
        _put(hass, value)
        await hass.async_block_till_done(wait_background_tasks=True)
        if ticks:
            profiles.tick()
            await hass.async_block_till_done(wait_background_tasks=True)


async def _start(
    hass: HomeAssistant, entry, clock: Clock, *, profile: dict = FLOW_PROFILE, full_flow: float | None = FULL_FLOW,
    mode: str = "throttle", sensor: bool = True, device: bool = False, **extra: Any,
):
    """The station, a flow profile chosen and the pump fake (``device``: the pump
    device with its five pressure entities). Returns (station, pump, scale)."""
    station = await _setup_p(hass, entry, sensor=sensor, mode=mode, pump_min=PUMP_MIN, **extra)
    throttle = station.autostop.throttle
    if full_flow is not None:
        throttle.set_full_flow(full_flow)
    await _call(hass, "import_profile", {"profile": profile, "activate": True}, response=False)
    if device:
        _register(hass, entry)  # before the pump state exists: it takes the entity id ``PUMP``
    pump = Pump(hass, step=1.0)
    scale = Scale(station, clock)
    return station, pump, scale


def _run_of(station):
    current = station.autostop.throttle.profiles.current
    assert current is not None
    return current.run


def _expected(run, target: float) -> float:
    """The power the run's model gives for ``target`` at its filtered pressure."""
    return run.quantize(run.flow_params.power_for(target, run._ff.pressure))  # noqa: SLF001


async def _begin(hass: HomeAssistant, scale: Scale, clock: Clock, first: float | str = "unknown") -> None:
    _tare(scale)
    _put(hass, first)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)


# ---------------------------------------------------- stage 3, end to end


async def test_the_pump_follows_a_new_pressure_value_without_a_scale_frame(
    hass: HomeAssistant, entry, tclock, no_drive) -> None:
    """Start sequence ``unknown`` -> numbers. The flow phase gives the model power
    at the first number and again at every new value, with no scale frame
    between them."""
    station, pump, scale = await _start(hass, entry, tclock)
    await _begin(hass, scale, tclock)
    run = _run_of(station)
    assert run.ff_active and run.flow_params.a == FULL_FLOW
    assert pump.calls == [], "unknown: nothing to act on"
    # The fill phase (2 s at 100 %) with the first numbers of the sequence.
    await _values(hass, tclock, station, [START_SEQUENCE[1], START_SEQUENCE[2]] + [0.1] * 5)
    assert pump.calls == [], "the fill phase holds 100 %, the pump already is there"
    await _values(hass, tclock, station, [1.0])  # t = 2.0: the flow phase
    assert run.flow_phases[0]["source"] == "model"
    first = pump.percent
    assert first == pytest.approx(_expected(run, 2.0), abs=1e-6) and first < 100.0
    # A step of the pressure, one value at a time; no scale frame is sent.
    calls = len(pump.calls)
    seen = []
    for value in (3.0, 3.0, 4.0, 4.0, 5.0):
        await _values(hass, tclock, station, [value])
        assert pump.percent == pytest.approx(_expected(run, 2.0), abs=1e-6)
        seen.append(pump.percent)
    assert len(pump.calls) > calls
    assert seen[-1] > first, "more pressure: more power for the same flow"
    assert run.drop_t is None, "no weight was shown: the pump followed the sensor alone"


async def test_unknown_after_values_is_not_a_state_to_act_on(
    hass: HomeAssistant, entry, tclock, no_drive) -> None:
    station, pump, scale = await _start(hass, entry, tclock)
    await _begin(hass, scale, tclock, "0.0")
    run = _run_of(station)
    await _values(hass, tclock, station, [0.0] * 8 + [3.0, 3.5])
    held = pump.percent
    assert held == pytest.approx(_expected(run, 2.0), abs=1e-6)
    calls = len(pump.calls)
    for state in ("unknown", "unavailable", "unknown"):
        tclock.t = round(tclock.t + 0.25, 3)
        _put(hass, state)
        await hass.async_block_till_done(wait_background_tasks=True)
        station.autostop.throttle.profiles.tick()
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(pump.calls) == calls and pump.percent == held
    await _values(hass, tclock, station, [4.0])  # the first number after it
    assert pump.percent == pytest.approx(_expected(run, 2.0), abs=1e-6) and pump.percent != held


# ------------------------------------------------ the brew record (additive)


async def _shot(hass: HomeAssistant, scale: Scale, clock: Clock, *, seconds: float = 12.0,
                pressure=lambda s: min(4.0, 0.5 * s)) -> None:
    """A brew behind the relay: the dose, the relay, the timer, frames and sensor
    values at 10 Hz (the first sensor state is ``unknown``), then the relay off."""
    scale.weigh_dose(18.0)
    scale.station.async_set_brew_ready(True)
    _put(hass, START_SEQUENCE[0])
    t0 = clock.t
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    weight, started = 0.0, False
    for _ in range(round(seconds * 10)):
        s = clock.t - t0
        if not started and s >= 0.6:
            scale.status(DeviceState.TIMING)
            scale.timer_start = clock.t
            started = True
        if s >= 3.0:
            weight += 0.2
        if s >= 0.2:
            _put(hass, pressure(s))
            await asyncio.sleep(0)
        scale.run(0.1, round(weight, 1), 2.0 if s >= 3.0 else 0.0)
        await hass.async_block_till_done(wait_background_tasks=True)
    async def tail(count: int) -> None:
        for _ in range(count):  # the sensor goes on: it is not lost
            _put(hass, pressure(clock.t - t0))
            await asyncio.sleep(0)
            scale.run(0.1, weight + 0.4)
            await hass.async_block_till_done(wait_background_tasks=True)

    scale.frozen = scale.timer()
    await tail(50)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    await tail(10)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_stored_brew_has_the_flow_model_record(hass: HomeAssistant, entry, tclock) -> None:
    station, pump, scale = await _start(hass, entry, tclock)
    await _shot(hass, scale, tclock)
    brew = station.brews.last
    assert brew is not None
    record = brew["throttle"]
    model = record["flow_model"]
    assert [p["path"] for p in model["phases"]] == ["ff_ha"]
    assert model["phases"][0]["phase"] == 1
    assert model["phases"][0]["trim_start"] == 1.0
    assert {"phase", "path", "s_start", "trim_start", "trim_end"} <= set(model["phases"][0])
    assert model["params"]["a"] == FULL_FLOW
    assert {"slope", "gamma", "f_m", "s_lo", "s_hi", "trim", "trim_updates"} <= set(model["params"])
    assert set(model["bands"]) == {"vlo", "lo", "hi"} and set(model["bands"]["lo"]) == {"s", "scale", "q", "wq", "vq"}
    assert "entry" in model and "reason" in model and "skips" in model
    # a reason when nothing was learnable, or when learning was off although a band had its seconds
    assert (model["entry"] is None) == (model["reason"] is not None) or model["reason"] == "learning_off"
    # Additive: the entries of ``flow_phases`` have the keys of 1.4.3.
    assert [set(e) for e in record["flow_phases"]] == [FLOW_PHASE_KEYS]
    assert record["flow_phases"][0]["source"] == "model"
    assert record["controlled"] is True and record["applied"] is True
    assert pump.calls, "the pump was controlled"


async def test_without_the_flow_at_100_percent_nothing_of_it_is_active(
    hass: HomeAssistant, entry, tclock
) -> None:
    """No *Flow at 100 %* set: no model, the controller of 1.4.3, no ``flow_model``
    in the record, the sensor ticks no flow phase."""
    station, pump, scale = await _start(hass, entry, tclock, full_flow=None)
    assert station.autostop.throttle.flow_params() is None
    await _shot(hass, scale, tclock)
    run = station.autostop.throttle.profiles.last_run.run
    assert run.flow_params is None and not run.ff_active and run.flow_model_record() is None
    brew = station.brews.last
    assert "flow_model" not in brew["throttle"]
    assert [set(e) for e in brew["throttle"]["flow_phases"]] == [FLOW_PHASE_KEYS]
    assert brew["throttle"]["flow_phases"][0]["source"] != "model"


# --------------------------------------- stage 1 and 2: no sensor or no pump


async def test_stage_1_scale_only_has_no_feed_forward(hass: HomeAssistant, entry, tclock) -> None:
    """No pump entity, no sensor (the run only observes): unchanged."""
    await _setup_profiles(hass, entry, mode="observe", pump=False)
    station = entry.runtime_data
    station.autostop.throttle.set_full_flow(FULL_FLOW)
    await _call(hass, "import_profile", {"profile": FLOW_PROFILE, "activate": True}, response=False)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = _run_of(station)
    assert run.flow_params is None and not run.ff_active and not run.pressure_enabled
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_stage_2_pump_without_a_sensor_has_no_feed_forward(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A pump entity and the setting, but no sensor: the old controller, no record."""
    station, pump, scale = await _start(hass, entry, tclock, sensor=False)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = _run_of(station)
    assert not run.pressure_enabled and run.flow_params is None and not run.ff_active
    assert run.flow_model_record() is None
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


# ------------------------------------------------- the sensor ticks the run


async def test_a_sensor_value_ticks_a_flow_phase_with_the_feed_forward(
    hass: HomeAssistant, entry, tclock
) -> None:
    """``pressure_sample`` runs the profile at once in a flow phase when the
    feed-forward is active: one run of the profile per new value."""
    station, pump, scale = await _start(hass, entry, tclock)
    await _begin(hass, scale, tclock, "0.0")
    profiles = station.autostop.throttle.profiles
    await _values(hass, tclock, station, [0.5] * 8)  # the flow phase is on from 2 s
    run = profiles.current.run
    assert run.phase.flow is not None and run.ff_active
    with patch.object(profiles, "tick", wraps=profiles.tick) as tick:
        await _values(hass, tclock, station, [1.0, 1.5, 2.0], ticks=False)
    assert tick.call_count == 3
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_sensor_value_does_not_tick_a_flow_phase_of_the_old_controller(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Without *Flow at 100 %* the flow phase is the controller of 1.4.3: a sensor
    value does not run the profile (nothing in the phase needs the pressure)."""
    station, pump, scale = await _start(hass, entry, tclock, full_flow=None)
    await _begin(hass, scale, tclock, "0.0")
    profiles = station.autostop.throttle.profiles
    await _values(hass, tclock, station, [0.5] * 8)
    run = profiles.current.run
    assert run.phase.flow is not None and not run.ff_active
    with patch.object(profiles, "tick", wraps=profiles.tick) as tick:
        await _values(hass, tclock, station, [1.0, 1.5, 2.0], ticks=False)
    assert tick.call_count == 0
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_sensor_value_does_not_tick_after_the_sensor_was_lost(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, pump, scale = await _start(hass, entry, tclock)
    await _begin(hass, scale, tclock, "0.0")
    profiles = station.autostop.throttle.profiles
    await _values(hass, tclock, station, [0.5] * 8)
    for _ in range(12):  # silent for 3 s: lost for this shot
        tclock.t = round(tclock.t + 0.25, 3)
        profiles.tick()
    run = profiles.current.run
    assert run.pressure_lost and not run.ff_active
    with patch.object(profiles, "tick", wraps=profiles.tick) as tick:
        await _values(hass, tclock, station, [1.0, 1.5], ticks=False)
    assert tick.call_count == 0
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_lost_sensor_ends_the_ticks_and_holds_the_power(
    hass: HomeAssistant, entry, tclock, no_drive) -> None:
    """No value for PRESSURE_LOST_AFTER s: the run leaves the feed-forward, the
    power is held and the record says ``scale`` and when."""
    station, pump, scale = await _start(hass, entry, tclock)
    await _begin(hass, scale, tclock, "0.0")
    run = _run_of(station)
    await _values(hass, tclock, station, [0.5] * 8 + [3.0, 3.5, 4.0])
    held = pump.percent
    assert held == pytest.approx(_expected(run, 2.0), abs=1e-6)
    calls = len(pump.calls)
    profiles = station.autostop.throttle.profiles
    for _ in range(14):  # 3.5 s without a value
        tclock.t = round(tclock.t + 0.25, 3)
        profiles.tick()
        await hass.async_block_till_done(wait_background_tasks=True)
    assert not run.ff_active and run.pressure_lost
    assert pump.percent == held and len(pump.calls) == calls
    phase = run.flow_model_record()["phases"][0]
    assert phase["path"] == "scale" and phase["sensor_lost_t"] > 0
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


# ----------------------------------------------------------------- observe


async def test_observe_traces_the_model_power_and_does_not_touch_the_pump(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Mode ``observe``: no service call for the pump entity, the trace of the run
    holds the feed-forward points and the brew record has ``flow_model``."""
    station, pump, scale = await _start(hass, entry, tclock, mode="observe")
    await _shot(hass, scale, tclock)
    profiles = station.autostop.throttle.profiles
    run = profiles.last_run.run
    assert pump.calls == [], "the pump entity is untouched"
    assert pump.percent == 100.0
    flow_points = [p for p in run.trace if p[0] >= 2.0]
    assert len(flow_points) >= 3 and len({p[1] for p in flow_points}) >= 3
    assert all(p[1] < 100.0 for p in flow_points)
    brew = station.brews.last
    record = brew["throttle"]
    assert record["applied"] is False and record["controlled"] is False
    assert record["flow_model"]["phases"][0]["path"] == "ff_ha"
    assert record["power"], "the power trace is stored"
    assert [set(e) for e in record["flow_phases"]] == [FLOW_PHASE_KEYS]


# --------------------------------------------- (4a) device without flow entities


@pytest.mark.parametrize(("profile", "cap"), [(FLOW_PROFILE, False), (CAPPED_PROFILE, True)], ids=["no cap", "cap"])
async def test_device_mode_without_flow_entities_runs_the_feed_forward_in_home_assistant(
    hass: HomeAssistant, entry, tclock, profile, cap, no_drive) -> None:
    """The pump device has the five pressure entities and no flow ones: the flow
    phase stays in mode ``power`` (the pump number follows the feed-forward); a
    flow phase with a cap runs in mode ``cap``."""
    station, pump, scale = await _start(hass, entry, tclock, profile=profile, device=True)
    device = Device(hass)
    await _begin(hass, scale, tclock, "0.0")
    run = _run_of(station)
    assert run.device_mode and run.ff_active
    await _values(hass, tclock, station, [0.5] * 8 + [1.0, 1.5])
    assert run.phase.flow is not None
    assert pump.percent == pytest.approx(_expected(run, 2.0), abs=1e-6)
    modes = device.of("select.pump_mode")
    if cap:
        assert device.mode == "cap" and modes[-1] == "cap"
        assert device.of("number.pressure_cap")[-1] == 3.0
    else:
        assert device.mode == "power" and set(modes) <= {"power"}, "stays in power mode"
        assert "pressure" not in modes and "cap" not in modes
    assert run.flow_model_record()["phases"][0]["path"] == "ff_ha"
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power"
