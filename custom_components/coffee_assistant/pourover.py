"""Pour-over brew flow (1.1.0, decision 0061): frames in, guidance state out.

Pure module (no Home Assistant imports, no clock of its own: every call
carries the time ``t`` in seconds). A ``PourSession`` follows one hand pour
of a pour-over recipe (``pourover_profiles``) on a scale that is fed weight
frames ``(t, weight, flow)``; the flow is optional (without it the flow is
derived from the weight). It never switches or stops anything: it only
measures and reports.

Phases (``state()["phase"]``):

- ``idle``: no pour-over recipe is chosen (nothing is followed);
- ``ready``: no coffee weighed (the recipe's dose or the dose number guides);
- ``dose``: a weighed dose is known (the espresso detection, below);
- ``running``: the first pour started, the clock runs;
- ``done``: ended; the result stays until the weight is lifted or the scale
  timer is reset, a new run is started or another recipe is chosen.

Pause and resume (D383, D387, D388, D392). A run that the scale's timer stopped is kept
for ``resume_window_seconds`` (the espresso option, 5 minutes): when the timer
starts again without a reset in between, the same run goes on (its stored
brew is updated in place, ``updated`` in the result) and the time runs on over
the pause, like an espresso brew. A discarded run (too short or too light to
store) is kept too and goes on the same way; stored when it ends well, it is a
new brew, not an update (the espresso's unaccepted candidate). A reset of the timer, a weight lifted by
``RESET_DROP`` g, a new dose weighed meanwhile, another recipe, the end of the
window or a connection that was lost without the timer seen paused again end
that possibility: the next timer start is a new start with the countdown.

Start (ADR 0065, decisions D320 and D321). A run starts only with the scale's
timer or the Brew switch, like an espresso brew: nothing in the weight ever
starts one. Both ways begin with the countdown (below); the brew time begins
when it ends. Water poured = weight - level at the start (the coffee stays on the scale).
In the run the water is the weight on the scale minus that level, always: the
curve is the scale's, like an espresso's. Nothing is carried on over a drop (a
lifted dripper is a dip that comes back, a tare is a step down). A dip is a
drop of ``LIFT_DROP`` g in one frame below the level that stood before it; it
is only kept out of what is measured from the water (flow, the start of a pour,
the end of the pouring). A jump up of that size that is gone within
``SPIKE_HOLD`` s (a key press, a knock) never was the level.

Dose (D323, D325, ADR 0065). The coffee is weighed on the scale exactly as
for an espresso: the session reads the station's ``PlateauDetector`` (brew.py,
the same instance the espresso tracker uses, fed with the frames while no run
goes on) - the last stable weight within ``dose_min`` to ``dose_max`` seen up
to ``dose_lookback_minutes`` before the start of the countdown (the timer start
or the Brew switch), tared or not afterwards. One weighed dose belongs to one
stored run (``consume``); a discarded run does not use it up. Without a weighed
dose the recipe's dose or the dose number guides (``dose_known`` false); with
none of them (``dose_source`` "range") there is no dose to guide by
(``dose_missing``). The water is counted from the level the scale shows once
the countdown has begun (the dose still on the scale, or 0 after a tare).

Targets. The intermediate targets of the recipe scale with
``dose / reference dose``; the final target is always ``dose x ratio``. A
pour change goes by time (the next pour's ``start``), never by weight; a
pour poured over keeps its target, only the deviation shows.

End. ``finish`` (the card's "Done", the Brew switch off, the scale timer
stopped, the link lost for ``PARK_SECONDS``, ``MAX_RUN``). Nothing ends it
by weight.

Countdown (1.1.0b3, decisions 0063 and D201). Starting the scale's timer
or the Brew switch before the first pour gives ``COUNTDOWN_SECONDS`` s to get ready: ``state()``
carries ``countdown`` / ``countdown_left`` / ``countdown_total`` while it
counts. The brew time begins when it ends, with or without water: the run
starts (``running``, ``t0`` = the end of the countdown) and the first pour is
due at 0:00; a pour that comes later is behind (its ``actual_start`` says
how much). A pour that began before the end (the weight left the level)
ends the countdown at once: ``t0`` is the moment it began (D58) and the
frames since are part of the run, so there is no second start and nothing is
lost. From the timer start on every gain is water (D230): the dose is the one
known before the timer start. In the
countdown only a rise that holds starts the run: the weight stays
``START_RISE`` above the level for ``COUNTDOWN_HOLD`` s (``t0`` is where it
began, so nothing is lost). A rise that goes back (the knock of the timer
key, a tap) is no gain: neither a start nor water. The level of the
countdown is the weight that stands after the start
(``COUNTDOWN_SETTLE``). A timer found running at setup is no start
(``initial``, D241). Stopping or resetting the timer ends only a countdown the
timer started; the Brew switch off ends either (D330). A run shorter than the
option ``min_duration`` or with less water than ``min_yield`` is not stored
(the espresso's options); it ends with the timer's stop or, with less than
``MIN_WATER`` of water, after ``NO_WATER_TIMEOUT``, without a notice. Without a start there is no countdown and no run.

There is no verdict on the pace: the flow bands of a pour only shape the
target ramp a client draws (``flow_min`` / ``flow_max`` of each step).
"""

