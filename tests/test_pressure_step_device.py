"""Device mode, the step mark (1.4.0b4): the optional button ``Pressure step`` of the ``psm_pump``
component. Home Assistant presses it after it wrote the target (or cap) and the mode of a pressure
phase that starts after another phase, or of a target that steps up. Firmware without the button
works as before (no mark, hand-over band 0.7) with no error.
"""

from __future__ import annotations

import asyncio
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
from test_device_mode import (  # noqa: E402,F401
    MAC,
    V1,
    V3,
    Device,
    _register,
    _station,
)
from test_integration import Scale  # noqa: E402
from test_pressure_profiles_ha import (  # noqa: E402
    _drive,
    _setup_p,
    _tare,
    tclock,  # noqa: F401
)
from test_throttle_ha import PUMP, Pump, _relay  # noqa: E402

PEAK = {
    "label": "Pre then peak", "type": "pro",
    "phases": [
        {"name": "Pre", "duration": 3, "pump": {"target": "pressure", "pressure": 3}},
        {"name": "Peak", "duration": 20, "pump": {"target": "pressure", "pressure": 9}},
    ],
}
ENTS = DeviceEntities(
    "select.m", "number.t", "number.c", "sensor.p", "sensor.w", step="button.s"
)


def _register_button(hass: HomeAssistant, entry, fmt: str = V1) -> None:
    er.async_get(hass).async_get_or_create(
        "button", "esphome", fmt.format(mac=MAC, type="button", oid="pressure_step", name="Pressure step"),
        config_entry=entry, device_id=er.async_get(hass).async_get(PUMP).device_id,
        suggested_object_id="pressure_step",
    )


# ------------------------------------------------------------- detection


