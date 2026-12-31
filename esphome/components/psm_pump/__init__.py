"""psm_pump – Pulse Skip Modulation fuer Vibrationspumpen (RobotDyn-AC-Dimmer).

Fachliches Vorbild: banoz/PSM bzw. banoz/PSM.Library (Akkumulator-Entscheidung
je Nulldurchgang, Ausgang HIGH/LOW bis zum naechsten gezaehlten Nulldurchgang)
und GaggiMate DimmedPump (PSM(sense, ssr, 100, FALLING, 1, 4)).
"""

import esphome.codegen as cg
from esphome import pins
from esphome.components import binary_sensor, button, number, select, sensor, voltage_sampler
import esphome.config_validation as cv
from esphome.const import (
    CONF_ID,
    CONF_NAME,
    DEVICE_CLASS_CONNECTIVITY,
    DEVICE_CLASS_FREQUENCY,
    DEVICE_CLASS_PRESSURE,
    ENTITY_CATEGORY_CONFIG,
    ENTITY_CATEGORY_DIAGNOSTIC,
    STATE_CLASS_MEASUREMENT,
    UNIT_HERTZ,
    UNIT_PERCENT,
)

CODEOWNERS = []
AUTO_LOAD = ["sensor", "binary_sensor", "button", "number", "select", "voltage_sampler"]
MULTI_CONF = False

CONF_ZERO_CROSS_PIN = "zero_cross_pin"
CONF_OUTPUT_PIN = "output_pin"
CONF_ZERO_CROSS_INTERRUPT_TYPE = "zero_cross_interrupt_type"
CONF_DIVIDER = "divider"
CONF_MIN_ZC_INTERVAL = "min_zero_cross_interval"
CONF_ZC_TIMEOUT = "zero_cross_timeout"
CONF_INITIAL_LEVEL = "initial_level"
CONF_ZC_FREQUENCY = "zero_cross_frequency"
CONF_PASSED_HALFWAVES = "passed_halfwaves"
CONF_ACTUAL_SHARE = "actual_share"
CONF_ZC_PRESENT = "zero_cross_present"

CONF_PRESSURE_SENSOR = "pressure_sensor"
CONF_ADC = "adc"
CONF_FULL_SCALE = "full_scale"
CONF_MIN_VOLTAGE = "min_voltage"
CONF_MAX_VOLTAGE = "max_voltage"
CONF_VOLTAGE_TOLERANCE = "voltage_tolerance"
CONF_VOLTAGE_FACTOR = "voltage_factor"
CONF_SAMPLE_RATE = "sample_rate"
CONF_PUBLISH_RATE = "publish_rate"
CONF_FILTER_TIME_CONSTANT = "filter_time_constant"
CONF_VALID_AFTER_SAMPLES = "valid_after_samples"
CONF_MAX_JUMP = "max_jump"
CONF_CONTROLLER = "controller"
CONF_KP = "kp"
CONF_KI = "ki"
CONF_TOLERANCE = "tolerance"
CONF_MAX_PRESSURE = "max_pressure"
CONF_FILL_FRACTION = "fill_fraction"
CONF_FILL_BOOST = "fill_boost"
CONF_LEAD = "lead"
CONF_INTEGRAL_LIMIT = "integral_limit"
CONF_SETPOINT_WEIGHT = "setpoint_weight"
CONF_SETPOINT_EXPONENT = "setpoint_exponent"
CONF_CAP_KP = "cap_kp"
CONF_CAP_KI = "cap_ki"
CONF_CAP_KI_OVER = "cap_ki_over"
CONF_CAP_LEAD = "cap_lead"
CONF_ENTITIES = "_entities"  # internal: the five fixed entities, filled by validation

