"""Options flow: the options carried over from DiFluid 1.0.0b9, and the scale
source."""

from __future__ import annotations

from fakes import (
    WEIGHT,
    FakeProvider,
    add_scale_device,
    basic_entry,
    provider_entry,
    register_provider,
    set_scale_entities,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.coffee_assistant.beans import make_bean
from custom_components.coffee_assistant.const import (
    CONF_BEANS,
    CONF_DOSE_LOOKBACK,
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_GRIND_MAX,
    CONF_GRIND_MIN,
    CONF_GRIND_STEP,
    CONF_MIN_DURATION,
    CONF_MIN_YIELD,
    CONF_PROVIDER_DEVICE,
    CONF_PUMP_POWER,
    CONF_SCALE_MODE,
    CONF_STABILITY_SECONDS,
    CONF_STABILITY_TOLERANCE,
    CONF_STOP_SWITCH,
    CONF_TAIL_SECONDS,
    CONF_WEIGHT_ENTITY,
    DEFAULT_OPTIONS,
)

DETECTION = {
    CONF_TAIL_SECONDS: 4.0,
    CONF_MIN_DURATION: 6.0,
    CONF_MIN_YIELD: 6.0,
    CONF_DOSE_MIN: 10.0,
    CONF_DOSE_MAX: 30.0,
    CONF_STABILITY_TOLERANCE: 0.4,
    CONF_STABILITY_SECONDS: 4.0,
    CONF_DOSE_LOOKBACK: 20.0,
}


async def _loaded_basic(hass: HomeAssistant, **extra):
    set_scale_entities(hass)
    entry = basic_entry(**extra)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def _step(hass: HomeAssistant, flow_id: str, user_input: dict | None):
    return await hass.config_entries.options.async_configure(flow_id, user_input)


async def test_defaults_match_difluid_b9() -> None:
    """T6 imports DiFluid's options 1:1: keys and defaults are the same."""
    assert DEFAULT_OPTIONS == {
        "tail_seconds": 3.0,
        "min_duration": 5.0,
        "min_yield": 5.0,
        "dose_min": 12.0,
        "dose_max": 40.0,
        "stability_tolerance": 0.3,
        "stability_seconds": 3.0,
        "dose_lookback_minutes": 30.0,
    }
    assert (CONF_STOP_SWITCH, CONF_PUMP_POWER, CONF_BEANS) == (
        "stop_switch",
        "pump_power",
        "beans",
    )
    assert (CONF_GRIND_MIN, CONF_GRIND_MAX, CONF_GRIND_STEP) == (
        "grind_min",
        "grind_max",
        "grind_step",
    )


async def test_menu(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["scale", "detection", "grind", "pressure", "add_bean"]

    # The beans are in the bean store (D400), not in the options.
    entry.runtime_data.autostop.set_beans([make_bean("b1", "Ethiopia")])
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["menu_options"] == [
        "scale",
        "detection",
        "grind",
        "pressure",
        "add_bean",
        "edit_bean",
        "delete_bean",
    ]


async def test_detection_round_trip_keeps_scale_and_beans(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(
        hass, **{CONF_BEANS: [{"id": "b1", "name": "Ethiopia", "ratio": 2.0}]}
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "detection"})
    assert result["step_id"] == "detection"
    # Defaults are suggested.
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description
    }
    assert suggested[CONF_DOSE_MIN] == 12.0

    result = await _step(
        hass,
        result["flow_id"],
        {
            **DETECTION,
            CONF_STOP_SWITCH: "switch.espresso",
            "stop_switch_type": "relay",
            CONF_PUMP_POWER: "number.pump",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    options = dict(entry.options)
    for key, value in DETECTION.items():
        assert options[key] == value
    assert options[CONF_STOP_SWITCH] == "switch.espresso"
    assert options[CONF_PUMP_POWER] == "number.pump"
    assert options[CONF_WEIGHT_ENTITY] == WEIGHT  # scale source kept
    assert options[CONF_BEANS][0]["name"] == "Ethiopia"  # beans kept
    assert entry.state is ConfigEntryState.LOADED  # reloaded by the update listener

    # Second pass shows the saved values and clears the optional entities.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "detection"})
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description
    }
    assert suggested[CONF_DOSE_MIN] == 10.0
    assert suggested[CONF_STOP_SWITCH] == "switch.espresso"
    result = await _step(hass, result["flow_id"], DETECTION)
    await hass.async_block_till_done()
    assert CONF_STOP_SWITCH not in entry.options
    assert CONF_PUMP_POWER not in entry.options


async def test_detection_dose_range_error(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "detection"})
    result = await _step(
        hass, result["flow_id"], {**DETECTION, CONF_DOSE_MIN: 30.0, CONF_DOSE_MAX: 20.0}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "dose_range"}


async def test_grind_round_trip_and_errors(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "grind"})
    bad = await _step(
        hass,
        result["flow_id"],
        {CONF_GRIND_MIN: 10, CONF_GRIND_MAX: 5, CONF_GRIND_STEP: 1},
    )
    assert bad["errors"] == {CONF_GRIND_MAX: "grind_range"}
    bad = await _step(
        hass,
        result["flow_id"],
        {CONF_GRIND_MIN: 0, CONF_GRIND_MAX: 10, CONF_GRIND_STEP: 0},
    )
    assert bad["errors"] == {CONF_GRIND_STEP: "grind_step"}
    ok = await _step(
        hass,
        result["flow_id"],
        {CONF_GRIND_MIN: 0, CONF_GRIND_MAX: 40, CONF_GRIND_STEP: 0.5},
    )
    assert ok["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert (
        entry.options[CONF_GRIND_MIN],
        entry.options[CONF_GRIND_MAX],
        entry.options[CONF_GRIND_STEP],
    ) == (0.0, 40.0, 0.5)


