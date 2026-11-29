"""Pour-over flow on profiles (1.1.0b2, T3): targets are the profile's shares
of the final water, the scale's glitches are no tare and no water (real
water-test history of 2026-11-29 and synthetic variants), no "too slow" after
the target (F3-1), the pouring ends within 3 g of the final target (F3-2 /
D123), the brew profile is named in the state and the result."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from custom_components.coffee_assistant import pourover as pv
from custom_components.coffee_assistant.pourover_profiles import BUILTIN_PROFILES, run_config
from test_pourover_flow import ONE, TWO, Stream

FIXTURE = Path(__file__).parent / "fixtures" / "pourover_watertest_2026-11-29.json"


def stream(recipe=ONE, **kw) -> Stream:
    """A stream whose session runs ``recipe`` as it is (the flow tests'
    ``config`` keeps only the fields they use: no profile name)."""
    s = Stream(recipe, **kw)
    s.session.configure(copy.deepcopy(recipe))
    return s


# -------------------------------------------------- targets from the shares


@pytest.mark.parametrize(
    ("profile", "ref", "dose", "ratio"),
    [
        (BUILTIN_PROFILES[1], 30.0, 22.5, 16.3),  # rounding the reference target first gave 73.3
        (BUILTIN_PROFILES[1], 30.0, 26.7, 15.5),  # ... and 142.6
        (BUILTIN_PROFILES[1], 30.0, 30.0, None),
        (BUILTIN_PROFILES[0], 15.0, 17.3, 16.5),
        (BUILTIN_PROFILES[0], 18.5, 12.1, None),  # reference = middle of the range
    ],
)
def test_targets_are_share_times_measured_dose_times_ratio(profile, ref, dose, ratio) -> None:
    recipe = run_config(profile, ref, ratio)
    s = stream(recipe)
    s.weigh(dose)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == dose
    used = profile["ratio"] if ratio is None else ratio
    assert [step["target"] for step in state["steps"]] == [
        round(p["share"] * dose * used, 1) for p in profile["pours"]
    ]
    assert state["total"] == round(dose * used, 1)


def test_a_dose_that_was_not_weighed_uses_the_reference_dose() -> None:
    """D57: tared, then pouring: the water counts against the reference."""
    recipe = run_config(BUILTIN_PROFILES[0], 18.5, 16.0)
    s = stream(recipe)
    s.session.set_prepared(True)
    s.hold(3.0, 0.0)
    s.pour(40, 8.0)
    state = s.state()
    assert state["phase"] == "running" and state["dose"] == 18.5
    assert state["dose_known"] is False
    assert [step["target"] for step in state["steps"]] == [59.2, 118.4, 296.0]


# --------------------------------------------------- the brew profile named


def test_the_brew_profile_is_named_in_the_state_and_the_result_and_survives_a_reload() -> None:
    s = stream(run_config(BUILTIN_PROFILES[0], 15.0, recipe="Morning"))
    s.weigh()
    s.pour(45, 7.5)
    state = s.state()
    assert state["recipe"] == "Morning"
    assert (state["profile_name"], state["profile_id"]) == ("One and Done", "builtin_one_and_done")
    other = pv.PourSession()
    assert other.restore(s.session.export(s.t), s.t + 1)
    assert other.state(s.t + 1)["profile_name"] == "One and Done"
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["recipe"] == "Morning" and ended["profile_name"] == "One and Done"
    assert ended["profile_id"] == "builtin_one_and_done"
    assert isinstance(ended["profile"], list)  # the curve keeps its key
    # No recipe: the profile alone.
    s = stream(run_config(BUILTIN_PROFILES[1], 30.0))
    s.weigh(30.0)
    assert s.state()["recipe"] is None and s.state()["profile_name"] == "Two and Done"


# --------------------------------------------- a glitch is no tare, no water


def _poured(s: Stream, grams: float = 45) -> float:
    s.weigh()
    s.pour(grams, 7.5)
    s.hold(3)
    return s.state()["water"]


def test_a_single_frame_that_springs_back_is_neither_tare_nor_water() -> None:
    """Water test 2026-11-29: -257 g between 39.4 and 39.4 g."""
    s = Stream()
    before = _poured(s)
    level = s.w
    s.frame()
    s.w = level - 257.0
    s.frame()
    s.w = level
    s.hold(3)
    state = s.state()
    assert state["water"] == pytest.approx(before, abs=0.2)
    assert max(point[1] for point in s.session.profile_points()) < before + 1
    s.session.finish(s.t)
    assert s.session.take_ended()["tares"] == 0


def test_a_glitch_of_several_frames_also_springs_back_and_a_finish_inside_it_is_clean() -> None:
    s = Stream()
    before = _poured(s)
    level = s.w
    s.w = level - 90.0
    for _ in range(6):  # 0.6 s
        s.frame()
    s.w = level + 1.0
    s.hold(2)
    assert s.state()["water"] == pytest.approx(before + 1.0, abs=0.2)
    s.w = level - 90.0
    s.frame()
    s.frame()
    s.session.finish(s.t)  # ends inside a drop that has not lasted yet
    ended = s.session.take_ended()
    assert ended["tares"] == 0 and ended["water"] == pytest.approx(before + 1.0, abs=0.3)


def test_a_real_tare_to_zero_keeps_the_water_and_counts() -> None:
    s = Stream()
    before = _poured(s)
    s.w = 0.0
    s.hold(0.3)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)  # not yet known
    s.hold(5)  # a tick settles it although no frame changes (a change-only source)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)
    s.pour(10, 5.0)
    s.hold(1)
    assert s.state()["water"] == pytest.approx(before + 10, abs=0.3)
    s.session.finish(s.t)
    assert s.session.take_ended()["tares"] == 1


def test_a_tare_in_the_middle_of_a_pour_lands_a_few_grams_up_and_counts() -> None:
    """Water test 2026-11-29: 114.1 -> 15.4 g while pouring."""
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.hold(30 - (s.t - s.t_pour))
    s.pour(40, 8.0)
    before = s.state()["water"]
    s.w = 6.0  # the scale zeroes, a few g are on it by the next reading
    s.pour(10, 8.0)
    s.hold(2)
    state = s.state()
    # The pour that lands with the tare (the first ~1 g) is not counted.
    assert state["water"] == pytest.approx(before + 10, abs=1.5)
    s.session.finish(s.t)
    assert s.session.take_ended()["tares"] == 1


def test_a_drop_that_stays_somewhere_else_is_not_water_but_no_tare() -> None:
    s = Stream()
    before = _poured(s)
    s.w -= 20.0
    s.hold(3)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)
    s.session.finish(s.t)
    assert s.session.take_ended()["tares"] == 0


def _replay(recipe, frames, *, tick=0.25, prepared=True) -> pv.PourSession:
    """A change-only source (the sensor's state history): frames when the
    weight changes, the clock ticks between."""
    session = pv.PourSession()
    session.frames_expected = False
    session.configure(copy.deepcopy(recipe))
    session.set_prepared(prepared)
    base, nxt = 1000.0, 1000.0
    for t, w in frames:
        while nxt < base + t:
            session.tick(nxt)
            nxt += tick
        session.feed(base + t, w, None)
    return session


def _water_test() -> list[list[float]]:
    return json.loads(FIXTURE.read_text())["frames"]


@pytest.mark.parametrize("recipe", [ONE, run_config(BUILTIN_PROFILES[0], 15.0, 16.0, 90.0)])
def test_the_real_water_test_history_counts_its_water_once(recipe) -> None:
    """Two tares (88.5 -> 0, 114.1 -> 15.4) and one reading of -257 g that
    sprang back: 88.5 + 114.1 + (39.5 - 15.4) = 226.6 g poured, not 523."""
    frames = _water_test()
    session = _replay(recipe, frames)
    assert session.phase == "running"
    state = session.state(1000.0 + frames[-1][0])
    assert state["water"] == pytest.approx(226.6, abs=0.6)
    session.finish(1000.0 + frames[-1][0])
    ended = session.take_ended()
    assert ended["tares"] == 2
    assert max(point[1] for point in ended["profile"]) < 230


def test_the_glitch_at_any_place_of_the_history_changes_nothing() -> None:
    """A reading of -300 g that is gone 0.2 s later, inserted into the water
    test (also right after a tare and inside a pour; change-only source: the
    next state is the weight back)."""
    frames = _water_test()
    clean = [f for f in frames if f[1] != -257.0]
    at = frames[-1][0]
    for recipe in (ONE, TWO):
        expected = _replay(recipe, clean).state(1000.0 + at)["water"]
        for after in (100, 110, 126, 136, 140, 150):
            index = next(i for i, f in enumerate(clean) if f[0] >= after)
            t, w = clean[index - 1]
            glitched = clean[:index] + [[t + 0.1, -300.0], [t + 0.3, w]] + clean[index:]
            session = _replay(recipe, glitched)
            water = session.state(1000.0 + at)["water"]
            assert water == pytest.approx(expected, abs=0.1), (recipe["name"], after)


# ----------------------------------------------- F3-1: no "too slow" after


def _to_the_last_pour(s: Stream) -> None:
    s.weigh()
    s.pour(45, 7.5)
    s.hold(30 - (s.t - s.t_pour))
    s.pour(45, 7.5)
    s.hold(60 - (s.t - s.t_pour))


def _verdicts(s: Stream, grams: float, rate: float) -> list[tuple[float, str | None]]:
    seen = []
    for _ in range(round(grams / (rate / 10))):
        s.w += rate / 10
        s.frame(rate)
        state = s.state()
        seen.append((state.get("water", 0.0), state.get("flow_state")))
    return seen


def test_the_thinning_stream_after_the_target_is_not_too_slow() -> None:
    s = Stream()
    _to_the_last_pour(s)
    _verdicts(s, 130, 9.5)  # to 220 g, in the band
    tail = _verdicts(s, 12, 2.0)  # the kettle is set down: 2 g/s, below 9 g/s
    before = [v for water, v in tail if water < 225]
    after = [v for water, v in tail if water >= 225]
    assert after and "slow" not in after
    assert "slow" in before, "below the target the verdict stays"
    # A pour that is too fast keeps saying so after the target.
    s = Stream()
    _to_the_last_pour(s)
    _verdicts(s, 130, 9.5)
    fast = _verdicts(s, 20, 16.0)
    assert [v for water, v in fast if water >= 227][-1] == "fast"


def test_no_too_slow_after_the_target_of_an_earlier_pour_either() -> None:
    s = Stream()
    s.weigh()
    _verdicts(s, 40, 7.5)
    tail = _verdicts(s, 8, 1.5)
    assert "slow" not in [v for water, v in tail if water >= 45]


# --------------------------------------- F3-2 / D123: the pouring has ended


def _paused_at(total_water: float, recipe=ONE, quiet: float = 1.5) -> Stream:
    s = Stream(recipe)
    _to_the_last_pour(s)
    _verdicts(s, total_water - s.state()["water"], 9.5)
    s.hold(quiet)
    return s


@pytest.mark.parametrize(("water", "ended"), [(226.0, True), (225.0, True), (222.2, True),
                                              (221.0, False), (200.0, False)])
def test_a_pause_within_3_g_under_the_final_target_ends_the_pouring(water, ended) -> None:
    state = _paused_at(water).state()
    assert state["target"] == 225.0 and state["flow_state"] is None
    assert state["pour_end"] is ended


def test_the_pouring_ends_only_after_a_second_without_flow_and_never_early() -> None:
    s = _paused_at(223.0, quiet=0.5)
    assert s.state()["pour_end"] is False
    s.hold(1.0)
    assert s.state()["pour_end"] is True
    s.w += 3.0  # water again
    for _ in range(5):
        s.frame(9.5)
        s.w += 0.95
    assert s.state()["pour_end"] is False


def test_a_pause_in_an_earlier_pour_is_no_end_of_pouring() -> None:
    s = Stream()
    s.weigh()
    s.pour(43, 7.5)  # 2 g under the first target, not the last pour
    s.hold(2)
    state = s.state()
    assert state["pour"] == 1 and state["pour_end"] is False


def test_the_end_of_pouring_for_another_profile_and_a_change_only_source() -> None:
    recipe = run_config(BUILTIN_PROFILES[1], 30.0)
    s = Stream(recipe)
    s.weigh(30.0)
    s.pour(100, 6.0)
    s.hold(20 - (s.t - s.t_pour))
    s.pour(100, 6.0)
    s.hold(40 - (s.t - s.t_pour))
    s.pour(100, 6.0)
    s.hold(60 - (s.t - s.t_pour))
    s.pour(148, 9.0)  # 448 of 450
    s.hold(0.3)
    assert s.state()["pour_end"] is False
    s.session.frames_expected = False
    # A source that writes only on change sends nothing while the water rests.
    later = s.t + 4.0
    state = s.session.state(later)
    assert state["target"] == 450.0 and state["pour_end"] is True
