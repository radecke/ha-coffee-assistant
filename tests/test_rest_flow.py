"""Pump model with a rest flow at the pump minimum (1.1.3b7, decision 0068).

The number *Flow at pump minimum* (q_F, g/s) is the measured flow at the pump
minimum F. With *Flow at 100 %* (Q100) it gives the model's minimum
F_m = (F - 100 q_F / Q100) / (1 - q_F / Q100), limited to 0 ... F. The pump
model, the flow phases and the Target time throttle rest on F_m; the
profile mapping stays on F. Without q_F (or without Q100) F_m = F: nothing
changes. Pure tests, then the Home Assistant level (store, refit, number).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf, tm  # noqa: E402

PUMPS = [
    # (F, Q100, q_F measured, entity step)
    (10.0, 5.4, 0.81, 1.0),  # a pump with a flow at its minimum
    (25.0, 6.0, 1.2, 2.0),
    (40.0, 5.0, 2.0, 1.0),  # flow exactly linear from 0
]


def _fm(f: float, q100: float, qf: float) -> float:
    r = qf / q100
    return min(f, max(0.0, (f - 100.0 * r) / (1.0 - r)))


# ----------------------------------------------------------- the formula


@pytest.mark.parametrize(("f", "q100", "qf", "step"), PUMPS)
def test_model_minimum_formula(f, q100, qf, step) -> None:
    assert tm.model_minimum(f, q100, qf) == pytest.approx(_fm(f, q100, qf))
    # The model's flow at F is the measured share (gamma 1).
    fm = tm.model_minimum(f, q100, qf)
    assert (f - fm) / (100.0 - fm) == pytest.approx(qf / q100) or fm == 0.0


def test_model_minimum_by_hand() -> None:
    # F 40, q_F / Q100 = 0.1: (40 - 10) / 0.9 = 33.33
    assert tm.model_minimum(40.0, 5.0, 0.5) == pytest.approx(30.0 / 0.9)
    # Flow linear from 0 power: F_m = 0.
    assert tm.model_minimum(40.0, 5.0, 2.0) == pytest.approx(0.0, abs=1e-9)
    # More rest flow than a model from 0 (share above F / 100): limited to 0.
    assert tm.model_minimum(10.0, 5.4, 2.0) == 0.0


@pytest.mark.parametrize(
    ("f", "q100", "qf"),
    [
        (10.0, 5.4, None),
        (10.0, 5.4, 0.0),
        (10.0, 5.4, -1.0),
        (10.0, None, 0.8),
        (10.0, 0.0, 0.8),
        (10.0, 5.4, 5.4),  # share 1: not a measurement
        (10.0, 5.4, 9.0),
        (0.0, 5.4, 0.8),  # F = 0: always 0
        (0.0, None, None),
    ],
)
def test_model_minimum_without_a_usable_measurement_is_the_pump_minimum(f, q100, qf) -> None:
    assert tm.model_minimum(f, q100, qf) == f


# ------------------------------------------------- bit-identical without q_F


def _old_model_power(model, power, ratio, pump_min, raise_step):
    """model_power of 1.1.3b6, written out."""
    f = min(100.0, max(0.0, pump_min))
    base = 0.0 if f >= 100.0 else min(100.0, max(0.0, (power - f) / (100.0 - f) * 100.0))
    if f >= 100.0:
        base = 100.0
    if base <= 1e-6:
        p = raise_step if ratio > 1.0 else 0.0
    else:
        p = max(0.0, base) * max(ratio, 0.0) ** (1.0 / model.gamma)
    p = min(100.0, max(0.0, p))
    return f + p / 100.0 * (100.0 - f)


@pytest.mark.parametrize("f", [0.0, 10.0, 40.0])
@pytest.mark.parametrize("gamma", [0.7, 1.0, 1.8])
def test_model_power_with_f_m_equal_f_is_the_old_model(f, gamma) -> None:
    model = tm.ThrottleModel()
    model.gamma = gamma
    for power in (f, f + 1.0, 55.0, 100.0):
        for ratio in (0.0, 0.3, 0.9, 1.0, 1.7):
            fm = tm.model_minimum(f, None, None)
            assert fm == f
            assert tm.model_power(model, power, ratio, fm, 15.0) == _old_model_power(
                model, power, ratio, f, 15.0
            )


# --------------------------------------------- the flow phase with a rest flow


def _profile(*phases) -> pf.Profile:
    return pf.parse_profile({"label": "T", "type": "pro", "phases": list(phases)})


def _flow(target: float, duration: float = 15.0) -> dict:
    return {"name": "Flow", "duration": duration, "pump": {"target": "flow", "flow": target}}


def _power(power: float, duration: float, name: str = "P") -> dict:
    return {"name": name, "duration": duration, "pump": power}


def _start_after_pause(f, q100, model_min, target, step):
    grid = tm.PowerGrid(0.0, 100.0, step)
    model = tm.ThrottleModel()
    prof = _profile(_power(100, 1), _power(0, 4, "Pause"), _flow(target))
    r = pf.ProfileRun(
        prof, pump_min=f, grid=grid, model=model, full_flow=q100, model_min=model_min
    )
    r.update(0.0, 0.0, 0.0, 100.0)
    r.update(1.0, 0.0, 0.0, 100.0)
    r.update(1.5, 0.0, 0.0, 0.0)
    new = r.update(5.0, 0.0, 0.0, 0.0)
    assert r.index == 2
    return r, new, grid


def _expected_start(f, fm, q100, target, grid):
    """By hand: the share of Q100 on the model's axis (gamma 1), the floor of
    half in profile %, quantised on the entity's grid."""
    share = target / q100
    physical = fm + share * (100.0 - fm)
    floor = f + 0.5 * (100.0 - f)
    return grid.quantize(min(100.0, max(physical, floor)), f)


