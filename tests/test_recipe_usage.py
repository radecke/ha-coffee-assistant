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
    _restart,
    _select,
    _setup_live,
    _store,
)

from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    DOMAIN,
    MAX_STORED_BREWS,
    RECIPES_STORAGE_KEY,
    STORAGE_KEY,
)
from custom_components.coffee_assistant.recipes import parse_recipes  # noqa: E402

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



def _brews_store(hass_storage: dict[str, Any], entry, brews: list[dict[str, Any]]) -> None:
    _store(hass_storage, STORAGE_KEY.format(entry.entry_id),
           {"brews": brews, "brew_count": len(brews), "coffee_total": 0.0}, 2)


def _recipes_store(entry, hass_storage: dict[str, Any]) -> dict[str, Any]:
    return hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]


MIX = [
    # Older brew, only the name: counts by the name of the recipe now.
    {"id": "b1", "start": _iso(1), "recipe": "Morgen-Espresso"},
    {"id": "b2", "start": _iso(5), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]},
    # Started with a modified recipe: counts.
    {"id": "b3", "start": _iso(3), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"],
     "recipe_modified": True},
    # Another name, but the id decides.
    {"id": "b4", "start": _iso(4), "recipe": "Old name", "recipe_id": R_ALLONGE["id"]},
    # No recipe, unknown name, deleted recipe: count for none.
    {"id": "b5", "start": _iso(6), "recipe": None, "recipe_id": None},
    {"id": "b6", "start": _iso(6), "recipe": "Nobody"},
    {"id": "b7", "start": _iso(7), "recipe": "Gone", "recipe_id": "deleted"},
]
RECIPES = {"recipes": [R_ESPRESSO, R_ALLONGE], "active": None}


async def test_seeding_counts_by_id_by_name_and_for_modified_brews(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _brews_store(hass_storage, entry, [dict(b) for b in MIX])
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    result = await _recipes(hass, hass_ws_client)
    espresso, allonge = R_ESPRESSO["id"], R_ALLONGE["id"]
    assert (result[espresso]["uses"], result[espresso]["last_used"]) == (3, _iso(5))
    assert (result[allonge]["uses"], result[allonge]["last_used"]) == (1, _iso(4))


async def test_a_recipe_without_brews_has_zero_uses_and_no_last_use(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _brews_store(hass_storage, entry, [
        {"id": "b1", "start": _iso(2), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]},
    ])
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    result = await _recipes(hass, hass_ws_client)
    assert result[R_ALLONGE["id"]]["uses"] == 0 and result[R_ALLONGE["id"]]["last_used"] is None
    assert result[R_ESPRESSO["id"]]["uses"] == 1


async def test_the_1_0_1_store_seeds_by_name(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    key = STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {
        "version": FIXTURE["version"], "minor_version": FIXTURE["minor_version"],
        "key": key, "data": json.loads(json.dumps(FIXTURE["data"])),
    }
    morning = {**R_ESPRESSO, "name": "Morning"}  # the fixture's brew "Morning"
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [morning, R_ALLONGE], "active": None})
    history = entry.runtime_data.brews
    assert all("recipe_id" not in b for b in history.brews)
    assert [b["id"] for b in history.brews] == [b["id"] for b in FIXTURE["data"]["brews"]]
    result = await _recipes(hass, hass_ws_client)
    assert result[morning["id"]]["uses"] == 1
    assert result[morning["id"]]["last_used"] == "2026-11-05T07:02:31.500000+00:00"
    assert result[R_ALLONGE["id"]]["uses"] == 0


async def test_seeding_runs_once_and_is_stored(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _brews_store(hass_storage, entry, [dict(b) for b in MIX])
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    manager = entry.runtime_data.autostop.recipes
    assert manager._data_to_save()["usage_seeded"] is True  # noqa: SLF001
    # Another brew list at the next start does not seed again.
    manager.usage[R_ESPRESSO["id"]]["uses"] = 40
    manager._dirty = True  # noqa: SLF001
    entry.runtime_data.brews.brews = [dict(MIX[0])]
    await _restart(hass, entry)
    saved = _recipes_store(entry, hass_storage)
    assert saved["usage_seeded"] is True and saved["usage"][R_ESPRESSO["id"]]["uses"] == 40
    result = await _recipes(hass, hass_ws_client)
    assert result[R_ESPRESSO["id"]]["uses"] == 40


async def test_the_counter_counts_new_brews_and_a_continued_brew_once(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_ALLONGE], "active": R_ESPRESSO["id"]})
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, clock)
    assert (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]["uses"] == 0
    await _brew(hass, scale)
    first = station.brews.last
    result = (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]
    assert (result["uses"], result["last_used"]) == (1, first["start"])
    # The same brew continued (same start): replaced, not counted again.
    station.brews.async_add_result(
        BrewResult(start=datetime.fromisoformat(first["start"]).timestamp(), duration=30.0,
                   dose=16.0, yield_g=40.0, profile=PROFILE, updated=True),
    )
    assert (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]["uses"] == 1
    # A pour-over brew counts for its recipe, one without a recipe for none.
    station.brews.async_add_pourover(
        _ended(_ts(9)), recipe={"id": R_ALLONGE["id"], "name": "Allongé El Pital", "modified": True}
    )
    station.brews.async_add_pourover(_ended(_ts(10), None), recipe=None)
    # The pour-over run is continued after a pause: no new use.
    station.brews.async_update_pourover({**_ended(_ts(9)), "water": 260.0})
    result = await _recipes(hass, hass_ws_client)
    assert (result[R_ALLONGE["id"]]["uses"], result[R_ALLONGE["id"]]["last_used"]) == (1, _iso(9))
    assert result[R_ESPRESSO["id"]]["uses"] == 1


