# Pressure sensor

**Status: not tuned.** All built-in values are start values. Other machines can need other values.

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

The maximum machine pressure does **not** limit the pump. It sets the top of the pressure axis on the brew card. It is also the reference for the height of a pressure phase in the profile preview. The pressure control uses it after a step up (see *Pressure phase*): it expects the pressure to come near this value and not to rise on a straight line. Set it to the real maximum of your machine. A pump device with the number `Max pressure` gets this value at the start of a brew and when you change the option (see Device mode).

The integration converts the unit of the sensor to bar. If the sensor has no unit or Home Assistant cannot convert it, the pressure features stay off. A repair issue names the sensor and the unit. A value of `unavailable` or `unknown` is no value.

## Report rate of the sensor

For a good control, the sensor must report a value every 0.1 s to 0.2 s. A sensor that reports only when the value changes also works for the curve on the card.

- If the sensor shows no value (`unavailable`, `unknown`) for 2 s in a brew, the integration treats it as failed for the rest of the brew.
- If the sensor shows a value but sends no new one, the curve on the card continues with the last value.
- A pump profile that uses the pressure needs a new value at least every 2 s. If no new value comes for 2 s, the control treats the sensor as failed for the rest of the brew (see [If the sensor fails during a brew](#if-the-sensor-fails-during-a-brew)).
- With one value each second, a low pressure target does not settle, and a pressure exit can fire on one old value.
- A value that is the same as the last value counts as a new report.

For an ESPHome sensor:

- Set `update_interval` to 100 ms to 200 ms. The default of 60 s is too slow.
- Do not use a filter that holds back reports (`delta` or `throttle`). A `delta` filter sends no value while the pressure stays in the band, and a pump profile then treats the sensor as failed.
- If you must filter, add `heartbeat: 200ms` as the last filter.

## What the integration records

The integration records the pressure from the moment the pump relay turns on to the end of the brew. Without a machine switch, it records from the brew start.

- It stores the mean of each 0.1 s as one point `[time, bar]`. A brew keeps at most 1500 points.
- Each brew gets `peak_pressure` and `mean_pressure` in its [metrics](brews.md#brew-metrics).
- The [brew card](card.md#pressure) shows the pressure line, the tile **Pressure**, the peak pressure and the pressure at your pointer.

Brews that you recorded without a sensor have no pressure data.

## Pressure phases, caps and exits

In the [profile editor](card.md#profile-editor-card), these items appear only with a sensor.

- **Pressure phase.** *Pressure* is a pump kind next to Power, Flow and Pause. The integration steers the pump power to a pressure target of 0.1–16 bar in steps of 0.1 bar. An optional **Max. flow** (above 0 and up to 10 g/s) limits the scale flow from the first drop. The value `0`, or no value, means no flow limit. A transition into a pressure phase moves the target with the curve of the transition. The pump starts at 100 %. The integration takes over when the pressure nears the target. If a pressure phase starts after another phase of the same brew, or its target steps up at once (no transition), while the pressure is already 1 bar or more (for example 3 bar in the preinfusion and then 9 bar), the pump runs at 100 % until the pressure is within 30 % of the new target. After this step the loop expects the pressure to come near the *Maximum machine pressure*. It does not cut the power for a pressure that the machine cannot make. This lasts until the pressure first reaches the target. The first phase of a brew and a step down never do this, and a linear or eased transition is not a step. It learns the power that holds the target on your machine from earlier brews. A fast rise can take the pressure over the target for a short time. A low target that starts from rest can be passed clearly. The *Max. flow* of a pressure phase also lets the pump model learn at pressures below 4 bar (see [Pump control](pump-control.md)).
- **Pressure cap.** A power phase and a flow phase can have a cap in bar (**Max. pressure**, 0.1–16 bar). If the pressure reaches the cap, the integration reduces the power until the pressure is below the cap. The value `0` means no cap. The phase starts at its own power and follows it, also a rising transition. The integration limits the power only when the pressure nears the cap. A rising power goes on to the pump while the pressure is well below the cap. After a drop in pressure (for example when the puck channels), the power comes back over about 2 seconds. Near the cap, the control holds the pressure there. The pressure can pass the cap for a short time. In a simulation of recorded shots, a 3 bar cap is passed by 0.4 bar on average with 8 or more sensor values per second, and by 0.7 bar with 5 values per second. Single shots pass it by up to 1.5 bar (up to 2.3 bar with 5 values per second or fewer). With 1 value per second, the pressure can stay up to 1 bar under the cap.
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

With device mode, the pressure loop runs on the pump device. The device is an ESP32 with the ESPHome component `psm_pump` of this repository. Home Assistant only tells the device what to hold. How to build the device: [`esphome/README.md`](../esphome/README.md).

**Requirements.** The integration finds the device by itself. It looks at the device of the **pump power entity** of the station. The device must have these five ESPHome entities (not disabled):

| Name | Type |
|---|---|
| `Pump mode` | select (`power`, `pressure`, `cap`, and with new firmware `flow`) |
| `Target pressure` | number, bar |
| `Pressure cap` | number, bar |
| `Pressure` | sensor, bar |
| `Controller power` | sensor, % |

The component creates the entities with these names. You can rename them in Home Assistant. It also creates two optional entities. Coffee Assistant works without them.

| Name | Type | Use |
|---|---|---|
| `Pressure step` | button | The integration presses it when a pressure phase starts after another phase of the same brew, or when a target steps up. With 1 bar or more present, the pump then runs at full power until the pressure is within 30 % of the target. |
| `Max pressure` | number, bar (1–16, step 0.5) | The integration writes the option *Maximum machine pressure* to it before the first target of a brew and when you change the option. The value replaces `max_pressure` of the `controller:` block, also for the start power of the pressure control on the device. The device keeps the value after a restart. |

A third group is the pump mode `flow`. In this mode the device turns the target flow into a pump power in every control step, with the pressure it measures (feed-forward on the device). With a pressure cap in the flow phase, the pump runs at the lower of the model power and the cap loop. Newer firmware also has the numbers `Flow drive` and `Flow drive water` (the device runs the drive of a flow phase itself) and `Cap free` (the cap of a power or flow phase follows a rising power). They are optional. With firmware that has mode `flow` but not both drive numbers, flow phases have no drive. Without `Cap free`, the cap holds a rising power back earlier, as before. A target flow of 0 gives the pump minimum, rounded up to a whole percent. The mode needs the number `Target flow` (g/s) and eight numbers for the pump model (`Flow model a`, `Flow model b`, `Flow model gamma`, `Flow model minimum`, `Flow pump minimum`, `Flow level very low`, `Flow level low`, `Flow level high`). The integration finds them all or not at all. If a device has `Target flow` but not all eight, Home Assistant treats it as a device without mode `flow` and computes the feed-forward itself (no error). It writes the model before the first flow target of a brew, the three levels (the pump factors times the trim) at most once a second and only when one changed, and the target flow when it changes. During the transition into a flow phase the pump runs in mode `power` with the power ramp of Home Assistant, or in mode `cap` when the phase has a pressure cap. The device takes over with the end of the transition. If the device refuses mode `flow`, Home Assistant computes the feed-forward for the rest of the phase.

| Setup | What runs a flow phase |
|---|---|
| Scale only, no pressure sensor | The scale controller, as before. |
| Pump control, no pressure sensor | The scale controller, as before. |
| Pressure sensor, Home Assistant control | Home Assistant computes the feed-forward with the sensor pressure. |
| Device mode, firmware without `flow` | Home Assistant computes the feed-forward and sets the pump power. The device stays in `power` (or `cap`). |
| Device mode, firmware with `flow` | The device computes the feed-forward. Home Assistant sends the model and the target flow. No drive without the drive numbers. |
| Device mode, firmware with the drive numbers | As above, and the device runs the drive. |

If the firmware has no such entity, the pump works as before and the integration shows no error. The component needs ESPHome 2026.2.0 or newer. Device mode also needs a pressure sensor in the options that works and the pump mode `throttle`. If a requirement is missing, Home Assistant controls the pressure itself. The select *Brew profile* has the attribute `pressure_device` with the five entity IDs while the integration finds the device. The integration decides once at the start of each shot.

The `Controller power` sensor is also recorded for the brew graph when the other four entities are missing or when device mode is off. Its entity must be on the device of the pump power entity. The graph then shows the power that the device runs at, not the power that Home Assistant sets. In cap mode the device runs below the maximum that Home Assistant sets. Without this sensor, the graph shows the power that Home Assistant sets.

**Switch it off.** Go to **Configure → Pressure sensor** and turn off **Pressure control on the pump device**. The default is on.

**Failsafe on the device.**

- No plausible pressure reading: in mode `pressure`, `cap` or `flow`, the pump runs at 100 %.
- No connection to Home Assistant: in mode `power`, the pump goes to 100 % at once. In mode `pressure` or `cap`, the device holds the last target or cap. In mode `flow`, it holds the last target flow and the model.
- No zero crossing of the mains for 30 ms: the output is on (100 %) in every mode.

**In Home Assistant, during a brew:**

- If the device is not reachable, the integration writes one warning. It sends the next value with the next step of the phase.
- The integration does not switch to its own pressure loop during a shot.
- If the device refuses the mode `pressure`, `cap` or `flow`, the integration writes one warning for the shot.
- At the end of the shot, the integration sets the device back to `power` with no cap. If the call fails, it tries again.

The device starts in the same way as Home Assistant. It runs at full power (for a cap, at the power of the phase) until the pressure nears the target or the cap. A step up of the target with 1 bar or more present works in the same way as in Home Assistant (never the first phase of a brew).

## If the sensor fails during a brew

The sensor counts as failed in two cases. It stays failed for the rest of this brew.

- **Curve and record:** The sensor shows no value (`unavailable`, `unknown`) for 2 s. A sensor that shows a value but sends no new one is not failed. The curve continues with the last value.
- **Pump profile:** No new value comes for 2 s. The control cannot use an old value.

If the curve and record fail:

- The line on the card ends at the last good value. The note under the time says *pressure sensor lost at x s*.
- The brew record has the field `pressure_lost` with the time of the last good value.

If the pump profile fails:

- A pressure phase keeps the last power. In device mode, the device keeps its last target.
- A cap does not act. Pressure exits do not fire. Duration, weight and ratio exits work as before.

## Flow phases with a sensor

With a working sensor and the setting *Flow at 100 %*, a flow phase uses a pump model. The model turns the target flow and the pressure that you measure into pump power at once. It does not wait for the scale. See [Pump control](pump-control.md#flow-phases-with-a-pressure-sensor-flow-feed-forward). In device mode, a pump device with older firmware (no flow mode) gets the power from Home Assistant, as in Home Assistant mode.

## Without a sensor

- A profile with a pressure phase or a pressure exit cannot start. The select lists it as unavailable (`unavailable_profiles`: `needs_pressure_sensor`), and the profile dialog shows it greyed out with *Needs a pressure sensor*. If a shot starts with such a profile, the pump stays at 100 %, and `last_outcome` is `pressure_unavailable`.
- A profile with only caps runs without the caps.
- A flow phase uses the scale controller, as in version 1.4.3.
- The import, the services and the editor refuse a pressure phase and a pressure exit with the message *needs a pressure sensor*.
- The two built-in profiles with pressure are not in the list.
- The card shows nothing about pressure.

## Built-in profiles with pressure

These two profiles are in the list only if the sensor works. The values are start values.

| Profile | Phases |
|---|---|
| `classic_9_bar` — Classic 9 bar | Pre-infusion at 3 bar until 1 g in the cup or 12 s. Then 9 bar with a transition of 2 s (ease-in), until the auto-stop ends the shot at the Brew Ratio. |
| `lever_9_6_bar` — Lever 9→6 bar | The same pre-infusion. Then 9 bar for 8 s. Then a linear decline over 15 s to 6 bar, until the auto-stop ends the shot. |

## Limits

- In `observe` mode, the card shows the pressure line and the peak pressure of the normal pump run. The pump does not react to the pressure control. You can check the sensor and the recording before you run a pressure profile on the pump.
- The sensor measures the pressure in the brew line. The integration cannot know the pressure in the puck.
- There is no temperature control per phase.
