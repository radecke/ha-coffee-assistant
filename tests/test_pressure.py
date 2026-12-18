"""Pressure sensor, stage 1 (1.2.0a1): reading, capture, record, metrics.

Fixtures: ``fixtures/esphome_pressure_derived_2026-12-04.json`` (derived, not
live: attribute form of the real ESPHome states of the same board, see its
``_note`` and decisions.md D1). Shots are driven like in ``test_integration``
(frames at 10 Hz on the controlled clock); the pressure sensor is a plain
``sensor`` state that the test sets between the frames, like ESPHome does.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
from pathlib import Path
import re
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, callback  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402
from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant import pressure as pressure_mod  # noqa: E402
from custom_components.coffee_assistant.brew import main_phase  # noqa: E402
from custom_components.coffee_assistant.brews import brew_summary  # noqa: E402
from custom_components.coffee_assistant.const import (  # noqa: E402
    CONF_MAX_PRESSURE,
    CONF_PRESSURE_SENSOR,
    DOMAIN,
    ISSUE_PRESSURE_UNIT,
    SIGNAL_LIVE,
)
from custom_components.coffee_assistant.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from scale_sim import DeviceState  # noqa: E402
from test_integration import OPTIONS, PLUG_ATTRS, Scale, _setup  # noqa: E402
from test_throttle_ha import tclock  # noqa: E402, F401 - fixture: the relay's clock

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "esphome_pressure_derived_2026-12-04.json").read_text()
)
SENSOR = FIXTURE["pressure_sensor"]["entity_id"]
ATTRS = FIXTURE["pressure_sensor"]["attributes"]
START_SEQUENCE = FIXTURE["pressure_sensor"]["start_sequence"]
PLUG = "switch.coffee_machine"


# ------------------------------------------------------------------- pure


def test_unit_status_and_conversion() -> None:
    assert pressure_mod.unit_status("bar") == pressure_mod.UNIT_OK
    assert pressure_mod.unit_status("psi") == pressure_mod.UNIT_OK
    assert pressure_mod.unit_status("kPa") == pressure_mod.UNIT_OK
    assert pressure_mod.unit_status(None) == pressure_mod.UNIT_MISSING
    assert pressure_mod.unit_status("") == pressure_mod.UNIT_MISSING
    assert pressure_mod.unit_status("dBm") == pressure_mod.UNIT_UNSUPPORTED
    assert pressure_mod.unit_status("%") == pressure_mod.UNIT_UNSUPPORTED
    assert pressure_mod.to_bar("9.0", "bar") == 9.0
    assert pressure_mod.to_bar("130.5", "psi") == pytest.approx(8.998, abs=0.005)
    assert pressure_mod.to_bar("900", "kPa") == pytest.approx(9.0)
    assert pressure_mod.to_bar("9000", "hPa") == pytest.approx(9.0)
    # Not knowing: never a value, never 0.
    for bad in ("unavailable", "unknown", "", "nan", "inf", None, "x"):
        assert pressure_mod.to_bar(bad, "bar") is None, bad
    assert pressure_mod.to_bar("9", "dBm") is None
    assert pressure_mod.to_bar("9", None) is None


def test_options_helpers() -> None:
    assert pressure_mod.sensor_of({}) is None
    assert pressure_mod.sensor_of({CONF_PRESSURE_SENSOR: ""}) is None
    assert pressure_mod.sensor_of({CONF_PRESSURE_SENSOR: SENSOR}) == SENSOR
    assert pressure_mod.max_pressure_of({}) == 9.0
    assert pressure_mod.max_pressure_of({CONF_MAX_PRESSURE: 12}) == 12.0
    assert pressure_mod.max_pressure_of({CONF_MAX_PRESSURE: 99}) == 16.0
    assert pressure_mod.max_pressure_of({CONF_MAX_PRESSURE: 0}) == 1.0
    assert pressure_mod.max_pressure_of({CONF_MAX_PRESSURE: "x"}) == 9.0


def test_session_buckets_average_and_thin() -> None:
    session = pressure_mod.Session(100.0)
    # 10 values of one 0.1 s bucket average (vibration is not drawn).
    for i, v in enumerate((8.0, 10.0) * 5):
        session.add(100.0 + 0.001 * i, v)
    session.add(100.15, 5.0)
    assert session.finished() == [[100.0, 9.0], [100.1, 5.0]]
    session.start = 100.0
    assert session.relative(session.finished()) == [[0.0, 9.0], [0.1, 5.0]]
    big = [[float(i), 1.0] for i in range(pressure_mod.PRESSURE_MAX_POINTS + 100)]
    thinned = pressure_mod.thin(big)
    assert len(thinned) < len(big)
    assert thinned[0] == big[0] and thinned[-1] == big[-1]


def test_pressure_metrics_peak_and_main_phase_mean() -> None:
    pts = [[t / 10, 9.0 if t >= 20 else t * 0.45] for t in range(0, 60)]
    out = pressure_mod.pressure_metrics([], pts, (3.0, 5.0))
    assert out == {"peak_pressure": 9.0, "mean_pressure": 9.0}
    # The peak is over the whole shot, the mean only over the main phase.
    out = pressure_mod.pressure_metrics([], pts, (0.0, 1.0))
    assert out["mean_pressure"] == pytest.approx(2.25, abs=0.05)
    assert pressure_mod.pressure_metrics([], pts, None) == {
        "peak_pressure": 9.0, "mean_pressure": None,
    }
    assert pressure_mod.pressure_metrics([], [], (0.0, 1.0)) == {
        "peak_pressure": None, "mean_pressure": None,
    }
    # One point in the main phase is no mean.
    assert pressure_mod.pressure_metrics([], [[1.0, 5.0]], (0.0, 2.0))["mean_pressure"] is None
    # Unevenly spaced points weigh by time.
    uneven = [[0.0, 2.0], [1.0, 2.0], [4.0, 8.0]]
    assert pressure_mod.pressure_metrics([], uneven, (0.0, 4.0))["mean_pressure"] == pytest.approx(
        (2.0 * 1 + 5.0 * 3) / 4
    )


def test_pressure_metrics_stop_at_the_timer_stop() -> None:
    """Points after the timer stop (the valve, not the puck) count to neither metric."""
    pts = [[float(t), 6.0] for t in range(0, 30)] + [[float(t), 9.5] for t in range(30, 42)]
    # Without a stop the capture tail counts (old behaviour, the default).
    assert pressure_mod.pressure_metrics([], pts, (5.0, 40.0))["peak_pressure"] == 9.5
    out = pressure_mod.pressure_metrics([], pts, (5.0, 40.0), 29.0)
    assert out == {"peak_pressure": 6.0, "mean_pressure": 6.0}


# ---------------------------------------------------------------- harness


def _set(hass: HomeAssistant, value: float | str, unit: str = "bar", entity: str = SENSOR,
         attrs: dict[str, Any] | None = None) -> None:
    attributes = dict(attrs or ATTRS, unit_of_measurement=unit)
    state = value if isinstance(value, str) else f"{value:.1f}"
    hass.states.async_set(entity, state, attributes)


async def _put(hass: HomeAssistant, *args: Any, **kwargs: Any) -> None:
    """``_set`` and let the state listeners run (HA delivers state events one
    loop turn later)."""
    _set(hass, *args, **kwargs)
    await asyncio.sleep(0)


def _options(**extra: Any) -> dict[str, Any]:
    return dict(OPTIONS, **extra)


async def _station(hass: HomeAssistant, entry, **extra: Any):
    hass.config_entries.async_update_entry(entry, options=_options(**extra))
    await _setup(hass, entry)
    return entry.runtime_data


def _curve(s: float) -> float:
    """Pump pressure: 0 -> 9 bar in 3 s, 9 bar to 22 s, then 0 at 25 s."""
    if s < 3.0:
        return 3.0 * s
    if s < 22.0:
        return 9.0
    return max(0.0, 9.0 - (s - 22.0) * 3.0)


async def _shot(
    hass: HomeAssistant,
    scale: Scale,
    clock: Clock,
    *,
    pressure: Callable[[float], float | str | None] | None = None,
    unit: str = "bar",
    relay: bool = False,
    seconds: float = 25.0,
    delay: float = 0.6,
) -> float:
    """A shot (1.8 g/s from 3 s on, the timer ``delay`` s after the relay);
    ``pressure(s)`` is the sensor's state at shot time ``s`` (None: no new
    state). Returns the clock at the shot's start (relay on)."""
    scale.weigh_dose(18.0)
    t0 = clock.t
    if relay:
        hass.states.async_set(PLUG, "on", PLUG_ATTRS)
        await hass.async_block_till_done()
    weight = 0.0
    started = False

    async def step(s: float, w: float, f: float) -> None:
        if pressure is not None and (p := pressure(s)) is not None:
            await _put(hass, p, unit)
        scale.run(0.1, round(w, 1), f)

    for _ in range(round(seconds * 10)):
        s = clock.t - t0
        if not started and s >= delay - 1e-6:
            scale.status(DeviceState.TIMING)
            scale.timer_start = clock.t
            started = True
        if s >= 3.0:
            weight += 0.18
        await step(s, weight, 1.8 if s >= 3.0 else 0.0)
    scale.frozen = scale.timer()
    for _ in range(50):
        await step(clock.t - t0, weight + 0.4, 0.0)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    scale.run(1, weight + 0.4)
    if relay:
        hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    await hass.async_block_till_done()
    return t0