@pytest.mark.parametrize(("f", "q100", "qf", "step"), PUMPS)
def test_start_power_after_a_pause_uses_the_model_minimum(f, q100, qf, step) -> None:
    fm = tm.model_minimum(f, q100, qf)
    target = 0.8 * q100  # above the floor of half
    r, new, grid = _start_after_pause(f, q100, fm, target, step)
    assert new == _expected_start(f, fm, q100, target, grid)
    assert r.flow_phases[0]["source"] == pf.FLOW_START_FULL
    # With F_m = F the start was higher (the old model gave the flow 0 at F).
    r0, old, _ = _start_after_pause(f, q100, f, target, step)
    assert old == _expected_start(f, f, q100, target, grid)
    if fm < f:
        assert new <= old


def test_start_power_with_a_rest_flow_is_lower_than_without() -> None:
    """Anlage-like pump: F 10, Q100 5.4, q_F 0.81, a target of 3 g/s."""
    fm = tm.model_minimum(10.0, 5.4, 0.81)
    assert fm == 0.0
    _, with_rest, _ = _start_after_pause(10.0, 5.4, fm, 3.0, 1.0)
    _, without, _ = _start_after_pause(10.0, 5.4, 10.0, 3.0, 1.0)
    # 3 / 5.4 = 55.6 % of the flow at 100 % needs 55.6 % physical with the
    # rest flow; the old model asked for 10 + 0.556 x 90 = 60 %.
    assert with_rest == pytest.approx(56.0, abs=1.0)
    assert without == pytest.approx(60.0, abs=1.0)


def _steady(r, t_to, flow, power, dt=0.1):
    t = 0.0
    r.update(t, flow * t, flow, power)
    while t < t_to - 1e-9:
        t = round(t + dt, 6)
        r.update(t, flow * t, flow, power)
    return r.command


def test_start_power_from_the_measured_flow_uses_the_model_minimum() -> None:
    """100 % shows 5 g/s (a rest flow pump, F 40, F_m 0): 2 g/s is 40 %
    physical (the old model: 40 + 0.4 x 60 = 64 %)."""
    grid = tm.PowerGrid(0.0, 100.0, 1.0)
    model = tm.ThrottleModel()
    prof = _profile(_power(100, 6), _flow(2.0))
    r = pf.ProfileRun(prof, pump_min=40.0, grid=grid, model=model, full_flow=5.0, model_min=0.0)
    new = _steady(r, 6.0, 5.0, 100.0)
    assert r.index == 1
    assert new == 40.0
    r_old = pf.ProfileRun(prof, pump_min=40.0, grid=grid, model=model, full_flow=5.0)
    assert _steady(r_old, 6.0, 5.0, 100.0) == 64.0


