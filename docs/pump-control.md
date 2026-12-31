# Pump control: pump profiles and the pump throttle

This page describes the pump features of [Coffee Assistant](../README.md#pump-profiles-and-pump-throttle): what you need, the modes, the pump profiles and the pump throttle. All built-in values are start values. Other machines can need other values. Try each function in `observe` first.

## Contents

- [What you need](#what-you-need)
- [Modes](#modes)
- [Safety and pump restore](#safety-and-pump-restore)
- [Prepare brew gate](#prepare-brew-gate)
- [Pump profiles](#pump-profiles)
  - [Built-in profiles](#built-in-profiles)
  - [Profile format](#profile-format)
  - [Last phase: the shot's target](#last-phase-the-shots-target)
  - [Pump minimum and scaled powers](#pump-minimum-and-scaled-powers)
  - [Pauses (blooms)](#pauses-blooms)
  - [Flow phases](#flow-phases)
- [Pump throttle (profile Target time)](#pump-throttle-profile-target-time)
  - [How to measure the flow at 100 %](#how-to-measure-the-flow-at-100-)
  - [How to measure the flow at 50 %](#how-to-measure-the-flow-at-50-)
  - [How to measure the flow at pump minimum](#how-to-measure-the-flow-at-pump-minimum)
- [Entities](#entities)
- [Limits](#limits)

## What you need

- The **machine switch** of the [auto-stop](auto-stop.md) must be a relay that starts and stops the pump (switch type *Relay*). A *socket* can only stop. With a socket, or without a machine switch, the pump entities do not exist, and pump profiles and the pump throttle do not run.
- If you start a brew from Home Assistant, the [Brew switch](brews.md#brew-switch) of the station turns on the relay. Shot time 0 is the `off → on` of the relay. A brew that you start with the button of the machine has no relay start. The integration records it, but does not throttle or profile it.
- For `throttle` mode: a **number entity that sets the pump power**. Select it in the options as *Pump power* (Configure → Brew detection and machine switch). An example is an ESPHome dimmer with phase-angle or pulse-skip control in the pump circuit. Powers are in % of its maximum. Without this entity, the throttle and the profiles can only observe.
- A target for the shot: the target ratio × the dose, or a *weight ≥* exit in the last phase of the profile. See [Targets](auto-stop.md#targets).
- The setup can ask for four measured values in the step *Pump values*: *Pump minimum*, *Flow at 100 %*, *Flow at 50 %* and *Flow at pump minimum*. Every field is optional. After the setup, only the entities hold the values.

## Modes

The select **Pump throttle** sets the mode for each pump profile, including the throttle of *Target time*.

| Mode | Shown as | Effect |
|---|---|---|
| `off` | Off | No profile runs. The integration does not change the pump. It still stores the relay timing. |
| `observe` (default) | Observe (dry run) | The integration calculates the values and stores them with the brew. It never writes to the pump. The shot runs at full power. The card draws the power trace of the profile dashed. |
| `throttle` | Control pump | The integration sets the pump power. |

In each mode, also in `off`, a *weight ≥* or *ratio ≥* exit in the last phase of the active profile is the auto-stop target.

## Safety and pump restore

CAUTION: Use only a pump that returns to full power **by itself** when Home Assistant or the connection is not available. In `throttle` mode, the integration sets the pump to its maximum at each shot start and end. It also remembers a pump that it left at low power. But it cannot guarantee full power.

- **Each shot starts at full power.** In `throttle` mode, the integration sets the pump to its maximum when the relay turns on. It does the same at the end of each shot and when the integration loads or unloads.
- **After an auto-stop cut,** the restore waits until the machine switch reports `off`. If the auto-stop cannot make the cut (see [Failed cuts](auto-stop.md#failed-cuts)), the pump returns to full power, although the machine can still run.
- **Pump left low.** The integration remembers a pump that it set below its maximum, also through restarts. If a restore does not work, it tries again when the entity comes back, and at each start.
- If the relay becomes unavailable or unknown during the shot, the shot ends and the integration sets the pump back.

## Prepare brew gate

A pump profile runs only if the **Prepare brew** switch (`switch.<station>_prepare_brew`) is **on when the pump relay turns on**. If not, the shot runs at full power. The **Brew** switch turns *Prepare brew* on when it starts a shot, so a shot from that switch runs the profile. A flush, rinse or cleaning program runs at full power if *Prepare brew* is off during it. An example is a flush that you start with the machine button or the machine switch. Do not use the **Brew** switch to flush: it always starts a prepared brew.

- Turn on the switch before the shot, manually or from an automation.
- The switch turns off when the brew ends, or after 10 minutes without a brew start.
- A skipped profile shows on the card. The attribute `last_outcome` of the select is `not_prepared`.
- The *Target time* profile does not use *Prepare brew*.

## Pump profiles

A pump profile shapes a shot through the *Pump power* entity. It runs from the `off → on` of the pump relay until the shot ends. The select **Brew profile** selects the active profile. The choice applies from the next relay start, and the integration keeps it through restarts. A choice during a brew applies from the next brew. You cannot delete a profile that a [recipe](../README.md#recipes) uses.

- A profile defines phases and their exits. A pause (pump off) ends only by time. The auto-stop still ends the shot at its target.
- You [stop an own profile without a target manually](auto-stop.md#targets).

Make your own profiles in the [profile editor](card.md#profile-editor-card). Import, export and delete profiles with the [profile services](services.md#pump-profile-services).

### Built-in profiles

The profiles are read-only. Their values are start values from published profiles of Decent and Scott Rao. They are **not measurements**. Their powers are **profile %**. Adjust them after you measure the pump minimum. The last phases run 120 s, and the auto-stop ends the shot. Home Assistant shows the names in its language.

| Profile | Phases (start values) |
|---|---|
| `standard` — Standard | The *Standard pump power* for the whole shot (default 100 %: as without profiles). |
| `soft_preinfusion` — Soft preinfusion | Preinfusion at 40 % until 2 g in the cup or 15 s. Then a linear ramp of 4 s to 100 %. |
| `blooming` — Blooming | Fill at 100 % until the first drops (1.5 g) or 12 s. Then a pause of 30 s (pump off). Then a linear ramp of 5 s into a flow target of 2.2 g/s. |
| `allonge` — Allongé | 100 % until the first drops (1.5 g) or 12 s. Then a flow target of 4.5 g/s (the *Allongé flow target*). It is for a coarse grind and approximately 1:5. A vibration pump can possibly not reach 4.5 g/s. Then the shot is a Standard shot. |
| `lever` — Lever approximation | 100 % until 4 g in the cup (at most 20 s). Then 100 % for 8 s. Then a linear decrease to 60 % in 20 s, and then 60 % until the end. It has no low-pressure preinfusion, because that needs pressure control. |
| `target_time` — Target time | 100 % plus the [pump throttle](#pump-throttle-profile-target-time). |

With a [pressure sensor](pressure.md#built-in-profiles-with-pressure), two more profiles are in the list: `classic_9_bar` and `lever_9_6_bar`. The ids and names of the built-in profiles are reserved. `select.select_option` and state comparisons on the *Brew profile* select use the id. Imported profiles keep their label.

### Profile format

The format is a subset of the [GaggiMate profile JSON](https://docs.gaggimate.eu/docs/profiles/). The profile editor writes it for you. Minimal example:

```json
{"label": "My profile", "type": "pro", "x_format": 2, "phases": [{"name": "Brew", "duration": 60, "pump": 100}]}
```

- **Profile:** `label` (mandatory, unique, at most 60 characters, not `none`, `unknown` or `unavailable`), `type` (`standard` or `pro`), `description`, `phases` (1–20). `temperature` is accepted but ignored.
- **Phase:** `name`, `duration` (the time exit in s, above 0 and at most 600), `pump`, `transition`, `targets`. A phase needs at least one exit: a `duration` or a target. A phase without a `duration` ends at its other exits, and at 600 s at the latest. A pause (`{"target": "pause"}`) needs a `duration` and has no other exit: it ends only by time. `valve` must be 1 or absent.
- **`pump`:**
  - A number is a power in **profile %** (0–100).
  - `{"target": "flow", "flow": 2.2}` is a flow target in g/s (at most 10) on the **scale flow**.
  - `{"target": "pause"}` is a [pause](#pauses-blooms).
  - With a pressure sensor: see [Profile format](pressure.md#profile-format).
- **`x_format`:** `2` is the current format. In it, `0` means 0 % (the pump minimum), and a pause is `{"target": "pause"}`. A definition without the marker is in the GaggiMate style. The integration reads its numeric `0` as a pause and converts it.
- **`transition`:** `{"type": "instant" | "linear" | "ease-in" | "ease-out" | "ease-in-out", "duration": s}`. It runs from the power at the phase start to the power of the phase.
- **`targets`:** up to 8 exits `{"type", "operator": "gte" | "lte" (default gte), "value"}`:
  - `volumetric`: cup weight in g (1 to 500), net since the tare.
  - `flow`: scale flow in g/s. It counts only after the first drops.
  - `ratio`: × the dose of the brew (at most 20). Without a dose, the integration ignores it.
  - The editor saves *Weight*, *Ratio* and *Time* once and *Flow* two times (one `gte`, one `lte`) in each phase.
- **Phase end:** a phase ends when its time exit is over **or** when the first of its targets is true. Without scale data (no brew detected, cup not tared), only time exits end phases. After the last phase, the shot ends (see [Targets](auto-stop.md#targets)).
- **`x_params`** (own profiles): the values that a [recipe](../README.md#recipes-with-your-own-profiles) can store, as a list of `{"key", "phase", "field"}`. The editor writes it.
- **Top-level `targets`:** a `ratio` `gte` entry becomes a *ratio ≥* exit of the last phase (adjustable in recipe). A value outside 0.5–5 is an error.
- **Unknown fields:** the integration keeps them and ignores them. Own extensions start with `x_`.

### Last phase: the shot's target

A `volumetric` or `ratio` exit with `gte` in the **last** phase ends the shot, not the phase. With a machine switch, it is the [target of the auto-stop](auto-stop.md#targets) instead of the Brew Ratio. Up to the stop, the pump keeps the power or flow of the last phase. `lte` exits and `flow` exits in the last phase end only the phase.

**Duplicate** in the profile editor (and the export of a built-in profile) gives the copy a *ratio ≥* exit. Its value is the ratio at which the built-in profile would stop if you chose it now. If that ratio is 0, the copy has no exit.

### Pump minimum and scaled powers

Below a certain power, a pump runs but supplies no water. That point is the **pump minimum** (number *Pump minimum*, % of the maximum of the pump entity, 0–90). The integration scales each profile power (0–100 %) to the range from the pump minimum to 100 %. With a pump minimum of 40 %, 0 % gives 40 % and 50 % gives 70 %. A value of 0 % always gives the pump minimum, never off. Only a [pause](#pauses-blooms) turns off the pump. This applies to phase powers, the *Standard pump power*, the built-in profiles and transitions.

**Not measured (F = 0, the default).** Profiles apply their values 1:1. *Target time* in mode `throttle` only observes, and a repair issue tells you this. Its brews record `reason: no_pump_minimum`.

**How to measure the pump minimum.** Put a cup on the scale below the group. The cup must hold the water of 1 minute.

1. Remove the portafilter.
2. Set the pump throttle mode to `off`.
3. Turn off the auto-stop target. If not, a target cuts the relay when the cup fills.
4. Set the *Pump power* entity to a low value **before** you turn on the pump.
5. Turn on the pump.
6. Increase the power in small steps (5 %, then 1 %). Wait a few seconds at each step.
7. Find the lowest power at which water comes out of the group without interruption.
8. Enter a value **a few % above** this threshold in *Pump minimum*.
9. Set the pump back to 100 % and set the auto-stop target back.

### Pauses (blooms)

`{"target": "pause"}` turns off the pump for the phase. A pause ends only by time. The integration does not change the valve. On a machine whose three-way valve stays closed while the pump is off, the pressure stays in the puck.

- A pump entity with `min` above 0 cannot be off. A pause then runs at that minimum, and a **repair issue** shows.
- **Turn off the automatic timer stop of the scale** for profiles with a pause. With DiFluid Microbalance, this is the switch *Auto timer stop*. The scale can stop its timer when the flow stops, and this ends the brew during the pause. If the function is on, a **repair issue** shows.

Both issues close when the cause no longer exists.

### Flow phases

A flow phase holds a flow target on the scale flow.

- The start power comes from the pump model. It uses the flow that the scale measures, if that flow is reliable.
- If not, it uses the last steady pair of power and flow of the chosen recipe. A brew gives the recipe a pair only when you keep the brew: a discarded run, a run that is not stored and a pair at 100 % give none. If you delete the brew that gave the pair, the pair of the newest remaining brew of the recipe that has one applies.
- If there is no pair, a flow phase after a pause (or while the flow still rises) uses *Flow at 100 %*.
- Without this setting, a flow phase starts at 100 % after a pause. Else it starts at the power before.
- A slow controller then corrects the power and learns the delay of your pump.

Without a measured pump minimum, a flow phase can decrease the pump to a power at which it supplies no water. A measured pump minimum prevents this.

#### Flow phases with a pressure sensor (flow feed-forward)

With a working [pressure sensor](pressure.md) and the setting *Flow at 100 %*, a flow phase does not wait for the scale.

- A pump model turns the target flow into pump power at once. It uses the pressure that the sensor shows now. The pump gives less flow against more pressure, and the model knows this.
- The power follows each new pressure value. A new target or a disturbance changes the power at once. There is no step limit and no wait.
- A pressure cap in the phase still works. The lower power of the model and the cap applies.
- **Drive.** A flow phase without a transition starts with the pump at 100 %, so that the cup reaches the target faster. The pump goes back to the model power when the line holds what the target needs (see below). Use a transition for a softer start: a phase with a transition has no drive and follows the transition.
- The flow limit (*Max. flow*) of a pressure phase uses the same model.
- The scale corrects the model slowly during the shot. It corrects only in steady windows: steady pressure, steady power, after the first drops, and a flow of at least 0.5 g/s. A jump of the weight stops it. The correction also needs a scale that reports its weight often enough, more than approximately 2.5 values per second. With a slower scale it does not run, and the level of your pump curve is not learned.
- The correction takes into account that water can still be on its way. While the pressure rises or the cup flow still rises, the line and the puck fill, and the scale shows less than the pump gives. That part of a low reading counts less. It works the same way in the other direction when the pressure or the cup flow falls. A high reading corrects a little faster than a low one.
- If the sensor fails during a phase, the pump keeps its last power. Then the scale controller continues from this power without a jump. The brew record shows the path of each flow phase in `flow_model` (`ff_ha`, `ff_device` or `scale`).
- Without a sensor, or without *Flow at 100 %*, nothing changes. The scale controller works as before.

**The drive.** Each flow phase without a transition has a drive, also the first phase and the built-in profiles. It needs a working pressure sensor and *Flow at 100 %*.

There is no drive in these cases:

- The flow is already near the target, or the pump already runs at 100 %.
- The flow phase before had the same or a higher target.
- The pump just ran at full power for a few seconds.
- The phase is a pressure phase with *Max. flow*.

The drive ends after 2 seconds at the latest. It also ends near the pressure cap of the phase, and when the sensor stops. The pump then holds the model power.

**How strong the drive is.** The drive starts cautiously. To let the integration learn the strength, turn on the switch *Pump throttle learning*. The switch is off by default.

- Each stored brew can teach the strength. Brews that you discard teach nothing.
- Let a brew run for at least 6 seconds after the drive. A shorter brew teaches nothing.
- A scale that sends only approximately one value per second teaches nothing.
- If you delete a brew, the integration removes its part.
- If you turn the switch off, the learned strength stays in use.
- *Reset pump throttle learning* sets the strength back to the start.

A device in device mode gets the same strength.

**What to expect.** These numbers come from a simulation of one machine, fitted to a few recorded shots. They are not tests on many machines.

- With a correct pump model, the cup reaches 90 % of the target up to approximately 1 s sooner.
- After the strength is learned, it reaches it up to approximately 2 s sooner.
- With a correct pump model, the flow passes the target by 1 to 3 % on average. The worst single shot passes it by approximately 15 %.
- With a pump model that is 25 % off, a single shot can pass the target by up to approximately 45 %.
- On other machines, a single shot can pass the target by more, also with a correct pump model.
- With a fast cup or a soft, slow cup, it can pass it by approximately 30 %. After the learning, the value is approximately 25 %.
- On some puck and machine combinations, the drive does not help. The cup can then reach the target later.
- A very stiff machine with a fast scale reaction can pass the target by much more. This also applies after the learning.
- After a phase at full power, there is no drive. The flow can then pass the target as far as before.

**Learning.** The model starts from *Flow at 100 %* and a typical pump curve. After a **stored** brew, it learns the level of your pump curve in three pressure bands: below 4 bar (0.5–4 bar, for slow flow profiles at 1–2 bar), 4–6 bar and 6–8.5 bar. The level is constant below 2 bar and changes in a straight line between the band centres (2, 5 and 7.25 bar). It is constant above 7.25 bar. It uses only steady seconds of the brew, at least 3 s in a band. The band below 4 bar learns only from flow phases and from pressure phases with *Max. flow*, because only there the pump delivers the flow that the profile asks for. Preinfusion, bloom, pause and other pressure phases do not teach it. The two upper bands learn from every phase. If a brew has steady seconds only outside all bands, the brew record gives the reason `outside_bands`. If they lie only in the band below 4 bar and in such other phases, it gives `vlo_other_phase`. A run that you discard teaches nothing. If you delete a brew, its part is removed. The switch *Pump throttle learning* turns learning on and off (also of the drive strength). The button *Reset pump throttle learning* resets the learned factors. You do not need a new measurement.

## Pump throttle (profile Target time)

The throttle runs only while the profile **Target time** is active. If a shot would end at least **5 s before the target shot time**, the throttle makes it slower while it runs. It decreases the pump power, so that the shot ends at the target shot time. Each shot starts at 100 %.

- It acts only after a measured *Pump minimum* and with a tared cup. The power never goes below the *Pump minimum*.
- If a shot is still too fast (marked `unreachable`), the reason tells what to do: `floor` (the pump was at the pump minimum): grind finer. `trigger_cap` (the pump model is not learned): turn on *Pump throttle learning*.
- If the throttle found a shot too fast, the card shows **grind finer**.

**Target shot time.** The value of the bean (`shot_time`) applies. If the bean has no value, the global value applies (10–90 s, default 30). If the chosen [recipe](../README.md#recipes) stores a target shot time, the value of the recipe applies. The entity *Target shot time* shows the value that the next shot gets. If you change the entity:

- **No recipe:** the value becomes the target shot time of the active bean. Without a bean, it becomes the global value.
- **A recipe that stores a target shot time** (profile *Target time*): the value of the recipe changes, and the recipe shows as modified. *Save* keeps the value.
- **Each other recipe:** the value applies to the next shots only. The recipe does not show as modified.

**Learning.** The switch *Pump throttle learning* (default off) lets the throttle learn how your pump responds. Turn it on for a slow pump. If you delete a brew, its sample goes out of the learning data. *Reset pump throttle learning* sets the learned values back to the start values.

### How to measure the flow at 100 %

The setting **Flow at 100 %** lets the profile previews draw a flow phase at its correct height. A flow phase after a pause also uses it for its start power.

1. Remove the portafilter.
2. Put the cup on the scale and tare the scale.
3. Run the pump at 100 % for approximately 10 seconds. Use the profile *Standard* at 100 %, or the pump throttle mode `off`.
4. Read the flow when it is stable. The flow line of the brew card or the flow entity of the scale shows it.
5. Enter the value in **Flow at 100 %**.

Without the setting (0 = not measured), the previews draw flow phases over the full height.

### How to measure the flow at 50 %

Many vibration pumps supply more at half power than half of their full flow. Without this setting the pump model is linear: half the power gives half the flow. It then asks for too much power, and the flow is higher than the target. The setting **Flow at 50 %** (g/s) gives the model the shape of your pump curve. The setting works only with *Flow at 100 %*. Measure that first, and measure both in the same way.

1. Remove the portafilter.
2. Put the cup on the scale and tare the scale.
3. Set the pump to 50 % of its full power for approximately 10 seconds. Use the pump throttle mode `off` and set the *Pump power* entity to 50 % of its range. A percentage in a profile is not the same value if *Pump minimum* is above 0.
4. Read the flow when it is stable.
5. Enter the value in **Flow at 50 %**.
6. Set the *Pump power* entity back to its maximum.

The model uses one exponent for the shape of the curve. The exponent starts at the value that fits your measurement. With *Pump throttle learning*, learned values go on from there, and *Reset pump throttle learning* returns to it. If you enter, change or remove the value later, the integration calculates the learned exponent again from the new start value and the stored samples. Learned samples are not deleted.

There is one exception. After more than 50 learned brews, or with values learned by an early version, the integration can no longer take the older values apart. It keeps them. If they were learned with another start value (for example, before you entered **Flow at 50 %**), a new value changes nothing until you press *Reset pump throttle learning*. The entity then shows `used: false` with the reason `after_reset`. Older values that were learned with your value count as learned from it, and the entity shows `used: true`. If the integration does not know which value they were learned with, the entity shows only `start_exponent`.

**After you enter the value, press *Reset pump throttle learning* if the integration has already learned from brews.** With a pressure sensor, it learned the level of your pump curve while the curve was still linear. That correction already contains the error of the straight line. Together with the new curve it corrects two times, and the flow can then be below the target until new brews replace the old values. The reset deletes all that the pump control has learned. The learning starts again from the measured curve.

The value is ignored, and the model starts linear, if *Flow at 100 %* is not set, if the value is not below *Flow at 100 %*, if the pump model has no flow at 50 % (*Pump minimum* at 50 % or more), or if the two values give an implausible curve. The attributes `used` and `reason` of the entity show this.

If the model minimum is above 0 % (*Pump minimum* is set and the model has no flow below it), the start value takes it into account, so that the model still has your measured flow at 50 %. With a *Flow at pump minimum*, the model flow at the pump minimum can then differ from what you measured there.

0 = not measured: nothing changes.

### How to measure the flow at pump minimum

Many pumps still supply some water at the pump minimum. The setting **Flow at pump minimum** (g/s) tells the pump model this flow. The start power of a flow phase and the throttle of *Target time* are then more suitable. The setting works only with *Pump minimum* and *Flow at 100 %*. Measure both first.

1. Remove the portafilter.
2. Put the cup on the scale and tare the scale.
3. Set the pump to the value of *Pump minimum* for approximately 10 seconds. Use a profile with a phase at 0 %, or the pump throttle mode `off` with the *Pump power* entity set to that value.
4. Read the flow when it is stable.
5. Enter the value in **Flow at pump minimum**.

0 = not measured.

## Entities

| Entity | Description |
|---|---|
| Brew profile | Select: the built-in profiles and your own profiles. The choice applies from the next relay start. Attributes include `last_outcome` and `unavailable_profiles`. |
| Pump throttle | Select: `off`, `observe` or `throttle`. The mode of each pump profile. |
| Target shot time | Number, 10–90 s (default 30). See [Pump throttle](#pump-throttle-profile-target-time). |
| Pump minimum | Number, 0–90 %, step 1, default 0 (not measured). See [Pump minimum](#pump-minimum-and-scaled-powers). |
| Standard pump power | Number, 0–100 % (profile %), step 1, default 100. The power of the profile *Standard* in `throttle` mode. A change applies from the next shot. |
| Flow at 100 % | Number, 0–15 g/s, step 0.1, default 0 (not measured). |
| Flow at 50 % | Number, 0–15 g/s, step 0.1, default 0 (not measured). Attributes: `used`, `start_exponent` or `reason`. See [How to measure](#how-to-measure-the-flow-at-50-). |
| Flow at pump minimum | Number, 0–15 g/s, step 0.01, default 0 (not measured). |
| Allongé flow target | Number, 0.5–10 g/s, step 0.1, default 4.5. The flow target of the profile *Allongé*. |
| Pump throttle learning | Switch, default off. |
| Predicted shot time | Seconds. The prediction for the brew in progress. The attribute `last_reason` tells why the throttle did not throttle the last brew. |
| Last pump power | %. In `observe`, the value that the throttle would set. |
| Pump power exponent | Diagnostic. The pump model value in use: the start value (1, or from *Flow at 50 %*) or the learned one. |
| Pump throttle learning samples | Diagnostic. |
| Reset pump throttle learning | Button. |
| Pump throttle (event) | Event entity: `triggered`, `corrected`, `ended` (in `observe` only `triggered` and `ended`). |

The values *Pump minimum*, *Flow at 100 %*, *Flow at 50 %*, *Flow at pump minimum*, *Standard pump power* and *Allongé flow target* are settings. The integration keeps them through restarts. No recipe stores them.

## Limits

- Very fast shots stay too fast (marked `unreachable`).
- Flow targets use the scale flow, which comes late. Without a pressure sensor, the controller cannot follow fast changes. With a sensor, the flow feed-forward reacts at once, but the model needs a few brews to learn your pump (the first brews can be off by 10 % or more).
- The model learns your pump only from brews with steady pressure between 0.5 and 8.5 bar.
- Profiles control only the pump power and, with a pressure sensor, the pressure. They do not control temperature or valve.
- A scale value without a usable weight gives no auto-stop, no throttle and no pump profile. A throttle or profile that is active ends with `no_weight`, the pump returns to full power, and the integration logs a warning.
