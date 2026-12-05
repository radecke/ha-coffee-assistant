"""Device mode of the pressure control (1.2.0a3, D31/D32/D34 of the run
latenz-druckgeraet): a pump device with the entities of the ESPHome component
``psm_pump`` regulates pressure phases and caps itself, Home Assistant sends
mode, target pressure and cap.

The unique id formats are those of ``aioesphomeapi.build_unique_id`` of the two
tested Home Assistant versions (decision D34): version 1 ``<mac>-<type>-<object
id>`` (2026.5), version 3 ``<mac>/<device id>/<type>/<name>`` (2026.12).
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import async_fire_time_changed  # noqa: E402

from custom_components.coffee_assistant import const  # noqa: E402
from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.pressure_device import (  # noqa: E402
    DeviceEntities,
    DeviceLink,
    Setpoint,
    detect,
    object_id_of_name,
    object_id_of_unique_id,
)
from custom_components.coffee_assistant.profiles import ProfileRun, parse_profile  # noqa: E402
from test_integration import Scale  # noqa: E402
from test_pressure_profiles_ha import (  # noqa: E402
    _call,
    _drive,
    _put_sensor,
    _setup_p,
    _tare,
    tclock,  # noqa: F401
)
from test_throttle_ha import PUMP, PUMPS, Pump, _relay  # noqa: E402

# Real registry entries of the pump device (HA 2026.12.0 host, read 2026-12-05,
# decision D73): upper case MAC with colons; version 3 carries the display name.
MAC = "B8:BB:11:13:4D:98"
V1 = "{mac}-{type}-{oid}"
V3 = "{mac}/0/{type}/{name}"
V1_SUB = "{mac}-{type}-{oid}@2"
V3_SUB = "{mac}/2/{type}/{name}"
# Other entries of the same MAC and device (other platforms or other names).
NOISE = (
    ("sensor", "esphome", "{mac}/0/sensor/Tatsächlicher Anteil", "{mac}-sensor-tats_chlicher_anteil"),
    ("sensor", "esphome", "{mac}/0/sensor/WLAN-Signal", "{mac}-sensor-wlan_signal"),
    ("binary_sensor", "esphome", "{mac}/0/binary_sensor/Nulldurchgang vorhanden",
     "{mac}-binary_sensor-nulldurchgang_vorhanden"),
    ("switch", "esphome", "{mac}/0/switch/Probelauf ZC-Simulation", "{mac}-switch-probelauf_zc_simulation"),
    ("device_tracker", "fritz", "{mac}_tracker", "{mac}_tracker"),
    ("sensor", "fritz", "{mac}", "{mac}"),
)
IDS = {
    "pump_mode": ("select", "select.pump_mode"),
    "target_pressure": ("number", "number.target_pressure"),
    "pressure_cap": ("number", "number.pressure_cap"),
    "pressure": ("sensor", "sensor.pressure"),
    "controller_power": ("sensor", "sensor.controller_power"),
}
HOLD = {
    "label": "Hold 6", "type": "pro",
    "phases": [{"name": "Hold", "duration": 40, "pump": {"target": "pressure", "pressure": 6}}],
}
RAMP = {
    "label": "Ramp", "type": "pro",
    "phases": [
        {"name": "Pre", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "Ramp", "duration": 12, "pump": {"target": "pressure", "pressure": 9},
         "transition": {"type": "linear", "duration": 6}},
    ],
}
CAPPED = {
    "label": "Capped", "type": "pro",
    "phases": [{"name": "A", "duration": 30, "pump": {"target": "flow", "flow": 2.0, "pressure": 7}}],
}


def _register(
    hass: HomeAssistant, entry, *, fmt: str = V1, skip: str | None = None,
    device: bool = True, platform: str = "esphome", pump_on_device: bool = True,
) -> None:
    """The pump device with its entities in the registries."""
    devices, registry = dr.async_get(hass), er.async_get(hass)
    dev = devices.async_get_or_create(
        config_entry_id=entry.entry_id, connections={(dr.CONNECTION_NETWORK_MAC, MAC.lower())}
    )
    other = devices.async_get_or_create(
        config_entry_id=entry.entry_id, connections={(dr.CONNECTION_NETWORK_MAC, "11:22:33:44:55:66")}
    )
    pump_device = dev.id if pump_on_device else other.id
    registry.async_get_or_create(
        "number", "esphome", fmt.format(mac=MAC, type="number", oid="pumpenleistung", name="Pumpenleistung"),
        config_entry=entry, device_id=pump_device if device else None, suggested_object_id="pump_power",
    )
    v3 = fmt in (V3, V3_SUB)
    for domain, noise_platform, uid3, uid1 in NOISE:
        registry.async_get_or_create(
            domain, noise_platform, (uid3 if v3 else uid1).format(mac=MAC),
            config_entry=entry, device_id=dev.id,
        )
    for oid, (domain, entity_id) in IDS.items():
        if oid == skip:
            continue
        name = const.PRESSURE_DEVICE_NAMES[const.PRESSURE_DEVICE_OBJECT_IDS.index(oid)]
        registry.async_get_or_create(
            domain, platform, fmt.format(mac=MAC, type=domain, oid=oid, name=name),
            config_entry=entry, device_id=dev.id, suggested_object_id=oid,
        )


class Device:
    """The fake psm_pump device: records the calls to its entities."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, str, Any]] = []
        self.fail = False
        self.refuse = False  # no valid sensor on the device: it keeps its mode
        self.mode = "power"
        self.pump_when_mode_set: list[tuple[str, str]] = []  # (mode, pump power state)
        hass.states.async_set("select.pump_mode", "power")
        pump_handler = hass.services.async_services()["number"]["set_value"].job.target

        async def set_value(call: ServiceCall) -> None:
            entity = call.data["entity_id"]
            if entity in ("number.target_pressure", "number.pressure_cap"):
                if self.fail:
                    raise RuntimeError("device unavailable")
                self.calls.append(("number", entity, float(call.data["value"])))
                return
            await pump_handler(call)

        async def select_option(call: ServiceCall) -> None:
            if self.fail:
                raise RuntimeError("device unavailable")
            self.calls.append(("select", call.data["entity_id"], call.data["option"]))
            state = hass.states.get(PUMP)
            self.pump_when_mode_set.append((call.data["option"], state.state if state else "?"))
            if self.refuse and call.data["option"] != "power":
                return  # the select shows the mode that still holds (no state change)
            self.mode = call.data["option"]
            hass.states.async_set("select.pump_mode", self.mode)

        hass.services.async_register("number", "set_value", set_value)
        hass.services.async_register("select", "select_option", select_option)

    def of(self, entity: str) -> list[Any]:
        return [v for _, e, v in self.calls if e == entity]


