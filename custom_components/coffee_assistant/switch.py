"""Switches of the coffee station: "Prepare brew" (integration state for the
brew card) and the throttle's learning switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import StationEntity, StationThrottleEntity
from .station import CoffeeConfigEntry

PARALLEL_UPDATES = 1

BREW_READY = SwitchEntityDescription(
    key="brew_ready",
    translation_key="brew_ready",
)

THROTTLE_LEARNING = SwitchEntityDescription(
    key="throttle_learning",
    translation_key="throttle_learning",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up setting switches."""
    station = entry.runtime_data
    async_add_entities(
        [
            StationBrewReadySwitch(station, BREW_READY),
            StationThrottleLearningSwitch(station, THROTTLE_LEARNING),
        ]
    )


class StationBrewReadySwitch(StationEntity, SwitchEntity):
    """"Prepare brew": a brew is about to start (card shows an empty chart).

    Integration state kept in the station, so it is available while the
    scale is off (the dashboard can be armed before the scale connects).
    Turns itself off when the brew ends or after READY_TIMEOUT_SECONDS
    without a brew. Writes state only on change. Not restored across
    restarts (starts off).
    """

    async def async_added_to_hass(self) -> None:
        """Follow the station's brew ready state."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.async_add_ready_listener(self.async_write_ha_state)
        )

    @property
    def is_on(self) -> bool:
        """Return True while armed."""
        return self.station.brew_ready

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Arm: the brew card shows an empty live chart."""
        self.station.async_set_brew_ready(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disarm."""
        self.station.async_set_brew_ready(False)


class StationThrottleLearningSwitch(StationThrottleEntity, SwitchEntity):
    """Pump throttle: learn the power model from throttled shots (default
    off; integration state, kept in the store)."""

    @property
    def is_on(self) -> bool:
        """Learning on."""
        return self.station.autostop.throttle.learning

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Learn from the next throttled shots."""
        self.station.autostop.throttle.set_learning(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop learning (the model stays)."""
        self.station.autostop.throttle.set_learning(False)
