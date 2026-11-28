"""Basic mode, fix round 2 (C1, C2): the adapter's synthetic timer count.

C1: after the station ended a timer entity brew by its own command (the
auto-stop, A7) the entity keeps counting; when it stops, its held count must
not look like the same brew counting on (a duplicate brew with the old start).
C2: a weight sensor gap while the timer is stopped must not carry the old
count into the next brew (a start too early, the pause in its duration).

Probes of the technical review r2 are the integration tests; the unit tests
pin the adapter's rules, the last two pin what must stay as before.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from test_basic_count import _shot  # noqa: E402
from test_basic_mode import (  # noqa: E402,F401
    WEIGHT_ATTRS,
    Bench,
    _setup,
    basic_clock,
    put,
    start,
)
from test_integration import DETECTION, PLUG, PLUG_ATTRS, mock_plug  # noqa: E402


async def _auto_stopped_shot(hass, clock, bench, station, calls, timer_runs_on):
    """Dose, cup, timer on, the auto-stop cuts and ends the brew (A7), the
    timer entity runs on for ``timer_runs_on`` s after the cut, then stops."""
    tr = station.brew_tracker
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "on")
    start_t = clock.t
    weight, cut_t = 0.0, None
    while clock.t - start_t < 80:
        if cut_t is None and calls:
            cut_t = clock.t
        if clock.t - start_t > 5 and (cut_t is None or clock.t < cut_t + 1.0):
            weight += 1.8 * 0.2
        await bench.frame(weight)
        if cut_t is not None and clock.t >= cut_t + timer_runs_on:
            break
    assert cut_t is not None and not tr.running, (cut_t, tr.state)
    return weight


# ------------------------------------------------------------------ C1


@pytest.mark.parametrize("timer_runs_on", [12.0, 12.05, 12.15, 12.85, 12.95])
async def test_timer_stopped_after_the_auto_stop_is_no_second_brew(
    hass, clock, timer_runs_on
) -> None:
    """The entity stops at every phase of its whole-second count steps: no
    second brew from the held count."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0}, blocking=True,
    )
    bench = Bench(hass, clock, station)
    weight = await _auto_stopped_shot(
        hass, clock, bench, station, calls, timer_runs_on
    )
    assert station.brews.brew_count == 1
    # off between two frames (the phase of the count step varies)
    clock.t = round(clock.t - 0.2 + (timer_runs_on % 1 or 0.2), 3)
    await put(hass, TIMER, "off")
    await bench.hold(12, weight)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1, station.brews.brews
    assert station.brew_tracker.state == "idle"
    assert len(calls) == 1  # one cut, no second brew, no second cut


async def test_timer_off_and_on_at_once_after_the_auto_stop(hass, clock) -> None:
    """Quick off/on of the entity after the auto-stop: still no phantom of the
    ended brew; a following genuine shot is its own brew."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0}, blocking=True,
    )
    bench = Bench(hass, clock, station)
    weight = await _auto_stopped_shot(hass, clock, bench, station, calls, 12.4)
    await put(hass, TIMER, "off")
    await put(hass, TIMER, "on")  # in the same instant
    await bench.hold(4, weight)
    assert station.brews.brew_count == 1, station.brews.brews
    await put(hass, TIMER, "off")
    await bench.hold(3, weight)
    assert station.brews.brew_count == 1, station.brews.brews


async def test_second_shot_after_the_auto_stop_inside_the_window(hass, clock) -> None:
    """The timer is stopped by hand after the auto-stop, the cup taken, shot 2
    two minutes later (inside the continue window): its own start."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0}, blocking=True,
    )
    bench = Bench(hass, clock, station)

    async def shot() -> float:
        hass.states.async_set(PLUG, "on", PLUG_ATTRS)
        n = len(calls)
        await bench.hold(2, 0.0)
        await bench.hold(5, 18.0)
        await bench.hold(2, -150.0)
        await bench.hold(2, 0.0)
        await put(hass, TIMER, "on")
        start_t = clock.t
        weight, cut_t = 0.0, None
        while clock.t - start_t < 60:
            if cut_t is None and len(calls) > n:
                cut_t = clock.t
            if clock.t - start_t > 5 and (cut_t is None or clock.t < cut_t + 1.0):
                weight += 1.8 * 0.2
            await bench.frame(weight)
            if cut_t is not None and clock.t >= cut_t + 12:
                break
        await put(hass, TIMER, "off")
        await bench.hold(3, weight)
        await hass.async_block_till_done()
        return start_t

    await shot()
    assert station.brews.brew_count == 1
    clock.t += 60
    bench.next_tick = clock.t
    await bench.hold(3, 0.0)
    s2 = await shot()
    assert station.brews.brew_count == 2, station.brews.brews
    b2 = station.brews.last
    assert 20 <= b2["duration"] <= 28, b2["duration"]
    # the stored start is the shot's own (clock.t is the test's wall clock)
    assert b2["start"].startswith("2023-11-14T22:15:2"), (s2, b2["start"])


