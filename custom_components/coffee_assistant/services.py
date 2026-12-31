"""Services: delete a stored brew, learn the auto-stop from a past brew,
add and delete bean profiles (e.g. from a dashboard), import, delete and
export pump profiles (0.7.0), save, rename and delete recipes (0.9.0)."""

from __future__ import annotations

from datetime import UTC, datetime
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_platform_entity_service
from homeassistant.util.ulid import ulid_now

from .autostop import REASON_NO_SWITCH_LATENCY
from .beans import (
    BEAN_ID,
    BEAN_NAME,
    BEAN_SHOT_TIME,
    SHOT_TIME_MAX,
    SHOT_TIME_MIN,
    find_bean,
    NAME_MAX,
    find_bean_by_name,
    make_bean,
    name_error,
)
from .brew import evaluated_points
from .const import DOMAIN
from .station import CoffeeConfigEntry
from .profile_editor import ProfileInUse, delete_profile
from .profiles import LibraryError, ProfileError, builtin, parse_profile, with_stop_exit
from .recipes import RecipeError
from .stop_model import (
    SWITCH_LATENCY_TIMEOUT,
    adjusted_overshoot,
    plausible_flow,
    profile_cut,
)
from .websocket import resolve_entry

SERVICE_DELETE_BREW = "delete_brew"
SERVICE_LEARN_STOP = "learn_stop_from_brew"
SERVICE_ADD_BEAN = "add_bean"
SERVICE_DELETE_BEAN = "delete_bean"
SERVICE_IMPORT_PROFILE = "import_profile"
SERVICE_DELETE_PROFILE = "delete_profile"
SERVICE_EXPORT_PROFILE = "export_profile"
SERVICE_SAVE_RECIPE = "save_recipe"
SERVICE_RENAME_RECIPE = "rename_recipe"
SERVICE_DELETE_RECIPE = "delete_recipe"
SERVICE_RENAME_BEAN = "rename_bean"
# 1.0.0b8: leave the grind setting or the dose without a value ("—").
SERVICE_CLEAR_VALUE = "clear_value"

_LOGGER = logging.getLogger(__name__)

ATTR_ENTRY_ID = "entry_id"
ATTR_DEVICE_ID = "device_id"
ATTR_BREW_ID = "brew_id"
ATTR_CUT_OFFSET = "cut_offset"
ATTR_TARGET = "target"
ATTR_SWITCH_LATENCY = "switch_latency"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_NAME = "name"
ATTR_RATIO = "ratio"
ATTR_NOTE = "note"
ATTR_SHOT_TIME = "shot_time"
ATTR_ACTIVATE = "activate"
ATTR_BEAN_ID = "bean_id"
ATTR_ACTIVE = "active"
ATTR_PROFILE = "profile"
ATTR_OVERWRITE = "overwrite"
ATTR_LABEL = "label"
ATTR_RECIPE = "recipe"
ATTR_BEAN = "bean"
ATTR_DELETE_RECIPES = "delete_recipes"

# Same targeting as the websocket API: entry_id or device_id, or neither
# when exactly one scale is set up.
_TARGET = {
    vol.Optional(ATTR_ENTRY_ID): cv.string,
    vol.Optional(ATTR_DEVICE_ID): cv.string,
}
DELETE_BREW_SCHEMA = vol.Schema({**_TARGET, vol.Required(ATTR_BREW_ID): cv.string})
LEARN_STOP_SCHEMA = vol.Schema(
    {
        **_TARGET,
        vol.Required(ATTR_BREW_ID): cv.string,
        vol.Required(ATTR_CUT_OFFSET): vol.All(vol.Coerce(float), vol.Range(min=0)),
        vol.Optional(ATTR_TARGET): vol.All(vol.Coerce(float), vol.Range(min=0)),
        # Machine switch latency of that cut (s), e.g. from the recorder for a
        # brew stored before it was measured; given wins over the stored.
        vol.Optional(ATTR_SWITCH_LATENCY): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=SWITCH_LATENCY_TIMEOUT)
        ),
    }
)


