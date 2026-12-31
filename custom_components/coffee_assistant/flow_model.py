"""Pump flow model for the flow feed-forward (1.5.0b1, decision 0089).

Pure maths, no Home Assistant imports (like ``throttle_model``). The ESP32
mode ``flow`` of ``psm_pump`` mirrors the first part of this file in C++, so
that part is small and has no state:

    Q(u, P) = s(P) * trim * Q_full(P) * g(u)           (g/s)

* ``Q_full(P) = a + b * P`` is the flow at full power and line pressure ``P``
  (bar). ``a`` is the setting *Flow at 100 %* (0 bar). ``b = -k * a``: the
  slope is a share of ``a`` per bar (``FLOW_SLOPE_REL``), so one number
  describes pumps of different size.
* ``g(u)`` is the relative power curve on the one power axis of the
  integration: ``u`` is physical % of the pump, ``f_m`` the model minimum
  (``model_minimum``: where the model flow is 0) and ``gamma`` the learned
  exponent, ``g(u) = ((u - f_m) / (100 - f_m)) ** gamma`` (0 below ``f_m``).
* ``s(P)`` is the learned level of the pump curve in three pressure bands
  (centres ``BAND_VLO_CENTRE``, ``BAND_LO_CENTRE`` and ``BAND_HI_CENTRE``
  bar): constant below the first centre, linear between neighbouring centres,
  constant above the last one (one model, one power axis; decisions.md,
  "Fix round 2").
* ``trim`` is the slow in-shot correction (starts at 1 each shot). It learns
  only from the part of the scale reading that water on its way to the cup
  does not explain (``FlowFeedForward.sample``).

The inverse ``power_for`` gives the physical power for a target flow, clamped
to ``[pump minimum, 100]``. It is 100 % when ``Q_full(P)`` is at or below
``STALL_SHARE * a`` (the pump stalls, or the relief valve opens).

The rest of the file is the Home Assistant side: the learning journal (band
sums of stored shots, tied to brew ids) and ``FlowFeedForward`` (pressure
filter, the delayed model flow, the in-shot trim and the band sums of one
shot). The ESP needs only ``FlowParams`` and ``power_for``.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import partial
import math
from typing import Any

from .stop_model import LearningJournal
from .throttle_model import ls_slope

POWER_MAX = 100.0

# ---------------------------------------------------------------- the model

# Slope of the pump curve as a share of ``a`` per bar (``b = -k * a``).
# Documented curves: Ulka E5 datasheet 0.074 (least squares from 0 bar over
# 2-8 bar; 0.067 over 0-8 bar), GaggiMate default 0.054, SmartBrew EX5 0.062
# and Olab 0.059 at 9 bar; the stored shots of the target machine at full
# power 0.060-0.070 at 6.5-7.3 bar (tests/fixtures). The middle is used; the
# learned band factors correct what is left (decisions.md D1).
FLOW_SLOPE_REL = 0.065
# At or below this share of ``a`` the pump is taken as stalled: 100 %.
STALL_SHARE = 0.1
# The three learning bands (bar) and their centres. ``s(P)`` is constant below
# ``BAND_VLO_CENTRE``, linear between the centres, constant above
# ``BAND_HI_CENTRE``. The band below 4 bar (``BAND_VLO``, Matthias 2026-12-20)
# is for slow flow profiles that never reach 4 bar (a puck that lets 3 g/s
# through at 1 bar); its lower bound keeps the first seconds (pre-wetting,
# the pressure near 0) out, its centre sits at the upper end of where such
# shots run, so the whole band below it reads the one factor.
BAND_VLO = (0.5, 4.0)
BAND_LO = (4.0, 6.0)
BAND_HI = (6.0, 8.5)
BAND_VLO_CENTRE = 2.0
BAND_LO_CENTRE = 5.0
BAND_HI_CENTRE = 7.25
BANDS = ("vlo", "lo", "hi")
S_MIN, S_MAX = 0.5, 1.5
TRIM_MIN, TRIM_MAX = 0.5, 1.6


@dataclass(frozen=True)
class FlowParams:
    """What the model needs (the device gets exactly these numbers).

    ``a``: flow at 100 % and 0 bar (g/s). ``slope``: ``k``, ``b = -k * a``.
    ``s_lo``, ``s_hi``, ``s_vlo``: band factors (4-6 bar, 6-8.5 bar, below
    4 bar). ``trim``: the in-shot factor.
    ``gamma``: exponent of ``g``. ``f_m``: model minimum (physical %).
    ``f``: pump minimum (physical %), the lowest power ``power_for`` gives.
    ``compliance``: line compliance (mL/bar), 0 = not used (decisions.md D2).
    """

    a: float
    slope: float = FLOW_SLOPE_REL
    s_lo: float = 1.0
    s_hi: float = 1.0
    s_vlo: float = 1.0
    trim: float = 1.0
    gamma: float = 1.0
    f_m: float = 0.0
    f: float = 0.0
    compliance: float = 0.0

    @property
    def b(self) -> float:
        """The slope of ``Q_full`` in g/s per bar (negative)."""
        return -self.slope * self.a

    def with_trim(self, trim: float) -> FlowParams:
        return replace(self, trim=trim)

    def device_values(self) -> dict[str, float]:
        """The numbers the pump device needs to compute ``power_for`` itself
        (decisions.md D8): ``a``, ``b``, the band levels with the trim folded
        in (``level_vlo = s_vlo * trim``, ``level_lo = s_lo * trim``,
        ``level_hi = s_hi * trim``), ``gamma``, ``f_m`` and ``f``. The device
        mirrors ``power_for`` with these and the constants ``BAND_VLO_CENTRE``,
        ``BAND_LO_CENTRE``, ``BAND_HI_CENTRE`` and ``STALL_SHARE``. Only the
        three levels change during a shot (the trim moves them, at most once
        per second)."""
        return {
            "a": self.a, "b": self.b,
            "level_vlo": self.s_vlo * self.trim,
            "level_lo": self.s_lo * self.trim, "level_hi": self.s_hi * self.trim,
            "gamma": self.gamma, "f_m": self.f_m, "f": self.f,
        }

    def q_full(self, pressure: float) -> float:
        """Flow at full power (g/s) at ``pressure`` bar (below 0: 0 bar)."""
        return self.a + self.b * max(0.0, pressure)

    def factor(self, pressure: float) -> float:
        """Level ``s(P)`` of the pump curve (band factors, interpolated)."""
        w_vlo, w_hi = band_weights(pressure)
        return self.s_lo * (1.0 - w_vlo - w_hi) + self.s_vlo * w_vlo + self.s_hi * w_hi

    def relative(self, power: float) -> float:
        """``g(u)`` for the physical power ``power`` (%)."""
        span = POWER_MAX - self.f_m
        if span <= 0:
            return 1.0 if power >= POWER_MAX else 0.0
        d = min(1.0, max(0.0, (power - self.f_m) / span))
        return d ** self.gamma

    def unit_flow(self, power: float, pressure: float) -> float:
        """``(1 - k P) * g(u)``: the flow per unit of ``a`` (no ``s``, no trim)."""
        return (1.0 - self.slope * max(0.0, pressure)) * self.relative(power)

    def flow(self, power: float, pressure: float) -> float:
        """The model flow (g/s) at physical ``power`` % and ``pressure`` bar."""
        return self.factor(pressure) * self.trim * self.q_full(pressure) * self.relative(power)

    def power_for(self, target: float, pressure: float, dp_dt: float = 0.0) -> float:
        """Physical power (%, not quantised) for the cup flow ``target`` (g/s)
        at ``pressure`` bar: ``g^-1(Q / (s * trim * Q_full(P)))`` clamped to
        ``[f, 100]``. 100 % at or below the stall share of ``a``.
        ``dp_dt`` (bar/s) with ``compliance``: the pump also fills the line."""
        q_full = self.q_full(pressure)
        if q_full <= STALL_SHARE * self.a:
            return POWER_MAX
        q = target + self.compliance * dp_dt
        scale = self.factor(pressure) * self.trim * q_full
        if q <= 0 or scale <= 0:
            return self.f
        share = q / scale
        if share >= 1.0:
            return POWER_MAX
        power = self.f_m + (POWER_MAX - self.f_m) * share ** (1.0 / self.gamma)
        return min(POWER_MAX, max(self.f, power))


def band_weight(pressure: float) -> float:
    """Weight of the high band's factor at ``pressure`` (0 up to the middle
    centre, 1 above the high one, linear between)."""
    if pressure <= BAND_LO_CENTRE:
        return 0.0
    if pressure >= BAND_HI_CENTRE:
        return 1.0
    return (pressure - BAND_LO_CENTRE) / (BAND_HI_CENTRE - BAND_LO_CENTRE)


def band_weight_vlo(pressure: float) -> float:
    """Weight of the lowest band's factor at ``pressure`` (1 up to the first
    centre, 0 from the middle one on, linear between)."""
    if pressure <= BAND_VLO_CENTRE:
        return 1.0
    if pressure >= BAND_LO_CENTRE:
        return 0.0
    return (BAND_LO_CENTRE - pressure) / (BAND_LO_CENTRE - BAND_VLO_CENTRE)


def band_weights(pressure: float) -> tuple[float, float]:
    """``(w_vlo, w_hi)``: the weights of the lowest and the highest factor at
    ``pressure``; the middle factor has the rest."""
    return band_weight_vlo(pressure), band_weight(pressure)


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


# --------------------------------------------------------- learned factors


class FlowFactors:
    """The learned band factors ``s_lo`` (4-6 bar), ``s_hi`` (6-8.5 bar) and
    ``s_vlo`` (below 4 bar), all starting at 1.

    One shot moves them like SmartBrew: ``s <- clamp(s * (1 + 0.25 * (ratio - 1)))``
    with ``ratio`` = the scale flow over the model flow of the shot's steady
    ticks in the band (``LEARN_GAIN``, ``RATIO_MIN``-``RATIO_MAX``)."""

    def __init__(
        self, s_lo: float = 1.0, s_hi: float = 1.0, count: int = 0, s_vlo: float = 1.0
    ) -> None:
        self.s_lo = s_lo
        self.s_hi = s_hi
        self.s_vlo = s_vlo
        self.count = count

    def reset(self) -> None:
        self.__init__()

    def copy(self) -> FlowFactors:
        return FlowFactors(self.s_lo, self.s_hi, self.count, self.s_vlo)

    def to_dict(self) -> dict[str, Any]:
        return {
            "s_lo": round(self.s_lo, 5), "s_hi": round(self.s_hi, 5),
            "s_vlo": round(self.s_vlo, 5), "count": self.count,
        }

    @classmethod
    def parse(cls, data: Any) -> FlowFactors | None:
        """Restore. ``s_vlo`` is absent in a store of the earlier 1.5.0b1 build
        (two bands): it starts at 1 then; present but invalid: None."""
        if not isinstance(data, dict):
            return None
        lo, hi, count = data.get("s_lo"), data.get("s_hi"), data.get("count", 0)
        vlo = data.get("s_vlo", 1.0)
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in (lo, hi, vlo)
        ):
            return None
        return cls(
            _clamp(float(lo), S_MIN, S_MAX), _clamp(float(hi), S_MIN, S_MAX),
            count if isinstance(count, int) and not isinstance(count, bool) else 0,
            _clamp(float(vlo), S_MIN, S_MAX),
        )

    def update(self, entry: dict[str, Any], a: float) -> bool:
        """Learn one shot's band sums (a journal entry) with the flow at
        100 % ``a``; False when no band was usable. Fields a stored entry of
        the two-band build lacks count as 0."""
        if not a or a <= 0 or not math.isfinite(a):
            return False
        old_vlo, old_lo, old_hi = self.s_vlo, self.s_lo, self.s_hi
        changed = False
        for name in BANDS:
            scale = _field(entry, f"{name}_scale")
            unit = _field(entry, f"{name}_q")
            hi_part = _field(entry, f"{name}_wq")
            vlo_part = _field(entry, f"{name}_vq")
            if scale <= 0 or unit <= 0:
                continue
            model = a * (
                (unit - hi_part - vlo_part) * old_lo + hi_part * old_hi + vlo_part * old_vlo
            )
            if model <= 0:
                continue
            ratio = scale / model
            if not RATIO_MIN <= ratio <= RATIO_MAX:
                continue
            current = {"vlo": self.s_vlo, "lo": self.s_lo, "hi": self.s_hi}[name]
            moved = _clamp(current * (1.0 + LEARN_GAIN * (ratio - 1.0)), S_MIN, S_MAX)
            if name == "vlo":
                self.s_vlo = moved
            elif name == "lo":
                self.s_lo = moved
            else:
                self.s_hi = moved
            changed = True
        if changed:
            self.count += 1
        return changed


def _field(entry: dict[str, Any], key: str) -> float:
    """A sample field of a journal entry: a finite number, else 0 (a stored
    entry of the two-band build has no ``vlo_*`` fields)."""
    value = entry.get(key, 0.0)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0.0
    return float(value)


LEARN_GAIN = 0.25
RATIO_MIN, RATIO_MAX = 0.5, 2.0
# The sample fields every journal entry has (the two-band build wrote these; a
# stored entry without one is dropped on restore) and the ones the third band
# added (optional: an older entry reads them as 0, ``FlowFactors.update``).
FLOW_FIELDS = ("lo_scale", "lo_q", "lo_wq", "hi_scale", "hi_q", "hi_wq")
FLOW_FIELDS_NEW = ("vlo_scale", "vlo_q", "vlo_vq", "lo_vq")
FLOW_FIELDS_ALL = FLOW_FIELDS + FLOW_FIELDS_NEW


def flow_update(model: FlowFactors, entry: dict[str, Any], a: float = 1.0) -> bool:
    """Journal update function: one stored entry into the factors."""
    return model.update(entry, a)


def flow_journal(
    base: FlowFactors | None = None,
    entries: list[dict[str, Any]] | None = None,
    a: float = 1.0,
) -> LearningJournal:
    """A learning journal of the factors (replayed with the flow at 100 % ``a``)."""
    return LearningJournal(
        base, entries, factory=FlowFactors, update=partial(flow_update, a=a), fields=FLOW_FIELDS
    )


def parse_flow_journal(data: Any, a: float = 1.0) -> LearningJournal | None:
    """Restore a stored factor journal (None if invalid)."""
    return LearningJournal.parse(
        data, factory=FlowFactors, update=partial(flow_update, a=a), fields=FLOW_FIELDS
    )


# ------------------------------------------------------------- band sums

# Gates of a learning tick (SmartBrew's, ``decisions.md`` D4): pressure
# steady, the scale flow and the model flow large enough, at least this many
# seconds in the band.
GATE_DP_DT = 0.5  # bar/s
GATE_SCALE_FLOW = 0.5  # g/s
GATE_MODEL_FLOW = 0.3  # g/s
GATE_SECONDS = 3.0
# The model flow is steady in a window when its range is at most this share
# of its mean (plus ``STEADY_ABS`` g/s): the delay of the scale then cancels.
STEADY_SHARE = 0.12
STEADY_ABS = 0.1


class BandSums:
    """Sums of one shot over the gated ticks, per band: seconds, scale flow,
    unit model flow (``unit_flow``, no ``s``) and its shares that belong to
    the high and to the lowest factor (``band_weights``), all weighted with
    the tick's time."""

    def __init__(self) -> None:
        self.seconds = dict.fromkeys(BANDS, 0.0)
        self.scale = dict.fromkeys(BANDS, 0.0)
        self.unit = dict.fromkeys(BANDS, 0.0)
        self.hi_part = dict.fromkeys(BANDS, 0.0)
        self.vlo_part = dict.fromkeys(BANDS, 0.0)

    @staticmethod
    def band_of(pressure: float, upper: float) -> str | None:
        if pressure > upper:
            return None
        if BAND_VLO[0] <= pressure < BAND_VLO[1]:
            return "vlo"
        if BAND_LO[0] <= pressure < BAND_LO[1]:
            return "lo"
        if BAND_HI[0] <= pressure <= BAND_HI[1]:
            return "hi"
        return None

    def add(
        self, band: str, dt: float, scale_flow: float, unit_flow: float,
        weight: float, weight_vlo: float = 0.0,
    ) -> None:
        self.seconds[band] += dt
        self.scale[band] += scale_flow * dt
        self.unit[band] += unit_flow * dt
        self.hi_part[band] += weight * unit_flow * dt
        self.vlo_part[band] += weight_vlo * unit_flow * dt

    def entry(self) -> dict[str, float] | None:
        """The journal sample of the shot (bands under ``GATE_SECONDS`` empty);
        None when no band reached it."""
        out: dict[str, float] = {}
        used = False
        for band in BANDS:
            ok = self.seconds[band] >= GATE_SECONDS
            used = used or ok
            out[f"{band}_scale"] = round(self.scale[band], 4) if ok else 0.0
            out[f"{band}_q"] = round(self.unit[band], 4) if ok else 0.0
            if band != "vlo":  # below 4 bar the high factor has no weight
                out[f"{band}_wq"] = round(self.hi_part[band], 4) if ok else 0.0
            if band != "hi":  # from 6 bar on the lowest factor has none
                out[f"{band}_vq"] = round(self.vlo_part[band], 4) if ok else 0.0
        return out if used else None

    def to_dict(self) -> dict[str, Any]:
        return {
            band: {
                "s": round(self.seconds[band], 2), "scale": round(self.scale[band], 3),
                "q": round(self.unit[band], 3), "wq": round(self.hi_part[band], 3),
                "vq": round(self.vlo_part[band], 3),
            }
            for band in BANDS
        }