# The device mode contract with the Coffee Assistant integration (ADR 0072, D31/D32).
# ESPHome derives an entity's object ID from its name - sanitize(snake_case(name)),
# esphome/core/entity_helpers.py get_base_entity_object_id() in 2026.11.2 - and there is
# no way to set it apart from the name. So the name is the contract: these five names
# are fixed and not configurable, and the object IDs are the first column. The list is
# defined here once; tests/test_esphome_pump_ids.py compares it with
# custom_components/coffee_assistant/const.py PRESSURE_DEVICE_OBJECT_IDS (same order).
# (object_id, name)
PRESSURE_DEVICE_ENTITIES = (
    ("pump_mode", "Pump mode"),
    ("target_pressure", "Target pressure"),
    ("pressure_cap", "Pressure cap"),
    ("pressure", "Pressure"),
    ("controller_power", "Controller power"),
)
# 1.4.0b4: a sixth, optional entity of the contract (the integration works without it): the button
# "Pressure step" marks that the target (or cap) just written steps up. The integration presses it
# after it wrote the target and the mode, so the controller of the new mode takes the mark. It is
# a button (a press is a one-shot event, not a state), and the press follows the target write in
# the integration's ordered command queue; a mode change in the same command list drops an earlier
# mark, so the press always comes last. Fixed name, like the five above (object id pressure_step).
PRESSURE_STEP_ENTITY = ("pressure_step", "Pressure step")
# Coffee Assistant 1.4.0b5: a seventh, optional entity of the contract: the number "Max pressure"
# (bar, 1-16). The integration writes its option "Maximum machine pressure" to it, so the pressure
# loop uses the same maximum as Home Assistant's own loop. The initial value is the YAML
# `max_pressure` of the controller block; the last value is restored after a restart. Fixed name
# (object id max_pressure).
MAX_PRESSURE_ENTITY = ("max_pressure", "Max pressure")
MAX_PRESSURE_STEP = 0.5  # bar, like the option of the integration
# 1.5.0: the numbers of mode flow, optional for the integration (firmware without them: Home Assistant
# computes the feed-forward itself). Fixed names like the entities above (the name is the contract).
# The parameters are FlowParams.device_values() of flow_model.py (decisions.md D8).
# (object_id, name, unit, min, max, step); the first is "Target flow", the others are the FlowParam of
# pump_logic.h in that order; ranges equal FLOW_PARAM_SPEC there.
FLOW_TARGET_ENTITY = ("target_flow", "Target flow", "g/s", 0.0, 20.0, 0.01)
FLOW_PARAM_ENTITIES = (
    ("flow_model_a", "Flow model a", "g/s", 0.0, 30.0, 0.01),
    ("flow_model_b", "Flow model b", "g/s/bar", -3.0, 3.0, 0.001),
    ("flow_model_gamma", "Flow model gamma", None, 0.3, 3.0, 0.001),
    ("flow_model_minimum", "Flow model minimum", "%", 0.0, 100.0, 0.1),
    ("flow_pump_minimum", "Flow pump minimum", "%", 0.0, 100.0, 0.1),
    ("flow_level_low", "Flow level low", None, 0.2, 2.5, 0.001),
    ("flow_level_high", "Flow level high", None, 0.2, 2.5, 0.001),
    ("flow_level_very_low", "Flow level very low", None, 0.2, 2.5, 0.001),
)
# 1.7.0: three more numbers, optional for the integration. "Flow drive": the cup flow at the start of a
# flow phase (g/s) arms one drive (the pump at 100 % until the line holds what the target needs);
# -1 cancels. "Flow drive water" (below): how much that drive adds. "Cap free" (0/1): the cap of mode
# cap is that of a flow or power phase, so a rising wish lifts its limit while the pressure is well
# below the cap. (object_id, name, unit, min, max, step)
FLOW_DRIVE_ENTITY = ("flow_drive", "Flow drive", "g/s", -1.0, 20.0, 0.01)
CAP_FREE_ENTITY = ("cap_free", "Cap free", None, 0.0, 1.0, 1.0)
# The water (g) the drive adds beyond the target flow, written before "Flow drive".
FLOW_DRIVE_WATER_ENTITY = ("flow_drive_water", "Flow drive water", "g", 0.0, 100.0, 0.01)
PUMP_MODE_OPTIONS = ["power", "pressure", "cap", "flow"]  # index = PumpMode in pump_logic.h
PRESSURE_MAX_TARGET = 16.0  # bar, also the most the cap number takes

