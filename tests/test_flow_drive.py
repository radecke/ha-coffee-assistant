"""The drive of flow phases and the free pressure cap (1.7.0b1, decision 0094) at the ``ProfileRun`` level.

No Home Assistant needed; the rig is the one of ``test_flow_feedforward`` (updates every 1/8 s, a
sensor value every 1/4 s). The device commands are in ``test_flow_drive_device.py``, the C++ mirror
in ``esphome/tests``.

``fixtures/drive_unchanged_golden.json`` holds what must not change (no pressure sensor, pressure
phases, "Max. flow", marked steps), made in the base tree (1.6.0b3, commit d4b39a6) with
``tools/make_drive_golden.py``. Four of its entries were made again for 1.7.0b7, on purpose: they
are pressure phases with the flow model where the in-shot trim moves the power (``pressure max
flow with model medium`` and ``... coarse``, ``pressure marked step with max flow with model
coarse``, ``pressure flow with transition with model coarse``), and 1.7.0b7 changed the trim rule.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from test_flow_feedforward import MACHINE_IDS, MACHINES, Rig, _flow, _power, _pressure_phase, _profile  # noqa: E402
from throttle_sim import pf  # noqa: E402

fm = importlib.import_module("coffee_pure.flow_model")
pm = importlib.import_module("coffee_pure.pressure_model")

GOLDEN = Path(__file__).parent / "fixtures" / "drive_unchanged_golden.json"
ONE_BAR = lambda t: 1.0  # noqa: E731
RAMP = {"type": "linear", "duration": 1.0}


def _drives(rig: Rig) -> list[tuple[float, float | None, str | None]]:
    return [(d["start"], d.get("end"), d.get("reason")) for d in rig.run.flow_drives]


def _full(rig: Rig, lo: float, hi: float) -> bool:
    """The command is 100 % everywhere in [lo, hi]."""
    last = 100.0
    for t, value in rig.commands:
        if t <= lo + 1e-9:
            last = value
        elif t <= hi + 1e-9 and value < 100.0:
            return False
    return last >= 100.0


# ------------------------------------------------------------------ the drive


@pytest.mark.parametrize("machine", MACHINES, ids=MACHINE_IDS)
def test_a_flow_phase_without_a_transition_drives_then_holds_the_model_power(machine) -> None:
    rig = Rig(_profile(_flow(2.0)), machine, pressure=ONE_BAR)
    rig.until(5.0)
    (start, end, reason), = _drives(rig)
    assert start == 0.0 and reason in ("filled", "backstop") and 0.0 < end <= fm.DRIVE_MAX
    assert rig.commands[0] == (0.0, 100.0)
    assert _full(rig, 0.0, end - 0.125)
    # afterwards the power of the feed-forward, never below it
    after = rig.commands_between(end - 0.01, 5.0)
    assert after and after[0][1] == rig.expected(2.0)


def test_the_drive_comes_after_a_pause_and_for_the_built_in_profiles() -> None:
    rig = Rig(_profile(_power(100, 2.0), _power(0, 3.0), _flow(3.0)), pressure=ONE_BAR)
    rig.until(9.0)
    (start, _, _), = _drives(rig)
    assert start == pytest.approx(5.0, abs=0.13)
    builtin = [b for b in (pf.builtin(x) for x in pf.BUILTIN_LABELS) if b and any(p.flow for p in b.phases)]
    for profile in builtin:
        rig = Rig(profile, pressure=ONE_BAR)
        rig.until(60.0)
        flows = [i for i, p in enumerate(profile.phases) if p.flow and p.transition_duration <= 0]
        assert {d["phase"] for d in rig.run.flow_drives} <= set(flows)


@pytest.mark.parametrize(
    "phases",
    [
        [{**_flow(3.0), "transition": RAMP}],
        [_power(100, 1.0), {**_flow(3.0), "transition": RAMP}],
    ],
    ids=["first phase", "later phase"],
)
def test_no_drive_with_a_transition(phases) -> None:
    rig = Rig(_profile(*phases), pressure=ONE_BAR)
    rig.until(6.0)
    assert rig.run.flow_drives == []


@pytest.mark.parametrize("first, second", [(4.0, 2.0), (3.0, 3.0)], ids=["step down", "same target"])
def test_no_drive_on_a_step_down_of_a_flow_phase(first: float, second: float) -> None:
    rig = Rig(_profile(_flow(first, 4.0), _flow(second, 4.0)), pressure=ONE_BAR)
    rig.until(7.0)
    assert [d["phase"] for d in rig.run.flow_drives] == [0]


def test_a_step_up_between_flow_phases_drives() -> None:
    rig = Rig(_profile(_flow(2.0, 5.0), _flow(4.0, 5.0)), pressure=ONE_BAR, flow=lambda t: 0.5 if t < 5 else 2.0)
    rig.until(9.0)
    assert [d["phase"] for d in rig.run.flow_drives] == [0, 1]


def test_no_drive_when_the_scale_already_shows_nearly_the_target() -> None:
    rig = Rig(_profile(_power(100, 4.0), _flow(2.0)), pressure=ONE_BAR, flow=lambda t: 1.8)
    rig.until(8.0)
    assert rig.run.flow_drives == []


def test_no_drive_when_the_model_power_is_full_anyway() -> None:
    rig = Rig(_profile(_flow(8.0)), pressure=ONE_BAR)
    rig.until(3.0)
    assert rig.run.flow_drives == []


def test_no_drive_without_a_pressure_sensor_or_without_a_model() -> None:
    for kwargs in (dict(pressure_enabled=False), dict(model=False)):
        rig = Rig(_profile(_flow(2.0)), pressure=ONE_BAR, **kwargs)
        rig.until(3.0)
        assert rig.run.flow_drives == []


def test_max_flow_of_a_pressure_phase_has_no_drive() -> None:
    rig = Rig(_profile(_pressure_phase(9.0, 10.0, flow=2.0)), pressure=ONE_BAR)
    rig.until(5.0)
    assert rig.run.flow_drives == []


# ------------------------------------------------------------- end reasons


def test_ends_filled_when_the_extra_water_is_delivered() -> None:
    rig = Rig(_profile(_flow(2.0)), pressure=ONE_BAR)
    rig.until(4.0)
    (_, end, reason), = _drives(rig)
    assert reason == "filled" and end < fm.DRIVE_MAX


def test_ends_at_the_pressure_the_target_needs() -> None:
    # 2 g/s shown at 1 bar: 3 g/s need 1.5 bar, the pressure rises after the phase starts
    rig = Rig(
        _profile(_flow(2.0, 5.0), _flow(3.0)), flow=lambda t: 0.5 if t < 5 else 2.0,
        pressure=lambda t: 1.0 + 4.0 * max(0.0, t - 5.0),
    )
    rig.until(9.0)
    start, end, reason = _drives(rig)[-1]
    assert rig.run.flow_drives[-1]["phase"] == 1 and reason == "pressure" and end - start < 1.0


def test_backstop_ends_a_drive_whose_signals_never_say_enough() -> None:
    # 4 g/s where the pump gives little more: the extra water is never reached
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    rig.until(5.0)
    (_, end, reason), = _drives(rig)
    assert reason == "backstop" and end == pytest.approx(fm.DRIVE_MAX, abs=0.13)


def test_ends_without_any_scale_data() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR, flow=None)
    rig.until(5.0)
    assert _drives(rig)[0][2] == "backstop" and rig.power < 100.0


def test_ends_when_the_pressure_cap_comes_near_and_never_passes_it() -> None:
    rig = Rig(_profile(_flow(3.0, pressure=2.0)), pressure=lambda t: min(1.9, 0.5 + 1.2 * t))
    rig.until(4.0)
    (_, end, reason), = _drives(rig)
    assert reason == "cap" and end < 1.5
    assert all(c <= 100.0 for _, c in rig.commands)
    assert rig.power < 100.0


def test_a_cap_that_starts_above_the_share_gives_no_drive_power() -> None:
    rig = Rig(_profile(_flow(3.0, pressure=2.0)), pressure=lambda t: 1.9)
    rig.until(2.0)
    assert _drives(rig)[0][2] == "cap" and rig.power < 100.0


def test_sensor_lost_during_the_drive_holds_the_model_power_not_100() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    rig.until(0.5)
    assert rig.run.driving and rig.power == 100.0
    rig.lost = True
    rig.until(3.0)
    (_, end, reason), = _drives(rig)
    assert reason == "sensor" and end == pytest.approx(0.625, abs=0.01)
    assert 0.0 < rig.power < 100.0
    held = rig.power
    rig.until(6.0)
    assert rig.power == held  # no scale: held as in 0089


def test_a_stale_reading_ends_the_drive_at_the_model_power() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    rig.until(0.5)
    rig.silence = True
    rig.until(3.0)
    assert _drives(rig)[0][2] == "sensor" and rig.power < 100.0


def test_ends_at_the_phase_end_and_the_next_phase_does_not_start_from_100() -> None:
    profile = _profile(_flow(4.0, 1.0), {"name": "Pause", "duration": 4.0, "pump": 0, "transition": RAMP})
    rig = Rig(profile, pressure=ONE_BAR)
    rig.until(1.25)
    (_, end, reason), = _drives(rig)
    assert reason == "phase_end" and end == pytest.approx(1.0)
    assert rig.run.from_power < 100.0


def test_ends_at_the_end_of_the_brew() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    rig.until(0.5)
    rig.run.finish(0.5)
    assert _drives(rig) == [(0.0, 0.5, "brew_end")] and not rig.run.driving


def test_the_drive_always_ends() -> None:
    """Also with a pressure that does nothing, a model that is far off and a frozen sensor value."""
    for pressure in (lambda t: 0.0, lambda t: 0.0 if t < 0.1 else 8.5, lambda t: 5.0):
        for params in (MACHINES[0][1], fm.FlowParams(a=3.0, f_m=10.0, f=10.0)):
            rig = Rig(_profile(_flow(4.0)), ("x", params, 10.0, (0.0, 100.0, 1.0)), pressure=pressure)
            rig.until(4.0)
            assert not rig.run.driving


# ------------------------------------------------------------- no learning


def test_the_drive_is_no_data_for_the_trim_the_bands_or_the_steady_pair() -> None:
    rig = Rig(_profile(_flow(4.0, 30.0)), pressure=ONE_BAR, flow=lambda t: 3.0)
    seen: list[str | None] = []
    original = rig.run._ff.sample  # noqa: SLF001

    def sample(t, *args, **kwargs):
        reason = original(t, *args, **kwargs)
        seen.append((t, reason))
        return reason

    rig.run._ff.sample = sample  # noqa: SLF001
    observed: list[float] = []
    observe = rig.run.steady_pair.observe
    rig.run.steady_pair.observe = lambda t, *a: (observed.append(t), observe(t, *a))
    rig.until(6.0)
    end = rig.run.flow_drives[0]["end"]
    early = [r for t, r in seen if t <= end + fm.DELAY_START]
    assert early and None not in early and "drive" in early
    assert all(t >= rig.run._ff.drive_until + pf.FLOW_WAIT for t in observed)  # noqa: SLF001


def test_after_the_drive_the_scale_teaches_again() -> None:
    rig = Rig(_profile(_flow(3.0, 40.0)), pressure=ONE_BAR, flow=lambda t: 3.0)
    rig.until(30.0)
    assert sum(rig.run._ff.sums.seconds.values()) > 3.0  # noqa: SLF001


# ------------------------------------------------------------- old firmware


def test_a_device_without_the_drive_gets_none() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR, device_mode=True, flow_device=True)
    rig.until(3.0)
    assert rig.run.flow_drives == [] and rig.run.take_device_drive() is None
    assert rig.run.device_setpoint()[0] == "flow"


def test_a_device_with_the_drive_is_armed_with_the_start_flow_once() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR, device_mode=True, flow_device=True, device_drive=True)
    rig.step()
    assert rig.run.device_setpoint()[0] == "flow"
    start_flow, water = rig.run.take_device_drive()
    assert start_flow == 0.0 and water > 0.0
    assert rig.run.take_device_drive() is None


def test_the_next_phase_cancels_the_device_drive() -> None:
    rig = Rig(
        _profile(_flow(4.0, 1.0), _flow(3.0)), pressure=ONE_BAR,
        device_mode=True, flow_device=True, device_drive=True,
    )
    rig.step()
    rig.run.take_device_drive()
    rig.until(1.25)
    assert rig.run.take_device_drive() == (fm.DRIVE_CANCEL, None)


def test_the_record_of_a_device_drive_ends_when_the_measured_power_drops() -> None:
    rig = Rig(
        _profile(_flow(4.0)), pressure=ONE_BAR, device_mode=True, flow_device=True, device_drive=True,
        device_power=lambda t: 100.0 if t < 0.8 else 70.0,
    )
    rig.until(3.0)
    (_, end, reason), = _drives(rig)
    assert reason == "device" and end == pytest.approx(0.875, abs=0.01)


# ------------------------------------------------------------------ the cap

# A recorded pull under a 2 bar cap (s after the phase start, bar).
BREW_2 = ((0.0, 0.98), (0.73, 0.99), (1.19, 0.96), (1.66, 1.03), (2.13, 1.07), (2.4, 1.08))


def _brew_2(t: float) -> float:
    value = BREW_2[0][1]
    for start, bar in BREW_2:
        if t >= start:
            value = bar
    return value


def test_brew_2_the_power_follows_the_ramp_at_1_bar_under_a_2_bar_cap() -> None:
    """Base: the cap's loop took over at 0.6 bar and held 11-20 % while the wish went up to 68 %."""
    phase = {**_flow(4.0, pressure=2.0), "transition": {"type": "linear", "duration": 2.0}}
    # as in the brew: a pause before, so the ramp starts at the pump minimum and rises
    rig = Rig(_profile(_power(0, 1.0), phase), pressure=lambda t: _brew_2(max(0.0, t - 1.0)))
    rig.until(3.0)
    wish = rig.run.quantize(rig.run.flow_params.power_for(4.0, rig.filtered))
    assert rig.power == pytest.approx(wish, abs=1.0) and rig.power > 55.0


