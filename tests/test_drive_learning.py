"""The learned strength of the drive (decision 0094): what a stored brew says about it
(``flow_model.drive_result``) and how it moves (``DriveStrength``). No Home Assistant needed.

The strength is judged by the flow soon after the drive against the flow it settles at, both as a
share of the pump model's flow, so a short pull followed by a falling flow target counts too.
"""

from __future__ import annotations

import importlib
import inspect
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_flow_feedforward import Rig, _flow, _power, _profile  # noqa: E402
from throttle_sim import pf  # noqa: E402,F401  (the import path of the pure modules)

fm = importlib.import_module("coffee_pure.flow_model")

TARGET = 4.0
A = 8.0  # g/s: the pump model's flow at full power and 0 bar
BAR = 1.0  # the line pressure of the synthetic brews
START = 2.0  # s: the drive starts
END = 3.0  # s: ... and ends
CUP_LAG = 2.0  # s: how the cup of the synthetic brews follows the pump


def params() -> "fm.FlowParams":
    return fm.FlowParams(a=A)


def shot(pull: float = 3.0, fall: float = 10.0, seconds: float = 20.0, to: float = 2.0):
    """The pump's power and the model flow: the drive (100 %), ``pull`` s at the target flow,
    then a flow going to ``to`` g/s over ``fall`` s (0: at once)."""

    def wanted(t: float) -> float:
        if t < START:
            return 0.0
        if t < END:
            return 100.0
        since = t - START - pull
        share = min(1.0, max(0.0, since / fall)) if fall else float(since >= -1e-9)
        return params().power_for(TARGET + (to - TARGET) * share, BAR)

    power = [[i / 10, round(wanted(i / 10), 2)] for i in range(int(seconds * 10) + 1)]

    def model(t: float) -> float:
        return params().flow(wanted(t), BAR) if t >= END else TARGET

    return power, model


def curve(
    cup, pull: float = 3.0, fall: float = 10.0, seconds: float = 20.0, level: float = 1.0,
    to: float = 2.0, lag: float = CUP_LAG,
) -> list:
    """The stored weight curve (about 3 frames per second): ``cup(dt)`` is the flow as a share of
    the model's, ``dt`` s after the drive started; ``level`` the steady share (pump model)."""
    _, model = shot(pull, fall, seconds, to)
    lagged, weight, out = TARGET, 0.0, []
    for i in range(int(seconds * 100) + 1):
        t = i / 100
        lagged += (model(max(t, END)) - lagged) * (1.0 - math.exp(-0.01 / lag))
        flow = level * lagged * cup(t - START)
        weight += flow / 100
        if i % 30 == 0:
            out.append([t, round(weight, 1), round(flow, 1)])
    return out


def rising(first: float, peak: float | None = None):
    """The cup share after the drive: nothing for 0.8 s, then up to ``first`` at 2 s; from there
    in a straight line to 1.0 at 7 s. ``peak``: up to it at 2.5 s, back to 1.0 at 5 s."""

    def cup(dt: float) -> float:
        if dt < 0.8:
            return 0.0
        top, at, back = (peak, 2.5, 5.0) if peak else (first, 2.0, 7.0)
        if dt < at:
            return top * (dt - 0.8) / (at - 0.8)
        hold = 3.0 if peak else at
        if dt < hold:
            return top
        return 1.0 if dt >= back else top + (1.0 - top) * (dt - hold) / (back - hold)

    return cup


FITS = rising(1.0)
SLOW = rising(0.45)
OVER = rising(1.0, peak=1.4)