@pytest.fixture
def issues(hass: HomeAssistant) -> Callable[[], list[str]]:
    def _ids() -> list[str]:
        return [
            i.issue_id for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN
        ]

    return _ids


# ----------------------------------------------------------------- records


async def test_shot_stores_points_peak_and_mean(hass: HomeAssistant, entry, clock) -> None:
    """Start sequence ``unknown`` -> values (derived fixture): no point for
    ``unknown``; the record has points, peak and the main-phase mean."""
    _set(hass, START_SEQUENCE[0])  # unknown: the entity exists, no number
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    assert station.pressure.active and not station.pressure.current_ok
    assert station.pressure.reading() is None  # not knowing is not 0
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=_curve)
    brew = station.brews.last
    assert brew is not None and "pressure_lost" not in brew
    points = brew["pressure"]
    assert len(points) > 150
    ts = [p[0] for p in points]
    assert ts == sorted(ts) and len(set(ts)) == len(ts)
    assert max(p[1] for p in points) == pytest.approx(9.0, abs=0.01)
    assert min(p[1] for p in points) >= 0.0
    # 0.1 s buckets: neighbours are 0.1 s apart (the test clock steps exactly
    # 0.1 s, so float rounding may skip a bucket now and then: never more).
    gaps = [round(b - a, 1) for a, b in zip(ts, ts[1:], strict=False)]
    assert set(gaps) <= {0.1, 0.2} and gaps.count(0.1) > 0.8 * len(gaps)
    metrics = brew["metrics"]
    assert metrics["peak_pressure"] == 9.0
    # Expected mean, computed independently: the plain average of the values
    # (evenly spaced) inside the main phase of the mean flow.
    lo, hi = main_phase(brew["profile"])
    inside = [p[1] for p in points if lo <= p[0] <= hi]
    assert metrics["mean_pressure"] == pytest.approx(sum(inside) / len(inside), abs=0.05)
    assert 8.0 < metrics["mean_pressure"] < 9.0  # the fall at the end is in it
    # The flow metrics are untouched next to the new ones.
    assert {"first_drop", "peak_flow", "mean_flow", "flow_cv"} <= set(metrics)
    # The summary (list) has no points, only their number.
    summary = brew_summary(brew)
    assert "pressure" not in summary and summary["pressure_points"] == len(points)
    assert summary["metrics"]["peak_pressure"] == 9.0