def test_cap_loop_free_follows_a_rising_wish_and_the_other_does_not() -> None:
    for free, follows in ((True, True), (False, False)):
        loop = pm.CapLoop(free=free)
        for i in range(21):
            wanted = 11.0 + 57.0 * i / 20
            got = loop.update(i * 0.1, 2.0, 1.0, wanted)
        assert (got == pytest.approx(wanted)) is follows


@pytest.mark.parametrize("cap", [2.0, 9.0])
def test_the_free_cap_still_limits_near_its_value(cap: float) -> None:
    loop = pm.CapLoop(free=True)
    for i in range(60):
        pressure = min(cap * 1.2, cap * 0.1 * i / 5)
        power = loop.update(i * 0.1, cap, pressure, 100.0)
    assert power < 40.0


def test_the_cap_of_power_and_flow_phases_is_free_the_flow_limit_is_not() -> None:
    profiles = (
        (_flow(3.0, pressure=2.0), True),
        ({"name": "P", "duration": 5.0, "pump": {"target": "power", "power": 60, "pressure": 2.0}}, True),
        (_pressure_phase(9.0, 5.0, flow=2.0), False),
        (_flow(3.0), False),
    )
    for phase, free in profiles:
        rig = Rig(_profile(phase), device_mode=True)
        rig.step()
        assert rig.run.device_cap_free() is free


