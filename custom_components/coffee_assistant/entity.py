"""Base entities of the coffee station.

All station entities are integration state, independent of the scale: they
stay available while the scale is off and write their state only when the
object they follow changes (not on every scale frame). ``unique_id`` is
``<entry_id>_<key>``; the device is the station.
"""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription

from .const import DOMAIN, MANUFACTURER, MODEL
from .station import Station


def device_info(station: Station) -> DeviceInfo:
    """The station's device."""
    return DeviceInfo(
        identifiers={(DOMAIN, station.config_entry.entry_id)},
        entry_type=DeviceEntryType.SERVICE,
        manufacturer=MANUFACTURER,
        model=MODEL,
        name=station.config_entry.title,
    )


class StationEntity(Entity):
    """Common identity of every station entity."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, station: Station, description: EntityDescription) -> None:
        """Initialize the entity."""
        self.station = station
        self.entity_description = description
        self._attr_unique_id = f"{station.config_entry.entry_id}_{description.key}"
        self._attr_device_info = device_info(station)


class StationBrewEntity(StationEntity):
    """Brew result entity: backed by stored history, always available.

    Writes state only when the history changes.
    """

    async def async_added_to_hass(self) -> None:
        """Follow the brew history."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.brews.async_add_listener(self.async_write_ha_state)
        )


class StationStopEntity(StationEntity):
    """Adaptive stop entity: integration state, always available.

    Writes state only when the learned model or the last cut brew changes.
    """

    async def async_added_to_hass(self) -> None:
        """Follow the stop model."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.autostop.async_add_listener(self.async_write_ha_state)
        )


class StationThrottleEntity(StationEntity):
    """Pump throttle entity: integration state, always available.

    Writes state only when the throttle's settings, model or values change.
    """

    async def async_added_to_hass(self) -> None:
        """Follow the throttle."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.autostop.throttle.async_add_listener(
                self.async_write_ha_state
            )
        )


class StationNextDoseEntity(StationEntity):
    """Next dose entity: integration state, always available.

    Writes state only when the dose of the next brew or its source changes.
    """

    async def async_added_to_hass(self) -> None:
        """Follow the next dose."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.async_add_next_dose_listener(self.async_write_ha_state)
        )
