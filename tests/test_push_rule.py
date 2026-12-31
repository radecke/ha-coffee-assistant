"""A short push on the cup or scale after the pump cut is not the yield
(1.6.0b3): the coffee in the cup only gets more, so a weight that goes back
says the more was a hand, not coffee. Weight that stays counts as before."""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from conftest import stored_brews  # noqa: E402
from custom_components.coffee_assistant import analysis  # noqa: E402
from custom_components.coffee_assistant.brew import (  # noqa: E402
    brew_metrics,
    evaluated_points,
    jump_index,
    jump_index_b2,
)
from custom_components.coffee_assistant.brew_files import BrewFiles  # noqa: E402
from custom_components.coffee_assistant.brews import _correct  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN, EVENT_BREW_COMPLETED  # noqa: E402
from scale_sim import Scale  # noqa: E402
from test_brew_history import _curve_key, _seed, _ws  # noqa: E402
from test_brew_lift_yield import T0, Feeder  # noqa: E402
from test_integration import PLUG, _auto_shot, _setup, _setup_autostop  # noqa: E402
from test_jump_rule import _result, _start, _stored  # noqa: E402

CUT = 27.0
SETTLED = 50.0


def _weight(t: float) -> float:
    """An espresso shot to the cut at 27 s (47.5 g), then 2.5 g of drips."""
    if t <= CUT:
        return max(0.0, (t - 8) * 2.5)
    return min(SETTLED, 47.5 + (t - CUT) * 1.25)


def _curve(*tail: float, step: float = 0.5, until: float = 31.0) -> list[list[float]]:
    """The shot sampled every ``step`` s up to ``until``, then ``tail``."""
    points = [
        [round(i * step, 2), round(_weight(i * step), 1), 2.5 if 8 < i * step <= CUT else 0.0]
        for i in range(int(until / step) + 1)
    ]
    return points + [
        [round(until + step * (i + 1), 2), w, 0.0] for i, w in enumerate(tail)
    ]


def _yield(curve: list) -> float:
    return evaluated_points(curve, CUT)[-1][1]


S = SETTLED
CASES = {
    # A push that is let go, in one step and over several samples.
    "back": ([S, S + 8, S + 8, S], S),
    "back over several": ([S, S + 3, S + 6, S + 9, S + 9, S + 6, S + 3, S], S),
    "several pushes": ([S, S + 8, S, S + 20, S + 1, S, S + 45, S], S),
    "single sample": ([S, S + 30, S], S),
    # Stays on the scale: counts, as before.
    "stays": ([S, S + 8, S + 8, S + 8], S + 8),
    "stays, then pushed": ([S + 8, S + 8, S + 30, S + 8], S + 8),
    # Leads into the lift of the cup.
    "into lift": ([S, S, S + 8, S + 12, -200.0, -200.0], S),
    "into lift by a jump": ([S, S, S + 20, S + 40, S + 95, S + 95], S),
    "released, then lifted": ([S, S + 8, S, -200.0, -200.0], S),
    "into lift, half off first": ([S, S, S + 8, 20.0, -200.0], S),
    "half off, then lifted": ([S, S, 32.0, -200.0, -200.0], S),
    # Dropped readings stay harmless.
    "lone below zero": ([S, -9.0, S, S], S),
    "lone lower": ([S, 30.0, S, S], S),
    "lone shallow": ([S, S - 8, S, S], S),
}


@pytest.mark.parametrize("step", [0.1, 0.5, 1.0, 2.0])
@pytest.mark.parametrize("case", CASES)
def test_the_yield_of_a_pushed_cup(case: str, step: float) -> None:
    tail, expected = CASES[case]
    assert _yield(_curve(*tail, step=step)) == expected


@pytest.mark.parametrize("step", [0.1, 0.5, 1.0])
@pytest.mark.parametrize("case", ["back", "several pushes", "single sample"])
def test_metrics_do_not_see_a_push(case: str, step: float) -> None:
    pushed = _curve(*CASES[case][0], step=step)
    assert brew_metrics(evaluated_points(pushed, CUT)) == brew_metrics(_curve(step=step))


