"""Fakes for the scale source: a DiFluid-like provider and Acaia-like entities.

The entities are modeled on the Acaia integration: weight sensor in g (device
class weight), ``flow_rate`` in mL/s, ``timer_running`` binary sensor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_assistant.const import (
    CONF_FLOW_ENTITY,
    CONF_PROVIDER_DEVICE,
    CONF_SCALE_MODE,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
    CONF_WEIGHT_ENTITY,
    DOMAIN,
    SCALE_MODE_BASIC,
    SCALE_MODE_PROVIDER,
)
from custom_components.coffee_assistant.provider_api import (
    DATA_PROVIDERS,
    SIGNAL_ANY_REGISTERED,
    SIGNAL_ANY_UNREGISTERED,
    SIGNAL_PROVIDER_REGISTERED,
    SIGNAL_PROVIDER_UNREGISTERED,
    ProviderEventHub,
)

WEIGHT = "sensor.acaia_lunar_weight"
FLOW = "sensor.acaia_lunar_flow_rate"
TARE = "button.acaia_lunar_tare"
TIMER = "binary_sensor.acaia_lunar_timer_running"


@dataclass(frozen=True)
class Caps:
    timer_count: bool = True
    timer_state: bool = True
    tare: bool = True
    flow: bool = True
    auto_stop_timing: bool | None = False


class FakeProvider:
    """What DiFluid Microbalance 1.0 registers (duck-typed, contract 1.0)."""

    def __init__(self, version: str = "1.0", capabilities: Any = None) -> None:
        self.contract_version = version
        self.capabilities = capabilities if capabilities is not None else Caps()
        self.hub = ProviderEventHub()
        self.stopped = 0
        # Commands received, in order ("stop_timer", "get_status"), and an
        # optional reply to "ask the timer state" (the scale answering).
        self.written: list[str] = []
        self.on_status: Any = None

    def add_listener(self, listener: Any):
        return self.hub.add_listener(listener)

    async def async_stop_timer(self) -> None:
        self.stopped += 1
        self.written.append("stop_timer")
        # Like DiFluid's provider (b9's ``async_stop_timer``): after the
        # stop it asks for the state so the stop is seen at once.
        await self.async_request_timer_state()

    async def async_request_timer_state(self) -> None:
        self.written.append("get_status")
        if self.on_status is not None:
            self.on_status()

    async def async_tare(self) -> None:
        return None


def add_scale_device(
    hass: HomeAssistant, name: str = "DiFluid Microbalance", key: str = "AA:BB"
) -> str:
    """A scale device in the registry (owned by a fake scale integration)."""
    owner = MockConfigEntry(domain="fake_scale", title=name)
    owner.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=owner.entry_id, identifiers={("fake_scale", key)}, name=name
        )
        .id
    )


def register_provider(hass: HomeAssistant, device_id: str, provider: Any) -> None:
    """What the provider does at setup: store, then signal."""
    hass.data.setdefault(DATA_PROVIDERS, {})[device_id] = provider
    async_dispatcher_send(hass, SIGNAL_PROVIDER_REGISTERED.format(device_id), device_id)
    async_dispatcher_send(hass, SIGNAL_ANY_REGISTERED, device_id)


def unregister_provider(hass: HomeAssistant, device_id: str) -> None:
    """What the provider does at unload: clear, remove, signal."""
    provider = hass.data[DATA_PROVIDERS][device_id]
    provider.hub.clear()
    del hass.data[DATA_PROVIDERS][device_id]
    async_dispatcher_send(
        hass, SIGNAL_PROVIDER_UNREGISTERED.format(device_id), device_id
    )
    async_dispatcher_send(hass, SIGNAL_ANY_UNREGISTERED, device_id)


def set_scale_entities(hass: HomeAssistant, *, weight_class: str | None = "weight") -> None:
    """Acaia-like states, in the startup sequence's end state (a value)."""
    attrs: dict[str, Any] = {"unit_of_measurement": "g"}
    if weight_class:
        attrs["device_class"] = weight_class
    hass.states.async_set(WEIGHT, "0.0", attrs)
    hass.states.async_set(FLOW, "0.0", {"unit_of_measurement": "mL/s"})
    hass.states.async_set(TARE, "unknown")
    hass.states.async_set(TIMER, "off")


def provider_entry(device_id: str, **extra: Any) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Kitchen",
        options={
            CONF_SCALE_MODE: SCALE_MODE_PROVIDER,
            CONF_PROVIDER_DEVICE: device_id,
            **extra,
        },
    )


def basic_entry(**extra: Any) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Kitchen",
        options={
            CONF_SCALE_MODE: SCALE_MODE_BASIC,
            CONF_WEIGHT_ENTITY: WEIGHT,
            CONF_FLOW_ENTITY: FLOW,
            CONF_TARE_ENTITY: TARE,
            CONF_TIMER_ENTITY: TIMER,
            **extra,
        },
    )
