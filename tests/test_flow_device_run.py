"""Stage 4 of the flow feed-forward on the pump device (1.5.0b1): a profile with a flow phase runs
through ``ProfileControl`` against the fake ``psm_pump`` device.

* 4b: firmware with the eight flow numbers - the device computes the feed-forward: the maximum
  pressure, the seven model parameters, the target flow, then the mode ``flow`` last; record path
  ``ff_device``; the mode goes back to power at the end.
* 4a: firmware with the five base entities only - Home Assistant's own feed-forward (``ff_ha``).
* 3 / 2: no device / no pressure sensor - the paths of before.

The unique id formats are those of the two tested Home Assistant versions (2026.5: version 1,
2026.12: version 3).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import async_fire_time_changed  # noqa: E402

from custom_components.coffee_assistant import const, pressure_device  # noqa: E402
from custom_components.coffee_assistant.flow_model import FlowParams  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from test_device_mode import MAC, V1, V3, V1_SUB, V3_SUB, Device, _register, _station  # noqa: E402
from test_flow_device import PARAM_IDS, _register_flow  # noqa: E402
from test_integration import Scale  # noqa: E402
from test_pressure_profiles_ha import _drive, _put_sensor, _tare, tclock  # noqa: E402, F401
from test_throttle_ha import PUMP, Pump, _relay  # noqa: E402

FLOW = {
    "label": "F", "type": "pro",
    "phases": [{"name": "A", "duration": 30, "pump": {"target": "flow", "flow": 2.0}}],
}
FLOW_CAP = {
    "label": "F", "type": "pro",
    "phases": [{"name": "A", "duration": 30, "pump": {"target": "flow", "flow": 2.0, "pressure": 5}}],
}
# A power phase, then a flow phase that gets there over a 4 s transition.
POWER_THEN_FLOW = {
    "label": "F", "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 3, "pump": 100},
        {"name": "A", "duration": 30, "pump": {"target": "flow", "flow": 2.0},
         "transition": {"type": "linear", "duration": 4}},
    ],
}
MAX = "number.max_pressure"
FLOW_NUMBERS = {f"number.{oid}": oid for oid in (const.PRESSURE_DEVICE_FLOW_TARGET[0], *PARAM_IDS)}
FORMATS = [V1, V3, V1_SUB, V3_SUB]
FORMAT_IDS = ["unique id v1 (HA 2026.5)", "unique id v3 (HA 2026.12)", "v1 sub device", "v3 sub device"]
RUN_LOGGER = "custom_components.coffee_assistant"


class FlowDevice(Device):
    """The fake pump device with the flow numbers: records every write, echoes the numbers back and
    shows the mode that was set (``refuse``: it keeps mode power)."""

    def __init__(self, hass: HomeAssistant, *, numbers: bool = True) -> None:
        super().__init__(hass)
        if numbers:
            for entity in (*FLOW_NUMBERS, MAX):
                hass.states.async_set(entity, "unknown")  # the start sequence: unknown, then a value
        inner = hass.services.async_services()["number"]["set_value"].job.target
        self.numbers = numbers

        async def set_value(call: ServiceCall) -> None:
            entity = call.data["entity_id"]
            if numbers and (entity in FLOW_NUMBERS or entity == MAX):
                if self.fail:
                    raise RuntimeError("device unavailable")
                self.calls.append(("number", entity, float(call.data["value"])))
                hass.states.async_set(entity, str(float(call.data["value"])))
                return
            await inner(call)

        hass.services.async_register("number", "set_value", set_value)

    def order(self) -> list[str]:
        """The entities written, in order (mode select by its entity id)."""
        return [entity for _, entity, _ in self.calls]


async def _rig(
    hass: HomeAssistant, entry, tclock, profile: dict = FLOW, *, fmt: str = V1, flow: bool = True,
    device: bool = True, sensor: bool = True, full_flow: float | None = 5.4, **extra: Any,
):
    station = await _station(hass, entry, profile, **({} if sensor else {"sensor": False}), **extra)
    throttle = station.autostop.throttle
    if full_flow is not None:
        throttle.set_full_flow(full_flow)  # the option "Flow at 100 %": the model is on
    if device:
        _register(hass, entry, fmt=fmt)
        if flow:
            _register_flow(hass, entry, fmt)
            registry = er.async_get(hass)
            registry.async_get_or_create(  # the optional seventh entity (1.4.0b5)
                "number", "esphome",
                fmt.format(mac=MAC, type="number", oid="max_pressure", name="Max pressure"),
                config_entry=entry, device_id=registry.async_get(PUMP).device_id,
                suggested_object_id="max_pressure",
            )
    pump = Pump(hass, step=1.0)
    dev = FlowDevice(hass, numbers=device and flow) if device else None
    scale = Scale(station, tclock)
    _tare(scale)
    if sensor:
        _put_sensor(hass, "unknown")  # the start sequence of the sensor
        await hass.async_block_till_done()
        _put_sensor(hass, 0.0)
        await hass.async_block_till_done()  # the monitor has seen it, fresh, before the shot starts
    return station, throttle, pump, dev, scale


def _pressure(s: float, pump: Pump) -> float:
    """A plant: the pressure rises with the shot time and settles."""
    return min(6.0, 0.5 + 2.0 * s)


async def _start(hass: HomeAssistant, throttle) -> Any:
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    return throttle.profiles.current


def _model_values(throttle) -> dict[str, float]:
    return {
        const.PRESSURE_DEVICE_FLOW_KEYS[k]: v for k, v in throttle.flow_params().device_values().items()
    }




async def _brew(hass, throttle, scale, tclock, pump, *, seconds: float = 3.0, pressure=_pressure) -> Any:
    run = await _start(hass, throttle)
    assert run is not None
    await _drive(hass, scale, tclock, pump, seconds=seconds, pressure=pressure)
    return run


def _selects(dev: FlowDevice) -> list[str]:
    return [v for d, _, v in dev.calls if d == "select"]


async def _whole_shot(hass: HomeAssistant, scale: Scale, tclock, pump: Pump, *, seconds: float = 8.0,
    station_has_sensor: bool = True,
) -> None:
    """A brew behind the relay (a stored brew record): dose, timer, a flowing scale, relay off."""
    from scale_sim import DeviceState  # noqa: PLC0415

    scale.weigh_dose(18.0)
    scale.station.async_set_brew_ready(True)
    t0 = tclock.t
    if station_has_sensor:
        _put_sensor(hass, 0.5)  # the sensor reports before the relay: a fresh value at the phase start
        await hass.async_block_till_done()
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    weight, started = 0.0, False
    while tclock.t - t0 < seconds:
        s = tclock.t - t0
        if not started and s >= 0.6:
            scale.status(DeviceState.TIMING)
            scale.timer_start = tclock.t
            started = True
        if s >= 3.0:
            weight += 0.2
        if station_has_sensor:
            _put_sensor(hass, _pressure(s, pump))
            await asyncio.sleep(0)
        scale.run(0.1, round(weight, 1), 2.0 if s >= 3.0 else 0.0)
        await hass.async_block_till_done(wait_background_tasks=True)
    scale.frozen = scale.timer()
    for _ in range(6):  # the timer stops, the weight settles; the sensor keeps reporting
        if station_has_sensor:
            _put_sensor(hass, 6.0)
            await asyncio.sleep(0)
        scale.run(1, weight + 0.4)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    scale.run(1, weight + 0.4)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


def _flow_record(station) -> list[dict[str, Any]]:
    return station.brews.last["throttle"]["flow_model"]["phases"]


# ------------------------------------------------------------------ (4b) firmware with flow


@pytest.mark.parametrize("fmt", FORMATS, ids=FORMAT_IDS)
async def test_4b_the_device_gets_the_model_then_the_target_then_the_mode(
    hass: HomeAssistant, entry, tclock, fmt: str
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, fmt=fmt)
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert run.device is not None and run.device.entities.flow is not None
    assert run.run.flow_device
    expected = _model_values(throttle)
    assert expected == pytest.approx(
        {const.PRESSURE_DEVICE_FLOW_KEYS[k]: v for k, v in FlowParams(
            a=5.4, s_lo=1.0, s_hi=1.0, gamma=throttle.model.gamma, f_m=throttle.model_min,
            f=throttle.pump_min).device_values().items()})
    # The maximum pressure, the eight parameters (the levels last), the cap of the phase (none: 0),
    # the target flow, and the mode flow LAST.
    assert dev.order() == [
        "number.max_pressure", *(f"number.{oid}" for oid in PARAM_IDS),
        "number.pressure_cap", "number.target_flow", "select.pump_mode",
    ]
    assert len(PARAM_IDS) == 8 and PARAM_IDS[-3:] == ["flow_level_low", "flow_level_high", "flow_level_very_low"]
    written = {e.removeprefix("number."): v for d, e, v in dev.calls if d == "number"}
    assert written["max_pressure"] == pytest.approx(run.run.max_pressure)
    for oid in PARAM_IDS:
        assert written[oid] == pytest.approx(expected[oid], abs=0.0006), oid
    assert dev.calls[-3:] == [
        ("number", "number.pressure_cap", 0.0), ("number", "number.target_flow", 2.0),
        ("select", "select.pump_mode", "flow"),
    ]
    assert dev.mode == "flow" and run.device.mode == "flow"
    assert run.run.flow_model_phases[0]["path"] == "ff_device"


async def test_4b_the_record_path_is_ff_device_and_the_mode_goes_back_to_power(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    await _whole_shot(hass, scale, tclock, pump)
    assert dev.mode == "power" and dev.of("number.pressure_cap")[-1] == 0.0
    assert _selects(dev) == ["flow", "power"]
    assert throttle.device_restore is None
    assert [p["path"] for p in _flow_record(station)] == ["ff_device"]


async def test_4b_a_failing_reset_is_retried_and_then_sets_power_and_no_cap(
    hass: HomeAssistant, entry, tclock, caplog: pytest.LogCaptureFixture
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    await _brew(hass, throttle, scale, tclock, pump)
    dev.fail = True
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert dev.mode == "flow" and throttle.device_restore is not None
    dev.fail = False
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=40))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert dev.mode == "power" and throttle.device_restore is None
    assert dev.calls[-2:] == [("select", "select.pump_mode", "power"), ("number", "number.pressure_cap", 0.0)]
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "device mode could not" in r.message]
    assert len(warnings) == 1


async def test_4b_a_second_tick_with_the_same_values_writes_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    await _brew(hass, throttle, scale, tclock, pump, seconds=1.0)
    first = list(dev.calls)
    assert first and first[-1] == ("select", "select.pump_mode", "flow")
    await _drive(hass, scale, tclock, pump, seconds=5.0, pressure=lambda s, p: 4.0)
    assert dev.calls == first


async def test_4b_a_pressure_change_makes_no_write_to_the_device(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The model's pressure input is in the device (its own sensor): Home Assistant sends the
    parameters once and the target per change, not the pressure or a power."""
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    await _brew(hass, throttle, scale, tclock, pump, seconds=1.0)
    first = list(dev.calls)
    await _drive(hass, scale, tclock, pump, seconds=4.0, pressure=lambda s, p: 2.0 + s)
    await _drive(hass, scale, tclock, pump, seconds=2.0, pressure=lambda s, p: 9.0 - s)
    assert dev.calls == first
    assert set(dev.order()) - {"number.pressure_cap"} == {
        "number.max_pressure", *FLOW_NUMBERS, "select.pump_mode"}


