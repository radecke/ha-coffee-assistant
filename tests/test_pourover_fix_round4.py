"""Fix round 4 of the pour-over release (decisions D411ff): a discarded run
that was a continuation stays a continuation (R5-4), a timer start that
neither continues nor begins a countdown ends the possibility to continue
(R5-5), the bean steps of the options flow do not start without a loaded
entry (R5-6)."""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import TIMER, WEIGHT  # noqa: E402
from test_basic_mode import put  # noqa: E402
from test_pourover_brew import _events, _setup_station  # noqa: E402
from test_pourover_flow import Stream, wide  # noqa: E402
from test_pourover_pause_resume import _basic, _basic_run, _first_run  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from scale_sim import DeviceState  # noqa: E402

# --------------------------------------------------------------- R5-4


async def test_a_continued_run_that_ends_discarded_and_is_continued_again_updates_the_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    """Espresso: ``accepted = result is not None or self._reopened``. A stored
    run is continued, ends discarded (the water sinks under ``min_yield``), is
    continued again and ends well: the stored brew is updated, no second
    brew, the coffee total stays."""
    station = await _setup_station(hass, entry)
    events = _events(hass)
    scale, pour = await _first_run(hass, station, clock)
    history = station.brews
    brew_id = history.brews[0]["id"]
    assert history.brew_count == 1 and [e["updated"] for e in events] == [False]
    pour.hold(5.0)
    scale.status(DeviceState.TIMING)  # continued
    await hass.async_block_till_done()
    assert station.pour.running
    # The result is the most water that stood (D520): it cannot sink under
    # ``min_yield`` any more, so the option is raised for this leg.
    detector = station.pour._doses  # noqa: SLF001
    options = detector.config
    detector.config = dataclasses.replace(options, min_yield=10_000.0)
    pour.hold(1.0)
    scale.status(DeviceState.TIMER_PAUSE)  # ends discarded
    await hass.async_block_till_done()
    assert len(events) == 1 and not station.pour.running
    pour.hold(5.0)
    detector.config = options
    scale.status(DeviceState.TIMING)  # continued again
    await hass.async_block_till_done()
    assert station.pour.running
    pour.pour(100, 7.5)
    pour.hold(3.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert history.brew_count == 1 and len(history.brews) == 1
    assert history.brews[0]["id"] == brew_id
    assert history.coffee_total == 15.0
    assert [e["updated"] for e in events] == [False, True]


def test_a_discarded_run_that_was_a_continuation_leaves_an_accepted_candidate() -> None:
    s = Stream(doses=wide())
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(pv.COUNTDOWN_SECONDS)
    s.pour(45, 7.5)
    s.hold(10)
    s.session.timer(s.t, False)
    assert s.session.take_ended().get("discard") is None
    s.hold(5)
    s.session.timer(s.t, True)
    assert s.session._run.resumed is True  # noqa: SLF001
    s.hold(1.0)
    detector = s.session._doses  # noqa: SLF001
    detector.config = dataclasses.replace(detector.config, min_yield=10_000.0)
    s.session.timer(s.t, False)  # the result cannot sink (D520): the option is raised
    assert s.session.take_ended().get("discard")
    res = s.session._resume  # noqa: SLF001
    assert res is not None and res.accepted is True


# --------------------------------------------------------------- R5-5


async def test_a_start_with_no_dose_ends_the_possibility_to_continue_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    """No dose number, a run stored, the weight entity unavailable: the timer
    on is a new start that begins nothing; the same run must not be taken up by
    the next off and on."""
    station, bench = await _basic(hass, clock)
    events = _events(hass)
    await _basic_run(hass, station, bench, clock)
    assert len(events) == 1 and len(station.brews.brews) == 1
    await put(hass, WEIGHT, "unavailable")
    await put(hass, TIMER, "on")  # not a continuation (the weight is unknown)
    assert not station.pour.running and not station.pour.counting
    await put(hass, TIMER, "off")
    await put(hass, TIMER, "on")
    assert not station.pour.running
    assert len(events) == 1 and len(station.brews.brews) == 1


def test_a_start_that_begins_no_countdown_drops_the_candidate() -> None:
    s = Stream(doses=wide(), dose_source="range")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(pv.COUNTDOWN_SECONDS)
    s.pour(225, 7.5)
    s.hold(3)
    s.session.timer(s.t, False)
    s.session.take_ended()
    assert s.session._resume is not None  # noqa: SLF001
    assert s.session.lacks_dose(s.t)  # the dose is used up, none is set
    s.session.connection(s.t, False)
    s.session.connection(s.t, True)
    s.session.timer(s.t, True)  # unobserved: no continuation, and no countdown
    assert not s.session.counting and s.session._resume is None  # noqa: SLF001
    s.session.timer(s.t, False)
    s.session.timer(s.t, True)
    assert not s.session.running


def test_a_discarded_run_that_was_never_stored_is_not_an_update_when_continued() -> None:
    """The candidate of a run that was discarded at once is not accepted
    (``accepted = result is not None or self._reopened``): it ends well as a
    new brew."""
    s = Stream(doses=wide())
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(pv.COUNTDOWN_SECONDS)
    s.pour(2, 2.0)
    s.hold(6)
    s.session.timer(s.t, False)
    assert s.session.take_ended().get("discard")
    assert s.session._resume is not None and s.session._resume.accepted is False  # noqa: SLF001
    s.hold(5)
    s.session.timer(s.t, True)
    assert s.session._run.resumed is False  # noqa: SLF001
    s.pour(150, 7.5)
    s.hold(3)
    s.session.timer(s.t, False)
    ended = s.session.take_ended()
    assert not ended.get("discard") and not ended.get("updated")


def test_a_timer_start_during_the_switchs_countdown_neither_restarts_it_nor_continues() -> None:
    s = Stream(doses=wide())
    s.weigh()
    assert s.session.start_manual(s.t, s.w)
    s.hold(3.0)
    left = s.state()["countdown_left"]
    s.session.timer(s.t, True)  # a timer start while the switch's countdown runs
    assert s.state()["countdown_left"] == pytest.approx(left, abs=0.15)
    assert s.state()["countdown"] is True