psm_pump_ns = cg.esphome_ns.namespace("psm_pump")
PSMPump = psm_pump_ns.class_("PSMPump", cg.PollingComponent)
PumpModeSelect = psm_pump_ns.class_(
    "PumpModeSelect", select.Select, cg.Parented.template(PSMPump)
)
PumpStepButton = psm_pump_ns.class_(
    "PumpStepButton", button.Button, cg.Parented.template(PSMPump)
)
PumpNumber = psm_pump_ns.class_(
    "PumpNumber", number.Number, cg.Parented.template(PSMPump)
)
PumpFlowNumber = psm_pump_ns.class_(
    "PumpFlowNumber", number.Number, cg.Parented.template(PSMPump)
)
PumpMaxPressureNumber = psm_pump_ns.class_(
    "PumpMaxPressureNumber", number.Number, cg.Parented.template(PSMPump)
)

_ENTITY_SCHEMAS = {
    "pump_mode": select.select_schema(PumpModeSelect, icon="mdi:cog-transfer"),
    "target_pressure": number.number_schema(
        PumpNumber, icon="mdi:gauge", unit_of_measurement="bar"
    ),
    "pressure_cap": number.number_schema(
        PumpNumber, icon="mdi:gauge-full", unit_of_measurement="bar"
    ),
    "pressure": sensor.sensor_schema(
        unit_of_measurement="bar",
        accuracy_decimals=2,
        device_class=DEVICE_CLASS_PRESSURE,
        state_class=STATE_CLASS_MEASUREMENT,
    ),
    "controller_power": sensor.sensor_schema(
        unit_of_measurement=UNIT_PERCENT,
        accuracy_decimals=0,
        state_class=STATE_CLASS_MEASUREMENT,
        icon="mdi:pump",
    ),
    "pressure_step": button.button_schema(PumpStepButton, icon="mdi:stairs-up"),
    "max_pressure": number.number_schema(
        PumpMaxPressureNumber,
        icon="mdi:gauge-full",
        unit_of_measurement="bar",
        entity_category=ENTITY_CATEGORY_CONFIG,
    ),
}
_FLOW_NUMBERS = (
    FLOW_TARGET_ENTITY, *FLOW_PARAM_ENTITIES, FLOW_DRIVE_ENTITY, CAP_FREE_ENTITY, FLOW_DRIVE_WATER_ENTITY,
)
for _oid, _name, _unit, *_ in _FLOW_NUMBERS:
    _ENTITY_SCHEMAS[_oid] = number.number_schema(
        PumpFlowNumber,
        icon="mdi:water-pump",
        unit_of_measurement=_unit if _unit is not None else cv.UNDEFINED,
        entity_category=cv.UNDEFINED
        if _oid in (FLOW_TARGET_ENTITY[0], FLOW_DRIVE_ENTITY[0], FLOW_DRIVE_WATER_ENTITY[0])
        else ENTITY_CATEGORY_CONFIG,
    )


def _fixed_entities(config):
    """Validate the five fixed entities with their fixed names (no user input)."""
    names = dict(PRESSURE_DEVICE_ENTITIES)
    names[PRESSURE_STEP_ENTITY[0]] = PRESSURE_STEP_ENTITY[1]
    names[MAX_PRESSURE_ENTITY[0]] = MAX_PRESSURE_ENTITY[1]
    for oid, name, *_ in _FLOW_NUMBERS:
        names[oid] = name
    config = dict(config)
    config[CONF_ENTITIES] = {
        key: schema({CONF_NAME: names[key]}) for key, schema in _ENTITY_SCHEMAS.items()
    }
    return config


def _check_voltages(config):
    if config[CONF_MIN_VOLTAGE] >= config[CONF_MAX_VOLTAGE]:
        raise cv.Invalid(f"{CONF_MIN_VOLTAGE} must be below {CONF_MAX_VOLTAGE}")
    return config


