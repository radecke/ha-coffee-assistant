"""Recipes (0.9.0, decision 0055): a named set of bean, pump profile, brew
ratio and the values of the profile's parameters.

Choosing a recipe sets, in one go, the bean (only the bean), then the recipe's pump profile, then its ratio and the values of
that profile's parameters (``Profile.x_params``: the global settings of the
same key, e.g. the target shot time). Without a recipe ("none") nothing
changes: the global settings and the bean memory are what a brew uses.

Own profiles (1.0.0) declare their adjustable values in the profile
editor (``x_params``: a phase's pump power or flow, its time exit,
an exit's value, each under a stable key). They have no global setting:
choosing a recipe puts its values over the definition's for the runs and
the preview (``overrides``, kept in this store while the recipe stays
chosen). Saving the profile with another value for such a field drops
that override: the new definition value is what runs, and the recipe
shows as modified until it is saved (which takes the value) or chosen
again (which discards it). Values for keys the profile no longer has are
kept in the recipe and ignored.

A recipe is never updated by itself: a change by hand (another bean,
profile, ratio or parameter value) shows the chosen recipe as modified,
with the fields that differ; "save" overwrites it, "save as new" makes
another one, choosing it again discards the changes.

The recipes and the chosen one are runtime data in the integration's own
store (``coffee_assistant.recipes.<entry_id>``), never in the config entry
options (every options write makes Home Assistant and integrations
watching config entries do work far beyond this integration).

A profile that ends the shot by itself (1.0.0b3: a ``gte`` weight or ratio
exit in its last phase, ``profiles.stop_exits``) has no ratio: the global
Brew Ratio does not apply to it. A recipe for it still stores the current
target ratio as a number (so older versions read it), but that ratio is
ignored while the profile ends the shot: choosing the recipe leaves the
target ratio alone, it never shows as "modified" and the dialog does not
list it. The same holds for an own profile stopped by hand (1.0.0b4: no
stop exit in its last phase, ``profiles.manual_stop``): an own profile
that loses its stop exit becomes one, the stored ratio stays ignored; only
a built-in profile uses the recipe's ratio. ``ratio: null`` (written by 1.0.0b3 before this
rule) is replaced by the target ratio on load. An exit marked "adjustable
in recipe" is a parameter like any other.

Grind setting (1.0.0b5, decision 0055 addendum 2026-11-28 (2)): the
current grind setting is runtime state in this store (``grind``; None:
not set, e.g. a fresh installation), shown by the number "Grind setting"
and settable without a recipe. A recipe stores it like its other values
(``grind``, only when set): choosing the recipe sets the number, a number
that differs shows the recipe as modified (field ``grind``), saving takes
the current value. A recipe without a grind setting (older recipes, or
saved while none was set) means "not set" (1.0.0b6, user decision
2026-11-28): choosing it clears the number (``unknown``), and any grind
setting set afterwards shows the recipe as modified; saving takes it.
No recipe ("none") leaves the number alone. Range and step are options
(``grind_config``); a stored value outside them (number or recipe) is kept as it is, never clamped:
the number shows it with ``in_range: false``. Versions before 1.0.0b5 read
recipes with ``grind`` (the key is ignored) but drop it when they rewrite
the store.

Dose (1.0.0b8, decision 0055 addendum 2026-11-28 (3)): the dose a brew
gets when no dose was weighed, kept like the grind setting: runtime state
in this store (``dose``; None: not set), shown by the number "Dose" and
settable without a recipe; a recipe stores it (``dose``, only when set),
choosing the recipe sets it, a recipe without one clears it, a number that
differs shows the recipe as modified (field ``dose``). Range: the dose
limits of the brew detection options (``dose_config``), step fixed
(``DOSE_STEP``); a stored value outside the range is kept as it is.

Pour-over profiles (1.1.0b2, decision 0062): a recipe's ``profile`` may be
a pour-over profile (``pourover_profiles``, own store) instead of a pump
profile; the recipe is then a pour-over recipe (``is_pour``), with the same
fields (bean, grind setting, dose) and the same paths (choose, save, save
as new, rename, delete, discard, "modified"). The brew profile is the
pour-over profile while ``pour_profile_id`` is set (chosen through the
profile select or a recipe for one), else the active pump profile; choosing
a pour-over profile or a recipe for one leaves machine, pump, auto-stop,
global ratio and target time alone. A pour-over recipe stores ``ratio`` and
``temperature`` only as an override of the profile's standard (``ratio``
None / ``temperature`` absent: the profile's own); ``set_param`` sets them
live for the chosen recipe (like an own pump parameter), a profile change
drops what was set by hand (D93). Stores of 1.1.0b1 are migrated on load
(``_migrate_v1``).

References are stable ids: the bean's id, the pump profile's id (built-in
ids, imported profiles' library ids). A bean or profile a recipe names
cannot be deleted (the services and the options flow refuse it and name
the recipes).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_now

from .brews import brew_flow_pair, recipe_of, usage_from_brews
from .const import (
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_GRIND_MAX,
    CONF_GRIND_MIN,
    CONF_GRIND_STEP,
    DEFAULT_GRIND_MAX,
    DEFAULT_GRIND_MIN,
    DEFAULT_GRIND_STEP,
    DEFAULT_OPTIONS,
    DOSE_STEP,
    GRIND_DECIMALS,
    RECIPES_STORAGE_KEY,
    RECIPES_STORAGE_VERSION,
)
from .throttle_model import PAIR_FLOW_MAX, POWER_MAX
from .pourover_profiles import (
    BUILTIN_IDS,
    METHOD_ESPRESSO,
    METHOD_POUROVER,
    POUR_VALUE_KEYS,
    PourProfileError,
    profile_from_v1_recipe,
    run_config,
    validate_value,
)
from .profiles import (
    OWN_PARAM_RE,
    PARAM_TARGET_TIME,
    PARAMS,
    LibraryError,
    Profile,
    label_key,
    own_param_setting_range,
    own_param_values,
)

if TYPE_CHECKING:
    from .autostop import AutoStop

_LOGGER = logging.getLogger(__name__)

RECIPE_NONE = "none"  # select option: no recipe (shown as "—")

RECIPE_ID = "id"
RECIPE_NAME = "name"
RECIPE_BEAN = "bean"
RECIPE_PROFILE = "profile"
RECIPE_RATIO = "ratio"
RECIPE_PARAMS = "params"
RECIPE_GRIND = "grind"  # 1.0.0b5, only when set
RECIPE_DOSE = "dose"  # 1.0.0b8, only when set
# 1.3.0 (decision 0081): "heat for steam after brew" (an espresso recipe
# only; stored only when on, absent = off, so no migration).
RECIPE_STEAM = "steam_after_brew"
# 1.1.0b2 (decision 0062): a recipe whose ``profile`` is a pour-over profile
# stores ratio / temperature only as an override of the profile's standard
# (key absent: the profile's own value). The ratio override has a key of its
# own (D110): ``ratio`` stays the espresso target ratio, which older
# versions fill in and read, so a pour-over ratio can never be taken for it.
RECIPE_TEMPERATURE = "temperature"
RECIPE_POUR_RATIO = "pour_ratio"
# The recipe key that holds the override of a pour-over value.
POUR_RECIPE_KEYS = {"ratio": RECIPE_POUR_RATIO, "temperature": RECIPE_TEMPERATURE}
# Appended to the name of a pour-over profile in the profile select when a
# pump profile already has that name (a store from before names were
# unique across both kinds).
POUR_OPTION_SUFFIX = "pour-over"
# Appended to the name of a converted 1.1.0b1 recipe when its profile name
# is taken.
POUR_PROFILE_WORD = "profile"

# Fields a recipe can differ in from the current settings (the select's
# ``modified_fields``): these plus the parameter keys.
FIELD_BEAN = "bean"
FIELD_PROFILE = "profile"
FIELD_RATIO = "ratio"
# An espresso recipe is chosen but a pour-over profile is the brew profile
# (D116): the global target ratio differs from the recipe's. Not "ratio",
# which then means the pour-over ratio row of the tile.
FIELD_TARGET_RATIO = "target_ratio"
FIELD_GRIND = "grind"
FIELD_DOSE = "dose"
FIELD_STEAM = "steam_after_brew"

NAME_MAX = 60  # also in the error texts (strings/translations)
RATIO_MAX = 20.0  # what the target ratio number allows
RESERVED_NAMES = frozenset(
    {RECIPE_NONE, "—", "-", "keine", "kein", "unknown", "unavailable"}
)

ERR_NAME_EMPTY = "recipe_name_empty"
ERR_NAME_TOO_LONG = "recipe_name_too_long"
ERR_NAME_RESERVED = "recipe_name_reserved"
ERR_NAME_TAKEN = "recipe_name_taken"
ERR_UNKNOWN = "recipe_unknown"
ERR_NONE_CHOSEN = "recipe_none_chosen"
ERR_NO_PROFILE = "recipe_no_profile"
# set_param (1.0.2b2).
ERR_PARAM_NO_RECIPE = "recipe_param_no_recipe"
ERR_PARAM_PROFILE = "recipe_param_profile"
ERR_PARAM_UNKNOWN = "recipe_param_unknown"
ERR_PARAM_VALUE = "recipe_param_value"
ERR_PARAM_RANGE = "recipe_param_range"
# Pour-over profiles (1.1.0b2): the step of ratio / temperature.
ERR_PARAM_STEP = "recipe_param_step"
ERR_PROFILE_UNKNOWN = "recipe_profile_unknown"
# set_steam (1.3.0).
ERR_STEAM_NO_SWITCH = "recipe_steam_no_switch"
ERR_STEAM_NO_RECIPE = "recipe_steam_no_recipe"

# Options flow errors for the grind range (1.0.0b5).
ERR_GRIND_RANGE = "grind_range"  # min >= max
ERR_GRIND_STEP = "grind_step"  # step <= 0
ERR_GRIND_STEP_RANGE = "grind_step_range"  # step does not divide max - min
ERR_GRIND_DECIMALS = "grind_decimals"  # more than GRIND_DECIMALS decimals


class RecipeError(ValueError):
    """A recipe operation failed; ``key`` is the translation key."""

    def __init__(self, key: str, **placeholders: str) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


# ------------------------------------------------------------ pure helpers


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _round(value: float) -> float:
    return round(float(value), 2)


def round_grind(value: float) -> float:
    """A grind setting as stored (GRIND_DECIMALS decimals)."""
    return round(float(value), GRIND_DECIMALS)


def decimals_of(value: float) -> int:
    """How many decimals ``value`` has (at most GRIND_DECIMALS)."""
    text = f"{round_grind(value):.{GRIND_DECIMALS}f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


def grind_error(minimum: Any, maximum: Any, step: Any) -> str | None:
    """Why min/max/step cannot be the grind range (error key), or None:
    min < max, step > 0, at most GRIND_DECIMALS decimals, and the step
    fits the range a whole number of times (the steps from min reach max)."""
    lo, hi, st = _number(minimum), _number(maximum), _number(step)
    if lo is None or hi is None or lo >= hi:
        return ERR_GRIND_RANGE
    if st is None or st <= 0:
        return ERR_GRIND_STEP
    if any(round_grind(v) != v for v in (lo, hi, st)) or round_grind(st) <= 0:
        return ERR_GRIND_DECIMALS
    count = (hi - lo) / st
    if st > hi - lo or abs(count - round(count)) > 1e-6:
        return ERR_GRIND_STEP_RANGE
    return None


def grind_config(options: Mapping[str, Any]) -> tuple[float, float, float]:
    """The grind range (min, max, step) from the options; the defaults
    (0-100, step 1) when none is set or the stored one is unusable."""
    values = (
        options.get(CONF_GRIND_MIN, DEFAULT_GRIND_MIN),
        options.get(CONF_GRIND_MAX, DEFAULT_GRIND_MAX),
        options.get(CONF_GRIND_STEP, DEFAULT_GRIND_STEP),
    )
    if grind_error(*values) is not None:
        return DEFAULT_GRIND_MIN, DEFAULT_GRIND_MAX, DEFAULT_GRIND_STEP
    return float(values[0]), float(values[1]), float(values[2])


def round_dose(value: float) -> float:
    """A dose as stored (two decimals)."""
    return round(float(value), 2)


def dose_config(options: Mapping[str, Any]) -> tuple[float, float, float]:
    """The dose range (min, max, step) of the "Dose" number (1.0.0b8):
    the brew detection's dose limits (their defaults when unset or
    unusable), step DOSE_STEP."""
    lo = _number(options.get(CONF_DOSE_MIN, DEFAULT_OPTIONS[CONF_DOSE_MIN]))
    hi = _number(options.get(CONF_DOSE_MAX, DEFAULT_OPTIONS[CONF_DOSE_MAX]))
    if lo is None or hi is None or lo >= hi:
        lo, hi = DEFAULT_OPTIONS[CONF_DOSE_MIN], DEFAULT_OPTIONS[CONF_DOSE_MAX]
    return float(lo), float(hi), DOSE_STEP


def parse_recipe(raw: Any) -> dict[str, Any] | None:
    """A stored recipe, validated (None: unusable, skipped). Unknown
    parameter keys are dropped."""
    if not isinstance(raw, Mapping):
        return None
    rid = raw.get(RECIPE_ID)
    name = raw.get(RECIPE_NAME)
    profile = raw.get(RECIPE_PROFILE)
    ratio = _number(raw.get(RECIPE_RATIO))
    if not (isinstance(rid, str) and rid and isinstance(name, str) and name.strip()):
        return None
    # 1.1.0b2: no recipe method any more; a 1.1.0b1 pour-over recipe is
    # converted before it gets here (``RecipeManager.async_load``), another
    # method this version does not know is skipped.
    if raw.get("method") not in (None, METHOD_ESPRESSO):
        return None
    if not (isinstance(profile, str) and profile.strip()):
        return None
    if raw.get(RECIPE_RATIO) is not None and (ratio is None or not 0 <= ratio <= RATIO_MAX):
        return None  # a ratio, but not a usable one (null: none, 1.0.0b3)
    bean = raw.get(RECIPE_BEAN)
    params: dict[str, float] = {}
    stored = raw.get(RECIPE_PARAMS)
    if isinstance(stored, Mapping):
        for key, value in stored.items():
            value = _number(value)
            if is_param_key(key) and value is not None:
                params[key] = _round(value)
    recipe = {
        RECIPE_ID: rid,
        RECIPE_NAME: name.strip()[:NAME_MAX],
        RECIPE_BEAN: bean if isinstance(bean, str) and bean else None,
        RECIPE_PROFILE: profile.strip(),
        RECIPE_RATIO: _round(ratio) if ratio is not None else None,
        RECIPE_PARAMS: params,
    }
    # 1.0.0b5: an unusable grind setting is dropped, the recipe stays.
    grind = _number(raw.get(RECIPE_GRIND))
    if grind is not None:
        recipe[RECIPE_GRIND] = round_grind(grind)
    # 1.0.0b8: likewise the dose (only a positive one).
    dose = _number(raw.get(RECIPE_DOSE))
    if dose is not None and dose > 0:
        recipe[RECIPE_DOSE] = round_dose(dose)
    # 1.1.0b2: a pour-over recipe's ratio / temperature overrides (only a
    # usable one: in range and on the step; else "no override", D110).
    for key, stored_key in POUR_RECIPE_KEYS.items():
        value = _number(raw.get(stored_key))
        if value is not None:
            try:
                recipe[stored_key] = validate_value(key, value)
            except PourProfileError:
                pass
    # 1.3.0: only a real ``true`` counts; anything else (absent, false, junk)
    # is off. (A pour-over recipe never gets it written; it is ignored there.)
    if raw.get(RECIPE_STEAM) is True:
        recipe[RECIPE_STEAM] = True
    return recipe


def parse_recipes(data: Any) -> tuple[list[dict[str, Any]], str | None]:
    """The stored recipes (invalid and duplicate ones skipped) and the
    chosen one's id (None: none, or it is gone)."""
    if not isinstance(data, Mapping):
        return [], None
    recipes: list[dict[str, Any]] = []
    ids: set[str] = set()
    names: set[str] = set()
    for raw in data.get("recipes") or []:
        recipe = parse_recipe(raw)
        if recipe is None:
            continue
        key = recipe[RECIPE_NAME].casefold()
        if recipe[RECIPE_ID] in ids or key in names:
            continue
        ids.add(recipe[RECIPE_ID])
        names.add(key)
        recipes.append(recipe)
    active = data.get("active")
    if not isinstance(active, str) or active not in ids:
        active = None
    return recipes, active


