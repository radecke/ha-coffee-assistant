"""Fix round 1 of the run ``pourover-release`` (D370, D371): the pour-over
follows the espresso where it had no reason to differ.

* F2-1  the dose detection is fed while a result is shown (phase done)
* T2-2  ``suppress()`` after every end, a discarded run too
* T2-1  a glitch frame under the level of the countdown is no level
* F2-10 discarding with the espresso's ``min_duration`` / ``min_yield``
* F2-6  the Brew switch's countdown keeps "Prepare brew" on at a timer stop
* T2-3 / T2-4  a ratio that waits for the brew's end
* T2-5  the three lines that share the dose instance (no feed in the
        countdown and the run, ``suppress()``, ``clear_window()``)
* T2-7  the bound of the countdown that has no onset
"""

from __future__ import annotations

import pytest

from custom_components.coffee_assistant import pourover as pv
from custom_components.coffee_assistant.brew import BrewConfig, PlateauDetector
from test_pourover_flow import ONE, Stream, wide

CD = pv.COUNTDOWN_SECONDS


def _spied(s: Stream) -> list[float]:
    """The weights the dose detection of ``s`` is fed with."""
    seen: list[float] = []
    real = s.session._doses.feed  # noqa: SLF001

    def feed(t: float, w: float) -> None:
        seen.append(w)
        real(t, w)

    s.session._doses.feed = feed  # type: ignore[method-assign]  # noqa: SLF001
    return seen


def _run(s: Stream, grams: float, seconds: float, rate: float = 5.0) -> dict | None:
    """The timer starts, the countdown counts, ``grams`` are poured and the
    timer stops after ``seconds`` of the run. Returns what ended."""
    s.session.timer(s.t, True)
    s.hold(CD)
    start = s.t
    step = rate / 10
    for _ in range(round(grams / step)):
        s.w += step
        s.frame(rate)
    s.hold(max(0.0, seconds - (s.t - start)))
    s.session.timer(s.t, False)
    return s.session.take_ended()


# ------------------------------------------------------------------ F2-1


@pytest.mark.parametrize("source", ["recipe", "range"])
@pytest.mark.parametrize("lift_first", [True, False])
def test_the_dose_is_found_while_a_result_is_shown(source, lift_first) -> None:
    """The dripper is lifted before the timer stops (the run takes the drop as
    a tare, the result stays shown); the next coffee weighed meanwhile is
    found, and the Brew switch accepts it (``dose_source`` "range": no other
    dose to guide by)."""
    s = Stream(ONE, dose_source=source)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(225, 7.5)
    s.hold(3.0)
    if lift_first:
        s.hold(3.0, -300.0)
        s.session.timer(s.t, False)
    else:
        s.session.timer(s.t, False)
        s.hold(3.0, -300.0)
    assert (s.session.take_ended() or {}).get("discard") is None
    s.hold(2.0, 0.0)
    s.hold(6.0, 16.0)  # the next coffee, weighed while the result is shown
    assert s.session.weighed(s.t) is not None and s.session.weighed(s.t).weight == 16.0
    assert s.session.start_manual(s.t, s.w) is True
    s.hold(CD + 1.0)
    state = s.state()
    assert state["phase"] == "running" and state["dose"] == 16.0 and state["dose_known"] is True


def test_the_result_stays_shown_while_the_dose_is_found() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(100, 7.5)
    s.hold(3.0)
    s.session.timer(s.t, False)
    assert s.state()["phase"] == "done"
    seen = _spied(s)
    s.hold(4.0)
    assert seen and s.state()["phase"] == "done", "the detection is fed, the result is kept"


# ------------------------------------------------------------------ T2-2


@pytest.mark.parametrize("stored", [True, False])
def test_the_weight_that_stays_after_any_end_is_no_new_dose(stored) -> None:
    """Dose 15 g plus the water stands in the dose range after the end of a
    run: no new dose, whether the run was stored or discarded (like after an
    espresso, brew.py ``_finish``). The discarded run does not use the weighed
    dose up."""
    s = Stream(ONE)
    s.weigh(15.0)
    ended = _run(s, 12.0 if stored else 3.0, 12.0 if stored else 3.0, 5.0)
    assert bool(ended and not ended.get("discard")) is stored
    s.hold(6.0)  # 27 g (18 g) stand: in the range, stable
    weighed = s.session.weighed(s.t)
    if stored:
        assert weighed is None, "a stored run used the dose up"
    else:
        assert weighed is not None and weighed.weight == pytest.approx(15.0, abs=0.2)
        assert s.state()["phase"] == "dose" and s.state()["dose"] == pytest.approx(15.0, abs=0.2)
    # Left the range once (a tare, the cup emptied): weighed again as usual.
    s.hold(2.0, 0.0)
    s.hold(4.0, 17.0)
    assert s.session.weighed(s.t).weight == 17.0


