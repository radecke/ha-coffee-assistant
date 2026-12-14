"""Flow controller 1.1.3b7 (decision 0068): the run-up after a pause, a flow
that still runs up at the phase start, the steady pair per recipe as the
start of a flow phase, the controller gain 0.85.

Pure tests (the profile run fed with frames like the integration does), then
the recipe store and the Home Assistant level.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf, tm  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def _profile(*phases) -> pf.Profile:
    return pf.parse_profile({"label": "T", "type": "pro", "phases": list(phases)})


def _flow(target: float, duration: float = 40.0) -> dict:
    return {"name": "Flow", "duration": duration, "pump": {"target": "flow", "flow": target}}


def _power(power: float, duration: float, name: str = "P") -> dict:
    return {"name": name, "duration": duration, "pump": power}


class Feed:
    """Frames every 0.25 s into a run; the weight is the integral of the
    flow; the power in effect follows the run's command at once."""

    def __init__(self, run: pf.ProfileRun, flow_fn, dt: float = 0.25) -> None:
        self.run = run
        self.flow_fn = flow_fn
        self.dt = dt
        self.t = 0.0
        self.w = 0.0
        self.power = 100.0
        self.jump = 0.0
        self.flow_shown = None  # override of the flow estimate
        self.commands: list[tuple[float, float]] = []
        run.update(0.0, 0.0, 0.0, self.power)

    def until(self, t_end: float) -> None:
        while self.t < t_end - 1e-9:
            self.t = round(self.t + self.dt, 6)
            q = self.flow_fn(self.t)
            self.w += q * self.dt
            shown = self.flow_shown(self.t) if self.flow_shown else q
            new = self.run.update(self.t, round(self.w + self.jump, 2), shown, self.power)
            if new is not None:
                self.power = new
                self.commands.append((self.t, new))

    def command_at(self, t: float) -> float | None:
        out = None
        for ct, p in self.commands:
            if ct <= t:
                out = p
        return out


def _ramp(start: float, slope: float, top: float):
    """No flow until ``start``, then a ramp of ``slope`` g/s^2 up to ``top``;
    4 g/s in the first second (the water that makes the first drops)."""

    def fn(t: float) -> float:
        if t <= 1.0:
            return 4.0
        if t < start:
            return 0.0
        return min(top, slope * (t - start))

    return fn


def _after_pause_run(target: float, **kw) -> pf.ProfileRun:
    prof = _profile(_power(100, 1), _power(0, 3, "Pause"), _flow(target))
    return pf.ProfileRun(
        prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(),
        full_flow=15.0, **kw,  # a pump with 15 g/s at 100 %: a target of 8 g/s is not at the limit
    )


# --------------------------------------------------------------------- gain


def test_gain_is_085_and_a_correction_follows_it() -> None:
    """One correction by hand: 50 %, flow 2.0 for a target of 2.4: a ratio of
    1 + 0.85 x (1.2 - 1) = 1.17 (0.7 gave 1.14)."""
    assert pf.FLOW_GAIN == 0.85
    prof = _profile(_flow(2.4))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel())
    r.drop_t, r.index, r.phase_start, r.flow_start = 0.0, 0, 0.0, 50.0
    r.command, r.last_change_t = 50.0, 0.0
    assert r._flow_control(prof.phases[0], 10.0, 20.0, 2.0, 50.0) == pytest.approx(58.5)  # noqa: SLF001
    # The other limits stay.
    assert (pf.FLOW_WAIT, pf.FLOW_STEP_MAX, pf.FLOW_TOLERANCE) == (3.5, 15.0, 0.1)


# --------------------------------------------------- run-up after a pause (a)


def test_after_a_pause_no_raise_while_the_flow_runs_up() -> None:
    """Target 8 g/s, the flow runs up at 0.6 g/s^2 from 4.0 s (the pause ends):
    far below the target and rising, so the power is held; as soon as 9 s
    after the phase start are over, it is raised."""
    r = _after_pause_run(8.0)
    feed = Feed(r, _ramp(4.0, 0.6, 20.0))
    feed.until(6.0)
    start_power = feed.power
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    feed.until(12.75)
    assert feed.power == start_power  # nothing after the start power
    feed.until(14.0)
    assert feed.power > start_power  # backstop: 9 s after the phase start (13.0 s)
    first_raise = min(t for t, p in feed.commands if p > start_power)
    assert 13.0 <= first_raise <= 13.0 + 0.3