from __future__ import annotations

from collections import deque
import copy
import math
from typing import Any

from .brew import BrewConfig, Plateau, PlateauDetector

PHASE_IDLE = "idle"
PHASE_READY = "ready"
PHASE_DOSE = "dose"
PHASE_RUNNING = "running"
PHASE_DONE = "done"

SOURCE_TIMER = "timer"  # the scale's timer started the countdown / run
SOURCE_SWITCH = "switch"  # the Brew switch did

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

# The level of the countdown (the water counts from it): a weight is the same
# level while it stays within PLATEAU_RANGE g.
PLATEAU_RANGE = 0.5  # g, max - min of the frames of a level
# A rise is measured from the level by ONSET_BAND. In the countdown START_RISE
# above the level that holds is the first pour (D58).
ONSET_BAND = 0.5  # g
START_RISE = 3.0  # g
RISE_MAX = 30.0  # s, a rise that never holds starts again
DOSE_LOST_DROP = 3.0  # g below the level of the countdown: the scale was tared
TARE_CONFIRM = 1.0  # s a drop of the level in the countdown must last before it counts
# (a frame that springs back at once is a glitch of the reading)
LIFT_DROP = 5.0  # g in one frame, in the run: a dip (the dripper lifted, a glitch)
LIFT_HOLD = 10.0 # s a dip is kept out of the measures; after that it is the level
SPIKE_HOLD = 1.0  # s a jump up of LIFT_DROP g is on probation: a drop in that time undoes it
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
# PLATEAU_RANGE) since the timer start.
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
MIN_WATER = 5.0  # g, less water than this by NO_WATER_TIMEOUT: nobody poured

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
        self.water = 0.0  # the weight on the scale minus the baseline
        # The water outside a dip (``dip_t``: when a drop of LIFT_DROP g began
        # that has not come back): what the measures (flow, a pour's start,
        # the end of the pouring) use. ``peak`` is the most that level
        # reached ("no water" counts only water that stood). ``jump``: the
        # state before a jump up of LIFT_DROP g, kept for SPIKE_HOLD s.
        self.level = 0.0
        self.peak = 0.0
        self.dip_t: float | None = None
        self.jump: dict[str, Any] | None = None
        # A dip that became the level (it lasted LIFT_HOLD s): when it began,
        # the level before it and the one it settled at. Until the water rises
        # again from there the stop is cut where it began (D510).
        self.lift: dict[str, float] | None = None
        # In a dip: the lowest weight and whether water came on from there
        # (a tare, then poured on: no lift to cut at the stop).
        self.dip_low = 0.0
        self.dip_rose = False
        self.quiet_until = 0.0  # no flow counts while the weight comes back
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
        self.flow_t: float | None = None  # the last time water was flowing
        # The run was taken up again after a pause: its result updates the
        # stored brew with the same start.
        self.resumed = False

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


class _Resume:
    """The last stored run, kept so a timer that counts on can continue it."""

    def __init__(self, run: _Run, stop_t: float, run_dose: Plateau | None,
                 accepted: bool = True) -> None:
        self.run = run
        self.stop_t = stop_t
        self.run_dose = run_dose
        # False: the run was discarded (nothing stored); continued and ended
        # well it is stored as a new brew, not as an update (like the
        # espresso's ``_ResumeCandidate.accepted``).
        self.accepted = accepted
        # False while a reset of the timer could have gone unseen (a restore,
        # a lost connection): a timer state that says "stopped, not reset"
        # sets it again.
        self.observed = True


