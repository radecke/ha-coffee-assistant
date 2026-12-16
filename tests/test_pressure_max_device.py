"""Device mode, the maximum machine pressure (1.4.0b5): the optional number ``Max pressure`` of the
``psm_pump`` component. Home Assistant writes its option "Maximum machine pressure" to it before the
first target or cap of a brew and when the option changes, only when the value differs. Firmware
without the number works as before, with no write and no error.
"""

from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from custom_components.coffee_assistant import const  # noqa: E402
from custom_components.coffee_assistant.pressure_device import (  # noqa: E402
    DeviceEntities,
    DeviceLink,
    Setpoint,
    detect,
)
from test_device_mode import MAC, V1, V3, Device, _register, _station  # noqa: E402
from test_integration import Scale  # noqa: E402
from test_pressure_profiles_ha import _drive, _setup_p, _tare, tclock  # noqa: E402,F401
from test_throttle_ha import PUMP, Pump, _relay  # noqa: E402

BASE = ("select.m", "number.t", "number.c", "sensor.p", "sensor.w")
WITH = DeviceEntities(*BASE, step="button.s", max_pressure="number.mp")
WITHOUT = DeviceEntities(*BASE, step="button.s")
ROOT = Path(__file__).resolve().parents[1]


def _register_number(hass: HomeAssistant, entry, fmt: str = V1) -> None:
    er.async_get(hass).async_get_or_create(
        "number", "esphome", fmt.format(mac=MAC, type="number", oid="max_pressure", name="Max pressure"),
        config_entry=entry, device_id=er.async_get(hass).async_get(PUMP).device_id,
        suggested_object_id="max_pressure",
    )


# ------------------------------------------------------------- detection


