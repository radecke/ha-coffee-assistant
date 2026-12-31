"""*Flow at 50 %*: the measured curve shape of the pump in the flow model (1.7.0b7).

With *Flow at 100 %* (Q100) and *Flow at 50 %* (Q50) the model's gamma starts
where g(50 %) = Q50 / Q100, g(u) = ((u - F_m) / (100 - F_m)) ** gamma. Without
Q50 (0 or absent) nothing changes. Synthetic pumps. Pure tests first, then the
Home Assistant level.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf, tm  # noqa: E402

# (F, Q100, Q at F measured or None, Q50)
PUMPS = [
    (0.0, 9.0, None, 4.9),  # more than linear, F_m = 0
    (25.0, 6.0, 1.8, 3.5),  # a measured flow at F that puts F_m at 0
    (10.0, 8.0, None, 4.2),  # no flow at F measured: F_m = F = 10
    (30.0, 6.0, 0.6, 2.4),  # F_m between 0 and F
    (0.0, 7.0, None, 2.5),  # less than linear: gamma > 1
]


def _fm(f_p: float, q100: float, qf: float | None) -> float:
    return tm.model_minimum(f_p, q100, qf)


def _fm_module():
    import importlib

    return importlib.import_module("coffee_pure.flow_model")


@pytest.mark.parametrize(("floor", "q100", "qf", "q50"), PUMPS)
def test_the_start_value_makes_the_model_flow_at_50_the_measured_share(floor, q100, qf, q50) -> None:
    fm = _fm(floor, q100, qf)
    gamma, reason = tm.start_gamma(q100, q50, fm)
    assert reason is None and tm.GAMMA_MIN <= gamma <= tm.GAMMA_MAX
    share = q50 / q100
    # Both places that hold the power law: the flow model and the throttle's.
    params = _fm_module().FlowParams(a=q100, gamma=gamma, f_m=fm, f=floor)
    assert params.relative(50.0) == pytest.approx(share, abs=1e-3)
    model = tm.ThrottleModel()
    model.gamma = gamma
    assert model.flow_ratio(100.0, tm.profile_percent(50.0, fm)) == pytest.approx(share, abs=1e-3)


@pytest.mark.parametrize(("floor", "q100", "qf", "q50"), PUMPS)
def test_ff_and_scale_controller_give_the_same_power_for_the_same_flow(floor, q100, qf, q50) -> None:
    fm = _fm(floor, q100, qf)
    gamma, _ = tm.start_gamma(q100, q50, fm)
    params = _fm_module().FlowParams(a=q100, gamma=gamma, f_m=fm, f=floor)
    model = tm.ThrottleModel()
    model.gamma = gamma
    for target in (0.55 * q100, 0.75 * q100, 0.95 * q100):
        ff = params.power_for(target, 0.0)
        relative = tm.model_power(model, 100.0, target / q100, fm, 10.0)
        assert ff == pytest.approx(relative)
        assert params.flow(ff, 0.0) == pytest.approx(target)


@pytest.mark.parametrize(
    ("q100", "q50", "fm", "reason"),
    [
        (9.0, None, 0.0, "not_measured"),
        (9.0, 0.0, 0.0, "not_measured"),
        (None, 4.9, 0.0, "no_full_flow"),
        (0.0, 4.9, 0.0, "no_full_flow"),
        (9.0, 9.0, 0.0, "not_below_full_flow"),
        (9.0, 12.0, 0.0, "not_below_full_flow"),
        (9.0, 4.9, 50.0, "no_model_flow_at_50"),
        (9.0, 4.9, 70.0, "no_model_flow_at_50"),
        (9.0, 8.9, 0.0, "exponent_out_of_range"),  # gamma 0.016
        (9.0, 0.5, 0.0, "exponent_out_of_range"),  # gamma 4.2
    ],
)
def test_an_unusable_value_is_ignored_and_never_clamped(q100, q50, fm, reason) -> None:
    assert tm.start_gamma(q100, q50, fm) == (tm.GAMMA_PRIOR, reason)


def test_a_linear_pump_keeps_gamma_exactly_one() -> None:
    assert tm.start_gamma(9.0, 4.5, 0.0) == (1.0, None)
    # With a model minimum: linear from F_m, not from 0 power.
    assert tm.start_gamma(6.0, 6.0 * 40.0 / 90.0, 10.0) == (1.0, None)


@pytest.mark.parametrize(("q100", "q50"), [(9.0, 4.9), (5.4, 2.8)])
def test_the_flow_phase_start_after_a_pause_uses_the_measured_shape(q100, q50) -> None:
    """A pump without a pressure sensor: the start power of a flow phase."""
    profile = pf.parse_profile(
        {
            "label": "P", "type": "pro",
            "phases": [
                {"name": "Bloom", "duration": 3, "pump": 0},
                {"name": "Flow", "duration": 20, "pump": {"target": "flow", "flow": 0.7 * q100}},
            ],
        }
    )

    def start(gamma: float) -> float:
        model = tm.ThrottleModel()
        model.gamma = gamma
        run = pf.ProfileRun(profile, model=model, full_flow=q100)
        for i in range(60):
            run.update(i * 0.1, 0.0, 0.0, 0.0)
        return run.flow_phases[0]["start_power"]

    gamma, _ = tm.start_gamma(q100, q50, 0.0)
    assert start(gamma) < start(1.0)


# ------------------------------------------------------- Home Assistant level


pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_flow_device_run import _brew, _model_values, _rig  # noqa: E402
from test_pressure_profiles_ha import tclock  # noqa: E402,F401
from test_profiles_ha import _setup_profiles  # noqa: E402

from custom_components.coffee_assistant import throttle as throttle_mod  # noqa: E402
from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from custom_components.coffee_assistant.stop_model import LearningJournal  # noqa: E402

HALF = "number.microbalance_flow_at_50"
FULL = "number.microbalance_flow_at_100"
EXPONENT = "sensor.microbalance_pump_power_exponent"


async def _set(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
    )


def _stored(hass_storage: dict[str, Any], entry) -> dict[str, Any]:
    return hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]


def _samples(throttle, *steps: tuple[float, float]) -> None:
    for i, (d_to, ratio) in enumerate(steps):
        sample = {"d_from": 100.0, "d_to": d_to, "ratio": ratio, "pump_min": 0.0}
        throttle.journal.add(LearningJournal.make(sample, f"b{i}", f"s{i}", "t"))
    throttle.refit()


@pytest.mark.parametrize(("q100", "q50"), [(9.0, 4.9), (5.4, 2.8)])
async def test_the_number_sets_the_start_value_is_stored_and_survives_a_restart(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, q100, q50
) -> None:
    await _setup_profiles(hass, entry)
    stop = entry.runtime_data.autostop
    throttle = stop.throttle
    options = dict(entry.options)
    assert hass.states.get(HALF).state == "0.0"
    assert "used" not in hass.states.get(HALF).attributes
    await _set(hass, FULL, q100)
    await stop.async_flush()
    before = _stored(hass_storage, entry)
    assert "half_flow" not in before["settings"]  # unmeasured: the store as before
    await _set(hass, HALF, q50)
    gamma = round(math.log(q50 / q100) / math.log(0.5), 3)
    assert throttle.model.gamma == gamma and throttle.flow_params().gamma == gamma
    state = hass.states.get(HALF)
    assert state.state == str(q50)
    assert state.attributes["used"] is True and state.attributes["start_exponent"] == gamma
    assert float(hass.states.get(EXPONENT).state) == pytest.approx(gamma, abs=1e-3)
    assert dict(entry.options) == options
    await stop.async_flush()
    assert _stored(hass_storage, entry)["settings"]["half_flow"] == q50
    # A restart: the value and the start value come from the store.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.half_flow == q50 and throttle.model.gamma == gamma
    assert hass.states.get(HALF).state == str(q50)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    block = diag["throttle"]["start_exponent"]
    assert block == {
        "flow_at_50": q50, "value": gamma, "ignored_because": None, "applies_after_reset": False,
    }
    # 0: as before, in the model and in the store.
    await _set(hass, HALF, 0)
    assert throttle.model.gamma == 1.0 and throttle.half_flow is None
    await entry.runtime_data.autostop.async_flush()
    after = _stored(hass_storage, entry)
    for key in ("settings", "model", "journal"):
        assert after[key] == before[key], key


@pytest.mark.parametrize("learning", [True, False])
async def test_learned_samples_are_refitted_from_the_start_value_and_reset_returns_to_it(
    hass: HomeAssistant, entry, learning
) -> None:
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    throttle.set_learning(learning)
    throttle.set_full_flow(9.0)
    # A pump whose flow is linear: 100 -> 70 % gives 0.7 of the flow.
    _samples(throttle, (70.0, 0.7), (60.0, 0.6))
    learned = throttle.model.gamma
    assert throttle.model.count == 2 and learned == pytest.approx(1.0, abs=0.01)
    throttle.set_half_flow(6.0)  # gamma 0.585
    start = throttle.start_gamma()[0]
    assert start == pytest.approx(0.585, abs=1e-3)
    # The samples are kept and fitted again, from the measured value.
    expected = tm.ThrottleModel()
    expected.gamma = start
    assert expected.update(100.0, 70.0, 0.7) and expected.update(100.0, 60.0, 0.6)
    assert throttle.model.count == 2 and len(throttle.journal) == 2
    assert throttle.model.gamma == pytest.approx(expected.gamma)
    assert start < throttle.model.gamma < learned
    # Removed: the same samples from 1 again, as before.
    throttle.set_half_flow(0)
    assert throttle.model.gamma == pytest.approx(learned)
    throttle.set_half_flow(6.0)
    throttle.async_reset()
    assert throttle.model.gamma == start and throttle.model.count == 0
    assert len(throttle.journal) == 0 and throttle.flow_params().gamma == start
    # A new sample is learned from the start value, and taking it out returns there.
    _samples(throttle, (70.0, 0.7))
    assert throttle.model.gamma > start
    assert throttle.async_forget_brew("b0", None)
    assert throttle.model.gamma == start


async def test_learned_samples_survive_a_restart_with_the_start_value(
    hass: HomeAssistant, entry
) -> None:
    await _setup_profiles(hass, entry)
    stop = entry.runtime_data.autostop
    throttle = stop.throttle
    throttle.set_full_flow(9.0)
    throttle.set_half_flow(6.0)
    _samples(throttle, (70.0, 0.7))
    stop.learned_changed()
    gamma = throttle.model.gamma
    await stop.async_flush()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    throttle = entry.runtime_data.autostop.throttle
    assert throttle.model.gamma == pytest.approx(gamma) and throttle.model.count == 1


async def test_samples_folded_into_the_journal_base_are_not_replaced(
    hass: HomeAssistant, entry
) -> None:
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    throttle.journal.base.gamma, throttle.journal.base.count = 1.4, 12
    throttle.refit()
    throttle.set_full_flow(9.0)
    throttle.set_half_flow(6.0)
    assert throttle.model.gamma == 1.4 and throttle.model.count == 12
    throttle.async_reset()
    assert throttle.model.gamma == throttle.start_gamma()[0] < 1.0


@pytest.mark.parametrize("origin", ["more samples than the journal keeps", "from before the journal"])
async def test_with_a_kept_learned_base_the_entity_says_the_value_waits_for_reset(
    hass: HomeAssistant, entry, origin
) -> None:
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    throttle.set_full_flow(9.0)
    if origin == "from before the journal":
        throttle.journal.base.count = 12
        throttle.refit()
    else:
        _samples(throttle, *[(70.0, 0.7)] * 51)
        assert len(throttle.journal) == 50 and throttle.journal.base.count == 1
    learned = throttle.model.gamma
    await _set(hass, HALF, 6.0)
    assert throttle.model.gamma == learned  # the learned base stays
    state = hass.states.get(HALF)
    assert state.attributes["used"] is False
    assert state.attributes["reason"] == "after_reset"
    assert state.attributes["start_exponent"] == 0.585
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["throttle"]["start_exponent"]["applies_after_reset"] is True
    throttle.async_reset()
    await hass.async_block_till_done()
    assert throttle.model.gamma == 0.585
    attributes = hass.states.get(HALF).attributes
    assert attributes["used"] is True and "reason" not in attributes


async def test_the_start_value_follows_the_other_pump_values(hass: HomeAssistant, entry) -> None:
    await _setup_profiles(hass, entry, pump_min=30.0)
    throttle = entry.runtime_data.autostop.throttle
    throttle.set_half_flow(2.4)
    assert throttle.model.gamma == 1.0  # no flow at 100 % yet
    assert throttle.start_gamma()[1] == "no_full_flow"
    for setter, value in (
        (throttle.set_full_flow, 6.0),  # F_m = F = 30
        (throttle.set_rest_flow, 0.6),  # F_m 22.2
        (throttle.set_pump_min, 20.0),  # F_m 11.1
        (throttle.set_full_flow, 5.0),
    ):
        setter(value)
        expected = tm.start_gamma(throttle.full_flow, 2.4, throttle.model_min)
        assert expected[1] is None and throttle.model.gamma == expected[0], value
        assert throttle.flow_params().relative(50.0) == pytest.approx(2.4 / throttle.full_flow, abs=1e-3)


async def test_an_unusable_value_is_kept_ignored_and_shown(
    hass: HomeAssistant, entry, monkeypatch
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(
        throttle_mod._LOGGER, "warning", lambda msg, *args: warned.append(msg % args)
    )
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    await _set(hass, FULL, 5.0)
    await _set(hass, HALF, 5.0)
    state = hass.states.get(HALF)
    assert state.state == "5.0"
    assert state.attributes["used"] is False
    assert state.attributes["reason"] == "not_below_full_flow"
    assert throttle.model.gamma == 1.0 and throttle.flow_params().gamma == 1.0
    assert sum("is not used (not_below_full_flow)" in w for w in warned) == 1
    await _set(hass, FULL, 9.0)  # now it fits
    assert hass.states.get(HALF).attributes["used"] is True and throttle.model.gamma < 1.0


async def test_the_setup_value_becomes_the_setting(hass: HomeAssistant, entry) -> None:
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    throttle.load(None, {"full_flow": 9.0, "half_flow": 4.9})
    assert throttle.half_flow == 4.9 and throttle.model.gamma == 0.877
    # A store that has its throttle part never reads the setup value again.
    throttle.load(throttle.to_store(), {"half_flow": 6.0})
    assert throttle.half_flow == 4.9
    data = throttle.to_store()
    del data["settings"]["half_flow"]  # an older store
    throttle.load(data)
    assert throttle.half_flow is None and throttle.model.gamma == 1.0


@pytest.mark.parametrize("device", [True, False])
@pytest.mark.parametrize(("q100", "q50"), [(9.0, 4.9), (5.4, 2.8)])
async def test_the_pressure_stages_compute_with_the_same_gamma(
    hass: HomeAssistant, entry, tclock, device, q100, q50  # noqa: F811
) -> None:
    """Pressure sensor in Home Assistant and device mode: the measured gamma
    reaches the model the run uses, and the device's number."""
    station, throttle, pump, dev, scale = await _rig(
        hass, entry, tclock, full_flow=q100, device=device
    )
    throttle.set_half_flow(q50)
    gamma = throttle.start_gamma()[0]
    run = await _brew(hass, throttle, scale, tclock, pump)
    assert run.run.flow_params.gamma == gamma
    assert _model_values(throttle)["flow_model_gamma"] == gamma
    if device:
        written = [v for _, e, v in dev.calls if e == "number.flow_model_gamma"]
        assert written and written[-1] == gamma