# --------------------------------------------------------------- unchanged


def test_stages_without_a_sensor_and_pressure_phases_are_identical_to_the_base() -> None:
    make = importlib.import_module("make_drive_golden")
    stored = json.loads(GOLDEN.read_text())
    now = json.loads(json.dumps(make.scenarios()))
    assert sorted(now) == sorted(stored)
    assert [name for name in stored if now[name] != stored[name]] == []
    for word in ("stage2 ", "stage2 with model", "max flow", "marked step", "flow with transition", "lever"):
        assert any(word in name for name in stored), word


def test_the_free_cap_keeps_no_memory_of_an_earlier_rise() -> None:
    """The pressure rose once (0.7 bar/s), then stands below the cap: the loop is not limiting, so a
    rising wish still goes to the pump."""
    loop = pm.CapLoop(free=True)
    for i in range(20):
        loop.update(i * 0.1, 2.0, min(0.9, 0.2 + 0.07 * i), 20.0)
    for i in range(10):
        before = loop.update(2.0 + i * 0.1, 2.0, 0.9, 20.0)
    assert before <= 20.0
    for i in range(21):
        got = loop.update(3.0 + i * 0.1, 2.0, 0.9, 20.0 + 60.0 * i / 20)
    assert got == pytest.approx(80.0)  # not limiting: the whole wish


