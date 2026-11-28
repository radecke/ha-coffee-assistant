"""Basic mode, A1 (fix round 1): the adapter's synthetic timer count must not
run on across brews. A second shot after a long pause (or after the scale was
off) used to start from the old count: its start was placed far too early and
the pause ended up in the brew's duration (stored brew 60 s instead of 30 s).

Probes of the technical review (second brew, scale off between brews) are the
integration tests; the unit tests pin the adapter's rule."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import (  # noqa: E402,F401
    WEIGHT_ATTRS,
    Bench,
    Recorder,
    _setup,
    basic_clock,
    put,
    start,
)
from test_integration import DETECTION  # noqa: E402

from custom_components.coffee_assistant.basic import COUNT_CONTINUE_SECONDS  # noqa: E402


async def _shot(hass, clock, bench, seconds=30.0):
    await put(hass, TIMER, "on")
    start_t = clock.t
    weight = 0.0
    while clock.t - start_t < seconds:
        if clock.t - start_t > 5:
            weight += 1.8 * 0.2
        await bench.frame(weight)
    await put(hass, TIMER, "off")
    await bench.hold(6, weight)
    await hass.async_block_till_done()
    return start_t, weight


# --------------------------------------------------------- adapter, unit


async def test_count_restarts_at_zero_after_a_long_pause(hass, clock) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 30
    await put(hass, TIMER, "off")
    assert scale.diagnostics()["timer_count"] == 30
    clock.t += COUNT_CONTINUE_SECONDS + 1
    rec.samples.clear()
    rec.timer.clear()
    await put(hass, TIMER, "on")
    # A frame with the count 0 (same weight) comes before the timer state.
    assert [(s[0], s[2]) for s in rec.samples] == [(5.0, 0)]
    assert rec.timer == [(True, False)]
    assert scale.diagnostics()["timer_count"] == 0
    clock.t += 7
    assert scale.diagnostics()["timer_count"] == 7


async def test_count_continues_within_the_resume_window(hass, clock) -> None:
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, WEIGHT, "5.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 30
    await put(hass, TIMER, "off")
    clock.t += COUNT_CONTINUE_SECONDS - 1
    rec.samples.clear()
    await put(hass, TIMER, "on")
    assert rec.samples == []  # no extra frame, nothing reset
    clock.t += 5
    assert scale.diagnostics()["timer_count"] == 35


async def test_count_restarts_after_the_timer_was_unavailable(hass, clock) -> None:
    """The scale went off (entity unavailable) and came back later."""
    set_scale_entities(hass)
    scale, rec = await start(hass)
    await put(hass, WEIGHT, "0.0", WEIGHT_ATTRS)
    await put(hass, TIMER, "on")
    clock.t += 30
    await put(hass, TIMER, "off")
    await put(hass, TIMER, "unavailable")
    clock.t += 3600
    await put(hass, TIMER, "off")
    assert scale.diagnostics()["timer_count"] == 30  # held until it runs
    await put(hass, TIMER, "on")
    assert scale.diagnostics()["timer_count"] == 0


# ------------------------------------------------------ integration probes


@pytest.mark.parametrize("pause", [60.0, 400.0])
async def test_second_brew_starts_at_its_own_start(hass, clock, pause) -> None:
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 1
    clock.t += pause  # the cup stays on the scale meanwhile
    bench.next_tick = clock.t
    await bench.hold(3, -150.0)  # cup lifted
    await bench.hold(3, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 2
    assert 28 <= station.brews.last["duration"] <= 32, station.brews.last["duration"]


async def test_second_brew_after_the_scale_switched_itself_off(hass, clock) -> None:
    set_scale_entities(hass)
    entry = basic_entry(**DETECTION)
    await _setup(hass, entry)
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 1
    await bench.hold(2, -150.0)  # cup taken away right after the brew
    await bench.hold(2, 0.0)
    # The battery scale switches itself off and is back one hour later.
    await put(hass, WEIGHT, "unavailable", WEIGHT_ATTRS)
    await put(hass, TIMER, "unavailable")
    clock.t += 3600
    bench.next_tick = clock.t
    await put(hass, TIMER, "off")
    await bench.hold(3, 0.0)
    await _shot(hass, clock, bench)
    assert station.brews.brew_count == 2
    assert 28 <= station.brews.last["duration"] <= 32, station.brews.last["duration"]