def test_controller_correction_rests_on_the_model_minimum() -> None:
    """One correction by hand: 50 % physical, flow 1.8 g/s for a target of
    2 (gain), F 40: the model asks for power x ratio on its own axis (F_m 0:
    the physical power, F_m 40: the profile %) and the command is mapped back."""
    grid = tm.PowerGrid(0.0, 100.0, 1.0)
    model = tm.ThrottleModel()
    results = {}
    for fm in (0.0, 40.0):
        prof = _profile(_flow(2.0, 40.0))
        r = pf.ProfileRun(prof, pump_min=40.0, grid=grid, model=model, model_min=fm)
        r.drop_t = 0.0
        r.flow_start = 50.0
        r.index = 0
        r.phase_start = 0.0
        r.command = 50.0
        r.last_change_t = 0.0
        results[fm] = r._flow_control(prof.phases[0], 10.0, 20.0, 1.8, 50.0)
    ratio = 1.0 + pf.FLOW_GAIN * (2.0 / 1.8 - 1.0)
    assert results[0.0] == pytest.approx(50.0 * ratio)  # 53.9
    assert results[40.0] == pytest.approx(40.0 + 10.0 * ratio)  # 50.8
    assert results[0.0] > results[40.0]


def test_without_model_min_a_run_is_identical_to_f_m_equal_f() -> None:
    """The default (no q_F): the same powers as ``model_min == F``, frame by frame."""
    grid = tm.PowerGrid(0.0, 100.0, 1.0)
    prof = _profile(_power(100, 1), _power(0, 3, "Pause"), _flow(2.5, 20.0))
    runs = [
        pf.ProfileRun(prof, pump_min=15.0, grid=grid, model=tm.ThrottleModel(), full_flow=5.4),
        pf.ProfileRun(
            prof, pump_min=15.0, grid=grid, model=tm.ThrottleModel(), full_flow=5.4,
            model_min=15.0,
        ),
    ]
    traces = []
    for r in runs:
        out = []
        w = 0.0
        for k in range(300):
            t = k * 0.1
            w += 0.04 * (k > 60)
            out.append(r.update(t, round(w, 1), 0.4 * (k > 60), 50.0))
        traces.append(out)
    assert traces[0] == traces[1] and any(v is not None for v in traces[0])


# ------------------------------------------------------------- the throttle


def test_shot_throttle_command_rests_on_the_model_minimum() -> None:
    """One trigger step by hand with the model minimum F_m = 0 below the
    floor F = 40: halving the flow from 100 % asks for 50 %, above the floor;
    with F_m = F the same ratio asks for 70 %."""
    stop = tm.ShotThrottle  # noqa: F841 (class used below)
    from throttle_sim import sm

    stop_model = sm.StopModel.from_dict(
        {"tau": 0.5, "c": 0.63, "p": [[0.04, -0.1], [-0.1, 0.46]], "count": 8}
    )
    out = {}
    for fm in (0.0, 40.0):
        shot = tm.ShotThrottle(
            target_time=30.0, floor=40.0, pump_min=fm, rest_flow=fm < 40.0,
            model=tm.ThrottleModel(), stop_model=stop_model,
            grid=tm.PowerGrid(0.0, 100.0, 1.0), apply=True,
        )
        shot._power_now = 100.0
        shot.model.count = 99  # learned: no TRIGGER_MIN_SHARE cap
        out[fm] = shot._command(10.0, 4.0, 2.0, trigger=True, current=4.0)
    assert out[0.0] == 50.0
    assert out[40.0] == 70.0


def test_shot_throttle_at_the_floor_counts_as_limited_with_a_rest_flow() -> None:
    """F_m = 0 below the floor: a command pushed down to the floor needs it."""
    from throttle_sim import sm

    stop_model = sm.StopModel.from_dict(
        {"tau": 0.5, "c": 0.63, "p": [[0.04, -0.1], [-0.1, 0.46]], "count": 8}
    )
    shot = tm.ShotThrottle(
        target_time=30.0, floor=40.0, pump_min=0.0, rest_flow=True,
        model=tm.ThrottleModel(), stop_model=stop_model,
        grid=tm.PowerGrid(0.0, 100.0, 1.0), apply=True,
    )
    shot._power_now = 100.0
    shot.model.count = 99
    shot._command(10.0, 4.0, 1.0, trigger=True, current=4.0)  # asks for 25 %
    assert shot.command == 40.0 and shot.floor_hit and shot.unreachable


def test_the_stored_sample_keeps_the_pump_minimum_not_the_model_minimum() -> None:
    """K1: ``sample.pump_min`` is the *Pump minimum* F (a stored field keeps its
    meaning); the model minimum is calculated from the settings when fitting."""
    from throttle_sim import Shot, run

    found = None
    for seed in range(1, 40):
        res = run(
            Shot(
                seed=seed, floor=40.0, pump_min=40.0, model_min=0.0, rest_flow=True,
                dead_zone=0.0, gamma_true=1.0, first_drop=3.0, puck_p=1.8, q_max=8.0,
                target=36.0, target_time=22.0, learn=True,
            )
        )
        if res.sample is not None:
            found = res.sample
            break
    assert found is not None, "no learning sample in 39 shots"
    assert found["pump_min"] == 40.0


