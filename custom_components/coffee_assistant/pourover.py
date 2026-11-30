"""Pour-over brew flow (1.1.0, decision 0061): frames in, guidance state out.

Pure module (no Home Assistant imports, no clock of its own: every call
carries the time ``t`` in seconds). A ``PourSession`` follows one hand pour
of a pour-over recipe (``pourover_profiles``) on a scale that is fed weight
frames ``(t, weight, flow)``; the flow is optional (without it the flow is
derived from the weight). It never switches or stops anything: it only
measures and reports.

Phases (``state()["phase"]``):

- ``idle``: no pour-over recipe is chosen (nothing is followed);
- ``ready``: waiting for the dose (no stable weight in the dose range);
- ``dose``: the dose is known (a stable weight within 0.5 to 2 times the
  recipe's reference dose, so Two and Done's 30 g works with a 12-25 g
  espresso dose range in the options);
- ``running``: the first pour started, the clock runs;
- ``done``: ended; the result stays until the weight is lifted or the scale
  timer is reset, a new run is started or another recipe is chosen.

Two ways to dose (decision D57). The coffee is weighed in the filter on the
scale (a stable weight within the dose range: the *dose*), or it was weighed
beforehand / the scale was tared after filling: a stable weight around 0 g
(``ZERO_BAND``) is a start plateau too. Then the dose is the one seen before
the tare (kept for ``DOSE_MEMORY``), else the recipe's reference dose
(``dose_known`` false, like the manual start). A tare (the weight drops from
a known dose to about 0 g) keeps the dose; a weight that goes clearly below 0
(dripper lifted), a plateau out of range or a long wait forgets it. Without
a dose seen before, the zero plateau starts a run only while "Prepare brew"
is on (``set_prepared``, decision D120): a tared cup that is only being
filled must not start one. Then a stable weight that falls to about 0 g at
once (a tare) is the start point immediately.

Start (decision D58). A *pour* is a rise that goes on: the weight leaves the
plateau by more than ``ONSET_BAND``, is ``START_RISE`` above it after at
least ``START_SUSTAIN`` s and is still rising then. A jump after which the
weight stands again (``STAND_SECONDS``) is no pour but more coffee: the dose
grows. The wait only delays the *recognition* (a kettle bumped against the
scale never holds): the clock ``t0`` is the moment the weight first left the
plateau and the frames since are part of the run. Water poured = weight -
plateau (the coffee stays on the scale). A sudden drop of ``TARE_DROP`` g in
one frame (the scale was tared) is not water: the weight is carried on.

Targets. The intermediate targets of the recipe scale with
``dose / reference dose``; the final target is always ``dose x ratio``. A
pour change goes by time (the next pour's ``start``), never by weight; a
pour poured over keeps its target, only the deviation shows.

End. ``finish`` (the card's "Done", the Brew switch off, the scale timer
stopped, the link lost for ``PARK_SECONDS``, ``MAX_RUN``). Nothing ends it
by weight.

Countdown (1.1.0b3, decisions 0063 and D201). Starting the scale's timer
before the first pour gives ``COUNTDOWN_SECONDS`` s to get ready: ``state()``
carries ``countdown`` / ``countdown_left`` / ``countdown_total`` while it
counts. The brew time begins when it ends, with or without water: the run
starts (``running``, ``t0`` = the end of the countdown) and the first pour is
due at 0:00; a pour that comes later is behind (its ``actual_start`` says
how much). A pour that began before the end (the weight left the plateau)
ends the countdown at once: ``t0`` is the moment it began (D58) and the
frames since are part of the run, so there is no second start and nothing is
lost. From the timer start on every gain is water (D230): the dose is the one
known before the timer start, no stand is measured as a dose. In the
countdown only a rise that holds starts the run: the weight stays
``START_RISE`` above the level for ``COUNTDOWN_HOLD`` s (``t0`` is where it
began, so nothing is lost). A rise that goes back (the knock of the timer
key, a tap) is no gain: neither a start nor water. The level of the
countdown is the plateau, else the weight that stands after the timer start
(``COUNTDOWN_SETTLE``). A timer found running at setup is no start
(``initial``, D241). Stopping or resetting the timer in the countdown ends
it, like a stop before the first pour (D11). A run with less than
``MIN_WATER`` of water is not stored; it ends with the timer's stop or after
``NO_WATER_TIMEOUT``, without a notice. Without a timer start there is no
countdown and ``t0`` is the first pour as ever.

There is no verdict on the pace: the flow bands of a pour only shape the
target ramp a client draws (``flow_min`` / ``flow_max`` of each step).
"""

from __future__ import annotations

from collections import deque
import copy
import math
from typing import Any

PHASE_IDLE = "idle"
PHASE_READY = "ready"
PHASE_DOSE = "dose"
PHASE_RUNNING = "running"
PHASE_DONE = "done"

END_TIMER = "timer"  # the scale's timer was stopped
END_FINISH = "finish"  # "Done" (card / command)
END_SWITCH = "switch"  # the Brew switch went off
END_LOST = "lost"  # the scale link was gone for PARK_SECONDS
END_TIMEOUT = "timeout"  # MAX_RUN

DISCARD_SHORT = "too_short"
DISCARD_LOW = "low_yield"

WINDOW_UNDER = "under"
WINDOW_WITHIN = "within"
WINDOW_OVER = "over"

# Dose plateau: within DOSE_FACTOR_MIN..MAX times the reference dose, stable
# within PLATEAU_RANGE g for PLATEAU_SECONDS (a plateau out of that range is
# no dose; decision D10).
DOSE_FACTOR_MIN = 0.5
DOSE_FACTOR_MAX = 2.0
PLATEAU_RANGE = 0.5  # g, max - min of the frames of a plateau
PLATEAU_SECONDS = 2.0
# Start: leave the plateau by ONSET_BAND (the clock starts there); a pour is
# a rise that goes on (decision D58): START_RISE above the plateau after
# START_SUSTAIN s and still rising (RISING_MIN g within RISING_WINDOW s). A
# portion of coffee tipped into the filter takes up to ~2 s and then stands
# (STAND_SECONDS within PLATEAU_RANGE): that is more dose, no start. A bloom
# lasts well beyond START_SUSTAIN; the clock is back-dated, so waiting costs
# no accuracy.
ONSET_BAND = 0.5  # g
START_RISE = 3.0  # g
START_SUSTAIN = 2.5  # s
RISING_WINDOW = 0.5  # s
RISING_MIN = 0.4  # g within RISING_WINDOW (0.8 g/s)
STAND_SECONDS = 0.8  # s the weight stands after a jump
RISE_MAX = 30.0  # s, a rise that never becomes a pour or a stand starts again
# Start from a zero plateau (decision D57): stable within ZERO_BAND of 0 g.
ZERO_BAND = 1.0  # g
DOSE_MEMORY = 300.0  # s, a dose seen before a tare is remembered this long
# "Prepare brew" on (decision D120): a stable weight that falls to about 0 g
# within TARE_WINDOW s of being steady is a tare - the start point at once.
TARE_WINDOW = 1.0  # s
DOSE_LOST_DROP = 3.0  # g below the plateau: it was taken away
TARE_DROP = 5.0  # g in one frame: the scale was tared (or lifted)
TARE_CONFIRM = 1.0  # s a drop must last before it counts (a frame that springs
# back at once is a glitch of the reading, neither a tare nor water)
TARE_LAND = 0.25  # a tare lands below this share of the weight it fell from
# (or within ZERO_BAND): the scale zeroes, a few g of water may come in first
RESET_DROP = 5.0  # g below the final weight: the result is cleared

