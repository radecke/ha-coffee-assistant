"""Pump profiles with pressure (1.2.0a1) at the Home Assistant level.

Same harness as ``test_profiles_ha`` (scale frames on a controlled clock, a
fake pump ``number``); the pressure sensor is a plain ``sensor`` state
(derived fixture of ``test_pressure``, not live: decisions.md D1).
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import ServiceValidationError  # noqa: E402

from conftest import Clock  # noqa: E402
from custom_components.coffee_assistant.const import DOMAIN  # noqa: E402
from test_integration import OPTIONS, PLUG_ATTRS, Scale, _setup  # noqa: E402
from test_pressure import ATTRS, SENSOR  # noqa: E402
from test_profiles_ha import MINE, SELECT, _call, _tare, _tick, tclock  # noqa: E402, F401
from test_throttle_ha import PLUG, PUMP, Pump, _relay  # noqa: E402

PRESSURE_PROFILE = {
    "label": "Druck 6",
    "type": "pro",
    "phases": [
        {"name": "Hold", "duration": 40, "pump": {"target": "pressure", "pressure": 6, "flow": 3},
         "targets": [{"type": "volumetric", "operator": "gte", "value": 20}]},
    ],
}
LATE = {
    "label": "Mit Deckel",
    "type": "pro",
    "phases": [{"name": "A", "duration": 20, "pump": {"target": "flow", "flow": 2.0, "pressure": 7}}],
}


def _put_sensor(hass: HomeAssistant, value: float | str, unit: str = "bar") -> None:
    state = value if isinstance(value, str) else f"{value:.1f}"
    hass.states.async_set(SENSOR, state, dict(ATTRS, unit_of_measurement=unit))


async def _setup_p(
    hass: HomeAssistant, entry, *, sensor: bool = True, profile: str | None = None,
    mode: str = "throttle", pump_min: float = 0.0, **extra: Any,
) -> Any:
    options = dict(OPTIONS, stop_switch=PLUG, pump_power=PUMP, **extra)
    if sensor:
        options["pressure_sensor"] = SENSOR
        _put_sensor(hass, 0.0)
    hass.states.async_set(PLUG, "off", PLUG_ATTRS)
    hass.config_entries.async_update_entry(entry, options=options)
    await _setup(hass, entry)
    station = entry.runtime_data
    station.autostop.set_ratio(2.0)
    throttle = station.autostop.throttle
    throttle.set_pump_min(pump_min)
    throttle.set_mode(mode)
    if profile is not None:
        throttle.select_profile(profile)
    await hass.async_block_till_done()
    return station


def _options(hass: HomeAssistant) -> list[str]:
    return hass.states.get(SELECT).attributes["options"]


# ------------------------------------------------------ select and library


async def test_builtins_are_listed_and_selectable_only_with_a_sensor(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_p(hass, entry, sensor=False, mode="observe")
    assert "classic_9_bar" not in _options(hass) and "lever_9_6_bar" not in _options(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": SELECT, "option": "classic_9_bar"}, blocking=True
        )
    # The sensor is set up in the options (live, no reload): they appear.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "pressure_sensor": SENSOR}
    )
    _put_sensor(hass, 0.0)
    await hass.async_block_till_done()
    assert entry.runtime_data.pressure.active
    assert _options(hass)[:8] == [
        "standard", "soft_preinfusion", "blooming", "allonge", "lever", "target_time",
        "classic_9_bar", "lever_9_6_bar"]
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "classic_9_bar"}, blocking=True
    )
    assert hass.states.get(SELECT).state == "classic_9_bar"
    attrs = hass.states.get(SELECT).attributes
    assert attrs["pressure_sensor"] is True and attrs["max_pressure"] == 9.0
    assert "unavailable_profiles" not in attrs
    # The sensor goes (option cleared): the built-in that is active stays
    # listed (F10), the other one vanishes; after a switch it is hidden too.
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != "pressure_sensor"}
    )
    await hass.async_block_till_done()
    assert "classic_9_bar" in _options(hass) and "lever_9_6_bar" not in _options(hass)
    assert hass.states.get(SELECT).state == "classic_9_bar"
    assert "pressure_sensor" not in hass.states.get(SELECT).attributes
    assert hass.states.get(SELECT).attributes["unavailable_profiles"] == {
        "classic_9_bar": "needs_pressure_sensor"}
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "standard"}, blocking=True
    )
    assert "classic_9_bar" not in _options(hass)
    assert "unavailable_profiles" not in hass.states.get(SELECT).attributes
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": SELECT, "option": "classic_9_bar"},
            blocking=True,
        )


async def test_active_pressure_builtin_stays_listed_when_the_sensor_is_removed(
    hass: HomeAssistant, hass_ws_client, entry, tclock
) -> None:
    """F10 (D40): the sensor is removed while Lever 9->6 bar is active: it
    stays in the options, the state and ``unavailable_profiles`` (by option
    label) and in ``profile/list`` with ``unavailable``; after the user
    switches it is hidden again."""
    await _setup_p(hass, entry, mode="observe")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "lever_9_6_bar"}, blocking=True
    )
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != "pressure_sensor"}
    )
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state.state == "lever_9_6_bar"
    assert "lever_9_6_bar" in _options(hass) and "classic_9_bar" not in _options(hass)
    assert state.attributes["unavailable_profiles"] == {"lever_9_6_bar": "needs_pressure_sensor"}
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/profile/list"})
    listing = (await client.receive_json())["result"]["profiles"]
    by_id = {p["id"]: p for p in listing}
    assert by_id["lever_9_6_bar"]["unavailable"] == "needs_pressure_sensor"
    assert "classic_9_bar" not in by_id and "unavailable" not in by_id["standard"]
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "standard"}, blocking=True
    )
    await client.send_json({"id": 2, "type": f"{DOMAIN}/profile/list"})
    listing = (await client.receive_json())["result"]["profiles"]
    assert all(p["id"] not in ("lever_9_6_bar", "classic_9_bar") for p in listing)
    assert "lever_9_6_bar" not in _options(hass)


async def test_own_profile_with_pressure_stays_listed_but_is_locked_without_a_sensor(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_p(hass, entry, mode="observe")
    res = await _call(hass, "import_profile", {"profile": json.dumps(PRESSURE_PROFILE)})
    assert res["phases"] == 1
    await _call(hass, "import_profile", {"profile": LATE})
    await _call(hass, "import_profile", {"profile": {**MINE, "label": "Ohne"}})
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "Druck 6"}, blocking=True
    )
    # The sensor is taken away: the profile stays in the select with its reason in the attribute.
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != "pressure_sensor"}
    )
    await hass.async_block_till_done()
    options = _options(hass)
    assert "Druck 6" in options and "Mit Deckel" in options
    attrs = hass.states.get(SELECT).attributes
    ids = {p.label: p.id for p in entry.runtime_data.autostop.throttle.profiles.library.user}
    assert attrs["unavailable_profiles"] == {"Druck 6": "needs_pressure_sensor"}
    # A cap alone does not lock a profile; one without pressure never.
    for label in ("Ohne", "standard"):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": SELECT, "option": label}, blocking=True
        )
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            "select", "select_option", {"entity_id": SELECT, "option": "Druck 6"}, blocking=True
        )
    assert err.value.translation_key == "profile_needs_pressure"
    assert err.value.translation_placeholders == {"label": "Druck 6"}
    # The editor's list says it too.
    await _setup_editor_list(hass, entry, ids["Druck 6"])


async def _setup_editor_list(hass: HomeAssistant, entry, pid: str) -> None:
    from homeassistant.components.websocket_api import async_register_command  # noqa: F401

    station = entry.runtime_data
    from custom_components.coffee_assistant import profile_editor as pe

    unavailable = station.autostop.throttle.profiles.unavailable_profiles()
    assert unavailable == {pid: "needs_pressure_sensor"}
    summary = pe._summary(  # noqa: SLF001
        station.autostop.throttle.profiles.library.get(pid), "en", unavailable.get(pid)
    )
    assert summary["unavailable"] == "needs_pressure_sensor"
    plain = pe._summary(station.autostop.throttle.profiles.library.get("standard"), "en")  # noqa: SLF001
    assert "unavailable" not in plain


async def test_import_and_export_with_a_sensor_and_the_message_without(
    hass: HomeAssistant, entry, tclock
) -> None:
    await _setup_p(hass, entry, sensor=False, mode="observe")
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "import_profile", {"profile": PRESSURE_PROFILE})
    assert err.value.translation_key == "profile_invalid"
    assert "needs a pressure sensor" in err.value.translation_placeholders["error"]
    # A cap alone imports (it does not act without a sensor).
    assert (await _call(hass, "import_profile", {"profile": LATE}))["label"] == "Mit Deckel"
    # With a sensor: accepted, exported again as it came (round trip).
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "pressure_sensor": SENSOR}
    )
    _put_sensor(hass, 0.0)
    await hass.async_block_till_done()
    res = await _call(hass, "import_profile", {"profile": PRESSURE_PROFILE})
    assert res == {"label": "Druck 6", "replaced": False, "active": "standard", "phases": 1}
    out = await _call(hass, "export_profile", {"label": "Druck 6"})
    assert out["profile"]["phases"][0]["pump"] == {"target": "pressure", "pressure": 6, "flow": 3}
    again = dict(out["profile"], label="Druck 6b")
    assert (await _call(hass, "import_profile", {"profile": again}))["phases"] == 1
    # The pressure built-ins export too.
    out = await _call(hass, "export_profile", {"label": "classic_9_bar"})
    assert out["builtin"] is True and out["profile"]["phases"][1]["pump"]["pressure"] == 9
    # pumped / volumetric transitions stay refused.
    bad = {**PRESSURE_PROFILE, "label": "Pumped", "phases": [
        {"name": "x", "duration": 5, "pump": 50, "targets": [{"type": "pumped", "value": 20}]}]}
    with pytest.raises(ServiceValidationError):
        await _call(hass, "import_profile", {"profile": bad})


async def test_editor_validates_pressure_only_with_a_sensor(
    hass: HomeAssistant, hass_ws_client, entry, tclock
) -> None:
    station = await _setup_p(hass, entry, sensor=False, mode="observe")
    client = await hass_ws_client(hass)
    ids = iter(range(1, 100))

    async def validate(draft: dict) -> dict:
        await client.send_json(
            {"id": next(ids), "type": f"{DOMAIN}/profile/validate", "profile": draft}
        )
        return (await client.receive_json())["result"]

    result = await validate(PRESSURE_PROFILE)
    assert result["valid"] is False
    assert [(e["path"], e["code"]) for e in result["errors"]] == [("phases[0].pump", "stage2")]
    assert "needs a pressure sensor" in result["errors"][0]["message"]
    await client.send_json({"id": next(ids), "type": f"{DOMAIN}/profile/get", "profile": "standard"})
    res = (await client.receive_json())["result"]
    assert "pressure_sensor" not in res and "max_pressure" not in res  # nothing new without a sensor
    lim = res["limits"]
    assert (lim["pressure_min"], lim["pressure_max"], lim["pressure_step"]) == (0.1, 16.0, 0.1)
    assert lim["flow_max"] == 10.0
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "pressure_sensor": SENSOR, "max_pressure": 10.0}
    )
    _put_sensor(hass, 0.0)
    await hass.async_block_till_done()
    assert (await validate(PRESSURE_PROFILE))["valid"] is True
    await client.send_json(
        {"id": next(ids), "type": f"{DOMAIN}/profile/get", "profile": "classic_9_bar"}
    )
    res = (await client.receive_json())["result"]
    assert res["pressure_sensor"] is True and res["max_pressure"] == 10.0
    assert res["preview"]["phases"][1]["pressure"] == 9.0 and res["preview"]["phases"][1]["power"] is None
    assert "flow_limit" not in res["preview"]["phases"][0]  # none set: no key
    # Preview and save of a draft with a pressure phase (the editor's own save).
    await client.send_json(
        {"id": next(ids), "type": f"{DOMAIN}/profile/save", "profile": PRESSURE_PROFILE,
         "revision": None}
    )
    saved = (await client.receive_json())["result"]
    assert saved["saved"] is True and saved["pressure_sensor"] is True
    assert saved["preview"]["phases"][0]["pressure"] == 6.0
    assert saved["preview"]["phases"][0]["flow_limit"] == 3.0
    assert station.autostop.throttle.profiles.library.get("Druck 6") is not None
    await client.send_json({"id": next(ids), "type": f"{DOMAIN}/profile/list"})
    listing = (await client.receive_json())["result"]
    assert all("unavailable" not in p for p in listing["profiles"])  # the sensor works


async def test_websocket_profile_carries_pressure_only_with_a_sensor(
    hass: HomeAssistant, hass_ws_client, entry, tclock
) -> None:
    await _setup_p(hass, entry, sensor=False, mode="observe")
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/profile", "entity_id": SELECT})
    plain = (await client.receive_json())["result"]
    assert "pressure_sensor" not in plain and "unavailable" not in plain
    assert all(
        not {"pressure", "flow_limit", "pressure_cap"} & set(p) for p in plain["profile"]["phases"]
    ), "old phases carry no new key"
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "pressure_sensor": SENSOR}
    )
    _put_sensor(hass, 0.0)
    await hass.async_block_till_done()
    await client.send_json(
        {"id": 2, "type": f"{DOMAIN}/profile", "entity_id": SELECT, "label": "lever_9_6_bar"}
    )
    res = (await client.receive_json())["result"]
    assert res["pressure_sensor"] is True and res["max_pressure"] == 9.0
    assert [p["pressure"] for p in res["profile"]["phases"]] == [3.0, 9.0, 6.0]


# -------------------------------------------------------------------- runs


async def _drive(
    hass: HomeAssistant, scale: Scale, clock: Clock, pump: Pump, *, seconds: float,
    pressure, weight=lambda s: 0.0,
) -> None:
    """Frames at 10 Hz and the sensor between them; ``pressure(s, pump)`` is
    the sensor's value at shot time ``s`` (None: no new state)."""
    t0 = clock.t
    for _ in range(round(seconds * 10)):
        s = clock.t - t0
        value = pressure(s, pump)
        if value is not None:
            _put_sensor(hass, value)
            await asyncio.sleep(0)
        scale.run(0.1, round(weight(s), 1), 0.0)
        await hass.async_block_till_done(wait_background_tasks=True)


