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

``CapLoop``: the same loop with the cap as target, active only where it
limits: its output is a ceiling for the wanted power (the lower of both
is commanded) and follows the wanted power while the pressure is below the
cap, so it takes over at once when the pressure reaches the cap and gives
the power back when the pressure falls under it.

All gains are UNTUNED starting values chosen in the pressure simulation
only (``tests/sim/pressure_sim.py``, ``tests/sim/pressure_stage2.md``),
never on a machine.
"""

from __future__ import annotations

import math

# Shortest interval between two control steps (s): the sensor may report
# faster, the pump entity and the HA service call cannot follow.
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
# Lowest power the loop commands (profile %): the pump minimum is mapped to 0
# %, but a power of 0 cannot be raised by a relative step.
PRESSURE_P_MIN = 1.0
# Start power of a pressure phase that has no history to start from: this
# share of (target / maximum machine pressure) x 100 %.
PRESSURE_SEED_SHARE = 0.2
# With a measured pressure above this (bar) the start power follows from the
# power commanded before and the pressure it made (linear guess).
PRESSURE_SEED_MIN_PRESSURE = 1.0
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
CAP_LEAD = 0.5
# Integral gain of the cap's loop while the pressure is above the cap: a cap
# has to bite fast (the pressure rises, the loop cannot be late).
CAP_KI_OVER = 3.0
# Largest cut of ln(power) in one step (the pressure loop's is smaller).
CAP_STEP_MAX = 0.8
CAP_SLOPE_WINDOW = 0.4


class PressureLoop:
    """PI in ln(power), see the module doc. ``update`` returns profile %."""

    def __init__(
        self, kp: float = PRESSURE_KP, ki: float = PRESSURE_KI, ki_over: float | None = None,
        step_max: float = PRESSURE_STEP_MAX,
    ) -> None:
        self.step_max = step_max
        self.kp = kp
        self.ki = ki
        # Integral gain while the pressure is above the target (None: ``ki``).
        self.ki_over = ki if ki_over is None else ki_over
        self.u = math.log(PRESSURE_P_MIN)
        self.t: float | None = None
        self.filtered: float | None = None
        self.measured_prev: float | None = None
        self.power = PRESSURE_P_MIN
        # The last step wanted more power than ``hi`` allowed (the limit
        # binds); the flow limit of a pressure phase needs it.
        self.limited = False

    def start(self, power: float, t: float | None = None) -> None:
        """Begin at ``power`` (profile %) at time ``t``."""
        self.power = min(100.0, max(PRESSURE_P_MIN, power))
        self.u = math.log(self.power)
        self.t = t
        self.filtered = None
        self.measured_prev = None

    def update(
        self, t: float, target: float, pressure: float, hi: float = 100.0,
        lo: float = PRESSURE_P_MIN,
    ) -> float:
        """The loop's power (profile %) at time ``t`` for ``target`` and the
        measured ``pressure`` (bar); at most ``hi``. Called at most every
        PRESSURE_DT s by the caller (a faster call just returns the last
        power)."""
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
        if self.filtered is None:
            self.filtered = pressure
        else:
            self.filtered += (pressure - self.filtered) * (1.0 - math.exp(-dt / PRESSURE_FILTER))
        err_bar = target - self.filtered
        if abs(err_bar) <= PRESSURE_TOLERANCE:
            err_bar = 0.0
        ref = max(target, PRESSURE_REF_MIN)
        err = err_bar / ref
        # Proportional part on the measurement only (no kick when the target
        # moves: a step or a ramp of the target is followed by the integral
        # part alone, which does not overshoot on a step); integral part on
        # the error, limited (PRESSURE_INT_MAX) so a long rise does not wind up.
        measured = self.filtered / ref
        kick = 0.0 if self.measured_prev is None else -self.kp * (measured - self.measured_prev)
        self.measured_prev = measured
        ki = self.ki_over if err < 0 else self.ki
        du = kick + ki * min(PRESSURE_INT_MAX, max(-PRESSURE_INT_MAX, err)) * dt
        du = min(self.step_max, max(-self.step_max, du))
        self.u += du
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
    """The loop of a pressure cap (module doc): a ceiling for the power."""

    def __init__(self) -> None:
        self.loop = PressureLoop(CAP_KP, CAP_KI, CAP_KI_OVER, CAP_STEP_MAX)
        self.ceiling: float | None = None  # profile %, None = not limiting
        self._samples: list[tuple[float, float]] = []

    def reset(self) -> None:
        self.loop = PressureLoop(CAP_KP, CAP_KI, CAP_KI_OVER, CAP_STEP_MAX)
        self.ceiling = None
        self._samples = []

    def _lead(self, t: float, pressure: float) -> float:
        """``pressure`` plus its rise over CAP_LEAD s (never below it)."""
        self._samples.append((t, pressure))
        self._samples = [s for s in self._samples if s[0] >= t - CAP_SLOPE_WINDOW]
        if len(self._samples) < 3 or self._samples[-1][0] - self._samples[0][0] < 0.5 * CAP_SLOPE_WINDOW:
            return pressure
        n = len(self._samples)
        mt = sum(x for x, _ in self._samples) / n
        mp = sum(y for _, y in self._samples) / n
        var = sum((x - mt) ** 2 for x, _ in self._samples)
        slope = sum((x - mt) * (y - mp) for x, y in self._samples) / var if var > 0 else 0.0
        return pressure + CAP_LEAD * max(0.0, slope)

    def update(
        self, t: float, cap: float, pressure: float, wanted: float
    ) -> float:
        """The power (profile %) to command: ``wanted`` limited by the cap."""
        if self.ceiling is None:
            self.loop.start(min(100.0, wanted * (1.0 + CAP_HEADROOM)), None)
            self.ceiling = self.loop.power
        # The ceiling never runs further above the wanted power than the
        # headroom: tracking, so it limits as soon as the cap is reached.
        top = min(100.0, max(PRESSURE_P_MIN, wanted * (1.0 + CAP_HEADROOM)))
        self.ceiling = self.loop.update(t, cap, self._lead(t, pressure), hi=top)
        return min(wanted, self.ceiling)