def test_the_same_run_up_without_a_pause_is_corrected_at_once() -> None:
    """No pause before the flow phase: the run-up hold does not apply, the
    first correction comes FLOW_WAIT after the start power (7.5 s)."""
    prof = _profile(_power(100, 4), _flow(8.0))
    r = pf.ProfileRun(
        prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=15.0
    )
    feed = Feed(r, _ramp(1.5, 0.6, 20.0))
    feed.until(9.0)
    start = [c for c in feed.commands if c[0] >= 4.0 - 1e-9][0]
    assert r.flow_phases[0]["flow_unreliable"] == "running_up"
    raised = [c for c in feed.commands if c[0] > start[0] and c[1] > start[1]]
    assert raised and raised[0][0] == pytest.approx(start[0] + pf.FLOW_WAIT, abs=0.3)


def test_a_slow_run_up_is_not_flat_and_is_held_to_the_backstop() -> None:
    """1.1.4b1: 0.3 g/s^2 (0.9 g/s over the 3 s window) is no flat flow: the
    raise waits for the backstop, 9 s after the phase start (13.0 s). 1.1.3
    released it from 7.5 s (a slope below 0.5)."""
    r = _after_pause_run(8.0)
    feed = Feed(r, _ramp(4.0, 0.3, 20.0))
    feed.until(6.0)
    start_power = feed.power
    feed.until(12.75)
    assert feed.power == start_power
    feed.until(14.0)
    assert feed.power > start_power
    assert min(t for t, p in feed.commands if p > start_power) == pytest.approx(13.0, abs=0.3)


def test_the_hold_only_stops_a_raise_not_a_lowering() -> None:
    """A flow above the target that is still rising is lowered as usual."""
    r = _after_pause_run(1.0)
    feed = Feed(r, _ramp(4.0, 0.6, 20.0))
    feed.until(6.0)
    start_power = feed.power
    feed.until(9.0)
    assert feed.power < start_power


def test_too_few_frames_are_not_flat_the_backstop_releases() -> None:
    """A scale with a frame every 0.7 s gives 4 frames in 3 s: too few to call
    a flow flat (2 x PAIR_MIN_POINTS), so only the backstop releases."""
    r = _after_pause_run(8.0)
    feed = Feed(r, _ramp(4.0, 0.6, 20.0), dt=0.7)
    feed.until(6.0)
    start_power = feed.power
    feed.until(12.5)
    assert feed.power == start_power
    feed.until(14.0)
    assert feed.power > start_power


def test_the_hold_needs_fresh_frames_not_clock_ticks() -> None:
    r = _after_pause_run(8.0)
    feed = Feed(r, _ramp(4.0, 0.6, 20.0))
    feed.until(7.3)
    before = list(r._rise)  # noqa: SLF001
    r.update(7.4, 5.0, 2.0, feed.power, fresh=False)
    assert list(r._rise) == before  # noqa: SLF001


# ------------------------------- a flow that runs up at the phase start (Zusatz)


def _rising_at_start(rising: bool, recipe_pair=None, full_flow=5.4):
    prof = _profile(_power(100, 6), _flow(3.0))
    r = pf.ProfileRun(
        prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(),
        full_flow=full_flow, recipe_pair=recipe_pair,
    )

    def fn(t):
        if t <= 1.0:
            return 0.0
        # Rising 0.8 g/s^2 up to 4.8 g/s at 6 s, or a plateau of 4.8 from 2 s on.
        return min(4.8, 0.8 * (t - 1.0)) if rising else (4.8 if t > 2.0 else 0.0)

    feed = Feed(r, fn)
    feed.until(6.0)
    return r, feed


