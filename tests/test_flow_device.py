"""Mode ``flow`` of the pump device (1.5.0): the optional numbers ``Target flow`` and the seven model
parameters of the ``psm_pump`` component. ``detect`` finds all eight or none (``DeviceEntities.flow``);
``DeviceLink`` writes, for a flow setpoint, the maximum pressure, the model parameters, the two levels, the
cap, the target flow and the mode last. Firmware without the numbers keeps Home Assistant's own
feed-forward: no commands, no error, one debug line per device.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import async_fire_time_changed  # noqa: E402

from custom_components.coffee_assistant import const, pressure_device  # noqa: E402
from custom_components.coffee_assistant.pressure_device import (  # noqa: E402
    DeviceEntities,
    DeviceLink,
    FlowEntities,
    Setpoint,
    async_reset_device,
    detect,
)
from test_device_mode import MAC, V1, V1_SUB, V3, V3_SUB, _register  # noqa: E402
from test_pressure_max_device import BASE, Option, Recorder, _apply, _link  # noqa: E402
from test_pressure_profiles_ha import _setup_p  # noqa: E402
from test_throttle_ha import PUMP  # noqa: E402

TARGET_ID = const.PRESSURE_DEVICE_FLOW_TARGET[0]
PARAM_IDS = [p[0] for p in const.PRESSURE_DEVICE_FLOW_PARAMS]
ALL_IDS = [TARGET_ID, *PARAM_IDS]
NAMES = {p[0]: p[1] for p in (const.PRESSURE_DEVICE_FLOW_TARGET, *const.PRESSURE_DEVICE_FLOW_PARAMS)}
FLOW = FlowEntities("number.tf", {oid: f"number.{oid}" for oid in PARAM_IDS})
WITH_FLOW = DeviceEntities(*BASE, step="button.s", max_pressure="number.mp", flow=FLOW)
WITHOUT_FLOW = DeviceEntities(*BASE, step="button.s", max_pressure="number.mp")
PARAMS = {
    "flow_model_a": 12.5, "flow_model_b": 0.4, "flow_model_gamma": 1.2, "flow_model_minimum": 18.0,
    "flow_pump_minimum": 22.0, "flow_level_low": 0.95, "flow_level_high": 1.05,
    "flow_level_very_low": 0.9,
}
FLOW_SETPOINT = Setpoint(mode="flow", flow=2.0, flow_params=PARAMS, cap=None)
DEBUG_LOGGER = "custom_components.coffee_assistant.pressure_device"


def _register_flow(
    hass: HomeAssistant, entry, fmt: str = V1, *, skip: str | None = None,
    disabled: str | None = None, wrong_platform: str | None = None,
    other_device: str | None = None, other_integration: str | None = None,
) -> None:
    """The eight flow numbers of the pump device (after ``_register``), with one deliberate flaw."""
    registry = er.async_get(hass)
    device_id = registry.async_get(PUMP).device_id
    elsewhere = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, connections={(dr.CONNECTION_NETWORK_MAC, "11:22:33:44:55:66")}
    ).id
    for oid in ALL_IDS:
        if oid == skip:
            continue
        domain = "sensor" if oid == wrong_platform else "number"
        registry.async_get_or_create(
            domain, "mqtt" if oid == other_integration else "esphome",
            fmt.format(mac=MAC, type=domain, oid=oid, name=NAMES[oid]),
            config_entry=entry, device_id=elsewhere if oid == other_device else device_id,
            suggested_object_id=oid,
            disabled_by=er.RegistryEntryDisabler.USER if oid == disabled else None,
        )


# ------------------------------------------------------------- detection


@pytest.mark.parametrize(
    "fmt", [V1, V3, V1_SUB, V3_SUB],
    ids=["unique id v1 (HA 2026.5)", "unique id v3 (HA 2026.12)", "v1 sub device", "v3 sub device"],
)
async def test_the_eight_flow_numbers_are_found_in_both_unique_id_formats(
    hass: HomeAssistant, entry, fmt: str
) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry, fmt=fmt)
    _register_flow(hass, entry, fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.flow is not None
    assert found.flow.target == "number.target_flow"
    assert found.flow.params == {oid: f"number.{oid}" for oid in PARAM_IDS}
    assert len(found.flow.params) == 8
    assert "flow" not in found.as_dict()  # the store keeps the five


async def test_firmware_of_the_earlier_beta_with_eight_flow_numbers_has_no_flow_mode(
    hass: HomeAssistant, entry, caplog: pytest.LogCaptureFixture
) -> None:
    """The earlier 1.5.0b1 build (never released) has ``Target flow`` and seven parameters, no
    ``Flow level very low``: all or none, so it counts as no flow mode (Home Assistant computes the
    feed-forward), with no error and no warning."""
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry, skip="flow_level_very_low")
    with caplog.at_level(logging.DEBUG, logger=DEBUG_LOGGER):
        found = detect(hass, PUMP)
    assert found is not None and found.flow is None and found.target == "number.target_pressure"
    assert not [
        r for r in caplog.records if r.levelno >= logging.WARNING and r.name.startswith("custom_components")
    ]


async def test_the_five_base_entities_are_found_without_flow_numbers(hass: HomeAssistant, entry) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    found = detect(hass, PUMP)
    assert found is not None and found.flow is None
    assert found.mode == "select.pump_mode" and found.power == "sensor.controller_power"


@pytest.mark.parametrize("oid", ALL_IDS)
async def test_one_missing_flow_number_means_no_flow(hass: HomeAssistant, entry, oid: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry, skip=oid)
    found = detect(hass, PUMP)
    assert found is not None and found.flow is None and found.target == "number.target_pressure"


@pytest.mark.parametrize("oid", [TARGET_ID, "flow_model_b", "flow_level_high"])
@pytest.mark.parametrize("flaw", ["disabled", "wrong_platform", "other_device", "other_integration"])
async def test_a_flawed_flow_number_means_no_flow_and_the_base_stays(
    hass: HomeAssistant, entry, oid: str, flaw: str
) -> None:
    """Disabled, a sensor of that object id, on another device, not ESPHome: as if missing."""
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry, **{flaw: oid})
    found = detect(hass, PUMP)
    assert found is not None and found.flow is None
    assert (found.mode, found.cap, found.pressure, found.power) == (
        "select.pump_mode", "number.pressure_cap", "sensor.pressure", "sensor.controller_power")


async def test_firmware_without_flow_is_noted_once_per_device_at_debug_level(
    hass: HomeAssistant, entry, caplog: pytest.LogCaptureFixture
) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    caplog.set_level(logging.DEBUG, logger=DEBUG_LOGGER)
    for _ in range(3):
        assert detect(hass, PUMP) is not None
    noted = [r for r in caplog.records if "firmware without the pump mode flow" in r.message]
    assert len(noted) == 1 and noted[0].levelno == logging.DEBUG
    assert not [
        r for r in caplog.records if r.name == DEBUG_LOGGER and r.levelno >= logging.WARNING
    ]


async def test_firmware_with_flow_writes_no_note(
    hass: HomeAssistant, entry, caplog: pytest.LogCaptureFixture
) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry)
    caplog.set_level(logging.DEBUG, logger=DEBUG_LOGGER)
    assert detect(hass, PUMP).flow is not None  # type: ignore[union-attr]
    assert not [r for r in caplog.records if "firmware without the pump mode flow" in r.message]


# ------------------------------------------------------------- write order


def _numbers(rec: Recorder, entity: str) -> list[Any]:
    return [c[2] for c in rec.calls if c[1] == entity]


async def test_a_flow_setpoint_goes_out_in_the_order_the_device_needs(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, Option(10.0))
    hass.states.async_set("number.mp", "unknown")
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    expected = [
        "number.mp", *[f"number.{oid}" for oid in PARAM_IDS],
        "number.c", "number.tf", "select.m",
    ]
    assert [c[1] for c in rec.calls] == expected
    assert rec.calls[-1] == ("select", "select.m", "flow")  # the mode last
    assert rec.calls[expected.index("number.tf") - 1] == ("number", "number.c", 0.0)
    first_target = expected.index("number.tf")
    assert all(expected.index(f"number.{oid}") < first_target for oid in PARAM_IDS)
    assert ("number", "number.tf", 2.0) in rec.calls
    assert ("number", "number.flow_model_a", 12.5) in rec.calls


async def test_a_flow_setpoint_needs_no_maximum_pressure_option(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    assert "number.mp" not in [c[1] for c in rec.calls]
    assert rec.calls[0][1] == "number.flow_model_a" and rec.calls[-1] == ("select", "select.m", "flow")


# ------------------------------------------------------------- no write when equal


async def test_the_same_flow_setpoint_again_writes_nothing(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, Option(10.0))
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    count = len(rec.calls)
    await _apply(link, tasks, FLOW_SETPOINT, 5.0)
    assert len(rec.calls) == count


async def test_a_device_that_already_holds_the_values_gets_no_write_for_them(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, Option(10.0))
    hass.states.async_set("number.mp", "10.0")
    for oid in PARAM_IDS:
        hass.states.async_set(f"number.{oid}", "unknown")  # the start sequence: unknown, then the value
        hass.states.async_set(f"number.{oid}", f"{PARAMS[oid]}")
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    assert [c[1] for c in rec.calls] == ["number.c", "number.tf", "select.m"]


@pytest.mark.parametrize("state", ["unknown", "unavailable"])
async def test_a_value_the_device_does_not_know_is_written(hass: HomeAssistant, state: str) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    for oid in PARAM_IDS:
        hass.states.async_set(f"number.{oid}", f"{PARAMS[oid]}")
    hass.states.async_set("number.flow_model_gamma", state)
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    assert [c[1] for c in rec.calls if c[1].startswith("number.flow_")] == ["number.flow_model_gamma"]


async def test_a_changed_parameter_is_written_alone(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    rec.calls.clear()
    changed = Setpoint("flow", flow=2.0, flow_params={**PARAMS, "flow_level_high": 1.1})
    await _apply(link, tasks, changed, 1.0)
    assert rec.calls == [("number", "number.flow_level_high", 1.1)]


async def test_a_target_flow_below_the_step_is_not_written(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, Setpoint("flow", flow=2.0, flow_params=PARAMS), 0.0)
    rec.calls.clear()
    await _apply(link, tasks, Setpoint("flow", flow=2.004, flow_params=PARAMS), 1.0)  # rounds to 2.0
    assert rec.calls == []
    await _apply(link, tasks, Setpoint("flow", flow=2.02, flow_params=PARAMS), 2.0)
    assert rec.calls == [("number", "number.tf", 2.02)]


async def test_a_target_flow_of_one_step_is_written(hass: HomeAssistant) -> None:
    """A move of exactly the step (0.01 g/s) is a move: 2.01 - 2.0 is 0.00999... in floats."""
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, Setpoint("flow", flow=2.0, flow_params=PARAMS), 0.0)
    rec.calls.clear()
    await _apply(link, tasks, Setpoint("flow", flow=2.01, flow_params=PARAMS), 1.0)
    assert rec.calls == [("number", "number.tf", 2.01)]


async def test_values_are_clamped_to_the_range_and_rounded_to_the_step(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    wild = {
        **PARAMS, "flow_model_a": 40.0, "flow_model_b": 0.53333, "flow_model_gamma": 0.1,
        "flow_model_minimum": 150.0, "flow_pump_minimum": -4.0, "flow_level_low": 0.9876543,
        "flow_level_high": 7.0, "flow_level_very_low": 0.1,
    }
    await _apply(link, tasks, Setpoint("flow", flow=25.0, flow_params=wild), 0.0)
    assert _numbers(rec, "number.flow_model_a") == [30.0]
    assert _numbers(rec, "number.flow_model_b") == [0.533]
    assert _numbers(rec, "number.flow_model_gamma") == [0.3]
    assert _numbers(rec, "number.flow_model_minimum") == [100.0]
    assert _numbers(rec, "number.flow_pump_minimum") == [0.0]
    assert _numbers(rec, "number.flow_level_low") == [0.988]
    assert _numbers(rec, "number.flow_level_high") == [2.5]
    assert _numbers(rec, "number.flow_level_very_low") == [0.2]
    assert _numbers(rec, "number.tf") == [20.0]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, None, "abc", "", [], {}])
async def test_a_value_that_is_no_number_sends_nothing_for_that_entity(hass: HomeAssistant, bad: Any) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    params = {**PARAMS, "flow_model_a": bad, "flow_level_low": bad}
    await _apply(link, tasks, Setpoint("flow", flow=bad, flow_params=params), 0.0)
    sent = [c[1] for c in rec.calls]
    assert "number.flow_model_a" not in sent and "number.flow_level_low" not in sent
    assert "number.tf" not in sent
    assert "number.flow_model_b" in sent and rec.calls[-1] == ("select", "select.m", "flow")


async def test_a_numeric_string_is_a_number(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, Setpoint("flow", flow="2.5", flow_params={"flow_model_a": "12.0"}), 0.0)
    assert _numbers(rec, "number.flow_model_a") == [12.0] and _numbers(rec, "number.tf") == [2.5]


async def test_parameters_not_in_the_setpoint_are_not_written(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, Setpoint("flow", flow=2.0, flow_params={"flow_model_a": 12.5}), 0.0)
    assert [c[1] for c in rec.calls] == ["number.flow_model_a", "number.c", "number.tf", "select.m"]
    rec.calls.clear()
    await _apply(link, tasks, Setpoint("flow", flow=2.0), 1.0)  # no parameters at all
    assert rec.calls == []


# ------------------------------------------------------------- level rate


async def test_the_levels_go_at_most_once_a_second_and_only_when_one_changed(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)

    async def levels(lo: float, hi: float, now: float, vlo: float = 0.8) -> list[Any]:
        rec.calls.clear()
        params = {"flow_level_low": lo, "flow_level_high": hi, "flow_level_very_low": vlo}
        await _apply(link, tasks, Setpoint("flow", flow=2.0, flow_params=params), now)
        return [(c[1], c[2]) for c in rec.calls if c[1].startswith("number.flow_level")]

    assert await levels(0.9, 1.0, 0.0) == [
        ("number.flow_level_low", 0.9), ("number.flow_level_high", 1.0), ("number.flow_level_very_low", 0.8)]
    assert await levels(0.95, 1.05, 0.4, 0.85) == []  # too soon, all wait
    assert await levels(0.95, 1.05, 1.0, 0.85) == [  # due: all three move together
        ("number.flow_level_low", 0.95), ("number.flow_level_high", 1.05), ("number.flow_level_very_low", 0.85)]
    assert await levels(0.95, 1.05, 2.5, 0.85) == []  # unchanged
    assert await levels(0.95, 1.1, 4.0, 0.85) == [("number.flow_level_high", 1.1)]  # a single level alone
    assert await levels(0.95, 1.1, 6.0, 0.8) == [("number.flow_level_very_low", 0.8)]  # the new one alone
    assert pressure_device.TRIM_INTERVAL == 1.0


async def test_the_other_parameters_are_not_held_back_by_the_level_rate(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, Setpoint("flow", flow=2.0, flow_params={"flow_level_low": 0.9}), 0.0)
    rec.calls.clear()
    await _apply(
        link, tasks,
        Setpoint("flow", flow=2.0, flow_params={"flow_level_low": 1.0, "flow_model_a": 11.0}), 0.1,
    )
    assert rec.calls == [("number", "number.flow_model_a", 11.0)]  # levels wait, a does not


async def test_the_target_flow_follows_the_target_interval(hass: HomeAssistant) -> None:
    rec = Recorder(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    for now, value in ((0.0, 1.0), (0.1, 1.5), (0.25, 2.0), (0.3, 2.5), (0.5, 3.0)):
        await _apply(link, tasks, Setpoint("flow", flow=value, flow_params=PARAMS), now)
    assert _numbers(rec, "number.tf") == [1.0, 2.0, 3.0]  # 1.5 and 2.5 came inside 0.2 s of a write
    assert pressure_device.TARGET_INTERVAL == 0.2


# ------------------------------------------------------------- back to power


class Switchable:
    """Services that record, fail or hang on demand."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.fail = False
        self.hang = False
        self.cancel = False

        async def act(domain: str, call: ServiceCall, value: Any) -> None:
            if self.cancel:
                raise asyncio.CancelledError
            if self.hang:
                await asyncio.Event().wait()
            if self.fail:
                raise RuntimeError("device unavailable")
            self.calls.append((domain, call.data["entity_id"], value))

        async def set_value(call: ServiceCall) -> None:
            await act("number", call, call.data["value"])

        async def select_option(call: ServiceCall) -> None:
            await act("select", call, call.data["option"])

        hass.services.async_register("number", "set_value", set_value)
        hass.services.async_register("select", "select_option", select_option)