def test_the_free_cap_lifts_less_near_the_cap_and_not_at_all_above_it() -> None:
    def after_ramp(pressure: float) -> float:
        loop = pm.CapLoop(free=True)
        for i in range(10):
            loop.update(i * 0.1, 2.0, pressure, 30.0)
        for i in range(11):
            got = loop.update(1.0 + i * 0.1, 2.0, pressure, 30.0 + 60.0 * i / 10)
        return got

    low, middle, high = after_ramp(0.9), after_ramp(1.2), after_ramp(1.5)
    assert low == pytest.approx(90.0) and low > middle > high


# ------------------------------------------------- water the scale does not show


@pytest.mark.parametrize("fill", [2.0, 3.0])
def test_a_line_just_filled_at_full_power_gets_no_drive(fill: float) -> None:
    rig = Rig(_profile(_power(100, fill), _flow(3.0)), pressure=ONE_BAR)
    rig.until(fill + 2.0)
    assert rig.run.flow_drives == []


def test_water_shown_by_the_scale_is_not_counted_twice() -> None:
    rig = Rig(_profile(_flow(2.0, 5.0), _flow(4.0)), pressure=ONE_BAR, flow=lambda t: 0.5 if t < 5 else 2.0)
    rig.until(7.0)
    assert [d["phase"] for d in rig.run.flow_drives] == [0, 1]