# ------------------------------------------------------------- the drive

# 1.7.0b1 (decision 0094): at the start of a flow phase without a transition the
# pump runs at 100 % until the line holds what the target flow needs, then it goes
# back to the model power. Chosen in ``tests/sim/fluss_anschub_sim.py``; the
# pump device mirrors it (``FlowDrive`` of pump_logic.h).

# No drive when the flow shown at the phase start is this share of the target.
DRIVE_NEAR = 0.85
# Water the drive adds beyond the target flow: ``tau`` s of the flow that is
# missing (the puck and the cup hold that much before the flow shows). It starts
# cautious (a machine nothing is known about must not overshoot far) and is
# learned from stored brews (``DriveStrength``).
DRIVE_TAU_CAUTIOUS = 1.0
DRIVE_TAU_MIN = 0.4
DRIVE_TAU_MAX = 2.0
# Learning (decision 0094, item 7): the flow soon after the drive is compared with
# the flow it settles at, not with the target. Both are read from the stored scale
# curve as a share of what the pump model says the cup gets (the model takes the
# change of power and pressure out, so the later flow may lie in the next phase).
# Values chosen in ``tests/sim/anschub_lernen_sim.py``.
RESULT_SOON_DELAY = 1.5  # s after the drive's end: the cup and the scale are behind
RESULT_SOON = 2.0  # s: the window "soon after the drive"
RESULT_LATER = 3.0  # s: the longest window "later"
RESULT_LATER_MIN = 2.0  # s: less says nothing
RESULT_LAG = 2.0  # s: the model flow reaches the cup this much later (line and cup)
# soon / later below 1 - RESULT_LOW: stronger; above 1 + RESULT_HIGH: weaker.
RESULT_LOW = 0.12
RESULT_HIGH = 0.12
# A drive whose peak passed the target by more than this is weaker, however the
# ratio looks (a high flow that stays for a while looks "about the same").
RESULT_OVER = 0.10
# ... where a settled flow this much above the target (pump model a little low) counts as the target.
RESULT_OVER_SETTLED = 1.1
# A next phase that needs more pump makes a flow that is not the drive's. A flow phase whose target
# is not above the drive's does not: the pump may deliver more than the target for a moment there
# (the pressure falls after a strong drive), and that flow is the drive's. From any other next phase
# on, the peak counts only until the pump is asked for this share of the target's model flow. The
# comparison says nothing if the pump is asked for this share of the target, or of what the pull
# itself asked for if that was more (a weak pump the slow correction made up for), before "soon" has
# ended. A drive without a comparison because of such a demand is still weaker if the flow passed
# the target before that phase started.
RESULT_PEAK_DEMAND = 1.1
RESULT_PEAK_DEMAND_AFTER = 1.0  # s after the drive's end: its own power is gone by then
RESULT_PEAK_PAST = 0.5  # s: ... and this far into it the cup still shows what flowed before
RESULT_SLOPE = 2.5  # s: the flow at a time is the weight's slope over this long
RESULT_FRAME_JUMP = 5.0  # g: a frame this far from its neighbours is a scale glitch
RESULT_BUMP = 0.7  # g: ... and this far off the line between its two neighbours a bump
# The later flow as a share of the model flow: outside this the brew is no coffee flow
# the model can describe (choked puck, lifted cup).
RESULT_RATIO_MIN = 0.4
RESULT_RATIO_MAX = 2.0
# Where the model flow leaves this range (share of the flow right after the drive), the pump is
# off or has started something else: the later window ends there.
RESULT_REGIME_LOW = 0.3
RESULT_REGIME_HIGH = 1.3
DRIVE_STEP_UP = 0.15  # s
DRIVE_STEP_DOWN = 0.25  # s
DRIVE_STEP_DOWN_MIN = 0.1  # s
# The pump model is off (and the overshoot against the target says nothing) if the brew's steady
# scale flow is this far from the model's, over at least RESULT_MODEL_S s.
RESULT_MODEL_LOW = 0.8
RESULT_MODEL_HIGH = 1.25
RESULT_MODEL_S = 3.0

