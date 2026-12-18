"""Pressure sensor (1.2.0a1): reading, brew capture, metrics.

An optional ``sensor`` entity (device class ``pressure``, e.g. an ESPHome ADC
sensor on the brew line) gives the pump pressure. Everything here is inactive
while the option is empty: no listener, no record field, no live field.

Units: a value is converted to bar with Home Assistant's
``PressureConverter`` from the entity's ``unit_of_measurement``. A unit it
cannot convert (or none) makes the feature inactive and raises a repair
issue; nothing is guessed.

``unavailable``, ``unknown`` and anything that is no finite number are not
knowing: no point, never 0.

Capture (``PressureMonitor``): while a shot may run, from the pump relay
``off -> on`` (or from the brew start, whichever comes first) to the end of
the brew including its tail, every new value (a state change or a state
report of the same value) goes into buckets of PRESSURE_BUCKET s (the mean
of the values in it: pump vibration and ADC noise are averaged, not drawn).
Points are ``[t, bar]``, t in seconds since the brew start like the weight
points (negative before it, as the power trace), at most PRESSURE_MAX_POINTS
(older half thinned beyond). The values of a flush (relay on, no brew) are
dropped when the relay goes off.

Held value: a sensor that reports only on change is silent while the
pressure does not change. As long as the entity shows a number, the last value
holds: the captured curve goes on with it up to now (one point per bucket, the
same storage limits) and the live ``pressure`` shows it.

Loss: the sensor is lost for a shot when the entity shows no number
(unavailable, unknown, no finite number) for PRESSURE_LOST_AFTER s while the
shot runs (``pressure_lost``: the time of the last good value; final for that
shot: nothing recorded after it). The profile run steers on a different rule:
it needs a real value not older than PRESSURE_LOST_AFTER s (``silent_for``);
held points are never a fresh value for it.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import math
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util.unit_conversion import PressureConverter

from .const import (
    CONF_MAX_PRESSURE,
    CONF_PRESSURE_SENSOR,
    DEFAULT_MAX_PRESSURE,
    DOMAIN,
    ISSUE_PRESSURE_UNIT,
    MAX_PRESSURE_MAX,
    MAX_PRESSURE_MIN,
)

_LOGGER = logging.getLogger(__name__)

# Bucket of a stored point (s): fine enough for the overshoot of a 0.1-0.3 s
# loop, coarse enough that 20-60 Hz ADC readings do not fill the store (a
# 40 s shot: 400 points; the weight points are 4 per s).
PRESSURE_BUCKET = 0.1
# Points kept per shot (150 s at the bucket); beyond, the older half is thinned.
PRESSURE_MAX_POINTS = 1500
# For the profile control: a real value older than this is no value to steer
# on, and the run freezes (``silent_for``). For the capture: this long without
# a number (unavailable, unknown, other) while a shot runs: the sensor is lost
# for that shot. A silent sensor that still shows a number is not lost for the
# capture (its last value holds).
PRESSURE_LOST_AFTER = 2.0
# Values before the brew start that are kept (the relay starts before the
# scale timer; the same window as the relay match, ``throttle.RELAY_BEFORE``).
PRESSURE_PRE_MAX = 20.0
# Where the unit of the sensor is not usable (stored in diagnostics).
UNIT_OK = "ok"
UNIT_UNSUPPORTED = "unsupported"
UNIT_MISSING = "missing"


def unit_status(unit: Any) -> str:
    """``UNIT_OK`` when ``unit`` converts to bar (HA's pressure units)."""
    if not unit:
        return UNIT_MISSING
    return UNIT_OK if unit in PressureConverter.VALID_UNITS else UNIT_UNSUPPORTED


def to_bar(value: Any, unit: Any) -> float | None:
    """``value`` in ``unit`` as bar; None when it is no finite number or the
    unit cannot be converted."""
    if unit_status(unit) != UNIT_OK:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if unit != "bar":
        number = PressureConverter.convert(number, unit, "bar")
    return number if math.isfinite(number) else None


def max_pressure_of(options: Any) -> float:
    """The option "Maximum machine pressure" (bar), within its range."""
    try:
        value = float(options.get(CONF_MAX_PRESSURE, DEFAULT_MAX_PRESSURE))
    except (TypeError, ValueError):
        return DEFAULT_MAX_PRESSURE
    if not math.isfinite(value):
        return DEFAULT_MAX_PRESSURE
    return min(MAX_PRESSURE_MAX, max(MAX_PRESSURE_MIN, value))


def sensor_of(options: Any) -> str | None:
    """The configured pressure sensor entity id (None: no pressure feature)."""
    value = options.get(CONF_PRESSURE_SENSOR)
    return value if isinstance(value, str) and value else None


def _bucket_key(now: float) -> int:
    """The bucket of a time. A time within 0.1 ms before a boundary counts
    to the next bucket (float noise of an exact multiple must not flip it)."""
    return math.floor(now / PRESSURE_BUCKET + 1e-3)


def thin(points: list[list[float]]) -> list[list[float]]:
    """Beyond PRESSURE_MAX_POINTS: every second point of the older half goes,
    the ends stay."""
    if len(points) <= PRESSURE_MAX_POINTS:
        return points
    half = len(points) // 2
    return points[:half:2] + points[half:]


def pressure_metrics(
    weight_points: list,
    pressure_points: list,
    main: tuple[float, float] | None,
    until: float | None = None,
) -> dict[str, float | None]:
    """``peak_pressure`` (bar, 1 decimal, the brew up to ``until``, the timer
    stop; None: the whole capture) and
    ``mean_pressure`` (bar, 2 decimals) over the main phase ``main`` (start
    and end time of the weight-based main phase of the mean flow, None when
    it cannot be computed). The mean is time weighted (the points are
    unevenly spaced after a gap) and needs at least two points inside. No
    points: both None."""
    del weight_points  # the main phase comes from the caller (brew_metrics)
    out: dict[str, float | None] = {"peak_pressure": None, "mean_pressure": None}
    if until is not None:
        # After the stop the sensor measures against the valve, not the puck.
        pressure_points = [p for p in pressure_points if float(p[0]) <= until + 1e-9]
    if not pressure_points:
        return out
    out["peak_pressure"] = round(max(float(p[1]) for p in pressure_points), 1)
    if main is None:
        return out
    lo, hi = main
    inside = [p for p in pressure_points if lo - 1e-9 <= float(p[0]) <= hi + 1e-9]
    if len(inside) >= 2 and float(inside[-1][0]) - float(inside[0][0]) > 1e-6:
        area = 0.0
        for a, b in zip(inside, inside[1:], strict=False):
            area += (float(a[1]) + float(b[1])) / 2.0 * (float(b[0]) - float(a[0]))
        out["mean_pressure"] = round(area / (float(inside[-1][0]) - float(inside[0][0])), 2)
    return out


@callback
def async_clear_pressure_unit_issue(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the unit issue of a station (entry removed)."""
    ir.async_delete_issue(hass, DOMAIN, f"{ISSUE_PRESSURE_UNIT}_{entry_id}")


class Session:
    """The pressure points of one shot (absolute times, the brew clock)."""

    def __init__(self, armed_at: float) -> None:
        self.armed_at = armed_at
        self.start: float | None = None  # the brew start, once bound
        self.points: list[list[float]] = []  # finished buckets [t abs, mean]
        self._key: int | None = None
        self._sum = 0.0
        self._n = 0
        self.lost_at: float | None = None  # abs time of the last good value
        self.last_value_at: float | None = None  # a real or held value (abs)
        self.capturing = True
        self._held = False  # the bucket in progress holds a value, no reading

    def add(self, now: float, bar: float) -> None:
        key = _bucket_key(now)
        if self._key is not None and key != self._key:
            self._close()
        if self._held and key == self._key:
            self._sum, self._n = 0.0, 0  # a reading replaces the held value
        self._held = False
        self._key = key
        self._sum += bar
        self._n += 1
        self.last_value_at = now

    def hold(self, now: float, bar: float) -> None:
        """The sensor shows ``bar`` but is silent: the value holds up to
        ``now``. A bucket that has a value is left alone, so a held value
        never fills the store more than a sensor that reports every bucket."""
        key = _bucket_key(now)
        if self._key == key:
            return
        if self._key is not None:
            self._close()
        self._key, self._sum, self._n, self._held = key, bar, 1, True
        self.last_value_at = now

    def _close(self) -> None:
        if self._key is not None and self._n:
            self.points.append(
                [round(self._key * PRESSURE_BUCKET, 2), round(self._sum / self._n, 2)]
            )
            self.points = thin(self.points)
        self._key, self._sum, self._n = None, 0.0, 0
        self._held = False

    def finished(self) -> list[list[float]]:
        """All buckets including the one in progress (not consumed)."""
        points = list(self.points)
        if self._key is not None and self._n:
            points.append([round(self._key * PRESSURE_BUCKET, 2), round(self._sum / self._n, 2)])
        return points

    def closed_before(self, now: float) -> int:
        """Close the bucket in progress if ``now`` is past it."""
        if self._key is not None and _bucket_key(now) != self._key:
            self._close()
        return len(self.points)

    def relative(self, points: list[list[float]]) -> list[list[float]]:
        """``points`` as [t since the brew start, bar] (negative before it,
        not before PRESSURE_PRE_MAX)."""
        start = self.start if self.start is not None else self.armed_at
        return [
            [round(p[0] - start, 2), p[1]]
            for p in points
            if p[0] - start >= -PRESSURE_PRE_MAX
        ]

    def export(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "armed_at": self.armed_at,
            "points": self.finished(),
            "lost_at": self.lost_at,
        }

    @classmethod
    def restore(cls, data: Any) -> Session | None:
        try:
            session = cls(float(data["armed_at"]))
            session.start = None if data.get("start") is None else float(data["start"])
            session.points = [[float(a), float(b)] for a, b in data["points"]]
            lost = data.get("lost_at")
            session.lost_at = None if lost is None else float(lost)
        except (KeyError, TypeError, ValueError):
            return None
        return session


class PressureMonitor:
    """The pressure sensor of a station: the latest reading and the shot's
    capture. ``now_fn`` is the station's brew clock (seconds)."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        options_fn: Callable[[], Any],
        now_fn: Callable[[], float],
        title_fn: Callable[[], str],
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._options_fn = options_fn
        self._now = now_fn
        self._title = title_fn
        self.sensor: str | None = None
        self.max_pressure = DEFAULT_MAX_PRESSURE
        self._unsubs: list[CALLBACK_TYPE] = []
        # The newest usable value (bar) and when it came; ``current_ok``:
        # the entity shows a number now (False: unavailable/unknown/other).
        self.latest: float | None = None
        self.latest_at: float | None = None
        # The number the entity shows now (also one that came before this
        # monitor followed it); None while it shows none. It holds in a
        # silent sensor's capture and in the live value; never steers.
        self.current_bar: float | None = None
        # When the monitor (re)started following the sensor (brew clock):
        # silence is never counted from before it (a reload or an option
        # change within a shot gives the sensor a fresh window, F3).
        self.started_at: float | None = None
        self.current_ok = False
        self.unit_state = UNIT_OK
        self.session: Session | None = None
        self._tracker_active = False
        self._issue_unit: str | None = None
        # Told about every new value (the profile run follows it).
        self.on_value: Callable[[], None] | None = None
        # Told when the feature is switched on or off (sensor or unit changed).
        self.on_change: Callable[[], None] | None = None

    # -------------------------------------------------------------- setup

    @property
    def configured(self) -> bool:
        """A sensor is set (its unit may still be unusable)."""
        return self.sensor is not None

    @property
    def active(self) -> bool:
        """The feature works: a sensor with a convertible unit."""
        return self.sensor is not None and self.unit_state == UNIT_OK

    @callback
    def async_start(self) -> None:
        """Read the options and follow the sensor (again: options change)."""
        self.async_stop()
        options = self._options_fn()
        self.sensor = sensor_of(options)
        self.max_pressure = max_pressure_of(options)
        self.latest = self.latest_at = None
        self.current_bar = None
        self.started_at = self._now()
        self.current_ok = False
        self.unit_state = UNIT_OK
        self._set_issue(None)  # a changed sensor starts clean
        if self.sensor is None:
            self.session = None
            self._changed_feature()
            return
        self._unsubs = [
            async_track_state_change_event(self.hass, [self.sensor], self._changed),
            async_track_state_report_event(self.hass, [self.sensor], self._reported),
        ]
        state = self.hass.states.get(self.sensor)
        if state is not None:
            self._read(state, ingest=False)
        self._changed_feature()

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []

    @callback
    def async_remove_issue(self) -> None:
        self._set_issue(None)

    @callback
    def options_updated(self) -> None:
        """The options changed: follow a new sensor, else nothing happens
        (the reading and a running capture stay)."""
        options = self._options_fn()
        if sensor_of(options) != self.sensor or max_pressure_of(options) != self.max_pressure:
            self.async_start()

    # ------------------------------------------------------------- values

    @callback
    def _changed(self, event: Event[Any]) -> None:
        if (state := event.data.get("new_state")) is not None:
            self._read(state)
        else:
            self._not_knowing()

    @callback
    def _reported(self, event: Event[Any]) -> None:
        if (state := event.data.get("new_state")) is not None:
            self._read(state)

    def _read(self, state: State, ingest: bool = True) -> None:
        """A state of the sensor: a point, or not knowing."""
        unit = state.attributes.get("unit_of_measurement")
        status = unit_status(unit)
        if status != self.unit_state:
            self.unit_state = status
            self._set_issue(unit if status != UNIT_OK else None, status)
            self._changed_feature()
        if status != UNIT_OK or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._not_knowing()
            return
        bar = to_bar(state.state, unit)
        if bar is None:
            self._not_knowing()
            return
        self.current_ok = True
        self.current_bar = bar
        if not ingest:
            return
        now = self._now()
        self.latest, self.latest_at = bar, now
        session = self.session
        if session is not None and session.capturing and session.lost_at is None:
            session.add(now, bar)
        callback_ = self.on_value
        if callback_ is not None:
            try:
                callback_()
            except Exception:  # noqa: BLE001 - the reading never depends on its consumer
                _LOGGER.exception("%s: following the pressure value failed", self.entry_id)

    def _not_knowing(self) -> None:
        """The entity shows no number now. The value that held up to this
        moment is the last good one of the capture."""
        self._hold_capture()
        self.current_ok = False
        self.current_bar = None

    def _hold_capture(self) -> None:
        """Extend the capture with the shown value up to now (silent sensor)."""
        session = self.session
        bar = self.current_bar
        if (
            bar is not None
            and self.current_ok
            and session is not None
            and session.capturing
            and session.lost_at is None
        ):
            session.hold(self._now(), bar)

    def _changed_feature(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - a listener never breaks the monitor
                _LOGGER.exception("%s: pressure change listener failed", self.entry_id)

    @callback
    def _set_issue(self, unit: Any, status: str = UNIT_OK) -> None:
        """Repair issue while the unit cannot be converted."""
        key = None if status == UNIT_OK else f"{status}:{unit}"
        if key == self._issue_unit:
            return
        self._issue_unit = key
        issue_id = f"{ISSUE_PRESSURE_UNIT}_{self.entry_id}"
        if key is None:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_PRESSURE_UNIT,
            translation_placeholders={
                "name": self._title(),
                "entity_id": self.sensor or "",
                "unit": str(unit) if unit else "-",
            },
        )

    def reading(self) -> float | None:
        """The newest value in bar to steer on, None while the entity shows
        no number (unavailable, unknown, other) or none came yet. Whether the
        sensor is lost is ``silent_for`` against PRESSURE_LOST_AFTER."""
        if not self.active or not self.current_ok:
            return None
        return self.latest

    def diagnostics(self) -> dict[str, Any]:
        """The two options and the sensor's state, for the diagnostics."""
        state = self.hass.states.get(self.sensor) if self.sensor else None
        session = self.session
        return {
            "sensor": self.sensor,
            "max_pressure": self.max_pressure,
            "active": self.active,
            "unit_status": self.unit_state,
            "state": None
            if state is None
            else {
                "state": state.state,
                "unit_of_measurement": state.attributes.get("unit_of_measurement"),
                "device_class": state.attributes.get("device_class"),
                "state_class": state.attributes.get("state_class"),
            },
            "latest_bar": self.latest,
            "capture": None
            if session is None
            else {
                "points": len(session.finished()),
                "bound_to_brew": session.start is not None,
                "capturing": session.capturing,
                "lost": self.lost(),
            },
        }

    def now(self) -> float:
        """The brew clock (what ``silent_for`` counts in)."""
        return self._now()

    def silent_for(self, since: float) -> float:
        """Seconds without a value, counted from the newest of the last
        value, ``since`` (the start of what is watched) and the start of
        the monitoring (``started_at``)."""
        ref = since
        if self.latest_at is not None:
            ref = max(ref, self.latest_at)
        if self.started_at is not None:
            ref = max(ref, self.started_at)
        return self._now() - ref

    # ---------------------------------------------------------- capture

    @callback
    def relay_on(self) -> None:
        """The pump relay went on: a shot may start; its values are kept."""
        if not self.active:
            return
        old = self.session
        if old is not None and old.start is not None and self._tracker_active:
            return  # a brew still runs (the relay again within it): it goes on
        self.session = Session(self._now())

    @callback
    def relay_off(self) -> None:
        """The relay went off: without a brew behind it (a flush) the values
        go; a shot's capture goes on with its brew."""
        session = self.session
        if session is not None and session.start is None and not self._tracker_active:
            self.session = None

    @callback
    def brew_state(self, active: bool, start: float | None) -> None:
        """The brew tracker's state after every step: ``start`` while a brew
        is active. A new brew binds the session armed by the relay (within
        PRESSURE_PRE_MAX s before the brew start) or opens its own; its end
        stops the capture (the session stays for ``record``)."""
        self._tracker_active = active
        if not self.active:
            return
        session = self.session
        if active and start is not None:
            if session is None or (session.start is not None and session.start != start):
                session = self.session = Session(start)
            elif session.start is None and start - session.armed_at > PRESSURE_PRE_MAX:
                session = self.session = Session(start)
            session.start = start
            session.capturing = True
        elif session is not None and session.start is not None and session.capturing:
            # The brew ended (a session only armed by the relay goes on).
            self._hold_capture()
            session.closed_before(self._now() + 1.0)
            session.capturing = False

    @callback
    def check(self) -> None:
        """Brew tick: a sensor that shows a number holds its value in the
        capture up to now. The sensor is lost for this shot when it shows no
        number for PRESSURE_LOST_AFTER s (the time of the last good value)."""
        session = self.session
        if (
            not self.active
            or session is None
            or not session.capturing
            or session.lost_at is not None
        ):
            return
        if self.current_ok and self.current_bar is not None:
            self._hold_capture()
            return
        since = session.start if session.start is not None else session.armed_at
        ref = since
        if session.last_value_at is not None:
            ref = max(ref, session.last_value_at)
        if self.started_at is not None:
            ref = max(ref, self.started_at)
        if self._now() - ref > PRESSURE_LOST_AFTER:
            last = session.last_value_at
            session.lost_at = last if last is not None else since
            session.closed_before(self._now() + 1.0)
            _LOGGER.warning(
                "%s: pressure sensor %s lost during the shot (no number for %.0f s)",
                self.entry_id, self.sensor, PRESSURE_LOST_AFTER,
            )

    def lost(self, start: float | None = None) -> float | None:
        """The shot's time (since the brew start) the sensor was lost, else
        None (``start``: the brew, None: the session's)."""
        session = self.session
        if session is None or session.lost_at is None:
            return None
        base = session.start if session.start is not None else session.armed_at
        return round(session.lost_at - base, 2)

    def record(self, start: float | None) -> dict[str, Any] | None:
        """The fields stored with the brew that started at ``start``
        (``pressure``, and ``pressure_lost`` when the sensor was lost); None
        when the feature is not active (no sensor, or a unit that cannot be
        converted). A brew whose session is gone (the sensor was set up
        after it began) has an empty list."""
        if not self.active:
            return None
        session = self.session
        if session is None or start is None or session.start != start:
            return {"pressure": []}
        data: dict[str, Any] = {"pressure": session.relative(session.finished())}
        lost = self.lost()
        if lost is not None:
            data["pressure_lost"] = lost
        return data

    def live(self, start: float | None) -> dict[str, Any] | None:
        """Current values for the live messages (None: feature not active)."""
        if not self.active:
            return None
        session = self.session
        bar = self.current_bar if self.current_ok else None
        return {
            "pressure": None if bar is None else round(bar, 2),
            "pressure_lost": self.lost()
            if session is not None and session.start == start
            else None,
        }

    def live_points(self, start: float | None, after: float | None) -> list[list[float]]:
        """New finished points [t, bar] since the brew start with t > ``after``
        (None: all so far)."""
        session = self.session
        if not self.active or session is None or session.start != start:
            return []
        session.closed_before(self._now())
        rel = session.relative(session.points)
        if after is None:
            return rel
        return [p for p in rel if p[0] > after + 1e-9]

    # ---------------------------------------------------- persistence

    def export(self) -> dict[str, Any] | None:
        """The running shot's capture for the reload hand-over."""
        session = self.session
        if not self.active or session is None or session.start is None:
            return None
        return session.export()

    @callback
    def restore(self, data: Any, start: float | None) -> None:
        """Take over the capture of the brew that continues (``start``)."""
        session = Session.restore(data)
        if session is not None and session.start == start:
            self.session = session  # async_start follows: it keeps it with a sensor
