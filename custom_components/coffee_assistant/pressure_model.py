"""Pressure control maths (1.2.0a1; pure, no HA imports).

Used by ``profiles.ProfileRun`` for pressure phases and pressure caps. The
pump power (profile %, 0-100) is the manipulated variable, the pressure
sensor the feedback.

``PressureLoop``: a PI controller in the logarithm of the pump power (the
relative form). The pressure a vibration pump makes against a puck is not
linear in the power (the pump delivers less against more pressure, a finer
puck needs far less power for the same pressure); a step of the same
*relative* size in power moves the pressure by a similar *relative* amount
at 3 bar on a fine puck and at 9 bar on a coarse one, where an absolute
step would be 10 times too big at the one and too small at the other. The
error is relative too (error / target, at least PRESSURE_REF_MIN bar). The
output is clamped to [PRESSURE_P_MIN, ``hi``]; at a clamp the state follows
the output (anti-windup by back-calculation). Measurement noise and pump
vibration are filtered by a first-order low pass (PRESSURE_FILTER), errors
within PRESSURE_TOLERANCE bar are not corrected (a noise tolerance, no delay).

Hand-over (1.3.1): far below the target the loop does not act. Its output
saturates at the highest power allowed (100 %, or the flow limit's ceiling),
from the first step, with no integral part and no proportional kick; the
pump builds the pressure as fast as it can. The loop takes over when the
pressure, seen PRESSURE_HANDOVER_LEAD s ahead at its rise, is within
PRESSURE_HANDOVER_BAND of the target (a share of the target, at least
PRESSURE_REF_MIN bar); there it starts from the saturated power. The integral
part works only inside that band, so the headspace fill of a dry puck cannot
wind it up. This replaces the soft start and the fill guard of 1.2.x (the
guard's code and constants stay, it is off, ``fill_guard``).

Step up with pressure present (1.4.0b4): the caller marks (``arm_step``) a pressure phase that
starts after another phase of the brew, or a target that steps up without a transition. At the
next control step, with the filtered pressure at least PRESSURE_SEED_MIN_PRESSURE, the loop keeps
the saturated power until the pressure, seen as above, is within PRESSURE_STEP_BAND of the
target; then it takes over as before and the band above applies for the rest. Without a mark, or
without pressure, the band above applies. A change of the target cancels a waiting step. The cap's loop has it only on a mark (the device's pressure phase with a flow limit).

Saturating look-ahead (1.4.0b5): while a marked step is active (from the mark, with a pressure present, until the filtered pressure first comes within PRESSURE_TOLERANCE of the target, or the target changes, or the phase ends) the loop predicts the pressure ``lead`` s ahead as an approach to the machine's maximum pressure, ``approach``, not on a straight line: the same slope at the start, the maximum as the limit. A straight line at the rise of the first seconds predicts pressures that the machine cannot make and cuts the power for nothing. The prediction feeds the hand-over test, the error and the kick. Outside an active step, and without a usable maximum, the look-ahead is the line.

``CapLoop``: the same loop with the cap as target, active only where it
limits: its output is a ceiling for the wanted power (the lower of both
is commanded). Far below the cap the ceiling is the wanted power plus
headroom (the phase runs at the wanted power from the first step); in the
hand-over band it takes over, and it gives the power back when the pressure
falls far under it (hysteresis: once it has taken over, a dip while the puck seals does not
give full power back, ``CAP_RELEASE_BAND``). Home Assistant path only: while the pressure is near the cap
and steady the cap's loop uses a long, quiet slope for its lead and lower
gains (CAP_HOLD_*), and its gains shrink with a slow sensor (CAP_SENSOR_REF);
the device's cap (``DEVICE_CAP``) does neither.

All gains are UNTUNED starting values chosen in the pressure simulation
only (``tests/sim/pressure_sim.py``, ``tests/sim/pressure_stage2.md``),
never on a machine.
"""

from __future__ import annotations

import math