# The device starts its drive this long after Home Assistant decided it (the
# command path), with the pump at the power it had: that water counts too.
DRIVE_DEVICE_DELAY = 0.4  # s
# ... and what the pressure rise keeps in the line (mL per bar; small: a stiff line).
DRIVE_COMPLIANCE = 0.5
# Water pumped in the last seconds that the scale does not show yet (a full line
# after a fill): the drive gets that much less.
DRIVE_CREDIT_WINDOW = 3.0  # s
# The pressure rule: with a flow and a pressure at the start the puck is known to
# pass ``flow / pressure`` g/s per bar; the drive ends at the pressure the target
# needs, seen ``DRIVE_LEAD`` s ahead at its rise. Below these values the start
# says nothing about the puck.
DRIVE_PRESSURE_MIN_FLOW = 0.3  # g/s
DRIVE_PRESSURE_MIN = 0.2  # bar
DRIVE_LEAD = 0.3  # s
DRIVE_SLOPE_WINDOW = 0.6  # s
DRIVE_SLOPE_SPAN = 0.25  # s
# Under a pressure cap the drive ends when the pressure (seen ahead the same way)
# reaches this share of the cap: the cap's loop must not take over from 100 %.
DRIVE_CAP_SHARE = 0.55
# Backstop: the drive ends after this long, whatever the signals say.
DRIVE_MAX = 2.0  # s
# A first pressure value later than this after the phase start drops the drive.
DRIVE_ARM_WINDOW = 1.0  # s
# Why a drive ended (brew record).
DRIVE_FILLED = "filled"
DRIVE_PRESSURE = "pressure"
DRIVE_BACKSTOP = "backstop"
DRIVE_CAP = "cap"  # the pressure cap limits
DRIVE_SENSOR = "sensor"  # the sensor is lost or its reading too old
DRIVE_PHASE_END = "phase_end"
DRIVE_BREW_END = "brew_end"
DRIVE_DEVICE = "device"  # the pump device ended its own drive
# Written to the device instead of a start flow: cancel the drive.
DRIVE_CANCEL = -1.0