async def test_scale_only_station_has_no_number(hass: HomeAssistant, entry) -> None:
    await _setup_profiles(hass, entry, switch=False, pump=False, mode="off")
    assert hass.states.get(HALF) is None
    assert hass.states.get(FULL) is None


# ------------------------- the start value of a base that holds folded samples

BASE_START = "base_start_gamma"
STEPS = [(70.0, 0.7)] * 51  # one more than the journal keeps


async def _restart(hass: HomeAssistant, entry) -> Any:
    stop = entry.runtime_data.autostop
    stop.learned_changed()
    await stop.async_flush()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.autostop.throttle


async def _says(hass: HomeAssistant, entry, after_reset: bool | None) -> None:
    """The number and diagnostics tell ``after_reset`` (None: not known), now
    and after a restart."""
    for restarted in (False, True):
        if restarted:
            await _restart(hass, entry)
        attributes = hass.states.get(HALF).attributes
        assert attributes.get("used") is (None if after_reset is None else not after_reset), restarted
        assert attributes.get("reason") == ("after_reset" if after_reset else None), restarted
        assert "start_exponent" in attributes
        diag = await async_get_config_entry_diagnostics(hass, entry)
        assert diag["throttle"]["start_exponent"]["applies_after_reset"] is after_reset


async def _station_with_full_flow(hass: HomeAssistant, entry) -> Any:
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    await _set(hass, FULL, 9.0)
    return throttle


