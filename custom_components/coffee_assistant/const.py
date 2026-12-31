"""Constants for the Coffee Assistant integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Final

DOMAIN: Final = "coffee_assistant"

# Brew detection options (keys in config entry options) and defaults.
CONF_TAIL_SECONDS: Final = "tail_seconds"
CONF_MIN_DURATION: Final = "min_duration"
CONF_MIN_YIELD: Final = "min_yield"
CONF_DOSE_MIN: Final = "dose_min"
CONF_DOSE_MAX: Final = "dose_max"
CONF_STABILITY_TOLERANCE: Final = "stability_tolerance"
CONF_STABILITY_SECONDS: Final = "stability_seconds"
CONF_DOSE_LOOKBACK: Final = "dose_lookback_minutes"
# Adaptive stop: switch turned off when the target is reached (none =
# feature off). Not a brew threshold, so not in DEFAULT_OPTIONS.
CONF_STOP_SWITCH: Final = "stop_switch"
# Pump throttle (0.6.0): number entity (0-100 %) that sets the pump power
# (e.g. an ESPHome PSM dimmer); none = the throttle can only observe.
CONF_PUMP_POWER: Final = "pump_power"
# Steam switch (1.3.0): a switch turned on at the end of a brew whose recipe
# has "heat for steam after brew" on (none = feature off, no recipe field).
CONF_STEAM_SWITCH: Final = "steam_switch"
# Kind of the machine switch (onboarding): ``relay`` = a relay in the brew
# circuit that starts and stops the brew (the Brew switch turns it on, the
# auto-stop and pump profiles use it); ``socket`` = a smart plug that can only
# stop (the Brew switch never switches it, no pump profile, no pump power).
# A station with a switch and no stored kind is a relay (stations from before
# the option existed); the kind is read through ``machine_switch_kind``.
CONF_STOP_SWITCH_TYPE: Final = "stop_switch_type"
SWITCH_TYPE_RELAY: Final = "relay"
SWITCH_TYPE_SOCKET: Final = "socket"
SWITCH_TYPES: Final = (SWITCH_TYPE_RELAY, SWITCH_TYPE_SOCKET)
# Start values of the pump settings, entered in the setup step ``pump``. Taken
# over once into the store when a station is set up; from then on the number
# entities (the store) decide, never these options.
CONF_PUMP_MIN_START: Final = "pump_min_start"
CONF_FULL_FLOW_START: Final = "full_flow_start"
CONF_REST_FLOW_START: Final = "rest_flow_start"
CONF_HALF_FLOW_START: Final = "half_flow_start"


def machine_switch_kind(options: Any) -> str | None:
    """``relay`` or ``socket`` for a station with a machine switch, None
    without one. No (or an unknown) stored kind: relay, the behavior before
    the option existed."""
    if not options.get(CONF_STOP_SWITCH):
        return None
    kind = options.get(CONF_STOP_SWITCH_TYPE)
    return kind if kind in SWITCH_TYPES else SWITCH_TYPE_RELAY


def wants_pump_entities(options: Any) -> bool:
    """The pump entities exist only with a relay (a plug cannot start the
    pump or follow a profile)."""
    return machine_switch_kind(options) == SWITCH_TYPE_RELAY
# Pump entities (onboarding): only a station with a machine switch gets them
# (the switch is the pump relay, so without it they have no effect). Keys of
# the entities by platform; the ``unique_id`` is ``<entry_id>_<key>``.
PUMP_ENTITY_KEYS: Final = {
    "select": ("throttle_mode",),
    "number": (
        "target_shot_time",
        "throttle_floor",
        "standard_pump_power",
        "allonge_flow",
        "full_flow",
        "half_flow",
        "rest_flow",
    ),
    "sensor": (
        "predicted_shot_time",
        "last_pump_power",
        "throttle_power_exponent",
        "throttle_samples",
    ),
    "switch": ("throttle_learning",),
    "button": ("reset_throttle_learning",),
    "event": ("throttle",),
}
# Pressure sensor (1.2.0a1): a ``sensor`` entity with device class
# ``pressure`` (empty = no pressure feature) and the machine's maximum
# pressure in bar (the overpressure valve's setting: the top of the pressure
# axis and the reference of the pressure phases in the preview).
CONF_PRESSURE_SENSOR: Final = "pressure_sensor"
CONF_MAX_PRESSURE: Final = "max_pressure"
DEFAULT_MAX_PRESSURE: Final = 9.0
MAX_PRESSURE_MIN: Final = 1.0
MAX_PRESSURE_MAX: Final = 16.0
MAX_PRESSURE_STEP: Final = 0.5
# Repair issue: the pressure sensor's unit cannot be converted to bar.
ISSUE_PRESSURE_UNIT: Final = "pressure_unit_unsupported"
# Removed in 0.7.0b2 (the pump profiles' tare rule, replaced by "Prepare
# brew"): dropped from stored options by the entry migration 1.1 -> 1.2.
LEGACY_CONF_TARE_WINDOW: Final = "tare_window"
# Bean profiles (options flow): list of {id, name, ratio, note}.
CONF_BEANS: Final = "beans"
BEAN_NONE: Final = "none"  # select option: no active bean
# Grind setting (1.0.0b5): range and step of the "Grind setting" number,
# set in the options flow (a definition the user changes on purpose; the
# value itself is runtime state in the recipe store). Defaults: 0-100, 1.
CONF_GRIND_MIN: Final = "grind_min"
CONF_GRIND_MAX: Final = "grind_max"
CONF_GRIND_STEP: Final = "grind_step"
DEFAULT_GRIND_MIN: Final = 0.0
DEFAULT_GRIND_MAX: Final = 100.0
DEFAULT_GRIND_STEP: Final = 1.0
# Most decimals a grind setting (and its step) keeps.
GRIND_DECIMALS: Final = 3
# Dose (1.0.0b8): step of the "Dose" number, the dose a brew gets when no
# dose was weighed (range: CONF_DOSE_MIN/CONF_DOSE_MAX; the value itself is
# runtime state in the recipe store).
DOSE_STEP: Final = 0.5
# Largest target ratio the "Target ratio" number allows (0 = off).
TARGET_RATIO_MAX: Final = 5.0

DEFAULT_OPTIONS: Final[dict[str, float]] = {
    CONF_TAIL_SECONDS: 3.0,
    CONF_MIN_DURATION: 5.0,
    CONF_MIN_YIELD: 5.0,
    CONF_DOSE_MIN: 12.0,
    CONF_DOSE_MAX: 40.0,
    CONF_STABILITY_TOLERANCE: 0.3,
    CONF_STABILITY_SECONDS: 3.0,
    CONF_DOSE_LOOKBACK: 30.0,
}

EVENT_BREW_COMPLETED: Final = f"{DOMAIN}_brew_completed"
# Repair issue: the configured machine switch is missing or unavailable.
ISSUE_STOP_SWITCH: Final = "stop_switch_unavailable"
# The machine switch did not report ``off`` in time at this many auto-stop cuts
# in a row: their latency is unknown, so nothing is learned (repair issue).
ISSUE_SWITCH_LATENCY: Final = "stop_switch_latency_unknown"
# The auto-stop could not turn the machine switch off within its retry window.
ISSUE_CUT_FAILED: Final = "auto_stop_cut_failed"
SWITCH_LATENCY_ISSUE_STREAK: Final = 3
# Repair issues (0.7.0): the active pump profile has a 0 % phase (a bloom)
# but the scale's own "auto stop timing" is on (it may end the brew in the
# bloom) / the pump entity's min is above 0 (it cannot be off).
ISSUE_PROFILE_BLOOM_SCALE: Final = "profile_bloom_scale_auto_stop"
ISSUE_PROFILE_BLOOM_SCALE_UNNAMED: Final = "profile_bloom_scale_auto_stop_unnamed"
ISSUE_PROFILE_BLOOM_PUMP: Final = "profile_bloom_pump_min"
# Repair issue (1.0.0b2): mode throttle with the profile Target time, but the
# pump minimum is not measured: the throttle only observes.
ISSUE_PUMP_MIN_UNMEASURED: Final = "pump_minimum_not_measured"
SIGNAL_BREWS_UPDATED: Final = f"{DOMAIN}_brews_updated_{{}}"  # .format(entry_id)
# The same with what changed (``{kind, brew_id}``, None: much at once), for
# subscribed clients.
SIGNAL_BREW_CHANGE: Final = "coffee_assistant_brew_change_{}"
SIGNAL_LIVE: Final = f"{DOMAIN}_live_{{}}"  # .format(entry_id)

STORAGE_VERSION: Final = 1
# 1.2 (0.5.0): brews carry ``bean`` and ``metrics``.
STORAGE_MINOR_VERSION: Final = 2
STORAGE_KEY: Final = f"{DOMAIN}.brews.{{}}"  # .format(entry_id)
# 1.6.0: no limit any more. The 1.2 store above is only read (once, by the
# migration) and kept for a way back to 1.5.0; the history lives in these
# files (decision D1 of the analysis run). ``.format(entry_id, ...)``.
BREW_STORAGE_VERSION: Final = 1
BREW_STATE_KEY: Final = f"{DOMAIN}.brew_state.{{}}"
BREW_INDEX_KEY: Final = f"{DOMAIN}.brew_index.{{}}.{{}}"  # month "YYYY-MM"
BREW_PROFILES_KEY: Final = f"{DOMAIN}.brew_profiles.{{}}"
BREW_CURVES_KEY: Final = f"{DOMAIN}.brew_curves/{{}}/{{}}"  # brew id
# Curves of the newest brews stay in memory: a continued brew, the live view
# and the learning services work on them without a file read.
HOT_BREWS: Final = 10
PANEL_URL_PATH: Final = "coffee-assistant"
PANEL_FILENAME: Final = "coffee-assistant-panel.js"
PANEL_ELEMENT: Final = "coffee-assistant-panel"
PANEL_URL: Final = f"/{DOMAIN}/{PANEL_FILENAME}"
PANEL_ICON: Final = "mdi:coffee"
CONF_BOILER_TEMPERATURE: Final = "boiler_temperature_entity"
RATING_TASTES: Final = ("sweet", "sour", "bitter", "salty", "umami")
RATING_SCORES: Final = (
    "overall", "flavor", "aftertaste", "acidity", "sweetness", "mouthfeel",
)
NOTE_MAX: Final = 500
# Learned stop model (tau, c, covariance) and the last cut brew.
STOP_STORAGE_VERSION: Final = 1
# 1.2 (0.5.0): ``settings`` (target ratio, target yield, active bean) kept by
# the integration instead of only in the number entities' restore state.
# 1.3 (0.6.0): ``throttle`` (pump throttle settings, power model, its
# learning journal, last result, last relay off).
# 1.5 (1.0.0b8): the phases' ``phase`` field (preinfusion/brew, a label
# without effect) removed from the stored own profiles.
# 1.6 (1.0.0b9): the fixed target yield removed from ``settings``.
STOP_STORAGE_MINOR_VERSION: Final = 6
STOP_STORAGE_KEY: Final = f"{DOMAIN}.stop_learning.{{}}"  # .format(entry_id)
# Runtime state of the bean profiles (0.8.0b2): pump profile and ratio per
# pump profile, by bean id - a file of its own (older versions rewrite the
# stop learning store without unknown keys).
BEANS_STORAGE_VERSION: Final = 1
BEANS_STORAGE_KEY: Final = f"{DOMAIN}.beans.{{}}"  # .format(entry_id)
# Recipes (0.9.0): named sets of bean, pump profile, ratio and the
# profile's parameter values, and the chosen one - a file of their own.
RECIPES_STORAGE_VERSION: Final = 1
RECIPES_STORAGE_KEY: Final = f"{DOMAIN}.recipes.{{}}"  # .format(entry_id)
# Pour-over brew profiles (1.1.0b2, decision 0062): a file of its own, so
# the stores of the pump profiles and of the recipes keep their format.
POUR_PROFILES_STORAGE_VERSION: Final = 1
POUR_PROFILES_STORAGE_KEY: Final = f"{DOMAIN}.pourover_profiles.{{}}"  # .format(entry_id)

# Brew tracker housekeeping while a brew is active (stall check, tail end,
# parking backstop) and the live-data push cadence for the card.
BREW_TICK_INTERVAL: Final = timedelta(seconds=0.25)

# "Prepare brew" switch: turns itself off when no brew started within this
# time (backstop against a forgotten switch; a running brew suspends it).
READY_TIMEOUT_SECONDS: Final = 600

# Scale source of a station (options, so the options flow can change it).
# Mode "provider": a scale integration that registers a provider object
# (``provider_api``); mode "basic": plain entities.
CONF_SCALE_MODE: Final = "scale_mode"
SCALE_MODE_PROVIDER: Final = "provider"
SCALE_MODE_BASIC: Final = "basic"
CONF_PROVIDER_DEVICE: Final = "provider_device"  # HA device registry id
CONF_WEIGHT_ENTITY: Final = "weight_entity"
CONF_FLOW_ENTITY: Final = "flow_entity"
CONF_TARE_ENTITY: Final = "tare_entity"
CONF_TIMER_ENTITY: Final = "timer_entity"
# Every option key that belongs to the scale source (replaced as a group).
SCALE_SOURCE_KEYS: Final = (
    CONF_SCALE_MODE,
    CONF_PROVIDER_DEVICE,
    CONF_WEIGHT_ENTITY,
    CONF_FLOW_ENTITY,
    CONF_TARE_ENTITY,
    CONF_TIMER_ENTITY,
)

CARD_FILENAME: Final = "coffee-assistant-card.js"
CARD_URL: Final = f"/{DOMAIN}/{CARD_FILENAME}"

MANUFACTURER: Final = "Coffee Assistant"
MODEL: Final = "Coffee station"

# Import of DiFluid Microbalance data (``importer.py``). DiFluid's side is a
# plain string contract: no import of its code. ``CONF_IMPORT_FROM`` (config
# entry *data*, set once by the flow) names the DiFluid entry whose data the
# station takes over on its first setup.
CONF_IMPORT_FROM: Final = "import_from"
DIFLUID_DOMAIN: Final = "difluid_scale"
# Stores of DiFluid <= 1.0.0b9 (key templates ``.format(difluid_entry_id)``).
DIFLUID_STORE_KEY: Final = f"{DIFLUID_DOMAIN}.{{}}.{{}}"  # .format(kind, entry_id)
# Marker DiFluid reads: written after a complete import, last (decision D2).
DIFLUID_IMPORT_MARKER_KEY: Final = (
    f"{DIFLUID_DOMAIN}.coffee_assistant_import.{{}}"  # .format(entry_id)
)
DIFLUID_IMPORT_MARKER_VERSION: Final = 1
# Entry minor version of DiFluid 1.0.0b10 (the first with the scale provider;
# its entry migration to 1.6 converts nothing, D-T5a).
DIFLUID_PROVIDER_MINOR_VERSION: Final = 6
# The station's own record that its import is complete (written after DiFluid's
# marker): a station that has it never looks at DiFluid again, so removing the
# DiFluid entry (which deletes the marker) cannot break its setup.
IMPORT_DONE_KEY: Final = "coffee_assistant.import_done.{}"  # .format(station entry_id)
IMPORT_DONE_VERSION: Final = 1

# 1.2.0a3: the live push sends the power trace and the phase records as deltas
# (``live.py``), a compact stream the card reads. True: ``throttle`` carries
# them whole as before as well (the transition switch of the delta format).
LIVE_LEGACY_TRACES: Final = False

# 1.2.0a3, device mode: the pump device's own pressure controller (ESPHome
# component ``psm_pump``). The component creates five entities with fixed
# English names (``PRESSURE_DEVICE_NAMES``, same order) whose ESPHome object ids
# are these; their registry unique ids end in the object id (ESPHome <= HA
# 2026.5: ``<mac>-<type>-<object_id>``) or the name (``<mac>/<device>/<type>/
# <name>``, HA 2026.12). Platforms: select, number, number, sensor, sensor.
PRESSURE_DEVICE_OBJECT_IDS: Final = (
    "pump_mode",
    "target_pressure",
    "pressure_cap",
    "pressure",
    "controller_power",
)
PRESSURE_DEVICE_NAMES: Final = (
    "Pump mode",
    "Target pressure",
    "Pressure cap",
    "Pressure",
    "Controller power",
)
PRESSURE_DEVICE_PLATFORMS: Final = ("select", "number", "number", "sensor", "sensor")
# 1.4.0b4: a sixth, optional entity of the component: the button ``Pressure step`` marks a step up
# of the pressure target (a pressure phase that starts after another phase, or a target that steps
# up). Firmware without it works as before (no mark, the hand-over band 0.7).
PRESSURE_DEVICE_STEP_OBJECT_ID: Final = "pressure_step"
PRESSURE_DEVICE_STEP_NAME: Final = "Pressure step"
PRESSURE_DEVICE_STEP_PLATFORM: Final = "button"
# 1.4.0b5: a seventh, optional entity: the number ``Max pressure`` (bar, 1-16). The integration writes
# the option "Maximum machine pressure" to it, so the loop on the device uses the same maximum as
# Home Assistant's own loop. Firmware without it keeps its YAML ``max_pressure``.
PRESSURE_DEVICE_MAX_OBJECT_ID: Final = "max_pressure"
PRESSURE_DEVICE_MAX_NAME: Final = "Max pressure"
PRESSURE_DEVICE_MAX_PLATFORM: Final = "number"
# 1.5.0: the numbers of the pump mode ``flow`` (feed-forward on the device): "Target flow" (g/s)
# and the model parameters (``flow_model.FlowParams.device_values``) Home Assistant writes before the first flow target of a brew. All
# optional, all or none (firmware without them: Home Assistant computes the feed-forward itself).
# (object id, name, min, max, step). The order of the parameters is the order of
# ``FlowParam`` in esphome/components/psm_pump/pump_logic.h; tests/test_esphome_pump_ids.py
# compares this table with the component. The parameters are ``FlowParams.device_values()``.
PRESSURE_DEVICE_FLOW_TARGET: Final = ("target_flow", "Target flow", 0.0, 20.0, 0.01)
PRESSURE_DEVICE_FLOW_PARAMS: Final = (
    ("flow_model_a", "Flow model a", 0.0, 30.0, 0.01),
    ("flow_model_b", "Flow model b", -3.0, 3.0, 0.001),
    ("flow_model_gamma", "Flow model gamma", 0.3, 3.0, 0.001),
    ("flow_model_minimum", "Flow model minimum", 0.0, 100.0, 0.1),
    ("flow_pump_minimum", "Flow pump minimum", 0.0, 100.0, 0.1),
    ("flow_level_low", "Flow level low", 0.2, 2.5, 0.001),
    ("flow_level_high", "Flow level high", 0.2, 2.5, 0.001),
    ("flow_level_very_low", "Flow level very low", 0.2, 2.5, 0.001),
)
# ``FlowParams.device_values()`` key -> object id of the device number.
PRESSURE_DEVICE_FLOW_KEYS: Final = {
    "a": "flow_model_a", "b": "flow_model_b", "gamma": "flow_model_gamma",
    "f_m": "flow_model_minimum", "f": "flow_pump_minimum",
    "level_lo": "flow_level_low", "level_hi": "flow_level_high",
    "level_vlo": "flow_level_very_low",
}
# The three numbers that move during a shot (the trim is folded into them), at most once a second.
# ``Flow level very low`` is the level below 2 bar (third learning band, below 4 bar); firmware of the
# earlier 1.5.0b1 build (never released) has only the other eight numbers: it counts as no flow mode.
PRESSURE_DEVICE_FLOW_LEVELS: Final = ("flow_level_low", "flow_level_high", "flow_level_very_low")
PRESSURE_DEVICE_FLOW_PLATFORM: Final = "number"
# 1.7.0: three more optional numbers of firmware with the drive (decision 0094). ``Flow drive``: the cup
# flow at the start of a flow phase arms one drive on the device, -1 cancels it. ``Flow drive water``:
# the model water (g) that drive adds beyond the target flow, written before it. Without both a device
# that runs mode ``flow`` gets no drive. ``Cap free`` (0/1): the cap of mode ``cap`` is that of a power
# or flow phase and follows a rising wish. Without it the device keeps the earlier hand-over.
# (object id, name, min, max, step)
PRESSURE_DEVICE_DRIVE: Final = ("flow_drive", "Flow drive", -1.0, 20.0, 0.01)
PRESSURE_DEVICE_DRIVE_WATER: Final = ("flow_drive_water", "Flow drive water", 0.0, 100.0, 0.01)
PRESSURE_DEVICE_CAP_FREE: Final = ("cap_free", "Cap free", 0.0, 1.0, 1.0)
# The option that turns the device mode off (the pump device then regulates
# nothing; Home Assistant's own pressure control runs).
CONF_DEVICE_MODE: Final = "pressure_device_mode"
DEFAULT_DEVICE_MODE: Final = True
