"""Fix round 1 (backend) of the pour-over profile run: the ratio override of a
pour-over recipe has a key of its own (D110), a lost pour-over profile never
becomes an espresso target (D111), the mode change is atomic (D117), own
profiles skipped on load survive the next save (D114), the pour end survives a
reload (D113), the espresso/pour-over fields of ``modified_fields`` (D116) and
where the reference dose comes from (D115)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_pourover_flow import ONE, Stream  # noqa: E402
from test_pourover_recipes import (  # noqa: E402
    B_PITAL,
    GOOD,
    STORE_1_0_2B2,
    STORE_1_1_0B1,
    _attrs,
    _call,
    _eid,
    _flush,
    _own,
    _restart,
    _select,
    _setup,
    _state,
    _store,
)

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    POUR_PROFILES_STORAGE_KEY,
    RECIPES_STORAGE_KEY,
)
from custom_components.coffee_assistant.recipes import parse_recipe  # noqa: E402

RECIPE_POUR_RATIO = "pour_ratio"


def _b1_roundtrip(data: dict[str, Any], target_ratio: float) -> dict[str, Any]:
    """What 1.1.0b1 (commit 9371e97) does to a recipe store it reads and writes
    back: ``parse_recipe`` keeps only id, name, bean, profile, ratio, params,
    grind and dose (so ``pour_ratio`` and ``temperature`` are dropped), and
    ``fill_missing_ratios`` gives every ``ratio: null`` the target ratio."""
    kept = ("id", "name", "bean", "profile", "ratio", "params", "grind", "dose")
    out = copy.deepcopy(data)
    recipes = []
    for raw in data["recipes"]:
        recipe = {k: raw[k] for k in kept if k in raw}
        if recipe.get("ratio") is None:
            recipe["ratio"] = target_ratio
        recipes.append(recipe)
    out["recipes"] = recipes
    return out


# ------------------------------------------------------------ pure


def test_the_pourover_ratio_override_is_a_usable_value_or_none() -> None:
    base = {"id": "r1", "name": "V60", "profile": "u1", "ratio": None, "params": {}}
    assert parse_recipe({**base, RECIPE_POUR_RATIO: 15.5})[RECIPE_POUR_RATIO] == 15.5
    for bad in (2.8, 25, 9.5, 15.3, "x", True):
        assert RECIPE_POUR_RATIO not in parse_recipe({**base, RECIPE_POUR_RATIO: bad})
    # ``ratio`` is the espresso ratio only: a number there is no override.
    assert RECIPE_POUR_RATIO not in parse_recipe({**base, "ratio": 17.0})


# ------------------------------------------------------------ D110 / D111


async def test_the_way_back_to_1_1_0b1_and_forth_keeps_the_standard(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    mine = _own(autostop)
    profile = _eid(hass, "select", "pump_profile")
    select = _eid(hass, "select", "recipe")
    await _select(hass, profile, "My V60")
    await _call(hass, "save_recipe", {"name": "Plain V60"})
    recipes.set_param("ratio", 15)
    await _call(hass, "save_recipe", {"name": "Strong V60"})
    assert recipes.find("Strong V60")["pour_ratio"] == 15.0
    assert recipes.find("Strong V60")["ratio"] is None
    assert recipes.find("Plain V60")["ratio"] is None
    await _flush(hass, entry)
    key = RECIPES_STORAGE_KEY.format(entry.entry_id)
    # 1.1.0b1 reads and writes the store (target ratio 2.8), then b2 again.
    stored = _b1_roundtrip(hass_storage[key]["data"], 2.8)
    assert [r["ratio"] for r in stored["recipes"][-2:]] == [2.8, 2.8]
    hass_storage[key]["data"] = stored
    await _restart(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    await _select(hass, select, "Plain V60")
    # The 2.8 b1 filled in is the espresso ratio, no pour-over override.
    assert recipes.pour_values() == {"ratio": mine["ratio"], "temperature": mine["temperature"]}
    assert recipes.modified_fields() == []
    assert _attrs(hass, select)["modified"] is False
    await _select(hass, select, "Strong V60")
    assert recipes.pour_values()["ratio"] == mine["ratio"]  # the override was lost with b1
    assert recipes.modified_fields() == []
    # Saving writes the recipe in the form of b2 again.
    await _call(hass, "save_recipe", {})
    assert recipes.active["ratio"] is None and "pour_ratio" not in recipes.active


async def test_a_lost_pourover_profile_never_becomes_the_espresso_target(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    store = copy.deepcopy(STORE_1_0_2B2)
    # What the old format and the way back through b1 leave: a pour-over
    # profile's ratio (or b1's fill) in ``ratio`` of a recipe whose profile
    # is no longer there.
    store["recipes"].append(
        {"id": "01KLOST0000000000000000001", "name": "Lost V60", "bean": None,
         "profile": "u_lost", "ratio": None, "pour_ratio": 17.0, "params": {}}
    )
    autostop = await _setup(hass, hass_storage, entry, store)
    ratio = _eid(hass, "number", "target_ratio")
    before = _state(hass, ratio)
    assert before != "17.0"
    await _select(hass, _eid(hass, "select", "recipe"), "Lost V60")
    assert _state(hass, ratio) == before
    assert autostop.recipes.active["name"] == "Lost V60"


async def test_an_espresso_recipe_with_a_deleted_pump_profile_sets_its_ratio(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """D105: as in 1.0.1, the stored ratio is set although the pump profile
    is gone (and no pour-over profile of that id exists)."""
    store = copy.deepcopy(STORE_1_0_2B2)
    store["recipes"].append(
        {"id": "01KGONE0000000000000000001", "name": "Gone Pump", "bean": None,
         "profile": "u_gone_pump", "ratio": 3.0, "params": {}}
    )
    await _setup(hass, hass_storage, entry, store)
    ratio = _eid(hass, "number", "target_ratio")
    assert _state(hass, ratio) != "3.0"
    await _select(hass, _eid(hass, "select", "recipe"), "Gone Pump")
    assert float(_state(hass, ratio)) == 3.0


async def test_the_1_1_0b1_store_still_migrates_with_the_new_key(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    store = copy.deepcopy(STORE_1_1_0B1)
    store["recipes"].append(
        {"id": "01KOLD00000000000000000001", "name": "Old V60", "method": "pourover",
         "bean": B_PITAL, "grind": 24.0, "dose": 20.0, "ratio": 16.0, "temperature": 94.0,
         "pours": [{"start": 0.0, "target": 60.0, "flow_min": 4.0, "flow_max": 8.0},
                   {"start": 40.0, "target": 150.0}, {"start": 80.0}],
         "time_min": 150.0, "time_max": 180.0}
    )
    autostop = await _setup(hass, hass_storage, entry, store)
    mine = autostop.recipes.find("Old V60")
    assert mine is not None and mine["ratio"] is None and "pour_ratio" not in mine
    assert autostop.recipes.is_pour(mine)
    assert autostop.recipes.recipes[:7] == STORE_1_1_0B1["recipes"]


# ------------------------------------------------------------ D117


async def test_a_failing_recipe_change_leaves_a_consistent_mode(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    profile = _eid(hass, "select", "pump_profile")
    await _select(hass, profile, "My V60")
    assert recipes.pour_profile_id is not None
    seen: list[int] = []
    remove = recipes.async_add_listener(lambda: seen.append(1))

    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("forced")

    autostop.select_bean = boom  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        recipes.select("Morgen-Espresso")
    remove()
    # The pump profile is the brew profile (the recipe's first step), and
    # everything that shows or stores the mode was told.
    assert recipes.pour_profile_id is None and recipes.pour_overrides == {}
    assert seen, "listeners were not told"
    assert recipes.applying is False and recipes._dirty is True
    assert _attrs(hass, profile)["method"] == "espresso"


# ------------------------------------------------------------ D114


async def test_own_profiles_skipped_on_load_survive_the_next_save(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    from custom_components.coffee_assistant.pourover_profiles import validate_profile

    good = {"id": "u1", **validate_profile(GOOD)}
    taken = {**good, "id": "u2", "name": "Standard"}  # the name of a pump profile
    junk = {**good, "id": "u3", "name": "Bad", "ratio": 99}
    _store(hass_storage, POUR_PROFILES_STORAGE_KEY.format(entry.entry_id),
           {"profiles": [good, taken, junk]})
    autostop = await _setup(hass, hass_storage, entry)
    store = autostop.pourover_profiles
    assert [p["id"] for p in store.user] == ["u1"]
    store.save({**GOOD, "name": "Another"})
    await _flush(hass, entry)
    saved = hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)]["data"]["profiles"]
    assert [p["id"] for p in saved[:2]] == ["u1", saved[1]["id"]] and saved[1]["name"] == "Another"
    assert saved[2:] == [taken, junk]
    # They stay out of the lists.
    assert [p["id"] for p in store.user] == ["u1", saved[1]["id"]]


def _new_id_for(hass, name):
    from custom_components.coffee_assistant.profiles import profile_id_for

    return profile_id_for(name, set())


async def test_a_new_profile_does_not_take_the_id_of_a_skipped_entry(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    from custom_components.coffee_assistant.pourover_profiles import validate_profile

    good = {"id": "u1", **validate_profile(GOOD)}
    free_id = _new_id_for(hass, "Fresh")
    junk = {**good, "id": free_id, "name": "Old", "ratio": 99}  # invalid, kept
    _store(hass_storage, POUR_PROFILES_STORAGE_KEY.format(entry.entry_id),
           {"profiles": [good, junk]})
    autostop = await _setup(hass, hass_storage, entry)
    store = autostop.pourover_profiles
    created, _ = store.save({**GOOD, "name": "Fresh"})
    assert created["id"] != free_id
    await _flush(hass, entry)
    saved = hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)]["data"]["profiles"]
    ids = [p["id"] for p in saved]
    assert len(ids) == len(set(ids)) == 3


# ------------------------------------------------------------ D113


def test_the_pour_end_survives_a_reload_in_the_pause_of_the_last_pour() -> None:
    from test_pourover_t3 import _paused_at

    s = _paused_at(223.0, quiet=0.5)
    assert s.state()["pour_end"] is False
    exported = s.session.export(s.t)
    assert exported["flow_t"] is not None
    other = pv.PourSession()
    assert other.restore(copy.deepcopy(exported), s.t)
    t = s.t
    for _ in range(11):
        other.feed(t, 223.0, 0.0)
        t = round(t + 0.1, 3)
    assert other.state(t)["pour_end"] is True
    # An export from before the key existed still loads.
    old = copy.deepcopy(exported)
    del old["flow_t"]
    again = pv.PourSession()
    assert again.restore(old, s.t) and again._run.flow_t is None


# ------------------------------------------------------------ D116


async def test_an_espresso_recipe_with_a_pourover_profile_chosen_by_hand(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    mine = _own(autostop)
    select = _eid(hass, "select", "recipe")
    await _select(hass, select, "Morgen-Espresso")
    assert _attrs(hass, select)["modified_fields"] == []
    await _select(hass, _eid(hass, "select", "pump_profile"), "My V60")
    fields = recipes.modified_fields()
    # The pour-over ratio (16) is no deviation of the espresso recipe.
    assert "profile" in fields and "ratio" not in fields and "temperature" not in fields
    assert "target_ratio" not in fields
    # A pour-over value set by hand: not a field of the espresso recipe either.
    assert recipes.active_espresso is not None
    # The global target ratio still differs recognisably, under its own name.
    ratio = _eid(hass, "number", "target_ratio")
    value = float(_state(hass, ratio))
    await hass.services.async_call(
        "number", "set_value", {"entity_id": ratio, "value": value + 1.0}, blocking=True
    )
    await hass.async_block_till_done()
    assert "target_ratio" in recipes.modified_fields()
    assert "ratio" not in recipes.modified_fields()
    assert mine["id"] == recipes.pour_profile_id


# ------------------------------------------------------------ D115


async def test_the_reference_dose_names_its_source(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    recipes = autostop.recipes
    _own(autostop)
    await _select(hass, _eid(hass, "select", "pump_profile"), "My V60")
    # No dose set: the middle of the dose range.
    recipes.set_dose(None)
    config = recipes.pour_config(16.0)
    assert config["dose"] == 16.0 and config["dose_source"] == "range"
    # The dose number.
    recipes.set_dose(18.0)
    assert recipes.pour_config(16.0)["dose_source"] == "setting"
    # A recipe's own dose, while the number still holds it.
    await _call(hass, "save_recipe", {"name": "V60 18"})
    assert recipes.pour_config(16.0)["dose_source"] == "recipe"
    recipes.set_dose(17.0)
    assert recipes.pour_config(16.0)["dose_source"] == "setting"


def test_the_live_state_carries_the_dose_source() -> None:
    for source in ("recipe", "setting", "range"):
        s = Stream(ONE, dose_source=source)
        assert s.state()["ref_dose_source"] == source
    assert Stream(ONE).state()["ref_dose_source"] is None
