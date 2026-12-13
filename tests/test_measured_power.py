"""The measured pump power (1.3.1b2): the pump line of the brew graph is the
power the pump device reports (``Controller power`` of the ESPHome component
``psm_pump``), not what Home Assistant commands - in cap mode HA sends 100 %
as the maximum and the device regulates below it.

Hardware stages (playbook of the integration): 1 scale only, 2 a pump power
entity without ``psm_pump`` device, 3 ``psm_pump`` device with Home Assistant
regulating (device mode off or its pressure entities incomplete), 4 device
mode (cap / pressure phases on the device). The shapes are the real ones of
the host (read 2026-12-13): the sensor is ``unknown`` at the start, then floats
such as ``100.0`` and ``27.0``, ``unavailable`` after a device restart.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, callback  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: E402

from custom_components.coffee_assistant import const  # noqa: E402
from custom_components.coffee_assistant.const import SIGNAL_LIVE  # noqa: E402
from custom_components.coffee_assistant.pressure_device import (  # noqa: E402
    MEASURED_POWER_MAX_POINTS,
    MeasuredPower,
    detect_measured_power,
)
from scale_sim import DeviceState  # noqa: E402
from test_device_mode import (  # noqa: E402
    CAPPED,
    HOLD,
    MAC,
    V1,
    V1_SUB,
    V3,
    V3_SUB,
    Device,
    _register,
    _station,
)
from test_integration import OPTIONS, PLUG_ATTRS, Scale, _setup  # noqa: E402
from test_pressure_profiles_ha import _put_sensor, tclock  # noqa: E402, F401
from test_throttle_ha import PLUG, PUMP, Pump, _relay  # noqa: E402

SENSOR = "sensor.controller_power"
ATTRS = {"unit_of_measurement": "%", "state_class": "measurement"}


def _set(hass: HomeAssistant, value: str, entity: str = SENSOR) -> None:
    hass.states.async_set(entity, value, ATTRS)


def _register_device(
    hass: HomeAssistant, entry, mac: str, tag: str, oids: tuple[str, ...], *,
    pump: bool, fmt: str = V1, platform: str = "esphome", disabled: bool = False,
) -> None:
    """One device with the given psm_pump entities (entity ids ``<domain>.<tag>_<oid>``)
    and, when ``pump``, the pump power number ``number.pump_power``."""
    devices, registry = dr.async_get(hass), er.async_get(hass)
    dev = devices.async_get_or_create(
        config_entry_id=entry.entry_id, connections={(dr.CONNECTION_NETWORK_MAC, mac.lower())}
    )
    if pump:
        registry.async_get_or_create(
            "number", "esphome", fmt.format(mac=mac, type="number", oid="pumpenleistung", name="Pumpenleistung"),
            config_entry=entry, device_id=dev.id, suggested_object_id="pump_power",
        )
    for oid in oids:
        index = const.PRESSURE_DEVICE_OBJECT_IDS.index(oid)
        domain = const.PRESSURE_DEVICE_PLATFORMS[index]
        name = const.PRESSURE_DEVICE_NAMES[index]
        registry.async_get_or_create(
            domain, platform, fmt.format(mac=mac, type=domain, oid=oid, name=name),
            config_entry=entry, device_id=dev.id, suggested_object_id=f"{tag}_{oid}",
            disabled_by=er.RegistryEntryDisabler.USER if disabled else None,
        )


async def _shot(
    hass: HomeAssistant, station, tclock, power, *, seconds: float = 15.0,
    live: list | None = None, midway: Any = None, timer_at: float = 0.6,
    relay_at: float = 0.0,
) -> dict[str, Any]:
    """A whole shot with a brew behind the relay; ``power(s)`` is the value of
    the sensor (``(entity, value)`` pairs or None) at shot time ``s``. Returns
    the stored brew."""
    scale = Scale(station, tclock)
    scale.weigh_dose(18.0)
    scale.station.async_set_brew_ready(True)
    t0 = tclock.t
    relayed = relay_at <= 0.0
    if relayed:
        _relay(hass, True)
        await hass.async_block_till_done(wait_background_tasks=True)
    weight, started = 0.0, False
    for step in range(round(seconds * 10)):
        s = tclock.t - t0
        if not relayed and s >= relay_at:
            _relay(hass, True)
            await hass.async_block_till_done(wait_background_tasks=True)
            relayed = True
        if not started and s >= timer_at:
            scale.status(DeviceState.TIMING)
            scale.timer_start = tclock.t
            started = True
        if s >= 3.0:
            weight += 0.18
        for entity, value in power(s) or ():
            _set(hass, value, entity)
        scale.run(0.1, round(weight, 1), 1.8 if s >= 3.0 else 0.0)
        await hass.async_block_till_done(wait_background_tasks=True)
        if midway is not None and step == round(seconds * 5):
            midway()
    scale.frozen = scale.timer()
    scale.run(5, weight + 0.4)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    scale.run(1, weight + 0.4)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    brew = station.brews.last
    assert brew is not None
    return brew


def _cap_power(s: float) -> list[tuple[str, str]]:
    """The device in cap mode: 100 % at the start, then it regulates down to 27 %."""
    for until, value in ((1.0, "100.0"), (2.0, "63.5"), (99.0, "27.0")):
        if s < until:
            return [(SENSOR, value)]
    return []


def _changes(power) -> Any:
    """Only the changes: the sensor publishes on a change."""
    last: dict[str, str] = {}

    def fn(s: float) -> list[tuple[str, str]]:
        out = []
        for entity, value in power(s):
            if last.get(entity) != value:
                last[entity] = value
                out.append((entity, value))
        return out

    return fn


# ------------------------------------------------------------ detection


@pytest.mark.parametrize(
    "fmt", [V1, V3, V1_SUB, V3_SUB],
    ids=["unique id v1 (HA 2026.5)", "unique id v3 (HA 2026.12)", "v1 sub-device", "v3 sub-device"],
)
async def test_detects_the_controller_power_sensor_of_the_pump_device(
    hass: HomeAssistant, entry, fmt: str
) -> None:
    _register_device(hass, entry, MAC, "psm", ("controller_power",), pump=True, fmt=fmt)
    assert detect_measured_power(hass, PUMP) == "sensor.psm_controller_power"


async def test_no_sensor_no_detection(hass: HomeAssistant, entry) -> None:
    assert detect_measured_power(hass, None) is None  # stage 1: no pump power entity
    assert detect_measured_power(hass, "number.nope") is None  # not in the registry
    _register_device(hass, entry, MAC, "psm", ("pump_mode", "pressure"), pump=True)
    assert detect_measured_power(hass, PUMP) is None  # stage 2: a device without the sensor
    er.async_get(hass).async_remove("number.pump_power")
    _register_device(hass, entry, "11:22:33:44:55:66", "other", ("controller_power",), pump=False)
    _register_device(hass, entry, "66:55:44:33:22:11", "mine", (), pump=True)
    assert detect_measured_power(hass, PUMP) is None  # the sensor is on another device


async def test_not_esphome_disabled_or_wrong_platform_is_not_taken(hass: HomeAssistant, entry) -> None:
    _register_device(hass, entry, MAC, "psm", ("controller_power",), pump=True, platform="mqtt")
    assert detect_measured_power(hass, PUMP) is None
    er.async_get(hass).async_remove("sensor.psm_controller_power")
    registry = er.async_get(hass)
    device_id = registry.async_get(PUMP).device_id
    registry.async_get_or_create(  # the name matches but it is a number, not a sensor
        "number", "esphome", f"{MAC}-number-controller_power", config_entry=entry, device_id=device_id,
    )
    assert detect_measured_power(hass, PUMP) is None
    registry.async_get_or_create(
        "sensor", "esphome", f"{MAC}-sensor-controller_power", config_entry=entry, device_id=device_id,
        suggested_object_id="psm_cp", disabled_by=er.RegistryEntryDisabler.USER,
    )
    assert detect_measured_power(hass, PUMP) is None  # disabled


async def test_two_devices_each_pump_has_its_own_sensor(hass: HomeAssistant, entry) -> None:
    _register_device(hass, entry, MAC, "a", const.PRESSURE_DEVICE_OBJECT_IDS, pump=False)
    _register_device(hass, entry, "11:22:33:44:55:66", "b", ("controller_power",), pump=True)
    assert detect_measured_power(hass, PUMP) == "sensor.b_controller_power"
    er.async_get(hass).async_remove("number.pump_power")
    _register_device(hass, entry, MAC, "a", ("controller_power",), pump=True)
    assert detect_measured_power(hass, PUMP) == "sensor.a_controller_power"


# ------------------------------------------------- the recorder itself


async def test_samples_are_skipped_deduped_and_bounded(hass: HomeAssistant) -> None:
    now = [0.0]
    trace = MeasuredPower(hass, SENSOR, lambda: now[0])
    _set(hass, "unknown")  # the start sequence: unknown, then a value
    trace.start()
    assert trace.trace == []
    for value, expect in (
        ("unavailable", 0), ("100.0", 1), ("100.0", 1), ("abc", 1), ("nan", 1), ("inf", 1),
        ("27.0", 2), ("unavailable", 2), ("unknown", 2), ("27.04", 2), ("27.0", 2), ("63.5", 3),
    ):
        now[0] += 0.1
        _set(hass, value)
        await hass.async_block_till_done()
        assert len(trace.trace) == expect, (value, trace.trace)
    assert [p[1] for p in trace.trace] == [100.0, 27.0, 63.5]
    trace.stop()
    _set(hass, "10.0")
    await hass.async_block_till_done()
    assert len(trace.trace) == 3, "no write after stop"
    # Bounded: a sensor that keeps changing stops at the cap.
    big = MeasuredPower(hass, SENSOR, lambda: now[0])
    big.start()
    for i in range(MEASURED_POWER_MAX_POINTS + 50):
        now[0] += 0.1
        _set(hass, str(i % 97 + (i % 2) * 0.5))
        await hass.async_block_till_done()
    assert len(big.trace) == MEASURED_POWER_MAX_POINTS
    big.stop()


async def test_the_first_point_is_the_state_at_the_start(hass: HomeAssistant) -> None:
    _set(hass, "55.0")
    trace = MeasuredPower(hass, SENSOR, lambda: 0.25)
    trace.start()
    assert trace.trace == [[0.25, 55.0]]
    trace.stop()


# ------------------------------------------- stage 4: device mode (cap)


async def test_stage_4_cap_mode_stores_the_measured_trace_and_keeps_the_command(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    device = Device(hass)
    _set(hass, "unknown")  # the start sequence
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    assert ("select", "select.pump_mode", "cap") in device.calls
    record = brew["throttle"]
    measured = record["power_measured"]
    assert [p[1] for p in measured] == [100.0, 63.5, 27.0]
    # Profile time of the command trace (brew start = 0): the first point is
    # the sensor's value when the brew started, the changes came at shot time
    # 1.0 s and 2.0 s; the brew started 0.6 s into the shot.
    offset = brew["relay_offset"]
    assert [p[0] for p in measured] == pytest.approx([0.0, 1.0 - offset, 2.0 - offset], abs=0.35)
    assert all(a[0] <= b[0] for a, b in zip(measured, measured[1:]))
    # The command trace is what Home Assistant sent (the flow controller's
    # powers, from 100 % down), never the device's 27 % and never the measured list.
    command = record["power"]
    assert command and command[0][1] == 100.0 and 27.0 not in {p[1] for p in command}
    assert command != measured
    assert record["profile"] == "Capped"


async def test_stage_4_pressure_phase_in_device_mode_stores_it_too(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    assert [p[1] for p in brew["throttle"]["power_measured"]] == [100.0, 63.5, 27.0]


# ------------------------------------ stage 3: Home Assistant regulates


async def test_stage_3_device_mode_option_off_still_records_it(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, HOLD, pressure_device_mode=False)
    _register(hass, entry)
    Pump(hass, step=1.0)
    device = Device(hass)
    _set(hass, "unknown")
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    assert device.calls == [], "Home Assistant regulates: the device gets no command"
    record = brew["throttle"]
    assert [p[1] for p in record["power_measured"]] == [100.0, 63.5, 27.0]
    assert record["power"], "the command trace stays"


@pytest.mark.parametrize("missing", ["pressure", "pump_mode", "target_pressure", "pressure_cap"])
async def test_stage_3_incomplete_device_entities_still_record_it(
    hass: HomeAssistant, entry, tclock, missing: str
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry, skip=missing)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    assert [p[1] for p in brew["throttle"]["power_measured"]] == [100.0, 63.5, 27.0]


async def test_stage_3_only_the_controller_power_sensor_on_a_second_device(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Two pump devices: the one of the pump power entity counts, whatever the
    other has."""
    station = await _station(hass, entry, HOLD)
    _register_device(hass, entry, MAC, "a", const.PRESSURE_DEVICE_OBJECT_IDS, pump=False)
    _register_device(hass, entry, "11:22:33:44:55:66", "b", ("controller_power",), pump=True, fmt=V3)
    Pump(hass, step=1.0)
    _set(hass, "unknown", "sensor.a_controller_power")
    _set(hass, "unknown", "sensor.b_controller_power")

    def power(s: float) -> list[tuple[str, str]]:
        return [("sensor.a_controller_power", "99.0"), *(
            ("sensor.b_controller_power", v) for _, v in _cap_power(s))]

    brew = await _shot(hass, station, tclock, _changes(power))
    assert [p[1] for p in brew["throttle"]["power_measured"]] == [100.0, 63.5, 27.0]


