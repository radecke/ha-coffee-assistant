"""Diagnostics of a coffee station."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import machine_switch_kind
from .profiles import manual_stop
from .recipes import dose_config, grind_config
from .station import CoffeeConfigEntry

LAST_BREWS = 5
# Shot timing of the last brews with their profiles: enough to backtest the
# shot-time prediction without a copy of the store (0.6.0).
TIMING_BREWS = 10


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CoffeeConfigEntry
) -> dict[str, Any]:
    """Options, stop model, last auto-stop result, device, beans, brews."""
    station = entry.runtime_data
    autostop = station.autostop
    tracker = station.brew_tracker
    model = autostop.model
    source = station.source
    caps = source.capabilities
    options = dict(entry.options)
    # The beans in the options are the old stock of v1.0.x and 1.1.0b1-b3, kept
    # for the way back and read once (D400, D402): named so, not mistaken for
    # the beans in use (``beans`` below, from the bean store).
    legacy_beans = options.pop("beans", None)
    timing = [
        await station.brews.async_full(brew)
        for brew in station.brews.brews[::-1][:TIMING_BREWS]
    ]
    return {
        "entry": {
            "title": entry.title,
            "options": options,
            **({"beans_legacy_options": legacy_beans} if legacy_beans is not None else {}),
        },
        # The Brew switch: a brew runs, and how it started (switch | timer).
        "brew_switch": {
            "running": station.brew_running,
            "start_source": station.brew_start_source,
            "tracker_state": str(station.brew_tracker.state),
        },
        "scale": {
            "mode": source.mode,
            "basic_mode": station.basic_mode,
            "basic": source.provider.diagnostics()
            if station.basic_mode and source.provider is not None
            else None,
            "source_state": str(source.state),
            "connected": station.connected,
            "capabilities": None
            if caps is None
            else {
                "timer_count": caps.timer_count,
                "timer_state": caps.timer_state,
                "tare": caps.tare,
                "flow": caps.flow,
                "auto_stop_timing": caps.auto_stop_timing,
            },
        },
        "brew_tracker": {"state": tracker.state, "brew_ready": station.brew_ready},
        "auto_stop": {
            "enabled": autostop.enabled,
            # 1.0.0b4: the shot's profile is stopped by hand (own profile
            # without a stop exit in its last phase): no target at all.
            "stop_by_hand": manual_stop(autostop.stop_profile()),
            "stop_switch": autostop.switch_entity,
            "stop_switch_type": machine_switch_kind(station.config_entry.options),
            "steam_switch": autostop.steam_entity,
            "settings": autostop.settings(),
            "active_bean": autostop.active_bean_name,
            "model": {
                "tau": model.tau,
                "c": model.c,
                "p": model.p,
                "count": model.count,
            },
            "journal": {
                "samples": len(autostop.journal),
                "base_count": autostop.journal.base.count,
                "entries": autostop.journal.entries,
            },
            "last": autostop.last,
            "switch_latency": {
                "last": autostop.last_switch_latency,
                "nominal": autostop.nominal_switch_latency,
                **autostop.latencies.to_dict(),
            },
        },
        "throttle": _throttle(station),
        # Pressure sensor (1.2.0a1): the two options and the sensor's state.
        "pressure": station.pressure.diagnostics(),
        "beans": autostop.beans,
        # Their runtime state as stored by the integration (0.8.0b2); the
        # definitions are in the same bean store (``beans`` above), not in
        # entry.options.
        "bean_states": autostop.bean_states,
        # Recipes (0.9.0): all of them (names, bean and profile ids, values),
        # the chosen one and where the settings differ from it.
        "recipes": {
            "recipes": autostop.recipes.recipes,
            "active": autostop.recipes.active_id,
            "modified_fields": autostop.recipes.modified_fields(),
            # 1.0.0b5: the current grind setting (None: not set) and the
            # range and step from the options.
            "grind": autostop.recipes.grind,
            "grind_config": list(grind_config(entry.options)),
            # 1.0.0b8: the dose set for brews without a weighed dose (None:
            # not set) and its range and step.
            "dose": autostop.recipes.dose,
            "dose_config": list(dose_config(entry.options)),
        },
        "brews": {
            "brew_count": station.brews.brew_count,
            "coffee_total": round(station.brews.coffee_total, 1),
            # The note of a rating is the user's own text: not included.
            "last": [
                {
                    **brew,
                    "rating": brew["rating"] and {**brew["rating"], "note": None},
                }
                for brew in station.brews.summaries(LAST_BREWS)
            ],
            "shot_timing": [
                {
                    "start": brew.get("start"),
                    "duration": brew.get("duration"),
                    "yield": brew.get("yield"),
                    "target": brew.get("target"),
                    "first_drop": (brew.get("metrics") or {}).get("first_drop"),
                    "relay_offset": brew.get("relay_offset"),
                    "first_drop_shot": brew.get("first_drop_shot"),
                    "shot_time": brew.get("shot_time"),
                    "since_last_relay_off": brew.get("since_last_relay_off"),
                    "throttle": brew.get("throttle"),
                    "profile": brew.get("profile"),
                }
                for brew in timing
            ],
        },
    }


def _throttle(station: Any) -> dict[str, Any]:
    throttle = station.autostop.throttle
    pump = throttle.pump_entity
    state = station.hass.states.get(pump) if pump else None
    return {
        "pump_entity": pump,
        "pump_state": None
        if state is None
        else {
            "state": state.state,
            "min": state.attributes.get("min"),
            "max": state.attributes.get("max"),
            "step": state.attributes.get("step"),
        },
        "settings": throttle.to_store()["settings"],
        "effective_target_time": throttle.effective_target_time(),
        "model": throttle.model.to_dict(),
        # Where the exponent starts, and why a flow at 50 % is not used.
        "start_exponent": {
            "flow_at_50": throttle.half_flow,
            "value": throttle.start_gamma()[0],
            "ignored_because": throttle.start_gamma()[1],
            # True: kept samples learned from another start decide; Reset starts
            # from ``value``. None: their start is not known.
            "applies_after_reset": throttle.start_after_reset,
        },
        "journal": {
            "samples": len(throttle.journal),
            "base_count": throttle.journal.base.count,
            "entries": throttle.journal.entries,
        },
        # 1.5.0b1 (decision 0089): the pump flow model (the setting *Flow at
        # 100 %*, the learned band factors and their journal).
        "flow_model": {
            "params": None if throttle.flow_params() is None else {
                "a": throttle.flow_params().a,
                "slope": throttle.flow_params().slope,
                "gamma": throttle.flow_params().gamma,
                "f_m": throttle.flow_params().f_m,
                "f": throttle.flow_params().f,
            },
            "factors": throttle.flow_factors.to_dict(),
            "journal": {
                "samples": len(throttle.flow_journal),
                "entries": throttle.flow_journal.entries,
            },
        },
        "prediction_exponent": {
            "value": throttle.prediction_exponent,
            "samples": throttle.exponent.to_list(),
            "throttled_samples": throttle.exponent_throttled.to_list(),
            "recent": throttle.exponent_recent,
        },
        "last": throttle.last,
        "last_relay_off": throttle.last_relay_off,
        "throttled_deviations": station.autostop.throttled_deviations,
        # Pump profiles (0.7.0): only the active label and the count of
        # imported profiles (their contents are the user's).
        "profiles": {
            "active": throttle.profiles.active.label,
            "active_id": throttle.profiles.active.id,
            "user_profiles": len(throttle.profiles.library.user),
        },
    }