def test_a_flow_that_still_runs_up_is_no_base_for_the_start_power() -> None:
    r, feed = _rising_at_start(True)
    entry = r.flow_phases[0]
    assert entry["flow_unreliable"] == "running_up"
    assert entry["source"] == pf.FLOW_START_FULL  # Flow at 100 %, not measured_flow
    assert entry["start_power"] == pytest.approx(3.0 / 5.4 * 100, abs=1.0) or entry["start_floored"]


def test_a_steady_flow_is_the_base_as_before() -> None:
    r, _ = _rising_at_start(False)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_MEASURED and entry["flow_unreliable"] is None


# ----------------------------------------------------- start order and pair


def _start(pair, *, rising=False, full_flow=5.4, pump_min=0.0, model_min=None, target=2.8, pause=True):
    prof = (
        _profile(_power(100, 1), _power(0, 4, "Pause"), _flow(target))
        if pause
        else _profile(_power(100, 6), _flow(target))
    )
    r = pf.ProfileRun(
        prof, pump_min=pump_min, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(),
        full_flow=full_flow, recipe_pair=pair, model_min=model_min,
    )
    if pause:
        r.update(0.0, 0.0, 0.0, 100.0)
        r.update(1.0, 0.0, 0.0, 100.0)
        r.update(1.5, 0.0, 0.0, 0.0)
        r.update(5.0, 0.0, 0.0, 0.0)
        assert r.index == 2
    return r


def test_after_a_pause_the_recipe_pair_is_the_start() -> None:
    """(70 %, 3.5 g/s): 2.8 g/s is 70 x 2.8 / 3.5 = 56 %; no floor of half."""
    r = _start((70.0, 3.5))
    entry = r.flow_phases[0]
    assert entry["source"] == "recipe_pair" and entry["start_power"] == 56.0
    assert entry["start_floored"] is False and entry["flow_unreliable"] is None
    assert set(entry) == {
        "phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable",
    }
    # A target far below: no floor (Flow at 100 % would give at least 50 %).
    r = _start((70.0, 3.5), target=0.7)
    assert r.flow_phases[0]["start_power"] == 14.0 and r.flow_phases[0]["start_floored"] is False
    assert _start(None, target=0.7).flow_phases[0]["start_floored"] is True


def test_the_pair_rests_on_the_model_minimum_and_the_pump_minimum() -> None:
    """Physical power 70 %, F 10, F_m 0: 2.8 / 3.5 of 70 = 56 % physical (on the
    model's axis from 0); with F_m = F = 10: 10 + 0.8 x 60 = 58 %."""
    assert _start((70.0, 3.5), pump_min=10.0, model_min=0.0).flow_phases[0]["start_power"] == 56.0
    assert _start((70.0, 3.5), pump_min=10.0).flow_phases[0]["start_power"] == 58.0


def test_without_a_pair_the_old_fallbacks_stay() -> None:
    assert _start(None).flow_phases[0]["source"] == "full_flow"
    assert _start(None, full_flow=None).flow_phases[0]["source"] == "previous"
    assert _start(None, full_flow=None).flow_phases[0]["start_power"] == 100.0


@pytest.mark.parametrize(
    "pair", [(0.0, 3.5), (70.0, 0.1), (100.0, 2.837), (150.0, 3.0), (70.0, -1.0)]
)
def test_an_unusable_pair_is_ignored(pair) -> None:
    r = _start(pair)
    assert r.recipe_pair is None and r.flow_phases[0]["source"] == "full_flow"


def test_a_reliable_measured_flow_comes_before_the_pair() -> None:
    r, _ = _rising_at_start(False, recipe_pair=(70.0, 3.5))
    assert r.flow_phases[0]["source"] == pf.FLOW_START_MEASURED


def test_a_running_up_flow_takes_the_pair_before_flow_at_100() -> None:
    r, _ = _rising_at_start(True, recipe_pair=(70.0, 3.5))
    entry = r.flow_phases[0]
    assert entry["flow_unreliable"] == "running_up" and entry["source"] == "recipe_pair"
    assert entry["start_power"] == 3.0 / 3.5 * 70.0 or abs(entry["start_power"] - 60.0) <= 1.0


