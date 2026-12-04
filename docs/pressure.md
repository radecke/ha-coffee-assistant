# Pressure sensor

**Status: pre-release (1.2.0a1), not tuned.** The pressure features are tested with simulations and in software only. Nobody ran them on a machine yet. All built-in values are only start values.

A pressure sensor on the brew line adds three functions:

- The brew card shows the pressure of every brew.
- A pump profile can steer by pressure: a pressure target for a phase.
- A pump profile can limit the pressure of a phase (a cap) and end a phase at a pressure value (an exit).

The sensor is optional. Without it, the integration works as in 1.1.3.

## Contents

- [Set up the sensor](#set-up-the-sensor)
- [Report rate of the sensor](#report-rate-of-the-sensor)
- [What the integration records](#what-the-integration-records)
- [Pressure on the brew card](#pressure-on-the-brew-card)
- [Pressure phases](#pressure-phases)
- [Pressure caps](#pressure-caps)
- [Pressure exits](#pressure-exits)
- [Profile format](#profile-format)
- [If the sensor fails during a brew](#if-the-sensor-fails-during-a-brew)
- [Without a sensor](#without-a-sensor)
- [Built-in profiles with pressure](#built-in-profiles-with-pressure)
- [Limits](#limits)

## Set up the sensor

Go to **Settings → Devices & services → Coffee Assistant → Configure → Pressure sensor**. The changes apply at once. You do not need to reload the integration.

| Option | Meaning |
|---|---|
| **Pressure sensor** | A sensor with the device class `pressure`. Leave it empty to switch all pressure features off. |
| **Maximum machine pressure** | The setting of the overpressure valve of the machine, in bar. Range 1–16 bar, step 0.5, default 9. |

The maximum machine pressure does **not** limit the pump. It sets two things:

- the top of the pressure axis on the brew card (the axis shows 0 to this value, and 10 % more room above it),
- the reference for the height of a pressure phase in the profile preview.

**Unit.** The integration reads the unit of the sensor (`unit_of_measurement`) and converts the values to bar with the unit conversion of Home Assistant. If the unit is missing or Home Assistant cannot convert it to bar, the pressure features stay off and a repair issue names the sensor and the unit. The repair closes when you choose a sensor with a usable unit.

A value of `unavailable` or `unknown` is no value. The integration records no point for it and no zero.

## Report rate of the sensor

The sensor must report a value often. The integration needs a new value at least every 2 s. For a good control, it needs one every 0.1 s to 0.2 s.

- **Too slow: the sensor counts as failed.** If the sensor reports no value for 2 s in a brew, the integration treats it as failed for the rest of the brew. A pressure phase then freezes. See [If the sensor fails during a brew](#if-the-sensor-fails-during-a-brew).
- **Slow, but not failed: the control gets worse.** With one value each second, a low pressure target does not settle, and the pressure swings around it by about 1 bar. A pressure exit can fire on one old value, because the integration cannot see a change between two reports.
- **A repeated value counts.** A value that is the same as the last value still counts as a new report. A sensor that sends its value each 0.1 s is good, also if the value does not change.

For an ESPHome sensor:

- Set `update_interval` to 100 ms to 200 ms.
- Do not use a filter that holds back reports: `delta` or `throttle`. A `delta` filter sends no value while the pressure stays in the band, and the sensor then looks failed.
- If you must filter, add `heartbeat: 200ms` as the last filter. It sends the last value again at that interval.
- The default `update_interval` of an ESPHome sensor is 60 s. That is too slow.

## What the integration records

The integration records the pressure from the moment the pump relay turns on (or from the brew start, if the station has no machine switch) to the end of the brew, including the capture tail.

- It stores the mean of each 0.1 s as one point `[time, bar]`. The time is in seconds from the brew start. It is negative before the scale timer starts.
- A brew keeps at most 1500 points. If it has more, the integration thins out the older half.
- A relay run without a brew (for example a flush) is not stored.
- Each brew gets two more figures in its metrics: `peak_pressure` (highest value, 1 decimal) and `mean_pressure` (mean over the main phase, 2 decimals). The main phase is the same phase that the mean flow uses.

Without a sensor, and for brews that you recorded before you set up the sensor, a brew has none of these fields. Its record is the same as in 1.1.3. See [Stored brew](brews.md#stored-brew).

## Pressure on the brew card

With pressure data, the [brew card](card.md#pressure) shows:

- a **raspberry pressure line** in the main chart, with its own scale at the right edge in bar,
- the tile **Pressure** next to Dose, Yield, Ratio and Time,
- the peak pressure in the detail line of a stored brew,
- the pressure at the position of your pointer,
- the key *Pressure (bar)* in the legend.

The pressure scale is fixed. It never scales by itself. It shows 0 to the maximum machine pressure, with 10 % of room above. The card cuts a line that goes higher. Thus you can compare brews with each other. The flow and weight scales still scale by themselves.

Without pressure data (no sensor, or an older brew), the card looks as in 1.1.3: no line, no scale, no tile.

## Pressure phases

A pressure phase holds a pressure target in bar. The integration controls the pump power in a closed loop on the pressure sensor. The control variable is the pump power, with the same pump minimum and mapping as the other phases.

- **Pressure** is a pump kind next to Power, Flow and Pause. It is in the [profile editor](card.md#profile-editor-card) only with a sensor.
- **Range:** 0.1–16 bar, in steps of 0.1 bar.
- **Transition.** A transition into a pressure phase moves the target from the target before to the target of the phase, with the curve of the transition. A pressure phase after a pressure phase continues from the last target.
- **Start.** After another kind of phase, the target starts at the measured pressure. The integration chooses the start power from the power before, or from a share of the target if no pressure shows.
- **Max. flow** (optional). A flow limit in g/s that works on the **scale flow**, from the first drop. If the scale flow is higher than the limit, the control reduces the power, slowly, as the flow phase does. The value is greater than 0 and at most 10 g/s. The value `0`, or no value, means no flow limit.
- **Recipe.** The pressure target can be adjustable in a [recipe](../README.md#recipes-with-your-own-profiles). The flow limit and the caps cannot.
- **Deadline for "no coffee".** A pressure phase counts as a power phase for the [first drop deadline](pump-control.md#first-drop-deadline).

The control is not tuned for a real machine. The simulation in `tests/sim/` shows no sustained oscillation up to 0.3 s of dead time. The overshoot is 0.5 bar or less at 9 bar. A dry puck at a low target can still run above the target. While no pressure builds, the control raises the power only to twice its start value, and then slowly. In the simulation, a 3 bar target on a dry puck that holds back after 5 mL reaches at most 4 bar. After 15 mL or more, the puck fills slowly, and a 12 s preinfusion can end before the target is reached.

## Pressure caps

A **power** phase and a **flow** phase can have a pressure cap in bar (**Max. pressure** in the editor). It limits the pressure of the phase.

- If the pressure reaches the cap, the integration reduces the power until the pressure is below the cap. Then the value of the phase applies again (the power, or the flow control).
- There is no global cap. The *Maximum machine pressure* option is not a cap.
- Range: 0.1–16 bar. The value `0` means no cap (as in GaggiMate). A profile with `0` runs as without a cap.
- A cap is not adjustable in a recipe.
- **Soft start.** A cap starts softly while no pressure has built up yet (the pressure is below 25 % of the cap or below 0.5 bar, whichever is higher). The phase does not start at the wanted power. It starts at the power that a pressure phase with the cap as target starts with: 20 % of the cap divided by the *Maximum machine pressure*, in percent of the maximum power. For a 9 bar cap on a 9 bar machine, this is 20 %. The power then climbs, and the cap limits it as soon as the pressure reaches the cap.
- **Why.** Full power into a dry or stiff puck can raise the pressure faster than the control can react, and the pressure then goes above the cap. You see a power or flow phase with a cap build up more slowly at the start. If the puck takes a long time to fill, the phase reaches its wanted power later.

## Pressure exits

A phase can end at a pressure value. Add the exit **Pressure** next to Weight, Flow and Ratio, with `≥` or `≤` and a value in bar.

- The exit is true when the pressure meets the value for **0.3 s** without interruption. A flow exit needs 1 s, because the scale is late. The pressure sensor has no such delay.
- An exit ends only the **phase**, never the brew (as a flow exit).
- A pressure exit is adjustable in a recipe, as the other exits.

## Profile format

The format is the [profile format](pump-control.md#profile-format) of the pump profiles. These forms are new.

| Use | `pump` |
|---|---|
| Pressure target | `{"target": "pressure", "pressure": 9}` |
| Pressure target with a flow limit | `{"target": "pressure", "pressure": 9, "flow": 4}` |
| Flow phase with a pressure cap | `{"target": "flow", "flow": 2, "pressure": 9}` |
| Power phase with a pressure cap | `{"target": "power", "power": 70, "pressure": 9}` |

The last form is an extension of this integration. GaggiMate has no cap for a power phase. A power phase without a cap stays a plain number.

A pressure exit is `{"type": "pressure", "operator": "gte", "value": 2.8}` in `targets`.

The recipe field for a pressure target is `pressure` in `x_params`. An exit uses `targets[N].value` as before.

The import and the export accept these forms with a sensor. The transitions over `pumped` and `volumetric` stay unsupported.

## If the sensor fails during a brew

The sensor counts as failed in a brew when it reports no new value for 2 s (see [Report rate of the sensor](#report-rate-of-the-sensor)). Then it stays failed for the rest of this brew, also if the values come back.

- The line on the card ends at the last good value. The note under the time says *pressure sensor lost at x s*.
- A pressure phase keeps the last power that it set.
- A cap does not act any more. The power or the flow control of the phase applies.
- Pressure exits do not fire. Duration, weight and ratio exits work as before. This is the same as a weight exit without a scale.
- The brew record has the field `pressure_lost` with the time of the last good value. The pump record shows the shot time of the failure.

## Without a sensor

If the options have no usable pressure sensor:

- A profile with a pressure phase or a pressure exit cannot start and cannot be chosen. The profile stays in the options of the *Brew profile* select. The attribute `unavailable_profiles` of the select gives the reason: `needs_pressure_sensor`. The profile editor shows the profile greyed out with *needs pressure sensor*. If a shot starts with such a profile, the integration does not run it. The pump stays at 100 %, and the select attribute `last_outcome` is `pressure_unavailable`.
- A profile with only caps runs, without the caps.
- The import, the services and the editor refuse a pressure phase and a pressure exit with the message *needs a pressure sensor*.
- The two [built-in profiles](#built-in-profiles-with-pressure) with pressure are not in the list.
- The card shows nothing about pressure.

## Built-in profiles with pressure

These two profiles are in the list only with a working sensor. The values are start values. They change after the first test on a machine.

| Profile | Phases |
|---|---|
| `classic_9_bar` — Classic 9 bar (German: *Klassisch 9 bar*) | Pre-infusion at a pressure target of 3 bar until 1 g in the cup or 12 s. Then 9 bar, with a transition of 2 s (ease-in), until the auto-stop ends the shot at the Brew Ratio. |
| `lever_9_6_bar` — Lever 9→6 bar (German: *Hebel 9→6 bar*) | The same pre-infusion. Then 9 bar for 8 s. Then a linear decline over 15 s to 6 bar, until the auto-stop ends the shot. |

The built-in profile *Lever approximation* (pump power) does not change.

## Limits

- The pressure control and the caps are tested with a simulation and with fake sensors only.
- In `observe` mode, you can check the sensor and the recording before you run a pressure profile on the pump. The card shows the pressure line and the peak pressure of the normal pump run. See [Pump control](pump-control.md#modes). The integration calculates the pressure control, but the pump does not react. The recorded power then rises to 100 % and is not a result.
- The sensor measures the pressure in the brew line. The integration cannot know the pressure in the puck.
- There is no flow value from the pump strokes and the pressure. The scale gives the flow.
- There is no control on the ESP32 and no temperature control per phase.
