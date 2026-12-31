"""Pump profiles, Home Assistant side (0.7.0; maths in ``profiles``).

One profile run per pump relay start (shot time 0 = relay ``off -> on``,
the throttle's monotonic clock) of a real brew: only if the integration's
own "Prepare brew" switch (``station.brew_ready``) is on at the relay
``off -> on`` (0.7.0b2). Flushes, rinsing and a cleaning program are not
prepared and run at full power (reason ``not_prepared``). The switch is
read only at the relay start: turning it off mid-shot (it turns itself off
at the brew's end) never ends the run. It runs from the relay start to the
shot's end: relay off (or unavailable/unknown), auto-stop cut, unload, a
change of the machine switch or pump entity in the options, or a change of
the throttle mode mid-shot (bean, ratio or profile edits do not end it). It
does not need the scale: durations and transitions run on a clock tick
(BREW_TICK_INTERVAL, 0.25 s: the resolution of a ramp, not a delay) and on
every scale frame. Weight and flow (exits, flow phases) come from every
accepted frame (outlier filter passed) from the relay start on, whether
the scale timer runs or not: the cup's tare is the reference. Without
fresh frames (scale silent) weight/flow exits are skipped and flow phases
hold their power (logged once per shot). An error ends the run (pump back
to full power).

End of the profile (1.1.4b4): when the LAST phase ends (its time exit or an
exit that only ends the phase) and a machine switch is configured, the shot
ends there: the machine switch goes off on the auto-stop's way
(``AutoStop.profile_end``: same call, timeout, retries, repair issue and
restore hold as a cut) and the run ends with the reason ``profile_end``
(``profile_end_reason`` of the brew's record). The pump is not set to 100 %
to run on, and the stored power curve ends at the last profile power (the
pump's reset value is not a point of it). Only a run that controls the pump
(mode throttle, usable pump entity) ends the shot. Without a machine
switch no profile run starts (the profile needs the machine switch).

Pending restores (``ThrottleControl.restore_pending``) and the restore
hold after an auto-stop cut are described in ``throttle``.

Single writer: ``ThrottleControl`` owns the pump. Profile runs write
through its command queue (one worker per pump, newest value wins, errors
logged) and its restore rules. A run starts only for a profile without
``x_throttle``; the 0.6.0 throttle (``ShotThrottle``) runs only for the
Zielzeit profile (``x_throttle: target_time``), decided once at the relay
start. So exactly one controller writes the pump per shot.

Modes are global (the throttle select): ``off`` = no run (pump untouched),
``observe`` = the run is computed and recorded (power trace, phases), the
pump is never written, ``throttle`` = written. In ``throttle`` mode a run
that changed the pump sets it back to its maximum at the shot's end (as
the throttle does, decision 0052).
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    BREW_TICK_INTERVAL,
    CONF_DEVICE_MODE,
    DEFAULT_DEVICE_MODE,
    PRESSURE_DEVICE_FLOW_KEYS,
)
from .issues import async_update_profile_issues
from .pressure import PRESSURE_LOST_AFTER
from .pressure_device import (
    MODE_CAP,
    MODE_FLOW,
    MODE_POWER,
    MODE_PRESSURE,
    DeviceLink,
    Setpoint,
    detect,
)
from .recipes import chosen_recipe_pair
from .profiles import (
    PROFILE_STANDARD,
    TARGET_FLOW,
    TARGET_PRESSURE,
    TARGET_RATIO,
    TARGET_VOLUMETRIC,
    Profile,
    ProfileLibrary,
    ProfileRun,
    params_revision,
    with_params,
)
from .stop_model import (
    FAST_FLOW_JUMP,
    FAST_FLOW_JUMP_FLOW,
    FastFlowEstimator,
    SampleFilter,
)
from .throttle_model import (
    MODE_OFF,
    MODE_THROTTLE,
    POWER_MAX,
    PowerGrid,
    keepable_pair,
)

if TYPE_CHECKING:
    from .throttle import ThrottleControl, _Brew

_LOGGER = logging.getLogger(__name__)

# A frame older than this is no scale data for a clock tick (the brew
# tracker's SAMPLE_SILENCE_SECONDS: a silent link).
SCALE_STALE = 1.0  # s

REASON_NO_SCALE = "no_scale_data"
# "Prepare brew" was off at the relay start: no brew (flush, rinse,
# cleaning program), no profile run. Brews stored by 0.7.0b1 may carry the
# older reason "no_tare" (its tare rule, removed in 0.7.0b2).
REASON_NOT_PREPARED = "not_prepared"
# The profile needs the pressure sensor (a pressure phase or exit) and no
# working one is set up (1.2.0a1): not run, the pump stays at full power.
REASON_NO_PRESSURE = "pressure_unavailable"
# Why a profile cannot be chosen or run (the select's attribute).
UNAVAILABLE_NEEDS_PRESSURE = "needs_pressure_sensor"
# The profile's last phase ended and the machine switch was turned off
# (1.1.4b4): ``profile_end_reason`` of the brew's record and the run's end
# reason; distinct from ``cut`` (the auto-stop's cut at the target).
REASON_PROFILE_END = "profile_end"


class _Run:
    """One profile shot (by relay start)."""

    def __init__(self, relay_mono: float, profile: Profile, mode: str) -> None:
        self.relay_mono = relay_mono
        self.profile = profile
        self.mode = mode
        self.apply = mode == MODE_THROTTLE
        self.pump: str | None = None
        self.grid = PowerGrid()
        self.run: ProfileRun | None = None
        self.touched = False
        self.command_value: float | None = None
        self.resend = False  # a failed pump write of a run with a drive: send it again
        self.ended = False
        self.end_reason: str | None = None
        self.end_shot_time: float | None = None
        self.brew_start: float | None = None  # matched brew (tracker start)
        self.relay_offset: float | None = None
        self.frame: tuple[float, float, float] | None = None  # (mono, w, q)
        self.no_scale_logged = False
        self.ignored_logged: set[tuple[int, float]] = set()
        self.reason: str | None = None
        # The pump entity cannot go to 0 % (its min > 0): a bloom phase
        # runs at the entity's minimum instead (warned once, recorded).
        self.bloom_not_possible = False
        # The scale's own "auto stop timing" is on: it may stop its timer
        # during a bloom (no flow), which ends the brew there (warned).
        self.scale_auto_stop_timing = False
        self.started_wall: float | None = None
        # The run's dose is the brew's (1.0.0b8): resolved again on every
        # update until the brew tracker runs, then fixed (the weighed dose
        # or the dose set at the brew's start, as auto-stop and record).
        self.dose_fixed = False
        # Pressure sensor (1.2.0a1): the brew clock at the start (the loss
        # is counted from it) and when the sensor was lost for this run.
        self.pressure_ref: float | None = None
        self.pressure_lost_t: float | None = None
        # Device mode (1.2.0a3): the writer of the pump device's commands for
        # this shot (None: Home Assistant regulates), decided at the relay start.
        self.device: DeviceLink | None = None
        self.device_dirty = False
        # The fast flow estimate of this run (1.2.0a3): fed with every
        # accepted frame, the flow controller and the flow exits act on it.
        self.fast = FastFlowEstimator()
        self.fast_filter = SampleFilter(FAST_FLOW_JUMP, FAST_FLOW_JUMP_FLOW)


class ProfileControl:
    """Profile library, the active profile and the running profile shot."""

    def __init__(self, hass: HomeAssistant, throttle: ThrottleControl) -> None:
        self.hass = hass
        self.throttle = throttle
        self.library = ProfileLibrary()
        self.current: _Run | None = None
        self.last_run: _Run | None = None
        self._unsub_tick: CALLBACK_TYPE | None = None
        # (relay start, reason) of the last relay start without a run.
        self.last_skip: tuple[float, str] | None = None
        # Outcome of the last relay start (select attributes): profile,
        # "applied" | "observed" | "not_prepared", wall time.
        self.last_outcome: dict[str, Any] | None = None
        # The same, only for relay starts matched to a scale brew (a
        # flush or the cleaning program never overwrites it).
        self.last_brew_outcome: dict[str, Any] | None = None
        self._issue_key: tuple | None = None
        # The first skip for "not prepared" in throttle mode is logged at
        # info level (once per setup), later ones at debug.
        self._not_prepared_logged = False
        # Pressure sensor (1.2.0a1): the library lists the built-ins that
        # need it, and refuses a profile that needs it, only with a working one.
        self.library.pressure_fn = self.pressure_active

    @property
    def _monitor(self) -> Any:
        """The station's pressure monitor (None for a station without one)."""
        return getattr(self.throttle.station, "pressure", None)

    def device_entities(self) -> Any:
        """The pump device's pressure entities when the device mode is on for a
        shot now: the option is on (default), a working pressure sensor is set
        up, and the pump power entity belongs to a device that has the five
        entities of the ESPHome component (``pressure_device.detect``); else
        None - Home Assistant regulates."""
        options = self.throttle.station.config_entry.options
        if not options.get(CONF_DEVICE_MODE, DEFAULT_DEVICE_MODE):
            return None
        if not self.pressure_active():
            return None
        try:
            return detect(self.hass, self.throttle.pump_entity)
        except Exception:  # noqa: BLE001 - detection never stops a shot
            _LOGGER.exception("%s: device mode detection failed", self.throttle.station.address)
            return None

    def pressure_active(self) -> bool:
        """A pressure sensor with a unit that converts to bar is set up."""
        monitor = self._monitor
        return bool(monitor is not None and monitor.active)

    @callback
    def pressure_sample(self) -> None:
        """A new pressure value: the running shot acts on it at once when it
        needs the pressure now (a pressure phase, a cap or a pressure exit
        in the current phase)."""
        run = self.current
        if run is None or run.ended or run.run is None or not run.run.pressure_enabled:
            return
        phase = run.run.phase
        if phase is None or not (
            phase.pressure is not None
            or phase.pressure_cap is not None
            or any(t.type == TARGET_PRESSURE for t in phase.targets)
            # 1.5.0b1: the flow feed-forward acts on every new pressure value.
            or (phase.flow is not None and run.run.ff_active)
        ):
            return
        self.tick()

    # ------------------------------------------------------------ library

    @property
    def active(self) -> Profile:
        return self.library.active

    @property
    def throttle_profile(self) -> bool:
        """The active profile is the 0.6.0 throttle (Zielzeit)."""
        return self.active.throttle is not None

    # --------------------------------------------------------------- run

    @callback
    def relay_on(self, relay_mono: float) -> None:
        """Pump relay off -> on: a new shot; runs the active profile unless
        mode off or the profile is the throttle's."""
        self.end("relay_on")  # a run left over (relay off missed)
        mode = self.throttle.mode
        profile = self.effective(self.active)
        if mode == MODE_OFF or profile.throttle is not None:
            return
        if not self.throttle.station.brew_ready:
            # No brew prepared: the pump stays at full power (Standard).
            # Debug only: a cleaning program pulses the relay many times.
            self.last_skip = (relay_mono, REASON_NOT_PREPARED)
            self.last_outcome = {
                "profile": profile.label, "outcome": REASON_NOT_PREPARED,
                "at": self.throttle.wall(),
            }
            if mode == MODE_THROTTLE and not self._not_prepared_logged:
                # Once per setup at info level: a user without a "Prepare
                # brew" automation learns why the profile never runs.
                self._not_prepared_logged = True
                _LOGGER.info(
                    "%s: pump profile %s skipped: 'Prepare brew' was off when "
                    "the pump relay went on. Profiles run only for prepared "
                    "brews (turn the switch on before the shot, e.g. from an "
                    "automation); further skips are logged at debug level",
                    self.throttle.station.address, profile.label,
                )
            else:
                _LOGGER.debug(
                    "%s: profile %s not run: 'Prepare brew' was off at the "
                    "relay start",
                    self.throttle.station.address, profile.label,
                )
            self.throttle.notify()
            return
        if profile.needs_pressure and not self.pressure_active():
            # A pressure phase or exit without a working pressure sensor:
            # not run (no loop could close), the pump stays at full power.
            self.last_skip = (relay_mono, REASON_NO_PRESSURE)
            self.last_outcome = {
                "profile": profile.label, "outcome": REASON_NO_PRESSURE,
                "at": self.throttle.wall(),
            }
            _LOGGER.warning(
                "%s: pump profile %s needs a pressure sensor, but none works "
                "(none set in the options, or its unit cannot be converted): "
                "not run, the pump stays at full power",
                self.throttle.station.address, profile.label,
            )
            self.throttle.notify()
            return
        run = _Run(relay_mono, profile, mode)
        run.started_wall = self.throttle.wall()
        pump = self.throttle.pump_entity
        run.pump = pump
        state = self.hass.states.get(pump) if pump else None
        if profile.has_bloom and state is not None and _number(state.state) is not None:
            grid = self.throttle.grid_of(state)
            if grid.low > 0:
                run.bloom_not_possible = True
                _LOGGER.warning(
                    "%s: profile %s has a pause, but pump %s cannot go "
                    "below %s (its min): the pause runs at the minimum, the "
                    "pump is not off",
                    self.throttle.station.address, profile.label, pump, grid.low,
                )
        if profile.has_bloom and self._scale_auto_stop_timing():
            run.scale_auto_stop_timing = True
            _LOGGER.warning(
                "%s: profile %s has a pause and the scale's 'auto stop "
                "timing' is on: the scale may stop its timer during the pause, "
                "which ends the brew (and the auto-stop) there; turn it off",
                self.throttle.station.address, profile.label,
            )
        if run.apply:
            if pump is None or state is None or _number(state.state) is None:
                run.apply = False
                run.reason = "no_pump" if pump is None else "pump_unavailable"
                _LOGGER.warning(
                    "%s: throttle mode, but the pump power entity is %s: "
                    "profile %s is only observed",
                    self.throttle.station.address,
                    "not configured" if pump is None else f"unavailable ({pump})",
                    profile.label,
                )
            else:
                run.grid = self.throttle.grid_of(state)
        if self.pressure_active():
            run.pressure_ref = self._monitor.now()
        entities = self.device_entities() if run.apply else None
        if entities is not None:
            run.device = DeviceLink(
                self.hass, entities, self.throttle.station.address, self.throttle.spawn,
                on_refused=lambda _mode, run=run: self._device_refused(run),
                # The option the loops of Home Assistant use (ProfileRun.max_pressure): one source.
                max_pressure=lambda: self._monitor.max_pressure if self._monitor is not None else None,
            )
        run.run = ProfileRun(
            profile,
            pump_min=self.throttle.pump_min,
            grid=run.grid,
            model=self.throttle.model,
            full_flow=self.throttle.full_flow,
            model_min=self.throttle.model_min,
            recipe_pair=self._recipe_pair(run),
            pressure_enabled=self.pressure_active(),
            max_pressure=self._monitor.max_pressure if self._monitor is not None else 9.0,
            dose=self._dose(),
            fast_flow=True,
            device_mode=run.device is not None,
            # 1.5.0b1 stage 4b: firmware with the flow numbers - the device computes the
            # feed-forward; without them (4a) this run's Home Assistant path steers the pump.
            flow_device=run.device is not None and run.device.entities.flow is not None,
            # 1.7.0 (decision 0094): the device's own drive of flow phases.
            device_drive=(
                run.device is not None and run.device.entities.flow is not None
                and run.device.entities.flow.drive is not None
            ),
            # 1.5.0b1 (decision 0089): the flow feed-forward needs a working
            # pressure sensor and the setting *Flow at 100 %*; else None and
            # the flow controller is the one of 1.4.3.
            flow_model=self.throttle.flow_params() if self.pressure_active() else None,
            drive_tau=self.throttle.drive_strength.tau,
            # 1.0.0b3: with a machine switch the last phase's weight/ratio
            # exits are the auto-stop's target, not a phase end.
            stop_exits_end_shot=getattr(
                getattr(self.throttle, "autostop", None), "switch_entity", None
            ) is not None,
        )
        if run.device is not None:
            self.throttle.device_shot_started()
        self.current = run
        self.last_outcome = {
            "profile": profile.label,
            "outcome": "applied" if run.apply else "observed",
            "at": run.started_wall,
        }
        _LOGGER.debug(
            "%s: profile %s starts (%s)",
            self.throttle.station.address, profile.label, run.mode,
        )
        self._unsub_tick = async_track_time_interval(
            self.hass, self._tick, BREW_TICK_INTERVAL
        )
        self._safe_update(run, 0.0, None, None)

    def _recipe_pair(self, run: _Run) -> tuple[float, float] | None:
        """The chosen espresso recipe's last steady pair; a failing lookup
        gives no pair, the run starts."""
        return chosen_recipe_pair(self.throttle.autostop)[1]

    def effective(self, profile: Profile) -> Profile:
        """The profile as it runs: with its parameters' settings (0.9.0;
        the built-in Standard at the *Standard pump power*, Allongé at its
        flow target), read at the relay start, so a change takes effect
        with the next shot. Powers are profile % scaled onto the pump's
        usable range by the run like any profile power. An own profile (1.0.0) with the chosen recipe's
        values for its parameters, if the recipe is for it."""
        return with_params(profile, self.param_values(profile))

    def param_values(self, profile: Profile) -> dict[str, float]:
        """The parameter values ``profile`` runs with: the global settings
        and, for an own profile, its own parameters (``RecipeManager.
        own_values``)."""
        values = dict(self.throttle.param_values())
        recipes = getattr(self.throttle.autostop, "recipes", None)
        if profile.own_params and recipes is not None:
            values.update(recipes.own_values(profile))
        return values

    def _scale_auto_stop_timing(self) -> bool:
        """The scale's own auto stop timing is on (the provider's capability
        ``auto_stop_timing``; None - unknown, or the basic mode - counts as
        off: the bloom repair logic is then inactive)."""
        try:
            return self.throttle.station.scale_auto_stop_timing is True
        except Exception:  # noqa: BLE001 - informational only
            return False

    def _dose(self) -> float | None:
        """The dose for ratio exits: the weighed one, else the dose set in
        the number "Dose" (1.0.0b8, the brew's when one runs)."""
        return self._dose_state()[0]

    def _dose_state(self) -> tuple[float | None, float | None]:
        """(the dose for ratio exits, the running brew's start or None).
        With a brew running: that brew's dose (weighed, else the one set at
        its start). Before: the next brew's (weighed, else the current
        setting), which may still change."""
        tracker = self.throttle.station.brew_tracker
        try:
            start = tracker.start if tracker.active else None
            if start is not None:
                weighed = tracker.dose_candidate
            else:
                weighed = tracker.next_dose(self.throttle.wall())
        except Exception:  # noqa: BLE001 - the dose is optional
            return None, None
        if weighed is not None and weighed > 0:
            return weighed, start
        return self._set_dose(start), start

    def _refresh_dose(self, run: _Run) -> None:
        """The run's dose (1.0.0b8): not fixed at the pump start (a weighed
        dose or the number "Dose" may still change before the brew starts);
        fixed once this run's brew runs (``brew_start``, matched to the
        relay start), to the brew's own dose (the same the auto-stop, the
        live view and the stored brew use)."""
        if run.run is None or run.dose_fixed:
            return
        dose, start = self._dose_state()
        run.run.dose = dose
        # Fixed only for the brew matched to this run's relay start (fix
        # round 2): a brew still running from before (its tail) does not
        # fix it.
        run.dose_fixed = start is not None and start == run.brew_start

    def _set_dose(self, start: float | None) -> float | None:
        autostop = getattr(self.throttle, "autostop", None)
        try:
            value = autostop.brew_fallback_dose(start) if autostop is not None else None
        except Exception:  # noqa: BLE001 - the dose is optional
            return None
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
        return float(value) if ok else None

    @callback
    def _tick(self, _now: Any = None) -> None:
        self.tick()

    @callback
    def tick(self) -> None:
        """Clock tick: advance the running shot (last frame if fresh)."""
        run = self.current
        if run is None or run.ended or run.run is None:
            return
        now = self.throttle.mono()
        weight = flow = None
        if run.frame is not None and now - run.frame[0] <= SCALE_STALE:
            weight, flow = run.frame[1], run.frame[2]
        self._safe_update(run, now - run.relay_mono, weight, flow, fresh=False)

    @callback
    def sample(self, weight: float, flow: float, shift: bool = False) -> None:
        """Every accepted weight frame (outlier filter passed), whether or
        not the scale timer runs: the cup's tare is the reference, the
        scale shows the weight net since it. ``shift``: the frame confirmed
        a level change (cup lifted or placed)."""
        run = self.current
        if run is None or run.ended or run.run is None:
            return
        now = self.throttle.mono()
        run.frame = (now, weight, flow)
        for ft, fw, fshift in run.fast_filter.feed(now - run.relay_mono, weight):
            run.fast.feed(ft, fw, fshift or shift)
        self._safe_update(run, now - run.relay_mono, weight, flow)

    @callback
    def frame(self, brew: _Brew) -> None:
        """A frame of a brew after its relay match: links the brew (its
        record) to the run."""
        run = self.current
        if run is None or run.run is None:
            return
        if brew.relay_mono is None or brew.relay_mono != run.relay_mono:
            return
        run.brew_start = brew.start
        run.relay_offset = brew.relay_offset

    def _safe_update(
        self, run: _Run, t: float, weight: float | None, flow: float | None,
        fresh: bool = True,
    ) -> None:
        """``_update``; an error ends the run (pump back to full power):
        never stuck at the last command, e.g. a 0 % bloom."""
        try:
            self._update(run, t, weight, flow, fresh)
        except Exception:
            _LOGGER.exception(
                "%s: error in pump profile %s: run ended, pump back to full power",
                self.throttle.station.address, run.profile.label,
            )
            self.end("error")

    def _needs_scale(self, run: _Run) -> bool:
        phase = run.run.phase if run.run else None
        if phase is None:
            return False
        return phase.flow is not None or any(
            t.type in (TARGET_VOLUMETRIC, TARGET_FLOW, TARGET_RATIO)
            for t in phase.targets
        )

    def _update(
        self, run: _Run, t: float, weight: float | None, flow: float | None,
        fresh: bool = True,
    ) -> None:
        prun = run.run
        assert prun is not None
        first = prun.index < 0  # the run's first update
        self._refresh_dose(run)
        if weight is None and not run.no_scale_logged and self._needs_scale(run):
            run.no_scale_logged = True
            _LOGGER.info(
                "%s: profile %s: no scale data (no brew, cup not tared or "
                "scale silent): weight/flow exits are skipped, flow phases "
                "hold their power",
                self.throttle.station.address, run.profile.label,
            )
        device_power = self._device_power(run)
        power = device_power if device_power is not None else self._power_in_effect(run)
        phases = len(prun.phases)
        pressure, lost = self._pressure_reading(run, t)
        new = prun.update(
            t, weight, flow, power, fresh, pressure=pressure, pressure_lost=lost,
            flow_fast=run.fast.flow, flow_span=run.fast.span, flow_noise=run.fast.noise,
            pressure_age=self._pressure_age(), device_power=device_power,
            power_unknown=(
                device_power is None and run.device is not None
                and run.device.mode == MODE_FLOW
            ),
        )
        if prun.shot_over and run.apply:
            self._profile_end(run)
            return
        setpoint = prun.device_setpoint() if run.device is not None else None
        leaving = (
            setpoint is not None and setpoint[0] == MODE_POWER
            and run.device is not None and run.device.mode not in (None, MODE_POWER)
        )
        if leaving:
            self._device_apply(run, setpoint, t)  # the mode goes back before the power
        if new is None and run.resend and prun.command is not None:
            new = prun.command  # a failed write after a drive: the pump may still run at 100 %
        run.resend = False
        if new is not None and run.apply:
            # The command goes out first (an eager task of the pump queue),
            # before logging and the notifications below (1.2.0a3).
            self._set(run, new)
        if setpoint is not None and not leaving:
            after = None
            if (
                setpoint[0] == MODE_PRESSURE and run.apply and run.device is not None
                and run.device.mode in (None, MODE_POWER)
            ):
                # The device starts its loop from the pump power number: the
                # learned start power goes there first, then the mode.
                seed = prun.device_seed()
                if seed is not None:
                    after = self._set(run, seed)
            step = prun.take_device_step() if setpoint[0] != MODE_POWER else False
            # after the power (cap: its maximum); a step mark goes with the target
            self._device_apply(run, setpoint, t, after, step)
        phase_changed = len(prun.phases) != phases
        if new is None and phase_changed:
            self.throttle.notify()  # a phase change (select attributes)
        for item in prun.ignored:
            if item not in run.ignored_logged:
                run.ignored_logged.add(item)
                _LOGGER.info(
                    "%s: profile %s, phase %d: ratio target %s ignored (no dose)",
                    self.throttle.station.address, run.profile.label,
                    item[0] + 1, item[1],
                )
        if new is None:
            return
        self.throttle.last_power = new
        # A phase change or the run's first command shows in the select's
        # attributes (running, running phase); a power change alone does not.
        self.throttle.notify(live_only=not phase_changed and not first)

    @callback
    def _device_refused(self, run: _Run) -> None:
        """The pump device refused the pressure/cap mode (no valid sensor on
        it): the shot goes on without Home Assistant taking over the control,
        the pump power is held (``ProfileRun.device_refused``). Never raises."""
        try:
            if run.ended or run.run is None or self.current is not run:
                return
            held = run.run.device_refused(self.throttle.mono() - run.relay_mono)
            if held is not None and run.apply:
                self._set(run, held)
            self.throttle.notify()
        except Exception:  # noqa: BLE001 - the shot must never fail on it
            _LOGGER.exception("%s: handling a refused device mode failed", self.throttle.station.address)

    def _device_apply(
        self, run: _Run, setpoint: Any, t: float, after: asyncio.Task | None = None,
        step: bool = False,
    ) -> None:
        """Send the device setpoint (mode, target pressure, cap) of this
        update; never raises."""
        link = run.device
        if link is None:
            return
        mode, target, cap = setpoint
        if mode != MODE_POWER and not run.device_dirty:
            run.device_dirty = True
            self.throttle.device_dirty(link.entities)  # stored until it is set back
        flow = None
        flow_params = None
        drive = None
        cap_free = None
        if mode == MODE_CAP and run.run is not None:
            cap_free = run.run.device_cap_free()
        if mode == MODE_FLOW:
            device_flow = run.run.device_flow() if run.run is not None else None
            if device_flow is None:
                return
            flow, values = device_flow
            drive = run.run.take_device_drive() if run.run is not None else None
            flow_params = {
                PRESSURE_DEVICE_FLOW_KEYS[key]: value for key, value in values.items()
                if key in PRESSURE_DEVICE_FLOW_KEYS
            }
        link.apply(Setpoint(mode, target, cap, step, flow, flow_params, drive, cap_free), t, after)

    def _pressure_age(self) -> float | None:
        """How old the newest pressure value is (s, on the station's clock);
        None without a sensor or before the first value."""
        monitor = self._monitor
        if monitor is None or not monitor.active or monitor.latest_at is None:
            return None
        return max(0.0, monitor.now() - monitor.latest_at)

    def _pressure_reading(self, run: _Run, t: float) -> tuple[float | None, bool]:
        """(the pressure in bar or None, the sensor is lost for this run).
        Lost: no value for PRESSURE_LOST_AFTER s since the run's start or the
        last value - final for the run (the loop freezes its power, caps and
        pressure exits stop). Nothing without a working sensor."""
        monitor = self._monitor
        if monitor is None or run.run is None or not run.run.pressure_enabled:
            return None, False
        if run.pressure_lost_t is None and run.pressure_ref is not None:
            if monitor.silent_for(run.pressure_ref) > PRESSURE_LOST_AFTER:
                run.pressure_lost_t = round(t, 2)
                _LOGGER.warning(
                    "%s: pressure sensor lost in pump profile %s (no value for "
                    "%.0f s): the pressure phase holds its power, caps and "
                    "pressure exits are off for this shot",
                    self.throttle.station.address, run.profile.label,
                    PRESSURE_LOST_AFTER,
                )
        lost = run.pressure_lost_t is not None
        return (None if lost else monitor.reading()), lost

    def _profile_end(self, run: _Run) -> None:
        """The last phase ended with a machine switch configured: the shot
        ends on the auto-stop's way (``AutoStop.profile_end``: machine
        switch off, restore hold, retries, event) and the run ends with
        ``profile_end``. The pump gets no value to run on at 100 %. A failure
        of the call itself is handled there (timeout, retries, repair
        issue); after any error in it the machine switch goes off by the fallback
        (``AutoStop.profile_end_fallback``), and the run ends."""
        _LOGGER.debug(
            "%s: profile %s ended: machine switch off",
            self.throttle.station.address, run.profile.label,
        )
        try:
            self.throttle.autostop.profile_end()
        except Exception:
            _LOGGER.exception(
                "%s: ending the shot after profile %s failed",
                self.throttle.station.address, run.profile.label,
            )
            # Safety path: the machine switch goes off anyway (the same
            # call, timeout, retries and repair issue) and the pump stays
            # held, not set to 100 % while it still runs.
            try:
                self.throttle.autostop.profile_end_fallback()
            except Exception:
                _LOGGER.exception(
                    "%s: turning the machine switch off after a failed profile "
                    "end failed",
                    self.throttle.station.address,
                )
        self.end(REASON_PROFILE_END)  # no-op when the throttle ended it already

    def device_shot_active(self) -> bool:
        """A running shot drives a pump device (a link, not ended)."""
        run = self.current
        return run is not None and not run.ended and run.device is not None

    def _device_power(self, run: _Run) -> float | None:
        """Device mode, the device regulates (mode pressure, cap or flow): the
        pump power really in effect, the device's ``Controller power`` (physical %).
        The pump power number is then only the wish (cap mode) or not used
        (pressure and flow mode: in flow mode HA's own feed-forward power is not what
        the pump gets, the device's cap loop may limit it). None when the device does not regulate or its sensor
        shows no number: the command counts (``_power_in_effect``)."""
        link = run.device
        if link is None or link.mode not in (MODE_PRESSURE, MODE_CAP, MODE_FLOW):
            return None
        state = self.hass.states.get(link.entities.power)
        value = _number(state.state) if state is not None else None
        if value is None:
            return None
        return min(POWER_MAX, max(0.0, value))

    def _power_in_effect(self, run: _Run) -> float:
        """Apply: the last command (it counts until the entity shows
        another); before one, the entity's state. Observe: 100 %."""
        if not run.apply:
            return POWER_MAX
        if run.command_value is not None:
            return run.grid.percent(run.command_value)
        state = self.hass.states.get(run.pump) if run.pump else None
        value = _number(state.state) if state is not None else None
        if value is None:
            return POWER_MAX
        return min(POWER_MAX, max(0.0, run.grid.percent(value)))

    def _set(self, run: _Run, percent: float) -> asyncio.Task | None:
        """Command the pump power (a task of the pump queue, None when nothing
        is sent)."""
        pump = run.pump
        if pump is None:
            return None
        value = run.grid.value(percent)
        current = run.command_value
        if current is None:
            state = self.hass.states.get(pump)
            current = _number(state.state) if state is not None else None
        if current is not None and abs(current - value) < 1e-6:
            return None
        if self.throttle.restore_held:
            return None  # held back after a cut: not sent, so not in effect
        run.touched = True
        run.command_value = value
        return self.throttle.request(pump, value)

    @callback
    def command_failed(self, pump: str, value: float) -> None:
        """A set failed: the state counts again, not the command."""
        run = self.current
        if run is not None and run.pump == pump and run.command_value == value:
            run.command_value = None
            # With a drive the power moves from 100 % to the model power and may then stand:
            # without a new command the failed one would never go out again.
            run.resend = run.run is not None and bool(run.run.flow_drives)

    @callback
    def end(self, reason: str) -> Any:
        """The shot ended: final phase mark, pump back to its maximum
        (throttle mode, if the run changed it or it stands lower)."""
        run = self.current
        if run is None or run.ended:
            return None
        run.ended = True
        run.end_reason = reason
        if self._unsub_tick is not None:
            self._unsub_tick()
            self._unsub_tick = None
        t = self.throttle.mono() - run.relay_mono
        run.end_shot_time = round(t, 2)
        if run.run is not None:
            run.run.finish(t)
        task = None
        if run.mode == MODE_THROTTLE and run.pump is not None:
            # Already commanded back to full power (the profile's end) and
            # shown by the entity: nothing to resend; else the throttle's
            # restore rule (changed in this shot, or below its maximum).
            state = self.hass.states.get(run.pump)
            high = self.throttle.grid_of(state).high
            done = (
                run.command_value is not None
                and abs(run.command_value - high) < 1e-6
                and state is not None
                and _number(state.state) == run.command_value
            )
            value = self.throttle.restore_value(run.pump, run.touched and not done)
            if value is not None:
                run.command_value = value
                task = self.throttle.request(run.pump, value)
        if run.device is not None:
            run.device.close()
        if (run.device is not None and run.device_dirty) or self.throttle.device_restore:
            self.throttle.device_reset()  # mode power, no cap (retried until it works)
        self.last_run = run
        self.current = None
        _LOGGER.debug(
            "%s: profile %s ended (%s) at shot time %.1f s",
            self.throttle.station.address, run.profile.label, reason, t,
        )
        self.throttle.notify()
        return task

    def steady_pair(self, run: _Run | None) -> tuple[float, float] | None:
        """The run's last steady pair, for the record of its brew (the recipe
        keeps it only when that brew is stored, 1.4.0b3, decision 0086): a
        controlled run only, where the pump power in effect is what was
        commanded; never at the upper limit."""
        if run is None or run.run is None or not run.apply:
            return None
        return keepable_pair(run.run.steady_pair.value)

    @property
    def running(self) -> bool:
        """A profile shot runs and has changed the pump."""
        run = self.current
        return run is not None and not run.ended and run.touched

    # ----------------------------------------------------------- results

    def attributes(self) -> dict[str, Any]:
        """Attributes of the profile select: the active profile's
        revision, the running shot and the last relay start's outcome."""
        attrs: dict[str, Any] = {
            # 0.7.0b3: the active profile's definition revision (the profile
            # preview tile feature refetches when it changes).
            # 0.9.0: with its parameters' values (Allongé's flow target).
            # 1.0.0: also when the measured flow at 100 % changes (the
            # previews draw flow phases with it).
            "profile_revision": params_revision(
                self.active, self.param_values(self.active)
            ) + (f"-f{self.throttle.full_flow:g}" if self.throttle.full_flow else "")
            # 1.1.3b7: the previews place a flow phase with the pump model's
            # minimum too (only with a measured flow at the pump minimum).
            + (
                f"-m{self.throttle.model_min:g}"
                if self.throttle.model_min < self.throttle.pump_min
                else ""
            ),
            # 0.7.0b4: the pump power is really controlled (mode throttle,
            # usable pump entity); the profile preview greys the Standard
            # power out otherwise.
            "pump_controllable": self.throttle.pump_controllable,
            # 0.7.0b4: the auto-stop ends the shot at a target (machine switch
            # and a target ratio or yield, or the profile's stop exits):
            # the preview's end chip.
            "auto_stop_target": self.throttle.autostop.enabled,
            "running": None,
            "running_phase": None,
            "last_outcome": None,
            "last_outcome_profile": None,
            "bloom_not_possible": None,
        }
        run = self.current
        if run is not None and not run.ended and run.run is not None:
            phase = run.run.phase
            attrs.update(
                {
                    "running": run.profile.label,
                    "running_phase": phase.name if phase is not None else None,
                    "bloom_not_possible": run.bloom_not_possible,
                }
            )
        entities = self.device_entities()
        if entities is not None:
            # 1.2.0a3: the pump device regulates pressure phases and caps.
            attrs["pressure_device"] = entities.as_dict()
        unavailable = self.unavailable_profiles(by_label=True)
        if unavailable:
            # 1.2.0a1: profiles that need the pressure sensor while none
            # works: listed in the select, but not selectable and not run.
            attrs["unavailable_profiles"] = unavailable
        monitor = self._monitor
        if monitor is not None and monitor.active:
            attrs["pressure_sensor"] = True
            attrs["max_pressure"] = monitor.max_pressure
        if self.last_outcome is not None:
            attrs["last_outcome"] = self.last_outcome["outcome"]
            attrs["last_outcome_profile"] = self.last_outcome["profile"]
        attrs["last_brew_outcome"] = None
        attrs["last_brew_profile"] = None
        if self.last_brew_outcome is not None:
            attrs["last_brew_outcome"] = self.last_brew_outcome["outcome"]
            attrs["last_brew_profile"] = self.last_brew_outcome["profile"]
        return attrs

    def unavailable_profiles(self, by_label: bool = False) -> dict[str, str]:
        """Profiles that need the pressure sensor while none works: id ->
        reason (``needs_pressure_sensor``); ``by_label``: keyed by the
        option the select shows (the select attribute: a consumer maps it to
        the options list). Built-ins that need it are not listed at all
        without a sensor."""
        if self.pressure_active():
            return {}
        return {
            (p.label if by_label else p.id): UNAVAILABLE_NEEDS_PRESSURE
            for p in self.library.profiles
            if p.needs_pressure
        }

    @callback
    def brew_matched(self, brew: _Brew) -> None:
        """A relay start was matched to a scale brew: its profile outcome
        (applied / observed / not_prepared / throttle / off) becomes the last
        brew's."""
        run = self.run_for(brew)
        if run is not None:
            outcome = "applied" if run.apply else "observed"
            label = run.profile.label
        elif self.last_skip is not None and self.last_skip[0] == brew.relay_mono:
            outcome, label = REASON_NOT_PREPARED, brew.profile_label
        elif brew.mode == MODE_OFF:
            outcome, label = "off", brew.profile_label
        elif not brew.throttle_allowed or brew.profile_label is None:
            outcome, label = "not_run", brew.profile_label
        else:
            outcome, label = "throttle", brew.profile_label
        self.last_brew_outcome = {"profile": label, "outcome": outcome}
        self.throttle.notify()

    @callback
    def check_issues(self) -> None:
        """Repair issues for a pause that cannot work as planned (pause
        phase, mode not off): the scale's auto stop timing is on; the pump
        entity's min is above 0. And (1.0.0b2) Target time in mode throttle
        without a measured pump minimum. Only calls the registry on a
        change."""
        profile = self.active
        relevant = profile.has_bloom and self.throttle.mode != MODE_OFF
        pump = self.throttle.pump_entity
        state = self.hass.states.get(pump) if pump else None
        pump_min = None
        if state is not None and _number(state.state) is not None:
            pump_min = self.throttle.grid_of(state).low
        # 1.0.0b2: Target time in mode throttle needs a measured pump
        # minimum (else it only observes).
        unmeasured = profile.label if profile.throttle and self.throttle.throttle_blocked else None
        key = (
            profile.label if relevant else None,
            relevant and self._scale_auto_stop_timing(),
            pump,
            pump_min if relevant else None,
            unmeasured,
        )
        if key == self._issue_key:
            return
        self._issue_key = key
        async_update_profile_issues(
            self.hass, self.throttle.station.config_entry, key[0], key[1], pump, key[3],
            unmeasured, self._scale_device_name(),
        )

    def _scale_device_name(self) -> str | None:
        """The name of the scale's device (provider mode), None if unknown."""
        device_id = self.throttle.station.source.device_id
        device = dr.async_get(self.hass).async_get(device_id) if device_id else None
        return (device.name_by_user or device.name) if device else None

    def run_for(self, brew: _Brew | None) -> _Run | None:
        """The run of that brew (its matched relay start)."""
        if brew is None or brew.relay_mono is None:
            return None
        for run in (self.current, self.last_run):
            if run is not None and run.relay_mono == brew.relay_mono:
                return run
        return None

    def changed_pump(self, brew: _Brew | None) -> bool:
        """The run of that brew really set the pump below 100 %."""
        run = self.run_for(brew)
        return bool(
            run is not None
            and run.apply
            and run.touched
            and run.run is not None
            and any(p[1] < POWER_MAX for p in run.run.trace)
        )

    def record_part(self, brew: _Brew, traces: bool = True) -> dict[str, Any]:
        """Profile fields of the throttle record of a brew. ``traces`` False
        (the live view, 1.2.0a3): without the power trace and the flow and
        pressure phase records, which the live push sends as deltas."""
        run = self.run_for(brew)
        label = run.profile.label if run is not None else brew.profile_label
        if label is None:
            label = brew.start_profile  # no relay start (0.7.0b6)
        data: dict[str, Any] = {"profile": label}
        if brew.relay_mono is not None and not brew.throttle_allowed:
            data["target_time"] = None  # no throttle: no target shot time
        if run is None or run.run is None:
            skip = self.last_skip
            if skip is not None and brew.relay_mono == skip[0]:
                data["profile_reason"] = skip[1]
            return data
        offset = brew.relay_offset or 0.0
        prun = run.run
        data.update(
            {
                "applied": bool(run.apply and run.touched),
                # 0.7.0b3: the run controlled the pump (throttle mode, usable
                # pump entity), whether or not a value had to be written.
                "controlled": bool(run.apply),
                **(
                    {"power": [[round(t - offset, 2), p] for t, p in prun.trace]}
                    if traces
                    else {}
                ),
                "phases": [
                    [round(p[0] - offset, 2), p[1], p[2], p[3]] for p in prun.phases
                ],
                "profile_end_reason": run.end_reason,
                "profile_ignored_targets": [list(i) for i in prun.ignored],
                "bloom_not_possible": run.bloom_not_possible,
                "scale_auto_stop_timing": run.scale_auto_stop_timing,
            }
        )
        if run.reason is not None:
            data["reason"] = run.reason
        if prun.flow_phases and traces:
            # 1.1.3b5: per flow phase the start power, its source, whether
            # the lower limit acted and why the scale flow was not used.
            data["flow_phases"] = [dict(e) for e in prun.flow_phases]
        if prun.flow_drives and traces:
            # 1.7.0 (decision 0094): per flow phase with a drive its start, end and end reason.
            data["flow_drives"] = [
                {
                    **d, "start": round(d["start"] - offset, 2),
                    **({"end": round(d["end"] - offset, 2)} if "end" in d else {}),
                }
                for d in prun.flow_drives
            ]
        if prun.pressure_phases and traces:
            # 1.2.0a1: per pressure phase the target, its start power and
            # where that came from (continued / previous / seed).
            data["pressure_phases"] = [dict(e) for e in prun.pressure_phases]
        if traces:
            # 1.5.0b1: the feed-forward's record (additive): per flow phase the
            # path, factors and trim, the band sums and why nothing was learned.
            model = prun.flow_model_record()
            if model is not None:
                if not self.throttle.learning and model.get("entry") is not None:
                    model["reason"] = "learning_off"
                data["flow_model"] = model
        if run.pressure_lost_t is not None:
            # 1.2.0a1: shot time (s since the relay) the profile run saw the
            # pressure sensor lost (the brew's own ``pressure_lost`` is in
            # brew time, from the last good value).
            data["pressure_lost_shot_time"] = run.pressure_lost_t
        return data

    def live_part(self, brew: _Brew, traces: bool = True) -> dict[str, Any]:
        """Profile fields of the live info."""
        data = self.record_part(brew, traces)
        run = self.run_for(brew)
        if run is not None and run.run is not None:
            phase = run.run.phase
            data["phase"] = phase.name if phase is not None else None
            data.pop("phases", None)
            data.pop("profile_ignored_targets", None)
            data.pop("profile_end_reason", None)
        return data

    # ------------------------------------------------------- persistence

    def load(self, data: Any, default_active: str = PROFILE_STANDARD) -> None:
        skipped = self.library.load(data, default_active)
        if skipped:
            _LOGGER.warning(
                "%s: %d stored pump profile(s) are invalid and were skipped",
                self.throttle.station.address, skipped,
            )

    def to_store(self) -> dict[str, Any]:
        return self.library.to_store()


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None
