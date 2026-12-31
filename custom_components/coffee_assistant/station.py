"""The coffee station: owner of brew tracking, history, auto-stop and live data.

The station replaces what was the scale coordinator in DiFluid 1.0.0b9: it is
the listener of the station's ``ScaleSource`` (``source.py``) and maps the
scale events onto the brew logic 1:1:

- ``on_sample``       -> brew tracker, then auto-stop (every frame, also an
  unchanged weight; ``placed`` is the frame's time on the scale's clock);
- ``on_timer_state``  -> brew tracker;
- ``on_connection(False)`` -> pump throttle back to full power, brew tracker
  parks a running brew;
- commands (stop timer, ask for the timer state) -> the provider.

Without the ``timer_count`` capability the samples carry no timer count, so
the tracker's backlog and stall correction (which need the scale's own
clock) is off. The scale's ``auto_stop_timing`` setting comes from the
provider capability of that name (None or the basic mode: unknown, the bloom
repair logic is off).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
import logging
import time
from time import monotonic as _monotonic  # unaffected by a patched ``time``
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from .autostop import AutoStop
from .brew import BrewResult, BrewTracker
from .analysis import pour_facts
from .brews import BrewHistory, brew_config_from_options, brew_summary
from . import const as _const
from .const import (
    BREW_TICK_INTERVAL,
    DOMAIN,
    READY_TIMEOUT_SECONDS,
    SCALE_SOURCE_KEYS,
    SIGNAL_LIVE,
    wants_pump_entities,
)
from .live import LIVE_IDLE, LiveBrew, end_message, pour_message, ready_message
from .pressure import PressureMonitor
from .pourover import (
    END_FINISH,
    END_SWITCH,
    PHASE_DONE,
    PHASE_DOSE,
    PHASE_IDLE,
    PHASE_READY,
    PHASE_RUNNING,
    PourSession,
)
from .recipes import dose_config
from .source import ScaleSource

_LOGGER = logging.getLogger(__name__)

# A failing frame consumer logs its stack trace at most this often.
ERROR_LOG_INTERVAL = 60.0  # seconds

# Brew clock: a wall clock step larger than this against the monotonic
# clock (NTP) is not followed while a brew is pending (see ``Station._now``).
CLOCK_STEP = 1.0  # s

# Command timeouts (the provider contract leaves them to the consumer).
COMMAND_TIMEOUT = 5.0  # s, a provider command (stop timer, ask the state)
TIMER_STATE_TIMEOUT = 2.0  # s, wait for the answer to "ask the timer state"
TIMER_INITIAL_WINDOW = 10.0  # s after setup: a first timer state is the state found, no start

# The Brew switch only starts a brew while the scale delivers weight: with a
# provider that means a frame with a usable weight at most this old. A scale
# in range sends several frames a second (DiFluid about 10 Hz); the brew
# tracker already calls 1 s without a frame silence and 2.5 s a stalled timer,
# so 5 s tolerates a busy event loop or a BLE hiccup but not a sleeping or
# silent scale (an hour without frames started a brew in the review). Basic
# mode has no frame rate to rely on (a sensor may only write when the value
# changes): there the weight sensor must show a usable value right now.
SCALE_FRESH_SECONDS = 5.0  # s

type ReadyListener = Callable[[], None]

type CoffeeConfigEntry = ConfigEntry[Station]


class Station:
    """One coffee station: brews, auto-stop, pump throttle, live stream."""

    def __init__(self, hass: HomeAssistant, entry: CoffeeConfigEntry) -> None:
        """Initialize (nothing is loaded or listening yet)."""
        self.hass = hass
        self.config_entry = entry
        # Label for log lines (the station has no hardware address).
        self.address = entry.entry_id
        self._unloading = False
        # Connection of the scale: None until the provider said anything.
        self.connected: bool | None = None
        self.source = ScaleSource(hass, dict(entry.options), listener=self)
        # The scale source the running instance was built with: only a
        # change of it needs a reload, other options apply live.
        self._source_options = _source_options(entry.options)
        # Whether the running instance has the pump entities (they exist only
        # with a machine switch); setting or removing the switch reloads.
        self.has_pump_entities = wants_pump_entities(entry.options)
        self.brew_tracker = BrewTracker(brew_config_from_options(dict(entry.options)))
        # A jump of the scale after the auto-stop cut is not the shot's.
        self.brew_tracker.pump_cut = lambda start: self.autostop.cut_offset(start)
        # Optional pressure sensor (1.2.0a1); inactive without the option.
        self.pressure = PressureMonitor(
            hass, entry.entry_id, lambda: self.config_entry.options, self._now,
            lambda: self.config_entry.title,
        )
        self.brews = BrewHistory(hass, entry.entry_id, self._device_id)
        self._cancel_brew_tick: CALLBACK_TYPE | None = None
        self._live: LiveBrew | None = None
        # "Prepare brew" switch: integration state, independent of the scale.
        self.brew_ready = False
        self._ready_dose: float | None = None
        self._ready_target: dict | None = None
        self._cancel_ready_timeout: CALLBACK_TYPE | None = None
        # "Next dose" sensor: what it shows now, listeners, expiry callback.
        self._next_dose_shown: tuple[float | None, str | None] | None = None
        self._next_dose_listeners: list[Callable[[], None]] = []
        self._cancel_next_dose_expiry: CALLBACK_TYPE | None = None
        self._next_dose_expiry_at: float | None = None
        self._ready_listeners: list[ReadyListener] = []
        # Listeners of scale-side changes (connection, timer, scale setting).
        self._listeners: list[Callable[[], None]] = []
        # Brew switch: follows the tracker (a brew runs / how it started).
        self._brew_listeners: list[Callable[[], None]] = []
        self._brew_shown: tuple[bool, str | None] = (False, None)
        # Adaptive stop at the target (ratio x dose, or the profile's exit).
        self.autostop = AutoStop(hass, self, entry.entry_id)
        # The pressure value reaches the pump profile run at once; a sensor or
        # unit change updates the profile list (built-ins, the select).
        self.pressure.on_value = self.autostop.throttle.profiles.pressure_sample
        self.pressure.on_change = self.autostop.throttle.notify
        # The ready view shows the target: follow target and option changes.
        self.autostop.async_add_listener(self._refresh_ready_dose)
        # 1.0.0b8: and the dose set in the number "Dose" (recipe store).
        self.autostop.recipes.async_add_listener(self._refresh_ready_dose)
        # The "Next dose" sensor follows the same changes (and options).
        self.autostop.async_add_listener(self._refresh_next_dose)
        self.autostop.recipes.async_add_listener(self._refresh_next_dose)
        # Answer to "ask the timer state" (on_timer_state sets it).
        self._timer_event = asyncio.Event()
        self._timer_running: bool | None = None
        # The timer state found at setup is no start (``_pour_timer``).
        self._created = time.monotonic()
        self._last_auto_stop_timing: bool | None = None
        # Warned about a weight without a gram conversion (audit B8).
        self._unit_warned = False
        # Arrival (monotonic) of the newest frame with a usable weight.
        self._last_frame_at: float | None = None
        # Start of the running brew that the Brew switch started: when it
        # ends without a cut or hand stop the machine switch is turned off.
        self._manual_start: float | None = None
        # Start of the run the steam switch was last told about (1.3.0).
        self._running_start: float | None = None
        # Brew clock (audit A8): wall time for stored starts, but durations
        # inside a brew follow the monotonic clock (see ``_now``).
        self._clock_anchor: tuple[float, float] | None = None
        # Pour-over flow (1.1.0, decision 0061): follows the weight while a
        # pour-over recipe is chosen; the espresso logic does not see it then.
        # The weighed dose is the espresso detection's (D323): the same
        # plateau detector as the brew tracker's.
        self.pour = PourSession(self.brew_tracker.plateau)
        self._cancel_pour_tick: CALLBACK_TYPE | None = None
        self._pour_sent: dict[str, Any] | None = None
        self._pour_basic_down = False
        self._pour_meta: dict[str, Any] | None = None
        self._pour_brew_id: str | None = None
        self.autostop.recipes.async_add_listener(self.refresh_pour_config)
        # Throttled error logging per handler (_guarded).
        self._error_logged: dict[str, float] = {}
        self._error_repeats: dict[str, int] = {}

    # ------------------------------------------------------------ properties

    @property
    def unloading(self) -> bool:
        """True once this instance is shutting down (unload, HA stop)."""
        return self._unloading

    @property
    def basic_mode(self) -> bool:
        """The scale is made of plain entities (no provider): no scale timer,
        so the auto-stop is less precise (the card says so)."""
        return self.source.is_basic

    @property
    def scale_auto_stop_timing(self) -> bool | None:
        """The scale's own auto-stop-timing setting: the provider capability
        of that name, read live from the provider (it can change while the
        scale runs; None: unknown, or the basic mode)."""
        provider = self.source.provider
        if provider is None:
            return None
        value = getattr(getattr(provider, "capabilities", None), "auto_stop_timing", None)
        return value if isinstance(value, bool) else None

    def options_need_reload(self, options: Any) -> bool:
        """The scale source changed (the listener must be re-attached) or the
        machine switch was set or removed or its kind changed (the pump entities,
        which only a relay has, appear or go)."""
        return (
            _source_options(options) != self._source_options
            or wants_pump_entities(options) != self.has_pump_entities
        )

    # -------------------------------------------------------------- listeners

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Register a callback for scale-side changes (connection, timer
        state, the scale's auto-stop-timing setting); return unsubscribe."""
        self._listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    @callback
    def async_update_listeners(self) -> None:
        """Tell the listeners."""
        for listener in list(self._listeners):
            self._guarded("station listener", listener)

    # ------------------------------------------------------- scale listener

    @callback
    def on_sample(
        self,
        weight_g: float | None,
        flow_g_s: float | None,
        timer_count: int | None,
        arrival_monotonic: float,
        arrival_wall: float,
    ) -> None:
        """One frame of the scale (every frame, also an unchanged weight)."""
        if self._unloading:
            return
        if weight_g is None:
            self._weight_unconvertible()
            return
        self._unit_warned = False
        self._last_frame_at = time.monotonic()
        if self._pour_owns():
            # A pour-over recipe is chosen: no brew tracker, no auto-stop,
            # no pump logic; the flow follows the weight (a provider
            # without flow sends none: the flow is derived from the weight).
            now = self._now()
            self._guarded("pour-over", self._pour_frame, now, weight_g, flow_g_s)
            self._check_scale_settings()
            return
        caps = self.source.capabilities
        # Without the capability there is no scale clock: no count, so the
        # tracker's backlog and stall correction is cleanly off.
        timer = timer_count if caps is not None and caps.timer_count else None
        # A provider without flow sends none: 0 g/s (adds no lead to the
        # auto-stop). The basic mode's adapter always sends one (the flow
        # sensor in g/s, else derived from the weight).
        flow = 0.0 if flow_g_s is None else flow_g_s
        now = self._now()
        self._guarded(
            "brew tracker",
            lambda: self._handle_brew_result(
                self.brew_tracker.feed_sample(
                    now, weight_g, flow, timer, arrival_monotonic
                ),
                refresh_dose=False,  # refreshed once below, after the auto-stop
            ),
        )
        # After the tracker (brew state is current): the cut goes out without
        # delay. ``placed`` is the frame's time on the scale's clock when it
        # came in a backlog (never going back, see BrewTracker.data_time).
        placed = self.brew_tracker.data_time(now)
        self._guarded("auto-stop", self.autostop.feed_sample, now, weight_g, placed)
        self._guarded("ready dose", self._refresh_ready_dose)
        self._guarded("next dose", self._refresh_next_dose)
        self._check_scale_settings()

    @callback
    def _weight_unconvertible(self) -> None:
        """A frame whose weight cannot be converted to grams: no sample
        reaches brew detection, auto-stop or throttle (audit B8). A throttled
        pump goes back to full power (like a lost scale: no weight, no cut)
        and a running pump profile ends too (without weight no auto-stop
        would end its shot); warned once while it lasts if a brew runs, the
        auto-stop is on or a profile runs."""
        if not self._unit_warned:
            self._unit_warned = True
            profiles = self.autostop.throttle.profiles
            if (
                self.brew_tracker.active
                or self.autostop.enabled
                or profiles.current is not None
            ):
                _LOGGER.warning(
                    "%s: the scale reports a weight that cannot be converted "
                    "to grams: no auto-stop, no pump throttle and no pump "
                    "profile until it reports grams again; the pump goes "
                    "back to full power",
                    self.address,
                )
        self.autostop.throttle.async_ble_lost(reason="no_weight")
        self.autostop.throttle.profiles.end("no_weight")

    @callback
    def on_timer_state(self, running: bool, reset: bool) -> None:
        """The scale's timer started or stopped (``reset``: back at 0)."""
        if self._unloading:
            return
        was_running, self._timer_running = self._timer_running, running
        self._timer_event.set()
        if self._pour_owns():
            self._guarded("pour-over", self._pour_timer, running, reset, was_running)
        else:
            self._guarded("brew tracker", self._feed_timer_state, running, reset)
        self._check_scale_settings()

    @callback
    def on_source_ready(self) -> None:
        """The scale source attached its scale (``ScaleSource``): what
        depends on the scale's capabilities (the tare button) refreshes."""
        self.async_update_listeners()

    @callback
    def on_connection(self, connected: bool) -> None:
        """The scale (dis)connected."""
        if self._unloading:
            return
        self.connected = connected
        if self.pour.engaged:
            self._guarded("pour-over", self._pour_connection, connected)
        if not connected:
            self._scale_lost()
        self.async_update_listeners()

    @callback
    def _scale_lost(self) -> None:
        """No weight any more (disconnect, or the provider went away)."""
        # A throttled pump goes back to 100 % at once (no weight any more).
        self._guarded("pump throttle", self.autostop.throttle.async_ble_lost)
        # A running brew is parked, not closed: it resumes if the scale comes
        # back with the same running timer (see BrewTracker.disconnect).
        self._guarded(
            "brew tracker",
            lambda: self._handle_brew_result(self.brew_tracker.disconnect(self._now())),
        )

    @callback
    def _check_scale_settings(self) -> None:
        """The scale's auto-stop-timing setting changed (it is read live from
        the provider's capabilities): the bloom repair re-checks."""
        value = self.scale_auto_stop_timing
        if value != self._last_auto_stop_timing:
            self._last_auto_stop_timing = value
            self.async_update_listeners()

    @callback
    def _feed_timer_state(self, running: bool, reset: bool) -> None:
        self._handle_brew_result(
            self.brew_tracker.feed_timer_state(self._now(), running, reset=reset)
        )

    # ------------------------------------------------------------- commands

    async def async_stop_timer(self) -> None:
        """Stop the scale's timer (the provider's command)."""
        provider = self.source.provider
        if provider is None:
            raise self._scale_error("not_connected")
        await self._command(provider.async_stop_timer())

    @property
    def can_tare(self) -> bool:
        """The attached scale can be tared (capability ``tare``; basic mode:
        and the tare button entity is available)."""
        caps = self.source.capabilities
        if self.source.provider is None or caps is None or not caps.tare:
            return False
        # Basic mode: the button entity itself must be there (not unavailable).
        return self.source.basic_tare_available if self.source.is_basic else True

    async def async_tare(self) -> None:
        """Tare the scale (the provider's command, basic mode: the tare
        button entity). Only with the capability ``tare``."""
        provider = self.source.provider
        if provider is None:
            raise self._scale_error("not_connected")
        if not self.can_tare:
            raise self._scale_error("tare_not_supported")
        await self._command(provider.async_tare())

    async def async_request_timer_running(
        self, timeout: float = TIMER_STATE_TIMEOUT
    ) -> bool | None:
        """Ask the scale for its timer state and return whether the timer
        runs; None without an answer (no ``timer_state`` capability, no reply
        in time). A failing command raises ``HomeAssistantError``."""
        provider, caps = self.source.provider, self.source.capabilities
        if provider is None:
            raise self._scale_error("not_connected")
        if caps is None or not caps.timer_state:
            return None
        self._timer_event.clear()
        await self._command(provider.async_request_timer_state())
        try:
            await asyncio.wait_for(self._timer_event.wait(), timeout)
        except TimeoutError:
            return None
        return self._timer_running

    async def _command(self, awaitable: Any) -> None:
        """Run a provider command with a timeout; any failure except a
        cancellation becomes a ``HomeAssistantError`` (contract: commands
        may raise)."""
        try:
            await asyncio.wait_for(awaitable, COMMAND_TIMEOUT)
        except asyncio.CancelledError:
            raise
        except HomeAssistantError:
            raise
        except Exception as err:  # noqa: BLE001 - a provider may raise anything
            raise self._scale_error("scale_command_failed", str(err) or repr(err)) from err

    @staticmethod
    def _scale_error(key: str, error: str = "") -> HomeAssistantError:
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders={"error": error},
        )

    # ------------------------------------------------------------- lifecycle

    @callback
    def async_listen_ha_stop(self) -> CALLBACK_TYPE:
        """Hand a pending brew over on HA stop too (entries are not unloaded).

        Returns a remover for ``async_on_unload``; safe after the event fired.
        """
        cancel: CALLBACK_TYPE | None = None

        async def _on_stop(_event: Event) -> None:
            nonlocal cancel
            cancel = None
            await self.async_shutdown()

        cancel = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _on_stop)

        @callback
        def _remove() -> None:
            nonlocal cancel
            if cancel is not None:
                cancel()
                cancel = None

        return _remove

    @callback
    def async_restore_brew(self) -> None:
        """Take over a brew in progress from the previous instance (reload)."""
        # Basic mode: a timer run that belongs to a brew the station ended.
        self.source.timer_run_ended = self.brews.timer_run_ended
        self.source.on_timer_run_ended = self.brews.set_timer_run_ended
        pour = self.brews.take_pour_active()
        if pour is not None and self.pour.restore(
            pour.get("session") or {}, self._now(), resumable=not self.source.is_basic
        ):
            self._pour_meta = pour.get("meta")
            _LOGGER.debug(
                "%s: pour-over %s restored",
                self.address,
                "run in progress" if self.pour.phase == PHASE_RUNNING else "timer start or stopped run",
            )
        self.refresh_pour_config()
        if (active := self.brews.take_active()) is None:
            return
        if self.brew_tracker.restore_active(active):
            _LOGGER.debug("%s: brew in progress restored", self.address)
            if active.get("pressure") is not None:
                self.pressure.restore(active["pressure"], self.brew_tracker.start)
            self._handle_brew_result(None)

    async def async_shutdown(self) -> None:
        """Hand over cleanly on unload or HA stop.

        A brew in progress is not finalized: it is handed to the next
        instance (reload) through the store, which continues it like after
        a reconnect. Nothing of this instance acts after this point.
        """
        if self._unloading:
            return  # also registered via async_on_unload
        self._unloading = True
        self._stop_brew_tick()
        self._stop_ready_timeout()
        self._stop_next_dose_expiry()
        self.autostop.async_stop_watching()
        await self.autostop.throttle.async_shutdown()
        active = self.brew_tracker.export_active(self._now())
        if active is not None and (pressure := self.pressure.export()) is not None:
            active["pressure"] = pressure  # additive: only with a sensor
        self.brews.set_active(active)
        self.pressure.async_stop()
        self._stop_pour_tick()
        exported = self.pour.export(self._now())
        self.brews.set_pour_active(
            {"session": exported, "meta": self._pour_meta} if exported else None
        )
        if self._live is not None:
            self._live = None
            self._send_live(end_message(reason="unloaded"))
        await self.brews.async_flush()
        await self.autostop.async_flush()

    def _guarded(self, what: str, func: Callable[..., object], *args: object) -> None:
        """Call ``func``; log (not raise) an error.

        Throttled per handler: the full stack trace at most once per
        ERROR_LOG_INTERVAL, repeats in between only as a debug line with a
        count (a failing handler would otherwise log 10 times a second).
        """
        try:
            func(*args)
        except Exception:
            now = _monotonic()
            last = self._error_logged.get(what)
            if last is None or now - last >= ERROR_LOG_INTERVAL:
                repeats = self._error_repeats.pop(what, 0)
                self._error_logged[what] = now
                _LOGGER.exception(
                    "%s: error in %s (%s more since the last report)",
                    self.address,
                    what,
                    repeats,
                )
            else:
                self._error_repeats[what] = self._error_repeats.get(what, 0) + 1
                _LOGGER.debug(
                    "%s: error in %s again (%s since the last report)",
                    self.address,
                    what,
                    self._error_repeats[what],
                    exc_info=True,
                )

    def _now(self) -> float:
        """Brew clock, epoch seconds (audit A8).

        The wall clock, except while a brew is pending (running, tail,
        parked) and the wall clock stepped (NTP, by more than CLOCK_STEP
        against the monotonic clock since the last reading): then the
        monotonic continuation of the last reading, so durations inside
        the brew are not distorted. Between brews it follows the wall
        clock again. Stored values keep their format (epoch seconds)."""
        wall, mono = time.time(), time.monotonic()
        anchor = self._clock_anchor
        if anchor is not None and (self.brew_tracker.active or self.pour.running):
            expected = anchor[0] + (mono - anchor[1])
            if abs(wall - expected) > CLOCK_STEP:
                return expected
        self._clock_anchor = (wall, mono)
        return wall

    # ---------------------------------------------------------------- brews

    @callback
    def _device_id(self) -> str | None:
        # Not ``async_get_device``: deprecated from HA 2026.11 on (device
        # identifiers are no longer unique across config entries).
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(
            registry, self.config_entry.entry_id
        ):
            if (DOMAIN, self.config_entry.entry_id) in device.identifiers:
                return device.id
        return None

    @callback
    def _handle_brew_result(
        self, result: BrewResult | None, refresh_dose: bool = True
    ) -> None:
        """Store a finished brew; keep live data and the tick in step.
        ``refresh_dose`` False: the caller refreshes the next dose itself
        (``on_sample``: once per frame, after the auto-stop)."""
        if self._unloading:
            return
        # 1.3.0: the end of a run (the tracker stopped, in its capture tail or
        # closed at once) is the moment of the steam switch, before the tail
        # and before the booking; the auto-stop and the hand stop got there
        # first when they switched the machine off.
        self._track_brew_end(result)
        try:
            self._handle_brew_step(result)
        finally:
            # A recipe's ratio chosen during the brew applies from here on.
            self.autostop.apply_deferred_ratio()
            self._track_manual_brew()
            self._guarded(
                "pressure", self.pressure.brew_state,
                self.brew_tracker.active, self.brew_tracker.start,
            )
            self._notify_brew_switch()
            # A brew that started or ended took or released its dose.
            if refresh_dose:
                self._guarded("next dose", self._refresh_next_dose)

    @callback
    def _track_brew_end(self, result: BrewResult | None) -> None:
        """A run that was going (brewing or parked) is not any more: tell the
        auto-stop (``brew_ending``: only a run that qualifies as a brew;
        once per brew). A run closed at once with a result is one."""
        tracker = self.brew_tracker
        if tracker.running:
            self._running_start = tracker.start
            return
        start, self._running_start = self._running_start, None
        if start is None:
            return
        if result is not None:
            self._guarded("steam switch", self.autostop.brew_ended, start)
        else:
            self._guarded("steam switch", self.autostop.brew_ending, start)

    @callback
    def _handle_brew_step(self, result: BrewResult | None) -> None:
        tracker = self.brew_tracker
        self.autostop.brew_finished(result, tracker.last_discard_reason is not None)
        throttle = self.autostop.throttle
        if result is not None:
            self._guarded("pump throttle", throttle.brew_finished, result.start)
        elif tracker.last_discard_reason:
            self._guarded("pump throttle", throttle.brew_discarded)
        if result is not None:
            brew = self.brews.async_add_result(
                result,
                bean=self.autostop.brew_bean(result.start),
                recipe=self.autostop.brew_recipe(result.start),
                grind=self.autostop.brew_grind(result.start),
                grind_step=self.autostop.brew_grind_step(result.start),
                fallback_dose=self.autostop.brew_fallback_dose(result.start),
                fallback_counted=self.autostop.brew_dose_carried(result.start),
                target=self.autostop.brew_target(result.start, result.dose),
                cut_at=self.autostop.cut_offset(result.start),
                switch_latency=self.autostop.switch_latency_for(result.start),
                switch_latency_unknown=self.autostop.switch_latency_unknown_for(
                    result.start
                ),
                relay=throttle.relay_for(result.start),
                throttle=throttle.brew_record(result.start),
                pressure=self.pressure.record(result.start),
                facts=self.autostop.brew_facts(
                    result.start, throttle.brew_record(result.start)
                ),
            )
            self.autostop.async_brew_stored(brew)
            summary = brew_summary(brew)
            summary["learned"] = self.autostop.learned(brew)
            self._end_live(end_message(brew=summary))
        elif tracker.last_discard_reason:
            _LOGGER.debug(
                "%s: run discarded (%s)", self.address, tracker.last_discard_reason
            )
            self._end_live(
                end_message(
                    reason=tracker.last_discard_code,
                    detail=tracker.last_discard_reason,
                )
            )
            tracker.last_discard_reason = None
            tracker.last_discard_code = None
        if tracker.active and self._live is None:
            # Brew start: its bean is fixed now (stored brew, auto-stop).
            self.autostop.brew_bean(tracker.start)
            legacy = _const.LIVE_LEGACY_TRACES
            self._live = LiveBrew(
                tracker,
                self.autostop.brew_target,
                self.autostop.cut_offset,
                lambda start: self.autostop.throttle.live_info(
                    start, traces=legacy
                ),
                self.autostop.resolve_dose,
                self.pressure,
                self.autostop.throttle.live_traces,
                compact=not legacy,
            )
            # A running brew suspends the backstop; only its end turns the
            # "Prepare brew" switch off.
            self._stop_ready_timeout()
            self._send_live(self._live.start_message(tracker, self._now()))
        elif not tracker.active and self._live is not None:
            self._end_live(end_message(reason="ended"))
        if tracker.active and self._cancel_brew_tick is None:
            self._cancel_brew_tick = async_track_time_interval(
                self.hass, self._async_brew_tick, BREW_TICK_INTERVAL
            )
        elif not tracker.active:
            self._stop_brew_tick()

    # ---------------------------------------------------------- brew switch

    @property
    def brew_running(self) -> bool:
        """A brew runs (the Brew switch is on): brewing, or parked by a gap
        in the scale data. Off from its stop (the capture tail follows). A
        pour-over: from the start of its countdown (D330)."""
        return (
            self.brew_tracker.running or self.pour.running or self.pour.counting
        )

    @property
    def brew_start_source(self) -> str | None:
        """``switch`` or ``timer`` while a brew is active, else None. A
        pour-over: what started its countdown and run (the Brew switch or the
        scale's timer, D330)."""
        if (self.pour.running or self.pour.counting) and not self.brew_tracker.active:
            return self.pour.start_source
        return self.brew_tracker.start_source

    @callback
    def async_add_brew_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call ``listener`` when the Brew switch's state changes."""
        self._brew_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._brew_listeners:
                self._brew_listeners.remove(listener)

        return _remove

    @callback
    def _notify_brew_switch(self) -> None:
        shown = (self.brew_running, self.brew_start_source)
        if shown == self._brew_shown:
            return
        self._brew_shown = shown
        for listener in list(self._brew_listeners):
            listener()

    def _brew_start_error(self) -> HomeAssistantError | None:
        """Why a brew cannot start now (the scale does not deliver weight),
        None when it can. Only existing state is checked, nothing is waited
        for: the scale must be connected and have a usable weight (provider:
        a frame at most ``SCALE_FRESH_SECONDS`` old; basic mode: the weight
        sensor shows a usable value now)."""
        if self.connected is not True:
            return self._scale_error("brew_start_scale_not_connected")
        if self.source.is_basic:
            delivers = self.source.basic_weight_available
        else:
            delivers = (
                self._last_frame_at is not None
                and time.monotonic() - self._last_frame_at <= SCALE_FRESH_SECONDS
            )
        if not delivers:
            return self._scale_error("brew_start_no_weight")
        return None

    async def async_start_brew(self) -> None:
        """Brew switch on: start a brew without the scale timer, then turn
        the machine switch on (if configured). A running brew: nothing. A
        pour-over starts its 5 s countdown (never the machine). The
        espresso start also turns "Prepare brew" on (after all refusals), so
        the pump profile runs; the brew's end turns it off again.

        Only with a scale that delivers weight (ADR 0059, 6): otherwise the
        start is refused with an error, the switch stays off and the machine
        is not switched on (without weight nothing could end the brew). If
        the machine switch cannot be turned on the brew is ended again (a
        short run is discarded), the machine switch is told to go off again
        in case the call did get through, and an error is raised."""
        if (
            self._unloading
            or self.brew_tracker.running
            or self.pour.running
            or self.pour.counting
        ):
            return
        if (error := self._brew_start_error()) is not None:
            raise error
        if self.pour.engaged:
            # Pour-over: the switch only starts the flow (no machine switch,
            # no pump, no auto-stop). With a pour-over recipe chosen it never
            # takes the espresso start path, also not while the tail of an
            # espresso brew is still being captured (then it does nothing).
            if self._pour_owns():
                if self.pour.lacks_dose(self._now()):
                    # ADR 0064, 4: no dose to guide by, no pour-over run.
                    raise self._scale_error("pour_dose_missing")
                self._guarded("pour-over", self._pour_start_manual)
            return
        # The switch starts a real brew: "Prepare brew" is on before the brew
        # and the machine switch start, so the pump profile and the set dose
        # apply like for a prepared brew. The brew's end turns it off again.
        # A brew still in its capture tail is closed first: its end turns
        # "Prepare brew" off, so it must come before the turn-on below.
        self._guarded(
            "brew tracker",
            lambda: self._handle_brew_result(self.brew_tracker.close_tail()),
        )
        self.async_set_brew_ready(True)
        self._guarded(
            "brew tracker",
            lambda: self._handle_brew_result(
                self.brew_tracker.start_manual(self._now())
            ),
        )
        if not self.brew_tracker.running:
            return
        if await self.autostop.async_machine_switch_on():
            return
        # The brew never ran: no steam (``brew_ended`` is once per brew).
        self.autostop.brew_ended_skip(self.brew_tracker.start)
        self.end_brew(tail=False)
        raise self._scale_error("machine_switch_on_failed")

    @callback
    def _track_manual_brew(self) -> None:
        """Backstop for a brew the Brew switch started: when it ends (the
        park grace period after the scale got lost, ...) and nobody told the
        machine switch to go off (a cut, a hand stop), it is turned off now.
        The tracker's own state decides; an unload never does it."""
        tracker = self.brew_tracker
        if tracker.manual and tracker.running:
            self._manual_start = tracker.start
            return
        start, self._manual_start = self._manual_start, None
        if start is not None and not tracker.running and not self._unloading:
            self._guarded("auto-stop", self.autostop.machine_off_backstop, start)

    @callback
    def end_brew(self, tail: bool = True) -> None:
        """End the running brew now (Brew switch off, or the auto-stop for a
        brew that does not follow the scale timer); ``tail``: capture tail."""
        was_running = self.brew_tracker.running
        self._guarded(
            "brew tracker",
            lambda: self._handle_brew_result(
                self.brew_tracker.stop_now(self._now(), tail)
            ),
        )
        if was_running:
            # A timer entity that counts on must not be able to continue this
            # brew when it stops (basic mode adapter, see ``brew_ended``).
            self.source.basic_brew_ended()

    @callback
    def async_stop_brew(self) -> None:
        """Brew switch off: the machine switch off like at a cut (first,
        it is the safety path), then the brew ends with its capture tail."""
        if self._unloading:
            return
        if self.pour.running:
            self._guarded("pour-over", self._pour_finish, END_SWITCH)
            return
        if self.pour.counting:
            self._guarded("pour-over", self._pour_cancel_countdown)
            return
        if not self.brew_tracker.running:
            return
        self._guarded("auto-stop", self.autostop.hand_stop)
        self.end_brew(tail=True)

    @callback
    def _async_brew_tick(self, _now: datetime) -> None:
        """Stall check, end of tail, parking backstop; coalesced live push."""
        if self._unloading:
            return
        now = self._now()
        self._guarded("pressure", self.pressure.check)
        self._handle_brew_result(self.brew_tracker.tick(now))
        if self._live is not None:
            if (message := self._live.update_message(self.brew_tracker, now)):
                self._send_live(message)

    @callback
    def _end_live(self, message: dict) -> None:
        if self._live is None:
            return
        # Points recorded since the last tick are not sent: the card shows
        # the stored brew (full profile) next.
        self._live = None
        # The brew is over (stored or discarded): disarm "Prepare brew".
        # Sent before live_end so the card never shows the empty ready
        # chart in between.
        self.async_set_brew_ready(False)
        self._send_live(message)

    @callback
    def _send_live(self, message: dict) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_LIVE.format(self.config_entry.entry_id), message
        )

    @callback
    def live_snapshot(self) -> dict:
        """What a new live subscriber gets first."""
        if self._live is None:
            return {"type": LIVE_IDLE}
        return self._live.snapshot(self.brew_tracker, self._now())

    # ------------------------------------------------------------ pour-over

    def _pour_owns(self) -> bool:
        """The pour-over flow takes the scale's frames and timer events: a
        pour-over recipe is chosen (or its run is shown) and no espresso
        brew is pending."""
        return self.pour.engaged and not self.brew_tracker.active

    def pour_config(self) -> dict[str, Any] | None:
        """The chosen pour-over profile as it runs (``pourover_profiles.
        run_config``: the chosen recipe's name or None, the profile, ratio
        and temperature as they run, the pours at the reference dose), None
        while a pump profile is the brew profile. The reference dose is the
        dose number's; without one the middle of the dose range of the
        options."""
        low, high, _ = dose_config(self.config_entry.options)
        return self.autostop.recipes.pour_config(round((low + high) / 2, 1))

    @callback
    def refresh_pour_config(self) -> None:
        """The chosen recipe (or its ratio / temperature) changed."""
        if self._unloading:
            return
        self.pour.configure(self.pour_config())
        self._pour_after(self._now())

    def _pour_frame(self, now: float, weight_g: float, flow_g_s: float | None) -> None:
        self.pour.feed(now, weight_g, flow_g_s)
        self._pour_after(now)

    def _pour_timer(
        self, running: bool, reset: bool, was_running: bool | None = None
    ) -> None:
        now = self._now()
        before = self.pour.phase
        # A state met first, right at setup, is not a start the user made:
        # a forgotten timer that runs on is no countdown (D241).
        initial = was_running is None and time.monotonic() - self._created <= TIMER_INITIAL_WINDOW
        self.pour.timer(now, running, reset, initial=initial)
        # Before the first pour the scale timer drives "Prepare brew": starting
        # it arms it (the card shows the ready view), stopping or resetting it
        # disarms it. A running pour-over is untouched (its end disarms), and so
        # is the countdown of the Brew switch (the timer is not its): it stays
        # armed until the run ends or the countdown is dropped (D333).
        if running:
            if was_running is not True and before != PHASE_RUNNING and (
                before != PHASE_DONE or self.pour.running or self.pour.counting
            ):
                # After a shown result only a continued run or a new countdown
                # arms it: a start that came to nothing must not leave it on.
                self.async_set_brew_ready(True)
        elif (
            before in (PHASE_READY, PHASE_DOSE)
            and (was_running or reset)
            and not self.pour.counting
        ):
            self.async_set_brew_ready(False)
        self._pour_after(now)

    def _pour_connection(self, connected: bool) -> None:
        now = self._now()
        self.pour.connection(now, connected)
        self._pour_after(now)

    def _pour_start_manual(self) -> None:
        """The Brew switch: the countdown, like the timer's start (D321)."""
        now = self._now()
        if self.pour.start_manual(now, self.pour.weight):
            self.async_set_brew_ready(True)
            self._pour_after(now)

    def _pour_cancel_countdown(self) -> None:
        """The Brew switch went off in the countdown: dropped (D330)."""
        now = self._now()
        if self.pour.cancel_countdown():
            self.async_set_brew_ready(False)
            self._pour_after(now)

    def _pour_finish(self, reason: str) -> None:
        now = self._now()
        self.pour.finish(now, reason)
        self._pour_after(now)

    async def async_finish_pour(self) -> str | None:
        """End the running pour-over run now ("Done" in the card, the
        websocket command ``coffee_assistant/pourover/finish``). Returns the
        id of the stored brew (None: the run was too short or too light to
        keep). Raises ``HomeAssistantError`` (``pour_not_running``) when no
        pour-over run is going on. It never switches the machine or the pump."""
        if self._unloading or not self.pour.running:
            raise self._scale_error("pour_not_running")
        self._pour_brew_id = None
        self._pour_finish(END_FINISH)
        return self._pour_brew_id

    @callback
    def _pour_after(self, now: float) -> None:
        """After anything that may have changed the pour-over flow: keep the
        meta of the run, store an ended run, the Brew switch, the tick and
        the live push (at once on a phase change or when the countdown starts
        or ends)."""
        if self.pour.running and self._pour_meta is None:
            self._pour_meta = self.autostop.pour_context()
            # The brew profile as it is at the start.
            self._pour_meta["profile"] = pour_facts(
                self.autostop.pourover_profiles.get_any_id(
                    (self.pour.config or {}).get("profile_id")
                )
            )
            self._pour_brew_id = None
            # A running run suspends the backstop of "Prepare brew"; only its
            # end turns it off (like an espresso brew).
            self._stop_ready_timeout()
        if (ended := self.pour.take_ended()) is not None:
            self._store_pour(ended)
            self.async_set_brew_ready(False)
        if self.pour.engaged and self._cancel_pour_tick is None:
            self._cancel_pour_tick = async_track_time_interval(
                self.hass, self._async_pour_tick, BREW_TICK_INTERVAL
            )
        elif not self.pour.engaged:
            self._stop_pour_tick()
        self._notify_brew_switch()
        # Compared cheaply (phase and countdown): the whole state is built
        # only when it goes out (1.2.0a3; every frame came here).
        shown = self._pour_sent
        if (
            shown is None
            or shown["phase"] != self.pour.phase
            or bool(shown.get("countdown")) != self.pour.countdown_active(now)
        ):
            self._push_pour(self._pour_state(now))
        # The run's start, its end (the dose is consumed) and every frame may
        # change the next dose; the sensor follows like on the espresso path.
        self._guarded("next dose", self._refresh_next_dose)

    @callback
    def _store_pour(self, ended: dict[str, Any]) -> None:
        meta, self._pour_meta = self._pour_meta or {}, None
        if ended.get("discard"):
            _LOGGER.debug(
                "%s: pour-over run discarded (%s)", self.address, ended["discard"]
            )
            return
        if ended.get("updated"):
            # The timer counted on (D383): the stored brew is updated in place.
            updated = self.brews.async_update_pourover(ended)
            if updated is not None:
                self._pour_brew_id = updated["id"]
                return
        brew = self.brews.async_add_pourover(
            ended,
            facts=self._pour_facts(ended, meta),
            bean=meta.get("bean"),
            recipe=meta.get("recipe"),
            grind=meta.get("grind"),
            grind_step=meta.get("grind_step"),
        )
        self._pour_brew_id = brew["id"]

    def _pour_facts(
        self, ended: dict[str, Any], meta: dict[str, Any]
    ) -> dict[str, Any]:
        """What the analysis keeps of a pour-over run (decision D2): the set
        values of its start."""
        temperature = ended.get("temperature")
        ratio = ended.get("set_ratio")
        return {
            "secured": True,
            "bean_id": meta.get("bean_id"),
            "profile": meta.get("profile"),
            "values": [] if temperature is None else [
                {
                    "key": "temperature",
                    "label": "Temperatur" if str(self.hass.config.language).startswith("de")
                    else "Temperature",
                    "value": temperature,
                    "unit": "°C",
                }
            ],
            "set_target": None if not ratio else {"type": "ratio", "value": ratio},
            "set_dose": meta.get("set_dose"),
            "boiler_temperature": None,
            "end": None,
        }

    @callback
    def _push_pour(self, state: dict[str, Any]) -> None:
        if state["phase"] == PHASE_IDLE and (
            self._pour_sent is None or self._pour_sent["phase"] == PHASE_IDLE
        ):
            self._pour_sent = state
            return  # nothing was shown, nothing to clear
        before, self._pour_sent = self._pour_sent, state
        brew_id = self._pour_brew_id if state["phase"] == PHASE_DONE else None
        message = pour_message(state, brew_id)
        if state["phase"] == PHASE_RUNNING and (
            before is None or before["phase"] != PHASE_RUNNING
        ):
            # The run was recognised ~2.5 s after the first pour: its first
            # message carries the curve since t0 (the back-dated points).
            if (profile := self.pour.profile_points()) is not None:
                message["profile"] = profile
        self._send_live(message)

    @callback
    def _async_pour_tick(self, _now: datetime) -> None:
        """Pour changes by time, backstops; the changed state goes out."""
        if self._unloading:
            return
        now = self._now()
        self._pour_link(now)
        self.pour.tick(now)
        self._pour_after(now)
        state = self._pour_state(now)
        if state != self._pour_sent:
            self._push_pour(state)

    @callback
    def _pour_link(self, now: float) -> None:
        """Which silence of the scale means a lost link. A provider sends
        frames all the time (a minute without one = lost, the session's own
        backstop). The basic mode's entity only writes when the weight
        changes: there the weight entity's availability decides - a weight
        that is ``unavailable`` / ``unknown`` / no number is a link that is
        gone, a number again is the link back (decision D130)."""
        basic = self.source.is_basic
        self.pour.frames_expected = not basic
        if not basic or not self.pour.running:
            self._pour_basic_down = False
            return
        if not self.source.basic_weight_available:
            if not self.pour.link_lost:
                self.pour.connection(now, False)
            self._pour_basic_down = True
        elif self._pour_basic_down:
            self._pour_basic_down = False
            self.pour.connection(now, True)

    @callback
    def _stop_pour_tick(self) -> None:
        if self._cancel_pour_tick is not None:
            self._cancel_pour_tick()
            self._cancel_pour_tick = None

    @callback
    def pour_snapshot(self) -> dict[str, Any] | None:
        """``live_pour`` for a new subscriber (None: no pour-over recipe
        chosen, nothing to show)."""
        if not self.pour.engaged:
            return None
        now = self._now()
        state = self._pour_state(now)
        brew_id = self._pour_brew_id if state["phase"] == PHASE_DONE else None
        message = pour_message(state, brew_id)
        # A subscriber that comes mid-run starts from the curve so far; the
        # ``point`` of every later message continues it.
        if (profile := self.pour.profile_points()) is not None:
            message["profile"] = profile
        return message

    @callback
    def _pour_state(self, now: float) -> dict[str, Any]:
        """``PourSession.state`` plus what the guidance shows of the settings:
        ``bean`` (name or None), ``grind`` and ``grind_step`` (None: no grind
        setting) - those of the run's start while it runs."""
        state = self.pour.state(now)
        if state["phase"] != PHASE_IDLE:
            meta = self._pour_meta or self.autostop.pour_context()
            state["bean"] = meta.get("bean")
            state["grind"] = meta.get("grind")
            state["grind_step"] = meta.get("grind_step")
        return state

    # ---------------------------------------------------------- brew ready

    @callback
    def async_set_brew_ready(self, ready: bool) -> None:
        """Arm/disarm "Prepare brew" (the card shows an empty live chart).

        Armed without a brew, it turns itself off after READY_TIMEOUT_SECONDS;
        while a brew is live only the brew's end turns it off.
        """
        if self._unloading:
            return
        if ready and self._live is None and not self.pour.running:
            self._stop_ready_timeout()
            self._cancel_ready_timeout = async_call_later(
                self.hass, READY_TIMEOUT_SECONDS, self._async_ready_timeout
            )
        elif not ready:
            self._stop_ready_timeout()
        if ready == self.brew_ready:
            return
        self.brew_ready = ready
        _LOGGER.debug("%s: brew ready %s", self.address, ready)
        self._ready_dose = self.ready_dose() if ready else None
        self._ready_target = (
            self.autostop.target_for_dose(self._ready_dose) if ready else None
        )
        self._send_live(
            self._ready_message(ready, self._ready_dose, self._ready_target)
        )
        for listener in list(self._ready_listeners):
            listener()

    def ready_dose(self) -> float | None:
        """Dose the next brew would get (shown in the ready view): the
        weighed one, else the dose set in the number "Dose" (1.0.0b8)."""
        return self.autostop.resolve_dose(self.brew_tracker.next_dose(self._now()))

    def ready_snapshot(self) -> dict:
        """``live_ready`` for a new subscriber."""
        dose = self.ready_dose() if self.brew_ready else None
        return self._ready_message(
            self.brew_ready, dose, self.autostop.target_for_dose(dose)
        )

    def _ready_message(
        self, ready: bool, dose: float | None, target: dict | None
    ) -> dict:
        """``live_ready`` plus ``basic_mode`` (the card's hint that the
        auto-stop is less precise without a scale timer)."""
        return {**ready_message(ready, dose, target), "basic_mode": self.basic_mode}

    @callback
    def _refresh_ready_dose(self) -> None:
        """Resend ``live_ready`` when the dose for the next brew or its
        auto-stop target changes (weight samples, target/option changes)."""
        if self._unloading or not self.brew_ready or self._live is not None:
            return
        dose = self.ready_dose()
        target = self.autostop.target_for_dose(dose)
        if dose != self._ready_dose or target != self._ready_target:
            self._ready_dose = dose
            self._ready_target = target
            self._send_live(self._ready_message(True, dose, target))

    @callback
    def _async_ready_timeout(self, _now: datetime) -> None:
        self._cancel_ready_timeout = None
        if self._live is None and not self.pour.running:
            _LOGGER.debug("%s: no brew started, brew ready off", self.address)
            self.async_set_brew_ready(False)

    @callback
    def _stop_ready_timeout(self) -> None:
        if self._cancel_ready_timeout is not None:
            self._cancel_ready_timeout()
            self._cancel_ready_timeout = None

    @callback
    def async_add_ready_listener(self, listener: ReadyListener) -> CALLBACK_TYPE:
        """Register a callback for brew ready changes; return unsubscribe."""
        self._ready_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._ready_listeners:
                self._ready_listeners.remove(listener)

        return _remove

    # ----------------------------------------------------------- next dose

    def next_dose_state(self) -> tuple[float | None, str | None]:
        """Dose of the next brew and where it comes from (sensor "Next
        dose"), from the logic of ``ready_dose`` and the brew log's
        ``dose_source``: the weighed dose (``auto``), else the number "Dose"
        (``set``), else ``(None, None)``. Unlike the ready view, it does not
        need "Prepare brew". A running brew shows its own dose."""
        tracker = self.brew_tracker
        autostop = self.autostop
        now = self._now()
        if self._pour_owns():
            # Pour-over: the dose the run itself uses (its countdown's, its
            # run's, else the detection's valid plateau).
            plateau = self.pour.weighed(now)
            weighed = None if plateau is None else plateau.weight
            if weighed is None and self.pour.running:
                # A run without a weighed dose keeps the dose of its start
                # (what it stores as a "set" dose), not the live number.
                ref = self.pour.state(now).get("ref_dose")
                if ref is not None and ref > 0:
                    return (ref, "set")
                return (None, None)
        else:
            weighed = tracker.next_dose(now)
        start = tracker.start
        return (
            autostop.resolve_dose(weighed, start, unprepared=True),
            autostop.dose_source(weighed, start, unprepared=True),
        )

    @callback
    def async_add_next_dose_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call ``listener`` when the next dose or its source changes."""
        self._next_dose_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._next_dose_listeners:
                self._next_dose_listeners.remove(listener)

        return _remove

    @callback
    def _refresh_next_dose(self) -> None:
        """Tell the listeners if value or source changed (not on each weight
        sample) and keep the expiry callback of the weighed dose armed."""
        if self._unloading:
            return
        self._schedule_next_dose_expiry()
        shown = self.next_dose_state()
        if shown == self._next_dose_shown:
            return
        self._next_dose_shown = shown
        for listener in list(self._next_dose_listeners):
            self._guarded("next dose listener", listener)

    @callback
    def _schedule_next_dose_expiry(self) -> None:
        """Arm one callback for the end of the lookback of the weighed dose:
        the dose then falls back without a new weight value. The plateau is
        renewed with each sample while the weight is stable, so a callback
        that comes too early arms itself again; one that would come too late
        (shorter lookback) is replaced."""
        tracker = self.brew_tracker
        plateau = None if tracker.active else tracker.plateau.last
        if plateau is None:
            self._stop_next_dose_expiry()
            return
        now = self._now()
        lookback = tracker.config.dose_lookback_minutes * 60
        # One second after the last moment the plateau is still valid.
        expiry_at = plateau.t_end + lookback + 1.0
        if expiry_at <= now:
            # Already past (the detection keeps an expired plateau, it only
            # hides it): nothing left to wait for, arming would loop.
            self._stop_next_dose_expiry()
            return
        armed = self._next_dose_expiry_at
        if self._cancel_next_dose_expiry is not None and armed is not None:
            if armed <= expiry_at:
                return
        self._stop_next_dose_expiry()
        self._next_dose_expiry_at = expiry_at
        self._cancel_next_dose_expiry = async_call_later(
            self.hass, max(0.0, expiry_at - now), self._async_next_dose_expired
        )

    @callback
    def _async_next_dose_expired(self, _now: datetime) -> None:
        self._cancel_next_dose_expiry = None
        self._next_dose_expiry_at = None
        self._guarded("next dose", self._refresh_next_dose)

    @callback
    def _stop_next_dose_expiry(self) -> None:
        if self._cancel_next_dose_expiry is not None:
            self._cancel_next_dose_expiry()
            self._cancel_next_dose_expiry = None
        self._next_dose_expiry_at = None

    @callback
    def _stop_brew_tick(self) -> None:
        if self._cancel_brew_tick is not None:
            self._cancel_brew_tick()
            self._cancel_brew_tick = None


def _source_options(options: Any) -> dict[str, Any]:
    """The options that make up the scale source."""
    return {key: options.get(key) for key in SCALE_SOURCE_KEYS}
