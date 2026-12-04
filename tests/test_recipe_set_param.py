"""1.0.2b2 (decision 0060): an adjustable value of an own profile is set in
the chosen recipe (``RecipeManager.set_param``, websocket
``coffee_assistant/recipe/set_param``), and the ``profile`` websocket answer
carries what a card needs to show and step it (``param_details``).

Two own profiles of different kinds: "Pump" (pump power in %, exits by weight
and ratio, a duration) and "Flow" (pump flow in g/s, a flow exit, a ratio
exit as the last phase's stop exit). Same harness as ``test_stop_exits``.
"""

from __future__ import annotations

import copy
import json
import math
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402

from test_integration import (  # noqa: E402
    PLUG, Scale, _finish_brew, _setup_autostop, _start_brew, mock_plug,
)
from test_stop_exits import BLOOMING_RATIO, _import, _ratio  # noqa: E402
import test_profiles_ha  # noqa: E402
from test_profiles_ha import _setup_profiles, _tare  # noqa: E402
from test_throttle_ha import _relay  # noqa: E402

from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from custom_components.coffee_assistant.profiles import (  # noqa: E402
    own_param_range,
    own_param_spec,
    parse_profile,
)
from custom_components.coffee_assistant.recipes import RecipeError  # noqa: E402

tclock = test_profiles_ha.tclock  # the fixture (same harness)

PROFILE_SELECT = "select.microbalance_pump_profile"

PUMP = {
    "label": "Pump", "x_format": 2, "type": "pro",
    "phases": [
        {"name": "Fill", "duration": 12, "pump": 100,
         "targets": [{"type": "volumetric", "value": 1.5}]},
        {"name": "Hold", "duration": 120, "pump": 60,
         "targets": [
             {"type": "volumetric", "value": 20},
             {"type": "ratio", "operator": "gte", "value": 2.5},
         ]},
    ],
    "x_params": [
        {"key": "p_hold_exit2", "phase": 1, "field": "targets[1].value"},
        {"key": "p_hold_power", "phase": 1, "field": "power"},
        {"key": "p_fill_duration", "phase": 0, "field": "duration"},
        {"key": "p_fill_power", "phase": 0, "field": "power"},
        {"key": "p_fill_exit1", "phase": 0, "field": "targets[0].value"},
        {"key": "p_hold_exit1", "phase": 1, "field": "targets[0].value"},
    ],
}
FLOW = {
    "label": "Flow", "x_format": 2, "type": "pro",
    "phases": [
        {"name": "Soak", "duration": 30, "pump": {"target": "flow", "flow": 2.2},
         "targets": [{"type": "flow", "operator": "lte", "value": 1.0}]},
        {"name": "Pour", "duration": 90, "pump": {"target": "flow", "flow": 3.0},
         "targets": [{"type": "ratio", "operator": "gte", "value": 2.5}]},
    ],
    "x_params": [
        {"key": "p_soak_flow", "phase": 0, "field": "flow"},
        {"key": "p_soak_exit1", "phase": 0, "field": "targets[0].value"},
        {"key": "p_pour_exit1", "phase": 1, "field": "targets[0].value"},
    ],
}


async def _call(hass: HomeAssistant, service: str, data: dict[str, Any]) -> Any:
    response = await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )
    await hass.async_block_till_done()
    return response


async def _two_recipes(hass: HomeAssistant, entry) -> Any:
    await _setup_profiles(hass, entry)
    autostop = entry.runtime_data.autostop
    recipes = autostop.recipes
    for raw, name in ((FLOW, "Rf"), (PUMP, "Rp")):
        await _call(hass, "import_profile", {"profile": copy.deepcopy(raw), "activate": True})
        recipes.save(name)
    await hass.async_block_till_done()
    return recipes


def _eid_profile(entry, label: str):
    return entry.runtime_data.autostop.throttle.profiles.library.get(label)


async def _ws(hass_ws_client, hass: HomeAssistant, msg: dict[str, Any]) -> dict[str, Any]:
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "entity_id": PROFILE_SELECT, **msg})
    return await ws.receive_json()


# ------------------------------------------------------------ set_param