# ------------------------------------------------------------------ T2-1


def _countdown_stream(level: float, **changes) -> Stream:
    s = Stream(ONE, **changes)
    s.hold(2.0, 0.0)
    s.hold(4.0, level)
    s.session.timer(s.t, True)
    s.start = s.t  # type: ignore[attr-defined]
    return s


def _after(s: Stream, seq: list[tuple[float, float]], seconds: float = 8.0, level: float = 0.0) -> dict:
    """Frames after the timer start: the weight is ``level`` until ``seq``
    (offset s, weight) says another."""
    w = level
    end = s.start + seconds  # type: ignore[attr-defined]
    while s.t < end:
        rel = s.t - s.start  # type: ignore[attr-defined]
        for offset, value in seq:
            if rel >= offset - 1e-9:
                w = value
        s.w = w
        s.frame()
    return s.state()


@pytest.mark.parametrize(
    ("name", "level", "seq", "changes"),
    [
        ("A dose on the scale, one frame 3.5 g under it", 15.0, [(0.1, 11.5), (0.2, 15.0)], {}),
        ("B tared, one frame at -3.5 g", 0.0, [(0.1, -3.5), (0.2, 0.0)], {"dose_source": "setting"}),
        ("H a knock and a dip while the level has not stood yet", 15.0,
         [(0.0, 30.0), (0.3, 15.0), (0.4, 11.0), (0.5, 15.0)], {}),
        ("I a dip after the level has stood", 15.0, [(2.0, 11.5), (2.1, 15.0)], {}),
        ("a dip that lasts less than the confirmation", 15.0, [(2.0, 8.0), (2.9, 15.0)], {}),
    ],
)
def test_one_glitch_frame_under_the_level_is_no_level_and_no_pour(name, level, seq, changes) -> None:
    """The level of the countdown does not fall on a frame that springs back
    (the same confirmation ``TARE_CONFIRM`` as a tare in the run): no phantom
    pour, the run starts at the end of the countdown without water."""
    s = _countdown_stream(level, **changes)
    state = _after(s, seq, level=level)
    assert state["phase"] == "running", name
    assert s.session._run.t0 == pytest.approx(s.start + CD, abs=0.01), name  # noqa: SLF001
    assert state["water"] == 0.0, name
    assert s.session._run.baseline == pytest.approx(level, abs=0.01), name  # noqa: SLF001


def test_a_drop_that_lasts_is_the_new_level() -> None:
    """A tare in the countdown (the scale zeroed, the dripper lifted off) that
    stays is the level; a pour after it counts from there."""
    s = _countdown_stream(15.0)
    _after(s, [(1.0, 0.0)], seconds=3.0, level=15.0)
    for _ in range(40):
        s.w += 0.75
        s.frame(7.5)
    state = s.state()
    assert state["phase"] == "running"
    assert s.session._run.baseline == pytest.approx(0.0, abs=0.01)  # noqa: SLF001
    assert state["water"] == pytest.approx(30.0, abs=1.0)


def test_a_tare_and_at_once_the_pour_counts_from_the_tare() -> None:
    """Dose 15 g, the timer starts, the scale is tared and the water comes at
    once (under the confirmation time): the level is 0, not the dose."""
    s = _countdown_stream(15.0)
    _after(s, [(0.5, 0.0)], seconds=1.0, level=15.0)  # tared, 0.5 s on the dose
    for _ in range(20):
        s.w += 0.75
        s.frame(7.5)
    state = s.state()
    assert state["phase"] == "running"
    assert s.session._run.baseline == pytest.approx(0.0, abs=0.01)  # noqa: SLF001
    assert state["water"] == pytest.approx(15.0, abs=1.0)


# ------------------------------------------------------------------ F2-10


