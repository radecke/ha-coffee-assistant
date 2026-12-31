"""What the analysis panel shows of a brew: metrics, phases, the profile
version and the row of the index. Pure functions (no I/O).

Rule for every value: without a basis it is None, never 0.
"""

from __future__ import annotations

from bisect import bisect_left
import hashlib
import json
from statistics import median
from typing import Any

from .brew import brew_metrics, evaluated_points, jump_index, monotone_weights
from .pourover_profiles import METHOD_ESPRESSO, METHOD_POUROVER
from .profiles import (
    PARAM_ALLONGE_FLOW,
    PARAM_FIELD_DURATION,
    PARAM_FIELD_FLOW,
    PARAM_FIELD_POWER,
    PARAM_FIELD_PRESSURE,
    PARAM_STANDARD_POWER,
    PARAM_TARGET_TIME,
    PHASE_NAMES,
    TARGET_FLOW,
    TARGET_PRESSURE,
    TARGET_RATIO,
    TARGET_VOLUMETRIC,
    TRANSITION_INSTANT,
    Profile,
    display_name,
    language_of,
    manual_stop,
    own_param_spec,
    own_param_value,
    stop_exits,
    stop_param_keys,
)

# Version of the computed part: a brew with an older one is computed again.
ANALYSIS_VERSION = 3

EXISTING_METRICS = (
    "first_drop", "peak_flow", "mean_flow", "flow_cv",
    "peak_pressure", "mean_pressure",
)
NEW_METRICS = (
    "target_deviation", "drip", "time_to_peak_pressure", "end_pressure",
    "resistance", "resistance_drop", "profile_deviation",
)

# Puck resistance (bar per g/s): from this long after the first drop, only
# where the scale flow is above this (below it the quotient is noise), capped.
RESISTANCE_AFTER_DROP = 4.0  # s
RESISTANCE_MIN_FLOW = 0.4  # g/s
RESISTANCE_MAX = 8.0
# Two pressure points further apart than this are a gap: no value between.
PRESSURE_GAP = 1.5  # s
# The last value may be this old at the stop.
END_GAP = 1.5  # s
# More than this after the stop is not drip but something put on the scale or
# taken off (a second cup): the final weight says nothing then.
DRIP_MAX = 15.0  # g
# The settling time of the last phase that is not held against the profile.
DEVIATION_SETTLE = 8.0  # s

