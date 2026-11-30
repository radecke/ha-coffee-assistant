"""Bean profiles: a name, a note and an optional target shot time per bean.

The bean definitions live in the integration's own bean store
(``AutoStop.bean_definitions``, key ``definitions`` of the bean file; D400),
never in the config entry options: the services and the options flow write
only that file. Beans found in the options when the store has no definitions
yet are taken over once (``adopt_options``); the options are not changed and
not read again after that. Which one is active is integration state (``AutoStop.bean_id``, stored with
the targets). The stop learning stays one shared model: the bean only labels
the brews.

A bean is only a bean (D347, 1.1.0): neither a pump profile nor a ratio comes
from it any more - they come from the chosen recipe or from their own settings
(the target ratio number, the brew profile select). Older versions stored a
``ratio``, ``ratios``, ``ratio_written`` and ``profile`` per bean (options and
the bean store file); those values are ignored and never written or deleted.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import BEAN_NONE, CONF_BEANS

BEAN_ID = "id"
BEAN_NAME = "name"
BEAN_NOTE = "note"
# Optional target shot time (s) of the pump throttle for this bean (0.6.0);
# missing = the global target shot time.
BEAN_SHOT_TIME = "shot_time"
SHOT_TIME_MIN = 10.0
SHOT_TIME_MAX = 90.0

# Not allowed as a bean name: the select's "none" option and its labels,
# and the states a dashboard template yields for a missing helper.
RESERVED_NAMES = frozenset({BEAN_NONE, "none", "keine", "unknown", "unavailable"})
# Longer names do not fit a select state (255) and break the layout.
NAME_MAX = 60  # also hard-coded in options.error.bean_name_too_long (strings/translations)

# Name errors (translation keys, options flow and services).
ERR_NAME_EMPTY = "bean_name_empty"
ERR_NAME_TOO_LONG = "bean_name_too_long"
ERR_NAME_RESERVED = "bean_name_reserved"
ERR_NAME_TAKEN = "bean_name_taken"


def adopt_options(options: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The one-time takeover (D400): the option beans' raw definitions, a copy
    with everything they hold (also values of older versions); entries without
    an id are skipped."""
    return [
        dict(raw)
        for raw in options.get(CONF_BEANS) or []
        if isinstance(raw, Mapping) and raw.get(BEAN_ID) is not None
    ]


def parse_definitions(data: Any) -> list[dict[str, Any]] | None:
    """The stored definitions (``definitions`` of the bean file) as raw
    dicts, entries without an id skipped; None if the file has no list (the
    store has no definitions yet)."""
    if not isinstance(data, list):
        return None
    return adopt_options({CONF_BEANS: data})


