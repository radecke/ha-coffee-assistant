"""T4c (ADR 0065, D323-D325): the pour-over prepares like the espresso. The
weighed dose is the espresso detection's (``PlateauDetector``: last stable
weight within ``dose_min`` to ``dose_max``, up to ``dose_lookback_minutes``
before the start of the countdown, one dose for one stored run); without it the
recipe's dose or the dose number guides, else ``dose_missing``.

The station tests run on the DiFluid-like source (timer start and Brew switch)
and on the basic mode (entities, Brew switch)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from fakes import basic_entry, set_scale_entities  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from scale_sim import Scale  # noqa: E402
from test_basic_mode import Bench, _setup as _setup_basic  # noqa: E402
from test_brew_switch import press, shown  # noqa: E402
from test_integration import PLUG, PLUG_ATTRS  # noqa: E402
from test_pourover_brew import BREW, Pour, _setup_station  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402
from test_recipes import _eid, _number, _select  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
BASIC_BREW = "switch.kitchen_brew"


def _stored(station):
    return station.brews.brews[-1]


async def _run_difluid(hass, station, pour: Pour, how: str, grams: float = 45.0) -> None:
    """Start the way ``how`` says (the scale's timer or the Brew switch), pour,
    end the run with "Done"; the run is stored or discarded."""
    if how == "switch":
        await press(hass, BREW, True)
        pour.t_pour = pour.clock.t  # the pour does not press the timer
    pour.pour(grams, 7.5)
    pour.hold(6.0)
    await station.async_finish_pour()
    await hass.async_block_till_done()


# ----------------------------------------------------- the weighed dose


@pytest.mark.parametrize("how", ["timer", "switch"])
@pytest.mark.parametrize("tared", [False, True])
async def test_a_weighed_dose_is_the_dose_of_the_run_difluid_source(
    hass: HomeAssistant, entry, clock, how, tared
) -> None:
    """Weighed on the scale (and tared after the weighing or not), then the
    timer or the Brew switch: the run has that dose, "Prepare brew" is on
    from the start on (the espresso's gate for the dose number, D333)."""
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(18.0)
    if tared:
        pour.hold(1.0, 0.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "dose" and state["dose"] == 18.0 and state["dose_source"] == "auto"
    assert station.brew_ready is False
    if how == "switch":
        await press(hass, BREW, True)
        pour.t_pour = clock.t
    pour.pour(45, 7.5)
    assert station.brew_ready is True  # armed by either start
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 18.0 and state["dose_known"] is True
    assert state["water"] == pytest.approx(45.0, abs=0.5)  # from the level, dose on the scale or not
    assert hass.states.get(BREW).attributes["start_source"] == how
    pour.hold(6.0)
    await station.async_finish_pour()
    await hass.async_block_till_done()
    brew = _stored(station)
    assert brew["method"] == "pourover" and brew["dose"] == 18.0 and brew["dose_source"] == "auto"
    assert station.brew_ready is False  # off after the run


async def test_a_weighed_dose_is_the_dose_of_the_run_basic_mode(
    hass: HomeAssistant, clock
) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.8 * i)
    await bench.hold(4, 18.0)
    await bench.hold(1, 0.0)  # tared after the weighing
    assert station.pour.state(clock.t)["dose"] == 18.0
    await press(hass, BASIC_BREW, True)
    assert station.brew_ready is True
    for i in range(1, 7):
        await bench.frame(7.0 * i)  # 42 g, then the entity writes nothing
    for _ in range(round((CD + 2.0) / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 18.0 and state["dose_known"] is True
    assert state["water"] == pytest.approx(42.0, abs=0.3)
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert _stored(station)["dose"] == 18.0 and _stored(station)["dose_source"] == "auto"


async def test_the_dose_weighed_in_the_espresso_method_serves_a_pour_over_run(
    hass: HomeAssistant, entry, clock
) -> None:
    """One detector for both brew methods (the tracker's): coffee weighed
    while a pump profile is the brew profile counts after the brew profile
    changes to a pour-over one."""
    station = await _setup_station(hass, entry, recipe=None)
    pour = Pour(Scale(station, clock), clock, station)
    assert not station.pour.engaged
    pour.weigh(16.0)
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    state = station.pour.state(clock.t)
    assert state["phase"] == "dose" and state["dose"] == 16.0


# ------------------------------------ one dose for one stored run, discards


async def test_a_second_run_without_new_weighing_has_no_weighed_dose_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "dose"), 20)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(15.0)
    await _run_difluid(hass, station, pour, "switch")
    assert _stored(station)["dose"] == 15.0 and _stored(station)["dose_source"] == "auto"
    # The dripper is lifted and put back empty: the result is cleared.
    pour.t_pour = None
    pour.hold(3.0, 0.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "ready" and state["dose"] is None and state["dose_source"] is None
    # The second run, nothing weighed: the dose number (the espresso's `set`).
    await _run_difluid(hass, station, pour, "switch")
    brew = _stored(station)
    assert brew["dose"] == 20.0 and brew["dose_source"] == "set"
    assert station.brews.brew_count == 2


async def test_a_second_run_without_a_dose_number_has_no_dose_and_is_refused(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(15.0)
    await _run_difluid(hass, station, pour, "timer")
    pour.t_pour = None
    pour.hold(3.0, 0.0)
    assert station.pour.state(clock.t)["dose_missing"] is True
    with pytest.raises(HomeAssistantError) as err:
        await press(hass, BREW, True)
    assert "no dose" in str(err.value)
    assert shown(hass, BREW) == "off"


async def test_a_discarded_run_does_not_use_up_the_weighed_dose_difluid_source(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(15.0)
    await press(hass, BREW, True)  # the countdown ...
    pour.hold(1.0)
    await press(hass, BREW, False)  # ... dropped: no run
    assert not station.pour.counting and not station.pour.running
    assert station.pour.state(clock.t)["dose"] == 15.0
    # A run that is too short is discarded: the dose stays.
    await press(hass, BREW, True)
    pour.hold(CD + 1.0)
    assert station.pour.running
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert station.brews.brew_count == 0
    state = station.pour.state(clock.t)
    assert state["phase"] == "dose" and state["dose"] == 15.0
    # The next run still has it.
    pour.t_pour = None
    await _run_difluid(hass, station, pour, "switch")
    assert _stored(station)["dose"] == 15.0 and _stored(station)["dose_source"] == "auto"
    assert station.brews.brew_count == 1


def test_a_discarded_run_does_not_use_up_the_weighed_dose_session() -> None:
    s = Stream(ONE)
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(pv.COUNTDOWN_SECONDS + 1.0)
    s.session.timer(s.t, False)
    assert s.session.take_ended()["discard"] in ("too_short", "low_yield")
    assert s.state()["dose"] == 15.0
    # A stored one uses it up.
    s.session.timer(s.t, True)
    s.pour(45, 7.5)
    s.hold(6.0)
    s.session.finish(s.t)
    assert s.session.take_ended()["dose"] == 15.0
    s.session.reset()
    assert s.state()["dose"] is None


# ------------------------------------------------- the lookback and the range


@pytest.mark.parametrize("minutes,waited,expired", [(30.0, 25, False), (30.0, 31, True),
                                                     (5.0, 4, False), (5.0, 6, True)])
async def test_the_dose_lookback_option_decides_weighed_dose_or_dose_number_difluid_source(
    hass: HomeAssistant, entry, clock, minutes, waited, expired
) -> None:
    """Two values of ``dose_lookback_minutes``: within it the weighed dose
    (tared since), after it the dose number (``set``), without a number
    ``dose_missing``."""
    station = await _setup_station(hass, entry, dose_lookback_minutes=minutes)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(15.0)
    pour.hold(1.0, 0.0)  # tared
    clock.t += waited * 60
    pour.hold(1.0)
    state = station.pour.state(clock.t)
    if expired:
        assert state["dose"] is None and state["dose_missing"] is True
        with pytest.raises(HomeAssistantError):
            await press(hass, BREW, True)
        await _number(hass, _eid(hass, "number", "dose"), 20)
        await press(hass, BREW, True)
        pour.t_pour = clock.t
        pour.pour(45, 7.5)
        state = station.pour.state(clock.t)
        assert state["phase"] == "running" and state["dose"] == 20.0 and state["dose_known"] is False
    else:
        assert state["dose"] == 15.0 and state["dose_missing"] is False
        await press(hass, BREW, True)
        pour.t_pour = clock.t
        pour.pour(45, 7.5)
        state = station.pour.state(clock.t)
        assert state["phase"] == "running" and state["dose"] == 15.0 and state["dose_known"] is True


async def test_the_dose_lookback_option_in_basic_mode(hass: HomeAssistant, clock) -> None:
    set_scale_entities(hass)
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    entry = basic_entry(stop_switch=PLUG, dose_lookback_minutes=5.0)
    await _setup_basic(hass, entry)
    station = entry.runtime_data
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    bench = Bench(hass, clock, station)
    await bench.hold(2, 0.0)
    for i in range(1, 11):
        await bench.frame(1.5 * i)
    await bench.hold(4, 15.0)
    await bench.hold(1, 0.0)
    assert station.pour.state(clock.t)["dose"] == 15.0
    for _ in range(round(6 * 60 / 0.25)):  # 6 min > the option
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["dose"] is None and state["dose_missing"] is True
    with pytest.raises(HomeAssistantError):
        await press(hass, BASIC_BREW, True)
    await _number(hass, _eid(hass, "number", "dose"), 20)
    await press(hass, BASIC_BREW, True)
    for _ in range(round((CD + 1.0) / 0.25)):
        clock.t = round(clock.t + 0.25, 3)
        station._async_pour_tick(None)  # noqa: SLF001
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose"] == 20.0 and state["dose_known"] is False


@pytest.mark.parametrize("grams,counts", [(11.5, False), (12.0, True), (25.0, True), (25.5, False), (30.0, False)])
async def test_a_dose_outside_the_options_range_does_not_count_difluid_source(
    hass: HomeAssistant, entry, clock, grams, counts
) -> None:
    """The espresso's ``dose_min`` / ``dose_max`` (12 / 25 g by default)
    decide for the pour-over too; outside, the dose number guides."""
    station = await _setup_station(hass, entry)
    await _number(hass, _eid(hass, "number", "dose"), 20)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(grams)
    state = station.pour.state(clock.t)
    assert (state["dose"] is not None) is counts
    if counts:
        assert state["dose"] == grams
    await press(hass, BREW, True)
    pour.t_pour = clock.t
    pour.pour(45, 7.5)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running"
    assert state["dose"] == (grams if counts else 20.0) and state["dose_known"] is counts


async def test_the_options_range_follows_a_changed_option_without_a_reload(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(30.0)
    assert station.pour.state(clock.t)["dose"] is None
    hass.config_entries.async_update_entry(entry, options={**entry.options, "dose_max": 35.0})
    await hass.async_block_till_done()
    assert entry.runtime_data is station
    pour.weigh(30.0)
    assert station.pour.state(clock.t)["dose"] == 30.0
