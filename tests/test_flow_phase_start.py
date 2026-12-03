"""Flow phases of pump profiles: start power (1.1.3b5).

Decision 0067: the start power of a flow phase is the pump model's
prediction (also before anything is learned), from a reliable scale flow,
else from *Flow at 100 %* after a pause (at least half of the power before),
else the power before. Pure tests (no Home Assistant); the profile run is
fed with frames like the integration does.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf, tm  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
# Pumps: (pump minimum F, entity step, true exponent).
PUMPS = [(0.0, 1.0, 1.0), (10.0, 1.0, 1.5), (10.0, 2.0, 0.7), (0.0, 2.0, 2.2)]


def _profile(*phases) -> pf.Profile:
    return pf.parse_profile({"label": "T", "type": "pro", "phases": list(phases)})


def _flow(target: float = 2.0, duration: float = 15.0, name: str = "Flow", **kw) -> dict:
    return {"name": name, "duration": duration, "pump": {"target": "flow", "flow": target}, **kw}


def _power(power: float, duration: float, name: str = "P") -> dict:
    return {"name": name, "duration": duration, "pump": power}


def _expected(power: float, ratio: float, gamma: float, pump_min: float, grid) -> float:
    """The start power by hand: profile %, power law, back, on the grid."""
    base = (power - pump_min) / (100.0 - pump_min) * 100.0
    wanted = min(100.0, base * ratio ** (1.0 / gamma))
    physical = pump_min + wanted / 100.0 * (100.0 - pump_min)
    return grid.quantize(physical, pump_min)


# ------------------------------------------------------------ start power


def _steady(r, t_to, flow, power, w0=0.0, t_from=0.0, dt=0.1):
    """Frames every ``dt`` s up to ``t_to`` with a steady flow (weight
    ``w0 + flow * t``) at ``power`` in effect; the command at the end (the
    scale flow of the profile run's frames, reliable after FLOW_WAIT)."""
    t = t_from
    r.update(t, w0 + flow * t, flow, power)
    while t < t_to - 1e-9:
        t = round(t + dt, 6)
        r.update(t, w0 + flow * t, flow, power)
    return r.command


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
@pytest.mark.parametrize("count", [0, 3])
def test_start_power_from_the_flow_at_the_phase_change(pump_min, step, gamma, count) -> None:
    """(a) The flow now and the power in effect, with the model - at count 0
    the start value, flow proportional to power - or a learned exponent."""
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma = gamma if count else 1.0
    model.count = count
    use = model.gamma
    prof = _profile(_power(100, 6), _flow(2.0))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model, full_flow=5.4)
    new = _steady(r, 6.0, 4.6, 100.0)
    assert r.index == 1
    assert new == _expected(100.0, 2.0 / 4.6, use, pump_min, grid)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_MEASURED
    assert entry["start_power"] == new and entry["target_flow"] == 2.0 and entry["phase"] == 1


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_uses_the_power_in_effect(pump_min, step, gamma) -> None:
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    prof = _profile(_power(70, 6), _flow(1.5))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model)
    new = _steady(r, 6.0, 3.0, 70.0)
    assert new == _expected(70.0, 1.5 / 3.0, gamma, pump_min, grid)