def test_drive_credit_counts_the_last_seconds_only() -> None:
    params = MACHINES[0][1]
    one = params.flow(100.0, 1.0)
    samples = [(0.0, 100.0, 1.0), (10.0, 0.0, 1.0)]
    assert fm.drive_credit(samples, 11.0, 0.0, params) == pytest.approx(2.0 * one)
    assert fm.drive_credit(samples, 14.0, 0.0, params) == 0.0
    assert fm.drive_credit(samples, 11.0, 50.0, params) == 0.0
    assert fm.drive_credit([], 11.0, 0.0, params) == 0.0


def test_the_device_gets_less_water_for_what_its_pump_runs_before_the_drive() -> None:
    ha = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    ha.step()
    device = Rig(_profile(_flow(4.0)), pressure=ONE_BAR, device_mode=True, flow_device=True, device_drive=True)
    device.step()
    _start, water = device.run.take_device_drive()
    full = device.run.flow_params.flow(100.0, 1.0)
    assert water == pytest.approx(max(0.0, ha.run._drive.need - full * fm.DRIVE_DEVICE_DELAY), abs=0.05)  # noqa: SLF001


# ------------------------------------------------- the end of a drive


def test_the_tick_in_which_the_cap_ends_the_drive_is_not_above_the_model_power() -> None:
    """The cap's loop limits while the drive's own signals do not say so yet (the pressure is below
    55 % of the cap): the drive ends in that very tick, the record says ``cap`` and the command is at
    most the model power."""
    rig = Rig(_profile(_flow(4.0, pressure=2.0)), pressure=lambda t: 0.3 + 0.55 * t)
    rig.step()
    while rig.power == 100.0:
        assert rig.run.driving
        rig.step()
    (start, end, reason), = _drives(rig)
    assert not rig.run.driving and reason == "cap"
    assert end == pytest.approx(rig.t, abs=0.01)  # rounded
    assert rig.filtered < fm.DRIVE_CAP_SHARE * 2.0
    assert rig.power <= rig.run.quantize(rig.run._drive_goal)  # noqa: SLF001


def test_the_end_of_a_drive_is_not_measured_as_a_step() -> None:
    rig = Rig(_profile(_flow(4.0)), pressure=ONE_BAR)
    probed: list[float] = []
    original = rig.run._probe_command  # noqa: SLF001
    rig.run._probe_command = lambda t, *a: (probed.append(t), original(t, *a))  # noqa: SLF001
    rig.until(5.0)
    (_, end, _), = _drives(rig)
    assert not [t for t in probed if abs(t - end) < 0.01]
    assert rig.commands_between(end - 0.01, end + 0.01), "the drive's end is a command change"