async def test_set_param_each_kind_rounds_and_marks_modified(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    assert recipes.modified_fields() == []
    # Pump %, weight exit, ratio exit, duration: each rounded to 2 decimals.
    assert recipes.set_param("p_hold_power", 72.456) == 72.46
    assert recipes.set_param("p_hold_exit1", 24.5) == 24.5
    assert recipes.set_param("p_hold_exit2", 2.345) == 2.35
    assert recipes.set_param("p_fill_duration", 8) == 8.0
    assert sorted(recipes.modified_fields()) == [
        "p_fill_duration", "p_hold_exit1", "p_hold_exit2", "p_hold_power",
    ]
    # The value runs: own_values and the profile as the next brew gets it.
    profile = _eid_profile(entry, "Pump")
    assert recipes.own_values(profile)["p_hold_power"] == 72.46
    run = entry.runtime_data.autostop.throttle.profiles.effective(profile)
    assert run.phases[1].power == 72.46 and run.phases[0].duration == 8.0
    assert run.phases[1].targets[1].value == 2.35
    # Back to the recipe's value: no longer modified (the override is kept).
    recipes.set_param("p_hold_power", 60)
    recipes.set_param("p_hold_exit1", 20)
    recipes.set_param("p_hold_exit2", 2.5)
    recipes.set_param("p_fill_duration", 12)
    assert recipes.modified_fields() == []
    # The definition is untouched.
    assert profile.phases[1].power == 60.0
    # Boundaries are valid.
    for key, low, high in (
        ("p_hold_power", 0, 100), ("p_hold_exit1", 1, 500), ("p_hold_exit2", 0, 20),
        ("p_fill_duration", 0.5, 600),
    ):
        assert recipes.set_param(key, low) == low
        assert recipes.set_param(key, high) == high


async def test_set_param_flow_profile(hass: HomeAssistant, entry, tclock) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rf")
    assert recipes.set_param("p_soak_flow", 2.75) == 2.75  # pump flow g/s
    assert recipes.set_param("p_soak_exit1", 0.55) == 0.55  # flow exit g/s
    assert recipes.set_param("p_pour_exit1", 3.0) == 3.0  # the stop exit (ratio)
    assert sorted(recipes.modified_fields()) == ["p_pour_exit1", "p_soak_exit1", "p_soak_flow"]
    autostop = entry.runtime_data.autostop
    assert autostop.target_for_dose(18.0) == {"target": 54.0, "target_source": "profile"}
    with pytest.raises(RecipeError) as err:
        recipes.set_param("p_soak_flow", 10.5)
    assert err.value.key == "recipe_param_range"
    assert err.value.placeholders == {"param": "p_soak_flow", "min": "0.1", "max": "10"}
    with pytest.raises(RecipeError):
        recipes.set_param("p_soak_flow", 0)  # a flow target is > 0
    with pytest.raises(RecipeError):
        recipes.set_param("p_soak_flow", 0.004)  # rounds to 0


async def test_set_param_rejections_change_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)

    def _fails(key: str, value: Any, code: str) -> None:
        before = (dict(recipes.overrides), recipes.modified_fields())
        with pytest.raises(RecipeError) as err:
            recipes.set_param(key, value)
        assert err.value.key == code
        assert (dict(recipes.overrides), recipes.modified_fields()) == before

    # No recipe chosen.
    recipes.select(None)
    _fails("p_hold_power", 50, "recipe_param_no_recipe")
    # Rf is chosen, but Pump is the active profile.
    recipes.select("Rf")
    throttle = entry.runtime_data.autostop.throttle
    throttle.select_profile(_eid_profile(entry, "Pump").id)
    await hass.async_block_till_done()
    _fails("p_hold_power", 50, "recipe_param_profile")
    # Back on the recipe's profile: unknown keys and bad values.
    recipes.select("Rp")
    _fails("p_soak_flow", 2.0, "recipe_param_unknown")  # a key of the other profile
    _fails("nope", 2.0, "recipe_param_unknown")
    for bad in ("abc", None, True, float("nan"), float("inf"), [1]):
        _fails("p_hold_power", bad, "recipe_param_value")
    _fails("p_hold_power", 100.5, "recipe_param_range")
    _fails("p_hold_power", -1, "recipe_param_range")
    _fails("p_hold_exit2", 20.01, "recipe_param_range")
    # 1.1.3b6: a weight exit (p_hold_exit1) is at least 1 g; 1.0 is accepted.
    _fails("p_hold_exit1", 0.5, "recipe_param_range")
    _fails("p_hold_exit1", 0, "recipe_param_range")
    assert recipes.set_param("p_hold_exit1", 1.0) == 1.0
    _fails("p_fill_duration", 601, "recipe_param_range")
    _fails("p_fill_duration", 0, "recipe_param_range")
    # A built-in profile has no own parameters.
    recipes.select(None)
    throttle.select_profile(throttle.profiles.library.get("standard").id)
    recipes.save("Std")
    _fails("standard_pump_power", 80, "recipe_param_unknown")


