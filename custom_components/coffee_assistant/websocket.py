"""Websocket API for the brew card."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import messages
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.json import json_bytes

from .analysis import build_row, evaluated_curves, resistance_points
from .beans import NAME_MAX as BEAN_NAME_MAX, RESERVED_NAMES
from .brews import BrewHistory, bean_usage, brew_summary, profile_usage, public_brew
from .const import (
    DOMAIN,
    NOTE_MAX,
    RATING_SCORES,
    RATING_TASTES,
    SIGNAL_BREW_CHANGE,
    SIGNAL_LIVE,
)
from .station import CoffeeConfigEntry
from .pourover_profiles import (
    METHOD_ESPRESSO,
    METHOD_POUROVER,
    NAME_MAX as POUR_NAME_MAX,
    POUR_FLOW_MAX,
    POUR_RATIO_MAX,
    POUR_RATIO_MIN,
    POUR_RATIO_STEP,
    POUR_TEMP_MAX,
    POUR_TEMP_MIN,
    POUR_TEMP_STEP,
    POUR_TIME_MAX,
    POUR_TIME_MIN,
    POURS_MAX,
    POURS_MIN,
    is_builtin,
)
from .recipes import (
    POUR_RECIPE_KEYS,
    RecipeError,
    bean_suffix,
    dose_config,
    grind_config,
)
from .profiles import (
    PARAMS,
    PROFILE_STANDARD,
    Profile,
    display_name,
    label_key,
    own_param_spec,
    own_param_values,
    phase_display_name,
    manual_stop,
    stop_exits,
    stop_param_keys,
)

_LOGGER = logging.getLogger(__name__)

_TARGET = {
    vol.Optional("entry_id"): str,
    vol.Optional("device_id"): str,
}


def param_info(profile: Profile, language: str | None) -> dict[str, dict[str, Any]]:
    """An own profile's parameters for people (1.0.0): key -> the phase's
    name, the field ("power", "flow", "duration", "target") and, for an
    exit, its type."""
    out: dict[str, dict[str, Any]] = {}
    for param in profile.own_params:
        if param.phase >= len(profile.phases):
            continue
        phase = profile.phases[param.phase]
        info: dict[str, Any] = {"phase": phase.name, "field": param.field}
        if param.field.startswith("targets["):
            n = int(param.field[len("targets[")])
            info["field"] = "target"
            if n < len(phase.targets):
                info["target_type"] = phase.targets[n].type
        out[param.key] = info
    return out


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the commands (once, from async_setup)."""
    websocket_api.async_register_command(hass, ws_stations)
    websocket_api.async_register_command(hass, ws_brew_index)
    websocket_api.async_register_command(hass, ws_brew_curves)
    websocket_api.async_register_command(hass, ws_brew_update)
    websocket_api.async_register_command(hass, ws_brews)
    websocket_api.async_register_command(hass, ws_brew)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_subscribe_live)
    websocket_api.async_register_command(hass, ws_profile)
    websocket_api.async_register_command(hass, ws_recipes)
    websocket_api.async_register_command(hass, ws_choices)
    websocket_api.async_register_command(hass, ws_recipe_set_param)
    websocket_api.async_register_command(hass, ws_recipe_set_steam)
    websocket_api.async_register_command(hass, ws_pourover_finish)


