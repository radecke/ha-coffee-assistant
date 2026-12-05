"""1.1.4b4: time is an exit of a phase, the end of the last phase ends the shot.

Pure part (``profiles``) and Home Assistant part (same harness as
``test_profiles_ha``: a fake pump ``number``, a fake machine switch, the
profile run's clock tick driven by hand).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import Shot, pf, run_profile  # noqa: E402

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_integration import PLUG_ATTRS, Scale, mock_plug  # noqa: E402
from test_profiles_ha import (  # noqa: E402,F401
    SELECT,
    _call,
    _setup_profiles,
    _tare,
    _tick,
    tclock,
)
from test_throttle_ha import PLUG, PUMP, Pump, _relay, _shot  # noqa: E402
from scale_sim import CMD_TIMER_STOP  # noqa: E402

# The end reason of a run and ``target_source`` of its ``cut`` event.
REASON_PROFILE_END = SOURCE_PROFILE_END = "profile_end"

# Two pumps: 0-100 in steps of 2, and 0-255 in steps of 1 (another grid).
PUMPS = [dict(step=2.0), dict(low=0.0, high=255.0, step=1.0)]

SHORT_LAST = {
    "label": "Kurz am Ende",
    "type": "pro",
    "phases": [
        {"name": "Vor", "duration": 4, "pump": 60},
        {"name": "Ende", "duration": 5, "pump": 50},
    ],
}
# A goal that is never reached (no flow on a silent scale): 2 x 18 g.
UNREACHED = {"type": "ratio", "operator": "gte", "value": 2.0}


def _profile(*phases: dict, label: str = "T") -> dict:
    return {"label": label, "type": "pro", "phases": list(phases)}


# ----------------------------------------------------------- pure part


def test_a_phase_without_duration_has_no_time_exit_but_the_hidden_limit() -> None:
    raw = _profile({"name": "x", "pump": 100, "targets": [{"type": "volumetric", "value": 30}]})
    profile = pf.parse_profile(raw)
    phase = profile.phases[0]
    assert phase.time_exit is False and phase.duration == pf.DURATION_MAX == 600.0
    # A phase with a duration keeps it as a time exit (existing profiles).
    assert pf.parse_profile(_profile({"name": "x", "pump": 100, "duration": 7})).phases[0].time_exit


def test_a_phase_without_any_exit_is_refused_with_its_own_code() -> None:
    for raw in (
        _profile({"name": "x", "pump": 100}),
        _profile({"name": "x", "pump": 100, "targets": []}),
        _profile({"name": "x", "pump": 100, "duration": None}),
    ):
        profile, errors = pf.validate_profile(raw)
        assert profile is None
        assert [(e.code, e.path) for e in errors] == [(pf.CODE_NO_EXIT, "phases[0].targets")]
    # A second phase: the path names it.
    _profile_ok, errors = pf.validate_profile(
        _profile({"name": "a", "pump": 100, "duration": 5}, {"name": "b", "pump": 80})
    )
    assert [(e.code, e.path) for e in errors] == [(pf.CODE_NO_EXIT, "phases[1].targets")]
    # A given duration is still > 0 and <= 600 s.
    for bad in (0, -1, 601):
        _p, errors = pf.validate_profile(_profile({"name": "x", "pump": 100, "duration": bad}))
        assert [e.code for e in errors] == [pf.CODE_RANGE]


def test_the_export_writes_the_hidden_limit_and_imports_back_as_a_time_exit() -> None:
    raw = _profile(
        {"name": "a", "pump": 100, "duration": 12},
        {"name": "b", "pump": 80, "targets": [{"type": "volumetric", "value": 30}]},
    )
    profile = pf.parse_profile(raw)
    assert [p.get("duration") for p in profile.to_json()["phases"]] == [12, None]  # stored as is
    exported = profile.to_export_json()
    assert [p["duration"] for p in exported["phases"]] == [12, 600.0]
    again = pf.parse_profile(json.loads(json.dumps(exported)))
    assert [(p.duration, p.time_exit) for p in again.phases] == [(12.0, True), (600.0, True)]


def test_a_phase_without_time_exit_ends_after_600_s_without_scale_data() -> None:
    profile = pf.parse_profile(
        _profile({"name": "x", "pump": 100, "targets": [{"type": "volumetric", "value": 30}]})
    )
    run = pf.ProfileRun(profile, stop_exits_end_shot=True)
    run.update(0.0)
    run.update(599.0)
    assert not run.done and not run.shot_over
    run.update(600.0)
    assert run.done and run.shot_over
    assert run.phases[-1][3] == pf.EXIT_DURATION


def test_the_last_phase_ending_holds_the_power_with_a_switch_and_goes_to_100_without() -> None:
    raw = _profile(
        {"name": "a", "pump": 60, "duration": 4},
        {"name": "b", "pump": 50, "duration": 5, "targets": [UNREACHED]},
    )
    profile = pf.parse_profile(raw)
    with_switch = pf.ProfileRun(profile, dose=18.0, stop_exits_end_shot=True)
    without = pf.ProfileRun(profile, dose=18.0, stop_exits_end_shot=False)
    for run in (with_switch, without):
        assert run.update(0.0) == 60.0
        assert run.update(4.0) == 50.0
    # The last phase ends: with a switch the shot is over and nothing is
    # commanded (no 100 % point on the curve); without one the pump goes
    # back to 100 % as before and the user stops the shot.
    assert with_switch.update(9.0) is None
    assert with_switch.shot_over and [p[1] for p in with_switch.trace] == [60.0, 50.0]
    assert without.update(9.0) == 100.0
    assert not without.shot_over and without.done
    assert [p[1] for p in without.trace] == [60.0, 50.0, 100.0]


def test_simulated_shots_cut_at_the_target_unless_the_last_phase_ends_first() -> None:
    """The simulator: a shot the auto-stop cuts at its target is as before; a
    last phase that ends before the target ends the shot (``profile_end``)."""
    short = pf.parse_profile(_profile(
        {"name": "a", "pump": 60, "duration": 5}, {"name": "b", "pump": 50, "duration": 8}
    ))
    for kw in (dict(first_drop=8.0, puck_p=1.3), dict(first_drop=3.0, puck_p=1.8, q_max=8.0)):
        res = run_profile(Shot(seed=1, target=40.0, max_time=200.0, **kw), short,
                          stop_exits_end_shot=True)
        assert res.end is None and res.profile_end == pytest.approx(13.1, abs=0.2)
        assert res.final_weight < 40.0
        std = pf.builtin("standard")
        res = run_profile(Shot(seed=1, target=40.0, max_time=200.0, **kw), std,
                          stop_exits_end_shot=True)
        assert res.end is not None and res.profile_end is None
        assert res.final_weight == pytest.approx(40.0, abs=2.0)


# ------------------------------------------------------------- HA part


@pytest.mark.parametrize("pump_kw", PUMPS, ids=["pump-0-100", "pump-0-255"])
async def test_last_phase_ends_before_the_target_the_switch_goes_off(
    hass: HomeAssistant, entry, tclock, pump_kw
) -> None:
    """(a) A short last phase, the goal never reached: the machine switch is
    turned off, the pump does not run on at 100 %, the curve has no 100 %
    point, the run ends as ``profile_end``, a ``cut`` event names it."""
    await _setup_profiles(hass, entry, profile="soft_preinfusion")
    await _call(hass, "import_profile", {"profile": {
        **SHORT_LAST,
        "phases": [SHORT_LAST["phases"][0], {**SHORT_LAST["phases"][1], "targets": [UNREACHED]}],
    }, "activate": True})
    calls = mock_plug(hass, report="never")
    pump = Pump(hass, **pump_kw)
    station = entry.runtime_data
    profiles = station.autostop.throttle.profiles
    events: list[tuple[str, dict]] = []
    station.autostop.async_add_event_listener(lambda t, d: events.append((t, d)))
    station.autostop.set_ratio(2.0)
    _tare(Scale(station, tclock))
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and len(calls) == 0
    await _tick(hass, tclock, profiles, 8.0)  # inside the last phase
    assert len(calls) == 0 and pump.percent == pytest.approx(50.0, abs=0.5)
    await _tick(hass, tclock, profiles, 2.0)  # the last phase ended (t = 9 s)
    assert [c.data["entity_id"] for c in calls] == [PLUG]  # one turn_off
    run = profiles.last_run
    assert profiles.current is None and run.end_reason == REASON_PROFILE_END
    # Not at 100 %: the restore is held until the relay reports off.
    assert pump.percent == pytest.approx(50.0, abs=0.5)
    assert 100.0 not in [round(v / float(pump.attrs["max"]) * 100.0) for v in pump.calls]
    # (f) the curve ends at the last profile power (the 255 grid rounds 50 %).
    assert len(run.run.trace) == 2 and run.run.trace[0][1] == 60.0
    assert run.run.trace[-1][1] == pytest.approx(50.0, abs=0.5)
    assert run.run.phases[-1][3] == pf.EXIT_DURATION
    assert [(t, d["target_source"]) for t, d in events if t == "cut"] == [
        ("cut", SOURCE_PROFILE_END)
    ]
    # The machine reports off: the pump goes back to full power now.
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert pump.percent == 100.0
    assert len(run.run.trace) == 2  # still no 100 % point


async def test_the_restore_hold_and_the_retry_of_a_failed_switch_off_apply(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The profile's end uses the auto-stop's switch-off path: a failing
    turn_off is retried on a timer, the pump stays held meanwhile."""
    await _setup_profiles(hass, entry)
    await _call(hass, "import_profile", {"profile": SHORT_LAST, "activate": True})
    attempts: list[Any] = []

    async def _fail(call) -> None:
        attempts.append(call)
        raise RuntimeError("plug offline")

    hass.services.async_register("switch", "turn_off", _fail)
    pump = Pump(hass)
    profiles = entry.runtime_data.autostop.throttle.profiles
    _tare(Scale(entry.runtime_data, tclock))
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _tick(hass, tclock, profiles, 10.0)
    assert len(attempts) == 1 and profiles.last_run.end_reason == "profile_end"
    assert entry.runtime_data.autostop.cut_retry_pending
    assert pump.percent == pytest.approx(50.0, abs=0.5)  # held, not 100 %


