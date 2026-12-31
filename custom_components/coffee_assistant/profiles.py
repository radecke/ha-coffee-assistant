"""Pump profiles (0.7.0): a GaggiMate profile subset, built-ins, executor.

Pure maths and validation, no HA imports (like ``throttle_model``).

Format: a SUBSET of the GaggiMate profile JSON
(https://docs.gaggimate.eu/docs/profiles/, fields as parsed by
``src/display/models/profile.h``). Stage 1 has no pressure sensor: the only
control variable is the pump power (% of the pump entity's maximum, see
``PowerGrid``), the only feedback the scale (cup weight, scale flow g/s,
which lags the pump by ~1-1.5 s plus its 2 s flow window).

Profile: ``label`` (required, the name; unique, case-insensitive),
``type`` ("standard" | "pro", default "pro"), ``description``,
``temperature`` (accepted, ignored: no temperature control), ``phases``
(required, 1-PHASES_MAX). Phase: ``name``, ``valve`` (must be 1 or absent: the machine's
three-way valve is not controllable; 0 is rejected), ``duration``
(optional, the phase's time exit in s; absent = no time exit, see Execution),
``temperature`` (ignored), ``pump``
(required), ``transition`` ``{type: instant|linear|ease-in|ease-out|
ease-in-out, duration, target: "time"}``, ``targets`` ``[{type, operator:
gte|lte (default gte), value}]``.

``pump`` as a number = power in PROFILE % (0-100, scaled onto the pump's
usable range, see Power below). As an object ``{"target": "flow", "flow":
g/s}`` = closed loop on the SCALE flow (slow controller, below);
``{"target": "pause"}`` (1.0.0b2) = a pause: pump off, the valve stays
closed (the pressure stays in the puck; a GO's valve follows the brew
switch, not the pump).

Pressure (1.2.0a1, needs the optional pressure sensor, ``pressure_model``):
``{"target": "pressure", "pressure": bar, "flow": g/s (optional)}`` = a closed
loop on the pump pressure (the GaggiMate Pro form); ``flow`` is a limit on the
SCALE flow (effective from the first drops) that takes the power back, slowly
like the flow controller. A power or flow phase may carry a pressure cap
(``{"target": "flow", "flow": g/s, "pressure": bar}`` as GaggiMate writes
it; a power phase with a cap is ``{"target": "power", "power": %, "pressure":
bar}``): the power is taken back while the pressure is at the cap. The exit
type ``pressure`` (``gte``/``lte``) counts when met for PRESSURE_HOLD s. A
transition interpolates the pressure target. The pressure phases, caps and
exits are refused with "needs a pressure sensor" unless ``parse_profile`` is
told a sensor is set up (``pressure=True``; built-ins and stored profiles
always load); a profile that needs it (``Profile.needs_pressure``) is not run
and not selectable without a working sensor, a cap alone just does not act.
Without a pressure reading (sensor lost for the shot, or not known yet) a
pressure phase holds its last power, caps do not act and pressure exits are
skipped. ``pumped`` target types and transitions on ``volumetric``/``pumped`` are
rejected with a clear error (they need a pumped-volume measurement; not
built). Target types: ``volumetric`` (cup weight, g, net as
the scale shows it), ``flow`` (scale flow, g/s), ``ratio`` (x the brew's
dose, converted to a weight when the dose is known, else that target is
ignored and reported; GaggiMate's parser has it too: ``TARGET_TYPE_RATIO``).
Weight and ratio targets (1.1.3b6) count when TARGET_FRAMES (2) fresh scale
frames in a row meet them: a clock tick that repeats a frame does not count,
a frame that misses the target restarts the count. A weight target is at
least WEIGHT_TARGET_MIN (1 g): the editor, the import and a recipe's value
refuse less (a stored value below 1 g loads and runs as 1 g). Flow targets
count only when met for TARGET_HOLD (1 s): pump vibration moves an empty
cup by 0.1-1.0 g and the scale flow lags. Flow targets count only
after the first drops (DROP_GRAMS held DROP_HOLD, the first-drop rule of
the brew metrics): before them the scale flow is ~0. Unknown fields are
kept on export (round trip) but ignored. Custom extensions start with
``x_``; ``x_throttle`` is reserved for the built-in "Zielzeit" (the 0.6.0
throttle, decision 0052).

Execution (``ProfileRun``): t = shot time (s since the pump relay went on,
monotonic). A phase ends when its duration (the time exit) has elapsed OR
the first of its targets is met (targets that need the scale are skipped
without scale data). Time is an exit like weight, ratio and flow: a phase
needs at least one exit (a ``duration`` or a target; ``CODE_NO_EXIT``). A
phase without ``duration`` has no time exit, but it never lasts longer than
DURATION_MAX (a hidden limit that also works without scale data;
``Phase.time_exit`` is False, ``Phase.duration`` is DURATION_MAX then).
When the LAST phase ends and a machine switch is configured
(``ProfileRun(stop_exits_end_shot=True)``) the shot is over
(``ProfileRun.shot_over``): the pump is not set to 100 % to run on, the
profile control turns the machine switch off on the auto-stop's way and the
run ends with the reason ``profile_end``. Without that flag
(a ProfileRun level behaviour only) the run itself sets the pump back to
100 % after the last phase; in the integration no profile run starts without
a machine switch, so the user never sees this.

Stop exits (1.0.0b3, ``stop_exits``): the ``gte`` weight and ratio exits
of the LAST phase are the shot's target, not a phase end: the auto-stop
stops the shot there (predictively, with its learned overshoot) instead
of at the global target ratio; with both, the first reached (the
smallest weight for the brew's dose) wins (``stop_target``). A ratio exit
needs the dose; without one there is no target (1.0.0b9: no fixed target
yield any more; the auto-stop reports ``no_target``). While a stop
switch is configured (``ProfileRun(stop_exits_end_shot=True)``) these
exits do not end the last phase: the phase keeps its power until the
auto-stop cuts (or its time exit ends the shot, see above). Without a
machine switch nothing stops the shot, and they end the phase as before
(then 100 %). ``lte``
exits and flow exits of the last phase end only the phase, as any exit.
Up to 1.0.0b2 a weight/ratio exit of the last phase only ended the phase:
the pump went on at 100 % to the global Brew Ratio.

Stop by hand (1.0.0b4, ``manual_stop``): an OWN profile whose last phase
has no stop exit is stopped by hand. The auto-stop has no target for its
shots (the Brew Ratio does not apply), the global Brew
Ratio (and a bean's or recipe's ratio) does not apply to it, and the
previews draw no target weight. The pump does what the profile says; with a
machine switch the shot ends when the last phase ends (``profile_end``, see
Execution); without one no profile run starts (the profile needs the machine switch).
Built-in profiles have no stop exits and keep stopping at the Brew Ratio. A duplicated built-in gets a stop exit (``with_stop_exit``,
ratio >= the target ratio; none while the ratio is off) so the copy stops
as the original did. A GaggiMate top-level ``ratio`` target of an own
profile (up to 1.0.0b3 only the starting value of a bean's ratio) becomes
such an exit of its last phase, adjustable in the recipe
(``lift_top_ratio``, on import and when a stored profile loads; an exit the
phase already has wins). The import refuses a value outside 0.5-5 or a full
last phase; a stored profile keeps such an entry (warned, stopped by hand).

Format marker (1.0.0b2, ``x_format``): definitions with ``x_format: 2``
are in the current format, where a numeric 0 means 0 % of the usable range
(the pump minimum, below) and a pause is only ``{"target": "pause"}``.
Definitions without the marker (or ``x_format: 1``) are LEGACY: GaggiMate
exports and profiles stored or exported before 1.0.0b2; their numeric
``pump: 0`` was a pump-off bloom and is read as a pause. ``parse_profile``
converts a legacy definition (0 -> pause object) and stamps ``x_format:
2``, so the stored and exported JSON carries the marker; the profile
editor always sends the current format.

Power (1.0.0b2, decision 0056): a profile power p (0-100 %) is put on the
pump as ``F + p / 100 x (100 - F)`` (``pump_power``), F = the *pump
minimum* setting (physical % of the pump entity's maximum, measured: the
lowest power at which the pump still delivers; 0 = not measured, then
profiles act 1:1). So 0 % is F, never below it; only a pause turns the
pump off. The power stays clamped to [F, 100] physical. A transition
interpolates in profile % from the power commanded at the phase start to
the phase's power (``linear``/``ease-*`` over ``transition.duration``;
``instant``/0 s: at once) and then maps it (the map is affine, so this is
the same as interpolating the mapped values); a transition into a pause
runs to 0 % (F) and turns the pump off at its end, one out of a pause
starts at 0 % (F).

Flow phases: the start power is the pump model's prediction for the
target flow (``model_power``: the model in PROFILE %, flow ~ 0 at 0 % = F
(1.1.3b7: at the model minimum F_m <= F, ``model_minimum``, with a measured
flow at the pump minimum; the profile mapping stays on F, decision 0068),
the result mapped with ``pump_power``; the model's start value is flow
proportional to power, so no learned step is needed; 1.1.3b5, decision
0067), not limited: from the flow the scale shows at the phase change and
the power in effect (``measured_flow``) if that flow is reliable (frames of
this shot, no power change within FLOW_WAIT, no weight jump, not still running up
(FLOW_RISE_SLOPE, 1.1.3b7); ``flow_unreliable``
in the record); after a pause (no flow to go
by) from the last steady pair of the brew's recipe (``recipe_pair``, 1.1.3b7,
decision 0068), else from *Flow at 100 %* (``full_flow``), at least half of the power
before (100 %) in profile %, because a puck delivers less than the flow
measured without one (``start_floored`` in the record); else the power
commanded before (``previous``). The
transition runs to that start power; then the controller corrects at most
once per FLOW_WAIT (the scale's flow window must hold only frames from
after the last power change plus the pump/puck lag, the same principle as
the throttle, decision 0052), by a partial relative step through the
pump model, bounded by FLOW_STEP_MAX profile % points (the first raise
after a pause with a small flow, below FLOW_FIRST_RAISE_SHARE of the target,
is smaller: FLOW_FIRST_RAISE_MAX points, but at least one step of the pump
entity) and clamped to 0-100 % (= [F, 100] physical). At F = 0 a flow phase may go down to 0
physical (the pump stalls briefly before the controller raises it). Gains
are UNTUNED starting values, chosen in the simulation only
(``tests/throttle_sim.py``), never on a machine. Before the first drops
(DROP_GRAMS held DROP_HOLD, the first-drop rule) the start power is held.

The key ``x_first_drop_deadline`` (a former "no coffee" deadline, removed in
1.1.4b2) is still accepted and dropped: it is not kept in ``Profile.raw``.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
import copy
import logging
import dataclasses
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
from typing import Any
import unicodedata

from .brew import FIRST_DROP_GRAMS, FIRST_DROP_SUSTAIN
from . import flow_model as _flow_model
from .flow_model import (
    DRIVE_ARM_WINDOW,
    DRIVE_BACKSTOP,
    DRIVE_BREW_END,
    DRIVE_CANCEL,
    DRIVE_CAP,
    DRIVE_DEVICE,
    DRIVE_DEVICE_DELAY,
    DRIVE_NEAR,
    DRIVE_PHASE_END,
    DRIVE_SENSOR,
    DRIVE_TAU_CAUTIOUS,
    FlowDrive,
    drive_credit,
    FlowFeedForward,
    FlowParams,
)
from .pressure_model import (
    PRESSURE_INT_MAX_FAST,
    PRESSURE_LEAD,
    PRESSURE_SETPOINT_WEIGHT,
    PRESSURE_P_MIN,
    PRESSURE_STALE_INTERVALS,
    PRESSURE_STALE_MIN,
    PRESSURE_SEED_MIN_PRESSURE,
    PRESSURE_SEED_SHARE,
    PRESSURE_STEP_BAND,
    CapLoop,
    PressureLoop,
)
from .stop_model import (
    FAST_FLOW_WINDOW,
    FLOW_MAX,
    FLOW_MIN_FRAMES,
    FLOW_WINDOW,
    JUMP_DT_MAX,
)
from .throttle_model import (  # noqa: F401 - pump_power/profile_percent re-exported
    POWER_MAX,
    PowerGrid,
    FLOW_LAG_MAX,
    FLOW_LAG_START,
    SteadyPair,
    ThrottleModel,
    flat_flow,
    ls_slope,
    model_power,
    profile_percent,
    pump_power,
    usable_pair,
)

# ------------------------------------------------------------------ format

TYPE_STANDARD = "standard"
TYPE_PRO = "pro"
PROFILE_TYPES = (TYPE_STANDARD, TYPE_PRO)
TRANSITION_INSTANT = "instant"
TRANSITION_LINEAR = "linear"
TRANSITION_EASE_IN = "ease-in"
TRANSITION_EASE_OUT = "ease-out"
TRANSITION_EASE_IN_OUT = "ease-in-out"
TRANSITIONS = (
    TRANSITION_INSTANT,
    TRANSITION_LINEAR,
    TRANSITION_EASE_IN,
    TRANSITION_EASE_OUT,
    TRANSITION_EASE_IN_OUT,
)
_LOGGER = logging.getLogger(__name__)

TARGET_VOLUMETRIC = "volumetric"
TARGET_FLOW = "flow"
TARGET_RATIO = "ratio"
TARGET_PRESSURE = "pressure"  # 1.2.0a1: needs the pressure sensor
TARGET_TYPES = (TARGET_VOLUMETRIC, TARGET_FLOW, TARGET_RATIO)
# Needs a pumped-volume measurement: not built.
TARGET_TYPES_STAGE2 = ("pumped",)
OPERATOR_GTE = "gte"
OPERATOR_LTE = "lte"
OPERATORS = (OPERATOR_GTE, OPERATOR_LTE)
PUMP_TARGET_FLOW = "flow"
# 1.2.0a1 (needs the pressure sensor): a closed loop on the pump pressure.
PUMP_TARGET_PRESSURE = "pressure"
# A power phase that has a pressure cap is written as an object (the number
# form has no room for it): {"target": "power", "power": %, "pressure": bar}.
PUMP_TARGET_POWER = "power"
# A pause (1.0.0b2): pump off, the valve stays closed.
PUMP_TARGET_PAUSE = "pause"
# Format marker (1.0.0b2, module doc): 2 = numeric 0 is 0 % of the usable
# range (the pump minimum); absent/1 = legacy, numeric 0 is a pause.
X_FORMAT = "x_format"
FORMAT_LEGACY = 1
FORMAT_CURRENT = 2

X_THROTTLE = "x_throttle"
# An imported profile's stable id in the library's store (0.9.0).
X_ID = "x_id"
THROTTLE_TARGET_TIME = "target_time"

LABEL_MAX = 60
PHASES_MAX = 20
TARGETS_MAX = 8
DURATION_MAX = 600.0  # s
DURATION_EDITOR_MIN = 0.5  # s: the profile editor's minimum for a duration
FLOW_TARGET_MAX = 10.0  # g/s, no espresso pours more
WEIGHT_TARGET_MAX = 500.0  # g
# The least a weight target may be (1.1.3b6): a vibrating empty cup moves
# by 0.1-1.0 g. A stored smaller value is read as this (``_parse_target``).
WEIGHT_TARGET_MIN = 1.0  # g
RATIO_TARGET_MAX = 20.0
# Pressure (1.2.0a1): a pressure target, a pressure cap or a pressure exit is
# at most the highest pressure the "Maximum machine pressure" option allows;
# the editor steps in PRESSURE_STEP (the card reads these limits from the
# server, ``profile_editor.limits``).
PRESSURE_TARGET_MIN = 0.1  # bar
PRESSURE_TARGET_MAX = 16.0  # bar
PRESSURE_STEP = 0.1  # bar
# Not allowed as a label: states a select or a template yields otherwise.
# x_params of own profiles (1.0.0): the adjustable values a recipe stores.
X_PARAMS = "x_params"
OWN_PARAMS_MAX = 64
OWN_PARAM_RE = re.compile(r"^p_[a-z0-9_]{1,48}$")
PARAM_FIELD_POWER = "power"
PARAM_FIELD_FLOW = "flow"
PARAM_FIELD_DURATION = "duration"
PARAM_FIELD_PRESSURE = "pressure"  # a pressure phase's target bar (1.2.0a1)
_TARGET_FIELD_RE = re.compile(r"^targets\[(\d)\]\.value$")
TARGET_MAX: dict[str, float] = {
    TARGET_VOLUMETRIC: WEIGHT_TARGET_MAX,
    TARGET_FLOW: FLOW_TARGET_MAX,
    TARGET_RATIO: RATIO_TARGET_MAX,
    TARGET_PRESSURE: PRESSURE_TARGET_MAX,
}

# Error codes of the field checks (``ProfileError.code``): the editor
# words them in the user's language, with ``ProfileError.params``.
CODE_INVALID = "invalid"
CODE_REQUIRED = "required"
CODE_NUMBER = "number"
CODE_RANGE = "range"
CODE_CHOICE = "choice"
CODE_TYPE = "type"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_TOO_FEW = "too_few"
CODE_RESERVED = "reserved"
CODE_TAKEN = "taken"
CODE_STAGE2 = "stage2"
CODE_PARAM = "param"
# A phase has no exit: neither a ``duration`` nor a target (1.1.4b4).
CODE_NO_EXIT = "no_exit"
# A pause has no time exit / has another exit than its time (1.4.2b1).
CODE_PAUSE_NO_TIME = "pause_no_time"
CODE_PAUSE_TIME_ONLY = "pause_time_only"
CODE_DUPLICATE = "duplicate"  # the editor only: a repeated exit type in a phase

RESERVED_LABELS = frozenset({"", "none", "unknown", "unavailable"})

# Built-in profile ids (0.7.0b5; the select options, translated through
# the select's state translations; stored and exported as these).
PROFILE_STANDARD = "standard"
PROFILE_SOFT_PI = "soft_preinfusion"
PROFILE_BLOOMING = "blooming"
PROFILE_ALLONGE = "allonge"
PROFILE_LEVER = "lever"
PROFILE_TARGET_TIME = "target_time"
# 1.2.0a1: only with a pressure sensor (``PRESSURE_BUILTINS``).
PROFILE_CLASSIC_9 = "classic_9_bar"
PROFILE_LEVER_9_6 = "lever_9_6_bar"
PRESSURE_BUILTINS = (PROFILE_CLASSIC_9, PROFILE_LEVER_9_6)

# Their German labels up to 0.7.0b4: still accepted wherever a profile is
# named (services, stored data, bean profiles), reserved for imports.
LEGACY_LABELS: dict[str, str] = {
    "Standard": PROFILE_STANDARD,
    "Sanfte Vorbrühung": PROFILE_SOFT_PI,
    "Blooming": PROFILE_BLOOMING,
    "Allongé": PROFILE_ALLONGE,
    "Hebel-Annäherung": PROFILE_LEVER,
    "Zielzeit": PROFILE_TARGET_TIME,
}

# Display names (en/de) of the built-in profiles; the same as the select's
# state translations in strings.json / translations (a test keeps them
# equal) and the brew card's table.
BUILTIN_NAMES: dict[str, dict[str, str]] = {
    PROFILE_STANDARD: {"en": "Standard", "de": "Standard"},
    PROFILE_SOFT_PI: {"en": "Soft preinfusion", "de": "Sanfte Vorbrühung"},
    PROFILE_BLOOMING: {"en": "Blooming", "de": "Blooming"},
    PROFILE_ALLONGE: {"en": "Allongé", "de": "Allongé"},
    PROFILE_LEVER: {"en": "Lever approximation", "de": "Hebel-Annäherung"},
    PROFILE_TARGET_TIME: {"en": "Target time", "de": "Zielzeit"},
    PROFILE_CLASSIC_9: {"en": "Classic 9 bar", "de": "Klassisch 9 bar"},
    PROFILE_LEVER_9_6: {"en": "Lever 9→6 bar", "de": "Hebel 9→6 bar"},
}

# Phase names of the built-in profiles: stable keys in the definition (the
# phase name in records, live data and the ``running_phase`` attribute),
# shown translated.
PHASE_NAMES: dict[str, dict[str, str]] = {
    "brew": {"en": "Brew", "de": "Bezug"},
    "preinfusion": {"en": "Preinfusion", "de": "Vorbrühung"},
    "fill": {"en": "Fill", "de": "Füllen"},
    "bloom": {"en": "Bloom", "de": "Blooming"},
    "flow": {"en": "Flow", "de": "Fluss"},
    "peak": {"en": "Peak", "de": "Spitze"},
    "decline": {"en": "Decline", "de": "Abfall"},
}


def language_of(language: str | None) -> str:
    """"de" for German, else "en" (the languages the names exist in)."""
    return "de" if str(language or "").lower().startswith("de") else "en"


def builtin_id(label: str | None) -> str | None:
    """The built-in profile id for an id or a pre-0.7.0b5 German label
    (case-insensitive), else None."""
    if label is None:
        return None
    key = label_key(label)
    if key in BUILTIN_NAMES:
        return key
    return next((v for k, v in LEGACY_LABELS.items() if label_key(k) == key), None)


def reserved_label(label: str) -> bool:
    """Not allowed for an imported profile (case-insensitive): a built-in's
    id, its pre-0.7.0b5 German label or its name in a shipped language
    (en, de) — an import may not look like a built-in in the select."""
    key = label_key(label)
    if builtin_id(label) is not None:
        return True
    return any(label_key(n) == key for names in BUILTIN_NAMES.values() for n in names.values())


def display_name(label: str, language: str | None) -> str:
    """A profile's name in ``language``: built-ins translated (also by
    their old label), imported ones as they are."""
    pid = builtin_id(label)
    return BUILTIN_NAMES[pid][language_of(language)] if pid else label


def phase_display_name(profile: Profile, name: str, language: str | None) -> str:
    """A phase name in ``language``: built-in phase keys translated,
    imported names as they are."""
    if profile.builtin and name in PHASE_NAMES:
        return PHASE_NAMES[name][language_of(language)]
    return name

# -------------------------------------------------------- flow controller
#
# All UNTUNED (simulation only, see the module docstring).
#
# A power change reaches the cup after the pump's and the puck's lag (~1 to
# 1.5 s at this machine class, not measured on the target machine) and the
# scale's flow is a Theil-Sen slope over FLOW_WINDOW (2 s): only from
# FLOW_WINDOW + FLOW_LAG after a change does the flow window hold nothing
# from before it. A correction earlier would act on a flow that does not
# show the last change yet (the loop would overshoot).
FLOW_LAG = FLOW_LAG_START  # s
FLOW_WAIT = FLOW_WINDOW + FLOW_LAG
# 1.2.0a3 (decision 0072, run latenz-druckgeraet): with the fast flow estimate
# (``ProfileRun(fast_flow=True)``, the integration's way) the controller waits
# the machine's learned lag (``ThrottleModel.flow_lag``, start FLOW_LAG) plus
# the estimate's window (FAST_FLOW_WINDOW, not FLOW_WINDOW), and a flow exit
# counts after FLOW_EXIT_HOLD (not TARGET_HOLD) on that estimate. The 2 s
# estimate and FLOW_WAIT stay for the start power, the reliability checks and
# the steady pairs (they need the window free of the last change).
FLOW_EXIT_HOLD = 0.5  # s
# A response is measured (``ProfileRun._probe``) from a change that is
# expected to move the flow by at least this much (g/s) from at least this flow.
FLOW_LEARN_MIN_STEP = 0.5
FLOW_LEARN_MIN_FLOW = 0.8
# A change is measured only after no change for this long (s): even a slow
# machine (FLOW_LAG_MAX) has then settled, so the response seen is the one of
# this change alone.
PROBE_QUIET = 3.0
# Share of the relative error corrected per step (1 = all at once).
FLOW_GAIN = 0.85
# Largest change per correction (% points).
FLOW_STEP_MAX = 15.0
# The scale flow's noise (2 s Theil-Sen on 0.1 g steps): smaller errors are
# not corrected (a tolerance, not a delay).
FLOW_TOLERANCE = 0.1  # g/s
# The fast estimate is noisier than the 2 s one (a standard deviation of
# 0.1-0.2 g/s at 4-5 frames per s, simulation): a wider tolerance, and a
# gain to match (see ``tests/sim/flow_latency_sim.py``).
FLOW_TOLERANCE_FAST = 0.1  # g/s
# ... which is at least this many standard deviations of the estimate (the
# estimator measures its own scatter): smaller errors are noise.
FLOW_TOLERANCE_NOISE_K = 1.0
# A correction is also shrunk by e^2 / (e^2 + (FLOW_SHRINK_K sigma)^2) for an
# error e of the fast estimate (standard deviation sigma): an error of the size
# of the noise moves the power little, a real step (many sigma) the full gain.
FLOW_SHRINK_K = 2.0
FLOW_GAIN_FAST = 0.85
# Below this flow no relative correction is possible: raise by a step.
FLOW_MIN = 0.2  # g/s
# 1.1.6b1 (decision 0071): in a flow phase entered after a pause the first
# raise is capped at FLOW_FIRST_RAISE_MAX profile % points when the flow used
# for the decision is below FLOW_FIRST_RAISE_SHARE of the phase flow target
# (a residual trickle before the water front arrives, not "too little power").
# Any raise ends the cap for the phase; lowering is never capped.
FLOW_FIRST_RAISE_MAX = 4.0  # profile % points
FLOW_FIRST_RAISE_SHARE = 0.6
# Where a flow phase's start power came from (stored per flow phase).
FLOW_START_MEASURED = "measured_flow"
FLOW_START_FULL = "full_flow"
FLOW_START_PREVIOUS = "previous"
# 1.1.3b7 (decision 0068): the last steady pair of the brew's recipe.
FLOW_START_RECIPE = "recipe_pair"
# 1.5.0b1 (decision 0089): the pump model with the pressure now.
FLOW_START_MODEL = "model"
# Which way a flow phase is controlled (stored with the brew, ``flow_model``).
FLOW_PATH_FF_HA = "ff_ha"  # feed-forward computed by Home Assistant
FLOW_PATH_FF_DEVICE = "ff_device"  # feed-forward computed on the pump device
FLOW_PATH_SCALE = "scale"  # the scale controller (no pressure, or the sensor was lost)
# A flow that is still running up (after a pause the pump and the puck
# need seconds to reach their flow): the slope of the flow estimate, least
# squares over FLOW_RISE_WINDOW s of fresh frames (at least
# FLOW_RISE_MIN_FRAMES). At the phase start such a flow is not a base for
# the start power (``flow_unreliable`` FLOW_UNRELIABLE_RISING). Since 1.1.4b1
# the raise after a pause is held by ``flat_flow`` (below) instead;
# FLOW_RISE_MAX stays as its backstop: this many s from the phase start the
# controller acts again whatever the flow does.
FLOW_RISE_SLOPE = 0.5  # g/s^2
FLOW_RISE_WINDOW = 1.2  # s
FLOW_RISE_MIN_FRAMES = 3
FLOW_RISE_MAX = 9.0  # s
# 1.1.4b1 (decision 0069): after a pause the controller raises the power only
# when the flow estimate is flat (``flat_flow``) over the last FLOW_FLAT_WINDOW
# s of fresh frames, or at FLOW_RISE_MAX. A flow that stands still for a
# moment or runs out slowly is not flat.
FLOW_FLAT_WINDOW = 3.0  # s
FLOW_FLAT_MIN_SPAN = 2.5  # s
FLOW_FLAT_RANGE_MAX = 0.6  # g/s
FLOW_FLAT_SLOPE_MAX = 0.3  # g/s^2
# After a pause the start from the flow at 100 % is at least this share of
# the power before (in profile %; a puck delivers less than without one).
FLOW_START_FLOOR_SHARE = 0.5
# The scale flow at a phase change counts for the start power only if it is
# reliable (decision 0067, P1a): frames of this shot in the flow window (as
# many as the flow estimate needs, FLOW_MIN_FRAMES), no power change within
# FLOW_WAIT (the flow does not show it yet), no jump of the weight (the
# scale's timer key, a touched cup). A jump is a step of more than
# FLOW_JUMP_GRAMS + FLOW_MAX x dt between two frames, the measure of the
# outlier filter (``SampleFilter``) but with a smaller base: the filter holds
# back only more than 5 g, the flow estimate would read 4.5 g as flow.
FLOW_JUMP_GRAMS = 3.0
# Why a flow was not used for the start power (stored in the record).
FLOW_UNRELIABLE_CHANGED = "power_changed"
FLOW_UNRELIABLE_FRAMES = "few_frames"
FLOW_UNRELIABLE_JUMP = "disturbed"
FLOW_UNRELIABLE_RISING = "running_up"
# First drops (the brew metrics' rule): the cup weight at least DROP_GRAMS
# for DROP_HOLD s. Before, the flow controller holds and flow exits wait.
DROP_GRAMS = FIRST_DROP_GRAMS  # 1.5 g
DROP_HOLD = FIRST_DROP_SUSTAIN  # 1 s
# A flow target counts when met on every update for this long: the scale flow
# is noisy and lags (a noise filter, the same 1 s the first-drop rule holds;
# not a delay of the profile's own choice).
TARGET_HOLD = 1.0  # s
# A weight or ratio target (1.1.3b6) counts when this many fresh scale frames
# in a row meet it (no time hold: at 3-4 g/s a 1 s hold overshoots by 4-5 g).
TARGET_FRAMES = 2
# A pressure exit counts when met on every update for this long (1.2.0a1):
# the pressure sensor has no scale delay, only noise and pump vibration, so a
# single outlier must not end a phase but 1 s would be far too long.
PRESSURE_HOLD = 0.3  # s
# A steady pressure (1.2.0a3): within this many bar of the target, the loop's
# power within the share of itself, for this long (s): its pump power is learned.
PRESSURE_PLATEAU_BAND = 0.35
PRESSURE_PLATEAU_POWER = 0.12  # of the power
PRESSURE_PLATEAU_S = 2.0
# Removed in 1.1.4b2: accepted when loading or importing, ignored and dropped.
X_FIRST_DROP_DEADLINE = "x_first_drop_deadline"

EXIT_DURATION = "duration"
EXIT_END = "end"


class ProfileError(ValueError):
    """An invalid profile; ``str(err)`` is the English reason, ``path``
    the field (e.g. ``phases[2].duration``, "" for the whole profile),
    ``code`` its kind (``CODE_*``) with ``params`` (e.g. min/max)."""

    def __init__(
        self,
        message: str,
        path: str = "",
        code: str = CODE_INVALID,
        params: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.path = path
        self.code = code
        self.params = params or {}

    def as_dict(self) -> dict[str, Any]:
        """For the websocket (the editor)."""
        return {"path": self.path, "code": self.code, "message": str(self), "params": self.params}


# ------------------------------------------------------------------ model


@dataclass(frozen=True)
class Target:
    """A phase exit condition."""

    type: str
    operator: str
    value: float

    def met(self, value: float) -> bool:
        """The measured ``value`` meets it."""
        if self.operator == OPERATOR_LTE:
            return value <= self.value
        return value >= self.value


@dataclass(frozen=True)
class Phase:
    """One phase: a power (``power``) or a flow target (``flow``)."""

    name: str
    # The time exit in s; DURATION_MAX (the hidden limit) when the phase has
    # none (``time_exit`` False).
    duration: float
    power: float | None
    flow: float | None
    transition: str
    transition_duration: float
    targets: tuple[Target, ...]
    # A pause (1.0.0b2, ``{"target": "pause"}``): pump off. ``power`` is
    # 0.0 then, but only this flag means "off" (a power of 0 % is the pump
    # minimum).
    pause: bool = False
    # 1.2.0a1 (pressure sensor): ``pressure`` is the TARGET of a pressure
    # phase (``{"target": "pressure"}``, then ``power`` and ``flow`` are
    # None); ``flow_limit`` its optional limit on the scale flow (g/s);
    # ``pressure_cap`` the optional upper limit (bar) of a power or flow
    # phase (``pump.pressure`` of such a phase).
    pressure: float | None = None
    flow_limit: float | None = None
    pressure_cap: float | None = None
    # The phase has a time exit (``duration`` given); else it only ends by a
    # target or by the hidden limit DURATION_MAX (1.1.4b4).
    time_exit: bool = True


def legacy_format(data: Any) -> bool:
    """A definition without the current format marker (module doc)."""
    return not (isinstance(data, dict) and data.get(X_FORMAT) == FORMAT_CURRENT)


def to_current_format(data: Any) -> Any:
    """A legacy definition in the current format (module doc): numeric
    ``pump: 0`` -> ``{"target": "pause"}`` (an ``x_params`` entry for that
    phase's power is dropped: a pause has none), ``x_format: 2`` stamped.
    Anything that is not a legacy definition object comes back as it is
    (an invalid marker is left for the validation to report)."""
    if not isinstance(data, dict) or X_FORMAT in data and data[X_FORMAT] not in (
        FORMAT_LEGACY,
    ):
        return data
    out = dict(data)
    phases = out.get("phases")
    paused: set[int] = set()
    if isinstance(phases, list):
        converted = []
        for i, ph in enumerate(phases):
            if (
                isinstance(ph, dict)
                and not isinstance(ph.get("pump"), bool)
                and isinstance(ph.get("pump"), (int, float))
                and ph["pump"] == 0
            ):
                ph = {**ph, "pump": {"target": PUMP_TARGET_PAUSE}}
                paused.add(i)
            converted.append(ph)
        out["phases"] = converted
    params = out.get(X_PARAMS)
    if paused and isinstance(params, list):
        # A pause has no power: only its "power" parameters go, the
        # profile's other adjustable values stay.
        out[X_PARAMS] = [
            p for p in params
            if not (
                isinstance(p, dict) and p.get("field") == PARAM_FIELD_POWER
                and p.get("phase") in paused and not isinstance(p.get("phase"), bool)
            )
        ]
    out[X_FORMAT] = FORMAT_CURRENT
    return out


def drop_pause_exits(data: Any) -> tuple[Any, bool]:
    """A definition without the non-time exits of its pause phases
    (1.4.2b1: a pause ends only by time), with the ``x_params`` entries that
    pointed at them. Returns (definition, whether anything was dropped); the
    input is not changed. A pause without a time is not completed here."""
    if not isinstance(data, dict) or not isinstance(data.get("phases"), list):
        return data, False
    phases = list(data["phases"])
    cleaned: set[int] = set()
    for i, ph in enumerate(phases):
        if (
            isinstance(ph, dict)
            and isinstance(ph.get("pump"), dict)
            and ph["pump"].get("target") == PUMP_TARGET_PAUSE
            and ph.get("targets")
        ):
            phases[i] = {k: v for k, v in ph.items() if k != "targets"}
            cleaned.add(i)
    if not cleaned:
        return data, False
    out = dict(data)
    out["phases"] = phases
    params = out.get(X_PARAMS)
    if isinstance(params, list):
        out[X_PARAMS] = [
            p for p in params
            if not (
                isinstance(p, dict) and not isinstance(p.get("phase"), bool)
                and p.get("phase") in cleaned
                and isinstance(p.get("field"), str)
                and _TARGET_FIELD_RE.match(p["field"])
            )
        ]
    return out, True


@dataclass(frozen=True)
class OwnParam:
    """An adjustable value of an own profile (``x_params``, 1.0.0): the
    recipe stores a value under ``key`` for ``field`` of phase ``phase``
    (its index)."""

    key: str
    phase: int
    field: str


@dataclass(frozen=True)
class Profile:
    """A validated profile; ``raw`` is the JSON it came from (round trip)."""

    label: str
    type: str
    description: str
    phases: tuple[Phase, ...]
    throttle: str | None = None
    builtin: bool = False
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
    # Stable identity (0.9.0): a built-in's id; an imported profile's id is
    # given by the library (``ProfileLibrary.add``) and kept when a profile
    # of the same label is imported over it. References (bean memory,
    # recipes) use it, not the label.
    id: str = field(default="", compare=False)
    # The settings this profile is shaped by and a recipe stores for it
    # (0.9.0, ``BUILTIN_PARAMS``): keys of ``PARAMS``; for own profiles
    # (1.0.0) the keys of ``own_params``.
    # Own profiles (1.0.0): their ``x_params`` entries (keys in
    # ``x_params``); built-ins have none (theirs are global settings).
    x_params: tuple[str, ...] = field(default=(), compare=False)
    own_params: tuple[OwnParam, ...] = field(default=(), compare=False)

    @property
    def has_bloom(self) -> bool:
        """A pause phase (pump off, 1.0.0b2: ``{"target": "pause"}``)."""
        return any(p.pause for p in self.phases)

    @property
    def needs_pressure(self) -> bool:
        """A pressure phase or a pressure exit: the profile cannot run
        without the pressure sensor (a cap alone just does not act)."""
        return any(
            p.pressure is not None or any(t.type == TARGET_PRESSURE for t in p.targets)
            for p in self.phases
        )

    @property
    def key(self) -> str:
        """Case-insensitive identity."""
        return label_key(self.label)

    def to_json(self) -> dict[str, Any]:
        """The profile as GaggiMate-style JSON (unknown fields kept)."""
        return copy.deepcopy(self.raw)

    def to_export_json(self) -> dict[str, Any]:
        """``to_json`` for the GaggiMate export (1.1.4b4). GaggiMate needs a
        ``duration`` on every phase: a phase without a time exit gets
        DURATION_MAX (the limit it runs under here), so an import reads it
        back as a time exit of that length. The stored definition and the
        editor keep the phase without ``duration``."""
        data = self.to_json()
        phases = data.get("phases")
        if isinstance(phases, list):
            for phase in phases:
                if isinstance(phase, dict) and phase.get("duration") is None:
                    phase["duration"] = DURATION_MAX
        return data

    @property
    def revision(self) -> str:
        """Short hash of the definition: changes when a profile of the same
        label is imported over it (the profile preview refetches on it)."""
        text = json.dumps(self.raw, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def stop_exits(profile: Profile | None) -> tuple[Target, ...]:
    """The exits that end the shot (module doc, 1.0.0b3): the ``gte``
    weight and ratio exits of the last phase, in their order; () for none."""
    if profile is None or not profile.phases:
        return ()
    return tuple(
        t
        for t in profile.phases[-1].targets
        if t.type in (TARGET_VOLUMETRIC, TARGET_RATIO) and t.operator == OPERATOR_GTE
    )


def manual_stop(profile: Profile | None) -> bool:
    """The profile is stopped by hand (module doc, 1.0.0b4): an own
    profile without stop exits. False for a built-in and for None."""
    return profile is not None and not profile.builtin and not stop_exits(profile)


def with_stop_exit(data: dict[str, Any], ratio: float) -> dict[str, Any]:
    """A copy of definition ``data`` (a duplicated built-in, 1.0.0b4) whose
    last phase ends the shot as the built-in did: a ``ratio gte <ratio>``
    exit, marked adjustable in the recipe (an ``x_params`` entry with a new
    key). With the target ratio off (``ratio`` <= 0) nothing is added: the
    copy is stopped by hand (user decision 2026-11-28). Nothing is added
    either when the last phase already has a stop exit or no room for
    another exit (TARGETS_MAX)."""
    out = copy.deepcopy(data)
    phases = out.get("phases")
    if ratio is None or ratio <= 0:
        return out
    if not isinstance(phases, list) or not phases or not isinstance(phases[-1], dict):
        return out
    last = phases[-1]
    targets = last.get("targets")
    targets = list(targets) if isinstance(targets, list) else []
    if _is_pause(last) or _has_stop_exit(targets) or len(targets) >= TARGETS_MAX:
        return out
    value = min(RATIO_TARGET_MAX, float(ratio))
    targets.append({"type": TARGET_RATIO, "operator": OPERATOR_GTE, "value": round(value, 2)})
    last["targets"] = targets
    params = out.get(X_PARAMS)
    params = list(params) if isinstance(params, list) else []
    params.append(
        {"phase": len(phases) - 1, "field": f"targets[{len(targets) - 1}].value"}
    )
    out[X_PARAMS] = params
    return assign_param_keys(out)


def _is_pause(phase: Any) -> bool:
    """A raw phase (JSON) is a pause: its only exit is a time (1.4.2b1)."""
    return (
        isinstance(phase, dict) and isinstance(phase.get("pump"), dict)
        and phase["pump"].get("target") == PUMP_TARGET_PAUSE
    )


def _has_stop_exit(targets: list[Any]) -> bool:
    """Raw exits (JSON) contain a ``gte`` weight or ratio exit."""
    return any(
        isinstance(t, dict)
        and t.get("type") in (TARGET_VOLUMETRIC, TARGET_RATIO)
        and t.get("operator", OPERATOR_GTE) == OPERATOR_GTE
        for t in targets
    )


# The range a top-level ratio had as the bean ratio's starting value up to
# 1.0.0b3 (``beans._ratio_ok``, the target ratio number's 0.5-5).
TOP_RATIO_MIN = 0.5
TOP_RATIO_MAX = 5.0

# ``lift_top_ratio`` outcomes besides a lifted one.
TOP_RATIO_NONE = "none"  # no top-level gte ratio entry
TOP_RATIO_LIFTED = "lifted"  # now the last phase's exit (adjustable)
TOP_RATIO_PHASE_WINS = "phase_wins"  # the last phase had a stop exit
TOP_RATIO_INVALID = "invalid"  # not a number in TOP_RATIO_MIN-MAX: kept
TOP_RATIO_FULL = "full"  # last phase has TARGETS_MAX exits: kept
TOP_RATIO_PAUSE = "pause"  # the last phase is a pause: kept
TOP_RATIO_PARAMS_FULL = "params_full"  # OWN_PARAMS_MAX x_params: kept


def _is_top_ratio(t: Any) -> bool:
    return (
        isinstance(t, dict)
        and t.get("type") == TARGET_RATIO
        and t.get("operator", OPERATOR_GTE) == OPERATOR_GTE
    )


def has_top_ratio(data: Any) -> bool:
    """The definition has a ``gte`` ratio target at the top level (a
    GaggiMate whole-profile target, ``lift_top_ratio``)."""
    if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
        return False
    return any(_is_top_ratio(t) for t in data["targets"])


def lift_top_ratio(data: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """A GaggiMate definition's top-level ratio target as a stop exit of
    its last phase (1.0.0b4, user decisions 2026-11-28). Up to 1.0.0b3 it
    was only the starting value of a bean's ratio for the profile.

    Returns (definition, outcome):
    - ``lifted``: ``ratio gte x`` appended to the last phase and marked
      adjustable in the recipe (an ``x_params`` entry with a new key); the
      top-level gte ratio entries are removed.
    - ``phase_wins``: the last phase already has a gte weight/ratio exit;
      that exit stays the target, the top-level ratio entries are removed.
    - ``invalid`` (the first such entry is no number in 0.5-5), ``full``
      (the last phase has TARGETS_MAX exits) or ``params_full`` (the
      profile has OWN_PARAMS_MAX recipe parameters: none of them is
      dropped for the new one): unchanged, nothing removed.
    - ``none``: no such entry, unchanged (the same object).
    Other top-level entries always stay (kept for the round trip, not
    evaluated). The import refuses ``invalid``/``full`` (``parse_profile(
    strict_top=True)``); a stored profile keeps them (stopped by hand)."""
    if not has_top_ratio(data):
        return data, TOP_RATIO_NONE
    first = next(t for t in data["targets"] if _is_top_ratio(t))
    value = first.get("value")
    phases = data.get("phases")
    last = phases[-1] if isinstance(phases, list) and phases else None
    targets = last.get("targets") if isinstance(last, dict) else None
    targets = list(targets) if isinstance(targets, list) else []
    rest = [t for t in data["targets"] if not _is_top_ratio(t)]

    def stripped() -> dict[str, Any]:
        out = copy.deepcopy(data)
        if rest:
            out["targets"] = copy.deepcopy(rest)
        else:
            out.pop("targets", None)
        return out

    if isinstance(last, dict) and _has_stop_exit(targets):
        return stripped(), TOP_RATIO_PHASE_WINS
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not TOP_RATIO_MIN <= value <= TOP_RATIO_MAX
        or not isinstance(last, dict)
    ):
        return data, TOP_RATIO_INVALID
    if _is_pause(last):
        # A pause has no room for another exit: it ends only by time.
        return data, TOP_RATIO_PAUSE
    if len(targets) >= TARGETS_MAX:
        return data, TOP_RATIO_FULL
    params_in = data.get(X_PARAMS)
    if isinstance(params_in, list) and len(params_in) >= OWN_PARAMS_MAX:
        return data, TOP_RATIO_PARAMS_FULL
    out = stripped()
    last_out = out["phases"][-1]
    new_targets = list(last_out.get("targets") or [])
    new_targets.append({"type": TARGET_RATIO, "operator": OPERATOR_GTE, "value": round(float(value), 2)})
    last_out["targets"] = new_targets
    params = out.get(X_PARAMS)
    params = list(params) if isinstance(params, list) else []
    params.append({"phase": len(out["phases"]) - 1, "field": f"targets[{len(new_targets) - 1}].value"})
    out[X_PARAMS] = params
    return assign_param_keys(out), TOP_RATIO_LIFTED


def stop_param_keys(profile: Profile | None) -> list[str]:
    """The keys of an own profile's parameters (``x_params``) that hold the
    value of one of its stop exits (1.0.0b3): a recipe that changes them
    changes the shot's target."""
    exits = stop_exits(profile)
    if not exits or profile is None:
        return []
    last = len(profile.phases) - 1
    keys = []
    for param in profile.own_params:
        match = _TARGET_FIELD_RE.match(param.field)
        if param.phase != last or not match:
            continue
        n = int(match.group(1))
        if n < len(profile.phases[last].targets) and profile.phases[last].targets[n] in exits:
            keys.append(param.key)
    return keys


def stop_target(profile: Profile | None, dose: float | None) -> tuple[float, str] | None:
    """The cup weight (g) at which ``profile`` ends the shot for ``dose``
    and the exit type that gives it (``volumetric`` or ``ratio``): the
    smallest of its stop exits (a ratio exit x the dose). None: no stop
    exit, or only ratio exits and no dose (``dose`` None or <= 0)."""
    best: tuple[float, str] | None = None
    for target in stop_exits(profile):
        if target.type == TARGET_RATIO:
            if dose is None or dose <= 0:
                continue
            grams = target.value * dose
        else:
            grams = target.value
        if best is None or grams < best[0]:
            best = (grams, target.type)
    return best


def label_key(label: str) -> str:
    """The case-insensitive identity of a label."""
    return str(label).strip().casefold()


def _num(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileError(f"{what} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise ProfileError(f"{what} must be a finite number")
    return value


class _Check:
    """Where parse errors go: raised at the first (``parse_profile``) or
    collected, each with its field path (``validate_profile``, the profile
    editor). The checks run in the same order either way, so the first
    collected error is the one ``parse_profile`` raises."""

    def __init__(
        self,
        collect: bool,
        strict_min: bool = False,
        pressure: bool = False,
        drop_pause_exits: bool = False,
    ) -> None:
        self.collect = collect
        # Load and import (1.4.2b1): the non-time exits of a pause are
        # dropped, not refused (``drop_pause_exits``).
        self.drop_pause_exits = drop_pause_exits
        # Pressure phases and pressure exits are accepted (a pressure sensor
        # is set up, or the profile is a built-in or a stored one).
        self.pressure = pressure
        # A weight target below WEIGHT_TARGET_MIN is an error (the editor,
        # the import); else it is read as the minimum (stored profiles).
        self.strict_min = strict_min
        self.errors: list[ProfileError] = []

    def fail(self, path: str, message: str, code: str = CODE_INVALID, **params: Any) -> None:
        err = ProfileError(message, path=path, code=code, params=params)
        if not self.collect:
            raise err
        self.errors.append(err)

    def number(self, value: Any, what: str, path: str) -> float | None:
        """``value`` as a finite number, else an error (None)."""
        try:
            return _num(value, what)
        except ProfileError as err:
            self.fail(path, str(err), CODE_REQUIRED if value is None else CODE_NUMBER)
            return None


def _parse_target(raw: Any, where: str, path: str, chk: _Check) -> Target | None:
    if not isinstance(raw, dict):
        chk.fail(path, f"{where}: a target must be an object", CODE_TYPE)
        return None
    ok = True
    kind = raw.get("type")
    if kind in TARGET_TYPES_STAGE2 or (kind == TARGET_PRESSURE and not chk.pressure):
        chk.fail(
            f"{path}.type",
            f"{where}: target type '{kind}' needs a pressure sensor",
            CODE_STAGE2,
        )
        ok = False
    elif kind not in TARGET_TYPES and kind != TARGET_PRESSURE:
        chk.fail(
            f"{path}.type",
            f"{where}: unknown target type {kind!r} "
            f"(supported: {', '.join(TARGET_TYPES)}"
            f"{', ' + TARGET_PRESSURE if chk.pressure else ''})",
            CODE_CHOICE,
        )
        ok = False
    operator = raw.get("operator", OPERATOR_GTE)
    if operator not in OPERATORS:
        chk.fail(f"{path}.operator", f"{where}: operator must be 'gte' or 'lte'", CODE_CHOICE)
        ok = False
    value = chk.number(raw.get("value"), f"{where}: target value", f"{path}.value")
    if value is None:
        return None
    if not ok:
        return None
    high = TARGET_MAX[kind]
    if kind == TARGET_VOLUMETRIC and 0.0 <= value < WEIGHT_TARGET_MIN:
        if chk.strict_min:
            chk.fail(
                f"{path}.value",
                f"{where}: {kind} target must be {WEIGHT_TARGET_MIN:g}-{high:g}",
                CODE_RANGE, min=WEIGHT_TARGET_MIN, max=high,
            )
            return None
        value = WEIGHT_TARGET_MIN
    if not 0.0 <= value <= high:
        chk.fail(
            f"{path}.value", f"{where}: {kind} target must be 0-{high:g}",
            CODE_RANGE, min=0.0, max=high,
        )
        return None
    return Target(kind, operator, value)


def _pressure_value(chk: _Check, value: Any, what: str, path: str) -> float | None:
    """A pressure in bar (a target or a cap): a number in
    PRESSURE_TARGET_MIN-PRESSURE_TARGET_MAX, else an error (None)."""
    number = chk.number(value, what, path)
    if number is None:
        return None
    if not PRESSURE_TARGET_MIN - 1e-9 <= number <= PRESSURE_TARGET_MAX:
        chk.fail(
            path,
            f"{what} must be {PRESSURE_TARGET_MIN:g}-{PRESSURE_TARGET_MAX:g} bar",
            CODE_RANGE, min=PRESSURE_TARGET_MIN, max=PRESSURE_TARGET_MAX,
        )
        return None
    return number


def _pressure_cap(chk: _Check, value: Any, what: str, path: str) -> float | None | bool:
    """The cap of a power or flow phase: a number in
    PRESSURE_TARGET_MIN-PRESSURE_TARGET_MAX, None for no cap (0 or less) or
    one that is ignored (out of range or no number when stored, or without
    a sensor), False for an error (import and editor with a sensor)."""
    strict = chk.strict_min and chk.pressure
    number = None
    try:
        number = _num(value, what)
    except ProfileError as err:
        if strict:
            chk.fail(path, str(err), CODE_NUMBER)
            return False
    if number is not None:
        if number <= 0.0:
            return None
        if PRESSURE_TARGET_MIN - 1e-9 <= number <= PRESSURE_TARGET_MAX:
            return number
        if strict:
            chk.fail(
                path,
                f"{what} must be {PRESSURE_TARGET_MIN:g}-{PRESSURE_TARGET_MAX:g} bar"
                " (0 = no limit)",
                CODE_RANGE, min=PRESSURE_TARGET_MIN, max=PRESSURE_TARGET_MAX,
            )
            return False
    if chk.pressure:
        _LOGGER.warning("%s (%r) is not a valid pressure cap: ignored", what, value)
    return None


def _parse_phase(raw: Any, index: int, chk: _Check) -> Phase | None:
    base = f"phases[{index}]"
    where = f"phase {index + 1}"
    if not isinstance(raw, dict):
        chk.fail(base, f"{where} must be an object", CODE_TYPE)
        return None
    ok = True
    name = raw.get("name", f"Phase {index + 1}")
    if not isinstance(name, str):
        chk.fail(f"{base}.name", f"{where}: name must be a string", CODE_TYPE)
        name = ""
        ok = False
    name = name.strip() or f"Phase {index + 1}"
    where = f"phase {index + 1} ({name})"
    if "valve" in raw:
        valve = raw["valve"]
        if valve in (0, False):
            chk.fail(
                f"{base}.valve",
                f"{where}: valve 0 is not supported: the machine's valve is "
                "not controllable, only its normal brewing position (1)",
                CODE_CHOICE,
            )
            ok = False
        elif valve not in (1, True):
            chk.fail(f"{base}.valve", f"{where}: valve must be 1", CODE_CHOICE)
            ok = False
    time_exit = raw.get("duration") is not None
    if not time_exit:
        # No time exit: the hidden limit still ends the phase.
        duration: float | None = DURATION_MAX
    else:
        duration = chk.number(raw.get("duration"), f"{where}: duration", f"{base}.duration")
    if duration is None:
        ok = False
    elif time_exit and not 0.0 < duration <= DURATION_MAX:
        chk.fail(
            f"{base}.duration", f"{where}: duration must be > 0 and <= {DURATION_MAX:g} s",
            CODE_RANGE, min=0.0, max=DURATION_MAX, min_open=True,
        )
        ok = False
    pump = raw.get("pump")
    power: float | None = None
    flow: float | None = None
    pause = False
    pressure: float | None = None
    flow_limit: float | None = None
    pressure_cap: float | None = None
    if isinstance(pump, dict):
        target = pump.get(
            "target",
            PUMP_TARGET_FLOW if "flow" in pump
            else PUMP_TARGET_POWER if "power" in pump
            else None,
        )
        if target == PUMP_TARGET_PAUSE:
            pause = True
            power = 0.0
        elif target == PUMP_TARGET_PRESSURE and not chk.pressure:
            chk.fail(
                f"{base}.pump",
                f"{where}: pump target 'pressure' needs a pressure sensor",
                CODE_STAGE2,
            )
            ok = False
        elif target == PUMP_TARGET_PRESSURE:
            pressure = _pressure_value(
                chk, pump.get("pressure"), f"{where}: pump pressure", f"{base}.pump.pressure"
            )
            if pressure is None:
                ok = False
            if pump.get("flow") is not None:
                # 0 (or less) = no limit (GaggiMate writes ``flow: 0`` on a
                # pressure phase, 1.2.0a1 review F1).
                flow_limit = chk.number(
                    pump.get("flow"), f"{where}: pump flow", f"{base}.pump.flow"
                )
                if flow_limit is None:
                    ok = False
                elif flow_limit <= 0.0:
                    flow_limit = None
                elif flow_limit > FLOW_TARGET_MAX:
                    chk.fail(
                        f"{base}.pump.flow",
                        f"{where}: pump flow limit must be <= {FLOW_TARGET_MAX:g} g/s",
                        CODE_RANGE, min=0.0, max=FLOW_TARGET_MAX, min_open=True,
                    )
                    flow_limit = None
                    ok = False
        elif target not in (PUMP_TARGET_FLOW, PUMP_TARGET_POWER):
            chk.fail(
                f"{base}.pump",
                f"{where}: pump target must be 'flow', 'power', 'pressure' or 'pause'",
                CODE_CHOICE,
            )
            ok = False
        elif target == PUMP_TARGET_POWER:
            power = chk.number(pump.get("power"), f"{where}: pump power", f"{base}.pump.power")
            if power is None:
                ok = False
            elif not 0.0 <= power <= POWER_MAX:
                chk.fail(
                    f"{base}.pump.power", f"{where}: pump power must be 0-100 %",
                    CODE_RANGE, min=0.0, max=POWER_MAX,
                )
                ok = False
        else:
            flow = chk.number(pump.get("flow"), f"{where}: pump flow", f"{base}.pump.flow")
            if flow is None:
                ok = False
            elif not 0.0 < flow <= FLOW_TARGET_MAX:
                chk.fail(
                    f"{base}.pump.flow",
                    f"{where}: pump flow must be > 0 and <= {FLOW_TARGET_MAX:g} g/s",
                    CODE_RANGE, min=0.0, max=FLOW_TARGET_MAX, min_open=True,
                )
                ok = False
        if target in (PUMP_TARGET_FLOW, PUMP_TARGET_POWER) and pump.get("pressure") is not None:
            # The cap of a power or flow phase (GaggiMate: the pressure as a limit).
            # 0 (or less) = no cap (GaggiMate writes ``pressure: 0`` on
            # switching to flow). A cap out of range is refused by the
            # import and the editor (with a sensor); a stored profile or one
            # without a sensor is never dropped for it: the cap is ignored.
            pressure_cap = _pressure_cap(
                chk, pump.get("pressure"), f"{where}: pressure limit", f"{base}.pump.pressure"
            )
            if pressure_cap is False:
                pressure_cap = None
                ok = False
    elif pump is None:
        chk.fail(
            f"{base}.pump",
            f"{where}: pump is required (power %, a flow or pressure target or a pause)",
            CODE_REQUIRED,
        )
        ok = False
    else:
        power = chk.number(pump, f"{where}: pump", f"{base}.pump")
        if power is None:
            ok = False
        elif not 0.0 <= power <= POWER_MAX:
            chk.fail(
                f"{base}.pump", f"{where}: pump power must be 0-100 %",
                CODE_RANGE, min=0.0, max=POWER_MAX,
            )
            ok = False
    transition = TRANSITION_INSTANT
    transition_duration = 0.0
    trans = raw.get("transition")
    if trans is not None:
        if not isinstance(trans, dict):
            chk.fail(f"{base}.transition", f"{where}: transition must be an object", CODE_TYPE)
            ok = False
        else:
            transition = trans.get("type", TRANSITION_INSTANT)
            if transition not in TRANSITIONS:
                chk.fail(
                    f"{base}.transition.type",
                    f"{where}: transition type must be one of {', '.join(TRANSITIONS)}",
                    CODE_CHOICE,
                )
                ok = False
            on = trans.get("target", "time")
            if on in ("volumetric", "pumped"):
                chk.fail(
                    f"{base}.transition.target",
                    f"{where}: transitions over '{on}' are not supported "
                    "(time only; pumped volume needs stage 2)",
                    CODE_STAGE2,
                )
                ok = False
            elif on != "time":
                chk.fail(
                    f"{base}.transition.target",
                    f"{where}: transition target must be 'time'", CODE_CHOICE,
                )
                ok = False
            td = chk.number(
                trans.get("duration", 0.0), f"{where}: transition duration",
                f"{base}.transition.duration",
            )
            if td is None:
                ok = False
            elif not 0.0 <= td <= DURATION_MAX:
                chk.fail(
                    f"{base}.transition.duration",
                    f"{where}: transition duration must be 0-{DURATION_MAX:g} s",
                    CODE_RANGE, min=0.0, max=DURATION_MAX,
                )
                ok = False
            else:
                transition_duration = td
    raw_targets = raw.get("targets", [])
    if raw_targets is None:
        raw_targets = []
    targets: list[Target] = []
    if pause and not time_exit:
        # A pause always has a time (1.4.2b1): it is never completed silently.
        chk.fail(
            f"{base}.duration", f"{where}: a pause needs a time", CODE_PAUSE_NO_TIME
        )
        ok = False
    if pause and isinstance(raw_targets, list) and raw_targets:
        # With the pump off no other exit makes sense: a pause ends by time.
        chk.fail(
            f"{base}.targets", f"{where}: a pause allows only a time exit",
            CODE_PAUSE_TIME_ONLY,
        )
        ok = False
    elif not isinstance(raw_targets, list):
        chk.fail(f"{base}.targets", f"{where}: targets must be a list", CODE_TYPE)
        ok = False
    elif len(raw_targets) > TARGETS_MAX:
        chk.fail(
            f"{base}.targets", f"{where}: at most {TARGETS_MAX} targets",
            CODE_TOO_MANY, max=TARGETS_MAX,
        )
        ok = False
    else:
        for i, t in enumerate(raw_targets):
            parsed = _parse_target(t, where, f"{base}.targets[{i}]", chk)
            if parsed is None:
                ok = False
            else:
                targets.append(parsed)
    if ok and not time_exit and not targets:
        chk.fail(
            f"{base}.targets",
            f"{where}: a phase needs at least one exit (a duration or a target)",
            CODE_NO_EXIT,
        )
        ok = False
    if not ok:
        return None
    return Phase(
        name=name,
        time_exit=time_exit,
        duration=duration,
        power=power,
        flow=flow,
        transition=transition,
        transition_duration=transition_duration,
        targets=tuple(targets),
        pause=pause,
        pressure=pressure,
        flow_limit=flow_limit,
        pressure_cap=pressure_cap,
    )


def _parse_own_params(
    raw: Any, phases: tuple[Phase | None, ...], chk: _Check
) -> tuple[OwnParam, ...]:
    """An own profile's ``x_params`` (1.0.0): the values a recipe stores,
    ``[{key, phase, field}]``. ``phase``: the phase's index; ``field``:
    "power" (a power phase's pump %), "flow" (a flow phase's target g/s),
    "duration" (max. s) or "targets[N].value" (an exit's value). ``key``:
    stable (``OWN_PARAM_RE``, unique in the profile), what recipes store the
    value under; a missing key is an error here (``assign_param_keys`` gives
    one when the editor saves)."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        chk.fail(X_PARAMS, f"{X_PARAMS} must be a list", CODE_TYPE)
        return ()
    if len(raw) > OWN_PARAMS_MAX:
        chk.fail(X_PARAMS, f"at most {OWN_PARAMS_MAX} {X_PARAMS}", CODE_TOO_MANY, max=OWN_PARAMS_MAX)
        return ()
    out: list[OwnParam] = []
    keys: set[str] = set()
    places: set[tuple[int, str]] = set()
    for i, item in enumerate(raw):
        path = f"{X_PARAMS}[{i}]"
        if not isinstance(item, dict):
            chk.fail(path, f"{path} must be an object", CODE_TYPE)
            continue
        index = item.get("phase")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(phases):
            chk.fail(f"{path}.phase", f"{path}: phase must be a phase index", CODE_INVALID)
            continue
        fld = item.get("field")
        if not isinstance(fld, str) or not (
            fld in (PARAM_FIELD_POWER, PARAM_FIELD_FLOW, PARAM_FIELD_DURATION, PARAM_FIELD_PRESSURE)
            or _TARGET_FIELD_RE.match(fld)
        ):
            chk.fail(
                f"{path}.field",
                f"{path}: field {fld!r} is not an adjustable value of phase {index + 1}",
                CODE_PARAM,
            )
            continue
        key = item.get("key")
        if not isinstance(key, str) or not OWN_PARAM_RE.match(key):
            chk.fail(
                f"{path}.key",
                f"{path}: key must match {OWN_PARAM_RE.pattern}",
                CODE_REQUIRED if key is None else CODE_INVALID,
            )
            continue
        if key in keys:
            chk.fail(f"{path}.key", f"{path}: key '{key}' is used twice", CODE_TAKEN)
            continue
        fld = item.get("field")
        phase = phases[index]
        if phase is None:
            continue  # the phase has errors of its own
        if not isinstance(fld, str) or not param_field_fits(phase, fld):
            chk.fail(
                f"{path}.field",
                f"{path}: field {fld!r} is not an adjustable value of phase {index + 1}",
                CODE_PARAM,
            )
            continue
        if (index, fld) in places:
            chk.fail(f"{path}.field", f"{path}: phase {index + 1} {fld} is listed twice", CODE_TAKEN)
            continue
        keys.add(key)
        places.add((index, fld))
        out.append(OwnParam(key, index, fld))
    return tuple(out)


def _parse(
    data: Any, builtin: bool, chk: _Check, strict_top: bool = False
) -> Profile | None:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as err:
            chk.fail("", f"not valid JSON: {err}", CODE_TYPE)
            return None
    if not isinstance(data, dict):
        chk.fail("", "a profile must be a JSON object", CODE_TYPE)
        return None
    if builtin:
        chk.pressure = True  # a built-in is valid whatever the station has
    # The library's stored id (0.9.0) is not part of a definition.
    # The removed ``x_first_drop_deadline`` is ignored and not kept (1.1.4b2).
    data = {k: v for k, v in data.items() if k not in (X_ID, X_FIRST_DROP_DEADLINE)}
    ok = True
    fmt = data.get(X_FORMAT, FORMAT_LEGACY)
    if isinstance(fmt, bool) or fmt not in (FORMAT_LEGACY, FORMAT_CURRENT):
        chk.fail(
            X_FORMAT,
            f"{X_FORMAT} must be {FORMAT_LEGACY} or {FORMAT_CURRENT} "
            "(a profile from a newer version?)",
            CODE_CHOICE,
        )
        ok = False
    else:
        # Legacy (no marker): numeric 0 was a pause (module doc).
        data = to_current_format(data)
        if chk.drop_pause_exits:
            data, _ = drop_pause_exits(data)
    if not builtin and isinstance(data, dict):
        # 1.0.0b4: a top-level ratio target becomes the last phase's stop
        # exit (``lift_top_ratio``), on import, in the editor and when a
        # profile stored before is loaded. The import refuses one it
        # cannot take over (strict); elsewhere it stays as it is.
        data, outcome = lift_top_ratio(data)
        if strict_top and outcome == TOP_RATIO_INVALID:
            chk.fail(
                "targets",
                "the top-level ratio target must be a number from "
                f"{TOP_RATIO_MIN:g} to {TOP_RATIO_MAX:g} (it becomes a 'ratio >=' "
                "exit of the last phase)",
                CODE_RANGE, min=TOP_RATIO_MIN, max=TOP_RATIO_MAX,
            )
            ok = False
        elif strict_top and outcome == TOP_RATIO_PARAMS_FULL:
            chk.fail(
                "targets",
                "the top-level ratio target cannot become an exit of the last "
                f"phase adjustable in recipes: the profile already has "
                f"{OWN_PARAMS_MAX} adjustable values ({X_PARAMS})",
                CODE_TOO_MANY, max=OWN_PARAMS_MAX,
            )
            ok = False
        elif strict_top and outcome == TOP_RATIO_PAUSE:
            chk.fail(
                "targets",
                "the top-level ratio target cannot become an exit of the last "
                "phase: the last phase is a pause (a pause ends only by time)",
                CODE_PAUSE_TIME_ONLY,
            )
            ok = False
        elif strict_top and outcome == TOP_RATIO_FULL:
            chk.fail(
                "targets",
                "the top-level ratio target cannot become an exit of the last "
                f"phase: it already has {TARGETS_MAX} exits",
                CODE_TOO_MANY, max=TARGETS_MAX,
            )
            ok = False
    label = data.get("label")
    if not isinstance(label, str) or not label.strip():
        chk.fail("label", "label is required", CODE_REQUIRED)
        label = ""
        ok = False
    label = label.strip()
    if len(label) > LABEL_MAX:
        chk.fail("label", f"label must be at most {LABEL_MAX} characters", CODE_TOO_LONG, max=LABEL_MAX)
        ok = False
    elif label and label_key(label) in RESERVED_LABELS:
        chk.fail("label", f"label '{label}' is reserved", CODE_RESERVED)
        ok = False
    kind = data.get("type", TYPE_PRO)
    if kind not in PROFILE_TYPES:
        chk.fail("type", "type must be 'standard' or 'pro'", CODE_CHOICE)
        ok = False
    description = data.get("description") or ""
    if not isinstance(description, str):
        chk.fail("description", "description must be a string", CODE_TYPE)
        description = ""
        ok = False
    throttle = data.get(X_THROTTLE)
    if throttle is not None:
        if not builtin:
            chk.fail(X_THROTTLE, f"{X_THROTTLE} is reserved for the built-in profile", CODE_RESERVED)
            ok = False
        elif throttle != THROTTLE_TARGET_TIME:
            chk.fail(X_THROTTLE, f"{X_THROTTLE} must be '{THROTTLE_TARGET_TIME}'", CODE_CHOICE)
            ok = False
    phases = data.get("phases")
    parsed: tuple[Phase | None, ...] = ()
    if not isinstance(phases, list) or not phases:
        chk.fail("phases", "phases must be a non-empty list", CODE_TOO_FEW, min=1)
        ok = False
    elif len(phases) > PHASES_MAX:
        chk.fail("phases", f"at most {PHASES_MAX} phases", CODE_TOO_MANY, max=PHASES_MAX)
        ok = False
    else:
        parsed = tuple(_parse_phase(p, i, chk) for i, p in enumerate(phases))
        if any(p is None for p in parsed):
            ok = False
    # Built-ins declare theirs in BUILTIN_PARAMS (global settings).
    own = () if builtin else _parse_own_params(data.get(X_PARAMS), parsed, chk)
    if not ok or len(chk.errors):
        return None
    return Profile(
        label=label,
        type=kind,
        description=description,
        phases=tuple(p for p in parsed if p is not None),
        throttle=throttle,
        builtin=builtin,
        raw=copy.deepcopy(data),
        x_params=tuple(p.key for p in own),
        own_params=own,
    )


def parse_profile(
    data: Any,
    *,
    builtin: bool = False,
    strict_top: bool = False,
    strict_min: bool = False,
    pressure: bool = False,
    drop_pause_exits: bool = False,
) -> Profile:
    """Validate GaggiMate-subset JSON (an object or its JSON text).

    Raises ``ProfileError`` (the first problem) with an English reason and
    the field's ``path``. ``x_throttle`` is only allowed for built-ins (the
    Zielzeit profile); ``x_params`` (1.0.0) only counts for own profiles.
    ``strict_top`` (the import, 1.0.0b4): a top-level ratio target that
    cannot become the last phase's exit is an error (``lift_top_ratio``).
    ``strict_min`` (the import, 1.1.3b6): a weight target below
    ``WEIGHT_TARGET_MIN`` is an error; else (a stored profile) it is read as
    the minimum. ``pressure`` (1.2.0a1): pressure phases and pressure exits
    are accepted (a pressure sensor is set up; built-ins and stored profiles
    always); else they are refused with "needs a pressure sensor".
    ``drop_pause_exits`` (load and import, 1.4.2b1): the non-time exits of a
    pause are dropped; else they are refused (a pause ends only by time)."""
    profile = _parse(
        data, builtin,
        _Check(
            collect=False, strict_min=strict_min, pressure=pressure,
            drop_pause_exits=drop_pause_exits,
        ),
        strict_top,
    )
    assert profile is not None  # strict: any problem raised
    return profile


def validate_profile(
    data: Any, *, builtin: bool = False, pressure: bool = False
) -> tuple[Profile | None, list[ProfileError]]:
    """Like ``parse_profile`` but every problem, each with its field path
    (e.g. ``phases[2].duration``): the profile editor shows them at their
    fields. (profile, []) when valid, (None, errors) otherwise."""
    chk = _Check(collect=True, strict_min=True, pressure=pressure)
    profile = _parse(data, builtin, chk)
    return (profile, []) if not chk.errors else (None, chk.errors)


def param_field_fits(phase: Phase, fld: str) -> bool:
    """Whether ``fld`` names an adjustable value of ``phase``: "power" of a
    power phase (not a pause), "flow" of a flow phase, "duration",
    "targets[N].value" of one of its exits."""
    if fld == PARAM_FIELD_POWER:
        return phase.power is not None and not phase.pause
    if fld == PARAM_FIELD_FLOW:
        return phase.flow is not None
    if fld == PARAM_FIELD_PRESSURE:
        return phase.pressure is not None
    if fld == PARAM_FIELD_DURATION:
        return phase.time_exit
    match = _TARGET_FIELD_RE.match(fld)
    return bool(match) and int(match.group(1)) < len(phase.targets)


def own_param_value(profile: Profile, param: OwnParam) -> float | None:
    """An own parameter's value in ``profile``'s definition (None when the
    field is gone)."""
    if param.phase >= len(profile.phases):
        return None
    phase = profile.phases[param.phase]
    if not param_field_fits(phase, param.field):
        return None
    if param.field == PARAM_FIELD_POWER:
        return phase.power
    if param.field == PARAM_FIELD_FLOW:
        return phase.flow
    if param.field == PARAM_FIELD_PRESSURE:
        return phase.pressure
    if param.field == PARAM_FIELD_DURATION:
        return phase.duration
    match = _TARGET_FIELD_RE.match(param.field)
    assert match is not None
    return phase.targets[int(match.group(1))].value


def own_param_values(profile: Profile) -> dict[str, float]:
    """The definition's values of an own profile's parameters."""
    out: dict[str, float] = {}
    for param in profile.own_params:
        value = own_param_value(profile, param)
        if value is not None:
            out[param.key] = value
    return out


def own_param_range(profile: Profile, param: OwnParam) -> tuple[float, float]:
    """The range a value of ``param`` is clamped to when it is applied."""
    if param.field == PARAM_FIELD_POWER:
        return (0.0, POWER_MAX)  # profile %: 0 = the pump minimum
    if param.field == PARAM_FIELD_FLOW:
        return (0.1, FLOW_TARGET_MAX)
    if param.field == PARAM_FIELD_PRESSURE:
        return (PRESSURE_TARGET_MIN, PRESSURE_TARGET_MAX)
    if param.field == PARAM_FIELD_DURATION:
        return (0.1, DURATION_MAX)
    match = _TARGET_FIELD_RE.match(param.field)
    phase = profile.phases[param.phase]
    target = phase.targets[int(match.group(1))] if match else None
    if target is not None and target.type == TARGET_VOLUMETRIC:
        return (WEIGHT_TARGET_MIN, TARGET_MAX[target.type])
    return (0.0, TARGET_MAX[target.type] if target else 0.0)


def own_param_setting_range(profile: Profile, param: OwnParam) -> tuple[float, float]:
    """The range a value may be *set* in (the recipe tile, ``set_param``):
    ``own_param_range`` (what a brew clamps to), but not below what the
    profile editor allows for the field - a duration is at least 0.5 s there,
    so the tile's "-" never goes below the editor's minimum."""
    low, high = own_param_range(profile, param)
    if param.field == PARAM_FIELD_DURATION:
        low = max(low, DURATION_EDITOR_MIN)
    return (low, high)


# What a card needs to show and step an own parameter (1.0.2b2): the
# unit, the step (as the profile editor steps the same field) and the
# order within a phase (the pump value, the duration, then the exits).
_PARAM_UNITS = {
    PARAM_FIELD_POWER: "%",
    PARAM_FIELD_FLOW: "g/s",
    PARAM_FIELD_PRESSURE: "bar",
    TARGET_PRESSURE: "bar",
    PARAM_FIELD_DURATION: "s",
    TARGET_VOLUMETRIC: "g",
    TARGET_FLOW: "g/s",
    TARGET_RATIO: None,
}
_PARAM_STEPS = {
    PARAM_FIELD_POWER: 5.0,
    PARAM_FIELD_FLOW: 0.1,
    PARAM_FIELD_PRESSURE: PRESSURE_STEP,
    TARGET_PRESSURE: PRESSURE_STEP,
    PARAM_FIELD_DURATION: 0.5,
    TARGET_VOLUMETRIC: 0.5,
    TARGET_FLOW: 0.1,
    TARGET_RATIO: 0.1,
}


def own_param_spec(profile: Profile, param: OwnParam) -> dict[str, Any]:
    """How an own parameter is shown and set (1.0.2b2): ``field`` ("power",
    "flow", "duration" or "target"), for an exit its ``target_type`` and
    ``target_index``, the ``unit`` (None: a ratio has none), ``min`` and
    ``max`` (``own_param_setting_range``: the range a value set for a recipe
    must lie in; a brew clamps to the wider ``own_param_range``), the ``step`` the profile editor
    uses for the field and ``order`` (position within its phase)."""
    low, high = own_param_setting_range(profile, param)
    match = _TARGET_FIELD_RE.match(param.field)
    spec: dict[str, Any] = {"field": param.field}
    kind = param.field
    order = {
        PARAM_FIELD_POWER: 0, PARAM_FIELD_FLOW: 0, PARAM_FIELD_PRESSURE: 0,
        PARAM_FIELD_DURATION: 1,
    }.get(kind, 2)
    if match:
        n = int(match.group(1))
        kind = profile.phases[param.phase].targets[n].type
        spec.update(field="target", target_type=kind, target_index=n)
        order = 2 + n
    spec.update(unit=_PARAM_UNITS[kind], min=low, max=high, step=_PARAM_STEPS[kind], order=order)
    return spec


def _apply_own(profile: Profile, values: dict[str, float]) -> Profile:
    """``profile`` with its own parameters at ``values`` (clamped to their
    ranges); parameters without a value keep the definition's."""
    phases = list(profile.phases)
    changed = False
    for param in profile.own_params:
        value = values.get(param.key)
        if value is None or own_param_value(profile, param) is None:
            continue
        low, high = own_param_range(profile, param)
        value = min(high, max(low, float(value)))
        phase = phases[param.phase]
        if param.field == PARAM_FIELD_POWER:
            phase = dataclasses.replace(phase, power=value)
        elif param.field == PARAM_FIELD_FLOW:
            phase = dataclasses.replace(phase, flow=value)
        elif param.field == PARAM_FIELD_PRESSURE:
            phase = dataclasses.replace(phase, pressure=value)
        elif param.field == PARAM_FIELD_DURATION:
            phase = dataclasses.replace(phase, duration=value)
        else:
            match = _TARGET_FIELD_RE.match(param.field)
            assert match is not None
            n = int(match.group(1))
            targets = list(phase.targets)
            targets[n] = dataclasses.replace(targets[n], value=value)
            phase = dataclasses.replace(phase, targets=tuple(targets))
        if phase != phases[param.phase]:
            phases[param.phase] = phase
            changed = True
    return dataclasses.replace(profile, phases=tuple(phases)) if changed else profile


def _slug(text: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKD", text.casefold()):
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ch in " -_./" and out and out[-1] != "_":
            out.append("_")
    return "".join(out).strip("_")[:24] or "phase"


def param_key_for(phase_name: str, fld: str, taken: set[str]) -> str:
    """A new own parameter's key: from the phase name and the field when
    it is made (``p_<phase>_<field>``), numbered when taken; kept from then
    on (renaming or moving the phase does not change it)."""
    match = _TARGET_FIELD_RE.match(fld)
    what = f"exit{int(match.group(1)) + 1}" if match else fld
    base = f"p_{_slug(phase_name)}_{what}"
    key = base
    n = 1
    while key in taken:
        n += 1
        key = f"{base}_{n}"
    return key


def assign_param_keys(data: dict[str, Any]) -> dict[str, Any]:
    """A draft with a key for every ``x_params`` entry that has none (the
    editor's new "adjustable in recipe" switches); others keep theirs."""
    raw = data.get(X_PARAMS)
    if not isinstance(raw, list):
        return data
    phases = data.get("phases") if isinstance(data.get("phases"), list) else []
    taken = {
        p["key"] for p in raw
        if isinstance(p, dict) and isinstance(p.get("key"), str) and p["key"]
    }
    out = []
    for item in raw:
        index = item.get("phase") if isinstance(item, dict) else None
        fld = item.get("field") if isinstance(item, dict) else None
        valid_index = (
            isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(phases)
        )
        # Only well-formed entries get a key; anything else is left as it
        # is and reported by the validation at its field.
        valid_field = isinstance(fld, str) and (
            fld in (PARAM_FIELD_POWER, PARAM_FIELD_FLOW, PARAM_FIELD_DURATION, PARAM_FIELD_PRESSURE)
            or bool(_TARGET_FIELD_RE.match(fld))
        )
        if isinstance(item, dict) and not item.get("key") and valid_index and valid_field:
            phase = phases[index]
            name = phase.get("name") if isinstance(phase, dict) else None
            key = param_key_for(
                name if isinstance(name, str) and name.strip() else f"phase{index + 1}",
                fld,
                taken,
            )
            taken.add(key)
            item = {**item, "key": key}
        out.append(item)
    return {**data, X_PARAMS: out}

# --------------------------------------------------------------- built-ins
#
# UNTUNED starting values. No measurement on the target machine exists yet
# (the pump's stall threshold is unknown): they are derived from published
# Decent/Rao profiles. Since 1.0.0b2 their powers are profile % (scaled onto
# the usable range above the pump minimum, decision 0056; the numbers were
# kept, their meaning is the share of the usable range). Last phases run
# 120 s: longer than any espresso, the auto-stop ends the shot.

LAST_PHASE = 120.0

_BUILTIN_JSON: list[dict[str, Any]] = [
    {
        "label": PROFILE_STANDARD,
        "type": TYPE_STANDARD,
        "description": (
            "Constant pump power for the whole shot: the 'Standard pump "
            "power' setting (default 100 %, as without profiles); the "
            "setting is not part of this definition."
        ),
        "phases": [
            {"name": "brew", "valve": 1,
             "duration": LAST_PHASE, "pump": 100},
        ],
    },
    {
        "label": PROFILE_SOFT_PI,
        "type": TYPE_PRO,
        "description": (
            "Gentle preinfusion at 40 % (of the usable range above the pump "
            "minimum) until 2 g in the cup or 15 s, then a 4 s linear ramp to "
            "100 %. Untuned starting values."
        ),
        "phases": [
            {"name": "preinfusion", "valve": 1,
             "duration": 15, "pump": 40,
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 2}]},
            {"name": "brew", "valve": 1,
             "duration": LAST_PHASE, "pump": 100,
             "transition": {"type": TRANSITION_LINEAR, "duration": 4}},
        ],
    },
    {
        "label": PROFILE_BLOOMING,
        "type": TYPE_PRO,
        "description": (
            "Blooming espresso after Rao/Decent: fill at 100 % until the "
            "first drops (1.5 g) or 12 s, pump off for 30 s, 5 s ramp into a "
            "flow target of 2.2 g/s. Untuned starting values."
        ),
        "phases": [
            {"name": "fill", "valve": 1,
             "duration": 12, "pump": 100,
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 1.5}]},
            {"name": "bloom", "valve": 1,
             "duration": 30, "pump": {"target": PUMP_TARGET_PAUSE}},
            {"name": "flow", "valve": 1,
             "duration": LAST_PHASE,
             "pump": {"target": PUMP_TARGET_FLOW, "flow": 2.2},
             "transition": {"type": TRANSITION_LINEAR, "duration": 5}},
        ],
    },
    {
        "label": PROFILE_ALLONGE,
        "type": TYPE_PRO,
        "description": (
            "Allongé after Rao: 100 % until the first drops (1.5 g) or 12 s, "
            "then a flow target: the 'Allongé flow target' setting (default "
            "4.5 g/s, the value below; the setting is not part of this "
            "definition); coarse grind, about 1:5. Untuned starting values."
        ),
        "phases": [
            {"name": "fill", "valve": 1,
             "duration": 12, "pump": 100,
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 1.5}]},
            {"name": "flow", "valve": 1,
             "duration": LAST_PHASE,
             "pump": {"target": PUMP_TARGET_FLOW, "flow": 4.5}},
        ],
    },
    {
        "label": PROFILE_LEVER,
        "type": TYPE_PRO,
        "description": (
            "Lever approximation: 100 % until 4 g in the cup (at most 20 s), "
            "hold 100 % for 8 s, then a linear decline to 60 % (of the usable "
            "range above the pump minimum) over 20 s and hold. Untuned "
            "starting values."
        ),
        "phases": [
            {"name": "fill", "valve": 1,
             "duration": 20, "pump": 100,
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 4}]},
            {"name": "peak", "valve": 1,
             "duration": 8, "pump": 100},
            {"name": "decline", "valve": 1,
             "duration": LAST_PHASE, "pump": 60,
             "transition": {"type": TRANSITION_LINEAR, "duration": 20}},
        ],
    },
    {
        "label": PROFILE_TARGET_TIME,
        "type": TYPE_STANDARD,
        "description": (
            "Full power; a shot predicted too fast is slowed down to the "
            "target shot time (the pump throttle of 0.6.0)."
        ),
        X_THROTTLE: THROTTLE_TARGET_TIME,
        "phases": [
            {"name": "brew", "valve": 1,
             "duration": LAST_PHASE, "pump": 100},
        ],
    },
    {
        "label": PROFILE_CLASSIC_9,
        "type": TYPE_PRO,
        "description": (
            "Needs the pressure sensor. Preinfusion at 3 bar until 1 g in the "
            "cup or 12 s, then 9 bar, reached over 2 s (ease-in), until the "
            "auto-stop. Untuned starting values."
        ),
        "phases": [
            {"name": "preinfusion", "valve": 1,
             "duration": 12, "pump": {"target": PUMP_TARGET_PRESSURE, "pressure": 3},
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 1}]},
            {"name": "brew", "valve": 1,
             "duration": LAST_PHASE, "pump": {"target": PUMP_TARGET_PRESSURE, "pressure": 9},
             "transition": {"type": TRANSITION_EASE_IN, "duration": 2}},
        ],
    },
    {
        "label": PROFILE_LEVER_9_6,
        "type": TYPE_PRO,
        "description": (
            "Needs the pressure sensor. Lever style: preinfusion at 3 bar "
            "until 1 g in the cup or 12 s, 9 bar for 8 s, then a linear "
            "decline to 6 bar over 15 s and hold, until the auto-stop. "
            "Untuned starting values."
        ),
        "phases": [
            {"name": "preinfusion", "valve": 1,
             "duration": 12, "pump": {"target": PUMP_TARGET_PRESSURE, "pressure": 3},
             "targets": [{"type": TARGET_VOLUMETRIC, "operator": OPERATOR_GTE, "value": 1}]},
            {"name": "peak", "valve": 1,
             "duration": 8, "pump": {"target": PUMP_TARGET_PRESSURE, "pressure": 9}},
            {"name": "decline", "valve": 1,
             "duration": LAST_PHASE, "pump": {"target": PUMP_TARGET_PRESSURE, "pressure": 6},
             "transition": {"type": TRANSITION_LINEAR, "duration": 15}},
        ],
    },
]