_VALUE_NAMES = {
    PARAM_FIELD_POWER: ("Power", "Leistung"),
    PARAM_FIELD_FLOW: ("Flow", "Fluss"),
    PARAM_FIELD_PRESSURE: ("Pressure", "Druck"),
    PARAM_FIELD_DURATION: ("Time", "Zeit"),
    TARGET_VOLUMETRIC: ("Weight exit", "Wechsel bei Gewicht"),
    TARGET_FLOW: ("Flow exit", "Wechsel bei Fluss"),
    TARGET_PRESSURE: ("Pressure exit", "Wechsel bei Druck"),
    TARGET_RATIO: ("Ratio exit", "Wechsel bei Verhältnis"),
}
_BUILTIN_VALUES = {
    PARAM_STANDARD_POWER: (("Pump power", "Pumpenleistung"), "%"),
    PARAM_ALLONGE_FLOW: (("Flow", "Fluss"), "g/s"),
    PARAM_TARGET_TIME: (("Target time", "Zielzeit"), "s"),
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _word(pair: tuple[str, str], language: str | None) -> str:
    return pair[1] if language_of(language) == "de" else pair[0]


def _hash(data: Any) -> str:
    text = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


# ------------------------------------------------------------------ profiles


def profile_facts(
    profile: Profile, language: str | None, params: dict[str, float] | None = None
) -> dict[str, Any]:
    """What is kept of the pump profile a brew runs with (decision D2).

    ``rev`` is the hash of the definition without name and description and
    with the adjustable values left out: those are the brew's ``values``, and
    renaming is no new version.
    """
    neutral = [
        {
            "name": p.name,
            "duration": p.duration,
            "time_exit": p.time_exit,
            "power": p.power,
            "flow": p.flow,
            "pause": p.pause,
            "pressure": p.pressure,
            "flow_limit": p.flow_limit,
            "cap": p.pressure_cap,
            "transition": p.transition,
            "transition_duration": p.transition_duration,
            "targets": [[t.type, t.operator, t.value] for t in p.targets],
        }
        for p in profile.phases
    ]
    for param in profile.own_params:
        if param.phase >= len(neutral):
            continue
        entry = neutral[param.phase]
        if param.field.startswith("targets["):
            n = int(param.field[len("targets["):].split("]")[0])
            if n < len(entry["targets"]):
                entry["targets"][n][2] = None
        else:
            entry[param.field] = None
    if PARAM_STANDARD_POWER in profile.x_params:
        for entry in neutral:
            entry["power"] = None
    if PARAM_ALLONGE_FLOW in profile.x_params:
        for entry in neutral:
            entry["flow"] = None if entry["flow"] is None else "x"

    values: list[dict[str, Any]] = []
    # Only the value of the first stop exit is the set target; further stop
    # exits are values like any other, so they still separate groups.
    exits = stop_exits(profile)
    target_key = None
    for key in stop_param_keys(profile):
        field = next(p.field for p in profile.own_params if p.key == key)
        if int(field[len("targets["):].split("]")[0]) == profile.phases[-1].targets.index(exits[0]):
            target_key = key
    target_value = None
    for param in profile.own_params:
        value = own_param_value(profile, param)
        if value is None:
            continue
        spec = own_param_spec(profile, param)
        kind = spec.get("target_type") or param.field
        name = profile.phases[param.phase].name
        if profile.builtin and name in PHASE_NAMES:
            name = _word((PHASE_NAMES[name]["en"], PHASE_NAMES[name]["de"]), language)
        item = {
            "key": param.key,
            "label": f"{name}: {_word(_VALUE_NAMES[kind], language)}",
            "value": value,
            "unit": spec.get("unit"),
        }
        if param.key == target_key:
            target_value = item
        else:
            values.append(item)
    if not profile.own_params:
        for key in profile.x_params:
            value: float | None = None
            if key == PARAM_STANDARD_POWER:
                value = profile.phases[0].power
            elif key == PARAM_ALLONGE_FLOW:
                value = next((p.flow for p in profile.phases if p.flow is not None), None)
            elif params is not None:
                value = params.get(key)
            if value is None or key not in _BUILTIN_VALUES:
                continue
            names, unit = _BUILTIN_VALUES[key]
            values.append({"key": key, "label": _word(names, language), "value": value, "unit": unit})

    phases = []
    for p in profile.phases:
        if p.pause:
            kind, setpoint, unit = "pause", None, None
        elif p.pressure is not None:
            kind, setpoint, unit = "pressure", p.pressure, "bar"
        elif p.flow is not None:
            kind, setpoint, unit = "flow", p.flow, "g/s"
        else:
            kind, setpoint, unit = "power", p.power, "%"
        ramp = p.transition != TRANSITION_INSTANT and p.transition_duration > 0
        phases.append(
            {
                "name": p.name,
                "type": kind,
                "setpoint": setpoint,
                "unit": unit,
                "cap": p.pressure_cap,
                "ramp": ramp,
                "ramp_s": p.transition_duration if ramp else 0.0,
            }
        )
    return {
        "id": profile.id or profile.label,
        "label": profile.label,
        "builtin": profile.builtin,
        "rev": _hash({"phases": neutral, "throttle": profile.throttle}),
        "definition": profile.to_json(),
        "phases": phases,
        "values": values,
        # For a brew without a set target (no machine switch), where the
        # first stop exit is a setting like the others.
        "target_value": target_value,
        "exits": [[t.type, t.value] for t in exits],
        "manual": manual_stop(profile),
    }


def pour_facts(profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """``profile_facts`` for a pour-over profile: ratio and temperature are
    values of the brew, the name is no part of the version."""
    if not profile:
        return None
    definition = {k: v for k, v in profile.items() if k not in ("id", "name", "builtin")}
    neutral = {k: v for k, v in definition.items() if k not in ("ratio", "temperature")}
    return {
        "id": profile.get("id"),
        "label": profile.get("name"),
        "builtin": False,
        "rev": _hash(neutral),
        "definition": definition,
    }


def set_target(
    facts: dict[str, Any] | None, ratio: float | None
) -> dict[str, Any] | None:
    """The target as set at the start: the profile's first stop exit in the
    order of the definition (never the one the weighed dose reaches first,
    that would split equal shots), else the ratio; None for a profile stopped
    by hand and without a target. ``ratio`` None: no machine switch."""
    if ratio is None:
        return None
    if facts is not None:
        if facts.get("manual"):
            return None
        exits = facts.get("exits") or []
        if exits:
            kind, value = exits[0]
            return {"type": "ratio" if kind == TARGET_RATIO else "yield", "value": value}
    if ratio > 0:
        return {"type": "ratio", "value": ratio}
    return None


# ------------------------------------------------------------------ curves


class _Series:
    """Time ordered (t, value) points with linear interpolation."""

    def __init__(self, points: list, column: int = 1) -> None:
        self.t: list[float] = []
        self.v: list[float] = []
        for point in points or []:
            try:
                t, v = float(point[0]), float(point[column])
            except (TypeError, ValueError, IndexError):
                continue
            if t != t or v != v or (self.t and t < self.t[-1]):
                continue
            self.t.append(t)
            self.v.append(v)

    def at(self, t: float, gap: float | None = None) -> float | None:
        """The value at ``t``; None outside the points (or across a gap)."""
        if not self.t:
            return None
        i = bisect_left(self.t, t)
        if i < len(self.t) and self.t[i] == t:
            return self.v[i]
        if i == 0 or i == len(self.t):
            return None
        a, b = self.t[i - 1], self.t[i]
        if gap is not None and b - a > gap:
            return None
        return self.v[i - 1] + (self.v[i] - self.v[i - 1]) * (t - a) / (b - a)


def _weights(profile: list) -> _Series:
    series = _Series(profile)
    series.v = monotone_weights(series.v)
    return series


def _mean_in(series: _Series, lo: float, hi: float) -> float | None:
    """Time weighted mean over [lo, hi]; None with less than two points or
    when they cover under half of it."""
    inside = [(t, v) for t, v in zip(series.t, series.v) if lo - 1e-9 <= t <= hi + 1e-9]
    if len(inside) < 2:
        return None
    span = inside[-1][0] - inside[0][0]
    if span <= 1e-6 or span < (hi - lo) * 0.5:
        return None
    area = sum(
        (a[1] + b[1]) / 2 * (b[0] - a[0]) for a, b in zip(inside, inside[1:], strict=False)
    )
    return round(area / span, 2)


def evaluated_curves(
    brew: dict[str, Any], curves: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The curves as metrics and clients see them (``evaluated_points``); the
    stored ones stay complete."""
    if curves is None or brew.get("method") == METHOD_POUROVER:
        return curves
    profile = curves.get("profile")
    duration = brew.get("duration")
    counted = evaluated_points(profile, duration)
    if counted is profile:
        return curves
    index = jump_index(profile, duration)
    end = None if index is None else profile[index][0]

    def before(points: Any) -> Any:
        if end is None:
            return points
        try:
            return [p for p in points if p[0] < end]
        except (TypeError, IndexError, KeyError):
            return points

    return {
        key: counted if key == "profile" else before(value)
        for key, value in curves.items()
    }


def resistance_points(
    profile: list, pressure: list | None, first_drop: float | None, duration: float | None
) -> list[list[float]] | None:
    """[[t, bar per g/s]] of the extraction: the one definition for the chart
    and the median. None without pressure points or a first drop."""
    if not pressure or not profile or not _is_number(first_drop) or not _is_number(duration):
        return None
    press = _Series(pressure)
    out: list[list[float]] = []
    for point in profile:
        try:
            t, flow = float(point[0]), float(point[2])
        except (TypeError, ValueError, IndexError):
            continue
        if not first_drop + RESISTANCE_AFTER_DROP < t <= duration or flow <= RESISTANCE_MIN_FLOW:
            continue
        bar = press.at(t, PRESSURE_GAP)
        if bar is None:
            continue
        out.append([round(t, 2), round(min(RESISTANCE_MAX, max(0.0, bar) / flow), 3)])
    return out


def _target_of(brew: dict[str, Any]) -> float | None:
    if brew.get("method") == METHOD_POUROVER:
        pours = brew.get("pours")
        target = pours[-1].get("target") if pours and isinstance(pours[-1], dict) else None
    else:
        target = brew.get("target")
    return target if _is_number(target) and target > 0 else None


# The pump may still run this long into a phase: the time to switch off.
PAUSE_SWITCH = 0.5  # s
# The trace of the measured power ends when it has this many points.
MEASURED_FULL = 1500


def _pump_off(trace: Any, start: float, end: float) -> bool:
    """The measured pump power (``[[t, %]]``, one point per change) was 0 for
    the whole of [start, end]. False without a measurement."""
    lo = start + PAUSE_SWITCH
    if not isinstance(trace, list) or end <= lo:
        return False
    value: float | None = None
    for point in trace:
        try:
            t, power = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError, KeyError):
            return False
        if t <= lo:
            value = power
        elif t < end and power != 0:
            return False
    if value != 0:
        return False
    return len(trace) < MEASURED_FULL or float(trace[-1][0]) >= end


def phases(
    brew: dict[str, Any], facts: dict[str, Any] | None, curves: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """The phases the brew went through, from its throttle record; type and
    set values from the profile kept at the start, or, for older brews, only
    what the record itself proves."""
    throttle = brew.get("throttle")
    entries = throttle.get("phases") if isinstance(throttle, dict) else None
    if not isinstance(entries, list):
        # A profile of one phase keeps no list of phases: it ran from the
        # pump start to the end.
        only = (facts or {}).get("phases") or []
        if len(only) != 1 or not isinstance(throttle, dict):
            return []
        offset = brew.get("relay_offset")
        start = -offset if _is_number(offset) else 0.0
        entries = [[start, 0, only[0]["name"], None]]
    rows = sorted(
        (e for e in entries if isinstance(e, list) and len(e) >= 4 and _is_number(e[0])),
        key=lambda e: e[0],
    )
    defs = (facts or {}).get("phases") or []
    proven: dict[int, tuple[str, float | None, str]] = {}
    for key, kind, unit, value_key in (
        ("flow_phases", "flow", "g/s", "target_flow"),
        ("pressure_phases", "pressure", "bar", "target"),
    ):
        for item in throttle.get(key) or []:
            if isinstance(item, dict) and isinstance(item.get("phase"), int):
                proven[item["phase"]] = (kind, item.get(value_key), unit)
    measured = (curves or {}).get("power_measured")
    weights = _weights((curves or {}).get("profile") or [])
    press = _Series((curves or {}).get("pressure") or [])
    duration = brew.get("duration")
    out: list[dict[str, Any]] = []
    for i, (start, index, name, _reason) in enumerate((e[:4] for e in rows)):
        if not isinstance(name, str) or not isinstance(index, int):
            continue
        following = rows[i + 1] if i + 1 < len(rows) else None
        end = following[0] if following else duration if _is_number(duration) else None
        definition = defs[index] if 0 <= index < len(defs) else None
        kind = setpoint = unit = cap = ramp = None
        if definition:
            kind, setpoint, unit = definition["type"], definition["setpoint"], definition["unit"]
            cap, ramp = definition["cap"], definition["ramp"]
        elif index in proven:
            kind, setpoint, unit = proven[index]
        span = end - start if end is not None and end >= start else None
        water = pressure = None
        if end is not None and span is not None:
            # A phase that began before the timer: the cup is as at its start.
            lo = max(start, weights.t[0]) if weights.t else start
            first = weights.at(lo)
            last = weights.at(min(end, weights.t[-1])) if weights.t else None
            if first is not None and last is not None and end <= weights.t[-1] + 1.0:
                water = round(max(0.0, last - first), 1)
            pressure = _mean_in(press, start, end)
        if kind is None and end is not None and _pump_off(measured, start, end):
            kind = "pause"
        out.append(
            {
                "index": index,
                "name": name,
                "type": kind,
                "setpoint": setpoint,
                "unit": unit,
                "cap": cap,
                "ramp": ramp,
                "start": round(start, 2),
                "duration": None if span is None else round(span, 1),
                "water": water,
                "mean_pressure": pressure,
                "exit": following[3] if following else None,
            }
        )
    return out


def _profile_deviation(
    brew: dict[str, Any], facts: dict[str, Any], curves: dict[str, Any]
) -> dict[str, Any] | None:
    """Mean distance from the set flow or pressure in the profile's last
    phase, after it has settled; None unless the pump was controlled and the
    shot got there."""
    throttle = brew.get("throttle")
    defs = facts.get("phases") or []
    duration = brew.get("duration")
    if not isinstance(throttle, dict) or throttle.get("controlled") is not True:
        return None
    if not defs or not _is_number(duration):
        return None
    last = len(defs) - 1
    definition = defs[last]
    if definition["type"] not in ("flow", "pressure") or definition["setpoint"] is None:
        return None
    start = next(
        (
            e[0] for e in throttle.get("phases") or []
            if isinstance(e, list) and len(e) >= 3 and e[1] == last and isinstance(e[2], str)
        ),
        None,
    )
    if not _is_number(start):
        return None
    lo = start + max(DEVIATION_SETTLE, definition.get("ramp_s") or 0.0)
    column, points = (
        (2, curves.get("profile")) if definition["type"] == "flow"
        else (1, curves.get("pressure"))
    )
    series = _Series(points or [], column)
    inside = [(t, v) for t, v in zip(series.t, series.v) if lo <= t <= duration]
    if len(inside) < 3 or inside[-1][0] - inside[0][0] < 2.0:
        return None
    value = sum(abs(v - definition["setpoint"]) for _, v in inside) / len(inside)
    return {"value": round(value, 2), "unit": definition["unit"]}


def metrics(
    brew: dict[str, Any], facts: dict[str, Any] | None, curves: dict[str, Any] | None
) -> dict[str, Any]:
    """The new metrics of a brew (the existing ones stay in the record)."""
    out: dict[str, Any] = dict.fromkeys(NEW_METRICS)
    target = _target_of(brew)
    final = brew.get("yield")
    if target is not None and _is_number(final):
        out["target_deviation"] = round(final - target, 1)
    if brew.get("method") == METHOD_POUROVER:
        # No espresso metrics for pour-over; only the peak flow, by the same
        # definition, for the analysis.
        profile = (curves or {}).get("profile")
        try:
            out["peak_flow"] = (brew_metrics(profile or []) or {}).get("peak_flow")
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            out["peak_flow"] = None
        return out
    if curves is None:
        return out
    duration = brew.get("duration")
    if not _is_number(duration):
        return out
    weights = _weights(curves.get("profile") or [])
    if weights.t and _is_number(final) and weights.t[-1] >= duration - 1.0:
        at_stop = weights.at(min(duration, weights.t[-1]))
        if at_stop is not None:
            drip = final - at_stop
            if drip > DRIP_MAX:
                out["target_deviation"] = None
            else:
                out["drip"] = round(max(0.0, drip), 1)
    pressure = curves.get("pressure")
    if not pressure:
        return out
    press = _Series(pressure)
    brewing = [(t, v) for t, v in zip(press.t, press.v) if t <= duration + 1e-9]
    if brewing:
        out["time_to_peak_pressure"] = round(max(brewing, key=lambda p: p[1])[0], 1)
    if brew.get("pressure_lost") is not None:
        # The sensor stopped mid-brew: nothing about the whole shot.
        return out
    if brewing and duration - brewing[-1][0] <= END_GAP:
        out["end_pressure"] = round(brewing[-1][1], 1)
    first_drop = (brew.get("metrics") or {}).get("first_drop")
    points = resistance_points(curves.get("profile") or [], pressure, first_drop, duration)
    if points and len(points) >= 3:
        values = [p[1] for p in points]
        out["resistance"] = round(median(values), 2)
        if len(values) > 6:
            quarter = max(1, len(values) // 4)
            first = median(values[:quarter])
            if first > 0:
                out["resistance_drop"] = round(1 - median(values[-quarter:]) / first, 2)
    if facts is not None:
        out["profile_deviation"] = _profile_deviation(brew, facts, curves)
    return out


def compute(brew: dict[str, Any], curves: dict[str, Any] | None) -> dict[str, Any]:
    """The computed part of a brew's analysis: metrics and phases. ``brew``
    carries ``analysis`` with the values kept at the start (or none)."""
    facts = (brew.get("analysis") or {}).get("profile")
    curves = evaluated_curves(brew, curves)
    return {
        "v": ANALYSIS_VERSION,
        "metrics": metrics(brew, facts, curves),
        "phases": phases(brew, facts, curves),
    }


# --------------------------------------------------------------------- rows


def _profile_of(
    brew: dict[str, Any], analysis: dict[str, Any], language: str | None
) -> dict[str, Any] | None:
    facts = analysis.get("profile")
    if facts:
        return {
            "id": facts["id"],
            "name": display_name(facts["label"], language),
            "rev": facts.get("rev"),
        }
    if analysis.get("secured"):
        return None
    # An older brew: only the name its record has.
    throttle = brew.get("throttle")
    label = (
        brew.get("profile_name") if brew.get("method") == METHOD_POUROVER
        else throttle.get("profile") if isinstance(throttle, dict)
        else None
    )
    if not isinstance(label, str) or not label:
        return None
    return {"id": label, "name": display_name(label, language), "rev": None}


def _shot_time(brew: dict[str, Any]) -> float | None:
    """Seconds from pump start to the end of the brew time."""
    offset, duration = brew.get("relay_offset"), brew.get("duration")
    if not _is_number(offset) or not _is_number(duration):
        return None
    return round(duration + offset, 1)


def build_row(brew: dict[str, Any], language: str | None, learned: bool) -> dict[str, Any]:
    """The index row of a brew (decision D3): from the record alone, no
    curves. Times are seconds of the profile clock (0 = timer start)."""
    analysis = brew.get("analysis") or {}
    stored = brew.get("metrics") or {}
    computed = analysis.get("metrics") or {}
    facts = analysis.get("profile") or {}
    values_of = {**dict.fromkeys(EXISTING_METRICS), **dict.fromkeys(NEW_METRICS)}
    values_of.update({k: computed.get(k) for k in NEW_METRICS})
    values_of.update({k: stored.get(k) for k in EXISTING_METRICS if k in stored})
    if brew.get("method") == METHOD_POUROVER:
        values_of["peak_flow"] = computed.get("peak_flow")
    name = brew.get("bean")
    recipe = brew.get("recipe")
    phase_rows = []
    for phase in analysis.get("phases") or []:
        item = dict(phase)
        if facts.get("builtin") and item.get("name") in PHASE_NAMES:
            item["name"] = PHASE_NAMES[item["name"]][language_of(language)]
        phase_rows.append(item)
    values = analysis.get("values")
    points = brew["profile"] if "profile" in brew else None
    pressure = brew["pressure"] if "pressure" in brew else None
    return {
        "id": brew["id"],
        "method": brew.get("method") or METHOD_ESPRESSO,
        "start": brew.get("start"),
        "duration": brew.get("duration"),
        "pump_offset": brew.get("relay_offset"),
        "shot_time": _shot_time(brew),
        "dose": brew.get("dose"),
        "dose_source": brew.get("dose_source"),
        "set_dose": analysis.get("set_dose"),
        "yield": brew.get("yield"),
        "ratio": brew.get("ratio"),
        "target": brew.get("target"),
        "target_source": brew.get("target_source"),
        "set_target": analysis.get("set_target"),
        "end": analysis.get("end"),
        "bean": {"id": analysis.get("bean_id"), "name": name} if name else None,
        "recipe": {
            "id": brew.get("recipe_id"),
            "name": recipe,
            "modified": bool(brew.get("recipe_modified")),
        } if recipe else None,
        "profile": _profile_of(brew, analysis, language),
        "grind": brew.get("grind"),
        "grind_step": brew.get("grind_step"),
        "values": None if values is None else [dict(v) for v in values],
        "secured": bool(analysis.get("secured")),
        "phases": phase_rows,
        "metrics": values_of,
        "boiler_temperature": analysis.get("boiler_temperature"),
        "temperature": brew.get("temperature"),
        "time_window": brew.get("time_window"),
        "pours": brew.get("pours"),
        "rating": brew.get("rating"),
        "excluded": bool(brew.get("excluded")),
        "learned": learned,
        "points": len(points) if points is not None else brew.get("points", 0),
        "pressure_points": (
            len(pressure) if pressure is not None else brew.get("pressure_points")
        ),
    }
