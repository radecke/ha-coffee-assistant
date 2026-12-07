# Pressure sensor

**Status: pre-release (1.2.0a3), not tuned.** The pressure features are tested with simulations and in software only. Nobody ran them on a machine yet. All built-in values are only start values.

A pressure sensor on the brew line adds three functions to [Coffee Assistant](../README.md#pressure-sensor):

- The brew card shows the pressure of every brew.
- A pump profile can hold a pressure target in a phase.
- A pump profile can limit the pressure of a phase (a cap) and end a phase at a pressure value (an exit).

The sensor is optional. Without it, nothing changes.

## Contents

- [Set up the sensor](#set-up-the-sensor)
- [Report rate of the sensor](#report-rate-of-the-sensor)
- [What the integration records](#what-the-integration-records)
- [Pressure phases, caps and exits](#pressure-phases-caps-and-exits)
- [Profile format](#profile-format)
- [Device mode: pressure control on the ESP32](#device-mode-pressure-control-on-the-esp32)
- [If the sensor fails during a brew](#if-the-sensor-fails-during-a-brew)
- [Without a sensor](#without-a-sensor)
- [Built-in profiles with pressure](#built-in-profiles-with-pressure)
- [Limits](#limits)

## Set up the sensor

Go to **Settings → Devices & services → Coffee Assistant → Configure → Pressure sensor**. The changes apply at once.

| Option | Meaning |
|---|---|
| **Pressure sensor** | A sensor with the device class `pressure`. Leave it empty to switch all pressure features off. |
| **Maximum machine pressure** | The setting of the overpressure valve of the machine, in bar. Range 1–16 bar, step 0.5, default 9. |

The maximum machine pressure does **not** limit the pump. It sets the top of the pressure axis on the brew card and the reference for the height of a pressure phase in the profile preview.

The integration converts the unit of the sensor to bar. If the unit is missing or Home Assistant cannot convert it, the pressure features stay off and a repair issue names the sensor and the unit. A value of `unavailable` or `unknown` is no value.

## Report rate of the sensor

The sensor must report a value at least every 2 s. For a good control, it must report a value every 0.1 s to 0.2 s.

- If the sensor reports no value for 2 s in a brew, the integration treats it as failed for the rest of the brew.
- With one value each second, a low pressure target does not settle, and a pressure exit can fire on one old value.
- A value that is the same as the last value counts as a new report.

For an ESPHome sensor:

- Set `update_interval` to 100 ms to 200 ms. The default of 60 s is too slow.
- Do not use a filter that holds back reports (`delta` or `throttle`). A `delta` filter sends no value while the pressure stays in the band, and the sensor then looks failed.
- If you must filter, add `heartbeat: 200ms` as the last filter.

## What the integration records

The integration records the pressure from the moment the pump relay turns on (or from the brew start, if the station has no machine switch) to the end of the brew.

- It stores the mean of each 0.1 s as one point `[time, bar]`. A brew keeps at most 1500 points.
- Each brew gets `peak_pressure` and `mean_pressure` in its [metrics](brews.md#brew-metrics).
- The [brew card](card.md#pressure) shows the pressure line, the tile **Pressure**, the peak pressure and the pressure at your pointer.

Brews that you recorded without a sensor have no pressure data.

## Pressure phases, caps and exits

In the [profile editor](card.md#profile-editor-card), these items appear only with a sensor.

- **Pressure phase.** *Pressure* is a pump kind next to Power, Flow and Pause. The integration steers the pump power to a pressure target of 0.1–16 bar in steps of 0.1 bar. An optional **Max. flow** (above 0 and up to 10 g/s) limits the scale flow from the first drop. The value `0`, or no value, means no flow limit. A transition into a pressure phase moves the target with the curve of the transition. The integration learns the start power of your machine from earlier brews.
- **Pressure cap.** A power phase and a flow phase can have a cap in bar (**Max. pressure**, 0.1–16 bar). If the pressure reaches the cap, the integration reduces the power until the pressure is below the cap. The value `0` means no cap. While no pressure has built up, a phase with a cap starts at a lower power, so that the pressure does not exceed the cap. Such a phase builds up more slowly at the start.
- **Pressure exit.** A phase can end when the pressure is at or above (`≥`) or at or below (`≤`) a value for 0.3 s. It ends only the phase, never the brew.
- **Recipes.** The pressure target and the pressure exit can be [adjustable in a recipe](../README.md#recipes-with-your-own-profiles). The flow limit and the caps cannot.

## Profile format

The format is the [profile format](pump-control.md#profile-format) of the pump profiles. These forms are new:

| Use | `pump` |
|---|---|
| Pressure target | `{"target": "pressure", "pressure": 9}` |
| Pressure target with a flow limit | `{"target": "pressure", "pressure": 9, "flow": 4}` |
| Flow phase with a pressure cap | `{"target": "flow", "flow": 2, "pressure": 9}` |
| Power phase with a pressure cap | `{"target": "power", "power": 70, "pressure": 9}` |

The last form is an extension of this integration. A pressure exit is `{"type": "pressure", "operator": "gte", "value": 2.8}` in `targets`. The import and the export accept these forms with a sensor.

## Device mode: pressure control on the ESP32

**Status: pre-release, not tuned, not run on a machine yet.**

With device mode, the pressure loop runs on the pump device. The device is an ESP32 with the ESPHome component `psm_pump` of this repository. Home Assistant only tells the device what to hold. How to build the device: [`esphome/README.md`](../esphome/README.md).

**Requirements.** The integration finds the device by itself. It looks at the device of the **pump power entity** of the station. The device must have these five ESPHome entities (not disabled):

| Name | Type |
|---|---|
| `Pump mode` | select (`power`, `pressure`, `cap`) |
| `Target pressure` | number, bar |
| `Pressure cap` | number, bar |
| `Pressure` | sensor, bar |
| `Controller power` | sensor, % |

The component creates the entities with these names. You can rename them in Home Assistant. Device mode also needs a working pressure sensor in the options and the pump mode `throttle`. If a requirement is missing, Home Assistant controls the pressure itself. The select *Brew profile* has the attribute `pressure_device` with the five entity IDs while the integration finds the device. The integration decides once at the start of each shot.

**Switch it off.** Go to **Configure → Pressure sensor** and turn off **Pressure control on the pump device**. The default is on.

**Failsafe on the device.**

- No plausible pressure reading: in mode `pressure` or `cap`, the pump runs at 100 %.
- No connection to Home Assistant: in mode `power`, the pump goes to 100 % at once. In mode `pressure` or `cap`, the device holds the last target or cap.
- No zero crossing of the mains for 30 ms: the output is on (100 %) in every mode.

**In Home Assistant, during a brew.** If the device is not reachable, the integration writes one warning and sends the next value with the next step of the phase. It does not switch to its own pressure loop in the middle of a shot. If the device refuses the mode `pressure` or `cap`, the integration writes one warning for the shot. At the end of the shot, the integration sets the device back to `power` with no cap. If the call fails, it tries again.

The device uses a fixed start behaviour. A dry puck can take longer to build up pressure than with the control in Home Assistant.

## If the sensor fails during a brew

The sensor counts as failed when it reports no new value for 2 s. It stays failed for the rest of this brew.

- The line on the card ends at the last good value. The note under the time says *pressure sensor lost at x s*.
- A pressure phase keeps the last power. In device mode, the device keeps its last target.
- A cap does not act. Pressure exits do not fire. Duration, weight and ratio exits work as before.
- The brew record has the field `pressure_lost` with the time of the last good value.

## Without a sensor

- A profile with a pressure phase or a pressure exit cannot start. The select lists it as unavailable (`unavailable_profiles`: `needs_pressure_sensor`), and the editor shows it greyed out with *needs pressure sensor*. If a shot starts with such a profile, the pump stays at 100 %, and `last_outcome` is `pressure_unavailable`.
- A profile with only caps runs without the caps.
- The import, the services and the editor refuse a pressure phase and a pressure exit with the message *needs a pressure sensor*.
- The two built-in profiles with pressure are not in the list.
- The card shows nothing about pressure.

## Built-in profiles with pressure

These two profiles are in the list only with a working sensor. The values are start values.

| Profile | Phases |
|---|---|
| `classic_9_bar` — Classic 9 bar | Pre-infusion at 3 bar until 1 g in the cup or 12 s. Then 9 bar with a transition of 2 s (ease-in), until the auto-stop ends the shot at the Brew Ratio. |
| `lever_9_6_bar` — Lever 9→6 bar | The same pre-infusion. Then 9 bar for 8 s. Then a linear decline over 15 s to 6 bar, until the auto-stop ends the shot. |

## Limits

- The pressure control and the caps are tested with simulations and with fake sensors only.
- In `observe` mode, the card shows the pressure line and the peak pressure of the normal pump run. The pump does not react to the pressure control. You can check the sensor and the recording before you run a pressure profile on the pump.
- The sensor measures the pressure in the brew line. The integration cannot know the pressure in the puck.
- There is no temperature control per phase.