async def test_the_counter_follows_a_rename_and_a_recipe_delete(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _brews_store(hass_storage, entry, [
        {"id": "b1", "start": _iso(1), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]},
    ])
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    station = entry.runtime_data
    recipes = station.autostop.recipes
    recipes.rename(R_ESPRESSO["id"], "Abend-Espresso")
    assert (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]["uses"] == 1
    # A new brew with the new name: counted by id.
    station.brews.async_add_result(
        BrewResult(start=_ts(2), duration=28.0, dose=18.0, yield_g=36.0, profile=PROFILE),
        recipe={"id": R_ESPRESSO["id"], "name": "Abend-Espresso", "modified": False},
    )
    assert (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]["uses"] == 2
    # Deleted recipe: its counter goes; its brews count for nothing.
    recipes.delete(R_ESPRESSO["id"])
    assert R_ESPRESSO["id"] not in recipes.usage
    station.brews.async_delete("b1")  # no error, no counter to lower
    assert R_ESPRESSO["id"] not in (await _recipes(hass, hass_ws_client))


async def test_deleting_a_brew_lowers_the_counter(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    brews = [
        {"id": f"b{d}", "start": _iso(d), "recipe": "Morgen-Espresso", "recipe_id": R_ESPRESSO["id"]}
        for d in (1, 2, 3)
    ]
    _brews_store(hass_storage, entry, brews)
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    history = entry.runtime_data.brews
    rid = R_ESPRESSO["id"]

    async def now() -> tuple[int, str | None]:
        r = (await _recipes(hass, hass_ws_client))[rid]
        return r["uses"], r["last_used"]

    assert await now() == (3, _iso(3))
    history.async_delete("b2")  # not the last: last use stays
    assert await now() == (2, _iso(3))
    history.async_delete("b3")  # the last: the latest remaining brew
    assert await now() == (1, _iso(1))
    history.async_delete("b1")  # the last brew: none left
    assert await now() == (0, None)
    # Lifetime count beyond the stored brews: the deleted brew was counted
    # before, and deleting never goes below 0.
    manager = entry.runtime_data.autostop.recipes
    manager.usage[rid] = {"uses": 5, "last_used": _iso(8)}
    history.brews = [{"id": "x1", "start": _iso(2), "recipe_id": rid, "recipe": "Morgen-Espresso"}]
    history.async_delete("x1")  # last_used (day 8) is not its start: unchanged
    assert await now() == (4, _iso(8))
    manager.usage[rid] = {"uses": 1, "last_used": _iso(2)}
    history.brews = [{"id": "x2", "start": _iso(2), "recipe_id": rid, "recipe": "Morgen-Espresso"}]
    history.async_delete("x2")
    assert await now() == (0, None)


async def test_the_counter_counts_past_the_stored_brews_and_the_cap_trims(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    assert MAX_STORED_BREWS == 200
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    history = entry.runtime_data.brews
    total = MAX_STORED_BREWS + 5
    base = datetime(2026, 6, 1, 7, 0, 0, tzinfo=UTC).timestamp()
    for n in range(total):
        history.async_add_result(
            BrewResult(start=base + n * 3600, duration=28.0, dose=18.0, yield_g=36.0, profile=PROFILE),
            recipe={"id": R_ESPRESSO["id"], "name": "Morgen-Espresso", "modified": False},
        )
    assert len(history.brews) == MAX_STORED_BREWS
    assert history.brew_count == total
    # The oldest five are gone, the newest is kept.
    assert history.brews[0]["start"] == datetime.fromtimestamp(base + 5 * 3600, UTC).isoformat()
    result = (await _recipes(hass, hass_ws_client))[R_ESPRESSO["id"]]
    assert result["uses"] == total > len(history.brews)
    assert result["last_used"] == datetime.fromtimestamp(base + (total - 1) * 3600, UTC).isoformat()


async def test_the_recipe_store_keeps_its_old_shape_for_older_versions(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """The counters are two extra top-level keys; recipes themselves and the
    store version are unchanged, so 1.2.0a5 (which reads only the keys it
    knows) loads the store. A store of the old shape (no counters) loads."""
    _brews_store(hass_storage, entry, [dict(MIX[1])])
    await _setup_live(hass, hass_storage, entry, recipes=dict(RECIPES))
    manager = entry.runtime_data.autostop.recipes
    saved = manager._data_to_save()  # noqa: SLF001
    assert {"usage", "usage_seeded"} <= set(saved)
    assert all(not {"uses", "last_used", "usage"} & set(r) for r in saved["recipes"])
    # What an older version parses from it: the same recipes and active one.
    assert parse_recipes(saved) == parse_recipes(RECIPES)
    stored = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]
    assert stored["version"] == 1