@pytest.mark.parametrize("step", [0.1, 0.5, 1.0])
def test_a_push_while_it_still_drips(step: float) -> None:
    curve = _curve(step=step)
    for point in curve:
        if 28.0 <= point[0] < 29.0:
            point[1] += 10.0
    counted = evaluated_points(curve, CUT)
    assert counted[-1][1] == SETTLED and max(p[1] for p in counted) == SETTLED


def test_a_curve_without_a_push_counts_whole() -> None:
    for curve in (_curve(), _curve(S + 0.3, S - 0.4, S), _curve(S - 3), _curve(S + 8)):
        assert evaluated_points(curve, CUT) is curve
    assert evaluated_points(_curve(S + 8, S), None)[-2][1] == S + 8


def test_no_recorded_curve_is_judged_differently() -> None:
    """Every curve recorded in the repo: the same lift and the same points as
    1.6.0b2 saw them."""
    found = []

    def walk(node: Any, brew_time: Any = None) -> None:
        if isinstance(node, dict):
            brew_time = node.get("duration", brew_time)
            for key in ("profile", "stored_profile"):
                points = node.get(key)
                if isinstance(points, list) and points and isinstance(points[0], list):
                    found.append((points, brew_time))
            for value in node.values():
                walk(value, brew_time)
        elif isinstance(node, list):
            for value in node:
                walk(value, brew_time)

    for path in sorted((Path(__file__).parent / "fixtures").glob("*.json")):
        walk(json.loads(path.read_text()))
    assert len(found) > 20
    for points, duration in found:
        # Every possible brew time, the stored one among them.
        times = {duration} | {points[-1][0] * k / 10 for k in range(3, 10)}
        for time in times - {None}:
            assert jump_index(points, time) == jump_index_b2(points, time), time
            index = jump_index(points, time)
            assert evaluated_points(points, time) == points[:index], time


# ------------------------------------------- real coffee is never taken back

FAST_CUT_G = 40.0  # a 5 g/s shot: the weight at the pump cut
DRIPS = 7.5


def _fast(t: float) -> float:
    if t <= CUT:
        return max(0.0, FAST_CUT_G - (CUT - t) * 5.0)
    return FAST_CUT_G + DRIPS * (1 - math.exp(-(t - CUT) / 1.5))


def _lifted(lift: float, ramp: float = 0.3, step: float = 0.1) -> list[list[float]]:
    """The fast shot, its cup taken off within ``ramp`` s from ``lift``."""
    points = []
    for i in range(int((lift + 6) / step)):
        t = round(i * step, 2)
        weight = _fast(t)
        if t > lift:
            weight -= min(1.0, (t - lift) / ramp) * (weight + 60)
        points.append([t, round(weight, 1), 0.0])
    return points


@pytest.mark.parametrize("step", [0.1, 0.5, 1.0])
@pytest.mark.parametrize("after", [2.5, 5.0])
def test_drips_right_before_a_lift_are_coffee(after: float, step: float) -> None:
    curve = _lifted(CUT + after, step=step)
    true = max(p[1] for p in curve)
    assert _yield(curve) == true and true > FAST_CUT_G + 5


@pytest.mark.parametrize("lift", [29.5, 32.0])
def test_a_fast_shot_keeps_its_drips(lift: float) -> None:
    """The timer runs on over the lift: yield and stored curve have it all."""
    feeder = Feeder()
    feeder.tracker.pump_cut = lambda start: CUT
    curve = _lifted(lift)
    for t, weight, _ in curve:
        feeder.sample(T0 + t, weight, int(t))
    feeder.status(T0 + lift + 4, False)
    feeder.advance(feeder.t + 10)
    (result,) = feeder.results
    # The curve keeps the last sample of each bucket: a tenth below the top.
    true = pytest.approx(max(p[1] for p in curve), abs=0.15)
    assert result.yield_g == true
    assert max(p[1] for p in result.profile) == true


