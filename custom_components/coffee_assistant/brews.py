"""Brew history: persistence, totals, bus event, change notifications."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.json import json_bytes
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from . import analysis as analysis_mod
from .brew_files import (
    SAFE_ID,
    BrewFiles,
    merge_curves,
    month_of,
    split_curves,
)
from .brew import (
    BrewConfig,
    BrewResult,
    brew_metrics,
    compute_ratio,
    correct_dose,
    evaluated_points,
    jump_index_b2,
    main_phase,
)
from .pressure import pressure_metrics
from .const import (
    CONF_DOSE_LOOKBACK,
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_MIN_DURATION,
    CONF_MIN_YIELD,
    CONF_STABILITY_SECONDS,
    CONF_STABILITY_TOLERANCE,
    CONF_TAIL_SECONDS,
    DEFAULT_OPTIONS,
    DOMAIN,
    EVENT_BREW_COMPLETED,
    HOT_BREWS,
    RATING_SCORES,
    SIGNAL_BREWS_UPDATED,
    SIGNAL_BREW_CHANGE,
    STORAGE_KEY,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from .pourover_profiles import METHOD_ESPRESSO, METHOD_POUROVER
from .throttle_model import keepable_pair

_LOGGER = logging.getLogger(__name__)

DOSE_AUTO = "auto"
# 1.0.0b8: no dose weighed, the dose set in the number "Dose" was taken
# (internal: a weighed dose found for the brew later replaces it; the card
# does not mark it).
DOSE_SET = "set"


def brew_config_from_options(options: dict[str, Any]) -> BrewConfig:
    """Build the tracker config from config entry options."""
    opts = {**DEFAULT_OPTIONS, **options}
    return BrewConfig(
        tail_seconds=float(opts[CONF_TAIL_SECONDS]),
        min_duration=float(opts[CONF_MIN_DURATION]),
        min_yield=float(opts[CONF_MIN_YIELD]),
        dose_min=float(opts[CONF_DOSE_MIN]),
        dose_max=float(opts[CONF_DOSE_MAX]),
        stability_tolerance=float(opts[CONF_STABILITY_TOLERANCE]),
        stability_seconds=float(opts[CONF_STABILITY_SECONDS]),
        dose_lookback_minutes=float(opts[CONF_DOSE_LOOKBACK]),
    )


def _duration(result: BrewResult, cut_at: float | None) -> float:
    """Brew time: to the auto-stop cut if it fired, else to the timer stop."""
    if cut_at is None:
        return result.duration
    return round(min(result.duration, cut_at), 1)


class BrewStore(Store[dict[str, Any]]):
    """Brew history store with version migration.

    1.1 -> 1.2 (0.5.0): brews get ``bean`` (None for older brews). Metrics
    are computed on load from the profile (see ``BrewHistory.async_load``),
    so they need no migration step.
    0.5.1: brews get ``switch_latency`` (measured machine switch latency of an
    auto-stop cut, s; null without a cut or without a value) and, for a cut
    whose measurement ended without a value, ``switch_latency_unknown:
    true``. Brews from before 0.5.1 lack both keys (= never measured) and
    are read with ``.get``, so no version step.
    0.6.0: brews with a matched pump relay start get ``relay_offset``,
    ``first_drop_shot``, ``shot_time`` and ``since_last_relay_off`` (see
    ``apply_relay``), and ``throttle`` (the pump throttle's record, see
    ``throttle.ThrottleControl.record``) unless it was off. Older brews lack
    the keys and are read with ``.get``: no version step.
    """

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> dict[str, Any]:
        if old_major_version != 1:
            raise NotImplementedError
        data = dict(old_data or {})
        if old_minor_version < 2:
            for brew in data.get("brews", []):
                if isinstance(brew, dict):
                    brew.setdefault("bean", None)
        return data


def apply_relay(brew: dict[str, Any], relay: dict[str, Any] | None) -> None:
    """Shot timing from the pump relay (0.6.0), in place.

    ``relay_offset``: s from relay on to profile t = 0 (scale timer start);
    ``first_drop_shot``: relay on -> first drop (the profile metric plus
    the offset); ``shot_time``: relay on -> end of the brew time (auto-stop
    cut, else timer stop); ``since_last_relay_off``: s since the stop
    switch last went off before this relay start (None: none seen). Only
    the relay is seen: flushes with the machine's button and steam are
    not in it. All None without a matched relay start.
    """
    offset = relay.get("relay_offset") if relay else None
    if offset is None:
        for key in ("relay_offset", "first_drop_shot", "shot_time", "since_last_relay_off"):
            brew.setdefault(key, None)
        return
    brew["relay_offset"] = round(float(offset), 2)
    drop = (brew.get("metrics") or {}).get("first_drop")
    brew["first_drop_shot"] = None if drop is None else round(drop + offset, 1)
    duration = brew.get("duration")
    brew["shot_time"] = None if duration is None else round(duration + offset, 1)
    brew["since_last_relay_off"] = relay.get("since_last_relay_off")


def apply_pressure(brew: dict[str, Any], pressure: dict[str, Any] | None) -> None:
    """The pressure fields of a brew (``pressure``: [[t, bar]], maybe
    ``pressure_lost``) in place, and ``peak_pressure`` / ``mean_pressure`` in
    its metrics (1.2.0a1). Nothing without a pressure field: a brew of a
    station without the sensor stays as it was. A brew with the field but no
    points has both metrics None."""
    if pressure is not None:
        brew["pressure"] = pressure["pressure"]
        if "pressure_lost" in pressure:
            brew["pressure_lost"] = pressure["pressure_lost"]
    if "pressure" not in brew:
        return
    metrics = dict(brew.get("metrics") or {})
    profile = evaluated_points(brew.get("profile") or [], brew.get("duration"))
    metrics.update(
        pressure_metrics(
            profile,
            brew["pressure"],
            main_phase(profile),
            brew.get("duration"),
        )
    )
    brew["metrics"] = metrics


def apply_jump(brew: dict[str, Any]) -> bool:
    """Yield and ratio from the curve as it counts (``evaluated_points``: up
    to a jump of the scale after the brew time, without pushes on the cup), in
    place; False when the whole curve counts. A pour-over is poured to its
    end, so it has no such jump."""
    if brew.get("method") == METHOD_POUROVER:
        return False
    profile = brew.get("profile")
    counted = evaluated_points(profile, brew.get("duration"))
    if counted is profile:
        return False
    brew["yield"] = round(float(counted[-1][1]), 1)
    brew["ratio"] = compute_ratio(brew.get("dose"), brew["yield"])
    return True


def _weight_of(point: Any) -> float | None:
    """The point's weight, None if it cannot be read."""
    try:
        return round(float(point[1]), 1)
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def _correct(brew: dict[str, Any]) -> bool:
    """``apply_jump`` for a stored brew, which an earlier version may have cut
    elsewhere (1.6.0b2 took a push for a lift); False if neither version cuts.
    A yield that is not the curve's (none of these cuts gives it) stays."""
    if brew.get("method") == METHOD_POUROVER:
        return False
    profile = brew.get("profile")
    index = jump_index_b2(profile, brew.get("duration"))
    counted = evaluated_points(profile, brew.get("duration"))
    if index is None and counted is profile:
        return False
    ends = [profile[-1], counted[-1], *([] if index is None else [profile[index - 1]])]
    if brew.get("yield") in {_weight_of(p) for p in ends}:
        brew["yield"] = round(float(counted[-1][1]), 1)
        brew["ratio"] = compute_ratio(brew.get("dose"), brew["yield"])
    return True


def apply_metrics(brew: dict[str, Any]) -> None:
    """The curve metrics of a brew, of the part that counts."""
    profile = evaluated_points(brew.get("profile") or [], brew.get("duration"))
    if metrics := brew_metrics(profile):
        brew["metrics"] = metrics
    else:
        brew.pop("metrics", None)


# What a jump changes in a stored row.
_JUMP_KEYS = ("yield", "ratio", "metrics", "first_drop_shot", "shot_time")