def test_the_pair_is_the_start_with_the_start_sequence_unknown_then_value() -> None:
    """The run gets None frames first (the scale reports ``unknown``), then
    values: the flow phase after the pause still starts from the pair."""
    r = _start(None)  # same sequence, built by hand below
    prof = _profile(_power(100, 1), _power(0, 4, "Pause"), _flow(2.8))
    r = pf.ProfileRun(
        prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), recipe_pair=(70.0, 3.5)
    )
    for t in (0.0, 0.5, 1.0, 1.5):
        r.update(t, None, None, 100.0 if t < 1.5 else 0.0)
    for t in (2.0, 3.0, 4.0, 5.0):
        r.update(t, 0.0, 0.0, 0.0)
    assert r.flow_phases[0]["source"] == "recipe_pair"


# -------------------------------------------------------------- steady pair


def _flow_run(flow_fn, *, flow_shown=None, jump_at=None, jump=0.0, command=60.0, until=30.0):
    """A flow phase of 3 g/s whose power is held at ``command`` (the
    controller is switched off by a tolerance of all errors) and the flow
    ``flow_fn``; returns the run."""
    prof = _profile(_power(100, 6), _flow(3.0, 100.0))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4)
    feed = Feed(r, flow_fn)
    feed.flow_shown = flow_shown
    feed.until(6.0)
    return r, feed


def _hold(feed: Feed, run: pf.ProfileRun) -> None:
    """Keep the pump at one power for the test: the controller's changes are
    not applied (the power in effect stays)."""
    feed.power = 60.0


def test_a_steady_flow_gives_a_pair_and_a_falling_or_rising_one_does_not() -> None:
    def run_with(fn):
        prof = _profile(_power(100, 6), _flow(3.0, 100.0))
        r = pf.ProfileRun(
            prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4
        )
        feed = Feed(r, fn)
        t = 0.0
        while t < 30.0:
            t = round(t + 0.25, 6)
            feed.until(t)
            feed.power = 60.0  # the pump stays at 60 % (tested: the pair, not the controller)
            r.command = 60.0
            r.last_change_t = 0.0 if t < 6.5 else r.last_change_t
        return r

    def steady(t):
        return 4.0 if t <= 3.0 else 3.0

    assert run_with(steady).steady_pair.value is not None
    power, flow = run_with(steady).steady_pair.value
    assert power == 60.0 and flow == pytest.approx(3.0, abs=0.01)
    # Rising throughout: no pair.
    assert run_with(lambda t: 4.0 if t <= 1.0 else 0.4 * (t - 1.0)).steady_pair.value is None


def test_the_pair_is_not_taken_from_a_falling_flow() -> None:
    """Only a falling flow after the phase start (the washout of a puck at 0.5 g/s^2):
    |slope| > 0.3, so no pair."""
    prof = _profile(_power(100, 6), _flow(3.0, 100.0))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4)
    feed = Feed(r, lambda t: 6.0 if t <= 6.0 else max(0.6, 6.0 - 0.5 * (t - 6.0)))
    t = 0.0
    while t < 16.0:
        t = round(t + 0.25, 6)
        feed.until(t)
        feed.power = 60.0
    assert r.steady_pair.value is None


def test_a_weight_jump_of_the_timer_key_makes_no_pair() -> None:
    """A step of +3.5 g (the timer key of the scale) in a steady flow; the
    flow estimate shows 6 g/s for 2 s. For FLOW_WAIT after the jump no pair
    forms, and the pair taken before stays what it was (3 g/s)."""
    prof = _profile(_power(100, 6), _flow(3.0, 100.0))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4)
    feed = Feed(r, lambda t: 4.0 if t <= 3.0 else 3.0)
    t = 0.0
    values = {}
    while t < 24.0:
        t = round(t + 0.25, 6)
        if abs(t - 16.0) < 1e-6:
            feed.jump = 3.5
            feed.flow_shown = lambda tt: 6.0 if tt < 18.0 else 3.0
        feed.until(t)
        feed.power = 60.0
        r.last_change_t = 0.0 if t < 7.0 else r.last_change_t
        values[t] = r.steady_pair.value
    before = values[15.75]
    assert before is not None and before[1] == pytest.approx(3.0, abs=0.01)
    for tt in (16.25, 17.0, 18.0, 19.0, 19.5):
        assert values[tt] == before, tt  # no new pair in the 3.5 s after the jump
    assert values[24.0][1] == pytest.approx(3.0, abs=0.3)  # steady again afterwards


