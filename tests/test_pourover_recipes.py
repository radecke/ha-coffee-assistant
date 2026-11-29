"""Pour-over recipes (1.1.0, decision 0061): the recipe method, the
validation (each rejection on its own), the read-only built-in recipes,
choosing one (the espresso settings stay), ``set_param`` ratio and
temperature, the editor websocket command, and the restart.

Stores: the real format of 1.0.2b2 (``fixtures/recipes_store_1.0.2b2.json``,
the shape ``RecipeManager._data_to_save`` wrote) must load unchanged.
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
)

from custom_components.coffee_assistant.const import DOMAIN, RECIPES_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.pourover_recipes import (  # noqa: E402
    BUILTIN_RECIPES,
    PourError,
    validate_pourover,
    validate_value,
)
from custom_components.coffee_assistant.recipes import (  # noqa: E402
    RecipeError,
    parse_recipes,
)

STORE_1_0_2B2 = json.loads(
    (Path(__file__).parent / "fixtures" / "recipes_store_1.0.2b2.json").read_text()
)
STORE_1_0_2B2.pop("_source")
B_PITAL, B_CAICEDONIA, _ = (b["id"] for b in FIXTURE["options"]["beans"])

GOOD: dict[str, Any] = {
    "name": "My V60",
    "dose": 20.0, "ratio": 16.0, "temperature": 94.0,
    "time_min": 150.0, "time_max": 180.0,
    "pours": [
        {"start": 0, "target": 60, "flow_min": 4, "flow_max": 8},
        {"start": 40, "target": 150},
        {"start": 80},
    ],
}


def _good(**changes: Any) -> dict[str, Any]:
    return {**copy.deepcopy(GOOD), **changes}


def _pours(*pours: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return _good(pours=list(pours), **changes)


# ------------------------------------------------------------ pure


def test_builtin_recipes_have_exactly_the_specified_values() -> None:
    one, two = BUILTIN_RECIPES
    assert (one["name"], one["method"], one["dose"], one["ratio"], one["temperature"]) == (
        "One and Done", "pourover", 15.0, 15.0, 93.0)
    assert (one["time_min"], one["time_max"]) == (120.0, 150.0)
    assert one["pours"] == [
        {"start": 0.0, "target": 45.0, "flow_min": 5.0, "flow_max": 10.0},
        {"start": 30.0, "target": 90.0, "flow_min": 5.0, "flow_max": 10.0},
        {"start": 60.0, "flow_min": 9.0, "flow_max": 10.0},
    ]
    assert (two["name"], two["dose"], two["ratio"], two["temperature"]) == (
        "Two and Done", 30.0, 15.0, 87.0)
    assert (two["time_min"], two["time_max"]) == (120.0, 130.0)
    assert two["pours"] == [
        {"start": 0.0, "target": 90.0, "flow_min": 4.0, "flow_max": 6.0},
        {"start": 20.0, "target": 155.0},
        {"start": 40.0, "target": 205.0},
        {"start": 60.0},
    ]
    # The ids are not ulids: no stored recipe can collide with them.
    assert {r["id"] for r in BUILTIN_RECIPES} == {"builtin_one_and_done", "builtin_two_and_done"}


def test_valid_recipe_is_rounded_and_complete() -> None:
    valid = validate_pourover({**GOOD, "bean": B_PITAL, "grind": 24.3, "ratio": 15.456})
    assert valid["ratio"] == 15.46 and valid["bean"] == B_PITAL and valid["grind"] == 24.3
    assert valid["pours"][0] == {"start": 0.0, "target": 60.0, "flow_min": 4.0, "flow_max": 8.0}
    assert valid["pours"][2] == {"start": 80.0}
    # One pour is a recipe too (no target: dose x ratio).
    assert validate_pourover(_pours({"start": 0}))["pours"] == [{"start": 0.0}]
    # Ten pours are fine.
    ten = [{"start": 10 * i, "target": 10 * (i + 1)} for i in range(9)] + [{"start": 90}]
    assert len(validate_pourover(_pours(*ten))["pours"]) == 10


REJECTIONS = [
    # (changes, error key)
    (_pours(), "recipe_pour_count"),  # 0 pours
    (_good(pours=None), "recipe_pour_count"),
    (_good(pours="x"), "recipe_pour_count"),
    (_pours(*[{"start": i} if i == 10 else {"start": i, "target": i + 1} for i in range(11)]),
     "recipe_pour_count"),  # 11 pours
    (_pours({"start": 5, "target": 50}, {"start": 30}), "recipe_pour_first_start"),
    (_pours({"start": 0, "target": 50}, {"start": 30, "target": 90}, {"start": 30}),
     "recipe_pour_start_order"),  # equal
    (_pours({"start": 0, "target": 50}, {"start": 30, "target": 90}, {"start": 20}),
     "recipe_pour_start_order"),  # falling
    (_pours({"start": 0}, {"start": 30}), "recipe_pour_target_missing"),
    (_pours({"start": 0, "target": 50}, {"start": 30, "target": 90}),
     "recipe_pour_target_last"),
    (_pours({"start": 0, "target": 90}, {"start": 30, "target": 90}, {"start": 60}),
     "recipe_pour_target_order"),  # equal
    (_pours({"start": 0, "target": 90}, {"start": 30, "target": 60}, {"start": 60}),
     "recipe_pour_target_order"),  # falling
    (_pours({"start": 0, "target": 0}, {"start": 30}), "recipe_pour_target_order"),
    (_pours({"start": 0, "target": 320}, {"start": 30}), "recipe_pour_target_total"),  # = 20 x 16
    (_pours({"start": 0, "target": 400}, {"start": 30}), "recipe_pour_target_total"),
    (_pours({"start": 0, "target": 50, "flow_min": 8, "flow_max": 4}, {"start": 30}),
     "recipe_pour_flow"),
    (_pours({"start": 0, "target": 50, "flow_min": 5, "flow_max": 5}, {"start": 30}),
     "recipe_pour_flow"),
    (_pours({"start": 0, "target": 50, "flow_min": 0, "flow_max": 5}, {"start": 30}),
     "recipe_pour_flow"),
    (_pours({"start": 0, "target": 50, "flow_max": 51}, {"start": 30}), "recipe_pour_flow"),
    (_pours({"start": 0, "target": 50, "bogus": 1}, {"start": 30}), "recipe_pour_unknown_field"),
    (_pours({"start": 0, "target": "x"}, {"start": 30}), "recipe_pour_number"),
    (_pours({"start": "0", "target": 50}, {"start": 30}), "recipe_pour_number"),
    (_pours({"start": 0, "target": 50, "flow_min": True}, {"start": 30}), "recipe_pour_number"),
    (_pours({"start": 0, "target": 50}, 5), "recipe_pour_number"),
    (_pours({"start": 0, "target": 50}, {"start": 3000}), "recipe_pour_range"),
    (_good(ratio=9.5), "recipe_pour_range"),
    (_good(ratio=20.5), "recipe_pour_range"),
    (_good(ratio="15"), "recipe_pour_number"),
    (_good(ratio=float("nan")), "recipe_pour_number"),
    (_good(ratio=None), "recipe_pour_number"),
    (_good(temperature=69), "recipe_pour_range"),
    (_good(temperature=101), "recipe_pour_range"),
    (_good(temperature=True), "recipe_pour_number"),
    (_good(dose=4), "recipe_pour_range"),
    (_good(dose=101), "recipe_pour_range"),
    (_good(dose=0), "recipe_pour_range"),
    (_good(time_min=5), "recipe_pour_range"),
    (_good(time_max=1801), "recipe_pour_range"),
    (_good(time_min=180, time_max=150), "recipe_pour_window"),
    (_good(time_min=150, time_max=150), "recipe_pour_window"),
    (_good(grind="coarse"), "recipe_pour_number"),
]


@pytest.mark.parametrize(("data", "key"), REJECTIONS)
def test_validation_rejects_each_violation(data: dict[str, Any], key: str) -> None:
    with pytest.raises(PourError) as err:
        validate_pourover(data)
    assert err.value.key == key


def test_rejection_placeholders() -> None:
    with pytest.raises(PourError) as err:
        validate_pourover(_good(ratio=9))
    assert err.value.placeholders == {"field": "ratio", "min": "10", "max": "20"}
    with pytest.raises(PourError) as err:
        validate_pourover(_pours({"start": 0, "target": 400}, {"start": 30}))
    assert err.value.placeholders == {"n": "1", "total": "320"}


def test_validate_value_ranges_and_steps() -> None:
    for value in (10, 10.5, 15, 19.5, 20):
        assert validate_value("ratio", value) == float(value)
    for value in (70, 71, 93, 100):
        assert validate_value("temperature", value) == float(value)
    for key, value, code in (
        ("ratio", 9.5, "recipe_pour_range"), ("ratio", 20.5, "recipe_pour_range"),
        ("ratio", 15.3, "recipe_pour_step"), ("ratio", 15.25, "recipe_pour_step"),
        ("temperature", 69, "recipe_pour_range"), ("temperature", 100.5, "recipe_pour_range"),
        ("temperature", 93.5, "recipe_pour_step"),
        ("ratio", "15", "recipe_pour_number"), ("temperature", None, "recipe_pour_number"),
        ("ratio", True, "recipe_pour_number"), ("temperature", float("inf"), "recipe_pour_number"),
    ):
        with pytest.raises(PourError) as err:
            validate_value(key, value)
        assert err.value.key == code, (key, value)


def test_parse_old_and_new_stores() -> None:
    recipes, active = parse_recipes(STORE_1_0_2B2)
    assert [r["name"] for r in recipes] == ["Morgen-Espresso", "Allongé El Pital"]
    assert "method" not in recipes[0]  # unchanged: a missing method is espresso
    assert active == "01KRECIPE00000000000000011"
    # A stored pour-over recipe, and one that no longer validates (skipped),
    # and a method this version does not know (skipped); the active one may
    # be a built-in.
    good = {"id": "01KPOUR0000000000000000001", "method": "pourover",
            **validate_pourover(GOOD), "name": "My V60"}
    bad = {**good, "id": "01KPOUR0000000000000000002", "name": "Bad", "ratio": 99}
    future = {**good, "id": "01KPOUR0000000000000000003", "name": "Fut", "method": "aeropress"}
    recipes, active = parse_recipes(
        {"recipes": [good, bad, future], "active": "builtin_one_and_done"}
    )
    assert [r["name"] for r in recipes] == ["My V60"]
    assert recipes[0]["method"] == "pourover" and recipes[0]["pours"][2] == {"start": 80.0}
    assert active == "builtin_one_and_done"
    assert parse_recipes({"recipes": [], "active": "builtin_gone"})[1] is None


# ------------------------------------------------------------ Home Assistant


async def _setup_old(hass, hass_storage, entry, **extra: Any):
    store = {**copy.deepcopy(STORE_1_0_2B2), **extra}
    await _setup_live(hass, hass_storage, entry, recipes=store)
    return entry.runtime_data.autostop


async def test_old_store_loads_unchanged_and_saves_without_new_keys_changed(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    assert [r["name"] for r in recipes.recipes] == ["Morgen-Espresso", "Allongé El Pital"]
    assert recipes.recipes == STORE_1_0_2B2["recipes"]
    assert recipes.active_id == "01KRECIPE00000000000000011"
    assert recipes.grind == 21.5 and recipes.dose == 16.0
    assert recipes.active_espresso is recipes.active
    assert _state(hass, _eid(hass, "select", "recipe")) == "Morgen-Espresso"
    # Written again: the espresso recipes are as they were (no "method").
    recipes.set_grind(22.0)  # any change writes the store
    await _flush(hass, entry)
    saved = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]
    assert saved["recipes"] == STORE_1_0_2B2["recipes"]
    assert saved["active"] == STORE_1_0_2B2["active"]
    assert saved["pour_overrides"] == {}


async def test_choosing_a_pourover_recipe_leaves_the_espresso_settings(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipe = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    ratio = _eid(hass, "number", "target_ratio")
    shot_time = _eid(hass, "number", "target_shot_time")
    power = _eid(hass, "number", "standard_pump_power")
    dose = _eid(hass, "number", "dose")
    await _number(hass, shot_time, 33)  # live value with the espresso recipe
    before = {
        e: _state(hass, e) for e in (profile, ratio, shot_time, power, dose)
    }
    assert before[profile] == "target_time" and before[ratio] == "2.8"
    throttle = autostop.throttle
    memory = copy.deepcopy(autostop.bean_states)
    await _select(hass, recipe, "One and Done")
    assert _state(hass, recipe) == "One and Done"
    assert {e: _state(hass, e) for e in before} == before
    assert throttle.effective_target_time() == 33.0
    assert autostop.recipes.active_espresso is None
    # No bean memory written, the profile is as it was.
    assert autostop.bean_states == memory
    assert throttle.profiles.active.id == "target_time"
    # A recipe without a grind setting: not set (as for espresso).
    assert autostop.recipes.grind is None
    assert _attrs(hass, recipe)["modified"] is False
    assert _attrs(hass, recipe)["options"] == [
        "none", "One and Done", "Two and Done", "Morgen-Espresso", "Allongé El Pital",
    ]
    # The target ratio set by hand is the espresso one (a bean's memory),
    # not a live value of the pour-over recipe.
    await _number(hass, ratio, 2.5)
    assert autostop.recipes.modified_fields() == []
    # Back to an espresso recipe: applies as ever.
    await _select(hass, recipe, "Allongé El Pital")
    assert _state(hass, profile) == "allonge" and _state(hass, ratio) == "4.8"
    assert autostop.recipes.pour_overrides == {}


async def test_pourover_recipe_applies_its_bean_but_not_the_beans_profile_or_ratio(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    await _setup_pourover(hass, entry, B_PITAL, grind=24.0)
    recipe = _eid(hass, "select", "recipe")
    profile = _eid(hass, "select", "pump_profile")
    ratio = _eid(hass, "number", "target_ratio")
    await _select(hass, recipe, "My V60")
    assert autostop.bean_id == B_PITAL
    assert _state(hass, _eid(hass, "select", "bean")) == "Pacandé El Pital"
    assert _state(hass, profile) == "target_time"  # not the bean's profile
    assert _state(hass, ratio) == "2.8"
    assert recipes.grind == 24.0
    assert _attrs(hass, recipe)["modified"] is False
    # Bean and grind by hand: modified, with the fields.
    await _select(hass, _eid(hass, "select", "bean"), "Pacandé Caicedonia")
    await _number(hass, _eid(hass, "number", "grind_setting"), 30)
    assert _attrs(hass, recipe)["modified_fields"] == ["bean", "grind"]
    # Choosing it again discards them.
    await _select(hass, recipe, "My V60")
    assert _attrs(hass, recipe)["modified_fields"] == []
    assert autostop.bean_id == B_PITAL


async def _setup_pourover(hass, entry, bean: str | None, grind: float | None = None):
    """A stored recipe "My V60" made through the editor command."""
    recipes = entry.runtime_data.autostop.recipes
    data = {**GOOD, "bean": bean}
    if grind is not None:
        data["grind"] = grind
    recipe, created = recipes.save_pourover(data)
    assert created
    await hass.async_block_till_done()
    return recipe


async def test_set_param_ratio_and_temperature(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    await _setup_pourover(hass, entry, None)
    select = _eid(hass, "select", "recipe")
    await _select(hass, select, "My V60")
    assert recipes.pour_values() == {"ratio": 16.0, "temperature": 94.0}
    assert recipes.set_param("ratio", 15.5) == 15.5
    assert recipes.set_param("temperature", 91) == 91.0
    assert recipes.pour_values() == {"ratio": 15.5, "temperature": 91.0}
    assert _attrs(hass, select)["modified_fields"] == ["ratio", "temperature"]
    assert _attrs(hass, select)["modified"] is True
    # The definition is untouched; the global ratio too.
    assert recipes.active["ratio"] == 16.0
    assert _state(hass, _eid(hass, "number", "target_ratio")) == "2.8"
    # Back to the recipe's value: not modified.
    recipes.set_param("ratio", 16)
    recipes.set_param("temperature", 94)
    assert recipes.modified_fields() == []
    # Boundaries.
    for key, low, high in (("ratio", 10, 20), ("temperature", 70, 100)):
        assert recipes.set_param(key, low) == float(low)
        assert recipes.set_param(key, high) == float(high)
    # "Save" takes the values over, and the recipe is not modified.
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 92)
    resp = await _call(hass, "save_recipe", {})
    assert resp["created"] is False and resp["name"] == "My V60"
    assert recipes.active["ratio"] == 15.0 and recipes.active["temperature"] == 92.0
    assert recipes.active["pours"] == validate_pourover(GOOD)["pours"]
    assert recipes.pour_overrides == {} and recipes.modified_fields() == []
    # Choosing it again discards what was set by hand.
    recipes.set_param("ratio", 12)
    assert recipes.modified_fields() == ["ratio"]
    await _select(hass, select, "My V60")
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 92.0}
    assert recipes.modified_fields() == []


async def test_set_param_rejections_change_nothing(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    await _setup_pourover(hass, entry, None)

    def _fails(key: str, value: Any, code: str) -> None:
        before = (dict(recipes.pour_overrides), dict(recipes.overrides))
        with pytest.raises(RecipeError) as err:
            recipes.set_param(key, value)
        assert err.value.key == code, (key, value, err.value.key)
        assert (dict(recipes.pour_overrides), dict(recipes.overrides)) == before

    # The espresso recipe is chosen: ratio / temperature are no values of it.
    assert recipes.active["name"] == "Morgen-Espresso"
    _fails("ratio", 15, "recipe_param_unknown")
    _fails("temperature", 90, "recipe_param_unknown")
    # No recipe.
    recipes.select(None)
    _fails("ratio", 15, "recipe_param_no_recipe")
    recipes.select("My V60")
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
    with pytest.raises(RecipeError) as err:
        recipes.set_param("ratio", 9)
    assert err.value.placeholders == {"param": "ratio", "min": "10", "max": "20"}
    # A ratio under which an intermediate target would reach dose x ratio.
    recipe, _ = recipes.save_pourover(
        {"name": "Tight", "dose": 20, "ratio": 16, "temperature": 94,
         "time_min": 150, "time_max": 180,
         "pours": [{"start": 0, "target": 190}, {"start": 40}]}
    )
    recipes.select("Tight")
    _fails("ratio", 9.5, "recipe_param_range")
    assert recipes.set_param("ratio", 10) == 10.0  # 200 g > 190 g: fits
    recipe, _ = recipes.save_pourover(
        {"name": "Tighter", "dose": 20, "ratio": 16, "temperature": 94,
         "time_min": 150, "time_max": 180,
         "pours": [{"start": 0, "target": 250}, {"start": 40}]}
    )
    recipes.select("Tighter")
    _fails("ratio", 12, "recipe_param_targets")  # 240 g <= 250 g
    assert recipes.set_param("ratio", 13) == 13.0  # 260 g


async def test_builtin_recipes_are_read_only_and_copyable(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    stored = copy.deepcopy(recipes.recipes)

    def _refused(call: Any) -> None:
        with pytest.raises(RecipeError) as err:
            call()
        assert err.value.key == "recipe_builtin"
        assert err.value.placeholders["recipe"] in ("One and Done", "Two and Done")
        assert recipes.recipes == stored

    _refused(lambda: recipes.rename("One and Done", "Mine"))
    _refused(lambda: recipes.rename("builtin_two_and_done", "Mine"))
    _refused(lambda: recipes.delete("One and Done"))
    _refused(lambda: recipes.delete("builtin_two_and_done"))
    _refused(lambda: recipes.save_pourover({**GOOD}, "builtin_one_and_done"))
    recipes.select("One and Done")
    _refused(lambda: recipes.save())  # overwrite
    # The built-in is still the same.
    assert recipes.find("One and Done")["pours"] == BUILTIN_RECIPES[0]["pours"]
    # A name that is a built-in's is taken (any case), also by "save as new".
    for name in ("One and Done", "two and done"):
        with pytest.raises(RecipeError) as err:
            recipes.save(name)
        assert err.value.key == "recipe_name_taken"
        with pytest.raises(RecipeError) as err:
            recipes.save_pourover({**GOOD, "name": name})
        assert err.value.key == "recipe_name_taken"
    # Service errors are translated ones (the same keys).
    with pytest.raises(Exception) as err:
        await _call(hass, "delete_recipe", {"recipe": "One and Done"})
    assert "built-in" in str(err.value)
    # Save as new copies it (with the settings as they are now), chosen.
    recipes.set_param("ratio", 14.5)
    resp = await _call(hass, "save_recipe", {"name": "My One"})
    assert resp["created"] is True
    mine = recipes.find("My One")
    assert mine["method"] == "pourover" and mine["ratio"] == 14.5
    assert mine["pours"] == BUILTIN_RECIPES[0]["pours"] and mine["dose"] == 15.0
    assert mine["id"] not in {r["id"] for r in BUILTIN_RECIPES}
    assert recipes.active_id == mine["id"] and recipes.modified_fields() == []
    # The copy can be changed, renamed and deleted; the built-in stays.
    mine = recipes.rename("My One", "My One 2")
    recipes.save_pourover({"name": "My One 3", "ratio": 15.0, **{
        k: mine[k] for k in ("dose", "temperature", "time_min", "time_max", "pours")}}, mine["id"])
    assert recipes.find("My One 3")["ratio"] == 15.0
    recipes.delete("My One 3")
    assert recipes.active is None and recipes.pour_overrides == {}
    assert BUILTIN_RECIPES[0]["ratio"] == 15.0 and recipes.find("One and Done")["ratio"] == 15.0


async def test_editor_refusals_and_rules(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes

    def _fails(fields: dict[str, Any], code: str, recipe_id: str | None = None) -> None:
        stored = copy.deepcopy(recipes.recipes)
        with pytest.raises(RecipeError) as err:
            recipes.save_pourover(fields, recipe_id)
        assert err.value.key == code, err.value.key
        assert recipes.recipes == stored

    _fails({**GOOD, "name": ""}, "recipe_name_empty")
    _fails({**GOOD, "name": "x" * 61}, "recipe_name_too_long")
    _fails({**GOOD, "name": "none"}, "recipe_name_reserved")
    _fails({**GOOD, "name": "Morgen-Espresso"}, "recipe_name_taken")
    _fails({**GOOD, "bean": "01KNOSUCHBEAN"}, "recipe_bean_unknown")
    _fails({**GOOD, "ratio": 25}, "recipe_pour_range")
    _fails(GOOD, "recipe_unknown", "nope")
    _fails(GOOD, "recipe_not_pourover", "01KRECIPE00000000000000011")
    # Create (not chosen), change (name kept), name taken by another.
    recipe, created = recipes.save_pourover(GOOD)
    assert created and recipes.active_id == "01KRECIPE00000000000000011"
    changed, created = recipes.save_pourover({**GOOD, "ratio": 17, "name": None}, recipe["id"])
    assert not created and changed["name"] == "My V60" and changed["ratio"] == 17.0
    _fails({**GOOD, "name": "morgen-espresso"}, "recipe_name_taken", recipe["id"])
    # An own recipe may keep its own name.
    recipes.save_pourover({**GOOD, "name": "my v60"}, recipe["id"])
    # An own recipe with a built-in's name is refused and a bean in use
    # cannot be deleted (the recipe names it).
    recipes.save_pourover({**GOOD, "name": "Beans", "bean": B_PITAL})
    assert recipes.using_bean(B_PITAL) == ["Allongé El Pital", "Beans"]


async def test_editing_the_chosen_recipe_drops_what_was_set_by_hand(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    recipe = await _setup_pourover(hass, entry, None)
    recipes.select("My V60")
    recipes.set_param("ratio", 12)
    recipes.save_pourover({**GOOD, "dose": 18}, recipe["id"])
    assert recipes.pour_overrides == {} and recipes.active["dose"] == 18.0
    assert recipes.active_id == recipe["id"]


async def test_restart_keeps_pourover_recipes_overrides_and_choice(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    await _setup_pourover(hass, entry, B_PITAL, grind=24.0)
    select = _eid(hass, "select", "recipe")
    await _select(hass, select, "My V60")
    recipes.set_param("ratio", 15)
    recipes.set_param("temperature", 90)
    await _restart(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    assert _state(hass, select) == "My V60"
    assert recipes.active["method"] == "pourover"
    assert recipes.active["pours"] == validate_pourover(GOOD)["pours"]
    assert recipes.pour_overrides == {"ratio": 15.0, "temperature": 90.0}
    assert recipes.pour_values() == {"ratio": 15.0, "temperature": 90.0}
    assert _attrs(hass, select)["modified_fields"] == ["ratio", "temperature"]
    assert [r["name"] for r in recipes.recipes] == ["Morgen-Espresso", "Allongé El Pital", "My V60"]
    assert recipes.recipes[:2] == STORE_1_0_2B2["recipes"]  # the espresso ones as they were
    # A built-in chosen and set by hand survives a restart as well.
    await _select(hass, select, "Two and Done")
    recipes.set_param("temperature", 85)
    await _restart(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.active_id == "builtin_two_and_done"
    assert recipes.pour_overrides == {"temperature": 85.0}
    # An override of a stale/invalid value is dropped, not applied.
    await _flush(hass, entry)
    key = RECIPES_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key]["data"]["pour_overrides"] = {"ratio": 99, "temperature": "hot"}
    await _restart(hass, entry)
    assert entry.runtime_data.autostop.recipes.pour_overrides == {}


async def test_no_overrides_without_a_pourover_recipe(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """Stale ``pour_overrides`` next to an espresso recipe are not read."""
    autostop = await _setup_old(hass, hass_storage, entry, pour_overrides={"ratio": 12.0})
    assert autostop.recipes.pour_overrides == {}
    assert autostop.recipes.pour_values() == {}


async def test_recipe_named_like_a_builtin_is_renamed_on_load(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    store = copy.deepcopy(STORE_1_0_2B2)
    store["recipes"][1]["name"] = "One and Done"
    autostop = await _setup_old(hass, hass_storage, entry, recipes=store["recipes"])
    names = [r["name"] for r in autostop.recipes.all]
    assert names == ["Morgen-Espresso", "One and Done (own)", "One and Done", "Two and Done"]
    assert autostop.recipes.find("One and Done")["method"] == "pourover"


async def test_websocket_list_and_editor(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    select = _eid(hass, "select", "recipe")
    ws = await hass_ws_client(hass)

    async def _send(i: int, payload: dict[str, Any]) -> dict[str, Any]:
        await ws.send_json({"id": i, "entity_id": select, **payload})
        return await ws.receive_json()

    msg = await _send(1, {"type": f"{DOMAIN}/recipes"})
    assert msg["success"], msg
    result = msg["result"]
    by_name = {r["name"]: r for r in result["recipes"]}
    assert by_name["Morgen-Espresso"]["method"] == "espresso"
    assert by_name["Morgen-Espresso"]["builtin"] is False
    assert "pourover" not in by_name["Morgen-Espresso"]
    assert by_name["Morgen-Espresso"]["dose"] == 16.0
    one = by_name["One and Done"]
    assert one["method"] == "pourover" and one["builtin"] is True
    assert one["pourover"]["dose"] == 15.0 and one["pourover"]["pours"][2] == {
        "start": 60.0, "flow_min": 9.0, "flow_max": 10.0}
    assert one["profile"] is None and one["dose"] is None and one["ratio"] == 15.0
    assert result["pourover_running"] is None
    # T5 follow-up: every bean of the station, in the bean select's order,
    # also one that is in no recipe; existing fields unchanged.
    assert result["beans"] == [
        {"id": b["id"], "name": b["name"]} for b in autostop.beans
    ]
    assert len(result["beans"]) == 3, "all beans, also the one in no recipe"
    assert [b["name"] for b in result["beans"]] == list(
        hass.states.get(_eid(hass, "select", "bean")).attributes["options"]
    )
    assert set(result) >= {"entry_id", "recipes", "active", "pourover_running",
                           "pourover_limits", "modified_fields", "current"}
    assert result["pourover_limits"]["ratio"] == {"min": 10.0, "max": 20.0, "step": 0.5}
    assert result["pourover_limits"]["pours"] == {"min": 1, "max": 10}

    # Create through the editor command; not chosen.
    msg = await _send(2, {"type": f"{DOMAIN}/recipe/save_pourover", **GOOD})
    assert msg["success"], msg
    assert msg["result"]["created"] is True
    new = msg["result"]["recipe"]
    assert new["name"] == "My V60" and new["method"] == "pourover" and new["builtin"] is False
    assert new["pourover"]["pours"][1] == {"start": 40.0, "target": 150.0}
    assert autostop.recipes.active_id == STORE_1_0_2B2["active"]
    # Change it.
    msg = await _send(3, {"type": f"{DOMAIN}/recipe/save_pourover", "recipe_id": new["id"],
                          **{**GOOD, "temperature": 90}})
    assert msg["success"] and msg["result"]["created"] is False
    assert msg["result"]["recipe"]["pourover"]["temperature"] == 90.0
    # Choose it: running values come with the list.
    await _select(hass, select, "My V60")
    autostop.recipes.set_param("ratio", 15)
    msg = await _send(4, {"type": f"{DOMAIN}/recipes"})
    assert msg["result"]["pourover_running"] == {"ratio": 15.0, "temperature": 90.0}
    assert msg["result"]["modified_fields"] == ["ratio"]

    # Errors carry the translation key, nothing is stored.
    before = copy.deepcopy(autostop.recipes.recipes)
    for i, (payload, code) in enumerate((
        ({**GOOD, "name": "Other", "ratio": 9}, "recipe_pour_range"),
        ({**GOOD, "name": "Other", "pours": []}, "recipe_pour_count"),
        ({**GOOD, "name": "One and Done"}, "recipe_name_taken"),
        ({**GOOD, "recipe_id": "builtin_one_and_done"}, "recipe_builtin"),
        ({**GOOD, "name": "Other", "ratio": "x"}, "recipe_pour_number"),
    ), start=10):
        msg = await _send(i, {"type": f"{DOMAIN}/recipe/save_pourover", **payload})
        assert not msg["success"], payload
        assert msg["error"]["code"] == code
        assert msg["error"]["translation_key"] == code
        assert msg["error"]["translation_domain"] == DOMAIN
    assert autostop.recipes.recipes == before
    # Missing values are refused with an error of their own, not a crash.
    msg = await _send(20, {"type": f"{DOMAIN}/recipe/save_pourover", "name": "Empty"})
    assert msg["error"]["code"] == "recipe_pour_number"
    # set_param over the existing command: ratio and temperature.
    msg = await _send(21, {"type": f"{DOMAIN}/recipe/set_param", "key": "temperature", "value": 88})
    assert msg["success"] and msg["result"]["value"] == 88.0
    assert msg["result"]["modified_fields"] == ["ratio", "temperature"]
    msg = await _send(22, {"type": f"{DOMAIN}/recipe/set_param", "key": "ratio", "value": 15.3})
    assert msg["error"]["code"] == "recipe_param_step"
    assert msg["error"]["translation_placeholders"] == {"param": "ratio", "step": "0.5"}


async def test_error_texts_exist_in_all_translations() -> None:
    root = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
    keys = {
        "recipe_builtin", "recipe_not_pourover", "recipe_bean_unknown", "recipe_param_step",
        "recipe_param_targets", "recipe_pour_number", "recipe_pour_range", "recipe_pour_count",
        "recipe_pour_first_start", "recipe_pour_start_order", "recipe_pour_target_missing",
        "recipe_pour_target_last", "recipe_pour_target_order", "recipe_pour_target_total",
        "recipe_pour_flow", "recipe_pour_window", "recipe_pour_unknown_field",
    }
    for path in ("strings.json", "translations/en.json", "translations/de.json"):
        exceptions = json.loads((root / path).read_text())["exceptions"]
        assert keys <= set(exceptions), (path, keys - set(exceptions))
        for key in keys:
            assert exceptions[key]["message"], (path, key)