async def test_4b_home_assistant_keeps_its_own_power_on_the_pump_while_the_device_runs_mode_flow(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Decided (decisions.md, T2 part 2): the run keeps computing the same feed-forward and writes
    it to the pump number; the device ignores that number in mode flow. It keeps the trace, the hold
    after a lost sensor and the fallback after a refusal coherent."""
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    await _brew(hass, throttle, scale, tclock, pump, seconds=1.0)
    assert dev.mode == "flow"
    count = len(pump.calls)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 2.0 + s)
    assert len(pump.calls) > count  # follows the pressure, as the device does
    assert dev.mode == "flow"  # and the device is not asked again


async def test_4b_the_levels_go_at_most_once_a_second_and_the_others_not_at_all(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    run = await _brew(hass, throttle, scale, tclock, pump, seconds=2.0)
    ff = run.run._ff  # noqa: SLF001
    low, high = "number.flow_level_low", "number.flow_level_high"
    vlo = "number.flow_level_very_low"
    assert dev.of(low) == [1.0] and dev.of(high) == [1.0] and dev.of(vlo) == [1.0]
    n = len(dev.calls)
    ff.params = ff.params.with_trim(1.1)  # the in-shot trim moves: all three levels move together
    await _drive(hass, scale, tclock, pump, seconds=0.5, pressure=lambda s, p: 4.0)
    assert dev.of(low) == [1.0, 1.1] and dev.of(high) == [1.0, 1.1] and dev.of(vlo) == [1.0, 1.1]
    assert len(dev.calls) == n + 3
    ff.params = ff.params.with_trim(1.2)  # 0.5 s after the last write: held back
    await _drive(hass, scale, tclock, pump, seconds=0.4, pressure=lambda s, p: 4.0)
    assert dev.of(low) == [1.0, 1.1] and dev.of(high) == [1.0, 1.1]
    await _drive(hass, scale, tclock, pump, seconds=0.7, pressure=lambda s, p: 4.0)  # a second has passed
    assert dev.of(low) == [1.0, 1.1, 1.2] and dev.of(high) == [1.0, 1.1, 1.2]
    assert [e for e in dev.order()[n:] if e not in (low, high, vlo)] == []  # the other parameters stay
    n = len(dev.calls)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 4.0)  # unchanged: nothing
    assert len(dev.calls) == n


async def test_4b_a_pressure_cap_of_the_phase_goes_to_the_device_before_the_target(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, FLOW_CAP)
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert dev.mode == "flow" and run.run.flow_device
    assert dev.of("number.pressure_cap") == [5.0]
    order = dev.order()
    assert order.index("number.pressure_cap") < order.index("number.target_flow") < order.index("select.pump_mode")
    assert order[-1] == "select.pump_mode" and dev.calls[-1][2] == "flow"
    assert dev.of("number.target_flow") == [2.0]


async def test_4b_a_transition_runs_in_mode_power_with_homeassistants_ramp_and_then_flow(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, POWER_THEN_FLOW)
    run = await _start(hass, throttle)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=_pressure)  # the power phase
    assert run.run.index == 1 or run.run.index == 0
    n_before = len(pump.calls)
    await _drive(hass, scale, tclock, pump, seconds=3.5, pressure=_pressure)  # inside the transition
    assert run.run.index == 1 and not run.run._flow_reached  # noqa: SLF001
    assert "flow" not in _selects(dev) and dev.mode == "power"
    assert "number.target_flow" not in dev.order()
    ramp = pump.calls[n_before:]
    assert len(set(ramp)) >= 3 and ramp == sorted(ramp, reverse=True), ramp  # Home Assistant's ramp
    await _drive(hass, scale, tclock, pump, seconds=2.0, pressure=_pressure)  # complete
    assert run.run._flow_reached  # noqa: SLF001
    assert dev.mode == "flow" and dev.calls[-1] == ("select", "select.pump_mode", "flow")
    order = dev.order()
    assert order.index("number.flow_model_a") < order.index("number.target_flow") < len(order) - 1
    assert run.run.flow_model_phases[0]["path"] == "ff_device"


async def test_4b_a_refused_mode_flow_falls_back_to_homeassistants_power_and_warns_once(
    hass: HomeAssistant, entry, tclock, caplog: pytest.LogCaptureFixture
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock)
    dev.refuse = True  # the device keeps mode power (state not changed)
    run = await _start(hass, throttle)
    assert run is not None
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=_pressure)
    assert run.run.flow_device and run.run.flow_model_phases[0]["path"] == "ff_device"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=pressure_device.MODE_CONFIRM_AFTER + 1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not run.run.flow_device
    assert run.run.flow_model_phases[0]["path"] == "ff_ha"
    selects = _selects(dev).count("flow")
    n = len(pump.calls)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 2.0 + s)
    assert len(pump.calls) > n  # Home Assistant's own power goes on
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _selects(dev).count("flow") == selects  # not asked again
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "refused mode" in r.message]
    assert len(warnings) == 1
    record = run.run.flow_model_record()
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [p["path"] for p in record["phases"]] == ["ff_ha"]
    assert record["phases"][0]["device_refused_t"] > 0


# ------------------------------------------------------------------ (4a) firmware without flow


@pytest.mark.parametrize("fmt", FORMATS, ids=FORMAT_IDS)
async def test_4a_without_flow_numbers_homeassistant_runs_the_feedforward_in_mode_power(
    hass: HomeAssistant, entry, tclock, fmt: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=RUN_LOGGER)
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, fmt=fmt, flow=False)
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert run.device is not None and run.device.entities.flow is None
    assert not run.run.flow_device and run.run.ff_active
    assert dev.order() == [] or set(dev.order()) <= {
        "number.pressure_cap", "select.pump_mode"}, dev.order()
    assert dev.mode == "power" and "flow" not in _selects(dev)
    assert pump.calls  # Home Assistant's feed-forward writes the power
    assert run.run.flow_model_phases[0]["path"] == "ff_ha"
    noted = [r for r in caplog.records if "firmware without the pump mode flow" in r.message]
    assert len(noted) == 1 and noted[0].levelname == "DEBUG"
    assert not [
        r for r in caplog.records if r.levelno >= logging.WARNING and r.name.startswith(RUN_LOGGER)
    ]


async def test_4a_a_phase_with_a_pressure_cap_runs_in_mode_cap(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, FLOW_CAP, flow=False)
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert run.device.entities.flow is None
    assert dev.mode == "cap" and dev.of("number.pressure_cap")[0] == 5.0
    assert not [e for e in dev.order() if e.startswith("number.flow") or e == "number.target_flow"]
    assert run.run.flow_model_phases[0]["path"] == "ff_ha" and pump.calls


# ------------------------------------------------------------------ (3) no device, (2) no sensor


async def test_3_without_device_entities_the_path_is_ff_ha(hass: HomeAssistant, entry, tclock) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, device=False)
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert run.device is None and not run.run.flow_device and run.run.ff_active
    assert run.run.flow_model_phases[0]["path"] == "ff_ha"
    assert pump.calls


@pytest.mark.parametrize("with_device", [False, True], ids=["no device", "device with flow numbers"])
async def test_2_without_a_pressure_sensor_there_is_no_model_and_nothing_changes(
    hass: HomeAssistant, entry, tclock, with_device: bool
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, sensor=False, device=with_device)
    run = await _brew(hass, throttle, scale, tclock, pump, pressure=lambda s, p: None)
    assert run.run.flow_params is None and run.run.flow_model_record() is None
    assert not run.run.flow_device and not run.run.ff_active
    assert run.run.flow_model_phases == []
    if dev is not None:
        assert not [e for e in dev.order() if e.startswith("number.flow") or e == "number.target_flow"]
        assert "flow" not in _selects(dev)
    await _whole_shot(hass, scale, tclock, pump, station_has_sensor=False)
    assert "flow_model" not in station.brews.last["throttle"]


@pytest.mark.parametrize(
    ("flow", "device", "path"),
    [(True, True, "ff_device"), (False, True, "ff_ha"), (False, False, "ff_ha")],
    ids=["4b flow numbers", "4a five entities", "3 no device"],
)
async def test_the_stored_brew_record_names_the_path(
    hass: HomeAssistant, entry, tclock, flow: bool, device: bool, path: str
) -> None:
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, flow=flow, device=device)
    await _whole_shot(hass, scale, tclock, pump)
    record = station.brews.last["throttle"]["flow_model"]
    assert [p["path"] for p in record["phases"]] == [path]
    if dev is not None:
        assert dev.mode == "power"  # set back at the end of the brew



async def test_r1_in_mode_flow_the_power_in_effect_is_the_controller_power(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Fix round 1: the device's own cap loop may limit the pump below the run's feed-forward; the
    run reads ``Controller power`` in mode flow too (``ProfileControl._device_power``), and the model
    history and the trace go by that number."""
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, FLOW_CAP)
    hass.states.async_set("sensor.controller_power", "35", {"unit_of_measurement": "%"})
    run = await _brew(hass, throttle, scale, tclock, pump, seconds=1.0)
    assert dev.mode == "flow"
    hass.states.async_set("sensor.controller_power", "35", {"unit_of_measurement": "%"})
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 5.0)
    assert throttle.profiles._device_power(throttle.profiles.current) == 35.0  # noqa: SLF001
    history = {round(h[1], 3) for h in run.run._ff._history if h[0] >= 2.0}  # noqa: SLF001
    assert history == {35.0}
    assert run.run.trace[-1][1] == 35.0  # the trace follows the device, not the run's own wish


