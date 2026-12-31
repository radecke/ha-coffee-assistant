"""Bean and brew profile dialogs (1.7.0b2): the websocket command
``coffee_assistant/choices``, the service ``rename_bean`` and
``delete_bean`` with ``delete_recipes``.

All beans, recipes and profiles here are invented.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import time
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import ServiceValidationError  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    BEANS_STORAGE_KEY,
    DOMAIN,
    RECIPES_STORAGE_KEY,
    STORAGE_KEY,
)
from custom_components.coffee_assistant.profiles import BUILTINS, parse_profile  # noqa: E402
from test_device_mode import HOLD, Device, _register, _station as _device_station  # noqa: E402
from test_integration import OPTIONS, Scale, _setup, mock_plug  # noqa: E402
from test_pressure_profiles_ha import PRESSURE_PROFILE, _setup_p  # noqa: E402
from test_profiles_ha import _setup_profiles, _tare, tclock  # noqa: E402, F401
from test_throttle_ha import Pump, _shot  # noqa: E402
from test_recipes import _attrs, _call, _eid, _flush, _restart, _select, _store  # noqa: E402

B_OLD, B_TWO, B_NEW = "bean-old", "bean-two", "bean-new"
BEANS = [
    {"id": B_OLD, "name": "Alpha", "note": "washed", "shot_time": 27.0},
    {"id": B_TWO, "name": "Beta"},
    {"id": B_NEW, "name": "Gamma"},
]


def _recipe(rid: str, name: str, bean: str | None, profile: str = "standard") -> dict[str, Any]:
    return {"id": rid, "name": name, "bean": bean, "profile": profile, "ratio": 2.0, "params": {}}


RECIPES = [
    _recipe("r1", "Alpha Morning", B_OLD),
    _recipe("r2", "alpha evening", B_OLD, "blooming"),
    _recipe("r3", "Sunday", B_OLD, "builtin_one_and_done"),
    _recipe("r4", "Beta Morning", B_TWO),
    _recipe("r5", "Alphabet", B_OLD),
]


def _iso(day: int, hour: int = 7) -> str:
    return datetime(2026, 12, day, hour, tzinfo=UTC).isoformat()


async def _station(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    entry,
    *,
    beans: list[dict[str, Any]] = BEANS,
    recipes: list[dict[str, Any]] = RECIPES,
    active: str | None = None,
    brews: list[dict[str, Any]] | None = None,
) -> Any:
    _store(
        hass_storage, BEANS_STORAGE_KEY.format(entry.entry_id),
        {"beans": {}, "definitions": [dict(b) for b in beans]},
    )
    _store(
        hass_storage, RECIPES_STORAGE_KEY.format(entry.entry_id),
        {"recipes": [dict(r) for r in recipes], "active": active},
    )
    if brews is not None:
        _store(
            hass_storage, STORAGE_KEY.format(entry.entry_id),
            {"brews": brews, "brew_count": len(brews), "coffee_total": 0.0}, 2,
        )
    hass.config_entries.async_update_entry(entry, options=dict(OPTIONS))
    await _setup(hass, entry)
    return entry.runtime_data


async def _choices(
    hass: HomeAssistant, hass_ws_client, type_: str = "choices", **data: Any
) -> dict[str, Any]:
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/{type_}", **data})
    msg = await ws.receive_json()
    assert msg["success"], msg
    return msg["result"]


def _by(items: list[dict[str, Any]], key: str = "id") -> dict[str, dict[str, Any]]:
    return {item[key]: item for item in items}


def _use(item: dict[str, Any]) -> tuple[int, str | None]:
    return item["uses"], item["last_used"]


def _refused(err: pytest.ExceptionInfo) -> str:
    return err.value.translation_key


# ------------------------------------------------------------ groups


def test_every_built_in_pump_profile_has_a_group() -> None:
    from custom_components.coffee_assistant.websocket import _profile_group

    assert {p.key: _profile_group(p) for p in BUILTINS} == {
        "standard": "power",
        "soft_preinfusion": "power",
        "blooming": "flow",
        "allonge": "flow",
        "lever": "power",
        "target_time": "power",
        "classic_9_bar": "pressure",
        "lever_9_6_bar": "pressure",
    }


def _phases(*pumps: Any) -> Any:
    return parse_profile(
        {"label": "X", "type": "pro", "phases": [
            {"name": f"P{i}", "duration": 10, "pump": pump} for i, pump in enumerate(pumps)
        ]},
        pressure=True,
    )


def test_the_last_phase_decides_the_group() -> None:
    from custom_components.coffee_assistant.websocket import _profile_group

    flow = {"target": "flow", "flow": 2.0, "pressure": 8}
    pressure = {"target": "pressure", "pressure": 6, "flow": 3}
    assert _profile_group(_phases(100, flow)) == "flow"
    assert _profile_group(_phases(flow, pressure)) == "pressure"
    assert _profile_group(_phases(pressure, 60)) == "power"
    assert _profile_group(_phases(flow, 0)) == "power"  # ends with a pause


# ------------------------------------------------------------ the answer


async def test_choices_lists_the_select_options_and_beans(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    await _station(hass, hass_storage, entry)
    select = _eid(hass, "select", "pump_profile")
    result = await _choices(hass, hass_ws_client, entity_id=select, language="de")
    profiles = result["profiles"]
    assert [p["label"] for p in profiles] == _attrs(hass, select)["options"]
    assert result["entry_id"] == entry.entry_id and result["max_pressure"] is None
    by_id = _by(profiles)
    # Scale only: no built-in pressure profiles, so no empty pressure group.
    assert {p["group"] for p in profiles} == {"power", "flow", "pourover"}
    standard = by_id["standard"]
    assert standard["method"] == "espresso" and standard["builtin"] is True
    assert standard["unavailable"] is None and standard["definition"]["standard"] is True
    assert standard["recipes"] == 3 and _use(standard) == (0, None)
    pour = by_id["builtin_one_and_done"]
    assert pour["method"] == pour["group"] == "pourover" and pour["phases"] == []
    assert pour["definition"]["pours"] and pour["recipes"] == 1
    for item in profiles:
        if item["method"] == "espresso":
            one = await _choices(
                hass, hass_ws_client, "profile", entity_id=select, label=item["id"], language="de",
            )
            assert item["definition"] == one["profile"]
            assert item["phases"] == [p["name"] for p in one["profile"]["phases"]]
            assert item["name"] == one["profile"]["name"]
            for key in ("pump_min", "full_flow", "model_min"):
                assert result[key] == one[key]
    beans = _by(result["beans"])
    assert [b["name"] for b in result["beans"]] == ["Alpha", "Beta", "Gamma"]
    assert _use(beans[B_NEW]) == (0, None) and beans[B_NEW]["recipes"] == []
    assert {r["id"]: (r["method"], r["follows_rename"]) for r in beans[B_OLD]["recipes"]} == {
        "r1": ("espresso", True), "r2": ("espresso", True),
        "r3": ("pourover", False), "r5": ("espresso", False),
    }
    assert result["bean_name"] == {
        "max": 60, "reserved": ["keine", "none", "unavailable", "unknown"],
    }
    # Also by entry_id, or without a target (one station).
    assert (await _choices(hass, hass_ws_client, entry_id=entry.entry_id))["beans"]
    assert (await _choices(hass, hass_ws_client))["beans"]
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/choices", "entry_id": "nope"})
    assert (await ws.receive_json())["error"]["code"] == "not_found"


async def test_pressure_profiles_with_and_without_a_sensor(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    await _setup_p(hass, entry, mode="observe")
    await _call(hass, "import_profile", {"profile": PRESSURE_PROFILE})
    result = await _choices(hass, hass_ws_client)
    by_label = _by(result["profiles"], "label")
    assert result["max_pressure"] == 9.0
    assert by_label["classic_9_bar"]["group"] == "pressure"
    assert by_label["Druck 6"]["group"] == "pressure" and by_label["Druck 6"]["unavailable"] is None
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != "pressure_sensor"}
    )
    await hass.async_block_till_done()
    result = await _choices(hass, hass_ws_client)
    by_label = _by(result["profiles"], "label")
    assert result["max_pressure"] is None and "classic_9_bar" not in by_label
    assert by_label["Druck 6"]["unavailable"] == "needs_pressure_sensor"


# ------------------------------------------------------------ counting


def _brew_record(n: int, day: int, **data: Any) -> dict[str, Any]:
    return {"id": f"b{n}", "start": _iso(day), "duration": 25.0, "yield": 36.0, **data}


def _kept(bean_id: str | None = None, profile: str | None = None) -> dict[str, Any]:
    facts = None if profile is None else {"id": profile, "label": profile}
    return {"secured": True, "bean_id": bean_id, "profile": facts}


MIX = [
    # By id (the name it had then does not matter).
    _brew_record(1, 1, bean="Former Name", analysis=_kept(B_OLD, "blooming")),
    _brew_record(2, 5, bean="Alpha", analysis=_kept(B_OLD, "blooming")),
    _brew_record(3, 3, bean="Alpha", analysis=_kept(B_OLD, "standard")),
    # Older brews: bean and profile by their current names.
    _brew_record(4, 2, bean="alpha", throttle={"profile": "blooming"}),
    _brew_record(5, 6, bean="Beta", method="pourover", profile_name="One and Done"),
    _brew_record(6, 7, bean="Beta", method="pourover",
                 analysis=_kept(B_TWO, "builtin_one_and_done")),
    # Count for none: a deleted bean or profile, no reference, no profile ran.
    _brew_record(7, 8, bean="Alpha", analysis=_kept("gone-bean", "u-gone")),
    _brew_record(8, 8, bean=None, throttle={"profile": "Deleted Profile"}),
    _brew_record(9, 9, bean="Nobody"),
    _brew_record(10, 9, analysis=_kept(None, None), throttle={"profile": "standard"}),
]


async def test_uses_and_last_use_from_the_stored_brews(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    station = await _station(hass, hass_storage, entry, brews=[dict(b) for b in MIX])

    async def counts() -> tuple[dict, dict]:
        result = await _choices(hass, hass_ws_client)
        return (
            {k: _use(v) for k, v in _by(result["beans"]).items()},
            {k: _use(v) for k, v in _by(result["profiles"]).items() if v["uses"]},
        )

    beans, profiles = await counts()
    assert beans == {B_OLD: (4, _iso(5)), B_TWO: (2, _iso(7)), B_NEW: (0, None)}
    assert profiles == {
        "blooming": (3, _iso(5)), "standard": (1, _iso(3)),
        "builtin_one_and_done": (2, _iso(7)),
    }
    # After a rename the brews with the id stay, the one with the old name not.
    await _call(hass, "rename_bean", {"bean": B_OLD, "name": "Delta"})
    beans, _ = await counts()
    assert beans[B_OLD] == (3, _iso(5))
    # A deleted brew no longer counts.
    station.brews.async_delete("b2")
    await hass.async_block_till_done()
    beans, profiles = await counts()
    assert beans[B_OLD] == (2, _iso(3)) and profiles["blooming"] == (2, _iso(2))


async def test_a_brew_with_the_scale_only_counts_its_bean(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock: Clock, hass_ws_client
) -> None:
    station = await _station(hass, hass_storage, entry, recipes=[])
    await _select(hass, _eid(hass, "select", "bean"), "Beta")
    scale = Scale(station, clock)
    scale.weigh_dose(16.0)
    scale.shot()
    await hass.async_block_till_done()
    assert len(station.brews.brews) == 1
    result = await _choices(hass, hass_ws_client)
    assert _by(result["beans"])[B_TWO]["uses"] == 1
    # Without a relay start the brew keeps no pump profile: none is counted.
    assert not any(p["uses"] for p in result["profiles"])


@pytest.mark.parametrize("stage", ["switch", "pump", "pressure_sensor", "device_mode"])
async def test_a_brew_of_each_stage_counts_its_profile(
    hass: HomeAssistant, entry, tclock, hass_ws_client, stage: str  # noqa: F811
) -> None:
    if stage == "switch":  # a machine switch, no pump control
        await _setup_profiles(hass, entry, profile="soft_preinfusion", pump=False)
        station, used = entry.runtime_data, "soft_preinfusion"
    elif stage == "pump":
        await _setup_profiles(hass, entry, profile="soft_preinfusion")
        station, used = entry.runtime_data, "soft_preinfusion"
    elif stage == "pressure_sensor":
        station = await _setup_p(hass, entry, profile="classic_9_bar", pump_min=10.0)
        used = "classic_9_bar"
    else:
        station = await _device_station(hass, entry, HOLD)
        _register(hass, entry)
        Device(hass)
        used = station.autostop.throttle.profiles.library.get(HOLD["label"]).id
    mock_plug(hass)
    pump = None if stage == "switch" else Pump(hass, step=2.0)
    scale = Scale(station, tclock)
    _tare(scale)
    await _shot(hass, scale, tclock, pump=pump, seconds=120.0)
    assert len(station.brews.brews) == 1
    result = await _choices(hass, hass_ws_client)
    profiles = _by(result["profiles"])
    assert profiles[used]["uses"] == 1
    assert profiles[used]["last_used"] == station.brews.last["start"]
    assert sum(p["uses"] for p in result["profiles"]) == 1


async def test_counting_5000_brews_is_quick(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    brews = [
        _brew_record(
            i, 1 + i % 28, bean="Alpha",
            **({"analysis": _kept(B_OLD, "blooming")} if i % 2 else
               {"throttle": {"profile": "standard"}}),
        )
        for i in range(5000)
    ]
    await _station(hass, hass_storage, entry, brews=brews)
    ws = await hass_ws_client(hass)
    started = time.perf_counter()
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/choices"})
    msg = await ws.receive_json()
    seconds = time.perf_counter() - started
    print(f"choices with 5000 brews: {seconds * 1000:.1f} ms")
    assert _by(msg["result"]["beans"])[B_OLD]["uses"] == 5000
    assert seconds < 1.0


# ------------------------------------------------------------ rename


def test_bean_suffix() -> None:
    from custom_components.coffee_assistant.recipes import bean_suffix

    assert bean_suffix("Alpha Morning", "alpha") == " Morning"
    assert bean_suffix("Big Alpha Morning", "Big Alpha") == " Morning"
    assert bean_suffix("Alphabet", "Alpha") is None
    assert bean_suffix("Alpha", "Alpha") is None
    assert bean_suffix("STRASSE 1 x", "Straße 1") == " x"


async def test_rename_moves_the_recipes_that_start_with_the_name(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    brews = [_brew_record(1, 1, bean="Alpha", analysis=_kept(B_OLD))]
    station = await _station(hass, hass_storage, entry, brews=brews)
    autostop = station.autostop
    recipe = _eid(hass, "select", "recipe")
    bean = _eid(hass, "select", "bean")
    await _select(hass, recipe, "Alpha Morning")
    assert _attrs(hass, recipe)["modified"] is False
    autostop.set_bean_shot_time(autostop.bean_by_id(B_OLD), 33.0)
    states = json.loads(json.dumps(autostop.bean_states))
    response = await _call(hass, "rename_bean", {"bean": "alpha", "name": " Delta "})
    assert response == {
        "bean_id": B_OLD, "name": "Delta", "skipped_recipes": [],
        "renamed_recipes": [
            {"recipe_id": "r1", "old_name": "Alpha Morning", "name": "Delta Morning"},
            {"recipe_id": "r2", "old_name": "alpha evening", "name": "Delta evening"},
        ],
    }
    assert [r["name"] for r in autostop.recipes.all] == [
        "Delta Morning", "Delta evening", "Sunday", "Beta Morning", "Alphabet",
    ]
    # Still chosen and not modified; the entities follow.
    assert hass.states.get(recipe).state == "Delta Morning"
    assert _attrs(hass, recipe)["modified"] is False
    assert hass.states.get(bean).state == "Delta"
    assert _attrs(hass, bean)["options"] == ["Delta", "Beta", "Gamma"]
    # Id, note, target shot time and runtime state stay; brews keep the name.
    after = autostop.bean_by_id(B_OLD)
    assert (after["note"], after["shot_time"]) == ("washed", 33.0)
    assert autostop.bean_states == states
    assert station.brews.last["bean"] == "Alpha"
    await _restart(hass, entry)
    autostop = entry.runtime_data.autostop
    assert autostop.bean_by_id(B_OLD)["name"] == "Delta"
    assert autostop.bean_by_id(B_OLD)["shot_time"] == 33.0
    assert autostop.recipes.find("r1")["name"] == "Delta Morning"


async def test_rename_skips_recipes_with_a_taken_or_too_long_name(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    long = "Alpha " + "x" * 50
    recipes = [
        _recipe("r1", "Alpha Morning", B_OLD),
        _recipe("r2", "Delta Morning", B_TWO),
        _recipe("r3", long, B_OLD),
        _recipe("r4", "Alpha Noon", B_OLD),
        _recipe("r5", "Alpha Other", B_TWO),  # another bean's: stays
    ]
    name = "Delta Special"
    await _station(hass, hass_storage, entry, recipes=recipes)
    response = await _call(hass, "rename_bean", {"bean": B_OLD, "name": "Delta"})
    assert [r["recipe_id"] for r in response["renamed_recipes"]] == ["r3", "r4"]
    assert response["skipped_recipes"] == [
        {"recipe_id": "r1", "name": "Alpha Morning", "reason": "recipe_name_taken"}
    ]
    response = await _call(hass, "rename_bean", {"bean": B_OLD, "name": name})
    assert [r["recipe_id"] for r in response["renamed_recipes"]] == ["r4"]
    assert response["skipped_recipes"] == [
        {"recipe_id": "r3", "name": "Delta " + "x" * 50, "reason": "recipe_name_too_long"}
    ]
    names = [r["name"] for r in entry.runtime_data.autostop.recipes.all]
    assert names == [
        "Alpha Morning", "Delta Morning", "Delta " + "x" * 50, "Delta Special Noon", "Alpha Other",
    ]


async def test_a_skipped_recipe_blocks_the_name_it_keeps(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    # "Alpha x" -> "Alpha y x", which "Alpha y x" only frees if it can move.
    kept = "Alpha y " + "z" * 51
    recipes = [_recipe("r1", "Alpha " + kept[6:], B_OLD), _recipe("r2", "Alpha " + "z" * 51, B_OLD)]
    await _station(hass, hass_storage, entry, recipes=recipes)
    response = await _call(hass, "rename_bean", {"bean": B_OLD, "name": "Alpha y"})
    assert response["renamed_recipes"] == []
    assert {s["recipe_id"]: s["reason"] for s in response["skipped_recipes"]} == {
        "r1": "recipe_name_too_long", "r2": "recipe_name_taken",
    }
    assert [r["name"] for r in entry.runtime_data.autostop.recipes.all] == [
        r["name"] for r in recipes
    ]


async def test_rename_to_another_spelling(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(hass, hass_storage, entry)
    response = await _call(hass, "rename_bean", {"bean": "Alpha", "name": "ALPHA"})
    assert [r["name"] for r in response["renamed_recipes"]] == ["ALPHA Morning", "ALPHA evening"]
    assert entry.runtime_data.autostop.bean_by_id(B_OLD)["name"] == "ALPHA"
    response = await _call(hass, "rename_bean", {"bean": "ALPHA", "name": "ALPHA"})
    assert response["renamed_recipes"] == response["skipped_recipes"] == []


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("beta", "bean_name_taken"),
        ("None", "bean_name_reserved"),
        ("keine", "bean_name_reserved"),
        ("x" * 61, "bean_name_too_long"),
        ("  ", "bean_name_empty"),
        (None, "bean_name_empty"),
    ],
)
async def test_rename_refuses_bad_names(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, name, key
) -> None:
    await _station(hass, hass_storage, entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "rename_bean", {"bean": B_OLD, "name": name})
    assert _refused(err) == key
    autostop = entry.runtime_data.autostop
    assert [b["name"] for b in autostop.beans] == ["Alpha", "Beta", "Gamma"]
    assert autostop.recipes.all[0]["name"] == "Alpha Morning"


async def test_rename_unknown_bean(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(hass, hass_storage, entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "rename_bean", {"bean": "Nope", "name": "X"})
    assert _refused(err) == "bean_unknown"


async def test_the_options_dialog_renames_the_recipes_too(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(hass, hass_storage, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    for data in ({"next_step_id": "edit_bean"}, {"id": B_OLD},
                 {"name": "Delta", "note": "natural", "shot_time": 27.0}):
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], data)
    assert flow["type"] == "create_entry"
    autostop = entry.runtime_data.autostop
    assert autostop.bean_by_id(B_OLD)["name"] == "Delta"
    assert autostop.bean_by_id(B_OLD)["note"] == "natural"
    assert [r["name"] for r in autostop.recipes.all][:2] == ["Delta Morning", "Delta evening"]


# ------------------------------------------------------------ delete


async def test_delete_without_delete_recipes_is_refused_as_before(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(hass, hass_storage, entry)
    for data in ({"bean_id": B_OLD}, {"bean_id": B_OLD, "delete_recipes": False}):
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "delete_bean", data)
        assert _refused(err) == "bean_in_recipe"
    autostop = entry.runtime_data.autostop
    assert len(autostop.beans) == 3 and len(autostop.recipes.all) == 5
    response = await _call(hass, "delete_bean", {"bean_id": B_NEW})
    assert response == {"bean_id": B_NEW, "name": "Gamma"}


async def test_delete_with_recipes_of_the_active_bean_and_chosen_recipe(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    brews = [_brew_record(1, 1, bean="Alpha", analysis=_kept(B_OLD), recipe_id="r1")]
    station = await _station(hass, hass_storage, entry, brews=brews)
    autostop = station.autostop
    recipe = _eid(hass, "select", "recipe")
    bean = _eid(hass, "select", "bean")
    await _select(hass, recipe, "Alpha Morning")
    assert autostop.bean_id == B_OLD
    stored_brews = json.loads(json.dumps(station.brews.brews))
    response = await _call(
        hass, "delete_bean", {"name": "alpha", "delete_recipes": True}
    )
    assert response == {
        "bean_id": B_OLD, "name": "Alpha",
        "deleted_recipes": [
            {"recipe_id": "r1", "name": "Alpha Morning"},
            {"recipe_id": "r2", "name": "alpha evening"},
            {"recipe_id": "r3", "name": "Sunday"},
            {"recipe_id": "r5", "name": "Alphabet"},
        ],
    }
    assert [r["name"] for r in autostop.recipes.all] == ["Beta Morning"]
    assert autostop.recipes.active_id is None
    assert hass.states.get(recipe).state == "none"
    assert hass.states.get(bean).state == "Gamma"  # the newest remaining
    assert station.brews.brews == stored_brews
    await _flush(hass, entry)
    await _restart(hass, entry)
    assert [r["id"] for r in entry.runtime_data.autostop.recipes.all] == ["r4"]


async def test_delete_keeps_an_unrelated_choice_and_handles_the_last_bean(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(
        hass, hass_storage, entry, beans=BEANS[:2], recipes=[RECIPES[0], RECIPES[3]]
    )
    autostop = entry.runtime_data.autostop
    recipe = _eid(hass, "select", "recipe")
    await _select(hass, recipe, "Beta Morning")
    await _call(hass, "delete_bean", {"bean_id": B_OLD, "delete_recipes": True})
    assert hass.states.get(recipe).state == "Beta Morning"
    await _call(hass, "delete_bean", {"active": True, "delete_recipes": True})
    assert autostop.beans == [] and autostop.recipes.all == []
    assert hass.states.get(_eid(hass, "select", "bean")).state == "none"


async def test_nothing_is_deleted_when_a_check_fails(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _station(hass, hass_storage, entry)
    for data, key in (
        ({"name": "Nope", "delete_recipes": True}, "bean_unknown"),
        ({"name": "Alpha", "bean_id": B_OLD, "delete_recipes": True}, "bean_delete_which"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "delete_bean", data)
        assert _refused(err) == key
    autostop = entry.runtime_data.autostop
    assert len(autostop.beans) == 3 and len(autostop.recipes.all) == 5


# ------------------------------------------------------------ old stores


async def test_stores_load_and_stay_unchanged(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    await _station(hass, hass_storage, entry, brews=[dict(b) for b in MIX])
    await _flush(hass, entry)
    before = {
        key: json.loads(json.dumps(hass_storage[key]["data"]))
        for key in (BEANS_STORAGE_KEY.format(entry.entry_id),)
    }
    await _choices(hass, hass_ws_client)
    await _flush(hass, entry)
    for key, data in before.items():
        assert hass_storage[key]["data"] == data
    assert len(entry.runtime_data.brews.brews) == len(MIX)