@pytest.mark.parametrize(
    ("options", "grams", "seconds", "discard"),
    [
        ({}, 12.0, 8.0, None),
        ({"min_duration": 10.0}, 12.0, 8.0, "too_short"),
        ({"min_duration": 2.0}, 6.0, 3.0, None),
        ({}, 6.0, 3.0, "too_short"),
        ({"min_yield": 20.0}, 12.0, 8.0, "low_yield"),
        ({"min_yield": 2.0}, 3.0, 8.0, None),
        ({}, 3.0, 8.0, "low_yield"),
    ],
)
def test_a_run_is_discarded_by_the_options_of_the_espresso(options, grams, seconds, discard) -> None:
    s = Stream(ONE, doses=wide(**options))
    s.weigh(15.0)
    ended = _run(s, grams, seconds)
    assert ended is not None and ended.get("discard") == discard


# ------------------------------------------------------------------ T2-5


def test_no_frame_reaches_the_detection_in_the_countdown_or_the_run() -> None:
    """The dose detection reads the scale while nothing is brewing; it must not
    take the water for coffee. A pause at 30 g in a pour is a stable weight in
    the dose range: after the run it is no dose."""
    s = Stream(ONE)
    s.weigh(15.0)
    seen = _spied(s)
    s.session.timer(s.t, True)
    s.hold(CD + 0.5)
    assert seen == [], "the countdown feeds nothing"
    s.pour(15, 7.5)
    s.hold(5.0)  # a pause: 30 g stand for 5 s
    assert seen == [], "the run feeds nothing"
    ended = s.session.timer(s.t, False) or s.session.take_ended()
    assert ended is not None
    s.hold(2.0)
    assert s.session.weighed(s.t) is None, "the pause at 30 g is no dose"
    # The same through the detection itself, not only the spy.
    s2 = Stream(ONE)
    s2.weigh(15.0)
    s2.session.timer(s2.t, True)
    s2.hold(CD + 0.5)
    s2.pour(15, 7.5)
    s2.hold(5.0)
    s2.session.finish(s2.t)
    s2.hold(1.0, 0.0)
    assert s2.session.weighed(s2.t) is None, "a stored run used the dose up and nothing took its place"


def test_the_countdown_cancelled_starts_the_window_again() -> None:
    """``clear_window()`` at the start of the countdown: frames from before it
    and frames from after it are no common plateau (a gap of the countdown is a
    gap of the weighing)."""
    s = Stream(ONE, dose_source="setting")
    s.hold(2.0, 0.0)
    s.hold(2.0, 15.0)  # 2 s of the 3 s a plateau needs
    s.session.timer(s.t, True)  # the countdown begins, no frame reaches the detection
    s.hold(1.0)
    s.session.timer(s.t, False)  # dropped
    assert not s.session.counting
    s.hold(1.5)  # 1.5 s on the scale again: not 3 s
    assert s.session.weighed(s.t) is None, "frames from before and after the countdown are not one plateau"
    s.hold(2.0)
    assert s.session.weighed(s.t) is not None and s.session.weighed(s.t).weight == 15.0


def test_the_weighed_dose_is_given_back_when_the_countdown_is_dropped() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(1.0, 20.0)
    s.hold(2.5)  # another weight stands for 3.5 s in the countdown: not a dose
    s.session.timer(s.t, False)
    s.hold(0.5)
    assert s.session.weighed(s.t) is not None and s.session.weighed(s.t).weight == 15.0


# ------------------------------------------------------------------ T2-7


def test_a_first_excursion_frame_after_the_end_without_a_tick_does_not_wait_for_ever() -> None:
    """A source that writes on a change, no tick for a while (a backstop: the
    station ticks every ``BREW_TICK_INTERVAL``): the first frame off the level
    comes 1.5 s after the countdown's end. It has no onset yet; the wait is
    bounded by ``COUNTDOWN_HOLD`` after the end (T4-1), the run begins at the
    end of the countdown."""
    s = Stream(ONE)
    s.session.frames_expected = False
    s.weigh(15.0)
    s.session.timer(s.t, True)
    start = s.t
    s.session.feed(start + CD + 1.5, 15.8, None)
    assert s.session.running, "bounded: the run began"
    assert s.session._run.t0 == pytest.approx(start + CD, abs=0.01)  # noqa: SLF001
    # Within the bound the same frame is waited for (judged like any excursion).
    s = Stream(ONE)
    s.session.frames_expected = False
    s.weigh(15.0)
    s.session.timer(s.t, True)
    start = s.t
    s.session.feed(start + CD + 0.4, 15.8, None)
    assert not s.session.running and s.state()["countdown"] is True


