"""Fix round 3 (E1-E3): a timer that runs on after the station ended a brew.

E1 (tracker): after ``stop_now`` with the scale timer counting on, a status
"stopped" that comes before the frame with the last count step must not let
that frame start a second brew with the old start.
E2/E3 (basic mode): the timer entity of a brew the station ended goes
``unavailable`` and back to ``on``, or the entry is reloaded while it still
runs: no new brew until the entity was ``off`` once (kept in the store).
The neighbours pin what must stay: a pause inside the window continues, a real
new shot after off -> on starts, a restart in the middle of a timer brew
restores it as before.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, basic_entry, set_scale_entities  # noqa: E402
from test_basic_mode import (  # noqa: E402,F401
    Bench,
    _setup,
    basic_clock,
    put,
)
from test_brew_switch import (  # noqa: E402
    BASIC_SWITCH,
    PROVIDER_SWITCH,
    mock_machine,
    press,
    shown,
)
from test_integration import (  # noqa: E402
    DETECTION,
    OPTIONS,
    PLUG,
    PLUG_ATTRS,
    mock_plug,
)

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.coffee_assistant.brew import BrewConfig, BrewTracker  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

# ------------------------------------------------------------------ E1


def _tracker_run(manual: bool, order: str):
    """Brew 30 s, the station ends it (stop command failed), the scale timer
    counts on 10 s, the user stops it right after a count step."""
    tr = BrewTracker(BrewConfig())
    t = 1000.0
    results = []

    def frame(w, c):
        nonlocal t
        r = tr.feed_sample(t, w, 0.0, c, t)
        if r:
            results.append(r)

    for _ in range(30):
        frame(0.0, 0)
        t += 0.1
    if manual:
        tr.start_manual(t)
    else:
        tr.feed_timer_state(t, True)
    t0 = t
    w = 0.0
    for i in range(300):
        if i > 50:
            w += 0.18
        frame(w, int(t - t0))
        r = tr.tick(t)
        if r:
            results.append(r)
        t += 0.1
    r = tr.stop_now(t, tail=False)
    if r:
        results.append(r)
    for _ in range(100):
        frame(w, int(t - t0))
        r = tr.tick(t)
        if r:
            results.append(r)
        t += 0.1
    final = int(t - 0.1 - t0) + 1
    if order == "status_first":
        tr.feed_timer_state(t, False)
        frame(w, final)
        t += 0.1
    elif order == "frame_first":
        frame(w, final)
        t += 0.1
        tr.feed_timer_state(t, False)
    else:
        frame(w, final)
        t += 0.1
    for _ in range(100):
        frame(w, final)
        r = tr.tick(t)
        if r:
            results.append(r)
        t += 0.1
    return tr, t, t0, final, results


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("order", ["status_first", "frame_first", "no_status"])
def test_late_count_step_after_the_status_is_no_second_brew(manual, order):
    tr, _t, t0, _final, results = _tracker_run(manual, order)
    assert len(results) == 1, [(round(r.start - t0, 1), r.duration) for r in results]
    assert results[0].duration == pytest.approx(30.0, abs=1.0)
    assert tr.state == "idle"


@pytest.mark.parametrize("manual", [False, True])
def test_a_new_shot_after_the_stopped_timer_still_starts(manual):
    """The floor swallows only the one late step: a status "running" with the
    next count, or a count beyond it, is a real new shot."""
    for how in ("status", "reset", "count_on"):
        tr, t, t0, final, results = _tracker_run(manual, "status_first")
        assert len(results) == 1
        before = len(results)
        if how == "status":
            tr.feed_timer_state(t, True)
            c0 = final
        elif how == "reset":
            tr.feed_timer_state(t, False, reset=True)
            c0 = 0
        else:
            c0 = final + 1  # the timer pressed again, counting on from there
        w = 0.0
        for i in range(120):
            if i > 20:
                w += 0.18
            r = tr.feed_sample(t, w, 0.0, c0 + int(i * 0.1), t)
            if r:
                results.append(r)
            r = tr.tick(t)
            if r:
                results.append(r)
            t += 0.1
        assert tr.running or len(results) > before, how


async def test_station_stop_failed_timer_runs_on_status_before_last_count(
    hass, clock, provider
):
    """Provider station: Brew switch brew, the scale timer also runs, the
    auto-stop ends it, the scale's stop command fails, the timer counts on;
    the status "stopped" comes before the last count frame: one brew."""

    async def failing_stop() -> None:
        raise OSError("link lost")

    provider.async_stop_timer = failing_stop  # type: ignore[method-assign]
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    entry = MockConfigEntry(
        domain=DOMAIN, title="Microbalance", options={**OPTIONS, "stop_switch": PLUG}
    )
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    _on, off_calls = mock_machine(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.microbalance_target_ratio", "value": 38.0 / 18.0},
        blocking=True,
    )
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await press(hass, PROVIDER_SWITCH, True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    shot_t = clock.t
    for _ in range(60):
        scale.run(
            1, lambda r: min(36.0, max(0.0, round((clock.t - shot_t + r) * 1.8, 1))), 1.8
        )
        await hass.async_block_till_done()
        if off_calls and not station.brew_tracker.running:
            break
    assert off_calls and not station.brew_tracker.running
    assert shown(hass, PROVIDER_SWITCH) == "off"
    # The timer counts on; just before its next step the user stops it.
    scale.run(8, 36.4)
    while int(clock.t + 0.1 - scale.timer_start) == int(clock.t - scale.timer_start):
        scale.run(0.1, 36.4)
    final = int(clock.t + 0.1 - scale.timer_start)
    scale.status(DeviceState.TIMER_PAUSE)  # the status first ...
    scale.frozen = final
    scale.run(0.1, 36.4)  # ... then the frame with the last count
    scale.run(12, 36.4)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1
    assert station.brew_tracker.state == "idle"


# ---------------------------------------------------------- E2 / E3 (basic)


async def _brew_to_autostop(hass, clock, station, bench, calls):
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    n = len(calls)
    await put(hass, TIMER, "on")
    start_t = clock.t
    weight, cut_t = 0.0, None
    while clock.t - start_t < 80:
        if cut_t is None and len(calls) > n:
            cut_t = clock.t
        if clock.t - start_t > 5 and (cut_t is None or clock.t < cut_t + 1.0):
            weight += 1.8 * 0.2
        await bench.frame(weight)
        if cut_t is not None and station.brew_tracker.state == "idle":
            break
    assert cut_t is not None
    return weight


async def _env(hass, clock):
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 2.0},
        blocking=True,
    )
    return entry, station, Bench(hass, clock, station), calls


async def test_timer_unavailable_then_on_again_is_no_new_brew(hass, clock):
    entry, station, bench, calls = await _env(hass, clock)
    w = await _brew_to_autostop(hass, clock, station, bench, calls)
    assert station.brews.brew_count == 1
    await bench.hold(3, w)
    await put(hass, TIMER, "unavailable")
    await bench.hold(1, w)
    await put(hass, TIMER, "on")
    await bench.hold(12, w)
    assert station.brews.brew_count == 1 and station.brew_tracker.state == "idle"
    await put(hass, TIMER, "off")
    await bench.hold(8, w)
    assert station.brews.brew_count == 1 and station.brew_tracker.state == "idle"


async def test_new_shot_after_off_and_on_starts_a_brew(hass, clock):
    """After the entity was off once, the next on is a real new brew."""
    entry, station, bench, calls = await _env(hass, clock)
    w = await _brew_to_autostop(hass, clock, station, bench, calls)
    await bench.hold(3, w)
    await put(hass, TIMER, "unavailable")
    await bench.hold(1, w)
    await put(hass, TIMER, "on")
    await bench.hold(4, w)
    await put(hass, TIMER, "off")
    await bench.hold(4, w)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await _brew_to_autostop(hass, clock, station, bench, calls)
    await put(hass, TIMER, "off")
    await bench.hold(6, 40.0)
    assert station.brews.brew_count == 2


async def test_reload_while_the_timer_still_runs_is_no_new_brew(hass, clock):
    entry, station, bench, calls = await _env(hass, clock)
    w = await _brew_to_autostop(hass, clock, station, bench, calls)
    await bench.hold(3, w)
    assert station.brews.timer_run_ended
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert station.brews.timer_run_ended  # kept in the store, not in options
    assert "timer_run_ended" not in entry.options
    bench = Bench(hass, clock, station)
    await bench.hold(14, w)
    assert station.brews.brew_count == 1 and station.brew_tracker.state == "idle"
    await put(hass, TIMER, "off")
    await bench.hold(8, w)
    assert station.brews.brew_count == 1
    assert not getattr(station.brews, "timer_run_ended", False)  # released by the off
    # ... and the next real brew is recorded.
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await _brew_to_autostop(hass, clock, station, bench, calls)
    await put(hass, TIMER, "off")
    await bench.hold(6, 40.0)
    assert station.brews.brew_count == 2


async def test_brew_switch_still_starts_while_the_ended_run_goes_on(hass, clock):
    entry, station, bench, calls = await _env(hass, clock)
    w = await _brew_to_autostop(hass, clock, station, bench, calls)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    bench = Bench(hass, clock, station)
    await bench.hold(3, w)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await press(hass, BASIC_SWITCH, True)
    assert shown(hass) == "on" and station.brew_tracker.running


async def test_restart_in_the_middle_of_a_timer_brew_restores_it_as_before(hass, clock):
    """A brew NOT ended by the station: no ended flag, nothing is suppressed
    after the reload; restore_active behaves exactly as before."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    calls = mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 5.0},
        blocking=True,
    )
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "on")
    weight = 0.0
    for i in range(50):
        if i > 10:
            weight += 0.36
        await bench.frame(weight)
    assert station.brew_tracker.running and not getattr(station.brews, "timer_run_ended", False)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert not getattr(station.brews, "timer_run_ended", False)
    bench = Bench(hass, clock, station)
    for i in range(50):
        weight += 0.36
        await bench.frame(weight)
    assert station.brew_tracker.running
    await put(hass, TIMER, "off")
    await bench.hold(8, weight)
    # Unchanged since 00cd6df: the adapter's count is the host clock, so it
    # restarts at 0 with the reload and the tracker closes the restored brew
    # and starts the next one (two brews, 9.8 s and 10.0 s). This test pins
    # that the fix leaves this path alone (no ended flag, no suppression).
    assert station.brews.brew_count == 2 and not calls
    assert [b["duration"] for b in station.brews.brews] == [9.8, 10.0]


async def test_a_pause_inside_the_window_still_continues(hass, clock):
    """Timer entity off and on again within the window, the station did not
    end the brew: the same brew continues (no flag, no suppression)."""
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, **DETECTION)
    await _setup(hass, entry)
    mock_plug(hass)
    station = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.kitchen_target_ratio", "value": 5.0},
        blocking=True,
    )
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    await bench.hold(5, 18.0)
    await bench.hold(2, -150.0)
    await bench.hold(2, 0.0)
    await put(hass, TIMER, "on")
    weight = 0.0
    for i in range(60):
        if i > 10:
            weight += 0.3
        await bench.frame(weight)
    await put(hass, TIMER, "off")
    await bench.hold(6, weight)  # pause (bloom)
    await put(hass, TIMER, "on")
    for _ in range(60):
        weight += 0.3
        await bench.frame(weight)
    await put(hass, TIMER, "off")
    await bench.hold(8, weight)
    assert station.brews.brew_count == 1
    assert not getattr(station.brews, "timer_run_ended", False)
    assert station.brews.last["duration"] > 20
