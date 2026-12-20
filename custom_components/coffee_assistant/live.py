"""Live brew data for the card (pushed while a brew is active).

Messages (sent as events of ``coffee_assistant/subscribe_live``):

- ``live_start``: ``start`` (ISO), ``start_ts`` (epoch s), ``dose`` (dose
  candidate, else the dose set for the brew (1.0.0b8), or null), ``points`` (all points so far), plus the current
  values below. A client subscribing mid-brew gets this first, with every
  point recorded so far.
- ``live_points``: ``points`` (only new ``[t, weight, flow]``, t = seconds
  since start), plus current values. Coalesced to the brew tick (0.25 s),
  never one message per BLE frame. ``replace_from`` (0.7.0b6, seconds or
  null): frames that came late (a backlog, or a bunch) were placed back
  at their scale time after points from there had been sent; the client
  first drops its points with ``t >= replace_from``, then appends
  ``points`` (which then start at ``replace_from``). Only for that:
  nothing else is changed after it was sent.
- ``live_end``: ``brew_id`` + ``brew`` (summary) when stored, otherwise
  ``reason`` (``too_short`` / ``low_yield`` / ``no_samples`` / ``unloaded``)
  and an English ``detail``.
- ``live_idle``: sent once on subscribe when no brew is active.
- ``live_ready``: ``ready`` (bool), the state of the "Prepare brew" switch,
  ``dose`` (dose the next brew would get, or None; resent when it changes)
  (brew about to start: the card shows an empty live chart). Sent on
  subscribe right after ``live_start`` / ``live_idle``, and whenever the
  switch changes. When a brew ends, ``ready: false`` comes just before its
  ``live_end``. ``basic_mode`` (bool): the station's scale is made of plain
  entities (no scale timer): the auto-stop is less precise, the card says so.

- ``live_pour`` (1.1.0, additive): the pour-over flow's whole state while a
  pour-over recipe is chosen (``pourover.PourSession.state``: ``phase``
  ``ready`` / ``dose`` / ``running`` / ``done``, the steps, target, flow ...),
  plus ``brew_id`` once the run was stored. Sent on subscribe (after
  ``live_ready``) when a pour-over recipe is chosen, on every phase change
  and, while the state changes, at the brew tick (0.25 s). ``phase: "idle"``
  (once) when the recipe is no pour-over recipe any more. A pour-over run
  sends no ``live_start`` / ``live_points`` / ``live_end``: the card builds
  its view from ``live_pour`` alone.

Pressure (1.2.0a1, only with a pressure sensor set in the options and a unit that converts to bar; the keys
are absent otherwise): ``live_start`` and ``live_points`` carry
``pressure_points`` (``[t, bar]``, t = seconds since the brew start, negative
before it; ``live_start`` all sent so far, ``live_points`` the new ones, whole
0.1 s buckets), ``live_start`` also ``max_pressure`` (the option, bar). Every
message with current values carries ``pressure`` (bar now, null while the
sensor shows no number) and ``pressure_lost`` (s since the brew start of the
last good value once the sensor was lost for this brew, else null).

Delta format (1.2.0a3, only the changes go out; ``live_start`` also carries
``live_format: 2``): ``power_points`` (new ``[t, %]`` points of the pump
power trace in profile time) with ``power_reset`` (true: the client drops its
list and takes ``power_points`` as the whole - always in ``live_start``, later
only when the trace was thinned or its offset changed), ``measured_points`` / ``measured_reset`` (1.3.1, additive: the
pump power the device reports, same rules, only for a pump device with a
``Controller power`` sensor; the card draws it instead of ``power_points``),
``flow_phases``,
``pressure_phases`` and ``profile_phases`` (1.4.4, additive; whole lists, only
when they changed and in ``live_start``; ``profile_phases`` is the list of
phase changes of the profile run, every entry ``[t, index, name, reason]``,
in the format and time base of the stored ``throttle.phases``: ``t`` in s
since the timer start, rounded to 0.01, negative before it; the last entry of
a finished profile has ``name`` null and ``reason`` ``end``; ``[]`` without a
profile run; with one it is filled in every mode, also ``observe`` and with a
pump device), and
``profile_phase_count`` (int, same rules: the number of phases of the running
profile, so a client knows how many phases will come; absent without a
profile run), ``open_point`` (``[t, weight, flow]`` of the still open
0.25 s bucket, provisional, replaced by every message, or null). ``throttle``
carries the other fields only; in a compact stream (no legacy fields) the
values that did not change since the last message are left out (``throttle``,
``target``, ``target_source``, ``timer``, ``phase``, ``stop``, ``cut``,
``pressure_lost``: absent = unchanged) and ``replace_from`` is absent when
null; with ``const.LIVE_LEGACY_TRACES`` (until the
card reads the deltas) it also carries ``power``/``flow_phases``/
``pressure_phases`` as before 1.2.0a3.

Current values: ``weight``, ``flow``, ``timer`` (scale), ``elapsed`` (s since
start; frozen at the stop once the timer stopped), ``phase`` (``brewing`` /
``tail`` / ``parked``), ``stop`` (s since start of the timer stop, or null).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .brew import PROFILE_RESOLUTION, BrewTracker
from .pressure import PressureMonitor

LIVE_FORMAT = 2
# Current values a compact stream sends only when they changed (an absent
# key means "unchanged"; ``replace_from`` absent means null).
_COMPACT_KEYS = (
    "throttle", "target", "target_source", "timer", "phase", "stop", "cut",
    "pressure_lost",
)

LIVE_START = "live_start"
LIVE_POINTS = "live_points"
LIVE_END = "live_end"
LIVE_IDLE = "live_idle"
LIVE_READY = "live_ready"
LIVE_POUR = "live_pour"


class LiveBrew:
    """Points and current values of the active brew, as sent so far."""

    def __init__(
        self,
        tracker: BrewTracker,
        target_fn: Callable[[float, float | None], dict[str, Any] | None]
        | None = None,
        cut_fn: Callable[[float], float | None] | None = None,
        throttle_fn: Callable[[float], dict[str, Any] | None] | None = None,
        dose_fn: Callable[[float | None, float | None], float | None]
        | None = None,
        pressure: PressureMonitor | None = None,
        traces_fn: Callable[[float], Any] | None = None,
        compact: bool = False,
    ) -> None:
        """Start following the tracker's active brew.

        ``target_fn(start, dose)`` gives the auto-stop target shown with the
        live values (``target``, ``target_source``; None = auto-stop off);
        ``cut_fn(start)`` the seconds to the auto-stop cut (pump off), where
        the brew time stops while the weighing goes on; ``throttle_fn(start)``
        the pump throttle's live values (``throttle``: relay offset, first
        drop in shot time, target time, power trace in profile time, ...;
        None without a relay start); ``dose_fn(weighed, start)`` the dose the
        brew uses (1.0.0b8: the weighed one, else the dose set for it).
        ``traces_fn(start)`` (1.2.0a3): the throttle's live traces
        (``throttle.LiveTraces``: references to the power trace and the phase
        records) for the delta fields; None = no delta fields.
        """
        assert tracker.start is not None
        self.start: float = tracker.start
        self.dose = tracker.dose_candidate
        if dose_fn is not None:
            self.dose = dose_fn(self.dose, self.start)
        self._target_fn = target_fn
        self._cut_fn = cut_fn
        self._throttle_fn = throttle_fn
        self.points: list[list[float]] = []
        self._keys: list[int] = []  # bucket key of each point
        self._key = -1
        self._last_current: dict[str, Any] | None = None
        # Pressure sensor (1.2.0a1): None or not configured = no pressure keys.
        self._pressure = pressure if pressure is not None and pressure.active else None
        self._pressure_t: float | None = None  # t of the last point sent
        # Delta state (1.2.0a3): how much of the power trace was sent, which
        # list and offset it was, and the phase records as last sent.
        self._traces_fn = traces_fn
        # compact: ``throttle``, ``target`` and ``target_source`` go out only
        # when they changed (the client keeps its last ones).
        self._compact = compact
        self._last_open: list[float] | None = None
        self._power_ref: list | None = None
        self._power_sent = 0
        self._power_offset = 0.0
        self._measured_ref: list | None = None
        self._measured_sent = 0
        self._phases_sent: dict[str, list] = {}

    def _measured_delta(self, advance: bool) -> dict[str, Any]:
        """``measured_points`` / ``measured_reset``: the measured pump power
        (``Controller power``), same rules as the power trace, already in
        profile time. Nothing without that sensor."""
        traces = self._traces_fn(self.start) if self._traces_fn else None
        trace = None if traces is None else traces.measured
        if trace is None:
            return {}
        if not advance:
            if self._measured_ref is None:
                return {}
            return {
                "measured_points": [list(p) for p in self._measured_ref[: self._measured_sent]],
                "measured_reset": True,
            }
        reset = trace is not self._measured_ref or len(trace) < self._measured_sent
        first = self._measured_ref is None
        start = 0 if reset or first else self._measured_sent
        new = [list(p) for p in trace[start:]]
        self._measured_ref, self._measured_sent = trace, len(trace)
        if reset or first:
            return {"measured_points": new, "measured_reset": True}
        return {"measured_points": new} if new else {}

    def _power_delta(self, advance: bool) -> dict[str, Any]:
        """``power_points`` / ``power_reset`` (module doc). ``advance``: the
        stream moves on; else (a late subscriber) what was sent is returned
        whole."""
        traces = self._traces_fn(self.start) if self._traces_fn else None
        if traces is None or traces.power is None:
            return {}
        trace, offset = traces.power, traces.offset

        def shifted(points: list) -> list[list[float]]:
            return [[round(t - offset, 2) if offset else t, p] for t, p in points]

        if not advance:
            if self._power_ref is None:
                return {"power_points": [], "power_reset": True}
            sent = self._power_ref[: self._power_sent]
            return {"power_points": shifted(sent), "power_reset": True}
        reset = (
            trace is not self._power_ref
            or offset != self._power_offset
            or len(trace) < self._power_sent
        )
        first = self._power_ref is None
        start = 0 if reset or first else self._power_sent
        new = shifted(trace[start:])
        self._power_ref, self._power_sent, self._power_offset = trace, len(trace), offset
        if reset or first:
            return {"power_points": new, "power_reset": True}
        return {"power_points": new} if new else {}

    def _phase_delta(self, advance: bool, full: bool) -> dict[str, Any]:
        """``flow_phases`` / ``pressure_phases`` / ``profile_phases`` (and the
        ``profile_phase_count`` number): whole values when changed (``full``: always, ``live_start``)."""
        traces = self._traces_fn(self.start) if self._traces_fn else None
        if traces is None:
            return {}
        out: dict[str, Any] = {}
        for key, value in (
            ("flow_phases", traces.flow_phases),
            ("pressure_phases", traces.pressure_phases),
            ("profile_phases", traces.phases),
            ("profile_phase_count", traces.phase_count),
        ):
            if value is None:
                continue
            if not advance:
                if key in self._phases_sent:
                    out[key] = self._phases_sent[key]
                continue
            if full or self._phases_sent.get(key) != value:
                if not isinstance(value, list):
                    self._phases_sent[key] = out[key] = value
                    continue
                copy = [dict(e) if isinstance(e, dict) else list(e) for e in value]
                self._phases_sent[key] = copy
                out[key] = [dict(e) if isinstance(e, dict) else list(e) for e in value]
        return out

    def _open_point(self, tracker: BrewTracker) -> list[float] | None:
        point = tracker.live_open_point(self._key)
        if point is None:
            return None
        t, w, f = point
        return [round(t, 2), round(w, 1), round(f, 1)]

    def _pressure_keys(self) -> dict[str, Any]:
        if self._pressure is None:
            return {}
        return self._pressure.live(self.start) or {}

    def _collect_pressure(self) -> list[list[float]]:
        """New pressure points (and remember how far they were sent)."""
        if self._pressure is None:
            return []
        new = self._pressure.live_points(self.start, self._pressure_t)
        if new:
            self._pressure_t = new[-1][0]
        return new

    def _current(self, tracker: BrewTracker, now: float) -> dict[str, Any]:
        sample = tracker.last_sample
        stop = tracker.stop_elapsed
        cut = self._cut_fn(self.start) if self._cut_fn else None
        if cut is not None:
            elapsed = cut  # brew time ends at the cut (pump off)
        else:
            elapsed = stop if stop is not None else max(0.0, now - self.start)
        weight = flow = timer = None
        if sample is not None and sample[0] >= self.start - 10:
            _, weight, flow, timer = sample
            weight = round(weight, 1)
            flow = round(flow, 1)
        target = self._target_fn(self.start, self.dose) if self._target_fn else None
        return {
            "weight": weight,
            "flow": flow,
            "timer": timer,
            "elapsed": round(elapsed, 1),
            "phase": tracker.state,
            "stop": stop,
            "cut": cut,
            "target": target["target"] if target else None,
            "target_source": target["target_source"] if target else None,
            "throttle": self._throttle_fn(self.start) if self._throttle_fn else None,
            **self._pressure_keys(),
        }

    def _collect(
        self, tracker: BrewTracker
    ) -> tuple[list[list[float]], float | None]:
        """New points, and ``replace_from`` when sent points were revised."""
        replace_from: float | None = None
        revised = tracker.pop_revision()
        if revised is not None and revised <= self._key:
            # Drop by the rounded t the client compares: a kept point must
            # round below the cut, so step back over points that round onto it.
            key = revised
            while any(
                k < key and p[0] >= round(key * PROFILE_RESOLUTION, 2)
                for k, p in zip(self._keys, self.points)
            ):
                key -= 1
            replace_from = round(key * PROFILE_RESOLUTION, 2)
            keep = [i for i, p in enumerate(self.points) if p[0] < replace_from]
            self.points = [self.points[i] for i in keep]
            self._keys = [self._keys[i] for i in keep]
            self._key = key - 1
        new, self._key = tracker.live_points_since(self._key)
        rounded = [[round(t, 2), round(w, 1), round(f, 1)] for t, w, f in new]
        self.points.extend(rounded)
        self._keys.extend(int(t / PROFILE_RESOLUTION) for t, _, _ in new)
        return rounded, replace_from

    def start_message(self, tracker: BrewTracker, now: float) -> dict[str, Any]:
        """``live_start`` with everything recorded so far (collects first)."""
        self._collect(tracker)
        pressure = self._collect_pressure()
        current = self._current(tracker, now)
        self._last_current = current
        return {
            "type": LIVE_START,
            "start": datetime.fromtimestamp(self.start, UTC).isoformat(),
            "start_ts": self.start,
            "dose": self.dose,
            "points": list(self.points),
            **self._pressure_start(pressure),
            **self._delta_start(tracker),
            **current,
        }

    def _delta_start(self, tracker: BrewTracker) -> dict[str, Any]:
        self._last_open = self._open_point(tracker)
        if self._traces_fn is None:
            return {"live_format": LIVE_FORMAT, "open_point": self._last_open}
        return {
            "live_format": LIVE_FORMAT,
            **self._power_delta(True),
            **self._measured_delta(True),
            **self._phase_delta(True, True),
            "open_point": self._last_open,
        }

    def _pressure_start(self, points: list[list[float]]) -> dict[str, Any]:
        if self._pressure is None:
            return {}
        return {
            "pressure_points": points,
            "max_pressure": self._pressure.max_pressure,
        }

    def snapshot(self, tracker: BrewTracker, now: float) -> dict[str, Any]:
        """``live_start`` for a late subscriber (does not advance the stream)."""
        return {
            "type": LIVE_START,
            "start": datetime.fromtimestamp(self.start, UTC).isoformat(),
            "start_ts": self.start,
            "dose": self.dose,
            "points": list(self.points),
            **self._pressure_start(self._pressure_sent()),
            "live_format": LIVE_FORMAT,
            **({} if self._traces_fn is None else self._power_delta(False)),
            **({} if self._traces_fn is None else self._measured_delta(False)),
            **({} if self._traces_fn is None else self._phase_delta(False, False)),
            "open_point": self._open_point(tracker),
            **(self._last_current or self._current(tracker, now)),
        }

    def _pressure_sent(self) -> list[list[float]]:
        """The pressure points the stream has sent so far (a late subscriber
        gets exactly those, the stream goes on after them)."""
        if self._pressure is None or self._pressure_t is None:
            return []
        return [
            p
            for p in self._pressure.live_points(self.start, None)
            if p[0] <= self._pressure_t + 1e-9
        ]

    def update_message(
        self, tracker: BrewTracker, now: float
    ) -> dict[str, Any] | None:
        """``live_points`` with new points, or None if nothing changed."""
        points, replace_from = self._collect(tracker)
        pressure = self._collect_pressure()
        current = self._current(tracker, now)
        power = self._power_delta(True) if self._traces_fn else {}
        power = {**power, **(self._measured_delta(True) if self._traces_fn else {})}
        phases = self._phase_delta(True, False) if self._traces_fn else {}
        open_point = self._open_point(tracker)
        if (
            not points
            and replace_from is None
            and not pressure
            and not power
            and not phases
            and open_point == self._last_open
            and current == self._last_current
        ):
            return None
        shown = current
        if self._compact and self._last_current is not None:
            shown = {
                k: v
                for k, v in current.items()
                if k not in _COMPACT_KEYS or v != self._last_current.get(k)
            }
        self._last_current = current
        self._last_open = open_point
        return {
            "type": LIVE_POINTS,
            "points": points,
            **({} if self._compact and replace_from is None else {"replace_from": replace_from}),
            **({"pressure_points": pressure} if self._pressure is not None else {}),
            **power,
            **phases,
            "open_point": open_point,
            **shown,
        }


def end_message(
    brew: dict[str, Any] | None = None,
    reason: str | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    """``live_end``: the stored brew, or why nothing was stored."""
    return {
        "type": LIVE_END,
        "brew_id": brew["id"] if brew else None,
        "brew": brew,
        "reason": reason,
        "detail": detail,
    }


def ready_message(
    ready: bool,
    dose: float | None = None,
    target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """``live_ready``: whether a brew is about to start (switch state), with
    the dose the next brew would get (None when no dose plateau is known)
    and the auto-stop target it would get (None when the auto-stop is off)."""
    target = target if ready else None
    return {
        "type": LIVE_READY,
        "ready": ready,
        "dose": dose if ready else None,
        "target": target["target"] if target else None,
        "target_source": target["target_source"] if target else None,
    }


def pour_message(state: dict[str, Any], brew_id: str | None = None) -> dict[str, Any]:
    """``live_pour``: the pour-over state (``PourSession.state``) and the id
    of the stored brew once the run ended and was stored."""
    return {"type": LIVE_POUR, **state, "brew_id": brew_id}
