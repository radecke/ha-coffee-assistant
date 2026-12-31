"""Config flow of Coffee Assistant: one station per entry.

A station is configured in steps: ``user`` (name + scale mode), then
``provider`` (a scale integration that registered a provider) or ``basic``
(plain entities), then ``extras`` (machine switch, pump power). The options flow
carries the options of DiFluid Microbalance 1.0.0b9 over 1:1 (same keys,
defaults, validation) and can change the scale source.

DiFluid import: when a DiFluid Microbalance entry with data exists that was
not imported yet, the first step is a menu (new station / import). The import
picks the entry's device as the scale (provider mode), proposes its title as
the name, asks for a confirmation when a station with data or the same scale
exists, and creates the station with the normalised options and
``data = {CONF_IMPORT_FROM: <DiFluid entry id>}``; the stores are written on
the station's first setup (``importer.py``).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import (
    CONF_NAME,
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfMass,
    UnitOfPressure,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
from homeassistant.util.ulid import ulid_now
from homeassistant.util.unit_conversion import MassConverter

from .beans import (
    BEAN_ID,
    BEAN_NAME,
    BEAN_NOTE,
    BEAN_SHOT_TIME,
    SHOT_TIME_MAX,
    SHOT_TIME_MIN,
    find_bean,
    make_bean,
    name_error,
)
from .const import (
    CONF_DEVICE_MODE,
    CONF_DOSE_LOOKBACK,
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_FLOW_ENTITY,
    CONF_FULL_FLOW_START,
    CONF_HALF_FLOW_START,
    CONF_IMPORT_FROM,
    CONF_GRIND_MAX,
    CONF_GRIND_MIN,
    CONF_GRIND_STEP,
    CONF_MAX_PRESSURE,
    CONF_MIN_DURATION,
    CONF_MIN_YIELD,
    CONF_PRESSURE_SENSOR,
    CONF_PROVIDER_DEVICE,
    CONF_PUMP_MIN_START,
    CONF_PUMP_POWER,
    CONF_BOILER_TEMPERATURE,
    CONF_STEAM_SWITCH,
    CONF_REST_FLOW_START,
    CONF_SCALE_MODE,
    CONF_STABILITY_SECONDS,
    CONF_STABILITY_TOLERANCE,
    CONF_STOP_SWITCH,
    CONF_STOP_SWITCH_TYPE,
    CONF_TAIL_SECONDS,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DEFAULT_DEVICE_MODE,
    DEFAULT_MAX_PRESSURE,
    DEFAULT_OPTIONS,
    DOMAIN,
    MAX_PRESSURE_MAX,
    MAX_PRESSURE_MIN,
    MAX_PRESSURE_STEP,
    SCALE_MODE_BASIC,
    SCALE_MODE_PROVIDER,
    SCALE_SOURCE_KEYS,
    SWITCH_TYPE_RELAY,
    SWITCH_TYPE_SOCKET,
    SWITCH_TYPES,
    machine_switch_kind,
)
from .throttle import (
    FULL_FLOW_MAX,
    FULL_FLOW_MIN,
    HALF_FLOW_MAX,
    HALF_FLOW_MIN,
    PUMP_MIN_MAX,
    PUMP_MIN_MIN,
    REST_FLOW_MAX,
    REST_FLOW_MIN,
)
from .importer import (
    ImportFailed,
    async_build_plan,
    async_candidates,
    async_marker,
    async_outdated_candidates,
    async_station_has_data,
    async_unloaded_candidates,
    difluid_device_id,
)
from .provider_api import DATA_PROVIDERS, ProviderError, check_provider
from .recipes import grind_config, grind_error, round_grind
from .source import entity_device_class, entity_exists


_LOGGER = logging.getLogger(__name__)


# ------------------------------------------------------ scale source helpers


def _device_label(hass: HomeAssistant, device_id: str) -> str:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return device_id
    return device.name_by_user or device.name or device_id


def provider_choices(
    hass: HomeAssistant, current: str | None = None
) -> list[SelectOptionDict]:
    """Devices whose provider is registered and usable (``check_provider``).

    ``current`` (options flow) stays listed even when its provider is not
    loaded right now, so the form can show the present choice."""
    options: dict[str, str] = {}
    for device_id, provider in hass.data.get(DATA_PROVIDERS, {}).items():
        try:
            check_provider(provider)
        except ProviderError:
            continue
        options[device_id] = _device_label(hass, device_id)
    if current and current not in options:
        options[current] = _device_label(hass, current)
    return [SelectOptionDict(value=k, label=v) for k, v in options.items()]


def provider_error(hass: HomeAssistant, device_id: str) -> str | None:
    """Error key when the chosen device's provider cannot be used now."""
    provider = hass.data.get(DATA_PROVIDERS, {}).get(device_id)
    if provider is None:
        return "provider_unavailable"
    try:
        check_provider(provider)
    except ProviderError:
        return "incompatible_provider"
    return None


