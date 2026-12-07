"""Recipe id in the brew record and the use of each recipe in the
``coffee_assistant/recipes`` answer (1.2.0a6, decision 0079): new brews store
``recipe_id``; ``uses`` and ``last_used`` count by id, older brews by name."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_integration import Scale, mock_plug  # noqa: E402
from test_recipes import (  # noqa: E402
    R_ALLONGE,
    R_ESPRESSO,
    _brew,
    _eid,
    _select,
    _setup_live,
)

from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN, STORAGE_KEY  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "brews_store_1.0.1.json").read_text())
PROFILE = [(0.0, 0.0, 0.0), (10.0, 10.0, 1.5), (28.0, 36.0, 1.9)]


def _ts(day: int, hour: int = 7) -> float:
    return datetime(2026, 12, day, hour, 0, 0, tzinfo=UTC).timestamp()


def _iso(day: int, hour: int = 7) -> str:
    return datetime(2026, 12, day, hour, 0, 0, tzinfo=UTC).isoformat()


def _ended(start: float, name: str | None = "V60") -> dict[str, Any]:
    return {
        "recipe": name, "profile_name": "Pourover", "start": start, "duration": 150.0,
        "dose": 15.0, "dose_known": True, "water": 250.0,
        "profile": [(0.0, 0.0, 0.0), (150.0, 250.0, 0.0)],
        "time_window": {"min": 120, "max": 180}, "pours": [],
    }


async def _recipes(hass: HomeAssistant, hass_ws_client) -> dict[str, dict[str, Any]]:
    ws = await hass_ws_client(hass)
    await ws.send_json({
        "id": 1, "type": f"{DOMAIN}/recipes", "entity_id": _eid(hass, "select", "recipe"),
    })
    msg = await ws.receive_json()
    assert msg["success"], msg
    return {r["id"]: r for r in msg["result"]["recipes"]}


async def test_new_brews_store_the_recipe_id(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """An espresso brew started with a recipe stores its id next to the name;
    a brew without a recipe stores None; the continued brew keeps the id."""
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO], "active": R_ESPRESSO["id"]})
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, clock)
    await _brew(hass, scale)
    assert station.brews.last["recipe"] == "Morgen-Espresso"
    assert station.brews.last["recipe_id"] == R_ESPRESSO["id"]
    await _select(hass, _eid(hass, "select", "recipe"), "none")
    await _brew(hass, scale)
    assert station.brews.last["recipe"] is None
    assert station.brews.last["recipe_id"] is None
    # Continued (same start, ``updated``): the stored brew stays as it is.
    first = station.brews.brews[0]
    again = station.brews.async_add_result(
        BrewResult(start=datetime.fromisoformat(first["start"]).timestamp(), duration=30.0,
                   dose=16.0, yield_g=40.0, profile=PROFILE, updated=True),
        recipe=None,
    )
    assert again["id"] == first["id"] and again["recipe_id"] == R_ESPRESSO["id"]


async def test_a_modified_recipe_is_stored_with_its_id(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO], "active": R_ESPRESSO["id"]})
    brew = entry.runtime_data.brews.async_add_result(
        BrewResult(start=_ts(1), duration=28.0, dose=18.0, yield_g=36.0, profile=PROFILE),
        recipe={"id": R_ESPRESSO["id"], "name": "Morgen-Espresso", "modified": True},
    )
    assert brew["recipe_id"] == R_ESPRESSO["id"] and brew["recipe_modified"] is True


async def test_a_pourover_brew_stores_the_recipe_id_and_keeps_it(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO], "active": R_ESPRESSO["id"]})
    history = entry.runtime_data.brews
    brew = history.async_add_pourover(
        _ended(_ts(2)), recipe={"id": "pour-1", "name": "V60", "modified": False}
    )
    assert brew["recipe"] == "V60" and brew["recipe_id"] == "pour-1"
    none = history.async_add_pourover(_ended(_ts(3), None), recipe=None)
    assert none["recipe"] is None and none["recipe_id"] is None
    # Continued after a pause: updated in place, id kept.
    updated = history.async_update_pourover({**_ended(_ts(2)), "water": 260.0})
    assert updated["id"] == brew["id"] and updated["recipe_id"] == "pour-1"
    assert updated["yield"] == 260.0


async def test_usage_counts_by_id_by_name_and_for_modified_brews(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    recipes = {"recipes": [R_ESPRESSO, R_ALLONGE], "active": None}
    await _setup_live(hass, hass_storage, entry, recipes=recipes)
    history = entry.runtime_data.brews
    espresso, allonge = R_ESPRESSO["id"], R_ALLONGE["id"]
    history.brews = [
        # Older brew, only the name: counts by the name of the recipe now.
        {"id": "b1", "start": _iso(1), "recipe": "Morgen-Espresso"},
        {"id": "b2", "start": _iso(5), "recipe": "Morgen-Espresso", "recipe_id": espresso},
        # Started with a modified recipe: counts.
        {"id": "b3", "start": _iso(3), "recipe": "Morgen-Espresso", "recipe_id": espresso,
         "recipe_modified": True},
        # Another name, but the id decides.
        {"id": "b4", "start": _iso(4), "recipe": "Old name", "recipe_id": allonge},
        # No recipe, unknown name, deleted recipe: count for none.
        {"id": "b5", "start": _iso(6), "recipe": None, "recipe_id": None},
        {"id": "b6", "start": _iso(6), "recipe": "Nobody"},
        {"id": "b7", "start": _iso(7), "recipe": "Gone", "recipe_id": "deleted"},
    ]
    result = await _recipes(hass, hass_ws_client)
    assert (result[espresso]["uses"], result[espresso]["last_used"]) == (3, _iso(5))
    assert (result[allonge]["uses"], result[allonge]["last_used"]) == (1, _iso(4))


async def test_a_recipe_without_brews_has_zero_uses_and_no_last_use(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_ALLONGE], "active": None})
    entry.runtime_data.brews.brews = [
        {"id": "b1", "start": _iso(2), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]},
    ]
    result = await _recipes(hass, hass_ws_client)
    assert result[R_ALLONGE["id"]]["uses"] == 0 and result[R_ALLONGE["id"]]["last_used"] is None
    assert result[R_ESPRESSO["id"]]["uses"] == 1


async def test_usage_follows_a_rename_a_delete_and_a_new_brew(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_ALLONGE], "active": None})
    station = entry.runtime_data
    history = station.brews
    history.brews = [
        {"id": "b1", "start": _iso(1), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]},
        {"id": "b2", "start": _iso(2), "recipe": "Allongé El Pital"},  # name only
    ]
    station.autostop.recipes.rename(R_ESPRESSO["id"], "Abend-Espresso")
    station.autostop.recipes.rename(R_ALLONGE["id"], "Allongé neu")
    result = await _recipes(hass, hass_ws_client)
    # The id keeps its brew through the rename; a name-only brew follows
    # the name it had, so it no longer finds its recipe.
    assert result[R_ESPRESSO["id"]]["uses"] == 1
    assert result[R_ALLONGE["id"]]["uses"] == 0
    # A deleted brew is gone from the count; a new one counts at once.
    history.async_delete("b1")
    history.async_add_result(
        BrewResult(start=_ts(8), duration=28.0, dose=18.0, yield_g=36.0, profile=PROFILE),
        recipe={"id": R_ALLONGE["id"], "name": "Allongé neu", "modified": False},
    )
    result = await _recipes(hass, hass_ws_client)
    assert result[R_ESPRESSO["id"]]["uses"] == 0 and result[R_ESPRESSO["id"]]["last_used"] is None
    assert (result[R_ALLONGE["id"]]["uses"], result[R_ALLONGE["id"]]["last_used"]) == (1, _iso(8))


async def test_an_old_store_loads_unchanged_and_counts_by_name(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    key = STORAGE_KEY.format(entry.entry_id)
    stored = json.loads(json.dumps(FIXTURE["data"]))
    hass_storage[key] = {
        "version": FIXTURE["version"], "minor_version": FIXTURE["minor_version"],
        "key": key, "data": stored,
    }
    # The recipe of the fixture's brew "Morning" is named so that it matches.
    morning = {**R_ESPRESSO, "name": "Morning"}
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [morning, R_ALLONGE], "active": None})
    history = entry.runtime_data.brews
    history.brews = []
    hass_storage[key] = {
        "version": FIXTURE["version"], "minor_version": FIXTURE["minor_version"],
        "key": key, "data": json.loads(json.dumps(FIXTURE["data"])),
    }
    await history.async_load()
    assert all("recipe_id" not in b for b in history.brews)
    assert [b["id"] for b in history.brews] == [b["id"] for b in FIXTURE["data"]["brews"]]
    result = await _recipes(hass, hass_ws_client)
    assert result[morning["id"]]["uses"] == 1
    assert result[morning["id"]]["last_used"] == "2026-11-05T07:02:31.500000+00:00"
    assert result[R_ALLONGE["id"]]["uses"] == 0
