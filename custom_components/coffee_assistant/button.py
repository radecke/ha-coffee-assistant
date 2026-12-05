"""Buttons of the coffee station: tare the scale, forget the learned models."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import StationEntity, StationStopEntity, StationThrottleEntity
from .station import CoffeeConfigEntry

PARALLEL_UPDATES = 1

TARE = ButtonEntityDescription(
    key="tare",
    translation_key="tare",
)

RESET_STOP_LEARNING = ButtonEntityDescription(
    key="reset_stop_learning",
    translation_key="reset_stop_learning",
    entity_category=EntityCategory.CONFIG,
)

RESET_THROTTLE_LEARNING = ButtonEntityDescription(
    key="reset_throttle_learning",
    translation_key="reset_throttle_learning",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    station = entry.runtime_data
    async_add_entities(
        [
            StationTareButton(station, TARE),
            StationResetStopButton(station, RESET_STOP_LEARNING),
        ]
    )
    if station.has_pump_entities:
        async_add_entities(
            [StationResetThrottleButton(station, RESET_THROTTLE_LEARNING)]
        )


class StationTareButton(StationEntity, ButtonEntity):
    """Tares the station's scale (provider command, or the tare button entity
    of the basic mode). Available only while the scale has the capability
    ``tare``; pressing it with a scale that cannot raises an error."""

    async def async_added_to_hass(self) -> None:
        """Follow the scale (connection, attached or lost)."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.async_add_listener(self.async_write_ha_state)
        )

    @property
    def available(self) -> bool:
        """The scale can be tared."""
        return self.station.can_tare

    async def async_press(self) -> None:
        """Tare."""
        await self.station.async_tare()


class StationResetStopButton(StationStopEntity, ButtonEntity):
    """Forgets the learned stop model (back to the prior)."""

    async def async_press(self) -> None:
        """Reset; works while the scale is off."""
        self.station.autostop.async_reset()


class StationResetThrottleButton(StationThrottleEntity, ButtonEntity):
    """Forgets the learned pump power model and the learned prediction
    exponent (back to their start values)."""

    async def async_press(self) -> None:
        """Reset; works while the scale is off."""
        self.station.autostop.throttle.async_reset()