async def test_save_takes_the_value_choose_again_discards_it(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    recipes.set_param("p_hold_power", 70)
    assert recipes.modified_fields() == ["p_hold_power"]
    # Choosing it again discards the change.
    recipes.select("Rp")
    profile = _eid_profile(entry, "Pump")
    assert recipes.own_values(profile)["p_hold_power"] == 60.0
    assert recipes.modified_fields() == []
    # Save takes it.
    recipes.set_param("p_hold_power", 70)
    recipe, created = recipes.save()
    assert not created and recipe["params"]["p_hold_power"] == 70.0
    assert recipes.modified_fields() == []
    recipes.select("Rp")
    assert recipes.own_values(profile)["p_hold_power"] == 70.0


async def test_profile_saved_drops_the_overridden_field(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    recipes.set_param("p_hold_power", 70)
    recipes.set_param("p_hold_exit1", 25)
    edited = copy.deepcopy(PUMP)
    edited["phases"][1]["pump"] = 55  # the definition value of one field changes
    await _call(hass, "import_profile", {"profile": edited, "overwrite": True})
    assert "p_hold_power" not in recipes.overrides  # dropped: the new definition runs
    assert recipes.overrides["p_hold_exit1"] == 25.0  # untouched field keeps it
    assert recipes.own_values(_eid_profile(entry, "Pump"))["p_hold_power"] == 55.0
    assert "p_hold_power" in recipes.modified_fields()


async def test_parameter_the_recipe_has_no_value_for_shows_modified(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A recipe saved before the profile marked a value has none for it: it
    runs with the definition's, and a value set differs from that."""
    recipes = await _two_recipes(hass, entry)
    recipe = recipes.find("Rp")
    del recipe["params"]["p_hold_power"]
    recipes.select("Rp")
    assert recipes.modified_fields() == []
    recipes.set_param("p_hold_power", 60)  # = the definition
    assert recipes.modified_fields() == []
    recipes.set_param("p_hold_power", 65)
    assert recipes.modified_fields() == ["p_hold_power"]


async def test_restart_keeps_the_override(hass: HomeAssistant, entry, tclock) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    recipes.set_param("p_hold_power", 71.5)
    recipes.set_param("p_fill_exit1", 2.0)
    autostop = entry.runtime_data.autostop
    await autostop.async_flush()
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.active["name"] == "Rp"
    assert recipes.overrides["p_hold_power"] == 71.5
    assert sorted(recipes.modified_fields()) == ["p_fill_exit1", "p_hold_power"]
    run = entry.runtime_data.autostop.throttle.profiles.effective(_eid_profile(entry, "Pump"))
    assert run.phases[1].power == 71.5 and run.phases[0].targets[0].value == 2.0


async def test_value_set_applies_from_the_next_brew_not_the_running_one(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, tclock)
    _tare(scale)
    profiles = station.autostop.throttle.profiles
    _relay(hass, True)
    await hass.async_block_till_done()
    run = profiles.current
    assert run is not None and run.profile.phases[1].power == 60.0
    recipes.set_param("p_hold_power", 80)
    await hass.async_block_till_done()
    # The brew that runs keeps what it started with.
    assert profiles.current is run and run.profile.phases[1].power == 60.0
    _relay(hass, False)
    await hass.async_block_till_done()
    tclock.t += 5
    # The next one starts with the new value.
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done()
    assert profiles.current is not run
    assert profiles.current.profile.phases[1].power == 80.0


# ------------------------------------------------------------ websocket


async def test_ws_set_param(hass: HomeAssistant, entry, tclock, hass_ws_client) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    msg = {"type": f"{DOMAIN}/recipe/set_param", "key": "p_hold_power", "value": 66.666}
    res = await _ws(hass_ws_client, hass, msg)
    assert res["success"] and res["result"]["value"] == 66.67
    assert res["result"]["key"] == "p_hold_power"
    assert res["result"]["modified_fields"] == ["p_hold_power"]
    assert recipes.overrides["p_hold_power"] == 66.67
    # entry_id instead of entity_id works too.
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 7, **{k: v for k, v in msg.items()}, "entry_id": entry.entry_id})
    assert (await ws.receive_json())["success"]


@pytest.mark.parametrize(
    ("setup", "key", "value", "code", "placeholders"),
    [
        ("none", "p_hold_power", 50, "recipe_param_no_recipe", None),
        ("other", "p_hold_power", 50, "recipe_param_profile", {"recipe": "Rf"}),
        ("pump", "p_soak_flow", 2, "recipe_param_unknown", {"param": "p_soak_flow"}),
        ("pump", "p_hold_power", "x", "recipe_param_value", {"param": "p_hold_power"}),
        ("pump", "p_hold_power", 101, "recipe_param_range",
         {"param": "p_hold_power", "min": "0", "max": "100"}),
        ("pump", "p_hold_exit2", 21, "recipe_param_range",
         {"param": "p_hold_exit2", "min": "0", "max": "20"}),
    ],
)
async def test_ws_set_param_errors(
    hass: HomeAssistant, entry, tclock, hass_ws_client,
    setup: str, key: str, value: Any, code: str, placeholders: dict | None,
) -> None:
    recipes = await _two_recipes(hass, entry)
    if setup == "none":
        recipes.select(None)
    elif setup == "other":
        recipes.select("Rf")
        entry.runtime_data.autostop.throttle.select_profile(_eid_profile(entry, "Pump").id)
    else:
        recipes.select("Rp")
    await hass.async_block_till_done()
    before = dict(recipes.overrides)
    res = await _ws(
        hass_ws_client, hass,
        {"type": f"{DOMAIN}/recipe/set_param", "key": key, "value": value},
    )
    assert res["success"] is False
    assert res["error"]["code"] == code
    assert res["error"]["translation_key"] == code
    assert res["error"]["translation_domain"] == DOMAIN
    assert res["error"].get("translation_placeholders") == placeholders
    assert recipes.overrides == before


async def test_ws_set_param_unknown_station(hass: HomeAssistant, entry, tclock, hass_ws_client) -> None:
    await _two_recipes(hass, entry)
    ws = await hass_ws_client(hass)
    await ws.send_json({
        "id": 1, "type": f"{DOMAIN}/recipe/set_param", "entry_id": "nope",
        "key": "p_hold_power", "value": 1,
    })
    res = await ws.receive_json()
    assert not res["success"] and res["error"]["code"] == "not_found"


async def test_translations_exist_for_every_error() -> None:
    import json
    from pathlib import Path

    root = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
    keys = ["recipe_param_no_recipe", "recipe_param_profile", "recipe_param_unknown",
            "recipe_param_value", "recipe_param_range"]
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        exceptions = json.loads((root / name).read_text())["exceptions"]
        for key in keys:
            assert exceptions[key]["message"], (name, key)


# ------------------------------------------------------------ profile answer


async def test_ws_profile_param_details(
    hass: HomeAssistant, entry, tclock, hass_ws_client
) -> None:
    recipes = await _two_recipes(hass, entry)
    ws = await hass_ws_client(hass)
    ids = iter(range(1, 100))

    async def _profile(**extra: Any) -> dict[str, Any]:
        await ws.send_json({"id": next(ids), "type": f"{DOMAIN}/profile", "entity_id": PROFILE_SELECT, **extra})
        return (await ws.receive_json())["result"]

    # No recipe: the definition's values, read-only.
    recipes.select(None)
    res = await _profile(label="Pump")
    assert res["recipe"] is None
    details = res["param_details"]
    # Phase order; within a phase: pump value, duration, then exits.
    assert [d["key"] for d in details] == [
        "p_fill_power", "p_fill_duration", "p_fill_exit1",
        "p_hold_power", "p_hold_exit1", "p_hold_exit2",
    ]
    assert all(d["recipe_value"] is None and not d["modified"] for d in details)
    assert all(d["value"] == d["definition_value"] for d in details)
    by = {d["key"]: d for d in details}
    assert by["p_hold_power"] == {
        "key": "p_hold_power", "phase": 1, "phase_key": "Hold", "phase_name": "Hold",
        "field": "power", "unit": "%", "min": 0.0, "max": 100.0, "step": 5.0,
        "value": 60.0, "definition_value": 60.0, "recipe_value": None,
        "stop": False, "modified": False,
    }
    assert by["p_fill_duration"]["unit"] == "s" and by["p_fill_duration"]["min"] == 0.5
    assert by["p_fill_duration"]["max"] == 600.0 and by["p_fill_duration"]["step"] == 0.5
    assert (by["p_hold_exit1"]["field"], by["p_hold_exit1"]["target_type"],
            by["p_hold_exit1"]["target_index"], by["p_hold_exit1"]["unit"]) == (
        "target", "volumetric", 0, "g")
    assert by["p_hold_exit1"]["max"] == 500.0 and by["p_hold_exit1"]["step"] == 0.5
    assert by["p_hold_exit2"]["target_type"] == "ratio" and by["p_hold_exit2"]["unit"] is None
    assert by["p_hold_exit2"]["max"] == 20.0 and by["p_hold_exit2"]["step"] == 0.1
    assert by["p_hold_exit2"]["stop"] is True  # last phase, gte ratio
    assert by["p_hold_exit1"]["stop"] is True  # gte weight of the last phase

    # A recipe for it chosen: editable, with its values and what is modified.
    recipes.select("Rp")
    recipes.set_param("p_hold_power", 75)
    res = await _profile()
    assert res["recipe"] == {"id": recipes.active["id"], "name": "Rp"}
    by = {d["key"]: d for d in res["param_details"]}
    assert by["p_hold_power"]["value"] == 75.0
    assert by["p_hold_power"]["recipe_value"] == 60.0
    assert by["p_hold_power"]["definition_value"] == 60.0
    assert by["p_hold_power"]["modified"] is True
    assert by["p_fill_power"]["modified"] is False
    # The requested profile's own definition is not the active one: Flow has
    # no recipe chosen for it, so its values are the definition's.
    res = await _profile(label="Flow")
    assert res["recipe"] is None
    assert [d["key"] for d in res["param_details"]] == ["p_soak_flow", "p_soak_exit1", "p_pour_exit1"]
    by = {d["key"]: d for d in res["param_details"]}
    assert (by["p_soak_flow"]["field"], by["p_soak_flow"]["unit"], by["p_soak_flow"]["step"]) == (
        "flow", "g/s", 0.1)
    assert (by["p_soak_exit1"]["target_type"], by["p_soak_exit1"]["unit"], by["p_soak_exit1"]["max"]) == (
        "flow", "g/s", 10.0)
    assert by["p_soak_exit1"]["stop"] is False and by["p_pour_exit1"]["stop"] is True

    # Built-ins have none.
    res = await _profile(label="standard")
    assert res["param_details"] == [] and res["recipe"] is None


async def test_own_param_spec_covers_every_field_kind() -> None:
    profile = parse_profile(PUMP)
    specs = {p.key: own_param_spec(profile, p) for p in profile.own_params}
    assert specs["p_hold_power"]["field"] == "power"
    assert (specs["p_fill_power"]["order"], specs["p_fill_duration"]["order"],
            specs["p_fill_exit1"]["order"]) == (0, 1, 2)
    assert specs["p_hold_exit2"]["order"] == 3
    flow = parse_profile(FLOW)
    assert {own_param_spec(flow, p)["field"] for p in flow.own_params} == {"flow", "target"}


# ------------------------------------------------ fix round 1 (backend)


async def test_set_param_negative_zero_is_stored_as_zero(
    hass: HomeAssistant, entry, tclock
) -> None:
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    for raw in (-0.004, -0.0):
        result = recipes.set_param("p_hold_power", raw)
        assert result == 0.0 and math.copysign(1.0, result) == 1.0
        stored = recipes.overrides["p_hold_power"]
        assert math.copysign(1.0, stored) == 1.0
        assert json.dumps(stored) == "0.0"


async def test_duration_is_not_set_below_the_editor_minimum(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The tile steps a duration with the profile editor's minimum (0.5 s),
    not the brew's clamp (0.1 s): one source for what ``param_details`` shows
    and ``set_param`` accepts."""
    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    profile = _eid_profile(entry, "Pump")
    param = next(p for p in profile.own_params if p.key == "p_fill_duration")
    assert own_param_spec(profile, param)["min"] == 0.5
    assert own_param_range(profile, param)[0] == 0.1  # the run's clamp is unchanged
    before = dict(recipes.overrides)
    with pytest.raises(RecipeError) as err:
        recipes.set_param("p_fill_duration", 0.3)
    assert err.value.key == "recipe_param_range"
    assert err.value.placeholders == {"param": "p_fill_duration", "min": "0.5", "max": "600"}
    assert recipes.overrides == before
    assert recipes.set_param("p_fill_duration", 0.5) == 0.5


async def test_stop_target_set_mid_brew_applies_to_the_next_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    """A ratio exit set while a brew runs leaves that brew's auto-stop target
    as it started; the next brew uses the new value."""
    calls = await _setup_autostop(hass, entry, PLUG, 30.0)
    await _ratio(hass, 2.8)
    await _import(hass, BLOOMING_RATIO)
    station = entry.runtime_data
    autostop = station.autostop
    recipes = autostop.recipes
    recipes.save("R")
    await hass.async_block_till_done()
    scale = Scale(station, clock)
    scale.calls = calls
    _start_brew(scale, clock)
    await hass.async_block_till_done()
    assert autostop.effective_target()[:2] == (48.6, "profile")
    assert recipes.set_param("p_flow_exit1", 3.5) == 3.5
    await hass.async_block_till_done()
    assert autostop.effective_target()[:2] == (48.6, "profile")
    _finish_brew(scale)
    await hass.async_block_till_done()
    brew = station.brews.last
    assert (brew["target"], brew["target_source"]) == (48.6, "profile")
    assert autostop.target_for_dose(18.0) == {"target": 63.0, "target_source": "profile"}


async def test_ws_set_param_by_entry_id_hits_only_that_station(
    hass: HomeAssistant, entry, tclock, hass_ws_client
) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    recipes = await _two_recipes(hass, entry)
    recipes.select("Rp")
    other = MockConfigEntry(
        domain=DOMAIN, title="Second", options=dict(entry.options), unique_id="second-station"
    )
    other.add_to_hass(hass)
    await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()
    assert other.state is ConfigEntryState.LOADED
    before = dict(recipes.overrides)
    other_recipes = other.runtime_data.autostop.recipes
    ws = await hass_ws_client(hass)
    await ws.send_json({
        "id": 1, "type": f"{DOMAIN}/recipe/set_param", "entry_id": entry.entry_id,
        "key": "p_hold_power", "value": 70,
    })
    assert (await ws.receive_json())["success"]
    assert recipes.overrides == {**before, "p_hold_power": 70.0}
    assert other_recipes.overrides == {}
    # The other station has no recipe chosen: its own error, nothing changed.
    await ws.send_json({
        "id": 2, "type": f"{DOMAIN}/recipe/set_param", "entry_id": other.entry_id,
        "key": "p_hold_power", "value": 10,
    })
    res = await ws.receive_json()
    assert res["success"] is False and res["error"]["code"] == "recipe_param_no_recipe"
    assert recipes.overrides == {**before, "p_hold_power": 70.0}
    assert other_recipes.overrides == {}
