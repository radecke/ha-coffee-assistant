"""Heat for steam after the brew (1.3.0, decision 0081): the options flow's
steam switch, the recipe field ``steam_after_brew`` (chosen, modified, saved,
discarded, restart, a recipe from before without it), the websocket command
``coffee_assistant/recipe/set_steam`` and the switching at the end of a brew.

Two steam switch ids everywhere (nothing is hard-wired to one installation).
The brew harness is the Brew switch's (``test_brew_switch``): basic mode,
frames every 0.2 s on a controlled clock.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import Bench, _setup, basic_clock, put  # noqa: E402, F401
from test_brew_switch import (  # noqa: E402
    BASIC_SWITCH,
    mock_machine,
    no_timer_entry,
    pour,
    press,
    shown,
    weigh,
)
from test_integration import DETECTION, PLUG, PLUG_ATTRS  # noqa: E402
from test_recipes import _eid, _store  # noqa: E402

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import autostop as autostop_mod  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_STEAM_SWITCH,
    DOMAIN,
    RECIPES_STORAGE_KEY,
)
from custom_components.coffee_assistant.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from custom_components.coffee_assistant.recipes import (  # noqa: E402
    RecipeError,
    make_recipe,
    parse_recipe,
)

STEAMS = ["switch.espresso_steam", "switch.boiler_steam_mode"]
STEAM_ATTRS = {"friendly_name": "Steam"}
RECIPE_ID = "01KSTEAM000000000000000001"


# ------------------------------------------------------------------ helpers


def _steam(hass: HomeAssistant, steam: str, state: str = "off") -> None:
    hass.states.async_set(steam, state, STEAM_ATTRS)


def track_steam(hass: HomeAssistant, station: Any, steam: str, handler: Any = None):
    """Record every ``switch.turn_on`` of ``steam`` with what the station was
    doing at that moment (brews booked, tracker state); everything else goes
    on to the service that was registered before."""
    previous = hass.services.async_services_internal()["switch"]["turn_on"]
    seen: list[dict[str, Any]] = []

    async def _turn_on(call: ServiceCall) -> None:
        ids = call.data.get("entity_id")
        ids = [ids] if isinstance(ids, str) else list(ids or [])
        if steam in ids:
            seen.append(
                {
                    "brews": station.brews.brew_count,
                    "tracker": station.brew_tracker.state,
                }
            )
            if handler is not None:
                await handler(call)
            else:
                hass.states.async_set(steam, "on", STEAM_ATTRS)
            return
        data = previous.schema(dict(call.data)) if previous.schema else dict(call.data)
        result = hass.async_run_hass_job(
            previous.job, ServiceCall(hass, "switch", "turn_on", data, call.context)
        )
        if result is not None:
            await result

    hass.services.async_register("switch", "turn_on", _turn_on)
    return seen


def chosen_recipe(station: Any, *, steam: bool) -> None:
    """A recipe "Espresso" chosen, with or without the steam value stored."""
    recipes = station.autostop.recipes
    recipes.save("Espresso")
    if steam:
        recipes.set_steam(True)
        recipes.save()
    assert recipes.steam_recipe_value() is steam


async def station_for(
    hass: HomeAssistant,
    clock: Clock,
    steam: str | None,
    *,
    plug: bool = True,
    timer: bool = False,
    steam_on: bool = True,
):
    """A station (Brew switch; ``timer``: a timer entity starts the brews, no
    machine switch) with the steam switch option and a chosen recipe."""
    set_scale_entities(hass)
    options: dict[str, Any] = dict(DETECTION)
    if steam is not None:
        options[CONF_STEAM_SWITCH] = steam
        _steam(hass, steam)
    if plug:
        hass.states.async_set(PLUG, "off", PLUG_ATTRS)
        options["stop_switch"] = PLUG
    entry = basic_entry(**options) if timer else no_timer_entry(**options)
    await _setup(hass, entry)
    station = entry.runtime_data
    on_calls, off_calls = mock_machine(hass)
    seen = track_steam(hass, station, steam) if steam else []
    if steam is not None:
        chosen_recipe(station, steam=steam_on)
    else:
        # The recipe says "on" although no steam switch is set up (the
        # option was removed later): nothing may be switched.
        station.autostop.recipes.save("Espresso")
        station.autostop.recipes.recipes[0]["steam_after_brew"] = True
    return entry, station, Bench(hass, clock, station), seen, on_calls, off_calls


async def run_until_cut(hass, clock, bench, off_calls, station) -> float:
    """Start with the Brew switch, pour until the auto-stop cuts, run out the
    tail; returns the weight."""
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    await press(hass, BASIC_SWITCH, True)
    weight, cut_t = 0.0, None
    for i in range(400):
        if cut_t is None and off_calls:
            cut_t = clock.t
        pumping = i * 0.2 > 3 and (cut_t is None or clock.t < cut_t + 1.2)
        if pumping:
            weight += 1.8 * 0.2
        await bench.frame(weight, 1.8 if pumping else 0.0)
        if cut_t is not None and shown(hass) == "off":
            break
    assert cut_t is not None
    await bench.hold(6, weight)
    await hass.async_block_till_done(wait_background_tasks=True)
    return weight


# ------------------------------------------------------------- the option


async def test_options_flow_steam_switch_stored_empty_and_in_diagnostics(
    hass: HomeAssistant,
) -> None:
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["auto_stop"]["steam_switch"] is None  # empty = feature off

    async def _save(extra: dict[str, Any]) -> None:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "detection"}
        )
        assert result["step_id"] == "detection"
        keys = {str(k): k for k in result["data_schema"].schema}
        assert CONF_STEAM_SWITCH in keys
        # An optional switch entity: other domains are refused.
        selector = result["data_schema"].schema[keys[CONF_STEAM_SWITCH]]
        assert selector.config["domain"] == ["switch"]
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {**DETECTION, **extra}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    for steam in STEAMS:
        _steam(hass, steam)
        await _save({CONF_STEAM_SWITCH: steam})
        assert entry.options[CONF_STEAM_SWITCH] == steam
        station = entry.runtime_data
        diag = await async_get_config_entry_diagnostics(hass, entry)
        assert diag["auto_stop"]["steam_switch"] == steam
        assert station.autostop.steam_entity == steam
    await _save({})  # left empty: the option is gone again
    assert CONF_STEAM_SWITCH not in entry.options
    assert entry.runtime_data.autostop.steam_entity is None


# --------------------------------------------------------- the recipe field


@pytest.mark.parametrize("steam", STEAMS)
async def test_field_choose_modify_save_discard(
    hass: HomeAssistant, clock: Clock, steam: str
) -> None:
    _entry, station, _bench, _seen, _on, _off = await station_for(
        hass, clock, steam, steam_on=False
    )
    recipes = station.autostop.recipes
    select = _eid(hass, "select", "recipe")
    # Chosen: the recipe's value (off), not modified; no value without one.
    assert recipes.steam_value() is False and recipes.modified_fields() == []
    attrs = hass.states.get(select).attributes
    assert attrs["steam_switch"] == steam
    assert attrs["steam_after_brew"] is False and attrs["steam_recipe"] is False
    # Set on: runs now, the recipe shows as modified (the select follows).
    assert recipes.set_steam(True) is True
    await hass.async_block_till_done()
    assert recipes.steam_value() is True
    assert recipes.modified_fields() == ["steam_after_brew"]
    attrs = hass.states.get(select).attributes
    assert attrs["modified"] is True and attrs["modified_fields"] == ["steam_after_brew"]
    assert attrs["steam_after_brew"] is True and attrs["steam_recipe"] is False
    # Back to the recipe's value: no longer modified.
    recipes.set_steam(False)
    assert recipes.modified_fields() == [] and recipes.steam_value() is False
    # Discard: choosing the recipe again.
    recipes.set_steam(True)
    recipes.select("Espresso")
    assert recipes.steam_value() is False and recipes.modified_fields() == []
    # Save takes it over.
    recipes.set_steam(True)
    recipes.save()
    assert recipes.modified_fields() == [] and recipes.steam_recipe_value() is True
    assert recipes.active["steam_after_brew"] is True
    # Turned off over a recipe that has it on: stored absent, not False.
    recipes.set_steam(False)
    assert recipes.modified_fields() == ["steam_after_brew"]
    recipes.save()
    assert "steam_after_brew" not in recipes.active
    # Save as new carries the current value; the old recipe is untouched.
    recipes.set_steam(True)
    new, created = recipes.save("Second")
    assert created and new["steam_after_brew"] is True
    assert recipes.find("Espresso").get("steam_after_brew") is None
    # No recipe: no value (cannot be set either).
    recipes.select(None)
    assert recipes.steam_value() is None and recipes.modified_fields() == []


async def test_field_survives_restart_and_override_too(
    hass: HomeAssistant, clock: Clock, hass_storage: dict[str, Any]
) -> None:
    steam = STEAMS[0]
    entry, station, _bench, _seen, _on, _off = await station_for(hass, clock, steam)
    recipes = station.autostop.recipes
    recipes.set_steam(False)  # a change by hand over the saved "on"
    await station.autostop.async_flush()
    stored = hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)]["data"]
    assert stored["recipes"][0]["steam_after_brew"] is True
    assert stored["steam_override"] is False
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.steam_recipe_value() is True
    assert recipes.steam_value() is False
    assert recipes.modified_fields() == ["steam_after_brew"]
    recipes.select("Espresso")
    await entry.runtime_data.autostop.async_flush()
    assert "steam_override" not in hass_storage[RECIPES_STORAGE_KEY.format(entry.entry_id)][
        "data"
    ]


@pytest.mark.parametrize("steam", STEAMS)
async def test_old_recipe_without_the_field_is_off(
    hass: HomeAssistant, clock: Clock, hass_storage: dict[str, Any], steam: str
) -> None:
    """A store written before 1.3.0: no key anywhere, nothing migrated."""
    set_scale_entities(hass)
    _steam(hass, steam)
    entry = no_timer_entry(**DETECTION, **{CONF_STEAM_SWITCH: steam})
    entry.add_to_hass(hass)
    old = {
        "id": RECIPE_ID, "name": "Old", "bean": None, "profile": "standard",
        "ratio": 2.0, "params": {},
    }
    _store(hass_storage, RECIPES_STORAGE_KEY.format(entry.entry_id),
           {"recipes": [old], "active": RECIPE_ID})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert recipes.active["id"] == RECIPE_ID
    assert recipes.steam_recipe_value() is False and recipes.steam_value() is False
    assert "steam_after_brew" not in recipes.modified_fields()
    # Junk in the field is off, too; only a real true counts.
    for junk in ("true", 1, None, False):
        assert "steam_after_brew" not in parse_recipe({**old, "steam_after_brew": junk})
    assert parse_recipe({**old, "steam_after_brew": True})["steam_after_brew"] is True
    assert "steam_after_brew" not in make_recipe("i", "n", None, "standard", 2.0, {})


async def test_pour_over_carries_no_steam_value(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, _bench, _seen, _on, _off = await station_for(hass, clock, STEAMS[0])
    recipes = station.autostop.recipes
    assert recipes.steam_value() is True
    # A pour-over profile as the brew profile next to the espresso recipe.
    recipes.choose_pour_profile(station.autostop.pourover_profiles.all[0]["id"])
    assert recipes.steam_value() is None and recipes.steam_recipe_value() is None
    assert "steam_after_brew" not in recipes.modified_fields()
    with pytest.raises(RecipeError) as err:
        recipes.set_steam(False)
    assert err.value.key == "recipe_steam_no_recipe"
    # A pour-over recipe saved from there does not get the field.
    recipes.save("V60")
    assert "steam_after_brew" not in recipes.find("V60")
    assert recipes.steam_value() is None


# ---------------------------------------------------------- websocket command


@pytest.mark.parametrize("steam", STEAMS)
async def test_ws_set_steam_valid_and_every_rejection(
    hass: HomeAssistant, clock: Clock, hass_ws_client, steam: str
) -> None:
    _entry, station, _bench, _seen, _on, _off = await station_for(
        hass, clock, steam, steam_on=False
    )
    select = _eid(hass, "select", "recipe")
    ws = await hass_ws_client(hass)
    n = 0

    async def send(**msg: Any) -> dict[str, Any]:
        nonlocal n
        n += 1
        await ws.send_json({"id": n, "entity_id": select, **msg})
        return await ws.receive_json()

    # The list answer: switch, current and recipe value (+ per recipe).
    listed = await send(type=f"{DOMAIN}/recipes")
    assert listed["success"]
    result = listed["result"]
    assert result["steam_switch"] == steam
    assert result["steam_after_brew"] is False and result["steam_recipe"] is False
    assert result["recipes"][0]["steam_after_brew"] is False

    msg = await send(type=f"{DOMAIN}/recipe/set_steam", value=True)
    assert msg["success"]
    assert msg["result"] == {
        "entry_id": msg["result"]["entry_id"], "value": True,
        "steam_after_brew": True, "steam_recipe": False,
        "modified_fields": ["steam_after_brew"],
    }
    listed = (await send(type=f"{DOMAIN}/recipes"))["result"]
    assert listed["steam_after_brew"] is True and listed["steam_recipe"] is False
    assert "steam_after_brew" in listed["modified_fields"]
    msg = await send(type=f"{DOMAIN}/recipe/set_steam", value=False)
    assert msg["success"] and msg["result"]["modified_fields"] == []

    # Rejections: no recipe chosen; a pour-over profile as the brew profile;
    # a value that is no boolean; no steam switch set up.
    station.autostop.recipes.select(None)
    msg = await send(type=f"{DOMAIN}/recipe/set_steam", value=True)
    assert not msg["success"] and msg["error"]["code"] == "recipe_steam_no_recipe"
    listed = (await send(type=f"{DOMAIN}/recipes"))["result"]
    assert listed["steam_after_brew"] is None and listed["steam_recipe"] is None
    station.autostop.recipes.select("Espresso")
    station.autostop.recipes.choose_pour_profile(
        station.autostop.pourover_profiles.all[0]["id"]
    )
    msg = await send(type=f"{DOMAIN}/recipe/set_steam", value=True)
    assert not msg["success"] and msg["error"]["code"] == "recipe_steam_no_recipe"
    station.autostop.recipes.select("Espresso")
    for bad in ("true", 1, None):
        msg = await send(type=f"{DOMAIN}/recipe/set_steam", value=bad)
        assert not msg["success"] and msg["error"]["code"] == "invalid_format"
    assert station.autostop.recipes.steam_value() is False  # nothing changed


async def test_ws_set_steam_without_the_option_is_refused(
    hass: HomeAssistant, clock: Clock, hass_ws_client
) -> None:
    _entry, station, _bench, _seen, _on, _off = await station_for(hass, clock, None)
    select = _eid(hass, "select", "recipe")
    ws = await hass_ws_client(hass)
    await ws.send_json(
        {"id": 1, "entity_id": select, "type": f"{DOMAIN}/recipe/set_steam", "value": True}
    )
    msg = await ws.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "recipe_steam_no_switch"
    assert msg["error"]["translation_key"] == "recipe_steam_no_switch"
    await ws.send_json({"id": 2, "entity_id": select, "type": f"{DOMAIN}/recipes"})
    listed = (await ws.receive_json())["result"]
    assert listed["steam_switch"] is None
    attrs = hass.states.get(select).attributes
    assert attrs["steam_switch"] is None
    # Without a steam switch the feature does not show anywhere, although the
    # stored recipe says "on" (the option may come back; data untouched).
    assert attrs["steam_after_brew"] is None and attrs["steam_recipe"] is None
    assert listed["steam_after_brew"] is None and listed["steam_recipe"] is None
    assert all("steam_after_brew" not in r for r in listed["recipes"])
    assert listed["modified_fields"] == []
    assert station.autostop.recipes.recipes[0]["steam_after_brew"] is True
    assert station.autostop.recipes.steam_recipe_value() is True


# ------------------------------------------------------------- the switching


@pytest.mark.parametrize("steam", STEAMS)
async def test_auto_stop_turns_steam_on_at_the_cut_before_booking(
    hass: HomeAssistant, clock: Clock, steam: str
) -> None:
    _entry, station, bench, seen, _on, off_calls = await station_for(hass, clock, steam)
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert len(off_calls) == 1
    # Once, while the brew was still running (the cut), before the booking.
    assert seen == [{"brews": 0, "tracker": "brewing"}]
    assert station.brews.brew_count == 1
    assert hass.states.get(steam).state == "on"


@pytest.mark.parametrize("steam", STEAMS)
async def test_brew_switch_off_turns_steam_on_in_the_capture_tail(
    hass: HomeAssistant, clock: Clock, steam: str
) -> None:
    _entry, station, bench, seen, _on, off_calls = await station_for(hass, clock, steam)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    weight = await pour(bench, 12)
    assert not seen
    await press(hass, BASIC_SWITCH, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    assert len(seen) == 1 and seen[0]["brews"] == 0  # not after the booking
    await bench.hold(6, weight + 0.3)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 1 and len(seen) == 1  # once per brew


@pytest.mark.parametrize("steam", STEAMS)
async def test_a_stop_the_tracker_sees_turns_steam_on_at_the_end_of_the_run(
    hass: HomeAssistant, clock: Clock, steam: str
) -> None:
    """No machine switch, the scale's timer stopped by hand: the end is the
    tracker's (the capture tail starts), not the booking."""
    _entry, station, bench, seen, _on, _off = await station_for(
        hass, clock, steam, plug=False, timer=True
    )
    await weigh(bench)
    await put(hass, TIMER, "on")
    weight = await pour(bench, 10)
    assert not seen and station.brew_tracker.running
    await put(hass, TIMER, "off")
    await bench.hold(2, weight)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(seen) == 1
    assert seen[0] == {"brews": 0, "tracker": "tail"}
    await bench.hold(8, weight)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 1 and len(seen) == 1


