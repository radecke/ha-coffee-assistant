"""The device side of the drive and the free cap (1.7.0b1, decision 0094): the optional numbers
``Flow drive`` and ``Cap free``, the commands ``DeviceLink`` writes, and a brew on the Home Assistant
level (device and record). Firmware without the numbers: nothing is written, nothing fails.
"""

from __future__ import annotations


import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from custom_components.coffee_assistant import const  # noqa: E402
from custom_components.coffee_assistant.pressure_device import (  # noqa: E402
    DeviceEntities,
    FlowEntities,
    Setpoint,
    detect,
)
from test_device_mode import MAC, V1, V3, _register  # noqa: E402
from test_flow_device import FLOW_SETPOINT, _register_flow  # noqa: E402
from test_pressure_max_device import BASE, Option, Recorder, _apply, _link  # noqa: E402
from test_device_mode import Device  # noqa: E402
from test_flow_feedforward_ha import FLOW_PROFILE, _begin, _run_of, _shot, _start, _values  # noqa: E402
from test_pressure_profiles_ha import _setup_p, tclock  # noqa: E402, F401, F811
from test_throttle_ha import PUMP, _relay  # noqa: E402

PARAMS = FLOW_SETPOINT.flow_params
FLOW = FlowEntities("number.tf", {oid: f"number.{oid}" for oid, *_ in const.PRESSURE_DEVICE_FLOW_PARAMS},
                    drive="number.fd", drive_water="number.fdw")
WITH_DRIVE = DeviceEntities(*BASE, step="button.s", max_pressure="number.mp", flow=FLOW, cap_free="number.cf")
OLD = DeviceEntities(
    *BASE, step="button.s", max_pressure="number.mp",
    flow=FlowEntities(FLOW.target, FLOW.params),
)
NEW_NUMBERS = (const.PRESSURE_DEVICE_DRIVE, const.PRESSURE_DEVICE_DRIVE_WATER, const.PRESSURE_DEVICE_CAP_FREE)


def _register_new(hass: HomeAssistant, entry, fmt: str, *, platform: str = "number", skip: str | None = None) -> None:
    registry = er.async_get(hass)
    device_id = registry.async_get(PUMP).device_id
    for oid, name, *_ in NEW_NUMBERS:
        if oid == skip:
            continue
        registry.async_get_or_create(
            platform, "esphome", fmt.format(mac=MAC, type=platform, oid=oid, name=name),
            config_entry=entry, device_id=device_id, suggested_object_id=oid,
        )


@pytest.mark.parametrize("fmt", [V1, V3], ids=["unique id v1", "unique id v3"])
async def test_the_drive_and_cap_free_numbers_are_found(hass: HomeAssistant, entry, fmt: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry, fmt=fmt)
    _register_flow(hass, entry, fmt)
    _register_new(hass, entry, fmt)
    found = detect(hass, PUMP)
    assert found is not None and found.flow is not None
    assert found.flow.drive == "number.flow_drive" and found.cap_free == "number.cap_free"
    assert found.flow.drive_water == "number.flow_drive_water"


async def test_older_firmware_has_neither_and_keeps_flow_mode(hass: HomeAssistant, entry) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry)
    found = detect(hass, PUMP)
    assert found is not None and found.flow is not None
    assert found.flow.drive is None and found.cap_free is None


async def test_a_wrong_platform_is_not_taken(hass: HomeAssistant, entry) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry)
    _register_new(hass, entry, V1, platform="sensor")
    found = detect(hass, PUMP)
    assert found is not None and found.flow.drive is None and found.cap_free is None


async def test_the_drive_goes_out_after_the_target_and_before_the_mode(hass: HomeAssistant) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, WITH_DRIVE, Option(9.0))
    await _apply(link, tasks, Setpoint(mode="flow", flow=4.0, flow_params=PARAMS, drive=(0.8, 3.0)), 0.0)
    entities = [c[1] for c in rec.calls]
    assert (entities.index("number.tf") < entities.index("number.fdw") < entities.index("number.fd")
            < entities.index("select.m"))
    assert rec.calls[entities.index("number.fd")][2] == 0.8
    assert rec.calls[entities.index("number.fdw")][2] == 3.0


