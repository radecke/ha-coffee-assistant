"""Live push as deltas (1.2.0a3, decision D33 of the run latenz-druckgeraet).

The power trace and the phase records go out as new points only
(``power_points`` / ``power_reset``), ``throttle`` / ``target`` only when
changed, and the open 0.25 s bucket as ``open_point``. The client rebuilt
from the deltas equals the full ``throttle`` of the legacy stream, and a
tick after 30 s of brewing is at most a quarter of the old one.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from collections.abc import Generator  # noqa: E402
from unittest.mock import patch  # noqa: E402

from homeassistant.core import HomeAssistant, callback  # noqa: E402
from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: E402

from conftest import Clock  # noqa: E402
from test_integration import Scale, mock_plug  # noqa: E402
from test_profiles_ha import _setup_profiles, _tare  # noqa: E402
from test_throttle_ha import Pump, ThrottleClock, _setup_throttle, _shot  # noqa: E402

from custom_components.coffee_assistant import const, throttle as throttle_mod  # noqa: E402
from custom_components.coffee_assistant.const import SIGNAL_LIVE  # noqa: E402
from custom_components.coffee_assistant.live import (  # noqa: E402
    LIVE_FORMAT,
    LIVE_POINTS,
    LIVE_START,
)


@pytest.fixture
def tclock(clock: Clock) -> Generator[Clock]:
    with patch.object(throttle_mod, "time", ThrottleClock(clock)):
        yield clock


def _collect(hass: HomeAssistant, entry) -> list[dict[str, Any]]:
    live: list[dict[str, Any]] = []
    async_dispatcher_connect(
        hass, SIGNAL_LIVE.format(entry.entry_id), callback(lambda m: live.append(m))
    )
    return live


class Client:
    """What the card keeps of the stream (the rules of decision D33)."""

    def __init__(self) -> None:
        self.power: list[list[float]] = []
        self.flow_phases: list = []
        self.pressure_phases: list = []
        self.throttle: dict | None = None
        self.target: Any = None
        self.points: list = []
        self.open_point: Any = None

    def feed(self, msg: dict[str, Any]) -> None:
        if msg["type"] not in (LIVE_START, LIVE_POINTS):
            return
        if msg["type"] == LIVE_START:
            assert msg["live_format"] == LIVE_FORMAT
            if "power_points" in msg:
                assert msg["power_reset"] is True
        if msg.get("power_reset"):
            self.power = []
        self.power += msg.get("power_points", [])
        for key in ("flow_phases", "pressure_phases"):
            if key in msg:
                setattr(self, key, msg[key])
        if "throttle" in msg:
            self.throttle = msg["throttle"]
        if "target" in msg:
            self.target = msg["target"]
        self.points += msg["points"]
        self.open_point = msg["open_point"]


async def _brew_target_time(hass, entry, tclock) -> list[dict[str, Any]]:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    pump = Pump(hass)
    live = _collect(hass, entry)
    await _shot(hass, Scale(entry.runtime_data, tclock), tclock, pump=pump, seconds=24.0)
    return live


async def test_deltas_rebuild_the_legacy_stream(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Legacy (full ``throttle.power`` next to the deltas) and the deltas
    agree on every message of a throttled shot."""
    # (The default is off since the card reads the deltas: the legacy stream is asked for here.)
    assert const.LIVE_LEGACY_TRACES is False
    with patch.object(const, "LIVE_LEGACY_TRACES", True):
        live = await _brew_target_time(hass, entry, tclock)
    client = Client()
    seen = 0
    for msg in live:
        client.feed(msg)
        full = (msg.get("throttle") or {}).get("power")
        if full is not None:
            seen += 1
            assert client.power == full
    assert seen > 20 and len(client.power) > 1
    first = next(m for m in live if "power_points" in m)
    assert first["power_reset"] is True


async def test_compact_stream_omits_what_did_not_change(
    hass: HomeAssistant, entry, tclock
) -> None:
    with patch.object(const, "LIVE_LEGACY_TRACES", False):
        live = await _brew_target_time(hass, entry, tclock)
    ticks = [m for m in live if m["type"] == LIVE_POINTS]
    assert ticks
    for msg in live:
        th = msg.get("throttle") or {}
        assert not {"power", "flow_phases", "pressure_phases"} & set(th)
    assert any("throttle" not in m for m in ticks)  # sent only on change
    assert any("power_points" not in m for m in ticks)  # nothing new, nothing sent
    assert any(m.get("open_point") for m in ticks)
    client = Client()
    for msg in live:
        client.feed(msg)
    assert client.power and client.power[0][1] == 100.0 and len(client.power) > 1
    assert client.throttle and client.throttle["target_time"] == 30.0


