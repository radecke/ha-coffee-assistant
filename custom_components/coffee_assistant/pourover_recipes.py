"""Pour-over recipes (1.1.0, decision 0061): the recipe method ``pourover``.

A pour-over recipe is stored beside the espresso recipes in the recipe
store (``recipes.py``), marked by ``method: "pourover"`` (a recipe without
``method`` is an espresso recipe, as every recipe stored before 1.1.0).
It has no pump profile and no profile parameters:

``name``, ``bean`` (optional id), ``grind`` (optional), ``dose`` (the
reference dose in g), ``ratio`` (water : coffee, e.g. 15 for 1:15),
``temperature`` (degC, shown only), ``time_min`` / ``time_max`` (the target
window of the total time in s) and ``pours``: 1 to 10 pours, each
``start`` (s after the first pour), ``target`` (g of water, cumulative, at
the reference dose; none for the last pour, whose target is always
dose x ratio) and optionally ``flow_min`` / ``flow_max`` (g/s).

Pure module (no Home Assistant imports): the limits, the validation with
translatable error keys, and the built-in recipes (Lance Hedrick's "One
and Done" and "Two and Done", read only).
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
import math
from typing import Any

METHOD_ESPRESSO = "espresso"
METHOD_POUROVER = "pourover"
RECIPE_METHOD = "method"

POUR_DOSE_MIN = 5.0
POUR_DOSE_MAX = 100.0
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

# Fields a pour-over recipe has besides id and name.
POUR_FIELDS = (
    "bean", "grind", "dose", "ratio", "temperature", "time_min", "time_max", "pours",
)
POUR_VALUE_KEYS = ("ratio", "temperature")  # settable for the chosen recipe

ERR_POUR_NUMBER = "recipe_pour_number"
ERR_POUR_RANGE = "recipe_pour_range"
ERR_POUR_COUNT = "recipe_pour_count"
ERR_POUR_FIRST_START = "recipe_pour_first_start"
ERR_POUR_START_ORDER = "recipe_pour_start_order"
ERR_POUR_TARGET_MISSING = "recipe_pour_target_missing"
ERR_POUR_TARGET_LAST = "recipe_pour_target_last"
ERR_POUR_TARGET_ORDER = "recipe_pour_target_order"
ERR_POUR_TARGET_TOTAL = "recipe_pour_target_total"
ERR_POUR_FLOW = "recipe_pour_flow"
ERR_POUR_WINDOW = "recipe_pour_window"
ERR_POUR_UNKNOWN_FIELD = "recipe_pour_unknown_field"
ERR_POUR_STEP = "recipe_pour_step"


class PourError(ValueError):
    """A pour-over recipe is invalid; ``key`` is the translation key."""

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


def _round(value: float) -> float:
    return round(float(value), 2) + 0.0  # "-0.004" rounds to -0.0


def _g(value: float) -> str:
    return f"{value:g}"


def _required(data: Mapping[str, Any], field: str, low: float, high: float) -> float:
    value = number(data.get(field))
    if value is None:
        raise PourError(ERR_POUR_NUMBER, field=field)
    value = _round(value)
    if not low <= value <= high:
        raise PourError(ERR_POUR_RANGE, field=field, min=_g(low), max=_g(high))
    return value


def is_pourover(recipe: Mapping[str, Any]) -> bool:
    """A stored recipe is a pour-over recipe (no ``method``: espresso)."""
    return recipe.get(RECIPE_METHOD) == METHOD_POUROVER


def total_water(dose: float, ratio: float) -> float:
    """The final water weight: dose x ratio."""
    return _round(dose * ratio)


def targets_fit(pours: list[dict[str, Any]], dose: float, ratio: float) -> bool:
    """Every intermediate target is below dose x ratio."""
    total = dose * ratio
    return all(p["target"] < total for p in pours if p.get("target") is not None)


def validate_pourover(data: Mapping[str, Any]) -> dict[str, Any]:
    """The pour-over fields of ``data`` (``POUR_FIELDS``; ``name``/``id``
    are handled by the caller), validated and rounded to two decimals, as
    they are stored. ``bean`` and ``grind`` are optional (None / absent:
    not set). Raises ``PourError`` for the first violation."""
    dose = _required(data, "dose", POUR_DOSE_MIN, POUR_DOSE_MAX)
    ratio = _required(data, "ratio", POUR_RATIO_MIN, POUR_RATIO_MAX)
    temperature = _required(data, "temperature", POUR_TEMP_MIN, POUR_TEMP_MAX)
    time_min = _required(data, "time_min", POUR_TIME_MIN, POUR_TIME_MAX)
    time_max = _required(data, "time_max", POUR_TIME_MIN, POUR_TIME_MAX)
    if time_min >= time_max:
        raise PourError(ERR_POUR_WINDOW)
    out: dict[str, Any] = {
        "bean": data.get("bean") if isinstance(data.get("bean"), str) and data.get("bean") else None,
        "dose": dose,
        "ratio": ratio,
        "temperature": temperature,
        "time_min": time_min,
        "time_max": time_max,
    }
    if data.get("grind") is not None:
        grind = number(data.get("grind"))
        if grind is None:
            raise PourError(ERR_POUR_NUMBER, field="grind")
        out["grind"] = round(grind, 3)
    raw_pours = data.get("pours")
    if not isinstance(raw_pours, (list, tuple)) or not POURS_MIN <= len(raw_pours) <= POURS_MAX:
        raise PourError(ERR_POUR_COUNT, min=str(POURS_MIN), max=str(POURS_MAX))
    pours: list[dict[str, Any]] = []
    last = len(raw_pours) - 1
    total = total_water(dose, ratio)
    for n, raw in enumerate(raw_pours, start=1):
        if not isinstance(raw, Mapping):
            raise PourError(ERR_POUR_NUMBER, field=f"pours[{n}].start")
        extra = sorted(set(raw) - {"start", "target", "flow_min", "flow_max"})
        if extra:
            raise PourError(ERR_POUR_UNKNOWN_FIELD, field=f"pours[{n}].{extra[0]}")
        start = _required(raw, "start", 0.0, POUR_TIME_MAX)
        if n == 1 and start != 0:
            raise PourError(ERR_POUR_FIRST_START)
        if pours and start <= pours[-1]["start"]:
            raise PourError(ERR_POUR_START_ORDER, n=str(n))
        pour: dict[str, Any] = {"start": start}
        target = raw.get("target")
        if n - 1 == last:
            if target is not None:
                raise PourError(ERR_POUR_TARGET_LAST, n=str(n))
        else:
            if target is None:
                raise PourError(ERR_POUR_TARGET_MISSING, n=str(n))
            value = number(target)
            if value is None:
                raise PourError(ERR_POUR_NUMBER, field=f"pours[{n}].target")
            value = _round(value)
            if value <= 0 or (pours and value <= pours[-1].get("target", 0)):
                raise PourError(ERR_POUR_TARGET_ORDER, n=str(n))
            if value >= total:
                raise PourError(ERR_POUR_TARGET_TOTAL, n=str(n), total=_g(total))
            pour["target"] = value
        band: dict[str, float] = {}
        for key in ("flow_min", "flow_max"):
            if raw.get(key) is None:
                continue
            value = number(raw.get(key))
            if value is None:
                raise PourError(ERR_POUR_NUMBER, field=f"pours[{n}].{key}")
            if not 0 < _round(value) <= POUR_FLOW_MAX:
                raise PourError(ERR_POUR_FLOW, n=str(n))
            band[key] = _round(value)
        if len(band) == 2 and band["flow_min"] >= band["flow_max"]:
            raise PourError(ERR_POUR_FLOW, n=str(n))
        pour.update(band)
        pours.append(pour)
    out["pours"] = pours
    return out


def validate_value(key: str, value: Any) -> float:
    """A settable value of a chosen pour-over recipe (``ratio``: 10 to 20 in
    steps of 0.5, ``temperature``: 70 to 100 in steps of 1). Raises
    ``PourError`` (``recipe_pour_number`` / ``recipe_pour_range`` /
    ``recipe_pour_step``)."""
    low, high, step = (
        (POUR_RATIO_MIN, POUR_RATIO_MAX, POUR_RATIO_STEP)
        if key == "ratio"
        else (POUR_TEMP_MIN, POUR_TEMP_MAX, POUR_TEMP_STEP)
    )
    raw = number(value)
    if raw is None:
        raise PourError(ERR_POUR_NUMBER, field=key)
    if not low <= raw <= high:
        raise PourError(ERR_POUR_RANGE, field=key, min=_g(low), max=_g(high))
    steps = (raw - low) / step
    if abs(steps - round(steps)) > 1e-6:
        raise PourError(ERR_POUR_STEP, field=key, step=_g(step))
    return _round(raw)



# ------------------------------------------------------------- built-ins

BUILTIN_PREFIX = "builtin_"

# Lance Hedrick's recipes (decision 0061, point 8). Read only.
_BUILTIN_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": f"{BUILTIN_PREFIX}one_and_done",
        "name": "One and Done",
        "dose": 15.0, "ratio": 15.0, "temperature": 93.0,
        "time_min": 120.0, "time_max": 150.0,
        "pours": [
            {"start": 0.0, "target": 45.0, "flow_min": 5.0, "flow_max": 10.0},
            {"start": 30.0, "target": 90.0, "flow_min": 5.0, "flow_max": 10.0},
            {"start": 60.0, "flow_min": 9.0, "flow_max": 10.0},
        ],
    },
    {
        "id": f"{BUILTIN_PREFIX}two_and_done",
        "name": "Two and Done",
        "dose": 30.0, "ratio": 15.0, "temperature": 87.0,
        "time_min": 120.0, "time_max": 130.0,
        "pours": [
            {"start": 0.0, "target": 90.0, "flow_min": 4.0, "flow_max": 6.0},
            {"start": 20.0, "target": 155.0},
            {"start": 40.0, "target": 205.0},
            {"start": 60.0},
        ],
    },
)

BUILTIN_RECIPES: tuple[dict[str, Any], ...] = tuple(
    {
        "id": spec["id"],
        "name": spec["name"],
        RECIPE_METHOD: METHOD_POUROVER,
        **validate_pourover(spec),
    }
    for spec in _BUILTIN_SPECS
)
BUILTIN_IDS = frozenset(r["id"] for r in BUILTIN_RECIPES)
BUILTIN_NAMES = frozenset(r["name"].casefold() for r in BUILTIN_RECIPES)


def is_builtin(recipe_or_id: Mapping[str, Any] | str | None) -> bool:
    """A built-in (read-only) recipe, or its id."""
    ref = recipe_or_id.get("id") if isinstance(recipe_or_id, Mapping) else recipe_or_id
    return ref in BUILTIN_IDS


def parse_stored(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """A stored pour-over recipe's fields (without id/name), or None when
    it no longer validates (the recipe is skipped on load)."""
    try:
        return validate_pourover(raw)
    except PourError:
        return None


def copy_fields(recipe: Mapping[str, Any]) -> dict[str, Any]:
    """The pour-over fields of ``recipe`` as a deep copy (save as new)."""
    return {k: copy.deepcopy(recipe[k]) for k in POUR_FIELDS if recipe.get(k) is not None}