# The control step (s, 1.2.0a3: every sensor value is filtered, the loop steps
# at this fixed interval): the pump entity and the HA service call cannot
# follow a faster one.
PRESSURE_DT = 0.1
# Low pass of the pressure reading (s): pump vibration and ADC noise.
PRESSURE_FILTER = 0.15
# Errors within this many bar are not corrected: sensor noise and the pump
# vibration of a good sensor are of this size (a tolerance, not a delay).
PRESSURE_TOLERANCE = 0.1
# Gains of the PI controller in ln(power) per unit of relative error
# (UNTUNED, simulation only).
PRESSURE_KP = 1.0
PRESSURE_KI = 1.5  # 1/s
# The relative error is the error over the target, at least this (bar).
PRESSURE_REF_MIN = 1.0
# Lowest and highest change of ln(power) in one step.
PRESSURE_STEP_MAX = 0.35
# The error the integral part works on is at most this (relative).
PRESSURE_INT_MAX = 0.25
# 1.2.0a3: the loop acts on the pressure as it will be PRESSURE_LEAD s ahead
# at the rise of the last values (``RiseEstimator``): dead time and pump lag
# of 0.3-0.6 s otherwise make a fast rise overshoot, and the loop has to be
# slow. The bound of the integral part's error grows to PRESSURE_INT_MAX_FAST.
PRESSURE_LEAD = 1.6
# 1.3.1: a rise below this (bar/s) is noise, not a rise: the lead (1 s) would
# bias the pressure at the target by up to the noise times the lead.
PRESSURE_RISE_NOISE = 0.3
PRESSURE_INT_MAX_FAST = 0.4
# Setpoint weighting (1.2.0a3): a move of the target (a ramp, the step from a
# preinfusion to the main pressure) moves the power ahead of the error by this
# share of what the pressure map says (ln power = exponent x ln target).
PRESSURE_SETPOINT_WEIGHT = 0.3
# A sensor value older than this many sensor intervals (at least
# PRESSURE_STALE_MIN s) no longer steers: the power is held (``stale``).
PRESSURE_STALE_INTERVALS = 2.5
PRESSURE_STALE_MIN = 0.5
# Lowest power the loop commands (profile %): the pump minimum is mapped to 0
# %, but a power of 0 cannot be raised by a relative step.
PRESSURE_P_MIN = 1.0
# Start power of a pressure phase that has no history to start from: this
# share of (target / maximum machine pressure) x 100 %.
PRESSURE_SEED_SHARE = 0.2
# With a measured pressure above this (bar) the start power follows from the
# power commanded before and the pressure it made (linear guess).
PRESSURE_SEED_MIN_PRESSURE = 1.0
# Hand-over (module doc): the loop acts only where the pressure, seen ``max(lead,
# PRESSURE_HANDOVER_LEAD)`` s ahead at its rise, is within this share of the target (or cap) of
# it. The loop's own lead (PRESSURE_LEAD, 1.6 s, passed by a pressure phase) is longer than
# PRESSURE_HANDOVER_LEAD, so a pressure phase tests with its own lead; PRESSURE_HANDOVER_LEAD
# (0.5 s: it covers the command's dead time and the pump's lag of 0.3-0.6 s) applies only where
# the loop has no lead (lead 0).
PRESSURE_HANDOVER_BAND = 0.7
PRESSURE_HANDOVER_LEAD = 0.5
# Step up with pressure present (1.4.0b4): the caller marks a pressure phase that starts after
# another phase of the brew, or a target that steps up (no transition), with ``arm_step``. On the
# next control step the loop uses the hand-over band PRESSURE_STEP_BAND, if the filtered pressure
# is at least PRESSURE_SEED_MIN_PRESSURE (else the mark lapses). It keeps the saturated power
# until the pressure, seen as for the hand-over, is within that share of the target; then the loop
# takes over and the band above applies for the rest. A change of the target before the
# hand-over cancels it. Without a mark the band above applies unchanged.
# 1.4.0b5: while a marked step is active the look-ahead saturates (``approach``): the pressure
# the machine can make has a limit, so a linear look-ahead at the rise of the first seconds
# predicts pressures that cannot come and cuts the power for nothing. The active step lasts from
# the mark (with a pressure present) until the filtered pressure first comes within
# PRESSURE_TOLERANCE of the target, the target changes, or the loop is restarted or cancelled.
PRESSURE_STEP_BAND = 0.3
# Hysteresis of the cap's hand-over (``CapLoop``; a pressure phase has none): once the cap's loop has
# taken over it hands the power back to the saturated output only when the pressure (seen as for the
# hand-over) is more than this share of the cap below it. A dip on the way up (the puck seals, the
# pressure sags after the first cut) is no reason to go back to full power: that made the pressure
# peak again (1.3.1 review, S1).
CAP_RELEASE_BAND = 0.95
# The cap's loop has its own band (the cap acts earlier than a pressure phase:
# a cap must not be passed, a target may be).
CAP_HANDOVER_BAND = 0.7
# The cap of a power or flow phase (1.7.0b1, decision 0094): a rising wish lifts the loop's ceiling
# while the pressure, seen ahead, is well below the cap (without it the loop took a 2 bar cap over at
# 0.6 bar and held the power far under a rising wish). Up to CAP_TRACK_FULL of the cap the ceiling
# rises by the same factor as the wish, from there it rises less and at CAP_TRACK not at all; the loop
# itself is the one of the other phases. Chosen in ``tests/sim/fluss_anschub_sim.py`` and
# ``tests/test_pressure_acceptance.py``.
CAP_TRACK_FULL = 0.5
CAP_TRACK = 0.7
# Fill guard (off since 1.3.1, module doc): the share of the target the pressure has to reach
# once (bar: at least the minimum) before the power may rise freely, the factor
# on the start power it may rise to meanwhile and how fast that ceiling grows.
PRESSURE_FILL_FRACTION = 0.25
PRESSURE_FILL_MIN = 0.5
PRESSURE_FILL_BOOST = 2.0
PRESSURE_FILL_RAMP = 0.05  # ln(power) per s
# The guard looks at the pressure through this low pass (s): the pump's
# ripple on a pressure still near zero must not lift it (a single peak above
# the share would end the guard on a puck that is still filling).
PRESSURE_FILL_FILTER = 0.6
# The cap's loop follows the wanted power at most this share above it (so it
# takes over quickly when the pressure reaches the cap).
CAP_HEADROOM = 0.12
# The cap's loop is slower than the pressure loop's rise (a cap must not
# oscillate): its gains.
CAP_KP = 1.5
CAP_KI = 1.5
# A rising pressure is anticipated: the cap's loop sees the pressure as it
# will be CAP_LEAD s ahead at the slope of the last CAP_SLOPE_WINDOW s (a
# least-squares slope: far less noisy than the difference of two samples).
# The loop cannot act faster than the command's dead time and the pump's lag
# (together 0.3-0.6 s): a reaction at the cap alone overshoots by the rise
# rate times that.
CAP_LEAD = 2.0
# Integral gain of the cap's loop while the pressure is above the cap: a cap
# has to bite fast (the pressure rises, the loop cannot be late).
CAP_KI_OVER = 6.0
# Largest cut of ln(power) in one step (the pressure loop's is smaller).
CAP_STEP_MAX = 0.8
CAP_SLOPE_WINDOW = 0.4
# Holding the cap (HA path only, ``CapLoop``): once the pressure has come near the cap there is
# no fast rise to catch any more, and the noise of the short slope above then lowers the pressure
# held (a one-sided lead turns noise into a pressure 0.4-1 bar under the cap). While the pressure
# is near the cap (from CAP_HOLD_NEAR under it, until it falls CAP_HOLD_OUT under it) and steady,
# the lead uses the slope over CAP_HOLD_WINDOW s (far less noise) and the loop's gains are
# CAP_HOLD_GAIN times as high (a long slope has more lag). The change is gradual: complete below a
# rise of CAP_HOLD_LO bar/s, none above CAP_HOLD_HI.
CAP_HOLD_WINDOW = 1.35
CAP_HOLD_NEAR = 0.1
CAP_HOLD_OUT = 0.4
CAP_HOLD_LO = 0.3
CAP_HOLD_HI = 3.0
CAP_HOLD_GAIN = 0.65
# A sensor slower than CAP_SENSOR_REF s per value cannot carry the gains of a fast one (the pressure
# swung between 4 and 9 bar at 1 Hz): the gains shrink with (CAP_SENSOR_REF / interval) ** CAP_SLOW_EXP.
# The lead stays: a shorter lead lets the first approach overshoot.
CAP_SENSOR_REF = 0.2
CAP_SLOW_EXP = 0.25
# ``RiseEstimator``: the window is at least this many sensor intervals, the
# samples older than RISE_KEEP s are dropped, at most RISE_MAX_SAMPLES kept.
RISE_SAMPLES = 2.5
RISE_KEEP = 3.0
RISE_MAX_SAMPLES = 40


