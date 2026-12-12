"""Selects: active bean profile, pump throttle mode, active pump profile
(0.7.0), recipe (0.9.0)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .beans import BEAN_ID, BEAN_NAME, find_bean_by_name
from .const import BEAN_NONE, DOMAIN
from .entity import StationStopEntity, StationThrottleEntity
from .station import CoffeeConfigEntry
from .profiles import LibraryError
from .recipes import RECIPE_NONE, RecipeError
from .throttle_model import MODES

PARALLEL_UPDATES = 1

BEAN = SelectEntityDescription(key="bean", translation_key="bean")

THROTTLE_MODE = SelectEntityDescription(
    key="throttle_mode",
    translation_key="throttle_mode",
    options=list(MODES),
    entity_category=EntityCategory.CONFIG,
)

PUMP_PROFILE = SelectEntityDescription(key="pump_profile", translation_key="pump_profile")

RECIPE = SelectEntityDescription(key="recipe", translation_key="recipe")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    station = entry.runtime_data
    async_add_entities(
        [
            StationBeanSelect(station, BEAN),
            StationPumpProfileSelect(station, PUMP_PROFILE),
            StationRecipeSelect(station, RECIPE),
        ]
    )
    if station.has_pump_entities:
        async_add_entities([StationThrottleModeSelect(station, THROTTLE_MODE)])


class StationBeanSelect(StationStopEntity, SelectEntity):
    """Active bean profile; integration state.

    Options are the bean names; "none" only while there are no profiles
    (with profiles one is always active). Selecting a bean sets only the bean.
    """

    @property
    def options(self) -> list[str]:
        """The bean names, or only "none" without profiles."""
        names = [b[BEAN_NAME] for b in self.station.autostop.beans]
        return names or [BEAN_NONE]

    @property
    def current_option(self) -> str:
        """Name of the active bean, or "none"."""
        return self.station.autostop.active_bean_name or BEAN_NONE

    async def async_select_option(self, option: str) -> None:
        """Activate a bean ("none" only without profiles: nothing to do)."""
        autostop = self.station.autostop
        if option == BEAN_NONE:
            if autostop.beans:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="bean_required"
                )
            return
        bean = find_bean_by_name(autostop.beans, option)
        if bean is not None:
            autostop.select_bean(bean[BEAN_ID])


class StationThrottleModeSelect(StationThrottleEntity, SelectEntity):
    """Pump throttle mode: off / observe / throttle (integration state)."""

    @property
    def current_option(self) -> str:
        """The mode."""
        return self.station.autostop.throttle.mode

    async def async_select_option(self, option: str) -> None:
        """Set the mode (takes effect with the next brew)."""
        self.station.autostop.throttle.set_mode(option)


class StationPumpProfileSelect(StationThrottleEntity, SelectEntity):
    """The brew profile (0.7.0, 1.1.0b2): the pump profiles (built-ins and
    imported ones, by label) and the pour-over profiles (by name; decision
    0062); integration state (stop store, recipe store), takes effect at the
    next relay start. The entity keeps its id and unique id from 0.7.0.

    Options: the pump profiles first (as before), then the built-in and
    own pour-over profiles. Attribute ``method``: ``espresso`` or
    ``pourover`` (what the chosen profile is). Choosing a pour-over profile
    leaves the machine, the pump, the auto-stop, the global ratio and the
    target time alone."""

    async def async_added_to_hass(self) -> None:
        """Also follow the auto-stop (``auto_stop_target``: machine switch,
        target ratio or yield); the recipes' changes (the chosen pour-over
        profile, the pour-over profile list) reach it through the throttle
        listener (``RecipeManager._changed``)."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.station.autostop.async_add_listener(self.async_write_ha_state)
        )

    @property
    def suggested_object_id(self) -> str | None:
        """Keeps the entity id of every install: renaming the entity to
        "Brew profile" (1.1.0) must not make a new install's id differ from
        the ones that began with 0.7.0 (D303)."""
        return "Pump profile"

    @property
    def options(self) -> list[str]:
        """All profile names: pump profiles (built-ins first), then the
        pour-over profiles."""
        return self.station.autostop.recipes.profile_options

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``method``; the active pump profile's revision, the running
        shot's phase and the last relay start's outcome (applied / observed /
        not_prepared)."""
        return {
            **self.station.autostop.throttle.profiles.attributes(),
            "method": self.station.autostop.recipes.method,
        }

    @property
    def current_option(self) -> str:
        """The brew profile's name (label for a pump profile)."""
        return self.station.autostop.recipes.profile_option

    async def async_select_option(self, option: str) -> None:
        """Make a profile the brew profile."""
        autostop = self.station.autostop
        try:
            pour_id = autostop.recipes.pour_option_id(option)
            if pour_id is not None:
                autostop.recipes.choose_pour_profile(pour_id)
            else:
                autostop.throttle.select_profile(option)
        except RecipeError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders or None,
            ) from err
        except LibraryError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders={"label": err.label},
            ) from err


