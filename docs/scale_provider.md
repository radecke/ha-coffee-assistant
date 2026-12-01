# Scale provider contract

**Contract version: 1.0** (`CONTRACT_VERSION` in `custom_components/coffee_assistant/provider_api.py`)

This document is for developers of scale integrations, for example DiFluid
Microbalance. It describes the contract of the Coffee Assistant scale interface.
With this contract, Coffee Assistant records brews of the scale precisely.

An integration without this contract also operates with Coffee Assistant, in
basic mode through plain entities. The contract adds these items:

- every raw frame
- the timer of the scale
- the commands

## No import dependency

Neither integration imports the other. A provider uses one of these two
methods:

- It copies two string constants: `DATA_PROVIDERS` and the signal names.
- It copies the whole `provider_api.py`. This file has no `homeassistant` import.

The provider duck-types the object that it registers. The consumer (Coffee
Assistant) makes sure with `check_provider()` that the object is correct.

If Coffee Assistant is not installed, the provider operates without changes.
The provider registers an object in `hass.data` and sends a signal that no
listener receives. This has no effect.

## Versioning

`contract_version` is a string `"<major>.<minor>"`.

- A new **minor** version adds only optional items.
- A new **major** version is not compatible with the previous major version.

The consumer accepts a provider with the **same major** version and any minor
version. The consumer does not accept any other major version, older or newer.
It raises `IncompatibleVersionError` and does not crash. A provider must not
use a consumer feature of a newer minor version.

## Registration

- `hass.data["scale_providers"]` is a dict `{ha_device_id: provider}`. The
  provider creates it with `setdefault`. It stores one object for each HA
  device. The key is the device registry id of the scale.
- After it stores the object, the provider sends the dispatcher signals
  `scale_provider_registered_<device_id>` and the global
  `scale_provider_registered`. The argument is the device id.
- On unload, the provider does these steps:
  1. It calls `hub.clear()` **first**. This removes all listeners.
  2. It removes its entry.
  3. It sends `scale_provider_unregistered_<device_id>` and
     `scale_provider_unregistered`. The argument is the device id.
- A consumer that starts later reads `hass.data` directly. A consumer that
  starts earlier receives the signals. A consumer must support both cases.

## The provider object

| Member | Kind | Meaning |
|---|---|---|
| `contract_version` | str | for example `"1.0"` |
| `capabilities` | object | attributes below |
| `add_listener(listener)` | method | subscribe, returns an unsubscribe callable |
| `async_stop_timer()` | coroutine | stop the scale's timer |
| `async_request_timer_state()` | coroutine | ask the scale to send its timer state (the answer comes through `on_timer_state`) |
| `async_tare()` | coroutine | **only** if `capabilities.tare` is true |

Capabilities (all are attributes, a missing attribute = false / unknown):

| Name | Type | Meaning |
|---|---|---|
| `timer_count` | bool | `on_sample` carries a timer count |
| `timer_state` | bool | the scale reports running/reset |
| `tare` | bool | `async_tare()` exists |
| `flow` | bool | the scale measures flow itself (`flow_g_s` is not None) |
| `auto_stop_timing` | bool or None | the setting of the scale for auto-start/stop of its timer is on. None = unknown |

## Events (listener callbacks)

A listener can be any object. Each method is optional. The provider does not
call a missing method.

- `on_sample(weight_g, flow_g_s, timer_count, arrival_monotonic, arrival_wall)`
  — for **every** frame that the provider receives, also when the weight did
  not change.
  - `weight_g`: float, grams. It is `None` when the frame arrived but the
    provider cannot convert its weight to grams. An example is a display unit
    without a known conversion. The provider sends every frame also in this
    case. The consumer uses `None` as "no weight", never as a value:
    - The pump returns to full power.
    - A pump profile that runs ends.
  - `flow_g_s`: float in grams per second as the scale sends it, or `None`.
  - `timer_count`: int or `None`. This is the timer counter of the scale in
    **whole seconds**.
    - For DiFluid, it is an unsigned 16-bit value from the frame. The protocol
      documentation does not give its unit. On the display, it shows whole
      seconds.
    - It increases approximately one time per second of scale time.
    - The counter runs on the scale and not on the host. Thus Coffee Assistant
      uses it to put late frames (BLE backlog) at their scale time.
  - `arrival_monotonic`: `time.monotonic()` seconds when the frame arrived at
    the provider.
  - `arrival_wall`: `time.time()` seconds (epoch) at the same moment.
- `on_timer_state(running, reset)` — bools. The timer of the scale started or
  stopped, and `reset` tells if the timer was reset.
- `on_connection(connected)` — bool. The scale connected or disconnected. The
  provider sends it on each change.

### Connection state at attach (optional `connected`)

The provider sends `on_connection` only on a *change*. A consumer that
attaches while the scale is already connected does not get this information.
Thus a provider has an optional read-only attribute `connected` (bool). The
consumer reads it directly after `add_listener()` and uses it as the first
`on_connection`.

A provider without this attribute stays "unknown" until its first
`on_connection`. This also applies to a provider that returns a value that is
not a bool.

While the connection is unknown, the Brew switch of the station does not
accept a start. The switch must have a connected scale. Some providers send
`on_connection(True)` only on a later change, or never. With such a provider,
the switch starts no brew until the first `on_connection(True)`.

Do one of these steps in your provider:

- Supply `connected`.
- Send `on_connection` directly after `add_listener()` adds the listener.

This change only adds an item. Thus the contract stays at minor version 1.0
(not released yet).

## Commands

All coroutines run on the event loop. They can raise an exception if they do
not operate correctly. The consumer catches every exception except
`CancelledError`. The consumer has its own timeout.

- `async_stop_timer()` and `async_request_timer_state()` are mandatory.
- `async_tare()` is mandatory only with `capabilities.tare`.

## Threading and errors

- The provider calls every callback on the **Home Assistant event loop**. A
  callback must not block: no I/O, no sleep. The listener schedules heavy work.
- A provider that receives data on another thread first moves the call to the
  loop (`hass.loop.call_soon_threadsafe`).
- **Error isolation:** If a listener raises an exception, the provider
  (`ProviderEventHub`) logs it and skips the listener. The other listeners and the provider continue without
  changes.
- A listener can unsubscribe from inside a callback.
- `add_listener(listener)` returns an unsubscribe callable. A second call or
  any later call has no effect. After unload, you can safely call each
  unsubscribe callable that `add_listener` returned before.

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

## Consumer side

```python
from .provider_api import check_provider, ProviderError

provider = hass.data.get("scale_providers", {}).get(device_id)
if provider is not None:
    try:
        caps = check_provider(provider)   # raises ProviderError subclasses
    except ProviderError as err:
        ...  # log, fall back to basic (entity) mode
    else:
        unsubscribe = provider.add_listener(my_listener)
```
