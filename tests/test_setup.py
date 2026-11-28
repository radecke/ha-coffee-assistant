"""Setup, unload and provider following of a station."""

from __future__ import annotations

from fakes import (
    TIMER,
    WEIGHT,
    FakeProvider,
    add_scale_device,
    basic_entry,
    provider_entry,
    register_provider,
    set_scale_entities,
    unregister_provider,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType

from custom_components.coffee_assistant.basic import BasicScale
from custom_components.coffee_assistant.const import DOMAIN
from custom_components.coffee_assistant.provider_api import DATA_PROVIDERS
from custom_components.coffee_assistant.source import SourceState


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_provider_mode_loads_attaches_and_unloads(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    provider = FakeProvider()
    register_provider(hass, device_id, provider)
    entry = provider_entry(device_id)
    await _setup(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    source = entry.runtime_data.source
    assert source.state is SourceState.READY
    assert source.capabilities is not None and source.capabilities.timer_count
    assert len(provider.hub) == 1

    # The provider's events reach the station's listener.
    provider.hub.emit_connection(True)
    assert source.listener.connected is True

    # One service device per station.
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.identifiers == {(DOMAIN, entry.entry_id)}
    assert device.entry_type is DeviceEntryType.SERVICE
    assert device.name == "Kitchen"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert len(provider.hub) == 0  # listener removed
    assert DOMAIN not in hass.data  # no leftovers
    assert hass.data[DATA_PROVIDERS][device_id] is provider  # not ours to touch


async def test_provider_absent_then_registered(hass: HomeAssistant) -> None:
    """The scale integration may load after the station."""
    device_id = add_scale_device(hass)
    entry = provider_entry(device_id)
    await _setup(hass, entry)
    source = entry.runtime_data.source
    assert entry.state is ConfigEntryState.LOADED
    assert source.state is SourceState.WAITING
    assert source.provider is None

    provider = FakeProvider()
    register_provider(hass, device_id, provider)
    assert source.state is SourceState.READY
    assert source.provider is provider
    assert len(provider.hub) == 1


async def test_provider_unregister_and_reregister(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    first = FakeProvider()
    register_provider(hass, device_id, first)
    entry = provider_entry(device_id)
    await _setup(hass, entry)
    source = entry.runtime_data.source
    assert source.state is SourceState.READY

    unregister_provider(hass, device_id)
    assert source.state is SourceState.WAITING
    assert source.provider is None
    assert len(first.hub) == 0

    second = FakeProvider()
    register_provider(hass, device_id, second)
    assert source.state is SourceState.READY
    assert source.provider is second
    assert len(second.hub) == 1
    second.hub.emit_connection(False)
    assert source.listener.connected is False

    # Registered again without an unregister: the old object is dropped.
    third = FakeProvider()
    register_provider(hass, device_id, third)
    assert source.provider is third
    assert len(second.hub) == 0 and len(third.hub) == 1

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert len(third.hub) == 0


async def test_signals_after_unload_do_nothing(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    entry = provider_entry(device_id)
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    provider = FakeProvider()
    register_provider(hass, device_id, provider)
    assert len(provider.hub) == 0  # the unloaded station listens no more


async def test_incompatible_provider_is_not_attached(hass: HomeAssistant) -> None:
    device_id = add_scale_device(hass)
    old = FakeProvider(version="2.0")
    register_provider(hass, device_id, old)
    entry = provider_entry(device_id)
    await _setup(hass, entry)
    source = entry.runtime_data.source
    assert entry.state is ConfigEntryState.LOADED  # does not crash
    assert source.state is SourceState.INCOMPATIBLE
    assert source.provider is None
    assert len(old.hub) == 0

    # A compatible provider takes its place later.
    unregister_provider(hass, device_id)
    new = FakeProvider(version="1.3")  # same major, newer minor: accepted
    register_provider(hass, device_id, new)
    assert source.state is SourceState.READY
    assert len(new.hub) == 1


async def test_two_stations_one_scale(hass: HomeAssistant) -> None:
    """Both listen; unloading one leaves the other attached."""
    device_id = add_scale_device(hass)
    provider = FakeProvider()
    register_provider(hass, device_id, provider)
    a, b = provider_entry(device_id), provider_entry(device_id)
    await _setup(hass, a)
    await _setup(hass, b)
    assert len(provider.hub) == 2
    assert await hass.config_entries.async_unload(a.entry_id)
    assert len(provider.hub) == 1


async def test_basic_mode_loads_and_unloads(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    entry = basic_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    source = entry.runtime_data.source
    assert source.is_basic and source.state is SourceState.READY
    assert isinstance(source.provider, BasicScale)  # the entity adapter (T4)
    assert len(source.provider.hub) == 1  # the station listens
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert source.provider is None and source.capabilities is None
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert DOMAIN not in hass.data


async def test_basic_mode_missing_weight_sensor_retries(hass: HomeAssistant) -> None:
    """The weight sensor's integration may load later: setup is retried."""
    entry = basic_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    set_scale_entities(hass)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_basic_mode_registry_only_entity_counts(hass: HomeAssistant) -> None:
    """After a restart the sensor has a registry entry before it has a state."""
    from homeassistant.helpers import entity_registry as er

    er.async_get(hass).async_get_or_create(
        "sensor", "acaia", "lunar_weight", suggested_object_id="acaia_lunar_weight"
    )
    entry = basic_entry()
    await _setup(hass, entry)
    assert hass.states.get(WEIGHT) is None
    assert entry.state is ConfigEntryState.LOADED


async def test_basic_mode_without_optional_entities(hass: HomeAssistant) -> None:
    set_scale_entities(hass)
    hass.states.async_remove(TIMER)
    entry = basic_entry()
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={"scale_mode": "basic", "weight_entity": WEIGHT}
    )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
