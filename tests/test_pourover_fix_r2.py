"""Pour-over fix round 2 (backend): a start from the zero plateau without a
known dose needs "Prepare brew" (D120), a tare from a stable weight is the
start point at once while it is on, a source that only writes on change
does not lose its run by silence (D130), the curve step survives a reload,
the first running message carries the curve since t0."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from fakes import WEIGHT, basic_entry, set_scale_entities  # noqa: E402
from scale_sim import Scale  # noqa: E402
from test_basic_mode import Bench, _setup as _setup_basic  # noqa: E402
from test_integration import PLUG, PLUG_ATTRS  # noqa: E402
from test_pourover_brew import Pour, _collect_live, _setup_station  # noqa: E402
from test_pourover_flow import Stream  # noqa: E402
from test_recipes import _eid, _select  # noqa: E402


# ----------------------------------------- D120: the zero plateau start


def test_filling_a_tared_cup_starts_no_run_without_prepare_brew() -> None:
    """Bohnen 15 g in 5 s into the tared cup: no run (it never ends by
    itself and would be counted); the dose is measured when it stands."""
    s = Stream()
    s.hold(3.0, 0.0)
    for i in range(1, 51):
        s.w = 15.0 * i / 50
        s.frame(3.0)
    s.hold(8.0)
    state = s.state()
    assert state["phase"] == "dose" and state["dose"] == 15.0
    assert state["dose_source"] == "measured"
    assert s.session.take_ended() is None


def test_the_zero_plateau_starts_a_run_with_prepare_brew() -> None:
    s = Stream()
    s.session.set_prepared(True)
    s.hold(3.0, 0.0)
    assert s.state()["armed"] is True
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["dose_known"] is False
    assert state["dose"] == 15.0


def test_the_zero_plateau_is_not_armed_without_prepare_brew() -> None:
    s = Stream()
    s.hold(3.0, 0.0)
    assert s.state()["armed"] is False
    s.pour(45, 7.5)
    assert s.state()["phase"] == "ready"
    s.session.set_prepared(True)
    assert s.state()["armed"] is True


def test_a_tare_after_a_recognised_dose_starts_without_prepare_brew() -> None:
    s = Stream()
    s.weigh()
    s.hold(0.5, 0.0)  # tared
    assert s.state()["armed"] is True and s.state()["dose_source"] == "remembered"
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running" and state["dose_known"] is True
    assert state["dose"] == 15.0


async def test_the_station_passes_prepare_brew_on(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.hold(3.0, 0.0)
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["phase"] == "ready"  # no run
    pour.hold(3.0, 0.0)
    pour.w = 0.0
    station.async_set_brew_ready(True)
    pour.hold(3.0, 0.0)
    pour.t_pour = None
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["phase"] == "running"
    await station.async_finish_pour()
    assert station.brew_ready is False
    # Off again: the next tared cup starts nothing.
    pour.hold(3.0, 0.0)
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["phase"] == "ready"


# --------------------------------------- F2-2: a tare starts at once


@pytest.mark.parametrize("pause", [0.5, 1.0])
def test_a_tare_from_an_untared_dripper_is_the_start_point_with_prepare_brew(
    pause: float,
) -> None:
    s = Stream()
    s.session.set_prepared(True)
    s.hold(3.0, 0.0)
    s.hold(3.0, 350.0)  # the dripper with the coffee on an untared scale
    s.hold(pause, 0.0)  # tared, the pour starts right after
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running"
    assert s.session._run.t0 == pytest.approx(s.t_pour, abs=0.35)  # noqa: SLF001
    assert state["water"] == pytest.approx(45.0, abs=0.5)


async def test_the_station_starts_at_once_after_a_tare_with_prepare_brew(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    station.async_set_brew_ready(True)
    pour.hold(3.0, 0.0)
    pour.hold(3.0, 350.0)
    pour.hold(0.5, 0.0)  # tared, the pour follows after half a second
    pour.pour(45, 7.5)
    assert station.pour.state(clock.t)["phase"] == "running"
    assert station.pour._run.t0 == pytest.approx(pour.t_pour, abs=0.35)  # noqa: SLF001


def test_a_tare_from_an_untared_dripper_without_prepare_brew_starts_nothing() -> None:
    s = Stream()
    s.hold(3.0, 0.0)
    s.hold(3.0, 350.0)
    s.hold(0.5, 0.0)
    s.pour(45, 7.5)
    assert s.state()["phase"] == "ready"


def test_a_slow_drain_to_zero_is_no_tare() -> None:
    s = Stream()
    s.session.set_prepared(True)
    s.hold(3.0, 350.0)
    for i in range(1, 61):  # 6 s down to 0 g
        s.w = 350.0 - 350.0 * i / 60
        s.frame()
    s.hold(0.3, 0.0)
    assert s.state()["armed"] is False


# ----------------------------------- D130: silence is no lost link


def test_a_quiet_source_keeps_its_run_and_a_lost_link_ends_it() -> None:
    s = Stream()
    s.session.frames_expected = False
    s.weigh()
    s.pour(45, 7.5)
    assert s.state()["phase"] == "running"
    s.session.connection(s.t, True)
    s.t += 75.0
    s.session.tick(s.t)
    assert s.session.running  # connected, the weight just stands
    s.session.connection(s.t, False)
    s.t += pv.PARK_SECONDS + 1
    s.session.tick(s.t)
    assert s.session.take_ended()["end_reason"] == pv.END_LOST


async def test_basic_mode_run_survives_a_silent_entity_and_ends_when_it_is_gone(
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
        await bench.frame(1.5 * i)
    await bench.hold(3, 15.0)
    water = 0.0
    for _ in range(28):
        water += 1.5
        await bench.frame(15.0 + water)
        station._async_pour_tick(None)  # noqa: SLF001
    assert station.pour.running

    def quiet(seconds: float) -> None:
        for _ in range(round(seconds / 0.25)):
            clock.t = round(clock.t + 0.25, 3)
            station._async_pour_tick(None)  # noqa: SLF001

    quiet(75.0)  # the entity writes nothing while the weight stands
    assert station.pour.running
    hass.states.async_set(WEIGHT, "unavailable")
    await hass.async_block_till_done()
    quiet(61.0)
    assert not station.pour.running
    assert station.brews.brews[-1]["method"] == "pourover"


# ------------------------------------------- T2-5, F2-5: curve


def test_the_profile_step_of_a_thinned_run_survives_a_reload() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    s.hold(500)
    run = s.session._run  # noqa: SLF001
    assert run.profile_step > pv.PROFILE_STEP
    data = json.loads(json.dumps(s.session.export(s.t)))
    assert data["profile_step"] == run.profile_step
    again = pv.PourSession()
    assert again.restore(data, s.t + 5)
    assert again._run.profile_step == run.profile_step  # noqa: SLF001
    # An export from before the key existed still loads (default step).
    del data["profile_step"]
    older = pv.PourSession()
    assert older.restore(data, s.t + 5)
    assert older._run.profile_step == pv.PROFILE_STEP  # noqa: SLF001
    data["profile_step"] = "nonsense"
    assert pv.PourSession().restore(data, s.t + 5)


async def test_the_first_running_message_carries_the_curve_since_t0(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    pour.hold(3)
    running = [m for m in live if m["type"] == "live_pour" and m["phase"] == "running"]
    assert running
    first = running[0]
    assert first["profile"][0][0] <= 0.5  # from t0 on, not from the recognition
    assert first["profile"][-1] == first["point"]
    assert all("profile" not in m for m in running[1:])


# ------------------------------------------- D122: verdict after the target


def test_the_pace_verdict_stays_after_the_target_while_pouring() -> None:
    s = Stream()  # One and Done: first pour to 45 g, band 5 to 10 g/s
    s.weigh()
    s.pour(60, 12.0)  # well over the 45 g target, too fast
    state = s.state()
    assert state["water"] > state["target"] and state["flow_state"] == "fast"
    s.hold(1.5)  # a pause: no verdict
    assert s.state()["flow_state"] is None