# Adjustable parameters (0.9.0, decision 0055): a setting that shapes a
# profile's shot and that a recipe stores for it. The settings themselves
# are the global numbers of the same key (the values for brews without a
# recipe); a recipe stores values only for its profile's ``x_params``.
PARAM_STANDARD_POWER = "standard_pump_power"  # %, the Standard's power
PARAM_TARGET_TIME = "target_shot_time"  # s, the throttle's target
PARAM_ALLONGE_FLOW = "allonge_flow"  # g/s, Allongé's flow target
# The throttle floor ("throttle_floor") was a parameter of Target time up
# to 1.0.0b1; since 1.0.0b2 the pump minimum is a measured property of the
# machine, not of a recipe: a stored value is ignored (decision 0056).
PARAMS: tuple[str, ...] = (
    PARAM_STANDARD_POWER,
    PARAM_TARGET_TIME,
    PARAM_ALLONGE_FLOW,
)
ALLONGE_FLOW_DEFAULT = 4.5  # g/s, the built-in definition's flow target
ALLONGE_FLOW_MIN = 0.5
ALLONGE_FLOW_MAX = FLOW_TARGET_MAX
BUILTIN_PARAMS: dict[str, tuple[str, ...]] = {
    PROFILE_STANDARD: (PARAM_STANDARD_POWER,),
    PROFILE_TARGET_TIME: (PARAM_TARGET_TIME,),
    PROFILE_ALLONGE: (PARAM_ALLONGE_FLOW,),
}

