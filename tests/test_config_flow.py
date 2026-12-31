"""Config flow of a station: both scale modes and their validation."""

from __future__ import annotations

from fakes import (
    FLOW,
    TARE,
    TIMER,
    WEIGHT,
    FakeProvider,
    add_scale_device,
    register_provider,
    set_scale_entities,
)
import pytest

from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntryState

from custom_components.coffee_assistant.const import (
    CONF_FLOW_ENTITY,
    CONF_PROVIDER_DEVICE,
    CONF_PUMP_POWER,
    CONF_SCALE_MODE,
    CONF_STOP_SWITCH,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
)


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )


def _mode_options(result) -> list[str]:
    schema = result["data_schema"].schema
    selector = next(v for k, v in schema.items() if k == CONF_SCALE_MODE)
    return list(selector.config["options"])


async def test_provider_mode_offered_only_with_a_provider(hass: HomeAssistant) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    assert _mode_options(result) == ["basic"]

    register_provider(hass, add_scale_device(hass), FakeProvider())
    result = await _start(hass)
    assert _mode_options(result) == ["provider", "basic"]


async def test_incompatible_provider_not_offered(hass: HomeAssistant) -> None:
    register_provider(hass, add_scale_device(hass), FakeProvider(version="2.0"))
    result = await _start(hass)
    assert _mode_options(result) == ["basic"]


async def test_provider_flow_creates_station(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass, "Kitchen scale")
    register_provider(hass, device_id, FakeProvider())
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "provider"}
    )
    assert result["step_id"] == "provider"
    choices = result["data_schema"].schema[CONF_PROVIDER_DEVICE].config["options"]
    assert choices == [{"value": device_id, "label": "Kitchen scale"}]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PROVIDER_DEVICE: device_id}
    )
    assert result["step_id"] == "extras"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "done_no_switch"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen"
    assert result["options"] == {
        CONF_SCALE_MODE: "provider",
        CONF_PROVIDER_DEVICE: device_id,
    }
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id  # one per station


async def test_provider_became_incompatible_between_steps(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    register_provider(hass, device_id, FakeProvider())
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "provider"}
    )
    hass.data["scale_providers"][device_id] = FakeProvider(version="2.0")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PROVIDER_DEVICE: device_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_PROVIDER_DEVICE: "incompatible_provider"}

    del hass.data["scale_providers"][device_id]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PROVIDER_DEVICE: device_id}
    )
    assert result["errors"] == {CONF_PROVIDER_DEVICE: "provider_unavailable"}


async def test_provider_unregistered_before_provider_step(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    register_provider(hass, device_id, FakeProvider())
    result = await _start(hass)
    del hass.data["scale_providers"][device_id]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "provider"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_scale"


_PUMP_DOC = "https://github.com/radecke/ha-coffee-assistant/blob/main/docs/pump-control.md"
PUMP_DOC_URLS = {
    "url_pump_minimum": f"{_PUMP_DOC}#pump-minimum-and-scaled-powers",
    "url_full_flow": f"{_PUMP_DOC}#how-to-measure-the-flow-at-100-",
    "url_half_flow": f"{_PUMP_DOC}#how-to-measure-the-flow-at-50-",
    "url_rest_flow": f"{_PUMP_DOC}#how-to-measure-the-flow-at-pump-minimum",
}


async def test_basic_flow_with_all_entities_and_machine(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    assert result["step_id"] == "basic"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_WEIGHT_ENTITY: WEIGHT,
            CONF_FLOW_ENTITY: FLOW,
            CONF_TARE_ENTITY: TARE,
            CONF_TIMER_ENTITY: TIMER,
        },
    )
    assert result["step_id"] == "extras"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_STOP_SWITCH: "switch.espresso",
            "stop_switch_type": "relay",
            CONF_PUMP_POWER: "number.pump",
        },
    )
    # A relay with pump power: the pump values come first (all left empty).
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "pump"
    assert result["description_placeholders"] == PUMP_DOC_URLS
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "done_pump"
    assert result["description_placeholders"] == PUMP_DOC_URLS
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        CONF_SCALE_MODE: "basic",
        CONF_WEIGHT_ENTITY: WEIGHT,
        CONF_FLOW_ENTITY: FLOW,
        CONF_TARE_ENTITY: TARE,
        CONF_TIMER_ENTITY: TIMER,
        CONF_STOP_SWITCH: "switch.espresso",
        "stop_switch_type": "relay",
        CONF_PUMP_POWER: "number.pump",
    }


async def test_basic_flow_weight_only(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "done_no_switch"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["options"] == {CONF_SCALE_MODE: "basic", CONF_WEIGHT_ENTITY: WEIGHT}


async def test_basic_flow_requires_a_weight_sensor(hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_FLOW_ENTITY: FLOW}
        )


async def test_basic_flow_weight_sensor_needs_weight_class(hass: HomeAssistant) -> None:
    set_scale_entities(hass, weight_class=None)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_WEIGHT_ENTITY: "weight_not_weight"}

    hass.states.async_set(WEIGHT, "0.0", {"device_class": "temperature"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["errors"] == {CONF_WEIGHT_ENTITY: "weight_not_weight"}

    hass.states.async_set(
        WEIGHT, "0.0", {"device_class": "weight", "unit_of_measurement": "g"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["step_id"] == "extras"


async def test_basic_flow_unknown_entities(hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_WEIGHT_ENTITY: "sensor.nope", CONF_TIMER_ENTITY: "binary_sensor.nope"},
    )
    assert result["errors"] == {
        CONF_WEIGHT_ENTITY: "entity_not_found",
        CONF_TIMER_ENTITY: "entity_not_found",
    }


async def test_two_stations_get_different_unique_ids(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    ids = []
    for _ in range(2):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        ids.append(result["result"].unique_id)
    assert ids[0] != ids[1]


@pytest.mark.parametrize("unit", [None, "mL", "%", "banana"])
async def test_basic_flow_weight_unit_must_be_a_mass(hass: HomeAssistant, unit) -> None:
    """A weight sensor whose unit is no mass would make every value "no
    weight" at run time: refused in the flow (A11)."""
    attrs = {"device_class": "weight"}
    if unit:
        attrs["unit_of_measurement"] = unit
    hass.states.async_set(WEIGHT, "0.0", attrs)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_WEIGHT_ENTITY: "weight_not_mass_unit"}


@pytest.mark.parametrize("unit", ["g", "oz", "kg", "lb", "mg"])
async def test_basic_flow_weight_unit_masses_pass(hass: HomeAssistant, unit) -> None:
    hass.states.async_set(
        WEIGHT, "0.0", {"device_class": "weight", "unit_of_measurement": unit}
    )
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["step_id"] == "extras"


async def test_basic_flow_weight_unit_unknown_yet_is_not_an_error(
    hass: HomeAssistant,
) -> None:
    """A sensor that is unavailable at the moment (no unit to read, none in
    the registry) may still be starting: not an error."""
    hass.states.async_set(WEIGHT, "unavailable", {"device_class": "weight"})
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen", CONF_SCALE_MODE: "basic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEIGHT_ENTITY: WEIGHT}
    )
    assert result["step_id"] == "extras"