async def test_brew_switch_off_with_the_timer_running_is_no_phantom(
    hass, clock
) -> None:
    """The same for a hand stop (Brew switch off) while the entity counts."""
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "on")
    weight = 0.0
    for _ in range(100):  # 20 s
        weight += 0.3
        await bench.frame(weight)
    assert station.brew_tracker.running
    station.async_stop_brew()
    await hass.async_block_till_done()
    await bench.hold(8, weight)  # the capture tail runs out
    await bench.hold(5, weight)
    assert not station.brew_tracker.running
    n = station.brews.brew_count
    await put(hass, TIMER, "off")
    await bench.hold(6, weight)
    assert station.brews.brew_count == n, station.brews.brews


# ------------------------------------------------------- adapter, unit


async def test_brew_ended_restarts_the_count_when_the_entity_stops(hass, clock) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 25
    scale.brew_ended()
    clock.t += 5
    assert scale.diagnostics()["timer_count"] == 30  # still counting
    rec.samples.clear()
    await put(hass, TIMER, "off")
    assert scale.diagnostics()["timer_count"] == 0
    assert rec.timer[-1] == (False, False)
    assert rec.samples == []  # the next frame carries the 0
    # quick off/on: the 0 is sent before the state
    await put(hass, TIMER, "on")
    assert [(s[0], s[2]) for s in rec.samples] == [(5.0, 0)]
    clock.t += 3
    assert scale.diagnostics()["timer_count"] == 3


async def test_brew_ended_with_the_entity_off_changes_nothing(hass, clock) -> None:
    set_scale_entities(hass)
    scale, _ = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 20
    await put(hass, TIMER, "off")
    scale.brew_ended()
    clock.t += 5
    await put(hass, TIMER, "on")
    assert scale.diagnostics()["timer_count"] == 20  # continued within the window


async def test_brew_ended_with_the_entity_unavailable_restarts_too(hass, clock) -> None:
    set_scale_entities(hass)
    scale, _ = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 20
    scale.brew_ended()
    await put(hass, TIMER, "unavailable")
    assert scale.diagnostics()["timer_count"] == 0


# ------------------------------------------------------------------ C2


async def test_blip_inside_the_window_starts_the_next_brew_at_0(hass, clock) -> None:
    """Brew 1, cup lifted, the weight sensor unavailable for a moment (the
    timer stopped), brew 2 a minute later: its own start and duration."""
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 1
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)
    clock.t += 5
    bench.next_tick = clock.t
    await bench.hold(50, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 2
    assert 28 <= station.brews.last["duration"] <= 32, station.brews.last["duration"]


async def test_gap_with_the_timer_running_keeps_the_count(hass, clock) -> None:
    """The weight is lost while the timer counts (a parked brew): the count
    goes on, the brew continues when the weight is back."""
    set_scale_entities(hass)
    scale, _ = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 10
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)
    clock.t += 5
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    assert scale.diagnostics()["timer_count"] == 15


async def test_gap_with_the_timer_stopped_restarts_the_count(hass, clock) -> None:
    set_scale_entities(hass)
    scale, _ = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 10
    await put(hass, TIMER, "off")
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)
    assert scale.diagnostics()["timer_count"] == 0
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    clock.t += 3
    await put(hass, TIMER, "on")
    clock.t += 4
    assert scale.diagnostics()["timer_count"] == 4


async def test_pause_inside_the_window_still_continues_the_brew(hass, clock) -> None:
    """A genuine pour-over pause (timer off 20 s, no gap, cup stays): the same
    brew continues, as before the fix."""
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "on")
    weight = 0.0
    for _ in range(75):  # 15 s
        weight += 0.5
        await bench.frame(weight)
    await put(hass, TIMER, "off")
    await bench.hold(20, weight)
    await put(hass, TIMER, "on")
    for _ in range(75):  # 15 s more
        weight += 0.5
        await bench.frame(weight)
    await put(hass, TIMER, "off")
    await bench.hold(8, weight)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1, station.brews.brews
    assert station.brews.last["duration"] >= 45, station.brews.last["duration"]
