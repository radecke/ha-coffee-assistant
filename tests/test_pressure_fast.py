"""Pressure controller in Home Assistant, faster (1.2.0a3, decision 0072).

Every sensor value is filtered (none is dropped), the loop steps at a fixed
interval, acts on the pressure a little ahead (dead time), a value that is too
old no longer steers, and the machine's power-to-pressure map is learned from
steady pressures and seeds the next pressure phase. The before/after tables are
``tests/sim/pressure_sim.py`` (``run`` / ``dry``).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "sim"))

import pressure_sim  # noqa: E402
from throttle_sim import pf, sm, tm  # noqa: E402,F401

from custom_components.coffee_assistant import pressure_model as pm  # noqa: E402


def test_every_sensor_value_is_filtered_none_is_dropped() -> None:
    """A 16 Hz sensor: the low pass takes each value at its own time (the old
    loop took only one per PRESSURE_DT)."""
    loop = pm.PressureLoop()
    expected = None
    t = 0.0
    for i in range(40):
        value = 5.0 + (3.0 if i >= 10 else 0.0)
        loop.observe(t, value)
        if expected is None:
            expected = value
        else:
            expected += (value - expected) * (1.0 - math.exp(-0.0625 / pm.PRESSURE_FILTER))
        t += 0.0625
    assert loop.filtered == expected
    # The same value again (a clock tick, a scale frame) is no new sample.
    before = loop.filtered
    loop.observe(t - 0.0625, 99.0)
    assert loop.filtered == before


def test_the_loop_steps_at_the_fixed_interval() -> None:
    loop = pm.PressureLoop()
    loop.start(30.0, 0.0)
    for i in range(20):
        loop.observe(i * 0.05, 4.0)
    first = loop.update(0.0, 9.0, hi=100.0)
    # 0.05 s later: too soon, the power is the last one.
    assert loop.update(0.05, 9.0, hi=100.0) == first
    assert loop.update(0.099, 9.0, hi=100.0) == first
    assert loop.update(0.2, 9.0, hi=100.0) != first or loop.u == math.log(first)


def test_a_rising_pressure_is_seen_ahead_of_the_filter() -> None:
    """The loop acts on the pressure ``lead`` s ahead at its rise: on a fast
    rise it brakes sooner than without."""
    def power_after(lead: float) -> float:
        loop = pm.PressureLoop()
        loop.start(60.0, 0.0)
        t = 0.0
        out = 60.0
        for i in range(30):
            loop.observe(t, 1.0 + i * 0.28)  # 4.5 bar/s up to ~9.4
            out = loop.update(t, 9.0, hi=100.0, lead=lead)
            t += 0.0625
        return out

    assert power_after(pm.PRESSURE_LEAD) < power_after(0.0)


def test_a_stale_value_holds_the_power_until_a_fresh_one_comes() -> None:
    profile = pf.parse_profile(
        {"label": "P", "type": "pro", "phases": [
            {"name": "p", "duration": 60, "pump": {"target": "pressure", "pressure": 9.0}}]},
        pressure=True,
    )
    run = pf.ProfileRun(profile, pressure_enabled=True)
    t = 0.0
    last = None
    for i in range(30):  # 10 Hz values, each fresh
        out = run.update(t, None, None, 100.0, False, pressure=2.0 + i * 0.1, pressure_age=0.0)
        last = out if out is not None else last
        t += 0.1
    assert not run.pressure_stale
    power = run.command
    # No new value: the same reading with a growing age. Within the limit it
    # still steers; past it (0.5 s at 10 Hz) the power is held, however far off.
    for age in (0.1, 0.3):
        run.update(t, None, None, 100.0, False, pressure=2.0, pressure_age=age)
        assert not run.pressure_stale
        t += 0.1
    held = run.command
    for age in (0.6, 0.8, 1.2, 1.9):
        run.update(t, None, None, 100.0, False, pressure=2.0, pressure_age=age)
        assert run.pressure_stale and not run.pressure_usable
        assert run.command == held
        t += 0.1
    assert power is not None
    # A slow sensor (1 Hz) is not stale between its values.
    slow = pf.ProfileRun(profile, pressure_enabled=True)
    t = 0.0
    for i in range(8):
        for tick in range(4):
            slow.update(t, None, None, 100.0, False, pressure=3.0 + i, pressure_age=tick * 0.25)
            t += 0.25
    assert not slow.pressure_stale


def test_a_run_without_an_age_behaves_as_before() -> None:
    """Callers that give no age (every one before 1.2.0a3) treat each call as a
    new value; nothing is stale."""
    profile = pf.parse_profile(
        {"label": "P", "type": "pro", "phases": [
            {"name": "p", "duration": 60, "pump": {"target": "pressure", "pressure": 9.0}}]},
        pressure=True,
    )
    run = pf.ProfileRun(profile, pressure_enabled=True)
    for i in range(10):
        run.update(i * 0.2, None, None, 100.0, False, pressure=3.0)
    assert not run.pressure_stale and run.pressure_usable


def test_the_pressure_map_is_stored_additively_and_old_stores_load() -> None:
    model = tm.ThrottleModel()
    assert model.pressure_pair is None and model.pressure_seed(9.0) is None
    assert "pressure_pair" not in model.to_dict()
    model.learn_pressure_pair(40.0, 9.0)
    data = model.to_dict()
    assert data["pressure_pair"] == [40.0, 9.0] and data["pressure_exp"] == tm.PRESSURE_EXP_START
    again = tm.ThrottleModel.from_dict(data)
    assert again.pressure_pair == (40.0, 9.0)
    assert tm.ThrottleModel.from_dict({"gamma": 1.0, "p": 0.5, "count": 3}).pressure_pair is None
    # A pressure below the pair's minimum teaches nothing; a target far away
    # is no base.
    model.learn_pressure_pair(10.0, 1.0)
    assert model.pressure_pair == (40.0, 9.0)
    assert model.pressure_seed(9.0) == 40.0 * tm.PRESSURE_SEED_FACTOR
    assert model.pressure_seed(1.0) is None  # 9x away
    low = model.pressure_seed(4.5)
    assert low is not None and low < model.pressure_seed(9.0)
    # Two steady pressures of one shot teach the exponent.
    exp = tm.ThrottleModel()
    exp.learn_pressure_pair(10.0, 3.0)
    exp.learn_pressure_pair(40.0, 9.0, same_shot=True)  # ln 4 / ln 3 = 1.26
    assert 1.2 < exp.pressure_exp < tm.PRESSURE_EXP_START
    # Junk is ignored.
    junk = tm.ThrottleModel.from_dict(
        {"gamma": 1.0, "p": 0.5, "count": 3, "pressure_pair": ["x", 1], "pressure_exp": "no"}
    )
    assert junk.pressure_pair is None and junk.pressure_exp == tm.PRESSURE_EXP_START


def test_a_low_pressure_high_power_pair_does_not_seed_a_much_higher_target_at_full_power() -> None:
    """Review S6: a coarse puck's plateau (3 bar at 70 %) extrapolated a later
    9 bar target to 0.6 x 70 x 3^1.6 -> 100 % (the 20 % share before). A target
    above PRESSURE_PAIR_UP x the pair's pressure has no learned seed; a seed for
    a higher target never exceeds the pair's power; lower targets are unchanged."""
    model = tm.ThrottleModel()
    model.learn_pressure_pair(70.0, 3.0)
    assert model.pressure_seed(9.0) is None
    assert model.pressure_seed(6.0) is None
    near = model.pressure_seed(4.5)
    assert near is not None and near <= 70.0
    assert model.pressure_seed(3.0) == 70.0 * tm.PRESSURE_SEED_FACTOR
    low = model.pressure_seed(1.5)
    assert low is not None and low < model.pressure_seed(3.0)
    # A steep exponent cannot push the seed above the pair's power either.
    steep = tm.ThrottleModel()
    steep.learn_pressure_pair(70.0, 6.0)
    steep.pressure_exp = tm.PRESSURE_EXP_MAX
    assert steep.pressure_seed(9.0) <= 70.0