def find_recipe(
    recipes: list[dict[str, Any]], ref: str | None
) -> dict[str, Any] | None:
    """The recipe with id ``ref``, else the one called ``ref``
    (case-insensitive)."""
    if not ref:
        return None
    found = next((r for r in recipes if r[RECIPE_ID] == ref), None)
    if found is not None:
        return found
    key = ref.strip().casefold()
    return next((r for r in recipes if r[RECIPE_NAME].casefold() == key), None)


def name_error(
    recipes: list[dict[str, Any]], name: str | None, own_id: str | None = None
) -> str | None:
    """Why ``name`` cannot be a recipe name (error key), or None: empty,
    longer than NAME_MAX, reserved (the select's "none" option and how it
    shows, "unknown"/"unavailable"), or taken (case-insensitive)."""
    name = (name or "").strip()
    if not name:
        return ERR_NAME_EMPTY
    if len(name) > NAME_MAX:
        return ERR_NAME_TOO_LONG
    if name.casefold() in RESERVED_NAMES:
        return ERR_NAME_RESERVED
    taken = any(
        r[RECIPE_NAME].casefold() == name.casefold() and r[RECIPE_ID] != own_id
        for r in recipes
    )
    return ERR_NAME_TAKEN if taken else None


def make_recipe(
    recipe_id: str,
    name: str,
    bean: str | None,
    profile: str,
    ratio: float | None,
    params: Mapping[str, float],
    grind: float | None = None,
    dose: float | None = None,
    temperature: float | None = None,
    pour_ratio: float | None = None,
    steam: bool = False,
) -> dict[str, Any]:
    """A recipe as stored (``ratio`` None: a profile that ends the shot by
    itself, 1.0.0b3, or a pour-over profile, 1.1.0b2; ``grind`` None: no
    grind setting, 1.0.0b5; ``dose`` None: no dose, 1.0.0b8; ``temperature``
    / ``pour_ratio`` None: the pour-over profile's own, 1.1.0b2; ``steam``
    1.3.0: stored only when on)."""
    recipe = {
        RECIPE_ID: recipe_id,
        RECIPE_NAME: name.strip(),
        RECIPE_BEAN: bean or None,
        RECIPE_PROFILE: profile,
        RECIPE_RATIO: _round(ratio) if ratio is not None else None,
        RECIPE_PARAMS: {k: _round(v) for k, v in params.items() if is_param_key(k)},
    }
    if grind is not None:
        recipe[RECIPE_GRIND] = round_grind(grind)
    if dose is not None:
        recipe[RECIPE_DOSE] = round_dose(dose)
    if temperature is not None:
        recipe[RECIPE_TEMPERATURE] = round(float(temperature), 2)
    if pour_ratio is not None:
        recipe[RECIPE_POUR_RATIO] = round(float(pour_ratio), 2)
    if steam:
        recipe[RECIPE_STEAM] = True
    return recipe