async def test_relay_start_keeps_the_values_before_the_brew(
    hass: HomeAssistant, entry, tclock
) -> None:
    """With a machine switch the capture starts at the relay: the points
    before the scale timer have a negative brew time (like the power trace)."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    _set(hass, "0.0")
    station = await _station(
        hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, "stop_switch": PLUG}
    )
    scale = Scale(station, tclock)
    await _shot(hass, scale, tclock, pressure=_curve, relay=True, delay=1.5)
    points = station.brews.last["pressure"]
    assert points[0][0] < 0.0
    assert points[0][0] >= -pressure_mod.PRESSURE_PRE_MAX
    assert station.brews.last["relay_offset"] == pytest.approx(1.5, abs=0.05)
    # Brew time 0 is the scale timer start: the curve is 1.5 s old there (4.5 bar).
    near_zero = min(points, key=lambda p: abs(p[0]))
    assert near_zero[1] == pytest.approx(4.5, abs=0.6)


async def test_flush_without_a_brew_leaves_no_values(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Relay on and off without a brew (a flush): the values go; the next
    brew has only its own."""
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    _set(hass, "0.0")
    station = await _station(
        hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, "stop_switch": PLUG}
    )
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    for i in range(30):
        await _put(hass, 5.0)
        tclock.t = round(tclock.t + 0.1, 3)
    assert station.pressure.session is not None
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    await hass.async_block_till_done()
    assert station.pressure.session is None
    scale = Scale(station, tclock)
    await _shot(hass, scale, tclock, pressure=_curve)
    assert all(p[1] <= 9.01 for p in station.brews.last["pressure"])
    assert station.brews.last["pressure"][0][0] >= 0.0 - 0.5