async def _station(hass, entry, profile: dict, **extra):
    station = await _setup_p(hass, entry, profile=None, pump_min=10.0, **extra)
    await _call(hass, "import_profile", {"profile": profile}, response=False)
    station.autostop.throttle.select_profile(profile["label"])
    await hass.async_block_till_done()
    return station


# ------------------------------------------------------------- detection


@pytest.mark.parametrize(
    "fmt", [V1, V3, V1_SUB, V3_SUB],
    ids=["unique id v1 (HA 2026.5)", "unique id v3 (HA 2026.12)", "v1 sub device", "v3 sub device"],
)
async def test_detection_in_both_unique_id_formats(hass: HomeAssistant, entry, fmt: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry, fmt=fmt)
    found = detect(hass, PUMP)
    assert found == DeviceEntities(
        mode="select.pump_mode", target="number.target_pressure", cap="number.pressure_cap",
        pressure="sensor.pressure", power="sensor.controller_power",
    )


async def test_detection_needs_all_five_the_same_device_and_esphome(
    hass: HomeAssistant, entry
) -> None:
    await _setup_p(hass, entry)
    for oid in const.PRESSURE_DEVICE_OBJECT_IDS:
        for e in list(er.async_get(hass).entities):
            if e.startswith(("select.", "number.target", "number.pressure", "sensor.")):
                er.async_get(hass).async_remove(e)
        _register(hass, entry, skip=oid)
        assert detect(hass, PUMP) is None, oid  # one missing
    for e in list(er.async_get(hass).entities):
        if e.startswith(("select.", "number.", "sensor.pressure", "sensor.controller")):
            er.async_get(hass).async_remove(e)
    _register(hass, entry, platform="mqtt")
    assert detect(hass, PUMP) is None  # not the ESPHome integration
    for e in list(er.async_get(hass).entities):
        if e.startswith(("select.", "number.", "sensor.pressure", "sensor.controller")):
            er.async_get(hass).async_remove(e)
    _register(hass, entry, pump_on_device=False)
    assert detect(hass, PUMP) is None  # the pump entity is on another device
    for e in list(er.async_get(hass).entities):
        if e.startswith(("select.", "number.", "sensor.pressure", "sensor.controller")):
            er.async_get(hass).async_remove(e)
    _register(hass, entry, device=False)
    assert detect(hass, PUMP) is None  # the pump entity has no device
    assert detect(hass, None) is None and detect(hass, "number.nope") is None