def test_a_power_change_in_the_last_wait_makes_no_pair() -> None:
    prof = _profile(_power(100, 6), _flow(3.0, 100.0))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4)
    feed = Feed(r, lambda t: 4.0 if t <= 3.0 else 3.0)
    feed.until(6.1)
    # The controller changed the power now: nothing steady for 3.5 s.
    r.command, r.last_change_t = 55.0, 6.1
    feed.power = 55.0
    feed.until(9.5)
    assert r.steady_pair.value is None
    feed.until(11.0)
    assert r.steady_pair.value is not None and r.steady_pair.value[0] == 55.0


def test_a_pair_needs_the_first_drops_and_a_flow_phase() -> None:
    prof = _profile(_power(100, 20))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel())
    Feed(r, lambda t: 3.0).until(15.0)
    assert r.steady_pair.value is None  # a power phase: no pair


def test_the_steady_pair_of_the_real_brew_is_taken_from_settled_stretches() -> None:
    """The stored brew of 2026-12-03 through the integration's signal path:
    the flow estimate falls from the ramp and settles slowly (powers of
    86 / 72 / 58 % held 3.5 s each). Every pair that forms is a power of the
    brew's own trace and a flow in the range the scale showed."""
    from throttle_sim import sm

    data = json.loads((FIXTURES / "flow_phase_new_profile_2026-12-03.json").read_text())
    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    offset = data["relay_offset"]
    r = pf.ProfileRun(
        _profile(*data["profile_phases"]), pump_min=data["pump_min"],
        grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=data["full_flow"],
    )
    power = 100.0
    r.update(0.0, None, None, power)  # the start sequence: nothing known yet
    seen = []
    for t, w, _f in data["frames"]:
        for ft, fw, shift in filt.feed(t + offset, w):
            new = r.update(ft, fw, est.feed(ft, fw, shift), power)
            if new is not None:
                power = new
            if r.steady_pair.value not in seen and r.steady_pair.value is not None:
                seen.append(r.steady_pair.value)
    assert seen, "the brew has settled stretches"
    stored = {p for _t, p in data["stored_power"]}
    for p, q in seen:
        assert p in stored and 1.0 < q < 6.5, (p, q)


# ----------------------------------------------------------------- the store


def test_steady_pair_slope_helper() -> None:
    assert tm.ls_slope([(0.0, 1.0), (1.0, 3.0), (2.0, 5.0)]) == pytest.approx(2.0)
    assert tm.ls_slope([(0.0, 1.0)]) is None
    assert tm.ls_slope([(1.0, 1.0), (1.0, 2.0)]) is None


# ------------------------------------------------- fix round 1 (review)


def _v_flow(t: float) -> float:
    """3 g/s, a fall to 1 g/s (the rest of the water after a pause), then the
    run-up back to 3 g/s: a valley, one slope up and one down."""
    if t <= 2.0:
        return 3.0
    if t <= 4.0:
        return 3.0 - (t - 2.0)
    return min(3.0, 1.0 + (t - 4.0))


def test_a_valley_is_no_steady_pair() -> None:
    """K7: the least-squares slope over any 2 s window around the bottom of a
    valley is ~0, but it is no steady flow. At 5 s the window [3, 5] is the
    symmetric V (mean ~1.5 g/s): 60 % delivers about 3 g/s here."""
    pair = tm.SteadyPair()
    t = 0.0
    while t < 12.0:
        t = round(t + 0.25, 6)
        pair.observe(t, _v_flow(t), 60.0, True)
        if 2.5 < t < 7.0:
            assert pair.value is None or pair.value[1] > 2.4, (t, pair.value)
    # The flow is steady again at 3 g/s from 6 s: after the span is flat, a pair forms.
    assert pair.value is not None and pair.value[1] == pytest.approx(3.0, abs=0.05)