def test_a_steady_pressure_is_learned_and_seeds_the_next_shot() -> None:
    profile = pressure_sim._profile({"pump": {"target": "pressure", "pressure": 9.0}})  # noqa: SLF001
    model = tm.ThrottleModel()
    first = pressure_sim.simulate(
        profile, pressure_sim.PUCKS["medium"], 0.2, 1, seconds=25.0, fill=5.0, model=model
    )
    assert first["pressure_phases"][0]["source"] == "seed"
    assert model.pressure_pair is not None and 8.0 < model.pressure_pair[1] < 9.5
    second = pressure_sim.simulate(
        profile, pressure_sim.PUCKS["medium"], 0.2, 2, seconds=25.0, fill=5.0, model=model
    )
    entry = second["pressure_phases"][0]
    assert entry["source"] == "learned"
    # The seed lies below the steady power (PRESSURE_SEED_FACTOR) and above the
    # old seed (20 % of the target's share).
    assert 20.0 < entry["start_power"] < model.pressure_pair[0]


def test_the_dry_puck_rise_is_shorter_with_the_learned_map_at_the_same_overshoot() -> None:
    """Dry puck (15 mL until it holds back), 10 Hz and 5 Hz sensors: the second
    shot of a row (the map learned) reaches 9 bar sooner; the overshoot stays
    within that of a first shot (tables: ``pressure_sim.py dry``)."""
    for rate in ("hz10", "hz5"):
        rise_first, rise_learned, over_first, over_learned = [], [], [], []
        for puck in pressure_sim.PUCKS:
            for dead in (0.1, 0.3):
                first = pressure_sim.one_step((f"dry_{rate}_fill15", puck, dead, 0.0, 1))
                learned = pressure_sim.one_step((f"drylearned_{rate}_fill15", puck, dead, 0.0, 1))
                assert first["rise"] is not None and learned["rise"] is not None
                rise_first.append(first["rise"])
                rise_learned.append(learned["rise"])
                over_first.append(first["over"])
                over_learned.append(learned["over"])
        assert sum(rise_learned) < 0.9 * sum(rise_first), (rate, rise_first, rise_learned)
        assert max(over_learned) <= max(over_first) + 0.1, (rate, over_first, over_learned)
