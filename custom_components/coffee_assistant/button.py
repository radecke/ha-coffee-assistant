"""Buttons of the coffee station: forget the learned models."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import StationStopEntity, StationThrottleEntity
from .station import CoffeeConfigEntry

PARALLEL_UPDATES = 1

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
            StationResetStopButton(station, RESET_STOP_LEARNING),
            StationResetThrottleButton(station, RESET_THROTTLE_LEARNING),
        ]
    )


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
