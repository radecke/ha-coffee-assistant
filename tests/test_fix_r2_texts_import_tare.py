"""Fix round 2: C4 (issue text without the scale's name), C5 (import only from
a DiFluid whose provider is registered), C6 (tare button follows the tare
entity)."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402

from fakes import FakeProvider, TARE, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import _setup, basic_clock  # noqa: E402,F401
from test_import import (  # noqa: E402,F401
    DATASETS,
    make_difluid,
    start_flow,
)

from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from custom_components.coffee_assistant.importer import difluid_device_id  # noqa: E402
from custom_components.coffee_assistant.issues import async_update_profile_issues  # noqa: E402
from custom_components.coffee_assistant.provider_api import DATA_PROVIDERS  # noqa: E402


# ------------------------------------------------------------------ C4


@pytest.mark.parametrize("language", ["en", "de", "fr"])
async def test_bloom_issue_without_the_scale_name_has_its_own_text(
    hass: HomeAssistant, language: str
) -> None:
    """No device name known: another translation key (no placeholder to fill
    with a word in one language), in every language the same code path."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    hass.config.language = language
    entry = MockConfigEntry(domain=DOMAIN, title="Kitchen", options={})
    entry.add_to_hass(hass)
    reg = ir.async_get(hass)
    issue_id = f"profile_bloom_scale_auto_stop_{entry.entry_id}"
    async_update_profile_issues(hass, entry, "Blooming", True, None, None)
    issue = reg.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_key == "profile_bloom_scale_auto_stop_unnamed"
    assert "scale" not in issue.translation_placeholders
    # With the name: the text that names it.
    async_update_profile_issues(hass, entry, "Blooming", True, None, None, scale="Kitchen scale")
    issue = reg.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_key == "profile_bloom_scale_auto_stop"
    assert issue.translation_placeholders["scale"] == "Kitchen scale"
    async_update_profile_issues(hass, entry, None, False, None, None)
    assert reg.async_get_issue(DOMAIN, issue_id) is None


def test_the_unnamed_issue_text_exists_in_every_language_file() -> None:
    import json
    from pathlib import Path

    root = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        issues = json.loads((root / name).read_text(encoding="utf-8"))["issues"]
        text = issues["profile_bloom_scale_auto_stop_unnamed"]
        assert "{scale}" not in text["title"] + text["description"], name
        assert "{profile}" in text["title"] and "{name}" in text["title"], name


# ------------------------------------------------------------------ C5


async def test_c5_migrated_difluid_that_is_not_loaded_gets_a_hint_not_the_import(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock
) -> None:
    """Entry minor 6 (b10, or b10 and then back to b9: the minor stays), but
    no provider registered: no import menu, a hint to get DiFluid running."""
    data = DATASETS["b9-live-recipes"]
    make_difluid(hass, hass_storage, data["options"], data["stores"], minor=6, provider=False)
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "difluid_not_loaded"
    assert result["description_placeholders"] == {"scales": "Kitchen scale"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"


async def test_c5_import_offered_once_the_provider_is_registered(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock
) -> None:
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(
        hass, hass_storage, data["options"], data["stores"], minor=6, provider=False
    )
    result = await start_flow(hass)
    assert result["step_id"] == "difluid_not_loaded"
    hass.config_entries.flow.async_abort(result["flow_id"])
    hass.data.setdefault(DATA_PROVIDERS, {})[difluid_device_id(hass, source)] = FakeProvider()
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["station", "import_difluid"]


async def test_c5_not_loaded_and_too_old_entries_get_both_hints(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock
) -> None:
    data = DATASETS["b9-live-recipes"]
    make_difluid(hass, hass_storage, data["options"], data["stores"], minor=6, provider=False)
    make_difluid(
        hass, hass_storage, data["options"], data["stores"],
        minor=5, title="Old scale", address="11:22:33:44:55:66",
    )
    result = await start_flow(hass)
    assert result["step_id"] == "difluid_not_loaded"
    assert result["description_placeholders"] == {"scales": "Kitchen scale"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "difluid_update"
    assert result["description_placeholders"] == {"scales": "Old scale"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "user"


# ------------------------------------------------------------------ C6


async def test_c6_basic_tare_button_follows_the_tare_entity(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    entry = basic_entry()
    await _setup(hass, entry)
    station = entry.runtime_data
    button = "button.kitchen_tare"
    assert station.can_tare and hass.states.get(button).state != "unavailable"
    hass.states.async_set(TARE, "unavailable")
    await hass.async_block_till_done()
    assert not station.can_tare
    assert hass.states.get(button).state == "unavailable"
    hass.states.async_set(TARE, "2026-11-29T10:00:00+00:00")
    await hass.async_block_till_done()
    assert station.can_tare
    assert hass.states.get(button).state != "unavailable"
    # the entity removed altogether
    hass.states.async_remove(TARE)
    await hass.async_block_till_done()
    assert hass.states.get(button).state == "unavailable"