BUILTINS: tuple[Profile, ...] = tuple(
    dataclasses.replace(
        parsed := parse_profile(p, builtin=True, pressure=True),
        id=parsed.key,
        x_params=BUILTIN_PARAMS.get(parsed.key, ()),
    )
    for p in ({**j, X_FORMAT: FORMAT_CURRENT} for j in _BUILTIN_JSON)
)
BUILTIN_LABELS = tuple(p.label for p in BUILTINS)


def builtin(label: str) -> Profile | None:
    """The built-in profile with this id or pre-0.7.0b5 label
    (case-insensitive)."""
    pid = builtin_id(label)
    return next((p for p in BUILTINS if p.key == pid), None) if pid else None


def with_params(profile: Profile, values: dict[str, float]) -> Profile:
    """The profile as it runs with these parameter values (only its own
    ``x_params`` count): the Standard's power on its phases (full power
    leaves it as it is; profile %, scaled like any phase power), Allongé's
    flow target on its flow phases. The pump minimum and the target time
    act in the run and the throttle, not in the definition. An own profile (1.0.0): its ``x_params`` values on their
    phase fields (clamped to their ranges)."""
    if profile.own_params:
        return _apply_own(profile, values)
    params = profile.x_params
    if PARAM_STANDARD_POWER in params:
        power = values.get(PARAM_STANDARD_POWER)
        if power is not None and power < POWER_MAX:
            profile = dataclasses.replace(
                profile,
                phases=tuple(
                    dataclasses.replace(p, power=power) for p in profile.phases
                ),
            )
    if PARAM_ALLONGE_FLOW in params:
        flow = values.get(PARAM_ALLONGE_FLOW)
        if flow is not None:
            profile = dataclasses.replace(
                profile,
                phases=tuple(
                    dataclasses.replace(p, flow=float(flow)) if p.flow is not None else p
                    for p in profile.phases
                ),
            )
    return profile