@pytest.mark.parametrize("step", [0.1, 0.5])
def test_a_cup_half_off_above_the_weight_at_the_cut(step: float) -> None:
    """More than at the cut, but less than the cup held: not coffee."""
    drips = S + 4.5
    curve = _curve(drips, drips, drips, drips, step=step)
    end = curve[-1][0]
    curve += [[end + step, 48.0, 0.0], [end + 2 * step, -200.0, 0.0]]
    assert _yield(curve) == drips


@pytest.mark.parametrize("after", [-200.0, 332.2], ids=["lift", "cup swap"])
def test_a_dropped_reading_before_a_lift_takes_nothing(after: float) -> None:
    curve = _curve(*[S] * 20, step=0.1)
    end = curve[-1][0] + 0.1
    for point in curve:
        if point[0] == pytest.approx(end - 3.1, abs=0.01):
            point[1] = -9.0
    curve += [[end, after, 0.0], [end + 0.1, after, 0.0]]
    assert _yield(curve) == S


def test_a_dropped_reading_at_the_cut_does_not_cost_the_brew() -> None:
    """A 5 g/s shot at 1 Hz: the reading at the cut is the dropped one, and
    the next one looks like a jump from a second before. Nothing to take
    back to: what would remain is the dropped reading."""
    weights = [20.0, 25.0, 30.0, 35.0, -9.0, 45.0, -200.0]
    curve = [[23.0 + i, w, 0.0] for i, w in enumerate(weights)]
    assert _yield(curve) == 45.0


def test_weight_that_came_in_a_gap_counts() -> None:
    """Without samples just before, nothing says it was a hand."""
    curve = _curve(until=31.0)
    curve += [[40.0, S + 8, 0.0], [40.5, S + 8, 0.0], [41.0, -200.0, 0.0]]
    assert _yield(curve) == S + 8


@pytest.mark.parametrize(
    "tail",
    [
        # Noise below the weight at the cut: no floor for what came before.
        (S + 4.5, S + 4.5, 44.5, 44.5, S + 4.5),
        # One dropped reading: the same.
        (S + 4.5, S + 4.5, 47.0, S + 4.5),
    ],
)
def test_what_is_no_push(tail: tuple) -> None:
    curve = _curve(*tail)
    assert evaluated_points(curve, CUT) is curve


# ------------------------------------------------------------------ tracker


def _feed(tail: list, cut: float | None, stop: float, after: tuple = ()) -> Feeder:
    """The shot on the tracker: ``tail`` is [(t, weight)] after the drips, the
    scale timer counts on until ``stop``; ``after`` comes after the stop."""
    feeder = Feeder()
    feeder.tracker.pump_cut = lambda start: cut
    for i in range(310):
        feeder.sample(T0 + i / 10, round(_weight(i / 10), 1), int(i / 10))
    for t, weight in tail:
        feeder.sample(T0 + t, weight, int(min(t, stop)))
    feeder.status(T0 + stop, False)
    for t, weight in after:
        feeder.sample(T0 + t, weight, int(stop))
    feeder.advance(feeder.t + 10)
    return feeder


def _held(start: float, *weights: float) -> list[tuple[float, float]]:
    return [(round(start + 0.3 * i, 2), w) for i, w in enumerate(weights)]


@pytest.mark.parametrize("cut", [CUT, None])
def test_a_push_between_cut_and_timer_stop(cut: float | None) -> None:
    feeder = _feed(_held(31, S + 8, S + 8, S, S, S, S, S, S, S, S), cut, stop=34.0)
    (result,) = feeder.results
    assert result.yield_g == S and result.duration == pytest.approx(34.0, abs=0.1)
    assert result.profile[-1][1] == S
    if cut is not None:
        assert max(p[1] for p in result.profile) == S + 8  # stored as recorded