@pytest.mark.parametrize("fmt", [V1, V3], ids=["unique id v1", "unique id v3"])
async def test_the_number_is_found_when_present_and_optional(hass: HomeAssistant, entry, fmt: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry, fmt=fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.max_pressure is None  # older firmware: the five, no number
    _register_number(hass, entry, fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.max_pressure == "number.max_pressure"
    assert "max_pressure" not in found.as_dict()  # the store keeps the five (no store change)
    er.async_get(hass).async_update_entity(
        "number.max_pressure", disabled_by=er.RegistryEntryDisabler.USER
    )
    found = detect(hass, PUMP)
    assert found is not None and found.max_pressure is None  # disabled: as if missing


async def test_a_sensor_or_select_of_that_name_is_not_the_number(hass: HomeAssistant, entry) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    er.async_get(hass).async_get_or_create(
        "sensor", "esphome", V1.format(mac=MAC, type="sensor", oid="max_pressure", name="Max pressure"),
        config_entry=entry, device_id=er.async_get(hass).async_get(PUMP).device_id,
        suggested_object_id="max_pressure_sensor",
    )
    found = detect(hass, PUMP)
    assert found is not None and found.max_pressure is None


def test_the_names_of_the_number() -> None:
    assert const.PRESSURE_DEVICE_MAX_OBJECT_ID == "max_pressure"
    assert const.PRESSURE_DEVICE_MAX_NAME == "Max pressure"
    assert const.PRESSURE_DEVICE_MAX_PLATFORM == "number"
    assert len(const.PRESSURE_DEVICE_OBJECT_IDS) == 5  # the contract of the five is unchanged


def test_the_component_number_has_the_range_and_step_of_the_option() -> None:
    """The number of the component takes the values the option takes."""
    source = (ROOT / "esphome" / "components" / "psm_pump" / "__init__.py").read_text()
    assert 'MAX_PRESSURE_ENTITY = ("max_pressure", "Max pressure")' in source
    assert f"MAX_PRESSURE_STEP = {const.MAX_PRESSURE_STEP}" in source
    assert "min_value=1.0" in source and f"PRESSURE_MAX_TARGET = {const.MAX_PRESSURE_MAX}" in source
    assert const.MAX_PRESSURE_MIN == 1.0
    module = importlib.import_module("custom_components.coffee_assistant.pressure")
    assert module.max_pressure_of({const.CONF_MAX_PRESSURE: 99}) <= const.MAX_PRESSURE_MAX


def test_the_component_restores_the_number_before_the_controller_takes_its_parameters() -> None:
    """The parts the native tests cannot run (ESPHome API): the preference load/save, the use of the
    chosen value and the order restore -> configure. The choice itself is tested in pump_logic."""
    cpp = (ROOT / "esphome" / "components" / "psm_pump" / "psm_pump.cpp").read_text()
    restore = cpp[cpp.index("void PumpMaxPressureNumber::restore"):cpp.index("void PSMPump::set_max_pressure")]
    assert "make_entity_preference<float>()" in restore and "pref_.load(&saved)" in restore
    assert "choose_max_pressure(has_saved, saved, initial)" in restore
    assert "parent_->set_max_pressure(value)" in restore and "publish_state(value)" in restore
    control = cpp[cpp.index("void PumpMaxPressureNumber::control"):cpp.index("void PumpMaxPressureNumber::restore")]
    assert "parent_->set_max_pressure(value)" in control and "pref_.save(&value)" in control
    setter = cpp[cpp.index("void PSMPump::set_max_pressure"):cpp.index("void PumpStepButton::press_action")]
    assert "clamp_max_pressure(bar)" in setter and "ctrl_.set_max_pressure(this->params_.max_pressure)" in setter
    setup = cpp[cpp.index("void PSMPump::setup()"):]
    assert 0 < setup.index("max_pressure_number_->restore(") < setup.index("ctrl_.configure(")
    assert "max_pressure_number_ != nullptr" in setup
    logic = (ROOT / "esphome" / "components" / "psm_pump" / "pump_logic.h").read_text()
    assert f"MAX_PRESSURE_MIN = {const.MAX_PRESSURE_MIN}f" in logic
    assert f"MAX_PRESSURE_MAX = {const.MAX_PRESSURE_MAX}f" in logic


def test_the_option_text_and_the_docs_say_the_option_replaces_the_device_value() -> None:
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((ROOT / "custom_components" / "coffee_assistant" / name).read_text())
        text = json.dumps(data, ensure_ascii=False)
        assert "max_pressure" in text and ("Startleistung" in text or "start power" in text)
    assert "start power" in (ROOT / "docs" / "pressure.md").read_text()
    assert "2026.2.0" in (ROOT / "esphome" / "README.md").read_text()
    de = (ROOT / "custom_components" / "coffee_assistant" / "translations" / "de.json").read_text()
    assert "nutzt sie auch nach einem Sprung" in de


# ------------------------------------------------------------- the writer


class Recorder:
    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, str, Any]] = []

        async def set_value(call: ServiceCall) -> None:
            self.calls.append(("number", call.data["entity_id"], call.data["value"]))

        async def select_option(call: ServiceCall) -> None:
            self.calls.append(("select", call.data["entity_id"], call.data["option"]))

        async def press(call: ServiceCall) -> None:
            self.calls.append(("button", call.data["entity_id"], None))

        hass.services.async_register("number", "set_value", set_value)
        hass.services.async_register("select", "select_option", select_option)
        hass.services.async_register("button", "press", press)


class Option:
    """The option "Maximum machine pressure" as the link reads it."""

    def __init__(self, value: Any) -> None:
        self.value = value

    def __call__(self) -> Any:
        return self.value


def _link(hass: HomeAssistant, ents: DeviceEntities, option: Any) -> tuple[DeviceLink, list[asyncio.Task]]:
    tasks: list[asyncio.Task] = []
    link = DeviceLink(
        hass, ents, "x", lambda coro: tasks.append(hass.async_create_task(coro)) or tasks[-1],
        max_pressure=option,
    )
    return link, tasks


async def _apply(link: DeviceLink, tasks: list[asyncio.Task], setpoint: Setpoint, now: float) -> None:
    link.apply(setpoint, now)
    await asyncio.gather(*tasks)
    link.close()


async def test_the_maximum_goes_before_the_first_target(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(10.0))
    hass.states.async_set("number.mp", "9.0")  # the device still holds its YAML value
    await _apply(link, tasks, Setpoint("pressure", 9.0, None, True), 0.0)
    assert rec.calls == [
        ("number", "number.mp", 10.0), ("number", "number.t", 9.0), ("select", "select.m", "pressure"),
        ("button", "button.s", None),
    ]


async def test_the_maximum_goes_before_the_cap_of_a_flow_limited_phase(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(10.0))
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("cap", None, 9.0, True), 0.0)
    assert rec.calls[0] == ("number", "number.mp", 10.0)
    assert [c[1] for c in rec.calls] == ["number.mp", "number.c", "select.m", "button.s"]


