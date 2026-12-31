"""The learned strength of the drive at the Home Assistant level (decision 0094): a stored brew
teaches once, deleting it takes its part back, reset forgets it, the store keeps it under the
additive key ``drive``, and the next shot drives with it."""

from __future__ import annotations

import copy
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import flow_model as fm  # noqa: E402
from test_drive_learning import OVER, PRESSURE, SLOW, curve, record  # noqa: E402
from test_flow_feedforward_ha import _begin, _run_of, _start  # noqa: E402
from test_flow_learning_ha import RESET, _station  # noqa: E402
from test_pressure_profiles_ha import tclock  # noqa: E402, F401
from test_throttle_ha import _relay  # noqa: E402


def _brew(n: int, cup) -> dict[str, Any]:
    return {
        "id": f"brew-{n}", "start": f"2026-12-0{n}T08:00:00+00:00", "duration": 20,
        "profile": curve(cup), "throttle": record(), "pressure": PRESSURE,
    }


async def test_a_stored_brew_teaches_once_and_a_deleted_one_takes_it_back(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    calm, over = _brew(1, SLOW), _brew(2, OVER)
    stop.async_brew_stored(calm)
    stop.async_brew_stored(calm)
    assert throttle.drive_strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS + fm.DRIVE_STEP_UP)
    assert throttle.learned(calm) and stop.learned(calm)
    stop.async_brew_stored(over)
    assert throttle.drive_strength.tau < fm.DRIVE_TAU_CAUTIOUS
    assert stop.async_forget_brew(over["id"], over["start"]) is True
    assert throttle.drive_strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS + fm.DRIVE_STEP_UP)
    assert not throttle.learned(over)
    assert stop.async_forget_brew(calm["id"], calm["start"]) is True
    assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS and len(throttle.drive_journal) == 0


async def test_learning_off_teaches_nothing(hass: HomeAssistant, entry, tclock) -> None:  # noqa: F811
    stop, throttle = await _station(hass, entry, 6.0, learning=False)
    stop.async_brew_stored(_brew(1, SLOW))
    assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS and len(throttle.drive_journal) == 0


async def test_reset_forgets_the_strength(hass: HomeAssistant, entry, tclock) -> None:  # noqa: F811
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(_brew(1, SLOW))
    await hass.services.async_call("button", "press", {"entity_id": RESET}, blocking=True)
    await hass.async_block_till_done()
    assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS and len(throttle.drive_journal) == 0


async def test_the_store_keeps_it_and_an_older_store_starts_cautious(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(_brew(1, SLOW))
    stored = copy.deepcopy(throttle.to_store())
    learned = throttle.drive_strength.tau
    throttle.async_reset()
    throttle.load(copy.deepcopy(stored))
    assert throttle.drive_strength.tau == pytest.approx(learned) and throttle.to_store() == stored
    assert stored["drive"] == {"strength": {"tau": 1.0, "count": 0}, "journal": {
        "base": {"tau": 1.0, "count": 0}, "entries": []}}  # what 1.7.0b1 reads: a cautious start
    old = {k: v for k, v in stored.items() if k not in ("drive", "flow_drive")}  # as 1.6.0b3 writes it
    throttle.load(old)
    assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS and len(throttle.drive_journal) == 0
    for garbage in ("x", {"strength": 1, "journal": []}, {"journal": {"base": {"tau": "y"}}}):
        throttle.load({**old, "flow_drive": garbage})
        assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS


async def test_what_1_7_0b1_learned_does_not_count_and_a_brew_counts_once(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    brew = _brew(1, SLOW)
    old = copy.deepcopy(throttle.to_store())
    assert "flow_drive" not in old  # nothing learned: the store looks as before
    old["drive"] = {
        "strength": {"tau": 1.15, "count": 1},
        "journal": {"base": {"tau": 1.0, "count": 0}, "entries": [
            {"brew_id": brew["id"], "start": brew["start"], "excess": 0.0, "bound": True, "t": None}
        ]},
    }
    throttle.load(old)
    assert throttle.drive_strength.tau == fm.DRIVE_TAU_CAUTIOUS and not throttle.learned(brew)
    stop.async_brew_stored(brew)
    stop.async_brew_stored(brew)
    assert throttle.drive_strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS + fm.DRIVE_STEP_UP)
    assert len(throttle.drive_journal) == 1


@pytest.mark.parametrize("reason", ["filled", "device"])
async def test_both_control_paths_learn(
    hass: HomeAssistant, entry, tclock, reason: str  # noqa: F811
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    brew = _brew(1, SLOW)
    brew["throttle"]["flow_drives"][0]["reason"] = reason
    stop.async_brew_stored(brew)
    assert throttle.drive_strength.tau == pytest.approx(fm.DRIVE_TAU_CAUTIOUS + fm.DRIVE_STEP_UP)


async def test_a_brew_without_pressure_or_drive_teaches_nothing(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    no_sensor, no_drive = _brew(1, SLOW), _brew(2, SLOW)
    del no_sensor["pressure"]
    del no_drive["throttle"]["flow_drives"]  # no drive: scale only, no sensor or old firmware
    for brew in (no_sensor, no_drive):
        stop.async_brew_stored(brew)
    assert len(throttle.drive_journal) == 0


async def test_the_next_shot_drives_with_the_learned_strength(
    hass: HomeAssistant, entry, tclock  # noqa: F811
) -> None:
    station, _pump, scale = await _start(hass, entry, tclock)
    throttle = station.autostop.throttle
    throttle.drive_strength.tau = 1.6
    await _begin(hass, scale, tclock, "0.0")
    assert _run_of(station).drive_tau == 1.6
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
