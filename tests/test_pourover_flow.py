"""Pour-over flow (1.1.0, decision 0061): the pure state machine
(``pourover.py``) on synthetic scale streams: bloom, pauses, pouring over,
too slow / too fast, a kettle set down (a short spike), the scale tared
during the run, a lost link, a dose outside the options' range, no flow
sensor, both built-in recipes scaled to another dose."""

from __future__ import annotations

import copy

import pytest

from custom_components.coffee_assistant import pourover as pv
from custom_components.coffee_assistant.brew import BrewConfig, PlateauDetector
from custom_components.coffee_assistant.pourover_profiles import BUILTIN_PROFILES, run_config

# The built-in profiles as the flow runs them (1.1.0b2): One and Done with
# a 15 g reference dose, Two and Done with 30 g (the 1.1.0b1 built-in
# recipes' doses and targets; the shares give the same grams).
ONE = run_config(BUILTIN_PROFILES[0], 15.0, recipe="One and Done")
TWO = run_config(BUILTIN_PROFILES[1], 30.0, recipe="Two and Done")


def config(recipe=ONE, **changes):
    values = {
        "name": recipe["name"],
        "dose": recipe["dose"],
        "ratio": recipe["ratio"],
        "temperature": recipe["temperature"],
        "time_min": recipe["time_min"],
        "time_max": recipe["time_max"],
        "pours": copy.deepcopy(recipe["pours"]),
    }
    values.update(changes)
    return values


class Stream:
    """A scale at 10 Hz (0.1 g steps like the DiFluid protocol); ``flow``
    False: the scale sends no flow (None)."""

    def __init__(self, recipe=ONE, flow=True, t=1000.0, doses=None, **changes):
        self.session = pv.PourSession(doses)
        self.session.configure(config(recipe, **changes))
        self.t = t
        self.w = 0.0
        self.flow = flow
        self.t_pour: float | None = None

    def frame(self, flow=0.0):
        value = None if not self.flow else round(flow, 1)
        self.session.feed(self.t, round(self.w, 1), value)
        self.t = round(self.t + 0.1, 3)
        if round(self.t * 10) % 3 == 0:
            self.session.tick(self.t)

    def hold(self, seconds, weight=None):
        if weight is not None:
            self.w = weight
        for _ in range(round(seconds * 10)):
            self.frame(0.0)

    def pour(self, grams, rate):
        """Pour ``grams`` at ``rate`` g/s (the first frame is the first rise).
        A run starts only with the scale timer (ADR 0065): the first pour
        presses it, so the run begins where the pour does."""
        if self.t_pour is None:
            self.t_pour = self.t
            if self.session.phase in (pv.PHASE_READY, pv.PHASE_DOSE) and not (
                self.session.counting
            ):
                self.session.timer(self.t, True)
        step = rate / 10
        for _ in range(round(grams / step)):
            self.w += step
            self.frame(rate)

    def weigh(self, dose=15.0):
        self.hold(2.0, 0.0)
        for i in range(1, 11):  # beans poured into the cup in a second
            self.w = dose * i / 10
            self.frame()
        self.hold(3.5)  # the espresso detection needs 3 s of a stable weight

    def state(self):
        return self.session.state(self.t)


def wide(**options) -> PlateauDetector:
    """The espresso detection with other options (the station hands over the
    options' ``BrewConfig``): a range of 25 g or less like an installation
    that keeps its stored ``dose_max``, another lookback (D370: the default
    range is 12-40 g)."""
    return PlateauDetector(BrewConfig(**{"dose_max": 35.0, **options}))


def one_and_done(s: Stream, *, end=True):
    """The recipe as it is meant: 45 g (7 g/s), 30 s: to 90 g, 60 s: to 225 g."""
    s.weigh()
    s.pour(45, 7.5)
    s.hold(max(0.0, 30 - (s.t - s.t_pour)))
    s.pour(45, 7.5)
    s.hold(max(0.0, 60 - (s.t - s.t_pour)))
    s.pour(135, 9.5)
    s.hold(30)
    if end:
        s.session.finish(s.t)