@pytest.mark.parametrize("state", ["unknown", "unavailable"])
async def test_r2_in_mode_flow_without_a_controller_power_nothing_is_recorded_or_learned(
    hass: HomeAssistant, entry, tclock, state: str
) -> None:
    """Fix round 2 (N3): ``Controller power`` unknown or unavailable in mode flow. Home Assistant's own
    feed-forward power is then not what the pump gets, so the model takes no history point, no trim
    sample and no band tick (the skip is counted as ``no_device_power``); with the number back it
    records again."""
    station, throttle, pump, dev, scale = await _rig(hass, entry, tclock, FLOW_CAP)
    hass.states.async_set("sensor.controller_power", "35", {"unit_of_measurement": "%"})
    run = await _brew(hass, throttle, scale, tclock, pump, seconds=1.0)
    assert dev.mode == "flow"
    ff = run.run._ff  # noqa: SLF001
    hass.states.async_set("sensor.controller_power", state)
    recorded = len(ff._history)  # noqa: SLF001
    seconds_before = dict(ff.sums.seconds)
    trims = ff.trim_updates
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 5.0)
    assert len(ff._history) == recorded  # noqa: SLF001
    assert ff.sums.seconds == seconds_before and ff.trim_updates == trims
    assert run.run._ff_skips.get("no_device_power", 0) > 0  # noqa: SLF001
    assert 35.0 in {h[1] for h in ff._history}  # noqa: SLF001
    hass.states.async_set("sensor.controller_power", "40", {"unit_of_measurement": "%"})
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=lambda s, p: 5.0)
    assert len(ff._history) > recorded and ff._history[-1][1] == 40.0  # noqa: SLF001