def is_param_key(key: Any) -> bool:
    """A key a recipe can store a value under: a global setting
    (``PARAMS``) or an own profile's parameter (1.0.0)."""
    return isinstance(key, str) and (key in PARAMS or bool(OWN_PARAM_RE.match(key)))


def modified_fields(
    recipe: Mapping[str, Any],
    current: Mapping[str, Any],
    keys: tuple[str, ...] | None = None,
    ratio: bool = True,
) -> list[str]:
    """The fields in which the current settings (``current``: bean,
    profile, ratio, params as ``RecipeManager.current`` gives them) differ
    from ``recipe``: "bean", "profile", "ratio" and the keys of the
    recipe's parameters whose setting has another value now. Values are
    compared at two decimals (as stored). ``keys``: the parameters the
    recipe's profile has (others are orphans, ignored); None: all.
    ``ratio`` False: the ratio is not compared (1.0.0b3: a profile that
    ends the shot by itself); it is never compared when either has none."""
    fields: list[str] = []
    # A recipe without a bean leaves the bean alone: any bean is fine.
    if recipe.get(RECIPE_BEAN) and recipe.get(RECIPE_BEAN) != current.get(RECIPE_BEAN):
        fields.append(FIELD_BEAN)
    if recipe.get(RECIPE_PROFILE) != current.get(RECIPE_PROFILE):
        fields.append(FIELD_PROFILE)
    have = _number(current.get(RECIPE_RATIO))
    if (
        ratio
        and have is not None
        and recipe.get(RECIPE_RATIO) is not None
        and _round(have) != recipe.get(RECIPE_RATIO)
    ):
        fields.append(FIELD_RATIO)
    # 1.0.0b6: a recipe without a grind setting means "not set": any
    # grind setting differs from it.
    want = _number(recipe.get(RECIPE_GRIND))
    have = _number(current.get(RECIPE_GRIND))
    if want is None or have is None:
        differs = (want is None) != (have is None)
    else:
        differs = round_grind(have) != round_grind(want)
    if differs:
        fields.append(FIELD_GRIND)
    # 1.0.0b8: the dose likewise (a recipe without one: "not set").
    want = _number(recipe.get(RECIPE_DOSE))
    have = _number(current.get(RECIPE_DOSE))
    if want is None or have is None:
        differs = (want is None) != (have is None)
    else:
        differs = round_dose(have) != round_dose(want)
    if differs:
        fields.append(FIELD_DOSE)
    now = current.get("values") or {}
    for key, value in (recipe.get(RECIPE_PARAMS) or {}).items():
        if keys is not None and key not in keys:
            continue
        have = _number(now.get(key))
        if have is None or _round(have) != _round(value):
            fields.append(key)
    return fields


def recipes_using(
    recipes: list[dict[str, Any]], field: str, ref: str
) -> list[str]:
    """Names of the recipes whose ``field`` (bean or profile) is ``ref``."""
    key = ref.casefold()
    return [
        r[RECIPE_NAME]
        for r in recipes
        if isinstance(r.get(field), str) and r[field].casefold() == key
    ]


def bean_suffix(recipe_name: str, bean_name: str) -> str | None:
    """What follows the bean's name in a recipe name that starts with it and
    a space (any case), else None. The suffix begins with that space."""
    key = bean_name.casefold()
    for i, char in enumerate(recipe_name):
        if char == " " and recipe_name[:i].casefold() == key:
            return recipe_name[i:]
    return None


def _same(a: Any, b: Any) -> bool:
    """Two profile references are the same id (case-insensitive)."""
    return isinstance(a, str) and isinstance(b, str) and a.casefold() == b.casefold()


def _param_error(err: PourProfileError, key: str) -> tuple[str, dict[str, str]]:
    """A pour-over value error as the ``set_param`` error keys (the same
    ones the espresso values use, plus the step)."""
    ph = {k: v for k, v in err.placeholders.items() if k != "field"}
    mapped = {
        "pour_profile_number": ERR_PARAM_VALUE,
        "pour_profile_range": ERR_PARAM_RANGE,
        "pour_profile_step": ERR_PARAM_STEP,
    }[err.key]
    return mapped, {"param": key, **ph}


def _own_of(recipe: Mapping[str, Any]) -> dict[str, float]:
    """A recipe's values for own profile parameters (not global settings)."""
    return {
        k: v for k, v in (recipe.get(RECIPE_PARAMS) or {}).items() if k not in PARAMS
    }


# ------------------------------------------------------------------ manager


# 1.4.0b3 (decision 0086): the steady pair of a recipe comes from its stored
# brews (``pairs``, each with the id of the brew it came from); the pairs of
# older versions are legacy values (``legacy_pairs``). Minor version 2.
RECIPES_STORAGE_MINOR_VERSION = 2


