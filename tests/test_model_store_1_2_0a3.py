"""The additive learning fields of 1.2.0a3 (flow lag, throttle dead time, the
pressure map) survive a save and a reload of the stop store, also with a pump
minimum set (the stored ``model`` is then the journal's replay in physical %)."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant.const import STOP_STORAGE_KEY  # noqa: E402
from test_device_mode import flush_store_delay  # noqa: E402
from test_profiles_ha import _setup_profiles  # noqa: E402
from test_throttle_ha import tclock  # noqa: E402,F401


@pytest.mark.parametrize("pump_min", [0.0, 10.0])
async def test_measured_fields_round_trip(
    hass: HomeAssistant, hass_storage: dict[str, Any], entry, tclock, pump_min: float
) -> None:
    await _setup_profiles(hass, entry, pump_min=pump_min)
    throttle = entry.runtime_data.autostop.throttle
    for delay in (0.9, 1.1, 1.0):
        throttle.model.learn_flow_delay(delay)
    throttle.model.learn_dead_time(1.2)
    throttle.model.learn_pressure_pair(42.0, 8.9)
    throttle.autostop.async_schedule_save()
    await hass.async_block_till_done()
    await flush_store_delay(hass)
    stored = hass_storage[STOP_STORAGE_KEY.format(entry.entry_id)]["data"]["throttle"]["model"]
    assert stored["flow_delays"] == [0.9, 1.1, 1.0]
    assert stored["dead_time"] == 1.2 and stored["pressure_pair"] == [42.0, 8.9]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    model = entry.runtime_data.autostop.throttle.model
    assert model.flow_delays == [0.9, 1.1, 1.0] and model.dead_time == 1.2
    assert model.pressure_pair == (42.0, 8.9)
    # A refit (the pump minimum changed) keeps them too.
    entry.runtime_data.autostop.throttle.refit()
    assert entry.runtime_data.autostop.throttle.model.pressure_pair == (42.0, 8.9)