def record(
    drive: dict | None = None, pull: float = 3.0, fall: float = 10.0, to: float = 2.0, **extra
) -> dict:
    power, _ = shot(pull, fall, to=to)
    return {
        "controlled": True,
        "flow_drives": [
            {"phase": 0, "start": START, "end": END, "reason": "filled", "target": TARGET, **(drive or {})}
        ],
        "phases": [[START, 0, None, None], [START + pull, 1, None, "flow"], [20.0, 1, None, "end"]],
        "flow_model": {"params": {"a": A, "slope": 0.065, "gamma": 1.0, "f_m": 0.0,
                                  "s_lo": 1.0, "s_hi": 1.0, "s_vlo": 1.0, "trim": 1.0}},
        "power": power,
        **extra,
    }


PRESSURE = [[i / 10, BAR] for i in range(201)]


def learn(rec: dict, points: list, duration: float = 20.0, pressure=PRESSURE):
    args = (rec, points, duration)
    if "pressure" in inspect.signature(fm.drive_result).parameters:
        return fm.drive_result(*args, pressure)
    return fm.drive_result(*args)


def result(cup, drive: dict | None = None, pull: float = 3.0, fall: float = 10.0, **kwargs):
    level = kwargs.pop("level", 1.0)
    return learn(record(drive, pull, fall, **kwargs), curve(cup, pull, fall, level=level))


def tau_after(got) -> float:
    strength = fm.DriveStrength()
    if got is not None:
        strength.update(got)
    return strength.tau


UP = fm.DRIVE_TAU_CAUTIOUS + fm.DRIVE_STEP_UP


# ------------------------------------------------------------------ the short pull


@pytest.mark.parametrize("pull", [2.8, 3.0, 4.0, 5.0], ids=["exit", "3 s", "4 s", "5 s"])
def test_a_short_pull_that_reaches_its_plateau_at_once_keeps_the_strength(pull: float) -> None:
    """The recorded case: the flow sits a little under the target and stays there, the drive fits."""
    got = result(FITS, pull=pull, level=0.88)
    assert got is not None and tau_after(got) == fm.DRIVE_TAU_CAUTIOUS


@pytest.mark.parametrize("pull", [2.8, 3.0, 5.0], ids=["exit", "3 s", "5 s"])
def test_a_flow_that_rises_slowly_after_the_drive_makes_it_stronger(pull: float) -> None:
    assert tau_after(result(SLOW, pull=pull)) == pytest.approx(UP)


@pytest.mark.parametrize("pull", [2.8, 3.0, 5.0], ids=["exit", "3 s", "5 s"])
def test_a_peak_that_falls_back_makes_it_weaker(pull: float) -> None:
    assert tau_after(result(OVER, pull=pull)) < fm.DRIVE_TAU_CAUTIOUS


@pytest.mark.parametrize("pull", [8.0, 14.0])
@pytest.mark.parametrize(("cup", "direction"), [(FITS, 0), (SLOW, 1), (OVER, -1)], ids=["fits", "slow", "over"])
def test_a_long_phase_is_judged_the_same_way(pull: float, cup, direction: int) -> None:
    change = tau_after(result(cup, pull=pull)) - fm.DRIVE_TAU_CAUTIOUS
    assert (change > 0) - (change < 0) == direction


def test_a_drive_past_the_target_is_weaker_even_if_the_flow_stays_high() -> None:
    def cup(dt: float) -> float:
        return 0.0 if dt < 0.8 else min(1.3, 1.3 * (dt - 0.8))

    assert tau_after(result(cup, pull=8.0)) < fm.DRIVE_TAU_CAUTIOUS


@pytest.mark.parametrize("level", [0.75, 1.33], ids=["model 25 % high", "model 25 % low"])
def test_a_wrong_pump_model_is_no_reason_for_a_stronger_drive(level: float) -> None:
    """A model 25 % off shifts both windows: a drive that fits does not rise."""
    bands = {"lo": {"s": 6.0, "scale": 6.0 * level, "q": 6.0 / A, "wq": 0.0, "vq": 0.0}}
    rec = record(flow_model={"params": record()["flow_model"]["params"], "bands": bands})
    got = learn(rec, curve(FITS, level=level))
    assert got is not None and tau_after(got) == fm.DRIVE_TAU_CAUTIOUS


