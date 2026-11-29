"""Pour-over brew profiles (1.1.0b2, decision 0062): the model and its
validation (each rejection on its own), the read-only built-in profiles
(also as a template), the store (load, save, restart), the websocket
commands, and that the pump profiles and the older stores stay as they were.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from custom_components.coffee_assistant import pourover_profiles as pp
from custom_components.coffee_assistant.pourover_profiles import (
    BUILTIN_PROFILES,
    PourProfileError,
    validate_profile,
    validate_values,
)

GOOD: dict[str, Any] = {
    "name": "My V60",
    "ratio": 16.0,
    "temperature": 94.0,
    "time_min": 150.0,
    "time_max": 180.0,
    "pours": [
        {"start": 0, "share": 0.25, "flow_min": 4, "flow_max": 8},
        {"start": 40, "share": 0.6},
        {"start": 80, "share": 1},
    ],
}


def _fails(code: str, **changes: Any) -> PourProfileError:
    data = {**copy.deepcopy(GOOD), **changes}
    with pytest.raises(PourProfileError) as err:
        validate_profile(data)
    assert err.value.key == code, err.value.key
    return err.value


def _pours(*pours: dict[str, Any]) -> dict[str, Any]:
    return {"pours": list(pours)}


# ------------------------------------------------------------ validation


def test_good_profile_is_stored_rounded() -> None:
    valid = validate_profile({**GOOD, "name": "  Mine ", "ratio": 16.001})
    assert valid["name"] == "Mine" and valid["ratio"] == 16.0
    assert valid["pours"][0] == {"start": 0.0, "share": 0.25, "flow_min": 4.0, "flow_max": 8.0}
    assert valid["pours"][2] == {"start": 80.0, "share": 1.0}
    # A single pour is a profile too.
    one = validate_values({**GOOD, "pours": [{"start": 0, "share": 1}]})
    assert one["pours"] == [{"start": 0.0, "share": 1.0}]


def test_each_rejection_on_its_own() -> None:
    assert _fails("pour_profile_name_empty", name="  ").key
    _fails("pour_profile_name_empty", name=None)
    assert _fails("pour_profile_name_too_long", name="x" * 61).placeholders == {"max": "60"}
    _fails("pour_profile_name_reserved", name="None")
    for field in ("ratio", "temperature", "time_min", "time_max"):
        _fails("pour_profile_number", **{field: "15"})
        _fails("pour_profile_number", **{field: None})
        _fails("pour_profile_number", **{field: True})
        _fails("pour_profile_number", **{field: float("nan")})
    err = _fails("pour_profile_range", ratio=25)
    assert err.placeholders == {"field": "ratio", "min": "10", "max": "20"}
    _fails("pour_profile_range", ratio=9.5)
    _fails("pour_profile_range", temperature=101)
    _fails("pour_profile_range", temperature=69)
    _fails("pour_profile_range", time_min=5)
    _fails("pour_profile_range", time_max=2000)
    err = _fails("pour_profile_step", ratio=15.3)
    assert err.placeholders == {"field": "ratio", "step": "0.5"}
    _fails("pour_profile_step", temperature=93.5)
    _fails("pour_profile_window", time_min=180, time_max=180)
    _fails("pour_profile_window", time_min=200, time_max=180)
    # Pours.
    for pours in (None, "x", [], [{"start": 0, "share": 1}] * 11, {"a": 1}):
        assert _fails("pour_profile_count", pours=pours).placeholders == {"min": "1", "max": "10"}
    _fails("pour_profile_number", pours=["x"])
    _fails("pour_profile_number", **_pours({"share": 1}))  # no start
    _fails("pour_profile_number", **_pours({"start": 0}))  # no share
    err = _fails("pour_profile_number", **_pours({"start": 0, "share": "1"}))
    assert err.placeholders == {"field": "pours[1].share"}
    _fails("pour_profile_range", **_pours({"start": -1, "share": 1}))
    err = _fails("pour_profile_unknown_field", **_pours({"start": 0, "share": 1, "target": 50}))
    assert err.placeholders == {"field": "pours[1].target"}
    _fails("pour_profile_first_start", **_pours({"start": 5, "share": 1}))
    err = _fails(
        "pour_profile_start_order",
        **_pours({"start": 0, "share": 0.5}, {"start": 0, "share": 1}),
    )
    assert err.placeholders == {"n": "2"}
    _fails(
        "pour_profile_start_order",
        **_pours({"start": 0, "share": 0.3}, {"start": 30, "share": 0.6}, {"start": 20, "share": 1}),
    )
    _fails("pour_profile_share_range", **_pours({"start": 0, "share": 0}, {"start": 9, "share": 1}))
    _fails("pour_profile_share_range", **_pours({"start": 0, "share": -0.1}, {"start": 9, "share": 1}))
    _fails("pour_profile_share_range", **_pours({"start": 0, "share": 1.2}))
    err = _fails(
        "pour_profile_share_order",
        **_pours({"start": 0, "share": 0.5}, {"start": 9, "share": 0.5}, {"start": 20, "share": 1}),
    )
    assert err.placeholders == {"n": "2"}
    _fails(  # falling
        "pour_profile_share_order",
        **_pours({"start": 0, "share": 0.5}, {"start": 9, "share": 0.4}, {"start": 20, "share": 1}),
    )
    _fails(  # a pour before the last reaching 100 %
        "pour_profile_share_order",
        **_pours({"start": 0, "share": 1}, {"start": 9, "share": 1}),
    )
    err = _fails("pour_profile_share_last", **_pours({"start": 0, "share": 0.5}))
    assert err.placeholders == {"n": "1"}
    _fails(
        "pour_profile_share_last",
        **_pours({"start": 0, "share": 0.5}, {"start": 9, "share": 0.9}),
    )
    # Flow bands: min < max, within (0, 50], numbers.
    for band in (
        {"flow_min": 8, "flow_max": 4},
        {"flow_min": 5, "flow_max": 5},
        {"flow_min": 0, "flow_max": 5},
        {"flow_min": 1, "flow_max": 51},
        {"flow_min": -2},
        {"flow_max": 60},
    ):
        _fails("pour_profile_flow", **_pours({"start": 0, "share": 1, **band}))
    _fails("pour_profile_number", **_pours({"start": 0, "share": 1, "flow_min": "x"}))
    # One bound alone is fine.
    assert validate_values({**GOOD, **_pours({"start": 0, "share": 1, "flow_max": 6})})


def test_every_error_key_has_a_text_in_all_translations() -> None:
    root = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
    texts = {}
    for path in ("strings.json", "translations/en.json", "translations/de.json"):
        exceptions = json.loads((root / path).read_text())["exceptions"]
        texts[path] = exceptions
        for key in pp.ERROR_KEYS:
            assert exceptions[key]["message"], (path, key)
    assert {k for k in texts["strings.json"] if k.startswith("pour_profile_")} == set(pp.ERROR_KEYS)
    for path in ("translations/en.json", "translations/de.json"):
        assert {k for k in texts[path] if k.startswith("pour_profile_")} == set(pp.ERROR_KEYS)
        for key in pp.ERROR_KEYS:  # same placeholders as the source
            assert set(re.findall(r"{(\w+)}", texts[path][key]["message"])) == set(
                re.findall(r"{(\w+)}", texts["strings.json"][key]["message"])
            ), (path, key)


# -------------------------------------------------------------- built-ins


def test_builtin_profiles_values() -> None:
    by_id = {p["id"]: p for p in BUILTIN_PROFILES}
    assert list(by_id) == ["builtin_one_and_done", "builtin_two_and_done"]
    one, two = by_id["builtin_one_and_done"], by_id["builtin_two_and_done"]
    assert one["name"] == "One and Done" and two["name"] == "Two and Done"
    assert (one["ratio"], one["temperature"], one["time_min"], one["time_max"]) == (15, 93, 120, 150)
    assert (two["ratio"], two["temperature"], two["time_min"], two["time_max"]) == (15, 87, 120, 130)
    assert [p["start"] for p in one["pours"]] == [0, 30, 60]
    assert [p["start"] for p in two["pours"]] == [0, 20, 40, 60]
    assert [(p.get("flow_min"), p.get("flow_max")) for p in one["pours"]] == [
        (5, 10), (5, 10), (9, 10)]
    assert [(p.get("flow_min"), p.get("flow_max")) for p in two["pours"]] == [
        (4, 6), (None, None), (None, None), (None, None)]
    # The shares give Lance's grams at his doses (15 g x 15, 30 g x 15).
    assert pp.targets(one, 15) == [45, 90, 225]
    assert pp.targets(two, 30) == [90, 155, 205, 450]
    assert pp.targets(one, 20, 16) == [64, 128, 320]  # another dose and ratio
    assert [p["share"] for p in one["pours"]][-1] == 1
    for profile in BUILTIN_PROFILES:  # each validates as stored
        assert validate_profile(profile) == {k: v for k, v in profile.items() if k != "id"}


# ------------------------------------------------- store (Home Assistant)

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_recipes import (  # noqa: E402
    _flush,
    _restart,
    _setup_live,
)

from custom_components.coffee_assistant.const import (  # noqa: E402
    DOMAIN,
    POUR_PROFILES_STORAGE_KEY,
    RECIPES_STORAGE_KEY,
)

STORE_1_0_2B2 = json.loads(
    (Path(__file__).parent / "fixtures" / "recipes_store_1.0.2b2.json").read_text()
)
STORE_1_0_2B2.pop("_source")


async def _setup(hass, hass_storage, entry, **extra: Any):
    await _setup_live(hass, hass_storage, entry, recipes=copy.deepcopy(STORE_1_0_2B2), **extra)
    return entry.runtime_data.autostop


async def test_builtins_are_read_only_and_copyable(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    store = (await _setup(hass, hass_storage, entry)).pourover_profiles
    assert [p["name"] for p in store.all] == ["One and Done", "Two and Done"]
    assert store.get("builtin_one_and_done") is store.get("one AND done")
    for ref in ("builtin_one_and_done", "Two and Done"):
        for op in (
            lambda r=ref: store.save(GOOD, r),
            lambda r=ref: store.rename(r, "Other"),
            lambda r=ref: store.delete(r),
        ):
            with pytest.raises(PourProfileError) as err:
                op()
            assert err.value.key == "pour_profile_builtin"
    assert store.user == []
    # A copy is a profile of its own with the same values.
    copy1 = store.duplicate("builtin_two_and_done", "en")
    copy2 = store.duplicate("Two and Done", "de")
    assert copy1["name"] == "Two and Done (copy)" and copy2["name"] == "Two and Done (Kopie)"
    assert copy1["id"] != copy2["id"] and not copy1["id"].startswith("builtin_")
    source = store.get("builtin_two_and_done")
    for key in ("ratio", "temperature", "time_min", "time_max", "pours"):
        assert copy1[key] == source[key]
    copy1["pours"][0]["share"] = 0.5  # a deep copy: the built-in is untouched
    assert source["pours"][0]["share"] == 0.2
    assert store.duplicate("Two and Done", "en")["name"] == "Two and Done (copy 2)"
    store.save({**GOOD, "pours": [{"start": 0, "share": 1}]}, copy1["id"])  # editable
    with pytest.raises(PourProfileError) as err:
        store.duplicate("nope")
    assert err.value.key == "pour_profile_unknown"


async def test_save_rename_delete_rules(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    store = (await _setup(hass, hass_storage, entry)).pourover_profiles

    def _refused(code: str, op) -> None:
        before = copy.deepcopy(store.user)
        with pytest.raises(PourProfileError) as err:
            op()
        assert err.value.key == code, err.value.key
        assert store.user == before

    mine, created = store.save(GOOD)
    assert created and mine["id"] not in {p["id"] for p in BUILTIN_PROFILES}
    # Names: built-in, own, pump profile (Standard, any case), empty.
    _refused("pour_profile_name_taken", lambda: store.save({**GOOD, "name": "one and done"}))
    _refused("pour_profile_name_taken", lambda: store.save({**GOOD, "name": "my v60"}))
    _refused("pour_profile_name_taken", lambda: store.save({**GOOD, "name": "Standard"}))
    _refused("pour_profile_name_empty", lambda: store.save({**GOOD, "name": ""}))
    _refused("pour_profile_range", lambda: store.save({**GOOD, "name": "Fresh", "ratio": 99}))
    # Change: same id and place, name kept without ``name``, own name ok.
    other, _ = store.save({**GOOD, "name": "Second"})
    changed, created = store.save({**GOOD, "name": None, "ratio": 17}, mine["id"])
    assert not created and changed["id"] == mine["id"] and changed["name"] == "My V60"
    assert [p["id"] for p in store.user] == [mine["id"], other["id"]]
    store.save({**GOOD, "name": "MY V60"}, mine["id"])
    _refused("pour_profile_name_taken", lambda: store.save({**GOOD, "name": "Second"}, mine["id"]))
    _refused("pour_profile_unknown", lambda: store.save(GOOD, "nope"))
    # Revision: the draft was loaded at the old one.
    rev = pp.revision(store.get(mine["id"]))
    store.save({**GOOD, "ratio": 15}, mine["id"], rev)
    _refused("pour_profile_revision_conflict", lambda: store.save(GOOD, mine["id"], rev))
    # Rename, by id or name.
    assert store.rename("Second", "Third")["name"] == "Third"
    _refused("pour_profile_name_taken", lambda: store.rename(other["id"], "my v60"))
    _refused("pour_profile_name_empty", lambda: store.rename(other["id"], " "))
    _refused("pour_profile_unknown", lambda: store.rename("nope", "X"))
    # Delete: refused while a recipe uses it.
    store.users_of = lambda pid: ["Recipe A", "Recipe B"] if pid == other["id"] else []
    with pytest.raises(PourProfileError) as err:
        store.delete("Third")
    assert err.value.key == "pour_profile_in_use"
    assert err.value.placeholders == {"name": "Third", "recipes": "Recipe A, Recipe B"}
    assert store.delete(mine["id"])["id"] == mine["id"]
    assert [p["name"] for p in store.user] == ["Third"]
    _refused("pour_profile_unknown", lambda: store.delete(mine["id"]))


async def test_ids_do_not_clash_with_pump_profiles(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    store = autostop.pourover_profiles
    pump_ids = {p.id for p in autostop.throttle.profiles.library.profiles}
    ids = {store.save({**GOOD, "name": f"P{n}"})[0]["id"] for n in range(5)}
    assert len(ids) == 5 and not ids & pump_ids
    assert not ids & {p["id"] for p in BUILTIN_PROFILES}


async def test_survives_a_restart_and_old_stores_stay_as_they_were(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    # No store of pour-over profiles yet (1.0.x / 1.1.0b1): none, the
    # built-ins only; the recipe store loads unchanged.
    assert autostop.pourover_profiles.user == []
    assert autostop.recipes.recipes == STORE_1_0_2B2["recipes"]
    mine, _ = autostop.pourover_profiles.save(GOOD)
    other, _ = autostop.pourover_profiles.save({**GOOD, "name": "Wide", "ratio": 17.5})
    await _flush(hass, entry)
    saved = hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)]
    assert saved["version"] == 1
    assert [p["name"] for p in saved["data"]["profiles"]] == ["My V60", "Wide"]
    assert RECIPES_STORAGE_KEY.format(entry.entry_id) in hass_storage
    await _restart(hass, entry)
    store = entry.runtime_data.autostop.pourover_profiles
    assert store.user == [mine, other]
    assert store.get("My V60")["pours"][0]["flow_max"] == 8.0
    # The pump profile library is as before: none of ours in it.
    labels = entry.runtime_data.autostop.throttle.profiles.library.labels
    assert "My V60" not in labels
    # Unloading the entry flushes a pending change.
    store.save({**GOOD, "name": "Late"})
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert "Late" in [p["name"] for p in hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)]["data"]["profiles"]]


async def test_load_skips_what_no_longer_fits(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    good = {"id": "u1", **validate_profile(GOOD)}
    stored = {
        "profiles": [
            good,
            {**good, "id": "u2"},  # same name as u1
            {**good, "id": "builtin_one_and_done", "name": "Other"},  # id of a built-in
            {**good, "id": "u3", "name": "One and Done"},  # name of a built-in
            {**good, "id": "u4", "name": "Standard"},  # name of a pump profile
            {**good, "id": "u5", "name": "Bad", "ratio": 99},
            {"name": "No id", **validate_values(GOOD)},
            "junk",
            {**good, "id": "u6", "name": "Fine", "pours": [{"start": 0, "share": 1.0}]},
        ]
    }
    hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)] = {
        "version": 1, "minor_version": 1, "key": POUR_PROFILES_STORAGE_KEY.format(entry.entry_id),
        "data": stored,
    }
    store = (await _setup(hass, hass_storage, entry)).pourover_profiles
    assert [p["id"] for p in store.user] == ["u1", "u6"]


async def test_other_garbage_store_is_ignored(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    hass_storage[POUR_PROFILES_STORAGE_KEY.format(entry.entry_id)] = {
        "version": 1, "minor_version": 1, "key": POUR_PROFILES_STORAGE_KEY.format(entry.entry_id),
        "data": {"profiles": "nope"},
    }
    assert (await _setup(hass, hass_storage, entry)).pourover_profiles.user == []


# --------------------------------------------------------------- websocket


async def test_websocket_commands(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    autostop = await _setup(hass, hass_storage, entry)
    ws = await hass_ws_client(hass)
    n = 0

    async def _send(kind: str, **payload: Any) -> dict[str, Any]:
        nonlocal n
        n += 1
        await ws.send_json({"id": n, "type": f"{DOMAIN}/pourover_profile/{kind}", **payload})
        return await ws.receive_json()

    msg = await _send("list")
    assert msg["success"], msg
    profiles = msg["result"]["profiles"]
    assert [(p["name"], p["builtin"]) for p in profiles] == [
        ("One and Done", True), ("Two and Done", True)]
    assert profiles[0]["id"] == "builtin_one_and_done"
    assert profiles[0]["pours"][1] == {
        "start": 30.0, "share": 0.4, "flow_min": 5.0, "flow_max": 10.0}
    assert msg["result"]["limits"]["pours_max"] == 10
    # Built-ins: writing refused, copying fine.
    for kind, extra in (
        ("save", {"profile_id": "builtin_one_and_done", **GOOD}),
        ("rename", {"profile": "One and Done", "name": "X"}),
        ("delete", {"profile": "builtin_two_and_done"}),
    ):
        msg = await _send(kind, **extra)
        assert not msg["success"] and msg["error"]["code"] == "pour_profile_builtin", msg
        assert msg["error"]["translation_key"] == "pour_profile_builtin"
    msg = await _send("duplicate", profile="builtin_one_and_done", language="de")
    assert msg["success"], msg
    copy_entry = msg["result"]["profile"]
    assert copy_entry["name"] == "One and Done (Kopie)" and copy_entry["builtin"] is False
    # Save as new, change with revision, conflict, errors.
    msg = await _send("save", **GOOD)
    assert msg["success"] and msg["result"]["created"] is True, msg
    mine = msg["result"]["profile"]
    assert mine["name"] == "My V60" and mine["builtin"] is False
    msg = await _send("save", profile_id=mine["id"], revision=mine["revision"], **{**GOOD, "name": None, "ratio": 17})
    assert msg["success"] and msg["result"]["created"] is False
    assert msg["result"]["profile"]["ratio"] == 17.0 and msg["result"]["profile"]["name"] == "My V60"
    msg = await _send("save", profile_id=mine["id"], revision=mine["revision"], **GOOD)
    assert msg["error"]["code"] == "pour_profile_revision_conflict"
    msg = await _send("save", **{**GOOD, "name": "Bad", "ratio": 25})
    assert msg["error"]["code"] == "pour_profile_range"
    assert msg["error"]["translation_placeholders"] == {"field": "ratio", "min": "10", "max": "20"}
    msg = await _send("save", name="Empty")
    assert msg["error"]["code"] == "pour_profile_number"
    msg = await _send("save", **{**GOOD, "name": "My V60"})
    assert msg["error"]["code"] == "pour_profile_name_taken"
    assert [p["name"] for p in autostop.pourover_profiles.user] == ["One and Done (Kopie)", "My V60"]
    # Rename and delete.
    msg = await _send("rename", profile=mine["id"], name="Renamed")
    assert msg["success"] and msg["result"]["profile"]["name"] == "Renamed"
    msg = await _send("rename", profile=mine["id"], name="One and Done")
    assert msg["error"]["code"] == "pour_profile_name_taken"
    autostop.pourover_profiles.users_of = lambda pid: ["R"] if pid == mine["id"] else []
    msg = await _send("delete", profile=mine["id"])
    assert msg["error"]["code"] == "pour_profile_in_use"
    assert msg["error"]["translation_placeholders"]["recipes"] == "R"
    autostop.pourover_profiles.users_of = lambda pid: []
    msg = await _send("delete", profile="Renamed")
    assert msg["success"] and msg["result"] == {"deleted": mine["id"]}
    msg = await _send("delete", profile="Renamed")
    assert msg["error"]["code"] == "pour_profile_unknown"
    # Other entry / entity: not found, like the pump profile commands.
    msg = await _send("list", entity_id="select.nope")
    assert not msg["success"]


async def test_pump_profile_commands_are_unchanged(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    """The pump profile list does not show pour-over profiles."""
    autostop = await _setup(hass, hass_storage, entry)
    autostop.pourover_profiles.save(GOOD)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/profile/list"})
    msg = await ws.receive_json()
    assert msg["success"], msg
    names = [p["name"] for p in msg["result"]["profiles"]]
    assert "My V60" not in names and "One and Done" not in names