async def test_pressure_profile_runs_the_loop_through_the_pump(
    hass: HomeAssistant, entry, tclock
) -> None:
    """Classic 9 bar: the loop starts at its seed (not 100 %), follows the
    sensor events at once, takes the power down when the pressure is over the
    target and stores a record with its pressure phases."""
    station = await _setup_p(hass, entry, profile="classic_9_bar", pump_min=10.0)
    pump = Pump(hass, step=1.0)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None
    assert profiles.attributes()["last_outcome"] == "applied"
    seed = pump.calls[0]
    assert 10.0 < seed < 40.0, seed  # 20 % * 3/9 of the usable range above F, not 100 %

    def plant(s: float, p: Pump) -> float:
        # A puck: 2 bar at the seed power (the target is 3: the loop must raise
        # the power), proportional above (and below).
        return 2.0 * ((p.percent - 10.0) / (seed - 10.0)) if p.percent > 10.0 else 0.0

    n = len(pump.calls)
    await _drive(hass, scale, tclock, pump, seconds=4.0, pressure=plant)
    assert len(pump.calls) > n, "the loop acts on the sensor's events"
    # Over target (a dry-puck bump, 7 bar): the power goes down.
    before = pump.percent
    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=lambda s, p: 7.0)
    assert pump.percent < before
    low = pump.percent
    # The last phase is entered when the weight exit fires; the ratio target ends the shot.
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is None
    assert pump.calls[-1] == 100.0 and pump.percent == 100.0, (low, pump.calls[-3:])
    last = profiles.last_run.run
    assert last.pressure_phases and last.pressure_phases[0]["source"] == "seed"
    assert last.pressure_phases[0]["target"] == 3.0