def test_a_cup_already_past_the_target_never_makes_the_drive_stronger() -> None:
    got = result(SLOW, level=1.6)
    assert tau_after(got) <= fm.DRIVE_TAU_CAUTIOUS


def test_scale_glitches_change_nothing() -> None:
    """Two frames of about -102 g, as recorded."""
    points = curve(FITS)
    for i in (16, 19):
        points[i] = [points[i][0], -102.0, points[i][2]]
    assert learn(record(), points) == learn(record(), curve(FITS))


@pytest.mark.parametrize("frame", [13, 16, 20, 25])
def test_one_bumped_frame_moves_nothing(frame: int) -> None:
    points = curve(FITS)
    points[frame] = [points[frame][0], points[frame][1] + 2.0, points[frame][2]]  # pump vibration
    assert tau_after(learn(record(), points)) == fm.DRIVE_TAU_CAUTIOUS


def test_the_stored_flow_value_is_not_used() -> None:
    points = [[t, w, 0.0] for t, w, _ in curve(SLOW)]
    assert tau_after(learn(record(), points)) == pytest.approx(UP)


# ------------------------------------------------------------------ the dead band and the lag


def soon_share(share: float):
    """The cup runs at ``share`` of the model until the window "soon" is over, then at the model."""
    return lambda dt: 0.0 if dt < 0.8 else share if dt < 4.5 else 1.0


@pytest.mark.parametrize(
    ("share", "level", "direction"),
    [(0.8, 1.0, 1), (0.93, 1.0, 0), (1.07, 0.85, 0), (1.2, 0.85, -1)],
    ids=["clearly lower", "a little lower", "a little higher", "clearly higher"],
)
def test_the_dead_band(share: float, level: float, direction: int) -> None:
    """``level`` 0.85 keeps the peak of the higher ones under the target: the ratio alone speaks."""
    got = result(soon_share(share), level=level)
    change = tau_after(got) - fm.DRIVE_TAU_CAUTIOUS
    assert got is not None and (change > 0) - (change < 0) == direction


def test_the_cup_is_allowed_to_lag_behind_a_lower_next_phase() -> None:
    """The flow is still on its way down to 2 g/s while "later" is read."""
    got = learn(record(pull=4.5, fall=0.0), curve(FITS, pull=4.5, fall=0.0))
    assert got is not None and tau_after(got) == fm.DRIVE_TAU_CAUTIOUS


# ------------------------------------------------------------------ a next phase that needs more


@pytest.mark.parametrize("to", [5.6, 6.0, 8.0])
def test_a_much_higher_next_phase_ends_the_comparison(to: float) -> None:
    """A slow cup is still on its way there while "later" is read: that looks like a drive too strong."""
    assert learn(record(pull=4.5, fall=0.0, to=to), curve(FITS, pull=4.5, fall=0.0, to=to, lag=4.0)) is None


def test_a_little_higher_next_phase_does_not_end_the_comparison() -> None:
    assert learn(record(pull=4.5, fall=0.0, to=5.0), curve(FITS, pull=4.5, fall=0.0, to=5.0)) is not None


def test_the_flow_of_a_higher_next_phase_is_not_the_peak_of_the_drive() -> None:
    def cup(dt: float) -> float:
        return 0.0 if dt < 0.8 else 1.0 if dt < 4.5 else 1.12  # 4.8 g/s of the next phase: 5.4 in the cup

    got = learn(record(pull=4.5, fall=0.0, to=4.8), curve(cup, pull=4.5, fall=0.0, to=4.8))
    assert got is not None and got["excess"] == 0.0 and tau_after(got) == fm.DRIVE_TAU_CAUTIOUS


@pytest.mark.parametrize("to", [5.0, 6.0])
def test_a_higher_next_phase_before_the_flow_soon_is_read_says_nothing(to: float) -> None:
    assert learn(record(pull=2.0, fall=0.0, to=to), curve(FITS, pull=2.0, fall=0.0, to=to)) is None