async def test_late_subscriber_snapshot_has_what_was_sent(
    hass: HomeAssistant, entry, tclock
) -> None:
    with patch.object(const, "LIVE_LEGACY_TRACES", False):
        await _setup_throttle(hass, entry)
        mock_plug(hass)
        pump = Pump(hass)
        live = _collect(hass, entry)
        station = entry.runtime_data
        await _shot(hass, Scale(station, tclock), tclock, pump=pump, seconds=14.0)
        client = Client()
        for msg in live:
            client.feed(msg)
        snap = station.live_snapshot()
        assert snap["type"] == LIVE_START and snap["power_reset"] is True
        assert snap["power_points"] == client.power
        late = Client()
        late.feed(snap)
        assert late.power == client.power


async def test_profile_run_trace_delta_survives_thinning(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A profile run's trace thins past 400 points: the stream resets."""
    await _setup_profiles(hass, entry, profile="blooming")
    mock_plug(hass)
    station = entry.runtime_data
    scale = Scale(station, tclock)
    with patch.object(const, "LIVE_LEGACY_TRACES", False):
        live = _collect(hass, entry)
        _tare(scale)
        await _shot(hass, scale, tclock, pump=Pump(hass), seconds=8.0)
        brew = station.autostop.throttle._brew  # noqa: SLF001
        run = station.autostop.throttle.profiles.run_for(brew)
        client = Client()
        for msg in live:
            client.feed(msg)
        assert run is not None and run.run is not None
        offset = brew.relay_offset or 0.0
        assert client.power == [[round(t - offset, 2), p] for t, p in run.run.trace]
        # Thin the trace like ProfileRun._trace does: the next tick resets.
        for i in range(450):
            run.run._trace(100.0 + i, 50.0 + (i % 2))  # noqa: SLF001
        message = station._live.update_message(  # noqa: SLF001
            station.brew_tracker, station._now()  # noqa: SLF001
        )
        assert message is not None and message["power_reset"] is True
        client.feed(message)
        assert client.power == [[round(t - offset, 2), p] for t, p in run.run.trace]


_DELTA_KEYS = (
    "live_format", "power_points", "power_reset", "flow_phases", "pressure_phases",
    "profile_phases", "profile_phase_count", "open_point",
)


async def _payload_of_a_tick(
    hass: HomeAssistant, entry, tclock, legacy: bool
) -> float:
    """JSON bytes of a ``live_points`` tick after 30 s of brewing, mean of ten."""
    with patch.object(const, "LIVE_LEGACY_TRACES", legacy):
        await _setup_profiles(hass, entry, profile="allonge")
        mock_plug(hass)
        station = entry.runtime_data
        scale = Scale(station, tclock)
        live = _collect(hass, entry)
        _tare(scale)
        await _shot(hass, scale, tclock, pump=Pump(hass), seconds=45.0, qa=0.3)
    ticks = [m for m in live if m["type"] == LIVE_POINTS]
    # A tick that carries ``profile_phases`` (1.4.4) is a phase change: rare
    # (a few per brew), so it is not the typical tick this budget is about.
    chosen = [m for m in ticks if m["elapsed"] >= 30.0 and "profile_phases" not in m][:10]
    assert len(chosen) == 10, len(ticks)
    if legacy:
        chosen = [{k: v for k, v in m.items() if k not in _DELTA_KEYS} for m in chosen]
    size = sum(len(json.dumps(m, separators=(",", ":"))) for m in chosen) / len(chosen)
    print(f"PAYLOAD legacy={legacy}: {size:.0f} bytes per tick")
    print("SAMPLE", json.dumps(chosen[3], separators=(",", ":")))
    return size


async def test_payload_of_a_tick_after_30_s_is_at_most_a_quarter(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Measured on the same shot (profile with a flow phase, ~45 s): a
    ``live_points`` tick after 30 s of brewing, JSON bytes, mean of ten.
    ``before`` is the legacy stream without the delta keys (= the format of
    1.2.0a2), ``after`` the compact deltas. Both run in this one test (the
    entry is unloaded between them), so it does not depend on the order or the
    worker of two separate tests."""
    before = await _payload_of_a_tick(hass, entry, tclock, True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    after = await _payload_of_a_tick(hass, entry, tclock, False)
    assert before > 0
    assert after <= 0.25 * before, (after, before)


async def test_live_notify_writes_only_the_live_sensors(
    hass: HomeAssistant, entry, tclock
) -> None:
    """1.2.0a3: ``notify(live_only=True)`` reaches the two live sensors, not
    the settings entities; a settings change reaches the settings entities
    only when their state or attributes differ."""
    from homeassistant.helpers import entity as ha_entity

    await _setup_profiles(hass, entry, profile="allonge")
    throttle = entry.runtime_data.autostop.throttle
    writes: dict[str, int] = {}
    original = ha_entity.Entity.async_write_ha_state

    def spy(self):
        writes[self.entity_id] = writes.get(self.entity_id, 0) + 1
        return original(self)

    with patch.object(ha_entity.Entity, "async_write_ha_state", spy):
        throttle.last_power = 55.0
        throttle.notify(live_only=True)
        live = dict(writes)
        writes.clear()
        throttle.notify()  # nothing changed: settings entities stay quiet
        quiet = dict(writes)
        writes.clear()
        throttle.set_pump_min(20.0)  # a real settings change
        changed = dict(writes)
    assert set(live) == {
        "sensor.microbalance_last_pump_power",
        "sensor.microbalance_predicted_shot_time",
    }
    assert set(quiet) == set(live)
    assert "number.microbalance_pump_minimum" in changed or any(
        "pump_minimum" in e for e in changed
    )


async def test_pump_command_goes_out_before_the_listeners(
    hass: HomeAssistant, entry, tclock
) -> None:
    """1.2.0a3: at every new profile power the pump service has been called
    (an eager task) by the time the first throttle listener runs."""
    await _setup_profiles(hass, entry, profile="blooming")
    mock_plug(hass)
    station = entry.runtime_data
    throttle = station.autostop.throttle
    pump = Pump(hass)
    seen: list[tuple[float | None, float]] = []

    def listener() -> None:
        seen.append((throttle.last_power, pump.percent))

    throttle.async_add_listener(listener)
    throttle.async_add_listener(listener, live=True)
    scale = Scale(station, tclock)
    _tare(scale)
    await _shot(hass, scale, tclock, pump=pump, seconds=10.0)
    powered = [(p, c) for p, c in seen if p is not None]
    assert len(powered) > 3
    assert all(abs(p - c) < 1e-6 for p, c in powered), powered[:5]


async def test_store_saves_wait_for_the_end_of_the_cut_window(
    hass: HomeAssistant, entry, tclock
) -> None:
    """1.2.0a3: a save asked for between the cut and the end of settle and
    learning is held back and scheduled when the cut concludes."""
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    pump = Pump(hass)
    autostop = entry.runtime_data.autostop
    delayed: list[str] = []
    in_window: list[tuple[int, bool, bool]] = []
    original_delay = autostop._store.async_delay_save  # noqa: SLF001

    def delay_spy(*args, **kwargs):
        delayed.append("cut" if autostop._cut is not None else "idle")  # noqa: SLF001
        return original_delay(*args, **kwargs)

    original_fire = autostop._fire  # noqa: SLF001

    def fire_spy(*args, **kwargs):
        result = original_fire(*args, **kwargs)
        if autostop._cut is not None and not in_window:  # noqa: SLF001
            before = len(delayed)
            autostop.async_schedule_save()
            in_window.append((len(delayed) - before, autostop._save_held, autostop._dirty))  # noqa: SLF001
        return result

    with (
        patch.object(autostop._store, "async_delay_save", delay_spy),  # noqa: SLF001
        patch.object(autostop, "_fire", fire_spy),
    ):
        await _shot(hass, Scale(entry.runtime_data, tclock), tclock, pump=pump, seconds=40.0)
    assert in_window == [(0, True, True)]
    assert "cut" not in delayed  # nothing scheduled while the cut was open
    assert autostop._save_held is False  # noqa: SLF001