FLOW_ACTIVE = 0.5  # g/s: water is being poured
FLOW_WINDOW = 1.0  # s, the flow shown is the mean of this much
DERIVED_WINDOW = 1.5  # s, the flow derived from the weight
POUR_END_QUIET = 1.0  # s without flow in the last pour: the pouring has ended
POUR_END_TOLERANCE = 3.0  # g under the final target that still counts (D123)
ACTUAL_START_RISE = 1.0  # g above the level at the pour's start

# Seconds between the scale timer's start and the first pour that the card
# shows as a countdown (a constant: no option, decision 0063).
COUNTDOWN_SECONDS = 5.0
# In the countdown a rise starts the run only if it holds: the weight stays
# START_RISE above the level for COUNTDOWN_HOLD s. A rise that goes back (the
# knock of the scale's timer key, a tap) is no gain at all: nothing starts.
COUNTDOWN_HOLD = 1.0
# The level of the countdown is the weight that has stood this long (within
# PLATEAU_RANGE) since the timer start, when no plateau is known.
COUNTDOWN_SETTLE = 0.5
# A run that began with the end of the countdown and has less than MIN_WATER
# of water ends by itself after this long (a backstop for a timer nobody
# stopped, whatever was tapped on the scale).
NO_WATER_TIMEOUT = 300.0
# A timer seen running is remembered across a reload this long (a stale
# memory must not swallow the countdown of a later start).
TIMER_MEMORY = 60.0

GAP_SECONDS = 3.0  # no frame for this long: no signal
PARK_SECONDS = 60.0  # link lost this long: the run ends (nothing is lost)
MAX_RUN = 3600.0  # s, a forgotten run ends
MIN_DURATION = 5.0  # s, a shorter run is not stored
MIN_WATER = 5.0  # g, less water is not stored

PROFILE_STEP = 0.5  # s per stored point
PROFILE_MAX_POINTS = 400
PROFILE_RUN_POINTS = 2 * PROFILE_MAX_POINTS  # kept while running (then thinned)


def _r1(value: float) -> float:
    return round(float(value), 1) + 0.0


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def scaled_pours(config: dict[str, Any], dose: float | None) -> list[dict[str, Any]]:
    """The recipe's pours for ``dose`` (None: the reference dose): each
    ``n`` (from 1), ``start`` (s), ``target`` (g, cumulative; the last
    pour's is ``dose x ratio``), ``flow_min`` / ``flow_max`` (g/s or None)
    and ``last``."""
    reference = float(config["dose"])
    used = reference if dose is None else float(dose)
    scale = used / reference
    pours = config["pours"]
    out = []
    for n, pour in enumerate(pours, start=1):
        last = n == len(pours)
        if last:
            target = used * float(config["ratio"])
        elif pour.get("share") is not None:
            # A pour-over profile (1.1.0b2): the share of the final water.
            target = float(pour["share"]) * used * float(config["ratio"])
        else:
            target = pour["target"] * scale
        out.append(
            {
                "n": n,
                "start": float(pour["start"]),
                "target": _r1(target),
                "flow_min": pour.get("flow_min"),
                "flow_max": pour.get("flow_max"),
                "last": last,
            }
        )
    return out


def window_state(duration: float, config: dict[str, Any]) -> str:
    """The total time against the recipe's target window."""
    if duration < config["time_min"]:
        return WINDOW_UNDER
    if duration > config["time_max"]:
        return WINDOW_OVER
    return WINDOW_WITHIN


class _Run:
    """The running (or just ended) pour."""

    def __init__(self, config: dict[str, Any], t0: float, baseline: float,
                 dose: float, dose_known: bool, waiting: bool = False) -> None:
        self.config = copy.deepcopy(config)
        self.t0 = t0
        self.baseline = baseline
        self.dose = dose
        self.dose_known = dose_known
        self.offset = 0.0
        self.water = 0.0
        self.last_raw: float | None = None
        self.last_t = t0
        self.idx = 0
        self.plan = scaled_pours(self.config, dose)
        self.records = [self._record(p) for p in self.plan]
        self.records[0]["water_at_start"] = 0.0
        # A run that began with the countdown has no water yet: the first
        # pour's start is measured when water comes (it may be late).
        self.records[0]["actual_start"] = None if waiting else 0.0
        self.flows: deque[tuple[float, float]] = deque()
        self.weights: deque[tuple[float, float]] = deque()
        self.flow: float | None = None
        self.profile: list[list[float]] = []
        self.profile_step = PROFILE_STEP
        self.lost_since: float | None = None
        self.seen = t0  # the last frame, the link coming back or the restore
        self.tares = 0
        self.flow_t: float | None = None  # the last time water was flowing
        # A frame that fell by TARE_DROP waits here (``t``, ``level`` it fell
        # from, the ``frames`` since) until it is a tare or springs back.
        self.pending: dict[str, Any] | None = None

    def add_point(self, point: list[float]) -> None:
        """Keep the newest point of each ``profile_step`` s; past
        ``PROFILE_RUN_POINTS`` every other point goes and the step doubles
        (a forgotten run does not grow without bound)."""
        key = int(point[0] / self.profile_step)
        if self.profile and int(self.profile[-1][0] / self.profile_step) == key:
            self.profile[-1] = point
        else:
            self.profile.append(point)
        if len(self.profile) > PROFILE_RUN_POINTS:
            self.profile = self.profile[::2] + (
                [self.profile[-1]] if (len(self.profile) - 1) % 2 else []
            )
            self.profile_step *= 2

    @staticmethod
    def _record(plan: dict[str, Any]) -> dict[str, Any]:
        return {
            "start": plan["start"],
            "target": plan["target"],
            "actual_start": None,
            "end_weight": None,
            "flow_sum": 0.0,
            "flow_n": 0,
            "water_at_start": None,
        }