async def test_the_drive_is_written_every_time_it_is_asked(hass: HomeAssistant) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, WITH_DRIVE, Option(9.0))
    setpoint = Setpoint(mode="flow", flow=4.0, flow_params=PARAMS, drive=(0.8, 3.0))
    await _apply(link, tasks, setpoint, 0.0)
    await _apply(link, tasks, setpoint, 5.0)
    assert [c[2] for c in rec.calls if c[1] == "number.fd"] == [0.8, 0.8]


async def test_a_new_target_with_a_drive_does_not_wait_for_the_interval(hass: HomeAssistant) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, WITH_DRIVE, Option(9.0))
    await _apply(link, tasks, Setpoint(mode="flow", flow=2.0, flow_params=PARAMS), 0.0)
    rec.calls.clear()
    await _apply(link, tasks, Setpoint(mode="flow", flow=4.0, flow_params=PARAMS, drive=(2.0, 1.5)), 0.05)
    assert [c[1] for c in rec.calls] == ["number.tf", "number.fdw", "number.fd"]


async def test_cap_free_is_written_before_the_mode_and_only_on_change(hass: HomeAssistant) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, WITH_DRIVE, Option(9.0))
    await _apply(link, tasks, Setpoint(mode="cap", cap=2.0, cap_free=True), 0.0)
    entities = [c[1] for c in rec.calls]
    assert entities.index("number.cf") < entities.index("select.m")
    assert rec.calls[entities.index("number.cf")][2] == 1.0
    rec.calls.clear()
    await _apply(link, tasks, Setpoint(mode="cap", cap=2.0, cap_free=True), 1.0)
    assert not rec.calls
    await _apply(link, tasks, Setpoint(mode="cap", cap=9.0, cap_free=False), 2.0)
    assert [c[2] for c in rec.calls if c[1] == "number.cf"] == [0.0]


@pytest.mark.parametrize("missing", ["flow_drive", "flow_drive_water"])
async def test_the_drive_needs_both_of_its_numbers(hass: HomeAssistant, entry, missing: str) -> None:
    await _setup_p(hass, entry)
    _register(hass, entry)
    _register_flow(hass, entry)
    _register_new(hass, entry, V1, skip=missing)
    found = detect(hass, PUMP)
    assert found is not None and found.flow.drive is None


@pytest.mark.parametrize("setpoint", [
    Setpoint(mode="flow", flow=4.0, flow_params=PARAMS, drive=(0.8, 3.0)),
    Setpoint(mode="cap", cap=2.0, cap_free=True),
], ids=["flow", "cap"])
async def test_older_firmware_gets_the_commands_of_the_base(hass: HomeAssistant, setpoint: Setpoint) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, OLD, Option(9.0))
    await _apply(link, tasks, setpoint, 0.0)
    assert rec.calls and not [c for c in rec.calls if c[1] in ("number.fd", "number.cf")]


async def test_power_and_pressure_modes_write_neither(hass: HomeAssistant) -> None:
    rec, (link, tasks) = Recorder(hass), _link(hass, WITH_DRIVE, Option(9.0))
    await _apply(link, tasks, Setpoint(mode="pressure", target=9.0, drive=(0.8, 3.0), cap_free=True), 0.0)
    await _apply(link, tasks, Setpoint(mode="power", drive=(0.8, 3.0), cap_free=True), 1.0)
    assert not [c for c in rec.calls if c[1] in ("number.fd", "number.cf")]


# ------------------------------------------------------------- a whole brew