def params_revision(profile: Profile, values: dict[str, float]) -> str:
    """The definition revision plus the profile's parameter values: changes
    when one of them changes (the profile preview refetches on it)."""
    own = {k: values.get(k) for k in profile.x_params}
    if not own:
        return profile.revision
    text = json.dumps(own, sort_keys=True, default=str)
    extra = hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:6]
    return f"{profile.revision}-{extra}"


def profile_id_for(label: str, taken: set[str] | frozenset[str] = frozenset()) -> str:
    """A new imported profile's id (0.9.0): derived from its label, so the
    same label gives the same id (the ids of profiles stored before 0.9.0
    come out the same on every start until they are saved, and a profile
    deleted and imported again finds the bean ratios remembered for it);
    numbered when taken (a profile renamed later keeps its id)."""
    digest = hashlib.sha1(label_key(label).encode("utf-8"), usedforsecurity=False)
    base = f"u{digest.hexdigest()[:12]}"
    pid = base
    n = 1
    while pid in taken:
        n += 1
        pid = f"{base}-{n}"
    return pid


# ---------------------------------------------------------------- library

ERR_BUILTIN = "profile_builtin"
ERR_EXISTS = "profile_exists"
ERR_UNKNOWN = "profile_unknown"
ERR_PRESSURE = "profile_needs_pressure"  # 1.2.0a1: no pressure sensor