async def test_unavailable_in_the_shot_is_no_point_and_no_zero(
    hass: HomeAssistant, entry, clock
) -> None:
    def fn(s: float) -> float | str | None:
        if 8.0 <= s < 9.0:
            return "unavailable"  # a hiccup shorter than the loss threshold
        return _curve(s)

    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=fn)
    brew = station.brews.last
    assert "pressure_lost" not in brew  # 1 s is below PRESSURE_LOST_AFTER
    ts = [p[0] for p in brew["pressure"]]
    # Brew time = shot time - 0.6 s (the timer): nothing at 7.4-8.4 s.
    gap = [t for t in ts if 7.5 < t < 8.3]
    assert not gap, "no point while the sensor shows nothing"
    assert all(p[1] > 0.0 for p in brew["pressure"] if 4.0 < p[0] < 14.0)  # never a 0
    assert brew["metrics"]["peak_pressure"] == 9.0


async def test_sensor_lost_in_the_shot_is_recorded(
    hass: HomeAssistant, entry, clock
) -> None:
    def fn(s: float) -> float | str | None:
        if s < 10.0:
            return _curve(s)
        return "unavailable" if s < 10.1 else None  # silent from 10 s on

    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    await _shot(hass, scale, clock, pressure=fn)
    brew = station.brews.last
    lost = brew["pressure_lost"]
    # The time of the last good value (~10 s after the relay, minus the
    # timer's 0.6 s), not the time the loss was noticed (2 s later).
    assert 9.0 <= lost <= 10.0
    assert max(p[0] for p in brew["pressure"]) <= lost + 0.11
    assert brew["metrics"]["peak_pressure"] == 9.0
    # The card hears it in the live stream.
    flagged = [m for m in messages if m.get("pressure_lost") is not None]
    assert flagged and flagged[0]["pressure_lost"] == lost
    assert any(m.get("pressure_lost") is None for m in messages if "pressure" in m)


async def test_sensor_unavailable_all_shot_is_lost_at_the_start(
    hass: HomeAssistant, entry, clock
) -> None:
    _set(hass, "unavailable")
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=None)
    brew = station.brews.last
    assert brew["pressure"] == [] and "pressure_lost" in brew
    assert brew["metrics"]["peak_pressure"] is None
    assert brew["metrics"]["mean_pressure"] is None


async def test_silent_sensor_that_shows_a_number_holds_its_value(
    hass: HomeAssistant, entry, clock
) -> None:
    """A sensor that reports only on change is silent in a calm phase (5 s here):
    it is not lost; the curve goes on with the held value to the end of the
    brew and the live value shows it (D3)."""

    def fn(s: float) -> float | str | None:
        return _curve(s) if s < 10.0 else None  # 9 bar on the sensor, then silent

    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    await _shot(hass, scale, clock, pressure=fn, seconds=16.0)
    brew = station.brews.last
    assert "pressure_lost" not in brew
    pts = brew["pressure"]
    assert max(p[0] for p in pts) >= brew["duration"] - 0.5
    assert {p[1] for p in pts if p[0] > 10.0} == {9.0}
    # Not more points than a sensor that reports every bucket would give.
    assert len(pts) <= (brew["duration"] + 1.0) / pressure_mod.PRESSURE_BUCKET + 2
    live = [m for m in messages if "pressure" in m]
    assert live[-1]["pressure"] == 9.0 and live[-1].get("pressure_lost") is None
    assert not any(m.get("pressure_lost") is not None for m in messages)


