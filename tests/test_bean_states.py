"""D347 (1.1.0): the beans' old runtime values are carried, never used.

Older versions kept a bean's pump profile and its ratio per profile in the
integration's bean store (``AutoStop.bean_states``) and mirrored a ``ratio`` in
the options. Since 1.1.0 a bean is only a bean: those values are ignored and
neither written nor deleted - old options and an old bean file load without a
write; the store keeps only what is still used, the target shot time set with
the number. Pure helpers first, then Home Assistant: nothing written for
bean, profile and ratio choices, the options flow, services, diagnostics.
"""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.coffee_assistant.beans import (
    beans_from_options,
    beans_with_state,
    parse_bean_states,
    pruned_states,
    with_shot_time,
)

B1 = "01KAXK3G2B3V7C8N9P0Q1R2S3T"
B2 = "01KAXK5M7D8E9F0G1H2J3K4L5M"
B3 = "01KAXK7Q9R0S1T2U3V4W5X6Y7Z"
LIVE_070 = {
    "tail_seconds": 3,
    "beans": [
        # Own profile Allongé: ``ratio`` is its Allongé ratio (5.0).
        {"id": B1, "name": "Pacandé", "ratio": 5.0, "note": None,
         "profile": "allonge", "ratios": {"standard": 2.7, "allonge": 5.0},
         "ratio_written": 5.0},
        {"id": B2, "name": "Kenia", "ratio": 2.2, "note": "fruity",
         "shot_time": 28.0, "ratios": {"standard": 2.2}, "ratio_written": 2.2},
        # No Standard ratio: its ``ratio`` stays as it was.
        {"id": B3, "name": "Lungo-Bohne", "ratio": 3.0, "note": None,
         "profile": "allonge", "ratios": {"allonge": 3.0, "blooming": 2.4},
         "ratio_written": 3.0},
    ],
}
# The options stay as they are (D347: nothing is migrated or cleaned).
DEFINITIONS = LIVE_070["beans"]
STATES = {
    B1: {"ratios": {"standard": 2.7, "allonge": 5.0}, "profile": "allonge", "base": 2.7},
    B2: {"ratios": {"standard": 2.2}, "base": 2.2},
    B3: {"ratios": {"allonge": 3.0, "blooming": 2.4}, "profile": "allonge", "base": 3.0},
}



pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from test_integration import OPTIONS, PLUG, PLUG_ATTRS, _options_step, _setup, _state

from custom_components.coffee_assistant.const import BEANS_STORAGE_KEY

PROFILE = "select.microbalance_pump_profile"
BEAN = "select.microbalance_bean"
RATIO = "number.microbalance_target_ratio"


async def _setup_live(hass: HomeAssistant, entry, minor: int = 4) -> None:
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    hass.config_entries.async_update_entry(
        entry,
        options=dict(OPTIONS, stop_switch=PLUG, beans=LIVE_070["beans"]),
        minor_version=minor,
    )
    await _setup(hass, entry)


async def _select(hass: HomeAssistant, entity_id: str, option: str) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True
    )
    await hass.async_block_till_done()


async def _set_ratio(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": RATIO, "value": value}, blocking=True
    )
    await hass.async_block_till_done()


class _EntryWrites:
    """Every ``async_update_entry`` for the entry (options or not)."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.calls: list[dict[str, Any]] = []
        orig = hass.config_entries.async_update_entry

        def _count(e, **kwargs):
            if e is entry:
                self.calls.append(kwargs)
            return orig(e, **kwargs)

        hass.config_entries.async_update_entry = _count  # type: ignore[method-assign]


def _bean_file(hass_storage: dict[str, Any], entry) -> dict[str, Any]:
    return hass_storage[BEANS_STORAGE_KEY.format(entry.entry_id)]["data"]["beans"]


async def _flush(hass: HomeAssistant, entry) -> None:
    """Write the delayed saves now (as unload / HA stop do; the test loop's
    clock does not run the stores' delay)."""
    await entry.runtime_data.autostop.async_flush()
    await hass.async_block_till_done()


async def _restart(hass: HomeAssistant, entry) -> None:
    await _flush(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()








def test_old_runtime_values_are_carried_by_the_parser_and_not_read() -> None:
    assert parse_bean_states(STATES) == STATES  # kept whole, so a save keeps them
    beans = beans_with_state({"beans": LIVE_070["beans"]}, STATES)
    assert [set(b) for b in beans] == [
        {"id", "name", "note"}, {"id", "name", "note", "shot_time"}, {"id", "name", "note"},
    ]
    assert beans == beans_from_options(LIVE_070)


def test_the_shot_time_set_at_runtime_wins_while_the_options_stay_and_keeps_the_rest() -> None:
    options = {"beans": LIVE_070["beans"]}
    states = with_shot_time(STATES, beans_from_options(options)[1], 31.0, LIVE_070["beans"][1])
    assert states[B2] == {**STATES[B2], "shot_time": 31.0, "shot_time_base": 28.0}
    assert states[B1] == STATES[B1] and STATES[B2].get("shot_time") is None
    bean = beans_with_state(options, states)[1]
    assert bean["shot_time"] == 31.0
    changed = {"beans": [LIVE_070["beans"][0], {**LIVE_070["beans"][1], "shot_time": 29.0}]}
    assert beans_with_state(changed, states)[1]["shot_time"] == 29.0  # the options win


def test_the_states_of_deleted_beans_are_dropped() -> None:
    assert pruned_states(STATES, beans_from_options(LIVE_070)[:2]) == {B1: STATES[B1], B2: STATES[B2]}



def _seed_bean_file(hass_storage, entry) -> None:
    key = BEANS_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"beans": STATES}}


async def test_old_options_and_bean_file_load_and_nothing_is_written(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed_bean_file(hass_storage, entry)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    hass.config_entries.async_update_entry(
        entry, options=dict(OPTIONS, stop_switch=PLUG, beans=LIVE_070["beans"]), minor_version=4
    )
    writes = _EntryWrites(hass, entry)
    await _setup(hass, entry)
    autostop = entry.runtime_data.autostop
    assert hass.states.get(BEAN).attributes["options"] == ["Pacandé", "Kenia", "Lungo-Bohne"]
    assert _state(hass, BEAN) == "Lungo-Bohne"  # the newest
    assert [b["name"] for b in autostop.beans] == ["Pacandé", "Kenia", "Lungo-Bohne"]
    assert autostop.beans[1]["shot_time"] == 28.0
    assert autostop.bean_states == STATES
    assert [c for c in writes.calls if "options" in c] == []  # setup wrote no options
    assert entry.runtime_data.autostop.bean_definitions == LIVE_070["beans"]
    await _flush(hass, entry)
    assert _bean_file(hass_storage, entry) == STATES
    # No pump profile and no ratio came from a bean: a fresh target ratio.
    assert _state(hass, PROFILE) == "standard" and _state(hass, RATIO) == "0.0"


async def test_choices_write_neither_the_options_nor_the_old_bean_values(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed_bean_file(hass_storage, entry)
    await _setup_live(hass, entry)
    writes = _EntryWrites(hass, entry)
    await _select(hass, BEAN, "Pacandé")
    await _select(hass, PROFILE, "blooming")
    await _set_ratio(hass, 2.9)
    await _select(hass, BEAN, "Kenia")
    await _select(hass, PROFILE, "allonge")
    await _select(hass, BEAN, "Pacandé")
    assert _state(hass, PROFILE) == "allonge" and _state(hass, RATIO) == "2.9"
    assert writes.calls == []
    assert entry.runtime_data.autostop.bean_definitions == LIVE_070["beans"]
    await _restart(hass, entry)
    assert _bean_file(hass_storage, entry) == STATES  # not one old value touched
    await _setup(hass, entry)
    assert _state(hass, PROFILE) == "allonge" and _state(hass, RATIO) == "2.9"


async def test_options_flow_one_write_keeps_the_old_values_and_deletes_the_state(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed_bean_file(hass_storage, entry)
    await _setup_live(hass, entry)
    result = await _options_step(hass, entry, "edit_bean")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"id": B1})
    assert {str(k) for k in result["data_schema"].schema} == {"name", "note", "shot_time"}
    writes = _EntryWrites(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Pacandé", "note": "new"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert len(writes.calls) == 1
    assert entry.runtime_data.autostop.bean_definitions[0] == {**LIVE_070["beans"][0], "note": "new"}
    assert entry.runtime_data.autostop.bean_definitions[1:] == LIVE_070["beans"][1:]
    assert entry.runtime_data.autostop.bean_states == STATES
    # Deleted in the options flow: its state is gone too, one write.
    writes.calls.clear()
    result = await _options_step(hass, entry, "delete_bean")
    await hass.config_entries.options.async_configure(result["flow_id"], {"id": B3})
    await hass.async_block_till_done()
    assert len(writes.calls) == 1
    assert B3 not in entry.runtime_data.autostop.bean_states
    await _flush(hass, entry)
    assert set(_bean_file(hass_storage, entry)) == {B1, B2}
    assert _bean_file(hass_storage, entry)[B1] == STATES[B1]


async def test_services_add_bean_accepts_ratio_and_profile_and_ignores_them(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed_bean_file(hass_storage, entry)
    await _setup_live(hass, entry)
    autostop = entry.runtime_data.autostop
    await _select(hass, PROFILE, "blooming")
    await _set_ratio(hass, 2.6)
    resp = await hass.services.async_call(
        "coffee_assistant", "add_bean",
        {"name": "Guji", "ratio": 9.9, "profile": "No-Such-Profile", "shot_time": 31},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    new_id = resp["bean_id"]
    assert resp == {"bean_id": new_id, "name": "Guji", "active": True, "shot_time": 31.0}
    assert entry.runtime_data.autostop.bean_definitions[-1] == {"id": new_id, "name": "Guji", "note": None, "shot_time": 31.0}
    assert new_id not in autostop.bean_states
    assert autostop.active_bean_name == "Guji"
    assert _state(hass, PROFILE) == "blooming" and _state(hass, RATIO) == "2.6"
    # Deleting a bean (service): definition and state gone.
    await hass.services.async_call(
        "coffee_assistant", "delete_bean", {"name": "Kenia"}, blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    assert B2 not in autostop.bean_states
    assert [b["id"] for b in entry.runtime_data.autostop.bean_definitions] == [B1, B3, new_id]


async def test_a_deleted_pump_profile_leaves_the_beans_alone(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    _seed_bean_file(hass_storage, entry)
    await _setup_live(hass, entry)
    autostop = entry.runtime_data.autostop
    await hass.services.async_call(
        "coffee_assistant", "import_profile",
        {"profile": {"label": "Mine", "phases": [{"name": "a", "duration": 30, "pump": 80}]}},
        blocking=True, return_response=True,
    )
    await _select(hass, PROFILE, "Mine")
    writes = _EntryWrites(hass, entry)
    await hass.services.async_call(
        "coffee_assistant", "delete_profile", {"label": "Mine"}, blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    assert writes.calls == [] and autostop.bean_states == STATES
    assert _state(hass, PROFILE) == "standard"


async def test_diagnostics_show_both(hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock) -> None:
    from custom_components.coffee_assistant.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    _seed_bean_file(hass_storage, entry)
    await _setup_live(hass, entry)
    autostop = entry.runtime_data.autostop
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["bean_states"] == autostop.bean_states == STATES
    assert diag["entry"]["beans_legacy_options"] == LIVE_070["beans"]
    assert "beans" not in diag["entry"]["options"]
    assert "profile" not in diag["beans"][0] and "ratio" not in diag["beans"][0]