async def test_no_write_when_the_device_holds_the_value(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(9.5))
    hass.states.async_set("number.mp", "9.5")
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    assert [c[1] for c in rec.calls] == ["number.t", "select.m"]


async def test_one_write_per_value_and_a_new_one_when_the_option_changes(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    option = Option(10.0)
    link, tasks = _link(hass, WITH, option)
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    await _apply(link, tasks, Setpoint("pressure", 6.0), 1.0)
    await _apply(link, tasks, Setpoint("pressure", 7.0), 2.0)
    assert [c for c in rec.calls if c[1] == "number.mp"] == [("number", "number.mp", 10.0)]
    option.value = 11.5  # the option changes during the brew
    await _apply(link, tasks, Setpoint("pressure", 7.0), 3.0)
    assert [c for c in rec.calls if c[1] == "number.mp"] == [
        ("number", "number.mp", 10.0), ("number", "number.mp", 11.5)
    ]
    option.value = 10.0  # and back: the device holds 11.5 now, so it is written
    await _apply(link, tasks, Setpoint("pressure", 7.0), 4.0)
    assert rec.calls[-1] == ("number", "number.mp", 10.0)


def _gated(hass: HomeAssistant) -> tuple[list[tuple[str, str, Any]], asyncio.Event]:
    """Services that record and wait for a gate on the first number write, so a press stays queued."""
    calls: list[tuple[str, str, Any]] = []
    gate = asyncio.Event()

    async def set_value(call: ServiceCall) -> None:
        if not gate.is_set():
            await gate.wait()
        calls.append(("number", call.data["entity_id"], call.data["value"]))

    async def select_option(call: ServiceCall) -> None:
        calls.append(("select", call.data["entity_id"], call.data["option"]))

    async def press(call: ServiceCall) -> None:
        calls.append(("button", call.data["entity_id"], None))

    hass.services.async_register("number", "set_value", set_value)
    hass.services.async_register("select", "select_option", select_option)
    hass.services.async_register("button", "press", press)
    return calls, gate


async def test_a_max_pressure_write_does_not_drop_a_waiting_press(hass: HomeAssistant) -> None:
    """The option changes while the press of the phase still waits: the write is a number command,
    but it is no newer target; the press goes out."""
    calls, gate = _gated(hass)
    option = Option(10.0)
    link, tasks = _link(hass, WITH, option)
    hass.states.async_set("number.mp", "9.0")
    link.apply(Setpoint("pressure", 9.0, None, True), 0.0)  # queued: write, target, mode, press
    option.value = 11.5
    link.apply(Setpoint("pressure", 9.0), 0.5)  # the next tick: the option moved, no press this time
    gate.set()
    await asyncio.gather(*tasks)
    link.close()
    assert ("button", "button.s", None) in calls
    assert calls.index(("button", "button.s", None)) > calls.index(("select", "select.m", "pressure"))
    assert ("number", "number.mp", 11.5) in calls


async def test_a_newer_target_still_drops_a_waiting_press(hass: HomeAssistant) -> None:
    """The rule stays for targets: a press that belongs to an older target would mark the new one."""
    calls, gate = _gated(hass)
    link, tasks = _link(hass, WITHOUT, None)
    link.apply(Setpoint("pressure", 9.0, None, True), 0.0)
    link.apply(Setpoint("pressure", 6.0), 5.0)
    gate.set()
    await asyncio.gather(*tasks)
    link.close()
    assert all(c[0] != "button" for c in calls) and ("number", "number.t", 6.0) in calls


async def test_a_newer_cap_still_drops_a_waiting_press(hass: HomeAssistant) -> None:
    calls, gate = _gated(hass)
    link, tasks = _link(hass, WITHOUT, None)
    link.apply(Setpoint("cap", None, 9.0, True), 0.0)
    link.apply(Setpoint("cap", None, 6.0), 5.0)
    gate.set()
    await asyncio.gather(*tasks)
    link.close()
    assert all(c[0] != "button" for c in calls) and ("number", "number.c", 6.0) in calls


@pytest.mark.parametrize("state", ["unavailable", "unknown", "nonsense", None])
async def test_an_unknown_device_value_is_written(hass: HomeAssistant, state: str | None) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(9.0))
    if state is not None:
        hass.states.async_set("number.mp", state)
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    assert ("number", "number.mp", 9.0) in rec.calls


