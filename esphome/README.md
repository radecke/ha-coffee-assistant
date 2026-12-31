# psm_pump - ESPHome component for a vibration pump with an optional pressure controller

Drives the vibration pump of an espresso machine by pulse skip modulation (PSM)
through an AC dimmer (for example RobotDyn: zero-cross input, triac gate output).
With a pressure sensor it can also hold a pump pressure or cap the pressure on
the device itself, without Home Assistant in the loop.

The component works on its own. It is also the device half of the
[Coffee Assistant](../README.md) pressure control ("device mode"): when Coffee
Assistant finds the five fixed entities below on the pump's device, it hands
pressure phases and caps to the device. How the integration finds the device,
what it sends and how it behaves if something fails:
[Device mode](../docs/pressure.md#device-mode-pressure-control-on-the-esp32).

## Install

Add the component from this repository:

```yaml
external_components:
  - source:
      type: git
      url: https://github.com/radecke/ha-coffee-assistant
      ref: main                      # or a release tag
      path: esphome/components
    components: [psm_pump]
```

`example-pump.yaml` is a complete device configuration. Tested with ESPHome
2026.11.2, ESP32 and ESP-IDF.

**Minimum ESPHome version: 2026.2.0.** The number `Max pressure` saves its value with
`make_entity_preference`, which older versions do not have. The component does not
compile with ESPHome 2026.1.0 or 2025.12.0.

## Power mode (always there)

Behaviour unchanged from the first version:

| Option | Default | Meaning |
|---|---|---|
| `zero_cross_pin`, `output_pin` | required | Dimmer Z-C input and triac gate output |
| `zero_cross_interrupt_type` | `FALLING` | Edge of the zero-cross pulse that counts |
| `divider` | `1` | `2` = decide every second crossing (use 2 at 100 Hz crossings) |
| `min_zero_cross_interval` | `4ms` | Debounce of the zero-cross input |
| `zero_cross_timeout` | `30ms` | No crossing for this long: output permanently on (100 %) |
| `initial_level` | `100` | Power at boot, in percent |

Call `id(pump).set_level(x)` (for example from a template number) to set the
power in percent. Diagnostics: `zero_cross_frequency`, `passed_halfwaves`,
`actual_share`, `zero_cross_present`.

## Pressure controller (optional)

Add a `pressure_sensor:` block. Without it nothing below exists and the device
stays in mode power.

| Option | Default | Meaning |
|---|---|---|
| `adc` | required | ID of an `adc` sensor (pin and attenuation are set there, use `update_interval: never`) |
| `full_scale` | required | Pressure in bar at `max_voltage` (for example 12) |
| `min_voltage` / `max_voltage` | `0.5` / `4.5` | Sensor curve in volts at 0 bar / full scale |
| `voltage_tolerance` | `0.2` | Volts outside the curve that still count as plausible |
| `voltage_factor` | `1.0` | Sensor volts per ADC volt (a divider in front of the pin) |
| `sample_rate` | `100Hz` | 50-100 Hz; the controller runs on every sample |
| `publish_rate` | `10Hz` | Rate of the `Pressure` and `Controller power` values to Home Assistant |
| `filter_time_constant` | `150ms` | Low pass on the reading |
| `valid_after_samples` | `20` | Plausible samples in a row before a value counts |
| `max_jump` | `0.25` | A jump between two samples above this share of the scale is not a pressure (floating pin, loose contact) |
| `controller:` | see below | Controller start values |

A 0.5-4.5 V sensor needs a divider to stay below the ESP32 ADC's input range
(about 3.1 V at 12 dB); set `voltage_factor` to the ratio.

### Entities (fixed names)

The component creates seven entities, and twelve more for the mode `flow` and the cap (below). The button, the `Max pressure` number and these numbers are optional for Coffee Assistant. Their **names are fixed and cannot be
configured**, because ESPHome derives the entity ID from the name and
Coffee Assistant recognises the device by these IDs:

| Name | Object ID | Type | |
|---|---|---|---|
| Pump mode | `pump_mode` | select | `power`, `pressure`, `cap`, `flow` |
| Target pressure | `target_pressure` | number | bar, 0-16, step 0.1 |
| Pressure cap | `pressure_cap` | number | bar, 0-16, 0 = off |
| Pressure | `pressure` | sensor | bar, filtered, `unknown` while the sensor is not valid |
| Controller power | `controller_power` | sensor | %, what the pump gets |
| Pressure step | `pressure_step` | button | optional for Coffee Assistant: marks a step up of the target |
| Max pressure | `max_pressure` | number | bar, 1-16, step 0.5. Coffee Assistant writes its option "Maximum machine pressure" here. Start value: `max_pressure` of `controller:`. Kept after a restart |

Your own power number (the one that calls `set_level`) stays as it is: in mode
`power` it is the pump power, in mode `cap` it is the start and top value. In mode
`flow` it is not used.

The twelve further numbers also have fixed names. They need no YAML. Coffee Assistant
writes them; you do not set them by hand. The model parameters are kept after a restart, the
target flow is not. `Target flow` and the eight model parameters are all or none: firmware that has `Target flow` but not all of them counts as having no mode `flow`. Home Assistant then computes the feed-forward itself. `Cap free` is optional on its own. `Flow drive` and `Flow drive water` are optional and work only together.

| Name | Object ID | Unit and range |
|---|---|---|
| Target flow | `target_flow` | g/s, 0-20, step 0.01 |
| Flow model a | `flow_model_a` | g/s, 0-30 (flow at full power and 0 bar; 0 = no model) |
| Flow model b | `flow_model_b` | g/s per bar, -3 to 3 |
| Flow model gamma | `flow_model_gamma` | 0.3-3 |
| Flow model minimum | `flow_model_minimum` | %, 0-100 |
| Flow pump minimum | `flow_pump_minimum` | %, 0-100 |
| Flow level low | `flow_level_low` | 0.2-2.5 (pump factor at 5 bar, times the in-shot trim) |
| Flow level high | `flow_level_high` | 0.2-2.5 (pump factor at and above 7.25 bar, times the in-shot trim) |
| Flow level very low | `flow_level_very_low` | 0.2-2.5, step 0.001 (pump factor at and below 2 bar, times the in-shot trim) |
| Flow drive | `flow_drive` | g/s, -1 to 20: the cup flow at the start of a flow phase arms one drive, -1 cancels it |
| Flow drive water | `flow_drive_water` | g, 0-100: how much water the next drive adds beyond the target flow, written before `Flow drive` |
| Cap free | `cap_free` | 0 or 1: the cap of mode `cap` belongs to a power or flow phase (1) or to a flow limit (0). |

**Migration.** Older example configurations had an `on_client_disconnected`
hook under `api:` that set this number to 100. Remove it. The component handles
the loss of the Home Assistant connection itself (see Failsafe), and the hook
fires when any API client disconnects (a log viewer, for example), which would
lift the maximum of mode `cap`.

### Modes

- `power`: the pump runs at the power you set. Nothing else.
- `pressure`: a PI controller holds `Target pressure` by changing the pump power.
  It works in the logarithm of the power on the relative error, with
  anti-windup. Far below the target the pump runs at 100 % from the first sample.
  The controller takes over from the moment the pressure, with its rise, has reached
  30 % of the target. The integral part works only there, so a dry puck that fills
  does not wind it up.
- `flow`: the device turns `Target flow` (g/s) into a pump power. It does this in every
  control step, with the pressure it measures. It needs the pump model that Coffee Assistant
  writes to the `Flow model ...` numbers (see above). The model gives the flow at full power
  as `a + b x pressure`, scaled by the pump factor (it changes linearly between 5 and 7.25 bar)
  and by the power curve. At or below 10 % of `a` the pump is taken as stalled and runs at 100 %.
  A target of 0 gives the pump minimum (`Flow pump minimum`, rounded up to a whole percent).
  The device does not read a scale. With a `Pressure cap` the pump runs at the lower of the
  model power and the power that holds the cap, as in mode `cap`. The mode is refused without
  a plausible pressure or without a model (`Flow model a` = 0). While the model or the pressure
  fails, the pump runs at 100 %. A value written to `Flow drive` starts a drive with the next
  control step of mode `flow`: the pump runs at 100 % until the line holds what the target flow
  needs, then at the model power. The drive ends after 2 s at the latest, and also at a new target,
  at a mode change, without a valid pressure and when the connection to Home Assistant is lost.
- `cap`: the pump runs at your power, limited so that the pressure stays under
  `Pressure cap` (0 = no limit). It starts at your power; the limit starts to act
  from the moment the pressure, with its rise, has reached 30 % of the cap. With `Cap free` = 1,
  and always in mode `flow`, a rising wish also lifts the limit while the pressure (with its rise)
  is well below the cap: fully up to half of the cap, not at all from 70 % on.
  In a simulation fitted to recorded shots (three pucks, five noise sequences each), a 3 bar cap at full
  power with a command delay of 0.3 s (the delay of the test rig; the command path of the device itself
  takes about 25 ms) is passed by 0.4 to 0.9 bar (mean 0.6 bar) and the pressure is 0.2 to 0.8 bar under
  it after 40 s; with 25 ms it is not passed and the pressure is 0.2 to 0.3 bar under it.
  A 9 bar cap is not passed and a 9 bar target is passed by 0 to 0.8 bar. The fit covers 0 to
  5 bar, the values above that are extrapolated.

The controller is the same method and uses the same start values as the Coffee
Assistant integration (`custom_components/coffee_assistant/pressure_model.py`),
but it runs on every ADC sample on the device. The start values are untuned;
change them under `controller:` (`kp`, `ki`, `tolerance`, `max_pressure`,
`lead`, `integral_limit`, `setpoint_weight`, `setpoint_exponent`, `fill_fraction`,
`fill_boost`, `cap_kp`, `cap_ki`, `cap_ki_over`, `cap_lead`). The options
`fill_fraction` and `fill_boost` have no effect any more.

Same as the integration (1.2.0a3): every sample goes through the low pass, the
loop acts on the pressure `lead` (1.6 s) ahead at its rise, the cap acts on the pressure `cap_lead` (1.5 s) ahead, the integral part
carries a relative error up to `integral_limit` (0.4), and a move of the target
moves the power ahead of the error by `setpoint_weight` (0.3) of what
`setpoint_exponent` (1.6, power over pressure) says. The integration learns that
exponent and a start power per machine; the device uses the fixed exponent. The
start power the integration chose is written to your power number before it
switches to `pressure`. The loop uses it only when the pressure is already near
the target at the start; far below the target the pump runs at 100 %.

### Failsafe

- No pressure sensor configured, or the reading is not plausible (open pin,
  short circuit, cable break; a voltage outside the curve): `pressure`, `cap` and `flow`
  cannot be selected, the `Pressure` entity is `unknown`, and if one of them is
  active the pump runs at 100 %. The controller starts again from its seed power
  when the reading has been plausible for `valid_after_samples` samples.
- API connection to Home Assistant lost:
  - mode `power`: 100 % at once;
  - mode `pressure`, `cap` or `flow`: the device holds the last target pressure, cap or
    target flow, and the model.
- No zero crossing for `zero_cross_timeout`: output permanently on (100 %), in
  every mode. This watchdog runs on a hardware timer and does not depend on
  anything else.

**Wiring a floating pin.** Put a pull-down resistor from the ADC pin to GND (10 kOhm
or less; the lower resistor of a divider does the same). A broken signal wire
then reads about 0 V, which is outside the curve (below `min_voltage` minus
`voltage_tolerance`), and the component rejects it. Without a pull-down the pin
floats and can settle on a steady voltage inside the curve. A steady voltage
in the middle of the curve cannot be told from a real pressure by the
component: it only rejects values outside the curve, jumps and dropouts.

## Tests

`esphome/tests/run_tests.sh` compiles the controller logic
(`components/psm_pump/pump_logic.h`, no ESPHome dependency) with `g++` and runs
the native tests: bit-identical power mode against the original decision code,
the controller against a simulated pump and puck, the failsafe cases and the
open-pin cases.