async def test_sensor_unavailable_after_a_held_stretch_is_lost_at_the_last_number(
    hass: HomeAssistant, entry, clock
) -> None:
    """Silent with a number from 8 s (held), then ``unavailable`` at 12 s: lost
    for the shot at the time it last showed a number, nothing recorded after."""

    def fn(s: float) -> float | str | None:
        if s < 8.0:
            return _curve(s)
        return "unavailable" if 12.0 <= s < 12.1 else None

    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=fn)
    brew = station.brews.last
    lost = brew["pressure_lost"]
    assert 11.0 <= lost <= 12.0  # shot time 12 s minus the timer's 0.6 s
    assert max(p[0] for p in brew["pressure"]) <= lost + 0.11
    assert any(8.5 < p[0] <= lost and p[1] == 9.0 for p in brew["pressure"])


async def test_held_points_do_not_feed_the_profile_control(
    hass: HomeAssistant, entry, clock
) -> None:
    """The control keeps its rule: a value older than PRESSURE_LOST_AFTER s is no
    value. Held capture points change neither ``latest_at`` nor ``silent_for``
    and tell nobody about a new value."""
    await _midshot(hass, entry, clock)
    monitor = entry.runtime_data.pressure
    session = monitor.session
    assert session is not None and session.start is not None
    told: list[int] = []
    monitor.on_value = lambda: told.append(1)
    latest_at, latest = monitor.latest_at, monitor.latest
    count = len(session.finished())
    clock.t += pressure_mod.PRESSURE_LOST_AFTER + 0.5
    monitor.check()
    assert session.lost_at is None  # the capture holds ...
    assert len(session.finished()) > count
    assert monitor.latest_at == latest_at and monitor.latest == latest  # ... the control does not
    assert monitor.silent_for(session.start) > pressure_mod.PRESSURE_LOST_AFTER
    assert not told


@pytest.mark.parametrize(
    ("unit", "scale_to_unit"),
    [("psi", 14.5038), ("kPa", 100.0), ("mbar", 1000.0), ("bar", 1.0)],
)
async def test_units_are_converted_to_bar(
    hass: HomeAssistant, entry, clock, unit: str, scale_to_unit: float
) -> None:
    station = await _station(
        hass, entry, **{CONF_PRESSURE_SENSOR: "sensor.other_pressure"}
    )

    def fn(s: float) -> str:
        return f"{_curve(s) * scale_to_unit:.2f}"

    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    # A second sensor id (not the fixture's) with its unit in the attributes.
    t0 = clock.t
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    for i in range(160):
        s = clock.t - t0
        await _put(hass, fn(s), unit, entity="sensor.other_pressure")
        scale.run(0.1, round(max(0.0, s - 3) * 1.8, 1), 1.8 if s > 3 else 0.0)
    scale.frozen = scale.timer()
    scale.run(5, 29.0)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    scale.run(1, 29.0)
    await hass.async_block_till_done()
    brew = station.brews.last
    assert brew["metrics"]["peak_pressure"] == pytest.approx(9.0, abs=0.1)


async def test_unit_that_cannot_be_converted_is_a_repair_and_inactive(
    hass: HomeAssistant, entry, clock, issues
) -> None:
    _set(hass, "9.0", "dBm")  # a unit that is no pressure unit
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    assert station.pressure.configured and not station.pressure.active
    assert f"{ISSUE_PRESSURE_UNIT}_{entry.entry_id}" in issues()
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=lambda s: "9.0", unit="dBm")
    brew = station.brews.last
    # Inactive: the record is the one of a station without the sensor.
    assert "pressure" not in brew
    assert set(brew["metrics"]) == {"first_drop", "peak_flow", "mean_flow", "flow_cv"}
    # The unit is fixed (psi): the feature and the issue follow.
    await _put(hass, "130.5", "psi")
    await hass.async_block_till_done()
    assert station.pressure.active
    assert f"{ISSUE_PRESSURE_UNIT}_{entry.entry_id}" not in issues()