async def test_a_disabled_entity_is_missing(hass: HomeAssistant, entry) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    assert detect(hass, PUMP) is not None
    er.async_get(hass).async_update_entity(
        "sensor.controller_power", disabled_by=er.RegistryEntryDisabler.USER
    )
    assert detect(hass, PUMP) is None


def test_the_unique_id_parser_and_the_names() -> None:
    assert object_id_of_unique_id("B8:BB:11:13:4D:98-select-pump_mode") == ("select", "pump_mode")
    assert object_id_of_unique_id("B8:BB:11:13:4D:98-number-pressure_cap@3") == ("number", "pressure_cap")
    assert object_id_of_unique_id("B8:BB:11:13:4D:98/0/sensor/Controller power") == (
        "sensor", "controller_power")
    # HA's own tests (esphome/test_entity.py) use these two shapes
    assert object_id_of_unique_id("11:22:33:44:55:AA-binary_sensor-my") == ("binary_sensor", "my")
    assert object_id_of_unique_id("11:22:33:44:55:AA/0/binary_sensor/my") == ("binary_sensor", "my")
    assert object_id_of_unique_id("B8:BB:11:13:4D:98/0/sensor/Tatsächlicher Anteil") == (
        "sensor", "tats_chlicher_anteil")
    assert object_id_of_unique_id("B8:BB:11:13:4D:98_tracker") is None
    assert object_id_of_unique_id("B8:BB:11:13:4D:98") is None
    assert object_id_of_unique_id("not an esphome id") is None
    assert object_id_of_unique_id(None) is None
    assert [object_id_of_name(n) for n in const.PRESSURE_DEVICE_NAMES] == list(
        const.PRESSURE_DEVICE_OBJECT_IDS)
    assert const.PRESSURE_DEVICE_OBJECT_IDS == (
        "pump_mode", "target_pressure", "pressure_cap", "pressure", "controller_power")


# ---------------------------------------------------------- the run


async def test_pressure_phase_in_device_mode_sets_target_then_mode_and_resets(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and profiles.current.device is not None
    assert profiles.attributes()["pressure_device"]["mode"] == "select.pump_mode"
    # The target goes first, then the mode.
    assert device.calls[0] == ("number", "number.target_pressure", 6.0)
    assert device.calls[1] == ("select", "select.pump_mode", "pressure")
    assert device.mode == "pressure"
    n_pump = len(pump.calls)
    # Home Assistant's own loop does not run: whatever the sensor says, the pump
    # power number is left alone in the pressure phase.
    await _drive(hass, scale, tclock, pump, seconds=4.0, pressure=lambda s, p: 2.0 + s)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 9.5)
    assert len(pump.calls) == n_pump
    assert device.of("number.target_pressure") == [6.0]
    # The shot ends: the device goes back to power with no cap, the store knows
    # until it worked.
    assert station.autostop.throttle.device_restore is not None
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power" and device.of("number.pressure_cap")[-1] == 0.0
    assert station.autostop.throttle.device_restore is None
    assert pump.percent == 100.0  # never touched: a pressure phase leaves the power number alone


async def test_the_setpoints_of_a_ramp_follow_it_step_by_step(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, RAMP)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=14.0, pressure=lambda s, p: 3.0 + s * 0.4)
    targets = device.of("number.target_pressure")
    assert targets[0] == 3.0 and targets[-1] == 9.0
    ramp = [t for t in targets if t > 3.0]
    assert len(ramp) >= 8 and ramp == sorted(ramp), ramp  # a step every 0.2 s, rising
    assert all(b - a >= 0.05 - 1e-9 for a, b in zip(ramp, ramp[1:]))
    assert device.of("select.pump_mode") == ["pressure"] or device.of("select.pump_mode")[0] == "pressure"