def drive_credit(
    samples: Sequence[tuple[float, float, float]], now: float, start_flow: float, params: FlowParams
) -> float:
    """Model water (g) pumped in the last DRIVE_CREDIT_WINDOW s beyond what the scale flow shows.
    ``samples``: (t, pump power, pressure), each in effect until the next one (the last until ``now``)."""
    since = now - DRIVE_CREDIT_WINDOW
    water = covered = 0.0
    end = now
    for t, power, pressure in reversed(samples):
        length = end - max(t, since)
        if length > 0:
            water += params.flow(power, pressure) * length
            covered += length
        end = t
        if t <= since:
            break
    return max(0.0, water - max(0.0, start_flow) * covered)


class FlowDrive:
    """One drive of a flow phase. ``update`` with the time since the last call,
    the line pressure and the pump power in effect during that time; True: the
    pump stays at 100 %. Once False it stays False (``reason``). It needs no
    scale data after the start and always ends (``DRIVE_MAX``). ``water``: the
    model water (g) it adds beyond the target flow (None: the cautious tau)."""

    def __init__(self, target: float, start_flow: float, water: float | None = None) -> None:
        self.target = target
        self.start_flow = max(0.0, start_flow)
        self.need = DRIVE_TAU_CAUTIOUS * (target - self.start_flow) if water is None else water
        self.start_pressure: float | None = None
        self.elapsed = 0.0
        self.water = 0.0  # model water the pump delivered (g)
        self.reason: str | None = None
        self._points: list[tuple[float, float]] = []

    def _rise(self) -> float:
        points = self._points
        if len(points) < 3 or points[-1][0] - points[0][0] < DRIVE_SLOPE_SPAN:
            return 0.0
        return max(0.0, ls_slope(points) or 0.0)

    def update(
        self, dt: float, pressure: float, power: float, params: FlowParams, cap: float = 0.0
    ) -> bool:
        if self.reason is not None:
            return False
        dt = max(0.0, dt)
        if self.start_pressure is None:
            self.start_pressure = pressure
        self.elapsed += dt
        self.water += params.flow(power, pressure) * dt
        self._points.append((self.elapsed, pressure))
        self._points = [x for x in self._points if x[0] >= self.elapsed - DRIVE_SLOPE_WINDOW - 1e-9]
        start = self.start_pressure
        excess = (
            self.water - self.target * self.elapsed
            - DRIVE_COMPLIANCE * max(0.0, pressure - start)
        )
        ahead = pressure + DRIVE_LEAD * self._rise()
        if cap > 0.0 and ahead >= DRIVE_CAP_SHARE * cap:
            self.reason = DRIVE_CAP
        elif (
            self.start_flow > DRIVE_PRESSURE_MIN_FLOW and start > DRIVE_PRESSURE_MIN
            and ahead >= start * self.target / self.start_flow
        ):
            self.reason = DRIVE_PRESSURE
        elif excess >= self.need:
            self.reason = DRIVE_FILLED
        elif self.elapsed >= DRIVE_MAX - 1e-9:
            self.reason = DRIVE_BACKSTOP
        return self.reason is None

# ------------------------------------------------------- the drive's strength


