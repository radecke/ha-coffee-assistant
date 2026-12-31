"""1.6.0 review fixes: values as the shot ran, continued brews, failed and
running writes, damaged start times."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers.storage import Store  # noqa: E402
from homeassistant.util.file import WriteError  # noqa: E402

from conftest import stored_brews  # noqa: E402
from custom_components.coffee_assistant.autostop import AutoStop  # noqa: E402
from custom_components.coffee_assistant import analysis, brews as brews_mod  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from custom_components.coffee_assistant.profiles import PARAM_TARGET_TIME, parse_profile  # noqa: E402
from scale_sim import DeviceState  # noqa: E402
from test_brew_history import _curve_key, _old_brew, _result, _seed, _ws  # noqa: E402
from test_integration import Scale, _setup, mock_plug  # noqa: E402
from test_throttle_ha import Pump, _setup_throttle, _shot, tclock  # noqa: E402, F401


async def _call(hass: HomeAssistant, service: str, data: dict[str, Any]) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)
    await hass.async_block_till_done()


def _target_time(brew: dict[str, Any]) -> float:
    return next(v["value"] for v in brew["analysis"]["values"] if v["key"] == PARAM_TARGET_TIME)


# ------------------------------------------------- values as the shot ran


async def test_target_time_of_the_bean_is_stored_as_the_shot_ran(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    await _call(hass, "add_bean", {"name": "Probe"})
    station = entry.runtime_data
    throttle = station.autostop.throttle
    throttle.set_effective_target_time(25)  # a bean is active: its own time
    assert throttle.effective_target_time() == 25 != throttle.target_time
    original = station.autostop.brew_facts

    def _changed_before_the_store(*args: Any) -> dict[str, Any]:
        throttle.set_effective_target_time(40)  # set for the next shot
        return original(*args)

    station.autostop.brew_facts = _changed_before_the_store
    await _shot(hass, Scale(station, tclock), tclock, pump=Pump(hass, step=2.0))
    brew = station.brews.last
    assert brew["throttle"]["target_time"] == 25
    assert _target_time(brew) == 25


# ------------------------------------------------------ several stop exits


def _two_exits(second: float = 36.0, adjustable: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "label": "Two exits", "x_format": 2,
        "phases": [
            {"name": "pre", "duration": 5, "pump": 50},
            {"name": "main", "duration": 60, "pump": 80, "targets": [
                {"type": "ratio", "value": 2.0}, {"type": "volumetric", "value": second},
            ]},
        ],
    }
    if adjustable:
        data["x_params"] = [
            {"key": "p_ratio", "phase": 1, "field": "targets[0].value"},
            {"key": "p_weight", "phase": 1, "field": "targets[1].value"},
        ]
    return data


async def test_the_set_target_does_not_depend_on_the_weighed_dose(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    await _call(hass, "import_profile", {"profile": _two_exits(), "activate": True})
    station = entry.runtime_data
    scale = Scale(station, tclock)
    targets = []
    for dose in (17.6, 18.4):  # 35.2 g by ratio < 36 g < 36.8 g by ratio
        station.async_set_brew_ready(True)
        await hass.async_block_till_done()
        await _shot(hass, scale, tclock, pump=Pump(hass, step=2.0), dose=dose)
        brew = station.brews.last
        targets.append(brew["analysis"]["set_target"])
        scale.frozen = scale.timer_start = None
        scale.run(5, 0.0)
        scale.status(DeviceState.IDLE)
        scale.run(5, 0.0)
        assert [(v["key"], v["value"]) for v in brew["analysis"]["values"]] == [("p_weight", 36.0)]
        tclock.t += 600
    assert len(station.brews.brews) == 2
    assert targets == [{"type": "ratio", "value": 2.0}] * 2


def test_a_further_stop_exit_still_separates_groups() -> None:
    def facts(second: float, adjustable: bool) -> dict[str, Any]:
        return analysis.profile_facts(parse_profile(_two_exits(second, adjustable)), "en")

    a, b = facts(36.0, True), facts(40.0, True)
    assert a["rev"] == b["rev"]
    assert [v["value"] for v in a["values"]] == [36.0]
    assert [v["value"] for v in b["values"]] == [40.0]
    assert facts(36.0, False)["rev"] != facts(40.0, False)["rev"]


async def test_without_a_set_target_the_first_exit_is_a_value(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)  # no machine switch
    await _call(hass, "import_profile", {"profile": _two_exits(), "activate": True})
    stop = entry.runtime_data.autostop
    stop.brew_bean(clock.t)
    facts = stop.brew_facts(clock.t, {"profile": "Two exits"})
    assert facts["set_target"] is None
    assert sorted(v["key"] for v in facts["values"]) == ["p_ratio", "p_weight"]


# --------------------------------------------------------- continued brews


@pytest.mark.parametrize(("first", "last"), [(None, "target"), ("manual", None)])
async def test_a_continued_brew_gets_its_real_end(
    hass: HomeAssistant, entry, clock, first: str | None, last: str | None
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    brew = history.async_add_result(
        _result(clock.t), facts={"secured": True, "end": first, "set_dose": 18.0}
    )
    again = history.async_add_result(
        dataclasses.replace(_result(clock.t), updated=True),
        facts={"secured": True, "end": last, "set_dose": 20.0},
    )
    assert again["id"] == brew["id"]
    assert again["analysis"]["end"] == last
    assert again["analysis"]["set_dose"] == 18.0  # the start's


async def test_a_hand_stop_is_said_of_one_end_only(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(3, 5.0)
    start = station.brew_tracker.start
    assert start is not None
    station.autostop.hand_stop()
    assert station.autostop.brew_facts(start, None)["end"] == "manual"
    # The timer counted on: the brew's later end is not the hand's.
    assert station.autostop.brew_facts(start, None)["end"] is None


# ----------------------------------------------------------- failed writes


def _failing(kind: str, broken: list[bool]):
    original = Store._async_write_data

    async def _write(self: Store, data: dict) -> None:
        if broken[0] and f".{kind}" in self.key:
            raise WriteError("disk full")
        await original(self, data)

    return patch.object(Store, "_async_write_data", _write)


async def test_curves_that_could_not_be_written_are_written_later(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, caplog
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    broken = [True]
    with _failing("brew_curves", broken):
        first = history.async_add_result(_result(clock.t))
        await hass.async_block_till_done()
        history.async_add_result(_result(clock.t + 100))
        await hass.async_block_till_done()
        assert caplog.text.count("cannot be written; they are kept") == 1
        for i in range(2, 13):  # past the brews held in memory anyway
            history.async_add_result(_result(clock.t + i * 100))
        await hass.async_block_till_done()
        assert (await history.async_curves(history.get(first["id"])))["profile"]
        broken[0] = False
        history.async_add_result(_result(clock.t + 2000))
        await hass.async_block_till_done()
    assert all(_curve_key(entry, b["id"]) in hass_storage for b in history.brews)


async def test_unwritten_data_survives_a_reload(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    history.async_add_result(_result(clock.t - 5000))
    await history.async_flush()
    broken = [True]
    with _failing("brew_curves", broken), _failing("brew_index", broken), \
            _failing("brew_state", broken):
        brew = history.async_add_result(_result(clock.t))
        history.async_rate(brew["id"], {"overall": 7}, set_rating=True)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        broken[0] = False
        await _setup(hass, entry)
        history = entry.runtime_data.brews
        assert history.brew_count == 2
        assert history.get(brew["id"])["rating"]["overall"] == 7
        assert (await history.async_curves(history.get(brew["id"])))["profile"]
        await history.async_flush()
    assert _curve_key(entry, brew["id"]) in hass_storage
    stored = stored_brews(hass_storage, entry.entry_id)
    assert stored["brew_count"] == 2 and stored["brews"][-1]["rating"]["overall"] == 7


@pytest.mark.parametrize("kind", ["brew_index", "brew_state", "brew_profiles"])
async def test_a_failed_file_is_written_at_the_next_save(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, kind: str
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    broken = [True]
    facts = {"profile": {"rev": "r1", "id": "p", "label": "P", "definition": {}}}
    with _failing(kind, broken):
        brew = history.async_add_result(_result(clock.t), facts=facts)
        await asyncio.sleep(1.2)  # the delayed save fails
        await hass.async_block_till_done()
        broken[0] = False
        history.set_timer_run_ended(True)  # any other save
        await asyncio.sleep(1.2)
        await hass.async_block_till_done()
    key = f"coffee_assistant.{kind}.{entry.entry_id}"
    if kind == "brew_index":
        key += "." + brew["start"][:7]
    assert key in hass_storage


async def test_unwritten_curves_are_bounded(
    hass: HomeAssistant, entry, clock, caplog
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    with patch.object(brews_mod, "UNWRITTEN_MAX", 3, create=True), \
            _failing("brew_curves", [True]):
        ids = []
        for i in range(5):
            ids.append(history.async_add_result(_result(clock.t + i * 100))["id"])
            await hass.async_block_till_done()
        assert len(history._pending) == 3  # noqa: SLF001
    assert "are lost" in caplog.text


# --------------------------------------------- writes running at the unload


@pytest.mark.parametrize(
    ("kind", "delete"),
    [
        # A deletion saves its month at once; without it only the unload can
        # wait for the month.
        ("brew_index", False), ("brew_index", True), ("brew_state", True),
        ("brew_profiles", True), ("brew_curves", True),
    ],
)
async def test_a_reload_waits_for_a_running_write(
    hass: HomeAssistant, entry, clock, kind: str, delete: bool
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    old = history.async_add_result(_result(clock.t - 5000))
    rated = history.async_add_result(_result(clock.t - 3000))
    await hass.async_block_till_done()
    await history.async_flush()
    original = Store._async_write_data

    async def _slow(self: Store, data: dict) -> None:
        if f".{kind}" in self.key:
            if "data_func" in data:
                data["data"] = data.pop("data_func")()
            await asyncio.sleep(0.4)
        await original(self, data)

    facts = {"profile": {"rev": "r1", "id": "p", "label": "P", "definition": {}}}
    with patch.object(Store, "_async_write_data", _slow):
        brew = history.async_add_result(_result(clock.t), facts=facts)
        history.async_rate(rated["id"], {"overall": 7}, True, set_rating=True)
        if delete:
            history.async_delete(old["id"])
        await asyncio.sleep(1.1)  # the delayed saves have begun
        assert await hass.config_entries.async_reload(entry.entry_id)
        new = entry.runtime_data.brews
        kept = [] if delete else [old["id"]]
        assert [b["id"] for b in new.brews] == [*kept, rated["id"], brew["id"]]
        assert new.brew_count == 3
        assert new.get(rated["id"])["rating"]["overall"] == 7
        assert new.get(rated["id"])["excluded"] is True
        assert "r1" in new.profiles
        assert (await new.async_curves(new.get(brew["id"])))["profile"]
        await asyncio.sleep(0.5)


# ------------------------------------------------------------ damaged start


@pytest.mark.parametrize("start", ["missing", None, "zzz"])
async def test_a_brew_without_a_usable_start_blocks_nothing(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client, start
) -> None:
    _seed(hass_storage, entry, [_old_brew(0), _old_brew(1)])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    month = stored_brews(hass_storage, entry.entry_id)["months"][0]
    key = f"coffee_assistant.brew_index.{entry.entry_id}.{month}"
    assert await hass.config_entries.async_unload(entry.entry_id)
    row = hass_storage[key]["data"]["brews"][0]
    if start == "missing":
        del row["start"]
    else:
        row["start"] = start
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    history = entry.runtime_data.brews
    assert history.find_start("nope") is None
    assert history.last["id"] == "b00001"
    history.async_add_result(dataclasses.replace(_result(clock.t), updated=True))
    client = await hass_ws_client(hass)
    page = (await _ws(client, type=f"{DOMAIN}/brew_index", limit=2))["result"]
    rest = (await _ws(client, type=f"{DOMAIN}/brew_index", before=page["next"]))["result"]
    assert [r["id"] for r in rest["rows"]] == ["b00000"]
    # Saving its month keeps it in the file.
    history.async_rate("b00001", {"overall": 5}, set_rating=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.get("b00000") is not None


# ------------------------------------------------------- what is handed over

HANDOVER = "coffee_assistant_brew_handover"


async def test_a_failed_setup_keeps_what_was_handed_over(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup(hass, entry)
    broken = [True]
    with _failing("brew_", broken):
        brew = entry.runtime_data.brews.async_add_result(_result(clock.t))
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        with patch.object(AutoStop, "async_load", side_effect=ValueError("x")):
            assert not await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        broken[0] = False
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    history = entry.runtime_data.brews
    assert [b["id"] for b in history.brews] == [brew["id"]]
    await history.async_flush()
    assert HANDOVER not in hass.data or not hass.data[HANDOVER]
    assert _curve_key(entry, brew["id"]) in hass_storage
    assert [b["id"] for b in stored_brews(hass_storage, entry.entry_id)["brews"]] == [brew["id"]]


async def test_a_successful_flush_clears_an_older_handover(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    hass.data.setdefault(HANDOVER, {})[entry.entry_id] = {"state": {"brew_count": 0}}
    await entry.runtime_data.brews.async_flush()
    assert entry.entry_id not in hass.data[HANDOVER]


async def test_the_oldest_unwritten_curves_are_dropped(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    with patch.object(brews_mod, "UNWRITTEN_MAX", 3), _failing("brew_curves", [True]):
        ids = []
        for i in range(6):  # each save tries an older one again: they rotate
            ids.append(history.async_add_result(_result(clock.t + i * 100))["id"])
            await hass.async_block_till_done()
        assert sorted(history._pending) == sorted(ids[-3:])  # noqa: SLF001


# ------------------------------------------------ one brew in two month files


async def _copied(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, other: str, **copy_fields: Any
) -> tuple[str, str, str]:
    """A brew, unloaded, listed in its month file and in ``other``."""
    await _setup(hass, entry)
    brew = entry.runtime_data.brews.async_add_result(_result(clock.t))
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    prefix = f"coffee_assistant.brew_index.{entry.entry_id}."
    own, key = prefix + brew["start"][:7], prefix + other
    data = json.loads(json.dumps(hass_storage[own]))
    data["key"] = key
    data["data"]["brews"][0].update(copy_fields)
    hass_storage[key] = data
    state = hass_storage[f"coffee_assistant.brew_state.{entry.entry_id}"]["data"]
    state["months"] = sorted([*state["months"], other])
    return brew["id"], own, key


def _rows(hass_storage: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return hass_storage[key]["data"]["brews"]


@pytest.mark.parametrize("other", ["2001-01", "2099-01"])
async def test_a_brew_in_two_month_files_keeps_its_rating(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, other: str
) -> None:
    brew_id, own, copy_key = await _copied(hass, hass_storage, entry, clock, other)
    await _setup(hass, entry)
    assert [b["id"] for b in _rows(hass_storage, own)] == [brew_id]
    assert _rows(hass_storage, copy_key) == []
    entry.runtime_data.brews.async_rate(brew_id, {"overall": 7}, set_rating=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.get(brew_id)["rating"]["overall"] == 7
    assert _rows(hass_storage, own)[0]["rating"]["overall"] == 7


async def test_the_newer_rating_of_two_copies_wins(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    brew_id, own, _ = await _copied(
        hass, hass_storage, entry, clock, "2001-01",
        rating={"overall": 8, "tastes": []}, rated_at=2_000_000_000.0,
    )
    _rows(hass_storage, own)[0].update(rating={"overall": 3, "tastes": []}, rated_at=1_000.0)
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    assert history.get(brew_id)["rating"]["overall"] == 8
    assert _rows(hass_storage, own)[0]["rating"]["overall"] == 8
    # The time of the change stays in the files.
    client = await hass_ws_client(hass)
    for command in ("brews", "brew"):
        result = (await _ws(client, type=f"{DOMAIN}/{command}"))["result"]
        assert "rated_at" not in json.dumps(result)


async def test_the_copy_stays_until_the_brew_s_own_file_is_written(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    brew_id, own, copy_key = await _copied(
        hass, hass_storage, entry, clock, "2001-01", rating={"overall": 8, "tastes": []}
    )
    month = own.rsplit(".", 1)[1]
    broken = [True]
    with _failing(f"brew_index.{entry.entry_id}.{month}", broken):
        await _setup(hass, entry)
        history = entry.runtime_data.brews
        assert history.get(brew_id)["rating"]["overall"] == 8
        history._mark("2001-01")  # noqa: SLF001 - any save of the other month
        await history.async_flush()
        assert _rows(hass_storage, copy_key)[0]["rating"]["overall"] == 8
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.get(brew_id)["rating"]["overall"] == 8
    assert _rows(hass_storage, own)[0]["rating"]["overall"] == 8
    assert _rows(hass_storage, copy_key) == []


async def test_a_deleted_brew_does_not_come_back_from_a_copy(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    brew_id, own, copy_key = await _copied(hass, hass_storage, entry, clock, "2001-01")
    broken = [True]
    with _failing(f"brew_index.{entry.entry_id}.{own.rsplit('.', 1)[1]}", broken):
        await _setup(hass, entry)
        history = entry.runtime_data.brews
        broken[0] = False
        history.async_delete(brew_id)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.brews == []