async def test_bean_add_edit_delete(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "add_bean"})
    result = await _step(
        hass, result["flow_id"], {"name": "Ethiopia", "note": "washed"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (bean,) = entry.runtime_data.autostop.bean_definitions
    assert (bean["name"], bean["note"]) == ("Ethiopia", "washed")
    assert "ratio" not in bean and "profile" not in bean  # D347

    # Name must be unique.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "add_bean"})
    dup = await _step(hass, result["flow_id"], {"name": "Ethiopia"})
    assert dup["errors"] == {"name": "bean_name_taken"}

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "edit_bean"})
    result = await _step(hass, result["flow_id"], {"id": bean["id"]})
    assert result["step_id"] == "edit_bean_details"
    result = await _step(hass, result["flow_id"], {"name": "Ethiopia 2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.autostop.bean_definitions[0]["name"] == "Ethiopia 2"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "delete_bean"})
    result = await _step(hass, result["flow_id"], {"id": bean["id"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.autostop.bean_definitions == []


async def test_scale_source_basic_to_provider_and_back(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass, **{CONF_STOP_SWITCH: "switch.espresso"})
    device_id = add_scale_device(hass)
    provider = FakeProvider()
    register_provider(hass, device_id, provider)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "scale"})
    assert result["step_id"] == "scale"
    result = await _step(hass, result["flow_id"], {CONF_SCALE_MODE: "provider"})
    assert result["step_id"] == "scale_provider"
    result = await _step(hass, result["flow_id"], {CONF_PROVIDER_DEVICE: device_id})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    options = dict(entry.options)
    assert options[CONF_SCALE_MODE] == "provider"
    assert options[CONF_PROVIDER_DEVICE] == device_id
    assert CONF_WEIGHT_ENTITY not in options  # the other mode's keys are gone
    assert options[CONF_STOP_SWITCH] == "switch.espresso"  # the rest stays
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.source.provider is provider  # reloaded onto it
    assert len(provider.hub) == 1

    # And back to entities.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "scale"})
    result = await _step(hass, result["flow_id"], {CONF_SCALE_MODE: "basic"})
    assert result["step_id"] == "scale_basic"
    result = await _step(hass, result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert CONF_PROVIDER_DEVICE not in entry.options
    assert entry.options[CONF_WEIGHT_ENTITY] == WEIGHT
    assert entry.state is ConfigEntryState.LOADED
    assert len(provider.hub) == 0  # the provider listener is gone


async def test_scale_source_validation(hass: HomeAssistant) -> None:
    entry = await _loaded_basic(hass)
    hass.states.async_set("sensor.kitchen_temp", "20", {"device_class": "temperature"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "scale"})
    result = await _step(hass, result["flow_id"], {CONF_SCALE_MODE: "basic"})
    bad = await _step(
        hass, result["flow_id"], {CONF_WEIGHT_ENTITY: "sensor.kitchen_temp"}
    )
    assert bad["errors"] == {CONF_WEIGHT_ENTITY: "weight_not_weight"}


async def test_scale_provider_option_current_one_stays_listed(
    hass: HomeAssistant,
) -> None:
    """A provider that is not loaded right now does not empty the form."""
    device_id = add_scale_device(hass)
    entry = provider_entry(device_id)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _step(hass, result["flow_id"], {"next_step_id": "scale"})
    result = await _step(hass, result["flow_id"], {CONF_SCALE_MODE: "provider"})
    options = result["data_schema"].schema[CONF_PROVIDER_DEVICE].config["options"]
    assert [o["value"] for o in options] == [device_id]
