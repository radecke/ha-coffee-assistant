"""Onboarding T3 (decision 0073, points 5 and 6): the kind of the machine switch
(relay or socket), what a socket does and does not do, the pump entities only
with a relay, the setup step ``pump`` with its start values, and the four last
pages."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import voluptuous as vol

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from scale_sim import Scale  # noqa: E402,F401
from test_basic_mode import (  # noqa: E402,F401
    WEIGHT_ATTRS,
    Bench,
    basic_clock,
    put,
)
from test_brew_switch import (  # noqa: E402
    BASIC_SWITCH,
    mock_machine,
    no_timer_entry,
    pour,
    press,
    shown,
    weigh,
)
from test_integration import DETECTION as BREW_DETECTION  # noqa: E402
from test_integration import PLUG, PLUG_ATTRS  # noqa: E402
from test_onboarding import FAMILY, _family, _new_station, _registered, _setup  # noqa: E402

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import number as number_mod  # noqa: E402
from custom_components.coffee_assistant.stop_model import Cut  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_FULL_FLOW_START,
    CONF_HALF_FLOW_START,
    CONF_PUMP_MIN_START,
    CONF_PUMP_POWER,
    CONF_REST_FLOW_START,
    CONF_STOP_SWITCH,
    CONF_STOP_SWITCH_TYPE,
    DOMAIN,
    machine_switch_kind,
)
from test_options_flow import DETECTION, _loaded_basic, _step  # noqa: E402

PUMP = "number.pump_power"
COMPONENT = Path(__file__).resolve().parent.parent / "custom_components" / "coffee_assistant"
DOCS = Path(__file__).resolve().parent.parent / "docs" / "pump-control.md"
RELAY = {CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "relay"}
SOCKET = {CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "socket"}


# ------------------------------------------------------------------ the kind


def test_a_stored_kind_or_none_is_read_as_relay_or_nothing() -> None:
    assert machine_switch_kind({}) is None
    assert machine_switch_kind({CONF_STOP_SWITCH_TYPE: "socket"}) is None  # no switch
    assert machine_switch_kind({CONF_STOP_SWITCH: PLUG}) == "relay"  # before the option
    assert machine_switch_kind({**RELAY}) == "relay"
    assert machine_switch_kind({**SOCKET}) == "socket"
    assert machine_switch_kind({CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "x"}) == "relay"


# ------------------------------------------------------------- setup: extras


async def _create(hass: HomeAssistant, result: dict[str, Any]) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result


async def test_setup_needs_the_kind_with_a_switch_and_has_no_default(
    hass: HomeAssistant,
) -> None:
    result = await _new_station(hass, {CONF_STOP_SWITCH: PLUG})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "extras"
    assert result["errors"] == {CONF_STOP_SWITCH_TYPE: "stop_switch_type_required"}
    # No preset value for the kind (the form shows the other fields only).
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description
    }
    assert suggested == {CONF_STOP_SWITCH: PLUG}
    assert hass.config_entries.async_entries(DOMAIN) == []
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "relay"}
    )
    assert result["step_id"] == "done"


async def test_setup_without_a_switch_ignores_and_drops_the_kind(hass: HomeAssistant) -> None:
    result = await _new_station(hass, {CONF_STOP_SWITCH_TYPE: "socket"})
    assert result["step_id"] == "done_no_switch"
    result = await _create(hass, result)
    assert CONF_STOP_SWITCH_TYPE not in result["options"]
    assert CONF_STOP_SWITCH not in result["options"]


async def test_setup_socket_with_pump_power_is_an_error_at_the_pump_power_field(
    hass: HomeAssistant,
) -> None:
    result = await _new_station(hass, {**SOCKET, CONF_PUMP_POWER: PUMP})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "extras"
    assert result["errors"] == {CONF_PUMP_POWER: "pump_power_needs_relay"}
    # The entered values are shown again.
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description
    }
    assert suggested[CONF_PUMP_POWER] == PUMP and suggested[CONF_STOP_SWITCH_TYPE] == "socket"
    # Without the pump power it goes on.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], dict(SOCKET))
    assert result["step_id"] == "done_socket"


async def test_setup_socket_page_creates_the_station_with_the_kind(hass: HomeAssistant) -> None:
    result = await _new_station(hass, dict(SOCKET))
    assert result["step_id"] == "done_socket" and result["data_schema"].schema == {}
    assert hass.config_entries.async_entries(DOMAIN) == []
    result = await _create(hass, result)
    assert result["options"][CONF_STOP_SWITCH_TYPE] == "socket"
    assert result["options"][CONF_STOP_SWITCH] == PLUG


# ---------------------------------------------------------- setup: step pump


async def test_pump_step_only_for_a_relay_with_pump_power(hass: HomeAssistant) -> None:
    # Relay without pump power: straight to the relay page.
    assert (await _new_station(hass, dict(RELAY)))["step_id"] == "done"
    # No switch, plug: no pump step.
    assert (await _new_station(hass, {}))["step_id"] == "done_no_switch"
    assert (await _new_station(hass, dict(SOCKET)))["step_id"] == "done_socket"
    # Relay with pump power: the pump step.
    result = await _new_station(hass, {**RELAY, CONF_PUMP_POWER: PUMP})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "pump"


async def test_pump_step_fields_match_the_number_entities(hass: HomeAssistant) -> None:
    result = await _new_station(hass, {**RELAY, CONF_PUMP_POWER: PUMP})
    fields = {str(k): v.config for k, v in result["data_schema"].schema.items()}
    assert list(fields) == [
        CONF_PUMP_MIN_START, CONF_FULL_FLOW_START, CONF_HALF_FLOW_START, CONF_REST_FLOW_START,
    ]
    for key, desc in (
        (CONF_PUMP_MIN_START, number_mod.PUMP_MINIMUM),
        (CONF_FULL_FLOW_START, number_mod.FULL_FLOW),
        (CONF_HALF_FLOW_START, number_mod.HALF_FLOW),
        (CONF_REST_FLOW_START, number_mod.REST_FLOW),
    ):
        config = fields[key]
        assert config["min"] == desc.native_min_value, key
        assert config["max"] == desc.native_max_value, key
        assert config["step"] == desc.native_step, key
        assert config["unit_of_measurement"] == desc.native_unit_of_measurement, key
    # All four are optional.
    assert all(isinstance(k, vol.Optional) for k in result["data_schema"].schema)


@pytest.mark.parametrize(
    ("values", "page"),
    [
        (
            {
                CONF_PUMP_MIN_START: 35, CONF_FULL_FLOW_START: 6.0, CONF_HALF_FLOW_START: 3.5,
                CONF_REST_FLOW_START: 0.5,
            },
            "done",
        ),
        # Only the optional flow at 50 % is empty.
        ({CONF_PUMP_MIN_START: 35, CONF_FULL_FLOW_START: 6.0, CONF_REST_FLOW_START: 0.5}, "done_pump"),
        ({CONF_PUMP_MIN_START: 35, CONF_FULL_FLOW_START: 6.0}, "done_pump"),
        ({CONF_PUMP_MIN_START: 35}, "done_pump"),
        ({}, "done_pump"),
        # 0 = not measured: the same as empty.
        ({CONF_PUMP_MIN_START: 35, CONF_FULL_FLOW_START: 6.0, CONF_REST_FLOW_START: 0}, "done_pump"),
    ],
)
async def test_last_page_after_the_pump_step_names_missing_values(
    hass: HomeAssistant, values: dict[str, Any], page: str
) -> None:
    result = await _new_station(hass, {**RELAY, CONF_PUMP_POWER: PUMP})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], values)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == page
    result = await _create(hass, result)
    for key, value in values.items():
        if value:
            assert result["options"][key] == value
        else:
            assert key not in result["options"]


async def test_entered_pump_values_become_the_settings_once_then_the_store_decides(
    hass: HomeAssistant,
) -> None:
    result = await _new_station(hass, {**RELAY, CONF_PUMP_POWER: PUMP})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_PUMP_MIN_START: 35, CONF_FULL_FLOW_START: 6.0, CONF_REST_FLOW_START: 0.5},
    )
    await _create(hass, result)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    throttle = entry.runtime_data.autostop.throttle
    assert (throttle.pump_min, throttle.full_flow, throttle.rest_flow) == (35.0, 6.0, 0.5)
    # The entities show them.
    for key, expected in (("throttle_floor", 35.0), ("full_flow", 6.0), ("rest_flow", 0.5)):
        entity_id = _registered(hass, entry, "number", key)
        assert float(hass.states.get(entity_id).state) == expected, key
    # A change by hand goes to the store; a reload does not read the options
    # again (they still hold the start values, nothing wrote them).
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": _registered(hass, entry, "number", "throttle_floor"), "value": 42},
        blocking=True,
    )
    assert entry.options[CONF_PUMP_MIN_START] == 35
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.pump_min == 42.0
    assert (throttle.full_flow, throttle.rest_flow) == (6.0, 0.5)
    assert entry.options[CONF_PUMP_MIN_START] == 35  # never written in operation


async def test_start_values_do_not_replace_a_stored_setting(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A station that has its throttle part in the store keeps it, whatever
    the options say (an upgraded station, a reload)."""
    from custom_components.coffee_assistant import throttle as throttle_mod
    from custom_components.coffee_assistant.const import STOP_STORAGE_KEY

    entry = basic_entry(**{**RELAY, CONF_PUMP_MIN_START: 50, CONF_FULL_FLOW_START: 9.0})
    entry.add_to_hass(hass)
    data = throttle_mod.default_store()
    data["settings"] = {**data["settings"], "pump_minimum": 20.0}
    key = STOP_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {
        "version": 1, "minor_version": 6, "key": key,
        "data": {"settings": {"target_ratio": 2.0, "bean_id": None}, "throttle": data},
    }
    await _setup(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.pump_min == 20.0 and throttle.full_flow is None


# ------------------------------------------------------------ the last pages


def _load(path: str) -> dict[str, Any]:
    return json.loads((COMPONENT / path).read_text())


def _anchors() -> set[str]:
    out = set()
    for line in DOCS.read_text().splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            out.add(re.sub(r"[^a-z0-9 \-]", "", title).replace(" ", "-"))
    return out


# The placeholders that config_flow.py supplies (description_placeholders) per
# step. A step that is not listed supplies none.
FLOW_PLACEHOLDERS = {
    "config": {
        "pump": {"url_pump_minimum", "url_full_flow", "url_half_flow", "url_rest_flow"},
        "done_pump": {"url_pump_minimum", "url_full_flow", "url_half_flow", "url_rest_flow"},
        "difluid_update": {"scales"},
        "difluid_not_loaded": {"scales"},
        "import_name": {"source"},
        "import_confirm": {"source", "station"},
    },
    "options": {"edit_bean_details": {"name"}},
}


@pytest.mark.parametrize("lang", ["strings", "translations/en", "translations/de"])
def test_step_texts_use_only_placeholders_the_flow_supplies(lang: str) -> None:
    """Every {name} in a text under config.step.* / options.step.* is supplied
    by the flow step, and a step that supplies a placeholder uses it."""
    import string

    data = _load(f"{lang}.json")

    def used(node) -> set[str]:
        if isinstance(node, dict):
            return set().union(*(used(v) for v in node.values()), set())
        if isinstance(node, str):
            return {f for _, f, _, _ in string.Formatter().parse(node) if f}
        return set()

    for flow in ("config", "options"):
        for step, body in data[flow]["step"].items():
            supplied = FLOW_PLACEHOLDERS[flow].get(step, set())
            assert used(body) == supplied, (flow, step, used(body), supplied)


@pytest.mark.parametrize("lang", ["en", "de"])
def test_four_last_pages_and_the_pump_step_have_texts(lang: str) -> None:
    steps = _load(f"translations/{lang}.json")["config"]["step"]
    pages = {s: steps[s]["description"] for s in ("done", "done_no_switch", "done_socket", "done_pump")}
    for text in pages.values():
        assert text.count("**Coffee Assistant") == 1
    word = "Socket" if lang == "en" else "Steckdose"
    assert word.lower() in pages["done_socket"].lower()
    assert word.lower() not in pages["done"].lower()
    # The socket page never claims the Brew switch switches the machine; it says
    # that it does not.
    assert ("does not switch the socket" in pages["done_socket"]) or (
        "schaltet die Steckdose nicht" in pages["done_socket"]
    )
    # Only the page for a relay with an empty pump value has the measuring guide
    # (see test_step_texts_use_only_placeholders_the_flow_supplies).
    for name in ("done", "done_socket", "done_no_switch"):
        assert "{url_" not in pages[name], name
    # The measuring guide is linked through the placeholders of config_flow
    # (hassfest forbids URLs in strings); each text uses all three, and every
    # anchor exists in the doc.
    from custom_components.coffee_assistant.config_flow import PUMP_DOC_PLACEHOLDERS

    pump = steps["pump"]["description"]
    for text in (pump, pages["done_pump"]):
        for key in PUMP_DOC_PLACEHOLDERS:
            assert text.count("{" + key + "}") == 1, key
        assert "http" not in text
    anchors = _anchors()
    for url in PUMP_DOC_PLACEHOLDERS.values():
        anchor = url.split("pump-control.md#")[1]
        assert anchor in anchors, anchor
    # Each field of the step has a name and a description.
    assert set(steps["pump"]["data"]) == set(steps["pump"]["data_description"]) == {
        CONF_PUMP_MIN_START, CONF_FULL_FLOW_START, CONF_HALF_FLOW_START, CONF_REST_FLOW_START,
    }


def test_the_switch_type_texts_agree_between_setup_and_options() -> None:
    for path in ("strings.json", "translations/en.json", "translations/de.json"):
        data = _load(path)
        extras = data["config"]["step"]["extras"]
        detection = data["options"]["step"]["detection"]
        assert extras["data"][CONF_STOP_SWITCH_TYPE]
        assert (
            extras["data_description"][CONF_STOP_SWITCH_TYPE]
            == detection["data_description"][CONF_STOP_SWITCH_TYPE]
        )
        assert set(data["selector"]["stop_switch_type"]["options"]) == {"relay", "socket"}
        for part in ("config", "options"):
            assert data[part]["error"]["stop_switch_type_required"]
            assert data[part]["error"]["pump_power_needs_relay"]
        # No text still says the machine switch is "usually the smart plug"
        # or that the Brew switch always turns it on.
        for text in (
            extras["data_description"][CONF_STOP_SWITCH],
            detection["data_description"][CONF_STOP_SWITCH],
        ):
            assert "smart plug" not in text and "Steckdose der Maschine" not in text


# ----------------------------------------------------- options flow: the kind


async def _detection(hass: HomeAssistant, entry: MockConfigEntry, user_input: dict[str, Any]):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "detection"})
    assert result["step_id"] == "detection"
    return await _step(hass, result["flow_id"], user_input)


