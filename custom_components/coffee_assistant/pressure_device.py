"""Device mode of the pressure control (1.2.0a3, decision 0072, D31/D32/D34).

A pump device that runs the ESPHome component ``psm_pump`` of this repository
carries its own pressure controller. It has five entities with fixed names
(``const.PRESSURE_DEVICE_NAMES``, ESPHome object ids
``const.PRESSURE_DEVICE_OBJECT_IDS``): the select ``Pump mode``
(``power | pressure | cap``), the numbers ``Target pressure`` and
``Pressure cap`` and the sensors ``Pressure`` and ``Controller power``.

``detect``: the pump power entity chosen in the options belongs to a device
(entity registry); when that device has all five entities (platform
``esphome``, found by the end of their registry ``unique_id``), the pump profile
steers pressure phases and pressure caps through them, and Home Assistant's own
loop (``pressure_model``) is not used for the shot. Nothing else is guessed: no
device, an entity missing or disabled, the option off - Home Assistant regulates.

Optional (1.4.0b5): the number ``Max pressure``. ``DeviceLink`` writes the option "Maximum machine
pressure" to it before the first target or cap of a brew and when the option changes, only when the
value differs. Firmware without the number: no write, no error.

Optional (1.5.0): the numbers of the pump mode ``flow`` (the feed-forward on the device): ``Target
flow`` and the model parameters (``const.PRESSURE_DEVICE_FLOW_*``). ``detect`` finds them all or not
at all (``DeviceEntities.flow``); firmware without them keeps Home Assistant's own feed-forward, with
no error and one debug log. For a flow setpoint ``DeviceLink`` writes, in this order: the maximum
pressure, the model parameters, the three levels, the cap, the target flow, the mode. A parameter is
written only when it differs from what the device has; the levels (``FlowParams.device_values``:
the band factors times the trim) at most once a second.

``DeviceLink`` is the writer of one shot: ``apply`` sends mode, target pressure
and cap when they change (newest wins, one worker), ``finish`` sets the device
back to the power mode with no cap (a safety path: timeout, retry, kept in the
store until it worked, see ``ThrottleControl.device_restore``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import logging
import math
import re
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_call_later,
    async_track_state_change_event,
)

from .const import (
    MAX_PRESSURE_MAX,
    MAX_PRESSURE_MIN,
    PRESSURE_DEVICE_CAP_FREE,
    PRESSURE_DEVICE_DRIVE,
    PRESSURE_DEVICE_DRIVE_WATER,
    PRESSURE_DEVICE_FLOW_LEVELS,
    PRESSURE_DEVICE_FLOW_PARAMS,
    PRESSURE_DEVICE_FLOW_PLATFORM,
    PRESSURE_DEVICE_FLOW_TARGET,
    PRESSURE_DEVICE_MAX_OBJECT_ID,
    PRESSURE_DEVICE_MAX_PLATFORM,
    PRESSURE_DEVICE_OBJECT_IDS,
    PRESSURE_DEVICE_PLATFORMS,
    PRESSURE_DEVICE_STEP_OBJECT_ID,
    PRESSURE_DEVICE_STEP_PLATFORM,
)

_LOGGER = logging.getLogger(__name__)

MODE_POWER = "power"
MODE_PRESSURE = "pressure"
MODE_CAP = "cap"
MODE_FLOW = "flow"
# Seconds a call to the device may take; a retry follows on a timer.
DEVICE_CALL_TIMEOUT = 3.0
DEVICE_RETRY_AFTER = 5.0
DEVICE_RETRY_LONG = 30.0
# The device answers a mode command within a few hundred ms. A refusal (no
# valid sensor on the device) shows no event - the select publishes the mode
# that still holds, which is no state change - so the answer is read once, this
# long after the command: the 2 s of the pressure sensor rule (decision D74).
MODE_CONFIRM_AFTER = 2.0
# A target pressure is sent again only when it moved this much (bar) ...
TARGET_STEP = 0.05
# ... a target flow when it moved this much (g/s) ...
FLOW_TARGET_STEP = 0.01
# ... the three levels of the flow model (the trim is folded into them) at most this often (s), and
# only when one changed.
TRIM_INTERVAL = 1.0
# ... and at most this often (s), except the last value of a ramp.
TARGET_INTERVAL = 0.2

# ESPHome (aioesphomeapi) unique ids, decisions D34 and D73 (read on a host):
#   up to HA 2026.5 (version 1):  <mac>-<type>-<object_id>[@<sub device id>]
#   HA 2026.12 (version 3):       <mac>/<device id>/<type>/<display name>
# with the MAC upper case and colon separated (``B8:BB:11:13:4D:98``).
_FLOW_NOTED_KEY = "coffee_assistant_flow_firmware_noted"
_UID_V1 = re.compile(r"^[0-9A-Fa-f:]+-(?P<type>[a-z_]+)-(?P<oid>.+?)(?:@\d+)?$")
_UID_V3 = re.compile(r"^[0-9A-Fa-f:]+/\d+/(?P<type>[a-z_]+)/(?P<name>.+)$")


def object_id_of_name(name: str) -> str:
    """ESPHome's object id of an entity name: lower case, spaces to
    underscores, anything but letters, digits and underscores to underscores."""
    return re.sub(r"[^a-z0-9_]", "_", name.lower().replace(" ", "_"))


def object_id_of_unique_id(unique_id: str | None) -> tuple[str, str] | None:
    """(entity type, ESPHome object id) of an ESPHome registry unique id in
    either format, None for anything else."""
    if not isinstance(unique_id, str):
        return None
    if match := _UID_V3.match(unique_id):
        return match["type"], object_id_of_name(match["name"])
    if match := _UID_V1.match(unique_id):
        return match["type"], match["oid"]
    return None


@dataclass(frozen=True)
class FlowEntities:
    """The entity ids of the numbers of the pump mode ``flow``: the target flow and the model
    parameters by object id (``const.PRESSURE_DEVICE_FLOW_PARAMS``, trim included)."""

    target: str
    params: dict[str, str]
    # 1.7.0: the optional numbers ``Flow drive`` and ``Flow drive water`` (None: firmware without the drive).
    drive: str | None = None
    drive_water: str | None = None


@dataclass(frozen=True)
class DeviceEntities:
    """The entity ids of the five entities of a pump device."""

    mode: str
    target: str
    cap: str
    pressure: str
    power: str
    # 1.4.0b4: the optional button ``Pressure step`` (None: older firmware). Not stored with the
    # device restore (it needs the five above only).
    step: str | None = None
    # 1.4.0b5: the optional number ``Max pressure`` (None: older firmware). Also not stored.
    max_pressure: str | None = None
    # 1.5.0: the optional numbers of mode ``flow`` (None: older firmware, Home Assistant computes
    # the feed-forward). Not stored with the device restore either.
    flow: FlowEntities | None = None
    # 1.7.0: the optional number ``Cap free`` (None: older firmware). Also not stored.
    cap_free: str | None = None

    def as_dict(self) -> dict[str, str]:
        return {
            "mode": self.mode, "target": self.target, "cap": self.cap,
            "pressure": self.pressure, "power": self.power,
        }

    @classmethod
    def from_dict(cls, data: Any) -> DeviceEntities | None:
        try:
            values = {k: data[k] for k in ("mode", "target", "cap", "pressure", "power")}
        except (KeyError, TypeError):
            return None
        if not all(isinstance(v, str) and v for v in values.values()):
            return None
        return cls(**values)


def detect(hass: HomeAssistant, pump_entity: str | None) -> DeviceEntities | None:
    """The pressure entities of the device the pump power entity belongs to,
    None when it has no device or one of the five is missing or disabled."""
    if not pump_entity:
        return None
    registry = er.async_get(hass)
    pump = registry.async_get(pump_entity)
    if pump is None or pump.device_id is None:
        return None
    found: dict[str, str] = {}
    step: str | None = None
    max_pressure: str | None = None
    flow_found: dict[str, str] = {}
    drive_numbers: dict[str, str] = {}  # ``Flow drive``, ``Flow drive water`` and ``Cap free``
    flow_ids = {
        oid: name for oid, name, *_ in (PRESSURE_DEVICE_FLOW_TARGET, *PRESSURE_DEVICE_FLOW_PARAMS)
    }
    for entry in er.async_entries_for_device(registry, pump.device_id):
        if entry.platform != "esphome" or entry.disabled_by is not None:
            continue
        parsed = object_id_of_unique_id(entry.unique_id)
        if parsed is None:
            continue
        typ, oid = parsed
        if (
            oid == PRESSURE_DEVICE_MAX_OBJECT_ID
            and typ == entry.domain == PRESSURE_DEVICE_MAX_PLATFORM
        ):
            max_pressure = entry.entity_id
        if (
            oid == PRESSURE_DEVICE_STEP_OBJECT_ID
            and typ == entry.domain == PRESSURE_DEVICE_STEP_PLATFORM
        ):
            step = entry.entity_id
        if (
            oid in flow_ids
            and typ == entry.domain == PRESSURE_DEVICE_FLOW_PLATFORM
        ):
            flow_found[oid] = entry.entity_id
        if (
            oid in (PRESSURE_DEVICE_DRIVE[0], PRESSURE_DEVICE_DRIVE_WATER[0], PRESSURE_DEVICE_CAP_FREE[0])
            and typ == entry.domain == PRESSURE_DEVICE_FLOW_PLATFORM
        ):
            drive_numbers[oid] = entry.entity_id
        if oid in PRESSURE_DEVICE_OBJECT_IDS:
            index = PRESSURE_DEVICE_OBJECT_IDS.index(oid)
            if (
                typ == PRESSURE_DEVICE_PLATFORMS[index]
                and entry.domain == PRESSURE_DEVICE_PLATFORMS[index]
            ):
                found[oid] = entry.entity_id
    if len(found) != len(PRESSURE_DEVICE_OBJECT_IDS):
        return None
    ids = [found[o] for o in PRESSURE_DEVICE_OBJECT_IDS]
    flow: FlowEntities | None = None
    if len(flow_found) == len(flow_ids):
        flow = FlowEntities(
            flow_found[PRESSURE_DEVICE_FLOW_TARGET[0]],
            {oid: flow_found[oid] for oid, *_ in PRESSURE_DEVICE_FLOW_PARAMS},
            # the drive only with both of its numbers
            drive=(
                drive_numbers.get(PRESSURE_DEVICE_DRIVE[0])
                if PRESSURE_DEVICE_DRIVE_WATER[0] in drive_numbers else None
            ),
            drive_water=drive_numbers.get(PRESSURE_DEVICE_DRIVE_WATER[0]),
        )
    else:
        _note_without_flow(hass, pump.device_id)
    return DeviceEntities(
        *ids, step=step, max_pressure=max_pressure, flow=flow,
        cap_free=drive_numbers.get(PRESSURE_DEVICE_CAP_FREE[0]),
    )


def _note_without_flow(hass: HomeAssistant, device_id: str) -> None:
    """One debug line per device and start: the firmware has no mode ``flow``, Home Assistant
    computes the feed-forward (stage 4a). Not a warning: older firmware is a supported state."""
    seen: set[str] = hass.data.setdefault(_FLOW_NOTED_KEY, set())
    if device_id in seen:
        return
    seen.add(device_id)
    _LOGGER.debug(
        "pump device %s: firmware without the pump mode flow, Home Assistant computes the "
        "feed-forward", device_id,
    )


def detect_measured_power(hass: HomeAssistant, pump_entity: str | None) -> str | None:
    """The ``Controller power`` sensor of the device the pump power entity
    belongs to (ESPHome component ``psm_pump``), None without one.

    Independent of ``detect``: it needs neither the other four entities nor
    the device mode option. The sensor is the power the pump device really runs
    at (in cap and pressure mode below what Home Assistant sends)."""
    if not pump_entity:
        return None
    registry = er.async_get(hass)
    pump = registry.async_get(pump_entity)
    if pump is None or pump.device_id is None:
        return None
    index = PRESSURE_DEVICE_OBJECT_IDS.index("controller_power")
    for entry in er.async_entries_for_device(registry, pump.device_id):
        if entry.platform != "esphome" or entry.disabled_by is not None:
            continue
        parsed = object_id_of_unique_id(entry.unique_id)
        if parsed is None or parsed[1] != "controller_power":
            continue
        if parsed[0] == PRESSURE_DEVICE_PLATFORMS[index] == entry.domain:
            return entry.entity_id
    return None


# Most points one shot keeps of the measured power trace (a shot is under a
# minute; the sensor publishes about 5 to 10 times a second, equal values are
# not kept). Further samples are dropped.
MEASURED_POWER_MAX_POINTS = 1500


class MeasuredPower:
    """The measured pump power of one shot: ``[t, %]`` points (t in profile
    time, from ``clock``), one per change of the ``Controller power`` sensor.

    ``unavailable``, ``unknown`` and anything not a finite number is skipped
    (no 0 % is made up). ``start`` takes the sensor's value at that moment as
    the first point; ``stop`` removes the listener (the points stay)."""

    def __init__(self, hass: HomeAssistant, entity_id: str, clock: Any) -> None:
        self.hass = hass
        self.entity_id = entity_id
        self._clock = clock  # () -> profile time in seconds
        self.trace: list[list[float]] = []
        self._unsub: Any = None

    @callback
    def start(self) -> None:
        self._add(self.hass.states.get(self.entity_id))
        self._unsub = async_track_state_change_event(
            self.hass, [self.entity_id], self._changed
        )

    @callback
    def stop(self) -> None:
        unsub, self._unsub = self._unsub, None
        if unsub is not None:
            unsub()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        self._add(event.data["new_state"])

    def _add(self, state: Any) -> None:
        if state is None or len(self.trace) >= MEASURED_POWER_MAX_POINTS:
            return
        try:
            value = round(float(state.state), 1)
        except (TypeError, ValueError):
            return
        if value != value or value in (float("inf"), float("-inf")):
            return
        if self.trace and self.trace[-1][1] == value:
            return
        self.trace.append([round(self._clock(), 2), value])


@dataclass(frozen=True)
class Setpoint:
    """What the device is to do: mode, target pressure (bar, None: leave) and
    pressure cap (bar, None: no cap)."""

    mode: str
    target: float | None = None
    cap: float | None = None
    step: bool = False  # the target steps up: send it at once and mark it (button ``Pressure step``)
    # Mode flow: the target flow (g/s) and the model parameters by object id
    # (``const.PRESSURE_DEVICE_FLOW_PARAMS``; the three levels carry the in-shot trim).
    flow: float | None = None
    flow_params: Mapping[str, float] | None = None
    # Mode flow, once: (start flow, water) that arms the device's drive ((-1, None) cancels it).
    drive: tuple[float, float | None] | None = None
    # Mode cap: the cap is that of a power or flow phase (None: leave).
    cap_free: bool | None = None


class DeviceLink:
    """The writer of one shot's device commands (see the module doc)."""

    def __init__(
        self,
        hass: HomeAssistant,
        entities: DeviceEntities,
        address: str,
        spawn: Any,
        on_refused: Any = None,
        max_pressure: Any = None,
    ) -> None:
        self.hass = hass
        # () -> the option "Maximum machine pressure" in bar (read at every ``apply``, so a change
        # of the option reaches the device within the shot), None: nothing to transfer.
        self._max_pressure = max_pressure
        self._on_refused = on_refused  # (mode) -> None, called once per refusal
        self._after: Any = None  # a task the next mode command waits for
        self._confirm: Any = None  # cancel of the pending mode check
        self._refused: str | None = None  # the mode the device refused
        self._refusal_logged = False  # one warning per shot (the link lives one shot)
        self.entities = entities
        self.address = address
        self._spawn = spawn  # (coroutine) -> asyncio.Task (a tracked task)
        self.mode: str | None = None  # the mode last sent successfully
        self._sent: dict[str, Any] = {}
        self._queue: list[tuple[str, str, Any]] = []
        self._flying: tuple[str, Any] | None = None  # the command being sent (entity, value)
        self._worker: asyncio.Task | None = None
        self._target_t: float | None = None
        self._trim_t: float | None = None
        self._failing = False
        self.sent_any = False

    # --------------------------------------------------------------- send

    def desired(self, setpoint: Setpoint, now: float) -> list[tuple[str, str, Any]]:
        """The commands (domain, entity, value) that bring the device to
        ``setpoint``, in the order they have to go."""
        ents = self.entities
        if self._refused is not None and setpoint.mode != self._refused:
            self._refused = None  # another mode is wanted: the next ask is a new one
        cap = 0.0 if setpoint.cap is None else round(float(setpoint.cap), 2)
        commands: list[tuple[str, str, Any]] = []
        step = setpoint.step and ents.step is not None and setpoint.mode != MODE_POWER
        if setpoint.mode == MODE_POWER:
            if self.mode != MODE_POWER:
                commands.append(("select", ents.mode, MODE_POWER))
            if self._sent.get(ents.cap) != 0.0:
                commands.append(("number", ents.cap, 0.0))
            return commands
        if setpoint.mode != MODE_POWER:
            commands.extend(self._max_pressure_commands())
        if setpoint.mode == MODE_FLOW:
            return commands + self._flow_commands(setpoint, now, cap)
        if setpoint.mode == MODE_PRESSURE:
            if setpoint.target is not None:
                target = round(float(setpoint.target), 2)
                previous = self._last_value(ents.target)
                moved = previous is None or abs(target - previous) >= TARGET_STEP
                due = self._target_t is None or now - self._target_t >= TARGET_INTERVAL
                if moved and (due or self.mode != MODE_PRESSURE or step):
                    commands.append(("number", ents.target, target))
                    self._target_t = now
            if self.mode != MODE_PRESSURE and self._refused != MODE_PRESSURE:
                commands.append(("select", ents.mode, MODE_PRESSURE))
            if step:
                commands.append(("button", ents.step, None))  # last: after the target and the mode
            return commands
        # Cap: the cap value (for a pressure phase with a flow limit ProfileRun
        # passes the target as the cap), then the mode; the pump power number
        # (the maximum in this mode) is written by the pump queue.
        if ents.cap_free is not None and setpoint.cap_free is not None:
            value = 1.0 if setpoint.cap_free else 0.0
            if not self._device_has(ents.cap_free, value, PRESSURE_DEVICE_CAP_FREE[4]):
                commands.append(("number", ents.cap_free, value))
        previous = self._last_value(ents.cap)
        due = self._target_t is None or now - self._target_t >= TARGET_INTERVAL
        if (previous is None or abs(cap - previous) >= TARGET_STEP) and (
            due or self.mode != MODE_CAP or step
        ):
            commands.append(("number", ents.cap, cap))
            self._target_t = now
        if self.mode != MODE_CAP and self._refused != MODE_CAP:
            commands.append(("select", ents.mode, MODE_CAP))
        if step:
            commands.append(("button", ents.step, None))
        return commands

    def _flow_commands(
        self, setpoint: Setpoint, now: float, cap: float
    ) -> list[tuple[str, str, Any]]:
        """The commands of a flow setpoint after the maximum pressure: model parameters, levels, cap,
        target flow, mode - the device takes the model before the first target and the mode last.
        Nothing without the device's flow numbers (the caller runs the feed-forward in Home Assistant)."""
        flow = self.entities.flow
        if flow is None:
            return []
        commands: list[tuple[str, str, Any]] = []
        params = setpoint.flow_params or {}
        levels: list[tuple[str, float, float]] = []
        for oid, _name, lo, hi, step in PRESSURE_DEVICE_FLOW_PARAMS:
            if oid not in params:
                continue
            entity = flow.params[oid]
            value = self._clean(params[oid], lo, hi, step)
            if value is None:
                continue
            if oid in PRESSURE_DEVICE_FLOW_LEVELS:
                levels.append((entity, value, step))
            elif not self._device_has(entity, value, step):
                commands.append(("number", entity, value))
        changed = [item for item in levels if not self._device_has(*item)]
        if changed and (self._trim_t is None or now - self._trim_t >= TRIM_INTERVAL):
            commands.extend(("number", entity, value) for entity, value, _step in changed)
            self._trim_t = now
        previous = self._known_value(self.entities.cap)
        due = self._target_t is None or now - self._target_t >= TARGET_INTERVAL
        if (previous is None or abs(cap - previous) >= TARGET_STEP) and (due or self.mode != MODE_FLOW):
            commands.append(("number", self.entities.cap, cap))
        if setpoint.flow is not None:
            _oid, _name, lo, hi, step = PRESSURE_DEVICE_FLOW_TARGET
            target = self._clean(setpoint.flow, lo, hi, step)
            if target is not None:
                previous = self._last_value(flow.target)
                moved = previous is None or abs(target - previous) >= FLOW_TARGET_STEP - 1e-9
                due = self._target_t is None or now - self._target_t >= TARGET_INTERVAL
                # A drive is for this target: the target goes first, without waiting.
                if moved and (due or self.mode != MODE_FLOW or setpoint.drive is not None):
                    commands.append(("number", flow.target, target))
                    self._target_t = now
        if flow.drive is not None and flow.drive_water is not None and setpoint.drive is not None:
            start_flow, water = setpoint.drive
            if water is not None:  # before the start it belongs to
                _oid, _name, lo, hi, step = PRESSURE_DEVICE_DRIVE_WATER
                value = self._clean(water, lo, hi, step)
                if value is not None:
                    commands.append(("number", flow.drive_water, value))
            _oid, _name, lo, hi, step = PRESSURE_DEVICE_DRIVE
            value = self._clean(start_flow, lo, hi, step)
            if value is not None:
                commands.append(("number", flow.drive, value))  # every time: a press, not a state
        if self.mode != MODE_FLOW and self._refused != MODE_FLOW:
            commands.append(("select", self.entities.mode, MODE_FLOW))
        return commands

    @staticmethod
    def _clean(value: Any, lo: float, hi: float, step: float) -> float | None:
        """A number for the device: finite, inside the range of its number, rounded to its step
        (None: not a usable number, nothing is sent)."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        digits = max(0, round(-math.log10(step)))
        return round(min(hi, max(lo, number)), digits)

    def _device_has(self, entity: str, value: float, step: float) -> bool:
        """The device has (or will get from this link) ``value`` already: the value last sent or
        queued, else the state of its number (unavailable or unknown: not known, so write)."""
        have = self._known_value(entity)
        return have is not None and abs(have - value) < 0.5 * step

    def _known_value(self, entity: str) -> float | None:
        """What the device has or will get from this link for a number: the newest value of this
        link, else its state (None: unavailable, unknown or missing - not known)."""
        have = self._last_value(entity)
        if have is None:
            state = self.hass.states.get(entity)
            try:
                have = float(state.state) if state is not None else None
            except (TypeError, ValueError):
                have = None
        return have

    def _max_pressure_commands(self) -> list[tuple[str, str, Any]]:
        """The write of the option "Maximum machine pressure" to the device number ``Max pressure``,
        first in the command list (before the first target or cap of a pressure phase). Only when
        the device has the number and its value differs from the option; older firmware: nothing."""
        entity = self.entities.max_pressure
        if entity is None or self._max_pressure is None:
            return []
        try:
            wanted = float(self._max_pressure())
        except (TypeError, ValueError):
            return []
        if not math.isfinite(wanted):
            return []
        wanted = round(min(MAX_PRESSURE_MAX, max(MAX_PRESSURE_MIN, wanted)), 2)
        have = self._last_value(entity)
        if have is None:
            state = self.hass.states.get(entity)
            try:
                have = float(state.state) if state is not None else None
            except (TypeError, ValueError):
                have = None  # unavailable / unknown: not known, so write
        if have is not None and abs(have - wanted) < 0.01:
            return []
        return [("number", entity, wanted)]

    def _last_value(self, entity: str) -> Any:
        """The value the device has or will get from this link: the newest still queued, else the one
        being sent, else the last one sent. A value equal to it is not sent again. Without the queue a backlog made the
        unchanged target of a phase count as moved, and the number queued again (without the mark)
        dropped the phase's own press."""
        for _, queued, value in reversed(self._queue):
            if queued == entity:
                return value
        if self._flying is not None and self._flying[0] == entity:
            return self._flying[1]
        return self._sent.get(entity)

    @callback
    def apply(self, setpoint: Setpoint, now: float, after: Any = None) -> None:
        """Send what changed. Never raises. ``after``: a task (the pump power
        write) the mode command waits for, so the device sees the power before
        the mode (it takes the power as its loop's start)."""
        try:
            commands = self.desired(setpoint, now)
        except Exception:  # noqa: BLE001 - the shot must never fail on it
            _LOGGER.exception("%s: device mode setpoint failed", self.address)
            return
        if commands:
            if after is not None and any(c[1] == self.entities.mode for c in commands):
                self._after = after
            # A newer target (or cap) without a mark drops a press that is still queued: that press
            # belongs to the older target and would mark the new one (a step down). Only a target or
            # cap write counts: the write of the maximum pressure is no new target.
            moves = (self.entities.target, self.entities.cap)
            if any(c[0] == "number" and c[1] in moves for c in commands) and not any(
                c[0] == "button" for c in commands
            ):
                self._queue = [item for item in self._queue if item[0] != "button"]
            self._queue.extend(commands)
            # Newest wins per entity: keep the last command of each, in order.
            seen: set[str] = set()
            kept = []
            for item in reversed(self._queue):
                if item[1] not in seen:
                    seen.add(item[1])
                    kept.append(item)
            self._queue = list(reversed(kept))
            # A step mark goes after the target and the mode it belongs to, whatever the order of
            # the newest-wins pass (the device drops a mark that comes before its mode change).
            self._queue.sort(key=lambda item: item[0] == "button")
            self._kick()

    def _kick(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = self._spawn(self._run())

    async def _run(self) -> None:
        while self._queue:
            domain, entity, value = self._queue.pop(0)
            if entity == self.entities.mode and self._after is not None:
                after, self._after = self._after, None
                try:
                    async with asyncio.timeout(DEVICE_CALL_TIMEOUT):
                        await asyncio.shield(after)
                except Exception:  # noqa: BLE001 - the mode goes out anyway
                    _LOGGER.debug("%s: the pump power write did not finish in time", self.address)
            self._flying = (entity, value)
            try:
                done = await self._call(domain, entity, value)
            finally:
                self._flying = None
            if done:
                self.sent_any = True
                if entity == self.entities.mode:
                    self.mode = value
                    self._watch_mode(value)
                else:
                    self._sent[entity] = value

    def _watch_mode(self, mode: str) -> None:
        """Check once, ``MODE_CONFIRM_AFTER`` s after a pressure/cap command,
        that the device shows the mode (it refuses without a valid sensor and
        keeps its old one)."""
        self.close()
        if mode == MODE_POWER:
            return

        @callback
        def _check(_now: Any) -> None:
            self._confirm = None
            try:
                self._checked(mode)
            except Exception:  # noqa: BLE001 - the shot must never fail on it
                _LOGGER.exception("%s: device mode check failed", self.address)

        self._confirm = async_call_later(self.hass, MODE_CONFIRM_AFTER, _check)

    def _checked(self, mode: str) -> None:
        state = self.hass.states.get(self.entities.mode)
        if state is None or state.state in ("unavailable", "unknown", mode):
            return  # shown, or the device is not there (a failing device is logged by its calls)
        self._refused = mode
        self.mode = (
            state.state if state.state in (MODE_POWER, MODE_PRESSURE, MODE_CAP, MODE_FLOW) else None
        )
        # Every phase asks again (the device may have recovered); only the first
        # refusal of the shot is a warning, later ones are debug.
        level = logging.DEBUG if self._refusal_logged else logging.WARNING
        self._refusal_logged = True
        _LOGGER.log(
            level,
            "%s: the pump device refused mode %s and stays in mode %s (it needs a "
            "valid pressure sensor on the device); Home Assistant's own control is "
            "not switched on mid-shot - the pump power is held",
            self.address, mode, state.state,
        )
        if self._on_refused is not None:
            self._on_refused(mode)

    @callback
    def close(self) -> None:
        """Drop a pending mode check (a newer command, the shot ended)."""
        confirm, self._confirm = self._confirm, None
        if confirm is not None:
            confirm()

    async def _call(self, domain: str, entity: str, value: Any) -> bool:
        data: dict[str, Any] = {ATTR_ENTITY_ID: entity}
        if domain == "select":
            data["option"] = value
            service = "select_option"
        elif domain == "button":
            service = "press"
        else:
            data["value"] = value
            service = "set_value"
        try:
            async with asyncio.timeout(DEVICE_CALL_TIMEOUT):
                await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - never breaks the shot
            if not self._failing:
                self._failing = True
                what = (
                    f"press {entity}" if domain == "button" else f"set {entity} to {value}"
                )
                _LOGGER.warning(
                    "%s: device mode could not %s: %s (the device keeps "
                    "its last setpoint; Home Assistant's own control is not "
                    "switched on mid-shot)", self.address, what, err,
                )
            else:
                _LOGGER.debug("%s: device mode: %s still failing: %s", self.address, entity, err)
            return False
        if self._failing:
            self._failing = False
            _LOGGER.info("%s: device mode: the device takes commands again", self.address)
        return True

    # ------------------------------------------------------------- finish

    async def async_reset(self) -> bool:
        """The shot ended: mode power, no cap. True when both were set."""
        ents = self.entities
        ok = await self._call("select", ents.mode, MODE_POWER)
        ok = await self._call("number", ents.cap, 0.0) and ok
        if ok:
            self.mode = MODE_POWER
            self._sent[ents.cap] = 0.0
        return ok


async def async_reset_device(
    hass: HomeAssistant, entities: DeviceEntities, failing: bool = False
) -> bool:
    """Set a device back to mode power with no cap (the retry of a shot's
    reset after a reload or a failure). Never raises. ``failing``: an earlier
    attempt of this failure episode failed (and warned), so this one only logs
    at debug level and says so once when the device takes commands again."""
    link = DeviceLink(hass, entities, "device reset", lambda coro: coro)  # type: ignore[arg-type]
    link._failing = failing  # noqa: SLF001 - the episode lives longer than this link
    try:
        return await link.async_reset()
    except Exception:  # noqa: BLE001 - a safety path catches everything but a cancel
        _LOGGER.exception("device mode reset failed")
        return False


__all__ = [
    "DeviceEntities", "DeviceLink", "FlowEntities", "MODE_CAP", "MODE_FLOW", "MODE_POWER", "MODE_PRESSURE",
    "MeasuredPower", "Setpoint", "async_reset_device", "detect", "detect_measured_power",
    "object_id_of_name", "object_id_of_unique_id",
]
