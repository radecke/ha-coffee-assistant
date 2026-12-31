"""Pressure sensor option empty: a stored brew is bit-identical to 1.1.3.

``fixtures/golden_brew_1_1_3.json`` is the brew record (without its random
id) that release 1.1.3 (0942169) stores for the shot below; the same shot
with this code and no pressure sensor must store exactly the same record.
Regenerate it only from a tree without pressure code:
``GOLDEN_WRITE=1 python -m pytest tests/test_pressure_golden.py``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_integration import Scale, _setup  # noqa: E402

GOLDEN = Path(__file__).parent / "fixtures" / "golden_brew_1_1_3.json"


async def _record(hass: HomeAssistant, entry, clock) -> dict:
    await _setup(hass, entry)
    scale = Scale(entry.runtime_data, clock)
    scale.weigh_dose(18.0)
    scale.shot()
    await hass.async_block_till_done()
    brew = entry.runtime_data.brews.last
    assert brew is not None
    return {k: v for k, v in brew.items() if k != "id"}


async def test_brew_without_pressure_sensor_is_identical_to_1_1_3(
    hass: HomeAssistant, entry, clock
) -> None:
    record = await _record(hass, entry, clock)
    record = json.loads(json.dumps(record))
    if os.environ.get("GOLDEN_WRITE"):
        GOLDEN.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
        return
    # 1.2.0a6 adds ``recipe_id`` (None without a recipe): the only change.
    assert record.pop("recipe_id", "missing") is None
    # 1.6.0 adds ``analysis`` (the values kept for the analysis).
    record.pop("analysis")
    assert record == json.loads(GOLDEN.read_text())
    assert not {"pressure", "pressure_lost"} & set(record)
    assert set(record["metrics"]) == {"first_drop", "peak_flow", "mean_flow", "flow_cv"}