@pytest.mark.parametrize("fmt", [V1, V3], ids=["unique id v1", "unique id v3"])
async def test_the_button_is_found_when_present_and_optional(hass: HomeAssistant, entry, fmt: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry, fmt=fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.step is None  # older firmware: all five, no button
    _register_button(hass, entry, fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.step == "button.pressure_step"
    assert "step" not in found.as_dict()  # the store keeps the five (no store change)
    er.async_get(hass).async_update_entity("button.pressure_step", disabled_by=er.RegistryEntryDisabler.USER)
    found = detect(hass, PUMP)
    assert found is not None and found.step is None  # disabled: as if missing


def test_the_names_of_the_button() -> None:
    assert const.PRESSURE_DEVICE_STEP_OBJECT_ID == "pressure_step"
    assert const.PRESSURE_DEVICE_STEP_NAME == "Pressure step"
    assert const.PRESSURE_DEVICE_STEP_PLATFORM == "button"
    assert len(const.PRESSURE_DEVICE_OBJECT_IDS) == 5  # the contract of the five is unchanged


# ------------------------------------------------------------- the writer


class Recorder:
    def __init__(self, hass: HomeAssistant, button_only: bool = False) -> None:
        self.calls: list[tuple[str, str, Any]] = []

        async def set_value(call: ServiceCall) -> None:
            self.calls.append(("number", call.data["entity_id"], call.data["value"]))

        async def select_option(call: ServiceCall) -> None:
            self.calls.append(("select", call.data["entity_id"], call.data["option"]))

        async def press(call: ServiceCall) -> None:
            self.calls.append(("button", call.data["entity_id"], None))

        hass.services.async_register("button", "press", press)
        if not button_only:
            hass.services.async_register("number", "set_value", set_value)
            hass.services.async_register("select", "select_option", select_option)


def _link(hass: HomeAssistant, ents: DeviceEntities = ENTS) -> tuple[DeviceLink, list[asyncio.Task]]:
    tasks: list[asyncio.Task] = []
    link = DeviceLink(hass, ents, "x", lambda coro: tasks.append(hass.async_create_task(coro)) or tasks[-1])
    return link, tasks


async def test_the_mark_goes_last_after_the_target_and_the_mode(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass)
    # A flow -> pressure phase change: the mode changes in the same command list.
    link.mode = "cap"
    link._sent["number.c"] = 3.0  # noqa: SLF001
    link.apply(Setpoint("pressure", 9.0, None, True), 5.0)
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [
        ("number", "number.t", 9.0), ("select", "select.m", "pressure"), ("button", "button.s", None)
    ]


async def test_a_step_target_is_not_held_back_by_the_interval(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass)
    link.apply(Setpoint("pressure", 3.0), 0.0)
    await asyncio.gather(*tasks)
    link.close()
    rec.calls.clear()
    link.apply(Setpoint("pressure", 9.0, None, True), 0.05)  # 0.05 s later: inside TARGET_INTERVAL
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [("number", "number.t", 9.0), ("button", "button.s", None)]
    rec.calls.clear()
    link.apply(Setpoint("pressure", 9.5), 0.1)  # without the mark the interval holds a move back
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == []


async def test_a_newer_marked_target_keeps_exactly_one_press_last(hass: HomeAssistant) -> None:
    link, tasks = _link(hass)
    link._sent["number.t"] = 3.0  # noqa: SLF001
    link._target_t = 0.0  # noqa: SLF001
    link.mode = "pressure"
    link._queue = [("number", "number.t", 9.0), ("button", "button.s", None)]  # noqa: SLF001
    rec = Recorder(hass)
    link.apply(Setpoint("pressure", 9.5, None, True), 1.0)
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [("number", "number.t", 9.5), ("button", "button.s", None)]


async def test_the_next_tick_of_the_same_phase_keeps_the_press(hass: HomeAssistant) -> None:
    """A busy worker (the first write is still going): 0.25 s later the same phase sends the same
    target again. It must not be queued a second time, else it would drop the phase's own press."""
    gate = asyncio.Event()

    async def slow_set_value(call: ServiceCall) -> None:
        await gate.wait()

    link, tasks = _link(hass)
    link.mode = "pressure"
    hass.services.async_register("number", "set_value", slow_set_value)
    hass.services.async_register("button", "press", lambda call: None)
    link.apply(Setpoint("pressure", 9.0, None, True), 3.0)
    await asyncio.sleep(0)  # the worker has taken the target and waits for the device
    link.apply(Setpoint("pressure", 9.0, None, False), 3.25)  # the next tick, unchanged
    assert link._queue == [("button", "button.s", None)]  # noqa: SLF001
    link.apply(Setpoint("pressure", 9.0, None, True), 3.5)  # even a mark again keeps one press
    assert link._queue == [("button", "button.s", None)]  # noqa: SLF001
    gate.set()
    await asyncio.gather(*tasks)
    link.close()


async def test_an_unmarked_newer_target_drops_a_queued_press(hass: HomeAssistant) -> None:
    """A backlog: target 9 and its press are still queued when a step down to 6 follows without a
    mark. The device must get 6 and no press (it would mark the step down)."""
    link, tasks = _link(hass)
    link._sent["number.t"] = 3.0  # noqa: SLF001
    link._target_t = 0.0  # noqa: SLF001
    link.mode = "pressure"
    link._queue = [("number", "number.t", 9.0), ("button", "button.s", None)]  # noqa: SLF001
    rec = Recorder(hass)
    link.apply(Setpoint("pressure", 6.0, None, False), 1.0)
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [("number", "number.t", 6.0)]


async def test_a_failing_press_is_named_as_a_press(hass: HomeAssistant, caplog) -> None:
    async def press(call: ServiceCall) -> None:
        raise RuntimeError("offline")

    hass.services.async_register("button", "press", press)
    link, _ = _link(hass)
    assert await link._call("button", "button.s", None) is False  # noqa: SLF001
    assert "could not press button.s: offline" in caplog.text
    assert "to None" not in caplog.text


async def test_the_cap_of_a_pressure_phase_with_a_flow_limit_is_marked(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass)
    link.apply(Setpoint("cap", None, 9.0, True), 0.0)
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [
        ("number", "number.c", 9.0), ("select", "select.m", "cap"), ("button", "button.s", None)
    ]


async def test_without_the_button_nothing_is_pressed_and_nothing_fails(hass: HomeAssistant, caplog) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, DeviceEntities("select.m", "number.t", "number.c", "sensor.p", "sensor.w"))
    link.apply(Setpoint("pressure", 9.0, None, True), 0.0)
    await asyncio.gather(*tasks)
    link.close()
    assert rec.calls == [("number", "number.t", 9.0), ("select", "select.m", "pressure")]
    assert "could not set" not in caplog.text


async def test_the_power_mode_never_marks(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass)
    link.apply(Setpoint("power", None, None, True), 0.0)
    await asyncio.gather(*tasks)
    link.close()
    assert all(c[0] != "button" for c in rec.calls)


# ------------------------------------------------------------- a shot


async def test_a_shot_presses_the_button_once_at_the_step_and_not_at_the_start(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, PEAK)
    _register(hass, entry)
    _register_button(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    rec = Recorder(hass, button_only=True)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert rec.calls == []  # the first phase of the brew has no mark
    await _drive(hass, scale, tclock, pump, seconds=8.0, pressure=lambda s, p: 3.5)
    assert rec.calls == [("button", "button.pressure_step", None)]
    # The target 9 bar was written before the press.
    assert device.of("number.target_pressure")[-1] == 9.0
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_shot_on_firmware_without_the_button_works_as_before(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, PEAK)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    rec = Recorder(hass, button_only=True)
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _drive(hass, scale, tclock, pump, seconds=8.0, pressure=lambda s, p: 3.5)
    assert rec.calls == [] and device.of("number.target_pressure")[-1] == 9.0