@callback
def resolve_entry(
    hass: HomeAssistant, msg: dict[str, Any]
) -> CoffeeConfigEntry | None:
    """Find the loaded entry for an entry_id / device_id (or the only one)."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    entry_id = msg.get("entry_id")
    if device_id := msg.get("device_id"):
        device = dr.async_get(hass).async_get(device_id)
        if device is None:
            return None
        ids = device.config_entries
        entries = [e for e in entries if e.entry_id in ids]
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
    elif not msg.get("device_id") and len(entries) != 1:
        return None
    return entries[0] if entries else None


@callback
def _resolve(hass: HomeAssistant, msg: dict[str, Any]) -> BrewHistory | None:
    """Find the brew history for an entry_id / device_id (or the only one)."""
    entry = resolve_entry(hass, msg)
    return entry.runtime_data.brews if entry else None


def _flag_learned(
    hass: HomeAssistant, history: BrewHistory, brew: dict[str, Any]
) -> dict[str, Any]:
    """``brew`` plus ``learned``: its sample is in the auto-stop learning
    journal (deleting it takes the sample out of the model)."""
    entry = hass.config_entries.async_get_entry(history.entry_id)
    station = getattr(entry, "runtime_data", None) if entry else None
    learned = station is not None and station.autostop.learned(brew)
    return {**brew, "learned": learned}


def _not_found(connection: websocket_api.ActiveConnection, msg_id: int) -> None:
    connection.send_error(
        msg_id,
        websocket_api.ERR_NOT_FOUND,
        "No loaded coffee station matches; pass entry_id or device_id",
    )


# Rows / summaries built per step: in between the event loop runs again.
_CHUNK = 100
_LIMIT = vol.All(vol.Coerce(int), vol.Range(min=1, max=1000))


def _newest_first(
    history: BrewHistory, before: str | None
) -> list[dict[str, Any]] | None:
    """A snapshot of the brews, newest first, from the one older than
    ``before``; None for an unknown ``before``."""
    brews = history.brews[::-1]
    if before is None:
        return brews
    for i, brew in enumerate(brews):
        if brew["id"] == before:
            return brews[i + 1:]
    return None


async def _json_list(items: list[dict[str, Any]], build: Any) -> bytes:
    """``[build(item), ...]`` as JSON, serialised in steps."""
    parts: list[bytes] = []
    for i in range(0, len(items), _CHUNK):
        chunk = [build(item) for item in items[i : i + _CHUNK]]
        parts.append(json_bytes([c for c in chunk if c is not None])[1:-1])
        await asyncio.sleep(0)
    return b"[" + b",".join(p for p in parts if p) + b"]"


def _send_object(
    connection: websocket_api.ActiveConnection,
    msg_id: int,
    head: dict[str, Any],
    key: str,
    items: bytes,
) -> None:
    """A result ``{**head, key: items}`` with ``items`` already serialised."""
    payload = json_bytes(head)[:-1] + b',"' + key.encode() + b'":' + items + b"}"
    connection.send_message(messages.construct_result_message(msg_id, payload))


def _row(
    hass: HomeAssistant, history: BrewHistory, brew: dict[str, Any]
) -> dict[str, Any] | None:
    """The index row of a brew; None (logged) for a damaged one."""
    entry = hass.config_entries.async_get_entry(history.entry_id)
    station = getattr(entry, "runtime_data", None) if entry else None
    learned = False
    try:
        if station is not None:
            learned = station.autostop.learned(brew)
        return build_row(brew, hass.config.language, learned)
    except Exception:  # noqa: BLE001 - one damaged brew never blocks the rest
        _LOGGER.warning("Brew %s cannot be shown", brew.get("id"), exc_info=True)
        return None


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/stations"})
@callback
def ws_stations(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The loaded stations."""
    connection.send_result(
        msg["id"],
        {
            "stations": [
                {"entry_id": e.entry_id, "title": e.title}
                for e in hass.config_entries.async_loaded_entries(DOMAIN)
            ]
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/brew_index",
        vol.Optional("limit", default=500): _LIMIT,
        vol.Optional("before"): str,
        **_TARGET,
    }
)
@websocket_api.async_response
async def ws_brew_index(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Index rows for the list, the filters and the trends, newest first."""
    if (history := _resolve(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    brews = _newest_first(history, msg.get("before"))
    if brews is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown brew")
        return
    total = len(history.brews)
    page = brews[: msg["limit"]]
    head: dict[str, Any] = {
        "entry_id": history.entry_id,
        "total": total,
        "next": page[-1]["id"] if page and len(brews) > len(page) else None,
    }
    if "before" not in msg:
        head["profiles"] = history.profiles
    rows = await _json_list(page, lambda b: _row(hass, history, b))
    _send_object(connection, msg["id"], head, "rows", rows)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/brew_curves",
        vol.Required("brew_ids"): vol.All([str], vol.Length(min=1, max=25)),
        **_TARGET,
    }
)
@websocket_api.async_response
async def ws_brew_curves(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The curves of several brews in one call."""
    if (history := _resolve(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    curves: dict[str, Any] = {}
    missing: list[str] = []
    for brew_id in dict.fromkeys(msg["brew_ids"]):
        brew = history.get(brew_id)
        stored = None if brew is None else await history.async_curves(brew)
        stored = None if brew is None else evaluated_curves(brew, stored)
        if stored is None:
            missing.append(brew_id)
            continue
        throttle = brew.get("throttle")
        power = throttle.get("power") if isinstance(throttle, dict) else None
        profile = stored.get("profile") or []
        pressure = stored.get("pressure")
        try:
            resistance = resistance_points(
                profile,
                pressure,
                (brew.get("metrics") or {}).get("first_drop"),
                brew.get("duration"),
            )
        except (TypeError, ValueError, IndexError):
            resistance = None
        curves[brew_id] = {
            "profile": profile,
            "pressure": pressure or None,
            "power": power or None,
            "power_measured": stored.get("power_measured") or None,
            "resistance": resistance,
        }
        await asyncio.sleep(0)
    connection.send_result(
        msg["id"],
        {"entry_id": history.entry_id, "curves": curves, "missing": missing},
    )


def _score(value: Any) -> int | None:
    """A grade 1-9 (whole number, no bool) or None."""
    if value is None or (type(value) is int and 1 <= value <= 9):
        return value
    raise vol.Invalid("must be a whole number from 1 to 9, or null")


def _tastes(value: Any) -> list[str]:
    if value is None:
        return []
    if (
        not isinstance(value, list)
        or len(value) > 2
        or not all(isinstance(v, str) and v in RATING_TASTES for v in value)
        or len(set(value)) != len(value)
    ):
        raise vol.Invalid("at most two different main tastes")
    return value


_RATING = vol.Schema(
    {
        **{vol.Optional(key): _score for key in RATING_SCORES},
        vol.Optional("tastes"): _tastes,
        vol.Optional("note"): vol.Any(None, vol.All(str, vol.Length(max=NOTE_MAX))),
    }
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/brew_update",
        vol.Required("brew_id"): str,
        vol.Optional("rating"): vol.Any(None, _RATING),
        vol.Optional("excluded"): bool,
        **_TARGET,
    }
)
@callback
def ws_brew_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Rate a brew or leave it out of the evaluation."""
    if (history := _resolve(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    try:
        brew = history.async_rate(
            msg["brew_id"],
            msg.get("rating"),
            msg.get("excluded"),
            set_rating="rating" in msg,
        )
    except LookupError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown brew")
        return
    connection.send_result(
        msg["id"], {"entry_id": history.entry_id, "row": _row(hass, history, brew)}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/brews",
        vol.Optional("limit"): _LIMIT,
        vol.Optional("before"): str,
        **_TARGET,
    }
)
@websocket_api.async_response
async def ws_brews(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Brew summaries (no profiles), newest first; each with ``learned``. With
    ``limit`` or ``before``: a page and ``total``."""
    if (history := _resolve(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    brews = _newest_first(history, msg.get("before"))
    if brews is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown brew")
        return
    head: dict[str, Any] = {"entry_id": history.entry_id}
    if "limit" in msg or "before" in msg:
        head["total"] = len(history.brews)
    if "limit" in msg:
        brews = brews[: msg["limit"]]
    entry = hass.config_entries.async_get_entry(history.entry_id)
    station = getattr(entry, "runtime_data", None) if entry else None
    if station is not None and station.pressure.active:
        # 1.2.0a1, additive and only with a working pressure sensor: the
        # pressure axis of the brew card (0 to ``max_pressure`` bar, fixed).
        head["pressure"] = {"max_pressure": station.pressure.max_pressure}
    items = await _json_list(
        brews, lambda b: _flag_learned(hass, history, brew_summary(b))
    )
    _send_object(connection, msg["id"], head, "brews", items)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/brew",
        vol.Optional("brew_id"): str,
        **_TARGET,
    }
)
@websocket_api.async_response
async def ws_brew(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """One brew including its profile (newest if no brew_id)."""
    if (history := _resolve(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    brew_id = msg.get("brew_id")
    brew = history.get(brew_id) if brew_id else history.last
    if brew is None and brew_id:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown brew")
        return
    if brew is not None:
        brew = _flag_learned(
            hass, history, public_brew(await history.async_evaluated(brew))
        )
    connection.send_result(msg["id"], {"entry_id": history.entry_id, "brew": brew})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/subscribe_brews", **_TARGET}
)
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Push a message whenever the brew history changes.

    Unlike subscribe_events this also works for non-admin users.
    """
    if (entry := resolve_entry(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    msg_id = msg["id"]

    @callback
    def _changed(change: dict[str, Any] | None = None) -> None:
        # Resolved at send time: a reload replaces the history object.
        station = getattr(entry, "runtime_data", None)
        if station is None:
            return
        history = station.brews
        last = history.last
        message: dict[str, Any] = {
            "entry_id": entry.entry_id,
            "last": brew_summary(last) if last else None,
        }
        if change is not None:
            brew = None if change["kind"] == "deleted" else history.get(change["brew_id"])
            message["change"] = {
                **change,
                "row": None if brew is None else _row(hass, history, brew),
            }
        connection.send_message(websocket_api.event_message(msg_id, message))

    connection.subscriptions[msg_id] = async_dispatcher_connect(
        hass, SIGNAL_BREW_CHANGE.format(entry.entry_id), _changed
    )
    connection.send_result(msg_id)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/subscribe_live", **_TARGET}
)
@callback
def ws_subscribe_live(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Push live data of the active brew (see live.py for the messages).

    The first event is ``live_start`` with all points so far when a brew is
    active, otherwise ``live_idle``; then ``live_ready``. Survives a reload of the entry (the
    signal is per entry id).
    """
    if (entry := resolve_entry(hass, msg)) is None:
        _not_found(connection, msg["id"])
        return
    msg_id = msg["id"]

    @callback
    def _forward(message: dict[str, Any]) -> None:
        connection.send_message(
            websocket_api.event_message(msg_id, {"entry_id": entry.entry_id, **message})
        )

    connection.subscriptions[msg_id] = async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), _forward
    )
    connection.send_result(msg_id)
    station = entry.runtime_data
    _forward(station.live_snapshot())
    _forward(station.ready_snapshot())
    if (pour := station.pour_snapshot()) is not None:
        _forward(pour)


def _entry_of(hass: HomeAssistant, msg: dict[str, Any]) -> CoffeeConfigEntry | None:
    """The loaded entry of ``entity_id`` (an entity of this integration),
    else of entry_id / device_id (or the only one)."""
    if entity_id := msg.get("entity_id"):
        reg = er.async_get(hass).async_get(entity_id)
        if reg is None or reg.platform != DOMAIN or not reg.config_entry_id:
            return None
        return next(
            (
                e
                for e in hass.config_entries.async_loaded_entries(DOMAIN)
                if e.entry_id == reg.config_entry_id
            ),
            None,
        )
    return resolve_entry(hass, msg)


def _param_entities(registry: er.EntityRegistry, address: str) -> dict[str, str | None]:
    """The number entity of each profile parameter (same key)."""
    return {
        key: registry.async_get_entity_id("number", DOMAIN, f"{address}_{key}")
        for key in PARAMS
    }


def param_details(
    profile: Profile, running: dict[str, float], recipe: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """An own profile's adjustable values as a card shows and steps them
    (1.0.2b2), in the order of the phases and, within a phase, pump value,
    duration, exits: ``key``, ``phase`` (index), ``phase_key`` (the stored
    name; the caller adds ``phase_name`` for people), ``field`` ("power", "flow", "duration", "target"), for an exit
    ``target_type`` and ``target_index``, ``unit``, ``min``, ``max``,
    ``step`` (``own_param_spec``), ``value`` (as it runs: the chosen
    recipe's, else the definition's), ``definition_value``,
    ``recipe_value`` (the chosen recipe's stored value for the profile, else
    None), ``stop`` (it is a stop exit's value, ``stop_param_keys``) and
    ``modified`` (``value`` differs from ``recipe_value``)."""
    definition = own_param_values(profile)
    stored = (recipe or {}).get("params") or {}
    stop_keys = set(stop_param_keys(profile))
    out: list[dict[str, Any]] = []
    for param in profile.own_params:
        if param.key not in definition or param.key not in running:
            continue
        spec = own_param_spec(profile, param)
        order = spec.pop("order")
        recipe_value = stored.get(param.key) if recipe is not None else None
        value = running[param.key]
        out.append(
            {
                "key": param.key,
                "phase": param.phase,
                "phase_key": profile.phases[param.phase].name,
                **spec,
                "value": value,
                "definition_value": definition[param.key],
                "recipe_value": recipe_value,
                "stop": param.key in stop_keys,
                "modified": recipe is not None
                and round(float(value), 2) != round(float(
                    recipe_value if recipe_value is not None else definition[param.key]
                ), 2),
                "_order": (param.phase, order),
            }
        )
    out.sort(key=lambda item: item["_order"])
    for item in out:
        del item["_order"]
    return out


def _phase_definition(profile: Profile, p: Any, language: str | None) -> dict[str, Any]:
    """One phase as the preview draws it. 1.2.0a1 (pressure sensor): a
    pressure phase has ``pressure`` (its target, bar; ``power`` and ``flow``
    are null) and maybe ``flow_limit`` (g/s); a power or flow phase may have
    ``pressure_cap`` (bar). These keys are absent for every other phase."""
    out = {
        "name": phase_display_name(profile, p.name, language),
        "key": p.name,
        "duration": p.duration,
        # False: no time exit, ``duration`` is the hidden limit.
        "time_exit": p.time_exit,
        # Profile % (1.0.0b2); a pause has power 0 and ``pause``.
        "power": p.power,
        "pause": p.pause,
        "flow": p.flow,
        "transition": p.transition,
        "transition_duration": p.transition_duration,
        "targets": [
            {"type": t.type, "operator": t.operator, "value": t.value} for t in p.targets
        ],
    }
    for key in ("pressure", "flow_limit", "pressure_cap"):
        if getattr(p, key) is not None:
            out[key] = getattr(p, key)
    return out


def profile_definition(profile: Profile, language: str | None = None) -> dict[str, Any]:
    """A validated profile as the profile preview feature draws it: the
    parsed phases (defaults filled in, imported and built-in alike).
    ``label`` is the identity (a built-in's id); ``name`` and the phases'
    ``name`` are for people: built-ins in ``language`` (en/de, 0.7.0b5),
    imported ones as they are; ``key`` is a phase's stored name."""
    return {
        "label": profile.label,
        "name": display_name(profile.label, language),
        "revision": profile.revision,
        "builtin": profile.builtin,
        # 0.7.0b4: the built-in Standard (its power is a setting).
        "standard": profile.builtin and profile.key == label_key(PROFILE_STANDARD),
        # "target_time": the adaptive throttle (Zielzeit), no fixed course.
        "throttle": profile.throttle,
        "phases": [_phase_definition(profile, p, language) for p in profile.phases],
        # 1.0.0b3: the last phase's exits that end the shot (the auto-stop's
        # target instead of the Brew Ratio): [{"type", "value"}], [] = none.
        "stop_exits": [{"type": t.type, "value": t.value} for t in stop_exits(profile)],
        # 1.0.0b4: an own profile without stop exits is stopped by hand (no
        # target, no Brew Ratio; the tile shows "Manual" instead).
        "manual_stop": manual_stop(profile),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/profile",
        vol.Optional("entity_id"): cv.entity_id,
        vol.Optional("label"): str,
        # The frontend's language for the names (0.7.0b5); default: the
        # server's.
        vol.Optional("language"): str,
        **_TARGET,
    }
)
@callback
def ws_profile(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """A pump profile's definition for the profile preview tile feature
    (0.7.0b3): the active one, or ``label``. The scale is found by
    ``entity_id`` (an entity of this integration, e.g. the profile select)
    or entry_id / device_id. With the pump minimum (1.0.0b2: phase powers
    are profile % scaled onto [pump_min, 100]; the preview's y axis is
    profile %) and the target shot time number of the same entry. ``recipe``
    is not null when the chosen recipe belongs to the requested profile; its
    values can be set (``recipe/set_param``) only if that profile is also
    the active one."""
    registry = er.async_get(hass)
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    station = entry.runtime_data
    throttle = station.autostop.throttle
    profiles = throttle.profiles
    label = msg.get("label")
    profile = profiles.library.get(label) if label else profiles.active
    if profile is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown profile")
        return
    # 1.0.2b2: an own profile's adjustable values for the recipe tile, and
    # whether a recipe for it is chosen (they can then be set).
    recipes = station.autostop.recipes
    recipe = recipes.active
    recipe_for = (
        recipe
        if recipe is not None and str(recipe.get("profile")).casefold() == profile.id.casefold()
        else None
    )
    details = param_details(profile, recipes.own_values(profile), recipe_for)
    language = msg.get("language") or hass.config.language
    for item in details:
        item["phase_name"] = phase_display_name(profile, item["phase_key"], language)
    # As it runs: with its parameters' settings (0.9.0, Allongé's flow).
    profile = profiles.effective(profile)
    target_entity = registry.async_get_entity_id(
        "number", DOMAIN, f"{station.address}_target_shot_time"
    )
    pump_min_entity = registry.async_get_entity_id(
        "number", DOMAIN, f"{station.address}_throttle_floor"
    )
    standard_entity = registry.async_get_entity_id(
        "number", DOMAIN, f"{station.address}_standard_pump_power"
    )
    ratio_entity = registry.async_get_entity_id(
        "number", DOMAIN, f"{station.address}_target_ratio"
    )
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "profile": profile_definition(profile, msg.get("language") or hass.config.language),
            # 1.0.0b2: the pump minimum (physical %, 0 = not measured).
            "pump_min": throttle.pump_min,
            # 1.0.0: the measured flow at 100 % (g/s, None: not measured).
            "full_flow": throttle.full_flow,
            # 1.1.3b7: the pump model's minimum (physical %): below
            # ``pump_min`` with a measured flow at the pump minimum, else
            # equal to it. The preview places a flow phase with it.
            "model_min": throttle.model_min,
            "pump_min_entity": pump_min_entity,
            "target_time_entity": target_entity,
            "standard_power_entity": standard_entity,
            "ratio_entity": ratio_entity,
            # 0.9.0: the profile's parameters (recipe values) and their
            # numbers.
            "params": list(profile.x_params),
            # 1.0.0b3: those of them that hold a stop exit's value (the
            # read-only target row is marked when a recipe differs in one).
            "stop_param_keys": stop_param_keys(profile),
            # 1.0.2b2: the own parameters in order (``param_details``; []
            # for built-ins) and the chosen recipe if it is for this profile
            # (``{"id", "name"}``; None: the values are read-only).
            "param_details": details,
            "recipe": {"id": recipe_for["id"], "name": recipe_for["name"]} if recipe_for else None,
            "param_entities": _param_entities(registry, station.address),
            # The pump power is really controlled (mode throttle, usable
            # pump entity): else the Standard power has no effect.
            "pump_controllable": throttle.pump_controllable,
            # For the requested profile (1.0.0b3: its own stop exits).
            "auto_stop_target": station.autostop.enabled_for(profile),
            # 1.2.0a1, only with a working pressure sensor (else absent):
            # ``pressure_sensor`` and ``max_pressure`` (bar, the preview's
            # reference for a pressure phase's height).
            **(
                {"pressure_sensor": True, "max_pressure": station.pressure.max_pressure}
                if station.pressure.active
                else {}
            ),
            # For a profile that needs the pressure sensor while none works.
            **(
                {"unavailable": reason}
                if (reason := profiles.unavailable_profiles().get(profile.id))
                else {}
            ),
        },
    )


def _recipe_values(
    autostop: Any, library: Any, language: str, values: dict[str, Any]
) -> dict[str, Any]:
    """A recipe's (or the current settings') values as the ``recipes``
    answer lists them: bean and profile with their names. 1.1.0b2:
    ``method`` (``espresso`` | ``pourover``; the profile is a pour-over
    profile: ``profile_label`` is its option in the profile select,
    ``profile_name`` its name) and ``temperature`` (a pour-over recipe's own
    value, None: the profile's)."""
    bean = autostop.bean_by_id(values.get("bean"))
    profile = library.get(values.get("profile"))
    pour = None
    if profile is None:
        pour = autostop.pourover_profiles.get_any_id(values.get("profile") or "")
    label = name = None
    if profile is not None:
        label, name = profile.label, display_name(profile.label, language)
    elif pour is not None:
        label = next(
            (o for o, m, i in autostop.recipes.profile_choices()
             if m == METHOD_POUROVER and i == pour["id"]),
            pour["name"],
        )
        name = pour["name"]
    return {
        "bean": values.get("bean"),
        "bean_name": bean["name"] if bean else None,
        "profile": values.get("profile"),
        "profile_label": label,
        "profile_name": name,
        "method": METHOD_POUROVER if pour is not None else METHOD_ESPRESSO,
        "ratio": values.get("ratio"),
        "temperature": values.get("temperature"),
        "params": dict(values.get("params") or {}),
        # 1.0.0b5: None: not set (a recipe without one, or the number).
        "grind": values.get("grind"),
        # 1.0.0b8: None: not set (a recipe without one, or the number).
        "dose": values.get("dose"),
    }


def _pour_profile_entry(profile: dict[str, Any]) -> dict[str, Any]:
    """A pour-over profile as the ``recipes`` answer lists it: its
    definition (``pourover_profile/list`` has the same fields plus the
    revision)."""
    return {
        "id": profile["id"],
        "name": profile["name"],
        "builtin": is_builtin(profile),
        "ratio": profile["ratio"],
        "temperature": profile["temperature"],
        "time_min": profile["time_min"],
        "time_max": profile["time_max"],
        "pours": [dict(p) for p in profile["pours"]],
    }


def _recipe_entry(
    autostop: Any, library: Any, language: str, recipe: dict[str, Any]
) -> dict[str, Any]:
    """One recipe of the ``recipes`` answer. 1.1.0b2 (decision 0062): the
    espresso fields as before and ``method``; for a recipe for a pour-over
    profile ``pourover``: ``ratio`` and ``temperature`` as the recipe runs
    them (its own value, else the profile's standard; ``ratio`` / ``
    temperature`` of the entry itself are the recipe's own value or None)."""
    entry = {
        "id": recipe["id"],
        "name": recipe["name"],
        **_recipe_values(autostop, library, language, recipe),
    }
    if entry["method"] != METHOD_POUROVER and autostop.steam_entity is not None:
        # 1.3.0: only an espresso recipe carries "heat for steam after brew",
        # and only where a steam switch is set up.
        entry["steam_after_brew"] = recipe.get("steam_after_brew") is True
    if entry["method"] == METHOD_POUROVER:
        profile = autostop.pourover_profiles.get_any_id(recipe["profile"])
        # The recipe stores its ratio override as ``pour_ratio`` (D110); the
        # entry keeps listing it as ``ratio`` for the card.
        own = {key: recipe.get(POUR_RECIPE_KEYS[key]) for key in POUR_RECIPE_KEYS}
        entry["ratio"], entry["temperature"] = own["ratio"], own["temperature"]
        entry["pourover"] = {
            key: profile[key] if own[key] is None else own[key] for key in own
        }
    return entry


def _pourover_limits() -> dict[str, Any]:
    """What the pour-over tile and the profile editor may offer."""
    return {
        "ratio": {"min": POUR_RATIO_MIN, "max": POUR_RATIO_MAX, "step": POUR_RATIO_STEP},
        "temperature": {"min": POUR_TEMP_MIN, "max": POUR_TEMP_MAX, "step": POUR_TEMP_STEP},
        "time": {"min": POUR_TIME_MIN, "max": POUR_TIME_MAX},
        "pours": {"min": POURS_MIN, "max": POURS_MAX},
        "flow_max": POUR_FLOW_MAX,
        "name_max": POUR_NAME_MAX,
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/recipes",
        vol.Optional("entity_id"): cv.entity_id,
        vol.Optional("language"): str,
        **_TARGET,
    }
)
@callback
def ws_recipes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The recipes of a scale (0.9.0), the chosen one, where the current
    settings differ from it, and the current settings as "save" or "save as
    new recipe" would store them (``current``). Beans and profiles with
    their names; built-in profile names in ``language``. The scale is found
    by ``entity_id`` (an entity of this integration) or entry_id /
    device_id."""
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    station = entry.runtime_data
    autostop = station.autostop
    recipes = autostop.recipes
    library = autostop.throttle.profiles.library
    language = msg.get("language") or hass.config.language

    def _named(values: dict[str, Any]) -> dict[str, Any]:
        return _recipe_values(autostop, library, language, values)

    current = recipes.current()
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "recipes": [
                {
                    **_recipe_entry(autostop, library, language, r),
                    # 1.2.0a6: the lifetime use counter of the recipe
                    # (``uses``, ``last_used``: start of the latest brew).
                    **recipes.usage_of(r["id"]),
                }
                for r in recipes.all
            ],
            "active": recipes.active_id,
            # 1.1.0: all beans of the station, in the order of the bean
            # select's options.
            "beans": [
                {"id": b["id"], "name": b["name"]} for b in autostop.beans
            ],
            # 1.1.0b2 (decision 0062): the pour-over profiles (built-in
            # first), the brew method of the chosen profile, the ratio and
            # temperature the chosen pour-over profile runs with (set by
            # hand, else the chosen recipe's, else the profile's); null
            # while a pump profile is the brew profile.
            "pourover_profiles": [_pour_profile_entry(p) for p in autostop.pourover_profiles.all],
            "method": recipes.method,
            "pourover_running": recipes.pour_values() or None,
            "pourover_limits": _pourover_limits(),
            "modified_fields": recipes.modified_fields(),
            # 1.3.0 (decision 0081): the steam switch (None: feature off),
            # the value a brew started now runs with and the chosen
            # recipe's own; both None without a chosen espresso recipe or without a
            # steam switch.
            "steam_switch": autostop.steam_entity,
            "steam_after_brew": (
                recipes.steam_value() if autostop.steam_entity is not None else None
            ),
            "steam_recipe": (
                recipes.steam_recipe_value()
                if autostop.steam_entity is not None
                else None
            ),
            "current": _named(
                {
                    **current,
                    # None: the profile ends the shot by itself (1.0.0b3;
                    # the recipe stores the ratio anyway, ignored for it).
                    "ratio": None
                    if current["ratio"] is None
                    or autostop.profile_sets_target(current["profile"])
                    else round(float(current["ratio"]), 2),
                }
            ),
            "param_entities": _param_entities(er.async_get(hass), station.address),
            # 1.0.0b5: the grind setting's range and step (how to show it).
            "grind_config": dict(
                zip(("min", "max", "step"), grind_config(entry.options), strict=True)
            ),
            # 1.0.0b8: the dose's range and step.
            "dose_config": dict(
                zip(("min", "max", "step"), dose_config(entry.options), strict=True)
            ),
            # 1.0.0: own profiles' parameters for people, per profile id.
            "param_info": {
                p.id: param_info(p, language) for p in library.user if p.own_params
            },
        },
    )


def _profile_group(profile: Profile) -> str:
    """Where the profile dialog lists a pump profile: by what its last phase
    controls (``flow``, ``pressure``), else the pump ``power`` (also a pause
    and the Target time throttle)."""
    last = profile.phases[-1]
    if profile.throttle is None and last.flow is not None:
        return "flow"
    if profile.throttle is None and last.pressure is not None:
        return "pressure"
    return "power"


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/choices",
        vol.Optional("entity_id"): cv.entity_id,
        vol.Optional("language"): str,
        **_TARGET,
    }
)
@callback
def ws_choices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """What the bean and brew profile dialogs list, in one answer: every
    option of the profile select with its preview definition (as
    ``coffee_assistant/profile`` / the pour-over profile list), every bean
    with its recipes, and how often and when each was brewed (counted from
    the stored brews in memory). The scale is found as in ``recipes``."""
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    station = entry.runtime_data
    autostop = station.autostop
    recipes = autostop.recipes
    throttle = autostop.throttle
    library = throttle.profiles.library
    pour_profiles = {p["id"]: p for p in autostop.pourover_profiles.all}
    language = msg.get("language") or hass.config.language
    brews = station.brews.brews
    beans = autostop.beans

    def _pump_id(label: str) -> str | None:
        profile = library.get(label)
        return None if profile is None else profile.id

    used_profiles = profile_usage(
        brews,
        {p.id for p in library.profiles},
        set(pour_profiles),
        _pump_id,
        {p["name"].casefold(): pid for pid, p in pour_profiles.items()},
    )
    used_beans = bean_usage(brews, beans)
    never = {"uses": 0, "last_used": None}

    recipes_of_profile: dict[tuple[str, str], int] = {}
    recipes_of_bean: dict[str, list[dict[str, Any]]] = {}
    names = {b["id"]: b["name"] for b in beans}
    for recipe in recipes.all:
        method = recipes.method_of(recipe)
        key = (method, recipe["profile"].casefold())
        recipes_of_profile[key] = recipes_of_profile.get(key, 0) + 1
        if (bean_id := recipe.get("bean")) in names:
            recipes_of_bean.setdefault(bean_id, []).append({
                "id": recipe["id"],
                "name": recipe["name"],
                "method": method,
                "follows_rename": bean_suffix(recipe["name"], names[bean_id]) is not None,
            })

    unavailable = throttle.profiles.unavailable_profiles()
    profiles: list[dict[str, Any]] = []
    for option, method, pid in recipes.profile_choices():
        if method == METHOD_POUROVER:
            pour = pour_profiles[pid]
            item = {
                "name": pour["name"],
                "builtin": is_builtin(pour),
                "unavailable": None,
                "group": METHOD_POUROVER,
                "phases": [],
                "definition": _pour_profile_entry(pour),
            }
        else:
            profile = library.get(pid)
            # As it runs (with its parameters' settings), like ``profile``.
            running = throttle.profiles.effective(profile)
            definition = profile_definition(running, language)
            item = {
                "name": definition["name"],
                "builtin": profile.builtin,
                "unavailable": unavailable.get(pid),
                "group": _profile_group(running),
                "phases": [p["name"] for p in definition["phases"]],
                "definition": definition,
            }
        profiles.append({
            "id": pid,
            "label": option,
            "method": method,
            **item,
            **used_profiles.get((method, pid), never),
            "recipes": recipes_of_profile.get((method, pid.casefold()), 0),
        })

    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "pump_min": throttle.pump_min,
            "full_flow": throttle.full_flow,
            "model_min": throttle.model_min,
            "max_pressure": (
                station.pressure.max_pressure if station.pressure.active else None
            ),
            "profiles": profiles,
            "beans": [
                {
                    "id": b["id"],
                    "name": b["name"],
                    **used_beans.get(b["id"], never),
                    "recipes": recipes_of_bean.get(b["id"], []),
                }
                for b in beans
            ],
            "bean_name": {"max": BEAN_NAME_MAX, "reserved": sorted(RESERVED_NAMES)},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/recipe/set_param",
        vol.Optional("entity_id"): cv.entity_id,
        vol.Required("key"): str,
        # Any JSON value: a value that is no number is an error of its own
        # (``recipe_param_value``), not a schema error.
        vol.Required("value"): object,
        **_TARGET,
    }
)
@callback
def ws_recipe_set_param(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set an adjustable value of the chosen recipe (1.0.2b2, decision
    0060): ``key`` is one of the active own profile's parameters
    (``profile``'s ``param_details``), ``value`` is checked against the range
    its field runs in and rounded to two decimals. Takes effect with the
    next brew; "save recipe" stores it. The scale is found by ``entity_id``
    or entry_id / device_id. Errors: ``recipe_param_no_recipe``,
    ``recipe_param_profile``, ``recipe_param_unknown``,
    ``recipe_param_value``, ``recipe_param_range`` (the code and the
    message are the translation key; the client translates it with
    ``translation_key`` / ``translation_placeholders``)."""
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    recipes = entry.runtime_data.autostop.recipes
    try:
        value = recipes.set_param(msg["key"], msg["value"])
    except RecipeError as err:
        connection.send_error(
            msg["id"],
            err.key,
            err.key,
            translation_key=err.key,
            translation_domain=DOMAIN,
            translation_placeholders=err.placeholders or None,
        )
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "key": msg["key"],
            "value": value,
            "modified_fields": recipes.modified_fields(),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/recipe/set_steam",
        vol.Optional("entity_id"): cv.entity_id,
        # A real boolean (the schema rejects anything else).
        vol.Required("value"): bool,
        **_TARGET,
    }
)
@callback
def ws_recipe_set_steam(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set "heat for steam after brew" for the chosen espresso recipe (1.3.0,
    decision 0081): ``value`` true / false, the value the next brew runs with;
    ``modified_fields`` then contains ``steam_after_brew`` when it differs
    from the recipe's, until "save recipe" takes it or the recipe is chosen
    again. The scale is found by ``entity_id`` or entry_id / device_id.
    Result: ``entry_id``, ``value``, ``steam_after_brew``, ``steam_recipe``,
    ``modified_fields``. Errors: ``recipe_steam_no_switch`` (no steam switch
    in the options), ``recipe_steam_no_recipe`` (no espresso recipe chosen);
    code and message are the translation key."""
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    recipes = entry.runtime_data.autostop.recipes
    try:
        value = recipes.set_steam(msg["value"])
    except RecipeError as err:
        connection.send_error(
            msg["id"],
            err.key,
            err.key,
            translation_key=err.key,
            translation_domain=DOMAIN,
            translation_placeholders=err.placeholders or None,
        )
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "value": value,
            "steam_after_brew": recipes.steam_value(),
            "steam_recipe": recipes.steam_recipe_value(),
            "modified_fields": recipes.modified_fields(),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pourover/finish",
        vol.Optional("entity_id"): cv.entity_id,
        **_TARGET,
    }
)
@websocket_api.async_response
async def ws_pourover_finish(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """End the running pour-over run ("Done" in the card, 1.1.0, decision
    0061). The scale is found by ``entity_id`` or entry_id / device_id.
    Result: ``entry_id`` and ``brew_id`` (the stored brew; null when the run
    was too short or too light to keep). It switches nothing. Error
    ``pour_not_running`` (the code and the message are the translation key)
    when no pour-over run is going on."""
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return
    try:
        brew_id = await entry.runtime_data.async_finish_pour()
    except HomeAssistantError as err:
        connection.send_error(
            msg["id"],
            err.translation_key or "pour_not_running",
            err.translation_key or "pour_not_running",
            translation_key=err.translation_key,
            translation_domain=DOMAIN,
        )
        return
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "brew_id": brew_id})
