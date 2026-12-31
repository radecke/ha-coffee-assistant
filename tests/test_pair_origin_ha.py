"""The recipe's steady pair comes only from stored brews and never from the
upper limit (1.4.0b3, decision 0086).

* A run's steady pair is part of its brew's record (``throttle.flow_pair``);
  the recipe takes it when that brew is stored, from nothing else: a discarded
  run, a run without a stored brew and a pour-over brew give none.
* Deleting the brew that gave the pair takes it back (next newest stored brew
  with a pair, else the legacy value of the older store, else none); the trim
  is kept (1.6.0: the history is not trimmed).
* A pair at 100 % is neither kept nor used, also not as a stored legacy value.
* The recipe store (minor version 2): the pairs of older versions are legacy
  values, except those at 100 %; checked with the real recipes of the host.

Hardware stages (every stage works): (a) scale only, no pump control: never a
pair; (b) pump control in Home Assistant, Target time (``throttle.py``);
(c) pressure sensor with control in Home Assistant, pump profile (pair power =
the last command); (d) device mode on the ESP32, pump profile (pair power = the
device's ``Controller power``, here in a cap).
"""

from __future__ import annotations

import copy
from dataclasses import replace
from collections.abc import Generator
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

import test_device_mode as dm  # noqa: E402
from test_flow_phase_start_ha import PROFILE, _brew, _prepare  # noqa: E402
from test_integration import Scale, mock_plug  # noqa: E402
from test_pressure_profiles_ha import _setup_p  # noqa: E402
from test_profiles_ha import _call, _tare  # noqa: E402
from test_throttle_ha import Pump, ThrottleClock, _setup_throttle, _shot  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import throttle as throttle_mod  # noqa: E402
from custom_components.coffee_assistant import throttle_model as tm  # noqa: E402
from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.brews import brew_flow_pair  # noqa: E402
from custom_components.coffee_assistant.const import RECIPES_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.recipes import chosen_recipe_pair  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "recipes_store_1_4_0b2_host.json"
XMAS = "01M9JB8XAYPFPW7CXEKG77FADX"  # "19grams Xmas Slow soup": its pair was 100 %
HOST_LEGACY = {
    "01M8YX5EHF00P8H89RP76FZRSE": {"power": 59.0, "flow": 3.056},
    "01M92EKY47D22PSW5G586SVEWD": {"power": 51.0, "flow": 3.03},
    "01M97YEWS8EQJ77RD3FXAFVFEF": {"power": 51.0, "flow": 3.104},
    "01M98BF19ANQTDGZ9SEHFWDRBA": {"power": 50.0, "flow": 3.03},
    "01M9Q23H4PGC5S0G3QFY5A69VF": {"power": 53.0, "flow": 3.0},
}


@pytest.fixture
def pclock(clock: Clock) -> Generator[Clock]:
    with patch.object(throttle_mod, "time", ThrottleClock(clock)):
        yield clock


# ------------------------------------------------------------- pure limits


@pytest.mark.parametrize("power", [100.0, 100.5, 150.0])
def test_a_pair_at_the_upper_limit_is_neither_kept_nor_used(power: float) -> None:
    assert tm.keepable_pair((power, 2.8)) is None
    assert tm.usable_pair((power, 2.8), 0.0) is None
    assert tm.usable_pair((power, 2.8), 10.0) is None
    # The pair next to it is fine (the limit is the power, not the flow).
    assert tm.keepable_pair((99.0, 2.8)) == (99.0, 2.8)
    assert tm.usable_pair((99.0, 2.8), 0.0) == (99.0, 2.8)


@pytest.mark.parametrize("pair", [None, (0.0, 3.0), (-1.0, 3.0), (50.0, 0.0), (50.0, 21.0)])
def test_keepable_pair_limits(pair) -> None:
    assert tm.keepable_pair(pair) is None


