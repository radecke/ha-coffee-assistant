"""1.6.0: all brews are kept, with ratings, analysis values and queries."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.components.frontend import async_panel_exists  # noqa: E402
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import ConfigEntryNotReady  # noqa: E402
from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import stored_brews  # noqa: E402
from custom_components.coffee_assistant import analysis, brew_files  # noqa: E402
from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.brews import merge_rating  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    BREW_STATE_KEY,
    DOMAIN,
    PANEL_URL_PATH,
    SIGNAL_BREW_CHANGE,
    STORAGE_KEY,
)
from custom_components.coffee_assistant.profiles import parse_profile  # noqa: E402
from test_device_mode import HOLD, Device, _register, _station  # noqa: E402
from test_integration import PLUG, Scale, _setup, _setup_autostop, mock_plug  # noqa: E402
from scale_sim import DeviceState  # noqa: E402
from test_pressure_profiles_ha import _drive, _setup_p  # noqa: E402
from test_recipes import R_ESPRESSO  # noqa: E402
from test_switch_latency import _auto_shot  # noqa: E402
from test_throttle_ha import Pump, _relay, _setup_throttle, _shot, tclock  # noqa: E402, F401, F811

PROFILE = [[0.0, 0.0, 0.0], [8.0, 1.0, 0.5], [20.0, 20.0, 1.6], [28.0, 34.0, 1.8], [30.0, 36.0, 0.0]]


def _old_brew(n: int, **extra: Any) -> dict[str, Any]:
    """A brew as 1.5.0 stored it."""
    start = datetime.fromtimestamp(1_700_000_000 + n * 40_000, UTC).isoformat()
    return {
        "id": f"b{n:05d}", "start": start, "duration": 28.0, "dose": 18.0,
        "dose_source": "auto", "yield": 36.0, "ratio": 2.0, "counted_dose": 18.0,
        "bean": None, "target": 36.0, "target_source": "ratio",
        "profile": [list(p) for p in PROFILE], **extra,
    }


def _seed(hass_storage: dict[str, Any], entry: MockConfigEntry, brews: list, **data: Any) -> str:
    key = STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {
        "version": 1, "minor_version": 2, "key": key,
        "data": {"brews": brews, "brew_count": len(brews), "coffee_total": 90.0, **data},
    }
    return key


async def _ws(client: Any, **msg: Any) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


def _curve_key(entry: MockConfigEntry, brew_id: str) -> str:
    return f"coffee_assistant.brew_curves/{entry.entry_id}/{brew_id}"


def _result(start: float, **extra: Any) -> BrewResult:
    return BrewResult(
        start=start, duration=28.0, dose=18.0, yield_g=36.0,
        profile=[list(p) for p in PROFILE], **extra,
    )


# ----------------------------------------------------------------- migration


async def test_migration_keeps_every_brew_and_the_old_store(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(n) for n in range(200)])
    before = json.dumps(hass_storage[key], sort_keys=True)
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    history = entry.runtime_data.brews
    assert len(history.brews) == 200 and history.brew_count == 200
    assert history.coffee_total == 90.0
    stored = stored_brews(hass_storage, entry.entry_id)
    assert stored["migrated"] is True and len(stored["brews"]) == 200
    assert all("profile" not in b and b["points"] == 5 for b in stored["brews"])
    assert hass_storage[_curve_key(entry, "b00000")]["data"]["profile"] == PROFILE
    # Only the newest brews keep their curves in memory.
    assert "profile" not in history.brews[0] and "profile" in history.brews[-1]
    assert (await history.async_full(history.brews[0]))["profile"] == PROFILE
    assert json.dumps(hass_storage[key], sort_keys=True) == before

    # A second start neither reads the old store again nor brings a deleted
    # brew back; a new brew goes on top.
    history.async_delete("b00000")
    history.async_add_result(_result(clock.t))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    history = entry.runtime_data.brews
    assert len(history.brews) == 200 and history.get("b00000") is None
    assert history.brew_count == 201
    assert _curve_key(entry, "b00000") not in hass_storage
    assert _curve_key(entry, history.last["id"]) in hass_storage
    assert json.dumps(hass_storage[key], sort_keys=True) == before


async def test_empty_and_absent_old_store(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed(hass_storage, entry, [], brew_count=7)
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    assert history.brews == [] and history.brew_count == 7
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.brew_count == 7


async def test_damaged_brews_do_not_block_the_others(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed(hass_storage, entry, [
        _old_brew(0), "rubbish", None, {"no": "id"}, _old_brew(1, id="../x"),
        _old_brew(2, profile="garbage", throttle="nonsense"), _old_brew(3),
    ])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    history = entry.runtime_data.brews
    assert [b["id"] for b in history.brews] == ["b00000", "b00002", "b00003"]


async def test_a_damaged_row_stays_in_its_file(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed(hass_storage, entry, [_old_brew(0)])
    await _setup(hass, entry)
    month = stored_brews(hass_storage, entry.entry_id)["months"][0]
    key = f"coffee_assistant.brew_index.{entry.entry_id}.{month}"
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass_storage[key]["data"]["brews"].append({"broken": True})
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    assert [b["id"] for b in history.brews] == ["b00000"]
    history.async_rate("b00000", {"overall": 7}, set_rating=True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert {"broken": True} in hass_storage[key]["data"]["brews"]


async def test_migration_aborted_midway_is_completed_at_the_next_start(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(n) for n in range(20)])
    before = json.dumps(hass_storage[key], sort_keys=True)
    original = brew_files.BrewFiles.async_save_curves
    calls = 0

    async def _crash(self, brew_id, curves):
        nonlocal calls
        calls += 1
        if calls == 8:
            raise OSError("power cut")
        return await original(self, brew_id, curves)

    with patch.object(brew_files.BrewFiles, "async_save_curves", _crash):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass_storage[BREW_STATE_KEY.format(entry.entry_id)]["data"]["migrated"] is False
    assert json.dumps(hass_storage[key], sort_keys=True) == before

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    history = entry.runtime_data.brews
    assert len(history.brews) == 20 and history.brew_count == 20
    assert all(_curve_key(entry, b["id"]) in hass_storage for b in history.brews)
    assert stored_brews(hass_storage, entry.entry_id)["migrated"] is True
    assert json.dumps(hass_storage[key], sort_keys=True) == before


async def test_old_brews_show_only_what_is_proven(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    throttle = {
        "profile": "standard",
        "phases": [[0.0, 0, "a", None], [8.0, 1, "b", "duration"]],
        "flow_phases": [{"phase": 1, "target_flow": 1.5}],
    }
    _seed(hass_storage, entry, [_old_brew(0, bean="Bean", recipe="R", throttle=throttle)])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    result = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]
    row = result["rows"][0]
    assert row["secured"] is False and row["profile"]["rev"] is None
    assert row["set_dose"] is None and row["set_target"] is None and row["values"] is None
    assert row["end"] is None and row["boiler_temperature"] is None
    assert row["bean"] == {"id": None, "name": "Bean"}
    assert [p["type"] for p in row["phases"]] == [None, "flow"]
    assert row["metrics"]["target_deviation"] == 0.0
    assert row["metrics"]["resistance"] is None and row["metrics"]["end_pressure"] is None
    assert row["rating"] is None and row["excluded"] is False


async def test_delete_and_removal_delete_the_curves(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    old = _seed(hass_storage, entry, [_old_brew(0), _old_brew(1)])
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "delete_brew", {"brew_id": "b00000", "entry_id": entry.entry_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert _curve_key(entry, "b00000") not in hass_storage
    assert [b["id"] for b in stored_brews(hass_storage, entry.entry_id)["brews"]] == ["b00001"]
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert old not in hass_storage
    assert not [k for k in hass_storage if "coffee_assistant.brew" in k]


# ------------------------------------------------------------ websocket


async def test_index_pages_curves_and_brews_limit(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _seed(hass_storage, entry, [_old_brew(n) for n in range(230)])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    stations = (await _ws(client, type=f"{DOMAIN}/stations"))["result"]["stations"]
    assert stations == [{"entry_id": entry.entry_id, "title": entry.title}]
    first = (await _ws(client, type=f"{DOMAIN}/brew_index", limit=200))["result"]
    assert first["total"] == 230 and len(first["rows"]) == 200
    assert first["rows"][0]["id"] == "b00229" and first["next"] == "b00030"
    assert "profiles" in first
    rest = (await _ws(client, type=f"{DOMAIN}/brew_index", limit=200, before=first["next"]))["result"]
    assert [r["id"] for r in rest["rows"]] == [f"b{n:05d}" for n in range(29, -1, -1)]
    assert rest["next"] is None and "profiles" not in rest
    unknown = await _ws(client, type=f"{DOMAIN}/brew_index", before="nope")
    assert unknown["error"]["code"] == "not_found"

    curves = (await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=["b00000", "b00229", "nope"]))["result"]
    assert curves["missing"] == ["nope"]
    assert curves["curves"]["b00000"]["profile"] == PROFILE
    assert curves["curves"]["b00000"]["pressure"] is None
    assert curves["curves"]["b00000"]["resistance"] is None
    too_many = await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=["a"] * 26)
    assert too_many["error"]["code"] == "invalid_format"

    brews = (await _ws(client, type=f"{DOMAIN}/brews"))["result"]
    assert len(brews["brews"]) == 230 and "total" not in brews
    assert brews["brews"][0]["points"] == 5 and "profile" not in brews["brews"][0]
    page = (await _ws(client, type=f"{DOMAIN}/brews", limit=3, before="b00005"))["result"]
    assert [b["id"] for b in page["brews"]] == ["b00004", "b00003", "b00002"]
    assert page["total"] == 230
    old = (await _ws(client, type=f"{DOMAIN}/brew", brew_id="b00000"))["result"]["brew"]
    assert old["profile"] == PROFILE and "analysis" not in old and "counted_dose" not in old


async def test_missing_curve_file_is_said(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _seed(hass_storage, entry, [_old_brew(n) for n in range(12)])
    await _setup(hass, entry)
    hass_storage.pop(_curve_key(entry, "b00000"))
    client = await hass_ws_client(hass)
    brew = (await _ws(client, type=f"{DOMAIN}/brew", brew_id="b00000"))["result"]["brew"]
    assert brew["curves_missing"] is True and brew["profile"] == []
    curves = (await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=["b00000"]))["result"]
    assert curves["missing"] == ["b00000"]


async def test_rating_is_stored_patched_cleared_and_pushed(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _seed(hass_storage, entry, [_old_brew(0)])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    one, two = await hass_ws_client(hass), await hass_ws_client(hass)
    assert (await _ws(two, type=f"{DOMAIN}/subscribe_brews"))["success"]

    async def update(**data: Any) -> dict[str, Any]:
        return await _ws(one, type=f"{DOMAIN}/brew_update", brew_id="b00000", **data)

    row = (await update(rating={"overall": 8, "tastes": ["sweet", "bitter"], "note": " fine "}))["result"]["row"]
    assert row["rating"]["overall"] == 8 and row["rating"]["note"] == "fine"
    pushed = (await two.receive_json())["event"]
    assert pushed["change"] == {"kind": "updated", "brew_id": "b00000", "row": row}
    row = (await update(rating={"acidity": 3, "overall": None}))["result"]["row"]
    assert row["rating"]["overall"] is None and row["rating"]["acidity"] == 3
    assert row["rating"]["tastes"] == ["sweet", "bitter"]
    assert (await update(excluded=True))["result"]["row"]["excluded"] is True
    history = entry.runtime_data.brews
    assert history.brew_count == 1 and history.coffee_total == 90.0

    for bad in (
        {"overall": 0}, {"overall": 10}, {"overall": 4.5}, {"overall": True},
        {"overall": "5"}, {"tastes": ["sweet", "sour", "salty"]},
        {"tastes": ["sweet", "sweet"]}, {"tastes": ["spicy"]},
        {"note": "x" * 501}, {"stars": 3},
    ):
        answer = await update(rating=bad)
        assert answer["error"]["code"] == "invalid_format", bad
    unknown = await _ws(one, type=f"{DOMAIN}/brew_update", brew_id="nope", excluded=True)
    assert unknown["error"]["code"] == "not_found"
    assert history.brews[0]["rating"]["acidity"] == 3

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    brew = entry.runtime_data.brews.brews[0]
    assert brew["rating"]["acidity"] == 3 and brew["excluded"] is True
    row = (await update(rating=None, excluded=False))["result"]["row"]
    assert row["rating"] is None and row["excluded"] is False


def test_a_rating_without_a_field_is_no_rating() -> None:
    assert merge_rating({"overall": 3, "tastes": []}, {"overall": None}) is None
    assert merge_rating(None, {"note": "  "}) is None


async def test_a_continued_brew_keeps_rating_and_start_values(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    ended = {
        "start": clock.t, "duration": 200.0, "dose": 15.0, "water": 240.0,
        "ratio": 16.0, "pours": [{"n": 1, "target": 250.0}], "profile": [[0, 0, 0], [200, 240, 0]],
        "recipe": "Filter", "profile_name": "One", "profile_id": "one",
        "temperature": 93, "time_window": {"min": 150, "max": 210},
    }
    brew = history.async_add_pourover(
        ended, facts={"secured": True, "set_dose": 15.0, "set_target": {"type": "ratio", "value": 16}}
    )
    history.async_rate(brew["id"], {"overall": 6}, True, set_rating=True)
    again = history.async_update_pourover(
        {**ended, "duration": 220.0, "water": 251.0, "profile": [[0, 0, 0], [220, 251, 0]]}
    )
    assert again["id"] == brew["id"] and again["rating"]["overall"] == 6
    assert again["excluded"] is True
    assert again["analysis"]["set_dose"] == 15.0
    assert again["analysis"]["metrics"]["target_deviation"] == round(again["yield"] - 250.0, 1)


# ------------------------------------------------------- values of the start


async def test_values_of_the_start_survive_a_reload_mid_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    hass.states.async_set(
        "sensor.boiler", "200.3", {"unit_of_measurement": "°F", "device_class": "temperature"}
    )
    await _setup_autostop(hass, entry, PLUG, 38.0)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "boiler_temperature_entity": "sensor.boiler"}
    )
    await hass.async_block_till_done()
    stop = entry.runtime_data.autostop
    start = clock.t
    stop.brew_bean(start)
    set_ratio = stop.ratio
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.boiler", "unavailable")
    stop = entry.runtime_data.autostop
    stop.brew_bean(start)
    facts = stop.brew_facts(start, None)
    assert facts["boiler_temperature"] == 93.5
    assert facts["set_target"] == {"type": "ratio", "value": set_ratio}
    # A brew started now reads the sensor now.
    later = stop.brew_facts(start + 100, None)
    assert later["boiler_temperature"] is None


def test_the_target_as_set_does_not_depend_on_the_dose() -> None:
    assert analysis.set_target(None, 2.0) == {"type": "ratio", "value": 2.0}
    grams = {"manual": False, "exits": [["volumetric", 36.0]]}
    assert analysis.set_target(grams, 2.0) == {"type": "yield", "value": 36.0}
    assert analysis.set_target({"manual": True}, 2.0) is None
    assert analysis.set_target(None, None) is None


def _profile(label: str, flow: float, exit_weight: float = 36.0, description: str = ""):
    return parse_profile({
        "label": label, "description": description, "type": "pro",
        "phases": [
            {"name": "soak", "duration": 8, "pump": {"target": "power", "power": 30}},
            {"name": "brew", "duration": 40, "pump": {"target": "flow", "flow": flow},
             "targets": [{"type": "volumetric", "value": exit_weight}]},
        ],
    })


def test_a_changed_profile_is_a_new_version_a_renamed_one_not() -> None:
    a = analysis.profile_facts(_profile("A", 1.8), "en")
    renamed = analysis.profile_facts(_profile("B", 1.8, description="x"), "en")
    changed = analysis.profile_facts(_profile("A", 2.2), "en")
    assert a["rev"] == renamed["rev"] and a["rev"] != changed["rev"]
    assert [p["type"] for p in a["phases"]] == ["power", "flow"]


# ------------------------------------------------------------------ metrics


def test_metrics_against_a_hand_computed_shot() -> None:
    # Scale: 1.5 g/s flow from 5 s; pressure rises to 9 bar at 10 s, then
    # falls 0.25 bar/s.
    profile = [[t, max(0.0, (t - 5) * 1.5), 1.5 if t > 5 else 0.0] for t in range(31)]
    pressure = [[t, 0.9 * t if t <= 10 else 9 - 0.25 * (t - 10)] for t in range(31)]
    facts = {"phases": [
        {"type": "power", "setpoint": 30, "unit": "%", "ramp_s": 0, "cap": None, "ramp": False},
        {"type": "flow", "setpoint": 2.0, "unit": "g/s", "ramp_s": 0, "cap": None, "ramp": False},
    ]}
    brew = {
        "duration": 30.0, "yield": 39.5, "target": 36.0,
        "metrics": {"first_drop": 5.0},
        "throttle": {"controlled": True, "phases": [[0.0, 0, "soak", None], [10.0, 1, "brew", "duration"]]},
    }
    curves = {"profile": profile, "pressure": pressure}
    got = analysis.metrics(brew, facts, curves)
    assert got["target_deviation"] == 3.5
    assert got["drip"] == 2.0  # 39.5 - 25 s x 1.5 g/s
    assert got["time_to_peak_pressure"] == 10.0
    assert got["end_pressure"] == 4.0  # 9 - 0.25 * 20
    # Points from first drop + 4 s: t = 10..30, median at t = 20: 6.5 / 1.5.
    assert got["resistance"] == round(6.5 / 1.5, 2)
    # Quarters of 21 points: medians at t = 12 (8.5 bar) and t = 28 (4.5).
    assert got["resistance_drop"] == round(1 - 4.5 / 8.5, 2)
    assert got["profile_deviation"] == {"value": 0.5, "unit": "g/s"}
    first, second = analysis.phases(brew, facts, curves)
    assert (first["duration"], first["water"], first["exit"]) == (10.0, 7.5, "duration")
    assert (second["duration"], second["water"], second["exit"]) == (20.0, 30.0, None)
    assert first["mean_pressure"] == 4.5 and second["mean_pressure"] == 6.5


def test_without_a_basis_a_value_is_empty_never_zero() -> None:
    brew = {"duration": 30.0, "yield": 36.0}
    scale_only = analysis.metrics(brew, None, {"profile": [[0, 0, 0], [30, 36, 1]]})
    assert scale_only["target_deviation"] is None and scale_only["drip"] == 0.0
    assert all(scale_only[k] is None for k in (
        "time_to_peak_pressure", "end_pressure", "resistance", "resistance_drop", "profile_deviation"
    ))
    assert analysis.phases(brew, None, {"profile": []}) == []
    assert all(v is None for v in analysis.metrics({"yield": None}, None, None).values())


def test_a_lost_pressure_sensor_and_gaps() -> None:
    profile = [[t, t * 1.2, 1.2] for t in range(31)]
    lost = {"duration": 30.0, "yield": 36.0, "pressure_lost": 12.0, "metrics": {"first_drop": 2.0}}
    got = analysis.metrics(lost, None, {"profile": profile, "pressure": [[0, 1], [5, 6], [12, 5]]})
    assert got["time_to_peak_pressure"] == 5.0
    assert got["end_pressure"] is None and got["resistance"] is None
    # A gap between pressure points gives no resistance inside it.
    points = analysis.resistance_points(profile, [[0, 6], [10, 6], [20, 6], [21, 6]], 2.0, 30.0)
    assert [p[0] for p in points] == [10, 20, 21]


def test_something_put_on_the_scale_is_no_drip() -> None:
    brew = {"duration": 30.0, "yield": 330.0, "target": 50.0}
    got = analysis.metrics(brew, None, {"profile": [[0, 0, 0], [30, 49, 1]]})
    assert got["drip"] is None and got["target_deviation"] is None


def test_recorded_shots_give_plausible_values() -> None:
    data = json.loads(
        (Path(__file__).parent / "fixtures" / "shots_pressure_flow_2026-12-20.json").read_text()
    )
    for brew in data["brews"]:
        curves = {"profile": brew["profile"], "pressure": brew["pressure"]}
        got = analysis.metrics(brew, None, curves)
        assert got["drip"] is None or 0 <= got["drip"] <= 5, brew["id"]
        assert 0.1 <= got["resistance"] <= 8 and 0 < got["end_pressure"] < 12
        assert -0.5 < got["resistance_drop"] < 1
        assert len(analysis.phases(brew, None, curves)) == len(brew["throttle"]["phases"]) - 1


# -------------------------------------------------------------- live flows


async def test_one_auto_stopped_brew_pushes_no_full_reload_and_the_right_learned(
    hass: HomeAssistant, entry, clock, hass_ws_client
) -> None:
    await _setup_autostop(hass, entry, PLUG, 38.0, latency=0.068)
    station = entry.runtime_data
    changes: list[Any] = []
    async_dispatcher_connect(hass, SIGNAL_BREW_CHANGE.format(entry.entry_id), changes.append)
    client = await hass_ws_client(hass)
    assert (await _ws(client, type=f"{DOMAIN}/subscribe_brews"))["success"]
    assert await _auto_shot(hass, Scale(station, clock)) is not None
    await hass.async_block_till_done()
    assert changes and None not in changes, changes
    assert station.autostop.learned(station.brews.last)
    pushed = None
    for _ in changes:
        pushed = (await client.receive_json())["event"]["change"]
    assert pushed["row"]["learned"] is True


async def test_a_learning_reset_of_many_brews_is_one_message(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_autostop(hass, entry, PLUG, 38.0)
    stop = entry.runtime_data.autostop
    history = entry.runtime_data.brews
    for n in range(8):
        brew = history.async_add_result(_result(clock.t + n * 100))
        stop.async_learn(2.0, 1.0, brew["id"], brew["start"])
    changes: list[Any] = []
    async_dispatcher_connect(hass, SIGNAL_BREW_CHANGE.format(entry.entry_id), changes.append)
    stop.async_reset()
    await hass.async_block_till_done()
    assert changes == [None]


# ------------------------------------------------------------------- panel


async def test_the_sidebar_entry_comes_and_goes_with_the_stations(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    second = MockConfigEntry(domain=DOMAIN, title="Two", options=dict(entry.options))
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    panel = hass.data["frontend_panels"][PANEL_URL_PATH]
    assert panel.require_admin is False
    assert panel.config["card_url"].startswith("/coffee_assistant/coffee-assistant-card.js?v=")
    assert panel.config["_panel_custom"]["name"] == "coffee-assistant-panel"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert async_panel_exists(hass, PANEL_URL_PATH)
    await _disable(hass, entry)
    assert async_panel_exists(hass, PANEL_URL_PATH)
    await _disable(hass, second)
    assert not async_panel_exists(hass, PANEL_URL_PATH)
    assert await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await hass.async_block_till_done()
    assert async_panel_exists(hass, PANEL_URL_PATH)


async def _disable(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_set_disabled_by(
        entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()


def _not_ready() -> Any:
    return patch(
        "custom_components.coffee_assistant.Station",
        side_effect=ConfigEntryNotReady("not yet"),
    )


async def test_a_reload_never_takes_the_sidebar_entry_away(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    with patch(
        "custom_components.coffee_assistant.frontend.async_remove_panel"
    ) as removed:
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        # a reload whose setup fails waits for a retry
        with _not_ready():
            assert not await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.SETUP_RETRY
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    removed.assert_not_called()
    assert async_panel_exists(hass, PANEL_URL_PATH)


@pytest.mark.parametrize("how", ["disable", "delete"])
async def test_the_sidebar_entry_stays_while_a_station_waits_for_a_retry(
    hass: HomeAssistant, entry, clock, how
) -> None:
    await _setup(hass, entry)
    second = MockConfigEntry(domain=DOMAIN, title="Two", options=dict(entry.options))
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    with _not_ready():
        await hass.config_entries.async_reload(second.entry_id)
        await hass.async_block_till_done()
    assert second.state is ConfigEntryState.SETUP_RETRY

    async def _take_away(station: MockConfigEntry) -> None:
        if how == "disable":
            await _disable(hass, station)
        else:
            await hass.config_entries.async_remove(station.entry_id)
            await hass.async_block_till_done()

    await _take_away(entry)
    assert async_panel_exists(hass, PANEL_URL_PATH)
    # the last one, which was never loaded again
    await _take_away(second)
    assert not async_panel_exists(hass, PANEL_URL_PATH)


# ------------------------------------------------------------ hardware stages


async def test_stage_pump_control_keeps_the_profile_that_ran(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    station = entry.runtime_data
    await _shot(hass, Scale(station, tclock), tclock, pump=Pump(hass, step=2.0))
    brew = station.brews.last
    assert brew is not None
    client = await hass_ws_client(hass)
    result = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]
    row = result["rows"][0]
    assert row["secured"] is True and row["profile"]["id"] == "target_time"
    rev = row["profile"]["rev"]
    assert result["profiles"][rev]["definition"]
    assert row["set_target"] == {"type": "ratio", "value": 2.0}
    assert row["set_dose"] is not None or row["dose"] == 18.0
    assert row["end"] == "target"
    assert row["phases"] and row["phases"][0]["type"] == "power"
    assert row["metrics"]["drip"] is not None
    assert row["metrics"]["end_pressure"] is None and row["pressure_points"] is None


    assert [v["key"] for v in row["values"]]
    curves = (await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=[row["id"]]))["result"]
    got = curves["curves"][row["id"]]
    assert got["power"] and got["pressure"] is None and got["resistance"] is None
    summary = (await _ws(client, type=f"{DOMAIN}/brews"))["result"]["brews"][0]
    assert summary["profile_phase_count"] == len(result["profiles"][rev]["definition"]["phases"])


async def test_stage_pressure_sensor_gives_pressure_rows(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    station = await _setup_p(hass, entry, profile="classic_9_bar", pump_min=0.0)
    pump = Pump(hass, step=1.0)
    scale = Scale(station, tclock)
    # A brew from before the sensor was used: the history is mixed.
    station.brews.async_add_result(_result(tclock.t - 5000))
    scale.weigh_dose(18.0)
    station.async_set_brew_ready(True)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = tclock.t

    def _pressure(s: float, _pump: Pump) -> float:
        return min(8.0, s)

    await _drive(
        hass, scale, tclock, pump, seconds=25, pressure=_pressure,
        weight=lambda s: max(0.0, s - 5) * 1.5,
    )
    scale.frozen = scale.timer()
    scale.status(DeviceState.TIMER_PAUSE)
    scale.run(8, 31.0)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(station.brews.brews) == 2
    client = await hass_ws_client(hass)
    rows = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]["rows"]
    new = max(rows, key=lambda r: r["start"])
    old = min(rows, key=lambda r: r["start"])
    assert new["pressure_points"] > 10 and old["pressure_points"] is None
    assert new["metrics"]["end_pressure"] > 1
    assert new["metrics"]["time_to_peak_pressure"] is not None
    assert new["metrics"]["resistance"] > 0
    assert new["phases"][0]["type"] == "pressure"
    assert old["metrics"]["end_pressure"] is None and old["phases"] == []


async def test_stage_device_mode_gives_the_same_rows(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    station = await _station(hass, entry, HOLD)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    device = Device(hass)
    scale = Scale(station, tclock)
    scale.weigh_dose(18.0)
    station.async_set_brew_ready(True)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = tclock.t
    await _drive(
        hass, scale, tclock, pump, seconds=20, pressure=lambda s, p: min(6.0, s),
        weight=lambda s: max(0.0, s - 5) * 1.5,
    )
    assert ("select", "select.pump_mode", "pressure") in device.calls
    scale.frozen = scale.timer()
    scale.status(DeviceState.TIMER_PAUSE)
    scale.run(8, 23.0)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    row = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]["rows"][0]
    assert row["profile"]["rev"] and row["phases"][0]["type"] == "pressure"
    assert row["phases"][0]["setpoint"] == 6.0
    assert row["metrics"]["end_pressure"] == 6.0 and row["pressure_points"] > 10


# ------------------------------------------- back to 1.5.0 and up again


@pytest.fixture
def old_file(hass_storage: dict[str, Any]):
    """The mocked storage has no files: stamp and hash of the old store come
    from its mocked content; ``touch`` changes only the stamp."""
    touched = [0]

    async def _stamp(self, key):
        if key not in hass_storage:
            return None
        return [len(json.dumps(hass_storage[key])), touched[0]]

    async def _digest(self, key):
        return json.dumps(hass_storage[key], sort_keys=True)

    with patch.object(brew_files.BrewFiles, "async_old_stamp", _stamp), patch.object(
        brew_files.BrewFiles, "async_old_digest", _digest
    ):
        yield lambda: touched.__setitem__(0, touched[0] + 1)


def _old_version_brews(hass_storage, key: str, *new: dict[str, Any], **data: Any) -> None:
    """What 1.5.0 does to its store: newest at the end, at most 200."""
    stored = hass_storage[key]["data"]
    stored["brews"] = [*stored["brews"], *new][-200:]
    stored["brew_count"] += len(new)
    stored["coffee_total"] += sum(b["counted_dose"] for b in new)
    stored.update(data)


async def _restart(hass: HomeAssistant, entry, between) -> Any:
    assert await hass.config_entries.async_unload(entry.entry_id)
    between()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry.runtime_data.brews


async def test_brews_of_the_earlier_version_are_taken_over_once(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file, hass_ws_client
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(n) for n in range(5)])
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    # In 1.6: one deleted, one rated and corrected, one new.
    history.async_delete("b00001")
    history.async_rate("b00002", {"overall": 9}, set_rating=True)
    history.async_add_result(_result(clock.t + 10_000_000))
    count, coffee = history.brew_count, history.coffee_total
    assert (count, coffee) == (6, 108.0)

    def _back_and_forth() -> None:
        hass_storage[key]["data"]["brews"][2]["dose"] = 99.0  # changed in 1.5.0
        _old_version_brews(
            hass_storage, key, _old_brew(7, counted_dose=17.0), _old_brew(6),
            active={"state": "stale"}, pour_active={"session": {}},
        )

    before = None

    def _between() -> None:
        nonlocal before
        _back_and_forth()
        before = json.dumps(hass_storage[key], sort_keys=True)

    history = await _restart(hass, entry, _between)
    ids = [b["id"] for b in history.brews]
    assert "b00001" not in ids and ids[:6] == ["b00000", "b00002", "b00003", "b00004", "b00006", "b00007"]
    assert history.brew_count == count + 2 and history.coffee_total == coffee + 35.0
    rated = history.get("b00002")
    assert rated["rating"]["overall"] == 9 and rated["dose"] == 18.0
    taken = history.get("b00007")
    assert taken["analysis"]["secured"] is False and taken["metrics"]["first_drop"]
    assert _curve_key(entry, "b00007") in hass_storage
    assert history.take_active() is None and history.take_pour_active() is None
    assert json.dumps(hass_storage[key], sort_keys=True) == before

    # Another start: nothing again.
    history = await _restart(hass, entry, lambda: None)
    assert history.brew_count == count + 2 and len(history.brews) == 7
    # Back a second time, after deleting a taken-over brew here.
    history.async_delete("b00006")
    history = await _restart(
        hass, entry, lambda: _old_version_brews(hass_storage, key, _old_brew(8))
    )
    ids = [b["id"] for b in history.brews]
    assert "b00008" in ids and "b00006" not in ids and "b00001" not in ids
    assert history.brew_count == count + 3 and history.coffee_total == coffee + 53.0


async def test_an_unchanged_or_only_touched_old_store_is_not_parsed(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(0)], active=None)
    await _setup(hass, entry)
    with patch.object(brew_files.BrewFiles, "async_read_old", side_effect=AssertionError):
        history = await _restart(hass, entry, lambda: None)
        history = await _restart(hass, entry, old_file)  # a restored file, same content
    assert [b["id"] for b in history.brews] == ["b00000"]
    # An older copy of the old store (a partial restore) brings nothing back.
    history.async_delete("b00000")
    history = await _restart(
        hass, entry, lambda: hass_storage[key]["data"].update(coffee_total=1.0)
    )
    assert history.brews == [] and history.brew_count == 1 and history.coffee_total == 90.0


async def test_brews_dropped_by_the_earlier_version_stay_and_count_by_id(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(n) for n in range(200)], brew_count=500)
    await _setup(hass, entry)
    history = await _restart(
        hass, entry, lambda: _old_version_brews(hass_storage, key, _old_brew(300), _old_brew(301))
    )
    assert len(history.brews) == 202 and history.get("b00000") is not None
    assert history.brew_count == 502 and history.coffee_total == 126.0


@pytest.mark.parametrize("fail_on", ["curves", "month", "state"])
async def test_an_aborted_takeover_counts_every_brew_once(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file, fail_on: str
) -> None:
    key = _seed(hass_storage, entry, [_old_brew(0)])
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    _old_version_brews(hass_storage, key, _old_brew(1), _old_brew(2))
    save_curves = brew_files.BrewFiles.async_save_curves
    save = brew_files.CheckedStore.async_save
    calls = 0

    async def _curves(self, brew_id, curves):
        nonlocal calls
        calls += 1
        if fail_on == "curves" and calls == 2:
            raise OSError("power cut")
        return await save_curves(self, brew_id, curves)

    async def _save(self, data):
        if fail_on == "month" and ".brew_index." in self.key:
            raise OSError("power cut")
        if fail_on == "state" and ".brew_state." in self.key:
            raise OSError("power cut")
        return await save(self, data)

    with patch.object(brew_files.BrewFiles, "async_save_curves", _curves), patch.object(
        brew_files.CheckedStore, "async_save", _save
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    history = entry.runtime_data.brews
    assert [b["id"] for b in history.brews] == ["b00000", "b00001", "b00002"]
    assert history.brew_count == 3 and history.coffee_total == 126.0


async def test_an_old_store_created_after_a_fresh_start_is_taken_over(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    history.async_add_result(_result(clock.t))
    history = await _restart(hass, entry, lambda: _seed(hass_storage, entry, [_old_brew(1)]))
    assert len(history.brews) == 2 and history.brew_count == 2


async def test_the_recipe_counters_are_not_counted_twice(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, old_file
) -> None:
    rid = R_ESPRESSO["id"]
    recipes_key = f"coffee_assistant.recipes.{entry.entry_id}"
    key = _seed(hass_storage, entry, [_old_brew(0, recipe=R_ESPRESSO["name"], recipe_id=rid)])
    hass_storage[recipes_key] = {
        "version": 1, "minor_version": 2, "key": recipes_key,
        "data": {"recipes": [R_ESPRESSO], "active": None},
    }
    await _setup(hass, entry)
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.usage_of(rid)["uses"] == 1

    def _back() -> None:
        _old_version_brews(hass_storage, key, _old_brew(1, recipe=R_ESPRESSO["name"], recipe_id=rid))
        # 1.5.0 counted its brew in the same recipe store.
        hass_storage[recipes_key]["data"]["usage"][rid]["uses"] += 1

    history = await _restart(hass, entry, _back)
    assert len(history.brews) == 2
    assert entry.runtime_data.autostop.recipes.usage_of(rid)["uses"] == 2


async def test_stamp_and_hash_of_a_real_file(hass: HomeAssistant, tmp_path: Path) -> None:
    files = brew_files.BrewFiles(hass, "x")
    with patch.object(brew_files.BrewFiles, "_dir", return_value=tmp_path):
        assert await files.async_old_stamp("old") is None
        (tmp_path / "old").write_text("one")
        stamp, digest = await files.async_old_stamp("old"), await files.async_old_digest("old")
        assert stamp[0] == 3 and digest
        os.utime(tmp_path / "old", ns=(1, 1))
        assert await files.async_old_stamp("old") != stamp
        assert await files.async_old_digest("old") == digest