def approach(pressure: float, rise: float, lead: float, pmax: float | None) -> float:
    """The pressure ``lead`` s ahead as an approach to ``pmax`` (bar): the same slope as the
    linear form ``pressure + lead x rise`` at the start, and ``pmax`` as the limit.

    No rise, no lead or no room (``pressure`` at or above ``pmax``) give ``pressure``. Without a
    usable ``pmax`` (None, zero, negative) the linear form is returned."""
    if pmax is None or not pmax > 0.0:
        return pressure + lead * rise
    room = pmax - pressure
    if rise <= 0.0 or lead <= 0.0 or room <= 1e-6:
        return pressure
    return pmax - room * math.exp(-lead * rise / room)


def approach_limit(pmax: float | None, target: float) -> float | None:
    """The limit of the approach (bar) for ``target``: the machine's maximum pressure, at least the
    target (a target above the maximum is the wish of the profile: the look-ahead then approaches the
    target and never predicts less than it). None: no usable maximum, the look-ahead stays linear."""
    if pmax is None or not pmax > 0.0:
        return None
    return max(pmax, target)


class RiseEstimator:
    """The rise of the pressure (bar/s): a least-squares slope over the last
    samples (far less noisy than the difference of two). The loops are called
    with every sensor value, every scale frame and every clock tick, so the
    same value comes again; a repeated value is not a new sample (that would
    flatten the slope of a slow sensor to nothing). The window is
    CAP_SLOPE_WINDOW s, or as long as RISE_SAMPLES sensor intervals when the
    sensor is slower (a 1 Hz sensor has no three samples in 0.4 s)."""

    def __init__(self, window: float = CAP_SLOPE_WINDOW) -> None:
        self.window = window
        self.samples: list[tuple[float, float]] = []

    def reset(self) -> None:
        self.samples = []

    def interval(self) -> float | None:
        """The sensor's interval in s (median of the gaps), None before three samples."""
        gaps = sorted(b[0] - a[0] for a, b in zip(self.samples, self.samples[1:], strict=False))
        return gaps[len(gaps) // 2] if len(gaps) >= 2 else None

    def update(self, t: float, pressure: float) -> float:
        """The rise in bar/s (never below 0) with ``pressure`` at ``t``."""
        if not self.samples or pressure != self.samples[-1][1]:
            self.samples.append((t, pressure))
        self.samples = [s for s in self.samples if s[0] >= t - RISE_KEEP][-RISE_MAX_SAMPLES:]
        gaps = sorted(b[0] - a[0] for a, b in zip(self.samples, self.samples[1:], strict=False))
        window = self.window
        if gaps:
            window = max(window, RISE_SAMPLES * gaps[len(gaps) // 2])
        recent = [s for s in self.samples if s[0] >= self.samples[-1][0] - window - 1e-9]
        if len(recent) < 3 or recent[-1][0] - recent[0][0] < 0.5 * window:
            return 0.0
        n = len(recent)
        mt = sum(x for x, _ in recent) / n
        mp = sum(y for _, y in recent) / n
        var = sum((x - mt) ** 2 for x, _ in recent)
        slope = sum((x - mt) * (y - mp) for x, y in recent) / var if var > 0 else 0.0
        return max(0.0, slope)


class PressureLoop:
    """PI in ln(power), see the module doc. ``update`` returns profile %."""

    def __init__(
        self, kp: float = PRESSURE_KP, ki: float = PRESSURE_KI, ki_over: float | None = None,
        step_max: float = PRESSURE_STEP_MAX, fill_guard: bool = False,
        handover_band: float | None = None, handover_lead: float | None = None,
        release_band: float | None = None, step_band: float | None = None,
        max_pressure: float | None = None,
    ) -> None:
        self.step_max = step_max
        self.fill_guard = fill_guard
        # Hand-over (module doc): band share (0 = the loop always acts) and
        # the lead its test uses (at least the loop's own).
        self.handover_band = PRESSURE_HANDOVER_BAND if handover_band is None else handover_band
        self.handover_lead = PRESSURE_HANDOVER_LEAD if handover_lead is None else handover_lead
        # Hysteresis: once the loop has taken over, it hands back only this far under the target
        # (None: at the hand-over band, no hysteresis).
        self.release_band = self.handover_band if release_band is None else release_band
        # Band of a step up with pressure present (None: off, the cap's loop has none).
        self.step_band = step_band
        self.stepping = False  # a step up with pressure present waits for the hand-over
        self._armed = False  # ``arm_step`` was called, the next control step takes it
        self._step_target = 0.0
        # 1.4.0b5: the machine's maximum pressure (bar; None or 0: off). While a marked step is
        # active (``saturating``) the look-ahead is an approach to it (``approach``).
        self.max_pressure = max_pressure
        self.saturating = False
        self.holding = False  # the pressure reached its share once (fill guard)
        self.in_control = False  # the loop has taken over (hand-over hysteresis)
        self._slow: float | None = None
        self.u_dry = math.inf
        self.kp = kp
        self.ki = ki
        # Integral gain while the pressure is above the target (None: ``ki``).
        self.ki_over = ki if ki_over is None else ki_over
        self.u = math.log(PRESSURE_P_MIN)
        self.t: float | None = None
        self.filtered: float | None = None
        self.measured_prev: float | None = None
        self.power = PRESSURE_P_MIN
        # Every sensor value (``observe``): its time, the rise of the last
        # values and the sensor's interval (median of the last gaps).
        self._obs_t: float | None = None
        self._rise = RiseEstimator()
        self.rise = 0.0
        self.int_max = PRESSURE_INT_MAX
        # Setpoint weighting: the exponent of power over pressure and the
        # weight (0 = off, the loop of 1.2.0a2); the last target it saw.
        self.sp_exp = 0.0
        self.sp_weight = 0.0
        self._target_prev: float | None = None
        # The last step wanted more power than ``hi`` allowed (the limit
        # binds); the flow limit of a pressure phase needs it.
        self.limited = False
        # A rising ``hi`` lifts the power while the pressure is well below the target (the cap of a
        # power or flow phase, ``CAP_TRACK``).
        self.track = False
        self._top_prev: float | None = None

    def start(self, power: float, t: float | None = None) -> None:
        """Begin at ``power`` (profile %) at time ``t``."""
        self.power = min(100.0, max(PRESSURE_P_MIN, power))
        self.u = math.log(self.power)
        self.t = t
        self.filtered = None
        self.measured_prev = None
        self.holding = False
        self.in_control = False
        self.stepping = False
        self.saturating = False
        self._armed = False
        self._slow = None
        self.u_dry = self.u + math.log(PRESSURE_FILL_BOOST)
        self._obs_t = None
        self._rise.reset()
        self.rise = 0.0
        self._target_prev = None
        self._top_prev = None

    def arm_step(self) -> None:
        """Mark a step up (module doc): the next control step uses the band ``step_band``
        when the filtered pressure is at least PRESSURE_SEED_MIN_PRESSURE; else the mark lapses.
        Call it after ``start``."""
        self._armed = True

    def cancel_step(self) -> None:
        """Drop a mark, a waiting step and an active step (a new phase without a mark)."""
        self._armed = False
        self.stepping = False
        self.saturating = False

    def observe(self, t: float, pressure: float) -> None:
        """A new sensor value at time ``t`` (1.2.0a3: every value, none is
        dropped): the low pass, the rise and the slow filter of the fill guard
        take it at its own time. The control step (``update``) runs at its own
        fixed interval on what they hold."""
        if self._obs_t is not None and t <= self._obs_t + 1e-9:
            return  # the same value again
        dt = PRESSURE_DT if self._obs_t is None else min(1.0, t - self._obs_t)
        self._obs_t = t
        if self.filtered is None:
            self.filtered = pressure
        else:
            self.filtered += (pressure - self.filtered) * (1.0 - math.exp(-dt / PRESSURE_FILTER))
        self.rise = self._rise.update(t, pressure)
        if self.fill_guard and not self.holding:
            self._slow = pressure if self._slow is None else (
                self._slow + (pressure - self._slow) * (1.0 - math.exp(-dt / PRESSURE_FILL_FILTER))
            )

    def update(
        self, t: float, target: float, pressure: float | None = None, hi: float = 100.0,
        lo: float = PRESSURE_P_MIN, lead: float = 0.0,
    ) -> float:
        """The loop's power (profile %) at time ``t`` for ``target`` and the
        measured ``pressure`` (bar); at most ``hi``. ``pressure`` None: the
        values ``observe`` took are used (the integration's way, 1.2.0a3);
        given: it is observed first (as time ``t``). A call within PRESSURE_DT
        s of the last step just returns the last power. ``lead``: the loop
        acts on the pressure as it will be ``lead`` s ahead at its rise (the
        pressure phase passes PRESSURE_LEAD, the cap's loop has its own)."""
        if pressure is not None:
            self.observe(t, pressure)
        if self.filtered is None:
            return self.power
        top = max(lo, min(100.0, hi))
        if self.t is not None and t - self.t < PRESSURE_DT - 1e-9:
            # Too soon for a step; a limit that came in meanwhile still binds.
            if self.power > top:
                self.power = top
                self.u = math.log(top)
                self.limited = True
            return self.power
        dt = PRESSURE_DT if self.t is None else t - self.t
        self.t = t
        # The pressure as it will be ``lead`` s ahead (never below the
        # filtered one: a falling pressure is not anticipated).
        ref = max(target, PRESSURE_REF_MIN)
        rise = max(0.0, self.rise - PRESSURE_RISE_NOISE)
        if self.handover_band > 0.0:
            if self._armed:
                self._armed = False
                self.stepping = self.step_band is not None and self.filtered >= PRESSURE_SEED_MIN_PRESSURE
                self.saturating = self.stepping
                self._step_target = target
            elif self.stepping and abs(target - self._step_target) > 1e-6:
                self.stepping = False  # the target moved on before the hand-over
            if self.saturating and (
                abs(target - self._step_target) > 1e-6 or self.filtered >= target - PRESSURE_TOLERANCE
            ):
                self.saturating = False  # the target moved on, or the pressure reached it: linear again
        pmax = approach_limit(self.max_pressure, target) if self.saturating else None
        ahead = approach(self.filtered, rise, lead, pmax)
        if self.handover_band > 0.0:
            reach = approach(self.filtered, rise, max(lead, self.handover_lead), pmax)
            band = self.release_band if self.in_control else self.handover_band
            if self.stepping and self.step_band is not None:
                band = self.step_band
            if target - reach > band * ref:
                self.in_control = False
                # Far below the target: saturate at the highest power allowed.
                # No integral part, no kick; the state follows the output, so
                # the loop takes over from it, without a step.
                self.measured_prev = ahead / ref
                self._target_prev = target
                self.limited = top < 100.0 - 1e-9
                self.u = math.log(top)
                self.power = top
                self._top_prev = None
                return top
        if self.track and self._top_prev is not None and top > self._top_prev:
            full, none = CAP_TRACK_FULL, CAP_TRACK
            share = min(1.0, max(0.0, (none - ahead / target) / (none - full)))
            self.u += share * math.log(top / self._top_prev)
        self._top_prev = top
        self.in_control = self.handover_band > 0.0
        self.stepping = False
        err_bar = target - ahead
        if abs(err_bar) <= PRESSURE_TOLERANCE:
            err_bar = 0.0
        err = err_bar / ref
        # Proportional part on the filtered measurement (a rise of the
        # pressure is damped at once, never kicked by the error); integral part
        # on the error, limited (PRESSURE_INT_MAX) so a long rise does not wind
        # up. A move of the target still changes the step a little: the
        # relative scale (ref = target) turns the measurement into
        # measured/target, so a new target rescales the P term - a small feed
        # forward, harmless in the simulation (review F11).
        measured = ahead / ref
        kick = 0.0 if self.measured_prev is None else -self.kp * (measured - self.measured_prev)
        self.measured_prev = measured
        ki = self.ki_over if err < 0 else self.ki
        du = kick + ki * min(self.int_max, max(-self.int_max, err)) * dt
        du = min(self.step_max, max(-self.step_max, du))
        if self.sp_weight > 0 and self._target_prev is not None:
            if target >= PRESSURE_REF_MIN * 0.5 and self._target_prev >= PRESSURE_REF_MIN * 0.5:
                # Ahead of the error: not limited by the step bound of the
                # error terms, which a step of the target would saturate.
                du += self.sp_weight * self.sp_exp * math.log(target / self._target_prev)
        self._target_prev = target
        self.u += du
        if self.fill_guard and not self.holding:
            if self._slow is not None and self._slow >= max(PRESSURE_FILL_MIN, PRESSURE_FILL_FRACTION * target):
                self.holding = True
            else:
                self.u_dry += PRESSURE_FILL_RAMP * dt
                self.u = min(self.u, self.u_dry)
        power = math.exp(self.u)
        self.limited = power > top * (1.0 + 1e-9)
        if power > top:
            power = top
            self.u = math.log(power)
        elif power < lo:
            power = lo
            self.u = math.log(power)
        self.power = power
        return power


class CapLoop:
    """The loop of a pressure cap (module doc): a ceiling for the power.

    The constants are sized for the integration's command path (dead time 0.3-0.6 s through
    Home Assistant): ``lead`` CAP_LEAD, ``ki_over`` CAP_KI_OVER, ``band`` CAP_HANDOVER_BAND,
    ``rise_noise`` PRESSURE_RISE_NOISE. The device (command path of 25 ms) has its own set,
    ``DEVICE_CAP``, which ``pump_logic.h`` uses (``ControlParams``)."""

    def __init__(
        self, lead: float | None = None, ki_over: float | None = None, band: float | None = None,
        rise_noise: float | None = None, hold_window: float | None = None,
        sensor_ref: float | None = None, release_band: float | None = None,
        max_pressure: float | None = None, free: bool = False,
    ) -> None:
        # The cap of a power or flow phase (``CAP_TRACK``); a marked step and a
        # pressure phase with a flow limit (device mode) follow no rising wish.
        self.free = free
        # 1.4.0b5: with a marked step (``arm_step``) the lead is an approach to the machine's maximum
        # pressure (``approach``) until the pressure first comes within PRESSURE_TOLERANCE of the cap.
        self.max_pressure = max_pressure
        self.saturating = False
        self._mark = False  # ``arm_step`` was called, the next update takes it
        self._sat_target = 0.0
        self.hold_window = CAP_HOLD_WINDOW if hold_window is None else hold_window
        self.sensor_ref = CAP_SENSOR_REF if sensor_ref is None else sensor_ref
        self.lead = CAP_LEAD if lead is None else lead
        self.ki_over = CAP_KI_OVER if ki_over is None else ki_over
        self.band = CAP_HANDOVER_BAND if band is None else band
        self.release_band = CAP_RELEASE_BAND if release_band is None else release_band
        self.rise_noise = PRESSURE_RISE_NOISE if rise_noise is None else rise_noise
        self.loop = self._new_loop()
        self._step_pending = False  # ``arm_step`` before the loop started
        self.ceiling: float | None = None  # profile %, None = not limiting
        self._rise = RiseEstimator()
        self._hold = RiseEstimator(max(self.hold_window, CAP_SLOPE_WINDOW))
        self.engaged = False  # the pressure has come near the cap (``CAP_HOLD_NEAR``)
        self._pf: float | None = None  # the pressure through the loop's low pass (for ``engaged``)
        self._pf_t: float | None = None

    def _new_loop(self) -> PressureLoop:
        # The loop sees the pressure with the cap's lead already added, so its
        # hand-over test adds none.
        return PressureLoop(CAP_KP, CAP_KI, self.ki_over, CAP_STEP_MAX, fill_guard=False, handover_lead=0.0,
                            handover_band=self.band, release_band=self.release_band,
                            step_band=PRESSURE_STEP_BAND)

    def arm_step(self) -> None:
        """Mark a step up (device mode, a pressure phase with a flow limit; ``PressureLoop.arm_step``).
        Only a mark gives the cap's loop the band PRESSURE_STEP_BAND; a plain cap never has it."""
        self._mark = True
        if self.ceiling is None:
            self._step_pending = True
        else:
            self.loop.arm_step()

    def reset(self) -> None:
        self.loop = self._new_loop()
        self._step_pending = False
        self._mark = False
        self.saturating = False
        self.ceiling = None
        self._rise.reset()
        self._hold.reset()
        self.engaged = False
        self._pf = self._pf_t = None

    def _lead(self, t: float, pressure: float, cap: float) -> float:
        """``pressure`` plus its rise over ``lead`` s (never below it); sets the loop's gains."""
        rise = max(0.0, self._rise.update(t, pressure) - self.rise_noise)
        pmax = approach_limit(self.max_pressure, cap) if self.saturating else None
        if self.hold_window <= 0.0:
            return approach(pressure, rise, self.lead, pmax)
        hold_rise = self._hold.update(t, pressure)
        interval = self._rise.interval()
        slow = 1.0 if interval is None else min(1.0, self.sensor_ref / max(interval, 1e-6)) ** CAP_SLOW_EXP
        share = 0.0  # how much of the lead and the gains is the hold's
        if self.engaged:
            share = min(1.0, max(0.0, (CAP_HOLD_HI - hold_rise) / (CAP_HOLD_HI - CAP_HOLD_LO)))
        gain = slow * (1.0 - share * (1.0 - CAP_HOLD_GAIN))
        self.loop.kp, self.loop.ki, self.loop.ki_over = CAP_KP * gain, CAP_KI * gain, self.ki_over * gain
        held = max(0.0, hold_rise - self.rise_noise)
        return approach(pressure, (1.0 - share) * rise + share * held, self.lead, pmax)

    def update(
        self, t: float, cap: float, pressure: float, wanted: float,
        max_pressure: float = 9.0,
    ) -> float:
        """The power (profile %) to command: ``wanted`` limited by the cap.
        ``max_pressure`` is not used any more (the soft start is gone); it
        stays so callers keep working."""
        if self.ceiling is None:
            # Starts at the wanted power (plus headroom): far below the cap
            # the loop saturates there (``PressureLoop`` hand-over).
            self.loop.start(min(100.0, wanted * (1.0 + CAP_HEADROOM)), None)
            self.ceiling = self.loop.power
            if self._step_pending:
                self._step_pending = False
                self.loop.arm_step()
        # The ceiling never runs further above the wanted power than the
        # headroom: tracking, so it limits as soon as the cap is reached.
        top = min(100.0, max(PRESSURE_P_MIN, wanted * (1.0 + CAP_HEADROOM)))
        # The hold engages on the low-passed pressure: one reading (the pump's ripple is +-0.25 bar)
        # must not latch it during the approach.
        if self._pf is None or self._pf_t is None:
            self._pf = pressure
        elif t > self._pf_t:
            self._pf += (pressure - self._pf) * (1.0 - math.exp(-min(1.0, t - self._pf_t) / PRESSURE_FILTER))
        self._pf_t = t
        if self._mark:
            self._mark = False
            self.saturating = self._pf >= PRESSURE_SEED_MIN_PRESSURE
            self._sat_target = cap
        if self.saturating and (abs(cap - self._sat_target) > 1e-6 or self._pf >= cap - PRESSURE_TOLERANCE):
            self.saturating = False
        self.loop.track = self.free
        ahead = self._lead(t, pressure, cap)
        if self.hold_window <= 0.0:
            pass
        elif self._pf >= cap * (1.0 - CAP_HOLD_NEAR):
            self.engaged = True
        elif self._pf < cap * (1.0 - CAP_HOLD_OUT):
            self.engaged = False
        self.ceiling = self.loop.update(t, cap, ahead, hi=top)
        return min(wanted, self.ceiling)


# The cap's constants on the device (the command goes to the pump in 25 ms, not in 0.3-0.6 s
# through Home Assistant, so a shorter lead and a slower cut do): keyword arguments of ``CapLoop``,
# the defaults of ``ControlParams`` in ``pump_logic.h``.
DEVICE_CAP = {"lead": 1.5, "ki_over": 3.0, "band": 0.7, "rise_noise": 0.0, "hold_window": 0.0}
