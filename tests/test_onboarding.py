"""Onboarding (decision 0073): the last page of a new station, the pump
entities only with a machine switch, and the texts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import patch
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import (  # noqa: E402
    WEIGHT,
    basic_entry,
    set_scale_entities,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_SCALE_MODE,
    CONF_STOP_SWITCH,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
    PUMP_ENTITY_KEYS,
    STOP_STORAGE_KEY,
)

from test_import import reloads  # noqa: E402,F401

PLUG = "switch.espresso_machine"
COMPONENT = Path(__file__).resolve().parent.parent / "custom_components" / "coffee_assistant"

# The 15 entities of the pump family (decision 0073), by platform and key.
FAMILY = {
    "select": ["throttle_mode"],
    "number": [
        "target_shot_time", "throttle_floor", "standard_pump_power",
        "allonge_flow", "full_flow", "half_flow", "rest_flow",
    ],
    "sensor": [
        "predicted_shot_time", "last_pump_power", "throttle_power_exponent",
        "throttle_samples",
    ],
    "switch": ["throttle_learning"],
    "button": ["reset_throttle_learning"],
    "event": ["throttle"],
}
# What stays for every station (a sample of the other entities).
ALWAYS = {
    "select": ["pump_profile", "recipe", "bean"],
    "number": ["target_ratio", "grind_setting", "fallback_dose"],
    "switch": ["brew", "brew_ready"],
    "event": ["auto_stop"],
}


def _unique_id(entry: MockConfigEntry, key: str) -> str:
    return f"{entry.entry_id}_{key}"


def _registered(hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, _unique_id(entry, key))


def _family(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, str | None]:
    return {
        f"{d}.{k}": _registered(hass, entry, d, k) for d, keys in FAMILY.items() for k in keys
    }


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", {"friendly_name": "Espresso machine"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


# ------------------------------------------------------------------ the flow


async def _new_station(hass: HomeAssistant, extras: dict[str, Any]):
    set_scale_entities(hass)
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(
        result["flow_id"], {"name": "Home", CONF_SCALE_MODE: "basic"}
    )
    result = await flow.async_configure(result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT})
    assert result["step_id"] == "extras"
    return await flow.async_configure(result["flow_id"], extras)


async def test_new_station_shows_the_last_page_then_creates(hass: HomeAssistant) -> None:
    result = await _new_station(hass, {CONF_STOP_SWITCH: PLUG, "stop_switch_type": "relay"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "done"
    assert result["data_schema"].schema == {}
    assert hass.config_entries.async_entries(DOMAIN) == []  # nothing yet
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_STOP_SWITCH] == PLUG
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_new_station_without_switch_gets_the_page_without_the_auto_stop_point(
    hass: HomeAssistant,
) -> None:
    result = await _new_station(hass, {})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "done_no_switch"
    assert hass.config_entries.async_entries(DOMAIN) == []
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_STOP_SWITCH not in result["options"]


async def test_import_does_not_show_the_last_page(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """The DiFluid import goes from the name straight to the station."""
    import test_import as imp

    data = imp.DATASETS["b9-live-recipes"]
    imp.make_difluid(hass, hass_storage, data["options"], data["stores"])
    seen: list[str] = []
    real = hass.config_entries.flow.async_configure

    async def spy(flow_id, user_input=None):
        result = await real(flow_id, user_input)
        seen.append(result.get("step_id") or str(result["type"]))
        return result

    with patch.object(hass.config_entries.flow, "async_configure", spy):
        entry = await imp.run_import(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert seen == ["import_name", str(FlowResultType.CREATE_ENTRY)]


# ------------------------------------------------------------------ entities


async def test_station_without_switch_has_no_pump_entity(hass: HomeAssistant) -> None:
    entry = basic_entry()
    await _setup(hass, entry)
    assert len(_family(hass, entry)) == 15
    assert set(_family(hass, entry).values()) == {None}
    # No state either, and the others are there.
    for domain, keys in ALWAYS.items():
        for key in keys:
            assert _registered(hass, entry, domain, key), (domain, key)
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) > 20
    # PUMP_ENTITY_KEYS (the one list the removal uses) is the same 15.
    assert {d: list(k) for d, k in PUMP_ENTITY_KEYS.items()} == FAMILY


async def test_station_with_switch_has_all_pump_entities(hass: HomeAssistant) -> None:
    entry = basic_entry(**{CONF_STOP_SWITCH: PLUG})
    await _setup(hass, entry)
    family = _family(hass, entry)
    assert len(family) == 15 and all(family.values()), family
    for entity_id in family.values():
        assert hass.states.get(entity_id) is not None


async def test_provider_station_follows_the_same_rule(hass: HomeAssistant) -> None:
    """Not only the basic mode: a station on a provider too (two setups)."""
    from fakes import FakeProvider, add_scale_device, provider_entry, register_provider

    for extra, expected in (({}, False), ({CONF_STOP_SWITCH: PLUG}, True)):
        device_id = add_scale_device(hass, f"Scale {expected}")
        register_provider(hass, device_id, FakeProvider())
        entry = provider_entry(device_id, **extra)
        await _setup(hass, entry)
        assert all(_family(hass, entry).values()) is expected
        assert any(_family(hass, entry).values()) is expected


async def test_setting_and_removing_the_switch_adds_and_removes_the_family(
    hass: HomeAssistant,
) -> None:
    entry = basic_entry()
    await _setup(hass, entry)
    assert not any(_family(hass, entry).values())
    # Set: the station reloads and the 15 appear (registry, same unique_id).
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_STOP_SWITCH: PLUG}
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert all(_family(hass, entry).values())
    # Another switch: no reload needed, the family stays.
    station = entry.runtime_data
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_STOP_SWITCH: "switch.other"}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is station and all(_family(hass, entry).values())
    # Remove: they go.
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != CONF_STOP_SWITCH}
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert not any(_family(hass, entry).values())
    assert _registered(hass, entry, "select", "pump_profile")  # stays


async def test_upgrade_removes_old_entries_and_keeps_the_learned_data(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A station of an older version, no switch: the registry holds the 15 and
    the store holds learned throttle data. The setup removes the entries (by
    unique_id) and writes nothing to the store."""
    from custom_components.coffee_assistant import throttle as throttle_mod
    from custom_components.coffee_assistant.stop_model import LearningJournal
    from custom_components.coffee_assistant.throttle_model import (
        ThrottleModel,
        throttle_journal,
    )

    entry = basic_entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = {}
    for domain, keys in FAMILY.items():
        for key in keys:
            old[(domain, key)] = registry.async_get_or_create(
                domain, DOMAIN, _unique_id(entry, key), config_entry=entry,
                suggested_object_id=f"home_{key}",
            ).entity_id
    # An entity with another unique_id and a friendly name like the family's
    # name stays: removal is by unique_id, never by entity_id.
    other = registry.async_get_or_create(
        "sensor", DOMAIN, f"{entry.entry_id}_last_dose", config_entry=entry,
        suggested_object_id="home_throttle_samples_lookalike",
    ).entity_id
    journal = throttle_journal()
    model = ThrottleModel()
    for brew_id, (a, b, r) in (("b1", (100, 50, 0.4)), ("b2", (100, 60, 0.55))):
        assert model.update(a, b, r)
        journal.add(
            LearningJournal.make({"d_from": a, "d_to": b, "ratio": r}, brew_id, None, None)
        )
    throttle_data = throttle_mod.default_store()
    throttle_data["model"] = model.to_dict()
    throttle_data["journal"] = journal.to_dict()
    throttle_data["settings"] = {**throttle_data.get("settings", {}), "target_time": 27.0}
    key = STOP_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {
        "version": 1, "minor_version": 6, "key": key,
        "data": {"settings": {"target_ratio": 2.0, "bean_id": None}, "throttle": throttle_data},
    }
    await _setup(hass, entry)
    assert not any(registry.async_get(e) for e in old.values())
    assert registry.async_get(other) is not None
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.model.count == 2 and throttle.target_time == 27.0
    await entry.runtime_data.autostop.async_flush()
    saved = hass_storage[key]["data"]["throttle"]
    assert saved["model"] == model.to_dict()
    assert saved["journal"] == journal.to_dict()
    assert saved["settings"]["target_time"] == 27.0


