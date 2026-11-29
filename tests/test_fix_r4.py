"""Fix round 4 (G1): a second shot that continues the scale timer without a
reset after a brew the station ended (Brew switch off, auto-stop, basic-mode
cut) starts where it really starts and has its real duration.

Tracker level: the seven cases of the round-4 probe (timer continued without
reset: the count of the ended run is the base; timer reset: base 0).
Station level: Brew switch brew with a scale (FakeProvider), second shot by
continuing the scale timer.
"""
from __future__ import annotations
import pytest

from test_basic_mode import basic_clock  # noqa: F401
from custom_components.coffee_assistant.brew import BrewConfig, BrewTracker


def _tracker_run(kind: str):
    """Timer brew of 30 s ended by the station (stop_now); then a second shot."""
    tr = BrewTracker(BrewConfig())
    t = 1000.0
    out = []
    def frame(w, c):
        nonlocal t
        for r in (tr.feed_sample(t, w, 0.0, c, t), tr.tick(t)):
            if r: out.append(r)
        t += 0.1
    for _ in range(30): frame(0.0, 0)
    tr.feed_timer_state(t, True)
    t0 = t; w = 0.0
    for i in range(300):
        if i > 50: w += 0.18
        frame(w, int(t - t0))
    r = tr.stop_now(t, tail=True)
    if r: out.append(r)
    count = 30
    if kind.startswith("stopped_at_once"):
        tr.feed_timer_state(t, False)          # stop command worked
        for _ in range(100): frame(w, count)
    else:                                      # counted on 10 s, then stopped (status first)
        for i in range(100): frame(w, 30 + int(i / 10))
        count = 40
        tr.feed_timer_state(t, False)
        for _ in range(50): frame(w, count)
    for _ in range(20): frame(-150.0, count)   # cup lifted
    for _ in range(50): frame(0.0, count)      # new cup, tared
    s2 = t
    if kind.endswith("continue"):              # timer continued, no reset
        if "status" in kind: tr.feed_timer_state(t, True)
        base = count
    else:                                      # timer reset to 0, then started
        tr.feed_timer_state(t, False, reset=True)
        for _ in range(10): frame(0.0, 0)
        s2 = t
        if "status" in kind: tr.feed_timer_state(t, True)
        base = 0
    w = 0.0
    for i in range(250):
        if i > 50: w += 0.18
        frame(w, base + int(t - s2))
    tr.feed_timer_state(t, False)
    for _ in range(100): frame(w, base + 25)
    return [(round(r.start - t0, 1), round(r.duration, 1)) for r in out], round(s2 - t0, 1), tr.state


@pytest.mark.parametrize("kind", [
    "stopped_at_once/status_continue", "stopped_at_once/nostatus_continue",
    "counted_on/status_continue", "counted_on/nostatus_continue",
    "counted_on/status_reset", "counted_on/nostatus_reset",
    "stopped_at_once/status_reset",
])
def test_second_shot_after_station_ended_brew(kind):
    res, s2, state = _tracker_run(kind)
    assert state == "idle"
    assert len(res) == 2, res
    assert res[0] == (0.0, 30.0)
    start, duration = res[1]
    assert start == pytest.approx(s2, abs=1.0), (start, s2)  # not 30 s early
    assert duration == pytest.approx(25.0, abs=1.0), duration


async def test_station_second_shot_continuing_the_timer_after_a_brew_switch_stop(
    hass, clock, provider
):
    """Brew switch brew ended by hand, the scale timer then continued without
    a reset (cup swapped): the second shot is stored with its real start and
    duration, not with the first shot's count added."""
    from datetime import datetime

    from custom_components.coffee_assistant.const import DOMAIN
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from scale_sim import DeviceState, Scale
    from test_basic_mode import _setup  # noqa: F401
    from test_brew_switch import PROVIDER_SWITCH, press
    from test_integration import OPTIONS

    entry = MockConfigEntry(domain=DOMAIN, title="Microbalance", options={**OPTIONS})
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    await press(hass, PROVIDER_SWITCH, True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(
        20, lambda r: min(40.0, max(0.0, round((r - 3) * 2.0, 1))), 2.0
    )
    await hass.async_block_till_done()
    await press(hass, PROVIDER_SWITCH, False)  # ended by hand
    scale.frozen = scale.timer()  # the timer stopped at its count
    scale.status(DeviceState.TIMER_PAUSE)
    stop_count = scale.frozen
    assert stop_count >= 19
    scale.run(8, 40.0)  # the tail
    await hass.async_block_till_done()
    assert station.brews.brew_count == 1
    scale.run(3, -150.0)  # cup lifted
    scale.run(4, 0.0)  # new cup, tared
    # Continue the timer: counts on from the stop count, no reset.
    second_start = clock.t
    scale.timer_start = clock.t - stop_count
    scale.frozen = None
    scale.status(DeviceState.TIMING)
    scale.run(
        22, lambda r: min(40.0, max(0.0, round((r - 3) * 2.0, 1))), 2.0
    )
    scale.frozen = scale.timer()
    scale.status(DeviceState.TIMER_PAUSE)
    scale.run(8, 40.0)
    await hass.async_block_till_done()
    assert station.brews.brew_count == 2
    last = station.brews.last
    assert last["duration"] == pytest.approx(22.0, abs=2.0)
    started = datetime.fromisoformat(last["start"]).timestamp()
    assert started == pytest.approx(clock.time() - (clock.t - second_start), abs=3.0)


# ---- documented behavior: the timer entity of an ended run in the options ----

async def test_run_flag_follows_the_station_not_the_timer_entity_option(hass, clock):
    """Pins what README/docs say (G3): the ended-run flag lives in the store.
    Changing the timer entity in the options keeps it: the new entity is
    ignored while it is on and releases the flag with its first ``off``;
    removing the entity keeps the flag, a later entity starts from it."""
    from test_basic_mode import put
    from test_fix_r3 import _brew_to_autostop, _env

    from custom_components.coffee_assistant.const import CONF_TIMER_ENTITY

    entry, station, bench, calls = await _env(hass, clock)
    w = await _brew_to_autostop(hass, clock, station, bench, calls)
    await bench.hold(3, w)
    assert station.brews.timer_run_ended
    other = "binary_sensor.other_timer"
    hass.states.async_set(other, "on")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_TIMER_ENTITY: other}
    )
    await hass.async_block_till_done()
    station = entry.runtime_data
    assert station.brews.timer_run_ended  # kept
    from test_basic_mode import Bench

    bench = Bench(hass, clock, station)
    await bench.hold(10, w)
    assert station.brews.brew_count == 1 and station.brew_tracker.state == "idle"
    await put(hass, other, "off")
    await bench.hold(3, w)
    assert not station.brews.timer_run_ended  # released by the new entity's off
    # Removing the entity: the flag is not touched.
    station.brews.set_timer_run_ended(True)
    opts = {k: v for k, v in entry.options.items() if k != CONF_TIMER_ENTITY}
    hass.config_entries.async_update_entry(entry, options=opts)
    await hass.async_block_till_done()
    assert entry.runtime_data.brews.timer_run_ended
