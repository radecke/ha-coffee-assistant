"""Recipes for pour-over profiles (1.1.0b2, decision 0062): a recipe is bean,
grind setting, dose and brew profile, the profile select lists the pump and
the pour-over profiles, ``method`` attributes, ``set_param`` ratio and
temperature (decision 0060's mechanics), the profile change drops what was
set by hand (D93), the migration of the 1.1.0b1 store, names and ids across
both profile kinds, and that the espresso side stays as it was.

Stores: the real format of 1.0.2b2 (``fixtures/recipes_store_1.0.2b2.json``)
and of 1.1.0b1 as the host has it (``fixtures/recipes_store_1.1.0b1_host.json``:
7 espresso recipes, ``active: builtin_one_and_done``, ``pour_overrides: {}``)
must load.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_recipes import (  # noqa: E402
    FIXTURE,
    _attrs,
    _call,
    _eid,
    _flush,
    _number,
    _restart,
    _select,
    _setup_live,
    _state,
    _store,
)

from custom_components.coffee_assistant.const import (  # noqa: E402
    DOMAIN,
    POUR_PROFILES_STORAGE_KEY,
    RECIPES_STORAGE_KEY,
)
from custom_components.coffee_assistant.pourover_profiles import (  # noqa: E402
    BUILTIN_PROFILES,
    PourProfileError,
    profile_from_v1_recipe,
    run_config,
    validate_value,
)
from custom_components.coffee_assistant.profiles import (  # noqa: E402
    LibraryError,
    parse_profile,
)
from custom_components.coffee_assistant.recipes import (  # noqa: E402
    RecipeError,
    parse_recipes,
)

FIXTURES = Path(__file__).parent / "fixtures"
STORE_1_0_2B2 = json.loads((FIXTURES / "recipes_store_1.0.2b2.json").read_text())
STORE_1_0_2B2.pop("_source")
STORE_1_1_0B1 = json.loads((FIXTURES / "recipes_store_1.1.0b1_host.json").read_text())
STORE_1_1_0B1.pop("_source")
B_PITAL, B_CAICEDONIA, B_POTROS = (b["id"] for b in FIXTURE["options"]["beans"])

# An own pour-over profile (the editor's fields).
GOOD: dict[str, Any] = {
    "name": "My V60",
    "ratio": 16.0, "temperature": 94.0,
    "time_min": 150.0, "time_max": 180.0,
    "pours": [
        {"start": 0, "share": 0.25, "flow_min": 4, "flow_max": 8},
        {"start": 40, "share": 0.6},
        {"start": 80, "share": 1},
    ],
}
PUMP_DRAFT = {
    "label": "Mine", "type": "pro", "temperature": 93,
    "phases": [{"name": "Brew", "phase": "brew", "duration": 25, "pump": 100}],
}


# ------------------------------------------------------------ pure


def test_validate_value_ranges_and_steps() -> None:
    assert validate_value("ratio", 15.5) == 15.5
    assert validate_value("temperature", 93) == 93.0
    for key, low, high in (("ratio", 10, 20), ("temperature", 70, 100)):
        assert validate_value(key, low) == float(low)
        assert validate_value(key, high) == float(high)
    for key, value, code in (
        ("ratio", "x", "pour_profile_number"), ("ratio", None, "pour_profile_number"),
        ("ratio", True, "pour_profile_number"), ("ratio", float("nan"), "pour_profile_number"),
        ("ratio", 9.5, "pour_profile_range"), ("ratio", 20.5, "pour_profile_range"),
        ("temperature", 69, "pour_profile_range"), ("temperature", 101, "pour_profile_range"),
        ("ratio", 15.3, "pour_profile_step"), ("temperature", 93.5, "pour_profile_step"),
    ):
        with pytest.raises(PourProfileError) as err:
            validate_value(key, value)
        assert err.value.key == code, (key, value)


def test_run_config_gives_the_targets_the_flow_runs() -> None:
    one, two = BUILTIN_PROFILES
    config = run_config(one, 15.0, recipe="Morning")
    assert config["name"] == "Morning" and config["profile"] == "One and Done"
    assert config["profile_id"] == "builtin_one_and_done"
    assert (config["ratio"], config["temperature"], config["dose"]) == (15.0, 93.0, 15.0)
    assert (config["time_min"], config["time_max"]) == (120.0, 150.0)
    assert config["pours"] == [
        {"start": 0.0, "share": 0.2, "target": 45.0, "flow_min": 5.0, "flow_max": 10.0},
        {"start": 30.0, "share": 0.4, "target": 90.0, "flow_min": 5.0, "flow_max": 10.0},
        {"start": 60.0, "share": 1.0, "flow_min": 9.0, "flow_max": 10.0},
    ]
    # Another dose and ratio: share x dose x ratio.
    config = run_config(two, 20.0, 16.0, 90.0)
    assert [p.get("target") for p in config["pours"]] == [64.0, 110.22, 145.78, None]
    assert (config["ratio"], config["temperature"], config["name"]) == (16.0, 90.0, None)


def test_a_1_1_0b1_pourover_recipe_becomes_profile_fields() -> None:
    old = {
        "dose": 20.0, "ratio": 16.0, "temperature": 94.0,
        "time_min": 150.0, "time_max": 180.0,
        "pours": [
            {"start": 0, "target": 60, "flow_min": 4, "flow_max": 8},
            {"start": 40, "target": 150},
            {"start": 80},
        ],
    }
    fields = profile_from_v1_recipe(old)
    assert fields["ratio"] == 16.0 and fields["temperature"] == 94.0
    assert [p["share"] for p in fields["pours"]] == [0.1875, 0.46875, 1.0]
    assert fields["pours"][0] == {"start": 0.0, "share": 0.1875, "flow_min": 4.0, "flow_max": 8.0}
    # The grams at the old dose come out as they were.
    assert [p.get("target") for p in run_config({"id": "x", "name": "x", **fields}, 20.0)["pours"]] == [
        60.0, 150.0, None]
    # Not a profile (target above the water, no pours, ...): None.
    assert profile_from_v1_recipe({**old, "pours": [{"start": 0, "target": 400}, {"start": 9}]}) is None
    assert profile_from_v1_recipe({**old, "pours": []}) is None
    assert profile_from_v1_recipe({**old, "ratio": "x"}) is None


def test_parse_stores() -> None:
    recipes, active = parse_recipes(STORE_1_0_2B2)
    assert [r["name"] for r in recipes] == ["Morgen-Espresso", "Allongé El Pital"]
    assert "method" not in recipes[0] and active == "01KRECIPE00000000000000011"
    # An active id that is no recipe (a built-in pour-over id of 1.1.0b1 is
    # migrated before) is dropped; a recipe for a pour-over profile stores
    # ratio / temperature only as an override.
    recipes, active = parse_recipes(
        {"recipes": [{"id": "r1", "name": "V60", "profile": "u1", "ratio": None,
                      "temperature": 92.0, "params": {}}],
         "active": "builtin_one_and_done"}
    )
    assert active is None and recipes[0]["temperature"] == 92.0 and recipes[0]["ratio"] is None
    # An unusable temperature override is dropped, the recipe stays; a
    # method this version does not know is skipped.
    recipes, _ = parse_recipes(
        {"recipes": [{"id": "r1", "name": "V60", "profile": "u1", "ratio": None,
                      "temperature": 12.0, "params": {}},
                     {"id": "r2", "name": "A", "profile": "u1", "ratio": 1.0,
                      "method": "aeropress", "params": {}}]}
    )
    assert [r["name"] for r in recipes] == ["V60"] and "temperature" not in recipes[0]


# ------------------------------------------------------------ Home Assistant


async def _setup(hass, hass_storage, entry, store=None, profiles=None):
    """A station with the 1.0.2b2 recipe store (``store``: another one);
    ``profiles``: own pour-over profiles already stored."""
    if profiles is not None:
        _store(
            hass_storage, POUR_PROFILES_STORAGE_KEY.format(entry.entry_id),
            {"profiles": profiles},
        )
    store = copy.deepcopy(STORE_1_0_2B2) if store is None else store
    await _setup_live(hass, hass_storage, entry, recipes=store)
    return entry.runtime_data.autostop


def _own(autostop, name: str = "My V60", **changes: Any) -> dict[str, Any]:
    profile, _ = autostop.pourover_profiles.save({**GOOD, "name": name, **changes})
    return profile


def _pump_labels(autostop) -> list[str]:
    return autostop.throttle.profiles.library.labels


async def test_the_profile_select_lists_pump_then_pourover_profiles(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    profile = _eid(hass, "select", "pump_profile")
    pump = _pump_labels(autostop)
    assert _attrs(hass, profile)["options"] == [*pump, "One and Done", "Two and Done"]
    # An own profile goes after the built-in ones; the pump labels do not move.
    _own(autostop)
    await hass.async_block_till_done()
    assert _attrs(hass, profile)["options"] == [*pump, "One and Done", "Two and Done", "My V60"]
    # The recipe select lists recipes only: no built-in pour-over recipes any more.
    assert _attrs(hass, _eid(hass, "select", "recipe"))["options"] == [
        "none", "Morgen-Espresso", "Allongé El Pital"]
    # ``method``: espresso while a pump profile is chosen.
    assert _attrs(hass, profile)["method"] == "espresso"
    assert _attrs(hass, _eid(hass, "select", "recipe"))["method"] == "espresso"  # the chosen recipe's
    # Everything the select had besides stays.
    assert {"first_drop_deadline", "profile_revision", "auto_stop_target", "last_outcome"} <= set(
        _attrs(hass, profile))


async def test_choosing_a_pourover_profile_leaves_the_espresso_settings(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    profile = _eid(hass, "select", "pump_profile")
    recipe = _eid(hass, "select", "recipe")
    ratio = _eid(hass, "number", "target_ratio")
    shot_time = _eid(hass, "number", "target_shot_time")
    power = _eid(hass, "number", "standard_pump_power")
    dose = _eid(hass, "number", "dose")
    await _number(hass, shot_time, 33)
    before = {e: _state(hass, e) for e in (ratio, shot_time, power, dose)}
    assert _state(hass, profile) == "target_time" and before[ratio] == "2.8"
    throttle = autostop.throttle
    memory = copy.deepcopy(autostop.bean_states)
    await _select(hass, profile, "One and Done")
    assert _state(hass, profile) == "One and Done"
    assert _attrs(hass, profile)["method"] == "pourover"
    assert {e: _state(hass, e) for e in before} == before
    assert throttle.effective_target_time() == 33.0
    # The pump profile, the bean memory and the espresso recipe's choice stay;
    # the recipe shows modified in the profile (an espresso recipe was chosen).
    assert throttle.profiles.active.id == "target_time"
    assert autostop.bean_states == memory
    assert autostop.recipes.active_espresso is not None
    assert _attrs(hass, recipe)["modified_fields"][:1] == ["profile"]
    assert autostop.pourover_profiles.get("One and Done") is not None
    # The pour-over flow is engaged with the profile as it runs (no recipe).
    config = entry.runtime_data.pour_config()
    assert config["profile"] == "One and Done" and config["name"] is None
    assert entry.runtime_data.pour.engaged
    # Back to a pump profile: the pump profile is the brew profile again.
    await _select(hass, profile, "standard")
    assert _attrs(hass, profile)["method"] == "espresso"
    assert autostop.recipes.pour_profile_id is None
    assert not entry.runtime_data.pour.engaged
    # Unknown option: refused as any select does.
    with pytest.raises(Exception):  # noqa: B017, PT011
        await _select(hass, profile, "No such profile")


async def test_the_recipe_select_has_method_for_the_chosen_recipe(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    _own(autostop)
    recipe = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, profile, "My V60")
    resp = await _call(hass, "save_recipe", {"name": "Morning V60"})
    assert resp["created"] is True
    assert _attrs(hass, recipe)["method"] == "pourover"
    await _select(hass, recipe, "none")
    assert _attrs(hass, recipe)["method"] is None
    await _select(hass, recipe, "Morgen-Espresso")
    assert _attrs(hass, recipe)["method"] == "espresso"
    # Choosing the espresso recipe made its pump profile the brew profile.
    assert _attrs(hass, profile)["method"] == "espresso"


async def test_a_recipe_for_a_pourover_profile_is_saved_chosen_and_applied(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    mine = _own(autostop)
    select = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    # Bean, grind setting and dose by hand, then the pour-over profile: that
    # is the recipe (the same "save as new" as for espresso).
    await _select(hass, _eid(hass, "select", "bean"), "Pacandé El Pital")
    await _number(hass, _eid(hass, "number", "grind_setting"), 24)
    await _number(hass, _eid(hass, "number", "dose"), 15)
    await _select(hass, profile, "My V60")
    resp = await _call(hass, "save_recipe", {"name": "Morning V60"})
    assert resp["created"] is True and resp["name"] == "Morning V60"
    saved = recipes.find("Morning V60")
    assert saved["profile"] == mine["id"] and saved["bean"] == B_PITAL
    assert saved["grind"] == 24.0 and saved["dose"] == 15.0 and saved["params"] == {}
    # No value of its own: it follows the profile's standard.
    assert saved["ratio"] is None and "temperature" not in saved
    assert recipes.active_id == saved["id"] and recipes.modified_fields() == []
    assert recipes.method_of(saved) == "pourover" and recipes.active_espresso is None
    # Another bean, grind and dose by hand: modified, with the fields.
    await _select(hass, _eid(hass, "select", "bean"), "Pacandé Caicedonia")
    await _number(hass, _eid(hass, "number", "grind_setting"), 30)
    await _number(hass, _eid(hass, "number", "dose"), 17)
    assert _attrs(hass, select)["modified_fields"] == ["bean", "grind", "dose"]
    assert _attrs(hass, select)["modified"] is True
    # Another recipe, then this one again: bean, grind, dose and profile.
    await _select(hass, select, "Morgen-Espresso")
    assert _attrs(hass, profile)["method"] == "espresso"
    assert _state(hass, profile) == "target_time"
    ratio = _state(hass, _eid(hass, "number", "target_ratio"))
    memory = copy.deepcopy(autostop.bean_states)
    await _select(hass, select, "Morning V60")
    assert _state(hass, profile) == "My V60" and _attrs(hass, profile)["method"] == "pourover"
    assert autostop.bean_id == B_PITAL and recipes.grind == 24.0 and recipes.dose == 15.0
    assert _attrs(hass, select)["modified_fields"] == []
    # The espresso side is not touched: pump profile, global ratio, memory.
    assert autostop.throttle.profiles.active.id == "target_time"
    assert _state(hass, _eid(hass, "number", "target_ratio")) == ratio
    assert autostop.bean_states == memory
    # A recipe without grind and dose clears them, as for espresso.
    recipes.set_grind(None)
    recipes.set_dose(None)
    resp = await _call(hass, "save_recipe", {})  # overwrite the chosen one
    assert resp["created"] is False
    assert "grind" not in recipes.find("Morning V60") and "dose" not in recipes.find("Morning V60")
    await _number(hass, _eid(hass, "number", "grind_setting"), 12)
    assert _attrs(hass, select)["modified_fields"] == ["grind"]
    await _select(hass, select, "Morning V60")
    assert recipes.grind is None and recipes.dose is None


async def test_the_same_recipe_paths_for_both_kinds(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """D97: save, save as new, rename, delete, choose and discard are the
    espresso paths; a name is a name for either kind."""
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    select = _eid(hass, "select", "recipe")
    await _select(hass, _eid(hass, "select", "pump_profile"), "My V60")
    await _call(hass, "save_recipe", {"name": "V60 A"})
    # A name taken by an espresso recipe is refused, in any case.
    with pytest.raises(RecipeError) as err:
        recipes.save("morgen-espresso")
    assert err.value.key == "recipe_name_taken"
    with pytest.raises(RecipeError) as err:
        recipes.save("V60 A")
    assert err.value.key == "recipe_name_taken"
    # Rename and delete through the services.
    resp = await _call(hass, "rename_recipe", {"recipe": "V60 A", "name": "V60 B"})
    assert resp["name"] == "V60 B"
    assert _state(hass, select) == "V60 B"
    await _call(hass, "save_recipe", {"name": "V60 C"})
    assert recipes.active["name"] == "V60 C"
    await _call(hass, "delete_recipe", {"recipe": "V60 C"})
    assert recipes.active is None and recipes.pour_overrides == {}
    # The profile stays the brew profile (the settings stay as they are).
    assert recipes.pour_profile is not None
    assert [r["name"] for r in recipes.recipes] == ["Morgen-Espresso", "Allongé El Pital", "V60 B"]
    assert recipes.is_pour(recipes.find("V60 B"))
    assert not recipes.is_pour(recipes.find("Morgen-Espresso"))


async def test_set_param_ratio_and_temperature(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    select = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, profile, "My V60")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    assert recipes.pour_values() == {"ratio": 16.0, "temperature": 94.0}
    assert recipes.set_param("ratio", 15.5) == 15.5
    assert recipes.set_param("temperature", 91) == 91.0
    assert recipes.pour_values() == {"ratio": 15.5, "temperature": 91.0}
    assert _attrs(hass, select)["modified_fields"] == ["ratio", "temperature"]
    assert _attrs(hass, select)["modified"] is True
    # The profile and the global ratio are untouched.
    assert autostop.pourover_profiles.get("My V60")["ratio"] == 16.0
    assert _state(hass, _eid(hass, "number", "target_ratio")) == "2.8"
    # Back to the profile's value: not modified.
    recipes.set_param("ratio", 16)
    recipes.set_param("temperature", 94)
    assert recipes.modified_fields() == []
    for key, low, high in (("ratio", 10, 20), ("temperature", 70, 100)):
        assert recipes.set_param(key, low) == float(low)
        assert recipes.set_param(key, high) == float(high)
    # "Save" takes them over as the recipe's own values.
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 92)
    resp = await _call(hass, "save_recipe", {})
    assert resp["created"] is False
    # The ratio override has a key of its own: ``ratio`` stays espresso-only.
    assert recipes.active["pour_ratio"] == 15.0 and recipes.active["temperature"] == 92.0
    assert recipes.active["ratio"] is None
    assert recipes.pour_overrides == {} and recipes.modified_fields() == []
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 92.0}
    # The profile itself is unchanged.
    assert autostop.pourover_profiles.get("My V60")["temperature"] == 94.0
    # Choosing it again discards what was set by hand.
    recipes.set_param("ratio", 12)
    assert recipes.modified_fields() == ["ratio"]
    await _select(hass, select, "Morning V60")
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 92.0}
    assert recipes.modified_fields() == []
    # Setting the profile's own standard again does not store an override.
    recipes.set_param("ratio", 16)
    recipes.set_param("temperature", 94)
    await _call(hass, "save_recipe", {})
    assert recipes.active["ratio"] is None and "temperature" not in recipes.active
    assert "pour_ratio" not in recipes.active


async def test_set_param_rejections_change_nothing(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    profile = _eid(hass, "select", "pump_profile")

    def _fails(key: str, value: Any, code: str) -> RecipeError:
        before = (dict(recipes.pour_overrides), dict(recipes.overrides))
        with pytest.raises(RecipeError) as err:
            recipes.set_param(key, value)
        assert err.value.key == code, (key, value, err.value.key)
        assert (dict(recipes.pour_overrides), dict(recipes.overrides)) == before
        return err.value

    # An espresso recipe is chosen and a pump profile is the brew profile:
    # ratio / temperature are no values of it.
    assert recipes.active["name"] == "Morgen-Espresso"
    _fails("ratio", 15, "recipe_param_unknown")
    _fails("temperature", 90, "recipe_param_unknown")
    # A pour-over profile is chosen but the recipe is an espresso one: not for it.
    await _select(hass, profile, "My V60")
    _fails("ratio", 15, "recipe_param_profile")
    # No recipe.
    recipes.select(None)
    _fails("ratio", 15, "recipe_param_no_recipe")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    _fails("standard_pump_power", 50, "recipe_param_unknown")
    _fails("p_hold_power", 50, "recipe_param_unknown")
    for bad in ("abc", None, True, float("nan"), [1]):
        _fails("ratio", bad, "recipe_param_value")
    _fails("ratio", 9.5, "recipe_param_range")
    _fails("ratio", 20.5, "recipe_param_range")
    _fails("temperature", 69, "recipe_param_range")
    _fails("temperature", 101, "recipe_param_range")
    _fails("ratio", 15.3, "recipe_param_step")
    _fails("temperature", 93.5, "recipe_param_step")
    assert _fails("ratio", 9, "recipe_param_range").placeholders == {
        "param": "ratio", "min": "10", "max": "20"}
    # The recipe is for the pour-over profile, a pump profile is chosen: not for it.
    await _select(hass, profile, "standard")
    _fails("ratio", 15, "recipe_param_profile")
    # Another pour-over profile is chosen than the recipe's.
    _own(autostop, "Other")
    await _select(hass, profile, "Other")
    _fails("ratio", 15, "recipe_param_profile")


async def test_a_profile_change_drops_what_was_set_by_hand(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """D93: the new profile brings its standards; the recipe's own values
    belong to its profile and apply when that profile is chosen again."""
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    _own(autostop, "Wide", ratio=17.5, temperature=90.0)
    select = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, profile, "My V60")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 91)
    assert recipes.pour_overrides == {"ratio": 15.0, "temperature": 91.0}
    # Another pour-over profile by the select, the recipe stays chosen.
    await _select(hass, profile, "Wide")
    assert recipes.pour_overrides == {}
    assert recipes.pour_values() == {"ratio": 17.5, "temperature": 90.0}
    assert recipes.active["name"] == "Morning V60"
    assert _attrs(hass, select)["modified_fields"] == ["profile"]
    # A pump profile: the same, and nothing is left over.
    await _select(hass, profile, "My V60")
    recipes.set_param("ratio", 14)
    await _select(hass, profile, "standard")
    assert recipes.pour_overrides == {} and recipes.pour_values() == {}
    # Back to the recipe's profile: no stale value comes back.
    await _select(hass, profile, "My V60")
    assert recipes.pour_overrides == {} and recipes.modified_fields() == []
    # The recipe's own value for its profile applies again when that profile
    # is chosen again.
    recipes.set_param("ratio", 15)
    await _call(hass, "save_recipe", {})
    await _select(hass, profile, "Wide")
    assert recipes.pour_values()["ratio"] == 17.5
    await _select(hass, profile, "My V60")
    assert recipes.pour_values()["ratio"] == 15.0 and recipes.modified_fields() == []
    # An espresso recipe chosen leaves the pour-over profile: nothing kept.
    recipes.set_param("temperature", 88)
    await _select(hass, select, "Allongé El Pital")
    assert recipes.pour_overrides == {} and recipes.pour_profile_id is None
    assert _state(hass, profile) == "allonge"


async def test_editing_the_chosen_profile_drops_a_value_whose_standard_changed(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    mine = _own(autostop)
    await _select(hass, _eid(hass, "select", "pump_profile"), "My V60")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 91)
    # The temperature standard changes, the ratio's does not.
    autostop.pourover_profiles.save({**GOOD, "temperature": 95.0}, mine["id"])
    await hass.async_block_till_done()
    assert recipes.pour_overrides == {"ratio": 15.0}
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 95.0}
    assert recipes.modified_fields() == ["ratio"]
    # The flow config follows it.
    assert entry.runtime_data.pour_config()["temperature"] == 95.0
    # Deleting the profile is refused while the recipe uses it, and allowed
    # (back to the pump profile) once it is not used.
    with pytest.raises(PourProfileError) as err:
        autostop.pourover_profiles.delete("My V60")
    assert err.value.key == "pour_profile_in_use"
    assert err.value.placeholders["recipes"] == "Morning V60"
    recipes.delete("Morning V60")
    autostop.pourover_profiles.delete("My V60")
    await hass.async_block_till_done()
    assert recipes.pour_profile_id is None
    assert _attrs(hass, _eid(hass, "select", "pump_profile"))["method"] == "espresso"


async def test_users_of_names_every_recipe_and_the_editor_command_refuses(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    mine = _own(autostop)
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, profile, "My V60")
    for name in ("V60 one", "V60 two"):
        await _call(hass, "save_recipe", {"name": name})
    assert autostop.recipes.using_profile(mine["id"]) == ["V60 one", "V60 two"]
    ws = await hass_ws_client(hass)
    await ws.send_json({
        "id": 1, "type": f"{DOMAIN}/pourover_profile/delete", "entity_id": profile,
        "profile": mine["id"],
    })
    msg = await ws.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "pour_profile_in_use"
    assert msg["error"]["translation_placeholders"]["recipes"] == "V60 one, V60 two"
    assert autostop.pourover_profiles.get("My V60") is not None


async def test_names_and_ids_are_unique_across_both_profile_kinds(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    library = autostop.throttle.profiles.library
    own = _own(autostop, "Gentle V60")
    # A pump profile may not take a pour-over profile's name (built-in or own,
    # any case), whichever way it comes: label check, add, rename.
    for taken in ("One and Done", "two and done", "Gentle V60"):
        assert library.label_taken(taken) == "profile_exists"
        with pytest.raises(LibraryError) as err:
            library.add(parse_profile({**PUMP_DRAFT, "label": taken}))
        assert err.value.key == "profile_exists"
    library.add(parse_profile(PUMP_DRAFT))
    pump_id = library.get("Mine").id
    with pytest.raises(LibraryError):
        library.replace(pump_id, parse_profile({**PUMP_DRAFT, "label": "One and Done"}))
    # ... and the editor path says so with its own code.
    from custom_components.coffee_assistant import profile_editor as editor  # noqa: PLC0415

    profile, errors = editor.save(autostop, None, None, {**PUMP_DRAFT, "label": "Gentle V60"})
    assert profile is None and [e.as_dict()["code"] for e in errors] == ["taken"]
    # The other way round (T1): a pour-over profile cannot take a pump label.
    with pytest.raises(PourProfileError) as err:
        autostop.pourover_profiles.save({**GOOD, "name": "Mine"})
    assert err.value.key == "pour_profile_name_taken"
    # Ids: a pump profile whose label hashes to the id a renamed pour-over
    # profile still has gets another one.
    renamed = autostop.pourover_profiles.rename("Gentle V60", "Gentle V60 2")
    assert renamed["id"] == own["id"]
    library.add(parse_profile({**PUMP_DRAFT, "label": "Gentle V60"}))
    assert library.get("Gentle V60").id != own["id"]
    ids = [p.id for p in library.profiles] + [p["id"] for p in autostop.pourover_profiles.all]
    assert len(ids) == len(set(ids))


async def _setup_with_profiles(hass, hass_storage, entry, profiles):
    await _setup_live(
        hass, hass_storage, entry, recipes=copy.deepcopy(STORE_1_0_2B2), profiles=profiles
    )
    return entry.runtime_data.autostop


async def test_stored_name_clash_keeps_both_and_the_select_tells_them_apart(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """A pump profile stored with the name of a built-in pour-over profile
    (from before names were unique across both) is kept; the select lists the
    pour-over profile with " (pour-over)" and each option picks its own."""
    profiles = copy.deepcopy(FIXTURE["throttle_profiles"])
    profiles["user"] = [*profiles.get("user", []), parse_profile(
        {**PUMP_DRAFT, "label": "One and Done"}).to_json()]
    autostop = await _setup_with_profiles(hass, hass_storage, entry, profiles)
    library = autostop.throttle.profiles.library
    assert library.get("One and Done") is not None
    profile = _eid(hass, "select", "pump_profile")
    options = _attrs(hass, profile)["options"]
    assert options.count("One and Done") == 1
    assert options[-2:] == ["One and Done (pour-over)", "Two and Done"]
    assert len(options) == len({o.casefold() for o in options})
    await _select(hass, profile, "One and Done (pour-over)")
    assert autostop.recipes.pour_profile_id == "builtin_one_and_done"
    assert _state(hass, profile) == "One and Done (pour-over)"
    await _select(hass, profile, "One and Done")
    assert autostop.recipes.pour_profile_id is None
    assert library.active.label == "One and Done" and _state(hass, profile) == "One and Done"


async def test_the_store_of_1_0_2b2_loads_unchanged_and_espresso_is_as_it_was(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    assert recipes.recipes == STORE_1_0_2B2["recipes"]
    assert recipes.active_id == "01KRECIPE00000000000000011"
    assert recipes.grind == 21.5 and recipes.dose == 16.0
    assert recipes.active_espresso is recipes.active
    assert recipes.pour_profile_id is None
    assert _state(hass, _eid(hass, "select", "recipe")) == "Morgen-Espresso"
    assert _state(hass, _eid(hass, "select", "pump_profile")) == "target_time"
    recipes.set_grind(22.0)  # any change writes the store
    await _flush(hass, entry)
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]
    assert saved["recipes"] == STORE_1_0_2B2["recipes"]
    assert saved["active"] == STORE_1_0_2B2["active"]
    assert saved["pour_overrides"] == {} and saved["pour_profile"] is None
    # An espresso recipe is applied as ever.
    await _select(hass, _eid(hass, "select", "recipe"), "Allongé El Pital")
    assert _state(hass, _eid(hass, "select", "pump_profile")) == "allonge"
    assert _state(hass, _eid(hass, "number", "target_ratio")) == "4.8"
    # A stale ``pour_overrides`` next to no pour-over recipe is not read.
    await _flush(hass, entry)
    key = RECIPES_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key]["data"]["pour_overrides"] = {"ratio": 12.0}
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_overrides == {}


async def test_the_host_store_of_1_1_0b1_migrates(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """7 espresso recipes, ``active: builtin_one_and_done``, ``pour_overrides:
    {}``: the espresso recipes stay as they are, no recipe is chosen, the
    profile select shows the profile of the same id."""
    assert len(STORE_1_1_0B1["recipes"]) == 7
    autostop = await _setup(hass, hass_storage, entry, copy.deepcopy(STORE_1_1_0B1))
    recipes = autostop.recipes
    assert recipes.recipes == STORE_1_1_0B1["recipes"]
    assert recipes.active_id is None and recipes.active is None
    assert recipes.pour_profile_id == "builtin_one_and_done"
    # As the host store has it: no grind setting, a dose of 17 g, and
    # recipes without a dose.
    assert recipes.pour_overrides == {} and recipes.grind is None and recipes.dose == 17.0
    assert all("dose" not in r for r in STORE_1_1_0B1["recipes"])
    profile = _eid(hass, "select", "pump_profile")
    assert _state(hass, profile) == "One and Done"
    assert _attrs(hass, profile)["method"] == "pourover"
    assert _state(hass, _eid(hass, "select", "recipe")) == "none"
    assert len(_attrs(hass, _eid(hass, "select", "recipe"))["options"]) == 8  # none + 7
    # The pour-over flow runs the profile as the built-in recipe did.
    station = entry.runtime_data
    assert station.pour.engaged
    config = station.pour_config()
    assert config["profile_id"] == "builtin_one_and_done" and config["name"] is None
    # No pour-over profile of its own was made.
    assert autostop.pourover_profiles.user == []
    # Written once in the new format; the espresso recipes byte for byte.
    await _flush(hass, entry)
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]
    assert saved["recipes"] == STORE_1_1_0B1["recipes"]
    assert saved["active"] is None and saved["pour_profile"] == "builtin_one_and_done"
    assert saved["pour_overrides"] == {} and saved["overrides"] == {}
    assert saved["grind"] is None and saved["dose"] == 17.0
    assert all("method" not in r for r in saved["recipes"])
    # A restart keeps the choice.
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_profile_id == "builtin_one_and_done"
    assert _state(hass, profile) == "One and Done"
    # The second built-in migrates the same way; ``pour_overrides`` needed a
    # recipe and is dropped.
    store = copy.deepcopy(STORE_1_1_0B1)
    store["active"] = "builtin_two_and_done"
    store["pour_overrides"] = {"ratio": 14.0}
    _store(hass_storage, RECIPES_STORAGE_KEY.format(entry.entry_id), store)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    autostop = entry.runtime_data.autostop
    assert autostop.recipes.pour_profile_id == "builtin_two_and_done"
    assert autostop.recipes.pour_overrides == {} and autostop.recipes.active is None
    assert _state(hass, profile) == "Two and Done"


async def test_own_pourover_recipes_of_1_1_0b1_become_profile_and_recipe(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    old_recipe = {
        "id": "01KPOUR0000000000000000001", "name": "My V60", "method": "pourover",
        "bean": B_PITAL, "grind": 24.0, "dose": 20.0, "ratio": 16.0, "temperature": 94.0,
        "time_min": 150.0, "time_max": 180.0,
        "pours": [
            {"start": 0.0, "target": 60.0, "flow_min": 4.0, "flow_max": 8.0},
            {"start": 40.0, "target": 150.0},
            {"start": 80.0},
        ],
    }
    clash = {**old_recipe, "id": "01KPOUR0000000000000000002", "name": "Two and Done"}
    bad = {**old_recipe, "id": "01KPOUR0000000000000000003", "name": "Bad",
           "pours": [{"start": 0.0, "target": 400.0}, {"start": 9.0}]}
    store = copy.deepcopy(STORE_1_1_0B1)
    store["recipes"] = [*store["recipes"], old_recipe, clash, bad]
    store["active"] = old_recipe["id"]
    store["pour_overrides"] = {"ratio": 15.0}
    autostop = await _setup(hass, hass_storage, entry, store)
    recipes = autostop.recipes
    assert [r["name"] for r in recipes.recipes] == [
        *(r["name"] for r in STORE_1_1_0B1["recipes"]), "My V60", "Two and Done"]
    assert recipes.recipes[:7] == STORE_1_1_0B1["recipes"]
    mine = recipes.find("My V60")
    profile = autostop.pourover_profiles.get("My V60")
    assert mine["id"] == old_recipe["id"] and mine["profile"] == profile["id"]
    assert mine["bean"] == B_PITAL and mine["grind"] == 24.0 and mine["dose"] == 20.0
    assert mine["ratio"] is None and "method" not in mine
    assert (profile["ratio"], profile["temperature"]) == (16.0, 94.0)
    assert [p["share"] for p in profile["pours"]] == [0.1875, 0.46875, 1.0]
    # A name a profile has already: the profile is called "Two and Done (profile)".
    other = recipes.find("Two and Done")
    assert autostop.pourover_profiles.get(other["profile"])["name"] == "Two and Done (profile)"
    # The one that is no profile is dropped.
    assert recipes.find("Bad") is None
    # The chosen own recipe stays chosen with its profile and its hand value.
    assert recipes.active_id == old_recipe["id"] and recipes.pour_profile_id == profile["id"]
    assert recipes.pour_overrides == {"ratio": 15.0}
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 94.0}
    assert _state(hass, _eid(hass, "select", "pump_profile")) == "My V60"
    await _restart(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.active["name"] == "My V60" and recipes.pour_overrides == {"ratio": 15.0}
    assert [r["name"] for r in recipes.recipes][-2:] == ["My V60", "Two and Done"]
    assert len(entry.runtime_data.autostop.pourover_profiles.user) == 2  # not made again


async def test_restart_keeps_profile_recipe_and_values(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    mine = _own(autostop)
    select = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, _eid(hass, "select", "bean"), "Pacandé El Pital")
    await _number(hass, _eid(hass, "number", "grind_setting"), 24)
    await _number(hass, _eid(hass, "number", "dose"), 15)
    await _select(hass, profile, "My V60")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 90)
    await _restart(hass, entry)
    autostop = entry.runtime_data.autostop
    recipes = autostop.recipes
    assert _state(hass, select) == "Morning V60" and _state(hass, profile) == "My V60"
    assert _attrs(hass, profile)["method"] == "pourover"
    assert recipes.active["profile"] == mine["id"]
    assert recipes.pour_overrides == {"ratio": 15.0, "temperature": 90.0}
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 90.0}
    assert _attrs(hass, select)["modified_fields"] == ["ratio", "temperature"]
    assert recipes.recipes[:2] == STORE_1_0_2B2["recipes"]  # the espresso ones as they were
    # Only the pour-over profile choice, no recipe: kept as well.
    recipes.select(None)
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_profile_id == mine["id"]
    # An override of a stale/invalid value is dropped, not applied.
    entry.runtime_data.autostop.recipes.select("Morning V60")
    await _flush(hass, entry)
    hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]["pour_overrides"] = {
        "ratio": 99, "temperature": "hot"}
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_overrides == {}
    # A pour-over profile that is gone: the pump profile is the brew profile.
    await _flush(hass, entry)
    hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]["pour_profile"] = "u_gone"
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_profile_id is None


async def test_websocket_list_carries_the_profiles_and_the_method(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    mine = _own(autostop)
    select = _eid(hass, "select", "recipe")
    ws = await hass_ws_client(hass)

    async def _send(i: int, payload: dict[str, Any]) -> dict[str, Any]:
        await ws.send_json({"id": i, "entity_id": select, **payload})
        return await ws.receive_json()

    msg = await _send(1, {"type": f"{DOMAIN}/recipes"})
    assert msg["success"], msg
    result = msg["result"]
    assert result["method"] == "espresso" and result["pourover_running"] is None
    by_name = {r["name"]: r for r in result["recipes"]}
    assert set(by_name) == {"Morgen-Espresso", "Allongé El Pital"}
    espresso = by_name["Morgen-Espresso"]
    assert espresso["method"] == "espresso" and "pourover" not in espresso
    assert espresso["dose"] == 16.0 and espresso["profile"] == "target_time"
    assert "builtin" not in espresso
    assert [p["name"] for p in result["pourover_profiles"]] == [
        "One and Done", "Two and Done", "My V60"]
    assert [p["builtin"] for p in result["pourover_profiles"]] == [True, True, False]
    assert result["pourover_profiles"][0]["pours"][2] == {
        "start": 60.0, "share": 1.0, "flow_min": 9.0, "flow_max": 10.0}
    assert result["pourover_limits"]["ratio"] == {"min": 10.0, "max": 20.0, "step": 0.5}
    assert result["pourover_limits"]["pours"] == {"min": 1, "max": 10}
    assert [b["name"] for b in result["beans"]] == list(
        hass.states.get(_eid(hass, "select", "bean")).attributes["options"])
    assert set(result) >= {"entry_id", "recipes", "active", "pourover_running",
                           "pourover_limits", "modified_fields", "current"}
    # Choose the profile and make a recipe: current, entries and running values.
    await _select(hass, _eid(hass, "select", "pump_profile"), "My V60")
    await _call(hass, "save_recipe", {"name": "Morning V60"})
    autostop.recipes.set_param("ratio", 15)
    msg = await _send(2, {"type": f"{DOMAIN}/recipes"})
    result = msg["result"]
    assert result["method"] == "pourover"
    assert result["pourover_running"] == {"ratio": 15.0, "temperature": 94.0}
    assert result["modified_fields"] == ["ratio"]
    current = result["current"]
    assert current["method"] == "pourover" and current["profile"] == mine["id"]
    assert current["profile_label"] == "My V60" and current["profile_name"] == "My V60"
    assert current["ratio"] == 15.0 and current["temperature"] == 94.0 and current["params"] == {}
    entry_ = {r["name"]: r for r in result["recipes"]}["Morning V60"]
    assert entry_["method"] == "pourover" and entry_["profile"] == mine["id"]
    assert entry_["ratio"] is None and entry_["temperature"] is None
    assert entry_["pourover"] == {"ratio": 16.0, "temperature": 94.0}
    # set_param over the existing command: ratio and temperature.
    msg = await _send(3, {"type": f"{DOMAIN}/recipe/set_param", "key": "temperature", "value": 88})
    assert msg["success"] and msg["result"]["value"] == 88.0
    assert msg["result"]["modified_fields"] == ["ratio", "temperature"]
    msg = await _send(4, {"type": f"{DOMAIN}/recipe/set_param", "key": "ratio", "value": 15.3})
    assert msg["error"]["code"] == "recipe_param_step"
    assert msg["error"]["translation_placeholders"] == {"param": "ratio", "step": "0.5"}
    # The 1.1.0b1 command is gone.
    msg = await _send(5, {"type": f"{DOMAIN}/recipe/save_pourover", "name": "x"})
    assert not msg["success"] and msg["error"]["code"] == "unknown_command"


async def test_error_texts_exist_in_all_translations() -> None:
    root = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
    keys = {"recipe_param_step", "recipe_profile_unknown"}
    gone = {
        "recipe_builtin", "recipe_not_pourover", "recipe_bean_unknown", "recipe_param_targets",
        "recipe_pour_number", "recipe_pour_range", "recipe_pour_count", "recipe_pour_flow",
        "recipe_pour_first_start", "recipe_pour_start_order", "recipe_pour_target_missing",
        "recipe_pour_target_last", "recipe_pour_target_order", "recipe_pour_target_total",
        "recipe_pour_window", "recipe_pour_unknown_field",
    }
    for path in ("strings.json", "translations/en.json", "translations/de.json"):
        exceptions = json.loads((root / path).read_text())["exceptions"]
        assert keys <= set(exceptions), (path, keys - set(exceptions))
        assert not gone & set(exceptions), (path, gone & set(exceptions))
        for key in keys:
            assert exceptions[key]["message"], (path, key)
