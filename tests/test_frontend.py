"""The brew card's static path and its Lovelace resource (moved from b9's
test_integration, adapted to the Coffee Assistant URL)."""

from __future__ import annotations

import json
from pathlib import Path

from fakes import basic_entry, set_scale_entities
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.coffee_assistant.const import CARD_FILENAME, CARD_URL
from custom_components.coffee_assistant.frontend import _async_ensure_resource

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "coffee_assistant"
# The card resource carries the manifest version (?v=...).
VERSION = json.loads((COMPONENT / "manifest.json").read_text())["version"]


@pytest.fixture
async def lovelace(hass: HomeAssistant) -> None:
    """Lovelace in storage mode (the card resource is registered)."""
    assert await async_setup_component(hass, "lovelace", {})


async def _setup(hass: HomeAssistant, entry) -> None:
    set_scale_entities(hass)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def test_card_url_and_file() -> None:
    assert CARD_URL == "/coffee_assistant/coffee-assistant-card.js"
    assert (COMPONENT / "www" / CARD_FILENAME).is_file()


async def test_lovelace_resource_storage_mode_registered_once(
    hass: HomeAssistant, lovelace
) -> None:
    await _setup(hass, basic_entry())
    resources = hass.data["lovelace"].resources
    ours = [r for r in resources.async_items() if r["url"].startswith(CARD_URL)]
    assert [r["url"] for r in ours] == [f"{CARD_URL}?v={VERSION}"]
    assert ours[0]["type"] == "module"

    # Again (e.g. next start): no duplicate.
    await _async_ensure_resource(hass, f"{CARD_URL}?v={VERSION}")
    ours = [r for r in resources.async_items() if r["url"].startswith(CARD_URL)]
    assert len(ours) == 1

    # New version: the existing item is updated in place.
    await _async_ensure_resource(hass, f"{CARD_URL}?v=9.9.9")
    ours = [r for r in resources.async_items() if r["url"].startswith(CARD_URL)]
    assert [r["url"] for r in ours] == [f"{CARD_URL}?v=9.9.9"]

    # The card file is served.
    assert any(
        getattr(r, "canonical", None) == CARD_URL
        for r in hass.http.app.router.resources()
    )


async def test_lovelace_yaml_mode_does_not_crash(hass: HomeAssistant, caplog) -> None:
    assert await async_setup_component(
        hass, "lovelace", {"lovelace": {"mode": "yaml", "resource_mode": "yaml"}}
    )
    entry = basic_entry()
    await _setup(hass, entry)
    await hass.async_block_till_done()
    assert entry.state.name == "LOADED"
    resources = hass.data["lovelace"].resources
    assert not [r for r in resources.async_items() if r["url"].startswith(CARD_URL)]
    await _async_ensure_resource(hass, f"{CARD_URL}?v={VERSION}")
    assert "YAML mode" in caplog.text


async def test_no_lovelace_does_not_crash(hass: HomeAssistant, caplog) -> None:
    await _async_ensure_resource(hass, f"{CARD_URL}?v={VERSION}")
    assert "Lovelace not loaded" in caplog.text