ADD_BEAN_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        # None (empty template) is checked in the handler: translated error.
        vol.Required(ATTR_NAME): vol.Any(None, cv.string),
        # Range checked in the handler (translated error).
        vol.Optional(ATTR_RATIO): vol.Coerce(float),  # accepted, ignored (D347)
        vol.Optional(ATTR_NOTE): cv.string,
        # Pump throttle: target shot time for this bean (s).
        vol.Optional(ATTR_SHOT_TIME): vol.All(
            vol.Coerce(float), vol.Range(min=SHOT_TIME_MIN, max=SHOT_TIME_MAX)
        ),
        # Default pump profile of this bean (label, 0.7.0).
        vol.Optional(ATTR_PROFILE): vol.Any(None, cv.string),  # accepted, ignored
        vol.Optional(ATTR_ACTIVATE, default=True): cv.boolean,
    }
)
# Pump profiles (0.7.0). The profile: GaggiMate-subset JSON as an object or
# as its text (validated in the handler: translated error with the reason).
IMPORT_PROFILE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_PROFILE): vol.Any(dict, cv.string),
        vol.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
        vol.Optional(ATTR_ACTIVATE, default=False): cv.boolean,
    }
)
DELETE_PROFILE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_LABEL): cv.string,
    }
)
EXPORT_PROFILE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        # Missing: the active profile.
        vol.Optional(ATTR_LABEL): vol.Any(None, cv.string),
    }
)
# Recipes (0.9.0). save_recipe: without ``name`` the chosen recipe is
# overwritten with the current settings, with ``name`` a new one is made.
# ``recipe``: a recipe's name or id.
SAVE_RECIPE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_NAME): vol.Any(None, cv.string),
    }
)
RENAME_RECIPE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_RECIPE): cv.string,
        vol.Required(ATTR_NAME): vol.Any(None, cv.string),
    }
)
DELETE_RECIPE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_RECIPE): cv.string,
    }
)
# Exactly one of name, bean_id, active: true (checked in the handler, so the
# error is translated and an empty name from a template counts as not given).
DELETE_BEAN_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_NAME): vol.Any(None, cv.string),
        vol.Optional(ATTR_BEAN_ID): vol.Any(None, cv.string),
        vol.Optional(ATTR_ACTIVE, default=False): cv.boolean,
        vol.Optional(ATTR_DELETE_RECIPES, default=False): cv.boolean,
    }
)
# ``bean``: the bean's id or name.
RENAME_BEAN_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_BEAN): cv.string,
        vol.Required(ATTR_NAME): vol.Any(None, cv.string),
    }
)