async def test_a_run_without_a_pump_entity_only_observes_and_never_switches_off(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_profiles(hass, entry, pump=False)
    await _call(hass, "import_profile", {"profile": SHORT_LAST, "activate": True})
    calls = mock_plug(hass, report="never")
    profiles = entry.runtime_data.autostop.throttle.profiles
    _tare(Scale(entry.runtime_data, tclock))
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _tick(hass, tclock, profiles, 12.0)
    assert len(calls) == 0
    assert profiles.current is not None and not profiles.current.ended


async def test_without_a_machine_switch_no_profile_runs_and_nothing_is_switched(
    hass: HomeAssistant, entry, tclock
) -> None:
    """(b) The machine switch is the pump relay a profile run starts from:
    without one there is no run, the pump stays as it is, nothing is turned
    off (unchanged behaviour)."""
    await _setup_profiles(hass, entry, switch=False)
    await _call(hass, "import_profile", {"profile": SHORT_LAST, "activate": True})
    calls = mock_plug(hass, report="never")
    pump = Pump(hass)
    profiles = entry.runtime_data.autostop.throttle.profiles
    assert entry.runtime_data.autostop.switch_entity is None
    _tare(Scale(entry.runtime_data, tclock))
    hass.states.async_set(PLUG, "on", PLUG_ATTRS)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is None
    await _tick(hass, tclock, profiles, 12.0)
    assert len(calls) == 0 and pump.calls == [] and pump.percent == 100.0


async def test_a_phase_without_time_exit_ends_the_shot_after_600_s_without_scale(
    hass: HomeAssistant, entry, tclock
) -> None:
    """(c) The hidden limit works without scale data."""
    await _setup_profiles(hass, entry)
    await _call(hass, "import_profile", {"profile": _profile(
        {"name": "Lang", "pump": 70, "targets": [{"type": "volumetric", "value": 40}]},
        label="Ohne Zeit",
    ), "activate": True})
    calls = mock_plug(hass, report="never")
    pump = Pump(hass)
    profiles = entry.runtime_data.autostop.throttle.profiles
    _tare(Scale(entry.runtime_data, tclock))
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(59):  # 590 s in 10 s steps
        await _tick(hass, tclock, profiles, 10.0)
    assert profiles.current is not None and len(calls) == 0
    assert pump.percent == pytest.approx(70.0, abs=0.5)
    await _tick(hass, tclock, profiles, 11.0)  # past 600 s
    assert len(calls) == 1
    assert profiles.last_run.end_reason == "profile_end"
    assert pump.percent == pytest.approx(70.0, abs=0.5)


async def test_import_without_exit_is_refused_and_the_export_writes_600(
    hass: HomeAssistant, entry, tclock
) -> None:
    """(d) and (e) at the service level."""
    from homeassistant.exceptions import ServiceValidationError

    await _setup_profiles(hass, entry, mode="observe")
    with pytest.raises(ServiceValidationError):
        await _call(hass, "import_profile", {"profile": _profile({"name": "x", "pump": 100})})
    res = await _call(hass, "import_profile", {"profile": _profile(
        {"name": "a", "pump": 100, "duration": 9},
        {"name": "b", "pump": 80, "targets": [{"type": "ratio", "operator": "gte", "value": 2}]},
        label="Export",
    )})
    assert res["phases"] == 2
    out = await _call(hass, "export_profile", {"label": "Export"})
    assert [p["duration"] for p in out["profile"]["phases"]] == [9, 600.0]


async def test_profile_end_with_a_running_brew_and_scale_frames(
    hass: HomeAssistant, entry, tclock
) -> None:
    """F7: the profile ends the shot while the scale reports weight frames
    (not only a tare): the machine switch goes off once, the scale timer is
    stopped, the brew is stored with ``profile_end_reason`` ``profile_end``
    and its power curve has no 100 % end point."""
    await _setup_profiles(hass, entry, profile="soft_preinfusion")
    await _call(hass, "import_profile", {"profile": {
        **SHORT_LAST,
        "phases": [SHORT_LAST["phases"][0], {**SHORT_LAST["phases"][1], "targets": [UNREACHED]}],
    }, "activate": True})
    calls = mock_plug(hass)
    pump = Pump(hass)
    station = entry.runtime_data
    profiles = station.autostop.throttle.profiles
    events: list[tuple[str, dict]] = []
    station.autostop.async_add_event_listener(lambda t, d: events.append((t, d)))
    scale = Scale(station, tclock)
    _tare(scale)
    stored_before = station.brews.last
    # Weight frames: first drops after 3 s, then a steady flow; the profile
    # ends at 9 s of shot time, long before 2 x the dose.
    info = await _shot(hass, scale, tclock, pump=pump, first_drop=3.0, seconds=25.0, dose=18.0)
    assert [c.data["entity_id"] for c in calls] == [PLUG], "one turn_off"
    assert "cut" not in info or info["cut"] > 8.0
    run = profiles.last_run
    assert run is not None and run.end_reason == REASON_PROFILE_END
    assert [(t, d["target_source"]) for t, d in events if t == "cut"] == [
        ("cut", SOURCE_PROFILE_END)
    ]
    assert CMD_TIMER_STOP in scale.client.written, "the scale timer was stopped"
    brew = station.brews.last
    assert brew is not stored_before, "the brew is stored"
    record = brew["throttle"]
    assert record["profile_end_reason"] == REASON_PROFILE_END
    assert brew["yield"] > 0 and brew["duration"] > 0, "the frames were recorded"
    power = [p[1] for p in record["power"]]
    assert 100.0 not in power, power  # no 100 % end point
    assert power[-1] == pytest.approx(50.0, abs=0.5)


async def test_a_failing_profile_end_still_turns_the_machine_switch_off(
    hass: HomeAssistant, entry, tclock
) -> None:
    """F12 (safety path): ``AutoStop.profile_end`` raises. The run ends, the
    machine switch is turned off anyway (the same switch-off path), and the
    pump is not set to 100 % before the relay is off."""
    from unittest.mock import patch

    await _setup_profiles(hass, entry, profile="soft_preinfusion")
    await _call(hass, "import_profile", {"profile": {
        **SHORT_LAST,
        "phases": [SHORT_LAST["phases"][0], {**SHORT_LAST["phases"][1], "targets": [UNREACHED]}],
    }, "activate": True})
    calls = mock_plug(hass, report="never")
    pump = Pump(hass)
    station = entry.runtime_data
    profiles = station.autostop.throttle.profiles
    _tare(Scale(station, tclock))
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and len(calls) == 0
    with patch.object(type(station.autostop), "profile_end", side_effect=RuntimeError("boom")):
        await _tick(hass, tclock, profiles, 10.0)  # the last phase ended
    assert [c.data["entity_id"] for c in calls] == [PLUG], "turned off anyway"
    assert profiles.current is None and profiles.last_run.end_reason == REASON_PROFILE_END
    assert pump.percent == pytest.approx(50.0, abs=0.5), "held until the relay is off"
    assert 100.0 not in [round(v / float(pump.attrs["max"]) * 100.0) for v in pump.calls]
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert pump.percent == 100.0