# ----------------------------------------------- store, refit and the number


pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_profiles_ha import _setup_profiles, tclock  # noqa: E402,F401

from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.stop_model import LearningJournal  # noqa: E402

REST = "number.microbalance_flow_at_pump_minimum"


async def test_the_rest_flow_number_is_stored_and_not_an_option(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    await _setup_profiles(hass, entry, pump_min=40.0)
    throttle = entry.runtime_data.autostop.throttle
    options_before = dict(entry.options)
    assert hass.states.get(REST).state == "0.0"
    assert throttle.rest_flow is None and throttle.model_min == 40.0
    await hass.services.async_call(
        "number", "set_value", {"entity_id": REST, "value": 0.81}, blocking=True
    )
    assert throttle.rest_flow == 0.81
    assert hass.states.get(REST).state == "0.81"
    await entry.runtime_data.autostop.async_flush()
    saved = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]
    assert saved["settings"]["rest_flow"] == 0.81
    json.dumps(saved)
    assert dict(entry.options) == options_before
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(REST).state == "0.81"
    assert entry.runtime_data.autostop.throttle.rest_flow == 0.81
    # 0 returns to "not measured".
    await hass.services.async_call(
        "number", "set_value", {"entity_id": REST, "value": 0}, blocking=True
    )
    assert entry.runtime_data.autostop.throttle.rest_flow is None


async def test_an_older_store_without_the_setting_loads_as_not_measured(
    hass: HomeAssistant, entry
) -> None:
    await _setup_profiles(hass, entry, pump_min=40.0)
    throttle = entry.runtime_data.autostop.throttle
    data = throttle.to_store()
    del data["settings"]["rest_flow"]
    throttle.rest_flow = 1.0
    throttle.load(data)
    assert throttle.rest_flow is None and throttle.model_min == 40.0


async def test_model_minimum_needs_the_flow_at_100(
    hass: HomeAssistant, entry
) -> None:
    await _setup_profiles(hass, entry, pump_min=40.0)
    throttle = entry.runtime_data.autostop.throttle
    throttle.set_rest_flow(2.0)
    assert throttle.model_min == 40.0  # no flow at 100 %: as before
    throttle.set_full_flow(5.0)
    assert throttle.model_min == pytest.approx(0.0, abs=1e-9)
    throttle.set_full_flow(0)
    assert throttle.model_min == 40.0


async def test_the_journal_refits_with_the_model_minimum(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    """Samples are physical %: a journal learned under the old model (F_m =
    F = 40) is read with F_m = 0 as soon as q_F is set, on load too."""
    await _setup_profiles(hass, entry, pump_min=40.0)
    stop = entry.runtime_data.autostop
    throttle = stop.throttle
    # A pump whose flow is linear in physical power: 100 -> 70 gives 0.7.
    for i, (d_to, ratio) in enumerate(((70.0, 0.7), (60.0, 0.6), (80.0, 0.8))):
        sample = {"d_from": 100.0, "d_to": d_to, "ratio": ratio, "pump_min": 40.0}
        throttle.journal.add(LearningJournal.make(sample, f"b{i}", f"s{i}", "t"))
    throttle.refit()
    old_gamma = throttle.model.gamma
    assert throttle.model.count == 3 and old_gamma < 0.7  # read at F_m = 40
    throttle.set_full_flow(5.0)
    assert throttle.model.gamma == old_gamma  # q_F not set: unchanged
    throttle.set_rest_flow(2.0)
    assert abs(throttle.model.gamma - 1.0) < 0.05, throttle.model.gamma
    new_gamma = throttle.model.gamma
    await stop.async_flush()
    saved = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]
    assert [e["d_to"] for e in saved["journal"]["entries"]] == [70.0, 60.0, 80.0]  # physical
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.rest_flow == 2.0 and throttle.model_min == pytest.approx(0.0, abs=1e-9)
    assert throttle.model.gamma == pytest.approx(new_gamma)
    # Back to "not measured": the old reading again.
    throttle.set_rest_flow(0)
    assert throttle.model.gamma == pytest.approx(old_gamma)
    # A brew's learning sample counts with F_m too.
    throttle.set_rest_flow(2.0)
    assert throttle.async_forget_brew("b0", None)
    assert throttle.model.count == 2 and abs(throttle.model.gamma - 1.0) < 0.05