async def test_missing_unit_is_a_repair(hass: HomeAssistant, entry, issues) -> None:
    hass.states.async_set(SENSOR, "9.0", {"device_class": "pressure"})
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    assert not station.pressure.active
    assert station.pressure.unit_state == pressure_mod.UNIT_MISSING
    assert f"{ISSUE_PRESSURE_UNIT}_{entry.entry_id}" in issues()


async def test_removing_the_sensor_clears_the_repair(
    hass: HomeAssistant, entry, issues
) -> None:
    _set(hass, "9.0", "dBm")
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    assert f"{ISSUE_PRESSURE_UNIT}_{entry.entry_id}" in issues()
    hass.config_entries.async_update_entry(entry, options=_options())
    await hass.async_block_till_done()
    assert not station.pressure.configured
    assert issues() == []


async def test_option_empty_changes_nothing(hass: HomeAssistant, entry, clock) -> None:
    """No sensor: no listener, no session, no live keys, diagnostics say so."""
    station = await _station(hass, entry)
    assert not station.pressure.configured and station.pressure._unsubs == []  # noqa: SLF001
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    scale = Scale(station, clock)
    await _shot(hass, scale, clock)
    assert station.pressure.session is None
    assert messages and not any(
        k.startswith("pressure") or k == "max_pressure" for m in messages for k in m
    )
    diag = (await async_get_config_entry_diagnostics(hass, entry))["pressure"]
    assert diag["sensor"] is None and diag["active"] is False and diag["state"] is None


# --------------------------------------------------------------- live data


async def test_live_stream_carries_pressure_without_duplicates(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _station(
        hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, CONF_MAX_PRESSURE: 10.0}
    )
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=_curve)
    starts = [m for m in messages if m["type"] == "live_start"]
    assert starts and starts[0]["max_pressure"] == 10.0
    assert "pressure_points" in starts[0]
    sent: list[list[float]] = list(starts[0]["pressure_points"])
    for m in messages:
        if m["type"] == "live_points":
            assert "pressure_points" in m and "pressure" in m
            sent += m["pressure_points"]
    ts = [p[0] for p in sent]
    assert ts == sorted(ts) and len(ts) == len(set(ts)), "ascending, no duplicates"
    live_values = [m["pressure"] for m in messages if m.get("pressure") is not None]
    assert max(live_values) == pytest.approx(9.0, abs=0.01)
    # What was streamed is what was stored (up to the last open bucket).
    stored = station.brews.last["pressure"]
    assert sent[0] == stored[0] and len(sent) >= len(stored) - 60
    # A late subscriber gets exactly what the stream sent so far.
    snap = station.live_snapshot()
    assert snap["type"] == "live_idle"  # the brew is over


async def test_late_subscriber_snapshot_matches_the_stream(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    t0 = clock.t
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    for _ in range(80):
        await _put(hass, _curve(clock.t - t0))
        scale.run(0.1, 0.0, 0.0)
    snap = station.live_snapshot()
    assert snap["type"] == "live_start" and snap["pressure_points"]
    streamed = [p for m in messages if m["type"] in ("live_start", "live_points")
                for p in m.get("pressure_points", [])]
    assert snap["pressure_points"] == streamed
    assert snap["pressure"] is not None and snap["max_pressure"] == 9.0
    scale.frozen = scale.timer()


async def test_websocket_brews_carries_the_axis_only_with_a_sensor(
    hass: HomeAssistant, hass_ws_client, entry, clock
) -> None:
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, CONF_MAX_PRESSURE: 12.0})
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/brews"})
    result = (await client.receive_json())["result"]
    assert result["pressure"] == {"max_pressure": 12.0}
    scale = Scale(station, clock)
    await _shot(hass, scale, clock, pressure=_curve)
    await client.send_json({"id": 2, "type": f"{DOMAIN}/brew"})
    brew = (await client.receive_json())["result"]["brew"]
    assert brew["pressure"] and brew["metrics"]["peak_pressure"] == 9.0
    # Without the sensor the answer has no pressure key at all.
    hass.config_entries.async_update_entry(entry, options=_options())
    await hass.async_block_till_done()
    await client.send_json({"id": 3, "type": f"{DOMAIN}/brews"})
    assert "pressure" not in (await client.receive_json())["result"]