def _recompute(
    brew: dict[str, Any], curves: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(row fields a jump changes, analysis) of a stored brew (executor)."""
    record = merge_curves(brew, curves)
    changed: dict[str, Any] = {}
    if _correct(record):
        apply_metrics(record)
        apply_pressure(record, None)
        if record.get("relay_offset") is not None:
            apply_relay(record, record)
        changed = {k: record[k] for k in _JUMP_KEYS if k in record}
    return changed, analysis_mod.compute(record, curves)


def light_throttle(throttle: Any) -> Any:
    """The throttle record without the measured pump power trace (1.3.1): it
    is read with the brew detail only (like ``pressure``), not in the list
    every client reloads and not in the event the recorder stores."""
    if isinstance(throttle, dict) and "power_measured" in throttle:
        return {k: v for k, v in throttle.items() if k != "power_measured"}
    return throttle


def brew_flow_pair(brew: dict[str, Any]) -> tuple[float, float] | None:
    """The steady pair (physical pump power %, scale flow g/s) a stored brew
    carries (``throttle.flow_pair``, 1.4.0b3, decision 0086), or None: a
    brew of a run without a controlled flow, a pour-over brew, an older brew
    and a pair at the upper limit have none."""
    throttle = brew.get("throttle")
    raw = throttle.get("flow_pair") if isinstance(throttle, dict) else None
    if (
        brew.get("method") == METHOD_POUROVER
        or not isinstance(raw, (list, tuple))
        or len(raw) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw)
    ):
        return None
    return keepable_pair((float(raw[0]), float(raw[1])))


# Record keys that no client gets: the curves, bookkeeping and the values
# kept for the analysis (the index command turns those into its rows).
_PRIVATE_KEYS = (
    "profile", "counted_dose", "pressure", "analysis", "points", "pressure_points",
    "rated_at",
)


def public_brew(brew: dict[str, Any]) -> dict[str, Any]:
    """A whole brew (with curves) as the ``brew`` command returns it."""
    out = {
        k: v for k, v in brew.items()
        if k not in ("counted_dose", "analysis", "rated_at")
    }
    out["rating"] = brew.get("rating")
    out["excluded"] = bool(brew.get("excluded"))
    _add_phase_count(out, brew)
    return out


def _add_phase_count(out: dict[str, Any], brew: dict[str, Any]) -> None:
    """``profile_phase_count``: how many phases the profile of the brew has,
    so a card names the first phase also when the shot was stopped in it."""
    facts = (brew.get("analysis") or {}).get("profile")
    if facts and facts.get("phases"):
        out["profile_phase_count"] = len(facts["phases"])


def brew_summary(brew: dict[str, Any]) -> dict[str, Any]:
    """A stored brew without its profile (and pressure points, and the
    measured pump power trace)."""
    summary = {k: v for k, v in brew.items() if k not in _PRIVATE_KEYS}
    if "throttle" in summary:
        summary["throttle"] = light_throttle(summary["throttle"])
    profile = brew.get("profile")
    summary["points"] = (
        len(profile) if isinstance(profile, list) else brew.get("points", 0)
    )
    if "pressure" in brew:
        summary["pressure_points"] = len(brew["pressure"])
    elif "pressure_points" in brew:
        summary["pressure_points"] = brew["pressure_points"]
    summary["rating"] = brew.get("rating")
    summary["excluded"] = bool(brew.get("excluded"))
    _add_phase_count(summary, brew)
    return summary


def merge_rating(
    current: dict[str, Any] | None, patch: dict[str, Any] | None
) -> dict[str, Any] | None:
    """A rating after a patch: only the given fields change, None clears a
    field, a None patch clears all. A rating without a field is None."""
    if patch is None:
        return None
    rating: dict[str, Any] = {
        "overall": None, "tastes": [], "flavor": None, "aftertaste": None,
        "acidity": None, "sweetness": None, "mouthfeel": None, "note": None,
        **(current or {}),
        **patch,
    }
    rating["tastes"] = list(rating["tastes"] or [])
    rating["note"] = (rating["note"] or "").strip() or None
    empty = not rating["tastes"] and rating["note"] is None and all(
        rating[key] is None for key in RATING_SCORES
    )
    return None if empty else rating


def recipe_of(
    brew: dict[str, Any], ids: set[str], by_name: dict[str, str]
) -> str | None:
    """The id of the recipe a stored brew counts for (1.2.0a6): its
    ``recipe_id``; a brew without one (stored before) counts for the recipe
    that has its ``recipe`` name now. A brew whose recipe id is gone (deleted
    recipe) counts for none."""
    rid = brew.get("recipe_id")
    if rid is None:
        rid = by_name.get(brew.get("recipe"))
    return rid if rid in ids else None


def _start_of(brew: dict[str, Any]) -> datetime | None:
    start = brew.get("start")
    if not isinstance(start, str):
        return None
    try:
        moment = datetime.fromisoformat(start)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def usage_from_brews(
    brews: list[dict[str, Any]], recipes: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Start value of the use counters (1.2.0a6): recipe id -> ``{"uses",
    "last_used"}`` (ISO start of the latest brew as stored, None: none) from
    the brews that are stored, by ``recipe_of``. Brews started with a modified
    recipe count too."""
    ids = {r["id"] for r in recipes}
    by_name = {r["name"]: r["id"] for r in recipes}
    usage: dict[str, dict[str, Any]] = {rid: {"uses": 0, "last_used": None} for rid in ids}
    latest: dict[str, datetime] = {}
    for brew in brews:
        rid = recipe_of(brew, ids, by_name)
        if rid is None:
            continue
        usage[rid]["uses"] += 1
        moment = _start_of(brew)
        if moment is not None and (rid not in latest or moment > latest[rid]):
            latest[rid] = moment
            usage[rid]["last_used"] = brew["start"]
    return usage


def usage_by(
    brews: list[dict[str, Any]], key_of: Callable[[dict[str, Any]], Any]
) -> dict[Any, dict[str, Any]]:
    """``{"uses", "last_used"}`` (ISO start of the latest brew as stored) per
    ``key_of(brew)`` over the stored brews; None: the brew counts for none. A
    key without brews is absent."""
    usage: dict[Any, dict[str, Any]] = {}
    latest: dict[Any, datetime] = {}
    for brew in brews:
        key = key_of(brew)
        if key is None:
            continue
        item = usage.setdefault(key, {"uses": 0, "last_used": None})
        item["uses"] += 1
        moment = _start_of(brew)
        if moment is not None and (key not in latest or moment > latest[key]):
            latest[key] = moment
            item["last_used"] = brew["start"]
    return usage


def bean_usage(
    brews: list[dict[str, Any]], beans: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """The use of each bean (bean id -> ``usage_by``): a brew counts for the
    bean id kept at its start, one without an id for the bean that has its
    ``bean`` name now. A deleted bean's id counts for none."""
    ids = {b["id"] for b in beans}
    by_name = {b["name"].casefold(): b["id"] for b in beans}

    def _key(brew: dict[str, Any]) -> str | None:
        bean_id = (brew.get("analysis") or {}).get("bean_id")
        if bean_id:
            return bean_id if bean_id in ids else None
        name = brew.get("bean")
        return by_name.get(name.casefold()) if isinstance(name, str) else None

    return usage_by(brews, _key)


def profile_usage(
    brews: list[dict[str, Any]],
    pump_ids: set[str],
    pour_ids: set[str],
    pump_id_of: Callable[[str], str | None],
    pour_names: Mapping[str, str],
) -> dict[tuple[str, str], dict[str, Any]]:
    """The use of each brew profile, keyed ``(method, profile id)``. The
    profile of a brew is the one the analysis shows: the id kept at its start;
    a brew stored before that only has a name (the pour-over profile's name,
    or the pump profile label of its pump record), matched with the current
    names (``pump_id_of`` label -> id, ``pour_names`` casefolded name -> id).
    ``pump_ids`` / ``pour_ids``: the current profiles."""
    named: dict[str, str | None] = {}

    def _key(brew: dict[str, Any]) -> tuple[str, str] | None:
        pour = brew.get("method") == METHOD_POUROVER
        method = METHOD_POUROVER if pour else METHOD_ESPRESSO
        analysis = brew.get("analysis") or {}
        facts = analysis.get("profile")
        if facts and (pid := facts.get("id")):
            return (method, pid) if pid in (pour_ids if pour else pump_ids) else None
        if analysis.get("secured"):
            return None  # kept at its start: it ran no profile
        if pour:
            name = brew.get("profile_name")
            pid = pour_names.get(name.casefold()) if isinstance(name, str) else None
        else:
            throttle = brew.get("throttle")
            name = throttle.get("profile") if isinstance(throttle, dict) else None
            if not isinstance(name, str) or not name:
                return None
            if name not in named:
                named[name] = pump_id_of(name)
            pid = named[name]
        return None if pid is None else (method, pid)

    return usage_by(brews, _key)


def _warn_unreadable(bad: list[str]) -> None:
    if bad:
        _LOGGER.warning(
            "Metrics left out for %s stored brew(s) with an unreadable profile: %s",
            len(bad),
            ", ".join(bad),
        )


def _usable(row: Any) -> bool:
    return (
        isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and SAFE_ID.match(row["id"]) is not None
    )


def _merge_copies(
    copies: list[tuple[str, dict[str, Any]]]
) -> tuple[str, dict[str, Any]]:
    """(file, row) of a brew listed more than once (a month file restored or
    copied by hand): the row in the file of its own month, with the rating and
    "not evaluated" changed last; without such a time, what either has."""

    def _rated(row: dict[str, Any]) -> float:
        at = row.get("rated_at")
        return at if isinstance(at, (int, float)) else 0.0

    month, row = max(copies, key=lambda c: (month_of(c[1]) == c[0], _rated(c[1])))
    newest = max((c[1] for c in copies), key=_rated)
    row = dict(row)
    if _rated(newest) > _rated(row):
        for key in ("rating", "excluded", "rated_at"):
            row.pop(key, None)
            if key in newest:
                row[key] = newest[key]
    elif not _rated(row):
        for _, other in copies:
            for key in ("rating", "excluded"):
                if not row.get(key) and other.get(key):
                    row[key] = other[key]
    return month, row


def _sort_key(brew: dict[str, Any]) -> str:
    """Oldest first; a brew without a usable start counts as the oldest, so
    it is never taken for the newest one."""
    return brew["start"] if _start_of(brew) is not None else ""


def _attach(brew: dict[str, Any], curves: dict[str, Any]) -> None:
    """Put the curves back into a record (in place)."""
    full = merge_curves(split_curves(brew)[0], curves)
    brew.clear()
    brew.update(full)


def _upgrade_brew(brew: dict[str, Any], bad: list[str]) -> dict[str, Any]:
    """A brew of the old store as this version keeps it (migration only);
    ``bad`` collects the ids without metrics for an unreadable profile."""
    # Stored before 0.3.0b2: what was added to the total so far.
    brew.setdefault("counted_dose", brew.get("dose") or 0.0)
    brew.setdefault("bean", None)
    if brew.get("method") == METHOD_POUROVER:
        # A pour-over brew has no espresso metrics (peak flow, first drop,
        # ...): none are computed for it, now or later.
        return brew
    if "metrics" not in brew:
        try:
            if metrics := brew_metrics(brew.get("profile") or []):
                brew["metrics"] = metrics
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            # A damaged profile never fails the setup: no metrics.
            bad.append(brew["id"])
    # Pressure metrics stored before 1.4.0b6 counted points after the timer
    # stop: recomputed from the stored points (same keys).
    if isinstance(brew.get("pressure"), list):
        try:
            apply_pressure(brew, None)
        except (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError):
            _LOGGER.debug("Pressure metrics kept for brew %s", brew["id"])
    return brew


# Up to this many brews with a changed ``learned`` flag are told one by one.
LEARNED_SINGLE = 5

# Curves that could not be written are kept in memory for this many brews.
UNWRITTEN_MAX = 100

# What could not be written when an entry was unloaded, for the instance after
# the reload: its files are older than what this one knew.
_HANDOVER = f"{DOMAIN}_brew_handover"


class BrewHistory:
    """All brews and the running totals of an entry.

    ``brews`` holds one record per brew, oldest first, without curves except
    for the newest ``HOT_BREWS`` (and those not written yet). Curves are
    read per brew when asked for (``async_curves`` / ``async_full``).
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        device_id_fn: Callable[[], str | None],
    ) -> None:
        """Initialize."""
        self.hass = hass
        self.entry_id = entry_id
        self._device_id_fn = device_id_fn
        self.files = BrewFiles(hass, entry_id, self._on_disk)
        self.brews: list[dict[str, Any]] = []  # oldest first
        self.brew_count = 0
        self.coffee_total = 0.0
        # Pump profile versions: rev -> {id, label, definition}, once each.
        self.profiles: dict[str, dict[str, Any]] = {}
        self._listeners: list[CALLBACK_TYPE] = []
        self._migrated = False
        # What was last seen of the old store: {stamp, digest, ids} (ids:
        # every brew it ever held, so none is taken over twice or comes back
        # after being deleted here). None: not known.
        self._old: dict[str, Any] | None = None
        self._months: set[str] = set()
        self._dirty_months: set[str] = set()
        self._state_dirty = False
        self._profiles_dirty = False
        # Rows that cannot be used, kept in their month file as they are.
        self._damaged: dict[str, list[Any]] = {}
        # False when a file of the history could not be read: then no curve
        # file is removed as left over.
        self._complete = True
        # Curves not on disk yet (on their way, or their write failed), by
        # brew id.
        self._pending: dict[str, dict[str, Any]] = {}
        self._write_warned = False
        # Month file of a row whose start names another one (damaged by hand):
        # it stays where it is, else saving that month would drop it.
        self._home: dict[str, str] = {}
        # Further copies of a brew, by month file and brew id: they stay in
        # their file until the one that counts is on disk.
        self._copies: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self._tasks: set[asyncio.Task] = set()
        self._maintenance: asyncio.Task | None = None
        # True once something may be scheduled for writing; ``_closed``: this
        # instance never writes again (its setup failed).
        self._holds_data = False
        self._closed = False
        self._io_lock = asyncio.Lock()
        # A brew in progress handed over across an unload/reload.
        self._active: dict[str, Any] | None = None
        # 1.1.0: a pour-over run in progress handed over the same way.
        self._pour_active: dict[str, Any] | None = None
        # Basic mode: the station ended a brew while the timer entity was still
        # counting; that run is no new brew until the entity was off once.
        self.timer_run_ended = False
        # The recipe manager (1.2.0a6): told of every new brew and every
        # deleted brew to keep its use counters (``brew_added``,
        # ``brew_deleted``); None until it is set.
        self.recipe_hooks: Any = None

    # ------------------------------------------------------------ loading

    async def async_load(self) -> None:
        """Load the rows, the totals and the curves of the newest brews; take
        over the store of an earlier version first, once."""
        # Stays in ``hass.data`` until it is on disk: this setup may fail.
        handover = self.hass.data.get(_HANDOVER, {}).get(self.entry_id, {})
        kept_months: dict[str, Any] = dict(handover.get("months", {}))
        state = handover.get("state") or await self.files.state.async_load()
        state = state if isinstance(state, dict) else {}
        on_disk, corrupt = await self.files.async_scan()
        listed = {m for m in state.get("months") or [] if isinstance(m, str)}
        months = listed | on_disk | set(kept_months)
        # Without a state file but with index files the state was lost: the
        # old store is not read again (it would bring deleted brews back).
        self._migrated = bool(state.get("migrated")) if state else bool(on_disk)
        self._complete = not corrupt
        found: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for month in sorted(months):
            data = kept_months.get(month) or await self.files.month(month).async_load()
            if not isinstance(data, dict):
                self._complete = False
                continue
            self._months.add(month)
            for row in data.get("brews") or []:
                if not _usable(row):
                    _LOGGER.warning("Skipping a damaged brew record of %s", month)
                    self._damaged.setdefault(month, []).append(row)
                    continue
                found.setdefault(row["id"], []).append((month, row))
        records: list[dict[str, Any]] = []
        copied: dict[str, str] = {}
        for brew_id, copies in found.items():
            month, row = copies[0] if len(copies) == 1 else _merge_copies(copies)
            records.append(row)
            if month_of(row) != month:
                self._home[brew_id] = month
            for other, extra in copies:
                if other != month:
                    self._copies.setdefault(other, {}).setdefault(brew_id, []).append(extra)
                    copied[brew_id] = month
        self.brews = sorted(records, key=_sort_key)
        data = handover.get("profiles") or await self.files.profiles.async_load()
        if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
            self.profiles = data["profiles"]
        self._read_state(state)
        self._pending = dict(handover.get("curves", {}))
        for brew_id, curves in self._pending.items():
            if (brew := self.get(brew_id)) is not None:
                _attach(brew, curves)
        self._holds_data = True
        # What was handed over is still to be written.
        for month in list(kept_months):
            self._mark(month)
        if "profiles" in handover:
            self._save_profiles()
        if "state" in handover:
            self._mark()
        if not self._migrated:
            await self._async_migrate(state)
        else:
            await self._async_take_new()
        if copied:
            await self._async_drop_copies(copied)
        for brew in self.brews[-HOT_BREWS:]:
            if "profile" in brew:
                continue
            curves = await self.files.async_load_curves(brew["id"])
            if curves is not None:
                _attach(brew, curves)
        if self._pending:
            self._track(self._async_write_pending())

    async def _async_drop_copies(self, homes: dict[str, str]) -> None:
        """Take a brew out of the further files that list it (``homes``: id ->
        month file that keeps it), only once that file is written: at no
        moment is the brew in none."""
        dropped: set[str] = set()
        for home in sorted(set(homes.values())):
            store = self.files.month(home)
            await store.async_save(self._month_data(home))
            if store.unsaved:
                continue
            for brew_id in (i for i, m in homes.items() if m == home):
                dropped |= self._forget_copies(brew_id)
        for month in sorted(dropped):
            await self.files.month(month).async_save(self._month_data(month))

    def _forget_copies(self, brew_id: str) -> set[str]:
        """The month files that listed a further copy of the brew."""
        return {
            month for month, ids in self._copies.items()
            if ids.pop(brew_id, None) is not None
        }

    def _on_disk(self, part: str, key: str | None = None) -> None:
        """A part of what the instance before could not write is on disk (or
        gone for good): it is not handed on any more."""
        kept = self.hass.data.get(_HANDOVER, {}).get(self.entry_id)
        if kept is None:
            return
        if key is None:
            kept.pop(part, None)
        elif part in kept:
            kept[part].pop(key, None)
            if not kept[part]:
                del kept[part]
        if not kept:
            del self.hass.data[_HANDOVER][self.entry_id]

    def _read_state(self, state: dict[str, Any]) -> None:
        try:
            self.brew_count = int(state.get("brew_count", len(self.brews)))
            self.coffee_total = float(
                state.get(
                    "coffee_total",
                    sum(b.get("counted_dose") or 0.0 for b in self.brews),
                )
            )
        except (TypeError, ValueError):
            self.brew_count, self.coffee_total = len(self.brews), 0.0
        self._active = state.get("active")
        pour_active = state.get("pour_active")
        self._pour_active = pour_active if isinstance(pour_active, dict) else None
        self.timer_run_ended = bool(state.get("timer_run_ended"))
        old = state.get("old")
        if isinstance(old, dict) and isinstance(old.get("ids"), list):
            self._old = old

    async def _async_read_old_store(self) -> dict[str, Any] | None:
        """The 1.2 store's data ({}: none), only read, never written; None
        when the file cannot be read (left as it is, tried again)."""
        key = STORAGE_KEY.format(self.entry_id)
        if not await self.files.async_read_old(key):
            _LOGGER.error(
                "The old brew history %s cannot be read and was left as it is; "
                "it is tried again at the next start",
                key,
            )
            return None
        store = BrewStore(
            self.hass, STORAGE_VERSION, key, minor_version=STORAGE_MINOR_VERSION
        )
        store.make_read_only()
        return await store.async_load() or {}

    async def _async_old_seen(self) -> dict[str, Any]:
        """Stamp and hash of the old store now; taken before it is read, so a
        later change is noticed."""
        key = STORAGE_KEY.format(self.entry_id)
        stamp = await self.files.async_old_stamp(key)
        digest = None if stamp is None else await self.files.async_old_digest(key)
        return {"stamp": stamp, "digest": digest}

    async def _async_take_new(self) -> None:
        """After a way back to 1.5.0 and a new upgrade: take over the brews the
        earlier version added to its store. Only new ids: what was deleted,
        corrected or rated here stays. The recipes' use counters need nothing:
        the earlier version counted these brews in the same recipe store."""
        key = STORAGE_KEY.format(self.entry_id)
        stamp = await self.files.async_old_stamp(key)
        if stamp is None or (self._old is not None and self._old.get("stamp") == stamp):
            return
        seen = await self._async_old_seen()
        if self._old is not None and self._old.get("digest") == seen["digest"]:
            self._old = {**self._old, **seen}
            self._mark()
            return
        data = await self._async_read_old_store()
        if data is None:
            return
        olds: list[Any] = data.get("brews") or []
        ids = {old["id"] for old in olds if _usable(old)}
        if self._old is None:
            # Not known what the old store held (the state file was lost):
            # taking brews over could bring deleted ones back.
            self._old = {**seen, "ids": sorted(ids)}
            self._mark()
            return
        known = set(self._old["ids"])
        present = {b["id"] for b in self.brews}
        count, coffee = 0, 0.0
        bad: list[str] = []
        months: set[str] = set()
        for index, old in enumerate(olds):
            if not _usable(old) or old["id"] in known:
                continue
            brew = _upgrade_brew(dict(old), bad)
            # Counted whether or not its row is already there: after an abort
            # the rows are written, the counters (one write with the ids) not.
            count += 1
            dose = brew.get("counted_dose")
            coffee += dose if isinstance(dose, (int, float)) else 0.0
            known.add(brew["id"])
            if brew["id"] in present:
                continue
            row, curves = split_curves(brew)
            if curves:
                await self._async_move_curves(brew["id"], curves)
            self.brews.append(row)
            present.add(brew["id"])
            months.add(month_of(row))
            olds[index] = None
        _warn_unreadable(bad)
        self.brews.sort(key=_sort_key)
        self._months |= months
        for month in sorted(months):
            await self._async_save_checked(
                self.files.month(month), self._month_data(month)
            )
        if count:
            _LOGGER.info("Took over %s brew(s) made with an earlier version", count)
        self.brew_count += count
        self.coffee_total += coffee
        # Runs in progress: the one saved here dates from before the way back,
        # the old store's from before this restart. Neither is resumed.
        self._active = self._pour_active = None
        self.timer_run_ended = bool(data.get("timer_run_ended"))
        self._old = {**seen, "ids": sorted(known)}
        await self._async_save_checked(self.files.state, self._state_data())

    async def _async_migrate(self, state: dict[str, Any]) -> None:
        """Take over the 1.2 store. It is only read, never written: a way back
        to 1.5.0. Safe to repeat: the marker is written last, brews are
        matched by id, curve files already there are kept."""
        seen = await self._async_old_seen()
        data = await self._async_read_old_store()
        if data is None:
            return
        if not data:
            # Nothing to take over: no file is written for it.
            self._old = {**seen, "ids": []}
            self._migrated = True
            return
        merged = {b["id"]: b for b in self.brews}
        olds: list[Any] = data.get("brews") or []
        # The months and "not done yet" first: an abort from here on is
        # completed at the next start.
        self._months |= {month_of(b) for b in olds if isinstance(b, dict)}
        await self._async_save_checked(self.files.state, self._state_data())
        written = await self.files.async_curve_ids()
        ids = {old["id"] for old in olds if _usable(old)}
        taken = 0
        bad: list[str] = []
        for index, old in enumerate(olds):
            if not _usable(old):
                _LOGGER.warning("Skipping damaged brew %s of the old history", index)
                continue
            brew = _upgrade_brew(dict(old), bad)
            known = merged.get(brew["id"])
            if known is not None:
                for field in ("rating", "excluded", "analysis"):
                    if field in known:
                        brew[field] = known[field]
            # Curves to their file at once and out of memory brew by brew:
            # freeing the whole old history in one go would block the loop.
            row, curves = split_curves(brew)
            if curves and brew["id"] not in written:
                await self._async_move_curves(brew["id"], curves)
            merged[brew["id"]] = row
            olds[index] = None
            taken += 1
        _warn_unreadable(bad)
        self.brews = sorted(merged.values(), key=_sort_key)
        # The old counters include brews made before this one (1.5.0).
        self.brew_count = max(
            self.brew_count, int(data.get("brew_count", taken))
        )
        self.coffee_total = max(
            self.coffee_total, float(data.get("coffee_total", 0.0))
        )
        if "active" not in state:
            self._active = data.get("active")
        if "pour_active" not in state and isinstance(data.get("pour_active"), dict):
            self._pour_active = data["pour_active"]
        self.timer_run_ended = self.timer_run_ended or bool(data.get("timer_run_ended"))
        for month in sorted(self._months):
            await self._async_save_checked(
                self.files.month(month), self._month_data(month)
            )
        self._migrated = True
        self._old = {**seen, "ids": sorted(ids)}
        await self._async_save_checked(self.files.state, self._state_data())

    async def _async_move_curves(self, brew_id: str, curves: dict[str, Any]) -> None:
        """Write the curves of an old brew; damaged ones are left out, a disk
        that does not write ends the migration (tried again)."""
        if await self.files.async_save_curves(brew_id, curves):
            return
        try:
            json_bytes(curves)
        except (TypeError, ValueError):
            _LOGGER.warning("The curves of brew %s are damaged", brew_id)
            return
        # Home Assistant sets the entry up again by itself.
        raise ConfigEntryNotReady("Could not write the brew history")

    async def _async_save_checked(self, store: Any, data: dict[str, Any]) -> None:
        store.failed = False
        await store.async_save(data)
        if store.failed:
            # Home Assistant sets the entry up again by itself.
            raise ConfigEntryNotReady("Could not write the brew history")

    @callback
    def async_start_maintenance(self) -> None:
        """In the background, after the setup: the analysis of brews from
        before 1.6.0, and curve files without a brew."""
        self._maintenance = self.hass.async_create_background_task(
            self._async_maintain(), f"coffee_assistant brews {self.entry_id}"
        )

    async def _async_maintain(self) -> None:
        """Brews analysed by an earlier version (or never) are computed again,
        once: the row and its version go to disk in one write."""
        analysed = corrected = False
        for brew in list(self.brews):
            old = brew.get("analysis")
            if old and old.get("v") == analysis_mod.ANALYSIS_VERSION:
                continue
            curves = await self.async_curves(brew)
            if curves is None and old and "v" in old:
                continue  # unreadable now: keep what is there, try again
            changed: dict[str, Any] = {}
            try:
                changed, computed = await self.hass.async_add_executor_job(
                    _recompute, dict(brew), curves
                )
            except Exception:  # one damaged brew never stops the rest
                _LOGGER.warning("Brew %s cannot be analysed", brew["id"], exc_info=True)
                computed = {"v": analysis_mod.ANALYSIS_VERSION}
            now = brew.get("analysis")
            # Deleted, or continued meanwhile (then it is computed already).
            if brew not in self.brews or (
                now and now.get("v") == analysis_mod.ANALYSIS_VERSION
            ):
                continue
            if changed:
                brew.update(changed)
                # The dose may have been corrected while this was computed.
                brew["ratio"] = compute_ratio(brew.get("dose"), brew["yield"])
                corrected = True
            brew["analysis"] = {
                "secured": False, **(brew.get("analysis") or {}), **computed
            }
            self._mark(self._month(brew))
            analysed = True
            await asyncio.sleep(0)
        if corrected:
            for listener in list(self._listeners):
                listener()
        if analysed:
            # One message for all: clients load the list again.
            self._async_signal(None, None)
        if not self._complete:
            return
        files = await self.files.async_curve_ids()
        known = {b["id"] for b in self.brews} | set(self._pending)
        known |= {
            row.get("id") for rows in self._damaged.values()
            for row in rows if isinstance(row, dict)
        }
        for brew_id in files - known:
            _LOGGER.debug("Removing the curves of a brew that is gone: %s", brew_id)
            await self.files.async_remove_curves(brew_id)

    # ------------------------------------------------------------- curves

    async def async_curves(self, brew: dict[str, Any]) -> dict[str, Any] | None:
        """The curves of a record, from memory or its file (None: none)."""
        if "profile" in brew:
            return split_curves(brew)[1]
        if (pending := self._pending.get(brew["id"])) is not None:
            return pending
        return await self.files.async_load_curves(brew["id"])

    async def async_full(self, brew: dict[str, Any]) -> dict[str, Any]:
        """The record with its curves (``curves_missing`` without them)."""
        curves = await self.async_curves(brew)
        return merge_curves(split_curves(brew)[0], curves)

    async def async_evaluated(self, brew: dict[str, Any]) -> dict[str, Any]:
        """``async_full`` with the curves up to a jump (``evaluated_curves``)."""
        curves = analysis_mod.evaluated_curves(brew, await self.async_curves(brew))
        return merge_curves(split_curves(brew)[0], curves)

    def _evict(self) -> None:
        """Drop the curves of all but the newest brews from memory."""
        for brew in self.brews[:-HOT_BREWS]:
            if "profile" in brew and brew["id"] not in self._pending:
                row = split_curves(brew)[0]
                brew.clear()
                brew.update(row)

    def _track(self, coro: Any) -> None:
        task = self.hass.async_create_task(coro, "coffee_assistant brew files")
        if not task.done():
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    @callback
    def _store_brew(self, brew: dict[str, Any]) -> None:
        """Write a new or changed brew: its curves first, then its row."""
        curves = split_curves(brew)[1]
        self._pending[brew["id"]] = curves
        self._months.add(self._month(brew))
        self._track(self._async_write_brew(brew["id"], self._month(brew)))

    def _month(self, brew: dict[str, Any]) -> str:
        """The index file of a stored brew."""
        return self._home.get(brew["id"]) or month_of(brew)

    async def _async_write_brew(self, brew_id: str, month: str) -> None:
        await self._async_write_pending(brew_id)
        self._mark(month)
        self._evict()

    async def _async_write_pending(self, first: str | None = None) -> None:
        """Write the curves not on disk, ``first`` before the older ones.
        One that cannot be written stays in memory and goes to the end of the
        line; the next save or unload tries again."""
        async with self._io_lock:
            order = [i for i in self._pending if i != first]
            if first in self._pending:
                order.insert(0, first)
            for brew_id in order:
                curves = self._pending.get(brew_id)
                if curves is None:
                    continue
                if await self.files.async_save_curves(brew_id, curves):
                    if self._pending.get(brew_id) is curves:
                        del self._pending[brew_id]
                        self._on_disk("curves", brew_id)
                    continue
                try:
                    json_bytes(curves)
                except (TypeError, ValueError):
                    _LOGGER.warning("The curves of brew %s are damaged", brew_id)
                    self._pending.pop(brew_id, None)
                    self._on_disk("curves", brew_id)
                    continue
                if brew_id in self._pending:
                    self._pending[brew_id] = self._pending.pop(brew_id)
                if not self._write_warned:
                    self._write_warned = True
                    _LOGGER.warning(
                        "The curves of brew %s cannot be written; they are kept "
                        "in memory and written later",
                        brew_id,
                    )
                if brew_id != first:
                    break
            while len(self._pending) > UNWRITTEN_MAX:
                # The oldest brew, however often its write was tried.
                dropped = next(
                    (b["id"] for b in self.brews if b["id"] in self._pending),
                    next(iter(self._pending)),
                )
                del self._pending[dropped]
                self._on_disk("curves", dropped)
                _LOGGER.error(
                    "Too many curves cannot be written: those of brew %s are lost",
                    dropped,
                )

    async def _async_remove_brew(
        self, brew_id: str, month: str, copies: set[str]
    ) -> None:
        """A deleted brew: its row first, then its curves."""
        async with self._io_lock:
            listed = False
            for each in (month, *sorted(copies)):
                store = self.files.month(each)
                await store.async_save(self._month_data(each))
                listed = listed or store.failed
            # Not while a file on disk still lists the brew; curves left
            # over are removed at a later start.
            if not listed:
                await self.files.async_remove_curves(brew_id)

    # -------------------------------------------------------------- saving

    def _month_data(self, month: str) -> dict[str, Any]:
        self._dirty_months.discard(month)
        rows = [split_curves(b)[0] for b in self.brews if self._month(b) == month]
        copies = [r for rows_ in self._copies.get(month, {}).values() for r in rows_]
        return {"brews": rows + copies + self._damaged.get(month, [])}

    def _state_data(self) -> dict[str, Any]:
        self._state_dirty = False
        data: dict[str, Any] = {
            "migrated": self._migrated,
            "months": sorted(self._months),
            "brew_count": self.brew_count,
            "coffee_total": round(self.coffee_total, 1),
        }
        if self._active is not None:
            data["active"] = self._active
        if self._pour_active is not None:
            data["pour_active"] = self._pour_active
        if self.timer_run_ended:
            data["timer_run_ended"] = True
        if self._old is not None:
            data["old"] = self._old
        return data

    def _profiles_data(self) -> dict[str, Any]:
        self._profiles_dirty = False
        return {"profiles": self.profiles}

    def _save_profiles(self) -> None:
        self._profiles_dirty = True
        self.files.profiles.async_delay_save(self._profiles_data, 1)

    def _retry_failed(self) -> None:
        """Schedule again what could not be written."""
        for month, store in self.files.months.items():
            if store.failed:
                store.failed = False
                store.async_delay_save(lambda month=month: self._month_data(month), 1)
        if self.files.profiles.failed:
            self.files.profiles.failed = False
            self._save_profiles()
        if self.files.state.failed:
            self.files.state.failed = False
            self.files.state.async_delay_save(self._state_data, 1)

    @callback
    def _mark(self, month: str | None = None) -> None:
        """Save a month's rows, or (without a month) the state, in a second;
        a month new to the state saves both."""
        if self._closed:
            return
        self._retry_failed()
        if month is not None:
            self._dirty_months.add(month)
            self.files.month(month).async_delay_save(
                lambda: self._month_data(month), 1
            )
            if month in self._months:
                return
            self._months.add(month)
        self._state_dirty = True
        self.files.state.async_delay_save(self._state_data, 1)

    @callback
    def set_timer_run_ended(self, ended: bool) -> None:
        """Remember (or forget) that the timer entity's current run belongs to
        a brew the station ended; survives a reload or restart."""
        if ended == self.timer_run_ended:
            return
        self.timer_run_ended = ended
        self._mark()

    def take_active(self) -> dict[str, Any] | None:
        """The brew in progress saved on the last unload (once)."""
        active, self._active = self._active, None
        if active is not None:
            self._mark()
        return active

    def take_pour_active(self) -> dict[str, Any] | None:
        """The pour-over run in progress saved on the last unload (once)."""
        active, self._pour_active = self._pour_active, None
        if active is not None:
            self._mark()
        return active

    def set_pour_active(self, active: dict[str, Any] | None) -> None:
        """Hand a pour-over run in progress to the next instance."""
        if active is not None or self._pour_active is not None:
            self._state_dirty = True
        self._pour_active = active

    def set_active(self, active: dict[str, Any] | None) -> None:
        """Hand a brew in progress to the next instance (saved on flush)."""
        if active is not None or self._active is not None:
            self._state_dirty = True
        self._active = active

    async def async_flush(self) -> None:
        """Write what is pending now (unload/reload within 1 s)."""
        if self._maintenance is not None and not self._maintenance.done():
            self._maintenance.cancel()
            await asyncio.wait((self._maintenance,))
        # Again when something changed while writing.
        for _ in range(3):
            while self._tasks:
                await asyncio.wait(set(self._tasks))
            await self._async_write_pending()
            # ``unsaved``: also a delayed write that is running right now;
            # saving again returns only after it.
            months = self._dirty_months | {
                m for m, store in self.files.months.items() if store.unsaved
            }
            for month in sorted(months):
                await self.files.month(month).async_save(self._month_data(month))
            if self._profiles_dirty or self.files.profiles.unsaved:
                await self.files.profiles.async_save(self._profiles_data())
            if self._state_dirty or self.files.state.unsaved:
                await self.files.state.async_save(self._state_data())
            if not (self._tasks or self._dirty_months or self._state_dirty):
                break
        self._hand_over()

    async def async_close(self) -> None:
        """The setup of the entry failed: write what is pending now. A save
        scheduled for later would run beside the next instance and put older
        data over its own."""
        # Before the load got to its data nothing is scheduled, and what an
        # earlier instance handed over must stay.
        if self._holds_data:
            await self.async_flush()
        self._closed = True

    def _hand_over(self) -> None:
        """Keep what is not on disk for the next instance, in place of an
        older handover."""
        kept: dict[str, Any] = {}
        if self._pending:
            kept["curves"] = self._pending
        if months := {
            m: self._month_data(m)
            for m, store in self.files.months.items() if store.unsaved
        }:
            kept["months"] = months
        if self.files.profiles.unsaved:
            kept["profiles"] = self._profiles_data()
        if self.files.state.unsaved:
            kept["state"] = self._state_data()
        if kept:
            self.hass.data.setdefault(_HANDOVER, {})[self.entry_id] = kept
        else:
            self.hass.data.get(_HANDOVER, {}).pop(self.entry_id, None)

    async def async_remove(self) -> None:
        """Delete every file (config entry removed), the old store too."""
        self.hass.data.get(_HANDOVER, {}).pop(self.entry_id, None)
        state = await self.files.state.async_load()
        months = set((state or {}).get("months") or []) | (await self.files.async_scan())[0]
        brew_ids: set[str] = set()
        for month in months:
            data = await self.files.month(month).async_load()
            for row in (data or {}).get("brews") or []:
                if _usable(row):
                    brew_ids.add(row["id"])
        await self.files.async_remove_all(months, brew_ids)
        await BrewStore(
            self.hass, STORAGE_VERSION, STORAGE_KEY.format(self.entry_id)
        ).async_remove()

    @property
    def last(self) -> dict[str, Any] | None:
        """The newest brew, if any."""
        return self.brews[-1] if self.brews else None

    def get(self, brew_id: str) -> dict[str, Any] | None:
        """A stored brew by id."""
        return next((b for b in reversed(self.brews) if b["id"] == brew_id), None)

    def summaries(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Brew summaries, newest first."""
        newest = self.brews[::-1] if limit is None else self.brews[::-1][:limit]
        return [brew_summary(b) for b in newest]

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` whenever the history changes; return remover."""
        self._listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    @callback
    def _async_changed(
        self,
        kind: str | None = None,
        brew: dict[str, Any] | None = None,
        curves: bool = False,
    ) -> None:
        """Save what changed (``curves``: with the curve file), then tell the
        listeners (entities) and the subscribed clients."""
        if brew is None:
            self._mark()
        elif curves:
            self._store_brew(brew)
            self._mark()
        elif kind != "deleted":
            # A dose correction also changes the coffee total.
            self._mark(self._month(brew))
            self._mark()
        else:
            self._mark()
        for listener in list(self._listeners):
            listener()
        self._async_signal(kind, brew)

    @callback
    def _async_signal(self, kind: str | None, brew: dict[str, Any] | None) -> None:
        change = None
        if kind is not None and brew is not None:
            change = {"kind": kind, "brew_id": brew["id"]}
        async_dispatcher_send(self.hass, SIGNAL_BREWS_UPDATED.format(self.entry_id))
        async_dispatcher_send(
            self.hass, SIGNAL_BREW_CHANGE.format(self.entry_id), change
        )

    @callback
    def async_learned_changed(self, brew_ids: set[str]) -> None:
        """The ``learned`` flag of these brews changed (a reset changes many:
        then one message and the clients load the list again)."""
        if len(brew_ids) > LEARNED_SINGLE:
            self._async_signal(None, None)
            return
        for brew_id in sorted(brew_ids):
            if (brew := self.get(brew_id)) is not None:
                self._async_signal("updated", brew)

    @callback
    def _analyse(
        self, brew: dict[str, Any], facts: dict[str, Any] | None = None
    ) -> None:
        """Keep the values of the brew's start (``facts``, a new brew only) and
        compute its metrics and phases again."""
        kept = dict(brew.get("analysis") or {}) if facts is None else dict(facts)
        profile = kept.get("profile")
        if facts is not None and profile and (rev := profile.get("rev")):
            if rev not in self.profiles:
                self.profiles[rev] = {
                    "id": profile.get("id"),
                    "label": profile.get("label"),
                    "definition": profile.get("definition"),
                }
                self._save_profiles()
        if profile:
            # The definition is stored once per version, not per brew.
            kept["profile"] = {
                k: v for k, v in profile.items() if k not in ("definition", "target_value")
            }
        record = {**brew, "analysis": kept}
        try:
            computed = analysis_mod.compute(record, split_curves(brew)[1])
        except Exception:  # the brew is stored in any case
            _LOGGER.warning("Brew %s cannot be analysed", brew["id"], exc_info=True)
            computed = {"v": analysis_mod.ANALYSIS_VERSION}
        brew["analysis"] = {"secured": False, **kept, **computed}

    @callback
    def async_rate(
        self,
        brew_id: str,
        rating: dict[str, Any] | None = None,
        excluded: bool | None = None,
        set_rating: bool = False,
    ) -> dict[str, Any]:
        """Change the rating (``set_rating``; a patch, None clears) and / or
        "not evaluated" of a brew. Raises LookupError for an unknown id."""
        brew = self.get(brew_id)
        if brew is None:
            raise LookupError(brew_id)
        if set_rating:
            merged = merge_rating(brew.get("rating"), rating)
            if merged is None:
                brew.pop("rating", None)
            else:
                brew["rating"] = merged
        if excluded is not None:
            if excluded:
                brew["excluded"] = True
            else:
                brew.pop("excluded", None)
        # Decides between two copies of the brew (``_merge_copies``).
        brew["rated_at"] = dt_util.utcnow().timestamp()
        self._mark(self._month(brew))
        self._async_signal("updated", brew)
        return brew

    @callback
    def async_add_result(
        self,
        result: BrewResult,
        bean: str | None = None,
        target: dict[str, Any] | None = None,
        cut_at: float | None = None,
        switch_latency: float | None = None,
        switch_latency_unknown: bool = False,
        relay: dict[str, Any] | None = None,
        throttle: dict[str, Any] | None = None,
        recipe: dict[str, Any] | None = None,
        grind: float | None = None,
        grind_step: float | None = None,
        fallback_dose: float | None = None,
        fallback_counted: bool = False,
        pressure: dict[str, Any] | None = None,
        facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store a finished brew, update totals, fire the bus event.

        ``facts`` (1.6.0): the values kept for the analysis at the brew's
        start (``AutoStop.brew_facts``).

        ``pressure`` (1.2.0a1): the pressure sensor's record of the brew
        (``PressureMonitor.record``: ``pressure`` points, ``pressure_lost``);
        None without a sensor: nothing is stored then.

        ``fallback_counted`` (1.0.0b9): the set dose was counted already by
        the brew this one carries on (the same shot, split by a gap in the
        scale data): it is the brew's dose (ratio), but it does not add to
        ``coffee_total`` again. ``brew_count`` counts it like any stored
        brew (as a carried shot with a weighed dose always did).

        ``fallback_dose`` (1.0.0b8): the dose set at the brew's start (None:
        not set). Without a weighed dose it is the brew's dose (the ratio
        follows from it), ``dose_source: "set"``; a weighed dose always
        wins, also one a continued brew brings later. A dose corrected by
        hand (``dose_source: "manual"``) stays.

        ``recipe`` (0.9.0): the recipe chosen at the brew's start ({"id",
        "name", "modified"}; None: none): stored as ``recipe`` (its name, None for
        none), ``recipe_id`` (1.2.0a6: its id, None for none; brews stored
        before have no such field) and ``recipe_modified: true`` when the settings differed from
        it. A continued brew keeps its recipe like its bean.

        ``grind`` (1.0.0b5): the grind setting at the brew's start, stored
        as ``grind`` only when set (None: not set, nothing stored), with
        the range's step then (``grind_step``: the decimals the brew card
        shows); kept by a continued brew like the bean.

        ``relay``: the pump relay timing (``apply_relay``), ``throttle``: the
        pump throttle's record of the brew (None: off / nothing).

        A continued brew (``result.updated``, e.g. pour-over pause) replaces
        the stored brew with the same start: same id, brew count unchanged,
        the coffee total only grows if the dose grew, the bean stays.
        ``bean`` is the name of the active bean profile (None = none);
        ``target`` the auto-stop target of the brew (``target`` g and
        ``target_source``, None while the auto-stop is off); ``cut_at`` the
        seconds to the auto-stop cut: the brew time ends there (pump off),
        not at the timer stop after the drips. ``switch_latency`` the
        measured machine switch latency of that cut (None: no cut, unknown, or
        not measured yet: ``async_set_switch_latency`` adds it later);
        ``switch_latency_unknown`` True when that cut's measurement ended
        without a value (stored as ``switch_latency_unknown: true``).
        """
        start = datetime.fromtimestamp(result.start, UTC).isoformat()
        if result.updated and (old := self.find_start(start)) is not None:
            brew = self._async_replace(
                old, result, target, cut_at, switch_latency, relay, throttle,
                fallback_dose, pressure,
                end=None if facts is None else (facts.get("end"),),
            )
            if switch_latency_unknown and brew.get("switch_latency") is None:
                brew["switch_latency_unknown"] = True
            return brew
        dose, source = result.dose, DOSE_AUTO if result.dose is not None else None
        already = 0.0
        if dose is None and fallback_dose is not None and fallback_dose > 0:
            dose, source = round(float(fallback_dose), 2), DOSE_SET
            if fallback_counted:
                already = dose
        brew = {
            "id": ulid_now(),
            "start": start,
            "duration": _duration(result, cut_at),
            "dose": dose,
            "dose_source": source,
            "yield": result.yield_g,
            "ratio": compute_ratio(dose, result.yield_g),
            # Most this brew ever added to coffee_total (dose corrections).
            "counted_dose": dose or 0.0,
            "bean": bean,
            "recipe": recipe.get("name") if recipe else None,
            "recipe_id": recipe.get("id") if recipe else None,
            "target": target["target"] if target else None,
            "target_source": target["target_source"] if target else None,
            "switch_latency": switch_latency,
            "profile": [list(p) for p in result.profile],
        }
        if switch_latency_unknown:
            brew["switch_latency_unknown"] = True
        if recipe and recipe.get("modified"):
            brew["recipe_modified"] = True
        if grind is not None:
            brew["grind"] = grind
            if grind_step is not None:
                brew["grind_step"] = grind_step
        apply_jump(brew)
        apply_metrics(brew)
        apply_pressure(brew, pressure)
        apply_relay(brew, relay)
        brew["throttle"] = throttle
        self._analyse(brew, facts or {})
        self.brews.append(brew)
        if self.recipe_hooks is not None:
            self.recipe_hooks.brew_added(brew)
        self.brew_count += 1
        if dose is not None:
            self.coffee_total += dose - already
        self._async_completed(brew, updated=False)
        return brew

    @callback
    def async_add_pourover(
        self,
        ended: dict[str, Any],
        bean: str | None = None,
        recipe: dict[str, Any] | None = None,
        grind: float | None = None,
        grind_step: float | None = None,
        facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store a finished pour-over run (1.1.0, decision 0061), update the
        totals like an espresso brew (count and coffee), fire the event.

        ``ended`` is ``PourSession.take_ended()``. The brew has the common
        fields (``dose``, ``yield`` = the water poured, ``ratio`` = water /
        dose, ``duration`` = the total time to the end, ``profile`` = [t,
        water, flow] points) and, only for pour-over, ``method`` ("pourover"),
        ``profile_name`` (the brew profile), ``temperature``, ``time_window``
        ({min, max}) and ``pours`` (each
        ``n``, ``start`` and ``target`` as planned (scaled to the dose),
        ``actual_start``, ``end_weight``, ``flow_mean``). A dose that was
        not weighed is the recipe's reference dose (``dose_source: "set"``).
        """
        dose = ended["dose"]
        brew: dict[str, Any] = {
            "id": ulid_now(),
            "start": datetime.fromtimestamp(ended["start"], UTC).isoformat(),
            "duration": ended["duration"],
            "dose": dose,
            "dose_source": DOSE_AUTO if ended.get("dose_known") else DOSE_SET,
            "yield": ended["water"],
            "ratio": compute_ratio(dose, ended["water"]),
            "counted_dose": dose or 0.0,
            "bean": bean,
            # The recipe the run was started with (None: only a brew profile
            # was chosen); ``profile_name`` is that brew profile (``profile``
            # is the curve in every record).
            "recipe": ended.get("recipe"),
            "recipe_id": recipe.get("id") if recipe else None,
            "profile_name": ended.get("profile_name"),
            "target": None,
            "target_source": None,
            "switch_latency": None,
            "profile": [list(p) for p in ended["profile"]],
            "method": METHOD_POUROVER,
            "temperature": ended.get("temperature"),
            "time_window": dict(ended["time_window"]),
            "pours": [dict(p) for p in ended["pours"]],
        }
        if recipe and recipe.get("modified"):
            brew["recipe_modified"] = True
        if grind is not None:
            brew["grind"] = grind
            if grind_step is not None:
                brew["grind_step"] = grind_step
        apply_relay(brew, None)
        brew["throttle"] = None
        self._analyse(brew, facts or {})
        self.brews.append(brew)
        if self.recipe_hooks is not None:
            self.recipe_hooks.brew_added(brew)
        self.brew_count += 1
        if dose is not None:
            self.coffee_total += dose
        self._async_completed(brew, updated=False)
        return brew

    @callback
    def async_update_pourover(self, ended: dict[str, Any]) -> dict[str, Any] | None:
        """A pour-over run the timer continued after a pause (D383): the stored
        brew with the same start is updated in place (same id, brew count and
        coffee total unchanged; its dose, bean, recipe and grind stay) and the
        event fires again with ``updated: true``. None when that brew is gone
        (deleted meanwhile): the caller stores the run as a new one."""
        start = datetime.fromtimestamp(ended["start"], UTC).isoformat()
        brew = self.find_start(start)
        if brew is None or brew.get("method") != METHOD_POUROVER:
            return None
        brew["duration"] = ended["duration"]
        brew["yield"] = ended["water"]
        brew["ratio"] = compute_ratio(brew.get("dose"), ended["water"])
        brew["profile"] = [list(p) for p in ended["profile"]]
        brew["pours"] = [dict(p) for p in ended["pours"]]
        self._analyse(brew)
        self._async_completed(brew, updated=True)
        return brew

    @callback
    def async_set_switch_latency(self, start: float, latency: float | None) -> None:
        """Add the machine switch latency to the stored brew that started at
        ``start`` (tracker clock, epoch s) once its measurement ended after
        the brew was stored (None: ended without a value, marked
        ``switch_latency_unknown``). Unchanged if no such brew or known."""
        brew = self.find_start(datetime.fromtimestamp(start, UTC).isoformat())
        if brew is None or brew.get("switch_latency") is not None:
            return
        if latency is None:
            if brew.get("switch_latency_unknown"):
                return
            brew["switch_latency_unknown"] = True
        else:
            brew["switch_latency"] = latency
            brew.pop("switch_latency_unknown", None)
        self._async_changed("updated", brew)

    def find_start(self, start: str) -> dict[str, Any] | None:
        """The stored brew that started at ``start`` (ISO, as stored)."""
        return next((b for b in reversed(self.brews) if b.get("start") == start), None)

    @callback
    def _async_replace(
        self,
        brew: dict[str, Any],
        result: BrewResult,
        target: dict[str, Any] | None = None,
        cut_at: float | None = None,
        switch_latency: float | None = None,
        relay: dict[str, Any] | None = None,
        throttle: dict[str, Any] | None = None,
        fallback_dose: float | None = None,
        pressure: dict[str, Any] | None = None,
        end: tuple[str | None] | None = None,
    ) -> dict[str, Any]:
        """``end`` (one value, maybe None): how the continued brew really
        ended; the values kept at its start stay."""
        if end is not None:
            brew["analysis"] = {**(brew.get("analysis") or {}), "end": end[0]}
        brew["duration"] = _duration(result, cut_at)
        if switch_latency is not None:
            brew["switch_latency"] = switch_latency
        brew["yield"] = result.yield_g
        brew["profile"] = [list(p) for p in result.profile]
        if target is not None:
            brew["target"] = target["target"]
            brew["target_source"] = target["target_source"]
        apply_jump(brew)
        apply_metrics(brew)
        apply_pressure(brew, pressure)
        if relay is not None:
            apply_relay(brew, relay)
        elif brew.get("relay_offset") is not None:
            apply_relay(brew, brew)  # duration/metrics changed
        if throttle is not None:
            brew["throttle"] = throttle
        if brew.get("dose_source") != "manual" and result.dose is not None:
            counted = brew.get("counted_dose") or 0.0
            self.coffee_total += max(0.0, result.dose - counted)
            brew["dose"] = result.dose
            brew["dose_source"] = DOSE_AUTO
            brew["counted_dose"] = round(max(counted, result.dose), 1)
        elif (
            brew.get("dose_source") != "manual"
            and brew.get("dose") is None
            and fallback_dose is not None
            and fallback_dose > 0
        ):
            # 1.0.0b8: still no weighed dose: the dose set at the start.
            dose = round(float(fallback_dose), 2)
            counted = brew.get("counted_dose") or 0.0
            self.coffee_total += max(0.0, dose - counted)
            brew["dose"] = dose
            brew["dose_source"] = DOSE_SET
            brew["counted_dose"] = round(max(counted, dose), 1)
        brew["ratio"] = compute_ratio(brew.get("dose"), brew["yield"])
        self._analyse(brew)
        if self.recipe_hooks is not None:
            self.recipe_hooks.brew_replaced(brew)
        self._async_completed(brew, updated=True)
        return brew

    @callback
    def _async_completed(self, brew: dict[str, Any], updated: bool) -> None:
        _LOGGER.debug(
            "brew %s%s: dose %s g, yield %s g, ratio %s, %s s, %s points",
            brew["id"],
            " (updated)" if updated else "",
            brew["dose"],
            brew["yield"],
            brew["ratio"],
            brew["duration"],
            len(brew["profile"]),
        )
        self.hass.bus.async_fire(
            EVENT_BREW_COMPLETED,
            {
                "entry_id": self.entry_id,
                "device_id": self._device_id_fn(),
                "brew_id": brew["id"],
                "start": brew["start"],
                "dose": brew["dose"],
                "dose_source": brew.get("dose_source"),
                "yield": brew["yield"],
                "ratio": brew["ratio"],
                "duration": brew["duration"],
                "bean": brew.get("bean"),
                "recipe": brew.get("recipe"),
                "recipe_modified": bool(brew.get("recipe_modified")),
                # The brew profile of a pour-over brew (None: espresso, whose
                # pump profile is not stored with the brew).
                "profile": brew.get("profile_name"),
                "grind": brew.get("grind"),
                "grind_step": brew.get("grind_step"),
                "target": brew.get("target"),
                "target_source": brew.get("target_source"),
                "metrics": brew.get("metrics"),
                "relay_offset": brew.get("relay_offset"),
                "first_drop_shot": brew.get("first_drop_shot"),
                "shot_time": brew.get("shot_time"),
                "since_last_relay_off": brew.get("since_last_relay_off"),
                "throttle": light_throttle(brew.get("throttle")),
                "method": brew.get("method") or METHOD_ESPRESSO,
                "temperature": brew.get("temperature"),
                "time_window": brew.get("time_window"),
                "pours": brew.get("pours"),
                "updated": updated,
            },
        )
        self._async_changed("updated" if updated else "added", brew, curves=True)

    @callback
    def async_delete(self, brew_id: str) -> dict[str, Any]:
        """Remove a stored brew from the history.

        The totals ``brew_count`` and ``coffee_total`` stay as they are:
        they count every brew ever made (total_increasing sensors; a
        decrease would look like a meter reset to the statistics). No
        brew-completed event; listeners, the dispatcher signal (card) and
        the store are updated. Raises LookupError for an unknown id.
        """
        brew = self.get(brew_id)
        if brew is None:
            raise LookupError(brew_id)
        self.brews.remove(brew)
        self._pending.pop(brew_id, None)
        self._on_disk("curves", brew_id)
        copies = self._forget_copies(brew_id)
        if self.recipe_hooks is not None:
            self.recipe_hooks.brew_deleted(brew)
        self._async_changed("deleted", brew)
        if SAFE_ID.match(brew_id):
            self._track(self._async_remove_brew(brew_id, self._month(brew), copies))
        return brew

    @callback
    def async_set_last_dose(self, dose: float) -> None:
        """Correct the newest brew's dose (recomputes its ratio)."""
        brew = self.last
        if brew is None:
            raise LookupError("no brew")
        self.coffee_total += correct_dose(brew, dose)
        self._async_changed("updated", brew)
