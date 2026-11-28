"""Scale-provider contract, reference module (no homeassistant import).

A scale integration (the provider) and Coffee Assistant (the consumer) never
import each other. A provider copies the two string constants below (or this
whole file) and duck-types; the consumer calls ``check_provider``. See
``docs/scale_provider.md`` for the full contract.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from typing import Any, Protocol, runtime_checkable

_LOGGER = logging.getLogger(__name__)

CONTRACT_VERSION = "1.0"  # "<major>.<minor>"; major = breaking, minor = additive

# hass.data[DATA_PROVIDERS] is a dict {ha_device_id: provider}.
DATA_PROVIDERS = "scale_providers"
# Dispatcher signals, sent with the HA device id as the only argument.
SIGNAL_PROVIDER_REGISTERED = "scale_provider_registered_{}"
SIGNAL_PROVIDER_UNREGISTERED = "scale_provider_unregistered_{}"
# Global variants (any device), sent with the HA device id as the argument.
SIGNAL_ANY_REGISTERED = "scale_provider_registered"
SIGNAL_ANY_UNREGISTERED = "scale_provider_unregistered"


class ProviderError(Exception):
    """A provider object does not satisfy the contract."""


class IncompatibleVersionError(ProviderError):
    """The provider's contract major version differs from the consumer's."""


class MissingMemberError(ProviderError):
    """The provider lacks a required attribute or method."""


@dataclass(frozen=True)
class Capabilities:
    """What a scale can do. ``auto_stop_timing`` None = unknown."""

    timer_count: bool = False
    timer_state: bool = False
    tare: bool = False
    flow: bool = False
    auto_stop_timing: bool | None = None


@runtime_checkable
class ScaleListener(Protocol):
    """Consumer callbacks. Every method is optional; all run on the event loop
    and must not block."""

    def on_sample(
        self,
        weight_g: float | None,
        flow_g_s: float | None,
        timer_count: int | None,
        arrival_monotonic: float,
        arrival_wall: float,
    ) -> None: ...

    def on_timer_state(self, running: bool, reset: bool) -> None: ...

    def on_connection(self, connected: bool) -> None: ...


class ScaleProvider(Protocol):
    """What a provider object exposes."""

    contract_version: str
    capabilities: Capabilities
    # Optional: ``connected: bool``, the scale's connection right now. The
    # consumer reads it after ``add_listener`` (``on_connection`` is only sent
    # on a change).

    def add_listener(self, listener: Any) -> Callable[[], None]:
        """Subscribe; returns an idempotent unsubscribe callable."""

    async def async_stop_timer(self) -> None: ...

    async def async_request_timer_state(self) -> None: ...

    # Only when capabilities.tare is True:
    # async def async_tare(self) -> None: ...


class ProviderEventHub:
    """Listener bookkeeping and fan-out with error isolation, for providers.

    Call the ``emit_*`` methods on the event loop. A listener that raises is
    logged and skipped; the others still run and the provider is unaffected.
    """

    def __init__(self) -> None:
        self._listeners: list[Any] = []

    def add_listener(self, listener: Any) -> Callable[[], None]:
        """Register a listener; return an idempotent unsubscribe callable."""
        self._listeners.append(listener)

        removed = False

        def _remove() -> None:
            nonlocal removed
            if removed:
                return
            removed = True
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

        return _remove

    def clear(self) -> None:
        """Drop all listeners (call on unload)."""
        self._listeners.clear()

    def __len__(self) -> int:
        return len(self._listeners)

    def _emit(self, method: str, *args: Any) -> None:
        for listener in list(self._listeners):  # snapshot: safe to unsubscribe
            callback = getattr(listener, method, None)
            if callback is None:
                continue
            try:
                callback(*args)
            except Exception:  # noqa: BLE001 - a listener must not break us
                _LOGGER.exception("Scale listener %r failed in %s", listener, method)

    def emit_sample(
        self,
        weight_g: float | None,
        flow_g_s: float | None,
        timer_count: int | None,
        arrival_monotonic: float,
        arrival_wall: float,
    ) -> None:
        """Every frame, also when the weight did not change. ``weight_g`` None:
        the frame arrived but its weight is not convertible to grams."""
        self._emit(
            "on_sample",
            weight_g,
            flow_g_s,
            timer_count,
            arrival_monotonic,
            arrival_wall,
        )

    def emit_timer_state(self, running: bool, reset: bool) -> None:
        self._emit("on_timer_state", running, reset)

    def emit_connection(self, connected: bool) -> None:
        self._emit("on_connection", connected)


def _parse_version(value: Any) -> tuple[int, int]:
    try:
        major, minor = str(value).split(".")[:2]
        return int(major), int(minor)
    except (ValueError, TypeError) as err:
        raise ProviderError(f"Invalid contract_version {value!r}") from err


def check_provider(obj: Any) -> Capabilities:
    """Validate a provider object and return its capabilities.

    Accepts the same major version with any minor (minor is additive).
    Raises ``IncompatibleVersionError`` or ``MissingMemberError`` (both
    ``ProviderError``).
    """
    version = getattr(obj, "contract_version", None)
    if version is None:
        raise MissingMemberError("Provider has no contract_version")
    major, _minor = _parse_version(version)
    ours = _parse_version(CONTRACT_VERSION)[0]
    if major != ours:
        raise IncompatibleVersionError(
            f"Provider contract {version} is incompatible with {CONTRACT_VERSION}"
        )
    caps = getattr(obj, "capabilities", None)
    if caps is None:
        raise MissingMemberError("Provider has no capabilities")
    capabilities = Capabilities(
        timer_count=bool(getattr(caps, "timer_count", False)),
        timer_state=bool(getattr(caps, "timer_state", False)),
        tare=bool(getattr(caps, "tare", False)),
        flow=bool(getattr(caps, "flow", False)),
        auto_stop_timing=getattr(caps, "auto_stop_timing", None),
    )
    required = ["add_listener", "async_stop_timer", "async_request_timer_state"]
    if capabilities.tare:
        required.append("async_tare")
    for name in required:
        if not callable(getattr(obj, name, None)):
            raise MissingMemberError(f"Provider lacks required method {name}()")
    return capabilities