def mode_schema_field(has_provider: bool) -> SelectSelector:
    """The scale mode; the provider mode only when one is registered."""
    modes = [SCALE_MODE_BASIC]
    if has_provider:
        modes.insert(0, SCALE_MODE_PROVIDER)
    return SelectSelector(
        SelectSelectorConfig(
            options=modes,
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="scale_mode",
        )
    )


def basic_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_WEIGHT_ENTITY): EntitySelector(
                EntitySelectorConfig(
                    domain="sensor", device_class=SensorDeviceClass.WEIGHT
                )
            ),
            vol.Optional(CONF_FLOW_ENTITY): EntitySelector(
                EntitySelectorConfig(domain="sensor")
            ),
            vol.Optional(CONF_TARE_ENTITY): EntitySelector(
                EntitySelectorConfig(domain="button")
            ),
            vol.Optional(CONF_TIMER_ENTITY): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor")
            ),
        }
    )


_BASIC_DOMAINS = {
    CONF_WEIGHT_ENTITY: "sensor",
    CONF_FLOW_ENTITY: "sensor",
    CONF_TARE_ENTITY: "button",
    CONF_TIMER_ENTITY: "binary_sensor",
}


def basic_errors(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """Server-side check of the basic-mode entities (the selector only
    filters in the UI): the entity must exist, and the weight sensor needs the
    device class weight."""
    errors: dict[str, str] = {}
    for key, domain in _BASIC_DOMAINS.items():
        entity_id = user_input.get(key)
        if not entity_id:
            continue
        if not entity_id.startswith(f"{domain}."):
            errors[key] = "wrong_domain"
        elif not entity_exists(hass, entity_id):
            errors[key] = "entity_not_found"
        elif key == CONF_WEIGHT_ENTITY:
            if entity_device_class(hass, entity_id) != SensorDeviceClass.WEIGHT:
                errors[key] = "weight_not_weight"
            elif _weight_unit_is_no_mass(hass, entity_id):
                errors[key] = "weight_not_mass_unit"
    return errors


def _weight_unit_is_no_mass(hass: HomeAssistant, entity_id: str) -> bool:
    """The weight sensor's unit is known and is not a mass Home Assistant can
    convert to grams (``MassConverter``): the adapter would take every value
    as "no weight". Not known yet (no state with a value, no unit in the
    registry): no error, the sensor may still be starting."""
    state = hass.states.get(entity_id)
    if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        unit = state.attributes.get("unit_of_measurement")
    else:
        entry = er.async_get(hass).async_get(entity_id)
        unit = None if entry is None else (
            entry.unit_of_measurement or entry.original_unit_of_measurement
        )
        if unit is None:
            return False
    return unit not in MassConverter.VALID_UNITS


def with_scale(options: dict[str, Any], scale: dict[str, Any]) -> dict[str, Any]:
    """``options`` with the scale source replaced as a group (keys of the
    other mode and cleared optional entities are dropped)."""
    kept = {k: v for k, v in options.items() if k not in SCALE_SOURCE_KEYS}
    return {**kept, **scale}


def _number(
    minimum: float, maximum: float, step: float, unit: str
) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=NumberSelectorMode.BOX,
        )
    )


_PUMP_START_KEYS = (
    CONF_PUMP_MIN_START, CONF_FULL_FLOW_START, CONF_HALF_FLOW_START, CONF_REST_FLOW_START,
)
_STOP_SWITCH_SELECTOR = EntitySelector(EntitySelectorConfig(domain="switch"))
_STOP_SWITCH_TYPE_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=list(SWITCH_TYPES),
        mode=SelectSelectorMode.DROPDOWN,
        translation_key="stop_switch_type",
    )
)
_PUMP_POWER_SELECTOR = EntitySelector(EntitySelectorConfig(domain="number"))
_SECONDS = UnitOfTime.SECONDS
_GRAMS = UnitOfMass.GRAMS
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TAIL_SECONDS): _number(0, 30, 0.5, _SECONDS),
        vol.Required(CONF_MIN_DURATION): _number(0, 120, 1, _SECONDS),
        vol.Required(CONF_MIN_YIELD): _number(0, 100, 0.5, _GRAMS),
        vol.Required(CONF_DOSE_MIN): _number(1, 100, 0.5, _GRAMS),
        vol.Required(CONF_DOSE_MAX): _number(1, 100, 0.5, _GRAMS),
        vol.Required(CONF_STABILITY_TOLERANCE): _number(0.1, 5, 0.1, _GRAMS),
        vol.Required(CONF_STABILITY_SECONDS): _number(1, 30, 0.5, _SECONDS),
        vol.Required(CONF_DOSE_LOOKBACK): _number(1, 240, 1, UnitOfTime.MINUTES),
        # Adaptive stop: turned off at the target; empty = feature off.
        vol.Optional(CONF_STOP_SWITCH): _STOP_SWITCH_SELECTOR,
        # Kind of that switch: required with a switch (``machine_errors``).
        vol.Optional(CONF_STOP_SWITCH_TYPE): _STOP_SWITCH_TYPE_SELECTOR,
        # Pump throttle: the pump power (0-100 %); empty = observe only.
        vol.Optional(CONF_PUMP_POWER): _PUMP_POWER_SELECTOR,
        # Heat for steam (1.3.0): turned on at the end of a brew whose recipe
        # asks for it; empty = feature off.
        vol.Optional(CONF_STEAM_SWITCH): _STOP_SWITCH_SELECTOR,
        # Analysis (1.6.0): the boiler temperature, read at a brew's start.
        vol.Optional(CONF_BOILER_TEMPERATURE): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="temperature")
        ),
    }
)


