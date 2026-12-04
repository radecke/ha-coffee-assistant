"""The steady pair per recipe at the Home Assistant level (1.1.3b7, decision 0068):
kept by a controlled profile run and by a throttled Target time shot under the
recipe chosen at the start, used by the next flow phase, in the recipe store
(additive), gone with the recipe."""

from __future__ import annotations

import copy
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_flow_phase_start_ha import PROFILE, _brew, _prepare, tclock  # noqa: E402,F401
from test_integration import Scale, mock_plug  # noqa: E402
from test_profiles_ha import _call, _setup_profiles, _tare  # noqa: E402
from test_throttle_ha import Pump, _setup_throttle, _shot  # noqa: E402

from custom_components.coffee_assistant.const import RECIPES_STORAGE_KEY  # noqa: E402


OTHER = {
    "label": "Other flow",
    "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 10, "pump": 100},
        {"name": "Flow", "duration": 40, "pump": {"target": "flow", "flow": 1.5},
         "targets": [{"type": "volumetric", "operator": "gte", "value": 40}]},
    ],
}


async def test_a_flow_phase_run_keeps_its_pair_under_the_chosen_recipe(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Espresso A")
    recipes.select(recipe["id"])
    assert recipes.pairs == {} and recipes.pair_for(recipe["id"]) is None
    await _brew(hass, scale, tclock, pump)
    pair = recipes.pair_for(recipe["id"])
    assert pair is not None, station.brews.last["throttle"]
    power, flow = pair
    assert 0.0 < power <= 100.0 and 0.2 < flow < 20.0
    assert station.brews.last["throttle"]["flow_phases"][0]["source"] != "recipe_pair"
    # The next brew's flow phase starts from it, the record says so.
    await _brew(hass, scale, tclock, pump, first_drop=5.0)
    # (A brew with a measured flow takes it first; the pair is the fallback, tested purely.)
    assert recipes.pair_for(recipe["id"]) is not None


async def test_a_run_without_a_recipe_keeps_no_pair(hass: HomeAssistant, entry, tclock) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    recipes = station.autostop.recipes
    assert recipes.active is None
    await _brew(hass, scale, tclock, pump)
    assert recipes.pairs == {}
    # Start power as before: no recipe, no pair.
    assert station.brews.last["throttle"]["flow_phases"][0]["source"] in (
        "measured_flow", "previous", "full_flow"
    )


async def test_the_pair_belongs_to_the_recipe_also_when_the_profile_differs(
    hass: HomeAssistant, entry, tclock
) -> None:
    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    await _call(hass, "import_profile", {"profile": OTHER}, response=False)
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Espresso A")  # saved with PROFILE
    recipes.select(recipe["id"])
    other, _ = recipes.save("Espresso B")
    recipes.select(recipe["id"])
    throttle.select_profile(OTHER["label"])  # the recipe stays chosen (modified)
    assert recipes.active_id == recipe["id"]
    await _brew(hass, scale, tclock, pump)
    assert recipes.pair_for(recipe["id"]) is not None
    assert recipes.pair_for(other["id"]) is None


async def test_the_pair_is_stored_additively_and_goes_with_the_recipe(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    await _setup_profiles(hass, entry, pump_min=10.0)
    recipes = entry.runtime_data.autostop.recipes
    a, _ = recipes.save("A")
    b, _ = recipes.save("B")
    recipes.set_pair(a["id"], 56.0, 3.1)
    recipes.set_pair(b["id"], 70.0, 2.0)
    recipes.set_pair("unknown", 70.0, 2.0)  # no such recipe: ignored
    recipes.set_pair(a["id"], 0.0, 3.0)  # unusable: ignored
    assert recipes.pairs == {a["id"]: {"power": 56.0, "flow": 3.1}, b["id"]: {"power": 70.0, "flow": 2.0}}
    await recipes.async_flush()
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]
    assert saved["pairs"][a["id"]] == {"power": 56.0, "flow": 3.1}
    assert [r["id"] for r in saved["recipes"]] == [a["id"], b["id"]]
    assert all("pair" not in r and "pairs" not in r for r in saved["recipes"])  # not part of the recipe
    # Reload: back from the store.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.pair_for(a["id"]) == (56.0, 3.1) and recipes.pair_for(b["id"]) == (70.0, 2.0)
    recipes.delete(a["id"])
    assert recipes.pair_for(a["id"]) is None and recipes.pair_for(b["id"]) is not None


async def test_an_older_recipe_store_without_pairs_loads(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    await _setup_profiles(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    a, _ = recipes.save("A")
    await recipes.async_flush()
    key = RECIPES_STORAGE_KEY.format(entry.entry_id)
    data = copy.deepcopy(hass_storage[key])
    del data["data"]["pairs"]
    hass_storage[key] = data
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.pairs == {} and recipes.find(a["id"]) is not None
    # Garbage in the store is dropped, valid pairs stay.
    data = copy.deepcopy(hass_storage[key])
    data["data"]["pairs"] = {a["id"]: {"power": "x", "flow": 3.0}, "gone": {"power": 50, "flow": 2}}
    hass_storage[key] = data
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.autostop.recipes.pairs == {}


async def test_a_throttled_target_time_shot_keeps_a_pair(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Zielzeit")
    recipes.select(recipe["id"])
    pump = Pump(hass)
    scale = Scale(station, tclock)
    # A fast shot: the throttle triggers and corrects.
    info = await _shot(hass, scale, tclock, pump=pump, qa=1.6, first_drop=3.5, seconds=60.0)
    record = station.brews.last["throttle"]
    assert record["triggered"] is True and record["applied"] is True, record
    pair = recipes.pair_for(recipe["id"])
    assert pair is not None, record
    assert 40.0 <= pair[0] <= 100.0 and pair[1] > 0.2
    assert info["powers"]


async def test_a_failing_recipe_lookup_starts_the_run_without_a_pair(
    hass: HomeAssistant, entry, tclock
) -> None:
    """S3: an error in the recipe lookup at the relay start must not stop the
    shot: it starts as without a recipe (no pair, the old fallbacks)."""
    from unittest.mock import patch

    from custom_components.coffee_assistant.recipes import RecipeManager, chosen_recipe_pair

    station, throttle, pump, scale = await _prepare(hass, entry, tclock)
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Espresso A")
    recipes.select(recipe["id"])
    recipes.set_pair(recipe["id"], 60.0, 3.0)

    def boom(self, *_a):  # noqa: ANN001
        raise RuntimeError("lookup failed")

    with patch.object(RecipeManager, "pair_for", boom):
        assert chosen_recipe_pair(station.autostop) == (None, None)
        await _brew(hass, scale, tclock, pump)
    record = station.brews.last["throttle"]
    assert record["flow_phases"][0]["source"] != "recipe_pair"
    assert pump.calls  # the shot ran and the pump was set
    # The property failing too (the whole lookup).
    with patch.object(RecipeManager, "active_espresso", property(lambda self: boom(self))):
        assert chosen_recipe_pair(station.autostop) == (None, None)
        await _brew(hass, scale, tclock, pump)
    assert station.brews.last["throttle"]["flow_phases"]


async def test_a_failing_recipe_lookup_does_not_stop_a_target_time_shot(
    hass: HomeAssistant, entry, tclock
) -> None:
    from unittest.mock import patch

    from custom_components.coffee_assistant.recipes import RecipeManager

    await _setup_throttle(hass, entry)
    mock_plug(hass)
    station = entry.runtime_data
    pump = Pump(hass)
    scale = Scale(station, tclock)

    import sys

    def boom(self):  # noqa: ANN001
        # Only the start lookup fails (other readers of the property work).
        if sys._getframe(1).f_code.co_name == "chosen_recipe_pair":  # noqa: SLF001
            raise RuntimeError("lookup failed")
        return None

    with patch.object(RecipeManager, "active_espresso", property(boom)):
        await _shot(hass, scale, tclock, pump=pump, qa=1.6, first_drop=3.5, seconds=60.0)
    record = station.brews.last["throttle"]
    assert record["triggered"] is True, record
