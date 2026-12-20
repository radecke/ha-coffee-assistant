"""Flow feed-forward learning at the Home Assistant level (decision 0089): a
stored brew teaches the band factors once, deleting it takes it out again,
reset and *Flow at 100 %* replay them; the throttle store gets an additive
``flow_model`` key (a 1.4.3 store loads unchanged); diagnostics carry it."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant.const import STOP_STORAGE_KEY, STORAGE_KEY  # noqa: E402
from custom_components.coffee_assistant.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from custom_components.coffee_assistant.flow_model import (  # noqa: E402
    FLOW_FIELDS,
    FLOW_FIELDS_ALL,
    FlowFactors,
    flow_journal,
)
from test_device_mode import flush_store_delay  # noqa: E402
from test_profiles_ha import _setup_profiles  # noqa: E402
from test_throttle_ha import FIXTURE, PLUG, tclock  # noqa: E402,F401
from test_integration import _setup  # noqa: E402

RESET = "button.microbalance_reset_pump_throttle_learning"
FULL_FLOWS = [5.4, 10.0]  # two different machines


def _entry(a: float, ratio_lo: float | None, ratio_hi: float | None, secs: float = 6.0) -> dict:
    """Band sums per unit of ``a``: the scale flow is ``ratio`` x the model flow at s = 1."""
    unit = 0.3 * secs
    out = dict.fromkeys(FLOW_FIELDS, 0.0)
    if ratio_lo:
        out.update(lo_q=unit, lo_scale=ratio_lo * a * unit)
    if ratio_hi:
        out.update(hi_q=unit, hi_wq=unit, hi_scale=ratio_hi * a * unit)
    return out


def _brew(
    n: int, entry: dict | None, *, controlled: bool = True, record: bool = True
) -> dict[str, Any]:
    throttle: dict[str, Any] = {"controlled": controlled}
    if record:
        throttle["flow_model"] = {
            "phases": [], "params": {}, "bands": {}, "entry": entry, "reason": None, "skips": {},
        }
    return {
        "id": f"brew-{n}", "start": f"2026-12-0{n}T08:00:00+00:00", "duration": 25,
        "throttle": throttle,
    }


async def _station(hass: HomeAssistant, entry, full_flow: float | None, learning: bool = True):
    await _setup_profiles(hass, entry)
    throttle = entry.runtime_data.autostop.throttle
    throttle.set_learning(learning)
    if full_flow is not None:
        throttle.set_full_flow(full_flow)
    await hass.async_block_till_done()
    return entry.runtime_data.autostop, throttle


def _factors(throttle) -> tuple[float, float]:
    return throttle.flow_factors.s_lo, throttle.flow_factors.s_hi


def _replay(a: float, entries: list[dict]) -> FlowFactors:
    journal = flow_journal(a=a)
    journal.entries = list(entries)
    return journal.replay()


# ------------------------------------------------------------ (e) learning


@pytest.mark.parametrize("a", FULL_FLOWS)
async def test_stored_brew_moves_the_factors_and_is_journalled(
    hass: HomeAssistant, entry, tclock, a: float
) -> None:
    stop, throttle = await _station(hass, entry, a)
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0
    brew = _brew(1, _entry(a, 1.2, 0.8))
    stop.async_brew_stored(brew)
    assert _factors(throttle) == (pytest.approx(1.05), pytest.approx(0.95))
    assert len(throttle.flow_journal) == 1
    sample = throttle.flow_journal.entries[0]
    assert sample["brew_id"] == brew["id"] and sample["start"] == brew["start"]
    assert sample["lo_scale"] == pytest.approx(1.2 * a * 1.8)
    assert throttle.learned(brew) and stop.learned(brew)
    # The params of the next shot carry the learned factors.
    params = throttle.flow_params()
    assert params is not None and params.a == a
    assert (params.s_lo, params.s_hi) == _factors(throttle)


async def test_learning_through_throttle_brew_stored(
    hass: HomeAssistant, entry, tclock
) -> None:
    _stop, throttle = await _station(hass, entry, 6.0)
    assert throttle.brew_stored(_brew(1, _entry(6.0, 1.2, None))) is True
    assert _factors(throttle) == (pytest.approx(1.05), 1.0)


async def test_learning_switch_off_teaches_nothing(hass: HomeAssistant, entry, tclock) -> None:
    stop, throttle = await _station(hass, entry, 6.0, learning=False)
    brew = _brew(1, _entry(6.0, 1.2, 0.8))
    stop.async_brew_stored(brew)
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0
    assert not throttle.learned(brew)
    # Switched on later: the same stored brew teaches when it is stored again.
    throttle.set_learning(True)
    stop.async_brew_stored(brew)
    assert len(throttle.flow_journal) == 1


@pytest.mark.parametrize("full_flow", [None, 0.0])
async def test_no_full_flow_teaches_nothing(
    hass: HomeAssistant, entry, tclock, full_flow: float | None
) -> None:
    stop, throttle = await _station(hass, entry, full_flow)
    if full_flow == 0.0:
        throttle.set_full_flow(0.0)
    assert throttle.flow_params() is None
    stop.async_brew_stored(_brew(1, _entry(6.0, 1.2, 0.8)))
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


async def test_a_run_that_is_never_stored_teaches_nothing(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A discarded run never reaches ``brew_stored``; the factors stay."""
    _stop, throttle = await _station(hass, entry, 6.0)
    _brew(1, _entry(6.0, 1.2, 0.8))  # built, never stored
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