def test_a_push_let_go_after_the_cut_long_before_the_timer_stop() -> None:
    """The scan for a lift starts near the timer stop: the weight it compares
    with is the one at the pump cut, not the pushed one it starts in."""
    tail = [(31 + i / 10, S + 8) for i in range(50)] + _held(36.1, *[S] * 8)
    (result,) = _feed(tail, CUT, stop=37.0).results
    assert result.yield_g == S and result.profile[-1][0] > 37


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ((S + 8, S + 8, S, S), S),
        ((S + 8, S + 8, S + 8, S + 8), S + 8),
        ((S, S + 8, S + 12, -200.0), S),
        ((S + 8, 20.0, -200.0), S),
        ((-200.0,), S),
    ],
)
@pytest.mark.parametrize("cut", [CUT, None])
def test_a_push_in_the_tail_of_a_scale_that_still_sends(
    cut: float | None, after: tuple, expected: float
) -> None:
    feeder = _feed([], cut, stop=31.0, after=tuple(_held(31.3, *after)))
    assert [r.yield_g for r in feeder.results] == [expected]
    assert feeder.results[0].profile[-1][1] == expected


def test_a_continued_brew_after_a_jump() -> None:
    """The points a continuation builds on end before the jump: the cup put
    back and the timer started again is the same brew, not a new one."""
    feeder = _feed(_held(31, *[332.2] * 14), CUT, stop=35.2)
    for i, t in enumerate((36.0, 36.5, 37.0, 38.2, 39.4, 40.6)):
        feeder.sample(T0 + t, S + i / 2, 35 + (i > 1) * (i - 1))
    feeder.status(T0 + 41.0, False)
    feeder.advance(T0 + 60)
    first, second = feeder.results
    assert second.updated and second.start == first.start
    assert max(p[1] for p in second.profile) < 60


# ------------------------------------------------------------------- history


PUSHED = _curve(S, S + 8, S + 8, S)
PUSHED_END = _curve(S, S + 8, S + 8)


async def test_a_new_brew_with_a_push(
    hass: HomeAssistant, entry, clock, hass_ws_client
) -> None:
    events = []
    hass.bus.async_listen(EVENT_BREW_COMPLETED, lambda e: events.append(e.data))
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    brew = history.async_add_result(_result(clock.t, PUSHED), cut_at=CUT)
    await hass.async_block_till_done()
    assert (brew["yield"], brew["ratio"]) == (S, 2.78) and events[-1]["yield"] == S
    assert brew["metrics"] == brew_metrics(_curve())
    client = await hass_ws_client(hass)
    one = (await _ws(client, type=f"{DOMAIN}/brew", brew_id=brew["id"]))["result"]["brew"]
    assert max(p[1] for p in one["profile"]) == S


