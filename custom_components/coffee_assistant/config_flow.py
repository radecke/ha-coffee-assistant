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
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfMass,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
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
    BEAN_PROFILE,
    BEAN_RATIO,
    BEAN_RATIOS,
    BEAN_SHOT_TIME,
    RATIO_MAX,
    RATIO_MIN,
    SHOT_TIME_MAX,
    SHOT_TIME_MIN,
    bean_ratio_for,
    beans_from_options,
    find_bean,
    make_bean,
    split_beans,
    name_error,
)
from .const import (
    BEAN_NONE,
    CONF_BEANS,
    CONF_DOSE_LOOKBACK,
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_FLOW_ENTITY,
    CONF_IMPORT_FROM,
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
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DEFAULT_OPTIONS,
    DOMAIN,
    SCALE_MODE_BASIC,
    SCALE_MODE_PROVIDER,
    SCALE_SOURCE_KEYS,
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
from .profiles import BUILTIN_LABELS, PROFILE_STANDARD, label_key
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


_STOP_SWITCH_SELECTOR = EntitySelector(EntitySelectorConfig(domain="switch"))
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
        # Pump throttle: the pump power (0-100 %); empty = observe only.
        vol.Optional(CONF_PUMP_POWER): _PUMP_POWER_SELECTOR,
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
DETECTION_KEYS = {str(key) for key in OPTIONS_SCHEMA.schema}

BEAN_SCHEMA = vol.Schema(
    {
        vol.Required(BEAN_NAME): TextSelector(),
        vol.Required(BEAN_RATIO): NumberSelector(
            NumberSelectorConfig(
                min=RATIO_MIN, max=RATIO_MAX, step=0.1, mode=NumberSelectorMode.BOX
            )
        ),
        vol.Optional(BEAN_NOTE): TextSelector(TextSelectorConfig(multiline=True)),
        # Pump throttle: target shot time for this bean; empty = global.
        vol.Optional(BEAN_SHOT_TIME): _number(
            SHOT_TIME_MIN, SHOT_TIME_MAX, 1, UnitOfTime.SECONDS
        ),
    }
)


def bean_schema(profiles: list[str] | list[SelectOptionDict]) -> vol.Schema:
    """BEAN_SCHEMA plus the bean's default pump profile (0.7.0): the
    profiles of the library (0.9.0: value = the stable id, label = the
    label; built-ins translated) and "none" (= no default, the active
    profile stays)."""
    options: list[SelectOptionDict] = [
        p if isinstance(p, dict) else SelectOptionDict(value=p, label=p)
        for p in profiles
    ]
    return BEAN_SCHEMA.extend(
        {
            vol.Optional(BEAN_PROFILE): SelectSelector(
                SelectSelectorConfig(
                    options=[SelectOptionDict(value=BEAN_NONE, label=BEAN_NONE), *options],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key="bean_profile",
                )
            ),
        }
    )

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
        """Optional machine switch and pump power, then create the station."""
        if user_input is not None:
            return await self._finish(user_input)
        return self.async_show_form(
            step_id="extras",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_STOP_SWITCH): _STOP_SWITCH_SELECTOR,
                    vol.Optional(CONF_PUMP_POWER): _PUMP_POWER_SELECTOR,
                }
            ),
        )

    async def _finish(self, extras: dict[str, Any]) -> ConfigFlowResult:
        """Create the entry. unique_id: a random ULID per station. A station
        is a user-named setup without a hardware identity, its scale source
        can be changed, and two stations may share one scale."""
        assert self._name is not None
        await self.async_set_unique_id(ulid_now())
        return self.async_create_entry(
            title=self._name, data={}, options={**self._scale, **extras}
        )


