"""Import of DiFluid Microbalance data into a station (T6).

Real b9 / 0.6.0b2 / 0.7.0 store files (``fixtures/``, anonymised) go through
the station flow. A station that loads the same files directly (what b9 did
at its start) is the reference: brews, learned stop model, throttle state and
profiles, beans, recipes, the auto-stop target and the options are equal.
The old DiFluid files and options are never touched by the import itself, the
marker is written last, a failure leaves nothing behind, and a second import
asks first. The five b9 option-migration tests that T3ab parked are here,
adapted to the import path.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntries, ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import device_registry as dr  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402
from homeassistant.helpers.storage import Store  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from test_bean_profiles import BEAN, OLD, PROFILE, _bean, _select  # noqa: E402
from test_bean_states import (  # noqa: E402
    B2,
    DEFINITIONS,
    LIVE_070,
    RATIO,
    STATES,
    _bean_file,
    _EntryWrites,
    _flush,
)
from test_integration import DETECTION, PLUG, PLUG_ATTRS, _options_step, _state  # noqa: E402
from test_throttle_ha import PUMP  # noqa: E402

from custom_components.coffee_assistant.beans import beans_from_options  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    BEANS_STORAGE_KEY,
    CONF_IMPORT_FROM,
    CONF_PROVIDER_DEVICE,
    CONF_SCALE_MODE,
    DOMAIN,
    RECIPES_STORAGE_KEY,
    SCALE_SOURCE_KEYS,
    STOP_STORAGE_KEY,
    STOP_STORAGE_MINOR_VERSION,
    STORAGE_KEY,
    STORAGE_MINOR_VERSION,
)
from custom_components.coffee_assistant.importer import async_run_import, difluid_device_id  # noqa: E402
from custom_components.coffee_assistant.provider_api import DATA_PROVIDERS  # noqa: E402
from fakes import FakeProvider, register_provider  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


LIVE_BREWS = _load("live_2026-11-21.json")["brews_store"]
HOST_STOP = _load("stop_learning_host_2026-11-23.json")
B2B2_STOP = _load("stop_learning_0.6.0b2_written.json")
LIVE_PROFILES = _load("live_profiles_2026-11-27.json")
LIVE_RECIPES = _load("live_recipes_2026-11-27.json")
LIVE_RECIPE_STORE = _load("live_recipe_store_2026-11-27.json")
ADDRESS = "AA:BB:CC:DD:EE:01"


# ------------------------------------------------------------------ harness


@pytest.fixture
def reloads():
    """DiFluid entry reloads (their integration is not part of the tests);
    reloads of anything else run."""
    calls: list[str] = []
    original = ConfigEntries.async_reload

    async def _reload(self, entry_id: str):
        entry = self.async_get_entry(entry_id)
        if entry is not None and entry.domain == "difluid_scale":
            calls.append(entry_id)
            return True
        return await original(self, entry_id)

    with patch.object(ConfigEntries, "async_reload", _reload):
        yield calls


def _store_file(key: str, minor: int, data: Any, version: int = 1) -> dict[str, Any]:
    return {"version": version, "minor_version": minor, "key": key, "data": data}


def make_difluid(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    options: dict[str, Any] | None = None,
    stores: dict[str, tuple[int, Any]] | None = None,
    *,
    title: str = "Kitchen scale",
    address: str = ADDRESS,
    device: bool = True,
    minor: int = 6,
    provider: bool | None = None,
) -> MockConfigEntry:
    """A DiFluid entry as 1.0.0b10 leaves it: options and the four stores as
    the older version wrote them (``stores``: kind -> (minor, data)). Its
    scale provider is registered (DiFluid loaded) unless ``provider`` is False;
    default: registered for a migrated entry (minor 6), not for an older one."""
    source = MockConfigEntry(
        domain="difluid_scale",
        title=title,
        data={"address": address},
        options=options or {},
        version=1,
        minor_version=minor,
    )
    source.add_to_hass(hass)
    if device:
        dr.async_get(hass).async_get_or_create(
            config_entry_id=source.entry_id,
            identifiers={("difluid_scale", address)},
            name=title,
        )
        if provider if provider is not None else minor >= 6:
            device_id = difluid_device_id(hass, source)
            hass.data.setdefault(DATA_PROVIDERS, {})[device_id] = FakeProvider()
    for kind, (store_minor, data) in (stores or {}).items():
        key = f"difluid_scale.{kind}.{source.entry_id}"
        hass_storage[key] = _store_file(key, store_minor, copy.deepcopy(data))
    return source


def difluid_files(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return {
        k: copy.deepcopy(v)
        for k, v in hass_storage.items()
        if k.startswith("difluid_scale.") and ".coffee_assistant_import." not in k
    }


async def start_flow(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )


async def run_import(
    hass: HomeAssistant, name: str = "Microbalance", *, confirm: bool = False
):
    """The flow: menu -> import -> (scale) -> name -> (confirmation)."""
    flow = hass.config_entries.flow
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "menu"
    assert result["menu_options"] == ["station", "import_difluid"]
    result = await flow.async_configure(
        result["flow_id"], {"next_step_id": "import_difluid"}
    )
    assert result["step_id"] == "import_name", result
    result = await flow.async_configure(result["flow_id"], {"name": name})
    if confirm:
        assert result["step_id"] == "import_confirm", result
        result = await flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    return result["result"]


def scale_free(options: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in options.items() if k not in SCALE_SOURCE_KEYS}


def snapshot(station_entry) -> dict[str, Any]:
    """What a station knows from its stores, plus what the auto-stop does
    with it (target for an 18 g dose, the learned overshoot model)."""
    station = station_entry.runtime_data
    stop = station.autostop
    return {
        "brews": station.brews._data_to_save(),  # noqa: SLF001
        "stop": stop._data_to_save(),  # noqa: SLF001
        "beans": stop.beans,
        "bean_states": stop.bean_states,
        "recipes": stop.recipes._data_to_save(),  # noqa: SLF001
        "target": stop.target_for_dose(18.0),
        "model": stop.model.to_dict(),
        "overshoot": [round(stop.model.overshoot(f), 6) for f in (0.5, 1.5, 3.0)],
        "options": scale_free(dict(station_entry.options)),
    }


# --------------------------------------------------------------- b9 datasets

_B9_SETTINGS = {k: v for k, v in LIVE_RECIPES["stop_settings"].items() if k != "target_yield"}
DATASETS: dict[str, dict[str, Any]] = {
    # Live host 2026-11-23: brews 1.1, stop store 1.2 (0.5.0).
    "host-2026-11-23": {
        "options": {**DETECTION, "stop_switch": PLUG},
        "stores": {"brews": (1, LIVE_BREWS["data"]), "stop_learning": (2, HOST_STOP["data"])},
    },
    # The store 0.6.0b2 wrote (1.3, throttle with learning journal).
    "0.6.0b2": {
        "options": {**DETECTION, "stop_switch": PLUG, "pump_power": PUMP},
        "stores": {"brews": (1, LIVE_BREWS["data"]), "stop_learning": (3, B2B2_STOP["data"])},
    },
    # Live host 2026-11-27: own profiles in the throttle part, stop store 1.4.
    "live-profiles": {
        "options": {**DETECTION, "stop_switch": PLUG, "pump_power": PUMP},
        "stores": {
            "stop_learning": (
                LIVE_PROFILES["minor_version"],
                {
                    "throttle": {
                        "settings": LIVE_PROFILES["throttle_settings"],
                        "profiles": LIVE_PROFILES["throttle_profiles"],
                    }
                },
            )
        },
    },
    # b9 shape: options with bean definitions, bean states, recipes, stop 1.6.
    "b9-live-recipes": {
        "options": {**LIVE_RECIPES["options"], "stop_switch": PLUG},
        "stores": {
            "brews": (2, LIVE_BREWS["data"]),
            "stop_learning": (
                6,
                {
                    "settings": _B9_SETTINGS,
                    "throttle": {
                        "settings": LIVE_RECIPES["throttle_settings"],
                        "profiles": LIVE_RECIPES["throttle_profiles"],
                    },
                },
            ),
            "beans": (1, LIVE_RECIPES["beans_store"]["data"]),
            "recipes": (
                1,
                {"recipes": LIVE_RECIPE_STORE["recipes"], "active": LIVE_RECIPE_STORE["active"]},
            ),
        },
    },
}


# --------------------------------------------------------- fidelity vs b9


@pytest.mark.parametrize("case", list(DATASETS))
async def test_import_equals_the_direct_load(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, reloads, case
) -> None:
    """The station after the import is what a station that loads the b9 files
    itself is: same brews, learning state, profiles, beans, recipes, same
    target and model, same options."""
    data = DATASETS[case]
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    # Reference: the files under the reference station's keys, loaded by it.
    for kind, key_template in (
        ("brews", STORAGE_KEY),
        ("stop_learning", STOP_STORAGE_KEY),
        ("beans", BEANS_STORAGE_KEY),
        ("recipes", RECIPES_STORAGE_KEY),
    ):
        if kind in data["stores"]:
            key = key_template.format(entry.entry_id)
            minor, payload = data["stores"][kind]
            hass_storage[key] = _store_file(key, minor, copy.deepcopy(payload))
    hass.config_entries.async_update_entry(entry, options=dict(data["options"]))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    reference = snapshot(entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    assert imported.state is ConfigEntryState.LOADED
    result = snapshot(imported)
    assert result == reference
    # Not vacuous: there is something to compare.
    assert result["brews"]["brews"] or "brews" not in data["stores"]
    if case in ("host-2026-11-23", "0.6.0b2"):
        assert result["model"]["count"] > 0
    if case == "live-profiles":
        assert len(result["stop"]["throttle"]["profiles"]["user"]) == 4
    if case == "b9-live-recipes":
        assert len(result["beans"]) == 3 and len(result["recipes"]["recipes"]) == 3
        assert result["target"] == {"target": 50.4, "target_source": "ratio"}  # 2.8 x 18 g
        # b9 options pass the normalisers unchanged.
        assert scale_free(dict(imported.options)) == data["options"]
    # The files of the station carry the current minor versions.
    if "brews" in data["stores"]:
        assert hass_storage[STORAGE_KEY.format(imported.entry_id)]["minor_version"] == (
            STORAGE_MINOR_VERSION
        )
    if "stop_learning" in data["stores"]:
        assert hass_storage[STOP_STORAGE_KEY.format(imported.entry_id)]["minor_version"] == (
            STOP_STORAGE_MINOR_VERSION
        )
    assert reloads == [source.entry_id]


async def test_scale_and_name_come_from_the_difluid_entry(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """Provider mode on the DiFluid device, even before its provider is
    registered (the station waits); the entry's title is proposed."""
    source = make_difluid(hass, hass_storage, {"stop_switch": PLUG}, title="Bar scale")
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), source.entry_id)
    device_id = device.id
    flow = hass.config_entries.flow
    result = await start_flow(hass)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "import_difluid"})
    assert result["step_id"] == "import_name"
    name_field = next(k for k in result["data_schema"].schema if k == "name")
    assert name_field.default() == "Bar scale"
    assert result["description_placeholders"] == {"source": "Bar scale"}
    del hass.data[DATA_PROVIDERS][device_id]  # DiFluid unloads meanwhile
    result = await flow.async_configure(result["flow_id"], {"name": "Bar scale"})
    imported = result["result"]
    await hass.async_block_till_done()
    assert imported.title == "Bar scale"
    assert imported.data == {CONF_IMPORT_FROM: source.entry_id}
    assert imported.options[CONF_SCALE_MODE] == "provider"
    assert imported.options[CONF_PROVIDER_DEVICE] == device_id
    assert imported.state is ConfigEntryState.LOADED  # waiting for the provider
    assert imported.runtime_data.source.state == "waiting_for_provider"
    register_provider(hass, device_id, FakeProvider())
    await hass.async_block_till_done()
    assert imported.runtime_data.source.state == "ready"