async def test_feature_off_in_the_recipe_switches_nothing(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, bench, seen, _on, off_calls = await station_for(
        hass, clock, STEAMS[0], steam_on=False
    )
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert station.brews.brew_count == 1 and not seen
    assert hass.states.get(STEAMS[0]).state == "off"


async def test_recipe_on_but_no_steam_switch_set_up_switches_nothing(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, bench, _seen, on_calls, off_calls = await station_for(
        hass, clock, None
    )
    assert station.autostop.recipes.active["steam_after_brew"] is True
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert station.brews.brew_count == 1
    assert [c.data["entity_id"] for c in on_calls] == [PLUG]  # only the machine


async def test_no_recipe_chosen_switches_nothing(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, bench, seen, _on, off_calls = await station_for(hass, clock, STEAMS[0])
    station.autostop.recipes.select(None)
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert station.brews.brew_count == 1 and not seen


@pytest.mark.parametrize("start_on", [True, False])
async def test_the_value_at_the_start_decides_not_a_change_during_the_brew(
    hass: HomeAssistant, clock: Clock, start_on: bool
) -> None:
    _entry, station, bench, seen, _on, _off = await station_for(
        hass, clock, STEAMS[0], steam_on=start_on
    )
    recipes = station.autostop.recipes
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    weight = await pour(bench, 8)
    recipes.set_steam(not start_on)  # changed meanwhile
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(6, weight + 0.3)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(seen) == (1 if start_on else 0)


async def test_a_pour_over_brew_switches_no_steam(
    hass: HomeAssistant, clock: Clock
) -> None:
    """The espresso recipe says "on", a pour-over profile is the brew profile:
    the Brew switch starts its countdown, never an espresso brew."""
    _entry, station, bench, seen, _on, off_calls = await station_for(hass, clock, STEAMS[0])
    station.autostop.recipes.choose_pour_profile(
        station.autostop.pourover_profiles.all[0]["id"]
    )
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    assert not station.brew_tracker.running and station.pour.engaged
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(6, 0.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not seen and not off_calls


async def test_a_failed_machine_start_switches_no_steam(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, bench, seen, _on, _off = await station_for(hass, clock, STEAMS[0])
    await weigh(bench)

    async def _fail(call: ServiceCall) -> None:
        raise OSError("relay unreachable")

    mock_machine(hass, _fail)
    seen = track_steam(hass, station, STEAMS[0])
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": BASIC_SWITCH}, blocking=True
        )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not station.brew_tracker.running and not seen


async def test_steam_switch_unavailable_warns_and_the_brew_is_booked(
    hass: HomeAssistant, clock: Clock, caplog
) -> None:
    _entry, station, bench, seen, _on, off_calls = await station_for(hass, clock, STEAMS[1])
    _steam(hass, STEAMS[1], "unavailable")
    issues_before = set(ir.async_get(hass).issues)
    caplog.set_level(logging.WARNING)
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert not seen  # no call to an unavailable switch
    assert station.brews.brew_count == 1
    assert f"the steam switch {STEAMS[1]} is missing or unavailable" in caplog.text
    assert set(ir.async_get(hass).issues) == issues_before  # no repair issue


@pytest.mark.parametrize("failure", ["service", "timeout"])
async def test_steam_service_error_warns_and_the_brew_is_booked(
    hass: HomeAssistant, clock: Clock, caplog, monkeypatch, failure: str
) -> None:
    _entry, station, bench, _seen, _on, off_calls = await station_for(hass, clock, STEAMS[0])

    async def _fail(call: ServiceCall) -> None:
        if failure == "timeout":
            await asyncio.sleep(5)
        raise OSError("boiler unreachable")  # not a HomeAssistantError

    seen = track_steam(hass, station, STEAMS[0], _fail)
    monkeypatch.setattr(autostop_mod, "STEAM_CALL_TIMEOUT", 0.05)
    issues_before = set(ir.async_get(hass).issues)
    caplog.set_level(logging.WARNING)
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert len(seen) == 1 and station.brews.brew_count == 1
    assert f"could not turn on the steam switch {STEAMS[0]}" in caplog.text
    assert set(ir.async_get(hass).issues) == issues_before
    monkeypatch.undo()


async def test_a_slow_steam_call_never_holds_up_the_booking(
    hass: HomeAssistant, clock: Clock
) -> None:
    _entry, station, bench, _seen, _on, off_calls = await station_for(hass, clock, STEAMS[0])
    release = asyncio.Event()

    async def _slow(call: ServiceCall) -> None:
        await release.wait()
        hass.states.async_set(STEAMS[0], "on", STEAM_ATTRS)

    seen = track_steam(hass, station, STEAMS[0], _slow)
    await weigh(bench)
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    await press(hass, BASIC_SWITCH, True)
    weight, cut_t = 0.0, None
    for i in range(400):
        if cut_t is None and off_calls:
            cut_t = clock.t
        pumping = i * 0.2 > 3 and (cut_t is None or clock.t < cut_t + 1.2)
        if pumping:
            weight += 1.8 * 0.2
        await bench.frame(weight, 1.8 if pumping else 0.0)
        if cut_t is not None and shown(hass) == "off":
            break
    await bench.hold(6, weight)
    # Booked while the steam call is still pending.
    assert station.brews.brew_count == 1 and len(seen) == 1
    assert hass.states.get(STEAMS[0]).state == "off"
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(STEAMS[0]).state == "on"


# ------------------------------------------------------------- fix round 1


async def test_an_unsaved_override_switches_steam_on_the_next_brew(
    hass: HomeAssistant, clock: Clock
) -> None:
    """The value set by hand (not saved) is what a brew started now runs
    with, not the recipe's stored one."""
    _entry, station, bench, seen, _on, off_calls = await station_for(
        hass, clock, STEAMS[0], steam_on=False
    )
    recipes = station.autostop.recipes
    recipes.set_steam(True)
    assert recipes.steam_recipe_value() is False and recipes.steam_value() is True
    await weigh(bench)
    await run_until_cut(hass, clock, bench, off_calls, station)
    assert len(seen) == 1 and hass.states.get(STEAMS[0]).state == "on"


async def test_an_override_is_ignored_once_the_steam_switch_option_is_empty(
    hass: HomeAssistant, clock: Clock
) -> None:
    entry, station, _bench, _seen, _on, _off = await station_for(
        hass, clock, STEAMS[0], steam_on=False
    )
    recipes = station.autostop.recipes
    recipes.set_steam(True)
    assert recipes.modified_fields() == ["steam_after_brew"]
    hass.config_entries.async_update_entry(entry, options={**DETECTION})
    await hass.async_block_till_done()
    recipes = entry.runtime_data.autostop.recipes
    assert entry.runtime_data.autostop.steam_entity is None
    assert recipes.modified_fields() == []
    assert recipes.steam_value() is False
    # Saving does not write the pending override; the recipe stays as it was.
    recipes.save()
    assert "steam_after_brew" not in recipes.active
    assert recipes.modified_fields() == []


async def test_the_override_is_stored_only_when_set(
    hass: HomeAssistant, clock: Clock, hass_storage: dict[str, Any]
) -> None:
    entry, station, _bench, _seen, _on, _off = await station_for(
        hass, clock, STEAMS[0], steam_on=False
    )
    recipes = station.autostop.recipes
    key = RECIPES_STORAGE_KEY.format(entry.entry_id)
    await station.autostop.async_flush()
    assert "steam_override" not in hass_storage[key]["data"]
    recipes.set_steam(True)
    await station.autostop.async_flush()
    assert hass_storage[key]["data"]["steam_override"] is True
    recipes.set_steam(False)
    await station.autostop.async_flush()
    assert "steam_override" not in hass_storage[key]["data"]


async def test_the_end_of_the_pump_profile_turns_steam_on(
    hass: HomeAssistant, clock: Clock
) -> None:
    """``profile_end`` ends a real brew like a stop by hand: steam once, right
    at the end (before the booking), and the tracker's end afterwards does not
    switch again."""
    _entry, station, bench, seen, _on, off_calls = await station_for(
        hass, clock, STEAMS[0]
    )
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    weight = await pour(bench, 6)
    assert not seen and station.brew_tracker.running
    station.autostop.profile_end()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(seen) == 1 and seen[0]["brews"] == 0
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    await bench.hold(8, weight)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 1 and len(seen) == 1


async def test_an_end_reported_for_another_start_switches_nothing(
    hass: HomeAssistant, clock: Clock
) -> None:
    """The steam value belongs to the brew it was taken for: a stale end of
    another start never switches."""
    _entry, station, bench, seen, _on, _off = await station_for(hass, clock, STEAMS[0])
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    await pour(bench, 6)
    autostop = station.autostop
    assert autostop._brew_steam is True  # noqa: SLF001
    autostop.brew_ended(station.brew_tracker.start + 100.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not seen


async def test_the_steam_value_of_a_brew_survives_a_reload(
    hass: HomeAssistant, clock: Clock
) -> None:
    """A reload in the middle of a brew: the value at its start still
    decides, although the recipe says something else by then."""
    steam = STEAMS[0]
    entry, station, bench, seen, _on, off_calls = await station_for(
        hass, clock, steam, steam_on=False
    )
    station.autostop.recipes.set_steam(True)  # by hand, at the brew's start
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    weight = await pour(bench, 6)
    assert station.autostop._brew_steam is True  # noqa: SLF001
    # The recipe is chosen again meanwhile: the override is gone, so a value
    # read again after the reload would be "off".
    station.autostop.recipes.select("Espresso")
    assert station.autostop.recipes.steam_value() is False
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert station.brew_tracker.manual
    assert station.autostop.recipes.steam_value() is False
    seen = track_steam(hass, station, steam)
    bench = Bench(hass, clock, station)
    weight = await pour(bench, 10, weight)
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(6, weight + 0.3)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(seen) == 1


async def test_a_flush_with_the_brew_switch_switches_no_steam(
    hass: HomeAssistant, clock: Clock
) -> None:
    """Brew switch on for 4 s with nothing on the scale, then off: the run is
    dropped (no samples / too short), so no steam."""
    _entry, station, bench, seen, _on, _off = await station_for(hass, clock, STEAMS[0])
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    await bench.hold(4, 0.0)
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(8, 0.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 0 and not seen
    assert hass.states.get(STEAMS[0]).state == "off"


async def test_a_timer_run_without_flow_switches_no_steam(
    hass: HomeAssistant, clock: Clock
) -> None:
    """The scale timer on and off after 2 s with no flow: dropped, no steam."""
    _entry, station, bench, seen, _on, _off = await station_for(
        hass, clock, STEAMS[0], plug=False, timer=True
    )
    await weigh(bench)
    await put(hass, TIMER, "on")
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "off")
    await bench.hold(10, 0.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 0 and not seen


async def test_a_long_enough_run_with_too_little_yield_switches_no_steam(
    hass: HomeAssistant, clock: Clock
) -> None:
    """Borderline: the run lasts longer than the minimum duration but the cup
    holds less than the minimum yield at the stop: dropped, no steam."""
    _entry, station, bench, seen, _on, _off = await station_for(hass, clock, STEAMS[0])
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    await bench.hold(8, 2.0)  # 8 s, 2 g (minimum: 5 s and 5 g)
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(8, 2.0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert station.brews.brew_count == 0 and not seen