async def test_the_power_mode_writes_no_maximum(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(10.0))
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("power"), 0.0)
    assert all(c[1] != "number.mp" for c in rec.calls)


@pytest.mark.parametrize("value", [None, "x", float("nan"), float("inf")])
async def test_an_unusable_option_writes_nothing(hass: HomeAssistant, value: Any) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(value))
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    assert all(c[1] != "number.mp" for c in rec.calls)


async def test_the_value_is_clamped_to_the_range_of_the_number(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, Option(40.0))
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    assert ("number", "number.mp", const.MAX_PRESSURE_MAX) in rec.calls


async def test_firmware_without_the_number_gets_no_write_and_no_error(hass: HomeAssistant, caplog) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITHOUT, Option(10.0))
    await _apply(link, tasks, Setpoint("pressure", 9.0, None, True), 0.0)
    assert [c[1] for c in rec.calls] == ["number.t", "select.m", "button.s"]
    assert "could not" not in caplog.text


async def test_a_link_without_an_option_source_writes_nothing(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH, None)
    await _apply(link, tasks, Setpoint("pressure", 9.0), 0.0)
    assert all(c[1] != "number.mp" for c in rec.calls)


async def test_a_failing_write_is_named_and_the_target_still_goes(hass: HomeAssistant, caplog) -> None:
    calls: list[str] = []

    async def set_value(call: ServiceCall) -> None:
        calls.append(call.data["entity_id"])
        if call.data["entity_id"] == "number.mp":
            raise RuntimeError("offline")

    hass.services.async_register("number", "set_value", set_value)
    hass.services.async_register("select", "select_option", lambda call: None)
    link, tasks = _link(hass, WITH, Option(10.0))
    hass.states.async_set("number.mp", "9.0")
    await _apply(link, tasks, Setpoint("pressure", 6.0), 0.0)
    assert calls == ["number.mp", "number.t"]
    assert "could not set number.mp to 10.0: offline" in caplog.text
    # The failed write is not remembered: the next tick tries again.
    await _apply(link, tasks, Setpoint("pressure", 6.0), 1.0)
    assert calls.count("number.mp") == 2


# ------------------------------------------------------------- a shot

PEAK = {
    "label": "Pre then peak", "type": "pro",
    "phases": [
        {"name": "Pre", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "Peak", "duration": 20, "pump": {"target": "pressure", "pressure": 9}},
    ],
}


def _tap_max(hass: HomeAssistant, device: Device) -> list[float]:
    """Record the writes to ``number.max_pressure`` and the order against the first target write."""
    written: list[float] = []
    inner = hass.services.async_services()["number"]["set_value"].job.target

    async def set_value(call: ServiceCall) -> None:
        if call.data["entity_id"] == "number.max_pressure":
            written.append(float(call.data["value"]))
            device.calls.append(("number", "number.max_pressure", float(call.data["value"])))
            hass.states.async_set("number.max_pressure", str(call.data["value"]))
            return
        await inner(call)

    hass.services.async_register("number", "set_value", set_value)
    return written


async def test_a_shot_writes_the_maximum_before_the_first_target(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, PEAK)
    _register(hass, entry)
    _register_number(hass, entry)
    hass.states.async_set("number.max_pressure", "9.0")  # the YAML value of the device
    hass.config_entries.async_update_entry(entry, options={**entry.options, const.CONF_MAX_PRESSURE: 11.5})
    await hass.async_block_till_done()
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    written = _tap_max(hass, device)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=8.0, pressure=lambda s, p: 3.5)
    assert written == [11.5]  # once: the later ticks and the second phase find the value in place
    targets = [i for i, c in enumerate(device.calls) if c[1] == "number.target_pressure"]
    assert targets and device.calls.index(("number", "number.max_pressure", 11.5)) < targets[0]
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_shot_on_firmware_without_the_number_runs_and_writes_nothing(
    hass: HomeAssistant, entry, tclock, caplog
) -> None:
    station = await _station(hass, entry, PEAK)
    _register(hass, entry)  # the five entities, no ``max_pressure`` number
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    written = _tap_max(hass, device)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=8.0, pressure=lambda s, p: 3.5)
    assert written == [] and device.of("number.target_pressure")[-1] == 9.0
    assert "number.max_pressure" not in caplog.text
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
