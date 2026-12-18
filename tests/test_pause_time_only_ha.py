"""A pause ends only by time (1.4.2b1): the import service and the store.

The import service drops the other exits of a pause; a stored profile with
such exits loads without them and is stored once again without them.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from test_profile_editor import _editor  # noqa: E402

from custom_components.coffee_assistant.const import DOMAIN, STOP_STORAGE_KEY  # noqa: E402

OLD = {
    "label": "Bloomy", "x_format": 2, "x_id": "u0000000bloom",
    "phases": [
        {"name": "Fill", "duration": 4, "pump": 100},
        {
            "name": "Bloom", "duration": 7, "pump": {"target": "pause"},
            "targets": [{"type": "volumetric", "operator": "gte", "value": 5}],
        },
        {"name": "Flow", "duration": 60, "pump": {"target": "flow", "flow": 2.0}},
    ],
}


async def _call(hass: HomeAssistant, service: str, data: dict[str, Any]) -> Any:
    response = await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )
    await hass.async_block_till_done()
    return response


async def test_import_service_drops_the_other_exits_of_a_pause(
    hass: HomeAssistant, hass_storage, entry, clock, hass_ws_client
) -> None:
    await _editor(hass, hass_storage, entry, hass_ws_client, user=[])
    library = entry.runtime_data.autostop.throttle.profiles.library
    data = {**copy.deepcopy(OLD), "label": "Imported"}
    data.pop("x_id")
    await _call(hass, "import_profile", {"profile": data})
    pause = library.get("Imported").phases[1]
    assert pause.pause and pause.duration == 7 and pause.targets == ()
    assert "targets" not in library.get("Imported").raw["phases"][1]
    # A pause without a time is refused by the import.
    bad = copy.deepcopy(data)
    bad["label"] = "NoTime"
    del bad["phases"][1]["duration"]
    with pytest.raises(Exception, match="a pause needs a time"):
        await _call(hass, "import_profile", {"profile": bad})
    assert library.get("NoTime") is None


async def test_stored_pause_with_exits_is_stored_once_without_them(
    hass: HomeAssistant, hass_storage, entry, clock, hass_ws_client, caplog,
    monkeypatch
) -> None:
    from test_recipes import _flush, _restart
    from custom_components.coffee_assistant.throttle import ThrottleControl

    # The fixture's own start dirties the store (pump minimum): leave only
    # the cleaned pause as a reason to write it.
    real_load = ThrottleControl.load

    def load(self, *args, **kw):
        out = real_load(self, *args, **kw)
        self.pump_min_reset = False
        return out

    monkeypatch.setattr(ThrottleControl, "load", load)

    broken = {
        "label": "NoTime", "x_format": 2, "x_id": "u00000000nota",
        "phases": [
            {"name": "Bloom", "pump": {"target": "pause"}},
            {"name": "Flow", "duration": 60, "pump": {"target": "flow", "flow": 2.0}},
        ],
    }
    await _editor(hass, hass_storage, entry, hass_ws_client, user=[OLD, broken])
    library = entry.runtime_data.autostop.throttle.profiles.library
    cleaned = library.get("Bloomy")
    assert cleaned.phases[1].pause and cleaned.phases[1].targets == ()
    assert cleaned.phases[1].duration == 7
    assert library.pause_cleaned is True
    # The invalid one is skipped, with its label and the reason in the log.
    assert library.get("NoTime") is None
    assert any(
        "NoTime" in r.message and "a pause needs a time" in r.message
        for r in caplog.records
    )
    assert entry.runtime_data.autostop._dirty is True  # to be stored once
    await _flush(hass, entry)
    key = STOP_STORAGE_KEY.format(entry.entry_id)
    stored = hass_storage[key]["data"]["throttle"]["profiles"]["user"]
    assert [p["label"] for p in stored] == ["Bloomy"]
    assert "targets" not in stored[0]["phases"][1] and stored[0]["phases"][1]["duration"] == 7
    # The second start has nothing to clean.
    await _restart(hass, entry)
    library = entry.runtime_data.autostop.throttle.profiles.library
    assert library.pause_cleaned is False
    assert entry.runtime_data.autostop._dirty is False
    assert library.get("Bloomy").phases[1].targets == ()