def beans_from_options(options: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Valid beans from the options (invalid entries skipped): id, name, note
    and the target shot time. Stored ratios and profiles are not read."""
    beans: list[dict[str, Any]] = []
    for raw in options.get(CONF_BEANS) or []:
        if not isinstance(raw, Mapping):
            continue
        try:
            bean = {
                BEAN_ID: str(raw[BEAN_ID]),
                BEAN_NAME: str(raw[BEAN_NAME]).strip(),
                BEAN_NOTE: raw.get(BEAN_NOTE) or None,
            }
        except (KeyError, TypeError, ValueError):
            continue
        shot_time = raw.get(BEAN_SHOT_TIME)
        if isinstance(shot_time, (int, float)) and not isinstance(shot_time, bool):
            if SHOT_TIME_MIN <= shot_time <= SHOT_TIME_MAX:
                bean[BEAN_SHOT_TIME] = float(shot_time)
        if bean[BEAN_NAME]:
            beans.append(bean)
    return beans


def find_bean(
    beans: list[dict[str, Any]], bean_id: str | None
) -> dict[str, Any] | None:
    """The bean with ``bean_id`` (None if unknown)."""
    if bean_id is None:
        return None
    return next((b for b in beans if b[BEAN_ID] == bean_id), None)


def find_bean_by_name(
    beans: list[dict[str, Any]], name: str
) -> dict[str, Any] | None:
    """The bean called ``name`` (case-insensitive)."""
    key = name.strip().casefold()
    return next((b for b in beans if b[BEAN_NAME].casefold() == key), None)


def name_error(
    beans: list[dict[str, Any]], name: str | None, own_id: str | None = None
) -> str | None:
    """Why ``name`` cannot be a bean name (error key), or None.

    Empty (also None), longer than NAME_MAX, reserved (the select's "none"
    option, as translated "None"/"Keine", "unknown"/"unavailable"), or taken
    by another bean (case-insensitive).
    """
    name = (name or "").strip()
    if not name:
        return ERR_NAME_EMPTY
    if len(name) > NAME_MAX:
        return ERR_NAME_TOO_LONG
    if name.casefold() in RESERVED_NAMES:
        return ERR_NAME_RESERVED
    other = find_bean_by_name(beans, name)
    if other is not None and other[BEAN_ID] != own_id:
        return ERR_NAME_TAKEN
    return None


def make_bean(
    bean_id: str,
    name: str,
    note: str | None = None,
    shot_time: float | None = None,
) -> dict[str, Any]:
    """A bean as stored in the bean store (options flow, service)."""
    note = str(note or "").strip()
    bean: dict[str, Any] = {
        BEAN_ID: bean_id,
        BEAN_NAME: str(name).strip(),
        BEAN_NOTE: note or None,
    }
    if shot_time is not None:
        bean[BEAN_SHOT_TIME] = round(float(shot_time), 1)
    return bean


# ------------------------------------------------- runtime state (0.8.0b2)
#
# What changes while brewing lives in the integration's own bean store
# (``AutoStop.bean_states``, a file of its own), not in the config entry
# options: since 1.0.0b9 the target shot time set with the number while the
# bean is active (no recipe chosen) - ``shot_time`` in the bean's state, with
# ``shot_time_base`` = the options' target shot time it was set over (0:
# none). It wins while the options still have that value; a target shot time
# changed in the options flow wins over it. Older versions also kept the
# bean's pump profile and ratios there (``profile``, ``ratios``, ``base``):
# read and kept as they are, never used (D347).

STATE_BASE = "base"
STATE_SHOT_TIME = "shot_time"
STATE_SHOT_TIME_BASE = "shot_time_base"


def _shot_time_ok(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and SHOT_TIME_MIN <= value <= SHOT_TIME_MAX
    )


def options_shot_time_base(raw: Mapping[str, Any]) -> float:
    """An options bean's target shot time as a ``shot_time_base`` (0: none)."""
    value = raw.get(BEAN_SHOT_TIME)
    return round(float(value), 1) if _shot_time_ok(value) else 0.0


def parse_bean_states(data: Any) -> dict[str, dict[str, Any]]:
    """Stored bean states, invalid entries and values skipped. The values of
    older versions (``ratios``, ``profile``, ``base``) are carried along as
    they are, so a save keeps them."""
    states: dict[str, dict[str, Any]] = {}
    if not isinstance(data, Mapping):
        return states
    for bean_id, raw in data.items():
        if not isinstance(raw, Mapping):
            continue
        state: dict[str, Any] = {}
        for key in ("ratios", "profile", STATE_BASE):
            if key in raw:
                state[key] = raw[key]
        base = raw.get(STATE_SHOT_TIME_BASE)
        if _shot_time_ok(raw.get(STATE_SHOT_TIME)) and (
            base == 0 or _shot_time_ok(base)
        ):
            state[STATE_SHOT_TIME] = round(float(raw[STATE_SHOT_TIME]), 1)
            state[STATE_SHOT_TIME_BASE] = round(float(base), 1)
        states[str(bean_id)] = state
    return states


def beans_with_state(
    options: Mapping[str, Any], states: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The beans: the stored definitions (``{CONF_BEANS: definitions}``), with
    the target shot time set at runtime where the definition has not changed
    since."""
    raws: list[Any] = []
    for raw in options.get(CONF_BEANS) or []:
        if isinstance(raw, Mapping):
            state = states.get(str(raw.get(BEAN_ID)))
            if (
                state is not None
                and STATE_SHOT_TIME in state
                and state.get(STATE_SHOT_TIME_BASE) == options_shot_time_base(raw)
            ):
                # Set with the number (1.0.0b9), the options unchanged since:
                # the runtime value wins.
                raw = {**raw, BEAN_SHOT_TIME: state[STATE_SHOT_TIME]}
        raws.append(raw)
    return beans_from_options({CONF_BEANS: raws})


def pruned_states(
    states: Mapping[str, Mapping[str, Any]], beans: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """The states of the beans that are still there (the others are gone)."""
    ids = {b[BEAN_ID] for b in beans}
    return {k: dict(v) for k, v in states.items() if k in ids}


def definitions_of(
    beans: list[dict[str, Any]], options: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """The beans as the store keeps them: what the stored definition had for a
    bean (also values of older versions) stays, id, name, note and target shot
    time are the bean's. ``options``: ``{CONF_BEANS: stored definitions}``."""
    old = {
        str(raw.get(BEAN_ID)): raw
        for raw in options.get(CONF_BEANS) or []
        if isinstance(raw, Mapping)
    }
    out: list[dict[str, Any]] = []
    for bean in beans:
        raw = dict(old.get(bean[BEAN_ID], {}))
        raw.pop(BEAN_SHOT_TIME, None)
        raw.update(bean)
        out.append(raw)
    return out


def with_shot_time(
    states: Mapping[str, Mapping[str, Any]],
    bean: Mapping[str, Any],
    shot_time: float,
    stored_definition: Mapping[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """New states with the bean's target shot time set at runtime (1.0.0b9);
    ``stored_definition``: its definition in the bean store (the base). Everything
    else in the bean's state stays."""
    bean_id = str(bean[BEAN_ID])
    state = dict(states.get(bean_id) or {})
    state[STATE_SHOT_TIME] = round(
        min(SHOT_TIME_MAX, max(SHOT_TIME_MIN, float(shot_time))), 1
    )
    state[STATE_SHOT_TIME_BASE] = options_shot_time_base(stored_definition or {})
    return {**{k: dict(v) for k, v in states.items()}, bean_id: state}
