"""Basic mode: a scale made of plain Home Assistant entities.

``BasicScale`` is a provider object of the scale contract (``provider_api``,
duck-typed like any provider), so the station treats both modes the same way.
It follows the weight sensor (every state write, also an unchanged value) and
the optional flow sensor, timer binary sensor and tare button.

What the entities cannot give, and what the adapter does about it:

- **Weight** comes in the sensor's unit (g, oz, lb, kg, mg ...) and is
  converted to grams with Home Assistant's ``MassConverter``. ``unavailable``,
  ``unknown``, a non-numeric value or a unit that is not a mass is never a
  weight: ``on_sample(None, ...)`` (contract: frame without usable weight, the
  consumer goes back to full pump power and never takes it as a value).
  ``unavailable`` also reports the connection as lost (``on_connection``).
- **Flow** is used from the flow sensor only when its unit is mass per second
  (g/s, kg/s, oz/s ...). A volume flow (mL/s) or any other unit is ignored,
  also while the sensor has no usable value, and the flow is derived from the
  weight with the auto-stop's own ``FlowEstimator`` (Theil-Sen slope).
- **Timer**: entities carry no timer count, but the brew tracker starts a brew
  from a count. With a timer entity the adapter therefore keeps its own count
  of whole seconds on the host's monotonic clock, like a scale timer: it
  counts while the entity is ``on`` and holds the value while it is ``off``.
  A timer that is turned on again within ``COUNT_CONTINUE_SECONDS`` of its
  stop continues the count (a pour-over pause; the tracker tells a continued
  brew from a new shot by the cup being lifted or a new dose, as with a scale
  whose timer is continued). After a longer stop the count starts at 0 again,
  as if the scale's timer had been reset: a frame with the count 0 is sent
  before the timer state, so a brew never starts from the old count (it would
  start far too early and carry the pause in its duration). The count is
  declared (``timer_count``) because it is real for the tracker, but it has no
  backlog or stall information: it is the host clock. Without a timer entity
  there is no count and no timer state: only the station's Brew switch starts
  a brew.
- **Commands**: there is no generic way to stop a timer, so
  ``async_stop_timer`` raises (the auto-stop then keeps the normal capture
  tail and the brew ends when the timer is stopped by hand). The tare button
  is pressed with ``press``.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import math
import time
from typing import Any

from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import Event, HomeAssistant, State, callback, split_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util.unit_conversion import MassConverter

from .brew import BrewConfig
from .const import (
    CONF_FLOW_ENTITY,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
)
from .provider_api import CONTRACT_VERSION, Capabilities, ProviderEventHub
from .stop_model import FlowEstimator

_LOGGER = logging.getLogger(__name__)

UNIT_ATTRIBUTE = "unit_of_measurement"

# A timer entity turned on again within this time of its stop continues its
# count; after a longer pause the count starts at 0. The same window the brew
# tracker uses to continue a stopped brew (``BrewConfig.resume_window_seconds``).
COUNT_CONTINUE_SECONDS = BrewConfig.resume_window_seconds


def mass_to_grams(value: float, unit: str | None) -> float | None:
    """``value`` in the mass ``unit`` as grams; None when the unit is no mass
    (or missing) or the result is not a finite number."""
    if not unit:
        return None
    if unit == "g":
        return value
    if unit not in MassConverter.VALID_UNITS:
        return None
    try:
        grams = MassConverter.convert(value, unit, "g")
    except (HomeAssistantError, ValueError, ArithmeticError):
        return None
    return grams if math.isfinite(grams) else None


def mass_flow_to_g_s(value: float, unit: str | None) -> float | None:
    """A flow in mass per second (g/s, kg/s, oz/s ...) as g/s; None for any
    other unit (mL/s, L/min, no unit ...)."""
    if not unit:
        return None
    mass, separator, per = unit.partition("/")
    if not separator or per.strip() != "s":
        return None
    return mass_to_grams(value, mass.strip())


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _timer_running(state: State | None) -> bool | None:
    """True/False for ``on``/``off``; None for anything else."""
    if state is None:
        return None
    if state.state == STATE_ON:
        return True
    if state.state == STATE_OFF:
        return False
    return None


class BasicScale:
    """The scale of a station in basic mode (a contract provider over entities)."""

    contract_version = CONTRACT_VERSION

    def __init__(
        self,
        hass: HomeAssistant,
        options: dict[str, Any],
        on_change: Callable[[], None] | None = None,
        run_ended: bool = False,
        on_run_ended: Callable[[bool], None] | None = None,
    ) -> None:
        """Nothing listens until ``async_start``. ``on_change``: called when
        the tare entity's availability changes (the station's tare button).
        ``run_ended`` / ``on_run_ended``: the run of the timer entity belongs
        to a brew the station ended (see ``brew_ended``); the station keeps
        the flag in its store, so it survives a reload."""
        self._hass = hass
        self._on_change = on_change
        self.weight_entity: str | None = options.get(CONF_WEIGHT_ENTITY) or None
        self.flow_entity: str | None = options.get(CONF_FLOW_ENTITY) or None
        self.tare_entity: str | None = options.get(CONF_TARE_ENTITY) or None
        self.timer_entity: str | None = options.get(CONF_TIMER_ENTITY) or None
        self.hub = ProviderEventHub()
        self._flow = FlowEstimator()
        self._unsubs: list[Callable[[], None]] = []
        self._connected: bool | None = None
        # Timer count: whole seconds counted so far while the entity was on
        # (``_count_base``), plus the running stretch (since ``_t_on``).
        self._count_base = 0
        self._t_on: float | None = None
        # When the count stopped running (monotonic), None: never ran.
        self._t_stopped: float | None = None
        self._timer_reported: bool | None = None
        # The last usable weight frame (grams, flow): repeated with the count
        # 0 when the count restarts, None while the weight is unusable.
        self._last_frame: tuple[float, float | None] | None = None
        # The station ended a brew while the timer entity was counting: the
        # count restarts at 0 when the entity stops (``brew_ended``).
        self._restart_when_stopped = False
        # The count was reset and no frame has carried the 0 to the consumer.
        self._zero_unsent = False
        # The entity's current run belongs to a brew the station ended: until
        # the entity was ``off`` once, an ``on`` (also after ``unavailable``
        # or a reload) is the same run, not a new one.
        self._run_ended = run_ended
        self._on_run_ended = on_run_ended

    # ------------------------------------------------------------- contract

    @property
    def capabilities(self) -> Capabilities:
        """Read live: the flow sensor's unit may only be known after start."""
        has_timer = self.timer_entity is not None
        return Capabilities(
            timer_count=has_timer,
            timer_state=has_timer,
            tare=self.tare_entity is not None,
            flow=self.flow_sensor_usable,
            auto_stop_timing=None,
        )

    def add_listener(self, listener: Any) -> Callable[[], None]:
        """Subscribe a consumer; returns an idempotent unsubscribe."""
        return self.hub.add_listener(listener)

    @callback
    def brew_ended(self) -> None:
        """The station ended a brew by its own command (the auto-stop of a
        timer entity brew, the Brew switch off) while the timer entity may
        still be counting. The entity keeps counting past the brew's end, so
        when it stops its held count would be above the brew's stop count and
        the tracker would take it for the same brew counting on (a duplicate
        with the old start). The count therefore restarts at 0 when the entity
        stops (or becomes unavailable): a new run, never a continued one."""
        if self._t_on is not None:
            self._restart_when_stopped = True
            self._set_run_ended(True)

    def _set_run_ended(self, ended: bool) -> None:
        if ended == self._run_ended:
            return
        self._run_ended = ended
        if self._on_run_ended is not None:
            self._on_run_ended(ended)

    async def async_stop_timer(self) -> None:
        """No generic stop command exists for a timer entity."""
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="basic_mode_no_timer_stop"
        )

    async def async_request_timer_state(self) -> None:
        """Answer from the timer entity's current state (no scale to ask)."""
        if self.timer_entity is None:
            return
        running = _timer_running(self._hass.states.get(self.timer_entity))
        if running is not None:
            self.hub.emit_timer_state(running, False)

    async def async_tare(self) -> None:
        """Press the tare button entity."""
        if self.tare_entity is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="basic_mode_no_tare"
            )
        await self._hass.services.async_call(
            split_entity_id(self.tare_entity)[0],
            "press",
            {"entity_id": self.tare_entity},
            blocking=True,
        )

    # ------------------------------------------------------------ lifecycle

    @callback
    def async_start(self) -> None:
        """Follow the entities and report what they say right now."""
        if self.weight_entity is not None:
            self._unsubs.append(
                async_track_state_change_event(
                    self._hass, [self.weight_entity], self._weight_changed
                )
            )
            # state_reported: the state was written again with the same value
            # (HA 2026.5.4 and 2026.11.3, helpers/event.py): a frame too.
            self._unsubs.append(
                async_track_state_report_event(
                    self._hass, [self.weight_entity], self._weight_reported
                )
            )
        if self.timer_entity is not None:
            self._unsubs.append(
                async_track_state_change_event(
                    self._hass, [self.timer_entity], self._timer_changed
                )
            )
        if self.tare_entity is not None:
            self._unsubs.append(
                async_track_state_change_event(
                    self._hass, [self.tare_entity], self._tare_changed
                )
            )
        # Startup: only what is known is reported. No weight sample (there is
        # no frame yet; the next write is the first one), the timer state
        # only when it is valid.
        if self.weight_entity is not None:
            self._track_connection(self._hass.states.get(self.weight_entity))
        if self.timer_entity is not None:
            self._timer(self._hass.states.get(self.timer_entity))

    @callback
    def async_stop(self) -> None:
        """Drop every subscription and listener (unload)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        self.hub.clear()

    # ------------------------------------------------------------ diagnostics

    @property
    def flow_sensor_usable(self) -> bool:
        """The flow entity reports a mass per second (by its unit)."""
        if self.flow_entity is None:
            return False
        state = self._hass.states.get(self.flow_entity)
        if state is None:
            return False
        return mass_flow_to_g_s(0.0, state.attributes.get(UNIT_ATTRIBUTE)) is not None

    @property
    def tare_available(self) -> bool:
        """The tare button entity exists and is not unavailable."""
        if self.tare_entity is None:
            return False
        state = self._hass.states.get(self.tare_entity)
        return state is not None and state.state != STATE_UNAVAILABLE

    @callback
    def _tare_changed(self, event: Event[Any]) -> None:
        """Only an availability change matters (a press changes the state's
        timestamp, not its availability)."""
        old, new = event.data["old_state"], event.data["new_state"]
        was = old is not None and old.state != STATE_UNAVAILABLE
        now = new is not None and new.state != STATE_UNAVAILABLE
        if was != now and self._on_change is not None:
            self._on_change()

    @property
    def weight_available(self) -> bool:
        """The weight entity shows a usable weight right now (a number in a
        mass unit): the precondition of the station's Brew switch."""
        if self.weight_entity is None:
            return False
        return self._grams(self._hass.states.get(self.weight_entity)) is not None

    def diagnostics(self) -> dict[str, Any]:
        """What the adapter does with the entities right now."""
        return {
            "flow_source": "sensor" if self.flow_sensor_usable else "derived",
            "timer_count_source": "host_clock" if self.timer_entity else None,
            "timer_count": self._count(time.monotonic()),
        }

    # ---------------------------------------------------------------- weight

    @callback
    def _weight_changed(self, event: Event[Any]) -> None:
        self._weight(event.data["new_state"])

    @callback
    def _weight_reported(self, event: Event[Any]) -> None:
        self._weight(event.data["new_state"])

    @callback
    def _track_connection(self, state: State | None) -> None:
        """``unavailable`` = scale gone; a number = scale there; anything else
        (``unknown``, text) says nothing about the connection."""
        if state is None or state.state == STATE_UNAVAILABLE:
            connected: bool | None = False
        elif _number(state.state) is not None:
            connected = True
        else:
            connected = None
        if connected is not None and connected != self._connected:
            self._connected = connected
            if not connected and self._t_on is None:
                # The weight is gone while the timer is stopped: the tracker
                # forgets what it saw (``disconnect``) and takes a count
                # above its stop value after the gap for a timer that went on
                # counting. The entity's count does not: it restarts at 0.
                self._restart_count()
            self.hub.emit_connection(connected)

    @callback
    def _weight(self, state: State | None) -> None:
        """One state write of the weight sensor = one frame."""
        mono, wall = time.monotonic(), time.time()
        self._track_connection(state)
        grams = self._grams(state)
        if grams is None:
            # No usable weight: never a value (contract: None).
            self._last_frame = None
            self._zero_unsent = False
            self.hub.emit_sample(None, None, self._count(mono), mono, wall)
            return
        flow = self._sensor_flow()
        if flow is None:
            flow = self._flow.feed(mono, grams)
        self._last_frame = (grams, flow)
        self._zero_unsent = False
        self.hub.emit_sample(grams, flow, self._count(mono), mono, wall)

    @staticmethod
    def _grams(state: State | None) -> float | None:
        if state is None:
            return None
        value = _number(state.state)
        if value is None:
            return None
        return mass_to_grams(value, state.attributes.get(UNIT_ATTRIBUTE))

    def _sensor_flow(self) -> float | None:
        """The flow sensor's value in g/s; None: derive the flow instead."""
        if self.flow_entity is None:
            return None
        state = self._hass.states.get(self.flow_entity)
        if state is None:
            return None
        value = _number(state.state)
        if value is None:
            return None
        return mass_flow_to_g_s(value, state.attributes.get(UNIT_ATTRIBUTE))

    # ----------------------------------------------------------------- timer

    @callback
    def _timer_changed(self, event: Event[Any]) -> None:
        self._timer(event.data["new_state"])

    def _count(self, mono: float) -> int | None:
        if self.timer_entity is None:
            return None
        if self._t_on is None:
            return self._count_base
        return self._count_base + int(mono - self._t_on)

    def _restart_count(self) -> None:
        """The count is back at 0 (never ran, nothing to continue)."""
        if self._count_base:
            self._zero_unsent = True
        self._count_base = 0
        self._t_stopped = None
        self._restart_when_stopped = False

    @callback
    def _timer(self, state: State | None) -> None:
        """The timer entity changed. ``on`` counts, ``off`` holds; the entity
        being unavailable/unknown holds the count and says nothing else. A
        change of the valid value is reported (never a reset: an entity does
        not say whether the timer is back at 0)."""
        running = _timer_running(state)
        mono = time.monotonic()
        if running is True and self._t_on is None and self._run_ended:
            # Still the run of a brew the station ended (unavailable -> on, or
            # on at a reload): it neither counts nor reports. Only ``off``
            # releases it; the Brew switch can always start a brew.
            return
        if running is False:
            self._set_run_ended(False)
        if running is True and self._t_on is None:
            if (
                self._count_base
                and self._t_stopped is not None
                and mono - self._t_stopped > COUNT_CONTINUE_SECONDS
            ):
                self._restart_count()
            if self._zero_unsent and self._last_frame is not None:
                # A new run: the count starts at 0, and the consumer sees it
                # before the timer state (a state without a frame in between
                # would start from the old count).
                grams, flow = self._last_frame
                self.hub.emit_sample(grams, flow, 0, mono, time.time())
            self._zero_unsent = False
            self._t_on = mono
        elif running is not True and self._t_on is not None:
            self._count_base += int(mono - self._t_on)
            self._t_on = None
            self._t_stopped = mono
            if self._restart_when_stopped:
                # The brew ended while the entity counted on: this count is
                # not a continuation of that brew.
                self._restart_count()
        if running is not None and running != self._timer_reported:
            self._timer_reported = running
            self.hub.emit_timer_state(running, False)