# Grind setting range (1.0.0b5): free numbers, checked together
# (``recipes.grind_error``).
def _free_number() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
    )


def _grind_error_field(error: str, values: tuple[Any, Any, Any]) -> str:
    """The form field a grind range error belongs to: the range at Max,
    the step's errors at Step, too many decimals at the first field that
    has them."""
    if error == "grind_range":
        return CONF_GRIND_MAX
    if error == "grind_decimals":
        for key, value in zip(
            (CONF_GRIND_MIN, CONF_GRIND_MAX, CONF_GRIND_STEP), values, strict=True
        ):
            if round_grind(value) != value:
                return key
    return CONF_GRIND_STEP


GRIND_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_GRIND_MIN): _free_number(),
        vol.Required(CONF_GRIND_MAX): _free_number(),
        vol.Required(CONF_GRIND_STEP): _free_number(),
    }
)


# Keys the detection form owns; everything else in the options (bean
# profiles) is kept when it is saved.
def machine_errors(values: Mapping[str, Any]) -> dict[str, str]:
    """Errors at the fields of the machine switch and the pump power: a
    switch needs its kind (no default), and the pump power needs a relay (a
    plug and no switch cannot start the pump). Without a switch the kind is
    ignored."""
    errors: dict[str, str] = {}
    if not values.get(CONF_STOP_SWITCH):
        if values.get(CONF_PUMP_POWER):
            errors[CONF_PUMP_POWER] = "pump_power_needs_relay"
        return errors
    kind = values.get(CONF_STOP_SWITCH_TYPE)
    if kind not in SWITCH_TYPES:
        errors[CONF_STOP_SWITCH_TYPE] = "stop_switch_type_required"
    elif kind == SWITCH_TYPE_SOCKET and values.get(CONF_PUMP_POWER):
        errors[CONF_PUMP_POWER] = "pump_power_needs_relay"
    return errors


def drop_unused_kind(values: dict[str, Any]) -> dict[str, Any]:
    """Without a machine switch its kind is not stored."""
    if not values.get(CONF_STOP_SWITCH):
        values.pop(CONF_STOP_SWITCH_TYPE, None)
    return values


DETECTION_KEYS = {str(key) for key in OPTIONS_SCHEMA.schema}

# Pressure sensor (1.2.0a1): a pressure sensor entity (empty = no pressure
# feature) and the machine's maximum pressure.
PRESSURE_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_PRESSURE_SENSOR): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="pressure")
        ),
        vol.Required(CONF_MAX_PRESSURE, default=DEFAULT_MAX_PRESSURE): _number(
            MAX_PRESSURE_MIN, MAX_PRESSURE_MAX, MAX_PRESSURE_STEP, UnitOfPressure.BAR
        ),
        # 1.2.0a3: the pump device's own pressure controller (ESPHome component
        # ``psm_pump``); on by default, only acts where the device has it.
        vol.Optional(CONF_DEVICE_MODE, default=DEFAULT_DEVICE_MODE): BooleanSelector(),
    }
)
PRESSURE_KEYS = {str(key) for key in PRESSURE_SCHEMA.schema}

BEAN_SCHEMA = vol.Schema(
    {
        vol.Required(BEAN_NAME): TextSelector(),
        vol.Optional(BEAN_NOTE): TextSelector(TextSelectorConfig(multiline=True)),
        # Pump throttle: target shot time for this bean; empty = global.
        vol.Optional(BEAN_SHOT_TIME): _number(
            SHOT_TIME_MIN, SHOT_TIME_MAX, 1, UnitOfTime.SECONDS
        ),
    }
)


