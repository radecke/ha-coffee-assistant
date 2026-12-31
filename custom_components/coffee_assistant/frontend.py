"""Serve the Coffee Assistant brew card and register it as a Lovelace resource."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import (
    async_panel_exists,
    async_remove_panel,
)
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.start import async_at_started
from homeassistant.loader import async_get_integration

from .const import (
    CARD_FILENAME,
    CARD_URL,
    DOMAIN,
    PANEL_ELEMENT,
    PANEL_FILENAME,
    PANEL_ICON,
    PANEL_URL,
    PANEL_URL_PATH,
)

_LOGGER = logging.getLogger(__name__)


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card JS and add it to Lovelace resources (storage mode)."""
    integration = await async_get_integration(hass, DOMAIN)
    url = f"{CARD_URL}?v={integration.version}"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_URL,
                str(Path(__file__).parent / "www" / CARD_FILENAME),
                cache_headers=False,
            ),
            StaticPathConfig(
                PANEL_URL,
                str(Path(__file__).parent / "www" / PANEL_FILENAME),
                cache_headers=False,
            ),
        ]
    )

    async def _register_resource(hass: HomeAssistant) -> None:
        try:
            await _async_ensure_resource(hass, url)
        except Exception:  # noqa: BLE001 - never break setup over the card
            _LOGGER.warning(
                "Could not register the Coffee Assistant brew card as a Lovelace resource; "
                "add %s (JavaScript module) manually",
                url,
                exc_info=True,
            )

    async_at_started(hass, _register_resource)


async def async_add_panel(hass: HomeAssistant) -> None:
    """The sidebar entry of the analysis (one for all stations; not admin only).

    ``card_url`` is exactly the URL of the Lovelace resource: the same module,
    so the card's elements are defined once.
    """
    if async_panel_exists(hass, PANEL_URL_PATH):
        return
    version = (await async_get_integration(hass, DOMAIN)).version
    if async_panel_exists(hass, PANEL_URL_PATH):  # another entry meanwhile
        return
    german = str(hass.config.language).lower().startswith("de")
    await async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title="Kaffee-Auswertung" if german else "Coffee analysis",
        sidebar_icon=PANEL_ICON,
        module_url=f"{PANEL_URL}?v={version}",
        config={"card_url": f"{CARD_URL}?v={version}"},
        require_admin=False,
    )


@callback
def async_watch_stations(hass: HomeAssistant) -> None:
    """Take the sidebar entry away with the last station that is not disabled.

    Watched on the entries, not on unload: a reload unloads too and must keep
    the entry (Home Assistant leaves an open panel when it is removed), and a
    station that is disabled while it waits for a retry is never unloaded.
    """

    @callback
    def _changed(_change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if (
            entry.domain == DOMAIN
            and async_panel_exists(hass, PANEL_URL_PATH)
            and not hass.config_entries.async_entries(
                DOMAIN, include_ignore=False, include_disabled=False
            )
        ):
            async_remove_panel(hass, PANEL_URL_PATH)

    async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _changed)


async def _async_ensure_resource(hass: HomeAssistant, url: str) -> None:
    lovelace: Any = hass.data.get("lovelace")
    if lovelace is None:
        _LOGGER.info("Lovelace not loaded; add %s as a resource manually", url)
        return
    if isinstance(lovelace, dict):  # older Home Assistant
        mode = lovelace.get("mode")
        resources = lovelace.get("resources")
    else:
        mode = getattr(lovelace, "resource_mode", getattr(lovelace, "mode", None))
        resources = getattr(lovelace, "resources", None)
    if mode != "storage" or resources is None:
        _LOGGER.info(
            "Lovelace resources are in YAML mode; add this to your resources: "
            "url: %s, type: module",
            url,
        )
        return
    if not getattr(resources, "loaded", True):
        await resources.async_load()
        resources.loaded = True
    for item in resources.async_items():
        current: str = item.get("url", "")
        if current.split("?", 1)[0] != CARD_URL:
            continue
        if current != url:
            await resources.async_update_item(
                item["id"], {"res_type": "module", "url": url}
            )
            _LOGGER.debug("Updated Lovelace resource to %s", url)
        return
    await resources.async_create_item({"res_type": "module", "url": url})
    _LOGGER.debug("Registered Lovelace resource %s", url)