async def test_old_data_is_untouched_and_the_marker_is_written(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    options_before = copy.deepcopy(dict(source.options))
    files_before = difluid_files(hass_storage)
    assert len(files_before) == 4
    imported = await run_import(hass)
    # Not rewritten: contents and the version the files were written with.
    assert difluid_files(hass_storage) == files_before
    assert dict(source.options) == options_before
    assert source.minor_version == 6
    marker = hass_storage[f"difluid_scale.coffee_assistant_import.{source.entry_id}"]
    assert marker["version"] == 1 and marker["minor_version"] == 1
    assert marker["data"]["imported"] is True
    assert marker["data"]["station_entry_id"] == imported.entry_id
    assert marker["data"]["imported_at"].startswith("20")
    assert reloads == [source.entry_id]  # DiFluid cleans up on that reload


async def test_old_store_minors_are_migrated_not_rewritten_in_place(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """Stop store 1.2 (0.5.0) with a fixed target yield: it is dropped on
    the way, the removed value is told once by the station's repair issue."""
    data = DATASETS["host-2026-11-23"]
    assert "target_yield" in HOST_STOP["data"]["settings"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    stop = hass_storage[STOP_STORAGE_KEY.format(imported.entry_id)]
    assert "target_yield" not in stop["data"]["settings"]
    assert ir.async_get(hass).async_get_issue(
        DOMAIN, f"target_yield_removed_{imported.entry_id}"
    ) is not None
    assert hass_storage[f"difluid_scale.stop_learning.{source.entry_id}"]["minor_version"] == 2
    assert "target_yield" in hass_storage[
        f"difluid_scale.stop_learning.{source.entry_id}"
    ]["data"]["settings"]


async def test_import_without_stores_takes_the_options(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    source = make_difluid(hass, hass_storage, {**DETECTION, "stop_switch": PLUG})
    imported = await run_import(hass)
    assert scale_free(dict(imported.options)) == {**DETECTION, "stop_switch": PLUG}
    # No data store (the import-done record is the station's own bookkeeping).
    assert not [
        k for k in hass_storage
        if k.startswith("coffee_assistant.") and ".import_done." not in k
    ]
    assert f"difluid_scale.coffee_assistant_import.{source.entry_id}" in hass_storage


# ------------------------------------------------------- offer & idempotence


async def test_no_offer_without_data_device_or_with_marker(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    hass.config_entries.flow.async_abort(result["flow_id"])

    make_difluid(hass, hass_storage)  # no options, no stores: nothing to take
    make_difluid(  # data, but no device
        hass, hass_storage, {"stop_switch": PLUG}, address="AA:BB:CC:DD:EE:02", device=False
    )
    done = make_difluid(
        hass, hass_storage, {"stop_switch": PLUG}, address="AA:BB:CC:DD:EE:03"
    )
    hass_storage[f"difluid_scale.coffee_assistant_import.{done.entry_id}"] = _store_file(
        f"difluid_scale.coffee_assistant_import.{done.entry_id}",
        1,
        {"imported": True, "station_entry_id": "x", "imported_at": "2026-11-28T10:00:00+00:00"},
    )
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"


async def test_menu_new_station_still_works(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    make_difluid(hass, hass_storage, {"stop_switch": PLUG})
    result = await start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "station"}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    assert "name" in {str(k) for k in result["data_schema"].schema}


async def test_imported_entry_is_offered_no_more(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    make_difluid(hass, hass_storage, {"stop_switch": PLUG})
    await run_import(hass)
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"


async def test_second_import_asks_before_adding_a_station(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """With a station that holds data, the import of another DiFluid scale
    needs a confirmation; it never changes the existing station."""
    first = make_difluid(
        hass, hass_storage, DATASETS["b9-live-recipes"]["options"],
        DATASETS["b9-live-recipes"]["stores"],
    )
    station_a = await run_import(hass, "A")
    files_a = {
        k: copy.deepcopy(v) for k, v in hass_storage.items() if station_a.entry_id in k
    }
    assert files_a
    second = make_difluid(
        hass, hass_storage, {"stop_switch": PLUG}, {"brews": (2, LIVE_BREWS["data"])},
        title="Second scale", address="AA:BB:CC:DD:EE:09",
    )
    flow = hass.config_entries.flow
    result = await start_flow(hass)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "import_difluid"})
    assert result["step_id"] == "import_name"  # the first is done: only one on offer
    result = await flow.async_configure(result["flow_id"], {"name": "B"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "import_confirm"
    assert result["description_placeholders"] == {"station": "A", "source": "Second scale"}
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1  # nothing yet
    result = await flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    station_b = result["result"]
    assert station_b.entry_id != station_a.entry_id
    assert {
        k: v for k, v in hass_storage.items() if station_a.entry_id in k
    } == files_a
    assert hass_storage[STORAGE_KEY.format(station_b.entry_id)]["data"]["brews"]
    assert reloads == [first.entry_id, second.entry_id]


async def test_several_candidates_are_chosen_from_a_list(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    make_difluid(hass, hass_storage, {"stop_switch": PLUG}, title="One")
    two = make_difluid(
        hass, hass_storage, {"stop_switch": PLUG}, title="Two", address="AA:BB:CC:DD:EE:02"
    )
    flow = hass.config_entries.flow
    result = await start_flow(hass)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "import_difluid"})
    assert result["step_id"] == "import_difluid"
    options = result["data_schema"].schema[CONF_IMPORT_FROM].config["options"]
    assert {o["label"] for o in options} == {"One", "Two"}
    result = await flow.async_configure(result["flow_id"], {CONF_IMPORT_FROM: two.entry_id})
    assert result["step_id"] == "import_name"
    assert result["description_placeholders"] == {"source": "Two"}


async def test_setup_again_never_repeats_the_import(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    marker = copy.deepcopy(
        hass_storage[f"difluid_scale.coffee_assistant_import.{source.entry_id}"]
    )
    # The station's own data moves on; a reload keeps it.
    key = STORAGE_KEY.format(imported.entry_id)
    hass_storage[key]["data"]["brew_count"] = 99
    assert await hass.config_entries.async_reload(imported.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[key]["data"]["brew_count"] == 99
    assert hass_storage[f"difluid_scale.coffee_assistant_import.{source.entry_id}"] == marker
    assert await async_run_import(hass, imported, source.entry_id) is False
    assert reloads == [source.entry_id]


async def test_a_marker_of_another_station_fails_the_setup(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """A second flow for the same scale that raced the first: the data went
    to the first; the late station does not get it and does not set up."""
    source = make_difluid(hass, hass_storage, {"stop_switch": PLUG})
    hass_storage[f"difluid_scale.coffee_assistant_import.{source.entry_id}"] = _store_file(
        f"difluid_scale.coffee_assistant_import.{source.entry_id}",
        1,
        {"imported": True, "station_entry_id": "someone-else", "imported_at": "x"},
    )
    late = MockConfigEntry(
        domain=DOMAIN, title="Late", data={CONF_IMPORT_FROM: source.entry_id},
        options={CONF_SCALE_MODE: "provider", CONF_PROVIDER_DEVICE: "d"},
    )
    late.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(late.entry_id)
    assert late.state is ConfigEntryState.SETUP_ERROR
    assert not [k for k in hass_storage if f".{late.entry_id}" in k]


# ------------------------------------------------------------ all or nothing


def _fail_saves(match: str):
    """``Store.async_save`` fails for keys containing ``match`` (a full disk)."""
    original = Store.async_save

    async def _save(self, data):
        if match in self.key:
            raise OSError("disk full")
        return await original(self, data)

    return patch.object(Store, "async_save", _save)


@pytest.mark.parametrize(
    "failing", ["coffee_assistant.recipes.", "coffee_assistant.stop_learning.", "coffee_assistant_import."]
)
async def test_failure_mid_import_leaves_nothing_behind(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads, failing
) -> None:
    """A write fails after others succeeded (also the marker itself): the
    station's files are taken back, no marker, DiFluid untouched and not
    reloaded; a retry (reload) completes the import."""
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    before = difluid_files(hass_storage)
    options_before = copy.deepcopy(dict(source.options))
    with _fail_saves(failing):
        imported = await run_import(hass)
        assert imported.state is ConfigEntryState.SETUP_RETRY
        assert not [k for k in hass_storage if k.startswith("coffee_assistant.")]
        assert not [k for k in hass_storage if ".coffee_assistant_import." in k]
        assert difluid_files(hass_storage) == before
        assert dict(source.options) == options_before
        assert reloads == []
    # The disk works again: the retry imports everything.
    assert await hass.config_entries.async_reload(imported.entry_id)
    await hass.async_block_till_done()
    assert imported.state is ConfigEntryState.LOADED
    assert hass_storage[STORAGE_KEY.format(imported.entry_id)]["data"]["brews"]
    assert f"difluid_scale.coffee_assistant_import.{source.entry_id}" in hass_storage
    assert difluid_files(hass_storage) == before
    assert reloads == [source.entry_id]


async def test_unreadable_data_stops_in_the_flow_before_anything_exists(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """A file of a newer major version cannot be read: the flow aborts, no
    station, no file."""
    source = make_difluid(
        hass, hass_storage, {"stop_switch": PLUG},
        {"brews": (2, LIVE_BREWS["data"])},
    )
    hass_storage[f"difluid_scale.stop_learning.{source.entry_id}"] = _store_file(
        f"difluid_scale.stop_learning.{source.entry_id}", 1, {"model": {}}, version=2
    )
    before = difluid_files(hass_storage)
    flow = hass.config_entries.flow
    result = await start_flow(hass)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "import_difluid"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "import_unreadable"
    assert hass.config_entries.async_entries(DOMAIN) == []
    assert difluid_files(hass_storage) == before
    assert not [k for k in hass_storage if "coffee_assistant" in k]
    assert reloads == []


async def test_difluid_entry_removed_before_the_first_setup(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    source = make_difluid(hass, hass_storage, {"stop_switch": PLUG})
    station = MockConfigEntry(
        domain=DOMAIN, title="S", data={CONF_IMPORT_FROM: source.entry_id},
        options={CONF_SCALE_MODE: "provider", CONF_PROVIDER_DEVICE: "d"},
    )
    station.add_to_hass(hass)
    await hass.config_entries.async_remove(source.entry_id)
    assert not await hass.config_entries.async_setup(station.entry_id)
    assert station.state is ConfigEntryState.SETUP_ERROR


# ---------------------------------------- b9 option migrations, via the import


def _plain_options(**extra: Any) -> dict[str, Any]:
    return {**DETECTION, "stop_switch": PLUG, **extra}


async def test_entry_1_3_migrates_and_old_format_still_read(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """An entry of 0.7.0b5 (1.3): ratios added, nothing lost. A bean in the
    old format (written by an older version after a downgrade) is still
    read."""
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    make_difluid(hass, hass_storage, _plain_options(beans=OLD["beans"]))
    entry = await run_import(hass)
    assert [_bean(entry, b)["ratios"] for b in ("b1", "b2")] == [
        {"standard": 2.7}, {"allonge": 2.2},
    ]
    assert [b["ratio"] for b in entry.options["beans"]] == [2.7, 2.2]
    # Old format at 1.4 (no "ratios"): read as the ratio of its profile.
    hass.config_entries.async_update_entry(
        entry, options=dict(entry.options, beans=OLD["beans"])
    )
    await hass.async_block_till_done()
    await _select(hass, BEAN, "Kenia")
    # D324: the bean choice takes over neither its profile nor its ratio.
    assert entry.runtime_data.autostop.active_bean["name"] == "Kenia"
    assert _state(hass, PROFILE) == "standard" and _state(hass, RATIO) == "0.0"


async def test_migration_1_4_to_1_5_without_store_file(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """0.8.0b1/0.7.0 data (1.4, values only in the options, no bean file): the
    values go to the bean file, the options keep the definitions; the stop
    learning store carries no beans; the beans are the same."""
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    source = make_difluid(
        hass, hass_storage, {"tail_seconds": 3, "stop_switch": PLUG, "beans": LIVE_070["beans"]},
    )
    assert f"difluid_scale.beans.{source.entry_id}" not in hass_storage
    before = beans_from_options(LIVE_070)
    entry = await run_import(hass)
    assert entry.options["beans"] == DEFINITIONS
    assert _bean_file(hass_storage, entry) == STATES  # written by the import
    assert entry.runtime_data.autostop.beans == before
    await _flush(hass, entry)
    assert "beans" not in hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"] if (
        STOP_STORAGE_KEY.format(entry.entry_id) in hass_storage
    ) else True
    # D324: choosing the bean changes only the bean.
    await _select(hass, BEAN, "Pacandé")
    assert entry.runtime_data.autostop.active_bean["name"] == "Pacandé"
    assert _state(hass, PROFILE) == "standard" and _state(hass, RATIO) == "0.0"
    # A reload (setup again): the same, nothing written to the entry.
    writes = _EntryWrites(hass, entry)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert writes.calls == []
    assert entry.runtime_data.autostop.beans == before


async def test_migration_repeated_after_a_crash(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """The bean file was written (by b9's migration), then HA stopped before
    the entry was saved (full options): the import normalises again, nothing
    is lost or doubled; a later change in the file survives too."""
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    states = {**STATES, B2: {"ratios": {"standard": 2.2, "blooming": 2.0},
                             "profile": "blooming", "base": 2.2}}
    make_difluid(
        hass, hass_storage, {"tail_seconds": 3, "stop_switch": PLUG, "beans": LIVE_070["beans"]},
        {"beans": (1, {"beans": states})},
    )
    entry = await run_import(hass)
    assert entry.options["beans"] == DEFINITIONS
    # B2's options name no profile: the stored one stays.
    assert entry.runtime_data.autostop.bean_states == states
    await _select(hass, BEAN, "Kenia")
    assert entry.runtime_data.autostop.active_bean["name"] == "Kenia"
    assert _state(hass, PROFILE) == "standard" and _state(hass, RATIO) == "0.0"


async def test_entry_1_2_bean_profiles_migrate(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """An entry written by 0.7.0b4 (1.2): bean defaults by German label become
    ids; the bean keeps the profile (choosing the bean does not select it, D324)."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    beans = [
        {"id": "b1", "name": "Brasil", "ratio": 2.0, "profile": "Sanfte Vorbrühung"},
        {"id": "b2", "name": "Kenia", "ratio": 2.2, "profile": "Zielzeit"},
    ]
    make_difluid(
        hass, hass_storage, _plain_options(pump_power=PUMP, beans=beans)
    )
    entry = await run_import(hass)
    beans = entry.runtime_data.autostop.beans
    assert [b["profile"] for b in beans] == ["soft_preinfusion", "target_time"]
    assert [b["ratios"] for b in beans] == [
        {"soft_preinfusion": 2.0}, {"target_time": 2.2},
    ]
    assert all("profile" not in b and "ratios" not in b for b in entry.options["beans"])
    assert [b["name"] for b in entry.options["beans"]] == ["Brasil", "Kenia"]
    await _select(hass, BEAN, "Kenia")
    assert _state(hass, PROFILE) == "standard"


async def test_tare_window_option_migrated_away(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """0.7.0b1's option ``tare_window`` is dropped, everything else kept; the
    detection form no longer has it, and a save does not bring it back."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    old = _plain_options(pump_power=PUMP, tare_window=40)
    make_difluid(hass, hass_storage, old)
    entry = await run_import(hass)
    assert "tare_window" not in entry.options
    assert scale_free(dict(entry.options)) == {k: v for k, v in old.items() if k != "tare_window"}
    form = await _options_step(hass, entry, "detection")
    assert "tare_window" not in {str(k) for k in form["data_schema"].schema}


# --------------------------------------- fix round 1 A2: DiFluid gone afterwards


async def test_station_runs_on_after_the_difluid_entry_was_removed(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """The user removes the DiFluid entry after the import (it deletes its
    marker): the next setup of the station must not need the source."""
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    assert imported.state is ConfigEntryState.LOADED
    marker_key = f"difluid_scale.coffee_assistant_import.{source.entry_id}"
    assert marker_key in hass_storage
    key = STORAGE_KEY.format(imported.entry_id)
    brews = copy.deepcopy(hass_storage[key]["data"])
    # DiFluid's async_remove_entry deletes its marker with the other files.
    await hass.config_entries.async_remove(source.entry_id)
    hass_storage.pop(marker_key, None)
    assert await hass.config_entries.async_reload(imported.entry_id)
    await hass.async_block_till_done()
    assert imported.state is ConfigEntryState.LOADED
    assert hass_storage[key]["data"] == brews  # not touched again
    assert marker_key not in hass_storage  # and DiFluid's marker not rewritten


async def test_import_marker_without_done_record_is_completed(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """Stopped between DiFluid's marker and the station's own record: the
    next setup writes the record and does not import again."""
    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    done_key = f"coffee_assistant.import_done.{imported.entry_id}"
    assert hass_storage[done_key]["data"]["done"] is True
    del hass_storage[done_key]
    assert await hass.config_entries.async_reload(imported.entry_id)
    await hass.async_block_till_done()
    assert imported.state is ConfigEntryState.LOADED
    assert hass_storage[done_key]["data"]["from"] == source.entry_id
    assert reloads == [source.entry_id]  # DiFluid was reloaded once only


async def test_removing_the_station_removes_its_done_record(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    data = DATASETS["b9-live-recipes"]
    make_difluid(hass, hass_storage, data["options"], data["stores"])
    imported = await run_import(hass)
    done_key = f"coffee_assistant.import_done.{imported.entry_id}"
    assert done_key in hass_storage
    await hass.config_entries.async_remove(imported.entry_id)
    await hass.async_block_till_done()
    assert done_key not in hass_storage


# ----------------------------- fix round 1 A6: only a DiFluid that provides the scale


async def test_a6_old_difluid_is_not_offered_and_the_flow_says_so(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    """DiFluid 1.0.0b9 (entry minor 5, no provider): its data cannot be
    taken over yet. No import menu; a hint to update DiFluid first; then a
    normal new station."""
    data = DATASETS["b9-live-recipes"]
    make_difluid(hass, hass_storage, data["options"], data["stores"], minor=5)
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "difluid_update"
    assert result["description_placeholders"] == {"scales": "Kitchen scale"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"


async def test_a6_difluid_with_a_registered_provider_is_offered(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    from custom_components.coffee_assistant.importer import difluid_device_id

    data = DATASETS["b9-live-recipes"]
    source = make_difluid(hass, hass_storage, data["options"], data["stores"], minor=5)
    register_provider(hass, difluid_device_id(hass, source), FakeProvider())
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["station", "import_difluid"]


async def test_a6_migrated_difluid_entry_with_its_provider_is_offered(
    hass: HomeAssistant, hass_storage: dict[str, Any], clock, reloads
) -> None:
    data = DATASETS["b9-live-recipes"]
    make_difluid(hass, hass_storage, data["options"], data["stores"], minor=6)
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.MENU
