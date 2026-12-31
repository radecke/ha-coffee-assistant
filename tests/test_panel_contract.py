"""What the analysis panel reads, taken from the real websocket commands.

``fixtures/panel_contract.json`` holds real answers of ``brew_index``,
``brew_curves``, ``brew``, ``brew_update`` and a ``subscribe_brews`` message
for brews recorded by the tests (an older store, pump control, a pressure
sensor, a pour-over). ``panel_contract_test.mjs`` renders the panel from that
file; here every answer must still have the fields and types the file has, so
a renamed or retyped field fails. After an intended change:
``PANEL_CONTRACT_WRITE=1 pytest tests/test_panel_contract.py``, then run the
node test.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from scale_sim import DeviceState  # noqa: E402
from test_brew_history import _old_brew, _seed, _ws  # noqa: E402
from test_integration import Scale, _setup, mock_plug  # noqa: E402
from test_pourover_brew import _run_one_and_done, _setup_station  # noqa: E402
from test_pressure_profiles_ha import _drive, _setup_p  # noqa: E402
from test_recipes import _eid, _select  # noqa: E402
from test_throttle_ha import Pump, _relay, _setup_throttle, _shot, tclock  # noqa: E402, F401

FIXTURES = Path(__file__).parent / "fixtures"
CONTRACT = FIXTURES / "panel_contract.json"


def _recorded(name: str, brew_id: str, start: str) -> dict[str, Any]:
    """A recorded shot as a 1.5.0 store holds it."""
    brew = json.loads((FIXTURES / name).read_text())
    return {**brew, "id": brew_id, "start": start, "bean": "Recorded Bean", "recipe": "Recorded"}


async def _answers(hass: HomeAssistant, entry: Any, client: Any) -> dict[str, Any]:
    stations = (await _ws(client, type=f"{DOMAIN}/stations"))["result"]
    index = (await _ws(client, type=f"{DOMAIN}/brew_index"))["result"]
    ids = [row["id"] for row in index["rows"]]
    curves = (await _ws(client, type=f"{DOMAIN}/brew_curves", brew_ids=ids))["result"]
    brews = {
        i: (await _ws(client, type=f"{DOMAIN}/brew", brew_id=i))["result"]["brew"] for i in ids
    }
    listing = (await _ws(client, type=f"{DOMAIN}/brews", limit=1))["result"]
    assert (await _ws(client, type=f"{DOMAIN}/subscribe_brews"))["success"]
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/brew_update", "brew_id": ids[0],
            "rating": {"overall": 7, "tastes": ["sweet"], "flavor": 6, "note": "n"},
        }
    )
    first, second = await client.receive_json(), await client.receive_json()
    update, event = (first, second) if first["type"] == "result" else (second, first)
    index["rows"][0] = update["result"]["row"]
    text = json.dumps(
        {
            "stations": stations, "index": index, "curves": curves, "brews": brews,
            "listing": {k: v for k, v in listing.items() if k != "brews"},
            "update": update["result"], "message": event["event"],
        }
    )
    return json.loads(text.replace(entry.entry_id, "entry"))


def _shape(value: Any, into: dict[str, set[str]], path: str) -> None:
    """Every field path with the JSON types found there."""
    if isinstance(value, dict):
        into.setdefault(path, set()).add("object")
        for key, item in value.items():
            # brew ids and profile versions are the keys of these maps
            name = "*" if path.endswith((".curves.curves", ".brews", ".index.profiles")) else key
            _shape(item, into, f"{path}.{name}")
    elif isinstance(value, list):
        into.setdefault(path, set()).add("array")
        for item in value:
            _shape(item, into, f"{path}[]")
    else:
        kind = (
            "null" if value is None else "bool" if isinstance(value, bool)
            else "number" if isinstance(value, (int, float)) else "string"
        )
        into.setdefault(path, set()).add(kind)


def _shapes(scenario: str, answers: dict[str, Any]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    _shape(answers, out, scenario)
    # the stored profile definitions are not read by the panel
    return {path: kinds for path, kinds in out.items() if ".profiles." not in path}


def _check(scenario: str, answers: dict[str, Any]) -> None:
    if os.environ.get("PANEL_CONTRACT_WRITE"):
        stored = json.loads(CONTRACT.read_text()) if CONTRACT.exists() else {}
        stored[scenario] = answers
        CONTRACT.write_text(json.dumps(dict(sorted(stored.items())), separators=(",", ":")) + "\n")
        return
    expected = json.loads(CONTRACT.read_text())[scenario]
    assert _shapes(scenario, answers) == _shapes(scenario, expected)


async def test_an_older_store_with_recorded_shots(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, hass_ws_client
) -> None:
    _seed(
        hass_storage,
        entry,
        [
            _old_brew(0),
            _recorded("golden_brew_1_1_3.json", "old-throttle", "2026-12-01T08:00:00+00:00"),
            _recorded("brew_espresso_2026-12-13.json", "old-pressure", "2026-12-13T08:00:00+00:00"),
        ],
    )
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    _check("older", await _answers(hass, entry, await hass_ws_client(hass)))


async def test_espresso_with_pump_control(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    await _setup_throttle(hass, entry)
    mock_plug(hass)
    await _shot(hass, Scale(entry.runtime_data, tclock), tclock, pump=Pump(hass, step=2.0))
    _check("pump", await _answers(hass, entry, await hass_ws_client(hass)))


async def test_espresso_with_pressure(
    hass: HomeAssistant, entry, tclock, hass_ws_client  # noqa: F811
) -> None:
    station = await _setup_p(hass, entry, profile="classic_9_bar", pump_min=0.0)
    pump = Pump(hass, step=1.0)
    scale = Scale(station, tclock)
    scale.weigh_dose(18.0)
    station.async_set_brew_ready(True)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    scale.status(DeviceState.TIMING)
    scale.timer_start = tclock.t
    await _drive(
        hass, scale, tclock, pump, seconds=25, pressure=lambda s, p: min(8.0, s),
        weight=lambda s: max(0.0, s - 5) * 1.5,
    )
    scale.frozen = scale.timer()
    scale.status(DeviceState.TIMER_PAUSE)
    scale.run(8, 31.0)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    _check("pressure", await _answers(hass, entry, await hass_ws_client(hass)))


async def test_a_pour_over(hass: HomeAssistant, entry, clock, hass_ws_client) -> None:
    station = await _setup_station(hass, entry, recipe=None)
    recipes = station.autostop.recipes
    await _select(hass, _eid(hass, "select", "pump_profile"), "One and Done")
    saved, _ = recipes.save("Morning Pour")
    recipes.select(saved["id"])
    await _run_one_and_done(clock, station)
    _check("pourover", await _answers(hass, entry, await hass_ws_client(hass)))