def test_more_power_within_the_pull_is_not_a_higher_next_phase() -> None:
    """The slow correction raises the power of a weak pump: the brew still counts."""
    power = [[t, p * 1.2 if 4.0 <= t < 8.0 else p] for t, p in shot(pull=10.0)[0]]
    got = learn(record(pull=10.0, power=power), curve(SLOW, pull=10.0))
    assert tau_after(got) == pytest.approx(UP)


def test_the_raised_power_of_a_short_pull_is_not_a_higher_next_phase() -> None:
    """3 s of pull: the next, equal phase starts while "soon" is still read."""
    power = [[t, p * 1.2 if t >= END + 1.0 else p] for t, p in shot(pull=3.0, fall=0.0, to=4.0)[0]]
    assert learn(record(pull=3.0, power=power), curve(SLOW, pull=3.0, fall=0.0, to=4.0)) is not None


def targets(*flows: float) -> list:
    """The record's ``flow_phases``: the flow target of each phase."""
    return [{"phase": i, "target_flow": flow} for i, flow in enumerate(flows)]


def surge(pull: float, to: float, factor: float = 1.2, seconds: float = 1.5) -> list:
    """The power of a pull and a next phase at ``to``, in which the pump first delivers ``factor``
    of the pull's target (the pressure falls after a strong drive)."""
    change = START + pull
    return [
        [t, params().power_for(TARGET * factor, BAR) if change <= t < change + seconds else p]
        for t, p in shot(pull=pull, fall=0.0, to=to)[0]
    ]


@pytest.mark.parametrize("reason", ["filled", "device"])
@pytest.mark.parametrize("to", [2.0, 4.0], ids=["lower next", "equal next"])
def test_an_overshoot_counts_where_the_next_flow_phase_is_not_higher(reason: str, to: float) -> None:
    rec = record({"reason": reason}, pull=3.0, power=surge(3.0, to), flow_phases=targets(TARGET, to))
    got = learn(rec, curve(OVER, pull=3.0, fall=0.0, to=to))
    assert tau_after(got) < fm.DRIVE_TAU_CAUTIOUS


def test_a_record_without_flow_targets_takes_the_extra_power_for_a_higher_phase() -> None:
    rec = record(pull=3.0, power=surge(3.0, 2.0))
    assert learn(rec, curve(FITS, pull=3.0, fall=0.0, to=2.0)) is None


def test_a_higher_phase_after_a_lower_one_still_counts() -> None:
    power = [
        [t, params().power_for(6.0, BAR) if t >= START + 3.5 else p] for t, p in shot(pull=3.0, fall=0.0)[0]
    ]
    rec = record(
        pull=3.0, power=power, flow_phases=targets(TARGET, 2.0, 6.0),
        phases=[[START, 0, None, None], [START + 3.0, 1, None, None], [START + 3.5, 2, None, None]],
    )
    assert learn(rec, curve(FITS, pull=3.0, fall=0.0, to=6.0)) is None


# ------------------------------------------------------------------ an overshoot before a higher phase


def early(share: float):
    """The cup passes the model flow by ``share`` in the first 2 s after the drive started."""
    return lambda dt: 0.0 if dt < 0.5 else share if dt < 2.0 else 1.0


@pytest.mark.parametrize("reason", ["filled", "device"])
@pytest.mark.parametrize("flows", [targets(TARGET, 6.0), targets(TARGET)], ids=["higher flow", "pressure"])
def test_an_overshoot_before_a_higher_next_phase_makes_it_weaker(reason: str, flows: list) -> None:
    rec = record({"reason": reason}, pull=3.0, fall=0.0, to=6.0, flow_phases=flows)
    got = learn(rec, curve(early(1.5), pull=3.0, fall=0.0, to=6.0))
    assert got is not None and got["bound"] is False and tau_after(got) < fm.DRIVE_TAU_CAUTIOUS


