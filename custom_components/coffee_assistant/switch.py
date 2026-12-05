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

BREW = SwitchEntityDescription(
    key="brew",
    translation_key="brew",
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
            StationBrewSwitch(station, BREW),
            StationBrewReadySwitch(station, BREW_READY),
        ]
    )
    if station.has_pump_entities:
        async_add_entities(
            [StationThrottleLearningSwitch(station, THROTTLE_LEARNING)]
        )


class StationBrewSwitch(StationEntity, SwitchEntity):
    """"Brew": on while a brew runs, however it started.

    On starts a brew without the scale timer and turns the machine switch
    on (if configured); off ends it by hand like a cut (machine switch off,
    capture tail). It also goes off by itself when the auto-stop ends the
    brew or the scale timer stops it. Follows the brew tracker, so it is
    not restored across restarts (it starts off; a brew pending from before
    the restart shows as running until the tracker closes it).
    """

    async def async_added_to_hass(self) -> None:
        """Follow the station's brew."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.async_add_brew_listener(self.async_write_ha_state)
        )

    @property
    def is_on(self) -> bool:
        """Return True while a brew runs."""
        return self.station.brew_running

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """How the running brew started: ``switch`` or ``timer``."""
        return {"start_source": self.station.brew_start_source}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start a brew."""
        await self.station.async_start_brew()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """End the running brew."""
        self.station.async_stop_brew()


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
