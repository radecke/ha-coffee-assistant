"""A brew history written by 1.0.1 (``tests/fixtures/brews_store_1.0.1.json``:
the store's structure from ``git show v1.0.1:.../brews.py`` - ids, keys, the
metrics from that version's ``brew_metrics``; no pour-over key, no ``method``)
loads in this version unchanged, and the brew event of an espresso brew keeps
its values (V4)."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_pourover_brew import _events  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant.brew import BrewResult  # noqa: E402
from custom_components.coffee_assistant.const import STORAGE_KEY  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "brews_store_1.0.1.json").read_text())

# The keys of the event in 1.0.1 (``git show v1.0.1:.../brews.py``).
EVENT_1_0_1 = {
    "entry_id", "device_id", "brew_id", "start", "dose", "dose_source", "yield",
    "ratio", "duration", "bean", "recipe", "recipe_modified", "grind", "grind_step",
    "target", "target_source", "metrics", "relay_offset", "first_drop_shot",
    "shot_time", "since_last_relay_off", "throttle", "updated",
}
# Added since: the pour-over keys, for an espresso brew empty or "espresso".
EVENT_ADDED = {"profile", "method", "temperature", "time_window", "pours"}


async def _load(hass: HomeAssistant, hass_storage: dict[str, Any], entry):
    key = STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {
        "version": FIXTURE["version"],
        "minor_version": FIXTURE["minor_version"],
        "key": key,
        "data": json.loads(json.dumps(FIXTURE["data"])),
    }
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.brews


async def test_a_store_of_1_0_1_loads_with_its_brews_and_totals(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    history = await _load(hass, hass_storage, entry)
    stored = FIXTURE["data"]["brews"]
    assert [b["id"] for b in history.brews] == [b["id"] for b in stored]
    assert history.brew_count == 7 and history.coffee_total == 120.5
    for brew, original in zip(history.brews, stored):
        for field in ("start", "duration", "dose", "dose_source", "yield", "ratio",
                      "bean", "recipe", "profile"):
            assert brew[field] == original[field], (brew["id"], field)
        assert brew.get("method") in (None, "espresso")  # not a pour-over brew
    # A brew without stored metrics gets them computed (as in 1.0.1).
    assert history.brews[2]["metrics"]["first_drop"] == 3.3
    assert history.brews[1]["grind"] == 17.5 and history.brews[1]["recipe_modified"] is True
    assert history.brews[2]["switch_latency_unknown"] is True


async def test_a_loaded_brew_counts_as_espresso_for_the_pour_over_update(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    history = await _load(hass, hass_storage, entry)
    brew = history.brews[0]
    ended = {"start": datetime.fromisoformat(brew["start"]).timestamp(), "duration": 40.0,
             "water": 60.0, "profile": [[0.0, 0.0, 0.0]], "pours": []}
    assert history.async_update_pourover(ended) is None  # an espresso brew is never taken
    assert history.brews[0]["yield"] == 38.2


async def test_the_event_of_an_espresso_brew_keeps_its_values(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    history = await _load(hass, hass_storage, entry)
    events = _events(hass)
    start = datetime(2026, 11, 20, 7, 0, 0, tzinfo=UTC).timestamp()
    profile = [(0.0, 0.0, 0.0), (10.0, 10.0, 1.5), (28.0, 36.0, 1.9)]
    brew = history.async_add_result(
        BrewResult(start=start, duration=28.0, dose=18.0, yield_g=36.0, profile=profile),
        bean="House Blend",
    )
    await hass.async_block_till_done()
    assert history.brew_count == 8 and history.coffee_total == 138.5
    event = events[-1]
    assert set(event) == EVENT_1_0_1 | EVENT_ADDED
    assert event["brew_id"] == brew["id"] and event["updated"] is False
    assert (event["dose"], event["yield"], event["ratio"], event["duration"]) == (
        18.0, 36.0, 2.0, 28.0)
    assert event["bean"] == "House Blend" and event["dose_source"] == "auto"
    assert event["method"] == "espresso"
    assert event["profile"] is None and event["pours"] is None
    assert event["temperature"] is None and event["time_window"] is None
    # An espresso brew of 1.0.1 that is continued: replaced, count unchanged.
    old = history.brews[0]
    again = history.async_add_result(
        BrewResult(
            start=datetime.fromisoformat(old["start"]).timestamp(), duration=30.0,
            dose=18.0, yield_g=40.0, profile=profile, updated=True,
        )
    )
    await hass.async_block_till_done()
    assert again["id"] == old["id"] and history.brew_count == 8
    assert events[-1]["updated"] is True and events[-1]["method"] == "espresso"
