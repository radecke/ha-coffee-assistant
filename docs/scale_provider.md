# Scale provider contract

**Contract version: 1.0** (`CONTRACT_VERSION` in `custom_components/coffee_assistant/provider_api.py`)

This document is for developers of scale integrations (for example DiFluid
Microbalance) who want Coffee Assistant to use their scale for precise brew
tracking. Integrations without this contract still work in Coffee Assistant's
basic mode through plain entities; the contract adds every raw frame, the
scale timer and commands.

## No import dependency

Neither integration imports the other. A provider copies two string constants
(`DATA_PROVIDERS`, the signal names) — or the whole `provider_api.py`, which has no
`homeassistant` import — and duck-types the object it registers. The consumer
(Coffee Assistant) validates it with `check_provider()`. If Coffee Assistant is
not installed, the provider runs unchanged: registering an object in
`hass.data` and sending a signal that nobody listens to is harmless.

## Versioning

`contract_version` is a string `"<major>.<minor>"`. A **minor** bump only adds
optional things; a **major** bump is breaking. The consumer accepts a provider
with the **same major** and any minor, and rejects every other major (older or
newer) with `IncompatibleVersionError`, without crashing. A provider must not
rely on a consumer feature of a newer minor.

## Registration

- `hass.data["scale_providers"]` is a dict `{ha_device_id: provider}`. The
  provider creates it with `setdefault` and stores one object per HA device
  (the device registry id of the scale).
- After storing, the provider sends the dispatcher signals
  `scale_provider_registered_<device_id>` and the global
  `scale_provider_registered` (argument: the device id).
- On unload the provider **first** calls `hub.clear()` (drops all listeners),
  removes its entry and sends `scale_provider_unregistered_<device_id>` and
  `scale_provider_unregistered` (argument: the device id).
- A consumer that starts later reads `hass.data` directly; one that starts
  earlier listens for the signals. Both must be handled.

## The provider object

| Member | Kind | Meaning |
|---|---|---|
| `contract_version` | str | e.g. `"1.0"` |
| `capabilities` | object | attributes below |
| `add_listener(listener)` | method | subscribe, returns an unsubscribe callable |
| `async_stop_timer()` | coroutine | stop the scale's timer |
| `async_request_timer_state()` | coroutine | ask the scale to report its timer state (answered through `on_timer_state`) |
| `async_tare()` | coroutine | **only** if `capabilities.tare` is true |

Capabilities (all attributes; missing = false / unknown):

| Name | Type | Meaning |
|---|---|---|
| `timer_count` | bool | `on_sample` carries a timer count |
| `timer_state` | bool | the scale reports running/reset |
| `tare` | bool | `async_tare()` exists |
| `flow` | bool | the scale measures flow itself (`flow_g_s` is not None) |
| `auto_stop_timing` | bool or None | the scale's own auto-start/stop timing setting is on; None = unknown |

## Events (listener callbacks)

A listener is any object; each method is optional (missing ones are skipped).

- `on_sample(weight_g, flow_g_s, timer_count, arrival_monotonic, arrival_wall)`
  — for **every** frame received, also when the weight did not change.
  - `weight_g`: float, grams; or `None` when the frame arrived but its
    weight cannot be converted to grams (e.g. a display unit without a known
    conversion). The provider still sends every frame; the consumer treats
    `None` as "no weight" (pump back to full power, a running pump profile
    ends) and never as a value.
  - `flow_g_s`: float in grams per second as the scale reports it, or `None`.
  - `timer_count`: int or `None`. The scale's own timer counter in **whole
    seconds**. For DiFluid it is an unsigned 16-bit value from the frame
    (its unit is undocumented in the protocol; observed as whole seconds on
    the display); it advances about once per second of scale time. Because it
    runs on the scale and not on the host, Coffee Assistant uses it to place
    frames that arrived late (BLE backlog) at their scale time.
  - `arrival_monotonic`: `time.monotonic()` seconds when the frame reached the
    provider; `arrival_wall`: `time.time()` seconds (epoch) at the same moment.
- `on_timer_state(running, reset)` — bools; the scale's timer started/stopped
  and whether it was reset.
- `on_connection(connected)` — bool; the scale (dis)connected. Sent on every
  change.

### Connection state at attach (optional `connected`)

`on_connection` is only sent on a *change*, so a consumer that attaches while
the scale is already connected would never learn it. A provider therefore
exposes an optional read-only attribute `connected` (bool): the consumer reads
it right after `add_listener()` and treats it as the first `on_connection`. A
provider without it (or one that returns something that is not a bool) stays
"unknown" until its first `on_connection`. While the connection is unknown the
station's Brew switch refuses every start (it needs a connected scale), so a
provider that sends `on_connection(True)` only on a later change, or never,
keeps the switch from starting a brew until its first `on_connection(True)`:
expose `connected`, or send `on_connection` right after the listener is added. Additive, so the contract stays at
minor 1.0 (still unreleased).

## Commands

All coroutines run on the event loop. They may raise on failure; the consumer
catches every exception (but not `CancelledError`) and has its own timeout.
`async_stop_timer()` and `async_request_timer_state()` are required;
`async_tare()` only with `capabilities.tare`.

## Threading and errors

- Every callback is invoked on the **Home Assistant event loop** and must be
  non-blocking (no I/O, no sleeping). Heavy work is scheduled by the listener.
  A provider that receives data on another thread hops onto the loop first
  (`hass.loop.call_soon_threadsafe`).
- **Error isolation:** a listener that raises is logged and skipped; other
  listeners and the provider are unaffected. A listener may unsubscribe from
  inside a callback.
- `add_listener(listener)` returns an unsubscribe callable. Calling it more
  than once is a no-op. After unload, previously returned unsubscribe callables
  stay safe to call.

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