class _RecipeStore(Store[dict[str, Any]]):
    """The recipe store with its migration (minor version 2: ``pairs`` of
    older versions become ``legacy_pairs``, none at the upper limit)."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> dict[str, Any]:
        if old_major_version != 1:
            raise NotImplementedError
        data = dict(old_data or {})
        if old_minor_version < 2:
            # A store that is migrated again (rolled back to an older version
            # and forward again) already has ``legacy_pairs`` and pairs of the
            # new shape (with a ``brew`` id): those stay as they are; only a
            # pair of the old shape (no ``brew`` key) becomes a legacy value.
            old = data.pop("pairs", None)
            current = data.get("legacy_pairs")
            legacy: dict[str, Any] = {}
            if isinstance(current, Mapping):
                legacy.update(current)
            kept: dict[str, Any] = {}
            if isinstance(old, Mapping):
                for rid, pair in old.items():
                    if isinstance(pair, Mapping) and "brew" in pair:
                        kept[rid] = pair
                    else:
                        legacy[rid] = pair
            data["legacy_pairs"] = {
                rid: pair
                for rid, pair in legacy.items()
                if not (
                    isinstance(pair, Mapping)
                    and (power := _number(pair.get("power"))) is not None
                    and power >= POWER_MAX
                )  # a pair at the upper limit is no base
            }
            if kept:
                data["pairs"] = kept
        return data


def _valid_pair(pair: Any) -> dict[str, float] | None:
    """A stored pair ({power, flow}) when usable as a pair to keep, else None."""
    if not isinstance(pair, Mapping):
        return None
    power, flow = _number(pair.get("power")), _number(pair.get("flow"))
    if power is None or flow is None:
        return None
    if not (0 < power < POWER_MAX) or not 0 < flow <= PAIR_FLOW_MAX:
        return None
    return {"power": power, "flow": flow}


def chosen_recipe_pair(autostop: Any) -> tuple[str | None, tuple[float, float] | None]:
    """The chosen espresso recipe's id and its last steady pair (1.1.3b7), for
    the start of a shot: (None, None) without a chosen espresso recipe. Any
    error gives (None, None): the shot starts without a pair, never fails on
    the recipe lookup."""
    try:
        recipes = getattr(autostop, "recipes", None)
        recipe = getattr(recipes, "active_espresso", None) if recipes is not None else None
        rid = recipe.get(RECIPE_ID) if isinstance(recipe, dict) else None
        if not isinstance(rid, str) or not rid:
            return None, None
        return rid, recipes.pair_for(rid)
    except Exception:
        _LOGGER.exception("chosen recipe lookup for the steady pair failed: no pair")
        return None, None


class RecipeManager:
    """The recipes of one scale, the chosen one, and applying it."""

    def __init__(self, hass: HomeAssistant, autostop: AutoStop, entry_id: str) -> None:
        self.hass = hass
        self.autostop = autostop
        self.recipes: list[dict[str, Any]] = []
        self.active_id: str | None = None
        self._migrated = False
        # The chosen recipe's values for its own profile's parameters
        # (1.0.0): over the definition's while it stays chosen.
        self.overrides: dict[str, float] = {}
        # The pour-over profile that is the brew profile (1.1.0b2, decision
        # 0062; None: the active pump profile is). Set by choosing a
        # pour-over profile or a recipe for one, left by choosing a pump
        # profile or an espresso recipe.
        self.pour_profile_id: str | None = None
        # The chosen recipe's ratio / temperature set by hand while a
        # pour-over profile is the brew profile (like ``overrides``: over
        # the recipe's value while it stays chosen, shown as modified;
        # dropped when the profile changes, decision D93).
        self.pour_overrides: dict[str, float] = {}
        # (ratio, temperature) of every pour-over profile at the last
        # change: an override of a value whose standard changed is dropped.
        self._pour_standards: dict[str, tuple[float, float]] = {}
        # The current grind setting (1.0.0b5; None: not set).
        self.grind: float | None = None
        # The current dose (1.0.0b8; None: not set): the dose a brew gets
        # when none was weighed.
        self.dose: float | None = None
        # The current "heat for steam after brew" set by hand over the chosen
        # espresso recipe's value (1.3.0, decision 0081; None: the recipe's
        # own). Like ``overrides``: kept only while the recipe stays chosen,
        # shown as modified, taken by "save", dropped by choosing a recipe.
        self.steam_override: bool | None = None
        # The last steady pair (physical pump power %, scale flow g/s) per
        # recipe id (1.1.3b7, decision 0068): where a flow phase of a brew with
        # this recipe starts. Measured by the flow phases and the Target
        # time throttle, not part of the recipe (not exported). Since 1.4.0b3
        # (decision 0086) it comes from the newest stored brew of the recipe
        # that carries one (``brew``: its id), never from a run whose brew was
        # discarded or not stored; deleting that brew takes it back. The
        # pairs of older versions are legacy values that apply while no
        # stored brew gives a pair.
        self.pairs: dict[str, dict[str, Any]] = {}
        self.legacy_pairs: dict[str, dict[str, float]] = {}
        # Lifetime use counter per recipe id (1.2.0a6, decision 0079): ``uses``
        # (brews started with it, also modified; a continued brew counts once)
        # and ``last_used`` (ISO start of the latest). Seeded once from the
        # stored brews (``usage_seeded``); older versions ignore both keys.
        self.usage: dict[str, dict[str, Any]] = {}
        self._usage_seeded = False
        brews = getattr(getattr(autostop, "station", None), "brews", None)
        if brews is not None:
            brews.recipe_hooks = self
        self._store: Store[dict[str, Any]] = _RecipeStore(
            hass,
            RECIPES_STORAGE_VERSION,
            RECIPES_STORAGE_KEY.format(entry_id),
            minor_version=RECIPES_STORAGE_MINOR_VERSION,
        )
        self._dirty = False
        self._listeners: list[CALLBACK_TYPE] = []
        # While a recipe is applied step by step (bean, profile, ...): the
        # recipe select waits for the end (no "modified" in between).
        self.applying = False

    # ---------------------------------------------------------- storage

    async def async_load(self) -> None:
        """Load the recipes, the chosen one and the pour-over profile."""
        data = await self._store.async_load()
        data = self._migrate_v1(data)
        self.recipes, self.active_id = parse_recipes(data)
        self.overrides = {}
        self.pour_overrides = {}
        self.steam_override = None
        grind = _number(data.get(RECIPE_GRIND)) if isinstance(data, Mapping) else None
        self.grind = round_grind(grind) if grind is not None else None
        dose = _number(data.get(RECIPE_DOSE)) if isinstance(data, Mapping) else None
        self.dose = round_dose(dose) if dose is not None and dose > 0 else None
        self.pairs = {}
        self.legacy_pairs = {}
        known = {r.get(RECIPE_ID) for r in self.recipes}
        stored = data.get("pairs") if isinstance(data, Mapping) else None
        if isinstance(stored, Mapping):
            for rid, pair in stored.items():
                valid = _valid_pair(pair)
                brew_id = pair.get("brew") if isinstance(pair, Mapping) else None
                if isinstance(rid, str) and rid in known and valid and isinstance(brew_id, str):
                    self.pairs[rid] = {**valid, "brew": brew_id}
        stored = data.get("legacy_pairs") if isinstance(data, Mapping) else None
        if isinstance(stored, Mapping):
            for rid, pair in stored.items():
                valid = _valid_pair(pair)
                if isinstance(rid, str) and rid in known and valid:
                    self.legacy_pairs[rid] = valid
        self._load_usage(data)
        stored = data.get("overrides") if isinstance(data, Mapping) else None
        if self.active_id is not None and isinstance(stored, Mapping):
            for key, value in stored.items():
                value = _number(value)
                if isinstance(key, str) and OWN_PARAM_RE.match(key) and value is not None:
                    self.overrides[key] = _round(value)
        stored = data.get("steam_override") if isinstance(data, Mapping) else None
        if self.active_id is not None and isinstance(stored, bool):
            self.steam_override = stored
        pour_profile = data.get("pour_profile") if isinstance(data, Mapping) else None
        self.pour_profile_id = (
            pour_profile
            if isinstance(pour_profile, str) and self._pour_store.get_any_id(pour_profile)
            else None
        )
        stored = data.get("pour_overrides") if isinstance(data, Mapping) else None
        active = self.active
        if (
            self.pour_profile_id is not None
            and active is not None
            and self.is_pour(active)
            and isinstance(stored, Mapping)
        ):
            for key in POUR_VALUE_KEYS:
                try:
                    self.pour_overrides[key] = validate_value(key, stored[key])
                except (KeyError, PourProfileError):
                    continue  # absent or no longer valid: the recipe's value
        self._pour_standards = self._standards()
        self._pour_store.async_add_listener(self._pour_profiles_changed)
        if self._migrated:
            # Written once in the new format (the pour-over profiles
            # converted from recipes were saved by their own store).
            self._dirty = True
            self._store.async_delay_save(self._data_to_save, 1)

    def _load_usage(self, data: Any) -> None:
        """The stored use counters; once (no ``usage_seeded`` yet) the start
        value from the stored brews. The brews are loaded before the recipes,
        and an import from the DiFluid integration (``async_setup_entry``)
        wrote both stores before either is loaded."""
        self.usage = {}
        stored = data.get("usage") if isinstance(data, Mapping) else None
        self._usage_seeded = bool(isinstance(data, Mapping) and data.get("usage_seeded"))
        if self._usage_seeded:
            known = {r.get(RECIPE_ID) for r in self.recipes}
            for rid, item in (stored.items() if isinstance(stored, Mapping) else ()):
                if rid not in known or not isinstance(item, Mapping):
                    continue
                uses, last = item.get("uses"), item.get("last_used")
                if isinstance(uses, int) and not isinstance(uses, bool) and uses > 0:
                    self.usage[rid] = {
                        "uses": uses, "last_used": last if isinstance(last, str) else None,
                    }
            return
        brews = getattr(getattr(self.autostop, "station", None), "brews", None)
        seeded = usage_from_brews(brews.brews if brews is not None else [], self.recipes)
        self.usage = {rid: u for rid, u in seeded.items() if u["uses"] > 0}
        self._usage_seeded = True
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    def usage_of(self, recipe_id: str) -> dict[str, Any]:
        """``uses`` and ``last_used`` of a recipe (0 and None: never)."""
        item = self.usage.get(recipe_id)
        return {"uses": item["uses"], "last_used": item["last_used"]} if item else {
            "uses": 0, "last_used": None,
        }

    def _recipe_id_of(self, brew: dict[str, Any]) -> str | None:
        return recipe_of(
            brew,
            {r[RECIPE_ID] for r in self.recipes},
            {r[RECIPE_NAME]: r[RECIPE_ID] for r in self.recipes},
        )

    @callback
    def brew_added(self, brew: dict[str, Any]) -> None:
        """A new brew was stored (never a continued one): count it, and the
        steady pair it carries becomes the recipe's pair (decision 0086)."""
        rid = self._recipe_id_of(brew)
        if rid is None:
            return
        pair = brew_flow_pair(brew)
        if pair is not None:
            self.pairs[rid] = {"power": pair[0], "flow": pair[1], "brew": brew["id"]}
        item = self.usage.setdefault(rid, {"uses": 0, "last_used": None})
        item["uses"] += 1
        item["last_used"] = brew.get("start")
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    @callback
    def brew_replaced(self, brew: dict[str, Any]) -> None:
        """A stored brew was continued (same start, new record; no use
        counted): the pair follows the new record when this brew gives the
        recipe's pair; without a usable pair it is taken back as on delete;
        another brew becomes the giver when it is now the newest stored brew
        of the recipe with a pair (decision 0086)."""
        rid = self._recipe_id_of(brew)
        if rid is None:
            return
        current = self.pairs.get(rid)
        pair = brew_flow_pair(brew)
        if current is not None and current.get("brew") == brew.get("id"):
            if pair is not None:
                self.pairs[rid] = {"power": pair[0], "flow": pair[1], "brew": brew["id"]}
            else:
                self._pair_after_delete(rid, brew)
        elif pair is not None and not any(
            brew_flow_pair(other) is not None and self._recipe_id_of(other) == rid
            for other in self.autostop.station.brews.brews[
                self.autostop.station.brews.brews.index(brew) + 1:
            ]
        ):
            self.pairs[rid] = {"power": pair[0], "flow": pair[1], "brew": brew["id"]}
        else:
            return
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    @callback
    def brew_deleted(self, brew: dict[str, Any]) -> None:
        """A brew was deleted (already out of the history): if it gave the
        recipe's pair, the pair of the newest remaining stored brew of the
        recipe that carries one applies, else the recipe has none of a brew
        (its legacy value applies, decision 0086). One use less
        (not below 0). At 0 there is no last use; if the brew was the last
        use, it is the start of the latest brew that is still stored for the
        recipe, else it stays."""
        rid = self._recipe_id_of(brew)
        if rid is not None:
            self._pair_after_delete(rid, brew)
        item = self.usage.get(rid) if rid else None
        if item is None:
            if rid is not None:
                self._dirty = True
                self._store.async_delay_save(self._data_to_save, 1)
            return
        item["uses"] -= 1
        if item["uses"] <= 0:
            del self.usage[rid]
        elif item["last_used"] == brew.get("start"):
            brews = self.autostop.station.brews.brews
            remaining = usage_from_brews(brews, self.recipes)[rid]["last_used"]
            if remaining is not None:
                item["last_used"] = remaining
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    def _pair_after_delete(self, rid: str, brew: dict[str, Any]) -> None:
        """The deleted brew gave the recipe's pair: take it back (the next
        newest stored brew with a pair, else none). A pair of another brew,
        or of a brew only trimmed from the history, stays."""
        current = self.pairs.get(rid)
        if current is None or current.get("brew") != brew.get("id"):
            return
        del self.pairs[rid]
        for other in reversed(self.autostop.station.brews.brews):
            pair = brew_flow_pair(other)
            if pair is not None and self._recipe_id_of(other) == rid:
                self.pairs[rid] = {"power": pair[0], "flow": pair[1], "brew": other["id"]}
                return

    @property
    def _pour_store(self) -> Any:
        return self.autostop.pourover_profiles

    def _migrate_v1(self, data: Any) -> Any:
        """A recipe store written by 1.1.0b1 (decision 0062): the built-in
        pour-over recipes are profiles now (same ids), so ``active:
        builtin_*`` becomes "no recipe, that pour-over profile chosen"; an
        own pour-over recipe (``method: pourover``) becomes a pour-over
        profile of the same name (its targets as shares) plus a recipe for
        it (same id, name, bean, grind, dose), one that does not validate is
        dropped with a warning; ``pour_overrides`` of the built-in recipes
        are dropped (they need a recipe). Espresso recipes and stores of
        1.0.x are untouched (returned as they are)."""
        if not isinstance(data, Mapping):
            return data
        recipes = data.get("recipes")
        active = data.get("active")
        builtin_active = isinstance(active, str) and active in BUILTIN_IDS
        own_pour = [
            r for r in (recipes if isinstance(recipes, list) else [])
            if isinstance(r, Mapping) and r.get("method") == METHOD_POUROVER
        ]
        if not builtin_active and not own_pour:
            return data
        out = dict(data)
        if builtin_active:
            out["active"] = None
            out["pour_profile"] = active
            out["pour_overrides"] = {}
        kept: list[Any] = []
        for raw in recipes if isinstance(recipes, list) else []:
            if not (isinstance(raw, Mapping) and raw.get("method") == METHOD_POUROVER):
                kept.append(raw)
                continue
            converted = self._convert_v1(raw)
            if converted is None:
                _LOGGER.warning(
                    "Pour-over recipe %r of version 1.1.0b1 is no valid pour-over "
                    "profile and was dropped", raw.get("name"),
                )
                if out.get("active") == raw.get("id"):
                    out["active"] = None
                    out["pour_overrides"] = {}
                continue
            kept.append(converted)
            if out.get("active") == converted["id"]:
                out["pour_profile"] = converted["profile"]
        out["recipes"] = kept
        self._migrated = True
        return out

    def _convert_v1(self, raw: Mapping[str, Any]) -> dict[str, Any] | None:
        """A 1.1.0b1 pour-over recipe as a recipe for a new pour-over
        profile (None: it does not validate)."""
        fields = profile_from_v1_recipe(raw)
        name = raw.get("name")
        if fields is None or not isinstance(name, str) or not name.strip():
            return None
        store = self._pour_store
        base = name.strip()[:NAME_MAX]
        candidate, n = base, 1
        while True:
            try:
                store.check_name(candidate)
                break
            except PourProfileError:
                n += 1
                word = f" ({POUR_PROFILE_WORD})" if n == 2 else f" ({POUR_PROFILE_WORD} {n - 1})"
                candidate = f"{base[: NAME_MAX - len(word)].rstrip()}{word}"
        profile, _ = store.save({"name": candidate, **fields})
        recipe: dict[str, Any] = {
            RECIPE_ID: raw.get(RECIPE_ID),
            RECIPE_NAME: name,
            RECIPE_BEAN: raw.get(RECIPE_BEAN),
            RECIPE_PROFILE: profile["id"],
            RECIPE_RATIO: None,
            RECIPE_PARAMS: {},
        }
        grind = _number(raw.get(RECIPE_GRIND))
        if grind is not None:
            recipe[RECIPE_GRIND] = round_grind(grind)
        dose = _number(raw.get(RECIPE_DOSE))
        if dose is not None and dose > 0:
            recipe[RECIPE_DOSE] = round_dose(dose)
        return recipe

    def _data_to_save(self) -> dict[str, Any]:
        self._dirty = False
        return {
            "recipes": self.recipes,
            "active": self.active_id,
            "overrides": dict(self.overrides),
            "pairs": {k: dict(v) for k, v in self.pairs.items()},
            "legacy_pairs": {k: dict(v) for k, v in self.legacy_pairs.items()},
            "usage": {k: dict(v) for k, v in self.usage.items()},
            "usage_seeded": self._usage_seeded,
            "pour_overrides": dict(self.pour_overrides),
            **({"steam_override": self.steam_override} if self.steam_override is not None else {}),
            "pour_profile": self.pour_profile_id,
            RECIPE_GRIND: self.grind,
            RECIPE_DOSE: self.dose,
        }

    def pair_for(self, recipe_id: str | None) -> tuple[float, float] | None:
        """The last steady pair (physical power %, flow g/s) of a recipe: the
        one of its newest stored brew that has one, else its legacy value."""
        pair = None
        if recipe_id:
            pair = self.pairs.get(recipe_id) or self.legacy_pairs.get(recipe_id)
        return (pair["power"], pair["flow"]) if pair else None

    @callback
    def _changed(self) -> None:
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)
        self._notify()
        # The target shot time number's ``effective`` depends on whether a
        # recipe is chosen.
        self.autostop.throttle.notify()

    async def async_flush(self) -> None:
        """Write a pending delayed save now (unload)."""
        if self._dirty:
            await self._store.async_save(self._data_to_save())

    async def async_remove(self) -> None:
        """Delete the storage file (config entry removed)."""
        await self._store.async_remove()

    # ------------------------------------------------------------ state

    @property
    def all(self) -> list[dict[str, Any]]:
        """Every recipe (espresso and pour-over ones alike, 1.1.0b2)."""
        return self.recipes

    @property
    def active(self) -> dict[str, Any] | None:
        """The chosen recipe (None: none)."""
        return find_recipe(self.all, self.active_id) if self.active_id else None

    def is_pour(self, recipe: Mapping[str, Any] | None) -> bool:
        """The recipe's profile is a pour-over profile (a pump profile of
        the same id wins, decision D24)."""
        pid = recipe.get(RECIPE_PROFILE) if recipe is not None else None
        return (
            isinstance(pid, str)
            and self._pour_store.get_any_id(pid) is not None
            and self.autostop.throttle.profiles.library.get(pid) is None
        )

    def method_of(self, recipe: Mapping[str, Any] | None) -> str | None:
        """``espresso`` or ``pourover`` for a recipe, None for none."""
        if recipe is None:
            return None
        return METHOD_POUROVER if self.is_pour(recipe) else METHOD_ESPRESSO

    @property
    def active_espresso(self) -> dict[str, Any] | None:
        """The chosen recipe when it is an espresso recipe. Everything that
        reads "a recipe is chosen" as "bean, pump profile, ratio and target
        shot time come from a recipe" asks this one: a recipe for a
        pour-over profile leaves those alone (decision 0061)."""
        recipe = self.active
        return recipe if recipe is not None and not self.is_pour(recipe) else None

    def find(self, ref: str | None) -> dict[str, Any] | None:
        """A recipe by id or name."""
        return find_recipe(self.all, ref)

    # ------------------------------------------------- the brew profile

    @property
    def pour_profile(self) -> dict[str, Any] | None:
        """The pour-over profile that is the brew profile (None: the
        active pump profile is)."""
        if self.pour_profile_id is None:
            return None
        return self._pour_store.get_any_id(self.pour_profile_id)

    @property
    def method(self) -> str:
        """The brew method the chosen profile has: ``pourover`` or
        ``espresso``."""
        return METHOD_POUROVER if self.pour_profile is not None else METHOD_ESPRESSO

    @property
    def profile_id(self) -> str | None:
        """The id of the brew profile (a pour-over or a pump profile)."""
        profile = self.pour_profile
        if profile is not None:
            return profile["id"]
        try:
            return self.autostop.throttle.profiles.active.id
        except AttributeError:
            return None

    def profile_choices(self) -> list[tuple[str, str, str]]:
        """The profile select's options as (option, method, profile id):
        the pump profiles first (their labels, as before), then the pour-over
        profiles (built-in, then own) by name. A pour-over profile whose
        name a pump profile has already (a store from before names were
        unique across both kinds) gets " (pour-over)" appended."""
        library = self.autostop.throttle.profiles.library
        choices = [(p.label, METHOD_ESPRESSO, p.id) for p in library.profiles]
        taken = {label_key(option) for option, _, _ in choices}
        for profile in self._pour_store.all:
            option = profile["name"]
            n = 1
            while label_key(option) in taken:
                word = POUR_OPTION_SUFFIX if n == 1 else f"{POUR_OPTION_SUFFIX} {n}"
                option = f"{profile['name']} ({word})"
                n += 1
            taken.add(label_key(option))
            choices.append((option, METHOD_POUROVER, profile["id"]))
        return choices

    @property
    def profile_options(self) -> list[str]:
        """The profile select's options."""
        return [option for option, _, _ in self.profile_choices()]

    @property
    def profile_option(self) -> str:
        """The profile select's current option."""
        profile = self.pour_profile
        if profile is not None:
            return next(
                (o for o, m, i in self.profile_choices() if m == METHOD_POUROVER and i == profile["id"]),
                profile["name"],
            )
        return self.autostop.throttle.profiles.active.label

    def pour_option_id(self, option: str) -> str | None:
        """The pour-over profile a select option names (None: a pump
        profile's label or unknown)."""
        key = label_key(option)
        return next(
            (i for o, m, i in self.profile_choices() if m == METHOD_POUROVER and label_key(o) == key),
            None,
        )

    @callback
    def choose_pour_profile(self, ref: str) -> dict[str, Any]:
        """Make a pour-over profile (id or name) the brew profile. Machine,
        pump, auto-stop, the global ratio and the target time stay as they
        are. A chosen recipe stays chosen (it shows as modified when its
        profile is another); what was set by hand for the old profile
        (ratio, temperature) is dropped: the new profile brings its own
        standards (decision D93)."""
        profile = self._pour_store.get(ref)
        if profile is None:
            raise RecipeError(ERR_PROFILE_UNKNOWN, profile=str(ref))
        if profile["id"] != self.pour_profile_id:
            self.pour_overrides = {}
        self.pour_profile_id = profile["id"]
        self._changed()
        return profile

    @callback
    def leave_pour_profile(self) -> None:
        """A pump profile was chosen (or an espresso recipe): the pump
        profile is the brew profile again."""
        if self.pour_profile_id is None:
            return
        self.pour_profile_id = None
        self.pour_overrides = {}
        self._changed()

    def _standards(self) -> dict[str, tuple[float, float]]:
        return {p["id"]: (p["ratio"], p["temperature"]) for p in self._pour_store.all}

    @callback
    def _pour_profiles_changed(self) -> None:
        """A pour-over profile was saved, added or deleted (the editor): the
        brew profile falls back to the pump profile when it is gone; a value
        set by hand whose standard the profile changed is dropped (like an
        own pump profile's, ``profile_saved``)."""
        standards = self._standards()
        old = self._pour_standards
        self._pour_standards = standards
        if self.pour_profile_id is not None and self.pour_profile_id not in standards:
            self.pour_profile_id = None
            self.pour_overrides = {}
        elif self.pour_profile_id is not None and self.pour_overrides:
            before, after = old.get(self.pour_profile_id), standards[self.pour_profile_id]
            if before is not None:
                keep = {
                    k: v for k, v in self.pour_overrides.items()
                    if before[POUR_VALUE_KEYS.index(k)] == after[POUR_VALUE_KEYS.index(k)]
                }
                self.pour_overrides = keep
        self._changed()

    def pour_values(self) -> dict[str, float]:
        """The ratio and temperature the pour-over profile runs with: set
        by hand, else the chosen recipe's own value for this profile, else
        the profile's standard; {} while no pour-over profile is the brew
        profile."""
        profile = self.pour_profile
        if profile is None:
            return {}
        recipe = self.active
        mine = (
            recipe
            if recipe is not None and _same(recipe.get(RECIPE_PROFILE), profile["id"])
            else None
        )
        values: dict[str, float] = {}
        for key in POUR_VALUE_KEYS:
            base = mine.get(POUR_RECIPE_KEYS[key]) if mine is not None else None
            values[key] = self.pour_overrides.get(
                key, profile[key] if base is None else base
            )
        return values

    def pour_config(self, fallback_dose: float) -> dict[str, Any] | None:
        """The pour-over profile as the flow runs it (``pourover_profiles.
        run_config``): None while a pump profile is the brew profile. The
        reference dose is the dose number's (``fallback_dose`` when it is
        not set)."""
        profile = self.pour_profile
        if profile is None:
            return None
        recipe = self.active
        values = self.pour_values()
        mine = recipe if recipe is not None and self.is_pour(recipe) else None
        # Where the reference dose comes from (D115): the chosen recipe's
        # dose while the dose number still holds it, else the number as it
        # was set, else the middle of the dose range.
        if self.dose is None:
            source = "range"
        elif mine is not None and mine.get(RECIPE_DOSE) == self.dose:
            source = "recipe"
        else:
            source = "setting"
        return run_config(
            profile,
            self.dose if self.dose is not None else fallback_dose,
            values["ratio"],
            values["temperature"],
            # An espresso recipe chosen next to it is no recipe of this brew.
            mine["name"] if mine is not None else None,
            source,
        )

    def current(self) -> dict[str, Any]:
        """The current settings as a recipe would store them: bean id,
        brew profile id (a pump or a pour-over profile), the target ratio
        (one waiting for the running brew's end counts; stored also for a
        profile that ends the shot by itself, 1.0.0b3, but ignored for it;
        with a pour-over profile the ratio it runs with, and
        ``temperature``), ``params``: the active pump profile's parameters
        with their values (none for a pour-over profile), ``values``: all
        parameter values. The target shot time is the one the next shot gets
        (a bean's own, if it has one and no recipe with a target shot time
        is chosen)."""
        autostop = self.autostop
        throttle = autostop.throttle
        profile = throttle.profiles.active
        values = {
            **throttle.param_values(),
            PARAM_TARGET_TIME: throttle.effective_target_time(),
            **self.own_values(profile),
        }
        current: dict[str, Any] = {
            RECIPE_BEAN: autostop.bean_id,
            RECIPE_PROFILE: profile.id,
            RECIPE_RATIO: autostop.current_ratio,
            RECIPE_PARAMS: {k: values[k] for k in profile.x_params if k in values},
            RECIPE_GRIND: self.grind,
            RECIPE_DOSE: self.dose,
            "values": values,
        }
        pour = self.pour_values()
        if pour:
            current[RECIPE_PROFILE] = self.pour_profile_id
            current[RECIPE_RATIO] = pour["ratio"]
            current[RECIPE_TEMPERATURE] = pour["temperature"]
            current[RECIPE_PARAMS] = {}
        return current

    def own_values(self, profile: Profile) -> dict[str, float]:
        """An own profile's parameter values as it runs (1.0.0): the
        definition's, with the chosen recipe's over them when the recipe
        is for this profile ({} for built-ins)."""
        values = own_param_values(profile)
        recipe = self.active
        if values and recipe is not None and _same(recipe.get(RECIPE_PROFILE), profile.id):
            for key, value in self.overrides.items():
                if key in values:
                    values[key] = value
        return values

    def _profile_of(self, recipe: Mapping[str, Any]) -> Profile | None:
        return self.autostop.throttle.profiles.library.get(recipe.get(RECIPE_PROFILE))

    def modified_fields(self) -> list[str]:
        """Where the current settings differ from the chosen recipe ([]
        without one). Values for parameters its profile no longer has are
        ignored."""
        recipe = self.active
        if recipe is None:
            return []
        if self.is_pour(recipe):
            return self._pour_modified(recipe)
        profile = self._profile_of(recipe)
        keys = profile.x_params if profile is not None else ()
        current = self.current()
        # A pour-over profile chosen by hand next to an espresso recipe
        # (D116): the ratio compared is the global target ratio (what the
        # recipe sets), reported as ``target_ratio``, not the pour-over
        # ratio (the tile's own row, field ``ratio``).
        pour_chosen = self.pour_profile is not None
        if pour_chosen:
            current = {**current, RECIPE_RATIO: self.autostop.current_ratio}
        # 1.0.0b3: no ratio for a profile that ends the shot by itself (the
        # recipe's or the active one).
        ratio = not (
            self.autostop.profile_sets_target(recipe.get(RECIPE_PROFILE))
            or self.autostop.profile_sets_target(current[RECIPE_PROFILE])
        )
        fields = modified_fields(recipe, current, keys, ratio=ratio)
        # 1.3.0: "heat for steam after brew" set by hand differs from the
        # recipe's value (an override equal to it is never kept).
        # Without a steam switch in the options the setting is not offered:
        # a pending override is ignored (the recipe's value stays as it is).
        base = self.steam_recipe_value()
        if (
            base is not None
            and self.autostop.steam_entity is not None
            and self.steam_override not in (None, base)
        ):
            fields.append(FIELD_STEAM)
        if pour_chosen:
            fields = [FIELD_TARGET_RATIO if f == FIELD_RATIO else f for f in fields]
        # 1.0.2b2: a value set for an own parameter the recipe has no value
        # for (the profile got it after the recipe was saved) differs from
        # the definition's, which is what such a recipe runs with.
        if profile is not None and profile.own_params:
            stored = recipe.get(RECIPE_PARAMS) or {}
            definition = own_param_values(profile)
            now = current.get("values") or {}
            for param in profile.own_params:
                have = _number(now.get(param.key))
                if (
                    param.key not in stored and param.key in definition
                    and have is not None and _round(have) != _round(definition[param.key])
                ):
                    fields.append(param.key)
        return fields

    def _pour_modified(self, recipe: Mapping[str, Any]) -> list[str]:
        """Where the settings differ from the chosen recipe for a pour-over
        profile: bean, profile, grind setting and dose as for an espresso
        recipe (``modified_fields``), plus ratio / temperature (the recipe's
        own value, else the profile's standard) when the profile is the
        recipe's. A recipe has no profile parameters."""
        fields = modified_fields(recipe, self.current(), (), ratio=False)
        profile = self.pour_profile
        if profile is not None and _same(recipe.get(RECIPE_PROFILE), profile["id"]):
            running = self.pour_values()
            for key in POUR_VALUE_KEYS:
                base = recipe.get(POUR_RECIPE_KEYS[key])
                want = profile[key] if base is None else base
                if _round(running[key]) != _round(want):
                    fields.append(key)
        return fields

    @callback
    def fill_missing_ratios(self, ratio: float) -> None:
        """Recipes without a ratio (``null``, written by 1.0.0b3 for a
        profile that ends the shot by itself) get ``ratio`` (the target
        ratio at the start), so every stored recipe has a number again and
        older versions read it; saved when any changed."""
        # A pour-over recipe has no ratio of its own unless it overrides the
        # profile's (1.1.0b2): its ``None`` is meant.
        missing = [
            r for r in self.recipes if r[RECIPE_RATIO] is None and not self.is_pour(r)
        ]
        if not missing:
            return
        value = _round(min(RATIO_MAX, max(0.0, float(ratio))))
        self.recipes = [
            {**r, RECIPE_RATIO: value} if r in missing else r for r in self.recipes
        ]
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    @callback
    def set_grind(self, value: float | None) -> None:
        """Set the current grind setting (None: not set). Stored with
        GRIND_DECIMALS decimals; the range is the number's (HA checks it
        for the service), never applied here."""
        value = round_grind(value) if value is not None else None
        if value == self.grind:
            return
        self.grind = value
        self._changed()

    @callback
    def set_dose(self, value: float | None) -> None:
        """Set the current dose (1.0.0b8; None or <= 0: not set). The range
        is the number's (HA checks it for the service), never applied here."""
        value = round_dose(value) if value is not None and value > 0 else None
        if value == self.dose:
            return
        self.dose = value
        self._changed()

    def steam_recipe_value(self) -> bool | None:
        """The chosen espresso recipe's "heat for steam after brew" (absent
        = off); None without a chosen espresso recipe (none chosen, a
        pour-over recipe, or a pour-over profile as the brew profile)."""
        recipe = self.active
        if recipe is None or self.is_pour(recipe) or self.pour_profile is not None:
            return None
        return recipe.get(RECIPE_STEAM) is True

    def steam_value(self) -> bool | None:
        """The value a brew started now runs with: the one set by hand, else
        the recipe's; None where there is no such setting (see
        ``steam_recipe_value``)."""
        base = self.steam_recipe_value()
        if base is None:
            return None
        if self.steam_override is None or self.autostop.steam_entity is None:
            return base  # no steam switch set up: no override counts
        return self.steam_override

    @callback
    def set_steam(self, value: bool) -> bool:
        """Set "heat for steam after brew" for the chosen espresso recipe
        (1.3.0, decision 0081): the value the next brew runs with, shown as
        modified (``modified_fields``, field ``steam_after_brew``) when it
        differs from the recipe's until the recipe is saved (which takes it)
        or chosen again (which discards it). Needs a steam switch in the
        options (``recipe_steam_no_switch``) and a chosen espresso recipe
        (``recipe_steam_no_recipe``). Returns the value set."""
        if self.autostop.steam_entity is None:
            raise RecipeError(ERR_STEAM_NO_SWITCH)
        base = self.steam_recipe_value()
        if base is None:
            raise RecipeError(ERR_STEAM_NO_RECIPE)
        override = None if value == base else value
        if override != self.steam_override:
            self.steam_override = override
            self._changed()
        return value

    @callback
    def set_param(self, key: str, value: Any) -> float:
        """Set an own profile's parameter in the chosen recipe's override
        (1.0.2b2, decision 0060): the value the next brew runs with, shown
        as modified (``modified_fields``) when it differs from the recipe's
        until the recipe is saved (which takes it) or chosen again (which
        discards it). Only with a recipe chosen that is for the active
        profile, for a key of that profile's own parameters; the value is
        rounded to two decimals (as a recipe stores it) and must lie in
        the tile's setting range (``own_param_setting_range``; a run clamps
        to ``own_param_range``).
        Nothing else is applied, and a brew that runs keeps the values it
        started with. Returns the value set."""
        recipe = self.active
        if recipe is None:
            raise RecipeError(ERR_PARAM_NO_RECIPE)
        if self.pour_profile is not None or self.is_pour(recipe):
            return self._set_pour_value(recipe, key, value)
        profile = self.autostop.throttle.profiles.active
        if not _same(recipe.get(RECIPE_PROFILE), profile.id):
            raise RecipeError(ERR_PARAM_PROFILE, recipe=recipe[RECIPE_NAME])
        param = next((p for p in profile.own_params if p.key == key), None)
        if param is None or own_param_values(profile).get(key) is None:
            raise RecipeError(ERR_PARAM_UNKNOWN, param=str(key))
        number = _number(value)
        if number is None:
            raise RecipeError(ERR_PARAM_VALUE, param=key)
        number = _round(number) + 0.0  # "-0.004" rounds to -0.0: store 0.0
        low, high = own_param_setting_range(profile, param)
        if not low <= number <= high:
            raise RecipeError(ERR_PARAM_RANGE, param=key, min=f"{low:g}", max=f"{high:g}")
        if self.overrides.get(key) != number:
            self.overrides = {**self.overrides, key: number}
            self._changed()
        return number

    def _set_pour_value(self, recipe: Mapping[str, Any], key: str, value: Any) -> float:
        """``set_param`` while a pour-over profile is the brew profile
        (decision 0062, mechanics of 0060): the chosen recipe must be for
        that profile (``recipe_param_profile``), the key ``ratio`` (1:10 to
        1:20, step 0.5) or ``temperature`` (70 to 100 degC, step 1)."""
        profile = self.pour_profile
        if profile is None or not _same(recipe.get(RECIPE_PROFILE), profile["id"]):
            raise RecipeError(ERR_PARAM_PROFILE, recipe=recipe[RECIPE_NAME])
        if key not in POUR_VALUE_KEYS:
            raise RecipeError(ERR_PARAM_UNKNOWN, param=str(key))
        try:
            number = validate_value(key, value)
        except PourProfileError as err:
            code, placeholders = _param_error(err, key)
            raise RecipeError(code, **placeholders) from err
        if self.pour_overrides.get(key) != number:
            self.pour_overrides = {**self.pour_overrides, key: number}
            self._changed()
        return number

    def using_bean(self, bean_id: str) -> list[str]:
        """Names of the recipes with this bean."""
        return recipes_using(self.recipes, RECIPE_BEAN, bean_id)

    def using_profile(self, profile_id: str) -> list[str]:
        """Names of the recipes with this pump profile."""
        return recipes_using(self.recipes, RECIPE_PROFILE, profile_id)

    # ------------------------------------------------------------ edits

    @callback
    def select(self, ref: str | None) -> dict[str, Any] | None:
        """Choose a recipe (by id or name; None or "none": no recipe) and
        apply it: bean, then profile, then ratio and parameters. Choosing
        the chosen one again applies it again (discards changes by hand)."""
        # A target shot time set by hand with a recipe chosen (1.0.0b9,
        # ``target_time_live``) is discarded by choosing a recipe or none.
        self.autostop.throttle.target_time_live = None
        if ref is None or ref == RECIPE_NONE:
            if self.active_id is not None:
                self.active_id = None
                self.overrides = {}
                self.pour_overrides = {}
                self.steam_override = None
                self._changed()
            return None
        recipe = self.find(ref)
        if recipe is None:
            raise RecipeError(ERR_UNKNOWN, recipe=ref)
        # Chosen once it is applied; a failure in between leaves the choice
        # as it was (what was already set stays set).
        self.applying = True
        done = False
        try:
            if self.is_pour(recipe):
                self._apply_pour(recipe)
                own: dict[str, float] = {}
            else:
                own = self._apply(recipe)
            done = True
        finally:
            self.applying = False
            if not done:
                # What was applied before the failure stays set (the brew
                # profile may have changed kind): store and entities follow
                # it instead of keeping the old mode (D117).
                if self.pour_profile_id is None:
                    self.pour_overrides = {}
                self._changed()
        self.active_id = recipe[RECIPE_ID]
        self.overrides = own
        self.pour_overrides = {}
        self.steam_override = None
        self._changed()
        return recipe

    def _apply_pour(self, recipe: Mapping[str, Any]) -> None:
        """Apply a recipe for a pour-over profile (decisions 0061, 0062):
        its bean (the bean alone: not the bean's pump profile or ratio),
        the pour-over profile as the brew profile, its grind setting and
        its dose (a recipe without one clears them, as for espresso). Pump
        profile, target ratio, target shot time and standard power stay as
        they are; ratio and temperature are the recipe's own value or the
        profile's standard (``pour_values``)."""
        autostop = self.autostop
        bean_id = recipe.get(RECIPE_BEAN)
        if bean_id:
            if autostop.bean_by_id(bean_id) is None:
                _LOGGER.warning(
                    "%s: recipe %s: its bean is gone; the active bean stays",
                    autostop.station.address, recipe[RECIPE_NAME],
                )
            else:
                autostop.select_bean_only(bean_id)
        self.pour_profile_id = recipe[RECIPE_PROFILE]
        grind = recipe.get(RECIPE_GRIND)
        self.grind = round_grind(grind) if grind is not None else None
        dose = recipe.get(RECIPE_DOSE)
        self.dose = round_dose(dose) if dose is not None else None

    def _apply(self, recipe: Mapping[str, Any]) -> dict[str, float]:
        """Apply ``recipe``; returns its values for its own profile's
        parameters (the overrides, 1.0.0)."""
        autostop = self.autostop
        throttle = autostop.throttle
        # An espresso recipe: the pump profile is the brew profile again.
        self.pour_profile_id = None
        bean_id = recipe.get(RECIPE_BEAN)
        if bean_id:
            if autostop.bean_by_id(bean_id) is None:
                _LOGGER.warning(
                    "%s: recipe %s: its bean is gone; the active bean stays",
                    autostop.station.address, recipe[RECIPE_NAME],
                )
            else:
                autostop.select_bean(bean_id)
        profile = throttle.profiles.library.get(recipe[RECIPE_PROFILE])
        if profile is None:
            _LOGGER.warning(
                "%s: recipe %s: its pump profile is gone; the active profile "
                "stays", autostop.station.address, recipe[RECIPE_NAME],
            )
        else:
            # Set by the recipe, not chosen by hand: the bean memory is not
            # written (the recipe lies on top of it).
            try:
                throttle.select_profile(profile.id, chosen=False)
            except LibraryError:
                # 1.2.0a1: it needs the pressure sensor and none works: the
                # active profile stays (the run would not start it either).
                _LOGGER.warning(
                    "%s: recipe %s: its pump profile needs a pressure sensor; "
                    "the active profile stays", autostop.station.address,
                    recipe[RECIPE_NAME],
                )
        # No ratio for a profile that ends the shot by itself (1.0.0b3; one
        # stored before is ignored).
        # An unknown profile (e.g. deleted) still sets the stored ratio, as
        # in 1.0.1 (D105); a pour-over recipe holds ratio None (D110).
        if recipe[RECIPE_RATIO] is not None and not (
            profile is not None and autostop.profile_sets_target(profile.id)
        ):
            autostop.apply_recipe_ratio(recipe[RECIPE_RATIO])
        own: dict[str, float] = {}
        keys = profile.x_params if profile is not None else ()
        for key, value in (recipe.get(RECIPE_PARAMS) or {}).items():
            if key in PARAMS:
                throttle.set_param(key, value)
            elif key in keys:
                own[key] = value
            # else: a value for a parameter the profile no longer has
        # 1.0.0b5: the grind setting as stored (also outside the range);
        # 1.0.0b6: a recipe without one clears it (not set).
        grind = recipe.get(RECIPE_GRIND)
        self.grind = round_grind(grind) if grind is not None else None
        # 1.0.0b8: the dose likewise (a recipe without one clears it).
        dose = recipe.get(RECIPE_DOSE)
        self.dose = round_dose(dose) if dose is not None else None
        return own

    @callback
    def save(self, name: str | None = None) -> tuple[dict[str, Any], bool]:
        """Store the current settings: as the chosen recipe (``name``
        None: overwrite it) or as a new recipe called ``name``, which is
        then the chosen one. Returns (recipe, created)."""
        current = self.current()
        if not current[RECIPE_PROFILE]:
            raise RecipeError(ERR_NO_PROFILE)
        # A pour-over profile stores ratio and temperature only when they
        # differ from its standard (absent: the profile's own); its ratio
        # goes under ``pour_ratio``, ``ratio`` stays the espresso one (D110).
        ratio, temperature, pour_ratio = current[RECIPE_RATIO], None, None
        pour = self.pour_profile
        if pour is not None:
            running = self.pour_values()
            ratio = None
            if _round(running["ratio"]) != _round(pour["ratio"]):
                pour_ratio = running["ratio"]
            if _round(running["temperature"]) != _round(pour["temperature"]):
                temperature = running["temperature"]
        # 1.3.0: the steam value of an espresso recipe (never a pour-over one).
        steam = pour is None and bool(self.steam_value())
        if name is None:
            recipe = self.active
            if recipe is None:
                raise RecipeError(ERR_NONE_CHOSEN)
            new = make_recipe(
                recipe[RECIPE_ID], recipe[RECIPE_NAME], current[RECIPE_BEAN],
                current[RECIPE_PROFILE], ratio, current[RECIPE_PARAMS],
                current[RECIPE_GRIND], current[RECIPE_DOSE], temperature, pour_ratio,
                steam,
            )
            self.recipes = [new if r[RECIPE_ID] == new[RECIPE_ID] else r for r in self.recipes]
            self._keep_target_time(new)
            self.overrides = _own_of(new)
            self.pour_overrides = {}
            self.steam_override = None
            self._changed()
            return new, False
        name = name.strip()
        if error := name_error(self.all, name):
            raise RecipeError(error, name=name, max=str(NAME_MAX))
        new = make_recipe(
            ulid_now(), name, current[RECIPE_BEAN], current[RECIPE_PROFILE],
            ratio, current[RECIPE_PARAMS], current[RECIPE_GRIND],
            current[RECIPE_DOSE], temperature, pour_ratio, steam,
        )
        self.recipes = [*self.recipes, new]
        self.active_id = new[RECIPE_ID]
        self.overrides = _own_of(new)
        self.pour_overrides = {}
        self.steam_override = None
        self._keep_target_time(new)
        self._changed()
        return new, True

    def _keep_target_time(self, recipe: Mapping[str, Any]) -> None:
        """A saved recipe stores the target shot time the next shot gets
        (maybe a bean's own); chosen, its value applies through the global
        setting: set that to it, so saving does not change the next shot."""
        value = (recipe.get(RECIPE_PARAMS) or {}).get(PARAM_TARGET_TIME)
        throttle = self.autostop.throttle
        if value is not None and _round(throttle.target_time) != value:
            throttle.set_param(PARAM_TARGET_TIME, value)

    @callback
    def rename(self, ref: str, name: str) -> dict[str, Any]:
        """Give a recipe another name."""
        recipe = self.find(ref)
        if recipe is None:
            raise RecipeError(ERR_UNKNOWN, recipe=ref)
        name = (name or "").strip()
        if error := name_error(self.all, name, recipe[RECIPE_ID]):
            raise RecipeError(error, name=name, max=str(NAME_MAX))
        new = {**recipe, RECIPE_NAME: name}
        self.recipes = [new if r[RECIPE_ID] == new[RECIPE_ID] else r for r in self.recipes]
        self._changed()
        return new

    @callback
    def delete(self, ref: str) -> dict[str, Any]:
        """Delete a recipe; if it was the chosen one, none is chosen (the
        settings stay as they are)."""
        recipe = self.find(ref)
        if recipe is None:
            raise RecipeError(ERR_UNKNOWN, recipe=ref)
        self.recipes = [r for r in self.recipes if r[RECIPE_ID] != recipe[RECIPE_ID]]
        self._forget({recipe[RECIPE_ID]})
        self._changed()
        return recipe

    @callback
    def rename_for_bean(
        self, bean_id: str, old: str, new: str
    ) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
        """The bean ``bean_id`` is renamed from ``old`` to ``new``: its
        recipes whose name starts with ``old`` and a space start with ``new``
        instead. A recipe whose new name would be too long or taken keeps its
        name. Returns (renamed, skipped)."""
        renaming: dict[str, str] = {}
        for recipe in self.recipes:
            if recipe.get(RECIPE_BEAN) != bean_id:
                continue
            suffix = bean_suffix(recipe[RECIPE_NAME], old)
            if suffix is not None and new + suffix != recipe[RECIPE_NAME]:
                renaming[recipe[RECIPE_ID]] = new + suffix
        reasons: dict[str, str] = {}
        while True:
            # A skipped recipe keeps its name, which may block another one.
            kept = {
                r[RECIPE_NAME].casefold() for r in self.recipes
                if r[RECIPE_ID] not in renaming
            }
            failed = {
                rid: ERR_NAME_TOO_LONG if len(name) > NAME_MAX else ERR_NAME_TAKEN
                for rid, name in renaming.items()
                if len(name) > NAME_MAX or name.casefold() in kept
            }
            if not failed:
                break
            reasons.update(failed)
            for rid in failed:
                del renaming[rid]
        renamed: list[dict[str, str]] = []
        skipped: list[dict[str, str]] = []
        recipes: list[dict[str, Any]] = []
        for recipe in self.recipes:
            rid = recipe[RECIPE_ID]
            if rid in renaming:
                renamed.append({
                    "recipe_id": rid, "old_name": recipe[RECIPE_NAME],
                    "name": renaming[rid],
                })
                recipe = {**recipe, RECIPE_NAME: renaming[rid]}
            elif rid in reasons:
                skipped.append({
                    "recipe_id": rid, "name": recipe[RECIPE_NAME], "reason": reasons[rid],
                })
            recipes.append(recipe)
        if renamed:
            self.recipes = recipes
            self._changed()
        return renamed, skipped

    @callback
    def delete_for_bean(self, bean_id: str) -> list[dict[str, str]]:
        """Delete every recipe of the bean, like ``delete``, in one change."""
        gone = [r for r in self.recipes if r.get(RECIPE_BEAN) == bean_id]
        if not gone:
            return []
        ids = {r[RECIPE_ID] for r in gone}
        self.recipes = [r for r in self.recipes if r[RECIPE_ID] not in ids]
        self._forget(ids)
        self._changed()
        return [{"recipe_id": r[RECIPE_ID], "name": r[RECIPE_NAME]} for r in gone]

    def _forget(self, ids: set[str]) -> None:
        """What is kept about deleted recipes; a chosen one among them: none
        is chosen (the settings stay as they are)."""
        for rid in ids:
            self.pairs.pop(rid, None)
            self.legacy_pairs.pop(rid, None)
            self.usage.pop(rid, None)
        if self.active_id in ids:
            self.active_id = None
            self.overrides = {}
            self.pour_overrides = {}
            self.steam_override = None

    @callback
    def profile_saved(self, old: Profile, new: Profile) -> None:
        """An own profile got a new definition (the profile editor, 1.0.0):
        an override of the chosen recipe for a field whose definition value
        changed (or that is no parameter any more) is dropped: the new
        value runs, and the recipe shows as modified."""
        recipe = self.active
        if recipe is None or not self.overrides or not _same(recipe.get(RECIPE_PROFILE), new.id):
            return
        before = own_param_values(old)
        after = own_param_values(new)
        keep = {
            k: v for k, v in self.overrides.items()
            if k in after and k in before and _round(before[k]) == _round(after[k])
        }
        if keep != self.overrides:
            self.overrides = keep
            self._changed()

    # -------------------------------------------------------- listeners

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call ``listener`` when the recipes or the chosen one change."""
        self._listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove
