"""D347 (1.1.0): a bean is only a bean. Choosing a pump profile, setting the
target ratio, saving the options, exporting a profile and restoring a waiting
ratio run without any influence of the bean; the values older versions stored
per bean (``ratio``, ``ratios``, ``profile``) are read and kept, never used.

Helpers first (they are shared with the other bean tests), then Home Assistant:
profile choice, ratio, mid-brew choices, the options flow without the two fields.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from test_integration import OPTIONS, PLUG, PLUG_ATTRS, _options_step, _setup, _state

from custom_components.coffee_assistant.beans import (
    beans_from_options,
    definitions_of,
    make_bean,
)

# Beans as older versions stored them: a ratio per bean and profile, a pump
# profile (options format of 0.7.0b6 and before: ``ratio`` only).
OLD = {
    "beans": [
        {"id": "b1", "name": "Pacandé", "ratio": 2.7, "note": None},
        {"id": "b2", "name": "Kenia", "ratio": 2.2, "note": None, "profile": "allonge"},
    ]
}

PROFILE = "select.microbalance_pump_profile"
BEAN = "select.microbalance_bean"
RATIO = "number.microbalance_target_ratio"


def test_a_bean_needs_no_ratio_and_the_old_values_are_not_read() -> None:
    beans = beans_from_options(
        {"beans": [*OLD["beans"], {"id": "b3", "name": "Guji", "note": "x", "shot_time": 30.0}]}
    )
    assert beans == [
        {"id": "b1", "name": "Pacandé", "note": None},
        {"id": "b2", "name": "Kenia", "note": None},
        {"id": "b3", "name": "Guji", "note": "x", "shot_time": 30.0},
    ]
    assert make_bean("b9", " New ", " n ", 31.04) == {
        "id": "b9", "name": "New", "note": "n", "shot_time": 31.0,
    }


def test_the_options_keep_the_old_values_of_a_bean_when_it_is_saved() -> None:
    """The options flow saves id, name, note and target shot time; what the
    options held besides (an older version's ``ratio``, ``profile``, ``ratios``)
    is not deleted (D347)."""
    legacy = {"beans": [{"id": "b2", "name": "Kenia", "ratio": 2.2, "profile": "allonge",
                         "ratios": {"allonge": 2.2}, "note": None, "shot_time": 28.0}]}
    edited = [make_bean("b2", "Kenia AA", "fruity", None)]
    assert definitions_of(edited, legacy) == [
        {"id": "b2", "name": "Kenia AA", "note": "fruity", "ratio": 2.2,
         "profile": "allonge", "ratios": {"allonge": 2.2}}
    ]  # the shot time cleared in the form is cleared, the rest stays
    new = [*edited, make_bean("b3", "Guji")]
    assert definitions_of(new, legacy)[1] == {"id": "b3", "name": "Guji", "note": None}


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


def _bean(entry, bean_id: str) -> dict[str, Any]:
    """The bean as the integration sees it."""
    return next(b for b in entry.runtime_data.autostop.beans if b["id"] == bean_id)


async def _setup_beans(hass: HomeAssistant, entry, beans: list, minor: int = 4) -> None:
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    hass.config_entries.async_update_entry(
        entry, options=dict(OPTIONS, stop_switch=PLUG, beans=beans), minor_version=minor
    )
    await _setup(hass, entry)


class _Writes:
    """Counts option writes (each would be applied by the update listener)."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.count = 0
        orig = hass.config_entries.async_update_entry

        def _count(e, **kwargs):
            if e is entry and "options" in kwargs:
                self.count += 1
            return orig(e, **kwargs)

        hass.config_entries.async_update_entry = _count  # type: ignore[method-assign]


async def test_a_profile_choice_with_a_bean_active_sets_no_ratio_and_writes_no_bean(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    """Choosing a pump profile does not take a ratio from the bean and does not
    become the bean's profile (D347)."""
    beans = [{**OLD["beans"][0], "ratios": {"standard": 2.7, "allonge": 5.0}},
             OLD["beans"][1]]
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Pacandé")
    await _set_ratio(hass, 3.3)
    writes = _Writes(hass, entry)
    states = dict(autostop.bean_states)
    for label in ("allonge", "blooming", "standard"):
        await _select(hass, PROFILE, label)
        assert _state(hass, PROFILE) == label and _state(hass, RATIO) == "3.3"
    assert writes.count == 0 and autostop.bean_states == states
    assert "profile" not in _bean(entry, "b1")


async def test_the_ratio_by_hand_writes_nothing_into_the_bean(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_beans(hass, entry, OLD["beans"])
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Kenia")
    writes = _Writes(hass, entry)
    states = dict(autostop.bean_states)
    await _set_ratio(hass, 4.1)
    assert autostop.ratio == 4.1 and writes.count == 0
    assert autostop.bean_states == states
    assert entry.runtime_data.autostop.bean_definitions == OLD["beans"]
    assert "ratio" not in _bean(entry, "b2")


async def test_a_profile_choice_without_a_bean_writes_nothing(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_beans(hass, entry, [])
    await _set_ratio(hass, 2.3)
    writes = _Writes(hass, entry)
    await _select(hass, PROFILE, "allonge")
    assert writes.count == 0 and _state(hass, RATIO) == "2.3"


async def test_the_export_ratio_does_not_look_at_the_bean(
    hass: HomeAssistant, entry, clock
) -> None:
    """``AutoStop.original_ratio`` (duplicate / export of a built-in): the target
    ratio in use, or the chosen recipe's - never a bean's old ratio."""
    beans = [{**OLD["beans"][0], "ratios": {"standard": 2.7, "allonge": 5.0}}]
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Pacandé")
    await _set_ratio(hass, 3.3)
    assert autostop.original_ratio("allonge") == 3.3
    assert autostop.original_ratio("standard") == 3.3


async def _shot_with(hass: HomeAssistant, entry, clock, action) -> dict[str, Any]:
    """One auto-stopped shot (18 g dose); ``action`` runs once mid-brew."""
    from unittest.mock import patch

    from test_integration import Scale, _auto_shot, mock_plug

    from custom_components.coffee_assistant.brew import BREWING

    station = entry.runtime_data
    calls = mock_plug(hass)
    original = station.autostop.feed_sample
    done = False

    def _feed(t: float, weight: float, placed: float | None = None) -> None:
        nonlocal done
        if not done and station.brew_tracker.state == BREWING and weight > 5:
            done = True
            hass.async_create_task(action())
        original(t, weight, placed)

    scale = Scale(station, clock)
    scale.calls = calls
    with patch.object(station.autostop, "feed_sample", _feed):
        assert await _auto_shot(hass, scale, dose=18.0) is not None
    assert done
    return station.autostop.last


async def test_a_hand_ratio_and_a_profile_choice_mid_brew_do_not_involve_the_bean(
    hass: HomeAssistant, entry, clock
) -> None:
    """The ratio set by hand applies at once and the cut uses it; a profile
    chosen during the brew changes no ratio (the old per-bean deferred ratio
    is gone)."""
    beans = [{**OLD["beans"][0], "ratios": {"standard": 2.0, "allonge": 3.0}}]
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Pacandé")
    await _set_ratio(hass, 2.0)
    last = await _shot_with(hass, entry, clock, lambda: _select(hass, PROFILE, "allonge"))
    assert last["target"] == 36.0  # 2.0 x 18 g
    assert _state(hass, PROFILE) == "allonge" and autostop.ratio == 2.0  # not Allongé's 3.0
    last = await _shot_with(hass, entry, clock, lambda: _set_ratio(hass, 2.1))
    assert last["target"] == 37.8  # 2.1 x 18 g, at once
    assert autostop.ratio == 2.1


async def test_the_options_flow_has_no_ratio_and_no_pump_profile_for_a_bean(
    hass: HomeAssistant, entry, clock
) -> None:
    legacy = [{**OLD["beans"][1], "ratios": {"allonge": 2.2}}]
    await _setup_beans(hass, entry, legacy)
    result = await _options_step(hass, entry, "add_bean")
    assert {str(k) for k in result["data_schema"].schema} == {"name", "note", "shot_time"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Guji", "note": "n"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    new = entry.runtime_data.autostop.bean_definitions[-1]
    assert set(new) == {"id", "name", "note"} and new["name"] == "Guji"
    # An edit: the old values of the bean stay in the options (D347).
    result = await _options_step(hass, entry, "edit_bean")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"id": "b2"})
    assert {str(k) for k in result["data_schema"].schema} == {"name", "note", "shot_time"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Kenia AA", "note": "fruity"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    kenia = entry.runtime_data.autostop.bean_definitions[0]
    assert kenia == {**legacy[0], "name": "Kenia AA", "note": "fruity"}
    assert _bean(entry, "b2") == {"id": "b2", "name": "Kenia AA", "note": "fruity"}


async def test_a_ratio_changed_in_the_old_options_moves_no_target(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_beans(hass, entry, OLD["beans"])
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Pacandé")
    await _set_ratio(hass, 2.5)
    beans = [{**OLD["beans"][0], "ratio": 4.4}, OLD["beans"][1]]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "beans": beans})
    await hass.async_block_till_done()
    assert autostop.ratio == 2.5 and autostop.active_bean_name == "Pacandé"


async def test_a_waiting_ratio_after_a_restart_is_the_recipes_not_the_beans(
    hass: HomeAssistant, entry, clock
) -> None:
    beans = [{**OLD["beans"][0], "ratios": {"standard": 2.0, "allonge": 3.0}}]
    await _setup_beans(hass, entry, beans)
    autostop = entry.runtime_data.autostop
    await _select(hass, BEAN, "Pacandé")
    autostop.ratio = 2.0
    autostop._deferred_ratio = 3.0  # noqa: SLF001 - a ratio that waited for a brew end
    assert autostop.settings()["ratio_deferred"] is True
    autostop.async_schedule_save()
    await autostop.async_flush()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.autostop.ratio == 3.0  # the stored waiting value
    assert "ratio_deferred" not in entry.runtime_data.autostop.settings()
