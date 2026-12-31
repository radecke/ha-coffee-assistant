"""1.6.0: random sequences on the brew history, compared with a model: no brew,
rating, counter or curve is lost over flushes, reloads and restarts, also with
failing and slow writes."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
from datetime import datetime
import random
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.const import (  # noqa: E402
    EVENT_HOMEASSISTANT_FINAL_WRITE,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import CoreState, HomeAssistant  # noqa: E402
from homeassistant.helpers.storage import Store  # noqa: E402
from homeassistant.util.file import WriteError  # noqa: E402

from test_brew_history import _old_brew, _result, _seed  # noqa: E402
from test_integration import _setup  # noqa: E402

HANDOVER = "coffee_assistant_brew_handover"
STEPS = 45
# add, rate, exclude, delete, continue, flush, wait, reload, stop of Home Assistant
OPERATIONS = "aaarreddufffsllR"


async def _restart(hass: HomeAssistant, entry: Any) -> None:
    hass.set_state(CoreState.stopping)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    hass.set_state(CoreState.final_write)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    hass.data.pop(HANDOVER, None)  # a new process has no memory
    hass.set_state(CoreState.running)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("seed", range(12))
async def test_random_sequence_loses_nothing(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, clock, seed: int
) -> None:
    rnd = random.Random(seed)
    _seed(hass_storage, entry, [_old_brew(n) for n in range(12)])
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    config = {"fail": 0.0, "slow": 0.0}
    original = Store._async_write_data

    async def _write(self: Store, data: dict) -> None:
        if "coffee_assistant.brew_" in self.key:
            if config["slow"]:
                if "data_func" in data:
                    data["data"] = data.pop("data_func")()
                data = copy.deepcopy(data)
                await asyncio.sleep(rnd.random() * config["slow"])
            if rnd.random() < config["fail"]:
                raise rnd.choice([WriteError, OSError])("write failed")
        await original(self, data)

    def history():
        return entry.runtime_data.brews

    # brew id -> (grade, not evaluated)
    model: dict[str, tuple[int | None, bool]] = {b["id"]: (None, False) for b in history().brews}
    added: set[str] = set()
    count = history().brew_count
    done: list[str] = []

    def _check() -> None:
        ids = [b["id"] for b in history().brews]
        assert sorted(ids) == sorted(model), done
        assert history().brew_count == count, done
        for brew_id, expected in model.items():
            brew = history().get(brew_id)
            grade = (brew.get("rating") or {}).get("overall")
            assert (grade, bool(brew.get("excluded"))) == expected, (brew_id, done)

    with patch.object(Store, "_async_write_data", _write):
        for step in range(STEPS):
            config["fail"] = rnd.choice([0, 0, 0.4, 1])
            config["slow"] = rnd.choice([0, 0, 0.02])
            op = rnd.choice(OPERATIONS)
            done.append(f"{op}{config['fail']}/{config['slow']}")
            brew_id = rnd.choice(list(model)) if model else None
            if op == "a":
                start = clock.t + (step + 1) * rnd.choice([100, 900_000])
                brew = history().async_add_result(
                    _result(start), facts={"secured": True, "end": None}
                )
                model[brew["id"]] = (None, False)
                added.add(brew["id"])
                count += 1
            elif op == "r" and brew_id:
                grade = rnd.randint(1, 9)
                history().async_rate(brew_id, {"overall": grade}, set_rating=True)
                model[brew_id] = (grade, model[brew_id][1])
            elif op == "e" and brew_id:
                excluded = rnd.random() < 0.5
                history().async_rate(brew_id, excluded=excluded)
                model[brew_id] = (model[brew_id][0], excluded)
            elif op == "d" and brew_id:
                history().async_delete(brew_id)
                del model[brew_id]
            elif op == "u" and history().last and history().last["id"] in added:
                start = datetime.fromisoformat(history().last["start"]).timestamp()
                history().async_add_result(dataclasses.replace(_result(start), updated=True))
            elif op == "f":
                await history().async_flush()
            elif op == "s" and rnd.random() < 0.1:
                await asyncio.sleep(1.02)  # past a delayed save
            elif op == "l":
                assert await hass.config_entries.async_reload(entry.entry_id)
                _check()
            elif op == "R":
                config["fail"] = 0
                await _restart(hass, entry)
                _check()
            if rnd.random() < 0.5:
                await asyncio.sleep(0)
        config.update(fail=0, slow=0)
        await _restart(hass, entry)
        _check()
        for brew in history().brews:
            assert await history().async_curves(brew), (brew["id"], done)