def test_the_overshoot_is_seen_a_moment_into_the_next_phase() -> None:
    """2 s of pull: the flow of the first 2 s still shows half a second into the next phase."""
    rec = record(pull=2.0, fall=0.0, to=6.0, flow_phases=targets(TARGET, 6.0))
    got = learn(rec, curve(early(1.6), pull=2.0, fall=0.0, to=6.0))
    assert tau_after(got) < fm.DRIVE_TAU_CAUTIOUS


def test_the_flow_of_the_higher_phase_is_no_overshoot() -> None:
    def cup(dt: float) -> float:
        return 0.0 if dt < 0.8 else 1.0 if dt < 3.0 else 1.3

    rec = record(pull=3.0, fall=0.0, to=6.0, flow_phases=targets(TARGET, 6.0))
    assert learn(rec, curve(cup, pull=3.0, fall=0.0, to=6.0, lag=0.5)) is None


def test_an_overshoot_before_a_higher_phase_needs_a_pump_model_that_fits() -> None:
    bands = {"lo": {"s": 6.0, "scale": 6.0 * 1.4, "q": 6.0 / A, "wq": 0.0, "vq": 0.0}}
    rec = record(
        pull=3.0, fall=0.0, to=6.0, flow_phases=targets(TARGET, 6.0),
        flow_model={"params": record()["flow_model"]["params"], "bands": bands},
    )
    assert learn(rec, curve(early(1.5), pull=3.0, fall=0.0, to=6.0)) is None


def test_the_drives_own_power_shown_late_is_not_a_higher_next_phase() -> None:
    """The phase ends right after the drive and the measured power still shows 100 %."""
    power = [[t, 100.0 if END <= t < END + 0.5 else p] for t, p in shot(pull=1.1)[0]]
    assert learn(record(pull=1.1, power=power), curve(FITS, pull=1.1)) is not None


# ------------------------------------------------------------------ no verdict


def test_too_little_data_after_the_drive_teaches_nothing() -> None:
    assert learn(record(), curve(SLOW), duration=END + 4.0) is None
    assert learn(record(), [p for p in curve(SLOW) if p[0] < END + 4.0], duration=END + 4.0) is None


@pytest.mark.parametrize(
    ("first", "later"),
    [(0.6, 0.2), (1.0, 3.0), (0.45, 0.0)],
    ids=["choked puck", "a hand on the scale", "lifted cup"],
)
def test_a_flow_no_pump_model_describes_gives_no_verdict(first: float, later: float) -> None:
    def cup(dt: float) -> float:
        return 0.0 if dt < 0.8 else first if dt < 4.5 else later

    assert result(cup) is None


def test_a_pause_soon_after_the_pull_says_nothing_though_the_cup_still_runs() -> None:
    """The cup empties the puck for longer than the model: not a flow that is higher later."""
    got = learn(record(pull=4.0, fall=0.0, to=0.0), curve(FITS, pull=4.0, fall=0.0, to=0.0, lag=3.5))
    assert got is None


def test_a_brew_that_ends_early_in_the_later_window_says_nothing() -> None:
    assert learn(record(), curve(SLOW), duration=END + 5.0) is None  # 1.5 s of "later"


def test_an_overshoot_alone_counts_only_before_a_higher_phase() -> None:
    """Without one, a brew too short for the comparison says nothing."""
    assert learn(record(), curve(early(1.5)), duration=END + 4.0) is None


def test_the_next_drive_ends_the_comparison() -> None:
    second = {"phase": 1, "start": 7.0, "end": 8.0, "reason": "cap", "target": TARGET}
    rec = record()
    rec["flow_drives"].append(second)
    assert learn(rec, curve(SLOW)) is None