# ---------------------------------- stages 1 and 2: nothing changes


async def test_stage_2_pump_without_psm_pump_device_has_only_the_command_trace(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry, skip="controller_power")
    Pump(hass, step=1.0)
    _set(hass, "42.0")  # some other sensor of that name does not matter
    brew = await _shot(hass, station, tclock, lambda s: [(SENSOR, "42.0")])
    record = brew["throttle"]
    assert "power_measured" not in record
    assert record["power"]


async def test_stage_2_pump_entity_without_a_device_has_only_the_command_trace(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry, device=False)
    Pump(hass, step=1.0)
    brew = await _shot(hass, station, tclock, lambda s: [(SENSOR, "42.0")])
    assert "power_measured" not in brew["throttle"]
    assert brew["throttle"]["power"]


async def test_stage_1_scale_only_has_no_power_line(hass: HomeAssistant, entry, tclock) -> None:
    """No pump power entity configured: a psm_pump device in the registry does
    not matter, nothing is listened to and nothing is stored."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    hass.config_entries.async_update_entry(entry, options={**OPTIONS, "stop_switch": PLUG})
    await _setup(hass, entry)
    station = entry.runtime_data
    _register(hass, entry)
    _set(hass, "100.0")
    brew = await _shot(hass, station, tclock, lambda s: [(SENSOR, "27.0")])
    record = brew.get("throttle") or {}
    assert "power_measured" not in record
    assert station.autostop.throttle._brew.measured is None  # noqa: SLF001


async def test_throttle_mode_off_records_nothing(hass: HomeAssistant, entry, tclock) -> None:
    """Mode off: no pump line at all (the card shows none), so none is recorded."""
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    Pump(hass, step=1.0)
    station.autostop.throttle.set_mode("off")
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    assert "power_measured" not in (brew.get("throttle") or {})
    assert station.autostop.throttle._brew.measured is None  # noqa: SLF001


# ------------------------------------------------------- edge cases


async def test_unavailable_and_unknown_samples_are_skipped(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")

    def power(s: float) -> list[tuple[str, str]]:
        for until, value in (
            (1.0, "100.0"), (1.5, "unavailable"), (2.5, "27.0"),
            (4.0, "unavailable"), (5.0, "unknown"), (99.0, "27.0"),
        ):
            if s < until:
                return [(SENSOR, value)]
        return []

    brew = await _shot(hass, station, tclock, _changes(power))
    measured = brew["throttle"]["power_measured"]
    assert [p[1] for p in measured] == [100.0, 27.0], measured  # no 0 % made up, equal values once


async def test_no_valid_sample_stores_no_measured_trace_and_the_command_stays(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unavailable")
    brew = await _shot(hass, station, tclock, lambda s: [(SENSOR, "unavailable" if s < 5 else "unknown")])
    record = brew["throttle"]
    assert "power_measured" not in record
    assert record["power"], "the card falls back to the command trace"


async def test_only_the_shots_window_is_recorded_and_the_listener_goes(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    seen: list[Any] = []
    brew = await _shot(
        hass, station, tclock, _changes(_cap_power),
        midway=lambda: seen.append(station.autostop.throttle._brew.measured._unsub),  # noqa: SLF001
    )
    assert seen and seen[0] is not None, "listening during the shot"
    tracked = station.autostop.throttle._brew.measured  # noqa: SLF001
    assert tracked._unsub is None, "the listener is removed at the shot's end"  # noqa: SLF001
    n = len(brew["throttle"]["power_measured"])
    _set(hass, "5.0")  # the pump is off: the device reports 0 or anything
    _set(hass, "0.0")
    await hass.async_block_till_done()
    assert len(tracked.trace) == n, "no write after the shot"


async def test_unload_removes_the_listener(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "100.0")
    scale = Scale(station, tclock)
    scale.weigh_dose(18.0)
    scale.station.async_set_brew_ready(True)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = tclock.t
    scale.run(1.0, 0.0, 0.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    tracked = station.autostop.throttle._brew.measured  # noqa: SLF001
    assert tracked is not None and tracked._unsub is not None  # noqa: SLF001
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert tracked._unsub is None  # noqa: SLF001
    n = len(tracked.trace)
    _set(hass, "12.0")
    await hass.async_block_till_done()
    assert len(tracked.trace) == n


# ------------------------------------------------------------ live push


async def test_live_push_carries_the_measured_trace_additively(hass: HomeAssistant, entry, tclock) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    live: list[dict[str, Any]] = []
    async_dispatcher_connect(hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: live.append(m)))
    snapshots: list[dict[str, Any]] = []
    brew = await _shot(
        hass, station, tclock, _changes(_cap_power), midway=lambda: snapshots.append(station.live_snapshot()),
    )
    starts = [m for m in live if m["type"] == "live_start"]
    assert starts and starts[0]["live_format"] == 2
    assert any("power_points" in m for m in live), "the old field is unchanged"
    # The throttle's brew does not exist at live_start yet (as with power_points):
    # the first message with measured points takes the whole list.
    first = next(m for m in live if "measured_points" in m)
    assert first["measured_reset"] is True
    # The client rebuilt from the messages equals the stored trace.
    client: list[list[float]] = []
    for m in live:
        if m["type"] not in ("live_start", "live_points"):
            continue
        if m.get("measured_reset"):
            client = []
        client += m.get("measured_points", [])
    assert [p[1] for p in client] == [100.0, 63.5, 27.0]
    assert client == brew["throttle"]["power_measured"]
    later = [m for m in live if "measured_points" in m and m is not first]
    assert later and all("measured_reset" not in m for m in later), "then only new points"
    # A client that joins mid-shot gets the whole trace so far.
    assert snapshots and snapshots[0]["measured_reset"] is True
    assert [p[1] for p in snapshots[0]["measured_points"]] == [100.0, 63.5, 27.0]


async def test_live_push_without_the_sensor_has_no_measured_fields(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry, skip="controller_power")
    Pump(hass, step=1.0)
    live: list[dict[str, Any]] = []
    async_dispatcher_connect(hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: live.append(m)))
    await _shot(hass, station, tclock, lambda s: [])
    assert live and all("measured_points" not in m and "measured_reset" not in m for m in live)
    assert any("power_points" in m for m in live)


# ------------------------------- the relay comes after the scale timer


async def test_relay_after_the_scale_timer_still_records_the_measured_trace(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The timer starts at s = 0, the relay at s = 1.0 (allowed up to RELAY_AFTER):
    the brew exists while the relay is still off, the listener starts when the
    relay is matched and the trace stays on the profile time of the command trace."""
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    brew = await _shot(
        hass, station, tclock, _changes(_cap_power), timer_at=0.0, relay_at=1.0,
    )
    record = brew["throttle"]
    assert brew["relay_offset"] < 0, "the relay came after the brew start"
    measured = record["power_measured"]
    # Pinned (the fixture is deterministic): the sensor already read 63.5 % when
    # the relay was matched (profile time 1.0 s, brew start = 0), and went to
    # 27 % at about 2.05 s; the 100 % before the relay is not recorded.
    assert [p[1] for p in measured] == [63.5, 27.0]
    assert [p[0] for p in measured] == pytest.approx([1.0, 2.05], abs=0.1)  # HA versions differ by a tick
    command = record["power"]
    assert abs(measured[0][0] - command[0][0]) < 0.15, "aligned with the command trace"


async def test_summary_and_event_leave_out_the_measured_trace_the_detail_has_it(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _station(hass, entry, CAPPED)
    _register(hass, entry)
    Pump(hass, step=1.0)
    Device(hass)
    _set(hass, "unknown")
    events: list[dict[str, Any]] = []
    hass.bus.async_listen(const.EVENT_BREW_COMPLETED, callback(lambda e: events.append(dict(e.data))))
    brew = await _shot(hass, station, tclock, _changes(_cap_power))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert brew["throttle"]["power_measured"], "the stored brew (the detail) has it"
    assert station.brews.get(brew["id"])["throttle"]["power_measured"]
    summary = station.brews.summaries()[0]
    assert "power_measured" not in summary["throttle"]
    assert summary["throttle"]["power"], "the command trace is untouched"
    assert events and all("power_measured" not in (e["throttle"] or {}) for e in events)
    assert events[-1]["throttle"]["power"]
