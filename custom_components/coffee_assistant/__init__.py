"""Coffee Assistant: brew tracking, auto-stop and pump control for a coffee
station, on top of any scale."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType

from .const import CONF_WEIGHT_ENTITY, DOMAIN, MANUFACTURER, MODEL
from .source import ScaleSource, entity_exists

type CoffeeConfigEntry = ConfigEntry[StationRuntime]


@dataclass
class StationRuntime:
    """Minimal runtime object of a loaded station (``entry.runtime_data``).

    T3 replaces it with ``Station``. The options flow reads ``autostop`` from
    ``runtime_data`` when it exists; this skeleton has none, so the flow works
    from the stored options.
    """

    source: ScaleSource


async def async_setup_entry(hass: HomeAssistant, entry: CoffeeConfigEntry) -> bool:
    """Set up a station."""
    source = ScaleSource(hass, dict(entry.options))
    if source.is_basic:
        # Basic mode: only check that the weight sensor is known; the adapter
        # is built in T4. A sensor of an integration that loads later is
        # retried instead of failing for good.
        weight = entry.options.get(CONF_WEIGHT_ENTITY)
        if not weight:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="weight_entity_not_configured",
            )
        if not entity_exists(hass, weight):
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="weight_entity_missing",
                translation_placeholders={"entity_id": weight},
            )

    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        entry_type=DeviceEntryType.SERVICE,
        manufacturer=MANUFACTURER,
        model=MODEL,
        name=entry.title,
    )

    entry.runtime_data = StationRuntime(source=source)
    source.async_start()
    entry.async_on_unload(source.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CoffeeConfigEntry) -> bool:
    """Unload a station (no platforms yet; ``async_on_unload`` does the work)."""
    return True


async def _async_options_updated(hass: HomeAssistant, entry: CoffeeConfigEntry) -> None:
    """Reload on every options change (scale source, detection, ...)."""
    await hass.config_entries.async_reload(entry.entry_id)