class PourSession:
    """One station's pour-over flow. ``configure`` it with the chosen
    recipe, feed frames and timer events, read ``state``."""

    def __init__(self, doses: PlateauDetector | None = None) -> None:
        """Initialize (idle). ``doses`` is the espresso detection of the
        weighed dose (the station hands over the brew tracker's, D323); a
        session without one has a detector of its own with the default
        options."""
        self.config: dict[str, Any] | None = None
        self.phase = PHASE_IDLE
        self.connected: bool | None = None
        self._doses = doses if doses is not None else PlateauDetector(BrewConfig())
        # The newest time any call carried (the dose lookback is measured
        # from it where a property has no time of its own).
        self._t = 0.0
        # The weighed dose of the counting countdown (taken at its start; a
        # cancelled countdown gives it back) and of the running run (consumed
        # when the run is stored).
        self._taken: Plateau | None = None
        self._run_dose: Plateau | None = None
        self._raw: float | None = None
        self._last_frame: float | None = None
        self._onset: float | None = None
        self._rise: list[tuple[float, float, float | None]] = []
        self._run: _Run | None = None
        self._pending: dict[str, Any] | None = None
        self._has_pending = False
        self._timer_on = False
        # When the scale timer was started before the first pour (the
        # countdown counts from there); None: no countdown.
        self._countdown: float | None = None
        # The level of the countdown: the frames since the start (the first is the weight held at the start),
        # their level and whether it has stood (``COUNTDOWN_SETTLE``).
        self._cd_frames: deque[tuple[float, float]] = deque(maxlen=400)
        self._cd_base: float | None = None
        self._cd_settled = False
        # A drop of the level of DOSE_LOST_DROP or more counts only once it
        # has lasted TARE_CONFIRM s (a frame that springs back is a glitch):
        # until then it holds the level before it and when the drop began.
        self._cd_prior: float | None = None
        self._cd_waited = False  # the countdown's end waited for ``_cd_prior``
        self._cd_dip_t = 0.0
        self._final_raw: float | None = None
        self._result: dict[str, Any] | None = None
        self._ended: dict[str, Any] | None = None
        self._notice: str | None = None
        # Who started the run (``timer`` / ``switch``) and who started the
        # countdown that is counting (D330).
        self._source: str | None = None
        self._cd_source = SOURCE_TIMER
        self._done_config: dict[str, Any] | None = None
        self._resume: _Resume | None = None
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

    def weighed(self, t: float) -> Plateau | None:
        """The weighed dose a start at ``t`` would take: the countdown's
        (taken at its start) while one counts, the run's while one runs, else
        the espresso detection's valid plateau (not consumed)."""
        if self._run is not None:
            return self._run_dose
        if self._countdown is not None:
            return self._taken
        return self._doses.peek(t)

    def lacks_dose(self, t: float) -> bool:
        """No dose to guide by (ADR 0064, 4): none weighed within
        ``dose_lookback_minutes`` and none set (the config's reference dose is
        only the middle of the dose range, ``dose_source`` "range"). A config
        that does not say where its dose comes from (None) has one. No plan,
        no countdown, no run then (D300, D325)."""
        return (
            self.config is not None
            and self.config.get("dose_source") == "range"
            and self.phase != PHASE_RUNNING
            and self.weighed(t) is None
        )

    @property
    def dose_missing(self) -> bool:
        """``lacks_dose`` at the newest time this session was told."""
        return self.lacks_dose(self._t)

    @property
    def counting(self) -> bool:
        """The countdown before the first pour counts (the Brew switch shows
        it as on, D330)."""
        return self._countdown is not None and self.phase in (PHASE_READY, PHASE_DOSE)

    @property
    def start_source(self) -> str | None:
        """``timer`` or ``switch``: what started the run (or the countdown
        that counts); None when neither goes on."""
        if self._run is not None:
            return self._source
        return self._cd_source if self.counting else None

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
        self._resume = None  # another recipe (or none): nothing to continue
        self.config = copy.deepcopy(config) if config is not None else None
        if config is None:
            self._clear_detection()
            self._countdown = None
            self._taken = None
            self.phase = PHASE_IDLE
            return
        if self.phase in (PHASE_IDLE, PHASE_DONE):
            self._clear_detection()
            self.phase = PHASE_READY
        self._sync_phase(self._t)
        if self._countdown is not None and self.lacks_dose(self._t):
            self._drop_countdown()  # the dose is gone: no guidance, no countdown

    def _sync_phase(self, t: float) -> None:
        """``dose`` while a weighed dose is known, else ``ready``."""
        if self.phase in (PHASE_READY, PHASE_DOSE):
            self.phase = PHASE_DOSE if self.weighed(t) is not None else PHASE_READY

    def _drop_countdown(self) -> None:
        """The countdown is over without a run: its weighed dose is given back
        (it stays valid for the next start, within the lookback)."""
        self._countdown = None
        self._taken = None

    def _clear_detection(self) -> None:
        self._cancel_rise()
        self._notice = None

    def _cancel_rise(self) -> None:
        self._onset = None
        self._rise = []

    def reset(self) -> None:
        """Back to waiting for a dose (a shown result is cleared)."""
        if self.phase == PHASE_RUNNING:
            return
        self._result = None
        self._done_config = None
        self._final_raw = None
        self._resume = None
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
        self._t = t
        self._raw = weight
        self._expire_countdown(t)
        if self.phase == PHASE_RUNNING:
            self._run_frame(t, weight, flow)
            return
        res = self._resume
        if (
            res is not None
            and res.run.last_raw is not None
            and weight <= res.run.last_raw - RESET_DROP
        ):
            # The dripper lifted since the stop (also after a reload and for a
            # discarded run): a count on is a new start (the espresso's
            # ``_interrupted``).
            self._resume = None
        if self.phase == PHASE_DONE:
            if self._final_raw is not None and weight <= self._final_raw - RESET_DROP:
                self.reset()
            else:
                # The result stays shown, the weighed dose is still looked
                # for (like an espresso detection after the brew): the
                # dripper lifted before the timer stop, the next coffee
                # weighed while the result is up.
                self._doses.feed(t, weight)
                return
        self._detect(t, weight, flow)

    def _detect(self, t: float, w: float, flow: float | None) -> None:
        # The weighed dose: the espresso detection sees the frames while no
        # countdown or run is going on (like the tracker while idle, D323).
        if self._countdown is None:
            self._doses.feed(t, w)
            self._sync_phase(t)
        else:
            # D230: from the start every gain is water; a rise starts the run
            # only if it holds (``_held_start``).
            self._cd_track(t, w)
        base = self._cd_level() if self._countdown is not None else None
        if base is None:
            self._cancel_rise()
            return
        if w - base <= ONSET_BAND:
            self._cancel_rise()
            return
        if self._onset is None or t - self._onset > RISE_MAX:
            self._onset = t
            self._rise = []
        self._rise.append((t, w, flow))
        # a rise that holds starts the run (``_expire_countdown``)

    def _cd_level(self) -> float | None:
        """The weight the countdown counts from: the level measured since the
        start (the dose on the scale, or 0 g after a tare)."""
        return self._cd_base

    def _cd_track(self, t: float, w: float) -> None:
        """A frame in the countdown: the level since the timer start."""
        self._cd_frames.append((t, w))
        self._cd_settle(t)

    def _cd_settle(self, t: float) -> None:
        """Until the weight has stood for ``COUNTDOWN_SETTLE`` s the level is
        the lowest seen since the timer start (a knock on the scale may
        throw the first readings up, a pour only raises it); then the level
        is the weight that stood (not a rise of ``START_RISE`` or more over the
        lowest: that is a pour). The last frame holds until ``t`` (a source
        that only writes on a change sends nothing while the weight stands)."""
        frames = self._cd_frames
        if not frames:
            return
        w = frames[-1][1]
        if self._cd_prior is not None:
            if t - self._cd_dip_t >= TARE_CONFIRM:
                self._cd_prior = None  # it lasted: the lower level is the level
            elif w >= self._cd_prior - DOSE_LOST_DROP:
                # Back at once: a glitch of the reading, not a tare (the same
                # confirmation as for a dip in the run). The level before it.
                self._cd_base, self._cd_prior = self._cd_prior, None
                self._cd_settled = False
                self._cancel_rise()
        if self._cd_settled:
            if self._cd_base is not None and w < self._cd_base - DOSE_LOST_DROP:
                frames.clear()
                frames.append((t, w))
                self._cd_settled = False
                self._cd_lower(t, w)
            return
        low = high = w
        values, oldest = [], frames[-1][0]
        for ft, fw in reversed(frames):
            low, high = min(low, fw), max(high, fw)
            if high - low > PLATEAU_RANGE:
                break
            values.append(fw)
            oldest = ft
        level = sum(values) / len(values)
        if t - oldest >= COUNTDOWN_SETTLE and (
            self._cd_base is None or level - self._cd_base < START_RISE
        ):
            self._cd_base = round(level, 2)
            self._cd_settled = True
        elif self._cd_base is None:
            self._cd_base = w
        else:
            # Not settled yet, or a rise of START_RISE or more that stands: that
            # is the first pour (a held start, D58), not the level.
            self._cd_lower(t, min(self._cd_base, w))

    def _cd_lower(self, t: float, level: float) -> None:
        """The level falls to ``level``. A fall of ``DOSE_LOST_DROP`` or more
        is provisional (``_cd_prior``) until it has lasted ``TARE_CONFIRM`` s."""
        base = self._cd_base
        if base is not None and level < base - DOSE_LOST_DROP and self._cd_prior is None:
            self._cd_prior, self._cd_dip_t = base, t
        self._cd_base = level

    def _held_start(self, t: float) -> bool:
        """A rise that holds (``START_RISE`` above the level for
        ``COUNTDOWN_HOLD`` s) is the first pour: the run starts, ``t0`` is
        where the rise began (D58, not before the timer start) and the frames
        since are part of it (D230). A rise that goes back is nothing (D250)."""
        if self._countdown is None:
            return False
        base = self._cd_level()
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
        end = self._countdown + COUNTDOWN_SECONDS
        if onset > end and self._cd_waited:
            # The countdown's end waited for a level still provisional (a dip)
            # and the pour began meanwhile: the brew time began at the end
            # (D201, D385), the first pour's start is measured.
            self._begin(end, base, self._cd_source, waiting=True)
        else:
            self._begin(max(onset, self._countdown), base, self._cd_source)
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

    def _begin(self, t0: float, baseline: float, source: str,
               waiting: bool = False) -> None:
        """The run starts (the countdown's end or a rise that holds): its dose
        is the weighed one taken at the countdown's start, else the recipe's."""
        assert self.config is not None
        taken = self._taken
        dose = taken.weight if taken is not None else float(self.config["dose"])
        self._run = _Run(self.config, t0, baseline, dose, taken is not None, waiting)
        self._run_dose = taken
        self._taken = None
        self._countdown = None  # the first pour (or the switch) ends it
        self._cd_frames.clear()
        self._cd_base = None
        self._cd_settled = False
        self._cd_prior = None
        self._cd_waited = False
        self._source = source
        self.phase = PHASE_RUNNING
        self._result = None
        self._final_raw = None
        self._notice = None
        self._cancel_rise()

    def start_manual(self, t: float, weight: float | None) -> bool:
        """The Brew switch: the 5 s countdown begins now, like after the
        scale timer's start (D321); the brew time begins when it ends. False
        when a run goes on, no pour-over recipe is chosen or no dose is known
        (``lacks_dose``); True also when a countdown already counts."""
        self._t = t
        if (
            self.phase in (PHASE_IDLE, PHASE_RUNNING)
            or self.config is None
            or self.lacks_dose(t)
        ):
            return False
        if self.phase == PHASE_DONE:
            self.reset()
        if self._countdown is None:
            self._start_countdown(t, SOURCE_SWITCH, weight)
        return True

    def cancel_countdown(self) -> bool:
        """The Brew switch went off in the countdown: it is dropped, nothing
        is started or stored (D330). False when none counts."""
        if not self.counting:
            return False
        self._drop_countdown()
        return True

    # ------------------------------------------------------------- running

    def _run_frame(self, t: float, w: float, flow: float | None) -> None:
        run = self._run
        assert run is not None
        run.last_raw = w
        run.water = w - run.baseline
        run.last_t = max(run.last_t, t)
        run.lost_since = None
        run.seen = t
        elapsed = max(0.0, t - run.t0)
        # A dip (a drop of LIFT_DROP g in one frame below the level) is shown
        # as it is but is no water to measure from: until it comes back the
        # level stays. A jump up is the level at once; a drop that follows
        # within SPIKE_HOLD s undoes it (``_undo_jump``), the dip is then
        # measured from the level before the jump.
        dip = False
        if run.jump is not None and t - run.jump["t"] >= SPIKE_HOLD:
            run.jump = None  # it stood
        if run.dip_t is None:
            if run.jump is not None and run.water <= run.level - LIFT_DROP:
                self._undo_jump(run)
            if run.water <= run.level - LIFT_DROP:
                run.dip_t, run.dip_low, run.dip_rose = t, run.water, False
                dip = True
            else:
                if run.jump is None and run.water >= run.level + LIFT_DROP:
                    run.jump = {
                        "t": t, "level": run.level, "peak": run.peak, "idx": run.idx,
                        "starts": [r["actual_start"] for r in run.records],
                    }
                run.level = run.water
        elif run.water >= run.level - LIFT_DROP:
            run.dip_t = None  # back: the frames of the return are no pour
            run.quiet_until = t + DERIVED_WINDOW
            dip = True
        else:
            run.dip_low = min(run.dip_low, run.water)
            run.dip_rose = run.dip_rose or run.water >= run.dip_low + LIFT_DROP
            dip = self._settle_dip(run, t) or True
        if run.lift is not None and run.level >= run.lift["settled"] + LIFT_DROP:
            run.lift = None  # water came on after the lift: it was a tare
        run.peak = max(run.peak, run.level)
        dip = dip or t < run.quiet_until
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
        if flow is not None and flow >= FLOW_ACTIVE and not dip:
            run.flow_t = t
            record["flow_sum"] += flow
            record["flow_n"] += 1
        if (
            record["actual_start"] is None
            and record["water_at_start"] is not None
            and run.level >= record["water_at_start"] + ACTUAL_START_RISE
        ):
            record["actual_start"] = _r1(elapsed)
        run.add_point([round(elapsed, 2), round(run.water, 1),
                       round(run.flow or 0.0, 1)])

    @staticmethod
    def _settle_dip(run: _Run, t: float) -> bool:
        """By the clock (a frame or a tick): a dip kept for ``LIFT_HOLD`` s is
        the level now (a source that writes only on a change sends no frame to
        say so). True when it did not end by this."""
        if run.dip_t is None or t - run.dip_t < LIFT_HOLD:
            return run.dip_t is not None
        run.lift = None if run.dip_rose else {
            "t": run.dip_t, "level": run.level, "settled": run.water}
        run.dip_t, run.level = None, run.water
        record = run.records[run.idx]
        if record["actual_start"] is None and record["water_at_start"] is not None:
            record["water_at_start"] = run.level  # a pour waiting is measured from it
        return False

    @staticmethod
    def _undo_jump(run: _Run) -> None:
        """The jump up was a spike (it dropped again within ``SPIKE_HOLD`` s):
        the level, the most it reached, the starts of the pours and the pour
        changes that went by meanwhile are as before it."""
        jump, run.jump = run.jump, None
        assert jump is not None
        level = jump["level"]
        run.level, run.peak = level, jump["peak"]
        for i, start in enumerate(jump["starts"]):
            run.records[i]["actual_start"] = start
        for i in range(jump["idx"], run.idx):
            run.records[i]["end_weight"] = _r1(level)
            run.records[i + 1]["water_at_start"] = level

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
            run.records[run.idx]["end_weight"] = _r1(run.level)
            run.idx += 1
            run.records[run.idx]["water_at_start"] = run.level

    def tick(self, t: float) -> None:
        """Time passes (the pour changes, the link-lost and forgotten-run
        backstops, the end of the countdown)."""
        self._t = t
        self._expire_countdown(t)
        self._sync_phase(t)
        if self.phase != PHASE_RUNNING:
            return
        run = self._run
        assert run is not None
        if run.lost_since is None:
            self._settle_dip(run, t)
        if (
            run.peak < MIN_WATER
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
        if not connected:
            self._doses.clear_window()  # a gap: the plateau starts again
            if self._resume is not None:
                self._resume.observed = False  # a reset may go unseen
        run = self._run
        if self.phase != PHASE_RUNNING or run is None:
            return
        if connected:
            run.lost_since = None
            run.seen = t  # the wait for a frame starts now
        else:
            run.lost_since = t
            run.flows.clear()
            run.weights.clear()
            run.flow = None

    def timer(self, t: float, running: bool, reset: bool = False,
              initial: bool = False) -> None:
        """The scale's timer started / stopped. Stopping it ends a pour
        (only a timer that was running). Starting it before the first pour
        begins the countdown; stopping or resetting it ends the countdown.
        A start after the stop of a stored run, with no reset in between and
        within ``resume_window_seconds``, continues that run (D383, D387); any other
        start with no run going on is a new one, also while a result is shown.
        ``initial``: the state found at setup (a timer already running is no
        start: no countdown, D241)."""
        self._t = t
        was_on, self._timer_on = self._timer_on, running
        if self.phase == PHASE_RUNNING and was_on and not running:
            self._finish(t, END_TIMER)
        elif self.phase == PHASE_DONE and reset:
            self.reset()
        if reset:
            self._resume = None  # the timer is back at 0: nothing to continue
        elif not running and self._resume is not None:
            self._resume.observed = True  # seen stopped, not reset
        if not running:
            if self._cd_source == SOURCE_TIMER:
                self._drop_countdown()  # the switch's countdown is the switch's
        elif not was_on and not initial:
            idle = self._countdown is None and self.phase in (
                PHASE_READY, PHASE_DOSE, PHASE_DONE,
            )
            if idle and self._can_resume(t):
                self._resume_run(t)
                return
            # Any other start is a new one and ends the possibility to
            # continue, as the espresso's ``_start`` does (D411), whether a
            # countdown begins or not (no dose, a run going on).
            self._resume = None
            if idle and not self.lacks_dose(t):  # D300: no dose, no guidance, no countdown
                if self.phase == PHASE_DONE:
                    self.reset()  # a new start: the shown result is over
                self._start_countdown(t, SOURCE_TIMER)

    def _can_resume(self, t: float) -> bool:
        """A timer that counts on continues the last stored run: no reset since
        its stop, inside the espresso's window, the cup not lifted (``feed``)
        and no new dose weighed since (like ``BrewTracker._interrupted``)."""
        res = self._resume
        if res is None:
            return False
        if t - res.stop_t > self._doses.config.resume_window_seconds:
            self._resume = None
            return False
        plateau = self._doses.last
        if plateau is not None and plateau.t_start > res.stop_t:
            self._resume = None
            return False
        return res.observed

    def _resume_run(self, t: float) -> None:
        """The same run goes on: its clock never stopped, the pause counts."""
        res, self._resume = self._resume, None
        assert res is not None
        run = res.run
        run.resumed = res.accepted  # a discarded run was never stored: no update
        run.records[run.idx]["end_weight"] = None  # the step goes on
        run.dip_t = None
        run.lift = None
        run.jump = None
        run.quiet_until = 0.0
        run.lost_since = None
        run.seen = t
        run.last_t = max(run.last_t, t)
        run.flows.clear()
        run.weights.clear()
        run.flow = None
        if self.config != run.config:
            # A recipe chosen since the run ended is taken over at its end.
            self._pending, self._has_pending = self.config, True
            self.config = copy.deepcopy(run.config)
        self._run = run
        self._run_dose = res.run_dose
        self._source = SOURCE_TIMER
        self._result = None
        self._done_config = None
        self._final_raw = None
        self._notice = None
        self._clear_detection()
        self._countdown = None
        self._taken = None
        self.phase = PHASE_RUNNING

    def _start_countdown(self, t: float, source: str, weight: float | None = None) -> None:
        """The countdown begins (timer start or Brew switch, one code). The
        weighed dose is taken now (D323): what the espresso detection holds
        up to this moment, as at the start of a brew."""
        self._taken = self._doses.peek(t)
        self._doses.clear_window()
        self._resume = None
        self._countdown = t
        self._cd_source = source
        # The weight before the start may be thrown by the key press itself:
        # no rise counts from before it, and the level is the one that stands
        # afterwards (``_cd_settle``).
        self._cancel_rise()
        self._cd_frames.clear()
        self._cd_settled = False
        self._cd_base = None
        self._cd_prior = None
        self._cd_waited = False
        raw = _finite(self._raw)
        if raw is None:
            raw = _finite(weight)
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
        self._t = t
        if self.phase not in (PHASE_READY, PHASE_DOSE) or self.lacks_dose(t):
            self._drop_countdown()
            return
        self._cd_settle(t)
        if self._held_start(t):
            return
        if t - start < COUNTDOWN_SECONDS:
            return
        if self._cd_prior is not None:
            # A fall of the level that has not shown yet whether it holds (a
            # tare) or springs back (a glitch): it is judged first, so the
            # run's level is the one that stands (R3-1). Bounded by
            # TARE_CONFIRM: ``_cd_settle`` resolves it by the clock.
            self._cd_waited = True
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
        if weight is None:
            weight = 0.0
        self._begin(start + COUNTDOWN_SECONDS, base if base is not None else weight,
                    self._cd_source, waiting=True)
        run = self._run
        assert run is not None
        run.last_raw = weight
        run.water = weight - run.baseline
        run.level = run.water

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
        if reason != END_LOST:
            self._advance(t)
        duration = max(0.0, t - run.t0)
        if reason in (END_TIMER, END_FINISH, END_SWITCH):
            duration = self._cut_at_lift(run, duration)
        run.records[run.idx]["end_weight"] = _r1(run.water)
        discard = None
        # The options of the espresso (``min_duration``, ``min_yield``) decide
        # what is not stored, like at the end of an espresso brew.
        brew = self._doses.config
        if duration < brew.min_duration:
            discard = DISCARD_SHORT
        elif run.water < brew.min_yield:
            discard = DISCARD_LOW
        result = self._result_of(run, duration, reason)
        if run.resumed:
            result["updated"] = True
        self._final_raw = run.last_raw
        self._done_config = run.config
        if discard is not None:
            result["discard"] = discard
            # No water at all (a countdown run stopped before any pour): the
            # user knows, no notice.
            self._notice = None if all(r["actual_start"] is None for r in run.records) else discard
            self._result = None
            self.phase = PHASE_READY
            # Stopped by the timer: it may count on, the same run goes on
            # (D392, the espresso keeps a discarded brew as a candidate). One
            # with no water at all has nothing to go on with: the next start
            # is a new one with its countdown (D393).
            if (
                reason == END_TIMER
                and self._source == SOURCE_TIMER
                and self._notice is not None
            ):
                self._resume = _Resume(run, t, self._run_dose, accepted=run.resumed)
        else:
            self._result = result
            # One weighed dose, one stored run (D323): used up now; a
            # discarded run leaves it.
            self._doses.consume(self._run_dose)
            self.phase = PHASE_DONE
            # Stopped by the timer (not by hand): the timer may count on.
            if reason == END_TIMER and self._source == SOURCE_TIMER:
                self._resume = _Resume(run, t, self._run_dose)
        # After every end, like an espresso (brew.py ``_finish``): the
        # weights that stay in the dose range are no new dose until the weight
        # has left it once (a discarded run too: dose plus water would be one).
        self._doses.suppress()
        self._ended = result
        self._run = None
        self._run_dose = None
        self._sync_phase(t)
        if self._has_pending:
            self.config, self._pending, self._has_pending = self._pending, None, False
            if self.config is None:
                self.phase = PHASE_IDLE
                self._result = None

    @staticmethod
    def _cut_at_lift(run: _Run, duration: float) -> float:
        """The espresso's rule (``BrewTracker._cut_at_lift``): a lift that is
        still on at the stop is no brewing, the stop is often noticed late.
        The run ends where the dip began: the yield is the water before it,
        the curve stops there, however long the dripper was off (a dip that
        became the level included, as long as no water came on after it).
        ``last_raw`` stays the weight on the scale: the lift existed before
        the stop and clears no result (D512). Returns the duration."""
        if run.lift is not None:
            began, level = run.lift["t"], run.lift["level"]
            for record in run.records:  # pours that changed while it was off
                for key in ("end_weight", "water_at_start"):
                    if record[key] == _r1(run.lift["settled"]):
                        record[key] = _r1(level)
        elif run.dip_t is not None and not run.dip_rose:
            began, level = run.dip_t, run.level
        else:
            return duration
        cut = began - run.t0
        run.water = level
        run.profile = [p for p in run.profile if p[0] < cut]
        return max(0.0, min(duration, cut))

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
        dose range; None: unknown), ``dose`` (the weighed one, as the espresso
        detection holds it; else None), ``dose_source`` (``auto``: weighed,
        like a stored brew's; None: none weighed), ``dose_missing`` (nothing
        weighed, nothing set), ``total``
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
        self._t = t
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
            "dose_missing": self.lacks_dose(t) and self.phase in (PHASE_READY, PHASE_DOSE),
        }
        left = self._countdown_left(t)
        out.update(
            countdown=left is not None,
            countdown_left=None if left is None else _r1(left),
            countdown_total=None if left is None else COUNTDOWN_SECONDS,
        )
        if self.phase in (PHASE_READY, PHASE_DOSE):
            weighed = self.weighed(t)
            dose = None if weighed is None else weighed.weight
            plan = [] if out["dose_missing"] else scaled_pours(config, dose)
            out.update(
                dose=None if dose is None else _r1(dose),
                dose_source=None if dose is None else "auto",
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
            and run.level >= target - POUR_END_TOLERANCE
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
                    "source": self._cd_source,
                    "exported": t,
                }
            }
        res = self._resume
        if res is not None and t - res.stop_t > self._doses.config.resume_window_seconds:
            res = self._resume = None
        if res is not None and self.phase in (PHASE_DONE, PHASE_READY, PHASE_DOSE):
            # A stored run the timer may still continue (D387, D388): the next
            # instance takes it over unobserved (a state of the timer that
            # says "stopped, not reset" makes it valid again).
            return {"resume": {"run": self._export_run(res.run, t), "stop_t": res.stop_t,
                               "accepted": res.accepted}}
        if self.phase != PHASE_RUNNING or run is None:
            return None
        return self._export_run(run, t)

    def _export_run(self, run: _Run, t: float) -> dict[str, Any]:
        return {
            "config": run.config,
            "t0": run.t0,
            "baseline": run.baseline,
            "dose": run.dose,
            "dose_known": run.dose_known,
            "water": run.water,
            "peak": run.peak,
            "last_raw": run.last_raw,
            "last_t": run.last_t,
            "idx": run.idx,
            "records": run.records,
            "profile": run.profile,
            "profile_step": run.profile_step,
            "flow_t": run.flow_t,
            "source": self._source,
            "timer_on": self._timer_on,
            "resumed": run.resumed,
            "exported": t,
        }

    def restore(self, data: dict[str, Any], t: float, resumable: bool = True) -> bool:
        """Take over an exported pour. It continues by the clock; the link
        counts as lost since it was exported (it ends after ``PARK_SECONDS``
        without frames). False (the data is dropped) for anything that does
        not fit, whatever is wrong with it. ``resumable`` False: a stored run
        the timer might continue is not taken over (basic mode: its timer
        count does not survive a reload, like the espresso's)."""
        if isinstance(data, dict) and "wait" in data:
            return self._restore_wait(data["wait"], t)
        if isinstance(data, dict) and "resume" in data:
            return resumable and self._restore_resume(data["resume"], t)
        parsed = self._parse_run(data, t)
        if parsed is None:
            return False
        run, source, timer_on = parsed
        self.config = copy.deepcopy(run.config)
        self._run = run
        self._source = source
        self._timer_on = timer_on
        self.phase = PHASE_RUNNING
        self._clear_detection()
        return True

    def _restore_resume(self, data: Any, t: float) -> bool:
        """A stored run that the timer may continue (D387, D388). It is not seen
        stopped yet (``observed``): a reset may have gone by during the reload."""
        try:
            stop_t = float(data["stop_t"])
            exported = float(data["run"]["exported"])
            parsed = self._parse_run(data["run"], t)
            if (
                parsed is None
                or not math.isfinite(stop_t)
                or not 0 <= t - stop_t <= self._doses.config.resume_window_seconds
                or not 0 <= t - exported
            ):
                return False
        except Exception:  # noqa: BLE001 - a damaged store never fails the setup
            return False
        run = parsed[0]
        self.config = copy.deepcopy(run.config)
        self._resume = _Resume(run, stop_t, None, accepted=bool(data.get("accepted", True)))
        self._resume.observed = False
        self.phase = PHASE_READY
        return True

    def _parse_run(self, data: dict[str, Any], t: float
                   ) -> tuple[_Run, str, bool] | None:
        try:
            run = _Run(data["config"], float(data["t0"]), float(data["baseline"]),
                       float(data["dose"]), bool(data["dose_known"]))
            if not (math.isfinite(run.dose) and run.dose > 0):
                return None
            run.water = float(data["water"])
            run.level = run.water
            peak = _finite(data.get("peak"))
            run.peak = max(0.0, run.water) if peak is None else peak
            run.last_raw = None if data["last_raw"] is None else float(data["last_raw"])
            run.last_t = float(data["last_t"])
            run.idx = int(data["idx"])
            records = data["records"]
            if len(records) != len(run.plan) or not 0 <= run.idx < len(records):
                return None
            keys = set(run.records[0])
            for record in records:
                if not isinstance(record, dict) or set(record) != keys:
                    return None
                for key, value in record.items():
                    if value is not None and _finite(value) is None:
                        return None
            run.records = records
            profile = [[float(v) for v in p] for p in data["profile"]]
            if any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in profile):
                return None
            run.profile = profile[-PROFILE_RUN_POINTS:]
            step = _finite(data.get("profile_step"))
            if step is not None and PROFILE_STEP <= step <= 3600.0:
                run.profile_step = step  # an older export: the default step
            # The last time water flowed (D113); an older export has none.
            flow_t = _finite(data.get("flow_t"))
            if flow_t is not None and flow_t <= float(data["exported"]):
                run.flow_t = flow_t
            run.lost_since = float(data["exported"])
            run.seen = t
            source = data.get("source")
            if source not in (SOURCE_TIMER, SOURCE_SWITCH):
                source = SOURCE_SWITCH if data.get("manual") else SOURCE_TIMER
            timer_on = bool(data.get("timer_on"))
            run.resumed = bool(data.get("resumed"))
            if not all(math.isfinite(v) for v in (run.t0, run.baseline, run.peak,
                                                  run.water, run.last_t)):
                return None
        except Exception:  # noqa: BLE001 - a damaged store never fails the setup
            return None
        return run, source, timer_on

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
        if data.get("source") in (SOURCE_TIMER, SOURCE_SWITCH):
            self._cd_source = data["source"]
        return True