def test_a_power_that_rounds_to_100_is_no_pair_to_keep() -> None:
    assert tm.keepable_pair((99.996, 2.8)) is None
    assert tm.keepable_pair((99.994, 2.8)) == (99.99, 2.8)


def test_brew_flow_pair_reads_only_valid_pairs_of_espresso_brews() -> None:
    assert brew_flow_pair({"throttle": {"flow_pair": [56.0, 3.1]}}) == (56.0, 3.1)
    assert brew_flow_pair({"throttle": {"flow_pair": [100.0, 3.1]}}) is None
    for bad in (None, [], [56.0], [56.0, "x"], [True, 3.0], "56/3", {"a": 1}):
        assert brew_flow_pair({"throttle": {"flow_pair": bad}}) is None
    assert brew_flow_pair({"throttle": None}) is None
    assert brew_flow_pair({}) is None
    assert brew_flow_pair({"method": "pourover", "throttle": {"flow_pair": [56.0, 3.1]}}) is None


def test_a_stored_start_at_the_upper_limit_starts_from_the_fallback() -> None:
    """The case of 2026-12-14: (100 %, 2.837 g/s) as the recipe's pair gave a
    start at 100 % for a wish of 3 g/s; now the pair is not a base."""
    from test_flow_regler_t1 import _start

    run = _start((100.0, 2.837), target=3.0)
    assert run.recipe_pair is None and run.flow_phases[0]["source"] == "full_flow"
    assert run.flow_phases[0]["start_power"] < 100.0
    # A pair below the limit is a base as before.
    assert _start((53.0, 3.0), target=3.0).flow_phases[0]["source"] == "recipe_pair"


# ------------------------------------------------- manager level (stored brews)


def _ts(n: int) -> float:
    return datetime(2026, 12, 1, 7, 0, 0, tzinfo=UTC).timestamp() + n * 3600


async def _manager(hass: HomeAssistant, entry):
    await _setup_throttle(hass, entry)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    a, _ = recipes.save("A")
    b, _ = recipes.save("B")
    return station, recipes, a, b


def _store_brew(station, recipe: dict | None, n: int, pair=None, **kw) -> dict[str, Any]:
    """A stored espresso brew of ``recipe`` (hour ``n``) whose run had ``pair``."""
    throttle = {"mode": "throttle"} if pair is None else {"mode": "throttle", "flow_pair": list(pair)}
    return station.brews.async_add_result(
        BrewResult(
            start=_ts(n), duration=28.0, dose=18.0, yield_g=36.0,
            profile=[(0.0, 0.0, 0.0), (10.0, 10.0, 1.5), (28.0, 36.0, 1.9)],
        ),
        recipe={"id": recipe["id"], "name": recipe["name"]} if recipe else None,
        throttle=throttle, **kw,
    )


