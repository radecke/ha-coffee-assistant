"""The profile run's phase changes in the live stream (1.4.4, decision 0088).

``profile_phases`` carries ``[t - relay_offset, index, name, reason]`` - the
format and time base of the stored ``throttle.phases`` - as a whole list,
in ``live_start`` always and in ``live_points`` only when it changed. Each
hardware stage has its own test: scale only, pump control, pressure sensor,
mode ``observe`` and the pump device (ESP32).
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from conftest import Clock  # noqa: E402
from test_device_mode import RAMP, Device, _register, _station  # noqa: E402
from test_integration import DeviceState, Scale, _setup, mock_plug  # noqa: E402
from test_live_delta import _collect  # noqa: E402
from test_pressure_profiles_ha import _tare  # noqa: E402
from test_profiles_ha import _setup_profiles, _tare as _tare_profiles  # noqa: E402
from test_throttle_ha import Pump, ThrottleClock, _relay, _setup_throttle, _shot  # noqa: E402

from custom_components.coffee_assistant import throttle as throttle_mod  # noqa: E402
from custom_components.coffee_assistant.live import LIVE_POINTS, LIVE_START  # noqa: E402

KEY = "profile_phases"
COUNT = "profile_phase_count"


@pytest.fixture
def tclock(clock: Clock) -> Generator[Clock]:
    with patch.object(throttle_mod, "time", ThrottleClock(clock)):
        yield clock


def _lists(live: list[dict[str, Any]]) -> list[tuple[str, list]]:
    """(type, list) of every stream message that carries the key."""
    return [(m["type"], m[KEY]) for m in live if m["type"] in (LIVE_START, LIVE_POINTS) and KEY in m]


def _check_format(phases: list) -> None:
    for entry in phases:
        assert isinstance(entry, list) and len(entry) == 4
        t, index, name, reason = entry
        assert isinstance(t, float) and t == round(t, 2)
        assert isinstance(index, int)
        assert name is None or isinstance(name, str)
        assert reason is None or isinstance(reason, str)


async def test_pump_control_list_in_start_and_only_changes_in_ticks(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_profiles(hass, entry, profile="soft_preinfusion")
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, tclock)
    live = _collect(hass, entry)
    _tare_profiles(scale)
    await _shot(hass, scale, tclock, pump=Pump(hass, step=2.0))
    seen = _lists(live)
    assert seen
    _check_format(seen[0][1])
    # Delta: a tick carries the list only when it differs from the one before.
    previous: list | None = None
    ticks = 0
    for msg in live:
        if msg["type"] not in (LIVE_START, LIVE_POINTS):
            continue
        if KEY in msg:
            if msg["type"] == LIVE_POINTS:
                ticks += 1
                assert msg[KEY] != previous
            previous = msg[KEY]
    assert ticks >= 1 and previous is not None and len(previous) >= 2
    # Every list is a prefix of the next one (changes are only appended).
    lists = [lst for _, lst in seen]
    assert all(b[: len(a)] == a for a, b in zip(lists, lists[1:]))
    # Same values and time base as the stored brew.
    stored = station.brews.last["throttle"]["phases"]
    assert stored[: len(previous)] == previous
    assert len(stored) - len(previous) <= 1  # only the closing "end" entry may come after the last tick
    # The record carries the same entries the live list ended with.
    assert [p[2] for p in previous][:2] == [p[2] for p in stored][:2]
    # The count is in the first message that has the list, and never again.
    counted = [m for m in live if COUNT in m]
    assert counted and counted[0].get(KEY) is not None
    assert {m[COUNT] for m in counted} == {len(stored) - 1}  # "end" is no phase
    assert all(m["type"] == LIVE_START or m is counted[0] for m in counted)
    # Existing fields stay.
    assert any("phase" in (m.get("throttle") or {}) for m in live if "throttle" in m)


async def test_snapshot_mid_brew_holds_every_change_so_far(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A card opened in the middle of the brew gets the whole list."""
    station = await _station(hass, entry, RAMP)
    _register(hass, entry)
    pump = Pump(hass, step=1.0)
    Device(hass)
    live = _collect(hass, entry)
    scale = Scale(station, tclock)
    _tare(scale)
    await _shot(hass, scale, tclock, pump=pump, seconds=6.0)
    snap = station.live_snapshot()
    assert snap["type"] == LIVE_START
    # Device mode (ESP32): the list comes from the run in Home Assistant.
    names = [p[2] for p in snap[KEY]]
    assert names == ["Pre", "Ramp"], snap[KEY]
    assert [p[1] for p in snap[KEY]] == [0, 1]
    assert snap[KEY][0][0] < snap[KEY][1][0]
    assert snap[COUNT] == 2  # the profile's phases, also those not begun
    _check_format(snap[KEY])
    sent = [lst for _, lst in _lists(live)]
    assert sent[-1] == snap[KEY]
    # And a message built for a new start also has everything so far.
    full = station._live.start_message(  # noqa: SLF001
        station.brew_tracker, station._now()  # noqa: SLF001
    )
    assert full[KEY] == snap[KEY]
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    stored = station.brews.last["throttle"]["phases"] if station.brews.last else None
    if stored is not None:
        assert stored[: len(snap[KEY])] == snap[KEY]


async def test_pressure_sensor_stage_has_the_same_list(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Pressure sensor and the loop in Home Assistant (no device)."""
    station = await _station(hass, entry, RAMP)
    pump = Pump(hass, step=1.0)
    live = _collect(hass, entry)
    scale = Scale(station, tclock)
    _tare(scale)
    await _shot(hass, scale, tclock, pump=pump, seconds=6.0)
    last = _lists(live)[-1][1]
    assert [p[2] for p in last] == ["Pre", "Ramp"]
    assert station.live_snapshot()[COUNT] == 2
    _check_format(last)
    assert station.live_snapshot()[KEY] == last


async def test_observe_sends_the_list_too(hass: HomeAssistant, entry, tclock) -> None:
    await _setup_profiles(hass, entry, mode="observe", profile="blooming")
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, tclock)
    live = _collect(hass, entry)
    _tare_profiles(scale)
    await _shot(hass, scale, tclock, pump=None, seconds=50.0)
    seen = _lists(live)
    assert seen and len(seen[-1][1]) >= 2
    assert station.brews.last["throttle"]["profile"] == "blooming"
    assert {m[COUNT] for m in live if COUNT in m} == {3}
    stored = station.brews.last["throttle"]["phases"]
    assert stored[: len(seen[-1][1])] == seen[-1][1]


async def test_no_profile_run_gives_an_empty_list_and_no_deltas(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Pump control without a pump profile run (the target time throttle): no phases."""
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    live = _collect(hass, entry)
    await _shot(hass, Scale(entry.runtime_data, tclock), tclock, pump=Pump(hass), seconds=24.0)
    seen = _lists(live)
    assert seen and all(lst == [] for _, lst in seen)
    assert len(seen) == 1  # the empty list goes out once, never again
    assert not any(COUNT in m for m in live)  # no profile run: no count


async def test_scale_only_has_no_field_and_no_error(
    hass: HomeAssistant, entry, clock: Clock
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    live = _collect(hass, entry)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), lambda r: 1.8 if r > 3 else 0.0)
    await hass.async_block_till_done()
    stream = [m for m in live if m["type"] in (LIVE_START, LIVE_POINTS)]
    assert stream
    assert all(KEY not in m and COUNT not in m for m in stream)
    assert KEY not in station.live_snapshot() and COUNT not in station.live_snapshot()