async def test_options_need_the_kind_with_a_switch(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    result = await _detection(hass, entry, {**DETECTION, CONF_STOP_SWITCH: PLUG})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STOP_SWITCH_TYPE: "stop_switch_type_required"}
    result = await _step(
        hass, result["flow_id"], {**DETECTION, CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "socket"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_STOP_SWITCH_TYPE] == "socket"


async def test_options_socket_with_pump_power_is_an_error_at_the_field(
    hass: HomeAssistant,
) -> None:
    entry = await _loaded_basic(hass)
    result = await _detection(
        hass, entry, {**DETECTION, **SOCKET, CONF_PUMP_POWER: PUMP}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_PUMP_POWER: "pump_power_needs_relay"}
    assert CONF_STOP_SWITCH not in entry.options  # nothing saved


async def test_options_without_a_switch_drop_the_kind(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass, **RELAY)
    result = await _detection(hass, entry, {**DETECTION, CONF_STOP_SWITCH_TYPE: "socket"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert CONF_STOP_SWITCH not in entry.options
    assert CONF_STOP_SWITCH_TYPE not in entry.options


async def test_options_show_a_station_from_before_as_relay(hass: HomeAssistant) -> None:
    """A switch and no stored kind is a relay; the form shows it, so saving the
    page needs no extra choice."""
    entry = await _loaded_basic(hass, **{CONF_STOP_SWITCH: PLUG})
    assert CONF_STOP_SWITCH_TYPE not in entry.options
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "detection"})
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description
    }
    assert suggested[CONF_STOP_SWITCH_TYPE] == "relay"
    result = await _step(
        hass, result["flow_id"], {**DETECTION, CONF_STOP_SWITCH: PLUG, CONF_STOP_SWITCH_TYPE: "relay"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_changing_the_kind_in_the_options_adds_and_removes_the_pump_entities(
    hass: HomeAssistant,
) -> None:
    entry = await _loaded_basic(hass, **RELAY)
    assert all(_family(hass, entry).values())
    # Relay -> socket: the station reloads, the 15 go.
    result = await _detection(hass, entry, {**DETECTION, **SOCKET})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.autostop.switch_is_relay is False
    assert not any(_family(hass, entry).values())
    assert _registered(hass, entry, "select", "pump_profile")  # stays
    # Socket -> relay: they are back (same unique ids).
    result = await _detection(hass, entry, {**DETECTION, **RELAY})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.autostop.switch_is_relay is True
    assert all(_family(hass, entry).values()) and len(_family(hass, entry)) == 15


# ------------------------------------------------------------- the entities


@pytest.mark.parametrize(
    ("extra", "has_family"),
    [
        ({}, False),
        ({CONF_STOP_SWITCH: PLUG}, True),  # before the option: relay
        (RELAY, True),
        (SOCKET, False),
    ],
)
async def test_pump_entities_exist_only_with_a_relay(
    hass: HomeAssistant, extra: dict[str, Any], has_family: bool
) -> None:
    entry = basic_entry(**extra)
    await _setup(hass, entry)
    assert all(_family(hass, entry).values()) is has_family
    assert any(_family(hass, entry).values()) is has_family
    assert len(_family(hass, entry)) == sum(len(k) for k in FAMILY.values())


async def test_provider_station_follows_the_kind(hass: HomeAssistant) -> None:
    from fakes import FakeProvider, add_scale_device, provider_entry, register_provider

    for name, extra, expected in (("relay", RELAY, True), ("socket", SOCKET, False)):
        device_id = add_scale_device(hass, f"Scale {name}")
        register_provider(hass, device_id, FakeProvider())
        entry = provider_entry(device_id, **extra)
        await _setup(hass, entry)
        assert all(_family(hass, entry).values()) is expected, name
        assert any(_family(hass, entry).values()) is expected, name


async def test_a_socket_is_not_the_pump_relay_for_profiles_and_the_throttle(
    hass: HomeAssistant,
) -> None:
    """Pump profiles and the throttle follow a relay; with a socket they behave
    as without a machine switch (nothing is followed)."""
    for extra, followed in (({}, None), (RELAY, PLUG), (SOCKET, None), ({CONF_STOP_SWITCH: PLUG}, PLUG)):
        entry = basic_entry(**extra)
        await _setup(hass, entry)
        autostop = entry.runtime_data.autostop
        assert autostop.relay_entity == followed, extra
        assert autostop.throttle._watched[0] == followed, extra  # noqa: SLF001
        assert (autostop.throttle._unsub_relay is not None) is (followed is not None)  # noqa: SLF001
        # The cut still has its switch with a socket.
        assert autostop.switch_entity == extra.get(CONF_STOP_SWITCH)
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()


# --------------------------------------------- the Brew switch and the machine


def _kind_entry(kind: str | None, **extra: Any) -> MockConfigEntry:
    options: dict[str, Any] = {CONF_STOP_SWITCH: PLUG, **BREW_DETECTION, **extra}
    if kind is not None:
        options[CONF_STOP_SWITCH_TYPE] = kind
    return no_timer_entry(**options)


async def _station(hass: HomeAssistant, clock: Clock, kind: str | None):
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = _kind_entry(kind)
    await _setup(hass, entry)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0}, blocking=True,
    )
    on_calls, off_calls = mock_machine(hass)
    return station, Bench(hass, clock, station), on_calls, off_calls