PRESSURE_SENSOR_SCHEMA = cv.All(
    cv.Schema(
        {
            # An ADC (or any voltage sampler): the pin and attenuation are set there.
            # Use update_interval: never; this component reads it at 50-100 Hz.
            cv.Required(CONF_ADC): cv.use_id(voltage_sampler.VoltageSampler),
            # Pressure at the sensor's upper voltage, e.g. 12 for a 0-12 bar sensor.
            cv.Required(CONF_FULL_SCALE): cv.float_range(min=1.0, max=100.0),
            cv.Optional(CONF_MIN_VOLTAGE, default=0.5): cv.float_range(min=0.0, max=5.0),
            cv.Optional(CONF_MAX_VOLTAGE, default=4.5): cv.float_range(min=0.1, max=10.0),
            # Voltages this far outside the curve are faults (open pin, short, cable break).
            cv.Optional(CONF_VOLTAGE_TOLERANCE, default=0.2): cv.float_range(min=0.0, max=1.0),
            # Sensor volts per ADC volt: a resistor divider in front of the pin, e.g. 1.5 for 2:1.
            cv.Optional(CONF_VOLTAGE_FACTOR, default=1.0): cv.float_range(min=0.1, max=10.0),
            cv.Optional(CONF_SAMPLE_RATE, default="100Hz"): cv.All(
                cv.frequency, cv.Range(min=50.0, max=100.0)
            ),
            cv.Optional(CONF_PUBLISH_RATE, default="10Hz"): cv.All(
                cv.frequency, cv.Range(min=0.1, max=20.0)
            ),
            cv.Optional(
                CONF_FILTER_TIME_CONSTANT, default="150ms"
            ): cv.positive_time_period_milliseconds,
            # Plausible samples in a row before the value counts again.
            cv.Optional(CONF_VALID_AFTER_SAMPLES, default=20): cv.int_range(min=1, max=1000),
            # A jump between two samples above this share of the full scale is
            # not a pressure (floating pin, loose contact).
            cv.Optional(CONF_MAX_JUMP, default=0.25): cv.float_range(min=0.01, max=1.0),
            # Start values of the integration's controller (pressure_model.py), untuned.
            cv.Optional(CONF_CONTROLLER, default={}): cv.Schema(
                {
                    cv.Optional(CONF_KP, default=1.0): cv.float_range(min=0.0, max=20.0),
                    cv.Optional(CONF_KI, default=1.5): cv.float_range(min=0.0, max=20.0),
                    cv.Optional(CONF_TOLERANCE, default=0.1): cv.float_range(min=0.0, max=2.0),
                    cv.Optional(CONF_MAX_PRESSURE, default=9.0): cv.float_range(min=1.0, max=PRESSURE_MAX_TARGET),
                    # Acts on the pressure as it will be this far ahead at its rise.
                    cv.Optional(CONF_LEAD, default="1600ms"): cv.positive_time_period_milliseconds,
                    # Largest relative error the integral part works on.
                    cv.Optional(CONF_INTEGRAL_LIMIT, default=0.4): cv.float_range(min=0.05, max=2.0),
                    # Share of the power step a move of the target makes ahead of the error,
                    # and the exponent of power over pressure it assumes.
                    cv.Optional(CONF_SETPOINT_WEIGHT, default=0.3): cv.float_range(min=0.0, max=1.0),
                    cv.Optional(CONF_SETPOINT_EXPONENT, default=1.6): cv.float_range(min=1.0, max=2.5),
                    cv.Optional(CONF_FILL_FRACTION, default=0.25): cv.float_range(min=0.0, max=1.0),
                    cv.Optional(CONF_FILL_BOOST, default=2.0): cv.float_range(min=1.0, max=10.0),
                    cv.Optional(CONF_CAP_KP, default=1.5): cv.float_range(min=0.0, max=20.0),
                    cv.Optional(CONF_CAP_KI, default=1.5): cv.float_range(min=0.0, max=20.0),
                    cv.Optional(CONF_CAP_KI_OVER, default=3.0): cv.float_range(min=0.0, max=20.0),
                    cv.Optional(CONF_CAP_LEAD, default="1500ms"): cv.positive_time_period_milliseconds,
                }
            ),
        }
    ),
    _check_voltages,
    _fixed_entities,
)