async def test_a_cap_runs_in_mode_cap_with_the_flow_controllers_power(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    scale = Scale(station, tclock)
    scale.station.async_set_brew_ready(True)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ("select", "select.pump_mode", "cap") in device.calls
    assert device.of("number.pressure_cap")[0] == 7.0
    # Cap first, mode after it.
    assert device.calls.index(("number", "number.pressure_cap", 7.0)) < device.calls.index(
        ("select", "select.pump_mode", "cap"))
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power"


async def test_the_option_turns_device_mode_off(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, HOLD, pressure_device_mode=False)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and profiles.current.device is None
    assert "pressure_device" not in profiles.attributes()
    n = len(pump.calls)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 3.0)
    assert len(pump.calls) > n, "Home Assistant regulates"
    assert device.calls == []
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.calls == []


async def test_no_commands_without_the_device_entities(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry, skip="controller_power")  # one entity short
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and profiles.current.device is None
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 3.0)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.calls == []
    assert station.autostop.throttle.device_restore is None


async def test_a_device_that_fails_in_the_shot_is_not_replaced_by_home_assistant(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Entities ``unavailable`` mid-shot: the calls fail, Home Assistant's own
    loop is not switched on (the pump power number stays), the 2 s rule of the
    pressure sensor applies as before (lost: the setpoint stays frozen)."""
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=2.0, pressure=lambda s, p: 4.0)
    run = profiles.current
    assert run is not None and run.device is not None
    n_pump, n_dev = len(pump.calls), len(device.calls)
    device.fail = True  # the device (and its sensor) go unavailable
    _put_sensor(hass, "unavailable")
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: None)
    assert profiles.current is run and run.device is not None  # no switch
    assert len(pump.calls) == n_pump and len(device.calls) == n_dev
    assert run.pressure_lost_t is not None  # the 2 s rule, as today
    assert run.run.device_setpoint() == ("pressure", 6.0, None)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    # The reset could not be sent: it stays stored and retries on a timer.
    assert station.autostop.throttle.device_restore is not None
    device.fail = False
    for _ in range(3):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=40))
        await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power" and station.autostop.throttle.device_restore is None


async def test_the_learned_start_power_reaches_the_device_before_the_mode(
    hass: HomeAssistant, entry, tclock
) -> None:
    """D58: the start power the loop of Home Assistant would use goes to the
    pump power number first; the device takes it as its seed on the switch."""
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = profiles.current
    assert run is not None and run.device is not None
    seed = run.run.command  # the start power (physical %), the run's command
    assert seed is not None and 10.0 <= seed < 100.0
    assert device.pump_when_mode_set[0][0] == "pressure"
    assert float(device.pump_when_mode_set[0][1]) == pytest.approx(seed, abs=1.0)
    assert pump.calls[0] == pytest.approx(seed, abs=1.0)
    # The first pressure phase does not touch the number again.
    await _drive(hass, scale, tclock, pump, seconds=2.0, pressure=lambda s, p: 3.0)
    assert len(pump.calls) == 1


async def test_a_refused_mode_is_noticed_and_the_power_is_held(
    hass: HomeAssistant, entry, tclock, caplog: pytest.LogCaptureFixture
) -> None:
    """S3: the device has no valid sensor, keeps its mode and answers nothing.
    Home Assistant reads the select back, warns once, does not take over the
    control and holds the pump power at the loop's start power instead of
    leaving the 100 % of before."""
    station = await _station(hass, entry, FILL_HOLD_FLOW)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    device.refuse = True
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = profiles.current
    assert run is not None and run.device is not None
    await _drive(hass, scale, tclock, pump, seconds=2.5, pressure=lambda s, p: 4.0 if s > 1.0 else 0.5)
    assert run.run.index == 1 and pump.percent == 100.0  # unregulated, at the fill power
    assert run.device.mode == "pressure"  # what Home Assistant believes
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done(wait_background_tasks=True)
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "refused mode" in r.message]
    assert len(warnings) == 1
    assert profiles.current is run and run.device is not None  # no switch to Home Assistant
    held = run.run._held_power(run.run.phase)  # noqa: SLF001
    assert 0 < pump.percent < 100.0 and pump.percent == pytest.approx(held, abs=1.0)
    n_select = len([c for c in device.calls if c[0] == "select" and c[2] == "pressure"])
    await _drive(hass, scale, tclock, pump, seconds=1.5, pressure=lambda s, p: 4.0)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len([c for c in device.calls if c[0] == "select" and c[2] == "pressure"]) == n_select
    assert len([r for r in caplog.records if "refused mode" in r.message]) == 1
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power"


async def test_a_failing_reset_warns_once_per_episode(
    hass: HomeAssistant, entry, tclock, caplog: pytest.LogCaptureFixture
) -> None:
    """S2: the reset retries on a timer; one warning for the failure episode,
    the retries stay quiet, one info line when the device takes commands."""
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    throttle = station.autostop.throttle
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=lambda s, p: 4.0)
    device.fail = True
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(4):  # four retries, all failing
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=40))
        await hass.async_block_till_done(wait_background_tasks=True)
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "device mode could not" in r.message]
    assert len(warnings) == 1, [r.message for r in warnings]
    device.fail = False
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=80))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert throttle.device_restore is None
    infos = [r for r in caplog.records if "takes commands again" in r.message]
    assert len(infos) == 1
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "device mode could not" in r.message]) == 1


async def test_a_pending_reset_does_not_run_inside_the_next_shot(
    hass: HomeAssistant, entry, tclock
) -> None:
    """S1: the reset of shot 1 failed and retries on a timer; shot 2 starts
    before the timer fires. The retry must not set the device to power mid
    shot (the shot's own commands hold), the shot's end resets it."""
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    throttle = station.autostop.throttle
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=lambda s, p: 4.0)
    device.fail = True
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert throttle.device_restore is not None  # the reset failed, a retry is armed
    device.fail = False
    device.mode = "pressure"  # what the device really still runs
    device.calls.clear()
    _tare(scale)
    _relay(hass, True)  # shot 2 starts before the timer
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=lambda s, p: 4.0)
    run = throttle.profiles.current
    assert run is not None and run.device is not None
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=8))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ("select", "select.pump_mode", "power") not in device.calls, device.calls
    assert ("number", "number.pressure_cap", 0.0) not in device.calls, device.calls
    assert device.mode == "pressure" and throttle.device_restore is not None
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power" and throttle.device_restore is None


async def test_the_reset_survives_a_reload(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    Pump(hass, step=1.0)
    device = Device(hass)
    throttle = station.autostop.throttle
    ents = detect(hass, PUMP)
    assert ents is not None
    throttle.device_dirty(ents)
    await flush_store_delay(hass)
    stored = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]
    assert stored["device_restore"]["mode"] == "select.pump_mode"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    # The new station set the device back at its start.
    assert device.mode == "power" and device.of("number.pressure_cap")[-1] == 0.0
    assert entry.runtime_data.autostop.throttle.device_restore is None


async def flush_store_delay(hass: HomeAssistant, seconds: float = 2.0) -> None:
    """Let a store's delayed write (``async_delay_save``) happen: its timer is
    fired with the loop clock moved on (the store ignores a timer that fires
    before its time), no real waiting."""
    real = hass.loop.time
    with patch.object(hass.loop, "time", lambda: real() + seconds):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)


FILL_HOLD_FLOW = {
    "label": "FillHoldFlow", "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 2, "pump": 100},
        {"name": "Hold", "duration": 4, "pump": {"target": "pressure", "pressure": 6}},
        {"name": "Flow", "duration": 20, "pump": {"target": "flow", "flow": 2.0}},
    ],
}


async def test_the_device_power_is_the_power_in_effect_and_the_next_phase_starts_from_it(
    hass: HomeAssistant, entry, tclock
) -> None:
    """B2: while the device regulates the pressure, ``Controller power`` is the
    power in effect (as the loop's output is in Home Assistant mode): the
    recorded power trace shows it and the next phase starts from it."""
    station = await _station(hass, entry, FILL_HOLD_FLOW)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    Device(hass)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    hass.states.async_set("sensor.controller_power", "100", {"unit_of_measurement": "%"})
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = profiles.current
    assert run is not None and run.device is not None
    await _drive(hass, scale, tclock, pump, seconds=2.5, pressure=lambda s, p: 4.0 if s > 1.0 else 0.5)
    assert run.run.index == 1  # the pressure phase
    for value in ("80", "62", "45"):  # the device regulates the power down
        hass.states.async_set("sensor.controller_power", value, {"unit_of_measurement": "%"})
        await _drive(hass, scale, tclock, pump, seconds=0.9, pressure=lambda s, p: 5.9)
    assert run.run.index == 1
    await _drive(hass, scale, tclock, pump, seconds=1.0, pressure=lambda s, p: 6.0)
    assert run.run.index == 2, run.run.phases
    flow = run.run.flow_phases[0]
    assert (flow["start_power"], flow["source"]) == (45.0, "previous")
    assert {80.0, 62.0, 45.0} <= {p for _, p in run.run.trace}, run.run.trace


# ------------------------------------------------- run and link without HA


async def test_profile_run_device_setpoint_and_link_order(hass: HomeAssistant) -> None:
    """A pressure phase with a flow limit runs as mode cap (the target is the
    cap), a plain power phase as mode power; the link sends cap before mode."""
    profile = parse_profile(
        {"label": "x", "type": "pro", "phases": [
            {"name": "a", "duration": 5, "pump": {"target": "pressure", "pressure": 6, "flow": 2}},
            {"name": "b", "duration": 5, "pump": 80}]},
        pressure=True,
    )
    run = ProfileRun(profile, pressure_enabled=True, device_mode=True)
    run.update(0.0, None, None, 100.0, False, pressure=1.0, pressure_age=0.0)
    assert run.device_setpoint() == ("cap", None, 6.0)
    run.update(5.2, None, None, 100.0, False, pressure=5.0, pressure_age=0.0)
    assert run.device_setpoint() == ("power", None, None)
    assert ProfileRun(profile, pressure_enabled=True).device_setpoint() is None

    calls: list[tuple[str, str, Any]] = []

    async def set_value(call: ServiceCall) -> None:
        calls.append(("number", call.data["entity_id"], call.data["value"]))

    async def select_option(call: ServiceCall) -> None:
        calls.append(("select", call.data["entity_id"], call.data["option"]))

    hass.services.async_register("number", "set_value", set_value)
    hass.services.async_register("select", "select_option", select_option)
    ents = DeviceEntities("select.m", "number.t", "number.c", "sensor.p", "sensor.w")
    tasks: list[asyncio.Task] = []
    link = DeviceLink(hass, ents, "x", lambda coro: tasks.append(hass.async_create_task(coro)) or tasks[-1])
    link.apply(Setpoint("cap", None, 6.0), 0.0)
    await asyncio.gather(*tasks)
    assert calls == [("number", "number.c", 6.0), ("select", "select.m", "cap")]
    calls.clear()
    link.apply(Setpoint("cap", None, 6.0), 0.1)  # nothing changed: nothing sent
    link.apply(Setpoint("power", None, None), 0.2)
    await asyncio.gather(*tasks)
    assert calls == [("select", "select.m", "power"), ("number", "number.c", 0.0)]


PRESSURE_THEN_CAPPED_FLOW = {
    "label": "PressureThenCapped", "type": "pro",
    "phases": [
        {"name": "Hold", "duration": 2, "pump": {"target": "pressure", "pressure": 6}},
        {"name": "Flow", "duration": 20, "pump": {"target": "flow", "flow": 2.0, "pressure": 7}},
    ],
}


async def test_a_refusing_device_is_warned_about_once_per_shot_not_once_per_phase(
    hass: HomeAssistant, entry, tclock, caplog: pytest.LogCaptureFixture
) -> None:
    """N2: the device refuses mode pressure in the first phase and mode cap in
    the second. Both are asked and read back (recovery stays possible), but
    only the first refusal of the shot is a warning."""
    station = await _station(hass, entry, PRESSURE_THEN_CAPPED_FLOW)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    device.refuse = True
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    run = profiles.current
    assert run is not None and run.device is not None
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 4.0)
    assert run.run.index == 1  # the capped flow phase
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done(wait_background_tasks=True)
    asked = [c[2] for c in device.calls if c[0] == "select"]
    assert "pressure" in asked and "cap" in asked, asked  # both were asked
    refusals = [r for r in caplog.records if "refused mode" in r.message]
    assert [r.levelname for r in refusals if r.levelname == "WARNING"] == ["WARNING"], [
        (r.levelname, r.message) for r in refusals
    ]
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