# ----------------------------------------------------------------- reload


async def test_reload_in_the_shot_keeps_the_values_so_far(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    t0 = clock.t
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    for _ in range(100):
        await _put(hass, _curve(clock.t - t0))
        scale.run(0.1, round(max(0.0, clock.t - t0 - 3) * 1.8, 1), 1.8)
    before = station.pressure.export()
    assert before is not None and len(before["points"]) > 50
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    restored = station.pressure.session
    assert restored is not None and restored.start == before["start"]
    assert len(restored.finished()) >= len(before["points"])


async def _midshot(hass: HomeAssistant, entry, clock, seconds: float = 10.0):
    """A station with the sensor and a shot running for ``seconds`` s."""
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR})
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    t0 = clock.t
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    for _ in range(round(seconds * 10)):
        await _put(hass, _curve(clock.t - t0))
        scale.run(0.1, round(max(0.0, clock.t - t0 - 3) * 1.8, 1), 1.8)
    return station


async def test_reload_in_the_shot_does_not_lose_the_sensor_at_once(
    hass: HomeAssistant, entry, clock
) -> None:
    """Review F3: silence counts from the restart of the monitoring, not from
    the brew start - one brew tick right after the reload must not mark the
    sensor lost (nor the running profile, which asks ``silent_for`` too)."""
    station = await _midshot(hass, entry, clock)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    monitor = entry.runtime_data.pressure
    session = monitor.session
    assert session is not None and session.start is not None
    assert monitor.silent_for(session.start) < 1.0
    monitor.check()
    assert session.lost_at is None and monitor.lost() is None
    # A sensor that stays silent but shows a number holds its value (D2) ...
    clock.t += pressure_mod.PRESSURE_LOST_AFTER + 0.5
    monitor.check()
    assert session.lost_at is None
    # ... one that shows no number for PRESSURE_LOST_AFTER s is lost.
    await _put(hass, "unavailable")
    clock.t += pressure_mod.PRESSURE_LOST_AFTER + 0.5
    monitor.check()
    assert session.lost_at is not None
    assert station is not entry.runtime_data


async def test_option_change_in_the_shot_does_not_lose_the_sensor_at_once(
    hass: HomeAssistant, entry, clock
) -> None:
    """Review F3: the same after "Maximum machine pressure" changed in a shot."""
    await _midshot(hass, entry, clock)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_MAX_PRESSURE: 12.0}
    )
    await hass.async_block_till_done()
    monitor = entry.runtime_data.pressure
    assert monitor.max_pressure == 12.0
    session = monitor.session
    assert session is not None and session.start is not None
    assert monitor.silent_for(session.start) < 1.0
    monitor.check()
    assert session.lost_at is None


# ----------------------------------------------------------- options, diag


async def test_options_flow_pressure_step(hass: HomeAssistant, entry) -> None:
    await _setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "pressure" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "pressure"}
    )
    assert result["type"] == "form" and result["step_id"] == "pressure"
    schema = {str(k): v for k, v in result["data_schema"].schema.items()}
    # Entity selector: sensors with the device class pressure only (the
    # atmospheric-pressure sensor of the fixture is not offered).
    selector = schema[CONF_PRESSURE_SENSOR]
    assert selector.config["domain"] == ["sensor"]
    assert selector.config["device_class"] == ["pressure"]
    assert FIXTURE["real_atmospheric_negative_case"]["attributes"]["device_class"] != "pressure"
    # Default and range of the maximum pressure.
    key = next(k for k in result["data_schema"].schema if str(k) == CONF_MAX_PRESSURE)
    assert key.default() == 9.0
    cfg = schema[CONF_MAX_PRESSURE].config
    assert (cfg["min"], cfg["max"], cfg["step"]) == (1, 16, 0.5)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PRESSURE_SENSOR: SENSOR, CONF_MAX_PRESSURE: 10.5}
    )
    assert result["type"] == "create_entry"
    assert entry.options[CONF_PRESSURE_SENSOR] == SENSOR
    assert entry.options[CONF_MAX_PRESSURE] == 10.5
    # The scale source and the detection values stay.
    assert entry.options["scale_mode"] == "provider"
    await hass.async_block_till_done()
    assert entry.runtime_data.pressure.sensor == SENSOR  # applied live, no reload
    assert entry.runtime_data.pressure.max_pressure == 10.5
    # Empty = off again.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "pressure"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MAX_PRESSURE: 9.0}
    )
    assert CONF_PRESSURE_SENSOR not in entry.options
    await hass.async_block_till_done()
    assert entry.runtime_data.pressure.sensor is None