@pytest.mark.parametrize("kind", [None, "relay"])
async def test_relay_brew_switch_starts_the_machine_and_the_cut_stops_it(
    hass: HomeAssistant, clock: Clock, kind: str | None
) -> None:
    station, bench, on_calls, off_calls = await _station(hass, clock, kind)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    assert [c.data["entity_id"] for c in on_calls] == [PLUG]
    assert hass.states.get(PLUG).state == "on" and station.brew_tracker.running
    await pour(bench, 60)
    await hass.async_block_till_done()
    assert len(off_calls) == 1 and len(on_calls) == 1
    assert hass.states.get(PLUG).state == "off" and station.brews.brew_count == 1


async def test_socket_brew_switch_never_switches_the_socket_but_the_cut_does(
    hass: HomeAssistant, clock: Clock
) -> None:
    station, bench, on_calls, off_calls = await _station(hass, clock, "socket")
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    # The recording runs; nothing was switched (the machine is started by hand).
    assert on_calls == [] and off_calls == []
    assert station.brew_tracker.running and shown(hass) == "on"
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)  # the machine runs
    await pour(bench, 60)
    await hass.async_block_till_done()
    # The auto-stop cut at the target: the socket goes off, nothing else.
    assert [c.data["entity_id"] for c in off_calls] == [PLUG]
    assert on_calls == []
    assert hass.states.get(PLUG).state == "off"
    assert station.brew_tracker.state == "idle" and shown(hass) == "off"
    assert station.brews.brew_count == 1