class DriveStrength:
    """The learned ``tau`` of the drive (s); replayed from its journal like the other learned
    values, so a deleted brew takes its part back."""

    def __init__(self, tau: float = DRIVE_TAU_CAUTIOUS, count: int = 0) -> None:
        self.tau = tau
        self.count = count

    def copy(self) -> DriveStrength:
        return DriveStrength(self.tau, self.count)

    def to_dict(self) -> dict[str, Any]:
        return {"tau": round(self.tau, 4), "count": self.count}

    @classmethod
    def parse(cls, data: Any) -> DriveStrength | None:
        if not isinstance(data, dict):
            return None
        tau, count = data.get("tau"), data.get("count", 0)
        if not isinstance(tau, (int, float)) or isinstance(tau, bool) or not math.isfinite(tau):
            return None
        return cls(
            _clamp(float(tau), DRIVE_TAU_MIN, DRIVE_TAU_MAX),
            count if isinstance(count, int) and not isinstance(count, bool) else 0,
        )

    def update(self, entry: dict[str, Any]) -> bool:
        """Learn one brew's result: ``ratio`` (flow soon after the drive / flow later, each
        against the pump model), ``excess`` (share of the target the peak passed it by) and
        ``bound`` (the water need ended the drive, so more of it changes something, and the cup
        did not pass the target by more than RESULT_OVER)."""
        ratio, excess = entry["ratio"], entry["excess"]
        step = 0.0
        if excess > RESULT_OVER or ratio > 1.0 + RESULT_HIGH:
            off = max(excess - RESULT_OVER, ratio - 1.0 - RESULT_HIGH)
            step = -min(DRIVE_STEP_DOWN, DRIVE_STEP_DOWN_MIN + off)
        elif ratio < 1.0 - RESULT_LOW and entry.get("bound") is True:
            step = DRIVE_STEP_UP
        self.tau = _clamp(self.tau + step, DRIVE_TAU_MIN, DRIVE_TAU_MAX)
        self.count += 1
        return True


def _strength_update(model: DriveStrength, entry: dict[str, Any]) -> bool:
    return model.update(entry)


DRIVE_FIELDS = ("ratio", "excess")


def drive_journal(
    base: DriveStrength | None = None, entries: list[dict[str, Any]] | None = None
) -> LearningJournal:
    return LearningJournal(
        base, entries, factory=DriveStrength, update=_strength_update, fields=DRIVE_FIELDS
    )


def parse_drive_journal(data: Any) -> LearningJournal | None:
    """Restore a stored drive journal (None if invalid)."""
    return LearningJournal.parse(data, factory=DriveStrength, update=_strength_update, fields=DRIVE_FIELDS)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _pair_slopes(points: Sequence[tuple[float, float]], apart: float) -> list[float]:
    """The sorted slopes of all pairs of points at least ``apart`` s from each other."""
    return sorted(
        (w2 - w1) / (t2 - t1)
        for i, (t1, w1) in enumerate(points)
        for t2, w2 in points[i + 1:]
        if t2 - t1 >= apart
    )


def _cup_flow(points: Sequence[tuple[float, float]], lo: float, hi: float) -> float | None:
    """The cup flow between ``lo`` and ``hi``: the median slope of all pairs of weight points at
    least half the window apart (one bumped frame moves it little), None where the data there is
    too thin."""
    inside = [p for p in points if lo - 1e-9 <= p[0] <= hi + 1e-9]
    half = (hi - lo) / 2
    slopes = _pair_slopes(inside, half)
    if len(slopes) < 3 and inside and inside[-1][0] - inside[0][0] >= half:
        # Few frames (a gap): pairs half the data apart instead of half the window.
        slopes = _pair_slopes(inside, (inside[-1][0] - inside[0][0]) / 2)
    if len(slopes) < 3:
        return None
    mid = len(slopes) // 2
    return slopes[mid] if len(slopes) % 2 else (slopes[mid - 1] + slopes[mid]) / 2


def _model_off(record: dict[str, Any]) -> bool:
    """The steady scale flow of the brew does not fit its pump model: a wrong steady flow is not
    the drive's fault. False where the record does not tell (no steady seconds)."""
    model = record.get("flow_model")
    if not isinstance(model, dict):
        return False
    params, bands = model.get("params"), model.get("bands")
    if not isinstance(params, dict) or not isinstance(bands, dict):
        return False
    a = params.get("a")
    scale = expected = seconds = 0.0
    for name in BANDS:
        sums = bands.get(name)
        if not isinstance(sums, dict):
            continue
        values = [sums.get(k, 0.0) for k in ("s", "scale", "q", "wq", "vq")]
        factors = [params.get(k, 1.0) for k in ("s_lo", "s_hi", "s_vlo")]
        if not all(_number(v) for v in (*values, *factors, a)):
            return False
        s, flow, unit, hi, vlo = values
        seconds += s
        scale += flow
        expected += a * ((unit - hi - vlo) * factors[0] + hi * factors[1] + vlo * factors[2])
    if seconds < RESULT_MODEL_S or expected <= 0:
        return False
    return not RESULT_MODEL_LOW <= scale / expected <= RESULT_MODEL_HIGH


def _series(points: Any) -> list[tuple[float, float]]:
    """The valid [t, value] pairs of a stored curve."""
    if not isinstance(points, (list, tuple)):
        return []
    return [
        (float(p[0]), float(p[1])) for p in points
        if isinstance(p, (list, tuple)) and len(p) >= 2 and _number(p[0]) and _number(p[1])
    ]


def _at(series: Sequence[tuple[float, float]], t: float) -> float:
    """The value of a step series at ``t`` (its first one before it starts)."""
    i = bisect_right(series, (t, math.inf))
    return series[max(0, i - 1)][1]