class PourSession:
    """One station's pour-over flow. ``configure`` it with the chosen
    recipe, feed frames and timer events, read ``state``."""

    def __init__(self) -> None:
        """Initialize (idle)."""
        self.config: dict[str, Any] | None = None
        self.phase = PHASE_IDLE
        self.connected: bool | None = None
        self._frames: deque[tuple[float, float]] = deque()
        self._base: float | None = None  # the plateau the water is counted from
        self._zero = False  # the plateau is the zero one (no dose measured)
        self._dose: float | None = None  # measured, or remembered across a tare
        self._mem: float | None = None
        self._mem_t = 0.0
        self._hint: str | None = None
        self._raw: float | None = None
        self._last_frame: float | None = None
        self._onset: float | None = None
        self._hold_since: float | None = None
        self._rise: list[tuple[float, float, float | None]] = []
        self._run: _Run | None = None
        self._pending: dict[str, Any] | None = None
        self._has_pending = False
        self._timer_on = False
        # When the scale timer was started before the first pour (the
        # countdown counts from there); None: no countdown.
        self._countdown: float | None = None
        # The level of the countdown while no plateau is known: the frames
        # since the timer start (the first is the weight held at the start),
        # their level and whether it has stood (``COUNTDOWN_SETTLE``).
        self._cd_frames: deque[tuple[float, float]] = deque(maxlen=400)
        self._cd_base: float | None = None
        self._cd_settled = False
        self._final_raw: float | None = None
        self._result: dict[str, Any] | None = None
        self._ended: dict[str, Any] | None = None
        self._notice: str | None = None
        self._manual = False
        self._by_timer = False
        self._done_config: dict[str, Any] | None = None
        # "Prepare brew" (decision D120): the station sets it. Without it a
        # start from the zero plateau needs a dose seen before.
        self._prepared = False
        # The newest stable weight above the dose-less zero band and when
        # the weight was last near it (a tare drops from there).
        self._still: tuple[float, float] | None = None
        # False for a source that only writes when the weight changes (the
        # basic mode's entity): no frame for PARK_SECONDS is no lost link
        # there, the station reports the entity's availability instead.
        self.frames_expected = True

    # ----------------------------------------------------------- properties

    @property
    def engaged(self) -> bool:
        """A pour-over recipe is chosen, or a run is going on / shown: the
        station feeds this session instead of the espresso brew logic."""
        return self.phase != PHASE_IDLE

    @property
    def weight(self) -> float | None:
        """The newest weight frame (g), None before any."""
        return self._raw

    @property
    def running(self) -> bool:
        """A run is going on (the Brew switch shows it)."""
        return self.phase == PHASE_RUNNING

    @property
    def link_lost(self) -> bool:
        """The running pour has no link to the scale (``connection``)."""
        run = self._run
        return run is not None and run.lost_since is not None

    def set_prepared(self, prepared: bool) -> None:
        """"Prepare brew" is on / off (decision D120). On: a start from the
        zero plateau needs no dose seen before, and a tare from a stable
        weight is the start point at once. Off: that start needs a dose
        (measured in the filter, or seen before a tare)."""
        prepared = bool(prepared)
        if prepared == self._prepared:
            return
        self._prepared = prepared
        self._still = None
        self._cancel_rise()  # a start counts from after the switch

    def _may_start(self) -> bool:
        """The plateau the water counts from can start a run (D120): a
        dose is known, the plateau is no zero one, or "Prepare brew" is on.
        Never without a dose to guide by (``dose_missing``, D300)."""
        if self.dose_missing:
            return False
        return not self._zero or self._dose is not None or self._prepared

    def _dose_given(self) -> bool:
        """A dose is known for a bloom without the timer (D301, D306): one
        weighed or remembered, or the dose number (``dose_source`` "setting" /
        "recipe") on a plateau a run may start from."""
        if self._dose is not None:
            return True
        return (
            self.config is not None
            and self.config.get("dose_source") in ("setting", "recipe")
            and self._may_start()
        )

    @property
    def dose_missing(self) -> bool:
        """No dose to guide by (ADR 0064, 4): none weighed or remembered
        (``_dose``) and none set (the config's reference dose is only the
        middle of the dose range, ``dose_source`` "range"). A config that
        does not say where its dose comes from (None) has one. No plan, no
        countdown, no run then (D300)."""
        return (
            self.config is not None
            and self.config.get("dose_source") == "range"
            and self._dose is None
            and self.phase != PHASE_RUNNING
        )

    @property
    def by_timer(self) -> bool:
        """The running pour began with the end of the timer's countdown."""
        return self._run is not None and self._by_timer

    @property
    def manual(self) -> bool:
        """The running pour was started by hand (the Brew switch)."""
        return self._run is not None and self._manual

    # ------------------------------------------------------------ configure

    def configure(self, config: dict[str, Any] | None) -> None:
        """The chosen pour-over recipe as it runs (``name``, ``dose``,
        ``ratio``, ``temperature``, ``time_min``, ``time_max``, ``pours``),
        None when none is chosen. A running pour keeps the recipe it began
        with; the new one applies once it ended."""
        if self.phase == PHASE_RUNNING:
            self._pending, self._has_pending = config, True
            run = self._run
            if (
                config is None
                and run is not None
                and all(r["actual_start"] is None for r in run.records)
            ):
                # D240: a run that waits for its first water and whose recipe
                # is unchosen has no point (nothing is stored): it ends
                # quietly. Another pour-over profile is taken over at its end.
                self._finish(max(run.last_t, run.t0), END_FINISH)
            return
        self._has_pending = False
        self._pending = None
        if config == self.config and self.phase != PHASE_IDLE or (
            config is None and self.phase == PHASE_IDLE
        ):
            return
        if self.phase == PHASE_DONE:
            self._result = None
            self._done_config = None
            self._final_raw = None
        self.config = copy.deepcopy(config) if config is not None else None
        if config is None:
            self._clear_detection()
            self._countdown = None
            self.phase = PHASE_IDLE
            return
        if self.phase in (PHASE_IDLE, PHASE_DONE):
            self._clear_detection()
            self.phase = PHASE_READY
        else:
            self._revalidate()

    def _in_range(self, level: float) -> bool:
        reference = float(self.config["dose"])
        return DOSE_FACTOR_MIN * reference <= level <= DOSE_FACTOR_MAX * reference

    def _revalidate(self) -> None:
        """Another recipe is chosen: the dose or remembered dose must fit
        its range."""
        if self._mem is not None and not self._in_range(self._mem):
            self._mem = None
        if self._zero:
            self._dose = self._mem
        elif self._base is not None and not self._in_range(self._base):
            self._forget_base()
        self.phase = PHASE_DOSE if self._dose is not None else PHASE_READY

    def _forget_base(self) -> None:
        self._base = None
        self._dose = None
        self._zero = False

    def _forget_all(self) -> None:
        self._forget_base()
        self._mem = None
        self._still = None

    def _clear_detection(self) -> None:
        self._frames.clear()
        self._forget_all()
        self._hint = None
        self._cancel_rise()
        self._notice = None

    def _cancel_rise(self) -> None:
        self._onset = None
        self._hold_since = None
        self._rise = []

    def reset(self) -> None:
        """Back to waiting for a dose (a shown result is cleared)."""
        if self.phase == PHASE_RUNNING:
            return
        self._result = None
        self._done_config = None
        self._final_raw = None
        self._clear_detection()
        self.phase = PHASE_READY if self.config is not None else PHASE_IDLE

    # ------------------------------------------------------------- frames

    def feed(self, t: float, weight: float | None, flow: float | None = None) -> None:
        """One frame. A weight that is no number (unavailable, unknown) is
        no frame: it is not a 0."""
        weight = _finite(weight)
        if weight is None or self.phase == PHASE_IDLE:
            return
        flow = _finite(flow)
        self._last_frame = t
        self._raw = weight
        self._expire_countdown(t)
        if self.phase == PHASE_RUNNING:
            self._run_frame(t, weight, flow)
            return
        if self.phase == PHASE_DONE:
            if self._final_raw is not None and weight <= self._final_raw - RESET_DROP:
                self.reset()
            else:
                return
        self._detect(t, weight, flow)

    def _trailing(self) -> tuple[float, float]:
        """Mean weight and span (s) of the newest frames that stay within
        ``PLATEAU_RANGE``."""
        frames = self._frames
        low = high = frames[-1][1]
        total, count, oldest = 0.0, 0, frames[-1][0]
        for t, w in reversed(frames):
            low, high = min(low, w), max(high, w)
            if high - low > PLATEAU_RANGE:
                break
            total += w
            count += 1
            oldest = t
        return total / count, frames[-1][0] - oldest

    def _detect(self, t: float, w: float, flow: float | None) -> None:
        frames = self._frames
        if frames and t - frames[-1][0] > GAP_SECONDS:
            frames.clear()  # a gap: the plateau starts again
        frames.append((t, w))
        while frames and t - frames[0][0] > 4 * PLATEAU_SECONDS:
            frames.popleft()
        if self._mem is not None and t - self._mem_t > DOSE_MEMORY:
            self._mem = None  # nobody poured for long: it is forgotten
            if self._zero:
                self._dose = None
                self.phase = PHASE_READY
        level, span = self._trailing()
        # D230: from the timer start every gain is water. In the countdown a
        # rise is no dose (no plateau measured, no stand): it starts the run
        # only if it holds (``_held_start``).
        base = self._base
        if self._countdown is not None:
            self._cd_track(t, w)
            if base is None:
                base = self._cd_base
        counting = self._countdown is not None and base is not None
        if span >= PLATEAU_SECONDS and not (
            counting and level - base > ONSET_BAND
        ):
            self._plateau(level, t)
        still = self._still
        if still is not None and abs(w - still[0]) <= PLATEAU_RANGE:
            self._still = (still[0], t)
        base = self._cd_level() if self._countdown is not None else self._base
        counting = self._countdown is not None and base is not None
        if base is None:
            self._cancel_rise()
            self._tared_from_still(w, t)
            return
        if self._base is not None and w < base - DOSE_LOST_DROP:
            self._dropped(w, t)
            return
        over = w - base
        if over <= ONSET_BAND:
            self._cancel_rise()
            return
        if self._onset is None or t - self._onset > RISE_MAX:
            self._onset = t
            self._rise = []
        self._rise.append((t, w, flow))
        if counting:
            return  # a rise that holds starts the run (``_expire_countdown``)
        known = self._dose_given()
        if known and self._held_start(t):
            return  # D301: a bloom without the timer, the dose is known
        if (
            span >= STAND_SECONDS
            and level - base > ONSET_BAND
            # With a dose known a jump that stands is the first pour (D301):
            # only a small gain (a few beans more) is still more coffee.
            and not (known and level - base >= START_RISE)
        ):
            # A jump and the weight stands: more coffee, not a pour.
            self._cancel_rise()
            if self._in_range(level):
                self._measured(level, t)
            return
        if (
            over < START_RISE
            or t - self._onset < START_SUSTAIN
            or not self._still_rising(t)
            or not self._may_start()
        ):
            return
        rise, onset = self._rise, self._onset
        measured = self._dose is not None
        dose = self._dose if measured else float(self.config["dose"])
        self._begin(onset, base, float(dose), measured, manual=False)
        for ft, fw, ff in rise:
            self._run_frame(ft, fw, ff)

    def _cd_level(self) -> float | None:
        """The weight the countdown counts from: the plateau, else the level
        measured since the timer start."""
        return self._base if self._base is not None else self._cd_base

    def _cd_track(self, t: float, w: float) -> None:
        """A frame in the countdown: the level since the timer start."""
        self._cd_frames.append((t, w))
        self._cd_settle(t)

    def _cd_settle(self, t: float) -> None:
        """Until the weight has stood for ``COUNTDOWN_SETTLE`` s the level is
        the lowest seen since the timer start (a knock on the scale may
        throw the first readings up, a pour only raises it); then the level
        is the weight that stood. The last frame holds until ``t`` (a source
        that only writes on a change sends nothing while the weight stands)."""
        frames = self._cd_frames
        if not frames:
            return
        w = frames[-1][1]
        if self._cd_settled:
            if self._cd_base is not None and w < self._cd_base - DOSE_LOST_DROP:
                frames.clear()
                frames.append((t, w))
                self._cd_settled = False
                self._cd_base = w
            return
        low = high = w
        values, oldest = [], frames[-1][0]
        for ft, fw in reversed(frames):
            low, high = min(low, fw), max(high, fw)
            if high - low > PLATEAU_RANGE:
                break
            values.append(fw)
            oldest = ft
        if t - oldest >= COUNTDOWN_SETTLE:
            self._cd_base = round(sum(values) / len(values), 2)
            self._cd_settled = True
        else:
            self._cd_base = w if self._cd_base is None else min(self._cd_base, w)

    def _held_start(self, t: float) -> bool:
        """A rise that holds (``START_RISE`` above the level for
        ``COUNTDOWN_HOLD`` s) is the first pour: the run starts, ``t0`` is
        where the rise began (D58, not before the timer start) and the frames
        since are part of it. In the countdown (D230) and, with a dose known,
        without the timer (D301, a bloom). A rise that goes back is nothing
        (D250)."""
        if self._countdown is None and not self._dose_given():
            return False
        base = self._cd_level() if self._countdown is not None else self._base
        raw, onset = _finite(self._raw), self._onset
        if base is not None and onset is not None and raw is not None and self._rise:
            onset = self._rise_onset(t, raw, base, onset)
        if (
            self.config is None
            or base is None
            or raw is None
            or onset is None
            or not self._rise
            or raw - base < START_RISE
            or t - onset < COUNTDOWN_HOLD
        ):
            return False
        rise = [f for f in self._rise if f[0] >= onset - 1e-9]
        known = self._dose is not None
        dose = float(self._dose if known else self.config["dose"])
        t0 = onset if self._countdown is None else max(onset, self._countdown)
        self._begin(t0, base, dose, known, manual=False)
        for ft, fw, ff in rise:
            self._run_frame(ft, fw, ff)
        return True

    def _rise_onset(self, t: float, raw: float, base: float, onset: float) -> float:
        """Where the rise that starts the run began (D260). A small offset that
        stands for ``COUNTDOWN_SETTLE`` s (under ``START_RISE`` over the level:
        a hand resting on the scale, the dripper settling) is not the start of
        the pour that follows: the rise begins at the first frame that leaves
        the last such stand. The offset stays in the water (the baseline is
        the level, D230); only the clock is not back-dated to it. Frames
        hold until the next one (or ``t``), as a source that writes on change."""
        pts = [(ft, fw) for ft, fw, _ in self._rise]
        if pts[-1][0] < t:
            pts.append((t, raw))
        i = 0
        while i < len(pts) - 1:
            m = i
            while m + 1 < len(pts) - 1 and abs(pts[m + 1][1] - pts[i][1]) <= PLATEAU_RANGE:
                m += 1
            if (
                pts[m + 1][0] - pts[i][0] >= COUNTDOWN_SETTLE
                and pts[i][1] - base < START_RISE
            ):
                onset = max(onset, pts[m + 1][0])
            i = m + 1
        return onset

    def _still_rising(self, t: float) -> bool:
        """The weight gained ``RISING_MIN`` within the last
        ``RISING_WINDOW`` s (the rise goes on)."""
        rise = self._rise
        then = next((w for ft, w, _ in reversed(rise) if t - ft >= RISING_WINDOW), None)
        return then is not None and rise[-1][1] - then >= RISING_MIN

    def _measured(self, level: float, t: float) -> None:
        """A dose weighed in the filter: the plateau the water counts from."""
        level = round(level, 2)
        self._base = self._dose = self._mem = level
        self._mem_t = t
        self._zero = False
        self._hint = None
        self.phase = PHASE_DOSE

    def _plateau(self, level: float, t: float) -> None:
        """A stable weight: a dose, the zero plateau, or neither."""
        if self._in_range(level):
            self._measured(level, t)
        elif abs(level) <= ZERO_BAND:
            self._base = round(level, 2)
            self._zero = True
            self._dose = self._mem
            self._hint = None
            self.phase = PHASE_DOSE if self._dose is not None else PHASE_READY
        else:
            self._forget_all()
            self._hint = "out_of_range" if level >= 1.0 else None
            self.phase = PHASE_READY
            if level > ZERO_BAND + DOSE_LOST_DROP:
                self._still = (level, t)

    def _tared_from_still(self, w: float, t: float) -> None:
        """"Prepare brew" is on and a stable weight that is no dose (the
        dripper untared) fell to about 0 g at once: the scale was tared,
        this is the start point - no zero plateau to wait for (D120)."""
        still = self._still
        if (
            not self._prepared
            or still is None
            or abs(w) > ZERO_BAND
            or still[0] - w <= DOSE_LOST_DROP
            or t - still[1] > TARE_WINDOW
        ):
            return
        self._still = None
        self._base = round(w, 2)
        self._zero = True
        self._dose = self._mem
        self._hint = None
        self.phase = PHASE_DOSE if self._dose is not None else PHASE_READY

    def _dropped(self, w: float, t: float) -> None:
        """The weight fell below the plateau. Down to about 0 g from a known
        dose it was a tare: the dose stays remembered and the start goes on
        from 0. Below 0 the dripper (and the coffee) was lifted: everything
        is forgotten. Anywhere between, the plateau is gone (the dose
        stays remembered for a tare that follows)."""
        self._cancel_rise()
        if abs(w) <= ZERO_BAND:
            self._base = round(w, 2)
            self._zero = True
            self._dose = self._mem
            self._mem_t = t
            self.phase = PHASE_DOSE if self._dose is not None else PHASE_READY
        elif w < -ZERO_BAND:
            self._forget_all()
            self.phase = PHASE_READY
        else:
            self._forget_base()
            self.phase = PHASE_READY

    def _begin(self, t0: float, baseline: float, dose: float, known: bool,
               manual: bool, waiting: bool = False, by_timer: bool = False) -> None:
        assert self.config is not None
        self._run = _Run(self.config, t0, baseline, dose, known, waiting)
        self._countdown = None  # the first pour (or the switch) ends it
        self._cd_frames.clear()
        self._cd_base = None
        self._cd_settled = False
        self._manual = manual
        self._by_timer = by_timer
        self.phase = PHASE_RUNNING
        self._result = None
        self._final_raw = None
        self._notice = None
        self._forget_all()
        self._cancel_rise()
        self._frames.clear()

    def start_manual(self, t: float, weight: float | None) -> bool:
        """The Brew switch: the clock starts now. With a dose known the
        water is counted from it, else from the weight now and the dose is
        the recipe's reference dose (``dose_known`` false). False when a
        run is going on or no pour-over recipe is chosen."""
        if (
            self.phase in (PHASE_IDLE, PHASE_RUNNING)
            or self.config is None
            or self.dose_missing
        ):
            return False
        weight = _finite(weight)
        if weight is None:
            weight = self._raw if self._raw is not None else 0.0
        if self.phase == PHASE_DONE:
            self.reset()
        known = self._dose is not None
        reference = float(self.config["dose"])
        dose = self._dose if known else reference
        baseline = self._base if known and self._base is not None else weight
        self._begin(t, float(baseline), float(dose), known, manual=True)
        assert self._run is not None
        self._run.last_raw = weight
        return True

    # ------------------------------------------------------------- running

    def _run_frame(self, t: float, w: float, flow: float | None) -> None:
        run = self._run
        assert run is not None
        pending = run.pending
        if pending is not None:
            if w >= pending["level"] - TARE_DROP:
                run.pending = None  # back at once: a glitch, not a tare
            else:
                pending["frames"].append((t, w, flow))
                run.last_t = max(run.last_t, t)
                run.lost_since = None
                run.seen = t
                if t - pending["t"] >= TARE_CONFIRM:
                    self._settle(run)
                return
        elif run.last_raw is not None and run.last_raw - w >= TARE_DROP:
            # Perhaps a tare, perhaps a glitch of one reading: it is neither
            # counted nor shown until it lasts (``_settle``, ``tick``).
            run.pending = {"t": t, "level": run.last_raw, "frames": [(t, w, flow)]}
            run.last_t = max(run.last_t, t)
            run.lost_since = None
            run.seen = t
            return
        self._frame(run, t, w, flow)

    def _settle(self, run: _Run) -> None:
        """The drop lasted: the scale was tared (or the weight taken away).
        Not water either way - the water goes on from the new level."""
        pending, run.pending = run.pending, None
        if pending is None:
            return
        (t, w, flow), rest = pending["frames"][0], pending["frames"][1:]
        level = pending["level"]
        run.offset += level - w
        if w <= max(ZERO_BAND, TARE_LAND * level):
            run.tares += 1
        self._frame(run, t, w, flow)
        for frame in rest:
            self._run_frame(*frame)

    def _frame(self, run: _Run, t: float, w: float, flow: float | None) -> None:
        run.last_raw = w
        run.water = w - run.baseline + run.offset
        run.last_t = max(run.last_t, t)
        run.lost_since = None
        run.seen = t
        elapsed = max(0.0, t - run.t0)
        self._advance(t)
        record = run.records[run.idx]
        # Flow: the scale's, else derived from the weight.
        run.weights.append((t, run.water))
        while run.weights and t - run.weights[0][0] > DERIVED_WINDOW:
            run.weights.popleft()
        if flow is None:
            flow = self._derived_flow(run)
        if flow is not None:
            run.flows.append((t, flow))
        while run.flows and t - run.flows[0][0] > FLOW_WINDOW:
            run.flows.popleft()
        values = [f for _, f in run.flows]
        run.flow = sum(values) / len(values) if values else None
        if flow is not None and flow >= FLOW_ACTIVE:
            run.flow_t = t
            record["flow_sum"] += flow
            record["flow_n"] += 1
        if (
            record["actual_start"] is None
            and record["water_at_start"] is not None
            and run.water >= record["water_at_start"] + ACTUAL_START_RISE
        ):
            record["actual_start"] = _r1(elapsed)
        run.add_point([round(elapsed, 2), round(run.water, 1),
                       round(run.flow or 0.0, 1)])

    @staticmethod
    def _derived_flow(run: _Run) -> float | None:
        weights = run.weights
        if len(weights) < 2:
            return None
        (t1, w1), (t2, w2) = weights[0], weights[-1]
        if t2 - t1 < DERIVED_WINDOW / 2:
            return None
        return (w2 - w1) / (t2 - t1)

    def _advance(self, t: float) -> None:
        """Pour changes by time: the weight so far closes the pour before."""
        run = self._run
        assert run is not None
        elapsed = t - run.t0
        while run.idx + 1 < len(run.plan) and elapsed >= run.plan[run.idx + 1]["start"]:
            run.records[run.idx]["end_weight"] = _r1(run.water)
            run.idx += 1
            run.records[run.idx]["water_at_start"] = run.water

    def tick(self, t: float) -> None:
        """Time passes (the pour changes, the link-lost and forgotten-run
        backstops, the end of the countdown)."""
        self._expire_countdown(t)
        if self._countdown is None and self.phase in (PHASE_READY, PHASE_DOSE):
            self._held_start(t)  # a bloom that stands: judged on the held frame
        if self.phase != PHASE_RUNNING:
            return
        run = self._run
        assert run is not None
        if (
            run.water < MIN_WATER
            and t - run.t0 >= NO_WATER_TIMEOUT
        ):
            self._finish(t, END_TIMEOUT)  # nobody poured, nobody stopped the timer
            return
        if run.lost_since is not None and t - run.lost_since >= PARK_SECONDS:
            self._finish(run.last_t, END_LOST)
            return
        if t - run.t0 >= MAX_RUN:
            self._finish(t, END_TIMEOUT)
            return
        if run.pending is not None and t - run.pending["t"] >= TARE_CONFIRM:
            self._settle(run)
        if (
            self.frames_expected
            and run.lost_since is None
            and t - run.seen >= PARK_SECONDS
        ):
            # The link says it is there but no frame came (a hung
            # connection, a silent entity): the same as a lost link.
            self._finish(run.last_t, END_LOST)
            return
        self._advance(t)

    def connection(self, t: float, connected: bool) -> None:
        """The scale (dis)connected. A running pour goes on by the clock
        (the hand pours on); the weight is unknown meanwhile."""
        self.connected = connected
        run = self._run
        if self.phase != PHASE_RUNNING or run is None:
            return
        if connected:
            run.lost_since = None
            run.seen = t  # the wait for a frame starts now
        else:
            run.lost_since = t
            run.pending = None
            run.flows.clear()
            run.weights.clear()
            run.flow = None

    def timer(self, t: float, running: bool, reset: bool = False,
              initial: bool = False) -> None:
        """The scale's timer started / stopped. Stopping it ends a pour
        (only a timer that was running). Starting it before the first pour
        begins the countdown; stopping or resetting it ends the countdown.
        ``initial``: the state found at setup (a timer already running is no
        start: no countdown, D241)."""
        was_on, self._timer_on = self._timer_on, running
        if self.phase == PHASE_RUNNING and was_on and not running:
            self._finish(t, END_TIMER)
        elif self.phase == PHASE_DONE and reset:
            self.reset()
        if not running:
            self._countdown = None
        elif (
            not was_on
            and not initial
            and self.phase in (PHASE_READY, PHASE_DOSE)
            and not self.dose_missing  # D300: no dose, no guidance, no countdown
        ):
            self._countdown = t
            # The weight before the start may be thrown by the key press
            # itself: no rise counts from before it, and the level is the
            # one that stands afterwards (``_cd_settle``).
            self._cancel_rise()
            self._cd_frames.clear()
            self._cd_settled = False
            self._cd_base = None
            raw = _finite(self._raw)
            if raw is not None:
                self._cd_frames.append((t, raw))
                self._cd_base = raw

    def _expire_countdown(self, t: float) -> None:
        """Countdown housekeeping. A rise that holds starts the run (t0 = its
        start). When the countdown is over the brew time begins (D201): ``t0``
        is its end and the run waits for its water; a rise that has not shown
        yet whether it holds (a spike that may go back) is waited for first,
        so it is judged like any other (a gain that goes back is no water)."""
        start = self._countdown
        if start is None or self.config is None:
            return
        if self.phase not in (PHASE_READY, PHASE_DOSE) or self.dose_missing:
            self._countdown = None
            return
        self._cd_settle(t)
        if self._held_start(t):
            return
        if t - start < COUNTDOWN_SECONDS:
            return
        base, weight = self._cd_level(), _finite(self._raw)
        if (
            base is not None
            and weight is not None
            and weight - base > ONSET_BAND
            and (
                t - start - COUNTDOWN_SECONDS < COUNTDOWN_HOLD
                if self._onset is None
                else t - self._onset < COUNTDOWN_HOLD
            )
        ):
            # Off the level for less than COUNTDOWN_HOLD s (an excursion whose
            # first frame is this one has no onset yet: ``_detect`` sets it
            # right after): not yet. Without an onset the wait is bounded by
            # COUNTDOWN_HOLD after the end (D302): a source that writes only
            # on a change sends no frame to set one, the held value counts.
            return
        known = self._dose is not None
        dose = float(self._dose if known else self.config["dose"])
        if weight is None:
            weight = 0.0
        self._begin(start + COUNTDOWN_SECONDS, base if base is not None else weight,
                    dose, known, manual=False, waiting=True, by_timer=True)
        run = self._run
        assert run is not None
        run.last_raw = weight
        run.water = weight - run.baseline

    def _countdown_left(self, t: float) -> float | None:
        """Seconds of the countdown left (None: none counts)."""
        if self._countdown is None or self.phase not in (PHASE_READY, PHASE_DOSE):
            return None
        # Never None while the countdown is kept: past its end (the excursion
        # of ``_expire_countdown`` is still being judged) it stands at 0, so the
        # card does not jump to the ready table for the moment before the run.
        return max(0.0, COUNTDOWN_SECONDS - (t - self._countdown))

    def finish(self, t: float, reason: str = END_FINISH) -> bool:
        """End the running pour now. False when none runs."""
        if self.phase != PHASE_RUNNING:
            return False
        self._finish(t, reason)
        return True

    def _finish(self, t: float, reason: str) -> None:
        run = self._run
        assert run is not None
        if run.pending is not None:
            if t - run.pending["t"] >= TARE_CONFIRM:
                self._settle(run)
            run.pending = None
        if reason != END_LOST:
            self._advance(t)
        duration = max(0.0, t - run.t0)
        run.records[run.idx]["end_weight"] = _r1(run.water)
        discard = None
        if duration < MIN_DURATION:
            discard = DISCARD_SHORT
        elif run.water < MIN_WATER:
            discard = DISCARD_LOW
        result = self._result_of(run, duration, reason)
        self._final_raw = run.last_raw
        self._done_config = run.config
        if discard is not None:
            result["discard"] = discard
            # No water at all (a countdown run stopped before any pour): the
            # user knows, no notice.
            self._notice = None if all(r["actual_start"] is None for r in run.records) else discard
            self._result = None
            self._forget_all()
            self._frames.clear()
            self.phase = PHASE_READY
        else:
            self._result = result
            self.phase = PHASE_DONE
        self._ended = result
        self._run = None
        if self._has_pending:
            self.config, self._pending, self._has_pending = self._pending, None, False
            if self.config is None:
                self.phase = PHASE_IDLE
                self._result = None

    def take_ended(self) -> dict[str, Any] | None:
        """The result of a pour that ended since the last call (once); a
        ``discard`` key says it is not to be stored."""
        ended, self._ended = self._ended, None
        return ended

    def _result_of(self, run: _Run, duration: float, reason: str) -> dict[str, Any]:
        config = run.config
        pours = []
        for plan, rec in zip(run.plan, run.records):
            pours.append(
                {
                    "n": plan["n"],
                    "start": plan["start"],
                    "target": plan["target"],
                    "flow_min": plan.get("flow_min"),
                    "flow_max": plan.get("flow_max"),
                    "actual_start": rec["actual_start"],
                    "end_weight": rec["end_weight"],
                    "flow_mean": _r1(rec["flow_sum"] / rec["flow_n"])
                    if rec["flow_n"]
                    else None,
                }
            )
        water = _r1(run.water)
        return {
            "recipe": config.get("name"),
            "profile_name": config.get("profile"),
            "profile_id": config.get("profile_id"),
            "start": run.t0,
            "duration": _r1(duration),
            "dose": _r1(run.dose),
            "dose_known": run.dose_known,
            "water": water,
            "ratio": round(water / run.dose, 2) if run.dose > 0 else None,
            "total": run.plan[-1]["target"],
            "temperature": config.get("temperature"),
            "time_window": {"min": config["time_min"], "max": config["time_max"]},
            "window_state": window_state(duration, config),
            "pours": pours,
            "profile": self._profile(run.profile, duration),
            "end_reason": reason,
            "tares": run.tares,
        }

    @staticmethod
    def _profile(points: list[list[float]], duration: float) -> list[list[float]]:
        """The frames at most every ``PROFILE_STEP`` s, at most
        ``PROFILE_MAX_POINTS`` points (the last of each step)."""
        kept: list[list[float]] = []
        last_key = -1
        for point in points:
            if point[0] > duration + PROFILE_STEP:
                break
            key = int(point[0] / PROFILE_STEP)
            if key == last_key:
                kept[-1] = point
            else:
                kept.append(point)
                last_key = key
        if len(kept) > PROFILE_MAX_POINTS:
            stride = math.ceil(len(kept) / PROFILE_MAX_POINTS)
            kept = kept[::stride] + ([kept[-1]] if (len(kept) - 1) % stride else [])
        return kept

    # -------------------------------------------------------------- state

    def state(self, t: float) -> dict[str, Any]:
        """Everything a client shows (JSON-safe). Keys (always): ``phase``,
        ``recipe`` (the recipe's name or None), ``profile_name`` (the
        brew profile's name; ``profile`` stays the curve of the first running
        message) and ``profile_id``, ``temperature``, ``ratio``, ``time_window`` ({min, max}),
        ``ref_dose`` and ``ref_dose_source`` (``recipe``: the chosen recipe's
        dose, ``setting``: the dose number, ``range``: the middle of the
        dose range; None: unknown), ``dose`` (measured or, after a tare, remembered; else
        None), ``dose_source`` (``measured`` / ``remembered`` / None),
        ``armed`` (a start plateau is known: the next sustained rise starts
        the run, with the reference dose when ``dose`` is None - from the
        zero plateau without a dose only while "Prepare brew" is on), ``dose_hint``
        (``out_of_range`` for a stable weight that is no dose), ``total``
        (the final target, g), ``steps`` (each pour: ``n``, ``start``,
        ``target`` (scaled, g), ``flow_min``, ``flow_max``, ``last``,
        ``state`` ``pending`` / ``current`` / ``done`` and, once
        started, ``actual_start``, ``end_weight``, ``flow_mean``),
        ``weight`` (the scale's, g, or None), ``signal`` (frames arrive),
        ``countdown`` (true while the countdown after the timer start counts,
        before the first pour), ``countdown_left`` and ``countdown_total`` (s;
        None when ``countdown`` is false).
        While ``running`` / ``done`` also: ``elapsed`` (s), ``water`` (g
        poured), ``pour`` (the current one, from 1), ``pours`` (their number),
        ``target`` (the current pour's, g), ``deviation`` (water - target,
        g, + = over), ``progress`` (water / target, 0 to 1), ``pour_start``
        (s), ``next_in`` (s to the next pour, None in the last),
        ``flow`` (g/s), ``pour_end`` (the
        last pour has stopped within 3 g of the final target or above it),
        ``flow_min``, ``flow_max``, ``dose_known``, ``point`` (the newest
        ``[t, water, flow]`` of the curve, or None); and ``done``:
        ``end_reason``, ``window_state`` (``under`` / ``within`` / ``over``).
        ``discarded`` (a reason) once after a run that was not kept."""
        if self.phase == PHASE_IDLE:
            return {"phase": PHASE_IDLE}
        run = self._run
        if run is not None:
            config = run.config
        elif self.phase == PHASE_DONE and self._done_config is not None:
            config = self._done_config
        else:
            config = self.config or {}
        signal = self._signal(t, run)
        out: dict[str, Any] = {
            "phase": self.phase,
            "recipe": config.get("name"),
            "profile_name": config.get("profile"),
            "profile_id": config.get("profile_id"),
            "temperature": config.get("temperature"),
            "ratio": config.get("ratio"),
            "time_window": {"min": config["time_min"], "max": config["time_max"]},
            "ref_dose": config["dose"],
            # Where the reference dose comes from: recipe / setting / range
            # (None: not known, a config without it).
            "ref_dose_source": config.get("dose_source"),
            "weight": None if self._raw is None else _r1(self._raw),
            "signal": signal,
            "discarded": self._notice,
            # No dose to guide by (D300): the card shows the hint, no plan.
            "dose_missing": self.dose_missing and self.phase in (PHASE_READY, PHASE_DOSE),
        }
        left = self._countdown_left(t)
        out.update(
            countdown=left is not None,
            countdown_left=None if left is None else _r1(left),
            countdown_total=None if left is None else COUNTDOWN_SECONDS,
        )
        if self.phase in (PHASE_READY, PHASE_DOSE):
            dose = self._dose
            plan = [] if out["dose_missing"] else scaled_pours(config, dose)
            out.update(
                dose=None if dose is None else _r1(dose),
                dose_source=(
                    None if dose is None else "remembered" if self._zero else "measured"
                ),
                armed=self._base is not None and self._may_start(),
                dose_hint=self._hint,
                total=plan[-1]["target"] if plan else None,
                steps=[{**p, "state": "pending"} for p in plan],
            )
            return out
        if run is not None:
            return self._running_state(out, run, t, signal)
        return self._done_state(out, config)

    def _signal(self, t: float, run: _Run | None) -> bool:
        if self._last_frame is None or t - self._last_frame > GAP_SECONDS:
            return False
        return run is None or run.lost_since is None

    def _running_state(self, out: dict[str, Any], run: _Run, t: float,
                       signal: bool) -> dict[str, Any]:
        elapsed = max(0.0, t - run.t0)
        current = run.plan[run.idx]
        water = run.water
        target = current["target"]
        nxt = run.plan[run.idx + 1] if run.idx + 1 < len(run.plan) else None
        flow = run.flow if signal else None
        # The pouring has ended (D123): the last pour, the water stopped for
        # POUR_END_QUIET s after it flowed, and the final target is reached
        # or missed by at most POUR_END_TOLERANCE g.
        pour_end = (
            nxt is None
            and run.flow_t is not None
            and run.flow_t >= run.t0 + current["start"]
            and (signal or not self.frames_expected)
            and t - run.flow_t >= POUR_END_QUIET
            and water >= target - POUR_END_TOLERANCE
        )
        steps = []
        for plan, rec in zip(run.plan, run.records):
            step = {**plan, "state": "pending"}
            if plan["n"] < current["n"]:
                step["state"] = "done"
            elif plan["n"] == current["n"]:
                step["state"] = "current"
            step.update(
                actual_start=rec["actual_start"],
                end_weight=rec["end_weight"],
                flow_mean=_r1(rec["flow_sum"] / rec["flow_n"]) if rec["flow_n"] else None,
            )
            steps.append(step)
        out.update(
            dose=_r1(run.dose),
            dose_known=run.dose_known,
            dose_hint=None,
            total=run.plan[-1]["target"],
            steps=steps,
            elapsed=_r1(elapsed),
            water=_r1(water),
            pour=current["n"],
            pours=len(run.plan),
            target=target,
            deviation=_r1(water - target),
            progress=round(max(0.0, min(1.0, water / target)), 3) if target > 0 else 0.0,
            pour_start=current["start"],
            next_in=None if nxt is None else _r1(max(0.0, nxt["start"] - elapsed)),
            flow=None if flow is None else _r1(flow),
            pour_end=pour_end,
            flow_min=current["flow_min"],
            flow_max=current["flow_max"],
            point=list(run.profile[-1]) if run.profile else None,
        )
        return out

    def profile_points(self) -> list[list[float]] | None:
        """The running run's curve so far as ``[t, water, flow]`` points
        (thinned like a stored profile; None while no run is going on). A
        client that subscribes mid-run starts from this; the newest point
        of every ``live_pour`` message (``point``) continues it."""
        run = self._run
        if run is None or self.phase != PHASE_RUNNING:
            return None
        return self._profile(run.profile, run.profile[-1][0] if run.profile else 0.0)

    def _done_state(self, out: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        result = self._result or {}
        pours = result.get("pours", [])
        steps = [
            {**p, "state": "done", "flow_min": cp.get("flow_min"),
             "flow_max": cp.get("flow_max"), "last": p["n"] == len(pours)}
            for p, cp in zip(pours, config.get("pours", []))
        ]
        out.update(
            dose=result.get("dose"),
            dose_known=result.get("dose_known"),
            dose_hint=None,
            total=result.get("total"),
            steps=steps,
            elapsed=result.get("duration"),
            water=result.get("water"),
            pours=len(pours),
            end_reason=result.get("end_reason"),
            window_state=result.get("window_state"),
            flow=None,
        )
        return out

    # ------------------------------------------------------- store (reload)

    def export(self, t: float) -> dict[str, Any] | None:
        """The running pour for the next instance (a reload); None when none
        runs. JSON-safe. Before the first pour only the scale timer's start
        is handed over (``wait``: the countdown that goes on, and a timer seen
        running, so the next instance does not start the countdown again)."""
        run = self._run
        if self.phase in (PHASE_READY, PHASE_DOSE) and (
            self._timer_on or self._countdown is not None
        ):
            return {
                "wait": {
                    "timer_on": self._timer_on,
                    "countdown": self._countdown,
                    "exported": t,
                }
            }
        if self.phase != PHASE_RUNNING or run is None:
            return None
        return {
            "config": run.config,
            "t0": run.t0,
            "baseline": run.baseline,
            "dose": run.dose,
            "dose_known": run.dose_known,
            "offset": run.offset,
            "water": run.water,
            "last_raw": run.last_raw,
            "last_t": run.last_t,
            "idx": run.idx,
            "records": run.records,
            "profile": run.profile,
            "profile_step": run.profile_step,
            "tares": run.tares,
            "flow_t": run.flow_t,
            "manual": self._manual,
            "by_timer": self._by_timer,
            "timer_on": self._timer_on,
            "exported": t,
        }

    def restore(self, data: dict[str, Any], t: float) -> bool:
        """Take over an exported pour. It continues by the clock; the link
        counts as lost since it was exported (it ends after ``PARK_SECONDS``
        without frames). False (the data is dropped) for anything that does
        not fit, whatever is wrong with it."""
        if isinstance(data, dict) and "wait" in data:
            return self._restore_wait(data["wait"], t)
        try:
            run = _Run(data["config"], float(data["t0"]), float(data["baseline"]),
                       float(data["dose"]), bool(data["dose_known"]))
            if not (math.isfinite(run.dose) and run.dose > 0):
                return False
            run.offset = float(data["offset"])
            run.water = float(data["water"])
            run.last_raw = None if data["last_raw"] is None else float(data["last_raw"])
            run.last_t = float(data["last_t"])
            run.idx = int(data["idx"])
            records = data["records"]
            if len(records) != len(run.plan) or not 0 <= run.idx < len(records):
                return False
            keys = set(run.records[0])
            for record in records:
                if not isinstance(record, dict) or set(record) != keys:
                    return False
                for key, value in record.items():
                    if value is not None and _finite(value) is None:
                        return False
            run.records = records
            profile = [[float(v) for v in p] for p in data["profile"]]
            if any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in profile):
                return False
            run.profile = profile[-PROFILE_RUN_POINTS:]
            step = _finite(data.get("profile_step"))
            if step is not None and PROFILE_STEP <= step <= 3600.0:
                run.profile_step = step  # an older export: the default step
            run.tares = int(data.get("tares", 0))
            # The last time water flowed (D113); an older export has none.
            flow_t = _finite(data.get("flow_t"))
            if flow_t is not None and flow_t <= float(data["exported"]):
                run.flow_t = flow_t
            run.lost_since = float(data["exported"])
            run.seen = t
            manual = bool(data.get("manual"))
            by_timer = bool(data.get("by_timer"))
            timer_on = bool(data.get("timer_on"))
            if not all(math.isfinite(v) for v in (run.t0, run.baseline, run.offset,
                                                  run.water, run.last_t)):
                return False
        except Exception:  # noqa: BLE001 - a damaged store never fails the setup
            return False
        self.config = copy.deepcopy(run.config)
        self._run = run
        self._manual = manual
        self._by_timer = by_timer
        self._timer_on = timer_on
        self.phase = PHASE_RUNNING
        self._clear_detection()
        return True

    def _restore_wait(self, data: Any, t: float) -> bool:
        """Take over the timer start of a reload before the first pour: the
        countdown goes on by the clock (one that ended meanwhile starts its
        run at the first frame or tick, with t0 at its end); a timer
        seen running a moment ago stays known as running. False for anything
        that does not fit."""
        try:
            exported = float(data["exported"])
            timer_on = bool(data["timer_on"])
            start = _finite(data.get("countdown"))
            if not math.isfinite(exported) or not 0 <= t - exported <= TIMER_MEMORY:
                return False
            if start is not None and not exported - COUNTDOWN_SECONDS <= start <= exported:
                return False
        except Exception:  # noqa: BLE001 - a damaged store never fails the setup
            return False
        self._timer_on = timer_on
        # An expired countdown stays: the run begins at its end (D201), by the
        # clock, as if the reload had not happened.
        self._countdown = start
        return True