class StationRecipeSelect(StationThrottleEntity, SelectEntity):
    """Recipe (0.9.0): "none" or a recipe's name; integration state (the
    recipes' own store). Choosing one applies it (bean, profile, ratio,
    parameters); choosing the chosen one again discards changes by hand.

    Attributes: ``modified`` (the settings differ from the chosen recipe),
    ``modified_fields`` (which: "bean", "profile", "ratio", "temperature"
    or a parameter key such as "target_shot_time"), ``recipe_id``,
    ``method`` (``espresso`` / ``pourover``: the chosen recipe's brew
    method; None while no recipe is chosen). 1.3.0 (decision 0081):
    ``steam_switch`` (the steam switch's entity id, None: feature off),
    ``steam_after_brew`` (the value a brew started now runs with) and
    ``steam_recipe`` (the chosen recipe's own value); both None while no
    espresso recipe is chosen or without a steam switch, and "steam_after_brew" is in
    ``modified_fields`` when they differ."""

    _unrecorded_attributes = frozenset(
        {"modified_fields", "recipe_id", "steam_switch", "steam_after_brew", "steam_recipe"}
    )

    def __init__(self, station: Any, description: SelectEntityDescription) -> None:
        """Initialize; the state is written only when it changes."""
        super().__init__(station, description)
        self._written: tuple | None = None

    async def async_added_to_hass(self) -> None:
        """Follow the throttle (parameters, profile), the auto-stop (bean,
        ratio) and the recipes - writing only on a change."""
        # Not StationThrottleEntity's listener: it writes on every notify.
        await super(StationThrottleEntity, self).async_added_to_hass()
        autostop = self.station.autostop
        self.async_on_remove(autostop.throttle.async_add_listener(self._maybe_write))
        self.async_on_remove(autostop.async_add_listener(self._maybe_write))
        self.async_on_remove(autostop.recipes.async_add_listener(self._maybe_write))

    def _snapshot(self) -> tuple:
        recipes = self.station.autostop.recipes
        return (
            tuple(self.options),
            self.current_option,
            tuple(recipes.modified_fields()),
            recipes.method_of(recipes.active),
            recipes.steam_value(),
            recipes.steam_recipe_value(),
            self.station.autostop.steam_entity,
        )

    @callback
    def async_write_ha_state(self) -> None:
        """Write, remembering what was written."""
        self._written = self._snapshot()
        super().async_write_ha_state()

    @callback
    def _maybe_write(self) -> None:
        recipes = self.station.autostop.recipes
        if self.hass is None or recipes.applying or self._snapshot() == self._written:
            return
        self.async_write_ha_state()

    @property
    def options(self) -> list[str]:
        """"none" and the recipe names."""
        return [RECIPE_NONE, *(r["name"] for r in self.station.autostop.recipes.all)]

    @property
    def current_option(self) -> str:
        """The chosen recipe's name, or "none"."""
        recipe = self.station.autostop.recipes.active
        return recipe["name"] if recipe else RECIPE_NONE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Whether (and where) the settings differ from the chosen recipe."""
        recipes = self.station.autostop.recipes
        recipe = recipes.active
        fields = recipes.modified_fields()
        # Without a steam switch the feature does not show: no values.
        steam = self.station.autostop.steam_entity is not None
        return {
            "modified": bool(fields),
            "modified_fields": fields,
            "recipe_id": recipe["id"] if recipe else None,
            "method": recipes.method_of(recipe),
            "steam_switch": self.station.autostop.steam_entity,
            "steam_after_brew": recipes.steam_value() if steam else None,
            "steam_recipe": recipes.steam_recipe_value() if steam else None,
        }

    async def async_select_option(self, option: str) -> None:
        """Choose (and apply) a recipe, or none."""
        try:
            self.station.autostop.recipes.select(option)
        except RecipeError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders or None,
            ) from err