def test_a_plateau_detector_alone_has_the_new_default_range() -> None:
    """D370: 12-40 g for a configuration without a stored value."""
    cfg = BrewConfig()
    assert (cfg.dose_min, cfg.dose_max) == (12.0, 40.0)
    s = PlateauDetector(cfg)
    for i in range(40):
        s.feed(i * 0.1, 30.0)
    assert s.last is not None and s.last.weight == 30.0


# ------------------------------------------------------------------ F2-6

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from scale_sim import DeviceState, Scale  # noqa: E402
from test_brew_switch import press, shown  # noqa: E402
from test_pourover_brew import BREW, Pour, _setup_station  # noqa: E402


@pytest.mark.parametrize("stop", [DeviceState.TIMER_PAUSE, DeviceState.TIMER_READY])
async def test_a_timer_stop_or_reset_does_not_end_the_countdown_of_the_brew_switch(
    hass: HomeAssistant, entry, clock, stop
) -> None:
    """D333: "Prepare brew" is on from the Brew switch's start until the run
    ends or the countdown is dropped; the scale's timer is not the countdown's."""
    station = await _setup_station(hass, entry)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    await press(hass, BREW, True)
    assert station.brew_ready is True and station.pour.counting
    scale.status(DeviceState.TIMING)  # the timer runs along, the switch started it
    pour.hold(0.5)
    scale.status(stop)
    assert station.brew_ready is True, "the timer's stop or reset is not the switch's"
    assert station.pour.counting and station.pour.start_source == "switch"
    pour.hold(CD + 1.0)
    assert station.pour.running and station.brew_ready is True
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert station.brew_ready is False and shown(hass, BREW) == "off"


async def test_the_switch_off_in_its_countdown_still_disarms(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh()
    await press(hass, BREW, True)
    assert station.brew_ready is True
    await press(hass, BREW, False)
    assert station.brew_ready is False and not station.pour.counting


# ------------------------------------------------------------- T2-3 / T2-4

import copy  # noqa: E402
from typing import Any  # noqa: E402
from unittest.mock import patch  # noqa: E402

from custom_components.coffee_assistant.brew import BREWING  # noqa: E402
from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from test_integration import Scale as EspressoScale, _auto_shot, mock_plug  # noqa: E402
from test_integration import _setup, _state  # noqa: E402
from test_recipes import (  # noqa: E402
    R_ALLONGE,
    R_ESPRESSO,
    _eid,
    _number,
    _select,
    _setup_live,
)

# Another recipe on the pump profile of R_ESPRESSO (the profile does not change
# when it is chosen).
R_SAME_PROFILE = {**R_ESPRESSO, "id": "01KRECIPE00000000000000003", "name": "Zweiter Espresso", "ratio": 3.4}


async def _shot_with(hass, entry, clock, action) -> dict[str, Any]:
    """An auto-stopped shot of 18 g; ``action`` runs once the brew has begun."""
    station = entry.runtime_data
    calls = mock_plug(hass)
    original = station.autostop.feed_sample
    done = False

    def _feed(t, weight, placed=None):
        nonlocal done
        if not done and station.brew_tracker.state == BREWING and weight > 5:
            done = True
            hass.async_create_task(action())
        original(t, weight, placed)

    scale = EspressoScale(station, clock)
    scale.calls = calls
    with patch.object(station.autostop, "feed_sample", _feed):
        await _auto_shot(hass, scale, dose=18.0)
    await hass.async_block_till_done()
    return station.autostop.last


async def test_a_recipe_chosen_in_a_brew_waits_for_its_end_and_the_brew_keeps_its_target(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """The brew runs to the target it began with (2.8 x 18 g = 50.4 g); the
    ratio of the recipe chosen meanwhile is stored as waiting (shown as the
    ratio in use by ``current_ratio``) and applies when the brew is over."""
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_ALLONGE], "active": None})
    recipe, ratio = _eid(hass, "select", "recipe"), _eid(hass, "number", "target_ratio")
    autostop = entry.runtime_data.autostop
    await _select(hass, recipe, "Morgen-Espresso")
    assert autostop.ratio == 2.8
    mid: dict[str, Any] = {}

    async def action():
        await _select(hass, recipe, "Allongé El Pital")
        mid.update(ratio=autostop.ratio, waiting=autostop._deferred_ratio,  # noqa: SLF001
                   current=autostop.current_ratio, settings=autostop.settings())

    last = await _shot_with(hass, entry, clock, action)
    assert mid["ratio"] == 2.8 and mid["waiting"] == 4.8 and mid["current"] == 4.8
    assert last["target"] == pytest.approx(50.4, abs=0.1), "the brew keeps its target"
    assert autostop.ratio == 4.8 and autostop._deferred_ratio is None  # noqa: SLF001
    assert _state(hass, ratio) == "4.8"
    # What a restart in the middle of the brew would have found stored: the
    # waiting value, restored as stored (and not the ratio of the brew).
    assert mid["settings"]["ratio_deferred"] is True and mid["settings"]["ratio_deferred_value"] == 4.8
    assert mid["settings"]["target_ratio"] == 2.8
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    stop = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]
    stop["settings"] = {**stop["settings"], **mid["settings"]}
    await _setup(hass, entry)
    assert _state(hass, _eid(hass, "number", "target_ratio")) == "4.8"