def test_of_two_drives_the_one_that_asks_for_the_weakest_strength_counts() -> None:
    rec = record(phases=[])
    rec["flow_drives"].append({**rec["flow_drives"][0], "target": 3.0})  # this flow passes 3 g/s
    assert tau_after(learn(rec, curve(FITS))) < fm.DRIVE_TAU_CAUTIOUS
    rec["flow_drives"].reverse()
    assert tau_after(learn(rec, curve(FITS))) < fm.DRIVE_TAU_CAUTIOUS


def test_a_gap_in_the_frames_still_gives_a_verdict() -> None:
    """Five frames over 1.2 s of the window "soon", as in a recorded brew."""
    def at(t: float) -> list:
        points = curve(SLOW, seconds=20.0)
        i = next(i for i, p in enumerate(points) if p[0] >= t)
        a, b = points[i - 1], points[i]
        return [t, round(a[1] + (b[1] - a[1]) * (t - a[0]) / (b[0] - a[0]), 2), 0.0]

    soon = END + 1.5
    points = [p for p in curve(SLOW) if not soon <= p[0] <= soon + 2.0]
    points = sorted(points + [at(soon + x) for x in (0.5, 0.8, 1.1, 1.5, 1.7)])
    assert tau_after(learn(record(), points)) == pytest.approx(UP)


def test_two_glitch_frames_in_a_row_change_nothing() -> None:
    points = curve(FITS)
    for i in (16, 17):
        points[i] = [points[i][0], -102.0, points[i][2]]
    assert learn(record(), points) == pytest.approx(learn(record(), curve(FITS)), abs=0.03)


def test_a_cup_past_the_target_is_no_reason_for_a_stronger_drive_with_a_model_that_is_off() -> None:
    level = 1.4
    bands = {"lo": {"s": 6.0, "scale": 6.0 * level, "q": 6.0 / A, "wq": 0.0, "vq": 0.0}}
    rec = record(flow_model={"params": record()["flow_model"]["params"], "bands": bands})
    got = learn(rec, curve(SLOW, level=level))
    assert got is not None and got["ratio"] < 0.8 and tau_after(got) == fm.DRIVE_TAU_CAUTIOUS


def test_a_following_pause_ends_the_comparison() -> None:
    power = [[t, p if t < 6.0 else 0.0] for t, p in shot()[0]]
    assert learn(record(power=power), curve(SLOW)) is None


@pytest.mark.parametrize(
    "drive",
    [{"reason": "cap"}, {"reason": "phase_end"}, {"reason": "sensor"}, {"reason": "brew_end"},
     {"reason": "device", "capped": True}, {"credited": True}, {"target": None}],
    ids=["cap", "phase end", "sensor", "brew end", "device under a cap", "line was full", "no target"],
)
def test_drives_that_say_nothing_about_their_strength(drive: dict) -> None:
    assert result(SLOW, drive) is None


@pytest.mark.parametrize("reason", ["filled", "device"])
def test_a_drive_ended_by_the_water_need_can_grow(reason: str) -> None:
    assert tau_after(result(SLOW, {"reason": reason})) == pytest.approx(UP)


@pytest.mark.parametrize("reason", ["pressure", "backstop"])
def test_a_drive_ended_otherwise_does_not_grow_but_can_shrink(reason: str) -> None:
    assert tau_after(result(SLOW, {"reason": reason})) == fm.DRIVE_TAU_CAUTIOUS
    assert tau_after(result(OVER, {"reason": reason})) < fm.DRIVE_TAU_CAUTIOUS


def test_uncontrolled_or_incomplete_brews_teach_nothing() -> None:
    assert learn(None, []) is None
    assert learn({**record(), "controlled": False}, curve(SLOW)) is None
    assert learn(record(), []) is None
    assert learn({"controlled": True, "phases": []}, curve(SLOW)) is None
    assert learn(record(flow_model=None), curve(SLOW)) is None  # no pump model
    assert learn(record(power=[]), curve(SLOW)) is None
    assert learn(record(), curve(SLOW), pressure=None) is None  # no sensor