async def test_auto_stop_cuts_and_learns_the_same_with_a_push(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup_autostop(hass, entry, PLUG, 38.0)
    station = entry.runtime_data
    scale = Scale(station, clock)
    await _auto_shot(hass, scale)
    clean = dict(station.autostop.last)
    # 8 g on the cup for half a second while it still drips.
    scale = Scale(station, clock)
    assert await _auto_shot(hass, scale, glitch=(37.0, 46.5, 5)) is not None
    last = station.autostop.last
    brew = station.brews.last
    assert max(p[1] for p in brew["profile"]) == 46.5  # the push was recorded
    # The scale overshoots by the same as in the shot without the push.
    assert last["accepted"], last
    assert last["overshoot"] == pytest.approx(clean["overshoot"], abs=0.3), last
    assert brew["yield"] == pytest.approx(last["final_yield"], abs=0.1) and brew["yield"] < 42


# -------------------------------------------------------------- stored brews


def _brews() -> list[dict[str, Any]]:
    curves = [
        PUSHED,  # comes back
        _curve(S, S + 8, S + 8, S, S + 20, S),  # twice
        PUSHED_END,  # stays
        _curve(),  # none
        PUSHED,  # a yield that is not the curve's
        _curve(S, S + 8, S, -200.0, -200.0),  # released, then lifted
    ]
    return [_stored(n, curve) for n, curve in enumerate(curves)]


OTHER = 12.3
EXPECTED = [S, S, S + 8, S, OTHER, S]


def _as_b2(hass_storage, entry, brews: list) -> None:
    """The rows as 1.6.0b2 wrote them: the pushed weight as the yield."""
    pre = f"coffee_assistant.brew_index.{entry.entry_id}."
    old = {b["id"]: b for b in brews}
    for key, data in hass_storage.items():
        if not key.startswith(pre):
            continue
        for row in data["data"]["brews"]:
            curve = old[row["id"]]["profile"]
            index = jump_index_b2(curve, CUT)
            row["yield"] = OTHER if row["id"] == "b00004" else curve[(index or 0) - 1][1]
            row["ratio"] = round(row["yield"] / 18.0, 2)
            row["metrics"] = brew_metrics(curve if index is None else curve[:index])
            row["analysis"]["v"] = 2


async def _check(hass_storage, entry, history, brews: list) -> None:
    await history.async_flush()
    assert [b["yield"] for b in history.brews] == EXPECTED
    assert [b["ratio"] for b in history.brews] == [round(y / 18.0, 2) for y in EXPECTED]
    assert [b["analysis"]["v"] for b in history.brews] == [3] * len(EXPECTED)
    assert history.brews[0]["metrics"] == brew_metrics(_curve())
    assert history.brews[0]["analysis"]["metrics"]["target_deviation"] == 14.0
    assert history.brew_count == 6 and history.coffee_total == 90.0
    for brew, old in zip(history.brews, brews, strict=True):
        assert hass_storage[_curve_key(entry, brew["id"])]["data"]["profile"] == old["profile"]
    rows = stored_brews(hass_storage, entry.entry_id)["brews"]
    assert [r["yield"] for r in rows] == EXPECTED


@pytest.mark.parametrize("abort", [False, True])
async def test_brews_of_1_6_0b2_are_corrected_once(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, abort
) -> None:
    brews = _brews()
    _seed(hass_storage, entry, brews)
    await _start(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    _as_b2(hass_storage, entry, brews)
    rows = stored_brews(hass_storage, entry.entry_id)["brews"]
    assert all(r["yield"] > S for r in rows[:2])  # as b2 had it
    if abort:
        load, reached = BrewFiles.async_load_curves, asyncio.Event()

        async def stuck(self, brew_id):
            if brew_id == "b00001":
                reached.set()
                await asyncio.Event().wait()  # until the unload cancels it
            return await load(self, brew_id)

        with patch("custom_components.coffee_assistant.brews.HOT_BREWS", 1), patch.object(
            BrewFiles, "async_load_curves", stuck
        ):
            await hass.config_entries.async_setup(entry.entry_id)
            await asyncio.wait_for(reached.wait(), 5)
            await hass.config_entries.async_unload(entry.entry_id)
        rows = stored_brews(hass_storage, entry.entry_id)["brews"]
        assert [r["analysis"]["v"] for r in rows] == [3, 2, 2, 2, 2, 2]
    history = await _start(hass, entry)
    await _check(hass_storage, entry, history, brews)
    snapshot = json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True)
    with patch.object(analysis, "compute", side_effect=AssertionError("again")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True) == snapshot


async def test_brews_of_the_old_store_keep_the_settled_yield(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """1.5.0 judged by the last sample: a push let go changes no yield."""
    brews = [_stored(0, PUSHED)]
    _seed(hass_storage, entry, brews)
    history = await _start(hass, entry)
    assert history.brews[0]["yield"] == S
    assert history.brews[0]["metrics"] == brew_metrics(_curve())


async def test_a_brew_whose_curves_cannot_be_read_waits(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    brews = _brews()
    _seed(hass_storage, entry, brews)
    await _start(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    _as_b2(hass_storage, entry, brews)
    load = BrewFiles.async_load_curves

    async def unreadable(self, brew_id):
        return None if brew_id == "b00000" else await load(self, brew_id)

    with patch("custom_components.coffee_assistant.brews.HOT_BREWS", 1), patch.object(
        BrewFiles, "async_load_curves", unreadable
    ):
        history = await _start(hass, entry)
        assert (history.brews[0]["yield"], history.brews[0]["analysis"]["v"]) == (S + 8, 2)
        assert history.brews[1]["yield"] == S  # the others are done
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.brews.brews[0]["yield"] == S


@pytest.mark.parametrize(
    "points",
    [
        [[0.0, 1.0], [28.0, "x"], [30.0, 2.0]],
        [[0.0, 1.0], [28.0], [30.0, 2.0]],
        [[0.0, 1.0], None],
        [{"t": 1}],
    ],
)
def test_points_that_cannot_be_read_count_as_they_are(points: list) -> None:
    assert jump_index(points, CUT) is None
    assert jump_index_b2(points, CUT) is None
    assert evaluated_points(points, CUT) is points
    curves = {"profile": points, "pressure": [None, "x"]}
    assert analysis.evaluated_curves({"duration": CUT}, curves) is curves


@pytest.mark.parametrize("last", [[40.0], [40.0, None], [40.0, "x"], None])
def test_a_damaged_point_after_the_lift_does_not_stop_the_correction(last: Any) -> None:
    curve = _curve(S, S + 8, S + 8, S, -200.0, -200.0) + [last]
    brew = {"profile": curve, "duration": CUT, "yield": S + 8, "dose": 18.0}
    assert jump_index_b2(curve, CUT) is not None
    assert _correct(brew) and brew["yield"] == S


async def test_learn_stop_sees_the_curve_as_it_counts(
    hass: HomeAssistant, entry, clock
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    curve = _curve(332.2, 332.2, 332.2)
    brew = history.async_add_result(_result(clock.t, curve), cut_at=CUT)
    answer = await hass.services.async_call(
        DOMAIN, "learn_stop_from_brew",
        {"brew_id": brew["id"], "cut_offset": 33.0},
        blocking=True, return_response=True,
    )
    assert (answer["cut_point_t"], answer["weight_at_cut"]) == (31.0, S)


async def test_a_closed_history_writes_nothing(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """A setup that failed: what still happens to its instance stays in it."""
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    history.async_add_result(_result(clock.t, _curve()), cut_at=CUT)
    await history.async_close()
    before = json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True)
    history.set_timer_run_ended(True)
    history.async_add_result(_result(clock.t + 100, _curve()), cut_at=CUT)
    await asyncio.sleep(1.2)
    await hass.async_block_till_done()
    assert json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True) == before


@pytest.mark.parametrize(
    ("trace", "kind"),
    [
        # A full trace that ends before the phase does says nothing about it.
        ([[i / 200, 100.0] for i in range(analysis.MEASURED_FULL - 1)] + [[9.9, 0.0]], None),
        ([[i / 200, 100.0] for i in range(analysis.MEASURED_FULL - 2)] + [[9.9, 0.0], [13.2, 40.0]], "pause"),
        ([[0.0, 100.0], [9.9, 0.0], ["x", 0.0]], None),
        ([[0.0, 100.0], [9.9, 0.0], [11.0]], None),
    ],
)
def test_a_pause_needs_a_trace_that_covers_the_phase(trace: list, kind: str | None) -> None:
    brew = {
        "duration": 30.0,
        "throttle": {"phases": [[0.0, 0, "Fill", None], [10.0, 1, "Bloom", "x"],
                                [13.0, 2, "Pull", "x"]]},
    }
    curves = {"profile": _curve(), "power_measured": trace}
    assert analysis.phases(brew, None, curves)[1]["type"] == kind
