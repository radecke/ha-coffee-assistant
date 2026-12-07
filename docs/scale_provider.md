# Scale provider contract

**Contract version: 1.0** (`CONTRACT_VERSION` in `custom_components/coffee_assistant/provider_api.py`)

This page is for developers of scale integrations, for example DiFluid Microbalance. It describes the scale interface of [Coffee Assistant](../README.md#requirements). With this interface, Coffee Assistant records the brews of the scale.

A scale integration without this interface also works with Coffee Assistant, in [basic mode](brews.md#basic-mode) through plain entities. The interface adds every raw frame, the timer of the scale and the commands.

## No import dependency

Neither integration imports the other. A provider uses one of these two methods:

- It copies the string constants `DATA_PROVIDERS` and the signal names (see the example below).
- It copies the whole `provider_api.py`. This file has no `homeassistant` import.

If Coffee Assistant is not installed, the provider works without changes. It registers an object in `hass.data` and sends a signal that no listener receives.

## Versioning

`contract_version` is a string `"<major>.<minor>"`. A new **minor** version adds only optional items. A new **major** version is not compatible with the previous major version. Coffee Assistant accepts a provider with the **same major** version and any minor version. For another major version, it raises `IncompatibleVersionError` and continues without the provider.

## Registration

- `hass.data["scale_providers"]` is a dict `{ha_device_id: provider}`. The provider creates it with `setdefault` and stores one object for each HA device. The key is the device registry id of the scale.
- After it stores the object, the provider sends the dispatcher signals `scale_provider_registered_<device_id>` and the global `scale_provider_registered`. The argument is the device id.
- On unload, the provider does these steps:
  1. It calls `hub.clear()` **first**. This removes all listeners.
  2. It removes its entry.
  3. It sends `scale_provider_unregistered_<device_id>` and `scale_provider_unregistered`.

## The provider object

| Member | Kind | Meaning |
|---|---|---|
| `contract_version` | str | for example `"1.0"` |
| `capabilities` | object | attributes below |
| `add_listener(listener)` | method | subscribe, returns an unsubscribe callable |
| `async_stop_timer()` | coroutine | stop the timer of the scale |
| `async_request_timer_state()` | coroutine | ask the scale to send its timer state (the answer comes through `on_timer_state`) |
| `async_tare()` | coroutine | **only** if `capabilities.tare` is true |

Capabilities are attributes. An absent attribute means false or unknown.

| Name | Type | Meaning |
|---|---|---|
| `timer_count` | bool | `on_sample` carries a timer count |
| `timer_state` | bool | the scale reports running/reset |
| `tare` | bool | `async_tare()` exists |
| `flow` | bool | the scale measures flow itself (`flow_g_s` is not None) |
| `auto_stop_timing` | bool or None | the automatic start and stop of the timer of the scale is on. None means unknown. |

## Events (listener callbacks)

A listener can be any object. Each method is optional.

- `on_sample(weight_g, flow_g_s, timer_count, arrival_monotonic, arrival_wall)`: for **every** frame that the provider receives, also when the weight did not change.
  - `weight_g`: float in grams. It is `None` if the provider cannot convert the weight to grams. Coffee Assistant uses `None` as "no weight": the pump returns to full power, and a pump profile that is active ends.
  - `flow_g_s`: float in grams per second as the scale sends it, or `None`.
  - `timer_count`: int or `None`. The timer counter of the scale in **whole seconds**. The counter runs on the scale. Coffee Assistant uses it to put late frames (Bluetooth backlog) at their scale time.
  - `arrival_monotonic`: `time.monotonic()` seconds when the frame arrived at the provider.
  - `arrival_wall`: `time.time()` seconds at the same moment.
- `on_timer_state(running, reset)`: bools. The timer of the scale started or stopped, and `reset` tells if the timer was reset.
- `on_connection(connected)`: bool. The scale connected or disconnected. The provider sends it on each change.

**Connection state at attach.** A provider has an optional read-only attribute `connected` (bool). Coffee Assistant reads it directly after `add_listener()` and uses it as the first `on_connection`. While the connection is unknown, the Brew switch of the station does not start a brew. Do one of these steps in your provider:

- Supply `connected`.
- Send `on_connection` directly after `add_listener()` adds the listener.

## Commands

All coroutines run on the event loop. They can raise an exception. Coffee Assistant catches every exception except `CancelledError` and has its own timeout. `async_stop_timer()` and `async_request_timer_state()` are mandatory. `async_tare()` is mandatory only with `capabilities.tare`.

## Threading and errors

- The provider calls every callback on the **Home Assistant event loop**. A callback must not block. A provider that receives data on another thread first moves the call to the loop (`hass.loop.call_soon_threadsafe`).
- If a listener raises an exception, the provider (`ProviderEventHub`) logs it and skips the listener. The other listeners continue.
- A listener can unsubscribe from inside a callback. A second call of an unsubscribe callable has no effect.

## Minimal provider example

```python
from custom_components.coffee_assistant.provider_api import ProviderEventHub
# ...or copy this file, or just copy these strings (no import needed):
DATA_PROVIDERS = "scale_providers"
SIGNAL_REGISTERED = "scale_provider_registered_{}"
SIGNAL_UNREGISTERED = "scale_provider_unregistered_{}"
SIGNAL_ANY_REGISTERED = "scale_provider_registered"
SIGNAL_ANY_UNREGISTERED = "scale_provider_unregistered"

from dataclasses import dataclass
from homeassistant.helpers.dispatcher import async_dispatcher_send


@dataclass(frozen=True)
class Caps:
    timer_count: bool = False
    timer_state: bool = False
    tare: bool = True
    flow: bool = False
    auto_stop_timing: bool | None = None


class MyProvider:
    contract_version = "1.0"
    capabilities = Caps()

    def __init__(self, scale):
        self.hub = ProviderEventHub()
        self._scale = scale

    def add_listener(self, listener):
        return self.hub.add_listener(listener)

    async def async_stop_timer(self):
        await self._scale.stop_timer()

    async def async_request_timer_state(self):
        await self._scale.request_state()

    async def async_tare(self):
        await self._scale.tare()

    # called by your frame handler, on the event loop
    def handle_frame(self, grams, mono, wall):
        self.hub.emit_sample(grams, None, None, mono, wall)


async def async_setup_entry(hass, entry):
    device_id = ...  # the HA device registry id of the scale
    provider = MyProvider(entry.runtime_data.scale)
    hass.data.setdefault(DATA_PROVIDERS, {})[device_id] = provider
    async_dispatcher_send(hass, SIGNAL_REGISTERED.format(device_id), device_id)
    async_dispatcher_send(hass, SIGNAL_ANY_REGISTERED, device_id)
    return True


async def async_unload_entry(hass, entry):
    device_id = ...
    provider = hass.data.get(DATA_PROVIDERS, {}).pop(device_id, None)
    if provider is not None:
        provider.hub.clear()
        async_dispatcher_send(hass, SIGNAL_UNREGISTERED.format(device_id), device_id)
        async_dispatcher_send(hass, SIGNAL_ANY_UNREGISTERED, device_id)
    return True
```