class CoffeeAssistantOptionsFlow(OptionsFlow):
    """Menu: scale source, brew detection and machine switch, grind, beans."""

    def __init__(self) -> None:
        """Initialize."""
        self._bean_id: str | None = None
        # The ratio the edit form showed when it was opened.
        self._shown_ratio: float | None = None

    @property
    def _beans(self) -> list[dict[str, Any]]:
        """With their state (profile, ratios: the integration's store,
        0.8.0b2); not loaded: from the options only. What the flow saves
        carries the state again; the integration takes it back out of the
        options (``AutoStop.async_options_updated``)."""
        try:
            return self.config_entry.runtime_data.autostop.beans
        except AttributeError:
            return beans_from_options(self.config_entry.options)

    def _save_beans(self, beans: list[dict[str, Any]]) -> ConfigFlowResult:
        """Loaded: the beans' profile and ratios go to the integration's
        bean store, the options get their definitions (one options write,
        0.8.0b2). Not loaded: all into the options; the integration takes
        the runtime values over at its next start."""
        options = self.config_entry.options
        try:
            autostop = self.config_entry.runtime_data.autostop
        except AttributeError:
            return self.async_create_entry(data={**options, CONF_BEANS: beans})
        states, definitions = split_beans(beans, options)
        autostop.set_bean_states(
            states, definitions != list(options.get(CONF_BEANS) or [])
        )
        return self.async_create_entry(data={**options, CONF_BEANS: definitions})

    @property
    def _loaded(self) -> bool:
        try:
            self.config_entry.runtime_data.autostop  # noqa: B018
        except AttributeError:
            return False
        return True

    def _profile_options(self) -> list[SelectOptionDict]:
        """The pump profiles: id and label (0.9.0)."""
        entry = self.config_entry
        try:
            profiles = entry.runtime_data.autostop.throttle.profiles.library.profiles
        except AttributeError:  # not loaded: the built-ins only
            return [SelectOptionDict(value=p, label=p) for p in BUILTIN_LABELS]
        return [SelectOptionDict(value=p.id, label=p.label) for p in profiles]

    def _profile_labels(self) -> list[str]:
        """The pump profiles' ids (the option values)."""
        return [o["value"] for o in self._profile_options()]

    def _bean_schema(self) -> vol.Schema:
        return bean_schema(self._profile_options())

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
        menu = ["scale", "detection", "grind", "add_bean"]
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
            else:
                kept = {
                    k: v
                    for k, v in self.config_entry.options.items()
                    if k not in DETECTION_KEYS
                }
                return self.async_create_entry(data={**kept, **user_input})
        values = {
            **DEFAULT_OPTIONS,
            **self.config_entry.options,
            **(user_input or {}),
        }
        return self.async_show_form(
            step_id="detection",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, values),
            errors=errors,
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
    def _bean_from_input(
        bean_id: str,
        user_input: dict[str, Any],
        old: dict[str, Any] | None = None,
        shown: float | None = None,
    ) -> dict[str, Any]:
        """The bean from the form. ``ratio`` is its ratio for the profile
        chosen in the form (Standard without one); its ratios for the other
        profiles (edit: ``old``, the bean as it is now) are kept. A ratio
        left as the form showed it when it was opened (``shown``) is not
        written: neither for a new profile (it was the old profile's) nor
        over a ratio changed while brewing since the form was opened."""
        profile = (
            None
            if user_input.get(BEAN_PROFILE) in (None, BEAN_NONE)
            else user_input.get(BEAN_PROFILE)
        )
        write_ratio = True
        if old is not None:
            moved = label_key(profile or PROFILE_STANDARD) != label_key(
                old.get(BEAN_PROFILE) or PROFILE_STANDARD
            )
            untouched = round(float(user_input[BEAN_RATIO]), 2) == (
                shown if shown is not None else old.get(BEAN_RATIO)
            )
            # Untouched: kept as it is now - except a profile the bean has
            # no ratio for yet, which gets the shown one (as before).
            write_ratio = not untouched or (
                not moved
                and bean_ratio_for(old, profile or PROFILE_STANDARD) is None
            )
        return make_bean(
            bean_id,
            user_input[BEAN_NAME],
            user_input[BEAN_RATIO],
            user_input.get(BEAN_NOTE),
            user_input.get(BEAN_SHOT_TIME),
            profile,
            None if old is None else old.get(BEAN_RATIOS),
            write_ratio,
        )

    async def async_step_add_bean(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New bean profile."""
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
        """Edit name, ratio and note of the chosen bean."""
        bean = find_bean(self._beans, self._bean_id)
        if bean is None:
            return self.async_abort(reason="unknown_bean")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._bean_errors(user_input, bean[BEAN_ID])
            if not errors:
                new = self._bean_from_input(
                    bean[BEAN_ID], user_input, bean, self._shown_ratio
                )
                if BEAN_PROFILE not in new and not self._loaded:
                    # Cleared in the form, entry not loaded: said explicitly
                    # (no key would keep the stored profile, see
                    # ``absorb_bean_options``).
                    new[BEAN_PROFILE] = None
                return self._save_beans(
                    [new if b[BEAN_ID] == bean[BEAN_ID] else b for b in self._beans]
                )
        values = {k: v for k, v in bean.items() if v is not None}
        if user_input is None:
            self._shown_ratio = values.get(BEAN_RATIO)
        # A profile deleted since cannot be suggested (not an option).
        if values.get(BEAN_PROFILE) not in self._profile_labels():
            values.pop(BEAN_PROFILE, None)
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