_PUMP_DOCS = "https://github.com/radecke/ha-coffee-assistant/blob/main/docs/pump-control.md"
# Link targets of the steps ``pump`` and ``done_pump`` (hassfest does not allow
# URLs inside translation strings, so they are passed as placeholders).
PUMP_DOC_PLACEHOLDERS = {
    "url_pump_minimum": f"{_PUMP_DOCS}#pump-minimum-and-scaled-powers",
    "url_full_flow": f"{_PUMP_DOCS}#how-to-measure-the-flow-at-100-",
    "url_half_flow": f"{_PUMP_DOCS}#how-to-measure-the-flow-at-50-",
    "url_rest_flow": f"{_PUMP_DOCS}#how-to-measure-the-flow-at-pump-minimum",
}


class CoffeeAssistantConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a coffee station."""

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return CoffeeAssistantOptionsFlow()

    def __init__(self) -> None:
        self._name: str | None = None
        self._scale: dict[str, Any] = {}
        self._extras: dict[str, Any] = {}
        # DiFluid import: the entries on offer, the chosen one, its plan.
        self._candidates: dict[str, ConfigEntry] = {}
        self._source: ConfigEntry | None = None
        self._import_options: dict[str, Any] = {}
        self._menu_done = False
        self._outdated: list[ConfigEntry] = []
        self._unloaded: list[ConfigEntry] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name and scale mode; a menu first when DiFluid data can be imported."""
        if user_input is None and not self._menu_done:
            self._menu_done = True
            self._candidates = {
                e.entry_id: e for e in await async_candidates(self.hass)
            }
            if self._candidates:
                return await self.async_step_menu()
            self._unloaded = await async_unloaded_candidates(self.hass)
            if self._unloaded:
                return await self.async_step_difluid_not_loaded()
            self._outdated = await async_outdated_candidates(self.hass)
            if self._outdated:
                return await self.async_step_difluid_update()
        return await self._async_step_station(user_input)

    async def async_step_difluid_not_loaded(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """DiFluid data exists and that DiFluid could provide the scale, but
        it is not loaded: no import is offered; say so, then go on (with the
        update hint when another entry is too old, else a new station)."""
        if user_input is not None:
            self._outdated = await async_outdated_candidates(self.hass)
            if self._outdated:
                return await self.async_step_difluid_update()
            return await self._async_step_station(None)
        return self.async_show_form(
            step_id="difluid_not_loaded",
            data_schema=vol.Schema({}),
            description_placeholders={
                "scales": ", ".join(e.title for e in self._unloaded)
            },
        )

    async def async_step_difluid_update(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """DiFluid data exists, but that DiFluid is too old to hand it over:
        no import is offered; say so, then go on with a new station."""
        if user_input is not None:
            return await self._async_step_station(None)
        return self.async_show_form(
            step_id="difluid_update",
            data_schema=vol.Schema({}),
            description_placeholders={
                "scales": ", ".join(e.title for e in self._outdated)
            },
        )

    async def async_step_menu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New station or import (a menu has no input of its own)."""
        return self.async_show_menu(
            step_id="menu", menu_options=["station", "import_difluid"]
        )

    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Menu choice: a new station without imported data."""
        return await self._async_step_station(None)

    # ------------------------------------------------------- DiFluid import

    async def async_step_import_difluid(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the DiFluid scale whose data is taken over."""
        self._candidates = {e.entry_id: e for e in await async_candidates(self.hass)}
        if not self._candidates:
            return self.async_abort(reason="nothing_to_import")
        if user_input is None and len(self._candidates) > 1:
            return self.async_show_form(
                step_id="import_difluid",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_IMPORT_FROM): SelectSelector(
                            SelectSelectorConfig(
                                options=[
                                    SelectOptionDict(value=e.entry_id, label=e.title)
                                    for e in self._candidates.values()
                                ],
                                mode=SelectSelectorMode.DROPDOWN,
                            )
                        )
                    }
                ),
            )
        chosen = (
            user_input[CONF_IMPORT_FROM]
            if user_input is not None
            else next(iter(self._candidates))
        )
        source = self._candidates.get(chosen)
        if source is None:
            return self.async_abort(reason="nothing_to_import")
        try:
            # Dry run: reads and normalises everything, writes nothing. A
            # file that cannot be read stops here, before anything exists.
            plan = await async_build_plan(self.hass, source)
        except ImportFailed:
            _LOGGER.warning("DiFluid data not importable", exc_info=True)
            return self.async_abort(reason="import_unreadable")
        device_id = difluid_device_id(self.hass, source)
        assert device_id is not None  # candidates have a device
        self._source = source
        self._import_options = plan.options
        self._scale = {
            CONF_SCALE_MODE: SCALE_MODE_PROVIDER,
            CONF_PROVIDER_DEVICE: device_id,
        }
        return await self.async_step_import_name()

    async def async_step_import_name(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The station's name; the DiFluid entry's title is proposed."""
        assert self._source is not None
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            if await self._existing_overlap():
                return await self.async_step_import_confirm()
            return await self._finish_import()
        return self.async_show_form(
            step_id="import_name",
            data_schema=vol.Schema(
                {vol.Required(CONF_NAME, default=self._source.title): TextSelector()}
            ),
            description_placeholders={"source": self._source.title},
        )

    async def _existing_overlap(self) -> str | None:
        """Title of a station that already holds data or uses the same scale
        (None: none)."""
        for station in self._async_current_entries():
            if (
                station.options.get(CONF_PROVIDER_DEVICE)
                == self._scale[CONF_PROVIDER_DEVICE]
                or await async_station_has_data(self.hass, station)
            ):
                return station.title
        return None

    async def async_step_import_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Stations with data exist: the import creates one more, separate
        station and never changes an existing one; ask first."""
        assert self._source is not None
        if user_input is not None:
            return await self._finish_import()
        return self.async_show_form(
            step_id="import_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "station": await self._existing_overlap() or "",
                "source": self._source.title,
            },
        )

    async def _finish_import(self) -> ConfigFlowResult:
        """Create the station; its first setup writes the stores."""
        assert self._source is not None and self._name is not None
        if await async_marker(self.hass, self._source.entry_id) is not None:
            return self.async_abort(reason="nothing_to_import")
        await self.async_set_unique_id(ulid_now())
        return self.async_create_entry(
            title=self._name,
            data={CONF_IMPORT_FROM: self._source.entry_id},
            options=with_scale(self._import_options, self._scale),
        )

    async def _async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name and scale mode."""
        has_provider = bool(provider_choices(self.hass))
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            # A provider that went away since the form was shown: the provider
            # step aborts with "no_scale".
            if user_input[CONF_SCALE_MODE] == SCALE_MODE_PROVIDER:
                return await self.async_step_provider()
            return await self.async_step_basic()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default="Coffee station"): TextSelector(),
                    vol.Required(
                        CONF_SCALE_MODE,
                        default=SCALE_MODE_PROVIDER if has_provider else SCALE_MODE_BASIC,
                    ): mode_schema_field(has_provider),
                }
            ),
        )

    async def async_step_provider(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a device with a registered, compatible provider."""
        choices = provider_choices(self.hass)
        if not choices and user_input is None:
            return self.async_abort(reason="no_scale")
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = user_input[CONF_PROVIDER_DEVICE]
            # Keep the submitted device in the list so the form can show it
            # next to its error.
            choices = provider_choices(self.hass, device_id)
            # The provider may have changed since the list was built.
            if error := provider_error(self.hass, device_id):
                errors[CONF_PROVIDER_DEVICE] = error
            else:
                self._scale = {
                    CONF_SCALE_MODE: SCALE_MODE_PROVIDER,
                    CONF_PROVIDER_DEVICE: device_id,
                }
                return await self.async_step_extras()
        return self.async_show_form(
            step_id="provider",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROVIDER_DEVICE): SelectSelector(
                        SelectSelectorConfig(
                            options=choices, mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_basic(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Basic mode: the scale's entities."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = basic_errors(self.hass, user_input)
            if not errors:
                self._scale = {CONF_SCALE_MODE: SCALE_MODE_BASIC, **user_input}
                return await self.async_step_extras()
        return self.async_show_form(
            step_id="basic",
            data_schema=self.add_suggested_values_to_schema(
                basic_schema(), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_extras(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional machine switch (with its kind) and pump power, then the
        pump values (a relay with pump power) or the last page."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = machine_errors(user_input)
            if not errors:
                return await self._finish(drop_unused_kind(dict(user_input)))
        return self.async_show_form(
            step_id="extras",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional(CONF_STOP_SWITCH): _STOP_SWITCH_SELECTOR,
                        vol.Optional(CONF_STOP_SWITCH_TYPE): _STOP_SWITCH_TYPE_SELECTOR,
                        vol.Optional(CONF_PUMP_POWER): _PUMP_POWER_SELECTOR,
                    }
                ),
                user_input or {},
            ),
            errors=errors,
        )

    async def _finish(self, extras: dict[str, Any]) -> ConfigFlowResult:
        """The machine control is complete: the pump values for a relay with
        pump power, else the last page (one of four, by what was set up)."""
        self._extras = extras
        kind = machine_switch_kind(extras)
        if kind == SWITCH_TYPE_RELAY and extras.get(CONF_PUMP_POWER):
            return await self.async_step_pump()
        return await self._async_last_page()

    async def _async_last_page(self) -> ConfigFlowResult:
        """The last page: no switch, plug, relay, or relay with pump power
        and a pump value still empty."""
        kind = machine_switch_kind(self._extras)
        if kind is None:
            return await self.async_step_done_no_switch()
        if kind == SWITCH_TYPE_SOCKET:
            return await self.async_step_done_socket()
        if self._extras.get(CONF_PUMP_POWER) and not all(
            self._extras.get(key) for key in _PUMP_START_KEYS
        ):
            return await self.async_step_done_pump()
        return await self.async_step_done()

    async def async_step_pump(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The measured pump values of a relay with pump power. All optional;
        empty (or 0) = not measured yet. They become the start values of the
        entities Pump minimum, Flow at 100 %, Flow at 50 % and Flow at pump
        minimum (taken over into the store at the first setup)."""
        if user_input is not None:
            self._extras = {
                **self._extras,
                **{k: v for k, v in user_input.items() if v and v > 0},
            }
            return await self._async_last_page()
        return self.async_show_form(
            step_id="pump",
            description_placeholders=PUMP_DOC_PLACEHOLDERS,
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_PUMP_MIN_START): _number(
                        PUMP_MIN_MIN, PUMP_MIN_MAX, 1, PERCENTAGE
                    ),
                    vol.Optional(CONF_FULL_FLOW_START): _number(
                        FULL_FLOW_MIN, FULL_FLOW_MAX, 0.1, "g/s"
                    ),
                    vol.Optional(CONF_HALF_FLOW_START): _number(
                        HALF_FLOW_MIN, HALF_FLOW_MAX, 0.1, "g/s"
                    ),
                    vol.Optional(CONF_REST_FLOW_START): _number(
                        REST_FLOW_MIN, REST_FLOW_MAX, 0.01, "g/s"
                    ),
                }
            ),
        )

    async def async_step_done(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Last page of a new station with a machine switch: the card, how a
        brew starts, that the auto-stop learns. Nothing to enter."""
        if user_input is not None:
            return await self._create_station()
        return self.async_show_form(step_id="done", data_schema=vol.Schema({}))

    async def async_step_done_socket(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The last page for a plug: the brew starts at the machine; the
        auto-stop turns the plug off at the target."""
        if user_input is not None:
            return await self._create_station()
        return self.async_show_form(step_id="done_socket", data_schema=vol.Schema({}))

    async def async_step_done_pump(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The last page for a relay with pump power and a pump value still
        empty: it says how to measure them."""
        if user_input is not None:
            return await self._create_station()
        return self.async_show_form(
            step_id="done_pump",
            data_schema=vol.Schema({}),
            description_placeholders=PUMP_DOC_PLACEHOLDERS,
        )

    async def async_step_done_no_switch(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The same page without the auto-stop point (no machine switch)."""
        if user_input is not None:
            return await self._create_station()
        return self.async_show_form(
            step_id="done_no_switch", data_schema=vol.Schema({})
        )

    async def _create_station(self) -> ConfigFlowResult:
        """Create the entry. unique_id: a random ULID per station. A station
        is a user-named setup without a hardware identity, its scale source
        can be changed, and two stations may share one scale."""
        assert self._name is not None
        await self.async_set_unique_id(ulid_now())
        return self.async_create_entry(
            title=self._name, data={}, options={**self._scale, **self._extras}
        )


class CoffeeAssistantOptionsFlow(OptionsFlow):
    """Menu: scale source, brew detection and machine switch, grind, beans."""

    def __init__(self) -> None:
        """Initialize."""
        self._bean_id: str | None = None

    @property
    def _beans(self) -> list[dict[str, Any]]:
        """The beans of the integration's bean store (D400); not loaded: none
        (the bean steps then abort)."""
        try:
            return self.config_entry.runtime_data.autostop.beans
        except AttributeError:
            return []

    def _save_beans(self, beans: list[dict[str, Any]]) -> ConfigFlowResult:
        """The beans go to the integration's bean store, never to the options
        (D400). The flow ends with the options it already has: they are not
        changed here (the beans in them are an old stock the store took over
        once)."""
        try:
            autostop = self.config_entry.runtime_data.autostop
        except AttributeError:
            return self.async_abort(reason="not_loaded")
        autostop.set_beans(beans)
        return self.async_create_entry(data=dict(self.config_entry.options))

    @property
    def _loaded(self) -> bool:
        try:
            self.config_entry.runtime_data.autostop  # noqa: B018
        except AttributeError:
            return False
        return True

    def _bean_schema(self) -> vol.Schema:
        return BEAN_SCHEMA

    def _bean_select(self) -> SelectSelector:
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=b[BEAN_ID], label=b[BEAN_NAME])
                    for b in self._beans
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """What to change."""
        menu = ["scale", "detection", "grind", "pressure"]
        if self._loaded:
            # The beans live in the bean store of the running entry (D400):
            # not loaded, there is nothing to change them in.
            menu.append("add_bean")
            if self._beans:
                menu += ["edit_bean", "delete_bean"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    # ----------------------------------------------------------- scale source

    async def async_step_scale(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the scale source: first the mode."""
        current = self.config_entry.options.get(CONF_PROVIDER_DEVICE)
        has_provider = bool(provider_choices(self.hass, current))
        if user_input is not None:
            if user_input[CONF_SCALE_MODE] == SCALE_MODE_PROVIDER:
                return await self.async_step_scale_provider()
            return await self.async_step_scale_basic()
        mode = self.config_entry.options.get(CONF_SCALE_MODE, SCALE_MODE_BASIC)
        return self.async_show_form(
            step_id="scale",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCALE_MODE, default=mode): mode_schema_field(
                        has_provider
                    )
                }
            ),
        )

    async def async_step_scale_provider(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the scale source: a device with a provider."""
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = user_input[CONF_PROVIDER_DEVICE]
            if error := provider_error(self.hass, device_id):
                errors[CONF_PROVIDER_DEVICE] = error
            else:
                return self.async_create_entry(
                    data=with_scale(
                        dict(options),
                        {
                            CONF_SCALE_MODE: SCALE_MODE_PROVIDER,
                            CONF_PROVIDER_DEVICE: device_id,
                        },
                    )
                )
        current = options.get(CONF_PROVIDER_DEVICE)
        return self.async_show_form(
            step_id="scale_provider",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_PROVIDER_DEVICE): SelectSelector(
                            SelectSelectorConfig(
                                options=provider_choices(self.hass, current),
                                mode=SelectSelectorMode.DROPDOWN,
                            )
                        )
                    }
                ),
                {CONF_PROVIDER_DEVICE: current, **(user_input or {})},
            ),
            errors=errors,
        )

    async def async_step_scale_basic(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the scale source: the scale's entities."""
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = basic_errors(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    data=with_scale(
                        dict(options),
                        {CONF_SCALE_MODE: SCALE_MODE_BASIC, **user_input},
                    )
                )
        current = {k: options[k] for k in _BASIC_DOMAINS if k in options}
        return self.async_show_form(
            step_id="scale_basic",
            data_schema=self.add_suggested_values_to_schema(
                basic_schema(), {**current, **(user_input or {})}
            ),
            errors=errors,
        )

    async def async_step_detection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Brew detection thresholds and the machine switch."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_DOSE_MIN] >= user_input[CONF_DOSE_MAX]:
                errors["base"] = "dose_range"
            errors.update(machine_errors(user_input))
            if not errors:
                kept = {
                    k: v
                    for k, v in self.config_entry.options.items()
                    if k not in DETECTION_KEYS
                }
                return self.async_create_entry(
                    data=drop_unused_kind({**kept, **user_input})
                )
        values = {
            **DEFAULT_OPTIONS,
            **self.config_entry.options,
            **(user_input or {}),
        }
        if user_input is None and CONF_STOP_SWITCH_TYPE not in values:
            # A station from before the option existed: its switch is a relay
            # (shown, so saving the page does not ask for it).
            if kind := machine_switch_kind(self.config_entry.options):
                values[CONF_STOP_SWITCH_TYPE] = kind
        return self.async_show_form(
            step_id="detection",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, values),
            errors=errors,
        )

    async def async_step_pressure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The pressure sensor and the machine's maximum pressure (1.2.0a1).
        Applies live (the station follows the new sensor at once)."""
        if user_input is not None:
            kept = {
                k: v for k, v in self.config_entry.options.items() if k not in PRESSURE_KEYS
            }
            data = {**kept, CONF_MAX_PRESSURE: float(user_input[CONF_MAX_PRESSURE])}
            if user_input.get(CONF_PRESSURE_SENSOR):
                data[CONF_PRESSURE_SENSOR] = user_input[CONF_PRESSURE_SENSOR]
            if not user_input.get(CONF_DEVICE_MODE, DEFAULT_DEVICE_MODE):
                data[CONF_DEVICE_MODE] = False  # only the exception is stored
            return self.async_create_entry(data=data)
        values = {
            CONF_MAX_PRESSURE: DEFAULT_MAX_PRESSURE,
            CONF_DEVICE_MODE: DEFAULT_DEVICE_MODE,
            **{k: v for k, v in self.config_entry.options.items() if k in PRESSURE_KEYS},
        }
        return self.async_show_form(
            step_id="pressure",
            data_schema=self.add_suggested_values_to_schema(PRESSURE_SCHEMA, values),
        )

    async def async_step_grind(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Range and step of the grind setting (1.0.0b5). Saving changes
        no stored value (number or recipes): one outside the new range is
        kept and shown as such (``in_range: false``)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            values = (
                user_input[CONF_GRIND_MIN],
                user_input[CONF_GRIND_MAX],
                user_input[CONF_GRIND_STEP],
            )
            if error := grind_error(*values):
                errors[_grind_error_field(error, values)] = error
            else:
                lo, hi, step = (float(v) for v in values)
                return self.async_create_entry(
                    data={
                        **self.config_entry.options,
                        CONF_GRIND_MIN: lo,
                        CONF_GRIND_MAX: hi,
                        CONF_GRIND_STEP: step,
                    }
                )
        lo, hi, step = grind_config(self.config_entry.options)
        values = {
            CONF_GRIND_MIN: lo,
            CONF_GRIND_MAX: hi,
            CONF_GRIND_STEP: step,
            **(user_input or {}),
        }
        return self.async_show_form(
            step_id="grind",
            data_schema=self.add_suggested_values_to_schema(GRIND_SCHEMA, values),
            errors=errors,
        )

    def _bean_errors(self, user_input: dict[str, Any], own_id: str | None) -> dict:
        error = name_error(self._beans, user_input.get(BEAN_NAME), own_id)
        return {BEAN_NAME: error} if error else {}

    @staticmethod
    def _bean_from_input(bean_id: str, user_input: dict[str, Any]) -> dict[str, Any]:
        """The bean from the form: name, note, target shot time."""
        return make_bean(
            bean_id,
            user_input[BEAN_NAME],
            user_input.get(BEAN_NOTE),
            user_input.get(BEAN_SHOT_TIME),
        )

    async def async_step_add_bean(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New bean profile."""
        if not self._loaded:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._bean_errors(user_input, None)
            if not errors:
                bean = self._bean_from_input(ulid_now(), user_input)
                return self._save_beans([*self._beans, bean])
        return self.async_show_form(
            step_id="add_bean",
            data_schema=self.add_suggested_values_to_schema(
                self._bean_schema(), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_edit_bean(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the bean profile to edit."""
        if not self._loaded:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            self._bean_id = user_input[BEAN_ID]
            return await self.async_step_edit_bean_details()
        return self.async_show_form(
            step_id="edit_bean",
            data_schema=vol.Schema({vol.Required(BEAN_ID): self._bean_select()}),
        )

    async def async_step_edit_bean_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit name, note and target shot time of the chosen bean."""
        if not self._loaded:
            return self.async_abort(reason="not_loaded")
        bean = find_bean(self._beans, self._bean_id)
        if bean is None:
            return self.async_abort(reason="unknown_bean")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._bean_errors(user_input, bean[BEAN_ID])
            if not errors:
                new = self._bean_from_input(bean[BEAN_ID], user_input)
                # A new name also renames the bean's recipes (like the service).
                self.config_entry.runtime_data.autostop.rename_bean(
                    bean[BEAN_ID], new[BEAN_NAME]
                )
                return self._save_beans(
                    [new if b[BEAN_ID] == bean[BEAN_ID] else b for b in self._beans]
                )
        values = {k: v for k, v in bean.items() if v is not None}
        return self.async_show_form(
            step_id="edit_bean_details",
            data_schema=self.add_suggested_values_to_schema(
                self._bean_schema(), {**values, **(user_input or {})}
            ),
            errors=errors,
            description_placeholders={"name": bean[BEAN_NAME]},
        )

    async def async_step_delete_bean(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete a bean profile (stored brews keep its name). A bean a
        recipe uses stays (0.9.0): the form names the recipes."""
        if not self._loaded:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        placeholders = {"recipes": ""}
        if user_input is not None:
            bean_id = user_input[BEAN_ID]
            try:
                using = self.config_entry.runtime_data.autostop.recipes.using_bean(bean_id)
            except AttributeError:  # not loaded: the recipes are not known
                using = []
            if using:
                errors[BEAN_ID] = "bean_in_recipe"
                placeholders["recipes"] = ", ".join(using)
            else:
                return self._save_beans(
                    [b for b in self._beans if b[BEAN_ID] != bean_id]
                )
        return self.async_show_form(
            step_id="delete_bean",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(BEAN_ID): self._bean_select()}),
                user_input or {},
            ),
            errors=errors,
            description_placeholders=placeholders,
        )