gpio_ns = cg.esphome_ns.namespace("gpio")
ZC_INTERRUPT_TYPES = {
    "RISING": gpio_ns.INTERRUPT_RISING_EDGE,
    "FALLING": gpio_ns.INTERRUPT_FALLING_EDGE,
}

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(PSMPump),
        cv.Required(CONF_ZERO_CROSS_PIN): pins.internal_gpio_input_pin_schema,
        cv.Required(CONF_OUTPUT_PIN): pins.internal_gpio_output_pin_schema,
        cv.Optional(CONF_ZERO_CROSS_INTERRUPT_TYPE, default="FALLING"): cv.enum(
            ZC_INTERRUPT_TYPES, upper=True
        ),
        cv.Optional(CONF_DIVIDER, default=1): cv.int_range(min=1, max=2),
        # GaggiMate: interruptMinTimeDiff = 4 ms (Entprellung des ZC-Eingangs)
        cv.Optional(
            CONF_MIN_ZC_INTERVAL, default="4ms"
        ): cv.positive_time_period_microseconds,
        # Backstop: 3 Halbwellen bei 50 Hz
        cv.Optional(
            CONF_ZC_TIMEOUT, default="30ms"
        ): cv.positive_time_period_microseconds,
        cv.Optional(CONF_INITIAL_LEVEL, default=100): cv.int_range(min=0, max=100),
        cv.Optional(CONF_ZC_FREQUENCY): sensor.sensor_schema(
            unit_of_measurement=UNIT_HERTZ,
            accuracy_decimals=1,
            device_class=DEVICE_CLASS_FREQUENCY,
            state_class=STATE_CLASS_MEASUREMENT,
            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
            icon="mdi:sine-wave",
        ),
        cv.Optional(CONF_PASSED_HALFWAVES): sensor.sensor_schema(
            unit_of_measurement="1/s",
            accuracy_decimals=1,
            state_class=STATE_CLASS_MEASUREMENT,
            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
            icon="mdi:pulse",
        ),
        cv.Optional(CONF_ACTUAL_SHARE): sensor.sensor_schema(
            unit_of_measurement=UNIT_PERCENT,
            accuracy_decimals=1,
            state_class=STATE_CLASS_MEASUREMENT,
            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
            icon="mdi:percent",
        ),
        cv.Optional(CONF_ZC_PRESENT): binary_sensor.binary_sensor_schema(
            device_class=DEVICE_CLASS_CONNECTIVITY,
            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
        ),
        # Optional pressure controller. Without it nothing below exists and the
        # pump stays in mode power, exactly as before.
        cv.Optional(CONF_PRESSURE_SENSOR): PRESSURE_SENSOR_SCHEMA,
    }
).extend(cv.polling_component_schema("1s"))


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    zc = await cg.gpio_pin_expression(config[CONF_ZERO_CROSS_PIN])
    cg.add(var.set_zero_cross_pin(zc))
    out = await cg.gpio_pin_expression(config[CONF_OUTPUT_PIN])
    cg.add(var.set_output_pin(out))
    cg.add(var.set_interrupt_type(config[CONF_ZERO_CROSS_INTERRUPT_TYPE]))
    cg.add(var.set_divider(config[CONF_DIVIDER]))
    cg.add(var.set_min_zc_interval_us(config[CONF_MIN_ZC_INTERVAL].total_microseconds))
    cg.add(var.set_zc_timeout_us(config[CONF_ZC_TIMEOUT].total_microseconds))
    cg.add(var.set_level(config[CONF_INITIAL_LEVEL]))

    if CONF_ZC_FREQUENCY in config:
        s = await sensor.new_sensor(config[CONF_ZC_FREQUENCY])
        cg.add(var.set_zc_frequency_sensor(s))
    if CONF_PASSED_HALFWAVES in config:
        s = await sensor.new_sensor(config[CONF_PASSED_HALFWAVES])
        cg.add(var.set_passed_halfwaves_sensor(s))
    if CONF_ACTUAL_SHARE in config:
        s = await sensor.new_sensor(config[CONF_ACTUAL_SHARE])
        cg.add(var.set_actual_share_sensor(s))
    if CONF_ZC_PRESENT in config:
        b = await binary_sensor.new_binary_sensor(config[CONF_ZC_PRESENT])
        cg.add(var.set_zc_present_sensor(b))

    if CONF_PRESSURE_SENSOR in config:
        await _pressure_to_code(var, config[CONF_PRESSURE_SENSOR])