# --------------------------------------------------------------- dose


def test_dose_is_a_plateau_not_a_ramp() -> None:
    s = Stream()
    assert s.state()["phase"] == "ready" and s.state()["dose"] is None
    s.hold(2.0, 0.0)
    for i in range(1, 11):
        s.w = 1.5 * i
        s.frame()
        assert s.state()["phase"] == "ready", "a weight that still rises is no dose"
    s.hold(1.5)
    assert s.state()["phase"] == "ready"
    s.hold(1.0)
    assert s.state()["phase"] == "ready", "2.5 s is not yet the espresso's 3 s"
    s.hold(1.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    assert state["dose_source"] == "auto"
    # The recipe is shown for this dose: 15 g = the reference, no scaling.
    assert [step["target"] for step in state["steps"]] == [45.0, 90.0, 225.0]


def test_dose_range_is_the_espresso_options_range() -> None:
    """D323, D370: ``dose_min`` to ``dose_max`` of the options (12-40 g for a
    new installation) for every recipe: Two and Done's 30 g is a dose; with a
    stored narrower range (an installation that has 25 g) it is none (the
    recipe's dose guides, ``dose_known`` false)."""
    s = Stream(TWO)
    s.weigh(30.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 30.0 and state["dose_source"] == "auto"
    assert "dose_hint" not in state  # espresso has no such hint
    s = Stream(TWO, doses=wide(dose_max=25.0))
    s.weigh(30.0)
    state = s.state()
    assert state["phase"] == "ready" and state["dose"] is None and state["dose_source"] is None
    for grams, known in ((11.5, False), (12.0, True), (40.0, True), (40.5, False)):
        s = Stream(ONE)
        s.weigh(grams)
        assert (s.state()["phase"] == "dose") is known, grams
    for grams, known in ((25.0, True), (25.5, False)):
        s = Stream(ONE, doses=wide(dose_max=25.0))
        s.weigh(grams)
        assert (s.state()["phase"] == "dose") is known, grams


def test_dose_outside_the_range_is_no_dose_and_pouring_starts_no_run() -> None:
    for grams in (3.0, 45.0):
        s = Stream(ONE)
        s.weigh(grams)
        assert s.state()["phase"] == "ready" and s.state()["dose"] is None
        s.hold(1.0, grams + 30)  # water without the timer or the switch: nothing
        s.hold(8.0, grams + 100)
        assert s.state()["phase"] == "ready" and not s.session.running


def test_a_tare_after_the_dose_keeps_it_and_so_does_a_lifted_dripper() -> None:
    """D323: like espresso, no special case: the plateau stays valid for
    ``dose_lookback_minutes``, tared, lifted or not; the next weighing
    replaces it."""
    s = Stream()
    s.weigh()
    s.hold(0.5, 0.0)  # tared
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    assert state["dose_source"] == "auto"
    s.hold(0.5, -160.0)  # the dripper with the coffee lifted off a tared scale
    s.hold(2.5, 0.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    s.weigh(18.0)  # weighed again: the last stable weight counts
    assert s.state()["dose"] == 18.0


def test_a_weighed_dose_expires_with_the_lookback_option() -> None:
    """The espresso option ``dose_lookback_minutes`` (D322/D323), tared or
    not: a short one forgets sooner, the default (30 min) keeps it that long."""
    s = Stream(doses=wide(dose_lookback_minutes=2.0))
    s.weigh()
    s.hold(2.5, 0.0)
    s.t += 100
    s.hold(0.5)
    assert s.state()["dose"] == 15.0
    s.t += 30
    s.hold(0.5)
    assert s.state()["dose"] is None and s.state()["phase"] == "ready"
    s = Stream()
    s.weigh()
    s.hold(2.5, 0.0)
    s.t += 1700
    s.hold(0.5)
    assert s.state()["dose"] == 15.0
    s.t += 120
    s.hold(0.5)
    assert s.state()["dose"] is None
    # A dose that only stands on the scale needs no memory (the plateau
    # goes on with every frame).
    s = Stream(doses=wide(dose_lookback_minutes=1.0))
    s.weigh()
    s.t += 500
    s.hold(0.5)
    assert s.state()["dose"] == 15.0
    s = Stream()
    s.hold(2.5, 0.0)
    s.hold(2.5, 55.0)  # no dose known: something heavy that is no dose
    s.hold(2.5, 0.0)
    assert s.state()["dose"] is None


def test_unavailable_is_no_zero() -> None:
    s = Stream()
    s.weigh()
    for _ in range(30):
        s.session.feed(s.t, None, None)
        s.t += 0.1
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    assert state["signal"] is False  # nothing arrived for the 3 s


# -------------------------------------------------------------- start


def test_a_rise_in_the_countdown_must_hold_and_t0_is_the_onset() -> None:
    """D58/D250: after the timer start the rise must hold for COUNTDOWN_HOLD;
    the wait only delays the recognition, t0 is the first frame that left the
    level. Without the timer the same rise starts nothing (ADR 0065)."""
    s = Stream()
    s.hold(2.5, 0.0)
    s.session.timer(s.t, True)
    onset = s.t
    for i in range(1, 10):  # 0.9 s at 7 g/s: over START_RISE but not yet held
        s.w += 0.7
        s.frame(7.0)
        assert s.state()["phase"] == "ready" and s.state()["countdown"], i
    for _ in range(6):
        s.w += 0.7
        s.frame(7.0)
    state = s.state()
    assert state["phase"] == "running"
    assert s.session._run.t0 == pytest.approx(onset)  # noqa: SLF001
    assert state["elapsed"] == pytest.approx(s.t - onset, abs=0.05)
    # The frames since the onset are part of the run (nothing was lost).
    assert state["water"] == pytest.approx(s.w, abs=0.01)
    s = Stream()
    s.hold(2.5, 0.0)
    for _ in range(80):
        s.w += 0.7
        s.frame(7.0)
    assert s.state()["phase"] == "ready" and not s.session.running


def test_dosing_in_portions_the_last_stable_weight_is_the_dose() -> None:
    """Like espresso (D323): the last stable weight in the range counts - a
    first portion under ``dose_min`` is none, a second one that stands is the
    dose, a later addition replaces it. A pour needs the timer (ADR 0065)."""
    s = Stream()
    s.weigh(5.0)
    s.hold(3.0)
    assert s.state()["dose"] is None
    for _ in range(10):  # 10 g in a second
        s.w += 1.0
        s.frame()
    s.hold(3.5)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    for _ in range(20):  # 2 g more
        s.w += 0.1
        s.frame()
    s.hold(3.5)
    assert s.state()["dose"] == pytest.approx(17.0, abs=0.1)
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["dose"] == pytest.approx(17.0, abs=0.1)
    assert state["water"] == pytest.approx(45.0, abs=0.5)


def test_a_slow_gentle_pour_with_the_timer_runs_and_a_few_beans_more_move_the_dose() -> None:
    s = Stream()
    s.weigh()
    s.pour(12, 2.0)  # a very gentle pour: 6 s
    assert s.state()["phase"] == "running"
    assert s.session._run.t0 == pytest.approx(s.t_pour, abs=0.35)  # noqa: SLF001
    s = Stream()
    s.weigh()
    for _ in range(25):  # a few beans more, then it stands
        s.w += 0.1
        s.frame(2.0)
    s.hold(1.0)  # not yet stable: the last stable weight is still the dose
    assert s.state()["phase"] == "dose" and s.state()["dose"] == pytest.approx(15.0, abs=0.3)
    s.hold(3.5)
    assert s.state()["phase"] == "dose" and s.state()["dose"] == pytest.approx(17.5, abs=0.2)


def test_a_timer_pour_without_a_weighed_dose_uses_the_reference_dose() -> None:
    """D57: coffee weighed beforehand / the scale tared after filling."""
    s = Stream()
    s.hold(2.5, 0.0)
    state = s.state()
    assert state["phase"] == "ready" and state["dose"] is None
    s.pour(45, 7.5)  # the first pour presses the timer
    state = s.state()
    assert state["phase"] == "running" and state["dose_known"] is False
    assert state["dose"] == 15.0 and state["water"] == pytest.approx(45.0, abs=0.5)
    s.hold(5)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["dose_known"] is False and ended["dose"] == 15.0


def test_a_tare_after_the_dose_then_the_pour_keeps_the_measured_dose() -> None:
    s = Stream(TWO, doses=wide())
    s.weigh(32.0)
    s.hold(0.1, 0.0)  # tare
    s.hold(1.0)  # pours right after the tare, no plateau yet
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["dose_known"] is True
    assert state["dose"] == 32.0
    assert state["steps"][0]["target"] == pytest.approx(96.0, abs=0.06)
    assert state["water"] == pytest.approx(45.0, abs=0.5)


def test_a_dose_weighed_after_the_lookback_replaces_the_expired_one() -> None:
    # With no dose valid any more (the lookback is over) the next weighed one
    # is the dose; within it the last stable weight counts.
    s = Stream()
    s.weigh(15.0)
    s.hold(2.5, 0.0)
    s.t += 1801
    s.hold(2.5, 0.0)
    assert s.state()["dose"] is None
    s.weigh(20.0)
    assert s.state()["dose"] == 20.0 and s.state()["dose_source"] == "auto"


def test_a_kettle_set_down_is_no_start() -> None:
    s = Stream()
    s.weigh()
    s.w = 15.0 + 40.0  # the kettle touches the scale
    s.hold(0.3)
    s.hold(2.5, 15.0)
    assert s.state()["phase"] == "dose" and s.state()["dose"] == 15.0
    # A bump below the rise.
    s.hold(0.4, 17.0)
    s.hold(2.5, 15.0)
    assert s.state()["phase"] == "dose"
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running"


def test_a_few_beans_added_is_no_start() -> None:
    s = Stream()
    s.weigh(14.5)
    s.hold(3.5, 15.1)  # 0.6 g more, stable
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == pytest.approx(15.0, abs=0.4)
    assert not s.session.running


# ---------------------------------------------------- guidance while running


def test_one_and_done_as_meant() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    start = s.t_pour
    s.hold(10)
    state = s.state()
    assert state["phase"] == "running" and state["pour"] == 1 and state["pours"] == 3
    assert state["target"] == 45.0 and state["water"] == pytest.approx(45.0, abs=0.2)
    assert state["deviation"] == pytest.approx(0.0, abs=0.2)
    assert state["next_in"] == pytest.approx(30 - (s.t - start), abs=0.2)
    assert state["pour_start"] == 0.0
    assert [step["state"] for step in state["steps"]] == ["current", "pending", "pending"]
    # Second pour at 30 s by the clock, not by the weight.
    s.hold(30 - (s.t - start) + 0.2)
    state = s.state()
    assert state["pour"] == 2 and state["target"] == 90.0
    assert state["steps"][0]["state"] == "done"
    assert state["steps"][0]["end_weight"] == pytest.approx(45.0, abs=0.2)
    s.pour(45, 7.5)
    s.hold(60 - (s.t - start) + 0.2)
    state = s.state()
    assert state["pour"] == 3 and state["target"] == 225.0 and state["next_in"] is None
    s.pour(135, 9.5)
    state = s.state()
    assert state["water"] == pytest.approx(225.0, abs=0.5)
    s.hold(50)
    assert s.state()["elapsed"] > 120
    s.session.finish(s.t)
    done = s.state()
    assert done["phase"] == "done" and done["end_reason"] == "finish"
    assert done["window_state"] in ("within", "over")
    ended = s.session.take_ended()
    assert ended["dose"] == 15.0 and ended["water"] == pytest.approx(225.0, abs=0.5)
    assert ended["ratio"] == pytest.approx(15.0, abs=0.05)
    assert ended["duration"] == pytest.approx(done["elapsed"], abs=0.01)
    assert ended["time_window"] == {"min": 120.0, "max": 150.0}
    assert [p["n"] for p in ended["pours"]] == [1, 2, 3]
    assert [p["start"] for p in ended["pours"]] == [0.0, 30.0, 60.0]
    assert [p["target"] for p in ended["pours"]] == [45.0, 90.0, 225.0]
    # Actual starts: the first rise of each pour (the clock was at once; the
    # second and third pours were poured right at their time).
    assert ended["pours"][0]["actual_start"] == 0.0
    assert ended["pours"][1]["actual_start"] == pytest.approx(30.0, abs=1.0)
    assert ended["pours"][2]["actual_start"] == pytest.approx(60.0, abs=1.0)
    assert [p["end_weight"] for p in ended["pours"]][:2] == pytest.approx([45.0, 90.0], abs=0.5)
    assert ended["pours"][0]["flow_mean"] == pytest.approx(7.5, abs=0.3)
    assert ended["pours"][2]["flow_mean"] == pytest.approx(9.5, abs=0.3)
    assert s.session.take_ended() is None  # once
    assert 0 < len(ended["profile"]) <= pv.PROFILE_MAX_POINTS
    assert ended["profile"][0][0] <= 0.5 and ended["profile"][-1][1] == pytest.approx(225, abs=0.5)


def test_bloom_and_long_pauses_change_the_pour_by_time_only() -> None:
    """A bloom (the first pour stops far below its target and waits), the
    second pour comes at 30 s whatever the weight is."""
    s = Stream()
    s.weigh()
    s.pour(30, 7.5)  # short of 45 g
    start = s.t_pour
    s.hold(35 - (s.t - start))
    state = s.state()
    assert state["pour"] == 2 and state["target"] == 90.0
    assert state["deviation"] == pytest.approx(30 - 90, abs=0.3)
    assert state["steps"][0]["end_weight"] == pytest.approx(30.0, abs=0.3)
    # A pause of a minute inside the last pour: it still is the last pour.
    s.hold(60 - (s.t - start) + 0.1)
    s.pour(40, 9.5)
    s.hold(60)
    state = s.state()
    assert state["pour"] == 3 and state["phase"] == "running"


def test_pouring_over_shows_the_deviation_and_keeps_the_targets() -> None:
    s = Stream()
    s.weigh()
    s.pour(52, 8.0)
    s.hold(2)
    state = s.state()
    assert state["target"] == 45.0
    assert state["deviation"] == pytest.approx(7.0, abs=0.3)
    assert state["progress"] == 1.0
    assert state["total"] == 225.0 and [x["target"] for x in state["steps"]] == [45.0, 90.0, 225.0]
    # The next pour keeps its target; the final target stays fixed.
    s.hold(30 - (s.t - s.t_pour) + 0.2)
    state = s.state()
    assert state["pour"] == 2 and state["target"] == 90.0
    assert state["deviation"] == pytest.approx(52 - 90, abs=0.3)
    s.pour(60, 8.0)
    assert s.state()["deviation"] == pytest.approx(112 - 90, abs=0.5)  # over, shown
    s.hold(30)
    assert s.state()["steps"][-1]["target"] == 225.0


def test_there_is_no_verdict_on_the_pace_but_the_bands_stay() -> None:
    """1.1.0b3 (decision 0063): the pace is no longer rated (no ``flow_state``
    in any phase, whatever the stream does); the bands of a pour stay in the
    steps and in the state (they shape the target ramp a client draws)."""
    for rate, recipe in [(3.0, ONE), (7.0, ONE), (12.0, ONE), (5.0, TWO)]:
        s = Stream(recipe)
        s.weigh(recipe["dose"])
        assert "flow_state" not in s.state()  # ready / dose
        s.pour(36, rate)
        state = s.state()
        assert state["phase"] == "running" and "flow_state" not in state
        assert state["flow"] is not None
        assert (state["flow_min"], state["flow_max"]) == (
            state["steps"][0]["flow_min"], state["steps"][0]["flow_max"]
        )
        s.hold(3)
        s.session.finish(s.t)
        assert "flow_state" not in s.state() and s.state()["phase"] == "done"
    # The bands of One and Done's pours are still there.
    s = Stream()
    s.weigh()
    s.pour(10, 7.5)
    assert [(p["flow_min"], p["flow_max"]) for p in s.state()["steps"]][0] == (5.0, 10.0)
    # A pour without a band (Two and Done's second pour) has none, as before.
    s = Stream(TWO)
    s.weigh(30.0)
    s.pour(90, 5.0)
    s.hold(21 - (s.t - s.t_pour))
    assert s.state()["pour"] == 2 and s.state()["flow_min"] is None


def test_without_a_flow_sensor_the_flow_comes_from_the_weight() -> None:
    s = Stream(flow=False)
    s.weigh()
    s.pour(20, 7.0)
    state = s.state()
    assert state["flow"] == pytest.approx(7.0, abs=0.7)
    s = Stream(flow=False)
    s.weigh()
    s.pour(20, 3.0)
    assert s.state()["flow"] == pytest.approx(3.0, abs=0.5)
    # Standing still: a flow of 0 (derived).
    s.hold(3)
    assert s.state()["flow"] == pytest.approx(0.0, abs=0.3)
    s = Stream(flow=False)
    s.weigh()
    s.pour(40, 12.0)
    assert s.state()["flow"] == pytest.approx(12.0, abs=1.0)


def test_no_flow_at_all_is_no_flow() -> None:
    """One frame (or frames too close) give nothing to derive a flow from."""
    session = pv.PourSession()
    session.configure(config())
    session.feed(1000.0, 15.0, None)
    session.start_manual(1000.0, 15.0)
    session.tick(1005.1)  # the countdown ends: the run begins
    session.feed(1005.2, 15.5, None)
    state = session.state(1005.3)
    assert state["phase"] == "running" and state["flow"] is None


# ---------------------------------------------------- the scale misbehaves


def test_scale_tared_during_the_run_steps_the_curve_down() -> None:
    """1.1.0b5: the graph is the scale's weight (like an espresso). A tare in
    the run is a step down; the result is the most water that stood (D520), so
    water poured after the tare that never gets above it does not raise it."""
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.hold(5)
    s.w = 0.0  # tare: the scale shows 0 with the dripper and the water on it
    s.hold(0.1)
    assert s.state()["water"] == pytest.approx(-15.0, abs=0.2)  # 0 g on the scale - the 15 g dose
    s.hold(30 - (s.t - s.t_pour) + 0.5)
    s.pour(45, 7.5)
    s.hold(1)
    state = s.state()
    assert state["water"] == pytest.approx(30.0, abs=0.5)  # 45 g on the scale - the 15 g dose
    assert state["pour"] == 2 and state["phase"] == "running"
    assert state["steps"][1]["actual_start"] is None  # not over the 45 g that stood
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["water"] == pytest.approx(45.0, abs=0.5)
    assert ended["pours"][0]["end_weight"] == pytest.approx(45.0, abs=0.5)


def test_lost_link_mid_run_goes_on_by_the_clock_and_resumes() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.session.connection(s.t, False)
    state = s.state()
    assert state["phase"] == "running" and state["signal"] is False
    start = s.t_pour
    # 40 s without the scale: the clock ran, the second pour is current.
    s.t += 40
    s.session.tick(s.t)
    state = s.state()
    assert state["pour"] == 2 and state["flow"] is None
    assert state["elapsed"] == pytest.approx(s.t - start, abs=0.2)
    # Back: the weight is read again, the run is the same.
    s.session.connection(s.t, True)
    s.w = 15.0 + 60.0
    s.hold(1.0)
    state = s.state()
    assert state["phase"] == "running" and state["signal"] and state["water"] == pytest.approx(60.0, abs=0.1)
    assert s.session.take_ended() is None


def test_lost_link_for_good_ends_the_run_with_what_there_is() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.hold(5)
    last = s.t
    s.session.connection(s.t, False)
    s.t += pv.PARK_SECONDS - 1
    s.session.tick(s.t)
    assert s.state()["phase"] == "running"
    s.t += 2
    s.session.tick(s.t)
    state = s.state()
    assert state["phase"] == "done" and state["end_reason"] == "lost"
    ended = s.session.take_ended()
    assert ended["end_reason"] == "lost" and "discard" not in ended
    assert ended["water"] == pytest.approx(45.0, abs=0.3)
    assert ended["duration"] == pytest.approx(last - s.t_pour, abs=0.2)


def test_timer_stop_ends_only_a_timer_that_ran() -> None:
    s = Stream()
    s.weigh()
    s.session.start_manual(s.t, s.w)  # the Brew switch, the timer never ran
    s.hold(5.5)
    s.pour(45, 7.5)
    s.session.timer(s.t, False)  # a stop with no run of the timer before
    assert s.state()["phase"] == "running"
    s.session.timer(s.t, True)
    s.hold(8)
    s.session.timer(s.t, False)
    state = s.state()
    assert state["phase"] == "done" and state["end_reason"] == "timer"
    # The scale's timer reset clears the shown result.
    s.session.timer(s.t, False, reset=True)
    assert s.state()["phase"] == "ready"


def test_a_short_run_is_not_kept() -> None:
    s = Stream()
    s.weigh()
    s.pour(25, 8.0)  # D58: a pour that goes on (more than 2.5 s)
    s.hold(1)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["discard"] == "too_short"
    state = s.state()
    # A discarded run does not use up the weighed dose (D323).
    assert state["phase"] == "dose" and state["discarded"] == "too_short"
    # Enough time but hardly any water.
    s = Stream()
    s.weigh()
    s.session.start_manual(s.t, s.w)
    s.pour(4, 2.0)  # 4 g < the 5 g minimum
    s.hold(8)
    s.session.finish(s.t)
    assert s.session.take_ended()["discard"] == "low_yield"


def test_a_forgotten_run_ends() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.t += pv.MAX_RUN
    s.session.tick(s.t)
    assert s.state()["end_reason"] == "timeout"


# ------------------------------------------------------ the Brew switch


def test_manual_start_with_and_without_a_dose() -> None:
    s = Stream()
    s.weigh()
    assert s.session.start_manual(s.t, 15.0) is True
    state = s.state()  # the countdown first (D321), the brew time after it
    assert state["phase"] == "dose" and state["countdown"] is True
    assert s.session.start_source == "switch"
    assert s.session.start_manual(s.t, 15.0) is True  # counting already: nothing new
    s.hold(5.2)
    state = s.state()
    assert state["phase"] == "running" and state["dose_known"] is True and state["water"] == 0.0
    assert s.session.start_source == "switch"
    assert s.session.start_manual(s.t, 15.0) is False  # runs already
    s = Stream()  # no dose weighed: the reference dose, water from the weight now
    s.hold(2, 250.0)  # an unusual cup
    s.session.start_manual(s.t, s.w)
    s.hold(5.2)
    s.pour(30, 6.0)
    state = s.state()
    assert state["dose_known"] is False and state["dose"] == 15.0
    assert state["water"] == pytest.approx(30.0, abs=0.3)
    s.hold(1)
    s.session.finish(s.t, pv.END_SWITCH)
    ended = s.session.take_ended()
    assert ended["dose_known"] is False and ended["end_reason"] == "switch"


def test_not_a_pour_over_session_is_idle() -> None:
    session = pv.PourSession()
    assert session.state(0.0) == {"phase": "idle"} and not session.engaged
    session.feed(0.0, 15.0, None)  # nothing happens
    assert session.start_manual(0.0, 15.0) is False
    session.configure(config())
    assert session.engaged
    session.configure(None)
    assert session.state(1.0) == {"phase": "idle"}


# ------------------------------------------------------------ scaling


@pytest.mark.parametrize("recipe, dose, targets", [
    (ONE, 16.0, [48.0, 96.0, 240.0]),
    (ONE, 12.0, [36.0, 72.0, 180.0]),
    (TWO, 32.0, [96.0, 165.3, 218.7, 480.0]),
    (TWO, 28.0, [84.0, 144.7, 191.3, 420.0]),
])
def test_both_built_in_recipes_scale_with_the_measured_dose(recipe, dose, targets) -> None:
    s = Stream(recipe, doses=wide())
    s.weigh(dose)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == dose
    assert [step["target"] for step in state["steps"]] == pytest.approx(targets, abs=0.06)
    assert state["total"] == pytest.approx(dose * 15.0)
    s.pour(25, 7.0)  # D58: a pour that goes on
    state = s.state()
    assert state["phase"] == "running" and state["target"] == pytest.approx(targets[0], abs=0.06)
    # Times do not scale.
    assert [step["start"] for step in state["steps"]] == [p["start"] for p in recipe["pours"]]


def test_ratio_override_sets_the_final_target() -> None:
    s = Stream(ONE, ratio=16.5)
    s.weigh()
    assert s.state()["total"] == pytest.approx(247.5)
    assert s.state()["steps"][-1]["target"] == pytest.approx(247.5)
    s.pour(25, 7.0)
    assert s.state()["phase"] == "running"
    # A running pour keeps the recipe it began with: a new one waits.
    s.session.configure(config(ONE, ratio=14.0))
    assert s.state()["total"] == pytest.approx(247.5)
    s.pour(10, 7.0)
    s.session.finish(s.t + 5)
    assert s.session.take_ended()["total"] == pytest.approx(247.5)
    # ... and applies after it.
    s.session.reset()
    s.weigh()
    assert s.state()["total"] == pytest.approx(210.0)


# --------------------------------------------------------- after the end


def test_the_result_stays_until_the_cup_is_lifted() -> None:
    s = Stream()
    one_and_done(s)
    assert s.state()["phase"] == "done"
    s.hold(5)  # nothing changes it
    assert s.state()["phase"] == "done"
    s.hold(1, 0.0)  # lifted
    assert s.state()["phase"] == "ready"
    # Another recipe clears it too.
    s = Stream()
    one_and_done(s)
    s.session.configure(config(TWO))
    assert s.state()["phase"] == "ready" and s.state()["recipe"] == "Two and Done"


def test_a_run_survives_a_reload() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.hold(10)
    exported = s.session.export(s.t)
    assert exported is not None
    import json
    exported = json.loads(json.dumps(exported))
    other = pv.PourSession()
    assert other.restore(exported, s.t) is True
    other.configure(config())
    assert other.running
    other.connection(s.t + 1, True)
    other.feed(s.t + 1, s.w + 7.5, 7.5)
    state = other.state(s.t + 1)
    assert state["phase"] == "running" and state["water"] == pytest.approx(52.5, abs=0.3)
    assert state["elapsed"] == pytest.approx(s.t + 1 - s.t_pour, abs=0.2)
    assert pv.PourSession().restore({"x": 1}, 0.0) is False


def test_the_profile_is_bounded() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    for _ in range(25):  # 25 minutes at 10 Hz
        s.hold(60)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert len(ended["profile"]) <= pv.PROFILE_MAX_POINTS
    assert ended["profile"][-1][0] >= ended["duration"] - 10