def _without_glitches(points: list) -> list:
    """The weight points without scale glitches: frames far from their neighbours are dropped, and
    a frame bumped off the line between its two neighbours is put back onto it."""
    kept = []
    for i, (t, w) in enumerate(points):
        near = sorted(p[1] for p in points[max(0, i - 3):i + 4])
        if abs(w - near[len(near) // 2]) <= RESULT_FRAME_JUMP:
            kept.append((t, w))
    off = [0.0] * len(kept)  # g above the line between the neighbours
    for i in range(1, len(kept) - 1):
        (t0, w0), (t, w), (t1, w1) = kept[i - 1:i + 2]
        if t1 > t0:
            off[i] = w - (w0 + (w1 - w0) * (t - t0) / (t1 - t0))
    return [
        (t, w - off[i])
        if abs(off[i]) > RESULT_BUMP and abs(off[i]) >= max(abs(x) for x in off[max(0, i - 1):i + 2])
        else (t, w)
        for i, (t, w) in enumerate(kept)
    ]


def _model_params(record: dict[str, Any]) -> FlowParams | None:
    """The pump model of the brew; the in-shot trim stays at 1 (both windows carry the same)."""
    model = record.get("flow_model")
    params = model.get("params") if isinstance(model, dict) else None
    if not isinstance(params, dict):
        return None
    values = {k: params.get(k, d) for k, d in (
        ("a", None), ("slope", FLOW_SLOPE_REL), ("gamma", 1.0), ("f_m", 0.0),
        ("s_lo", 1.0), ("s_hi", 1.0), ("s_vlo", 1.0),
    )}
    if not all(_number(v) for v in values.values()) or values["a"] <= 0 or values["gamma"] <= 0:
        return None
    return FlowParams(**{k: float(v) for k, v in values.items()})


def _expected(
    params: FlowParams, power: list, pressure: list, start: float, stop: float
) -> tuple[list[tuple[float, float]], float]:
    """The flow the model says reaches the cup from RESULT_SOON_DELAY after the drive's end
    ``start`` to ``stop`` (lagged by RESULT_LAG, at 0.1 s steps) and the time the comparison
    has to end: where the pump is off or does something else."""
    def model(t: float) -> float:
        return params.flow(_at(power, t), _at(pressure, t))

    begin = start + RESULT_SOON_DELAY
    first = model(begin)  # past the drive's own power and the command path
    if first <= 0:
        return [], start
    value, t, out = first, begin, []
    share = 1.0 - math.exp(-0.1 / RESULT_LAG)
    while t <= stop + 1e-9:
        now = model(t)
        if not RESULT_REGIME_LOW * first <= now <= RESULT_REGIME_HIGH * first:
            break
        value += (now - value) * share
        out.append((t, value))
        t += 0.1
    return out, t - 0.1


def _demand_end(
    params: FlowParams, power: list, pressure: list, since: float, stop: float, limit: float
) -> float:
    """The first time from ``since`` at which the model flow of the pump is above ``limit``
    (``stop`` if it never is)."""
    t = since
    while t < stop - 1e-9:
        if params.flow(_at(power, t), _at(pressure, t)) > limit:
            return t
        t += 0.1
    return stop


def _window_ratio(points: list, expected: list, lo: float, hi: float) -> float | None:
    """Scale flow / model flow between ``lo`` and ``hi``."""
    flow = _cup_flow(points, lo, hi)
    inside = [v for t, v in expected if lo - 1e-9 <= t <= hi + 1e-9]
    if flow is None or not inside:
        return None
    return flow * len(inside) / sum(inside)


def _peak_flow(points: list, lo: float, hi: float) -> float:
    """The highest cup flow (slope over RESULT_SLOPE) from the window centred 1 s after ``lo`` to the
    last one that ends by ``hi``; 0 where there is none."""
    peak, centre = 0.0, lo + 1.0
    while centre <= hi - RESULT_SLOPE / 2 + 1e-9:
        flow = _cup_flow(points, centre - RESULT_SLOPE / 2, centre + RESULT_SLOPE / 2)
        peak = max(peak, flow or 0.0)
        centre += 0.25
    return peak


def _one_result(
    drive: Any, later_drives: Sequence[float], phases: Sequence[tuple[float, Any]], flow_targets: dict,
    points: list, power: list, pressure: list, params: FlowParams, end_of_brew: float, model_off: bool,
) -> tuple[float, float, bool] | None:
    """(ratio, excess, bound) of one drive record, None where it says nothing about the drive."""
    if not isinstance(drive, dict):
        return None
    reason, target = drive.get("reason"), drive.get("target")
    start, end = drive.get("start"), drive.get("end")
    if reason not in (DRIVE_FILLED, DRIVE_PRESSURE, DRIVE_BACKSTOP, DRIVE_DEVICE) or drive.get("credited"):
        return None  # ended by a cap, the phase, the sensor or the brew; or the line was full already
    if reason == DRIVE_DEVICE and drive.get("capped"):
        return None  # the device does not say why it ended: it may have been the cap
    if not (_number(target) and _number(start) and _number(end)) or target <= 0:
        return None
    soon = end + RESULT_SOON_DELAY
    later = soon + RESULT_SOON
    horizon = min(end_of_brew, later + RESULT_LATER)
    # The first later phase that may ask the pump for more: any but a flow phase whose target is not
    # above this one's (a record that does not say it: any). Within the drive's own phase more power
    # is the slow correction making up for a pump below the model.
    change = min(
        (t for t, index in phases
         if t > start + 1e-6 and not (index in flow_targets and flow_targets[index] <= target)),
        default=math.inf,
    )
    after = max(end + RESULT_PEAK_DEMAND_AFTER, change)
    asked = target
    if end + RESULT_PEAK_DEMAND_AFTER <= change - 0.2 < horizon:  # what the pull itself already asked for
        asked = max(target, params.flow(_at(power, change - 0.2), _at(pressure, change - 0.2)))
    higher = _demand_end(params, power, pressure, after, horizon, RESULT_PEAK_DEMAND * asked)

    def overshoot() -> tuple[float, float, bool] | None:
        """No comparison because of a higher next phase: what flowed before it started is the
        drive's alone."""
        if model_off or higher >= horizon - 1e-9:
            return None
        over = _peak_flow(points, start, min(change + RESULT_PEAK_PAST, horizon)) / target - 1.0
        return (1.0, over, False) if over > RESULT_OVER else None

    stop = min([horizon, *(t for t in later_drives if t > start + 1e-6)])
    expected, stop = _expected(params, power, pressure, end, stop)
    if stop - later < RESULT_LATER_MIN - 1e-6 or higher < later - 1e-6:
        return overshoot()  # too short to see the result, or more is asked while "soon" is read
    first = _window_ratio(points, expected, soon, soon + RESULT_SOON)
    second = _window_ratio(points, expected, later, stop)
    if first is None or second is None or not RESULT_RATIO_MIN <= second <= RESULT_RATIO_MAX:
        return overshoot()
    peak_stop = _demand_end(params, power, pressure, after, stop, RESULT_PEAK_DEMAND * target)
    peak = _peak_flow(points, start, peak_stop)
    excess = 0.0
    if not model_off:
        reference = target * min(RESULT_OVER_SETTLED, max(1.0, second))
        excess = max(0.0, peak - reference) / target
    # More water changes something (the water need ended the drive) and is wanted: a cup
    # already past the target is no reason for a stronger drive, whosever fault it is.
    bound = reason in (DRIVE_FILLED, DRIVE_DEVICE) and peak <= target * (1.0 + RESULT_OVER)
    return max(0.0, first) / second, excess, bound


def drive_result(record: Any, profile: Sequence[Any], duration: Any, pressure: Any = None) -> dict[str, Any] | None:
    """What a stored brew says about the drive: ``ratio``, ``excess`` and ``bound`` of its drive
    that asks for the weakest strength (one sample per brew). ``record``: the brew's ``throttle``
    record, ``profile``: its scale curve ([t, weight, flow]; only the weight counts),
    ``pressure``: its pressure curve ([t, bar]). None: nothing to learn."""
    if not isinstance(record, dict) or not record.get("controlled"):
        return None
    drives, params = record.get("flow_drives"), _model_params(record)
    points = _without_glitches(_series(profile))
    power = _series(record.get("power_measured")) or _series(record.get("power"))
    line = _series(pressure)
    if not isinstance(drives, list) or params is None or not (points and power and line):
        return None
    end = float(duration) if _number(duration) else points[-1][0]
    starts = [d["start"] for d in drives if isinstance(d, dict) and _number(d.get("start"))]
    stored = record.get("phases")
    phases = [
        (p[0], p[1] if len(p) > 1 and isinstance(p[1], int) else None)
        for p in (stored if isinstance(stored, list) else [])
        if isinstance(p, (list, tuple)) and p and _number(p[0])
    ]
    stored = record.get("flow_phases")
    flow_targets = {
        e["phase"]: e["target_flow"] for e in (stored if isinstance(stored, list) else [])
        if isinstance(e, dict) and isinstance(e.get("phase"), int) and _number(e.get("target_flow"))
    }
    off = _model_off(record)
    results = [
        r for r in (_one_result(d, starts, phases, flow_targets, points, power, line, params, end, off) for d in drives)
        if r is not None
    ]
    if not results:
        return None
    ratio, excess, bound = max(results, key=lambda r: (r[1], r[0]))
    return {"ratio": round(ratio, 4), "excess": round(excess, 4), "bound": bound}


# --------------------------------------------------------- in-shot runtime

PRESSURE_TAU = 0.4  # s: time constant of the pressure filter
HISTORY_S = 12.0
SLOPE_WINDOW = 1.5  # s: the window of the pressure slope
# The in-shot trim compares what the scale shows with what the model says the
# pump delivers. The two differ while water is on its way: rising pressure
# stores water in the line, the basket and the puck (falling pressure releases
# it), and a cup flow that is still rising lags the flow through the puck
# (falling: runs ahead of it). That part of a difference says nothing about the
# pump, so it is taken off before the trim learns (``_unseen_flow``). This holds
# for a constant target; on a commanded ramp the shifted model window already
# covers the cup's lag, so the lag term takes it off a second time.
#
# The two values below were tuned in simulation (the simulated machine's line
# stores 1.84 mL/bar) and not measured on a machine. The stored water is set
# well below that on purpose: taking off too much would also hide a model that
# is really wrong.
TRIM_STORE = 0.5  # mL/bar (= g/bar): water counted as stored per bar of rise
TRIM_LAG_SHARE = 0.7  # share of the half-response delay the cup flow lags (no unit)
TRIM_FLOW_SLOPE_WINDOW = 2.0  # s: the window of the scale flow's slope
# Share of the remaining relative error one trim update applies. Upward is
# faster: water lost on the way (a filling puck, wet basket, drips) only ever
# makes the cup read low, so a high reading is the stronger evidence.
TRIM_GAIN_UP = 0.75
TRIM_GAIN_DOWN = 0.5
TRIM_QUIET = 0.5  # s added to the delay and window between two trim updates
# After a trim update the next one waits until the scale flow has moved half
# of the expected change (the machine's real lag, whatever it is), or this
# long (s) after the update: the trim never acts faster than the scale shows.
TRIM_TIMEOUT = 4.0
DELAY_START = 1.5  # s: half-response delay before one was measured
SAMPLE_DT_MAX = 0.6  # s: a tick stands for at most this much time


class FlowFeedForward:
    """The Home Assistant side of one shot: the filtered pressure, the power
    for a flow target, the delayed model flow, the in-shot trim and the band
    sums. No I/O; ``ProfileRun`` feeds it."""

    def __init__(self, params: FlowParams, max_pressure: float = 9.0) -> None:
        self.params = params
        self.start_trim = params.trim
        self.start_s = (params.s_lo, params.s_hi, params.s_vlo)
        self.upper = min(BAND_HI[1], max_pressure - 0.5)
        self.pressure: float | None = None  # filtered
        self._p_t: float | None = None
        # (t, power in effect, filtered pressure, trim) per update.
        self._history: deque[tuple[float, float, float, float]] = deque()
        self.sums = BandSums()
        self.phase_sums: dict[int, BandSums] = {}
        self._trim_t: float | None = None
        # The last trim update that the scale has not answered yet: (flow
        # before it, the flow it expects, direction).
        self._trim_probe: tuple[float, float, float] | None = None
        self._sample_t: float | None = None
        # (t, scale flow) of the last seconds, for the slope of the cup flow.
        self._flows: deque[tuple[float, float]] = deque()
        # The last shot time the drive of a flow phase steered the pump (``note_drive``).
        self.drive_until: float | None = None
        self.trim_updates = 0
        self.trim_log: list[tuple[float, float]] = []  # (t, trim) per update, for the simulation
        self.reason: str | None = None  # why nothing was learned (record)
        # Seconds of steady ticks that passed every gate but lay in no band
        # (below 0.5 bar or above the upper limit): the record names them.
        self.outside_seconds = 0.0
        # Seconds of steady ticks in the lowest band that were not counted
        # because the phase has no flow target and no flow limit (``vlo_learn``).
        self.vlo_other_seconds = 0.0

    # ------------------------------------------------------------ pressure

    def observe_pressure(self, t: float, pressure: float) -> None:
        """A new pressure reading taken at shot time ``t``."""
        if self._p_t is None or self.pressure is None:
            self.pressure = pressure
        else:
            dt = max(0.0, t - self._p_t)
            alpha = dt / (PRESSURE_TAU + dt) if dt > 0 else 0.0
            self.pressure += alpha * (pressure - self.pressure)
        self._p_t = t

    def dp_dt(self, t: float, window: float = SLOPE_WINDOW) -> float | None:
        """Slope of the filtered pressure over the last ``window`` s (bar/s)."""
        points = [(ts, p) for ts, _u, p, _tr in self._history if ts >= t - window]
        if len(points) < 3 or points[-1][0] - points[0][0] < 0.4 * window:
            return None
        return ls_slope(points)

    # --------------------------------------------------------------- power

    def power_for(self, target: float, t: float | None = None) -> float | None:
        """Physical power for the cup flow ``target`` (None: no pressure)."""
        if self.pressure is None:
            return None
        dp = 0.0
        if self.params.compliance and t is not None:
            dp = self.dp_dt(t) or 0.0
        return self.params.power_for(target, self.pressure, dp)

    def samples(self) -> list[tuple[float, float, float]]:
        """(t, power in effect, filtered pressure) of the last seconds."""
        return [(t, power, pressure) for t, power, pressure, _trim in self._history]

    def record(self, t: float, power: float) -> None:
        """The power in effect at ``t`` (every update)."""
        if self.pressure is None:
            return
        self._history.append((t, power, self.pressure, self.params.trim))
        while self._history and self._history[0][0] < t - HISTORY_S:
            self._history.popleft()

    def note_drive(self, t: float) -> None:
        """The drive steers the pump at ``t``: its flow is no steady data for the trim or the band sums."""
        self.drive_until = t

    # --------------------------------------------------------- scale sample

    def _unseen_flow(self, t: float, delay: float, span: float) -> float:
        """The flow (g/s) the pump delivers that the scale does not show at
        ``t`` yet (negative: the cup gets more than the pump delivers):
        stored water ``TRIM_STORE * dp/dt`` plus the cup's lag
        ``TRIM_LAG_SHARE * half-response delay * dq/dt``.

        ``dp/dt``: from one ``delay + span`` before the model time ``t - delay``
        up to now (the pressure leads the cup). ``dq/dt``: the scale flow of the
        last ``TRIM_FLOW_SLOPE_WINDOW`` s. Both run across phase changes and
        pauses, as the water does. A slope with fewer than 3 readings in its
        window (start of the brew, after a gap without sensor or scale values)
        counts as 0: nothing is taken off then."""
        since = t - delay - (delay + span)
        pressures = [(h[0], h[2]) for h in self._history if since <= h[0] <= t]
        dp = (ls_slope(pressures) if len(pressures) >= 3 else None) or 0.0
        flows = list(self._flows)
        dq = (ls_slope(flows) if len(flows) >= 3 else None) or 0.0
        return TRIM_STORE * dp + TRIM_LAG_SHARE * max(0.0, delay - span / 2) * dq

    def sample(
        self, t: float, scale_flow: float, delay: float, span: float,
        *, phase: int | None, learn: bool, target: float | None = None,
        flow_steady: bool = True, trim_ok: bool = True, vlo_learn: bool = True,
    ) -> str | None:
        """One fresh scale flow (the estimate over the last ``span`` s) at
        ``t``. ``delay``: half-response delay of the machine plus half the
        estimate's window: the model flow of ``t - delay`` is what the scale
        shows now. ``target``: the flow the power is steered to (a flow phase or
        a flow limit), None where the power does not follow the model (then a
        trim update has no response to wait for). Updates the trim and (``learn``) the band sums when the
        window is steady (module doc); returns why not, else None. ``vlo_learn``:
        the phase may teach the lowest band (a flow phase or a pressure phase with
        a flow limit); a steady tick of another phase there is not counted
        (``vlo_other_seconds``): bloom and pause flow is not what the pump
        delivers."""
        dt = SAMPLE_DT_MAX if self._sample_t is None else min(SAMPLE_DT_MAX, t - self._sample_t)
        self._sample_t = t
        # Every reading, also one rejected below: the slope is of the cup.
        self._flows.append((t, scale_flow))
        while self._flows[0][0] < t - TRIM_FLOW_SLOPE_WINDOW:
            self._flows.popleft()
        if scale_flow < GATE_SCALE_FLOW:
            return "scale_flow_low"
        if not flow_steady:
            return "flow_moving"
        t_h = t - delay
        if self.drive_until is not None and t_h - span <= self.drive_until:
            return "drive"
        window = [h for h in self._history if t_h - span <= h[0] <= t_h]
        if len(window) < 3:
            return "no_history"
        params = self.params
        values = [
            params.factor(p) * tr * params.a * params.unit_flow(u, p) for _t, u, p, tr in window
        ]
        mean = sum(values) / len(values)
        if mean < GATE_MODEL_FLOW:
            return "model_flow_low"
        if max(values) - min(values) > STEADY_SHARE * mean + STEADY_ABS:
            return "power_moving"
        slope = ls_slope([(h[0], h[2]) for h in window])
        if slope is None or abs(slope) >= GATE_DP_DT:
            return "pressure_moving"
        p_mean = sum(h[2] for h in window) / len(window)
        trim = window[-1][3]
        if learn and dt > 0:
            band = BandSums.band_of(p_mean, self.upper)
            if band is None:
                self.outside_seconds += dt
            elif band == "vlo" and not vlo_learn:
                self.vlo_other_seconds += dt
            else:
                unit = sum(params.unit_flow(u, p) for _t, u, p, _tr in window) / len(window)
                w_vlo, w_hi = band_weights(p_mean)
                self.sums.add(band, dt, scale_flow, unit, w_hi, w_vlo)
                if phase is not None:
                    self.phase_sums.setdefault(phase, BandSums()).add(
                        band, dt, scale_flow, unit, w_hi, w_vlo
                    )
        if not trim_ok:
            return "no_phase"
        if self._trim_t is not None and t - self._trim_t < delay + span + TRIM_QUIET:
            return "trim_waits"
        if self._trim_probe is not None and self._trim_t is not None:
            q0, expected, direction = self._trim_probe
            if t - self._trim_t < TRIM_TIMEOUT and (scale_flow - q0) * direction < 0.5 * abs(
                expected - q0
            ):
                return "trim_waits"
            self._trim_probe = None
        if abs(params.trim - trim) > 1e-9:
            return "trim_changed"
        ratio = scale_flow / mean
        if not 0.3 <= ratio <= 3.0:
            return "ratio_implausible"
        # Take off what water on its way explains, at most up to "no error":
        # it can weaken a correction, never turn it around.
        unseen = self._unseen_flow(t, delay, span)
        if ratio < 1.0 and unseen > 0:
            ratio = min(1.0, ratio + unseen / mean)
        elif ratio > 1.0 and unseen < 0:
            ratio = max(1.0, ratio + unseen / mean)
        gain = TRIM_GAIN_UP if ratio > 1.0 else TRIM_GAIN_DOWN
        moved = _clamp(params.trim * (1.0 + gain * (ratio - 1.0)), TRIM_MIN, TRIM_MAX)
        if abs(moved - params.trim) > 1e-6:
            self.params = params.with_trim(moved)
            self._trim_t = t
            self._trim_probe = None
            if target is not None:
                # A response is expected only where the power really changes
                # (not at 100 %, not at the pump minimum).
                before = params.power_for(target, p_mean)
                after = self.params.power_for(target, p_mean)
                if abs(after - before) >= 1.0:
                    expected = scale_flow * (
                        self.params.relative(after) / max(1e-9, params.relative(before))
                    ) * (params.trim / self.params.trim)
                    self._trim_probe = (scale_flow, expected, 1.0 if expected > scale_flow else -1.0)
            self.trim_updates += 1
            self.trim_log.append((round(t, 2), round(moved, 4)))
            del self.trim_log[:-60]
        return None

    def entry(self) -> dict[str, float] | None:
        """The shot's journal sample."""
        return self.sums.entry()