async def test_a_stored_brew_sets_the_pair_and_a_newer_one_without_keeps_it(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, b = await _manager(hass, entry)
    assert recipes.pair_for(a["id"]) is None
    first = _store_brew(station, a, 1, (56.0, 3.1))
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    assert first["throttle"]["flow_pair"] == [56.0, 3.1]
    # A newer stored brew without a steady pair keeps the older pair.
    _store_brew(station, a, 2)
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    # A newer one with a pair replaces it; other recipes and no recipe are untouched.
    _store_brew(station, a, 3, (52.0, 3.0))
    assert recipes.pair_for(a["id"]) == (52.0, 3.0)
    _store_brew(station, None, 4, (40.0, 2.0))
    assert recipes.pair_for(b["id"]) is None and recipes.pair_for(a["id"]) == (52.0, 3.0)
    # At the upper limit: a brew that carries one (a store of an earlier build)
    # gives none.
    _store_brew(station, a, 5, (100.0, 2.8))
    assert recipes.pair_for(a["id"]) == (52.0, 3.0)


async def test_a_pourover_brew_gives_no_pair(hass: HomeAssistant, entry) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    ended = {
        "recipe": "A", "profile_name": "Pourover", "start": _ts(9), "duration": 150.0,
        "dose": 15.0, "dose_known": True, "water": 250.0,
        "profile": [(0.0, 0.0, 0.0), (150.0, 250.0, 0.0)],
        "time_window": {"min": 120, "max": 180}, "pours": [],
    }
    brew = station.brews.async_add_pourover(ended, recipe={"id": a["id"], "name": "A"})
    assert "flow_pair" not in (brew.get("throttle") or {})
    assert recipes.pair_for(a["id"]) is None


async def test_deleting_the_brew_that_gave_the_pair_takes_it_back(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, b = await _manager(hass, entry)
    recipes.legacy_pairs[a["id"]] = {"power": 60.0, "flow": 2.5}  # of an older version
    assert recipes.pair_for(a["id"]) == (60.0, 2.5)  # legacy, no stored brew gives one
    b1 = _store_brew(station, a, 1, (56.0, 3.1))
    b2 = _store_brew(station, a, 2, (54.0, 3.0))
    b3 = _store_brew(station, a, 3)  # no pair
    other = _store_brew(station, b, 4, (70.0, 2.0))
    assert recipes.pair_for(a["id"]) == (54.0, 3.0)
    # A brew that did not give the pair: nothing changes.
    station.brews.async_delete(b3["id"])
    assert recipes.pair_for(a["id"]) == (54.0, 3.0)
    # The one that gave it: the newest remaining stored brew with a pair.
    station.brews.async_delete(b2["id"])
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    # Then the legacy value, then none.
    station.brews.async_delete(b1["id"])
    assert recipes.pair_for(a["id"]) == (60.0, 2.5)
    del recipes.legacy_pairs[a["id"]]
    assert recipes.pair_for(a["id"]) is None
    # Another recipe's pair was never touched.
    assert recipes.pair_for(b["id"]) == (70.0, 2.0)
    station.brews.async_delete(other["id"])
    assert recipes.pair_for(b["id"]) is None


async def test_a_continued_brew_keeps_the_recipe_pair_consistent(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    first = _store_brew(station, a, 1, (56.0, 3.1))
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    # The same brew continued (same start) with a new throttle record.
    cont = station.brews.async_add_result(
        BrewResult(
            start=_ts(1), duration=40.0, dose=18.0, yield_g=40.0,
            profile=[(0.0, 0.0, 0.0), (40.0, 40.0, 1.9)], updated=True,
        ),
        recipe={"id": a["id"], "name": a["name"]},
        throttle={"mode": "throttle", "flow_pair": [55.0, 3.0]},
    )
    assert cont["id"] == first["id"] and len(station.brews.brews) == 1
    # The recipe pair follows the new record (it gave the pair); no use added.
    assert station.brews.get(first["id"])["throttle"]["flow_pair"] == [55.0, 3.0]
    assert recipes.pair_for(a["id"]) == (55.0, 3.0)
    assert recipes.pairs[a["id"]]["brew"] == first["id"]
    assert recipes.usage[a["id"]]["uses"] == 1
    # Deleting the continued brew takes the pair back correctly.
    station.brews.async_delete(cont["id"])
    assert recipes.pair_for(a["id"]) is None
    assert a["id"] not in recipes.usage


async def test_a_continued_brew_without_a_pair_gives_the_pair_back(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    older = _store_brew(station, a, 1, (54.0, 3.0))
    newer = _store_brew(station, a, 2, (56.0, 3.1))
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    cont = station.brews.async_add_result(
        BrewResult(
            start=_ts(2), duration=40.0, dose=18.0, yield_g=40.0,
            profile=[(0.0, 0.0, 0.0), (40.0, 40.0, 1.9)], updated=True,
        ),
        recipe={"id": a["id"], "name": a["name"]},
        throttle={"mode": "throttle"},
    )
    assert cont["id"] == newer["id"]
    # No usable pair in the new record: the next newest stored brew gives it.
    assert recipes.pair_for(a["id"]) == (54.0, 3.0)
    assert recipes.pairs[a["id"]]["brew"] == older["id"]
    assert recipes.usage[a["id"]]["uses"] == 2
    # Then the legacy value, then none.
    station.brews.async_delete(older["id"])
    assert recipes.pair_for(a["id"]) is None
    recipes.legacy_pairs[a["id"]] = {"power": 60.0, "flow": 2.5}
    assert recipes.pair_for(a["id"]) == (60.0, 2.5)


async def test_the_pair_of_an_older_brew_of_the_recipe_is_not_lost_with_a_newer_pairless_one(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    old = _store_brew(station, a, 1, (56.0, 3.1))
    new = _store_brew(station, a, 2)
    station.brews.async_delete(new["id"])  # not the giver
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)
    station.brews.async_delete(old["id"])
    assert recipes.pair_for(a["id"]) is None


async def test_a_continued_brew_that_now_has_a_pair_becomes_the_giver(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    old = _store_brew(station, a, 1, (56.0, 3.1))
    newest = _store_brew(station, a, 2)  # no pair yet: the old one gives it
    assert recipes.pairs[a["id"]]["brew"] == old["id"]
    newest["throttle"] = {"mode": "throttle", "flow_pair": [55.0, 3.0]}
    recipes.brew_replaced(newest)
    assert recipes.pairs[a["id"]]["brew"] == newest["id"]
    assert recipes.pair_for(a["id"]) == (55.0, 3.0)


async def test_a_continued_older_brew_leaves_the_pair_of_a_newer_one(
    hass: HomeAssistant, entry
) -> None:
    station, recipes, a, _ = await _manager(hass, entry)
    older = _store_brew(station, a, 1)
    newer = _store_brew(station, a, 2, (56.0, 3.1))
    older["throttle"] = {"mode": "throttle", "flow_pair": [55.0, 3.0]}
    recipes.brew_replaced(older)
    # A newer brew with a pair exists, and one without a pair changes nothing.
    assert recipes.pairs[a["id"]]["brew"] == newer["id"]
    older["throttle"] = {"mode": "throttle"}
    recipes.brew_replaced(older)
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)


async def test_every_brew_is_kept_and_the_giver_stays(
    hass: HomeAssistant, entry
) -> None:
    # 1.6.0: the history is no longer trimmed.
    station, recipes, a, _ = await _manager(hass, entry)
    giver = _store_brew(station, a, 1, (56.0, 3.1))
    for n in range(2, 7):
        _store_brew(station, a, n)  # none carries a pair
    assert giver["id"] in {b["id"] for b in station.brews.brews}
    assert len(station.brews.brews) == 6
    assert recipes.pair_for(a["id"]) == (56.0, 3.1)


async def test_the_pair_is_stored_and_survives_a_reload(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    station, recipes, a, b = await _manager(hass, entry)
    giver = _store_brew(station, a, 1, (56.0, 3.1))
    recipes.legacy_pairs[b["id"]] = {"power": 60.0, "flow": 2.5}
    recipes._changed()  # noqa: SLF001
    await recipes.async_flush()
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]
    assert saved["minor_version"] == 2
    assert saved["data"]["pairs"] == {a["id"]: {"power": 56.0, "flow": 3.1, "brew": giver["id"]}}
    assert saved["data"]["legacy_pairs"] == {b["id"]: {"power": 60.0, "flow": 2.5}}
    assert all("pair" not in r and "pairs" not in r for r in saved["data"]["recipes"])
    # The pair lives only in ``pairs``/``legacy_pairs``, never in the recipe dict.
    for r in [*saved["data"]["recipes"], *recipes.recipes]:
        assert "pair" not in r and "flow_pair" not in r and "pairs" not in r
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.pair_for(a["id"]) == (56.0, 3.1) and recipes.pair_for(b["id"]) == (60.0, 2.5)
    # After the reload the deletion still finds the giver by its id.
    entry.runtime_data.brews.async_delete(giver["id"])
    assert recipes.pair_for(a["id"]) is None
    # Deleting a recipe removes both kinds.
    recipes.delete(b["id"])
    assert recipes.pair_for(b["id"]) is None and b["id"] not in recipes.legacy_pairs


# ------------------------------------------------------------------ migration


async def test_the_recipe_store_of_the_host_migrates_without_loss(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    """The real recipes of the host (1.4.0b2, 2026-12-14): all six pairs, the
    one at 100 % of "19grams Xmas Slow soup" among them."""
    stored = json.loads(FIXTURE.read_text())
    assert stored["minor_version"] == 1 and len(stored["data"]["pairs"]) == 6
    assert stored["data"]["pairs"][XMAS]["power"] == 100.0
    hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)] = copy.deepcopy(stored)
    await _setup_throttle(hass, entry)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    # Nothing lost: the recipes, the choice, the usage counters.
    assert [r["id"] for r in recipes.recipes] == [r["id"] for r in stored["data"]["recipes"]]
    assert recipes.active_id == stored["data"]["active"] == XMAS
    assert recipes.usage == stored["data"]["usage"]
    # The five pairs below the limit are legacy values, the one at 100 % is gone.
    assert recipes.legacy_pairs == HOST_LEGACY
    assert recipes.pairs == {} and recipes.pair_for(XMAS) is None
    for rid, pair in HOST_LEGACY.items():
        assert recipes.pair_for(rid) == (pair["power"], pair["flow"])
    # The next start of "19grams Xmas Slow soup" has no recipe pair: the fallback.
    rid, pair = chosen_recipe_pair(station.autostop)
    assert rid == XMAS and pair is None
    from test_flow_regler_t1 import _start

    entry_ = _start(pair, target=3.0).flow_phases[0]
    assert entry_["source"] == "full_flow"
    # ... and a recipe with a legacy pair still starts from it.
    recipes.select("01M9Q23H4PGC5S0G3QFY5A69VF")
    rid, pair = chosen_recipe_pair(station.autostop)
    assert pair == (53.0, 3.0)
    assert _start(pair, target=3.0).flow_phases[0]["source"] == "recipe_pair"
    # The store is written in the new format and loads again.
    await recipes.async_flush()
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]
    assert saved["minor_version"] == 2
    assert "pairs" in saved["data"] and saved["data"]["pairs"] == {}
    assert saved["data"]["legacy_pairs"] == HOST_LEGACY
    # Deleting a recipe removes its legacy value (as it removed its pair).
    recipes.delete("01M9Q23H4PGC5S0G3QFY5A69VF")
    assert "01M9Q23H4PGC5S0G3QFY5A69VF" not in recipes.legacy_pairs


async def test_the_legacy_value_applies_until_a_stored_brew_gives_a_pair(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    stored = json.loads(FIXTURE.read_text())
    hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)] = copy.deepcopy(stored)
    await _setup_throttle(hass, entry)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    rid = "01M92EKY47D22PSW5G586SVEWD"
    recipe = recipes.find(rid)
    assert recipes.pair_for(rid) == (51.0, 3.03)
    _store_brew(station, None, 1, (44.0, 2.9))  # another (no) recipe: no effect
    assert recipes.pair_for(rid) == (51.0, 3.03)
    brew = _store_brew(station, recipe, 2, (48.0, 3.2))
    assert recipes.pair_for(rid) == (48.0, 3.2)
    station.brews.async_delete(brew["id"])
    assert recipes.pair_for(rid) == (51.0, 3.03)


@pytest.mark.parametrize(
    "old, kept",
    [
        ({"a": {"power": 100.0, "flow": 2.8}}, {}),
        ({"a": {"power": 100, "flow": 2.8}, "b": {"power": 99.5, "flow": 2.8}}, {"b": {"power": 99.5, "flow": 2.8}}),
        ({"a": {"power": 50.0, "flow": 3.0}}, {"a": {"power": 50.0, "flow": 3.0}}),
        (None, {}),
    ],
)
async def test_the_migration_step_keeps_all_but_100_percent(
    hass: HomeAssistant, old, kept
) -> None:
    from custom_components.coffee_assistant.const import RECIPES_STORAGE_VERSION
    from custom_components.coffee_assistant.recipes import _RecipeStore

    store = _RecipeStore(hass, RECIPES_STORAGE_VERSION, "test", minor_version=2)
    data = {"recipes": [], "active": None, **({} if old is None else {"pairs": old})}
    out = await store._async_migrate_func(1, 1, data)  # noqa: SLF001
    assert out["legacy_pairs"] == kept and "pairs" not in out
    assert out["recipes"] == [] and out["active"] is None
    # A store that is current is not touched.
    cur = {"pairs": {"a": {"power": 1, "flow": 1, "brew": "x"}}, "legacy_pairs": {"b": {}}}
    assert (await store._async_migrate_func(1, 2, cur)) == cur  # noqa: SLF001
    with pytest.raises(NotImplementedError):
        await store._async_migrate_func(2, 1, data)  # noqa: SLF001


async def test_a_second_migration_keeps_legacy_values_and_brew_pairs(
    hass: HomeAssistant,
) -> None:
    """b3 -> rollback to b2 (store rewritten as minor 1, new-shape content kept)
    -> b3 again: legacy values stay, brew pairs keep their link, only
    old-shape pairs become legacy values."""
    from custom_components.coffee_assistant.const import RECIPES_STORAGE_VERSION
    from custom_components.coffee_assistant.recipes import _RecipeStore

    store = _RecipeStore(hass, RECIPES_STORAGE_VERSION, "test", minor_version=2)
    data = {
        "pairs": {
            "brew": {"power": 56.0, "flow": 3.1, "brew": "b1"},
            "old": {"power": 50.0, "flow": 3.0},
            "high": {"power": 100.0, "flow": 3.0},
        },
        "legacy_pairs": {
            "l1": {"power": 59.0, "flow": 3.0},
            "l2": {"power": 100.0, "flow": 3.0},
        },
    }
    out = await store._async_migrate_func(1, 1, data)  # noqa: SLF001
    assert out["pairs"] == {"brew": {"power": 56.0, "flow": 3.1, "brew": "b1"}}
    assert out["legacy_pairs"] == {
        "l1": {"power": 59.0, "flow": 3.0},
        "old": {"power": 50.0, "flow": 3.0},
    }


async def test_garbage_in_the_pair_keys_is_dropped(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    stored = json.loads(FIXTURE.read_text())
    stored["minor_version"] = 2
    rid = "01M92EKY47D22PSW5G586SVEWD"
    stored["data"].pop("pairs")
    stored["data"]["pairs"] = {
        rid: {"power": "x", "flow": 3.0, "brew": "b"},
        "gone": {"power": 50, "flow": 2, "brew": "b"},
        XMAS: {"power": 100.0, "flow": 2.8, "brew": "b"},
        "01M8YX5EHF00P8H89RP76FZRSE": {"power": 50, "flow": 2},  # no brew id
    }
    stored["data"]["legacy_pairs"] = {rid: {"power": 100.0, "flow": 3.0}, XMAS: "x"}
    hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)] = stored
    await _setup_throttle(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.pairs == {} and recipes.legacy_pairs == {}


# ---------------------------------------------------------------- the stages


def _fresh(scale: Scale) -> None:
    """The scale's timer is ready for the next run (the last one left it stopped)."""
    scale.frozen = None
    scale.timer_start = None


class Stage:
    """One hardware stage: how a brew is run and how to tell what it left."""

    def __init__(self, name: str, hass, entry, station, recipes, recipe, run) -> None:
        self.name, self.hass, self.entry = name, hass, entry
        self.station, self.recipes, self.recipe, self._run = station, recipes, recipe, run

    async def brew(self) -> dict[str, Any]:
        await self._run()
        await self.hass.async_block_till_done(wait_background_tasks=True)
        return self.station.brews.last

    def discard_all(self) -> None:
        """Every run is discarded by the brew tracker from now on (low yield)."""
        tracker = self.station.brew_tracker
        tracker.set_config(replace(tracker.config, min_yield=900.0))

    def keep_all(self) -> None:
        tracker = self.station.brew_tracker
        tracker.set_config(replace(tracker.config, min_yield=5.0))


async def _stage_b(hass, entry, pclock) -> Stage:
    """(b) pump control in Home Assistant, Target time (throttle.py)."""
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Zielzeit")
    recipes.select(recipe["id"])
    pump = Pump(hass)
    scale = Scale(station, pclock)

    async def run() -> None:
        _fresh(scale)
        await _shot(hass, scale, pclock, pump=pump, qa=1.6, first_drop=3.5, seconds=60.0)

    return Stage("b", hass, entry, station, recipes, recipe, run)


async def _stage_c(hass, entry, pclock) -> Stage:
    """(c) pressure sensor with control in Home Assistant, pump profile: the
    power of the pair is the last command."""
    await _setup_p(hass, entry, sensor=True, pump_min=10.0)
    mock_plug(hass)
    station = entry.runtime_data
    await _call(hass, "import_profile", {"profile": PROFILE}, response=False)
    throttle = station.autostop.throttle
    throttle.select_profile(PROFILE["label"])
    throttle.set_full_flow(5.4)
    assert station.pressure.active
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Druck")
    recipes.select(recipe["id"])
    pump = Pump(hass)
    scale = Scale(station, pclock)

    async def run() -> None:
        _fresh(scale)
        _tare(scale)  # every run is prepared
        await _brew(hass, scale, pclock, pump)

    return Stage("c", hass, entry, station, recipes, recipe, run)


async def _stage_d(hass, entry, pclock) -> Stage:
    """(d) device mode on the ESP32, pump profile with a pressure cap: the
    power of the pair is the device's ``Controller power``."""
    station = await dm._station(hass, entry, dm.CAPPED)  # noqa: SLF001
    dm._register(hass, entry)  # noqa: SLF001
    mock_plug(hass)
    dm.Device(hass)
    station.autostop.throttle.set_full_flow(5.4)
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Gerät")
    recipes.select(recipe["id"])
    pump = Pump(hass, step=1.0)
    scale = Scale(station, pclock)
    hass.states.async_set("sensor.controller_power", "61", {"unit_of_measurement": "%"})

    async def run() -> None:
        _fresh(scale)
        _tare(scale)
        await _shot(hass, scale, pclock, pump=pump, qa=1.2, seconds=40.0)

    return Stage("d", hass, entry, station, recipes, recipe, run)


async def _stage_p(hass, entry, pclock) -> Stage:
    """Pump control in Home Assistant, pump profile without a pressure sensor."""
    station, throttle, pump, scale = await _prepare(hass, entry, pclock)
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Profil")
    recipes.select(recipe["id"])

    async def run() -> None:
        _fresh(scale)
        _tare(scale)
        await _brew(hass, scale, pclock, pump)

    return Stage("p", hass, entry, station, recipes, recipe, run)


STAGES = {"b": _stage_b, "c": _stage_c, "d": _stage_d, "p": _stage_p}


@pytest.mark.parametrize("stage", list(STAGES))
async def test_a_stored_brew_keeps_its_pair_with_the_recipe_and_a_discarded_run_does_not(
    hass: HomeAssistant, entry, pclock, stage: str
) -> None:
    s = await STAGES[stage](hass, entry, pclock)
    # A discarded run (its brew is not stored): no pair, whatever the run measured.
    s.discard_all()
    before = len(s.station.brews.brews)
    await s.brew()
    assert len(s.station.brews.brews) == before
    assert s.recipes.pair_for(s.recipe["id"]) is None and s.recipes.pairs == {}
    # The same run, stored: its record carries the pair and the recipe has it.
    s.keep_all()
    brew = await s.brew()
    assert len(s.station.brews.brews) == before + 1
    record = brew["throttle"]
    assert record.get("flow_pair"), record
    power, flow = record["flow_pair"]
    assert 0.0 < power < 100.0 and flow > 0.2
    assert s.recipes.pair_for(s.recipe["id"]) == (power, flow)
    assert s.recipes.pairs[s.recipe["id"]]["brew"] == brew["id"]
    if s.name == "d":
        assert power == 61.0  # the device's Controller power
    # A later discarded run does not change it.
    s.discard_all()
    await s.brew()
    assert s.recipes.pair_for(s.recipe["id"]) == (power, flow)
    # Deleting the brew takes it back.
    s.station.brews.async_delete(brew["id"])
    assert s.recipes.pair_for(s.recipe["id"]) is None


@pytest.mark.parametrize("stage", list(STAGES))
async def test_a_run_without_a_stored_brew_gives_no_pair(
    hass: HomeAssistant, entry, pclock, stage: str
) -> None:
    """A run that measured a pair but whose brew is never stored (a test run
    of the host): the recipe gets nothing."""
    s = await STAGES[stage](hass, entry, pclock)
    with patch.object(type(s.station), "_handle_brew_result", lambda *a, **k: None):
        await s.brew()
    assert s.station.brews.brews == []
    throttle = s.station.autostop.throttle
    run = throttle.profiles.last_run
    shot = throttle._brew.shot if throttle._brew is not None else None  # noqa: SLF001
    measured = run.run.steady_pair.value if run is not None and run.run is not None else None
    measured = measured or (shot.pair.value if shot is not None else None)
    assert measured is not None  # the run did find a steady pair ...
    assert s.recipes.pair_for(s.recipe["id"]) is None and s.recipes.pairs == {}  # ... nobody keeps it


@pytest.mark.parametrize("stage", list(STAGES))
async def test_a_pair_at_the_upper_limit_is_not_kept_at_any_stage(
    hass: HomeAssistant, entry, pclock, stage: str
) -> None:
    """The run's pair lies at 100 % (full power did not give the flow): the
    brew is stored, the pair is not."""
    s = await STAGES[stage](hass, entry, pclock)
    with patch.object(tm.SteadyPair, "observe", _observe_at(100.0)):
        brew = await s.brew()
    assert "flow_pair" not in brew["throttle"]
    assert s.recipes.pair_for(s.recipe["id"]) is None and s.recipes.pairs == {}


def _observe_at(power: float):
    original = tm.SteadyPair.observe

    def observe(self, t, flow, _power, ok):
        return original(self, t, flow, power, ok)

    return observe


async def test_stage_a_scale_only_has_no_pair_and_does_not_fail(
    hass: HomeAssistant, entry, pclock
) -> None:
    """(a) No pump control: the brew is stored as before, no pair is produced,
    kept or used (a legacy value of the recipe is not touched either)."""
    await _setup_throttle(hass, entry, pump=False)
    mock_plug(hass)
    station = entry.runtime_data
    recipes = station.autostop.recipes
    recipe, _ = recipes.save("Nur Waage")
    recipes.select(recipe["id"])
    recipes.legacy_pairs[recipe["id"]] = {"power": 60.0, "flow": 2.5}
    scale = Scale(station, pclock)
    await _shot(hass, scale, pclock, pump=None, qa=1.6, first_drop=3.5, seconds=60.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    brew = station.brews.last
    assert brew is not None and brew["recipe_id"] == recipe["id"]
    assert "flow_pair" not in (brew.get("throttle") or {})
    assert brew_flow_pair(brew) is None and recipes.pairs == {}
    assert recipes.pair_for(recipe["id"]) == (60.0, 2.5)