def _bean_entry(hass: HomeAssistant, call: ServiceCall) -> CoffeeConfigEntry:
    """The entry for the bean services: config_entry_id, or the only one."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if entry_id := call.data.get(ATTR_CONFIG_ENTRY_ID):
        entry = next((e for e in entries if e.entry_id == entry_id), None)
        if entry is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="bean_entry_unknown",
                translation_placeholders={"config_entry_id": entry_id},
            )
        return entry
    if len(entries) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="bean_entry_ambiguous" if entries else "bean_no_scale",
        )
    return entries[0]


def _bean_error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


def _entry(hass: HomeAssistant, call: ServiceCall) -> CoffeeConfigEntry:
    entry = resolve_entry(hass, call.data)
    if entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_scale"
        )
    return entry


def _brew(entry: CoffeeConfigEntry, brew_id: str) -> dict[str, Any]:
    brew = entry.runtime_data.brews.get(brew_id)
    if brew is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_brew",
            translation_placeholders={"brew_id": brew_id},
        )
    return brew


def _check_not_busy(entry: CoffeeConfigEntry, brew: dict[str, Any]) -> None:
    """Raise ``brew_busy`` while the brew is still running (continued after
    a pause) or its live auto-stop cut is not concluded yet (its sample may
    still be learned)."""
    station = entry.runtime_data
    start = brew.get("start")
    tracker_start = station.brew_tracker.start
    running = (
        tracker_start is not None
        and start == datetime.fromtimestamp(tracker_start, UTC).isoformat()
    )
    if running or (
        start is not None and station.autostop.learning_pending_for(start)
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="brew_busy"
        )


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the services (once, from async_setup)."""

    @callback
    def _delete_brew(call: ServiceCall) -> ServiceResponse:
        """Delete a stored brew and take it out of the auto-stop learning.

        The totals (brew count, coffee total) are not reduced. A brew that
        is still running (continued after a pause) or whose auto-stop cut
        is not concluded yet cannot be deleted.
        """
        entry = _entry(hass, call)
        brew_id = call.data[ATTR_BREW_ID]
        brew = _brew(entry, brew_id)
        station = entry.runtime_data
        autostop = station.autostop
        start = brew.get("start")
        _check_not_busy(entry, brew)
        station.brews.async_delete(brew_id)
        removed = autostop.async_forget_brew(brew_id, start)
        model = autostop.model
        return {
            "brew_id": brew_id,
            # True: the brew was in the learning journal; the model was
            # replayed without it.
            "removed_from_learning": removed,
            "model": {
                "tau": round(model.tau, 3),
                "c": round(model.c, 3),
                "count": model.count,
            },
        }

    def _throttled(brew: dict[str, Any]) -> bool:
        """The stored brew's pump was set below full power (throttle or a
        pump profile; its journal entry is marked ``throttled``)."""
        record = brew.get("throttle")
        if not isinstance(record, dict) or record.get("applied") is not True:
            return False
        power = record.get("power") or []
        return any(
            isinstance(p, list) and len(p) > 1 and isinstance(p[1], (int, float))
            and p[1] < 100
            for p in power
        )

    async def _learn_stop(call: ServiceCall) -> ServiceResponse:
        entry = _entry(hass, call)
        brew_id = call.data[ATTR_BREW_ID]
        # The profile curve of an older brew is read from its file.
        full = await entry.runtime_data.brews.async_full(_brew(entry, brew_id))
        brew = _brew(entry, brew_id)
        # A live cut of this brew not concluded yet would learn it a second
        # time (journalled only after the service's sample).
        _check_not_busy(entry, brew)
        offset = call.data[ATTR_CUT_OFFSET]
        cut = profile_cut(
            evaluated_points(full.get("profile") or [], brew.get("duration")), offset
        )
        final = brew.get("yield")
        if cut is None or final is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="cut_outside_profile",
                translation_placeholders={"cut_offset": str(offset)},
            )
        cut_t, weight, flow, clean = cut
        autostop = entry.runtime_data.autostop
        predicted = autostop.model.overshoot(flow if plausible_flow(flow) else 0.0)
        overshoot = final - weight
        # Switch latency: given in the call, else stored with the brew. With
        # one the sample is corrected to the nominal latency like a live
        # cut. A brew whose measurement ended without a value (marked
        # ``switch_latency_unknown``) is not learned, like live; one from
        # before 0.5.1 (never measured, no key) is learned as it is.
        latency = call.data.get(ATTR_SWITCH_LATENCY)
        unknown = False
        if latency is None:
            stored = brew.get("switch_latency")
            latency = float(stored) if isinstance(stored, (int, float)) else None
            unknown = latency is None and bool(brew.get("switch_latency_unknown"))
        nominal = autostop.nominal_switch_latency
        learned = (
            overshoot
            if latency is None
            else adjusted_overshoot(overshoot, flow, latency, nominal)
        )
        # Same acceptance as a live cut: no dropped frame (or level change)
        # just before the cut, (adjusted) overshoot and flow plausible.
        # A brew still in the learning journal has its sample replaced
        # (model replayed), not counted twice; one folded into the journal's
        # base or learned before the journal is counted again.
        accepted = (
            not unknown
            and clean
            and autostop.async_learn(
                flow,
                learned,
                brew_id,
                brew.get("start"),
                throttled=_throttled(brew),
            )
        )
        target = call.data.get(ATTR_TARGET)
        model = autostop.model
        return {
            "brew_id": brew_id,
            "cut_offset": offset,
            "cut_point_t": cut_t,
            "weight_at_cut": weight,
            "flow_at_cut": round(flow, 3),
            # False: a frame was dropped (or the level changed) just before
            # the cut, the sample is not learned.
            "clean_cut": clean,
            "final_yield": final,
            "overshoot": round(overshoot, 2),
            "switch_latency": latency,
            "nominal_switch_latency": round(nominal, 3),
            # The overshoot that was learned (= overshoot without a latency).
            "adjusted_overshoot": None if unknown else round(learned, 2),
            "predicted_overshoot_before": round(predicted, 2),
            "target": target,
            "deviation": None if target is None else round(final - target, 1),
            "accepted": accepted,
            "reason": None
            if accepted
            else REASON_NO_SWITCH_LATENCY
            if unknown
            else "outlier",
            "model": {
                "tau": round(model.tau, 3),
                "c": round(model.c, 3),
                "count": model.count,
            },
        }

    @callback
    def _add_bean(call: ServiceCall) -> ServiceResponse:
        """New bean profile, written to the bean store like the options flow."""
        entry = _bean_entry(hass, call)
        autostop = entry.runtime_data.autostop
        beans = autostop.beans
        name = (call.data[ATTR_NAME] or "").strip()
        if error := name_error(beans, name):
            raise _bean_error(error, name=name, max=str(NAME_MAX))
        if call.data.get(ATTR_RATIO) is not None or call.data.get(ATTR_PROFILE):
            # Accepted so that existing automations keep working (v1.0.1);
            # a bean has neither a ratio nor a pump profile any more (D347).
            _LOGGER.debug("add_bean: ratio and profile are ignored (a bean is only a bean)")
        bean = make_bean(
            ulid_now(),
            name,
            call.data.get(ATTR_NOTE),
            call.data.get(ATTR_SHOT_TIME),
        )
        # Only the integration's own bean store (D400), not the options.
        autostop.set_beans([*beans, bean])
        # The first bean is always activated (with beans one is active).
        active = call.data[ATTR_ACTIVATE] or not beans
        if active:
            autostop.select_bean(bean[BEAN_ID])
        else:
            autostop.async_beans_changed()
        response = {
            "bean_id": bean[BEAN_ID],
            "name": bean[BEAN_NAME],
            "active": active,
        }
        if BEAN_SHOT_TIME in bean:
            response["shot_time"] = bean[BEAN_SHOT_TIME]
        return response

    @callback
    def _import_profile(call: ServiceCall) -> ServiceResponse:
        """Import a GaggiMate-subset profile (validated) as a user profile."""
        entry = _bean_entry(hass, call)
        throttle = entry.runtime_data.autostop.throttle
        try:
            profile = parse_profile(
                call.data[ATTR_PROFILE], strict_top=True, strict_min=True,
                drop_pause_exits=True,
                # 1.2.0a1: pressure phases and exits only with a working
                # pressure sensor, else "needs a pressure sensor".
                pressure=throttle.profiles.pressure_active(),
            )
        except ProfileError as err:
            raise _bean_error("profile_invalid", error=str(err)) from err
        library = throttle.profiles.library
        old = next((p for p in library.user if p.key == profile.key), None)
        try:
            replaced = library.add(profile, overwrite=call.data[ATTR_OVERWRITE])
        except LibraryError as err:
            raise _bean_error(err.key, label=err.label) from err
        if replaced and old is not None:
            # Like a save in the profile editor: a chosen recipe's value
            # for a field whose stored value changed no longer runs.
            new = library.get(old.id)
            if new is not None:
                entry.runtime_data.autostop.recipes.profile_saved(old, new)
        if call.data[ATTR_ACTIVATE]:
            throttle.select_profile(profile.label)
        else:
            throttle.profiles_changed()
        return {
            "label": profile.label,
            "replaced": replaced,
            "active": throttle.profiles.active.label,
            "phases": len(profile.phases),
        }

    @callback
    def _delete_profile(call: ServiceCall) -> ServiceResponse:
        """Delete a user profile; the active one falls back to Standard."""
        entry = _bean_entry(hass, call)
        autostop = entry.runtime_data.autostop
        try:
            # A profile a recipe uses stays (0.9.0): the recipes are named.
            profile = delete_profile(autostop, call.data[ATTR_LABEL])
        except ProfileInUse as err:
            raise _bean_error(
                "profile_in_recipe", label=err.label, recipes=", ".join(err.recipes)
            ) from err
        except LibraryError as err:
            raise _bean_error(err.key, label=err.label) from err
        return {"label": profile.label, "active": autostop.throttle.profiles.active.label}

    @callback
    def _export_profile(call: ServiceCall) -> ServiceResponse:
        """A profile's JSON (the active one without a label)."""
        entry = _bean_entry(hass, call)
        library = entry.runtime_data.autostop.throttle.profiles.library
        label = (call.data.get(ATTR_LABEL) or "").strip()
        profile = library.get(label) if label else library.active
        if profile is None:
            raise _bean_error("profile_unknown", label=label)
        data = profile.to_export_json()
        if profile.builtin and not profile.throttle:
            # 1.0.0b4: as a duplicate, the built-in's stop at its ratio as
            # an exit of the last phase (adjustable in the recipe), so an
            # import of it stops by itself (an own profile without a stop
            # exit is stopped by hand). Target time is its throttle.
            autostop = entry.runtime_data.autostop
            data = with_stop_exit(data, autostop.original_ratio(profile.label))
        return {
            "label": profile.label,
            "builtin": builtin(profile.label) is not None,
            "active": profile.label == library.active.label,
            "profile": data,
        }

    @callback
    def _delete_bean(call: ServiceCall) -> ServiceResponse:
        """Delete a bean profile: by id, by name or the active one."""
        entry = _bean_entry(hass, call)
        autostop = entry.runtime_data.autostop
        beans = autostop.beans
        name = (call.data.get(ATTR_NAME) or "").strip()
        bean_id = (call.data.get(ATTR_BEAN_ID) or "").strip()
        active = call.data[ATTR_ACTIVE]
        if sum((bool(name), bool(bean_id), active)) != 1:
            raise _bean_error("bean_delete_which")
        if bean_id:
            bean = find_bean(beans, bean_id)
            if bean is None:
                raise _bean_error("bean_unknown", bean=bean_id)
        elif name:
            bean = find_bean_by_name(beans, name)
            if bean is None:
                raise _bean_error("bean_unknown", bean=name)
        else:
            bean = autostop.active_bean
            if bean is None:
                raise _bean_error("bean_none_active")
        # A bean a recipe uses stays (0.9.0), the recipes are named - unless
        # they are to be deleted with it.
        delete_recipes = call.data[ATTR_DELETE_RECIPES]
        if not delete_recipes and (names := autostop.recipes.using_bean(bean[BEAN_ID])):
            raise _bean_error(
                "bean_in_recipe", bean=bean[BEAN_NAME], recipes=", ".join(names)
            )
        # All checks are done: from here nothing can fail in between.
        deleted = autostop.recipes.delete_for_bean(bean[BEAN_ID]) if delete_recipes else []
        # Only the integration's own bean store (D400), not the options. If
        # it was the active one, the newest remaining bean becomes active;
        # after the last one none is active (the target ratio stays either
        # way, a bean has none).
        autostop.set_beans([b for b in beans if b[BEAN_ID] != bean[BEAN_ID]])
        response: dict[str, Any] = {"bean_id": bean[BEAN_ID], "name": bean[BEAN_NAME]}
        if delete_recipes:
            response["deleted_recipes"] = deleted
        return response

    @callback
    def _rename_bean(call: ServiceCall) -> ServiceResponse:
        """Rename a bean; its recipes that start with its name follow."""
        entry = _bean_entry(hass, call)
        autostop = entry.runtime_data.autostop
        beans = autostop.beans
        ref = call.data[ATTR_BEAN].strip()
        bean = find_bean(beans, ref) or find_bean_by_name(beans, ref)
        if bean is None:
            raise _bean_error("bean_unknown", bean=ref)
        name = (call.data[ATTR_NAME] or "").strip()
        if error := name_error(beans, name, bean[BEAN_ID]):
            raise _bean_error(error, name=name, max=str(NAME_MAX))
        renamed, skipped = autostop.rename_bean(bean[BEAN_ID], name)
        return {
            "bean_id": bean[BEAN_ID],
            "name": name,
            "renamed_recipes": renamed,
            "skipped_recipes": skipped,
        }

    def _recipe_error(err: RecipeError) -> ServiceValidationError:
        return _bean_error(err.key, **err.placeholders)

    @callback
    def _save_recipe(call: ServiceCall) -> ServiceResponse:
        """Save the current settings as the chosen recipe, or as a new one
        (``name``), which is then chosen."""
        entry = _bean_entry(hass, call)
        recipes = entry.runtime_data.autostop.recipes
        # An empty name (e.g. an empty template) counts as not given.
        name = (call.data.get(ATTR_NAME) or "").strip() or None
        try:
            recipe, created = recipes.save(name)
        except RecipeError as err:
            raise _recipe_error(err) from err
        return {"recipe_id": recipe["id"], "name": recipe["name"], "created": created}

    @callback
    def _rename_recipe(call: ServiceCall) -> ServiceResponse:
        """Rename a recipe."""
        entry = _bean_entry(hass, call)
        recipes = entry.runtime_data.autostop.recipes
        try:
            recipe = recipes.rename(call.data[ATTR_RECIPE], call.data[ATTR_NAME] or "")
        except RecipeError as err:
            raise _recipe_error(err) from err
        return {"recipe_id": recipe["id"], "name": recipe["name"]}

    @callback
    def _delete_recipe(call: ServiceCall) -> ServiceResponse:
        """Delete a recipe (the settings stay as they are)."""
        entry = _bean_entry(hass, call)
        recipes = entry.runtime_data.autostop.recipes
        try:
            recipe = recipes.delete(call.data[ATTR_RECIPE])
        except RecipeError as err:
            raise _recipe_error(err) from err
        return {"recipe_id": recipe["id"], "name": recipe["name"]}

    async def _clear_value(entity: Any, call: ServiceCall) -> None:
        """Entity service (1.0.0b8): the number "Grind setting" or "Dose"
        without a value (state ``unknown``; the card's − on the range's
        minimum). ``number.set_value`` cannot set "no value". Other numbers
        of the integration: skipped when reached through an area, device or
        label, refused when named."""
        clear = getattr(entity, "async_clear_value", None)
        if clear is not None:
            await clear()
            return
        if entity.entity_id in cv.ensure_list(call.data.get(ATTR_ENTITY_ID)):
            raise _bean_error("clear_value_unsupported", entity_id=entity.entity_id)

    async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_CLEAR_VALUE,
        entity_domain=NUMBER_DOMAIN,
        func=_clear_value,
        schema=None,
    )
    for service, handler, schema in (
        (SERVICE_RENAME_BEAN, _rename_bean, RENAME_BEAN_SCHEMA),
        (SERVICE_SAVE_RECIPE, _save_recipe, SAVE_RECIPE_SCHEMA),
        (SERVICE_RENAME_RECIPE, _rename_recipe, RENAME_RECIPE_SCHEMA),
        (SERVICE_DELETE_RECIPE, _delete_recipe, DELETE_RECIPE_SCHEMA),
    ):
        hass.services.async_register(
            DOMAIN,
            service,
            handler,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_BREW,
        _delete_brew,
        schema=DELETE_BREW_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_BEAN,
        _add_bean,
        schema=ADD_BEAN_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_BEAN,
        _delete_bean,
        schema=DELETE_BEAN_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_PROFILE,
        _import_profile,
        schema=IMPORT_PROFILE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_PROFILE,
        _delete_profile,
        schema=DELETE_PROFILE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_PROFILE,
        _export_profile,
        schema=EXPORT_PROFILE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LEARN_STOP,
        _learn_stop,
        schema=LEARN_STOP_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