async def test_a_base_learned_from_the_value_counts_as_used(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    """The value first, then more samples than the journal keeps."""
    throttle = await _station_with_full_flow(hass, entry)
    await _set(hass, HALF, 4.9)
    _samples(throttle, *STEPS)
    assert throttle.journal.base.count == 1
    await _set(hass, HALF, 4.9)  # entered again: nothing changes
    await _says(hass, entry, False)
    await entry.runtime_data.autostop.async_flush()
    assert _stored(hass_storage, entry)[BASE_START] == 0.877
    # Changed after folding, and set back.
    await _set(hass, HALF, 6.0)
    await _says(hass, entry, True)
    await _set(hass, HALF, 4.9)
    await _says(hass, entry, False)
    # Removed: Reset would now start from 1, the base did not.
    await _set(hass, HALF, 0)
    throttle = await _restart(hass, entry)
    assert throttle.start_after_reset is True
    await _set(hass, HALF, 4.9)
    await _says(hass, entry, False)


async def test_a_base_learned_before_the_value_waits_for_reset_until_reset(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry
) -> None:
    """Samples first, then the value; after Reset a new base is its own."""
    throttle = await _station_with_full_flow(hass, entry)
    _samples(throttle, *STEPS)
    await entry.runtime_data.autostop.async_flush()
    assert BASE_START not in _stored(hass_storage, entry)  # no value ever entered
    throttle = await _restart(hass, entry)
    await _set(hass, HALF, 4.9)
    await _says(hass, entry, True)
    await entry.runtime_data.autostop.async_flush()
    assert _stored(hass_storage, entry)[BASE_START] == 1.0
    throttle = entry.runtime_data.autostop.throttle
    throttle.async_reset()
    await hass.async_block_till_done()
    await _says(hass, entry, False)
    throttle = entry.runtime_data.autostop.throttle
    _samples(throttle, *STEPS)
    assert throttle.journal.base.count == 1
    await _set(hass, HALF, 4.9)
    await _says(hass, entry, False)


@pytest.mark.parametrize("half_flow", [4.9, None], ids=["a 6341828 store", "a 1.7.0b6 store"])
async def test_a_store_without_the_start_value_of_its_base(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, half_flow
) -> None:
    """With a flow at 50 % (only unreleased builds) the start is not known and
    nothing is claimed; without one the base was learned from 1."""
    throttle = await _station_with_full_flow(hass, entry)
    if half_flow is not None:
        await _set(hass, HALF, half_flow)
    _samples(throttle, *STEPS)
    data = throttle.to_store()
    data.pop(BASE_START, None)
    throttle.load(data)
    if half_flow is None:
        await _set(hass, HALF, 4.9)
        await _says(hass, entry, True)
    else:
        throttle._changed()
        await _says(hass, entry, None)
        await entry.runtime_data.autostop.async_flush()
        assert _stored(hass_storage, entry)[BASE_START] is None
        entry.runtime_data.autostop.throttle.async_reset()
        await hass.async_block_till_done()
        await _says(hass, entry, False)
