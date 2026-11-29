"""Resolve and follow the scale source of a station.

Finds out *which* scale a station uses and attaches the station to it.
Provider mode checks the registered provider (``provider_api.check_provider``),
attaches a listener and follows the provider's registered/unregistered
signals. Basic mode builds the entity adapter (``basic.BasicScale``), which is
a provider object itself, so ``provider`` / ``capabilities`` / the listener
events work the same in both modes.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .basic import BasicScale
from .const import (
    CONF_PROVIDER_DEVICE,
    CONF_SCALE_MODE,
    CONF_WEIGHT_ENTITY,
    SCALE_MODE_BASIC,
    SCALE_MODE_PROVIDER,
)
from .provider_api import (
    DATA_PROVIDERS,
    SIGNAL_PROVIDER_REGISTERED,
    SIGNAL_PROVIDER_UNREGISTERED,
    Capabilities,
    ProviderError,
    check_provider,
)

_LOGGER = logging.getLogger(__name__)


class SourceState(StrEnum):
    """What the station can do with its scale right now."""

    WAITING = "waiting_for_provider"  # provider mode, nothing registered yet
    INCOMPATIBLE = "incompatible_provider"  # registered, but another major version
    READY = "ready"  # provider attached / basic entities present


def entity_exists(hass: HomeAssistant, entity_id: str) -> bool:
    """Known to HA: has a state or a registry entry (an entity that is not
    loaded yet after a restart still has its registry entry)."""
    return (
        hass.states.get(entity_id) is not None
        or er.async_get(hass).async_get(entity_id) is not None
    )


def entity_device_class(hass: HomeAssistant, entity_id: str) -> str | None:
    """Device class from the state, else from the entity registry."""
    state = hass.states.get(entity_id)
    if state is not None and (device_class := state.attributes.get("device_class")):
        return str(device_class)
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None:
        return entry.device_class or entry.original_device_class
    return None


class _ConnectionListener:
    """Default provider listener when none is given (the station passes
    itself). Keeps the last connection state; ``on_sample``/``on_timer_state``
    are optional in the contract."""

    def __init__(self) -> None:
        self.connected: bool | None = None

    def on_connection(self, connected: bool) -> None:
        self.connected = connected


class ScaleSource:
    """The scale source of one station."""

    def __init__(
        self,
        hass: HomeAssistant,
        options: dict[str, Any],
        listener: Any = None,
    ) -> None:
        """``listener``: the object that gets the scale events (the station);
        default a minimal connection listener."""
        self._hass = hass
        self._options = dict(options)
        self.mode: str | None = options.get(CONF_SCALE_MODE)
        self.device_id: str | None = options.get(CONF_PROVIDER_DEVICE)
        self.weight_entity: str | None = options.get(CONF_WEIGHT_ENTITY)
        self.provider: Any = None
        self._capabilities: Capabilities | None = None
        self._basic: BasicScale | None = None
        # Basic mode: the timer entity's run belongs to a brew the station
        # ended (kept in the station's store: ``BasicScale.run_ended``). The
        # station sets both before ``async_start``.
        self.timer_run_ended = False
        self.on_timer_run_ended: Callable[[bool], None] | None = None
        self.listener = listener if listener is not None else _ConnectionListener()
        self._own_listener = listener is None
        self.state = (
            SourceState.WAITING if self.mode == SCALE_MODE_PROVIDER else SourceState.READY
        )
        self._unsub_listener: Callable[[], None] | None = None
        self._unsubs: list[Callable[[], None]] = []

    @property
    def capabilities(self) -> Capabilities | None:
        """What the attached scale can do (basic mode: read live from the
        adapter, the flow sensor's unit may only be known after start)."""
        if self._basic is not None:
            return self._basic.capabilities
        return self._capabilities

    @callback
    def async_start(self) -> None:
        """Provider mode: attach now if registered, and follow the signals.
        Basic mode: start the entity adapter."""
        if self.mode == SCALE_MODE_BASIC:
            self._start_basic()
            return
        if self.mode != SCALE_MODE_PROVIDER or not self.device_id:
            return
        self._unsubs = [
            async_dispatcher_connect(
                self._hass,
                SIGNAL_PROVIDER_REGISTERED.format(self.device_id),
                self._registered,
            ),
            async_dispatcher_connect(
                self._hass,
                SIGNAL_PROVIDER_UNREGISTERED.format(self.device_id),
                self._unregistered,
            ),
        ]
        self._attach()

    @callback
    def async_stop(self) -> None:
        """Drop the signals and the provider listener."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        self._detach()
        if self._basic is not None:
            self._basic.async_stop()
            self._basic = None

    def _start_basic(self) -> None:
        """Attach the station to the entity adapter (no signals: it is ours)."""
        if self._basic is not None:
            return
        scale = BasicScale(
            self._hass,
            self._options,
            self._notify_ready,
            run_ended=self.timer_run_ended,
            on_run_ended=self.on_timer_run_ended,
        )
        self._basic = scale
        self.provider = scale
        if self._own_listener:
            self.listener = _ConnectionListener()
        self._unsub_listener = scale.add_listener(self.listener)
        self.state = SourceState.READY
        scale.async_start()
        self._notify_ready()

    @callback
    def _registered(self, _device_id: str | None = None) -> None:
        # A provider registered again under the same device id replaces the
        # old object: drop the old listener first (the old scale is lost).
        was_attached = self.provider is not None
        self._detach()
        if was_attached:
            self._notify_lost()
        self._attach()

    @callback
    def _unregistered(self, _device_id: str | None = None) -> None:
        # The provider went away (its integration unloads): to the consumer
        # that is a lost scale, even if it never sent ``on_connection(False)``
        # (a provider clears its listeners before it signals).
        was_attached = self.provider is not None
        self._detach()
        if was_attached:
            self._notify_lost()

    def _notify_lost(self) -> None:
        callback_ = getattr(self.listener, "on_connection", None)
        if callback_ is None:
            return
        try:
            callback_(False)
        except Exception:  # noqa: BLE001 - a listener must not break the signal
            _LOGGER.exception("Station failed to handle a lost scale provider")

    def _attach(self) -> None:
        provider = self._hass.data.get(DATA_PROVIDERS, {}).get(self.device_id)
        if provider is None:
            self.state = SourceState.WAITING
            return
        try:
            self._capabilities = check_provider(provider)
        except ProviderError as err:
            _LOGGER.warning(
                "Scale provider of device %s cannot be used: %s", self.device_id, err
            )
            self._capabilities = None
            self.state = SourceState.INCOMPATIBLE
            return
        except Exception:  # noqa: BLE001 - a foreign provider may raise anything
            _LOGGER.exception(
                "Scale provider of device %s raised while it was checked; not used",
                self.device_id,
            )
            self._capabilities = None
            self.state = SourceState.INCOMPATIBLE
            return
        if self._own_listener:
            self.listener = _ConnectionListener()
        try:
            self._unsub_listener = provider.add_listener(self.listener)
        except Exception:  # noqa: BLE001 - a foreign provider may raise anything
            _LOGGER.exception(
                "Scale provider of device %s raised while the station attached; "
                "not used",
                self.device_id,
            )
            self._unsub_listener = None
            self._capabilities = None
            self.state = SourceState.INCOMPATIBLE
            return
        self.provider = provider
        self.state = SourceState.READY
        self._report_connection(provider)
        self._notify_ready()

    def _notify_ready(self) -> None:
        """The scale (provider or entities) is attached: the listener may
        refresh what depends on its capabilities (the tare button)."""
        callback_ = getattr(self.listener, "on_source_ready", None)
        if callback_ is None:
            return
        try:
            callback_()
        except Exception:  # noqa: BLE001 - a listener must not break the attach
            _LOGGER.exception("Station failed to handle the attached scale")

    def _report_connection(self, provider: Any) -> None:
        """Tell the listener the connection the provider already has: a
        provider only sends ``on_connection`` on a change, and one that
        connected before the station attached would otherwise stay unknown
        (contract 1.0, optional member ``connected``)."""
        try:
            connected = getattr(provider, "connected", None)
        except Exception:  # noqa: BLE001 - a foreign provider may raise anything
            _LOGGER.debug("Reading connected of the scale provider failed", exc_info=True)
            return
        if not isinstance(connected, bool):
            return
        callback_ = getattr(self.listener, "on_connection", None)
        if callback_ is None:
            return
        try:
            callback_(connected)
        except Exception:  # noqa: BLE001 - a listener must not break the attach
            _LOGGER.exception("Station failed to handle the scale's connection")

    def _detach(self) -> None:
        if self._unsub_listener is not None:
            try:
                self._unsub_listener()
            except Exception:  # noqa: BLE001 - a provider must not break unload
                _LOGGER.exception("Removing the scale listener failed")
            self._unsub_listener = None
        self.provider = None
        self._capabilities = None
        if self.mode == SCALE_MODE_PROVIDER:
            self.state = SourceState.WAITING

    @property
    def basic_weight_available(self) -> bool:
        """Basic mode: the weight sensor shows a usable value right now."""
        return self._basic is not None and self._basic.weight_available

    @property
    def basic_tare_available(self) -> bool:
        """Basic mode: the tare button entity can be pressed right now."""
        return self._basic is not None and self._basic.tare_available

    def basic_brew_ended(self) -> None:
        """Basic mode: the station ended a brew by its own command (see
        ``BasicScale.brew_ended``); a no-op for a provider."""
        if self._basic is not None:
            self._basic.brew_ended()

    @property
    def is_basic(self) -> bool:
        return self.mode == SCALE_MODE_BASIC