class LibraryError(ValueError):
    """A library operation failed; ``key`` is the translation key."""

    def __init__(self, key: str, label: str) -> None:
        super().__init__(f"{key}: {label}")
        self.key = key
        self.label = label


class ProfileLibrary:
    """Built-ins plus user profiles and the active one (by label)."""

    def __init__(self, active: str = PROFILE_STANDARD) -> None:
        self.user: list[Profile] = []
        self.active_label = active
        # Ids given at the last ``load`` to profiles stored without one
        # (before 0.9.0): the store should be written once.
        self.ids_added = False
        # An invalid ``x_params`` (stored before 1.0.0) was dropped at the
        # last ``load``.
        self.params_dropped = False
        # The pour-over profiles (1.1.0b2, decision 0062) as (id, name)
        # pairs, set by the auto-stop: the profile select lists both kinds,
        # so a name or an id cannot be both (checked for new and renamed
        # profiles, not for stored ones at load).
        self.foreign: Callable[[], Iterable[tuple[str, str]]] = lambda: ()
        self._loading = False
        # A profile stored before 1.0.0b2 (no format marker) was converted
        # to the current format at the last ``load`` (numeric 0 -> pause):
        # the store should be written once.
        self.format_migrated = False
        # 1.0.0b4: a stored profile's top-level ratio target was moved into
        # its last phase at the last ``load``: written once like that.
        self.top_ratio_lifted = False
        self.pause_cleaned = False
        # 1.2.0a1: a stored profile was renamed at the last ``load`` because
        # its name became a built-in's: written once.
        self.labels_renamed = False
        # A working pressure sensor is set up (1.2.0a1, the control sets
        # ``pressure_fn``): the built-ins that need it are listed only then,
        # and a profile that needs it cannot be chosen without it.
        self.pressure_fn: Callable[[], bool] = lambda: False

    @property
    def pressure(self) -> bool:
        """A working pressure sensor is set up."""
        return bool(self.pressure_fn())

    @property
    def profiles(self) -> list[Profile]:
        """All profiles: built-ins first (those that need the pressure sensor
        only with one, or while one of them is the active profile: the
        choice stays visible until the user switches, F10), then user
        profiles in import order."""
        active = builtin(self.active_label)
        keep = active.id if active is not None else None
        return [
            *(
                p for p in BUILTINS
                if self.pressure or p.id not in PRESSURE_BUILTINS or p.id == keep
            ),
            *self.user,
        ]

    @property
    def labels(self) -> list[str]:
        return [p.label for p in self.profiles]

    def get(self, label: str | None) -> Profile | None:
        """By id (0.9.0) or label, case-insensitive; a built-in also by its
        pre-0.7.0b5 German label. An id wins over a label."""
        if label is None:
            return None
        found = builtin(label)
        if found is not None:
            return found
        key = label_key(label)
        return next((p for p in self.user if p.id.casefold() == key), None) or next(
            (p for p in self.user if p.key == key), None
        )

    def ref(self, label: str | None) -> str | None:
        """The id of the profile ``label`` names (id or label), None if
        there is none: what references store."""
        found = self.get(label)
        return found.id if found is not None else None

    @property
    def active(self) -> Profile:
        """The active profile (Standard if the stored one is gone)."""
        return self.get(self.active_label) or BUILTINS[0]

    def select(self, label: str) -> Profile:
        profile = self.get(label)
        if profile is None:
            raise LibraryError(ERR_UNKNOWN, label)
        if profile.needs_pressure and not self.pressure:
            raise LibraryError(ERR_PRESSURE, profile.label)
        self.active_label = profile.label
        return profile

    def add(self, profile: Profile, overwrite: bool = False) -> bool:
        """Add a user profile; True if it replaced one of the same label."""
        if reserved_label(profile.label):
            raise LibraryError(ERR_BUILTIN, profile.label)
        index = next(
            (i for i, p in enumerate(self.user) if p.key == profile.key), None
        )
        if index is not None:
            if not overwrite:
                raise LibraryError(ERR_EXISTS, profile.label)
            was_active = label_key(self.active_label) == profile.key
            # The same profile with a new definition: it keeps its id.
            self.user[index] = dataclasses.replace(
                profile, id=self.user[index].id, builtin=False
            )
            if was_active:
                self.active_label = profile.label
            return True
        if not self._loading and any(
            label_key(name) == profile.key for _, name in self.foreign()
        ):
            raise LibraryError(ERR_EXISTS, profile.label)
        taken = (
            {p.id for p in self.user} | {p.id for p in BUILTINS}
            | {i for i, _ in self.foreign()}
        )
        pid = profile.id if profile.id and profile.id not in taken else (
            profile_id_for(profile.label, taken)
        )
        self.user.append(dataclasses.replace(profile, id=pid, builtin=False))
        return False

    def replace(self, pid: str, profile: Profile) -> Profile:
        """Store a new definition for the user profile with id ``pid`` (the
        profile editor, 1.0.0): it keeps its id and place; its label may
        change, but not to a built-in's or another user profile's."""
        index = next((i for i, p in enumerate(self.user) if p.id == pid), None)
        if index is None:
            if builtin(pid) is not None:
                raise LibraryError(ERR_BUILTIN, pid)
            raise LibraryError(ERR_UNKNOWN, pid)
        if reserved_label(profile.label):
            raise LibraryError(ERR_BUILTIN, profile.label)
        if any(p.key == profile.key and p.id != pid for p in self.user):
            raise LibraryError(ERR_EXISTS, profile.label)
        old = self.user[index]
        if old.key != profile.key and any(
            label_key(name) == profile.key for _, name in self.foreign()
        ):
            raise LibraryError(ERR_EXISTS, profile.label)
        new = dataclasses.replace(profile, id=pid, builtin=False)
        self.user[index] = new
        if label_key(self.active_label) == old.key:
            self.active_label = new.label
        return new

    def label_taken(
        self, label: str, own_id: str | None = None, foreign: bool = True
    ) -> str | None:
        """Why ``label`` cannot name a user profile (``ERR_BUILTIN``: a
        built-in's name; ``ERR_EXISTS``: another user profile's or, with
        ``foreign``, a pour-over profile's), or None."""
        if reserved_label(label):
            return ERR_BUILTIN
        key = label_key(label)
        if any(p.key == key and p.id != own_id for p in self.user):
            return ERR_EXISTS
        if foreign and not self._loading and any(
            label_key(name) == key for _, name in self.foreign()
        ):
            return ERR_EXISTS
        return None

    def remove(self, label: str) -> Profile:
        """Delete a user profile; the active one falls back to Standard."""
        if builtin(label) is not None:
            raise LibraryError(ERR_BUILTIN, label)
        profile = self.get(label)
        if profile is None:
            raise LibraryError(ERR_UNKNOWN, label)
        self.user = [p for p in self.user if p.id != profile.id]
        if label_key(self.active_label) == profile.key:
            self.active_label = PROFILE_STANDARD
        return profile

    def to_store(self) -> dict[str, Any]:
        # The id travels inside the stored definition (``x_id``): older
        # versions keep unknown ``x_`` fields, so it survives a downgrade
        # and back. ``active`` stays the label (older versions read it).
        return {
            "active": self.active.label,
            "user": [{**p.to_json(), X_ID: p.id} for p in self.user],
        }

    def load(self, data: Any, default_active: str = PROFILE_STANDARD) -> int:
        """Restore; returns the number of stored profiles that are invalid
        now (skipped). Stored profiles are not checked against the pour-over
        profiles' names (``foreign``): none is dropped for that."""
        self._loading = True
        try:
            return self._load(data, default_active)
        finally:
            self._loading = False

    def _load(self, data: Any, default_active: str) -> int:
        self.user = []
        self.ids_added = False
        self.params_dropped = False
        self.format_migrated = False
        self.top_ratio_lifted = False
        self.pause_cleaned = False
        self.labels_renamed = False
        skipped = 0
        if not isinstance(data, dict):
            self.active_label = default_active
            return 0
        # A stored own profile named like a built-in that came later (1.2.0a1:
        # "Classic 9 bar", "Lever 9->6 bar") is kept as "<name> (imported)"
        # (the rename of ``migrate_profile_ids``), stored once.
        renamed = migrate_profile_ids({"profiles": data})["profiles"]
        self.labels_renamed = [
            r.get("label") if isinstance(r, dict) else r for r in renamed["user"]
        ] != [r.get("label") if isinstance(r, dict) else r for r in data.get("user") or []]
        data = renamed
        for raw in data.get("user") or []:
            try:
                try:
                    profile = parse_profile(raw, pressure=True, drop_pause_exits=True)
                except ProfileError as err:
                    # Before 1.0.0 an imported ``x_params`` was ignored
                    # (kept for the round trip): one that is no valid own
                    # parameter list now is dropped, not the profile.
                    if not (err.path.startswith(X_PARAMS) and isinstance(raw, dict)):
                        raise
                    raw = {k: v for k, v in raw.items() if k != X_PARAMS}
                    profile = parse_profile(raw, pressure=True, drop_pause_exits=True)
                    self.params_dropped = True
                if drop_pause_exits(raw)[1]:
                    self.pause_cleaned = True  # 1.4.2b1: stored once without them
                if legacy_format(raw):
                    self.format_migrated = True  # stored before 1.0.0b2
                if has_top_ratio(raw):
                    if has_top_ratio(profile.raw):
                        # Not taken over (invalid value or a full last
                        # phase): kept as it is, stopped by hand.
                        phases = profile.raw.get("phases") or []
                        if phases and _is_pause(phases[-1]):
                            _LOGGER.warning(
                                "Pump profile %s: its top-level ratio target %s "
                                "cannot become an exit of its last phase: the "
                                "last phase is a pause (it ends only by time); "
                                "it is kept but not used: the profile is "
                                "stopped by hand. Add a phase after the pause "
                                "with a 'Ratio >=' exit in the profile editor",
                                profile.label,
                                [t for t in raw["targets"] if _is_top_ratio(t)],
                            )
                        else:
                            _LOGGER.warning(
                                "Pump profile %s: its top-level ratio target %s "
                                "cannot become an exit of its last phase (a number "
                                "from %g to %g, room for an exit and for one more "
                                "adjustable value are needed); "
                                "it is kept but not used: the profile is stopped "
                                "by hand. Add a 'Ratio >=' exit to its last phase "
                                "in the profile editor",
                                profile.label,
                                [t for t in raw["targets"] if _is_top_ratio(t)],
                                TOP_RATIO_MIN, TOP_RATIO_MAX,
                            )
                    else:
                        # 1.0.0b4: its top-level ratio moved into the last
                        # phase (``lift_top_ratio``): stored once like that.
                        self.top_ratio_lifted = True
                stored = raw.get(X_ID) if isinstance(raw, dict) else None
                if isinstance(stored, str) and stored.strip():
                    profile = dataclasses.replace(profile, id=stored.strip())
                else:
                    self.ids_added = True  # stored before 0.9.0
                self.add(profile)
            except (ProfileError, LibraryError) as err:
                skipped += 1
                _LOGGER.warning(
                    "Pump profile %s is invalid and was skipped: %s",
                    raw.get("label") if isinstance(raw, dict) else None, err,
                )
        active = data.get("active")
        self.active_label = (
            self.get(active).label
            if isinstance(active, str) and self.get(active) is not None
            else default_active
        )
        return skipped


# --------------------------------------------------------------- executor


def ease(kind: str, x: float) -> float:
    """Transition curve 0..1 -> 0..1."""
    x = min(1.0, max(0.0, x))
    if kind == TRANSITION_EASE_IN:
        return x * x
    if kind == TRANSITION_EASE_OUT:
        return 1.0 - (1.0 - x) ** 2
    if kind == TRANSITION_EASE_IN_OUT:
        return 3 * x * x - 2 * x * x * x
    if kind == TRANSITION_LINEAR:
        return x
    return 1.0