async def _pressure_to_code(var, conf):
    adc = await cg.get_variable(conf[CONF_ADC])
    cg.add(var.set_pressure_adc(adc))
    cg.add(
        var.set_sensor_calibration(
            conf[CONF_MIN_VOLTAGE],
            conf[CONF_MAX_VOLTAGE],
            conf[CONF_FULL_SCALE],
            conf[CONF_VOLTAGE_TOLERANCE],
            conf[CONF_VOLTAGE_FACTOR],
            conf[CONF_VALID_AFTER_SAMPLES],
            conf[CONF_FILTER_TIME_CONSTANT].total_milliseconds / 1000.0,
            conf[CONF_MAX_JUMP],
        )
    )
    ctl = conf[CONF_CONTROLLER]
    cg.add(
        var.set_pressure_gains(
            ctl[CONF_KP],
            ctl[CONF_KI],
            ctl[CONF_TOLERANCE],
            ctl[CONF_MAX_PRESSURE],
            ctl[CONF_FILL_FRACTION],
            ctl[CONF_FILL_BOOST],
            ctl[CONF_LEAD].total_milliseconds / 1000.0,
            ctl[CONF_INTEGRAL_LIMIT],
            ctl[CONF_SETPOINT_WEIGHT],
            ctl[CONF_SETPOINT_EXPONENT],
        )
    )
    cg.add(
        var.set_cap_gains(
            ctl[CONF_CAP_KP],
            ctl[CONF_CAP_KI],
            ctl[CONF_CAP_KI_OVER],
            ctl[CONF_CAP_LEAD].total_milliseconds / 1000.0,
        )
    )
    cg.add(var.set_sample_period_us(round(1e6 / conf[CONF_SAMPLE_RATE])))
    cg.add(var.set_publish_period_ms(round(1e3 / conf[CONF_PUBLISH_RATE])))

    ents = conf[CONF_ENTITIES]
    sel = await select.new_select(ents["pump_mode"], options=PUMP_MODE_OPTIONS)
    await cg.register_parented(sel, var)
    cg.add(var.set_mode_select(sel))
    tgt = await number.new_number(
        ents["target_pressure"], min_value=0.0, max_value=PRESSURE_MAX_TARGET, step=0.1
    )
    await cg.register_parented(tgt, var)
    cg.add(var.set_target_number(tgt))
    cap = await number.new_number(
        ents["pressure_cap"], min_value=0.0, max_value=PRESSURE_MAX_TARGET, step=0.1
    )
    await cg.register_parented(cap, var)
    cg.add(cap.set_is_cap(True))
    cg.add(var.set_cap_number(cap))
    ps = await sensor.new_sensor(ents["pressure"])
    cg.add(var.set_pressure_sensor(ps))
    cp = await sensor.new_sensor(ents["controller_power"])
    cg.add(var.set_controller_power_sensor(cp))
    st = await button.new_button(ents["pressure_step"])
    await cg.register_parented(st, var)
    cg.add(var.set_step_button(st))
    mp = await number.new_number(
        ents["max_pressure"],
        min_value=1.0,
        max_value=PRESSURE_MAX_TARGET,
        step=MAX_PRESSURE_STEP,
    )
    await cg.register_parented(mp, var)
    cg.add(var.set_max_pressure_number(mp))
    oid, _name, _unit, lo, hi, step = FLOW_TARGET_ENTITY
    ft = await number.new_number(ents[oid], min_value=lo, max_value=hi, step=step)
    await cg.register_parented(ft, var)
    cg.add(ft.set_param(-1))
    cg.add(var.set_flow_target_number(ft))
    for index, (oid, _name, _unit, lo, hi, step) in enumerate(FLOW_PARAM_ENTITIES):
        fp = await number.new_number(ents[oid], min_value=lo, max_value=hi, step=step)
        await cg.register_parented(fp, var)
        cg.add(fp.set_param(index))
        cg.add(var.add_flow_param_number(fp))
    for code, (oid, _name, _unit, lo, hi, step), setter in (
        (-2, FLOW_DRIVE_ENTITY, var.set_flow_drive_number),
        (-3, CAP_FREE_ENTITY, var.set_cap_free_number),
        (-4, FLOW_DRIVE_WATER_ENTITY, var.set_flow_drive_water_number),
    ):
        num = await number.new_number(ents[oid], min_value=lo, max_value=hi, step=step)
        await cg.register_parented(num, var)
        cg.add(num.set_param(code))
        cg.add(setter(num))