async def test_profile_that_needs_pressure_is_not_run_without_a_working_sensor(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _setup_p(hass, entry, profile="classic_9_bar")
    pump = Pump(hass, step=1.0)
    profiles = station.autostop.throttle.profiles
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if k != "pressure_sensor"}
    )
    await hass.async_block_till_done()
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is None and pump.calls == []
    assert profiles.last_skip is not None and profiles.last_skip[1] == "pressure_unavailable"
    assert profiles.attributes()["last_outcome"] == "pressure_unavailable"
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert pump.percent == 100.0
    # A unit that cannot be converted is the same (inactive).
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "pressure_sensor": SENSOR}
    )
    _put_sensor(hass, "9.0", unit="dBm")
    await hass.async_block_till_done()
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is None and pump.calls == []


async def test_a_cap_alone_runs_without_the_cap_when_there_is_no_sensor(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _setup_p(hass, entry, sensor=False)
    await _call(hass, "import_profile", {"profile": LATE, "activate": True})
    pump = Pump(hass, step=1.0)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.current is not None and profiles.current.run.pressure_enabled is False
    await _tick(hass, tclock, profiles, 2.0)
    assert profiles.current is not None
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_sensor_lost_in_a_pressure_phase_freezes_the_power_and_is_recorded(
    hass: HomeAssistant, entry, tclock
) -> None:
    station = await _setup_p(hass, entry, profile="lever_9_6_bar")
    pump = Pump(hass, step=1.0)
    profiles = station.autostop.throttle.profiles
    scale = Scale(station, tclock)
    _tare(scale)
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    seed = pump.calls[0]

    def plant(s: float, p: Pump) -> float | None:
        return 3.0 * p.percent / seed if s < 3.0 else None  # silent from 3 s on

    await _drive(hass, scale, tclock, pump, seconds=3.0, pressure=plant)
    assert profiles.current is not None and not profiles.current.pressure_lost_t
    await _drive(hass, scale, tclock, pump, seconds=4.0, pressure=lambda s, p: None)
    run = profiles.current
    assert run is not None and run.pressure_lost_t is not None
    frozen = pump.percent
    await _drive(hass, scale, tclock, pump, seconds=5.0, pressure=lambda s, p: None)
    assert pump.percent == frozen, "the last power is held"
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert profiles.last_run.pressure_lost_t is not None
    assert profiles.last_run.run.pressure_lost


async def test_stored_brew_record_has_the_pressure_phases_and_the_loss(
    hass: HomeAssistant, entry, tclock
) -> None:
    """A whole shot with a brew behind the relay: the throttle record of the
    stored brew has ``pressure_phases`` and, after a loss,
    ``pressure_lost_shot_time``; the brew's pressure field ends at the last good value."""
    station = await _setup_p(hass, entry, profile="classic_9_bar", pump_min=0.0)
    pump = Pump(hass, step=1.0)
    scale = Scale(station, tclock)
    scale.weigh_dose(18.0)
    scale.station.async_set_brew_ready(True)
    t0 = tclock.t
    _relay(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    weight, started = 0.0, False
    from scale_sim import DeviceState

    for _ in range(300):
        s = tclock.t - t0
        if not started and s >= 0.6:
            scale.status(DeviceState.TIMING)
            scale.timer_start = tclock.t
            started = True
        if s >= 3.0:
            weight += 0.18
        if s < 8.0:
            _put_sensor(hass, min(3.0, s))
            await asyncio.sleep(0)
        scale.run(0.1, round(weight, 1), 1.8 if s >= 3.0 else 0.0)
        await hass.async_block_till_done(wait_background_tasks=True)
    scale.frozen = scale.timer()
    scale.run(5, weight + 0.4)
    scale.status(DeviceState.TIMER_PAUSE)
    scale.timer_start = None
    scale.frozen = None
    scale.run(1, weight + 0.4)
    _relay(hass, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    brew = station.brews.last
    assert brew is not None
    record = brew["throttle"]
    assert record["pressure_phases"][0] == {
        "phase": 0, "target": 3.0, "start_power": pytest.approx(6.7, abs=0.1), "source": "seed"}
    assert 7.0 <= record["pressure_lost_shot_time"] <= 12.0
    # The sensor is silent but shows a number: the control freezes (above), the
    # stored curve holds the last value to the end of the brew (D6).
    assert "pressure_lost" not in brew
    assert max(p[0] for p in brew["pressure"]) >= brew["duration"] - 0.5
    held = [p[1] for p in brew["pressure"] if p[0] > 8.0]
    assert held and set(held) == {3.0}
    assert pump.calls