def test_the_measured_power_is_preferred_to_the_commanded_one() -> None:
    commanded = [[t, 0.0] for t, _ in shot()[0]]
    assert learn(record(power=commanded, power_measured=shot()[0]), curve(SLOW)) is not None


# ------------------------------------------------------------------ the strength


def sample(ratio: float = 1.0, excess: float = 0.0, bound: bool = True) -> dict:
    return {"ratio": ratio, "excess": excess, "bound": bound}


def test_one_brew_moves_the_strength_by_one_bounded_step() -> None:
    strength = fm.DriveStrength()
    assert strength.tau == fm.DRIVE_TAU_CAUTIOUS
    strength.update(sample(excess=5.0))  # an outlier
    assert strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS - fm.DRIVE_STEP_DOWN)
    strength.update(sample(ratio=0.1))
    assert strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS - fm.DRIVE_STEP_DOWN + fm.DRIVE_STEP_UP)
    before = strength.tau
    strength.update(sample(ratio=0.95))  # about the same
    strength.update(sample(ratio=1.08))
    strength.update(sample(ratio=0.5, bound=False))  # more water would not have changed it
    assert strength.tau == before


def test_the_strength_has_hard_limits() -> None:
    strength = fm.DriveStrength()
    for _ in range(20):
        strength.update(sample(ratio=0.5))
    assert strength.tau == fm.DRIVE_TAU_MAX
    for _ in range(20):
        strength.update(sample(ratio=1.5))
    assert strength.tau == fm.DRIVE_TAU_MIN
    assert fm.DriveStrength.parse({"tau": 99}).tau == fm.DRIVE_TAU_MAX
    assert fm.DriveStrength.parse({"tau": "x"}) is None and fm.DriveStrength.parse(None) is None


def test_the_journal_takes_a_sample_back() -> None:
    journal = fm.drive_journal()
    for n, ratio in enumerate((0.5, 1.5, 0.5)):
        journal.add({"brew_id": f"b{n}", "start": None, **sample(ratio=ratio), "t": None})
    all_three = journal.replay().tau
    journal.remove("b1", None)
    assert journal.replay().tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS + 2 * fm.DRIVE_STEP_UP)
    assert journal.replay().tau > all_three
    again = fm.parse_drive_journal(journal.to_dict())
    assert again is not None and again.replay().tau == journal.replay().tau


def test_a_journal_of_the_old_rule_is_not_read_as_one_of_this() -> None:
    """1.7.0b1 stored ``excess`` alone: such entries are skipped."""
    stored = {"base": {"tau": 1.0, "count": 0}, "entries": [{"brew_id": "b", "start": None, "excess": 0.0}]}
    assert len(fm.parse_drive_journal(stored)) == 0


# ------------------------------------------------------------------ the run


@pytest.mark.parametrize("tau", [0.4, 2.0])
def test_a_run_drives_with_the_strength_it_is_given(tau: float) -> None:
    rig = Rig(_profile(_flow(2.0)), pressure=lambda t: 1.0, drive_tau=tau)
    rig.until(4.0)
    (drive,) = rig.run.flow_drives
    assert drive["tau"] == tau and rig.run._drive is None  # noqa: SLF001
    weak = Rig(_profile(_flow(2.0)), pressure=lambda t: 1.0, drive_tau=0.4)
    weak.until(4.0)
    assert drive["end"] - drive["start"] >= weak.run.flow_drives[0]["end"]


def test_the_record_marks_a_drive_whose_phase_cannot_be_followed_by_more_flow() -> None:
    rig = Rig(_profile(_flow(4.0, 3.0), _flow(2.0, 3.0)), pressure=lambda t: 1.0)
    rig.until(4.0)
    assert rig.run.flow_drives[0]["tail"] is True
    rig = Rig(_profile(_flow(4.0, 3.0), _power(100, 3.0)), pressure=lambda t: 1.0)
    rig.until(4.0)
    assert "tail" not in rig.run.flow_drives[0]