class ProfileRun:
    """One shot of a profile (shot time t from the relay start).

    ``update`` with every scale frame and on a clock tick without one;
    returns the new power (% of the pump's maximum, on its grid) when the
    command changes, else None. ``weight``/``flow`` None = no scale data
    (targets on them are skipped, flow phases hold their power).
    ``power``: the power in effect (apply: the last command; observe: the
    pump's real power, 100 %): the flow controller's relative corrections
    start from it. ``pump_min``: the pump minimum F (physical %, 0 = not
    measured): phase powers are profile % mapped by ``pump_power``; every
    command is physical %. ``full_flow`` (1.1.3b5): the flow at 100 %
    (g/s, > 0 when measured), the start of a flow phase after a pause.
    ``model_min`` (1.1.3b7): the pump model's minimum F_m (physical %, at
    most F; default F): the pump model rests on it, the profile mapping
    stays on F. ``recipe_pair`` (1.1.3b7): (physical power, flow) the last
    steady pair of the brew's recipe, the start of a flow phase without a
    reliable flow; ``steady_pair`` collects this run's own."""

    TRACE_MAX = 400

    def __init__(
        self,
        profile: Profile,
        *,
        pump_min: float = 0.0,
        grid: PowerGrid | None = None,
        model: ThrottleModel | None = None,
        dose: float | None = None,
        start_power: float = POWER_MAX,
        stop_exits_end_shot: bool = False,
        full_flow: float | None = None,
        model_min: float | None = None,
        recipe_pair: tuple[float, float] | None = None,
        pressure_enabled: bool = False,
        max_pressure: float = 9.0,
        fast_flow: bool = False,
        device_mode: bool = False,
        flow_model: FlowParams | None = None,
        flow_device: bool = False,
        device_drive: bool = False,
        drive_tau: float = DRIVE_TAU_CAUTIOUS,
    ) -> None:
        self.profile = profile
        # 1.0.0b3 (module doc): the last phase's stop exits are the
        # auto-stop's target (a machine switch is configured), not a phase end.
        self._stop_exits = stop_exits(profile) if stop_exits_end_shot else ()
        # 1.1.4b4: with a machine switch the end of the last phase ends the
        # shot (``shot_over``): nothing sets the pump back to 100 % to run on.
        self._end_shot = stop_exits_end_shot
        self.grid = grid if grid is not None else PowerGrid(0.0, 100.0, 1.0)
        self.pump_min = min(POWER_MAX, max(0.0, pump_min))
        # The pump model's minimum F_m (1.1.3b7, decision 0068): where the
        # model's flow is 0. The pump minimum itself without a measured flow
        # at the pump minimum; the profile mapping always uses F.
        self.model_min = (
            self.pump_min if model_min is None else min(self.pump_min, max(0.0, model_min))
        )
        # The lowest physical command: F on the pump's grid (rounded up).
        self.floor = self.grid.percent(self.grid.floor_value(self.pump_min))
        # What "off" is on this pump (its entity minimum, 0 or above): a
        # command at or below it counts as off (a pause on a pump whose
        # min is above 0).
        self.off = self.grid.percent(self.grid.value(0.0))
        self.model = model
        self.full_flow = full_flow if full_flow is not None and full_flow > 0 else None
        # Unusable pairs (no flow, or at the model's zero flow) are dropped here.
        self.recipe_pair = usable_pair(recipe_pair, self.model_min)
        # This run's last steady pair (physical power, flow) of a flow phase.
        self.steady_pair = SteadyPair()
        # Reglerfluss of the last 3 s of fresh frames (the run-up check).
        self._rise: deque[tuple[float, float]] = deque()
        self._flow_after_pause = False
        self._flow_phase_t = 0.0
        self._flow_first_raise_done = False
        self.dose = dose
        self.start_power = start_power
        self.index = -1
        self.phase_start = 0.0
        self.from_power = start_power
        self.flow_start: float | None = None  # flow phase: start power
        # One record per flow phase (stored with the brew): phase index,
        # target flow, start power (commanded), its source, whether the lower
        # limit acted and why the scale flow was not used.
        self.flow_phases: list[dict[str, Any]] = []
        self.start_floored = False
        self.flow_unreliable: str | None = None
        self._frames: deque[tuple[float, float]] = deque()
        self.command: float | None = None
        self.last_change_t: float | None = None
        self.done = False
        # [t, %] on change, [t, index, name, reason] per phase start.
        self.trace: list[list[float]] = []
        self.phases: list[list[Any]] = []
        # Ratio targets ignored (no dose): (phase index, value).
        self.ignored: list[tuple[int, float]] = []
        self.no_scale_skips = 0
        self._flow_reached = False
        # First drops (DROP_GRAMS held DROP_HOLD) and targets met since.
        self.drop_t: float | None = None
        self._drop_since: float | None = None
        self._met_since: dict[int, float] = {}
        # Fresh frames in a row that met a weight/ratio target, per target.
        self._met_frames: dict[int, int] = {}
        self._fresh = True
        # Pressure (1.2.0a1). ``pressure_enabled``: a working pressure sensor
        # is set up; without it pressure caps do not act and a pressure phase
        # holds its start power (a profile that needs it is not started).
        # ``max_pressure``: the machine's maximum (bar), the reference of a
        # pressure phase's start power.
        self.pressure_enabled = pressure_enabled
        self.max_pressure = max_pressure if max_pressure and max_pressure > 0 else 9.0
        self._pressure: float | None = None
        # 1.2.0a3: when the reading was taken (shot time; None: the caller
        # gives no age, every call is a new value), the gaps between values.
        self._pressure_t: float | None = None
        self._pressure_aged = False
        self._pressure_new = True
        self._pgaps: list[float] = []
        self.pressure_stale = False  # the reading is too old to steer on (not lost)
        self.pressure_lost = False  # sticky for the run
        self._ploop = PressureLoop(step_band=PRESSURE_STEP_BAND, max_pressure=self.max_pressure)
        self._ploop.int_max = PRESSURE_INT_MAX_FAST
        self._ploop.sp_weight = PRESSURE_SETPOINT_WEIGHT
        # 1.4.0b4: a pressure phase marks a step up (``_step_marker``); the device gets the mark once
        # (``take_device_step``).
        self._dev_step = False
        self._pplateau: float | None = None  # since when the pressure stands at its target
        self._pplateau_power = [0.0, 0.0]
        self._pplateau_sum = [0.0, 0.0, 0.0]
        self._pplateau_t = -1e9  # when a steady pair was last learned
        self._ppair_in_shot = False
        self._pcap = CapLoop(max_pressure=self.max_pressure, free=True)  # decision 0094
        self._ptarget: float | None = None  # the target of the last pressure phase
        self._ptarget_now: float | None = None
        self._pfrom: float = 0.0
        self._pseed_done = False
        self._wish: float | None = None  # flow phase with a cap: the controller's own output
        self._wish_t: float | None = None
        self._flim: float | None = None  # a pressure phase's flow limit: ceiling (profile %)
        self._flim_t: float | None = None
        # Fast flow estimate (1.2.0a3, see FLOW_EXIT_HOLD): ``update`` gets it
        # from the caller; the controller and the flow exits act on it, wait
        # the learned lag and measure step responses for it (``_probe``).
        self._fast = fast_flow
        # Device mode (1.2.0a3, ``pressure_device``): the pump device runs the
        # pressure loop and the caps; this run only says what it is to do
        # (``device_setpoint``) and holds the pump power in those phases.
        self.device_mode = device_mode
        self._dev_last: Any = None
        # The device's real power (``Controller power``, physical %) while it
        # regulates (mode pressure or cap), None otherwise: it is the power in
        # effect there, as the loop's output is in Home Assistant mode.
        self._dev_power: float | None = None
        # The device refused mode pressure/cap (no valid sensor on it): the
        # pressure phases hold the loop's start power, like a lost sensor.
        self.device_held = False
        self._dev_traced: float | None = None
        self._cflow: float | None = None
        self._cspan = FAST_FLOW_WINDOW
        self._cnoise: float | None = None
        self._probe: dict[str, Any] | None = None
        self._own_model: ThrottleModel | None = None
        # 1.5.0b1 (decision 0089): the flow feed-forward. Only with a working
        # pressure sensor and a model (``flow_model``: the setting *Flow at
        # 100 %* is set); else None and every path below is the one of 1.4.3.
        # ``flow_device``: the pump device computes the feed-forward itself
        # (mode ``flow``, wired by ``ProfileControl``); this run then still
        # computes the same power for the trace and for the hold after a lost
        # sensor.
        self._ff: FlowFeedForward | None = (
            FlowFeedForward(flow_model, self.max_pressure)
            if flow_model is not None and pressure_enabled
            else None
        )
        self.flow_device = flow_device and self._ff is not None
        # One record per flow phase (stored with the brew as ``flow_model``).
        self.flow_model_phases: list[dict[str, Any]] = []
        self._ff_skips: dict[str, int] = {}
        self._power_unknown = False
        # 1.7.0b1 (decision 0094): the drive of a flow phase without a transition
        # (``FlowDrive``). ``device_drive``: the pump device has one itself; a
        # device that runs mode ``flow`` without it gets no drive (decisions.md).
        self.device_drive = device_drive
        self.drive_tau = drive_tau  # s: the learned strength (``flow_model.DriveStrength``)
        # One record per drive (stored with the brew as ``flow_drives``).
        self.flow_drives: list[dict[str, Any]] = []
        self._drive: FlowDrive | None = None
        self._drive_pending = False
        self._drive_t = 0.0
        self._drive_goal = 0.0  # the model power behind the drive (where it ends)
        self._drive_full = False  # device mode: its power has reached 100 %
        self._effect = start_power  # the power in effect (physical %)
        # What the pump device is to be told: (start flow, water) of a new drive,
        # or (-1, None) to cancel the one it may still run (None: nothing).
        self._device_drive_value: tuple[float, float | None] | None = None
        self._drive_ended_t: float | None = None
        self._device_drive_armed = False
        # One record per pressure phase (stored with the brew).
        self.pressure_phases: list[dict[str, Any]] = []
        self.pressure_skips = 0

    def _note_pressure(self, t: float, pressure: float | None, age: float | None) -> None:
        """The reading of this call and its age (s; None: not given, then
        every call is a new value as before 1.2.0a3). A value older than
        ``PRESSURE_STALE_INTERVALS`` sensor intervals (at least
        ``PRESSURE_STALE_MIN`` s) no longer steers (``pressure_stale``): the
        power is held until a fresh one comes - or the sensor counts as lost."""
        self._pressure_aged = age is not None
        self.pressure_stale = False
        if pressure is None or age is None:
            if age is None:
                self._pressure_t = t if pressure is not None else None
            return
        sampled = t - age
        if self._pressure_t is None or sampled > self._pressure_t + 1e-9:
            if self._pressure_t is not None:
                self._pgaps.append(min(2.0, sampled - self._pressure_t))
                del self._pgaps[:-7]
            self._pressure_t = sampled
            self._pressure_new = True
        else:
            self._pressure_new = False
        if len(self._pgaps) >= 3:
            interval = sorted(self._pgaps)[len(self._pgaps) // 2]
            limit = max(PRESSURE_STALE_MIN, PRESSURE_STALE_INTERVALS * interval)
        else:
            limit = PRESSURE_STALE_MIN
        self.pressure_stale = age > limit

    def _loop_limited(self) -> bool:
        """The pressure loop wants more power than the ceiling gives. In device
        mode the loop is the device's and unseen: the ceiling follows the flow
        both ways (the device's cap holds the pressure at the target)."""
        return True if self.device_mode else self._ploop.limited

    def _loop_power(self) -> float:
        """The pressure loop's power (profile %); in device mode the last
        command (100 % before any)."""
        if not self.device_mode:
            return self._ploop.power
        if self._dev_power is not None:
            return profile_percent(self._dev_power, self.pump_min)
        command = self.command if self.command is not None else self.from_power
        return profile_percent(command, self.pump_min)

    def device_setpoint(self) -> tuple[str, float | None, float | None] | None:
        """What the pump device is to do now: (mode, target pressure, cap), None
        for a run without device mode. ``pressure`` in a pressure phase,
        ``cap`` in a pressure phase with a flow limit (cap = the target, the
        power ceiling is the pump power) and in a power or flow phase with a
        cap, else ``power``. After the pressure sensor was lost for this run
        the last setpoint stays (the device holds it)."""
        if not self.device_mode:
            return None
        if self.pressure_lost and self._dev_last is not None:
            return self._dev_last
        phase = self.phase
        setpoint: tuple[str, float | None, float | None] = ("power", None, None)
        if phase is not None and phase.pressure is not None:
            target = self._ptarget_now if self._ptarget_now is not None else phase.pressure
            if self.device_held:
                pass  # the device refused: the power is held, nothing regulates
            elif phase.flow_limit is None:
                setpoint = ("pressure", round(target, 2), None)
            else:
                setpoint = ("cap", None, round(target, 2))
        elif self._device_flow_now(phase):
            # 1.5.0b1 stage 4b: the pump device computes the feed-forward (mode flow, the
            # pressure cap of the phase as its cap, 0: none); see ``device_flow``.
            setpoint = ("flow", None, phase.pressure_cap if phase is not None else None)
        elif phase is not None and phase.pressure_cap is not None and not self.pressure_lost:
            setpoint = ("cap", None, phase.pressure_cap)
        self._dev_last = setpoint
        return setpoint

    def _device_flow_now(self, phase: Phase | None) -> bool:
        """The device runs this flow phase in mode ``flow``: the run is a ``flow_device`` run, the
        phase has a flow target and its transition is complete (during it the power ramp of this
        run goes to the pump in mode power/cap), and the device did not refuse the mode."""
        return (
            self.flow_device and phase is not None and phase.flow is not None
            and phase.pressure is None and self._flow_reached and not self.pressure_lost
        )

    def device_flow(self) -> tuple[float, dict[str, float]] | None:
        """For a ``flow`` setpoint: (the target flow in g/s, the model's device values
        ``FlowParams.device_values``, trim folded in). None when the run has no device flow."""
        phase = self.phase
        if self._ff is None or phase is None or phase.flow is None or not self.flow_device:
            return None
        return phase.flow, self._ff.params.device_values()

    @property
    def pressure_usable(self) -> bool:
        """A pressure reading to act on now."""
        return (
            self.pressure_enabled and not self.pressure_lost and self._pressure is not None
            and not self.pressure_stale
        )

    @property
    def ff_active(self) -> bool:
        """The flow feed-forward steers (a model, a working sensor, not lost)."""
        return self._ff is not None and not self.pressure_lost

    @property
    def flow_params(self) -> FlowParams | None:
        """The model as it stands now (trim included), None without one: what
        the pump device is given."""
        return None if self._ff is None else self._ff.params

    def _ff_fresh(self) -> bool:
        """A filtered pressure to act on now."""
        return (
            self.ff_active and self._ff is not None and self._ff.pressure is not None
            and not self.pressure_stale
        )

    def _ff_goal(self, target: float, t: float) -> float | None:
        """The feed-forward power (physical %, within [F, 100], not quantised)
        for the cup flow ``target``; None without a fresh pressure."""
        if not self._ff_fresh():
            return None
        assert self._ff is not None
        power = self._ff.power_for(target, t)
        return None if power is None else self._clamp(power)

    @property
    def shot_over(self) -> bool:
        """The last phase has ended and a machine switch is configured: the
        shot is to be ended (module doc). False without a machine switch
        (the pump goes back to 100 %, the user stops the shot)."""
        return self.done and self._end_shot

    @property
    def phase(self) -> Phase | None:
        if self.done or self.index < 0:
            return None
        return self.profile.phases[self.index]

    @staticmethod
    def _target_value(
        target: Target, weight: float | None, flow: float | None
    ) -> float | None:
        if target.type == TARGET_FLOW:
            return flow
        return weight

    def _limit(self, target: Target) -> float | None:
        if target.type != TARGET_RATIO:
            return target.value
        if self.dose is None or self.dose <= 0:
            if (self.index, target.value) not in self.ignored:
                self.ignored.append((self.index, target.value))
            return None
        return target.value * self.dose

    def _exit(self, t: float, weight: float | None, flow: float | None) -> str | None:
        phase = self.phase
        assert phase is not None
        last = self.index == len(self.profile.phases) - 1
        for i, target in enumerate(phase.targets):
            if last and target in self._stop_exits:
                # Ends the shot (the auto-stop cuts there), not the phase; a
                # ratio exit without a dose is still reported as ignored.
                self._limit(target)
                continue
            limit = self._limit(target)
            if limit is None:
                self._met_since.pop(i, None)
                self._met_frames.pop(i, None)
                continue
            if target.type == TARGET_PRESSURE:
                # Held PRESSURE_HOLD s; skipped without a pressure reading
                # (no sensor, lost, not yet known), like scale targets
                # without a scale. Never ends the shot, only the phase.
                if not self.pressure_usable:
                    self.pressure_skips += 1
                    self._met_since.pop(i, None)
                    continue
                if not target.met(self._pressure):  # type: ignore[arg-type]
                    self._met_since.pop(i, None)
                    continue
                since = self._met_since.setdefault(i, t)
                if t - since >= PRESSURE_HOLD - 1e-9:
                    return target.type
                continue
            value = self._target_value(target, weight, flow)
            if value is None:
                self.no_scale_skips += 1
                self._met_since.pop(i, None)
                self._met_frames.pop(i, None)
                continue
            if target.type == TARGET_FLOW and self.drop_t is None:
                # The scale flow is ~0 until the first drops: a flow exit
                # (above all ``lte``) would fire at once after the tare.
                continue
            hold = TARGET_HOLD
            if target.type == TARGET_FLOW and self._fast:
                value = self._ctl_flow(t)
                hold = FLOW_EXIT_HOLD
                if value is None:
                    # Too few frames, or a jump of the weight in the window
                    # (the scale's timer button): no value to act on.
                    self._met_since.pop(i, None)
                    continue
            met = Target(target.type, target.operator, limit).met(value)
            if target.type != TARGET_FLOW:
                # Weight and ratio: fresh frames count, a repeated one does not.
                if not met:
                    if self._fresh:
                        self._met_frames.pop(i, None)
                    continue
                if self._fresh:
                    self._met_frames[i] = self._met_frames.get(i, 0) + 1
                if self._met_frames.get(i, 0) >= TARGET_FRAMES:
                    return target.type
                continue
            if not met:
                self._met_since.pop(i, None)
                continue
            since = self._met_since.setdefault(i, t)
            if t - since >= hold - 1e-9:
                return target.type
        if t - self.phase_start >= phase.duration - 1e-9:
            return EXIT_DURATION
        return None

    def _enter(
        self, index: int, t: float, reason: str | None, flow: float | None, power: float | None
    ) -> None:
        self.from_power = self.command if self.command is not None else self.start_power
        if self._dev_power is not None:
            self.from_power = self._dev_power  # the device regulated: its power was in effect
        if self._drive is not None:
            # The 100 % of the drive is not the power the next phase starts from.
            self.from_power = self._drive_goal
            self._end_drive(t, DRIVE_PHASE_END)
        self._drive_pending = False
        if self._device_drive_armed:
            # The device may still run the drive of the phase that ends.
            self._device_drive_value, self._device_drive_armed = (DRIVE_CANCEL, None), False
        if index >= len(self.profile.phases):
            self.done = True
            self.index = len(self.profile.phases)
            self.phases.append([round(t, 2), self.index, None, reason or EXIT_END])
            return
        self.index = index
        self.phase_start = t
        phase = self.profile.phases[index]
        self.phases.append([round(t, 2), index, phase.name, reason])
        self.flow_start = None
        self._flow_reached = False
        self._met_since = {}
        self._met_frames = {}
        self._wish = None
        self._wish_t = None
        self._flim = None
        self._flim_t = None
        self._probe = None
        self._pcap.reset()
        if phase.pressure is not None:
            self._enter_pressure(phase, t, flow, power)
        if phase.flow is not None:
            self.flow_start, source = self._flow_start_power(phase.flow, flow, power, t)
            entry = {
                "phase": index,
                "target_flow": phase.flow,
                "start_power": round(self.quantize(self.flow_start), 2),
                "source": source,
                "start_floored": self.start_floored,
                "flow_unreliable": self.flow_unreliable,
            }
            self.flow_phases.append(entry)
            if self._ff is not None:
                self._ff_phase_start(index, source)
        record = self.flow_drives[-1] if self.flow_drives else None
        if record is not None and record["phase"] == index - 1 and phase.pressure is None and (
            phase.pause or (phase.flow is not None and phase.flow <= record["target"])
        ):
            record["tail"] = True  # the flow cannot rise here: the drive's result may show late
        prev = self.profile.phases[index - 1] if index > 0 else None
        self._drive_pending = (
            self._ff is not None and phase.flow is not None and phase.pressure is None
            and (phase.transition == TRANSITION_INSTANT or phase.transition_duration <= 0)
            # A step down (or the same target) of a flow phase needs no drive.
            and not (prev is not None and prev.flow is not None and prev.flow >= phase.flow)
        )

    def _enter_pressure(
        self, phase: Phase, t: float, flow: float | None, power: float | None
    ) -> None:
        """A pressure phase starts: where its target and its power come from.
        After a pressure phase the loop goes on (its power and filter), the
        target starts from the last target; else the target starts from the
        pressure now (0 without a reading) and the power from the power
        before when a pressure is measured (bumpless), else from a share of
        the target's part of the maximum machine pressure (``PRESSURE_SEED_SHARE``)."""
        assert phase.pressure is not None
        prev_pressure = (
            self.index > 0 and self.profile.phases[self.index - 1].pressure is not None
        )
        source = "continued"
        if prev_pressure and self._ptarget is not None:
            self._pfrom = self._ptarget
        else:
            measured = self._pressure if self.pressure_usable else None
            self._pfrom = measured if measured is not None else 0.0
            if (
                measured is not None
                and measured >= PRESSURE_SEED_MIN_PRESSURE
                and self.index > 0  # the first phase has no power before it
                and self.from_power > self.off + 1e-9
            ):
                seed = profile_percent(self.from_power, self.pump_min)
                source = "previous"
            else:
                seed = PRESSURE_SEED_SHARE * POWER_MAX * phase.pressure / self.max_pressure
                source = "seed"
                learned = self._lag_model().pressure_seed(phase.pressure)
                if learned is not None:
                    # The machine's learned map (power at a steady pressure).
                    seed, source = learned, "learned"
            # No start time: the first update steps at once (a loop far below its
            # target saturates from the first step, ``PressureLoop`` hand-over).
            self._ploop.start(seed, None)
        # 1.4.0b4: a pressure phase that starts after another phase of the brew, or a target that
        # steps up without a transition, is a step up (the first phase of a brew never is, steps
        # down never are); the loop acts on it only with a pressure present.
        step = (
            self.index > 0
            and (phase.transition == TRANSITION_INSTANT or phase.transition_duration <= 0)
            and (not prev_pressure or self._ptarget is None or phase.pressure > self._ptarget + 1e-9)
        )
        if step:
            self._ploop.arm_step()
        else:
            self._ploop.cancel_step()
        self._dev_step = step and self.device_mode
        self._ploop.sp_exp = self._lag_model().pressure_exp
        self._pplateau = None
        self._ptarget_now = self._pfrom
        self.pressure_phases.append(
            {
                "phase": self.index,
                "target": phase.pressure,
                "start_power": round(self._ploop.power, 1),
                "source": source,
            }
        )

    def _flow_start_power(
        self, target: float, flow: float | None, power: float | None, t: float = 0.0
    ) -> tuple[float, str]:
        """The start power of a flow phase (physical %, not limited above)
        and where it comes from (decision 0067): the pump model - the start
        value (flow ~ power) before anything is learned - from the flow now
        and the power in effect, if that flow is reliable (``_flow_unreliable``,
        P1a); after a pause (no flow to go by) from the
        flow at 100 %, at least FLOW_START_FLOOR_SHARE of the power before
        (100 % after a pause), in profile %; else the power commanded
        before. ``self.start_floored`` tells that the floor acted."""
        base = power if power is not None else self.from_power
        model = self.model if self.model is not None else ThrottleModel()
        self.start_floored = False
        self.flow_unreliable = None
        after_pause = self.from_power <= self.off + 1e-9
        self._flow_after_pause = after_pause
        self._flow_phase_t = t
        self._flow_first_raise_done = False  # decision 0071: reset per phase entry
        if self.ff_active:
            # 1.5.0b1 (decision 0089): the pump model with the pressure now. No
            # scale flow, no recipe pair, no flow at 100 % is needed.
            goal = self._ff_goal(target, t)
            if goal is not None:
                return goal, FLOW_START_MODEL
        if flow is not None and flow > FLOW_MIN and base > 0:
            self.flow_unreliable = self._flow_unreliable(t)
            if self.flow_unreliable is None and self._rising(t):
                # The flow still runs up: it is not the flow of this power.
                self.flow_unreliable = FLOW_UNRELIABLE_RISING
        if flow is not None and flow > FLOW_MIN and base > 0 and self.flow_unreliable is None:
            return (
                self._clamp(
                    model_power(model, base, target / flow, self.model_min, FLOW_STEP_MAX)
                ),
                FLOW_START_MEASURED,
            )
        if self.recipe_pair is not None:
            pair_power, pair_flow = self.recipe_pair
            return (
                self._clamp(
                    model_power(
                        model, pair_power, target / pair_flow, self.model_min, FLOW_STEP_MAX
                    )
                ),
                FLOW_START_RECIPE,
            )
        if self.full_flow is not None and (after_pause or self.flow_unreliable == FLOW_UNRELIABLE_RISING):
            wanted = model_power(
                model, POWER_MAX, target / self.full_flow, self.model_min, FLOW_STEP_MAX
            )
            floor = pump_power(FLOW_START_FLOOR_SHARE * POWER_MAX, self.pump_min)
            self.start_floored = wanted < floor - 1e-9
            return self._clamp(max(wanted, floor)), FLOW_START_FULL
        previous = self.from_power if not after_pause else POWER_MAX
        return previous, FLOW_START_PREVIOUS

    def _observe_pair(self, t: float, flow: float, power: float | None) -> None:
        """Feed this run's steady pair: in a flow phase after its start power
        and the first drops, with the flow reliable (frames of this shot, the
        power unchanged for FLOW_WAIT, no weight jump) and settled
        (``SteadyPair``)."""
        phase = self.phase
        if phase is None or phase.flow is None or not self._flow_reached or self.drop_t is None:
            return
        if power is None or flow <= FLOW_MIN:
            return
        if self._ff is not None and self._ff.drive_until is not None and t - self._ff.drive_until < FLOW_WAIT:
            return  # the drive's flow is no steady pair
        self.steady_pair.observe(t, flow, power, self._flow_unreliable(t) is None)

    def _rise_slope(self, t: float) -> float:
        """Slope (g/s^2) of the flow estimate over the last FLOW_RISE_WINDOW s
        of fresh frames; 0 with fewer than FLOW_RISE_MIN_FRAMES."""
        points = [f for f in self._rise if f[0] >= t - FLOW_RISE_WINDOW]
        if len(points) < FLOW_RISE_MIN_FRAMES:
            return 0.0
        return ls_slope(points) or 0.0

    def _rising(self, t: float) -> bool:
        return self._rise_slope(t) >= FLOW_RISE_SLOPE

    def _flow_flat(self, t: float) -> bool:
        """The flow estimate is flat over the last FLOW_FLAT_WINDOW s."""
        points = [f for f in self._rise if f[0] >= t - FLOW_FLAT_WINDOW]
        return flat_flow(points, FLOW_FLAT_MIN_SPAN, FLOW_FLAT_RANGE_MAX, FLOW_FLAT_SLOPE_MAX)

    def _flow_unreliable(self, t: float) -> str | None:
        """Why the scale flow cannot be paired with the power now, or None.
        The estimate is a slope over FLOW_WINDOW of frames: it needs frames
        of this shot (idle frames before the pump started flatten it), no
        power change within FLOW_WAIT (it does not show it yet) and no jump
        of the weight in that time (phantom flow)."""
        # With the fast flow estimate the run waits its own (learned) wait
        # after a change, not FLOW_WAIT: the steady pair and the flat checks
        # of the 2 s estimate (``flat_flow``) guard the remaining bias.
        wait = self._flow_wait() if self._fast else FLOW_WAIT
        if self.last_change_t is not None and t - self.last_change_t < wait - 1e-9:
            return FLOW_UNRELIABLE_CHANGED
        if sum(1 for ft, _ in self._frames if ft >= t - FLOW_WINDOW) < FLOW_MIN_FRAMES:
            return FLOW_UNRELIABLE_FRAMES
        recent = [f for f in self._frames if f[0] >= t - FLOW_WAIT]
        for (t1, w1), (t2, w2) in zip(recent, recent[1:]):  # noqa: B905
            # Up: more than the base plus what a real flow can pour in dt (the
            # outlier filter's rule); down: more than the base.
            rise = FLOW_JUMP_GRAMS + FLOW_MAX * min(max(t2 - t1, 0.0), JUMP_DT_MAX)
            if w2 - w1 > rise or w1 - w2 > FLOW_JUMP_GRAMS:
                return FLOW_UNRELIABLE_JUMP
        return None

    def _clamp(self, value: float) -> float:
        return min(POWER_MAX, max(self.floor, value))

    def _scaled(self, percent: float) -> float:
        """Profile % -> physical % (``pump_power``) within [F, 100]."""
        return self._clamp(pump_power(percent, self.pump_min))

    def _transition(self, phase: Phase, t: float, goal: float) -> tuple[float, bool]:
        """Power on the transition to ``goal`` (physical %) and whether it
        is complete. Interpolating the mapped values is interpolating in
        profile % (the map is affine); a start from a pause (pump off)
        starts at 0 % (F)."""
        if phase.transition == TRANSITION_INSTANT or phase.transition_duration <= 0:
            return goal, True
        x = (t - self.phase_start) / phase.transition_duration
        if x >= 1.0:
            return goal, True
        start = self.from_power if self.from_power > self.off + 1e-9 else self._scaled(0.0)
        return start + (goal - start) * ease(phase.transition, x), False

    def _flow_control(
        self, phase: Phase, t: float, weight: float | None, flow: float | None, power: float | None
    ) -> float:
        # With a pressure cap acting on this phase (1.2.0a1) the controller
        # works from its own last output and its own change time, not from the
        # (capped) command: the cap must not make it wait or wind it up.
        # With the feed-forward (1.5.0b1) the sensor lost while a cap acts ends it:
        # the scale controller goes on from the power really sent (no jump).
        own = self._wish is not None and (self._ff is None or self._cap_acts(phase))
        current = (
            self._wish if own
            else self.command if self.command is not None else self.from_power
        )
        if self._fast:
            flow = self._ctl_flow(t)  # the fast estimate (None: hold)
        if flow is None or weight is None or self.drop_t is None:
            return current  # no scale data or no drops yet: hold
        last = self._wish_t if own else self.last_change_t
        assert phase.flow is not None
        error = phase.flow - flow
        if last is not None and t - last < self._flow_wait():
            return current  # the flow does not show the last change yet
        if self._probe_open(t, flow):
            return current  # a measured step: no correction before it shows
        self._probe_finish(t, flow)
        tolerance = self._tolerance()
        if abs(error) <= tolerance:
            return current
        if (
            error > 0
            and self._flow_after_pause
            and t - self._flow_phase_t < FLOW_RISE_MAX
            and not self._flow_flat(t)
        ):
            # After a pause the flow still runs up to what this power gives
            # (or the estimate stands still for a moment): not "too little
            # power" (a raise would overshoot). Down is corrected as usual.
            return current
        base = power if power is not None else current
        # In profile % (1.0.0b2): the pump model, the step bound and the
        # range [0, 100] (= [F, 100] physical), then mapped.
        f = self.pump_min
        base_p = profile_percent(base, f)
        current_p = profile_percent(current, f)
        if flow < FLOW_MIN:
            wanted_p = base_p + FLOW_STEP_MAX
        else:
            gain = self._gain(error)
            ratio = 1.0 + gain * (phase.flow / flow - 1.0)
            model = self.model or ThrottleModel()
            wanted_p = profile_percent(
                model_power(model, base, ratio, self.model_min, FLOW_STEP_MAX), f
            )
        step_up = FLOW_STEP_MAX
        if (
            self._flow_after_pause
            and not self._flow_first_raise_done
            and wanted_p > current_p
            and flow < FLOW_FIRST_RAISE_SHARE * phase.flow
        ):
            # decision 0071: at least one grid step of the pump entity, so
            # the capped raise is a real command change on a coarse grid.
            step_up = max(FLOW_FIRST_RAISE_MAX, self._grid_step_profile())
        wanted_p = min(current_p + step_up, max(current_p - FLOW_STEP_MAX, wanted_p))
        result = self._clamp(pump_power(wanted_p, f))
        if self.quantize(result) > self.quantize(current) + 1e-6:
            self._flow_first_raise_done = True  # a raise (a real command change) ends the cap
        return result

    def _grid_step_profile(self) -> float:
        """One step of the pump entity's grid in profile % points (0 when
        the grid is continuous or the pump minimum leaves no range)."""
        f = min(POWER_MAX, max(0.0, self.pump_min))
        if not self.grid.step or f >= POWER_MAX:
            return 0.0
        return self.grid.step / self.grid.high * POWER_MAX / (POWER_MAX - f) * POWER_MAX

    def _want(
        self, t: float, weight: float | None, flow: float | None, power: float | None
    ) -> float:
        phase = self.phase
        if phase is None:
            return POWER_MAX
        if phase.pressure is not None:
            return self._pressure_control(phase, t, weight, flow, power)
        if phase.flow is not None:
            assert self.flow_start is not None
            if self.ff_active:
                return self._ff_want(phase, t)
            if self._drive is not None:
                # The sensor was lost during the drive: not its 100 % but the
                # model power behind it is held (then the scale controller).
                self._end_drive(t, DRIVE_SENSOR)
                return self._capped(phase, t, self._remember(t, self._drive_goal))
            if self._ff is not None and not self._flow_reached and self.command is not None:
                # The sensor was lost in the transition: hold the last power;
                # the scale controller continues from it (no jump).
                self._flow_reached = True
                return self._capped(phase, t, self._remember(t, self.command))
            value, complete = self._transition(phase, t, self.flow_start)
            if not complete:
                return self._capped(phase, t, self._remember(t, value))
            if not self._flow_reached:
                # The transition's end: the start power first, then the
                # controller (which waits FLOW_WAIT after this change).
                self._flow_reached = True
                return self._capped(phase, t, self._remember(t, self.flow_start))
            return self._capped(
                phase, t, self._remember(t, self._flow_control(phase, t, weight, flow, power))
            )
        assert phase.power is not None
        if phase.pause:
            if self.from_power <= self.off + 1e-9:
                # From a pause (or off, also at a pump minimum entity value
                # above 0): stays off, no ramp up to F.
                return 0.0
            # To 0 % (F) over the transition, then off.
            value, complete = self._transition(phase, t, self._scaled(0.0))
            return 0.0 if complete else value
        return self._capped(
            phase, t, self._transition(phase, t, self._scaled(phase.power))[0]
        )

    def _ff_want(self, phase: Phase, t: float) -> float:
        """A flow phase with the feed-forward (decision 0089): the power the
        pump model gives for the target flow at the pressure now, at every new
        pressure value. No step limit and no wait for the scale; a pressure cap
        limits it (``_capped``: the lower of the two). Without a fresh pressure
        the power is held. A transition runs from the power before to it."""
        assert phase.flow is not None and self.flow_start is not None
        if self._drive_pending and self._ff_fresh():
            self._start_drive(phase, t)
        elif t - self.phase_start > DRIVE_ARM_WINDOW:
            self._drive_pending = False
        if self._drive is not None:
            value = self._drive_step(phase, t)
            if value is not None:
                return value
            if not self._ff_fresh():
                # The reading is too old to steer on: hold the model power.
                return self._capped(phase, t, self._remember(t, self._drive_goal))
        goal = self._ff_goal(phase.flow, t)
        if goal is None:
            goal = (
                self.command if self._flow_reached and self.command is not None
                else self.flow_start
            )
        value, complete = self._transition(phase, t, goal)
        if complete:
            self._flow_reached = True
        return self._capped(phase, t, self._remember(t, value))

    def _start_drive(self, phase: Phase, t: float) -> None:
        """A drive for this flow phase, if it is worth one: the scale does not
        show the target yet and the model power leaves room up to 100 %."""
        assert phase.flow is not None
        self._drive_pending = False
        if self.flow_device and not self.device_drive:
            return  # the device steers this phase and its firmware has no drive
        start_flow = max(0.0, self._rise[-1][1]) if self._rise else 0.0
        goal = self._ff_goal(phase.flow, t)
        if goal is None or goal >= POWER_MAX - 0.5 or start_flow >= DRIVE_NEAR * phase.flow:
            return
        assert self._ff is not None
        water = self.drive_tau * (phase.flow - start_flow)
        credit = drive_credit(self._ff.samples(), t, start_flow, self._ff.params)
        credited = credit > water / 2  # mostly the line's water: the drive says little about its strength
        water -= credit
        if self.flow_device and self._ff.pressure is not None:
            # before the device has the drive, the pump runs on at its power (before a first command: 100 %)
            power = self._dev_power
            if power is None:
                power = self.command if self.command is not None else POWER_MAX
            running = self._ff.params.flow(power, self._ff.pressure)
            water -= max(0.0, running - start_flow) * DRIVE_DEVICE_DELAY
        if water <= 0.0:
            return  # the line holds what the target needs already
        self._drive = FlowDrive(phase.flow, start_flow, water)
        self._probe = None  # an open step measurement would take the drive's flow for its own
        self._drive_t = t
        self._drive_goal = goal
        self._drive_full = False
        if self.flow_device:
            self._device_drive_value = (round(start_flow, 2), round(water, 2))
            self._device_drive_armed = True
        self.flow_drives.append({
            "phase": self.index, "start": round(t, 2), "target": phase.flow, "tau": round(self.drive_tau, 2),
            **({"credited": True} if credited else {}),
            **({"capped": True} if self._cap_acts(phase) else {}),
        })

    def _drive_step(self, phase: Phase, t: float) -> float | None:
        """The drive's power (physical %) at ``t``; None when it has ended."""
        assert phase.flow is not None and self._drive is not None and self._ff is not None
        if not self._ff_fresh() or self._ff.pressure is None:
            self._end_drive(t, DRIVE_SENSOR)
            return None
        if self.flow_device and self._dev_power is not None:
            # The device's own drive: its power drops when it ends (the cap too).
            if self._dev_power >= POWER_MAX - 1.0:
                self._drive_full = True
            elif self._drive_full:
                self._end_drive(t, DRIVE_DEVICE)
                return None
        goal = self._ff_goal(phase.flow, t)
        if goal is not None:
            self._drive_goal = goal
        alive = self._drive.update(
            t - self._drive_t, self._ff.pressure, self._effect, self._ff.params,
            phase.pressure_cap if self._cap_acts(phase) else 0.0,
        )
        self._drive_t = t
        if not alive:
            self._end_drive(t, self._drive.reason or DRIVE_BACKSTOP)
            return None
        self._flow_reached = True
        self._ff.note_drive(t)
        value = self._capped(phase, t, self._remember(t, POWER_MAX))
        if value < POWER_MAX - 0.5:
            # The cap limits: nothing left to drive. Never above the model power (as the device).
            self._end_drive(t, DRIVE_CAP)
            value = min(value, self._remember(t, self._drive_goal))
        return value

    def _end_drive(self, t: float, reason: str) -> None:
        if self._drive is None:
            return
        self._drive = None
        self._drive_ended_t = t  # the step back is no measured step (flow delay)
        self.flow_drives[-1].update(end=round(t, 2), reason=reason)

    @property
    def driving(self) -> bool:
        return self._drive is not None

    def take_device_drive(self) -> tuple[float, float | None] | None:
        """What the pump device is to be told about its drive, once: (start flow
        g/s, water g) of a new one, (-1, None) to cancel, None for nothing."""
        value, self._device_drive_value = self._device_drive_value, None
        return value

    def device_cap_free(self) -> bool:
        """A rising wish lifts the limit of the device's cap of this phase while
        the pressure is well below it (power and flow phases); a pressure phase
        with a flow limit keeps the hand-over of its step."""
        phase = self.phase
        return phase is not None and phase.pressure is None and phase.pressure_cap is not None

    def _ff_phase_start(self, index: int, source: str) -> None:
        """Open the record of a flow phase (stored as ``flow_model``)."""
        assert self._ff is not None
        params = self._ff.params
        path = (
            FLOW_PATH_FF_DEVICE if self.flow_device else FLOW_PATH_FF_HA
        ) if source == FLOW_START_MODEL else FLOW_PATH_SCALE
        self.flow_model_phases.append(
            {
                "phase": index,
                "path": path,
                "s_start": [round(params.s_lo, 4), round(params.s_hi, 4), round(params.s_vlo, 4)],
                "trim_start": round(params.trim, 4),
                "trim_end": round(params.trim, 4),
            }
        )

    def _ff_note(self, t: float) -> None:
        """Keep the open flow phase's record current (trim at the end, the
        path changing to the scale controller when the sensor is lost)."""
        if self._ff is None or not self.flow_model_phases:
            return
        record = self.flow_model_phases[-1]
        if record["phase"] != self.index:
            return
        record["trim_end"] = round(self._ff.params.trim, 4)
        if self.pressure_lost and record["path"] != FLOW_PATH_SCALE:
            record["path"] = FLOW_PATH_SCALE
            record["sensor_lost_t"] = round(t, 2)

    def _ff_delay(self, span: float) -> float:
        """What a power change needs to show in the scale's flow estimate (s):
        the machine's learned half-response delay plus half the estimate's window."""
        delays = self._lag_model().flow_delays
        if delays:
            ordered = sorted(delays)
            mid = len(ordered) // 2
            base = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
        else:
            base = _flow_model.DELAY_START
        return base + span / 2

    def _ff_after(
        self, t: float, power: float, weight: float | None, flow: float | None, fresh: bool
    ) -> None:
        """After the command of this update: the power in effect goes into the
        history; a fresh scale flow after the first drops feeds the in-shot
        trim and the band sums (``FlowFeedForward.sample``)."""
        ff = self._ff
        assert ff is not None
        if self._power_unknown:
            # Mode flow on the device without a power reading: HA's own feed-forward
            # power is not what the pump gets (the device's cap loop may limit it), so
            # nothing is recorded or learned from this tick.
            self._ff_note(t)
            self._ff_skips["no_device_power"] = self._ff_skips.get("no_device_power", 0) + 1
            return
        in_effect = self._dev_power if self._dev_power is not None else power
        ff.record(t, in_effect)
        self._ff_note(t)
        if not (fresh and weight is not None) or self.drop_t is None or not self.ff_active:
            return
        scale = self._ctl_flow(t) if self._fast else flow
        if scale is None:
            return
        span = self._cspan if self._fast else FLOW_WINDOW
        if self._jump_in_window(t):
            reason = FLOW_UNRELIABLE_JUMP
        else:
            phase = self.phase
            reason = ff.sample(
                t, scale, self._ff_delay(span), span,
                phase=self.index if phase is not None and phase.flow is not None else None,
                learn=True,
                # The lowest band (below 4 bar) learns only where the flow is steered:
                # a flow phase or a pressure phase with a flow limit.
                vlo_learn=phase is not None and (
                    phase.flow is not None or phase.flow_limit is not None
                ),
                flow_steady=self._flow_flat(t),
                trim_ok=phase is not None,
                target=None if phase is None else (
                    phase.flow if phase.flow is not None else phase.flow_limit
                ),
            )
        if reason is not None:
            self._ff_skips[reason] = self._ff_skips.get(reason, 0) + 1

    def flow_model_record(self) -> dict[str, Any] | None:
        """The feed-forward part of the brew record (additive): per flow phase
        the path, the factors and the trim at start and end and the band sums;
        for the shot the band sums, the journal sample (None: nothing to learn)
        and why not. None without a model (a run of the scale controller only)."""
        ff = self._ff
        if ff is None:
            return None
        phases = []
        for record in self.flow_model_phases:
            item = dict(record)
            sums = ff.phase_sums.get(record["phase"])
            if sums is not None:
                item["bands"] = sums.to_dict()
            phases.append(item)
        entry = ff.entry()
        reason = None
        if entry is None:
            # The gate that held back most ticks (or: no tick reached the gates
            # in a band, ``band_seconds``; steady ticks only outside all bands,
            # ``outside_bands``; steady ticks only in the lowest band of phases that do not teach it, ``vlo_other_phase``).
            reason = (
                max(self._ff_skips, key=lambda k: self._ff_skips[k])
                if self._ff_skips else "no_samples"
            )
            if sum(ff.sums.seconds.values()) > 0:
                reason = "band_seconds"
            elif ff.outside_seconds > 0:
                reason = "outside_bands"
            elif ff.vlo_other_seconds > 0:
                reason = "vlo_other_phase"
        params = ff.params
        return {
            "phases": phases,
            "params": {
                "a": params.a, "slope": params.slope, "gamma": round(params.gamma, 4),
                "f_m": round(params.f_m, 2), "s_lo": round(ff.start_s[0], 4),
                "s_hi": round(ff.start_s[1], 4), "s_vlo": round(ff.start_s[2], 4),
                "trim": round(params.trim, 4),
                "trim_updates": ff.trim_updates,
            },
            "bands": ff.sums.to_dict(),
            "entry": entry,
            "reason": reason,
            "skips": dict(self._ff_skips),
        }

    def _cap_acts(self, phase: Phase) -> bool:
        """A pressure cap acts in this phase: it has one, a working sensor is
        set up and not lost for this run."""
        return (
            phase.pressure_cap is not None
            and self.pressure_enabled
            and not self.pressure_lost
        )

    def _remember(self, t: float, value: float) -> float:
        """A flow phase's controller output (physical %): kept as the
        controller's own state while a cap acts (see ``_flow_control``); the
        value itself is returned unchanged."""
        phase = self.phase
        if phase is not None and self._cap_acts(phase):
            if self._wish is None or abs(value - self._wish) > 1e-6:
                self._wish_t = t
            self._wish = value
        elif self._wish is not None and self._ff is not None:
            self._wish = None  # with the feed-forward: from the power sent (``_flow_control``)
        elif self._wish is not None:
            # The cap stopped acting (sensor lost): the controller goes on
            # from its own output, its change time stays.
            self._wish_t = t if abs(value - self._wish) > 1e-6 else self._wish_t
            self._wish = value
        return value

    def _capped(self, phase: Phase, t: float, value: float) -> float:
        """``value`` (physical %, the phase's wish) limited by the phase's
        pressure cap (1.2.0a1). Without a cap, without a working sensor or
        after the sensor was lost the wish goes out unchanged; while the
        sensor shows no number the last ceiling is kept."""
        if not self._cap_acts(phase):
            return value
        if self.device_mode:
            return value  # the device caps the pressure itself
        f = self.pump_min
        wanted = profile_percent(value, f)
        if self._pressure is None or self.pressure_stale:
            ceiling = self._pcap.ceiling
            return value if ceiling is None else self._clamp(pump_power(min(wanted, ceiling), f))
        assert phase.pressure_cap is not None
        limited = self._pcap.update(
            t, phase.pressure_cap, self._pressure, wanted, self.max_pressure
        )
        return self._clamp(pump_power(limited, f))

    def _pressure_target(self, phase: Phase, t: float) -> float:
        """The pressure target at shot time ``t``: the phase's, interpolated
        from the start target over the transition."""
        assert phase.pressure is not None
        goal = phase.pressure
        if phase.transition == TRANSITION_INSTANT or phase.transition_duration <= 0:
            return goal
        x = (t - self.phase_start) / phase.transition_duration
        if x >= 1.0:
            return goal
        return self._pfrom + (goal - self._pfrom) * ease(phase.transition, x)

    def _pressure_control(
        self, phase: Phase, t: float, weight: float | None, flow: float | None,
        power: float | None,
    ) -> float:
        """A pressure phase's power (physical %): the loop on the pressure
        (``PressureLoop``) towards the target, limited by the flow limit's
        ceiling. Without a reading, without the sensor or after it was lost
        the loop's last power is held (frozen)."""
        assert phase.pressure is not None
        f = self.pump_min
        target = self._pressure_target(phase, t)
        self._ptarget_now = target
        self._ptarget = target
        if self.device_mode:
            # The device regulates the pressure (mode pressure); with a flow
            # limit it holds the pressure at the target as a cap and this run
            # steers the power ceiling (mode cap), see ``device_setpoint``.
            if self.device_held:
                return self._held_power(phase)
            if phase.flow_limit is None:
                return self.command if self.command is not None else self.from_power
            ceiling = self._flow_ceiling(phase, t, weight, flow, power)
            wish = POWER_MAX if ceiling is None else ceiling
            return self._clamp(pump_power(wish, f))
        if not self.pressure_usable:
            return self._clamp(pump_power(self._ploop.power, f))
        ceiling = self._flow_ceiling(phase, t, weight, flow, power)
        hi = POWER_MAX if ceiling is None else ceiling
        if self._pressure_aged:
            # Every new value goes through the filter; the loop steps at its
            # own fixed interval on what the filter holds.
            if self._pressure_new and self._pressure_t is not None:
                self._ploop.observe(self._pressure_t, self._pressure)  # type: ignore[arg-type]
            wanted = self._ploop.update(t, target, hi=hi, lead=PRESSURE_LEAD)
        else:
            wanted = self._ploop.update(t, target, self._pressure, hi=hi)  # type: ignore[arg-type]
        self._learn_plateau(t, target, wanted)
        return self._clamp(pump_power(wanted, f))

    def _learn_plateau(self, t: float, target: float, power: float) -> None:
        """The pressure stands at its target (PRESSURE_PLATEAU_BAND) and the
        loop's power at one level (within PRESSURE_PLATEAU_POWER of itself) for
        PRESSURE_PLATEAU_S: that power (profile %) and that pressure are a
        steady pair of this machine, learned into the model (the next shot's
        pressure phase starts from the map)."""
        filtered = self._ploop.filtered
        if (
            filtered is None
            or abs(filtered - target) > PRESSURE_PLATEAU_BAND
            or self._ploop.limited
        ):
            self._pplateau = None
            return
        if self._pplateau is None:
            self._pplateau = t
            self._pplateau_power = [power, power]
            self._pplateau_sum = [power, filtered, 1.0]
        else:
            self._pplateau_power = [min(self._pplateau_power[0], power), max(self._pplateau_power[1], power)]
            self._pplateau_sum = [
                self._pplateau_sum[0] + power, self._pplateau_sum[1] + filtered, self._pplateau_sum[2] + 1.0
            ]
        low, high = self._pplateau_power
        if high - low > PRESSURE_PLATEAU_POWER * high:
            self._pplateau = None  # the power still moves: not steady
            return
        if t - self._pplateau >= PRESSURE_PLATEAU_S and t - self._pplateau_t >= PRESSURE_PLATEAU_S:
            self._pplateau_t = t
            n = self._pplateau_sum[2]
            self._lag_model().learn_pressure_pair(
                self._pplateau_sum[0] / n, self._pplateau_sum[1] / n, self._ppair_in_shot
            )
            self._ppair_in_shot = True

    def _flow_ceiling(
        self, phase: Phase, t: float, weight: float | None, flow: float | None,
        power: float | None,
    ) -> float | None:
        """The ceiling (profile %) the flow limit of a pressure phase puts on
        the power, None while it does not limit. Acts like the flow
        controller: from the first drops on, at most once per FLOW_WAIT (the
        flow does not show a change earlier), by a partial relative step
        through the pump model, at most FLOW_STEP_MAX points - slow. While
        the pressure loop wants more power than the ceiling allows (the limit
        binds) the ceiling follows the scale flow, down above the limit and
        up below it; as soon as the loop does not want more any more the
        limit is released."""
        limit = phase.flow_limit
        if limit is not None and self.ff_active:
            # 1.5.0b1 (decision 0089): the power at which the pump delivers the
            # limit at the pressure now. Always a ceiling (the pressure loop is
            # below it when it needs less), no wait for the scale.
            goal = self._ff_goal(limit, t)
            if goal is None:
                return self._flim
            self._flim = max(PRESSURE_P_MIN, profile_percent(goal, self.pump_min))
            return self._flim
        if self._fast:
            flow = self._ctl_flow(t)
        if limit is None or flow is None or weight is None or self.drop_t is None:
            return self._flim
        if self._flim_t is not None and t - self._flim_t < self._flow_wait():
            return self._flim  # the pressure and the flow do not show it yet
        if self._flim is not None and not self._loop_limited():
            # The pressure loop is below it: not limiting. A new ceiling waits
            # for the next FLOW_WAIT, like any change.
            self._flim = None
            self._flim_t = t
            return None
        tolerance = self._tolerance()
        if self._flim is None and flow - limit <= tolerance:
            return None
        if self._flim is not None and abs(flow - limit) <= tolerance:
            return self._flim
        f = self.pump_min
        loop_power = self._loop_power()
        base = power if power is not None else self._clamp(pump_power(loop_power, f))
        base_p = profile_percent(base, f)
        current_p = self._flim if self._flim is not None else loop_power
        if flow < FLOW_MIN:
            wanted_p = base_p + FLOW_STEP_MAX
        else:
            gain = self._gain(limit - flow)
            ratio = 1.0 + gain * (limit / flow - 1.0)
            model = self.model or ThrottleModel()
            wanted_p = profile_percent(
                model_power(model, base, ratio, self.model_min, FLOW_STEP_MAX), f
            )
        wanted_p = min(current_p + FLOW_STEP_MAX, max(current_p - FLOW_STEP_MAX, wanted_p))
        self._flim_t = t
        self._flim = min(POWER_MAX, max(PRESSURE_P_MIN, wanted_p))
        return self._flim

    # ------------------------------------------------ fast flow (1.2.0a3)

    def _lag_model(self) -> ThrottleModel:
        if self.model is not None:
            return self.model
        if self._own_model is None:
            self._own_model = ThrottleModel()
        return self._own_model

    def _flow_wait(self) -> float:
        """How long after a change the flow controller waits: the machine's
        learned lag plus the fast estimate's window (FLOW_WAIT with the 2 s
        estimate, which is what a run without ``fast_flow`` has)."""
        if not self._fast:
            return FLOW_WAIT
        return self._lag_model().flow_lag + self._cspan

    def _gain(self, error: float) -> float:
        """The share of the relative error a correction applies for ``error``
        (g/s): FLOW_GAIN; with the fast estimate FLOW_GAIN_FAST, shrunk for an
        error of the size of its noise (FLOW_SHRINK_K)."""
        if not self._fast:
            return FLOW_GAIN
        if self._cnoise is None:
            return FLOW_GAIN_FAST
        noise = FLOW_SHRINK_K * self._cnoise
        return FLOW_GAIN_FAST * error * error / (error * error + noise * noise + 1e-12)

    def _tolerance(self) -> float:
        """The flow error (g/s) below which nothing is corrected: the fixed
        tolerance, with the fast estimate at least FLOW_TOLERANCE_NOISE_K
        standard deviations of its own scatter."""
        if not self._fast:
            return FLOW_TOLERANCE
        noise = 0.0 if self._cnoise is None else FLOW_TOLERANCE_NOISE_K * self._cnoise
        return max(FLOW_TOLERANCE_FAST, noise)

    def _jump_in_window(self, t: float) -> bool:
        """A jump of the weight inside the fast estimate's window (the scale's
        timer button gives spikes of 3 g and more; an outlier frame): the
        estimate is not to be acted on. The same rule as ``_flow_unreliable``."""
        recent = [f for f in self._frames if f[0] >= t - self._cspan - 0.3]
        for (t1, w1), (t2, w2) in zip(recent, recent[1:]):  # noqa: B905
            rise = FLOW_JUMP_GRAMS + FLOW_MAX * min(max(t2 - t1, 0.0), JUMP_DT_MAX)
            if w2 - w1 > rise or w1 - w2 > FLOW_JUMP_GRAMS:
                return True
        return False

    def _ctl_flow(self, t: float) -> float | None:
        """The flow the controller and the flow exits act on: the fast
        estimate; None without one or while a jump of the weight is in its
        window."""
        if self._cflow is None or self._jump_in_window(t):
            return None
        return self._cflow

    def _probe_command(
        self, t: float, before: float | None, after: float, quiet: bool
    ) -> None:
        """A flow phase's command changed: remember what was expected of the
        flow (``_probe_finish`` measures the response). Only a change after a
        quiet time counts (PROBE_QUIET waits): the flow has settled, so the
        response of this change is the only one in the data."""
        self._probe = None
        phase = self.phase
        if (
            not self._fast
            or not quiet
            or before is None
            or phase is None
            or phase.flow is None
            or self.drop_t is None
            or self._cflow is None
            or self._cflow < FLOW_LEARN_MIN_FLOW
            or self._cap_acts(phase)
        ):
            return
        f = self.pump_min
        p0, p1 = profile_percent(before, f), profile_percent(after, f)
        if p0 <= 0.5 or p1 <= 0.5 or self._jump_in_window(t):
            return
        expected = self._cflow * self._lag_model().flow_ratio(p0, p1)
        if abs(expected - self._cflow) < FLOW_LEARN_MIN_STEP:
            return
        self._probe = {
            "t": t, "q0": self._cflow, "expected": expected,
            "dir": 1.0 if expected > self._cflow else -1.0,
            "series": [(t, self._cflow)],
        }

    def _probe_open(self, t: float, flow: float) -> bool:
        """The step being measured has not shown yet (less than half of what
        was expected, and not longer than FLOW_LAG_MAX plus the window ago):
        the controller does not correct again before it does - on a machine
        slower than its lag says, the correction would act on a flow that
        still shows the one before."""
        probe = self._probe
        if probe is None:
            return False
        if t - probe["t"] >= FLOW_LAG_MAX + self._cspan:
            self._probe = None
            return False
        moved = (flow - probe["q0"]) * probe["dir"]
        return moved < 0.5 * abs(probe["expected"] - probe["q0"])

    def _probe_finish(self, t: float, flow: float) -> None:
        """The wait after a change is over: the response of the fast estimate
        (if the change was a clean step, followed by no other) gives the half-
        response delay - the time at which the flow had moved half of the way
        to what it shows now, less the estimate's own half window. Learned
        into the model (``ThrottleModel.learn_flow_delay``, persisted)."""
        probe, self._probe = self._probe, None
        if probe is None or self._jump_in_window(t):
            return
        q0, direction = probe["q0"], probe["dir"]
        moved = (flow - q0) * direction
        if moved < 0.5 * abs(probe["expected"] - q0):
            return  # the flow did not follow (a limit, the cap, noise)
        level = q0 + 0.5 * (flow - q0)
        series = probe["series"]
        for (t1, q1), (t2, q2) in zip(series, series[1:]):  # noqa: B905
            if (q2 - level) * direction >= 0 > (q1 - level) * direction:
                crossing = t1 + (t2 - t1) * (level - q1) / (q2 - q1)
                delay = max(0.0, crossing - probe["t"] - self._cspan / 2)
                self._lag_model().learn_flow_delay(delay)
                return

    def quantize(self, percent: float) -> float:
        """Physical % -> the % of the entity value that is set: 0 (or the
        entity's minimum) only for <= 0 (a pause; with F = 0 also 0 %),
        else at least F on the grid."""
        if percent <= 0:
            return self.grid.percent(self.grid.value(0.0))
        return self.grid.quantize(min(POWER_MAX, percent), self.pump_min)

    def update(
        self,
        t: float,
        weight: float | None = None,
        flow: float | None = None,
        power: float | None = None,
        fresh: bool = True,
        pressure: float | None = None,
        pressure_lost: bool = False,
        flow_fast: float | None = None,
        flow_span: float = FAST_FLOW_WINDOW,
        flow_noise: float | None = None,
        pressure_age: float | None = None,
        device_power: float | None = None,
        power_unknown: bool = False,
    ) -> float | None:
        """Advance to shot time ``t``; the new power or None (unchanged).
        ``device_power`` (device mode): the real power of the regulating
        device; it also arrives as ``power``, here it drives the recorded
        trace, the loop power and the start of the next phase.
        ``power_unknown``: the device runs mode ``flow`` but shows no power
        (``Controller power`` unknown or unavailable): ``power`` is then only
        Home Assistant's own uncapped feed-forward, not what the pump gets, so
        the model takes no history point, no trim sample and no band tick
        (counted as ``no_device_power`` in the record).
        ``fresh``: ``weight`` is a new scale frame (not the last one repeated
        on a clock tick); only those count for the flow's reliability.
        ``pressure`` (1.2.0a1): the pressure in bar, None while the sensor
        shows no number; ``pressure_lost``: the sensor is lost for this shot
        (sticky: the run goes on without it). ``flow_fast`` (1.2.0a3, runs
        with ``fast_flow``): the fast flow estimate (None until it has its
        frames) and the window it spans, in s."""
        self._pressure = pressure
        self._dev_power = device_power if self.device_mode else None
        self._effect = device_power if self._dev_power is not None else (
            self.command if self.command is not None else self.start_power)
        self._power_unknown = power_unknown and self.device_mode
        self._note_pressure(t, pressure, pressure_age)
        if (
            self._ff is not None and pressure is not None and not pressure_lost
            and not self.pressure_lost and not self.pressure_stale
            and (pressure_age is None or self._pressure_new)
        ):
            self._ff.observe_pressure(
                self._pressure_t if self._pressure_t is not None else t, pressure
            )
        self._cflow = flow_fast
        self._cspan = flow_span
        self._cnoise = flow_noise
        if pressure_lost:
            self.pressure_lost = True
        if fresh and flow is not None:
            self._rise.append((t, flow))
            while self._rise and self._rise[0][0] < t - 3.0:
                self._rise.popleft()
        if fresh and self._probe is not None and flow_fast is not None:
            self._probe["series"].append((t, flow_fast))
            del self._probe["series"][:-80]
        if fresh and weight is not None:
            self._frames.append((t, weight))
            while self._frames and self._frames[0][0] < t - FLOW_WAIT - FLOW_WINDOW:
                self._frames.popleft()
        if weight is not None and self.drop_t is None:
            if weight >= DROP_GRAMS:
                self._drop_since = t if self._drop_since is None else self._drop_since
                if t - self._drop_since >= DROP_HOLD - 1e-9:
                    self.drop_t = self._drop_since
            else:
                self._drop_since = None
        if self.index < 0:
            self._enter(0, t, None, flow, power)
        guard = len(self.profile.phases) + 1
        self._fresh = fresh and weight is not None
        while not self.done and guard > 0:
            guard -= 1
            reason = self._exit(t, weight, flow)
            if reason is None:
                break
            self._enter(self.index + 1, t, reason, flow, power)
            # A weight or ratio exit used the frame: it is not a frame of
            # the next phase. After a duration or flow exit it still counts.
            if reason in (TARGET_VOLUMETRIC, TARGET_RATIO):
                self._fresh = False
        if self.shot_over:
            # The shot ends here: no return to 100 % (nothing runs on), no
            # point on the power trace.
            return None
        if fresh and flow is not None:
            self._observe_pair(t, flow, power)
        new = self.quantize(self._want(t, weight, flow, power))
        if self._ff is not None:
            self._ff_after(t, new, weight, flow, fresh)
        self._trace_device(t)
        if self.command is not None and abs(new - self.command) < 1e-6:
            return None
        before, self.command = self.command, new
        # The previous change is long past, and the flow stood still before this one.
        quiet = (
            self.last_change_t is None
            or t - self.last_change_t >= PROBE_QUIET - 1e-9
        ) and self._flow_flat(t)
        self.last_change_t = t
        if not self._dev_flow_traced():
            self._trace(t, new)
        if not self.driving and self._drive_ended_t != t:
            self._probe_command(t, before, new, quiet)  # the drive is no measured step
        return new

    def _held_power(self, phase: Phase) -> float:
        """The pump power (physical %) of a pressure phase the device does not
        regulate: not the power before (a fill's 100 % must not stay without a
        regulator) but what this machine needs for the target pressure - the
        learned map, else the share of the maximum pressure."""
        assert phase.pressure is not None
        target = self._ptarget_now if self._ptarget_now is not None else phase.pressure
        seed = PRESSURE_SEED_SHARE * POWER_MAX * target / self.max_pressure
        learned = self._lag_model().pressure_seed(target)
        if learned is not None:
            seed = learned
        return self._clamp(pump_power(seed, self.pump_min))

    def take_device_step(self) -> bool:
        """The device is to get the step mark (a pressure phase that starts after another phase,
        or a target that steps up) once: True once per marked phase, then False."""
        step, self._dev_step = self._dev_step, False
        return step and not self.device_held

    def device_seed(self) -> float | None:
        """Device mode, a pressure phase starts the device's loop from power
        mode: the start power the loop of Home Assistant would use (previous
        power, learned map or share of the target: ``_enter_pressure``), in
        physical %, for the caller to write to the pump power number before it
        switches the mode (the device takes it as its seed). It becomes this
        run's command, so a later phase compares with what the number holds."""
        phase = self.phase
        if not self.device_mode or self.device_held or phase is None or phase.pressure is None:
            return None
        seed = self._clamp(pump_power(self._ploop.power, self.pump_min))
        self.command = seed
        return seed

    def device_refused(self, t: float) -> float | None:
        """The device refused mode pressure or cap (it has no valid sensor and
        keeps its old mode): nothing regulates the pressure. In a pressure
        phase the pump power is held at the loop's start power (what Home
        Assistant's loop holds after a lost sensor); returned for the caller
        to set. Power and flow phases go on with their own power, the cap does
        not act. None: nothing to set."""
        if self.device_held:
            return None
        phase = self.phase
        if self.flow_device and phase is not None and phase.flow is not None and phase.pressure is None:
            # The device refused mode flow: this run's own feed-forward goes on in Home Assistant
            # (it has been computing the same power and writing it to the pump all along).
            self.flow_device = False
            if self.flow_model_phases and self.flow_model_phases[-1]["path"] == FLOW_PATH_FF_DEVICE:
                self.flow_model_phases[-1]["path"] = FLOW_PATH_FF_HA
                self.flow_model_phases[-1]["device_refused_t"] = round(t, 2)
            return None
        self.device_held = True
        if phase is None or phase.pressure is None:
            return None
        held = self._held_power(phase)
        self.command = held
        self.last_change_t = t
        self._trace(t, held)
        return held

    def _dev_flow_traced(self) -> bool:
        """The device runs a flow phase in mode flow and shows its power: the trace
        follows the device's real power, not Home Assistant's own (unused) wish."""
        if self._dev_power is None:
            return False
        setpoint = self.device_setpoint()
        return setpoint is not None and setpoint[0] == "flow"

    def _trace_device(self, t: float) -> None:
        """A phase the device regulates (pressure, or flow with the device's own
        feed-forward) sends no command that counts; the power trace follows the
        device's real power (a point per change of a point)."""
        power = self._dev_power
        if power is None:
            self._dev_traced = None
            return
        setpoint = self.device_setpoint()
        if setpoint is None or setpoint[0] not in ("pressure", "flow"):
            self._dev_traced = None
            return
        if self._dev_traced is None or abs(power - self._dev_traced) >= 1.0 - 1e-9:
            self._dev_traced = power
            self._trace(t, power)

    def _trace(self, t: float, value: float) -> None:
        self.trace.append([round(t, 2), round(value, 2)])
        if len(self.trace) > self.TRACE_MAX:
            # Thin: drop every second point of the older half, keep the ends.
            half = len(self.trace) // 2
            self.trace = self.trace[:half:2] + self.trace[half:]

    def finish(self, t: float | None) -> None:
        """The shot ended (relay off, cut, unload)."""
        if t is not None:
            self._end_drive(t, DRIVE_BREW_END)
        if not self.done and t is not None:
            self.phases.append([round(t, 2), self.index, None, EXIT_END])
        self.done = True


def migrate_profile_ids(throttle: dict[str, Any]) -> dict[str, Any]:
    """The stop store's throttle part from before 0.7.0b5 with built-in
    profile ids (StopStore 1.3 -> 1.4): the active profile by its id; an
    imported profile whose label is now reserved (a built-in id or English
    name, ``reserved_label``) renamed to "<label> (imported)", with a
    number when that name exists too ("<label> (imported 2)", ...); the
    active reference follows."""
    data = dict(throttle)
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        return data
    profiles = dict(profiles)
    active = profiles.get("active")
    raws = list(profiles.get("user") or [])
    taken = {
        label_key(r["label"])
        for r in raws
        if isinstance(r, dict) and isinstance(r.get("label"), str)
    }
    user = []
    active_renamed = False
    for raw in raws:
        if isinstance(raw, dict) and isinstance(raw.get("label"), str):
            label = raw["label"].strip()
            if reserved_label(label):
                n = 1
                new = f"{label} (imported)"
                while label_key(new) in taken or reserved_label(new):
                    n += 1
                    new = f"{label} (imported {n})"
                taken.add(label_key(new))
                if isinstance(active, str) and not active_renamed and label_key(active) == label_key(label):
                    active = new
                    active_renamed = True
                raw = {**raw, "label": new}
        user.append(raw)
    if isinstance(active, str) and not active_renamed:
        pid = builtin_id(active)
        if pid is not None:
            active = pid
    profiles["active"] = active
    profiles["user"] = user
    data["profiles"] = profiles
    return data


def migrate_phase_kinds(throttle: dict[str, Any]) -> dict[str, Any]:
    """The stop store's throttle part from before 1.0.0b8 without the
    phases' ``phase`` field (StopStore 1.4 -> 1.5): GaggiMate's
    "preinfusion"/"brew" was a label without effect and is no longer part
    of the format; it is removed from every phase of the own profiles."""
    data = dict(throttle)
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        return data
    user = []
    for raw in profiles.get("user") or []:
        if isinstance(raw, dict) and isinstance(raw.get("phases"), list):
            raw = {
                **raw,
                "phases": [
                    {k: v for k, v in p.items() if k != "phase"} if isinstance(p, dict) else p
                    for p in raw["phases"]
                ],
            }
        user.append(raw)
    data["profiles"] = {**profiles, "user": user}
    return data
