"""Coffee Assistant: brew tracking, auto-stop and pump control for a coffee
station, on top of any scale."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .brews import BrewHistory, brew_config_from_options
from .const import (
    BEANS_STORAGE_KEY,
    BEANS_STORAGE_VERSION,
    CONF_IMPORT_FROM,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
    MANUFACTURER,
    MODEL,
    POUR_PROFILES_STORAGE_KEY,
    PUMP_ENTITY_KEYS,
    POUR_PROFILES_STORAGE_VERSION,
    RECIPES_STORAGE_KEY,
    RECIPES_STORAGE_VERSION,
    STOP_STORAGE_KEY,
    STOP_STORAGE_VERSION,
)
from .frontend import (
    async_add_panel,
    async_register_card,
    async_watch_stations,
)
from .importer import (
    ImportFailed,
    async_reload_difluid,
    async_remove_import_done,
    async_run_import,
)
from .issues import (
    async_clear_cut_failed_issue,
    async_clear_profile_issues,
    async_clear_stop_switch_issue,
    async_clear_switch_latency_issue,
    async_clear_target_yield_issue,
)
from .pourover_profile_editor import async_register_pourover_editor
from .pressure import async_clear_pressure_unit_issue
from .profile_editor import async_register_editor
from .services import async_register_services
from .source import entity_exists
from .station import CoffeeConfigEntry, Station
from .websocket import async_register_websocket

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket API, the services and the brew card once."""
    async_register_websocket(hass)
    async_register_editor(hass)
    async_register_pourover_editor(hass)
    async_register_services(hass)
    await async_register_card(hass)
    async_watch_stations(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CoffeeConfigEntry) -> bool:
    """Set up a station."""
    if (import_from := entry.data.get(CONF_IMPORT_FROM)) is not None:
        # First setup of an imported station: the stores before anything
        # reads them; a no-op once the marker is written (importer.py).
        await _async_import(hass, entry, import_from)
    station = Station(hass, entry)
    source = station.source
    if source.is_basic:
        # Basic mode: check that the weight sensor is known (the adapter
        # starts below, after the entities exist). A sensor of an integration
        # that loads later is retried instead of failing for good.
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

    try:
        await station.brews.async_load()
        await _async_finish_setup(hass, entry, station)
    except Exception:
        await station.brews.async_close()
        raise
    return True


async def _async_finish_setup(
    hass: HomeAssistant, entry: CoffeeConfigEntry, station: Station
) -> None:
    """The setup once the brew history is loaded."""
    source = station.source
    await station.autostop.async_load()
    station.autostop.remember_learned()
    station.brews.async_start_maintenance()
    entry.runtime_data = station
    if not station.has_pump_entities:
        _async_remove_pump_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    station.async_restore_brew()
    entry.async_on_unload(station.async_listen_ha_stop())
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    # Start listening only after entities exist so the first events are seen.
    entry.async_on_unload(source.async_stop)
    source.async_start()
    # Pressure sensor (1.2.0a1): follows the option; nothing without it.
    entry.async_on_unload(station.pressure.async_stop)
    station.pressure.async_start()

    # Machine switch check (repair issue: only a switch that does not exist)
    # once all integrations are up.
    @callback
    def _check_switch(_hass: HomeAssistant) -> None:
        station.autostop.async_watch_switch()

    entry.async_on_unload(async_at_started(hass, _check_switch))
    entry.async_on_unload(station.autostop.async_stop_watching)

    # A reload keeps the issue (the setup check only reports a missing
    # switch, so an issue from a failed cut would otherwise be lost while the
    # switch is still unusable); disabling the entry clears it, removing it
    # too (async_remove_entry).
    @callback
    def _clear_issue_if_disabled() -> None:
        if entry.disabled_by is not None:
            async_clear_stop_switch_issue(hass, entry.entry_id)
            async_clear_cut_failed_issue(hass, entry.entry_id)
            async_clear_profile_issues(hass, entry.entry_id)
            station.pressure.async_remove_issue()

    entry.async_on_unload(_clear_issue_if_disabled)
    await async_add_panel(hass)


async def _async_import(
    hass: HomeAssistant, entry: CoffeeConfigEntry, difluid_entry_id: str
) -> None:
    """Take over the DiFluid data (once). All or nothing: on a failure the
    setup fails and nothing of the import stays behind."""
    try:
        done = await async_run_import(hass, entry, difluid_entry_id)
    except ImportFailed as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="import_failed",
            translation_placeholders={"error": str(err)},
        ) from err
    except OSError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="import_failed",
            translation_placeholders={"error": str(err)},
        ) from err
    if done:
        # DiFluid sees the marker at its next setup and cleans up.
        hass.async_create_task(async_reload_difluid(hass, difluid_entry_id))


@callback
def _async_remove_pump_entities(hass: HomeAssistant, entry: CoffeeConfigEntry) -> None:
    """A station without a machine switch has no pump entities: remove the
    registry entries an older version created (by unique_id and platform,
    never by entity_id). Learned data and settings stay in the stores."""
    registry = er.async_get(hass)
    for domain, keys in PUMP_ENTITY_KEYS.items():
        for key in keys:
            if entity_id := registry.async_get_entity_id(
                domain, DOMAIN, f"{entry.entry_id}_{key}"
            ):
                registry.async_remove(entity_id)


async def _async_options_updated(hass: HomeAssistant, entry: CoffeeConfigEntry) -> None:
    """A changed scale source reloads the station (the listener is attached
    to another scale); everything else applies live: brew thresholds, bean
    profiles, machine switch (re-checked)."""
    station = entry.runtime_data
    if station.options_need_reload(entry.options):
        await hass.config_entries.async_reload(entry.entry_id)
        return
    station.brew_tracker.set_config(brew_config_from_options(dict(entry.options)))
    station.autostop.async_options_updated()
    station.pressure.options_updated()


async def async_unload_entry(hass: HomeAssistant, entry: CoffeeConfigEntry) -> bool:
    """Unload a station: platforms, then hand a pending brew over."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CoffeeConfigEntry) -> None:
    """Delete stored brews and the learned models when the entry is removed."""
    async_clear_stop_switch_issue(hass, entry.entry_id)
    async_clear_switch_latency_issue(hass, entry.entry_id)
    async_clear_cut_failed_issue(hass, entry.entry_id)
    async_clear_profile_issues(hass, entry.entry_id)
    async_clear_target_yield_issue(hass, entry.entry_id)
    async_clear_pressure_unit_issue(hass, entry.entry_id)
    await BrewHistory(hass, entry.entry_id, lambda: None).async_remove()
    await Store(
        hass, STOP_STORAGE_VERSION, STOP_STORAGE_KEY.format(entry.entry_id)
    ).async_remove()
    await Store(
        hass, BEANS_STORAGE_VERSION, BEANS_STORAGE_KEY.format(entry.entry_id)
    ).async_remove()
    await Store(
        hass, RECIPES_STORAGE_VERSION, RECIPES_STORAGE_KEY.format(entry.entry_id)
    ).async_remove()
    await Store(
        hass, POUR_PROFILES_STORAGE_VERSION, POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)
    ).async_remove()
    await async_remove_import_done(hass, entry.entry_id)
