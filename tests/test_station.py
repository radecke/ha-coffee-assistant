"""The station as the scale's listener: event mapping, capabilities, entities.

New tests of the split (the b9 behaviour tests are in the other files)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import Caps, FakeProvider, register_provider, unregister_provider  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402

from conftest import PROVIDER_DEVICE  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402


async def _setup(hass: HomeAssistant, entry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities_belong_to_the_station_device(hass: HomeAssistant, entry) -> None:
    # The pump entities exist only with a machine switch (onboarding).
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "stop_switch": "switch.espresso"}
    )
    await _setup(hass, entry)
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert entities
    assert all(e.unique_id.startswith(f"{entry.entry_id}_") for e in entities)
    keys = {e.unique_id.removeprefix(f"{entry.entry_id}_") for e in entities}
    assert {
        "last_dose", "stop_latency", "reset_stop_learning", "auto_stop", "throttle",
        "brew_ready", "throttle_learning", "bean", "pump_profile", "recipe",
        "target_ratio", "target_shot_time", "grind_setting", "fallback_dose",
    } <= keys
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [d.identifiers for d in devices] == [{(DOMAIN, entry.entry_id)}]
    assert {e.device_id for e in entities} == {devices[0].id}


async def test_sample_reaches_tracker_and_autostop_with_scale_clock(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.run(1.0, 12.3)
    assert station.brew_tracker.last_sample[1] == 12.3
    assert station.brew_tracker.last_sample[3] == scale.timer()  # the count is used


async def test_provider_without_timer_count_feeds_no_count(
    hass: HomeAssistant, entry, provider: FakeProvider, clock
) -> None:
    """Without the capability the tracker gets no timer count: backlog and
    stall correction are off (the count the provider might send is ignored)."""
    provider.capabilities = Caps(timer_count=False, timer_state=False)
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.timer_start = clock.t - 5
    scale.run(1.0, 12.3)
    assert station.brew_tracker.last_sample[3] is None
    # And no timer-state capability: asking the timer gives no answer.
    assert await station.async_request_timer_running() is None
    assert provider.written == []


async def test_connection_lost_parks_the_brew_and_restores_the_pump(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), 1.8)
    assert station.brew_tracker.state == "brewing"
    lost: list[str] = []
    original = station.autostop.throttle.async_ble_lost
    station.autostop.throttle.async_ble_lost = lambda *a, **k: (
        lost.append("lost"), original(*a, **k)
    )[-1]
    scale.disconnect()
    assert lost == ["lost"]
    assert station.brew_tracker.state == "parked"
    assert station.connected is False


async def test_provider_unregistering_counts_as_a_lost_scale(
    hass: HomeAssistant, entry, provider: FakeProvider, clock
) -> None:
    """A provider clears its listeners before it signals: no
    ``on_connection(False)`` arrives, the source tells the station."""
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    scale.run(8, lambda r: max(0.0, round((r - 3) * 1.8, 1)), 1.8)
    unregister_provider(hass, PROVIDER_DEVICE)
    assert station.connected is False
    assert station.brew_tracker.state == "parked"
    # Back again: the station follows the new provider object.
    new = FakeProvider()
    register_provider(hass, PROVIDER_DEVICE, new)
    assert station.source.provider is new and len(new.hub) == 1


@pytest.mark.parametrize(
    ("auto_stop_timing", "expected"), [(True, True), (False, False), (None, None)]
)
async def test_scale_auto_stop_timing_from_the_capability(
    hass: HomeAssistant, entry, provider: FakeProvider, auto_stop_timing, expected
) -> None:
    provider.capabilities = Caps(auto_stop_timing=auto_stop_timing)
    await _setup(hass, entry)
    station = entry.runtime_data
    assert station.scale_auto_stop_timing is expected
    # Unknown or off: the profile's bloom repair is never raised for it.
    assert station.autostop.throttle.profiles._scale_auto_stop_timing() is (  # noqa: SLF001
        expected is True
    )


async def test_options_that_keep_the_source_apply_live(
    hass: HomeAssistant, entry
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "tail_seconds": 4.0}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is station  # not reloaded
    assert station.brew_tracker.config.tail_seconds == 4.0
    # Another scale: reloaded onto it.
    other = FakeProvider()
    register_provider(hass, "fake_scale_device_b", other)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "provider_device": "fake_scale_device_b"}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is not station
    assert entry.runtime_data.source.provider is other


async def test_request_timer_running_waits_for_the_answer(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    station = entry.runtime_data
    scale = Scale(station, clock)
    scale.client.on_status = lambda: scale.status(DeviceState.TIMING)
    assert await station.async_request_timer_running() is True
    scale.client.on_status = lambda: scale.status(DeviceState.TIMER_PAUSE)
    assert await station.async_request_timer_running() is False
    assert scale.client.written == ["get_status", "get_status"]


async def test_failing_provider_command_is_a_home_assistant_error(
    hass: HomeAssistant, entry, provider: FakeProvider
) -> None:
    from homeassistant.exceptions import HomeAssistantError

    async def _boom() -> None:
        raise RuntimeError("down")

    provider.async_stop_timer = _boom  # type: ignore[method-assign]
    await _setup(hass, entry)
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.async_stop_timer()