class FlowDevice(Device):
    """The device with the numbers of mode flow: it also records the writes to them."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass)
        previous = hass.services.async_services()["number"]["set_value"].job.target

        async def set_value(call: ServiceCall) -> None:
            entity = call.data["entity_id"]
            if entity.startswith("number.flow") or entity.startswith("number.target_flow") or entity == "number.cap_free":
                self.calls.append(("number", entity, float(call.data["value"])))
                return
            await previous(call)

        hass.services.async_register("number", "set_value", set_value)


# Without the fill phase of ``FLOW_PROFILE`` (after 2 s at full power the line is full and no drive follows) and
# at 4 g/s: a device gets a drive only for water beyond what its pump already gives before the drive arrives.
DRIVE_PROFILE = {
    **FLOW_PROFILE,
    "phases": [{**p, "pump": {**p["pump"], "flow": 4.0}} for p in FLOW_PROFILE["phases"][1:]],
}


async def test_the_brew_record_has_the_drive(hass: HomeAssistant, entry, tclock) -> None:  # noqa: F811
    """Home Assistant control: the pump gets 100 % at the start of the flow phase
    and the record says when the drive started, ended and why."""
    station, pump, scale = await _start(hass, entry, tclock, profile=DRIVE_PROFILE)
    await _shot(hass, scale, tclock)
    record = station.brews.last["throttle"]
    (drive,) = record["flow_drives"]
    assert set(drive) == {"phase", "start", "end", "reason", "target", "tau"}
    assert drive["target"] == 4.0 and drive["tau"] == 1.0
    assert drive["phase"] == 0 and drive["reason"] in ("filled", "pressure", "backstop", "cap")
    assert drive["start"] < drive["end"] <= drive["start"] + 2.5
    assert pump.calls and pump.calls[0] < 100.0, "from 100 % (where it stands) back to the model power"


@pytest.mark.parametrize("new", [True, False], ids=["firmware with the drive", "firmware of 1.5/1.6"])
async def test_device_mode_flow_arms_the_drive_only_with_new_firmware(
    hass: HomeAssistant, entry, tclock, new: bool  # noqa: F811
) -> None:
    station, pump, scale = await _start(hass, entry, tclock, profile=DRIVE_PROFILE, device=True)
    _register_flow(hass, entry)
    if new:
        _register_new(hass, entry, V1)
    device = FlowDevice(hass)
    await _begin(hass, scale, tclock, "0.0")
    run = _run_of(station)
    await _values(hass, tclock, station, [0.5] * 8 + [1.0, 1.5])
    assert device.mode == "flow" and run.phase.flow is not None
    assert bool(device.of("number.flow_drive")) is new
    assert bool(run.flow_drives) is new
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert device.mode == "power"


async def test_a_failed_pump_write_at_the_end_of_a_drive_is_sent_again(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    """Home Assistant control: the write that takes the pump from 100 % back fails once. The next
    update sends it again, not only when the model power has moved."""
    station, pump, scale = await _start(hass, entry, tclock, profile=DRIVE_PROFILE)
    previous = hass.services.async_services()["number"]["set_value"].job.target
    failed: list[float] = []
    sent: list[float] = []

    async def set_value(call: ServiceCall) -> None:
        value = float(call.data["value"])
        if call.data["entity_id"] == PUMP:
            sent.append(value)
            run = _run_of(station)
            drives = run.flow_drives if run is not None else []
            if drives and "end" in drives[-1] and value < 100.0 and not failed:
                failed.append(value)
                raise HomeAssistantError("no answer")
        await previous(call)

    hass.services.async_register("number", "set_value", set_value)
    await _begin(hass, scale, tclock, "0.0")
    # the pressure stands, so the model power does not move after the drive
    await _values(hass, tclock, station, [1.0] * 48)
    assert failed, "the write after the drive never came"
    assert sent[sent.index(failed[0]) + 1:][:1] == failed, sent
    assert float(hass.states.get(PUMP).state) < 100.0
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
