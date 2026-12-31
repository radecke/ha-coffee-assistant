"""A jump of the scale after the pump cut ends the evaluated curve (1.6.0b2):
a cup lifted or swapped while the scale timer still ran. The stored curve
stays complete; yield, metrics and what clients get go by the part before."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers.storage import Store  # noqa: E402

from conftest import stored_brews  # noqa: E402
from custom_components.coffee_assistant import analysis  # noqa: E402
from custom_components.coffee_assistant.autostop import AutoStop  # noqa: E402
from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.brew_files import BrewFiles  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN, EVENT_BREW_COMPLETED  # noqa: E402
from scale_sim import Scale  # noqa: E402
from test_brew_history import _curve_key, _old_brew, _seed, _ws  # noqa: E402
from test_brew_lift_yield import Feeder, T0  # noqa: E402
from test_integration import PLUG, _auto_shot, _setup, _setup_autostop  # noqa: E402

CUT = 27.0


def _shot(end: float = CUT) -> list[list[float]]:
    """An espresso shot to the cut, then the drips until the weight rests."""
    points = [[t / 2, 0.0, 0.0] for t in range(16)]
    points += [[8 + t / 2, round(t * 1.25, 1), 2.5] for t in range(int((end - 8) * 2) + 1)]
    last = points[-1]
    return points + [
        [last[0] + 1, last[1] + 1.5, 1.5], [last[0] + 2, last[1] + 2.4, 0.5],
        [last[0] + 3, last[1] + 2.5, 0.0], [last[0] + 4, last[1] + 2.5, 0.0],
    ]


SETTLED = _shot()[-1][1]  # 50.0 g
TAIL_END = _shot()[-1][0]  # 31.0 s


def _jump(*weights: float) -> list[list[float]]:
    return _shot() + [[TAIL_END + 0.3 * (i + 1), w, 0.0] for i, w in enumerate(weights)]


JUMP_UP = _jump(235.3, 230.6, 318.7, 366.2)
JUMP_DOWN_UP = _jump(-200.1, 135.3, 332.2)
ONE_DROPPED = _jump(-9.0, SETTLED, SETTLED)


def _result(start: float, curve: list, **extra: Any) -> BrewResult:
    return BrewResult(
        start=start, duration=34.0, dose=18.0, yield_g=curve[-1][1],
        profile=[list(p) for p in curve], **extra,
    )


@pytest.mark.parametrize("curve", [JUMP_UP, JUMP_DOWN_UP])
async def test_a_new_brew_is_judged_before_the_jump(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client, curve
) -> None:
    events = []
    hass.bus.async_listen(EVENT_BREW_COMPLETED, lambda e: events.append(e.data))
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    brew = history.async_add_result(
        _result(clock.t, curve), target={"target": 50.0, "target_source": "ratio"},
        cut_at=CUT, relay={"relay_offset": 0.3},
    )
    await hass.async_block_till_done()
    assert (brew["yield"], brew["ratio"], brew["duration"]) == (SETTLED, 2.78, CUT)
    assert brew["metrics"]["mean_flow"] < 3 and brew["metrics"]["peak_flow"] < 4
    assert brew["analysis"]["metrics"]["target_deviation"] == 0.0
    assert brew["analysis"]["metrics"]["drip"] == 2.5
    assert events[-1]["yield"] == SETTLED and events[-1]["ratio"] == 2.78
    assert events[-1]["metrics"] == brew["metrics"]
    assert hass.states.get("sensor.microbalance_last_yield").state == str(SETTLED)
    client = await hass_ws_client(hass)
    one = (await _ws(client, type=f"{DOMAIN}/brew", brew_id=brew["id"]))["result"]["brew"]
    many = (await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=[brew["id"]]))["result"]
    served = many["curves"][brew["id"]]["profile"]
    assert one["profile"] == served and max(p[1] for p in served) == SETTLED
    row = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]["rows"][0]
    assert row["shot_time"] == 27.3 and row["pump_offset"] == 0.3
    # The stored curve stays complete.
    assert hass_storage[_curve_key(entry, brew["id"])]["data"]["profile"] == curve


async def test_a_continued_brew(hass: HomeAssistant, entry, clock) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    first = history.async_add_result(_result(clock.t, _shot()), cut_at=CUT)
    brew = history.async_add_result(_result(clock.t, JUMP_UP, updated=True), cut_at=CUT)
    assert brew["id"] == first["id"] and brew["yield"] == SETTLED
    assert brew["metrics"]["mean_flow"] < 3


def test_what_counts_as_a_jump() -> None:
    from custom_components.coffee_assistant.brew import jump_index

    assert jump_index(JUMP_UP, CUT) == len(_shot())
    assert jump_index(JUMP_DOWN_UP, CUT) == len(_shot())
    # One dropped reading that comes back, after the cut or during the brew.
    assert jump_index(ONE_DROPPED, CUT) is None
    during = _shot()
    during[30][1] = -9.0
    assert jump_index(during, CUT) is None
    # The last sample has nothing to come back with: the cup was taken off.
    assert jump_index(_jump(-9.0), CUT) == len(_shot())
    # A slow, long shot and a late top-up are no jumps; no brew time, no rule.
    assert jump_index([[t, t * 0.83, 0.8] for t in range(53)], 52.0) is None
    assert jump_index(_jump(SETTLED + 30), CUT) is None
    assert jump_index(JUMP_UP, None) is None


# ------------------------------------------------------------------ tracker


def _feed(curve: list[tuple[float, float]], cut: float | None, stop: float) -> Feeder:
    """A shot on the tracker; the scale timer counts on until ``stop``."""
    feeder = Feeder()
    feeder.tracker.pump_cut = lambda start: cut
    for t, weight in curve:
        feeder.sample(T0 + t, weight, int(t))
    feeder.status(T0 + stop, False)
    feeder.advance(T0 + stop + 5)
    return feeder


def _samples(*tail: float) -> list[tuple[float, float]]:
    base = [(i / 10, float(min(max(0.0, (i / 10 - 8) * 2.5), 50.0))) for i in range(330)]
    return base + [(33.0 + 0.3 * i, w) for i, w in enumerate(tail)]


def test_a_jump_before_the_last_timer_count_reaches_the_curve() -> None:
    """Why the lift cut missed it: the timer ran on after the pump cut, and the
    scan starts one count before its last advance, behind the jump."""
    feeder = _feed(_samples(*[332.2] * 14), cut=27.8, stop=37.3)
    (result,) = feeder.results
    assert result.yield_g == 50.0
    assert max(p[1] for p in result.profile) == 332.2  # complete
    # Without a known pump cut nothing changes.
    assert _feed(_samples(*[332.2] * 14), cut=None, stop=37.3).results[0].yield_g == 332.2


def test_a_cup_taken_off_last_does_not_discard_the_brew() -> None:
    feeder = _feed(_samples(*[-200.0] * 14), cut=27.8, stop=37.3)
    assert [r.yield_g for r in feeder.results] == [50.0]


async def test_auto_stop_end_to_end(hass: HomeAssistant, entry, clock) -> None:
    """Something heavy on the scale while the drips are still being watched."""
    await _setup_autostop(hass, entry, PLUG, 38.0)
    station = entry.runtime_data
    scale = Scale(station, clock)
    assert await _auto_shot(hass, scale, late_drop=(1.0, 300.0)) is not None
    brew = station.brews.last
    assert 36 < brew["yield"] < 41
    assert brew["metrics"]["peak_flow"] < 4
    last = station.autostop.last
    assert last["accepted"] and last["overshoot"] < 5, last


# ------------------------------------------------------------- stored brews


def _stored(n: int, curve: list, **extra: Any) -> dict[str, Any]:
    """A brew as 1.5.0 stored it, judged by the last sample."""
    return _old_brew(
        n, duration=CUT, profile=[list(p) for p in curve], **{"yield": curve[-1][1]},
        ratio=round(curve[-1][1] / 18.0, 2), relay_offset=0.3, **extra,
    )


BREWS = [
    _stored(0, JUMP_UP), _stored(1, JUMP_DOWN_UP), _stored(2, ONE_DROPPED),
    _stored(3, _shot()), _stored(4, JUMP_UP, rating={"overall": 7, "tastes": []}),
]
EXPECTED = [SETTLED] * 5


async def _start(hass: HomeAssistant, entry) -> Any:
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry.runtime_data.brews


async def _check_fixed(hass_storage, entry, history) -> None:
    await history.async_flush()
    assert [b["yield"] for b in history.brews] == EXPECTED
    assert [b["ratio"] for b in history.brews] == [2.78] * 5
    assert all(b["metrics"]["mean_flow"] < 3 for b in history.brews)
    assert all(b["analysis"]["metrics"]["target_deviation"] == 14.0 for b in history.brews)
    assert all(b["dose"] == 18.0 for b in history.brews)
    assert history.brew_count == 5 and history.coffee_total == 90.0
    for brew, old in zip(history.brews, BREWS, strict=True):
        assert hass_storage[_curve_key(entry, brew["id"])]["data"]["profile"] == old["profile"]
    assert [r["yield"] for r in stored_brews(hass_storage, entry.entry_id)["brews"]] == EXPECTED


async def test_brews_of_the_old_store_are_corrected_once(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    key = _seed(hass_storage, entry, BREWS)
    before = json.dumps(hass_storage[key], sort_keys=True)
    history = await _start(hass, entry)
    await _check_fixed(hass_storage, entry, history)
    assert history.brews[4]["rating"]["overall"] == 7
    assert json.dumps(hass_storage[key], sort_keys=True) == before
    # A second start changes nothing and computes nothing.
    snapshot = json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True)
    with patch.object(analysis, "compute", side_effect=AssertionError("again")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert json.dumps(stored_brews(hass_storage, entry.entry_id), sort_keys=True) == snapshot


def _as_b1(hass_storage, entry) -> None:
    """The files as 1.6.0b1 wrote them: jumped values, analysis version 1."""
    pre = f"coffee_assistant.brew_index.{entry.entry_id}."
    old = {b["id"]: b for b in BREWS}
    for key, data in hass_storage.items():
        if key.startswith(pre):
            for row in data["data"]["brews"]:
                for field in ("yield", "ratio"):
                    row[field] = old[row["id"]][field]
                row["analysis"]["v"] = 1


@pytest.mark.parametrize("abort", [False, True])
async def test_brews_of_1_6_0b1_are_corrected(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, abort
) -> None:
    _seed(hass_storage, entry, BREWS)
    await _start(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    _as_b1(hass_storage, entry)
    if abort:
        load, reached = BrewFiles.async_load_curves, asyncio.Event()

        async def stuck(self, brew_id):
            if brew_id == "b00002":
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
        now = analysis.ANALYSIS_VERSION
        assert [r["analysis"]["v"] for r in rows] == [now, now, 1, 1, 1]
    history = await _start(hass, entry)
    await _check_fixed(hass_storage, entry, history)


# --------------------------------------------------------- failed setup (A6)


async def test_a_failed_setup_never_writes_over_the_next_one(
    hass: HomeAssistant, entry, clock, hass_storage: dict[str, Any]
) -> None:
    await _setup(hass, entry)
    orig = Store._async_write_data
    bad = [True]

    async def write(self, data):
        if bad[0] and "coffee_assistant.brew_" in self.key:
            raise OSError("full")
        await orig(self, data)

    with patch.object(Store, "_async_write_data", write):
        entry.runtime_data.brews.async_add_result(_result(clock.t, _shot()))
        await hass.async_block_till_done()
        await hass.config_entries.async_unload(entry.entry_id)
        bad[0] = False
        with patch.object(AutoStop, "async_load", side_effect=ValueError("x")):
            await hass.config_entries.async_setup(entry.entry_id)
        await asyncio.sleep(0.6)
        await hass.config_entries.async_reload(entry.entry_id)
        history = entry.runtime_data.brews
        history.async_add_result(_result(clock.t + 100, _shot()))
        await history.async_flush()
        await asyncio.sleep(1.1)  # the dead instance's save would be due now
        await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    history = entry.runtime_data.brews
    assert len(history.brews) == 2 and history.brew_count == 2
    assert len(stored_brews(hass_storage, entry.entry_id)["brews"]) == 2


# -------------------------------------------------------------- pauses (A7)


def _phases(measured: Any) -> list[Any]:
    brew = {
        "duration": 30.0,
        "throttle": {"phases": [[0.0, 0, "Fill", None], [10.0, 1, "Bloom", "x"],
                                [13.0, 2, "Pull", "x"], [30.0, 2, None, "end"]]},
    }
    curves = {"profile": _shot()}
    if measured is not None:
        curves["power_measured"] = measured
    return [p["type"] for p in analysis.phases(brew, None, curves)]


@pytest.mark.parametrize(
    ("measured", "kind"),
    [
        ([[0.0, 100.0], [9.9, 0.0], [13.2, 40.0]], "pause"),
        ([[0.0, 100.0], [10.4, 0.0], [13.2, 40.0]], "pause"),  # still switching
        ([[0.0, 100.0], [10.7, 0.0], [13.2, 40.0]], None),
        ([[0.0, 100.0], [9.9, 0.0], [11.0, 3.0], [11.2, 0.0]], None),
        ([[0.0, 100.0]], None),
        ([[11.0, 0.0]], None),  # nothing known at the start
        ([], None),
        (None, None),
    ],
)
def test_a_phase_without_pump_is_a_pause(measured: Any, kind: str | None) -> None:
    assert _phases(measured)[1] == kind


async def test_pauses_of_stored_brews(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    throttle = {
        "phases": [[0.0, 0, "Fill", None], [10.0, 1, "Pause", "duration"],
                   [13.0, 2, "Pull", "duration"], [27.0, 2, None, "end"]],
        "power_measured": [[0.0, 100.0], [9.9, 0.0], [13.1, 50.0]],
    }
    _seed(hass_storage, entry, [_stored(0, _shot(), throttle=throttle)])
    history = await _start(hass, entry)
    assert [p["type"] for p in history.brews[0]["analysis"]["phases"]] == [None, "pause", None]
    await hass.config_entries.async_unload(entry.entry_id)
    row = next(
        r for k, v in hass_storage.items() if ".brew_index." in k for r in v["data"]["brews"]
    )
    row["analysis"]["v"] = 1
    row["analysis"]["phases"][1]["type"] = None
    history = await _start(hass, entry)
    assert history.brews[0]["analysis"]["phases"][1]["type"] == "pause"


async def test_rows_carry_the_time_from_pump_start(
    hass: HomeAssistant, entry, clock, hass_ws_client
) -> None:
    await _setup(hass, entry)
    history = entry.runtime_data.brews
    history.async_add_result(_result(clock.t, _shot()), cut_at=CUT)
    history.async_add_result(
        _result(clock.t + 100, _shot()), cut_at=CUT, relay={"relay_offset": 0.4}
    )
    client = await hass_ws_client(hass)
    rows = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]["rows"]
    assert [(r["shot_time"], r["duration"]) for r in rows] == [(27.4, CUT), (None, CUT)]


def test_a_pour_over_has_no_jump() -> None:
    curves = {"profile": JUMP_UP}
    brew = {"method": "pourover", "duration": CUT}
    assert analysis.evaluated_curves(brew, curves) is curves