async def test_diagnostics_has_options_and_sensor_state(hass: HomeAssistant, entry) -> None:
    _set(hass, "3.2")
    await _station(hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, CONF_MAX_PRESSURE: 11.0})
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["entry"]["options"][CONF_PRESSURE_SENSOR] == SENSOR
    assert data["entry"]["options"][CONF_MAX_PRESSURE] == 11.0
    diag = data["pressure"]
    assert diag["sensor"] == SENSOR and diag["max_pressure"] == 11.0 and diag["active"]
    assert diag["state"] == {
        "state": "3.2", "unit_of_measurement": "bar", "device_class": "pressure",
        "state_class": "measurement",
    }
    assert diag["unit_status"] == "ok"
    json.dumps(data, default=str)


async def test_second_station_with_another_sensor_is_independent(
    hass: HomeAssistant, entry, clock
) -> None:
    """Nothing is wired to one entity id: any pressure sensor does."""
    other = "sensor.espresso_line_pressure"
    _set(hass, "0.0", "kPa", entity=other)
    station = await _station(hass, entry, **{CONF_PRESSURE_SENSOR: other})
    assert station.pressure.sensor == other and station.pressure.active
    await _put(hass, "450.0", "kPa", entity=other)
    assert station.pressure.reading() == pytest.approx(4.5)
    # The sensor of the fixture is not followed.
    await _put(hass, "9.0")
    assert station.pressure.reading() == pytest.approx(4.5)


# ------------------------------------------- the order of the collected stream


def test_live_collectors_run_in_the_loop_not_in_an_executor() -> None:
    """A plain lambda given to ``async_dispatcher_connect`` is an executor job:
    messages are then appended from pool threads in any order, and a stream
    that is sent in order looks shuffled on a slow machine (CI failure of the
    live stream test, 2026-12-11). Every collector here is a ``@callback``,
    like the subscription of the websocket API."""
    source = Path(__file__).read_text(encoding="utf-8")
    targets = re.findall(
        r"async_dispatcher_connect\(\n\s+hass, SIGNAL_LIVE\.format\(entry\.entry_id\), (.*)\n",
        source,
    )
    assert len(targets) >= 5
    for target in targets:
        assert target.startswith("callback("), f"executor job as collector: {target}"


async def test_live_stream_stays_ordered_when_ticks_hold_between_readings(
    hass: HomeAssistant, entry, clock
) -> None:
    """The brew tick (holds the shown value) runs between a clock step and the
    next reading, as it does on a slow machine: a held bucket is replaced by
    the reading of its bucket before anything is sent, so the stream is
    ascending without duplicates and equals the stored record."""
    station = await _station(
        hass, entry, **{CONF_PRESSURE_SENSOR: SENSOR, CONF_MAX_PRESSURE: 10.0}
    )
    messages: list[dict] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: messages.append(m))
    )
    scale = Scale(station, clock)
    original_run = scale.run

    def run_then_tick(*args: Any, **kwargs: Any) -> Any:
        result = original_run(*args, **kwargs)
        station._async_brew_tick(None)  # noqa: SLF001 - the tick, on the test clock
        return result

    scale.run = run_then_tick  # type: ignore[method-assign]
    await _shot(hass, scale, clock, pressure=_curve)
    sent: list[list[float]] = list(
        next(m for m in messages if m["type"] == "live_start")["pressure_points"]
    )
    for m in messages:
        if m["type"] == "live_points":
            sent += m["pressure_points"]
    ts = [p[0] for p in sent]
    assert ts == sorted(ts) and len(ts) == len(set(ts))
    stored = station.brews.last["pressure"]
    assert sent == stored[: len(sent)] and len(sent) >= len(stored) - 60
