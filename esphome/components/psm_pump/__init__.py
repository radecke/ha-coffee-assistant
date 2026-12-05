"""psm_pump – Pulse Skip Modulation fuer Vibrationspumpen (RobotDyn-AC-Dimmer).

Fachliches Vorbild: banoz/PSM bzw. banoz/PSM.Library (Akkumulator-Entscheidung
je Nulldurchgang, Ausgang HIGH/LOW bis zum naechsten gezaehlten Nulldurchgang)
und GaggiMate DimmedPump (PSM(sense, ssr, 100, FALLING, 1, 4)).
"""

import esphome.codegen as cg
from esphome import pins
from esphome.components import binary_sensor, sensor
import esphome.config_validation as cv
from esphome.const import (
    CONF_ID,
    DEVICE_CLASS_CONNECTIVITY,
    DEVICE_CLASS_FREQUENCY,
    ENTITY_CATEGORY_DIAGNOSTIC,
    STATE_CLASS_MEASUREMENT,
    UNIT_HERTZ,
    UNIT_PERCENT,
)

CODEOWNERS = []
AUTO_LOAD = ["sensor", "binary_sensor"]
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

psm_pump_ns = cg.esphome_ns.namespace("psm_pump")
PSMPump = psm_pump_ns.class_("PSMPump", cg.PollingComponent)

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