async def test_a_ratio_set_by_hand_in_a_brew_keeps_the_waiting_one_of_another_profile(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """T2-3 (b1b6b75, without the bean): the recipe chosen in the brew has
    another pump profile, then the ratio is set by hand: the brew takes the
    hand's value, the recipe's still waits and applies after it."""
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_ALLONGE], "active": None})
    recipe, ratio = _eid(hass, "select", "recipe"), _eid(hass, "number", "target_ratio")
    autostop = entry.runtime_data.autostop
    await _select(hass, recipe, "Morgen-Espresso")
    mid: list[tuple[float, float | None]] = []

    async def action():
        await _select(hass, recipe, "Allongé El Pital")
        await _number(hass, ratio, 3.0)
        mid.append((autostop.ratio, autostop._deferred_ratio))  # noqa: SLF001

    await _shot_with(hass, entry, clock, action)
    assert mid == [(3.0, 4.8)]
    assert autostop.ratio == 4.8


async def test_a_ratio_set_by_hand_in_a_brew_replaces_the_waiting_one_of_the_same_profile(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup_live(
        hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO, R_SAME_PROFILE], "active": None}
    )
    recipe, ratio = _eid(hass, "select", "recipe"), _eid(hass, "number", "target_ratio")
    autostop = entry.runtime_data.autostop
    await _select(hass, recipe, "Morgen-Espresso")
    mid: list[tuple[float, float | None]] = []

    async def action():
        await _select(hass, recipe, "Zweiter Espresso")
        assert autostop._deferred_ratio == 3.4  # noqa: SLF001
        await _number(hass, ratio, 3.0)
        mid.append((autostop.ratio, autostop._deferred_ratio))  # noqa: SLF001

    await _shot_with(hass, entry, clock, action)
    assert mid == [(3.0, None)]
    assert autostop.ratio == 3.0


async def test_a_ratio_set_by_hand_without_a_brew_clears_a_waiting_one(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO], "active": None})
    autostop = entry.runtime_data.autostop
    autostop._deferred_ratio = 4.0  # noqa: SLF001 - as stored by an interrupted brew
    await _number(hass, _eid(hass, "number", "target_ratio"), 3.1)
    assert autostop.ratio == 3.1 and autostop._deferred_ratio is None  # noqa: SLF001


async def test_apply_recipe_ratio_waits_in_a_brew_and_applies_at_once_otherwise(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock
) -> None:
    """The gap of the old tests: ``apply_recipe_ratio`` itself does not set the
    ratio while a brew is pending."""
    await _setup_live(hass, hass_storage, entry, recipes={"recipes": [R_ESPRESSO], "active": None})
    autostop = entry.runtime_data.autostop
    autostop.apply_recipe_ratio(3.3)  # no brew: at once
    assert autostop.ratio == 3.3 and autostop._deferred_ratio is None  # noqa: SLF001
    seen: dict[str, Any] = {}

    async def action():
        autostop.apply_recipe_ratio(4.1)
        seen.update(ratio=autostop.ratio, waiting=autostop._deferred_ratio)  # noqa: SLF001

    await _shot_with(hass, entry, clock, action)
    assert seen == {"ratio": 3.3, "waiting": 4.1}
    assert autostop.ratio == 4.1 and autostop._deferred_ratio is None  # noqa: SLF001
