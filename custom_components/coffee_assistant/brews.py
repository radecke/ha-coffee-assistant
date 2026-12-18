"""Brew history: persistence, totals, bus event, change notifications."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_now

from .brew import BrewConfig, BrewResult, brew_metrics, compute_ratio, correct_dose, main_phase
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
    EVENT_BREW_COMPLETED,
    MAX_STORED_BREWS,
    SIGNAL_BREWS_UPDATED,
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
    metrics.update(
        pressure_metrics(
            brew.get("profile") or [],
            brew["pressure"],
            main_phase(brew.get("profile") or []),
            brew.get("duration"),
        )
    )
    brew["metrics"] = metrics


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


def brew_summary(brew: dict[str, Any]) -> dict[str, Any]:
    """A stored brew without its profile (and pressure points, and the
    measured pump power trace)."""
    summary = {
        k: v for k, v in brew.items() if k not in ("profile", "counted_dose", "pressure")
    }
    if "throttle" in summary:
        summary["throttle"] = light_throttle(summary["throttle"])
    summary["points"] = len(brew.get("profile", ()))
    if "pressure" in brew:
        summary["pressure_points"] = len(brew["pressure"])
    return summary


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


class BrewHistory:
    """Keeps the last brews (with profiles) and running totals per entry."""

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
        self._store = BrewStore(
            hass,
            STORAGE_VERSION,
            STORAGE_KEY.format(entry_id),
            minor_version=STORAGE_MINOR_VERSION,
        )
        self.brews: list[dict[str, Any]] = []  # oldest first
        self.brew_count = 0
        self.coffee_total = 0.0
        self._listeners: list[CALLBACK_TYPE] = []
        self._dirty = False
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

    async def async_load(self) -> None:
        """Load stored brews and totals."""
        data = await self._store.async_load()
        if not data:
            return
        self.brews = [
            b for b in data.get("brews", []) if isinstance(b, dict) and "id" in b
        ][-MAX_STORED_BREWS:]
        bad: list[str] = []
        for brew in self.brews:
            # Stored before 0.3.0b2: what was added to the total so far.
            brew.setdefault("counted_dose", brew.get("dose") or 0.0)
            # Stored before 0.5.0: no bean, no metrics (computed from the
            # profile if there is one).
            brew.setdefault("bean", None)
            if "metrics" in brew or brew.get("method") == METHOD_POUROVER:
                # A pour-over brew has no espresso metrics (peak flow, first
                # drop, ...): none are computed for it, now or later.
                continue
            try:
                metrics = brew_metrics(brew.get("profile") or [])
            except (TypeError, ValueError, IndexError, ZeroDivisionError):
                # A damaged profile never fails the setup: no metrics.
                bad.append(str(brew["id"]))
                continue
            if metrics:
                brew["metrics"] = metrics
        for brew in self.brews:
            # Pressure metrics stored before 1.4.0b6 counted points after the
            # timer stop: recomputed in place from the stored points (same keys).
            if brew.get("method") != METHOD_POUROVER and isinstance(
                brew.get("pressure"), list
            ):
                try:
                    apply_pressure(brew, None)
                except (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError):
                    _LOGGER.debug("Pressure metrics kept for brew %s", brew["id"])
        if bad:
            _LOGGER.warning(
                "Metrics left out for %s stored brew(s) with an unreadable "
                "profile: %s",
                len(bad),
                ", ".join(bad),
            )
        self.brew_count = int(data.get("brew_count", len(self.brews)))
        self.coffee_total = float(data.get("coffee_total", 0.0))
        self._active = data.get("active")
        pour_active = data.get("pour_active")
        self._pour_active = pour_active if isinstance(pour_active, dict) else None
        self.timer_run_ended = bool(data.get("timer_run_ended"))

    @callback
    def set_timer_run_ended(self, ended: bool) -> None:
        """Remember (or forget) that the timer entity's current run belongs to
        a brew the station ended; survives a reload or restart."""
        if ended == self.timer_run_ended:
            return
        self.timer_run_ended = ended
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    def take_active(self) -> dict[str, Any] | None:
        """The brew in progress saved on the last unload (once)."""
        active, self._active = self._active, None
        if active is not None:
            self._dirty = True
            self._store.async_delay_save(self._data_to_save, 1)
        return active

    def take_pour_active(self) -> dict[str, Any] | None:
        """The pour-over run in progress saved on the last unload (once)."""
        active, self._pour_active = self._pour_active, None
        if active is not None:
            self._dirty = True
            self._store.async_delay_save(self._data_to_save, 1)
        return active

    def set_pour_active(self, active: dict[str, Any] | None) -> None:
        """Hand a pour-over run in progress to the next instance."""
        if active is not None or self._pour_active is not None:
            self._dirty = True
        self._pour_active = active

    def set_active(self, active: dict[str, Any] | None) -> None:
        """Hand a brew in progress to the next instance (saved on flush)."""
        if active is not None or self._active is not None:
            self._dirty = True
        self._active = active

    async def async_flush(self) -> None:
        """Write a pending delayed save now (unload/reload within 1 s)."""
        if self._dirty:
            await self._store.async_save(self._data_to_save())

    async def async_remove(self) -> None:
        """Delete the storage file (config entry removed)."""
        await self._store.async_remove()

    @property
    def last(self) -> dict[str, Any] | None:
        """The newest brew, if any."""
        return self.brews[-1] if self.brews else None

    def get(self, brew_id: str) -> dict[str, Any] | None:
        """A stored brew by id."""
        return next((b for b in self.brews if b["id"] == brew_id), None)

    def summaries(self) -> list[dict[str, Any]]:
        """Brew summaries, newest first."""
        return [brew_summary(b) for b in reversed(self.brews)]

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
    def _async_changed(self) -> None:
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)
        for listener in list(self._listeners):
            listener()
        async_dispatcher_send(self.hass, SIGNAL_BREWS_UPDATED.format(self.entry_id))

    def _data_to_save(self) -> dict[str, Any]:
        self._dirty = False
        data: dict[str, Any] = {
            "brews": self.brews,
            "brew_count": self.brew_count,
            "coffee_total": round(self.coffee_total, 1),
        }
        if self._active is not None:
            data["active"] = self._active
        if self._pour_active is not None:
            data["pour_active"] = self._pour_active
        if self.timer_run_ended:
            data["timer_run_ended"] = True
        return data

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
    ) -> dict[str, Any]:
        """Store a finished brew, update totals, fire the bus event.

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
        if metrics := brew_metrics(brew["profile"]):
            brew["metrics"] = metrics
        apply_pressure(brew, pressure)
        apply_relay(brew, relay)
        brew["throttle"] = throttle
        self.brews.append(brew)
        del self.brews[:-MAX_STORED_BREWS]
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
        self.brews.append(brew)
        del self.brews[:-MAX_STORED_BREWS]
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
        self._async_changed()

    def find_start(self, start: str) -> dict[str, Any] | None:
        """The stored brew that started at ``start`` (ISO, as stored)."""
        return next((b for b in reversed(self.brews) if b["start"] == start), None)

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
    ) -> dict[str, Any]:
        brew["duration"] = _duration(result, cut_at)
        if switch_latency is not None:
            brew["switch_latency"] = switch_latency
        brew["yield"] = result.yield_g
        brew["profile"] = [list(p) for p in result.profile]
        if target is not None:
            brew["target"] = target["target"]
            brew["target_source"] = target["target_source"]
        if metrics := brew_metrics(brew["profile"]):
            brew["metrics"] = metrics
        else:
            brew.pop("metrics", None)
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
        self._async_changed()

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
        if self.recipe_hooks is not None:
            self.recipe_hooks.brew_deleted(brew)
        self._async_changed()
        return brew

    @callback
    def async_set_last_dose(self, dose: float) -> None:
        """Correct the newest brew's dose (recomputes its ratio)."""
        brew = self.last
        if brew is None:
            raise LookupError("no brew")
        self.coffee_total += correct_dose(brew, dose)
        self._async_changed()
