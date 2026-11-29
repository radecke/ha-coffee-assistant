"""Pour-over brew profiles (1.1.0b2, decision 0062).

A brew profile is either a pump profile (espresso, ``profiles.py``) or a
pour-over profile (this module). A pour-over profile describes the course
of a pour-over brew, independent of dose and ratio:

``name``; ``pours``: 1 to 10 pours, each ``start`` (s after the first
pour), ``share`` (the share of the final water, 0 < share <= 1, strictly
rising, the last one is exactly 1) and optionally ``flow_min`` /
``flow_max`` (g/s, min < max); ``ratio`` (water : coffee, the default, e.g.
15 for 1:15); ``temperature`` (degC, the default); ``time_min`` /
``time_max`` (the target window of the total time, s).

The target of a pour in grams is ``share`` x final water; the final water
is dose x ratio (a recipe may override ratio and temperature, decision
0060).

Pure module (no Home Assistant imports): limits, validation with
translatable error keys, and the read-only built-in profiles (Lance
Hedrick's "One and Done" and "Two and Done").
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
import hashlib
import json
import math
from typing import Any

METHOD_ESPRESSO = "espresso"
METHOD_POUROVER = "pourover"

POUR_RATIO_MIN = 10.0
POUR_RATIO_MAX = 20.0
POUR_RATIO_STEP = 0.5
POUR_TEMP_MIN = 70.0
POUR_TEMP_MAX = 100.0
POUR_TEMP_STEP = 1.0
POUR_TIME_MIN = 10.0  # window bounds and pour starts, s
POUR_TIME_MAX = 1800.0
POURS_MIN = 1
POURS_MAX = 10
POUR_FLOW_MAX = 50.0  # g/s
NAME_MAX = 60
SHARE_DECIMALS = 6  # 155/450 is stored as 0.344444 (within 0.001 g at 450 g)

# Names that would look like a select's "no choice" or an unknown state.
RESERVED_NAMES = frozenset({"none", "—", "-", "keine", "kein", "unknown", "unavailable"})

# The values a recipe may override for the chosen pour-over profile.
POUR_VALUE_KEYS = ("ratio", "temperature")

# The fields of a profile besides ``id``.
FIELDS = ("name", "pours", "ratio", "temperature", "time_min", "time_max")

ERR_NUMBER = "pour_profile_number"
ERR_RANGE = "pour_profile_range"
ERR_STEP = "pour_profile_step"
ERR_COUNT = "pour_profile_count"
ERR_FIRST_START = "pour_profile_first_start"
ERR_START_ORDER = "pour_profile_start_order"
ERR_SHARE_RANGE = "pour_profile_share_range"
ERR_SHARE_ORDER = "pour_profile_share_order"
ERR_SHARE_LAST = "pour_profile_share_last"
ERR_FLOW = "pour_profile_flow"
ERR_WINDOW = "pour_profile_window"
ERR_UNKNOWN_FIELD = "pour_profile_unknown_field"
ERR_NAME_EMPTY = "pour_profile_name_empty"
ERR_NAME_TOO_LONG = "pour_profile_name_too_long"
ERR_NAME_RESERVED = "pour_profile_name_reserved"
ERR_NAME_TAKEN = "pour_profile_name_taken"
ERR_UNKNOWN = "pour_profile_unknown"
ERR_BUILTIN = "pour_profile_builtin"
ERR_IN_USE = "pour_profile_in_use"
ERR_REVISION = "pour_profile_revision_conflict"

# Error keys with a text in strings.json / translations (the tests check).
ERROR_KEYS = (
    ERR_NUMBER, ERR_RANGE, ERR_STEP, ERR_COUNT, ERR_FIRST_START, ERR_START_ORDER,
    ERR_SHARE_RANGE, ERR_SHARE_ORDER, ERR_SHARE_LAST, ERR_FLOW, ERR_WINDOW,
    ERR_UNKNOWN_FIELD, ERR_NAME_EMPTY, ERR_NAME_TOO_LONG, ERR_NAME_RESERVED,
    ERR_NAME_TAKEN, ERR_UNKNOWN, ERR_BUILTIN, ERR_IN_USE, ERR_REVISION,
)


class PourProfileError(ValueError):
    """A pour-over profile is invalid; ``key`` is the translation key."""

    def __init__(self, key: str, **placeholders: str) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


def number(value: Any) -> float | None:
    """A finite number (no bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _round(value: float, decimals: int = 2) -> float:
    return round(float(value), decimals) + 0.0  # "-0.004" rounds to -0.0


def _g(value: float) -> str:
    return f"{value:g}"


def _required(
    data: Mapping[str, Any], field: str, low: float, high: float, step: float | None = None
) -> float:
    value = number(data.get(field))
    if value is None:
        raise PourProfileError(ERR_NUMBER, field=field)
    value = _round(value)
    if not low <= value <= high:
        raise PourProfileError(ERR_RANGE, field=field, min=_g(low), max=_g(high))
    if step is not None:
        steps = (value - low) / step
        if abs(steps - round(steps)) > 1e-6:
            raise PourProfileError(ERR_STEP, field=field, step=_g(step))
    return value


def normalize_name(name: Any) -> str:
    """The name as stored (trimmed) or raises ``PourProfileError`` (empty,
    too long, reserved)."""
    text = name.strip() if isinstance(name, str) else ""
    if not text:
        raise PourProfileError(ERR_NAME_EMPTY)
    if len(text) > NAME_MAX:
        raise PourProfileError(ERR_NAME_TOO_LONG, max=str(NAME_MAX))
    if text.casefold() in RESERVED_NAMES:
        raise PourProfileError(ERR_NAME_RESERVED, name=text)
    return text


def validate_values(data: Mapping[str, Any]) -> dict[str, Any]:
    """The profile fields besides ``name`` (``ratio``, ``temperature``,
    ``time_min``, ``time_max``, ``pours``), validated and rounded as they
    are stored. ``ratio`` and ``temperature`` lie on the step grid a recipe
    steps them on (0.5 / 1), so "-/+" always lands on it. Raises
    ``PourProfileError`` for the first violation."""
    ratio = _required(data, "ratio", POUR_RATIO_MIN, POUR_RATIO_MAX, POUR_RATIO_STEP)
    temperature = _required(data, "temperature", POUR_TEMP_MIN, POUR_TEMP_MAX, POUR_TEMP_STEP)
    time_min = _required(data, "time_min", POUR_TIME_MIN, POUR_TIME_MAX)
    time_max = _required(data, "time_max", POUR_TIME_MIN, POUR_TIME_MAX)
    if time_min >= time_max:
        raise PourProfileError(ERR_WINDOW)
    raw_pours = data.get("pours")
    if not isinstance(raw_pours, (list, tuple)) or not POURS_MIN <= len(raw_pours) <= POURS_MAX:
        raise PourProfileError(ERR_COUNT, min=str(POURS_MIN), max=str(POURS_MAX))
    pours: list[dict[str, Any]] = []
    last = len(raw_pours) - 1
    for n, raw in enumerate(raw_pours, start=1):
        if not isinstance(raw, Mapping):
            raise PourProfileError(ERR_NUMBER, field=f"pours[{n}].start")
        extra = sorted(set(raw) - {"start", "share", "flow_min", "flow_max"})
        if extra:
            raise PourProfileError(ERR_UNKNOWN_FIELD, field=f"pours[{n}].{extra[0]}")
        start = _required(raw, "start", 0.0, POUR_TIME_MAX)
        if n == 1 and start != 0:
            raise PourProfileError(ERR_FIRST_START)
        if pours and start <= pours[-1]["start"]:
            raise PourProfileError(ERR_START_ORDER, n=str(n))
        share = number(raw.get("share"))
        if share is None:
            raise PourProfileError(ERR_NUMBER, field=f"pours[{n}].share")
        share = _round(share, SHARE_DECIMALS)
        if not 0 < share <= 1:
            raise PourProfileError(ERR_SHARE_RANGE, n=str(n))
        if pours and share <= pours[-1]["share"]:
            raise PourProfileError(ERR_SHARE_ORDER, n=str(n))
        if n - 1 == last and share != 1:
            raise PourProfileError(ERR_SHARE_LAST, n=str(n))
        if n - 1 != last and share >= 1:
            raise PourProfileError(ERR_SHARE_ORDER, n=str(n))
        pour: dict[str, Any] = {"start": start, "share": share}
        band: dict[str, float] = {}
        for key in ("flow_min", "flow_max"):
            if raw.get(key) is None:
                continue
            value = number(raw.get(key))
            if value is None:
                raise PourProfileError(ERR_NUMBER, field=f"pours[{n}].{key}")
            if not 0 < _round(value) <= POUR_FLOW_MAX:
                raise PourProfileError(ERR_FLOW, n=str(n))
            band[key] = _round(value)
        if len(band) == 2 and band["flow_min"] >= band["flow_max"]:
            raise PourProfileError(ERR_FLOW, n=str(n))
        pour.update(band)
        pours.append(pour)
    return {
        "ratio": ratio,
        "temperature": temperature,
        "time_min": time_min,
        "time_max": time_max,
        "pours": pours,
    }


def validate_profile(data: Mapping[str, Any]) -> dict[str, Any]:
    """A whole profile definition (``FIELDS``): the normalized name plus
    ``validate_values``. Name uniqueness is the store's concern."""
    return {"name": normalize_name(data.get("name")), **validate_values(data)}


def validate_value(key: str, value: Any) -> float:
    """A value a recipe sets for its pour-over profile (``ratio``: 10 to 20
    in steps of 0.5, ``temperature``: 70 to 100 in steps of 1; the profile's
    own grid, decision D9). Raises ``PourProfileError``
    (``pour_profile_number`` / ``_range`` / ``_step``)."""
    if key == "ratio":
        return _required({key: value}, key, POUR_RATIO_MIN, POUR_RATIO_MAX, POUR_RATIO_STEP)
    return _required({key: value}, key, POUR_TEMP_MIN, POUR_TEMP_MAX, POUR_TEMP_STEP)


def run_config(
    profile: Mapping[str, Any],
    dose: float,
    ratio: float | None = None,
    temperature: float | None = None,
    recipe: str | None = None,
    dose_source: str | None = None,
) -> dict[str, Any]:
    """The profile as the pour-over flow (``pourover.py``) runs it, for the
    reference ``dose`` (g): ``name`` is the recipe's (None: no recipe),
    ``profile`` the profile's name and ``profile_id`` its id; ``ratio`` and
    ``temperature`` override the profile's; ``pours`` carry the cumulative
    ``target`` in g at ``dose`` (share x dose x ratio; none for the last
    pour, whose target is always dose x ratio) next to ``start`` and the
    flow band. ``dose_source`` (D115): where the reference dose comes from
    (``recipe``, ``setting``: the dose number, ``range``: the middle of the
    dose range, nothing set); omitted when None."""
    total = dose * (profile["ratio"] if ratio is None else ratio)
    pours: list[dict[str, Any]] = []
    last = len(profile["pours"]) - 1
    for n, pour in enumerate(profile["pours"]):
        # ``share`` rides along: the flow scales a measured dose from it
        # (share x dose x ratio) instead of from the rounded target.
        item: dict[str, Any] = {"start": pour["start"], "share": pour["share"]}
        if n != last:
            item["target"] = _round(pour["share"] * total)
        for key in ("flow_min", "flow_max"):
            if key in pour:
                item[key] = pour[key]
        pours.append(item)
    return {
        "name": recipe,
        "profile": profile["name"],
        "profile_id": profile["id"],
        "dose": dose,
        "ratio": profile["ratio"] if ratio is None else ratio,
        "temperature": profile["temperature"] if temperature is None else temperature,
        "time_min": profile["time_min"],
        "time_max": profile["time_max"],
        "pours": pours,
        **({"dose_source": dose_source} if dose_source else {}),
    }


def revision(profile: Mapping[str, Any]) -> str:
    """Short hash of a profile's definition (``FIELDS``): changes when it
    is saved with other values (the editor's conflict check)."""
    body = {k: profile.get(k) for k in FIELDS}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def targets(profile: Mapping[str, Any], dose: float, ratio: float | None = None) -> list[float]:
    """The cumulative target of each pour in g for ``dose`` (share x final
    water; ``ratio`` None: the profile's)."""
    total = dose * (profile["ratio"] if ratio is None else ratio)
    return [_round(p["share"] * total) for p in profile["pours"]]


def profile_from_v1_recipe(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """The profile fields (``ratio``, ``temperature``, ``time_min``,
    ``time_max``, ``pours``; no name) of a pour-over recipe as 1.1.0b1
    stored it (reference ``dose``, cumulative ``target`` in g per pour):
    each target becomes the share of dose x ratio. None when the recipe
    does not validate as a profile (the migration drops it, with a warning)."""
    dose, ratio = number(raw.get("dose")), number(raw.get("ratio"))
    raw_pours = raw.get("pours")
    if dose is None or ratio is None or dose <= 0 or ratio <= 0:
        return None
    if not isinstance(raw_pours, (list, tuple)) or not raw_pours:
        return None
    total = dose * ratio
    pours: list[dict[str, Any]] = []
    for n, item in enumerate(raw_pours):
        if not isinstance(item, Mapping):
            return None
        target = number(item.get("target"))
        last = n == len(raw_pours) - 1
        if not last and target is None:
            return None
        pour: dict[str, Any] = {
            "start": item.get("start"),
            "share": 1.0 if last else _round(target / total, SHARE_DECIMALS),
        }
        for key in ("flow_min", "flow_max"):
            if item.get(key) is not None:
                pour[key] = item[key]
        pours.append(pour)
    fields = {
        "ratio": ratio,
        "temperature": raw.get("temperature"),
        "time_min": raw.get("time_min"),
        "time_max": raw.get("time_max"),
        "pours": pours,
    }
    try:
        return validate_values(fields)
    except PourProfileError:
        return None


def copy_fields(profile: Mapping[str, Any]) -> dict[str, Any]:
    """The definition of ``profile`` as a deep copy (a template to copy)."""
    return {k: copy.deepcopy(profile[k]) for k in FIELDS if k in profile}


# ------------------------------------------------------------- built-ins

# Profile ids of the built-ins: the ids of the 1.1.0b1 built-in recipes, so
# a 1.1.0b1 store (``active: builtin_one_and_done``) maps onto the profile
# of the same name without a translation table.
BUILTIN_PREFIX = "builtin_"

# Lance Hedrick's recipes (decision 0061, point 8, as shares of the final
# water, decision 0062). One and Done: 15 g x 15 = 225 g, Two and Done:
# 30 g x 15 = 450 g. Read only.
_BUILTIN_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": f"{BUILTIN_PREFIX}one_and_done",
        "name": "One and Done",
        "ratio": 15.0, "temperature": 93.0,
        "time_min": 120.0, "time_max": 150.0,
        "pours": [
            {"start": 0.0, "share": 45 / 225, "flow_min": 5.0, "flow_max": 10.0},
            {"start": 30.0, "share": 90 / 225, "flow_min": 5.0, "flow_max": 10.0},
            {"start": 60.0, "share": 1.0, "flow_min": 9.0, "flow_max": 10.0},
        ],
    },
    {
        "id": f"{BUILTIN_PREFIX}two_and_done",
        "name": "Two and Done",
        "ratio": 15.0, "temperature": 87.0,
        "time_min": 120.0, "time_max": 130.0,
        "pours": [
            {"start": 0.0, "share": 90 / 450, "flow_min": 4.0, "flow_max": 6.0},
            {"start": 20.0, "share": 155 / 450},
            {"start": 40.0, "share": 205 / 450},
            {"start": 60.0, "share": 1.0},
        ],
    },
)

BUILTIN_PROFILES: tuple[dict[str, Any], ...] = tuple(
    {"id": spec["id"], **validate_profile(spec)} for spec in _BUILTIN_SPECS
)
BUILTIN_IDS = frozenset(p["id"] for p in BUILTIN_PROFILES)
BUILTIN_NAMES = frozenset(p["name"].casefold() for p in BUILTIN_PROFILES)


def is_builtin(profile_or_id: Mapping[str, Any] | str | None) -> bool:
    """A built-in (read-only) profile, or its id."""
    ref = profile_or_id.get("id") if isinstance(profile_or_id, Mapping) else profile_or_id
    return ref in BUILTIN_IDS


def parse_stored(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """A stored profile (``id`` + ``FIELDS``) as it validates now, or None
    when it no longer does (skipped on load). The stored name is trimmed,
    not checked for uniqueness (the store does that)."""
    pid = raw.get("id")
    if not isinstance(pid, str) or not pid:
        return None
    try:
        return {"id": pid, **validate_profile(raw)}
    except PourProfileError:
        return None