@pytest.mark.parametrize(("kind", "off_count"), [("relay", 1), ("socket", 0)])
async def test_brew_switch_off_by_hand_switches_off_a_relay_only(
    hass: HomeAssistant, clock: Clock, kind: str, off_count: int
) -> None:
    station, bench, on_calls, off_calls = await _station(hass, clock, kind)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    w = await pour(bench, 10)
    await press(hass, BASIC_SWITCH, False)
    await bench.hold(6, w)
    await hass.async_block_till_done()
    assert station.brew_tracker.state == "idle"
    assert len(off_calls) == off_count
    assert len(on_calls) == (1 if kind == "relay" else 0)
    if kind == "socket":
        assert hass.states.get(PLUG).state == "on"  # left as it was


@pytest.mark.parametrize(("kind", "off_count"), [("relay", 1), ("socket", 0)])
async def test_brew_end_without_a_cut_switches_off_a_relay_only(
    hass: HomeAssistant, clock: Clock, kind: str, off_count: int
) -> None:
    """The scale goes away: the brew ends after the park grace period with no
    cut. The backstop turns a relay off; a socket stays as it is."""
    station, bench, _on, off_calls = await _station(hass, clock, kind)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    await pour(bench, 6)
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)
    assert station.brew_tracker.state == "parked"
    for _ in range(round(35 / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_brew_tick(None)  # noqa: SLF001
    await hass.async_block_till_done()
    assert not station.brew_tracker.running
    assert len(off_calls) == off_count
    if kind == "socket":
        assert hass.states.get(PLUG).state == "on"


async def test_socket_missing_switch_does_not_stop_the_brew_start(
    hass: HomeAssistant, clock: Clock
) -> None:
    """A socket that is unavailable (the machine is off) is no start error: the
    Brew switch only records."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "unavailable", PLUG_ATTRS)
    entry = _kind_entry("socket")
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await weigh(bench)
    await press(hass, BASIC_SWITCH, True)
    assert station.brew_tracker.running


# ------------------------------------------- fix round 1: R5 (pump power), R9


async def test_setup_pump_power_without_a_switch_is_an_error_at_the_pump_power_field(
    hass: HomeAssistant,
) -> None:
    result = await _new_station(hass, {CONF_PUMP_POWER: PUMP})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "extras"
    assert result["errors"] == {CONF_PUMP_POWER: "pump_power_needs_relay"}
    # Without the pump power it goes on.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "done_no_switch"


async def test_options_pump_power_without_a_switch_is_an_error_at_the_field(
    hass: HomeAssistant,
) -> None:
    entry = await _loaded_basic(hass)
    result = await _detection(hass, entry, {**DETECTION, CONF_PUMP_POWER: PUMP})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_PUMP_POWER: "pump_power_needs_relay"}
    assert CONF_PUMP_POWER not in entry.options  # nothing saved


async def test_a_station_with_pump_power_and_no_switch_still_loads_unchanged(
    hass: HomeAssistant,
) -> None:
    entry = basic_entry(**{CONF_PUMP_POWER: PUMP})
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.options[CONF_PUMP_POWER] == PUMP and CONF_STOP_SWITCH not in entry.options
    assert not any(_family(hass, entry).values())  # no pump entities without a relay


async def test_socket_brew_switch_on_ends_a_cut_retry_and_does_not_switch_the_socket(
    hass: HomeAssistant, clock: Clock
) -> None:
    station, bench, on_calls, off_calls = await _station(hass, clock, "socket")
    await weigh(bench)
    cut = Cut(start=1.0, t=2.0, weight=30.0, flow=1.0, target=36.0, predicted=1.0)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)  # the earlier cut did not work
    station.autostop._start_retry(cut, PLUG)  # noqa: SLF001
    assert station.autostop.cut_retry_pending
    await press(hass, BASIC_SWITCH, True)
    assert not station.autostop.cut_retry_pending
    assert station.brew_tracker.running
    assert on_calls == []  # the socket is not switched on
    await press_later(hass)
    assert off_calls == []  # the retry no longer switches it off
    assert hass.states.get(PLUG).state == "on"


async def press_later(hass: HomeAssistant) -> None:
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    for seconds in (1.5, 6):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)
