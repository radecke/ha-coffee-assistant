"""Pour-over profile editor (1.1.0b2, decision 0062): websocket commands.

- ``coffee_assistant/pourover_profile/list``: every pour-over profile
  (built-ins first) with its definition, ``builtin``, ``revision``; the
  limits.
- ``coffee_assistant/pourover_profile/save``: store a profile: a new one
  (no ``profile_id``: "save as new") or over an own one (``profile_id``;
  ``revision``: the revision the draft was loaded at, refused with
  ``pour_profile_revision_conflict`` when it changed since; no ``name``
  keeps the name). Built-ins are refused (``pour_profile_builtin``).
- ``coffee_assistant/pourover_profile/rename``: another name for an own
  profile.
- ``coffee_assistant/pourover_profile/duplicate``: a copy of any profile
  (built-ins too: the template) under a new name, stored at once.
- ``coffee_assistant/pourover_profile/delete``: delete an own profile;
  refused while recipes use it (``pour_profile_in_use``).

Errors: the code and the message are the translation key
(``pour_profile_*``, in strings.json / translations), the client may show
the text through ``translation_key`` / ``translation_placeholders``;
nothing is stored on an error. Beside these commands the pump profile
commands (``coffee_assistant/profile/*``) stay as they were: pump profiles
and pour-over profiles are different shapes with different drafts.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .pourover_profile_store import PourProfileStore
from .pourover_profiles import (
    NAME_MAX,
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
    BUILTIN_IDS,
    PourProfileError,
    revision,
)
from .websocket import _entry_of, _not_found

LIMITS = {
    "name_max": NAME_MAX,
    "pours_min": POURS_MIN,
    "pours_max": POURS_MAX,
    "ratio_min": POUR_RATIO_MIN,
    "ratio_max": POUR_RATIO_MAX,
    "ratio_step": POUR_RATIO_STEP,
    "temperature_min": POUR_TEMP_MIN,
    "temperature_max": POUR_TEMP_MAX,
    "temperature_step": POUR_TEMP_STEP,
    "time_min": POUR_TIME_MIN,
    "time_max": POUR_TIME_MAX,
    "flow_max": POUR_FLOW_MAX,
}

_TARGET = {
    vol.Optional("entity_id"): cv.entity_id,
    vol.Optional("entry_id"): str,
    vol.Optional("device_id"): str,
    vol.Optional("language"): str,
}


@callback
def async_register_pourover_editor(hass: HomeAssistant) -> None:
    """Register the commands (once, from async_setup)."""
    for command in (ws_list, ws_save, ws_rename, ws_duplicate, ws_delete):
        websocket_api.async_register_command(hass, command)


def profile_entry(profile: dict[str, Any]) -> dict[str, Any]:
    """A profile as the commands return it."""
    return {
        "id": profile["id"],
        "name": profile["name"],
        "builtin": profile["id"] in BUILTIN_IDS,
        "revision": revision(profile),
        "ratio": profile["ratio"],
        "temperature": profile["temperature"],
        "time_min": profile["time_min"],
        "time_max": profile["time_max"],
        "pours": [dict(p) for p in profile["pours"]],
    }


def _store(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> PourProfileStore | None:
    entry = _entry_of(hass, msg)
    if entry is None:
        _not_found(connection, msg["id"])
        return None
    return entry.runtime_data.autostop.pourover_profiles


def _error(connection: websocket_api.ActiveConnection, msg_id: int, err: PourProfileError) -> None:
    connection.send_error(
        msg_id,
        err.key,
        err.key,
        translation_key=err.key,
        translation_domain=DOMAIN,
        translation_placeholders=err.placeholders or None,
    )


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/pourover_profile/list", **_TARGET})
@callback
def ws_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Built-in profiles first, then own ones."""
    if (store := _store(hass, connection, msg)) is None:
        return
    connection.send_result(
        msg["id"],
        {"profiles": [profile_entry(p) for p in store.all], "limits": LIMITS},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pourover_profile/save",
        vol.Optional("profile_id"): str,
        vol.Optional("revision"): vol.Any(None, str),
        # Values are ``object``: one that is no number is an error of its
        # own (``pour_profile_number``), not a schema error.
        vol.Optional("name"): vol.Any(str, None),
        vol.Optional("ratio"): object,
        vol.Optional("temperature"): object,
        vol.Optional("time_min"): object,
        vol.Optional("time_max"): object,
        vol.Optional("pours"): object,
        **_TARGET,
    }
)
@callback
def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Store a profile; result: ``created`` and ``profile``."""
    if (store := _store(hass, connection, msg)) is None:
        return
    fields = {
        k: v for k, v in msg.items()
        if k in ("name", "ratio", "temperature", "time_min", "time_max", "pours")
    }
    try:
        profile, created = store.save(fields, msg.get("profile_id"), msg.get("revision"))
    except PourProfileError as err:
        _error(connection, msg["id"], err)
        return
    connection.send_result(msg["id"], {"created": created, "profile": profile_entry(profile)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pourover_profile/rename",
        vol.Required("profile"): str,
        vol.Required("name"): vol.Any(str, None),
        **_TARGET,
    }
)
@callback
def ws_rename(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Another name for an own profile; result: ``profile``."""
    if (store := _store(hass, connection, msg)) is None:
        return
    try:
        profile = store.rename(msg["profile"], msg["name"])
    except PourProfileError as err:
        _error(connection, msg["id"], err)
        return
    connection.send_result(msg["id"], {"profile": profile_entry(profile)})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/pourover_profile/duplicate", vol.Required("profile"): str, **_TARGET}
)
@callback
def ws_duplicate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A copy of any profile, stored at once; result: ``profile``."""
    if (store := _store(hass, connection, msg)) is None:
        return
    try:
        profile = store.duplicate(msg["profile"], msg.get("language") or hass.config.language)
    except PourProfileError as err:
        _error(connection, msg["id"], err)
        return
    connection.send_result(msg["id"], {"profile": profile_entry(profile)})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/pourover_profile/delete", vol.Required("profile"): str, **_TARGET}
)
@callback
def ws_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Delete an own profile; result: ``deleted`` (its id)."""
    if (store := _store(hass, connection, msg)) is None:
        return
    try:
        profile = store.delete(msg["profile"])
    except PourProfileError as err:
        _error(connection, msg["id"], err)
        return
    connection.send_result(msg["id"], {"deleted": profile["id"]})
