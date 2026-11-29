"""Pour-over fix round 1 (backend): "Prepare brew" ends with the run and the
backstop leaves a run alone, the Brew switch never takes the espresso start
path with a pour-over recipe chosen, a stored pour-over brew gets no espresso
metrics and its dose is no stepper dose, a recipe without a bean stays
without one when saved, the select lists the built-in recipes first, the
session survives a damaged store, a run does not grow without bound and ends
when no frame comes for a minute, and both dosing ways (D57) work in the
station."""

from __future__ import annotations

import copy

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, is_callback  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402
from test_brew_switch import mock_machine, press, shown  # noqa: E402
from test_integration import mock_plug  # noqa: E402
from test_pourover_brew import BREW, Pour, _setup_station  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402
from test_pourover_recipes import GOOD, _setup_old  # noqa: E402
from test_recipes import _eid, _select  # noqa: E402

from custom_components.coffee_assistant.recipes import dose_config  # noqa: E402


PREPARE = "switch.microbalance_prepare_brew"


# ------------------------------------------------- Prepare brew (F3 / T2)


async def test_prepare_brew_goes_off_when_the_pour_over_run_ends(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    station.async_set_brew_ready(True)
    pour.weigh()
    pour.pour(45, 7.5)
    assert station.pour.running and station.brew_ready
    # The backstop is suspended while the run goes on, and if it fires anyway
    # it leaves "Prepare brew" alone.
    assert station._cancel_ready_timeout is None  # noqa: SLF001
    station._async_ready_timeout(None)  # noqa: SLF001
    assert station.brew_ready and station.pour.running
    pour.hold(10)
    await station.async_finish_pour()
    assert station.brew_ready is False
    pour.hold(2, 0.0)  # the carafe lifted: no ready view comes back
    assert station.brew_ready is False
    await hass.async_block_till_done()
    assert shown(hass, PREPARE) == "off"


async def test_prepare_brew_armed_during_a_run_has_no_backstop(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    assert station.pour.running
    station.async_set_brew_ready(True)
    assert station._cancel_ready_timeout is None  # noqa: SLF001
    station._async_ready_timeout(None)  # noqa: SLF001
    assert station.brew_ready  # untouched
    await station.async_finish_pour()
    assert station.brew_ready is False


# ----------------------------------------- Brew switch, never espresso (T3)


async def test_brew_switch_in_the_espresso_tail_with_a_pour_over_recipe_switches_nothing(
    hass: HomeAssistant, entry, clock
) -> None:
    plug_calls = mock_plug(hass)
    station = await _setup_station(hass, entry, recipe=None)
    machine_on, machine_off = mock_machine(hass)
    scale = Scale(station, clock)
    scale.weigh_dose(18.0)
    scale.status(DeviceState.TIMING)
    scale.timer_start = clock.t
    for i in range(100):
        scale.emit(i * 0.4, 2.0, int(i * 100))
        clock.t = round(clock.t + 0.1, 3)
    scale.status(DeviceState.TIMER_PAUSE)
    assert station.brew_tracker.active  # the tail of the espresso brew
    await _select(hass, _eid(hass, "select", "recipe"), "One and Done")
    assert station.pour.engaged and not station._pour_owns()  # noqa: SLF001
    machine_on.clear()
    plug_calls.clear()
    running_before = station.brew_tracker.running
    await press(hass, BREW, True)
    await hass.async_block_till_done()
    assert machine_on == [] and machine_off == [] and plug_calls == []
    assert station.brew_tracker.running == running_before
    assert not station.pour.running


# ------------------------------------------- no espresso data (T4 / T5)


async def test_a_stored_pour_over_brew_gets_no_metrics_after_a_reload(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.one_and_done()
    await station.async_finish_pour()
    assert "metrics" not in station.brews.brews[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    brew = entry.runtime_data.brews.brews[0]
    assert brew["method"] == "pourover" and "metrics" not in brew


async def test_a_pour_over_dose_is_no_stepper_dose(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, recipe="Two and Done")
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(30.0)
    pour.pour(90, 5.0)
    pour.hold(10)
    await station.async_finish_pour()
    await hass.async_block_till_done()
    assert station.brews.brews[-1]["dose"] == 30.0
    steps = [
        hass.states.get(eid).attributes["first_step"]
        for eid in hass.states.async_entity_ids("number")
        if "first_step" in hass.states.get(eid).attributes
    ]
    assert len(steps) == 1
    # No espresso brew: the stepper starts at the minimum, not at 25 g (the
    # 30 g of the pour-over, held to the maximum).
    assert steps[0] == dose_config(entry.options)[0]


# ---------------------------------------------------------- recipes (D59, F13)


async def test_select_lists_the_own_recipes_first_and_the_built_in_ones_last(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    """D121 (replaces the D59 order: built-in recipes first)."""
    autostop = await _setup_old(hass, hass_storage, entry)
    options = hass.states.get(_eid(hass, "select", "recipe")).attributes["options"]
    own = [r["name"] for r in autostop.recipes.recipes]
    assert own
    assert options[0] == "none"
    assert options[1:-2] == own
    assert options[-2:] == ["One and Done", "Two and Done"]


async def test_saving_a_pour_over_recipe_without_a_bean_does_not_attach_the_active_bean(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    autostop = await _setup_old(hass, hass_storage, entry)
    recipes = autostop.recipes
    recipe, _ = recipes.save_pourover({**GOOD, "bean": None})
    await hass.async_block_till_done()
    await _select(hass, _eid(hass, "select", "recipe"), "My V60")
    await _select(hass, _eid(hass, "select", "bean"), "Pacandé Caicedonia")
    assert autostop.bean_id is not None
    saved, created = recipes.save()
    assert not created and saved["bean"] is None
    copy_, created = recipes.save("My V60 copy")
    assert created and copy_["bean"] is None


def test_select_bean_only_is_a_callback(hass: HomeAssistant) -> None:
    from custom_components.coffee_assistant.autostop import AutoStop  # noqa: PLC0415

    assert is_callback(AutoStop.select_bean_only)


# ------------------------------------------ the session (T9 / T10 / T11)


def _session_with_run(**kw) -> Stream:
    s = Stream(**kw)
    s.weigh()
    s.pour(45, 7.5)
    assert s.session.running
    return s


def test_no_frames_for_a_minute_end_the_run_like_a_lost_link() -> None:
    s = _session_with_run()
    t = s.t
    s.session.tick(t + pv.PARK_SECONDS - 1)
    assert s.session.running
    s.session.tick(t + pv.PARK_SECONDS + 1)
    assert not s.session.running
    assert s.session.take_ended()["end_reason"] == "lost"


def test_a_reload_without_frames_ends_the_run_after_the_minute() -> None:
    s = _session_with_run()
    data = s.session.export(s.t)
    fresh = pv.PourSession()
    assert fresh.restore(copy.deepcopy(data), s.t + 5)
    fresh.connection(s.t + 6, True)  # the link is back, no frame follows
    fresh.tick(s.t + 6 + pv.PARK_SECONDS - 1)
    assert fresh.running
    fresh.tick(s.t + 6 + pv.PARK_SECONDS + 1)
    assert not fresh.running
    assert fresh.take_ended()["end_reason"] == "lost"


def test_a_frame_every_so_often_keeps_the_run() -> None:
    s = _session_with_run()
    for _ in range(5):
        s.t += 50
        s.frame()  # a frame within the minute
        s.session.tick(s.t)
    assert s.session.running


@pytest.mark.parametrize("damage", [
    lambda d: d["config"].update(dose=0),
    lambda d: d.update(dose=0),
    lambda d: d.update(dose=float("nan")),
    lambda d: d.update(records="nope"),
    lambda d: d["records"].__setitem__(0, "x"),
    lambda d: d["records"][0].update(flow_sum="a"),
    lambda d: d["records"][0].pop("target"),
    lambda d: d.update(profile=[[1, 2]]),
    lambda d: d.update(profile=5),
    lambda d: d["config"].pop("pours"),
    lambda d: d.update(t0=None),
    lambda d: d.update(idx=99),
])
def test_a_damaged_store_is_dropped_not_raised(damage) -> None:
    s = _session_with_run()
    data = copy.deepcopy(s.session.export(s.t))
    damage(data)
    fresh = pv.PourSession()
    assert fresh.restore(data, s.t) is False
    assert not fresh.running and fresh.phase == pv.PHASE_IDLE


def test_the_profile_of_a_long_run_is_bounded_while_it_runs() -> None:
    s = Stream(ONE)
    s.weigh()
    s.session.start_manual(s.t, s.w)
    for _ in range(36000 // 4):  # 15 minutes of 10 Hz frames, weight creeping
        s.w += 0.01
        s.frame()
    run = s.session._run  # noqa: SLF001
    assert len(run.profile) <= pv.PROFILE_RUN_POINTS
    assert len(run.profile) > 100
    assert len(s.session.export(s.t)["profile"]) <= pv.PROFILE_RUN_POINTS
    s.session.finish(s.t)
    assert len(s.session.take_ended()["profile"]) <= pv.PROFILE_MAX_POINTS


# ------------------------------------------------ dosing ways in the station


async def test_pre_weighed_start_from_zero_uses_the_reference_dose(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    station.async_set_brew_ready(True)  # D120: "Prepare brew" starts from 0 g
    pour.hold(3.0, 0.0)  # coffee weighed beforehand, the scale at 0
    pour.pour(45, 7.5)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose_known"] is False
    assert state["dose"] == 15.0
    pour.hold(8)
    await station.async_finish_pour()
    brew = station.brews.brews[-1]
    assert brew["method"] == "pourover" and brew["dose"] == 15.0


async def test_tare_after_the_dose_keeps_the_dose_in_the_station(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry, recipe="Two and Done")
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh(32.0)
    pour.hold(0.5, 0.0)  # tared
    pour.hold(1.0)
    pour.pour(45, 5.0)
    state = station.pour.state(clock.t)
    assert state["phase"] == "running" and state["dose_known"] is True
    assert state["dose"] == 32.0
    await station.async_finish_pour()