async def _flow_shot(hass: HomeAssistant) -> tuple[DeviceLink, Switchable]:
    device = Switchable(hass)
    link, tasks = _link(hass, WITH_FLOW, None)
    await _apply(link, tasks, FLOW_SETPOINT, 0.0)
    assert link.mode == "flow"
    device.calls.clear()
    return link, device


async def test_the_reset_after_a_flow_shot_sets_mode_power_and_no_cap(hass: HomeAssistant) -> None:
    link, device = await _flow_shot(hass)
    assert await link.async_reset() is True
    assert device.calls == [("select", "select.m", "power"), ("number", "number.c", 0.0)]
    assert link.mode == "power"


async def test_a_failing_reset_after_a_flow_shot_returns_false_and_the_retry_works(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    link, device = await _flow_shot(hass)
    device.fail = True
    assert await link.async_reset() is False
    assert link.mode == "flow"  # the device was not set back
    device.fail = False
    assert await async_reset_device(hass, WITH_FLOW, failing=True) is True
    assert device.calls == [("select", "select.m", "power"), ("number", "number.c", 0.0)]
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "could not" in r.message]) == 1


async def test_the_retry_of_the_reset_never_raises_but_a_cancel_goes_through(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, device = await _flow_shot(hass)
    device.fail = True
    assert await async_reset_device(hass, WITH_FLOW) is False  # an error: False
    device.fail = False
    device.hang = True
    monkeypatch.setattr(pressure_device, "DEVICE_CALL_TIMEOUT", 0.05)
    assert await async_reset_device(hass, WITH_FLOW) is False  # a timeout: False
    device.hang = False
    device.cancel = True
    with pytest.raises(asyncio.CancelledError):
        await async_reset_device(hass, WITH_FLOW)
    device.cancel = False
    assert await async_reset_device(hass, WITH_FLOW) is True


# ------------------------------------------------------------- old firmware, unchanged paths


async def test_a_flow_setpoint_on_firmware_without_flow_gives_no_commands(hass: HomeAssistant) -> None:
    link, _tasks = _link(hass, DeviceEntities(*BASE), None)
    assert link.desired(FLOW_SETPOINT, 0.0) == []
    link, _tasks = _link(hass, WITHOUT_FLOW, Option(10.0))
    hass.states.async_set("number.mp", "9.0")
    assert link.desired(FLOW_SETPOINT, 0.0) == [("number", "number.mp", 10.0)]  # no mode, no flow number


@pytest.mark.parametrize(
    "setpoint",
    [
        Setpoint("power"),
        Setpoint("pressure", 9.0, None, True),
        Setpoint("pressure", 6.0, 8.0),
        Setpoint("cap", None, 7.5, True),
    ],
    ids=["power", "pressure with step", "pressure", "cap with step"],
)
async def test_power_pressure_and_cap_are_the_same_with_flow_entities(
    hass: HomeAssistant, setpoint: Setpoint
) -> None:
    hass.states.async_set("number.mp", "9.0")
    with_flow, _ = _link(hass, WITH_FLOW, Option(10.0))
    without_flow, _ = _link(hass, WITHOUT_FLOW, Option(10.0))
    assert with_flow.desired(setpoint, 0.0) == without_flow.desired(setpoint, 0.0)
    assert with_flow.desired(setpoint, 0.0) != []


# ------------------------------------------------------------- refusal


async def test_a_refused_mode_flow_is_recorded_once_and_reported(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The device keeps mode power (for example a model with a = 0): the select shows no change."""
    rec = Recorder(hass)
    hass.states.async_set("select.m", "unknown")
    hass.states.async_set("select.m", "power")
    refused: list[str] = []
    tasks: list[asyncio.Task] = []
    link = DeviceLink(
        hass, WITH_FLOW, "x", lambda coro: tasks.append(hass.async_create_task(coro)) or tasks[-1],
        on_refused=refused.append,
    )
    link.apply(FLOW_SETPOINT, 0.0)
    await asyncio.gather(*tasks)
    assert link.mode == "flow" and refused == []
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=pressure_device.MODE_CONFIRM_AFTER + 1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert refused == ["flow"]
    assert link.mode == "power"  # what the device shows
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "refused mode flow" in r.message]
    assert len(warnings) == 1
    count = len([c for c in rec.calls if c[0] == "select"])
    link.apply(FLOW_SETPOINT, 5.0)  # asks again? not for the refused mode
    await asyncio.gather(*tasks)
    link.close()
    assert len([c for c in rec.calls if c[0] == "select"]) == count
    assert refused == ["flow"]
