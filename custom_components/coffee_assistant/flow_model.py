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
* ``trim`` is the slow in-shot correction (starts at 1 each shot).

The inverse ``power_for`` gives the physical power for a target flow, clamped
to ``[pump minimum, 100]``. It is 100 % when ``Q_full(P)`` is at or below
``STALL_SHARE * a`` (the pump stalls, or the relief valve opens).

The rest of the file is the Home Assistant side: the learning journal (band
sums of stored shots, tied to brew ids) and ``FlowFeedForward`` (pressure
filter, the delayed model flow, the in-shot trim and the band sums of one
shot). The ESP needs only ``FlowParams`` and ``power_for``.
"""

from __future__ import annotations

from collections import deque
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


# --------------------------------------------------------- in-shot runtime

PRESSURE_TAU = 0.4  # s: time constant of the pressure filter
HISTORY_S = 12.0
SLOPE_WINDOW = 1.5  # s: the window of the pressure slope
TRIM_GAIN = 0.5  # share of the relative error one trim update applies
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

    def record(self, t: float, power: float) -> None:
        """The power in effect at ``t`` (every update)."""
        if self.pressure is None:
            return
        self._history.append((t, power, self.pressure, self.params.trim))
        while self._history and self._history[0][0] < t - HISTORY_S:
            self._history.popleft()

    # --------------------------------------------------------- scale sample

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
        if scale_flow < GATE_SCALE_FLOW:
            return "scale_flow_low"
        if not flow_steady:
            return "flow_moving"
        t_h = t - delay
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
        moved = _clamp(params.trim * (1.0 + TRIM_GAIN * (ratio - 1.0)), TRIM_MIN, TRIM_MAX)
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