def test_a_valley_is_no_steady_pair_in_a_run() -> None:
    prof = _profile(_power(100, 6), _flow(3.0, 100.0))
    r = pf.ProfileRun(prof, grid=tm.PowerGrid(0.0, 100.0, 1.0), model=tm.ThrottleModel(), full_flow=5.4)
    feed = Feed(r, lambda t: 4.0 if t <= 3.0 else _v_flow(t - 6.0))
    t = 0.0
    while t < 12.6:
        t = round(t + 0.25, 6)
        feed.until(t)
        feed.power = 60.0
        r.command, r.last_change_t = 60.0, 0.0
    # Valley from 8 to 10 s of the shot: nothing before the flow is flat again.
    assert r.steady_pair.value is None


@pytest.mark.parametrize("slope", [0.25, -0.25])
def test_a_creeping_flow_is_no_steady_pair(slope) -> None:
    """A flow that creeps slower than 0.3 g/s^2 (lag x2: 1.3 -> 2.3 g/s in
    4 s) changes by more than 0.8 g/s over the span: no pair."""
    pair = tm.SteadyPair()
    t = 0.0
    while t < 8.0:
        t = round(t + 0.25, 6)
        pair.observe(t, 2.0 + slope * 4.0 * (t / 4.0) - slope * 4.0 + 1.0, 74.0, True)
    assert pair.value is None
    # The same level but flat: a pair.
    for k in range(40):
        pair.observe(8.0 + k * 0.25, 2.0, 74.0, True)
    assert pair.value == (74.0, pytest.approx(2.0))


@pytest.mark.parametrize(
    ("pair", "pump_min", "model_min", "used"),
    [
        ((12.0, 1.0), 10.0, None, False),  # 2 % of the model's range
        ((10.0, 1.0), 10.0, None, False),  # at the model's zero flow
        ((24.0, 1.0), 10.0, None, True),  # 15.6 %
        ((12.0, 1.0), 10.0, 0.0, True),  # with Flow at pump minimum the model has flow there
        ((10.0, 1.0), 10.0, 0.0, True),
        ((35.0, 3.0), 40.0, None, False),  # below the pump minimum: no flow in the model
    ],
)
def test_a_pair_at_the_model_minimum_is_not_a_base(pair, pump_min, model_min, used) -> None:
    """S1: without Flow at pump minimum the model has ~0 flow at the pump
    minimum; a pair (12 %, 1.0 g/s) gave a start of 16 % for 3 g/s (need
    ~50 %). Such a pair is dropped: the next fallback."""
    r = _start(pair, pump_min=pump_min, model_min=model_min, target=3.0)
    entry = r.flow_phases[0]
    if used:
        assert entry["source"] == "recipe_pair" and r.recipe_pair == pair
    else:
        assert r.recipe_pair is None and entry["source"] == "full_flow"
        assert entry["start_power"] >= pump_min + 0.5 * (100.0 - pump_min) - 1.0
    assert tm.usable_pair(pair, model_min if model_min is not None else pump_min) == (
        pair if used else None
    )


def test_usable_pair_limits() -> None:
    assert tm.usable_pair(None, 0.0) is None
    assert tm.usable_pair((50.0, 0.1), 0.0) is None  # no flow
    assert tm.usable_pair((0.0, 3.0), 0.0) is None
    assert tm.usable_pair((150.0, 3.0), 0.0) is None
    assert tm.usable_pair((100.0, 3.0), 0.0) is None  # 1.4.0b3: never at the upper limit
    assert tm.usable_pair((99.5, 3.0), 0.0) == (99.5, 3.0)
    assert tm.usable_pair((50.0, 3.0), 0.0) == (50.0, 3.0)