def _after_pause(pump_min, step, gamma, target, full_flow=5.4):
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    prof = _profile(_power(100, 1), _power(0, 4, "Pause"), _flow(target))
    r = pf.ProfileRun(prof, pump_min=pump_min, grid=grid, model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(1.0, 0.0, 0.0, 100.0)
    r.update(1.5, 0.0, 0.0, 0.0)
    new = r.update(5.0, 0.0, 0.0, 0.0)
    assert r.index == 2
    return r, new, grid


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_after_a_pause_from_the_flow_at_100(pump_min, step, gamma) -> None:
    """(b) After a pause: from *Flow at 100 %*, profile % for
    ``target / full_flow`` (Q(p)/Q(100) = (p/100)^gamma), when that is above
    half of the power before (100 %, in profile %)."""
    target = 4.0  # 4 / 5.4 -> above the floor for every gamma here
    r, new, grid = _after_pause(pump_min, step, gamma, target)
    wanted = _expected(100.0, target / 5.4, gamma, pump_min, grid)
    floor = _expected(100.0, 0.5, 1.0, pump_min, grid)  # 50 % profile
    assert wanted > floor
    assert new == wanted
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert r.flow_phases[0]["start_floored"] is False


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_start_power_after_a_pause_has_a_floor_of_half(pump_min, step, gamma) -> None:
    """A target far below *Flow at 100 %* (a puck delivers less than the
    flow measured without one): at least 50 % in profile % (before the
    pump minimum mapping and the grid), marked in the record."""
    r, new, grid = _after_pause(pump_min, step, gamma, 0.8)
    assert _expected(100.0, 0.8 / 5.4, gamma, pump_min, grid) < new
    assert new == _expected(100.0, 0.5, 1.0, pump_min, grid)
    assert pf.profile_percent(new, pump_min) == pytest.approx(50.0, abs=step)
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert r.flow_phases[0]["start_floored"] is True


@pytest.mark.parametrize(("pump_min", "step", "gamma"), PUMPS)
def test_no_flow_without_a_pause_is_the_power_before(pump_min, step, gamma) -> None:
    """Before the first drops (no flow yet, no pause): not *Flow at 100 %*
    (the puck is not in it) but the power before, as before 1.1.3b5."""
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    model.gamma, model.count = gamma, 2
    r = pf.ProfileRun(
        _profile(_power(100, 1), _flow(2.0)), pump_min=pump_min, grid=grid, model=model,
        full_flow=5.4,
    )
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(1.0, 0.0, 0.0, 100.0)
    assert r.index == 1 and r.command == 100.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS
    assert r.flow_phases[0]["start_floored"] is False


def test_a_flow_shown_while_the_pump_is_off_is_not_a_base() -> None:
    """A flow shown while the pump is off (the cup still drips) is not a
    base: the power in effect is 0, so the flow at 100 % is used."""
    model = tm.ThrottleModel()
    prof = _profile(_power(0, 4, "Pause"), _flow(2.0))
    r = pf.ProfileRun(prof, pump_min=10.0, model=model, full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    new = r.update(4.0, 1.0, 0.8, 0.0)
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    assert new == pytest.approx(10.0 + 90.0 * 0.5, abs=1.0)  # the floor of half


@pytest.mark.parametrize("full_flow", [None, 0.0, -1.0])
def test_start_power_falls_back_without_the_flow_at_100(full_flow) -> None:
    """(c) Neither flow nor a measured *Flow at 100 %* (0 = not measured):
    the power before, after a pause 100 % - as before 1.1.3b5."""
    model = tm.ThrottleModel()
    r = pf.ProfileRun(_profile(_power(80, 2), _flow(2.0)), model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 80.0)
    r.update(2.0, 0.0, 0.0, 80.0)
    assert r.index == 1 and r.command == 80.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS
    r = pf.ProfileRun(_profile(_power(0, 2, "Pause"), _flow(2.0)), model=model, full_flow=full_flow)
    r.update(0.0, 0.0, 0.0, 100.0)
    assert r.update(2.0, 0.0, 0.0, 0.0) == 100.0
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS


def test_start_power_without_a_model_uses_the_start_value() -> None:
    """A run without a pump model (a test, a caller) predicts with the start
    value, not 100 %."""
    r = pf.ProfileRun(_profile(_power(80, 6), _flow(2.0)))
    assert _steady(r, 6.0, 4.0, 80.0) == 40.0


def test_start_power_is_not_limited() -> None:
    """Unlike Target time's first step (half the power at most) the start
    goes all the way: 100 % -> 5.9 g/s to 1.5 g/s is a quarter."""
    r = pf.ProfileRun(_profile(_power(100, 6), _flow(1.5)), model=tm.ThrottleModel())
    assert _steady(r, 6.0, 6.0, 100.0) == 25.0
    # Beyond 100 %: clamped.
    r = pf.ProfileRun(_profile(_power(100, 6), _flow(4.5)), model=tm.ThrottleModel())
    _steady(r, 6.0, 1.0, 100.0)
    assert r.index == 1 and r.command == 100.0


def test_start_power_on_the_pump_floor() -> None:
    """Pump minimum 10: a target far below what the pump delivers goes to
    the floor (0 % profile), not below."""
    r = pf.ProfileRun(
        _profile(_power(100, 6), _flow(0.3)), pump_min=10.0, model=tm.ThrottleModel()
    )
    assert _steady(r, 6.0, 6.0, 100.0) == pytest.approx(10.0 + 90.0 * 0.05, abs=0.51)


def _real_signal(data, idle_interval):
    """The fixture's weights through the integration's signal path: the
    outlier filter and the Theil-Sen flow estimate, which is never cleared
    and has seen idle frames (``idle_interval`` s apart, 3 s before the
    pump starts; None: none) - what the profile run really gets."""
    from throttle_sim import sm

    filt, est = sm.SampleFilter(), sm.FlowEstimator()
    offset = data["relay_offset"]
    frames = []
    if idle_interval:
        t = -3.0
        while t < data["frames"][0][0] + offset:
            frames.append((t, 0.0))
            t += idle_interval
    frames += [(t + offset, w) for t, w, _ in data["frames"]]
    prof = _profile(*data["profile_phases"])
    r = pf.ProfileRun(
        prof, pump_min=data["pump_min"], grid=tm.PowerGrid(0.0, 100.0, 1.0),
        model=tm.ThrottleModel(), full_flow=data["full_flow"],
    )
    power = 100.0
    started = False
    for t, w in frames:
        for ft, fw, shift in filt.feed(t, w):
            flow = est.feed(ft, fw, shift)
            if ft < 0:
                continue  # before the pump started: only the estimate learns
            if not started:
                r.update(0.0, None, None, power)
                started = True
            new = r.update(ft, fw, flow, power)
            if new is not None:
                power = new
            if r.index == 1:
                return r, flow
    raise AssertionError("no phase change")


@pytest.mark.parametrize("idle", [None, 0.1, 0.3, 0.5])
def test_fixture_start_power_of_the_first_test_brew(idle) -> None:
    """The real brew of 2026-12-03 (no coffee): "New profile", phase 2 a
    flow phase of 2 g/s after ONE second at 100 %, pump minimum 10 %. The
    code before 1.1.3b5 started it at 100 % (stored power trace). On the
    integration's real signal path (outlier filter, Theil-Sen estimate with
    idle frames before) the flow at that moment is not yet reliable (the
    pump started one second ago, the estimate has no frames of this shot
    for its window), so the start is the power before: 100 %, source
    ``previous``, with the reason in the record - not 34 % from a flow
    that does not show the water yet."""
    data = json.loads((FIXTURES / "flow_phase_new_profile_2026-12-03.json").read_text())
    assert data["stored_power"][0][1] == 100.0 and data["stored_power"][1][1] == 86.0
    r, flow = _real_signal(data, idle)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_PREVIOUS, (idle, flow, entry)
    assert entry["start_power"] == 100.0
    assert entry["flow_unreliable"] in (
        pf.FLOW_UNRELIABLE_CHANGED, pf.FLOW_UNRELIABLE_FRAMES
    ) or flow <= pf.FLOW_MIN  # an estimate flattened by idle frames shows no flow at all


def _reliability_run(*, jump_at=None, jump=0.0, late_change=None, until=None):
    """100 % for 6 s with a steady 4 g/s, then a flow phase of 2 g/s;
    ``late_change`` (s): power drops to 70 % there (the phase before is two
    phases, the second one 70 % to the phase change at 6 s)."""
    phases = [_power(100, late_change or 6.0)]
    if late_change:
        phases.append(_power(70, 6.0 - late_change, "Lower"))
    phases.append(_flow(2.0))
    r = pf.ProfileRun(_profile(*phases), model=tm.ThrottleModel(), full_flow=5.4)
    t, power, w = 0.0, 100.0, 0.0
    r.update(0.0, 0.0, 0.0, power)
    while r.index < len(phases) - 1 and t < 10.0:
        t = round(t + 0.1, 6)
        w += 0.4
        shown = w + (jump if jump_at is not None and t >= jump_at else 0.0)
        if late_change and t > late_change:
            power = 70.0  # the flow estimate still shows the old 4 g/s
        new = r.update(t, shown, 4.0, power)
        if new is not None and late_change is None:
            power = new
    return r


def test_a_steady_flow_for_flow_wait_is_used() -> None:
    r = _reliability_run(late_change=2.0)  # power unchanged for 4 s >= FLOW_WAIT
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_MEASURED and entry["flow_unreliable"] is None
    assert entry["start_power"] == pytest.approx(70.0 * 2.0 / 4.0, abs=1.0)


def test_a_flow_that_does_not_show_the_last_power_change_is_not_used() -> None:
    """100 % for 9 s, 40 % for 2 s, then the flow phase: the flow still
    shows the 100 % (the estimate trails by FLOW_WAIT); paired with the 40 %
    it would give 23 % for a target of 1.5 g/s. The power before (40 %) is
    the start instead."""
    prof = _profile(_power(100, 9.0), _power(40, 2.0, "Low"), _flow(1.5))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    t, w = 0.0, 0.0
    r.update(0.0, 0.0, 0.0, 100.0)
    power = 100.0
    while r.index < 2 and t < 15.0:
        t = round(t + 0.1, 6)
        w += 0.6
        new = r.update(t, w, 6.0, power)  # the flow estimate still reads 6 g/s
        if new is not None:
            power = new
    entry = r.flow_phases[0]
    assert r.index == 2 and entry["source"] == pf.FLOW_START_PREVIOUS
    assert entry["flow_unreliable"] == pf.FLOW_UNRELIABLE_CHANGED
    assert entry["start_power"] == 40.0


@pytest.mark.parametrize("jump", [4.5, 8.0, -4.0])
def test_a_timer_key_jump_near_the_phase_change_is_not_flow(jump) -> None:
    """A 4.5 g jump (below the outlier filter's 5 g) or an 8 g one (confirmed
    level change) within FLOW_WAIT before the change: the estimate may read
    phantom flow; the start is the power before."""
    r = _reliability_run(jump_at=4.0, jump=jump)
    entry = r.flow_phases[0]
    assert entry["source"] == pf.FLOW_START_PREVIOUS and entry["start_power"] == 100.0
    assert entry["flow_unreliable"] == pf.FLOW_UNRELIABLE_JUMP


def test_an_old_jump_does_not_matter() -> None:
    r = _reliability_run(jump_at=1.0, jump=4.5)  # 5 s before the change
    assert r.flow_phases[0]["source"] == pf.FLOW_START_MEASURED


def test_too_few_frames_of_this_shot_are_not_enough() -> None:
    """Frames sparser than the flow window needs (or not from this shot)."""
    prof = _profile(_power(100, 6.0), _flow(2.0))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    for t in (3.0, 4.5, 6.0):
        r.update(t, 4.0 * t, 4.0, 100.0)
    assert r.flow_phases[0]["flow_unreliable"] == pf.FLOW_UNRELIABLE_FRAMES
    assert r.flow_phases[0]["source"] == pf.FLOW_START_PREVIOUS


def test_clock_ticks_are_not_frames() -> None:
    """A tick repeats the last frame: it must not make a silent scale look
    like many frames."""
    prof = _profile(_power(100, 6.0), _flow(2.0))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(3.0, 12.0, 4.0, 100.0)
    t = 3.0
    while t < 6.0:
        t = round(t + 0.25, 6)
        r.update(t, 12.0, 4.0, 100.0, fresh=False)
    assert r.flow_phases[0]["flow_unreliable"] == pf.FLOW_UNRELIABLE_FRAMES



# ----------------------------------------------------------- store


def test_old_journals_and_records_load_unchanged() -> None:
    """Entries without a ``phase`` (every journal before 1.1.3b5) replay as
    before; a brew record without ``flow_phases`` is a plain record."""
    old = {
        "base": tm.ThrottleModel().to_dict(),
        "entries": [
            {"brew_id": "b1", "start": "s", "d_from": 100.0, "d_to": 60.0, "ratio": 0.55,
             "pump_min": 10.0, "t": "x"},
        ],
    }
    journal = tm.parse_throttle_journal(old, 10.0)
    assert "phase" not in journal.entries[0] and journal.entries[0]["pump_min"] == 10.0
    model = tm.ThrottleModel()
    tm.throttle_update(model, journal.entries[0], 10.0)
    assert journal.replay().to_dict() == model.to_dict()
    assert journal.to_dict()["entries"][0] == old["entries"][0]




def test_flow_phase_records_are_plain_json() -> None:
    prof = _profile(_power(100, 6), _flow(2.0, 20.0))
    r = pf.ProfileRun(prof, model=tm.ThrottleModel(), full_flow=5.4)
    _steady(r, 6.0, 4.0, 100.0)
    entry = r.flow_phases[0]
    assert json.loads(json.dumps(entry)) == entry
    assert set(entry) == {
        "phase", "target_flow", "start_power", "source", "start_floored", "flow_unreliable",
    }


def test_unknown_keys_of_other_versions_do_not_disturb_the_stores() -> None:
    """Journal entries with a ``phase`` key and records with learning fields
    (from a pre-release of this work) load as they are; the journal replays
    the model from the entries' numbers only."""
    base = tm.ThrottleModel().to_dict()
    data = {"base": base, "entries": [
        {"brew_id": "b", "start": "s", "d_from": 100.0, "d_to": 50.0, "ratio": 0.4,
         "pump_min": 10.0, "phase": 1, "t": "x"},
    ]}
    journal = tm.parse_throttle_journal(json.loads(json.dumps(data)), 10.0)
    assert journal.entries[0]["phase"] == 1
    model = tm.ThrottleModel()
    tm.throttle_update(model, journal.entries[0], 10.0)
    assert journal.replay().to_dict() == model.to_dict()


# ----------------------------------------------------------- jump check


def test_the_jumps_of_the_stored_brew_are_no_disturbance() -> None:
    """The real brew of 2026-12-03 has 3.1 g between frames 0.55 s and
    0.62 s apart: a real flow of 5.6 g/s pours that. The jump rule is time
    based (3 g + 8 g/s x dt, as the outlier filter), so it stays quiet."""
    data = json.loads((FIXTURES / "flow_phase_new_profile_2026-12-03.json").read_text())
    offset = data["relay_offset"]
    for t_to in (24.5, 29.5):
        r = pf.ProfileRun(_profile(_power(100, 60), _flow(2.0)), model=tm.ThrottleModel())
        r.update(0.0, 0.0, 0.0, 100.0)
        for t, w, _f in data["frames"]:
            if t + offset <= t_to:
                r.update(t + offset, w, 4.5, 100.0)
        assert r._flow_unreliable(t_to) is None, t_to  # noqa: SLF001


@pytest.mark.parametrize("jump", [6.0, 8.0])
def test_a_timer_key_jump_in_the_stored_frames_is_a_disturbance(jump) -> None:
    """The same frames (0.25 s apart) with a 6 g or 8 g step at one frame
    (the scale's timer key) are a disturbance: more than 3 g + 8 g/s x dt
    = 5 g there (4.5 g at 0.1 s frames: see the synthetic test above)."""
    data = json.loads((FIXTURES / "flow_phase_new_profile_2026-12-03.json").read_text())
    offset = data["relay_offset"]
    r = pf.ProfileRun(_profile(_power(100, 60), _flow(2.0)), model=tm.ThrottleModel())
    r.update(0.0, 0.0, 0.0, 100.0)
    for t, w, _f in data["frames"]:
        if t + offset <= 24.5:
            r.update(t + offset, w + (jump if t >= 23.5 else 0.0), 4.5, 100.0)
    assert r._flow_unreliable(24.5) == pf.FLOW_UNRELIABLE_JUMP  # noqa: SLF001


def test_a_scale_of_about_2_hz_has_enough_frames() -> None:
    """The flow estimate needs FLOW_MIN_FRAMES (4) frames; a scale with a
    frame every 0.55 s gives 4 in the 2 s window and is not rejected."""
    from custom_components.coffee_assistant.stop_model import FLOW_MIN_FRAMES

    assert FLOW_MIN_FRAMES == 4
    r = pf.ProfileRun(_profile(_power(100, 60), _flow(2.0)), model=tm.ThrottleModel())
    r.update(0.0, 0.0, 0.0, 100.0)
    t = 0.0
    while t < 6.05:
        t = round(t + 0.55, 6)
        r.update(t, 4.0 * t, 4.0, 100.0)
    assert r._flow_unreliable(t) is None  # noqa: SLF001
