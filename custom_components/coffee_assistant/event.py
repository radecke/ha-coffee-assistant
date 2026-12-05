"""Event entities of the coffee station: auto-stop steps, pump throttle."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import (
    EventEntity,
    EventEntityDescription,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .autostop import AUTOSTOP_EVENT_TYPES
from .entity import StationEntity
from .station import CoffeeConfigEntry
from .throttle_model import THROTTLE_EVENT_TYPES

PARALLEL_UPDATES = 0

AUTO_STOP = EventEntityDescription(
    key="auto_stop",
    translation_key="auto_stop",
    event_types=list(AUTOSTOP_EVENT_TYPES),
)

THROTTLE = EventEntityDescription(
    key="throttle",
    translation_key="throttle",
    event_types=list(THROTTLE_EVENT_TYPES),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the key and auto-stop event entities."""
    station = entry.runtime_data
    async_add_entities(
        [
            StationAutoStopEvent(station, AUTO_STOP),
        ]
    )
    if station.has_pump_entities:
        async_add_entities([StationThrottleEvent(station, THROTTLE)])


class StationAutoStopEvent(StationEntity, EventEntity):
    """One event per auto-stop step: cut / switch_failed when the
    switch is turned off, then the conclusion (learned or why not).

    Integration state, available while the scale is off; writes state only
    when an event fires.
    """

    async def async_added_to_hass(self) -> None:
        """Subscribe to the auto-stop events."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.autostop.async_add_event_listener(self._async_handle)
        )

    @callback
    def _async_handle(self, event_type: str, data: dict[str, Any]) -> None:
        self._trigger_event(event_type, data)
        self.async_write_ha_state()


class StationThrottleEvent(StationAutoStopEvent):
    """Pump throttle: ``triggered`` (shot predicted too fast, first power),
    ``corrected`` (power changed), ``ended`` (shot over, pump back to
    100 %). Fired in ``observe`` too (``applied`` false: not set)."""

    async def async_added_to_hass(self) -> None:
        """Subscribe to the throttle events (not the auto-stop's)."""
        await EventEntity.async_added_to_hass(self)
        self.async_on_remove(
            self.station.autostop.throttle.async_add_event_listener(
                self._async_handle
            )
        )