@pytest.mark.parametrize(
    "brew",
    [
        _brew(1, _entry(6.0, 1.2, 0.8), controlled=False),
        _brew(1, _entry(6.0, 1.2, 0.8), record=False),
        _brew(1, None),
        _brew(1, _entry(6.0, 3.0, 0.2)),  # both ratios implausible
        _brew(1, dict.fromkeys(FLOW_FIELDS, 0.0)),
    ],
    ids=["not_controlled", "no_flow_model", "no_entry", "implausible", "empty_bands"],
)
async def test_brews_without_a_usable_record_teach_nothing(
    hass: HomeAssistant, entry, tclock, brew: dict
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(brew)
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


async def test_a_brew_without_throttle_record_is_fine(hass: HomeAssistant, entry, tclock) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored({"id": "brew-1", "start": "2026-12-01T08:00:00+00:00"})
    assert len(throttle.flow_journal) == 0


async def test_the_same_brew_stored_twice_counts_once(
    hass: HomeAssistant, entry, tclock
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    brew = _brew(1, _entry(6.0, 1.2, 0.8))
    stop.async_brew_stored(brew)
    first = _factors(throttle)
    stop.async_brew_stored(brew)
    throttle.brew_stored(copy.deepcopy(brew))
    assert _factors(throttle) == first and len(throttle.flow_journal) == 1
    assert throttle.flow_factors.count == 1


@pytest.mark.parametrize("a", FULL_FLOWS)
async def test_deleting_the_brew_restores_the_factors(
    hass: HomeAssistant, entry, tclock, a: float
) -> None:
    stop, throttle = await _station(hass, entry, a)
    one, two = _brew(1, _entry(a, 1.2, 0.8)), _brew(2, _entry(a, 1.1, 1.3))
    stop.async_brew_stored(one)
    after_one = _factors(throttle)
    stop.async_brew_stored(two)
    assert _factors(throttle) != after_one and len(throttle.flow_journal) == 2
    # Taking out the second restores the state after the first.
    assert stop.async_forget_brew(two["id"], two["start"]) is True
    assert _factors(throttle) == pytest.approx(after_one)
    assert not throttle.learned(two) and throttle.learned(one)
    # Taking out the first (two brews again, the older one first) leaves the other.
    stop.async_brew_stored(two)
    both = _factors(throttle)
    assert stop.async_forget_brew(one["id"], one["start"]) is True
    only_two = _replay(a, [throttle.flow_journal.entries[0]])
    assert _factors(throttle) == (only_two.s_lo, only_two.s_hi)
    assert _factors(throttle) != both
    alone = FlowFactors()
    alone.update(throttle.flow_journal.entries[0], a)
    assert _factors(throttle) == pytest.approx((alone.s_lo, alone.s_hi))
    # And the last one: back to the start.
    stop.async_forget_brew(two["id"], two["start"])
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


async def test_delete_service_takes_the_brew_out(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock
) -> None:
    """The service a card calls (``delete_brew``) reaches the factors too."""
    brew = _brew(1, _entry(6.0, 1.2, 0.8))
    bkey = STORAGE_KEY.format(entry.entry_id)
    hass_storage[bkey] = {
        "version": 1, "minor_version": 2, "key": bkey,
        "data": {
            "brews": [{**brew, "dose": 18, "yield": 36, "ratio": 2, "profile": [[0, 0, 0], [1, 1, 0]]}],
            "brew_count": 1, "coffee_total": 18,
        },
    }
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(brew)
    assert _factors(throttle) != (1.0, 1.0)
    response = await hass.services.async_call(
        "coffee_assistant", "delete_brew", {"brew_id": brew["id"]},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    assert response["removed_from_learning"] is True
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


async def test_reset_button_clears_factors_and_journal(
    hass: HomeAssistant, entry, tclock
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(_brew(1, _entry(6.0, 1.2, 0.8)))
    assert _factors(throttle) != (1.0, 1.0)
    await hass.services.async_call("button", "press", {"entity_id": RESET}, blocking=True)
    await hass.async_block_till_done()
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0
    assert throttle.flow_factors.count == 0
    # Learning works again afterwards, and a direct reset does the same.
    stop.async_brew_stored(_brew(2, _entry(6.0, 1.2, 0.8)))
    assert len(throttle.flow_journal) == 1
    throttle.async_reset()
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0


async def test_changing_full_flow_replays_without_losing_entries(
    hass: HomeAssistant, entry, tclock
) -> None:
    stop, throttle = await _station(hass, entry, 5.4)
    stop.async_brew_stored(_brew(1, _entry(5.4, 1.2, 0.8)))
    stop.async_brew_stored(_brew(2, _entry(5.4, 1.1, 1.3)))
    entries = copy.deepcopy(throttle.flow_journal.entries)
    assert len(entries) == 2
    throttle.set_full_flow(10.0)
    assert throttle.flow_journal.entries == entries
    expected = _replay(10.0, entries)
    assert _factors(throttle) == (expected.s_lo, expected.s_hi)
    # The sums are per unit of ``a``: the same scale flow over a bigger pump
    # means a lower factor than before.
    assert _factors(throttle)[0] < 1.0
    throttle.set_full_flow(5.4)
    back = _replay(5.4, entries)
    assert _factors(throttle) == (back.s_lo, back.s_hi) and len(throttle.flow_journal) == 2


async def test_factors_survive_a_save_and_reload(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock
) -> None:
    stop, throttle = await _station(hass, entry, 6.0)
    stop.async_brew_stored(_brew(1, _entry(6.0, 1.2, 0.8)))
    before = _factors(throttle)
    await flush_store_delay(hass)
    stored = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]
    assert stored["flow_model"]["factors"]["s_lo"] == pytest.approx(before[0], abs=1e-5)
    assert len(stored["flow_model"]["journal"]["entries"]) == 1
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = entry.runtime_data.autostop.throttle
    assert _factors(reloaded) == pytest.approx(before)
    assert reloaded.learned(_brew(1, None))


# ------------------------------------------------------- (h) store migration


def _old_store(throttle) -> dict[str, Any]:
    """The throttle store as 1.4.3 wrote it: the current one without ``flow_model``."""
    data = copy.deepcopy(throttle.to_store())
    del data["flow_model"]
    return data


async def _filled(hass: HomeAssistant, entry, full_flow: float):
    """A throttle with every old part set: settings, model, journal, exponent, last, profiles."""
    from custom_components.coffee_assistant.stop_model import LearningJournal  # noqa: PLC0415

    _stop, throttle = await _station(hass, entry, full_flow)
    throttle.set_pump_min(10.0)
    throttle.set_target_time(28.0)
    for brew_id, (a, b, r) in (("b1", (100, 50, 0.4)), ("b2", (100, 60, 0.55))):
        assert throttle.model.update(a, b, r)
        throttle.journal.add(
            LearningJournal.make({"d_from": a, "d_to": b, "ratio": r}, brew_id, None, None)
        )
    throttle.exponent.add(2.0, "b1", "2026-11-23T10:00:00+00:00")
    throttle.last = {"mode": "throttle", "deviation": 0.8}
    throttle.last_relay_off = 12.5
    return throttle


@pytest.mark.parametrize("full_flow", FULL_FLOWS)
async def test_a_1_4_3_store_loads_unchanged(
    hass: HomeAssistant, entry, tclock, full_flow: float
) -> None:
    throttle = await _filled(hass, entry, full_flow)
    old = _old_store(throttle)
    assert "flow_model" not in old and old["journal"]["entries"] and old["exponent"]
    # Learned factors that the old store does not know must not leak in.
    throttle.flow_factors = FlowFactors(1.3, 0.7, 4)
    throttle.flow_journal = flow_journal(throttle.flow_factors, a=full_flow)
    throttle.load(copy.deepcopy(old))
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0
    assert throttle.full_flow == full_flow and throttle.pump_min == 10.0
    assert throttle.target_time == 28.0 and throttle.learning is True
    assert throttle.last == old["last"] and throttle.last_relay_off == 12.5
    assert throttle.exponent.to_list() == old["exponent"]
    assert throttle.journal.to_dict() == old["journal"]
    new = throttle.to_store()
    assert new["flow_model"] == {
        "factors": {"s_lo": 1.0, "s_hi": 1.0, "s_vlo": 1.0, "count": 0},
        "journal": flow_journal(a=full_flow).to_dict(),
    }
    assert {k: v for k, v in new.items() if k != "flow_model"} == old


async def test_the_host_store_of_1_2_gets_the_additive_key(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock
) -> None:
    host = json.loads(FIXTURE.read_text())
    key = STOP_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {**host, "key": key}
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "stop_switch": PLUG}
    )
    await _setup(hass, entry)
    stop = entry.runtime_data.autostop
    assert _factors(stop.throttle) == (1.0, 1.0)
    stop.async_schedule_save()
    await stop.async_flush()
    saved = hass_storage[key]["data"]["throttle"]
    assert saved["flow_model"]["factors"] == {"s_lo": 1.0, "s_hi": 1.0, "s_vlo": 1.0, "count": 0}
    assert saved["flow_model"]["journal"]["entries"] == []
    assert saved["model"]["count"] == 0
    assert hass_storage[key]["data"]["journal"] == host["data"]["journal"]


@pytest.mark.parametrize("full_flow", FULL_FLOWS)
async def test_a_stored_flow_model_round_trips(
    hass: HomeAssistant, entry, tclock, full_flow: float
) -> None:
    throttle = await _filled(hass, entry, full_flow)
    entry.runtime_data.autostop.async_brew_stored(_brew(1, _entry(full_flow, 1.2, 0.8)))
    entry.runtime_data.autostop.async_brew_stored(_brew(2, _entry(full_flow, 1.1, 1.3)))
    stored = copy.deepcopy(throttle.to_store())
    assert len(stored["flow_model"]["journal"]["entries"]) == 2
    factors = _factors(throttle)
    throttle.flow_factors = FlowFactors()
    throttle.flow_journal = flow_journal(a=full_flow)
    throttle.load(copy.deepcopy(stored))
    assert _factors(throttle) == pytest.approx(factors)
    assert throttle.to_store() == stored


async def test_factors_without_a_journal_are_kept(hass: HomeAssistant, entry, tclock) -> None:
    """A stored ``factors`` part without journal entries is the base of the journal."""
    throttle = await _filled(hass, entry, 6.0)
    data = _old_store(throttle)
    data["flow_model"] = {"factors": {"s_lo": 1.1, "s_hi": 0.9, "count": 3}}
    throttle.load(data)
    assert _factors(throttle) == (1.1, 0.9) and throttle.flow_factors.count == 3


@pytest.mark.parametrize(
    "garbage",
    [
        "junk", 5, None, [], {"factors": "x", "journal": 7},
        {"factors": {"s_lo": "a", "s_hi": None}, "journal": {"entries": "x"}},
        {"factors": {"s_lo": float("nan"), "s_hi": 1.0}, "journal": []},
        {"factors": [1.0, 1.0], "journal": {"base": 1, "entries": [3, "x"]}},
        {"factors": {"s_lo": True, "s_hi": False}, "journal": {"base": {}, "entries": {}}},
    ],
)
async def test_garbage_in_flow_model_falls_back_to_one(
    hass: HomeAssistant, entry, tclock, garbage: Any
) -> None:
    throttle = await _filled(hass, entry, 6.0)
    old = _old_store(throttle)
    throttle.flow_factors = FlowFactors(1.3, 0.7, 4)
    throttle.load({**copy.deepcopy(old), "flow_model": garbage})
    assert _factors(throttle) == (1.0, 1.0) and len(throttle.flow_journal) == 0
    assert throttle.journal.to_dict() == old["journal"] and throttle.last == old["last"]
    stored = throttle.to_store()
    assert {k: v for k, v in stored.items() if k != "flow_model"} == old
    assert stored["flow_model"]["factors"]["s_lo"] == 1.0


# -------------------------------------------------------------- diagnostics


@pytest.mark.parametrize("full_flow", FULL_FLOWS)
async def test_diagnostics_carry_the_flow_model(
    hass: HomeAssistant, entry, tclock, full_flow: float
) -> None:
    stop, throttle = await _station(hass, entry, full_flow)
    stop.async_brew_stored(_brew(1, _entry(full_flow, 1.2, 0.8)))
    diag = await async_get_config_entry_diagnostics(hass, entry)
    flow = diag["throttle"]["flow_model"]
    assert flow["params"]["a"] == full_flow
    assert {"slope", "gamma", "f_m", "f"} <= set(flow["params"])
    assert flow["factors"] == throttle.flow_factors.to_dict()
    assert flow["journal"]["samples"] == 1
    assert flow["journal"]["entries"][0]["brew_id"] == "brew-1"


async def test_diagnostics_without_full_flow(hass: HomeAssistant, entry, tclock) -> None:
    await _station(hass, entry, None)
    flow = (await async_get_config_entry_diagnostics(hass, entry))["throttle"]["flow_model"]
    assert flow["params"] is None and flow["journal"]["samples"] == 0
    assert flow["factors"] == {"s_lo": 1.0, "s_hi": 1.0, "s_vlo": 1.0, "count": 0}


# ------------------------------------------------- the third band (below 4 bar)


def _entry_vlo(a: float, ratio: float, secs: float = 6.0, weight: float = 0.0) -> dict:
    """A shot that ran only below 4 bar: ``weight`` is the share of the model flow that belongs to the
    middle factor (a tick between the first and the middle centre)."""
    unit = 0.3 * secs
    out = dict.fromkeys(FLOW_FIELDS_ALL, 0.0)
    out.update(vlo_q=unit, vlo_scale=ratio * a * unit, vlo_vq=unit * (1.0 - weight))
    return out


@pytest.mark.parametrize("a", FULL_FLOWS)
async def test_the_third_band_learns_from_a_stored_brew_and_is_journalled(
    hass: HomeAssistant, entry, tclock, a: float
) -> None:
    stop, throttle = await _station(hass, entry, a)
    brew = _brew(1, _entry_vlo(a, 1.2))
    stop.async_brew_stored(brew)
    # 1 + 0.25 * (1.2 - 1) in the lowest band only
    assert throttle.flow_factors.s_vlo == pytest.approx(1.05)
    assert _factors(throttle) == (1.0, 1.0)
    sample = throttle.flow_journal.entries[0]
    assert sample["brew_id"] == brew["id"] and sample["vlo_scale"] == pytest.approx(1.2 * a * 1.8)
    params = throttle.flow_params()
    assert params is not None and params.s_vlo == throttle.flow_factors.s_vlo
    # The brew taken out again removes its contribution (replay of the rest).
    assert stop.async_forget_brew(brew["id"], brew["start"]) is True
    assert throttle.flow_factors.s_vlo == 1.0 and len(throttle.flow_journal) == 0


async def test_the_third_band_follows_the_learning_switch_and_the_reset_button(
    hass: HomeAssistant, entry, tclock
) -> None:
    stop, throttle = await _station(hass, entry, 6.0, learning=False)
    stop.async_brew_stored(_brew(1, _entry_vlo(6.0, 1.2)))
    assert throttle.flow_factors.s_vlo == 1.0 and len(throttle.flow_journal) == 0
    throttle.set_learning(True)
    stop.async_brew_stored(_brew(2, _entry_vlo(6.0, 1.2)))
    assert throttle.flow_factors.s_vlo == pytest.approx(1.05)
    await hass.services.async_call("button", "press", {"entity_id": RESET}, blocking=True)
    await hass.async_block_till_done()
    assert throttle.flow_factors.s_vlo == 1.0 and len(throttle.flow_journal) == 0


async def test_a_store_of_the_two_band_build_loads_without_loss(
    hass: HomeAssistant, entry, tclock
) -> None:
    """The earlier 1.5.0b1 build stored ``s_lo``/``s_hi`` and journal entries with the six sample fields."""
    throttle = await _filled(hass, entry, 6.0)
    data = _old_store(throttle)
    entries = [
        {"brew_id": "b1", "start": "2026-12-01T08:00:00+00:00", "t": "2026-12-01T08:01:00+00:00",
         **_entry(6.0, 1.2, 0.8)},
        {"brew_id": "b2", "start": "2026-12-02T08:00:00+00:00", "t": "2026-12-02T08:01:00+00:00",
         **_entry(6.0, 1.1, 1.3)},
    ]
    expected = _replay(6.0, entries)
    data["flow_model"] = {
        "factors": {"s_lo": round(expected.s_lo, 5), "s_hi": round(expected.s_hi, 5), "count": 2},
        "journal": {"base": {"s_lo": 1.0, "s_hi": 1.0, "count": 0}, "entries": copy.deepcopy(entries)},
    }
    throttle.load(copy.deepcopy(data))
    assert len(throttle.flow_journal) == 2  # no entry dropped for the missing new fields
    assert _factors(throttle) == pytest.approx((expected.s_lo, expected.s_hi))
    assert throttle.flow_factors.s_vlo == 1.0
    # The learned values stay; a shot below 4 bar adds to them, and delete / replay keep both.
    throttle.set_full_flow(6.0)
    stop = entry.runtime_data.autostop
    stop.async_brew_stored(_brew(3, _entry_vlo(6.0, 1.2)))
    assert throttle.flow_factors.s_vlo == pytest.approx(1.05)
    assert _factors(throttle) == pytest.approx((expected.s_lo, expected.s_hi))
    assert stop.async_forget_brew("brew-3", "2026-12-03T08:00:00+00:00") is True
    assert throttle.flow_factors.s_vlo == 1.0
    assert _factors(throttle) == pytest.approx((expected.s_lo, expected.s_hi))
    saved = throttle.to_store()["flow_model"]
    assert saved["factors"]["s_vlo"] == 1.0 and len(saved["journal"]["entries"]) == 2


async def test_the_third_band_survives_a_save_and_reload(hass: HomeAssistant, entry, tclock) -> None:
    throttle = await _filled(hass, entry, 6.0)
    entry.runtime_data.autostop.async_brew_stored(_brew(1, _entry_vlo(6.0, 0.8)))
    stored = copy.deepcopy(throttle.to_store())
    vlo = throttle.flow_factors.s_vlo
    assert vlo == pytest.approx(0.95)
    throttle.flow_factors = FlowFactors()
    throttle.flow_journal = flow_journal(a=6.0)
    throttle.load(copy.deepcopy(stored))
    assert throttle.flow_factors.s_vlo == pytest.approx(vlo)
    assert throttle.to_store() == stored
