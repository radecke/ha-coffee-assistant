"""Pump profiles with pressure (1.2.0a1): format, executor, built-ins.

No Home Assistant needed (the integration level is in
``test_pressure_profiles_ha.py``). The loop simulation with its acceptance
table is ``tests/sim/pressure_sim.py`` (``tests/sim/pressure_stage2.md``).

The GaggiMate fixture is real: ``fixtures/gaggimate_pro_profiles_459b16f.json``
holds "LM Leva" (pressure targets with a flow limit, pressure exits) and
"LM Leva 2" (a flow phase with a pressure limit) from the GaggiMate project
(``jniebuhr/gaggimate``, ``web/src/mocks/profiles.json``, commit 459b16f), copied
unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

from throttle_sim import pf, tm  # noqa: E402

import pressure_sim  # noqa: E402

from custom_components.coffee_assistant import pressure_model as pm  # noqa: E402

GAGGIMATE = json.loads(
    (Path(__file__).parent / "fixtures" / "gaggimate_pro_profiles_459b16f.json").read_text()
)


def _profile(*phases, label="Test", **extra) -> dict:
    return {"label": label, "type": "pro", "phases": list(phases), **extra}


def _phase(pump=100, duration=10, **kw) -> dict:
    return {"name": kw.pop("name", "P"), "duration": duration, "pump": pump, **kw}


def _press(value=9.0, flow=None, **kw) -> dict:
    pump: dict = {"target": "pressure", "pressure": value}
    if flow is not None:
        pump["flow"] = flow
    return _phase(pump=pump, **kw)


def _ok(data, **kw):
    return pf.parse_profile(data, pressure=True, **kw)


def _raises(data, fragment: str, *, pressure: bool = True, **kw) -> pf.ProfileError:
    with pytest.raises(pf.ProfileError) as err:
        pf.parse_profile(data, pressure=pressure, **kw)
    assert fragment in str(err.value), (fragment, str(err.value))
    return err.value


# --------------------------------------------------------------- format


def test_pressure_phase_cap_and_exit_parse() -> None:
    p = _ok(_profile(
        _press(9, flow=2.5, targets=[{"type": "pressure", "operator": "lte", "value": 2}]),
        _phase(pump={"target": "power", "power": 80, "pressure": 6}),
        _phase(pump={"target": "flow", "flow": 2.0, "pressure": 9.5}),
        _phase(pump=60),
    ))
    a, b, c, d = p.phases
    assert (a.pressure, a.flow_limit, a.power, a.flow, a.pressure_cap) == (9.0, 2.5, None, None, None)
    assert a.targets == (pf.Target("pressure", "lte", 2.0),)
    assert (b.power, b.pressure_cap, b.pressure, b.flow) == (80.0, 6.0, None, None)
    assert (c.flow, c.pressure_cap, c.power, c.pressure) == (2.0, 9.5, None, None)
    assert (d.power, d.pressure_cap, d.flow_limit) == (60.0, None, None)
    assert p.needs_pressure
    assert not _ok(_profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 6}))).needs_pressure
    assert not _ok(_profile(_phase(pump={"target": "power", "power": 50, "pressure": 6}))).needs_pressure


def test_pressure_limits_and_errors() -> None:
    lo, hi = pf.PRESSURE_TARGET_MIN, pf.PRESSURE_TARGET_MAX
    assert (lo, hi, pf.PRESSURE_STEP) == (0.1, 16.0, 0.1)
    for value in (lo, 3.3, hi):
        assert _ok(_profile(_press(value))).phases[0].pressure == value
    for value in (0.0, lo - 0.01, hi + 0.01, -1, 100):
        err = _raises(_profile(_press(value)), "pump pressure must be")
        assert err.code == pf.CODE_RANGE and err.path == "phases[0].pump.pressure"
        assert err.params == {"min": lo, "max": hi}
    assert _raises(_profile(_press("x")), "must be a number").code == pf.CODE_NUMBER
    assert _raises(_profile(_phase(pump={"target": "pressure"})), "pump pressure").code == pf.CODE_REQUIRED
    # The flow limit of a pressure phase: 0 or less = no limit (GaggiMate
    # writes 0), above the flow maximum is refused.
    for flow in (0, -1):
        assert _ok(_profile(_press(9, flow=flow))).phases[0].flow_limit is None
    err = _raises(_profile(_press(9, flow=pf.FLOW_TARGET_MAX + 0.1)), "pump flow limit must be")
    assert err.path == "phases[0].pump.flow"
    assert _ok(_profile(_press(9, flow=pf.FLOW_TARGET_MAX))).phases[0].flow_limit == pf.FLOW_TARGET_MAX
    # A cap: the same range, on power and flow phases only; 0 or less = no
    # cap (GaggiMate writes 0). Above the range the import and the editor
    # (``strict_min``) refuse it, a stored profile ignores it (F1).
    for pump in ({"target": "power", "power": 50, "pressure": 17}, {"target": "flow", "flow": 2, "pressure": lo - 0.05}):
        assert _raises(
            _profile(_phase(pump=pump)), "pressure limit must be", strict_min=True
        ).path == "phases[0].pump.pressure"
        assert _ok(_profile(_phase(pump=pump))).phases[0].pressure_cap is None
    for value in (0, -1):
        pump = {"target": "flow", "flow": 2, "pressure": value}
        for strict in (True, False):
            assert _ok(_profile(_phase(pump=pump)), strict_min=strict).phases[0].pressure_cap is None
    assert _ok(_profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 6}))).phases[0].pressure_cap == 6
    assert _raises(_profile(_phase(pump={"target": "power", "power": 101})), "pump power must be")
    assert _raises(_profile(_phase(pump={"target": "volume"})), "'flow', 'power', 'pressure' or 'pause'")
    # An exit: 0 to the maximum, both operators; wrong type or range is refused.
    for op in ("gte", "lte"):
        t = _ok(_profile(_phase(targets=[{"type": "pressure", "operator": op, "value": 0}]))).phases[0].targets
        assert t == (pf.Target("pressure", op, 0.0),)
    assert _raises(_profile(_phase(targets=[{"type": "pressure", "value": 17}])), "pressure target must be").code == pf.CODE_RANGE
    # Still refused: pumped volume, transitions over it.
    _raises(_profile(_phase(targets=[{"type": "pumped", "value": 30}])), "needs a pressure sensor")
    _raises(_profile(_phase(transition={"type": "linear", "duration": 1, "target": "pumped"})), "not supported")
    _raises(_profile(_phase(transition={"type": "linear", "duration": 1, "target": "volumetric"})), "not supported")


def test_without_a_sensor_pressure_phases_and_exits_are_refused() -> None:
    """Import and editor (``pressure=False``): the same message as before 1.2."""
    for data in (
        _profile(_press(9)),
        _profile(_phase(targets=[{"type": "pressure", "value": 4}])),
    ):
        err = _raises(data, "needs a pressure sensor", pressure=False)
        assert err.code == pf.CODE_STAGE2
    _, errors = pf.validate_profile(_profile(_press(9), _phase(targets=[{"type": "pressure", "value": 4}])))
    assert [(e.path, e.code) for e in errors] == [
        ("phases[0].pump", pf.CODE_STAGE2), ("phases[1].targets[0].type", pf.CODE_STAGE2)]
    # A cap alone is accepted (it just does not act without a sensor).
    assert not pf.parse_profile(
        _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 6}))).needs_pressure
    # Built-ins are valid whatever the station has.
    assert pf.validate_profile(pf.builtin("classic_9_bar").to_json(), builtin=True)[1] == []


def test_round_trip_and_unknown_fields_kept() -> None:
    data = _profile(
        _press(9, flow=2.5, targets=[{"type": "pressure", "operator": "gte", "value": 7}],
               transition={"type": "ease-in", "duration": 2}, x_mine=1),
        _phase(pump={"target": "power", "power": 80, "pressure": 6}),
        x_format=2, x_top=["a"],
    )
    p = _ok(data)
    again = _ok(json.loads(json.dumps(p.to_json())))
    assert again == p and again.to_json() == p.to_json()
    assert p.to_json()["phases"][0]["x_mine"] == 1 and p.to_json()["x_top"] == ["a"]


def test_gaggimate_pro_profile_imports_and_round_trips() -> None:
    """A real GaggiMate Pro profile with pressure targets, flow limits and
    pressure exits (fixture header: repo, path, commit)."""
    assert GAGGIMATE["_source"]["commit"].startswith("459b16f")
    leva, leva2 = GAGGIMATE["profiles"]
    # Without a sensor: refused with the clear message, at the first pressure phase.
    err = _raises(leva, "needs a pressure sensor", pressure=False, strict_top=True, strict_min=True)
    assert err.path == "phases[0].pump"
    p = _ok(leva, strict_top=True, strict_min=True)
    assert [x.pressure for x in p.phases] == [4.0, 1.0, 8.0, 8.0]
    assert [x.flow_limit for x in p.phases] == [2.0, 1.0, 2.0, 1.5]
    assert p.phases[0].targets == (pf.Target("pressure", "gte", 4.5),)  # operator omitted: gte
    assert p.phases[3].targets == (pf.Target("volumetric", "gte", 36.0),)
    assert [x.duration for x in p.phases] == [3, 5, 3, 20]
    # The last phase's weight exit is the shot's target (not a phase end).
    assert [(t.type, t.value) for t in pf.stop_exits(p)] == [("volumetric", 36.0)]
    # Export and import again: the same profile; the unknown fields stay.
    exported = json.loads(json.dumps(p.to_json()))
    assert exported["phases"][0]["pump"] == {"target": "pressure", "pressure": 4, "flow": 2}
    assert exported["phases"][0]["phase"] == "preinfusion" and exported["x_format"] == 2
    assert _ok(exported, strict_top=True, strict_min=True) == p
    p2 = _ok(leva2, strict_top=True, strict_min=True)
    hold = p2.phases[3]  # a flow phase with a pressure limit
    assert (hold.flow, hold.pressure_cap, hold.pressure, hold.flow_limit) == (1.5, 8.0, None, None)
    assert _ok(json.loads(json.dumps(p2.to_json()))) == p2
    # Every phase of the real profiles has its pressure inside the limits.
    for q in (p, p2):
        assert all(pf.PRESSURE_TARGET_MIN <= (x.pressure or x.pressure_cap or 1) <= pf.PRESSURE_TARGET_MAX for x in q.phases)


def test_pressure_is_an_adjustable_recipe_value() -> None:
    data = _profile(
        _press(9, targets=[{"type": "pressure", "operator": "gte", "value": 7}]),
        x_params=[
            {"key": "p_a_pressure", "phase": 0, "field": "pressure"},
            {"key": "p_a_exit", "phase": 0, "field": "targets[0].value"},
        ],
    )
    p = _ok(data)
    assert pf.own_param_values(p) == {"p_a_pressure": 9.0, "p_a_exit": 7.0}
    spec = {param.key: pf.own_param_spec(p, param) for param in p.own_params}
    assert spec["p_a_pressure"]["unit"] == "bar" and spec["p_a_pressure"]["step"] == 0.1
    assert (spec["p_a_pressure"]["min"], spec["p_a_pressure"]["max"]) == (0.1, 16.0)
    assert spec["p_a_exit"]["unit"] == "bar" and spec["p_a_exit"]["target_type"] == "pressure"
    # A power phase has no pressure field to adjust.
    _raises({**data, "phases": [_phase(pump=50)]}, "not an adjustable value")
    applied = pf.with_params(p, {"p_a_pressure": 30, "p_a_exit": 5.5})
    assert applied.phases[0].pressure == 16.0 and applied.phases[0].targets[0].value == 5.5


# ------------------------------------------------------------ built-ins


def test_builtins_classic_and_lever() -> None:
    classic, lever = pf.builtin("classic_9_bar"), pf.builtin("lever_9_6_bar")
    assert (classic.id, lever.id) == ("classic_9_bar", "lever_9_6_bar")
    assert pf.display_name("classic_9_bar", "en") == "Classic 9 bar"
    assert pf.display_name("classic_9_bar", "de") == "Klassisch 9 bar"
    assert pf.display_name("lever_9_6_bar", "en") == "Lever 9→6 bar"
    assert pf.display_name("lever_9_6_bar", "de") == "Hebel 9→6 bar"
    pre, brew = classic.phases
    assert (pre.pressure, pre.duration, pre.targets) == (3.0, 12.0, (pf.Target("volumetric", "gte", 1.0),))
    assert (brew.pressure, brew.transition, brew.transition_duration) == (9.0, "ease-in", 2.0)
    assert not brew.targets  # until the auto-stop (Brew Ratio)
    pre, peak, decline = lever.phases
    assert (pre.pressure, pre.duration, pre.targets) == (3.0, 12.0, (pf.Target("volumetric", "gte", 1.0),))
    assert (peak.pressure, peak.duration) == (9.0, 8.0)
    assert (decline.pressure, decline.transition, decline.transition_duration) == (6.0, "linear", 15.0)
    assert not decline.targets
    assert classic.needs_pressure and lever.needs_pressure
    assert pf.manual_stop(classic) is False and pf.manual_stop(lever) is False
    # The Leistungs-Hebel-Annäherung stays as it was.
    old = pf.builtin("lever")
    assert [p.power for p in old.phases] == [100, 100, 60] and not old.needs_pressure
    # (The first-drop deadline is removed since 1.1.4b2: no deadline assertion.)


def test_library_lists_the_pressure_builtins_only_with_a_sensor() -> None:
    lib = pf.ProfileLibrary()
    assert lib.pressure is False
    assert [p.id for p in lib.profiles] == [
        "standard", "soft_preinfusion", "blooming", "allonge", "lever", "target_time"]
    with pytest.raises(pf.LibraryError) as err:
        lib.select("classic_9_bar")
    assert err.value.key == pf.ERR_PRESSURE
    own = _ok(_profile(_press(9), label="Druck"))
    lib.add(own)
    assert [p.label for p in lib.profiles][-1] == "Druck"  # an own one stays listed
    with pytest.raises(pf.LibraryError):
        lib.select("Druck")
    lib.select("lever")
    # A built-in is found by id either way (a recipe may name it).
    assert lib.get("classic_9_bar") is pf.builtin("classic_9_bar")
    lib.pressure_fn = lambda: True
    assert [p.id for p in lib.profiles][:8] == [
        "standard", "soft_preinfusion", "blooming", "allonge", "lever", "target_time",
        "classic_9_bar", "lever_9_6_bar"]
    assert lib.select("classic_9_bar").id == "classic_9_bar"
    assert lib.select("Druck").label == "Druck"
    # A stored profile with pressure phases loads without a sensor (it is
    # kept, only not selectable).
    lib2 = pf.ProfileLibrary()
    assert lib2.load({"active": "standard", "user": [own.to_json()]}) == 0
    assert lib2.get("Druck") is not None


# -------------------------------------------------------------- executor


def _run(profile, **kw) -> pf.ProfileRun:
    return pf.ProfileRun(
        profile, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), pressure_enabled=True,
        max_pressure=9.0, **kw,
    )


def _drive(prun, series, *, lost_from=None, weight=None, flow=None):
    """``series``: (t, pressure) pairs; returns the commands as (t, %)."""
    out = []
    for t, p in series:
        lost = lost_from is not None and t >= lost_from
        new = prun.update(
            t, weight, flow, prun.command, False,
            pressure=None if lost else p, pressure_lost=lost,
        )
        if new is not None:
            out.append((t, new))
    return out


def _steps(t0, t1, value, dt=0.05):
    n = round((t1 - t0) / dt)
    return [(round(t0 + i * dt, 3), value) for i in range(n + 1)]


def test_pressure_exit_holds_0_3_s_and_outliers_do_not_count() -> None:
    prof = _ok(_profile(
        _phase(pump=50, duration=60, targets=[{"type": "pressure", "operator": "gte", "value": 5}]),
        _phase(pump=80, duration=60),
    ))
    r = _run(prof)
    r.update(0.0, None, None, 100.0, False, pressure=2.0)
    r.update(1.0, None, None, 100.0, False, pressure=6.0)  # met from here
    r.update(1.29, None, None, 100.0, False, pressure=6.0)
    assert r.index == 0, "0.29 s is not enough"
    r.update(1.31, None, None, 100.0, False, pressure=6.0)
    assert r.index == 1, "0.31 s is"
    assert r.phases[1][3] == "pressure"
    # An outlier below the threshold restarts the hold.
    r = _run(prof)
    r.update(0.0, None, None, 100.0, False, pressure=2.0)
    r.update(1.0, None, None, 100.0, False, pressure=6.0)
    r.update(1.15, None, None, 100.0, False, pressure=3.0)  # a dip
    r.update(1.2, None, None, 100.0, False, pressure=6.0)
    r.update(1.45, None, None, 100.0, False, pressure=6.0)
    assert r.index == 0
    r.update(1.51, None, None, 100.0, False, pressure=6.0)
    assert r.index == 1
    # A single spike above the threshold never counts.
    r = _run(prof)
    for t, p in [(0.0, 2.0), (0.5, 9.0), (0.6, 2.0), (1.0, 2.0), (3.0, 2.0)]:
        r.update(t, None, None, 100.0, False, pressure=p)
    assert r.index == 0


def test_pressure_exit_lte_and_it_only_ends_the_phase() -> None:
    prof = _ok(_profile(
        _phase(pump=70, duration=60, targets=[{"type": "pressure", "operator": "lte", "value": 2}]),
    ))
    r = _run(prof)
    r.update(0.0, None, None, 100.0, False, pressure=8.0)
    r.update(1.0, None, None, 100.0, False, pressure=1.5)
    r.update(1.35, None, None, 100.0, False, pressure=1.5)
    # The only phase ended (reason "pressure"); the shot goes on at 100 %,
    # nothing ends it but the auto-stop or the user.
    assert r.done and r.phases[-1][3] == "pressure"
    assert r.command == 100.0


def test_pressure_exit_is_skipped_without_a_reading() -> None:
    prof = _ok(_profile(
        _phase(pump=50, duration=5, targets=[{"type": "pressure", "operator": "gte", "value": 5}]),
        _phase(pump=80, duration=60),
    ))
    for kw in (dict(pressure=None), dict(pressure=7.0, pressure_lost=True)):
        r = _run(prof)
        for t in (0.0, 1.0, 2.0, 3.0, 4.0):
            r.update(t, None, None, 100.0, False, **kw)
        assert r.index == 0 and r.pressure_skips > 0, kw
        r.update(5.0, None, None, 100.0, False, **kw)
        assert r.index == 1 and r.phases[1][3] == "duration", kw
    # No sensor in the options: the same.
    r = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0))
    for t in (0.0, 1.0, 2.0, 5.0):
        r.update(t, None, None, 100.0, False, pressure=7.0)
    assert r.index == 1 and r.phases[1][3] == "duration"


def test_other_exits_work_while_the_sensor_is_lost() -> None:
    prof = _ok(_profile(
        _phase(pump=50, duration=60, targets=[
            {"type": "pressure", "operator": "gte", "value": 5},
            {"type": "volumetric", "operator": "gte", "value": 4}]),
        _phase(pump=80, duration=60),
    ))
    r = _run(prof)
    for t in (0.0, 1.0):
        r.update(t, 0.0, 0.0, 100.0, False, pressure=2.0, pressure_lost=True)
    for k in range(3):  # two fresh frames above the weight target
        r.update(2.0 + k * 0.2, 5.0, 0.5, 100.0, True, pressure=None, pressure_lost=True)
    assert r.index == 1 and r.phases[1][3] == "volumetric"


def test_pressure_target_transition_interpolates() -> None:
    prof = _ok(_profile(
        _press(3, duration=2),
        _press(9, duration=30, transition={"type": "linear", "duration": 2}),
        _press(5, duration=30, transition={"type": "ease-in", "duration": 4}),
    ))
    r = _run(prof)
    seen: dict[float, float] = {}
    for t, p in _steps(0.0, 12.0, 4.0, dt=0.05):
        r.update(t, None, None, r.command, False, pressure=p)
        seen[round(t, 2)] = r._ptarget_now  # noqa: SLF001
    assert seen[1.0] == 3.0 and seen[2.0] == 3.0  # the first phase: its target at once
    assert seen[3.0] == pytest.approx(6.0)  # linear 3 -> 9 over 2 s, 1 s in
    assert seen[3.5] == pytest.approx(7.5)
    assert seen[4.5] == 9.0 or seen[4.5] == pytest.approx(9.0)
    # The third phase starts at 34 s only; check the first two and then ease-in
    # with a shorter first phases.
    prof = _ok(_profile(
        _press(9, duration=3),
        _press(5, duration=30, transition={"type": "ease-in", "duration": 4}),
    ))
    r = _run(prof)
    seen = {}
    for t, p in _steps(0.0, 9.0, 5.0, dt=0.05):
        r.update(t, None, None, r.command, False, pressure=p)
        seen[round(t, 2)] = r._ptarget_now  # noqa: SLF001
    # ease-in x^2: 9 -> 5, at x = 0.5 (2 s into the transition): 9 - 4 * 0.25 = 8.
    assert seen[5.0] == pytest.approx(8.0, abs=0.05)
    assert seen[8.0] == 5.0


def test_pressure_phase_after_a_power_phase_starts_bumpless() -> None:
    prof = _ok(_profile(_phase(pump=80, duration=2), _press(6, duration=30)))
    r = _run(prof)
    r.update(0.0, None, None, 100.0, False, pressure=0.0)
    r.update(1.0, None, None, 100.0, False, pressure=4.0)
    assert r.command == 80.0
    r.update(2.0, None, None, 80.0, False, pressure=4.0)
    # A pressure is measured: the loop starts from the power before.
    assert r.pressure_phases[0]["source"] == "previous"
    assert r.pressure_phases[0]["start_power"] == 80.0
    # Without a measured pressure: a share of the target's part of the maximum.
    r = _run(prof)
    r.update(0.0, None, None, 100.0, False, pressure=None)
    r.update(2.0, None, None, 80.0, False, pressure=None)
    entry = r.pressure_phases[0]
    assert entry["source"] == "seed"
    assert entry["start_power"] == pytest.approx(pf.PRESSURE_SEED_SHARE * 100 * 6 / 9, abs=0.05)


def test_the_first_pressure_phase_starts_from_the_seed_not_from_full_power() -> None:
    r = _run(_ok(_profile(_press(9, duration=30))))
    new = r.update(0.0, None, None, 100.0, False, pressure=None)
    assert new is not None and new < 100.0
    assert new == pytest.approx(pf.PRESSURE_SEED_SHARE * 100, abs=1.0)


# --- caps ---


def _loop_runs(prof, series, **kw):
    r = _run(prof, **kw)
    cmds = _drive(r, series)
    return r, cmds


def test_cap_takes_the_power_back_then_gives_it_up_again() -> None:
    prof = _ok(_profile(_phase(pump={"target": "power", "power": 100, "pressure": 9}, duration=60)))
    series = _steps(0.0, 1.0, 5.0) + _steps(1.05, 3.0, 10.0) + _steps(3.05, 12.0, 5.0)
    r = _run(prof)
    power: dict[float, float] = {}
    for t, p in series:
        r.update(t, None, None, r.command, False, pressure=p)
        power[round(t, 2)] = r.command
    assert power[0.5] == 100.0, "below the cap: the phase's power"
    assert power[3.0] < 60.0, "above the cap: taken back"
    assert power[12.0] == 100.0, "below it again: the phase's value again"
    # Monotone back up, never beyond the phase's value.
    ups = [power[round(t, 2)] for t, _ in _steps(3.05, 12.0, 5.0)]
    assert all(b >= a for a, b in zip(ups, ups[1:], strict=False)) and max(ups) <= 100.0


def test_cap_does_not_act_without_a_sensor_or_after_it_is_lost() -> None:
    prof = _ok(_profile(_phase(pump={"target": "power", "power": 100, "pressure": 9}, duration=60)))
    over = _steps(0.0, 5.0, 12.0)
    # No sensor in the options: the cap is not applied (a profile with only a cap just runs).
    r = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0))
    for t, p in over:
        r.update(t, None, None, r.command, False, pressure=p)
    assert r.command == 100.0
    # Lost: the cap goes with the sensor (the phase's power is back).
    r = _run(prof)
    for t, p in _steps(0.0, 3.0, 12.0):
        r.update(t, None, None, r.command, False, pressure=p)
    assert r.command < 80.0
    for t, _ in _steps(3.05, 5.0, 12.0):
        r.update(t, None, None, r.command, False, pressure=None, pressure_lost=True)
    assert r.command == 100.0
    # Not knowing (None, not lost): the last ceiling is kept, not dropped.
    r = _run(prof)
    for t, p in _steps(0.0, 3.0, 12.0):
        r.update(t, None, None, r.command, False, pressure=p)
    held = r.command
    for t, _ in _steps(3.05, 4.0, 12.0):
        r.update(t, None, None, r.command, False, pressure=None)
    assert r.command == held


def test_flow_phase_cap_does_not_wind_up_the_flow_controller() -> None:
    """A flow phase with a pressure cap: the controller keeps its own output
    (wish) and its own wait; the command is the wish limited by the cap."""
    prof = _ok(_profile(
        _phase(pump=100, duration=1),
        _phase(pump={"target": "flow", "flow": 4.0, "pressure": 9}, duration=60),
    ))
    r = _run(prof)
    # Frames from the start: the cup fills at 1 g/s (below the 4 g/s target).
    t = 0.0
    weights = lambda x: min(40.0, 1.0 * x)  # noqa: E731
    while t < 6.0:
        r.update(t, weights(t), 1.0, r.command, True, pressure=5.0)
        t = round(t + 0.1, 3)
    assert r.index == 1
    base = r.command
    wish_before = r._wish  # noqa: SLF001
    assert wish_before is not None and base == pytest.approx(wish_before, abs=1.0)
    # Pressure over the cap: the command goes under the wish, the wish keeps its own course.
    while t < 14.0:
        r.update(t, weights(t), 1.0, r.command, True, pressure=11.0)
        t = round(t + 0.1, 3)
    assert r.command < r._wish  # noqa: SLF001
    # Back under the cap, the flow on target (the controller rests): the
    # command follows the wish again.
    while t < 24.0:
        r.update(t, weights(t), 4.0, r.command, True, pressure=4.0)
        t = round(t + 0.1, 3)
    assert r.command == pytest.approx(r._wish, abs=1.0)  # noqa: SLF001


def test_flow_limit_of_a_pressure_phase_acts_only_after_the_first_drop() -> None:
    prof = _ok(_profile(_press(9, flow=1.0, duration=60)))
    r = _run(prof)
    # Before the first drops: the cup shows 0.5 g, the scale flow is high (a
    # shaken cup): the limit must not act.
    for t, _ in _steps(0.0, 6.0, 9.0, dt=0.1):
        r.update(t, 0.5, 3.0, r.command, True, pressure=9.0)
    assert r.drop_t is None and r._flim is None  # noqa: SLF001
    c0 = r.command
    assert c0 is not None
    # From the first drops (1.5 g held 1 s) on, the pressure and the flow follow
    # the power (a simple static puck: 9 bar and 3 g/s at the power it had).
    seen = []
    for t, _ in _steps(6.1, 40.0, 9.0, dt=0.1):
        k = r.command / c0
        r.update(t, 2.0, 3.0 * k, r.command, True, pressure=9.0 * k ** 0.7)
        seen.append((round(t, 1), r.command, r._flim))  # noqa: SLF001
    assert r.drop_t is not None
    first = next(s for s in seen if s[2] is not None)
    assert first[0] >= r.drop_t + 0.99, "not before the first drops"
    # The power comes down to where the flow is at the limit (1 of 3 g/s) and stays there.
    end = [c for _, c, _ in seen[-100:]]
    assert 0.25 * c0 <= min(end) and max(end) <= 0.45 * c0, (c0, min(end), max(end))
    assert max(end) - min(end) <= 0.1 * c0
    # Slow like the flow controller: the ceiling changes at most once per FLOW_WAIT
    # and by at most FLOW_STEP_MAX points.
    changes, times = [None], [0.0]
    for t, _, c in seen:
        if c != changes[-1]:
            changes.append(c)
            times.append(t)
    gaps = [b - a for a, b in zip(times[1:], times[2:], strict=False)]
    assert gaps and all(g >= pf.FLOW_WAIT - 0.11 for g in gaps), gaps
    steps = [abs(b - a) for a, b in zip(changes, changes[1:], strict=False) if a is not None and b is not None]
    assert steps and all(s <= pf.FLOW_STEP_MAX + 1e-6 for s in steps), steps


def test_flow_limit_is_released_when_the_flow_is_below_it() -> None:
    prof = _ok(_profile(_press(9, flow=2.0, duration=60)))
    res = pressure_sim.simulate(prof, 9.0, 0.2, 1, seconds=30.0)  # fine puck: 1 g/s at 9 bar
    pressures = [p for t, p, *_ in res["rows"] if t >= 20.0]
    # The limit (2 g/s) is above what the puck lets through at 9 bar: it never binds.
    assert min(pressures) > 8.4 and max(pressures) < 9.5


def test_pressure_phase_freezes_its_power_when_the_sensor_is_lost() -> None:
    prof = _ok(_profile(_press(9, duration=60)))
    r = _run(prof)
    for t, p in _steps(0.0, 3.0, 9.0):  # on target: the power rests at its start value
        r.update(t, None, None, r.command, False, pressure=p)
    held = r.command
    assert held is not None and 0.0 < held < 100.0
    for t, _ in _steps(3.05, 20.0, 4.0):
        assert r.update(t, None, None, r.command, False, pressure=None, pressure_lost=True) is None
    assert r.command == held and r.pressure_lost
    # Even a reading that comes back is not used: lost is final for the run.
    for t, _ in _steps(20.05, 25.0, 4.0):
        r.update(t, None, None, r.command, False, pressure=1.0, pressure_lost=False)
    assert r.command == held
    # Duration and weight exits go on, the next phase is entered normally.
    prof2 = _ok(_profile(_press(9, duration=2), _phase(pump=70, duration=60)))
    r = _run(prof2)
    for t, p in _steps(0.0, 1.0, 4.0):
        r.update(t, None, None, r.command, False, pressure=p)
    for t, _ in _steps(1.05, 3.0, 4.0):
        r.update(t, None, None, r.command, False, pressure=None, pressure_lost=True)
    assert r.index == 1 and r.command == 70.0


def test_pressure_phase_without_a_reading_holds_its_start_power() -> None:
    r = _run(_ok(_profile(_press(9, duration=60))))
    first = r.update(0.0, None, None, 100.0, False, pressure=None)
    for t, _ in _steps(0.1, 5.0, 0.0):
        assert r.update(t, None, None, r.command, False, pressure=None) is None
    assert r.command == first
    # No sensor in the options: the same (the profile is not started then).
    r = pf.ProfileRun(_ok(_profile(_press(9, duration=60))), pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0))
    first = r.update(0.0, None, None, 100.0, False, pressure=7.0)
    for t, _ in _steps(0.1, 5.0, 0.0):
        r.update(t, None, None, r.command, False, pressure=7.0)
    assert r.command == first


def test_old_profiles_run_exactly_as_before_with_pressure_arguments() -> None:
    """Passing pressure to a profile without any pressure feature changes nothing."""
    prof = pf.builtin("lever")
    a = pf.ProfileRun(prof, pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 2.0))
    b = pf.ProfileRun(prof, pump_min=10.0, grid=tm.PowerGrid(0.0, 100.0, 2.0),
                      pressure_enabled=True, max_pressure=9.0)
    out_a, out_b = [], []
    for i in range(400):
        t = round(i * 0.1, 3)
        w = min(60.0, max(0.0, (t - 3) * 1.6))
        out_a.append(a.update(t, w, 1.6, a.command, True))
        out_b.append(b.update(t, w, 1.6, b.command, True, pressure=5.0 + (i % 7) * 0.1))
    assert out_a == out_b and a.trace == b.trace and a.phases == b.phases


# ------------------------------------------- 1.3.1: start at the wanted power


def _start_commands(prof, rate, seconds, max_pressure=9.0):
    r = pf.ProfileRun(
        prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0), pressure_enabled=True,
        max_pressure=max_pressure,
    )
    out = []
    t = 0.0
    while t <= seconds + 1e-9:
        p = rate * t
        new = r.update(t, None, None, r.command, False, pressure=p)
        out.append((t, p, r.command if new is None else new))
        t = round(t + 0.05, 3)
    return out


@pytest.mark.parametrize("max_pressure", [9.0, 12.0])
@pytest.mark.parametrize("cap", [3.0, 6.0])
def test_power_phase_with_a_cap_starts_at_the_phase_power(cap, max_pressure) -> None:
    """The symptom of 2026-12-13: a power phase of 100 % with a cap did not start
    at 100 % (a soft start from ~16 %). Now it commands the phase power from the
    first tick until the pressure, seen ahead, nears the cap; then it limits."""
    prof = _ok(_profile(_phase(pump={"target": "power", "power": 100, "pressure": cap}, duration=60)))
    rows = _start_commands(prof, rate=cap / 3.0, seconds=4.0, max_pressure=max_pressure)
    assert rows[0][2] >= 95.0, rows[0]
    far = (1.0 - pm.PRESSURE_HANDOVER_BAND) * cap - pm.CAP_LEAD * cap / 3.0 - 0.3
    assert all(c >= 95.0 for _, p, c in rows if p < far), [r for r in rows if r[1] < far and r[2] < 95.0]
    assert rows[-1][2] < 80.0, "above the cap the loop took the power back"


@pytest.mark.parametrize("max_pressure", [9.0, 12.0])
def test_pressure_phase_starts_at_full_power(max_pressure) -> None:
    prof = _ok(_profile(_press(9, duration=60)))
    rows = _start_commands(prof, rate=3.0, seconds=3.0, max_pressure=max_pressure)
    assert rows[0][2] >= 95.0, rows[0]
    far = (1.0 - pm.PRESSURE_HANDOVER_BAND) * 9.0 - pm.PRESSURE_HANDOVER_LEAD * 3.0 - 0.3
    assert all(c >= 95.0 for _, p, c in rows if p < far), [r for r in rows if r[1] < far and r[2] < 95.0]
    assert rows[-1][2] < 95.0, "near the target the loop took over"


def test_cap_without_a_sensor_is_bit_identical_to_no_cap() -> None:
    """Tier 1 (no pressure sensor): a cap does nothing, the run is the run of
    the same profile without it."""
    capped = _ok(_profile(_phase(pump={"target": "power", "power": 100, "pressure": 3}, duration=60)))
    plain = _ok(_profile(_phase(pump={"target": "power", "power": 100}, duration=60)))

    def run(prof):
        r = pf.ProfileRun(prof, pump_min=0.0, grid=tm.PowerGrid(0.0, 100.0, 1.0))
        return [r.update(t, None, None, r.command, False, pressure=min(12.0, 4.0 * t)) for t, _ in _steps(0.0, 4.0, 0.0)], r.command

    assert run(capped) == run(plain)


# ------------------------------------------------------- simulation guard


def test_simulation_acceptance_holds() -> None:
    """The loop, on a spread of machines: no sustained oscillation up to a
    dead time of 0.3 s. Overshoot at 9 bar: 1.2.x (soft start) at most 0.5 bar;
    1.3.1 (full power until the hand-over band) at most 1.1 bar (measured 0.98,
    cap 0.74). The earlier table: ``tests/sim/pressure_stage2.md``."""
    for puck in pressure_sim.PUCKS:
        for dead in pressure_sim.DEAD_TIMES:
            r = pressure_sim.one_step(("target", puck, dead, 9.0, 1))
            assert not r["osc"], (puck, dead, r)
            assert r["over"] <= 1.1, (puck, dead, r)
            assert r["settle"] is not None and r["settle"] < 10.0, (puck, dead, r)
            c = pressure_sim.one_step(("cap", puck, dead, 0.0, 1))
            assert not c["osc"] and c["over"] <= 0.9, (puck, dead, c)
            f = pressure_sim.one_step(("flow_limit", puck, dead, 0.0, 1))
            assert f["flow_swing"] is not None and f["flow_swing"] < 0.5, (puck, dead, f)


# ------------------------------------------------- review round 1 (backend)


def _stored(*profiles: dict, active: str = "standard") -> dict:
    return {"active": active, "user": list(profiles)}


def test_stored_profiles_with_a_gaggimate_cap_or_flow_limit_load_unchanged() -> None:
    """F1: GaggiMate writes ``pressure: 0`` (no limit) on a flow phase and
    ``flow: 0`` on a pressure phase; a 1.1.3 store may hold a cap out of range
    too. None is dropped for it, with or without a sensor."""
    stored = [
        _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 0}), label="Cap zero"),
        _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": -1}), label="Cap minus"),
        _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 17}), label="Cap high"),
        _profile(_phase(pump={"target": "power", "power": 50, "pressure": 0}), label="Power zero"),
        _profile(_press(9, flow=0), label="No flow limit"),
    ]
    library = pf.ProfileLibrary()
    assert library.load(_stored(*stored)) == 0  # no ``skipped``
    assert [p.label for p in library.user] == [p["label"] for p in stored]
    caps = {p.label: p.phases[0].pressure_cap for p in library.user}
    assert caps == {
        "Cap zero": None, "Cap minus": None, "Cap high": None, "Power zero": None,
        "No flow limit": None,
    }
    assert library.get("No flow limit").phases[0].flow_limit is None
    assert library.get("No flow limit").phases[0].pressure == 9.0


def test_import_and_editor_cap_zero_means_no_cap_and_high_is_refused() -> None:
    """F1: ``strict_min`` (import, editor): 0 or less = no cap/no limit, a
    cap above the range is refused with the range in the message; without a
    sensor a cap of any value is ignored as before 1.2."""
    for value in (0, -1):
        for pressure in (True, False):
            p = _ok(
                _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": value})),
                strict_min=True,
            ) if pressure else pf.parse_profile(
                _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": value})),
                strict_min=True,
            )
            assert p.phases[0].pressure_cap is None
    high = _profile(_phase(pump={"target": "flow", "flow": 2, "pressure": 17}))
    err = _raises(high, "must be 0.1-16 bar (0 = no limit)", strict_min=True)
    assert err.code == pf.CODE_RANGE and err.path == "phases[0].pump.pressure"
    _, errors = pf.validate_profile(high, pressure=True)
    assert [(e.path, e.code) for e in errors] == [("phases[0].pump.pressure", pf.CODE_RANGE)]
    # Without a sensor: as in 1.1.3 (the key was ignored), even imported.
    assert pf.parse_profile(high, strict_min=True).phases[0].pressure_cap is None
    # A pressure phase with ``flow: 0`` is no flow limit; an editor draft too.
    _, errors = pf.validate_profile(_profile(_press(9, flow=0)), pressure=True)
    assert errors == []


def test_stored_profiles_named_like_the_new_builtins_are_kept_renamed() -> None:
    """F2: 1.1.3 profiles named like the 1.2 built-ins (labels en/de, the id)
    are kept as "<name> (imported)", stored once, not skipped."""
    base = _profile(_phase(pump=60))
    names = ("Classic 9 bar", "Klassisch 9 bar", "Lever 9→6 bar", "Hebel 9→6 bar", "classic_9_bar")
    stored = [{**base, "label": n} for n in names]
    stored.append({**base, "label": "Mine", "x_id": "lever_9_6_bar"})
    library = pf.ProfileLibrary()
    assert library.load(_stored(*stored, active="Classic 9 bar")) == 0
    assert library.labels_renamed
    assert [p.label for p in library.user] == [f"{n} (imported)" for n in names] + ["Mine"]
    assert library.active.label == "Classic 9 bar (imported)"
    assert library.get("Mine") is not None and library.get("Mine").id != "lever_9_6_bar"
    # The built-ins themselves are untouched; saved and loaded again: stable.
    assert pf.builtin(pf.PROFILE_CLASSIC_9) is not None
    again = pf.ProfileLibrary()
    assert again.load(library.to_store()) == 0 and not again.labels_renamed
    assert [p.label for p in again.user] == [p.label for p in library.user]
    # A store without a clash is not marked.
    clean = pf.ProfileLibrary()
    clean.load(_stored({**base, "label": "Plain"}))
    assert not clean.labels_renamed


def test_simulation_dry_puck_and_cap_variants_review_f4_f5() -> None:
    """F4/F5: the cap on a dry puck (15 mL until it holds back), a stiff line, a
    stronger pump and slower sensors (full tables: ``tests/sim/pressure_stage2.md``).
    1.2.x (soft start, fill guard): pre-infusion peak at most 4.5 bar, cap
    overshoot at most 0.5 bar. 1.3.1 starts at the wanted power, so a dry puck that
    suddenly holds back runs on past the 3 bar cap by the rise rate times the
    command's dead time and the pump's lag: the bounds are the measured worst case
    (pre-infusion 9.58, peak 11.01, cap variants 2.76) plus a margin, to catch a
    regression; they are not a quality goal."""
    for puck in pressure_sim.PUCKS:
        r = pressure_sim.one_step(("classic_fill15", puck, 0.3, 0.0, 1))
        assert r["pre_peak"] <= 10.0 and r["peak"] <= 11.5, (puck, r)
        for name in ("c0.08", "q11", "hz4", "hz1"):
            c = pressure_sim.one_step((f"cap_power_{name}", puck, 0.3, 0.0, 1))
            assert c["over"] <= 3.0, (name, puck, c)
    # The nominal machine: the pressure step (1.2.x: 0.5 bar).
    for puck in pressure_sim.PUCKS:
        r = pressure_sim.one_step(("target", puck, 0.3, 9.0, 1))
        assert not r["osc"] and r["over"] <= 1.1, (puck, r)


def test_rise_estimator_slow_sensor_and_repeated_values() -> None:
    """F5: the rise of a 1 Hz sensor is found (a window of 2.5 sensor
    intervals), and the same value fed again by a clock tick is no new sample."""
    from custom_components.coffee_assistant.pressure_model import RiseEstimator

    est = RiseEstimator()
    out = 0.0
    for sec in range(5):
        for tick in range(4):  # the value comes again at 0.25 s ticks
            out = est.update(sec + tick * 0.25, 2.0 * sec)
    assert out == pytest.approx(2.0, abs=0.01)
    est = RiseEstimator()
    for i in range(40):  # 16 Hz, falling: never below 0
        out = est.update(i / 16.0, 9.0 - i * 0.05)
    assert out == 0.0