async def test_recipe_with_target_time_applies_without_the_entity(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    import test_recipes as rec

    recipe = {**rec.R_ESPRESSO, "params": {"target_shot_time": 27.0}}
    rec._live_storage(hass_storage, entry, recipes={"recipes": [recipe], "active": None})
    options = {k: v for k, v in rec.FIXTURE["options"].items() if k != CONF_STOP_SWITCH}
    hass.config_entries.async_update_entry(entry, options=options, minor_version=5)
    await rec._setup(hass, entry)
    assert _registered(hass, entry, "number", "target_shot_time") is None
    await rec._select(hass, rec._eid(hass, "select", "recipe"), recipe["name"])
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.effective_target_time() == 27.0  # landed in the store state
    assert entry.runtime_data.autostop.recipes.active_id == recipe["id"]


# --------------------------------------------------------------------- texts


def _load(path: str) -> dict[str, Any]:
    return json.loads((COMPONENT / path).read_text())


def _flat(node: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            out.update(_flat(v, f"{prefix}.{k}" if prefix else k))
        return out
    return {prefix: node}


def test_strings_en_and_de_agree() -> None:
    strings, en, de = (_load(p) for p in ("strings.json", "translations/en.json", "translations/de.json"))
    assert strings == en
    assert set(_flat(en)) == set(_flat(de))
    for lang in (en, de):
        for step in ("done", "done_no_switch"):
            assert lang["config"]["step"][step]["title"]
            assert lang["config"]["step"][step]["description"]


def test_pump_power_text_is_not_experimental() -> None:
    for path in ("strings.json", "translations/en.json", "translations/de.json"):
        data = _load(path)
        assert not re.search(r"experiment", json.dumps(data), re.IGNORECASE), path
        for text in (
            data["config"]["step"]["extras"]["data_description"]["pump_power"],
            data["options"]["step"]["init"]["data_description"]["pump_power"]
            if "pump_power" in data["options"]["step"].get("init", {}).get("data_description", {})
            else data["options"]["step"]["detection"]["data_description"]["pump_power"],
        ):
            assert "experiment" not in text.lower()


def test_last_page_names_the_card_as_the_picker_does() -> None:
    card = (COMPONENT / "www" / "coffee-assistant-card.js").read_text()
    names = re.findall(r'picker_name: "([^"]+)"', card)
    en_name, de_name = "Coffee Assistant brew profile", "Coffee Assistant Bezugsprofil"
    assert en_name in names and de_name in names
    for lang, name in (("en", en_name), ("de", de_name)):
        steps = _load(f"translations/{lang}.json")["config"]["step"]
        for step in ("done", "done_no_switch"):
            assert name in steps[step]["description"].replace("**", "")
    # Only the first state of a machine switch tells about the auto-stop.
    en = _load("translations/en.json")["config"]["step"]
    assert "auto-stop learns" in en["done"]["description"]
    assert "auto-stop learns" not in en["done_no_switch"]["description"]
