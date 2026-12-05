# Pump control: pump profiles and the pump throttle

Reference for [Coffee Assistant for Home Assistant](../README.md#pump-profiles-and-pump-throttle). The README gives the overview. This page gives the requirements, the safety rules, the profile format, the maths of the throttle and each stored field.

All built-in values are start values. The prediction and the controller of the throttle are tuned on one machine. Other machines can need other values. Try each function in `observe` first.

- [What you need](#what-you-need)
- [Modes](#modes)
- [Safety and pump restore](#safety-and-pump-restore)
- [Prepare brew gate](#prepare-brew-gate)
- [Pump profiles](#pump-profiles)
  - [Built-in profiles](#built-in-profiles)
  - [Profile format](#profile-format)
  - [Pump minimum and scaled powers](#pump-minimum-and-scaled-powers)
  - [Pauses (blooms)](#pauses-blooms)
  - [Flow phases](#flow-phases)
  - [Scale data and clock](#scale-data-and-clock)
- [Pump throttle (profile Target time)](#pump-throttle-profile-target-time)
  - [Prediction and trigger](#prediction-and-trigger)
  - [Control](#control)
  - [Pump throttle learning](#pump-throttle-learning)
  - [Simulation results](#simulation-results)
- [Entities](#entities)
- [Stored with every brew](#stored-with-every-brew)
- [Limits](#limits)

## What you need

- The **machine switch** of the [auto-stop](auto-stop.md) must be the relay that starts and stops the pump (switch type *Relay*).
  - A *socket* does not work: it can only stop. With a socket, the pump entities do not exist, and pump profiles and the pump throttle do not run. A station without a machine switch has no pump entities either.
  - If you start a brew from Home Assistant, the [Brew switch](brews.md#brew-switch) of the station turns on this relay.
  - Shot time 0 is the `off → on` of the relay. Home Assistant measures it, because the timer of the scale can start late over the wireless link.
  - If the relay was `unavailable` or `unknown` before, the change is not a pump start.
  - The integration matches a scale brew to a relay start at most 20 s before and 5 s after the brew start.
  - A brew that you start with the button of the machine has no relay start. The integration records it, but never throttles or profiles it.
- An active auto-stop target (the target ratio × the dose). The throttle must have it for its prediction. A profile defines only phases. Thus, without a target, its shot ends only when the relay turns off.
- For `throttle` mode: a **number entity that sets the pump power**. Select it in the options as *Pump power* (Configure → Brew detection and machine switch). An example is an ESPHome dimmer with phase-angle or pulse-skip control in the pump circuit.
  - Powers are in % of its maximum (`value / max`). For example, 0–100 in steps of 2, or 0–255 in steps of 1.
  - Its `min` is a lower limit of its own.
  - Values stay on its grid (`min + n × step`). The integration rounds the pump minimum up to the next grid value.
  - Without this entity, the throttle and the profiles can only observe.
- The setup can ask for the three measured values: the step *Pump values* shows for a relay with a pump power entity (a new station only). Every field is optional. The values are the start values of the entities *Pump minimum*, *Flow at 100 %* and *Flow at pump minimum*. The station takes them over one time at the first setup, and only the entities hold them afterwards. How to measure them: [pump minimum](#pump-minimum-and-scaled-powers), [flow at 100 %](#how-to-measure-the-flow-at-100-), [flow at pump minimum](#how-to-measure-the-flow-at-pump-minimum).
- For the throttle (Target time), also a tared cup. Its prediction starts at the first drop.

## Modes

The select **Pump throttle** sets the mode for each pump profile. This includes the throttle of Target time. The entity and the option keys keep the name of the throttle.

| Mode | Shown as | Effect |
|---|---|---|
| `off` | Off | No profile runs. The integration calculates nothing and does not change the pump. It still stores the relay timing. |
| `observe` (default) | Observe (dry run) | The integration calculates the values and stores them with the brew. It never writes to the pump. The power trace of a profile shows what the profile *would* command in this shot. The card draws it dashed. The shot runs at full power during this time. Thus the weight exits and the flow controller see the shot without a profile. The throttle reports its prediction, its trigger and the first power that it *would* set (`would_set`). It also reports `would_need_floor` if that power needed the pump minimum. The throttle simulates nothing after that, because the pump does not react. |
| `throttle` | Control pump | The integration sets the pump power. |

In each mode, also in `off`, a *weight ≥* or *ratio ≥* exit in the last phase of the active profile is the target of the auto-stop ([Last phase: the shot's target](#last-phase-the-shots-target)). The auto-stop does not depend on the mode.

## Safety and pump restore

CAUTION: Use only a pump that returns to full power **by itself** when Home Assistant or the connection is not available. In `throttle` mode, the integration sets the pump to its maximum at each shot start and end. It also remembers a pump that it left at low power. But it cannot guarantee full power.

An example of such a pump is firmware that returns to 100 % without a command, at power-up or when the pump is off.

- **Each shot starts at full power.** In `throttle` mode, the integration sets the pump to its maximum at these times:
  - when the relay turns on,
  - when the integration loads (and when the options change),
  - at the end of each shot (auto-stop cut, relay off, brew stored or discarded, scale disconnected during the shot),
  - when the integration unloads.

  Each time, it does this only if it changed the pump in this shot or if the pump is below its maximum.
- **After an auto-stop cut**, the restore waits until the machine switch reports `off`. The pump keeps its power while the auto-stop tries the cut again.
  - Without an `off` report, the integration sets the pump power back at the first of these times:
    - 5 s after a successful `turn_off` call,
    - when the auto-stop stops the retries of a cut that is not successful,
    - when the switch shows `on` again and no retry is pending.
  - If the auto-stop cannot make the cut within the retry window of 2 minutes, it stops the retries. In `throttle` mode, the pump then returns to full power, although the machine can still run. See [Failed cuts and retries](auto-stop.md#failed-cuts-and-retries).
  - If you reload the integration (or restart Home Assistant) during the retries, the integration does not set the pump back. The retries continue after the reload within the same 2 minutes.
  - If the integration is down for more than 10 minutes, the auto-stop does not try the cut again. It reports the cut as given up and sets the pump back as after each shot.
- **One writer.** The integration sends pump commands one at a time, and the newest value wins. It only logs errors. The auto-stop never waits for them. After a command, the command counts as the power in effect until the entity shows it. If an entity does not show it within 2 s, the integration logs one warning.
- **Pump left low.** The integration remembers a pump that it set below its maximum (`restore_pending` in the store, also through restarts).
  - The flag clears only when the entity reports its maximum after the integration asked for the maximum.
  - The flag never clears on the old state that a pump still shows directly after a lower command. ESPHome, MQTT and Zigbee numbers report after the call.
  - "At its maximum" permits the smaller of half a grid step and 0.5 % of the range. 99.9 of 100 counts. 90 on a step-10 grid never counts.
- **Restore did not operate correctly.** At the end of a shot, the restore can stop when the pump entity is unavailable (for example, the Wi-Fi of the ESP) or when Home Assistant restarts during the shot.
  - The integration then tries again when the entity comes back from unavailable or unknown with a lower number, and at each start.
  - This occurs in each mode, also in `observe` and `off`, at most one time every 30 s per pump.
  - If a retry comes within those 30 s, the integration does not drop it. It runs the retry one time at the end of the 30 s.
  - A retry whose call did not operate correctly does not count for the 30 s.
  - A pump that never reports never causes a loop of commands.
- **Restore call did not operate correctly.** The pump entity can be available, but the restore call gives an error or no answer within 5 s.
  - The integration then tries again after 5 s for the first 6 times, then every 30 s. It stops when the call succeeds or the entity becomes unavailable.
  - This occurs in each mode, also when you set the mode to `off` during this time.
  - If the integration unloads, these retries stop. The pump stays marked, and the integration sets it back at the next start.
- When the integration unloads, it waits up to 6 s for a pending restore. One pump call can take up to 5 s.
- If the relay becomes unavailable or unknown during the shot, the shot ends (profile and Target time), and the integration sets the pump back.

## Prepare brew gate

A pump profile runs only if the **Prepare brew** switch of the integration (`switch.<station>_prepare_brew`) is **on when the pump relay turns on**. If not, the shot runs at full power (the Standard behaviour), and the integration logs one debug line.

- Flushes, rinses and a backflush cleaning program run at full power if *Prepare brew* is off during them. The switch stays on for up to 10 minutes without a brew. Thus the integration profiles a flush in that time like a brew.
- The integration logs the first skip in `throttle` mode one time at info level, and later skips at debug level. Thus the log shows a missing *Prepare brew* automation.
- Turn on the switch before the shot, manually or from an automation. An example is the automation that tares the cup, with the relay 1 second later.
- The integration reads the switch only at the relay start. The switch turns itself off when the brew ends, or after 10 minutes without a brew start. This never ends a running profile.
- You can see a skipped profile:
  - The card shows "*profile* skipped (not prepared): full power" below the time.
  - The brew stores `profile_reason` `not_prepared`.
  - The attribute `last_outcome` of the select is `not_prepared`.
- The Target time profile (the throttle) has its own rules: a relay start matched to a scale brew with a tared cup. It does not use *Prepare brew*.

## Pump profiles

A pump profile shapes a shot through the *Pump power* entity. It uses the same pump minimum, modes and safety rules as the throttle. It runs from the `off → on` of the pump relay (shot time 0) until the shot ends. The shot ends at one of these events:

- relay off (or unavailable or unknown),
- auto-stop cut,
- unload,
- another machine switch or pump power entity in the options,
- another mode.

If you save bean profiles, a target ratio or detection settings during a shot, the shot does not end. This is also true if you import or delete profiles.

The **auto-stop** still ends the shot. A profile only defines its phases and their exits.

- One exception: a *weight ≥* or *ratio ≥* exit in the **last phase** is the end of the shot. It is the target of the auto-stop instead of the Brew Ratio ([Last phase: the shot's target](#last-phase-the-shots-target)).
- Without a [pressure sensor](pressure.md), the only control variable is the pump power (%). With a sensor, a phase can also steer by pressure.
- The only feedback is the scale: the cup weight and the scale flow. The scale flow is approximately 1–1.5 s behind the pump, plus its flow window of 2 s.
- The scale sees nothing until the first drops fall.
- You [stop an **own** profile without such an exit manually](auto-stop.md#own-profiles-without-a-target-stop-by-hand). It has no auto-stop target. Built-in profiles stop at the Brew Ratio.

The select **Brew profile** selects the active profile. The choice starts to apply at the next relay start, and the integration keeps it through restarts. The pump profile belongs to the recipe or to this select, not to the bean. A new bean choice does not change it ([bean profiles](../README.md#bean-profiles)). A choice during a brew applies from the next brew. You cannot delete a profile that a [recipe](../README.md#recipes) uses.

Import, export and delete your own profiles with the [profile services](services.md#pump-profile-services).

### Built-in profiles

Read-only. The values are start values. They come from published profiles of Decent and Scott Rao. They are **not measurements**.

- Their powers are **profile %**: the share of the usable range of your pump above the [pump minimum](#pump-minimum-and-scaled-powers).
- Adjust them after you measure the pump minimum.
- Last phases run 120 s. The auto-stop ends the shot.

**Ids and names.** The built-in profiles have ids: `standard`, `soft_preinfusion`, `blooming`, `allonge`, `lever`, `target_time` (and, with a pressure sensor, `classic_9_bar`, `lever_9_6_bar`).

- These parts use the ids: the options of the select, the stored active profile, the `profile` of new brew records and `export_profile`.
- Home Assistant shows the profiles and the phase names of the built-in profiles in its language (English or German).
- The two built-in profiles `classic_9_bar` and `lever_9_6_bar` work with a pressure sensor ([Built-in profiles with pressure](pressure.md#built-in-profiles-with-pressure)). They are in the list only with a working sensor. The ids and the names of the built-in profiles are reserved. The import does not accept a profile with such a label (in uppercase or lowercase).
- `select.select_option` and state comparisons on the *Brew profile* select use the id.
- Imported profiles keep their label and phase names.




| Profile | Phases (start values) |
|---|---|
| `standard` — Standard | The *Standard pump power* for the whole shot (default 100 %: the behaviour without profiles). |
| `soft_preinfusion` — Soft preinfusion | Preinfusion at 40 % until 2 g in the cup or 15 s. Then a linear ramp of 4 s to 100 %. |
| `blooming` — Blooming | After Rao and Decent: fill at 100 % until the first drops (1.5 g) or 12 s. Then a pause of 30 s (pump off). Then a linear ramp of 5 s into a flow target of 2.2 g/s. (The original of Decent fills at 4 ml/s until 4 bar and holds flow 0 for 30 s. It then ramps to 2.2 ml/s and aims at 1:2 in 60–70 s, with approximately 8 g in the cup before the ramp. Without a pressure sensor, the fill ends at the first drops instead.) |
| `allonge` — Allongé | After Rao: 100 % until the first drops (1.5 g) or 12 s. Then a flow target of 4.5 g/s (the *Allongé flow target*). It is for a coarse grind and approximately 1:5. Set the ratio with the number *Target ratio* or a recipe. A vibration pump can possibly not reach 4.5 g/s. Then the pump stays at 100 %, and the shot is a Standard shot. |
| `lever` — Lever approximation | 100 % until 4 g in the cup (at most 20 s). Then 100 % for 8 s. Then a linear decrease to 60 % in 20 s, and then 60 % until the end. Lever profiles such as LRv3 of Decent have a low-pressure preinfusion before the peak. This profile does not have it, because that must have pressure control. |
| `target_time` — Target time | 100 % plus the [pump throttle](#pump-throttle-profile-target-time). If the prediction for a shot is too fast, the throttle makes the shot slower to the target shot time. This is the only profile that runs the throttle. |

A weight exit of a phase (for example "until 2 g in the cup") ends the phase at the second fresh scale frame at or above the value. This is also true for the fill phases of `blooming` and `allonge` ("until 1.5 g"). The detection of the first drops is a separate rule (brew metrics): it needs at least 1.5 g for 1 s.

### Profile format

The format is a subset of the [GaggiMate profile JSON](https://docs.gaggimate.eu/docs/profiles/). The fields are the same as in the parser `profile.h` of GaggiMate.

- **Profile:**
  - `label`: mandatory. Unique (uppercase and lowercase are the same), at most 60 characters. It cannot be empty, `none`, `unknown` or `unavailable`.
  - `type`: `standard` | `pro`, default `pro`.
  - `description`.
  - `temperature`: accepted, but ignored. There is no temperature control.
  - `phases`: 1–20.
- **Phase:**
  - `name`.
  - `valve`: 1 or absent (the normal brew position). The import does not accept 0, because the integration cannot control the valve.
  - `duration`: optional. The time exit of the phase in s, more than 0 and at most 600. Without `duration`, the phase has no time exit. It then ends at one of its targets, and at 600 s at the latest (a hidden limit that works without scale data). A phase needs at least one exit, a `duration` or a target. If not, the integration refuses it (`no_exit`). The export writes `duration: 600` for a phase without a time exit.
  - `temperature`: ignored.
  - `pump`, `transition`, `targets`.
- **`pump`:**
  - A number is a power in **profile %**. The range is 0–100. The integration scales it to the usable range of the pump (see [Pump minimum and scaled powers](#pump-minimum-and-scaled-powers)).
  - `{"target": "flow", "flow": 2.2}` is a flow target in g/s (at most 10) on the **scale flow**. It is not the pumped ml/s of GaggiMate.
  - `{"target": "pause"}` is a [pause](#pauses-blooms): pump off.
- **`x_format`**: the format marker.
  - `2` is the current format. In this format, a numeric `0` means 0 % (the pump minimum), and a pause is only `{"target": "pause"}`.
  - Without the marker (or with `1`), a definition is in the GaggiMate style. The integration reads its numeric `"pump": 0` as a pause.
  - On import and when it loads a stored profile, the integration converts a legacy definition (`0` → `{"target": "pause"}`) and adds `"x_format": 2`.
  - `export_profile` returns the definition with the marker. The profile editor always writes it.
  - The import does not accept other values (a profile from a newer version).
- **`transition`:** `{"type": "instant" | "linear" | "ease-in" | "ease-out" | "ease-in-out", "duration": s}` over time (`target` `time` or absent). The integration ignores `adaptive`. It runs from the power commanded at the phase start to the power of the phase, in profile % (see below).
- **`targets`:** up to 8 of `{"type", "operator": "gte" | "lte" (default gte), "value"}` with
  - The import and a stored profile take a repeated exit. The profile editor does not save one. It has *Weight*, *Ratio* and *Time* once, and *Flow* twice (one `gte`, one `lte`) in each phase.
  - `volumetric`: cup weight in g (1 to 500), as the scale shows it: net since tare. The profile editor, the import and the value of a recipe do not accept less than 1 g. A stored value below 1 g continues to load and runs as 1 g.
  - `flow`: scale flow in g/s. It counts only after the first drops. Before them, the scale flow is approximately 0, and an `lte` exit would fire immediately.
  - `ratio`: × the dose of the brew (at most 20), that is, a weight. The parser of GaggiMate also knows it (`TARGET_TYPE_RATIO`). If the dose is not known, the integration ignores the target and logs it.
- **Phase end:** a phase ends when its time exit (`duration`) is over **or** when the first of its targets is true.
  - A `volumetric` or `ratio` target is true when **two fresh scale frames in a row** meet it. A repeated frame (a clock tick without a new scale value) does not count. A frame that does not meet the target starts the count again. Thus the phase ends at the second frame at or above the target, and one single frame never ends a phase.
  - A `flow` target is true when it is met **for 0.5 s** without interruption (2–3 scale frames). It uses a fast flow estimate over 1.25 s (at least 6 frames) that ignores single wrong frames. Before 1.2.0a3 it needed 1 s on the slower estimate over 2 s. A weight jump in the window (the timer key, a touched cup) stops the exit until the jump has left the window.
  - First drops use the rule of the brew metrics: at least 1.5 g for 1 s.
  - Without scale data (no brew detected, cup not tared, no data from the scale), the integration skips weight and flow targets. Only time exits end phases. The integration logs this one time per shot.
  - After the last phase, the shot ends (see [End of the profile](auto-stop.md#end-of-the-profile)). A profile run starts only with a relay as machine switch.
  - A `gte` weight or ratio exit of the **last** phase does not end the phase. It is the target of the shot ([below](#last-phase-the-shots-target)).
- **Pressure** (1.2.0a1): with a [pressure sensor](pressure.md), a phase can use `{"target": "pressure", "pressure": bar, "flow": g/s}` as `pump`, and a pressure cap on a power or flow phase, and the target type `pressure` (`gte` or `lte`, value in bar). See [Profile format](pressure.md#profile-format).
- **Not accepted**, with a clear error: the target type `pumped`, and transitions over `volumetric` or `pumped`. Without a pressure sensor, the integration also refuses `pump` `{"target": "pressure"}` and the target type `pressure` (*needs a pressure sensor*). A pressure cap is accepted without a sensor, but it has no effect. A cap value of `0` means no cap, and the flow value `0` in a pressure phase means no flow limit.
- **`x_params`** (own profiles): the values that a [recipe](../README.md#recipes-with-your-own-profiles) can store. It is a list of `{"key", "phase", "field"}`.
  - `phase` is the index of the phase (from 0).
  - `field` is `power` (the pump % of a power phase, 0–100, not a pause), `flow` (the target of a flow phase), `duration` or `targets[N].value` (the value of an exit).
  - `key` is the name of the value in recipes: `p_` plus lowercase letters, digits and `_`, unique in the profile. Keep it the same when phases move.
  - The [profile editor](card.md#profile-editor-card) does all of this for you.
  - The import does not accept a profile with an incorrect `x_params`. A profile that an older version stored can have an `x_params` that is not correct now. Such a profile continues to load, without `x_params`.
- **Top-level `targets`** (the target of GaggiMate for the whole profile):
  - A `ratio` `gte` entry becomes a `ratio` `gte` exit of the **last** phase. The integration lists it in `x_params` (adjustable in recipe) and removes it from the top level (also from the export).
  - If the last phase already has a `gte` weight or ratio exit, that exit wins. The integration then drops the top-level ratio.
  - The import does not accept a value outside 0.5–5 or a last phase with 8 exits. The error gives that reason.
  - The integration keeps other top-level entries, but does not use them.
- **Unknown fields:** the integration keeps them (the export returns them), but ignores them. Own extensions start with `x_`:
  - `x_throttle` is reserved for Target time.
  - `x_format` is the format marker.
  - `x_first_drop_deadline` is the exception. The integration ignores it and does not keep it.

Minimal example (the `import_profile` example):

```json
{"label": "My profile", "type": "pro", "x_format": 2, "phases": [{"name": "Brew", "duration": 60, "pump": 100}]}
```

### Last phase: the shot's target

A `volumetric` or `ratio` exit with `gte` in the **last** phase ends the shot, not the phase.

- If a machine switch is set, the exit is the [target of the auto-stop](auto-stop.md#target-from-the-pump-profile). The auto-stop stops the shot there instead of at the Brew Ratio. It uses its prediction and its learned overshoot.
- Up to the stop, the pump keeps the power or flow target of the last phase.
- If the phase has a weight exit and a ratio exit, the exit that the shot reaches first wins.
- A ratio exit must have the dose. Without a dose, there is [no target](auto-stop.md#no-target).
- If the exit is *adjustable in recipe*, the value of the recipe for the exit counts.
- The Brew Ratio does not apply to such a profile. The recipe tile shows the target of the profile instead. A recipe stores the current ratio as a number, but ignores it.

`lte` exits and `flow` exits in the last phase still end only the phase (then the shot ends, see [End of the profile](auto-stop.md#end-of-the-profile)). Exits of earlier phases also end only their phase. Without a machine switch, nothing stops the shot, and the exit ends the last phase as before. No built-in profile has such an exit.

Example: a copy of *Blooming* with `{"type": "ratio", "operator": "gte", "value": 2.7}` in its flow phase stops at 1 : 2.7 (48.6 g at an 18 g dose). The Brew Ratio has no effect.

An **own** profile whose last phase has no such exit has no target. You [stop it manually](auto-stop.md#own-profiles-without-a-target-stop-by-hand). When its last phase ends, the shot ends and the integration turns off the machine switch (see [End of the profile](auto-stop.md#end-of-the-profile)).

**Duplicate** in the profile editor (and the export of a built-in profile) gives the copy a `ratio` `gte` exit. The exit is in `x_params` (adjustable in recipe). Thus the copy stops like the original. The value is the ratio at which the built-in profile would stop if you chose it now:

- For the active profile: the ratio in use. This is also true after you change it manually while a recipe is chosen.
- For another profile: the ratio of the chosen recipe, if that recipe uses this built-in profile. If not, the Brew Ratio.
- If the ratio is 0: no exit.

### Pump minimum and scaled powers

Below a certain power, a pump supplies no water. It runs, but no water comes through the group. That point is the **pump minimum** F (number *Pump minimum*, physical % of the maximum of the pump entity, 0–90, step 1). The integration sets each profile power p (0–100 %) on the pump as

**F + p / 100 × (100 − F)**

Thus each value from 0 to 100 % is in the range where the pump supplies water. With F = 40: 0 % → 40 %, 50 % → 70 %, 100 % → 100 %.

- 0 % is always the pump minimum, never off. Only a [pause](#pauses-blooms) turns off the pump.
- This applies to phase powers, the *Standard pump power*, the built-in profiles and transitions. Transitions interpolate in profile % and then convert the result.
- The **pump model** also operates in profile %: flow ∝ p^γ with p in profile %. That is, approximately no flow at 0 % = F. If your pump still supplies water at the pump minimum, measure [Flow at pump minimum](#how-to-measure-the-flow-at-pump-minimum). The model then starts at a lower power than F.
- Flow phases (start power and corrections) and the throttle of Target time calculate in profile % and convert the result. The throttle goes down to F (0 %), never below.
- The integration stores learning samples in physical %, with the pump minimum of the shot for information. It fits the model from them in profile % with the **current** pump minimum (with a measured *Flow at pump minimum*: with the pump model's minimum that follows from the current settings).
- When you enter or measure the pump minimum again, the integration fits the learned model again immediately. This also occurs after a restart and after you delete a brew. The model does not have to learn again.
- A sample whose step reaches the pump minimum does not count (`sample_reason` `below_pump_minimum`).
- Samples that the journal moved into its base (after its 50 entries) keep the fit that they had.
- At F = 0, nothing changes.
- The integration rounds powers to the grid of the pump entity. It rounds the pump minimum up to the next step.

**Not measured (F = 0, the default):** Profiles apply their values 1:1 (profile % = pump %). Target time in mode `throttle` only observes. If not, it could set the pump below the point where it supplies water. While Target time is active in mode `throttle`, a **repair issue** tells you this. Its brews record `reason` `no_pump_minimum`.

**How to measure the pump minimum.** Remove the portafilter. Put a cup on the scale below the group. The cup must hold the water of 1 minute.

1. Set the pump throttle mode to `off`. Then nothing else writes to the pump.
2. Turn off the auto-stop target for the measurement. If not, a target ratio or yield cuts the relay when the cup fills.
3. Set the *Pump power* entity to a low value **before** you turn on the pump. The pump starts at the value of the entity, often 100 %.
4. Turn on the pump.
5. Increase the power manually in small steps (for example 5 %, then 1 %). Wait a few seconds at each step.
6. Find the lowest power at which water comes out of the group without interruption (the flow of the scale is above zero). This is the threshold.
7. Enter a value **a few % above** the threshold in *Pump minimum* as a safety margin. The threshold moves with temperature and wear. Below it, the pump supplies no water.
8. Set the pump back to 100 %.
9. Set the auto-stop target back.

Measure again after you change the pump control (dimmer, firmware).

**Flow phases at F = 0.** Without a measured pump minimum, a flow phase can decrease the pump to 0 % physical. At that power, the pump supplies no water. The flow control can then stop for a short time (the scale shows no flow). Then it increases the power again in steps. A measured pump minimum prevents this.

### Pauses (blooms)

`{"target": "pause"}` turns off the pump for the phase. The integration does not change the valve. Thus the pressure stays in the puck. On machines whose three-way valve follows the brew lever of the machine and not the pump, the valve stays closed.

- A transition into a pause first goes down to 0 % (the pump minimum). It turns off the pump at its end.
- A transition out of a pause starts at 0 %.
- The previews draw a pause differently from a 0 % line: dotted on the axis, without a fill.

The pressure stays in the puck during a pause only under one condition: the machine keeps its three-way valve closed while the pump is off and the stop relay stays on. An example is a machine with a vibration pump whose relay supplies power to the pump and the valve together. A machine that opens the valve releases the pressure instead.

- **A pump entity with `min` > 0 cannot be off.** A pause then runs at that minimum (slow preinfusion, not a bloom). The integration logs a warning one time per shot and records `bloom_not_possible`. While such a profile is active (mode not `off`), a **repair issue** shows.
- **The auto stop timing of the scale must be off for profiles with a pause.** With DiFluid Microbalance, this is the switch *Auto timer stop*. This applies only to scale integrations that report it, never in basic mode.
  - The scale can stop its timer when the flow stops. This ends the brew, and with it the auto-stop, during the shot.
  - If the function is on, a profile with a pause logs a warning and records `scale_auto_stop_timing`. While the profile is active, a **repair issue** shows.

Both issues close automatically when the cause no longer exists (other profile, mode `off`, setting changed).

### Flow phases

**Start power.** The start power comes from the pump model (`flow ∝ p^γ`, p in profile %). The model works from the first shot. It needs no learned step. Before it learns, `γ` is 1.

- **The scale shows a reliable flow** (for example a flow phase after a longer power phase): the start power is the prediction for the target flow. It uses the measured flow and the power now. The prediction has no upper limit. The flow is reliable only if all of these are true:
  - The flow window of 2 s holds at least 4 frames of this shot (the number that the flow estimate needs). The scale flow is an estimate over that window, and idle frames from before the pump started flatten it.
  - The power did not change in the last 3.5 s. The flow does not show a newer power yet, and the model would pair the old flow with the new power.
  - No weight jump occurred in the last 3.5 s (the timer key of the scale, a touched cup). A jump is a step of more than 3 g plus 8 g/s times the time between two frames. The estimate can read such a jump as flow.
  - The flow does not still run up. After a pause or a short phase, the flow of the scale rises for some seconds to the flow of the power. A flow that rises by 0.5 g/s² or more (least squares over 1.2 s, at least 3 frames) is not the flow of the power now.

  A flow phase that follows a short phase (for example 1 s at 100 %) has no reliable flow yet. It then starts as described below. The record of the phase tells the reason (`flow_unreliable`).
- **The last steady flow of the recipe.** If the flow is not reliable, the start power comes from the **steady pair** of the chosen recipe: the pump power and the flow that this power gave when the flow had settled. The integration keeps the last pair for each recipe. It rates the flow as settled when the power did not change for 3.5 s, the frames are of this shot, no weight jump occurred, and the flow was flat for the last 4 s: it changes by 0.3 g/s² or less over these 4 s and over each half of them, and by at most 0.8 g/s in total. A flow that falls, rises, or falls and then rises (for example the flow after a pause) gives no pair. A pair at a power where the pump model has hardly any flow (less than 10 % of the model range above its minimum, for example at the pump minimum without *Flow at pump minimum*) is not used. The flow phases and the throttle of Target time give pairs when the pump power is controlled. The pair belongs to the recipe that was chosen at the start of the shot, also if another profile ran. The start power is the prediction for the target flow from this pair, without a lower limit. Without a recipe or without a pair, the next rule applies. Deleting a recipe deletes its pair.
- **After a pause** (no flow to go by, no pair): the start power comes from *Flow at 100 %*. It is the prediction for the target flow from the flow at 100 % power. With a measured *Flow at pump minimum*, the prediction uses the pump model with a lower minimum (see [Flow at pump minimum](#how-to-measure-the-flow-at-pump-minimum)). It is at least half of 100 % in profile %, because a puck delivers less water than the flow measured without a puck. Without *Flow at 100 %* (0 = not measured), the start power is 100 %.
- **Otherwise** (no reliable flow and no pause, or no *Flow at 100 %*): the start power is the power before.
- A transition goes to the start power.
- At 0 % (the pump minimum), the model has no answer. A necessary increase is then a step of 15 points, except for the first raise after a pause with a small flow (see Controller below), which is smaller.
- Before the first drops (1.5 g for 1 s), the power stays the same.

**Controller.** Then a slow controller corrects the power:

- It corrects at most one time in each waiting time. The waiting time is the **lag of pump and puck** plus the 1.25 s window of the fast flow estimate. At first the lag is 1.5 s, so the wait is 2.75 s (it was 3.5 s). The controller learns the lag on your machine, see below.
- It corrects only when the window of the scale flow has no data from before the last change, plus the lag. A weight jump in the window stops the decision until the jump has left it. The throttle uses the same principle.
- **Learned lag.** The integration measures the lag when the pump power changes in a flow phase after the flow stood still for at least 3 s: the flow is at least 0.8 g/s and the change is at least 0.5 g/s, with no pressure cap in the phase. It takes the median of the last 7 measurements plus 0.3 s, within 0.6–4 s. After a change, the controller also waits until at least half of the expected change of the flow is visible. It keeps the lag with the pump model. *Reset pump throttle learning* deletes it. Older stores load as before.
- After a pause, it does not raise the power until the flow of the scale is flat. The flow is flat when the last 3 s of frames cover at least 2.5 s, the flow changes by at most 0.6 g/s over them, and its slope is 0.3 g/s² or less over the 3 s and over each half of them. A flow that stands still for a moment after a run-up, or that slowly runs out, is not flat. The 3 s must also hold at least 8 values of the scale (about 2.3 values per second). A scale that sends fewer never gives a flat flow: after a pause, the controller then raises the power only 9 s after the start of the phase. The controller raises at the latest 9 s after the start of the phase, also if the flow is not flat. It lowers the power as usual. A flow phase without a pause before it is not held. After a pause, the first raise of a flow phase is at most 4 profile % points when the flow is below 60 % of the target flow of the phase (for example the small trickle before the water reaches the scale). On a pump entity with a coarse step, this first raise is at least one step of the entity, so that it always changes the power. Each later raise uses the normal step limit.
- It corrects by up to 85 % of the relative error through the pump model, at most 15 points per step in profile %. When the error is as small as the noise of the flow estimate, the correction is much smaller. A real jump of the flow gets the full 85 %.
- The power stays within 0–100 % (= [pump minimum, 100 %] physical).
- It ignores errors up to 0.1 g/s, or up to the noise of the flow estimate if this is larger (scale noise).
- Below 0.2 g/s, no relative correction is possible. The controller then increases the power by one step.

These gains are tuned on one machine. Other machines can need other values. The simulation (`tests/throttle_sim.py`) shows:

- With a total lag of 1–1.5 s and pump exponents 1–2.2, the flow becomes stable at the target (mean within 0.15 g/s). The power moves up and down by up to 8 % points.
- Compared with 1.2.0a2, a flow jump settles about 19 % faster in the simulation, with the same calm behaviour. A flow exit fires about 0.7 s earlier. A faster setting that settles about 30 % faster made the pump power swing, and was not used.
- On a short, coarse shot of 20 s, the controller reacts late. The flow goes above the target only late in the shot.
- After a bloom without *Flow at 100 %*, the flow phase starts at 100 %. It then goes down in steps of at most 15 points every 3.5 s. Expect that the flow goes above the target in the first seconds.

### Scale data and clock

The profile reads each accepted weight frame from the relay start. It does this also when the timer of the scale does not run. The timer can start approximately 10 s late or only after the first drops. The tare of the cup is the reference, and the scale shows the net weight since the tare.

A pause (no flow for 30 s) does not end the brew and does not trigger the auto-stop. The brew ends with the scale timer. The auto-stop cuts only at its target weight.

The run goes forward at each scale frame. Without a frame, it goes forward every 0.25 s. This is the resolution of a ramp, not a delay. Commands go through the single pump queue of the throttle (the newest value wins). An error ends the run and sets the pump back to full power.

## Pump throttle (profile Target time)

The throttle runs only while the pump profile **Target time** is active. With each other profile, it stays inactive (`reason` `profile`). Thus exactly one controller sets the pump per shot.

If a shot would end at least **5 s before the target shot time**, the throttle makes it slower while it runs. It decreases the pump power, so that the shot ends at the target shot time. The throttle does not change shots with a prediction between target − 5 s and the target. Each shot starts at 100 %.

The target shot time is the value of the bean (`shot_time`). If the bean has no value, it is the global value (10–90 s, default 30). If the chosen [recipe](../README.md#recipes) stores a target shot time, the value of the recipe applies. The entity *Target shot time* always shows the value that the next shot gets.

If you change the entity, the result depends on the recipe:

- **No recipe:** the value becomes the target shot time of the active bean. The integration keeps it, not the options of the bean form. A value that you enter later in the bean form wins. Without a bean, the value becomes the global value.
- **A recipe that stores a target shot time** (profile *Target time*): the value of the recipe changes immediately, and the recipe shows as modified. *Save* keeps the value. If you choose the recipe again, the value is discarded.
- **Each other recipe:** the value applies only to the next shots. The recipe does not show as modified, and the integration does not save the value. The value is gone when you choose a recipe again or after a restart.

### Prediction and trigger

From the first drop + 3 s, each weight sample gives a prediction of the time when the auto-stop will cut:

- **Power law.** From 2 s before the first drop, the weight follows a power law (`w ∝ s^p`).
  - The throttle fits `p` to the running shot (log w against log s since the first drop). It mixes `p` with the learned exponent of the installation.
  - The fit of the shot has the weight n/(n+2) for n weight samples: 0.75 at the first fit, more than 0.9 after 20 samples.
  - Thus the fit of the shot is the larger part. The learned value mainly makes the first samples more stable. Single shots vary by approximately ±0.2 around the learned value.
- **Trend.** From the first drop + 6 s, a second estimate with the measured flow and its increase (at most 0.25 g/s²) is also used. The later of the two estimates counts.

**Learned exponent.** The exponent of the installation starts at 1.55. The throttle then learns it from your saved brews that meet these conditions: started with the relay, cut at an auto-stop target and not throttled.

- The throttle fits the exponent per brew on the main phase. It uses a mean with forgetting over approximately 14 brews, limited to 1.0–2.5.
- The attribute `prediction_exponent` of *Predicted shot time* shows the value.
- The throttle keeps throttled brews (their profile up to the trigger only) in a separate pool. This pool counts only if none of the last 10 brews for learning was unthrottled. If not, a machine whose shots are always throttled would never learn.
- The throttle does not use brews with another pump profile that decreased the pump.

**Trigger.** The trigger must have all of these conditions:

- All predictions of the last second are at or below target − 5 s. These are at least 3 frames, collected from the first drop. This is a noise filter.
- Until the first drop + 6 s, the same is true for a cautious prediction. This prediction uses the exponent of the running shot, two standard errors lower. An early fit over a short period is not certain, and a too high exponent predicts too early.
- At least 4 s of the shot remain.

The cautious check is a compromise. The throttle can possibly not throttle a flat shot (low exponent) that is only just fast enough. In the simulation, the check decreased false triggers on flat pucks from 8 to 1 of 43. It did not miss a fast shot on the stored profiles.

### Control

- **First step.** The throttle compares the necessary flow with the average flow that the shot would still have at full power (the flow continues to increase).
  - While the pump model has fewer than 3 samples, the first step goes at most to half the current power.
  - With learning off, the model never gets samples. Then this limit always applies.
  - Reason: with an unknown pump, a direct step to the pump minimum is not possible to correct on a slow pump. The cost: in the simulation, fast shots end approximately 0.6 s early on average.
- **Then** a target weight curve goes linearly from the current weight to the cut weight at the target shot time.
  - A PI controller on the weight error asks for a flow.
  - A pump model with one parameter (`flow ∝ power^γ`) converts the ratio *wanted / current flow* into a new power. The new power is always relative to the current power.
- **Wait after a change.** After a change, the throttle waits at least 3 s (2 s flow window + 1 s for pump and puck to become stable). It also waits the dead time that it measured at the first step (counted up to 2.5 s). The next shot starts with the last dead time that it measured, and replaces it with its own measurement at its first step. Without a measured value, 2.5 s apply. *Reset pump throttle learning* deletes the stored value.
- **Limits.** One correction changes the power by at most ×0.7 to ×1.2 of the physical power. The first step (pump model not learned) goes at most to half the power. Powers never go below the pump minimum.
- A shot that is much too fast can still end a few seconds early. The card and the brew record mark it **unreachable** with the reason:
  - `trigger_cap` (the throttle held back the first step): turn on learning.
  - `floor` (the pump was at the pump minimum): grind finer.
- In the last second before the target, the throttle makes no correction. Exception: a shot behind its curve goes to full power immediately.
- **Unreachable.** If a shot ends more than 1 s early, the throttle marks it `unreachable`, with `unreachable_reason`:
  - `floor`: the pump minimum held it. The pump cannot go slower. Grind finer.
  - `trigger_cap`: the throttle held the first step at half the power, because the pump model is not learned. Turn on *Pump throttle learning*.
  - `rate_limit`: the limit per correction held it.
  - `late_trigger`: none of the two. After the trigger, too little of the shot remained for the pump to react.
- **Grind finer.** If the throttle found a shot too fast (it triggered, also in `observe`), it marks the shot `grind_finer`. The card shows **grind finer**. A throttled coarse shot runs in normal time, but it is not the same as a finer grind.

### Pump throttle learning

Switch *Pump throttle learning*, default off. The throttle learns from the first power step of at least 15 % in a throttled shot.

1. The throttle waits until the flow reacts visibly: half the expected change, 3 frames in sequence. If the flow does not react within 6 s, there is no sample.
2. It compares the window after that point with the trend of the weight before the step. The trend is the power law with the exponent of the running shot, extrapolated.
3. It learns `γ` with recursive least squares and a forgetting factor of 0.93. `γ` starts at 1 (that is, flow proportional to power) and is limited to 0.3–3.

With learning on, corrections wait for this measurement. While the model has fewer than 4 samples, they wait at most 8 s after the step. After that, they wait at most 5.5 s. With learning off, they never wait.

The integration keeps the samples in a learning journal, as for the auto-stop. If you delete a brew, its sample goes out of the journal. *Reset pump throttle learning* sets `γ` and the prediction exponent back to their start values.

### Simulation results

All results come from `tests/throttle_sim.py`, not from a machine. If not stated differently, the simulated pump has no dead zone. The throttle has a lower limit ("floor") of 40 %, with no pump minimum entered. This is the setting in which the throttle was developed.

- **End time** (two sets of 20 shots per case, scale timer 0.3–2.6 s after the relay):
  - With a pump that reacts quickly, the shot ends 1.5 s early to 1.0 s late. This is also true when the pump model is far from correct (pump exponents 1–2.5, dead zones).
  - On the early side, this is wider than ±1 s.
- **Slow pump** (1.5 s dead time, 1 s lag, 1 s scale delay):
  - Corrections come only approximately every 5 s.
  - With learning on, the end is between 1.6 s early and 0.8 s late (floor 30 % or pump exponent 2.0).
  - With learning **off**, such a pump misses ±1 s in most shots. Pump exponent 2.0: 26 of 40 simulated shots, approximately −2.1 to +4.2 s. Exponent 1.5: 21 of 40, −1.9 to +2.5 s.
  - Turn on learning for a slow pump.
- **Late, slow shot** (first drop at 12 s):
  - With a floor of 40 %, the target is not reachable.
  - With 20 %, the shot ends 3.8 s early to 0.1 s late. Then ±1 s is not guaranteed.
- **Production configuration:** a pump that supplies no water up to its pump minimum F, with F entered. Thus floor = F, and the pump model operates in profile %. The step limits stay physical.
  - Learning on: F 35 % ends 1.1 s early to 0.4 s late. F 40 % ends 1.8 s early to 0.4 s late (pump exponents 1.0 and 1.4 above F).
  - With the slow pump: 2.3 s early to 0.4 s late. 5 of 40 shots end more than 1 s early, all marked unreachable.
  - Learning off, shots 15 s too fast: 1.3 s early to 0.6 s late.
  - A model learned before F was entered reads an exponent of approximately 1.8 on such a pump. When you enter F = 40 %, the fit changes to approximately 1.0. Its shots then end 2.2 s early (one shot, marked) to 0.3 s late, without new learning.
- **Learning** (20 shots each):
  - With a pump that reacts within approximately 1–2 s, it reads the pump exponents 0.7 / 1.5 / 2.5 as approximately 0.73 / 1.48 / 2.29.
  - With a slow pump (reaction approximately 4 s, 4–7 samples from 20 shots): 0.69 / 1.48 / 2.20.
  - With a steep, late puck with outlier frames: 0.63 / 1.39 / 2.22.

### How to measure the flow at 100 %

The setting has two uses. The profile previews can show a flow phase at its necessary height on the power axis. They can also draw the transitions into and out of the flow phase. A flow phase after a pause also calculates its start power from the setting (see [Flow phases](#flow-phases)).

- Example: 2 g/s with a pump that gives 4 g/s at full power is at half the height, 50 % on the profile % axis.
- The formula is flow ÷ flow at 100 % × 100, at most 100 %.
- The formula has no pump minimum term, because the pump model is also in profile %.

For this, measure the setting **Flow at 100 %**:

1. Remove the portafilter.
2. Put the cup on the scale.
3. Tare the scale.
4. Run the pump at 100 % for approximately 10 seconds. Use the profile *Standard* at 100 %, or the pump throttle mode `off`.
5. Read the flow when it is stable. The flow line of the brew card or the flow entity of the scale shows it.
6. Enter the value in **Flow at 100 %**.

Without the setting (0 = not measured), the previews draw flow phases over the full height. They do not draw the transitions into and out of flow phases, as before. A flow phase after a pause then starts at 100 %.

### How to measure the flow at pump minimum

Many pumps still supply some water at the pump minimum. If the pump model assumes no flow there, the start power of a flow phase and the Target time throttle are too high. The setting **Flow at pump minimum** (g/s) corrects the model. It is the flow of your pump at the pump minimum, as the scale measures it.

- The setting works only with *Pump minimum* and *Flow at 100 %*. Measure both first. Without *Flow at 100 %*, the setting has no effect.
- The pump model then has no flow at a lower power than the pump minimum. The integration calculates this power from the three settings. It is not below 0 % and not above the pump minimum.
- The model gets the same flow at the pump minimum as you measured. The profile mapping (0–100 % onto the range from the pump minimum to 100 %) does not change.
- The brew card draws a flow phase with the same model.
- The integration keeps the learning samples in physical %. When you set or change the setting, it fits the learned model again immediately. It also does this after a restart.
- At *Pump minimum* 0, nothing changes.
- 0 = not measured: the pump model is the same as before.

To measure it:

1. Remove the portafilter.
2. Put the cup on the scale.
3. Tare the scale.
4. Set the pump to the value of *Pump minimum*. Use a profile with the phase at 0 % for approximately 10 seconds, or the pump throttle mode `off` with the *Pump power* entity set to that value.
5. Read the flow when it is stable. The flow line of the brew card or the flow entity of the scale shows it.
6. Enter the value in **Flow at pump minimum**.

## Entities

| Entity | Description |
|---|---|
| Brew profile | Select: the built-in profiles and your imported profiles (by label). The integration keeps the choice through restarts, in the learning store, like the imported profiles. An imported profile also has a permanent id there, which recipes use. The choice starts to apply at the next relay start. Attributes (the attributes of the profile show translated):<br>- `pump_controllable`: the integration really controls the pump power. This is mode `throttle` with a configured pump power entity that shows a number.<br>- `auto_stop_target`: a machine switch and a target ratio are set, or the profile has its own target.<br>- `profile_revision`: a short hash of the definition of the active profile. It changes when you import a profile over it. It also changes when a setting of the profile changes: *Standard pump power* for Standard, *Allongé flow target* for Allongé, the target shot time for Target time.<br>- While a profile shot runs: `running` and `running_phase`.<br>- `bloom_not_possible`.<br>- `last_outcome` (`applied` / `observed` / `not_prepared`) and `last_outcome_profile` of the **last relay start**. A flush or a cleaning pulse also counts.<br>- `last_brew_outcome` (`applied` / `observed` / `not_prepared` / `throttle` / `off` / `not_run`) and `last_brew_profile` of the last relay start that the integration **matched to a scale brew**. Flushes and cleaning never overwrite them. |
| Pump throttle | Select: `off` / `observe` / `throttle` (shown as *Off* / *Observe (dry run)* / *Control pump*). The mode of each pump profile. |
| Target shot time | Number, 10–90 s (default 30): the target shot time that the next shot gets. This is the value of the recipe, else of the active bean, else the global value. Set it to change the value where it applies (see [Pump throttle](#pump-throttle-profile-target-time)). Attributes: `effective` (the same value) and `global` (the global setting, for beans without their own value). |
| Pump minimum | Number, 0–90 % of the maximum of the pump entity (`value / max`), step 1, default 0 = **not measured**. The lowest power at which the pump still supplies water ([how to measure it](#pump-minimum-and-scaled-powers)). The integration scales profile powers to [pump minimum, 100 %]. The throttle goes down to the pump minimum, rounded up to the next step of the entity. The `min` of the entity also applies. At 0, profiles apply their values 1:1, and Target time only observes. The integration keeps the value through restarts. No recipe stores it. |
| Standard pump power | Number, 0–100 % (profile %, scaled like each profile power: 0 % = the pump minimum), step 1, default 100. The power of the profile **Standard** in `throttle` mode. 100 % = full power, as before. In `observe`, the integration only records it. Without a pump power entity, it has no effect. Global, not per bean. The integration reads it at the relay start. Thus a change applies from the next shot. The integration keeps the value through restarts. It is a setting, not a part of the profile definition: `export_profile` of Standard exports the definition at 100 %. |
| Flow at 100 % | Number, 0–15 g/s, step 0.1, default 0 (= not measured, set 0 again to return to "not measured"). The flow of your pump at full power, as the scale measures it. The profile previews use it (see [How to measure the flow at 100 %](#how-to-measure-the-flow-at-100-)). A flow phase after a pause also uses it for its start power (see [Flow phases](#flow-phases)). The integration keeps the value through restarts. |
| Flow at pump minimum | Number, 0–15 g/s, step 0.01, default 0 (= not measured, set 0 again to return to "not measured"). The flow of your pump at the pump minimum, as the scale measures it, without a portafilter. With *Pump minimum* and *Flow at 100 %*, it gives the pump model its minimum: flow phases and the throttle of Target time then use a lower power than the pump minimum for "no flow" ([how to measure it](#how-to-measure-the-flow-at-pump-minimum)). The integration keeps the value through restarts, not in the options. |
| Allongé flow target | Number, 0.5–10 g/s, step 0.1, default 4.5: the flow target of the profile **Allongé**. Global. The integration reads it at the relay start and keeps it through restarts. It is a setting like the Standard pump power: `export_profile` of Allongé exports the definition at 4.5 g/s. The profile preview draws the set value. |
| Pump throttle learning | Switch (default off). |
| Predicted shot time | Seconds, the prediction of the running brew (written at most one time per second). Attributes: `mode`, `pump_configured`, `stop_switch_configured`, `target_shot_time`, `last_reason`, `prediction_exponent`, `prediction_exponent_samples`, `prediction_exponent_throttled_samples`. `last_reason` tells why the throttle did not throttle the last brew: `no_target`, `no_relay_start`, `no_first_drop` (cup not tared), `timer_after_first_drop` (the scale timer started after the first drops), `no_pump`, `pump_unavailable`, `profile` (a pump profile other than Target time was active). |
| Last pump power | %. In `observe`, the value that the throttle would set. Attributes of the last brew: `mode`, `applied`, `triggered`, `unreachable`, `unreachable_reason`, `would_set`, `would_need_floor`, `grind_finer`, `target_time`, `predicted_at_trigger`, `end_shot_time`. |
| Pump power exponent | Learned `γ` (diagnostic). |
| Pump throttle learning samples | Diagnostic. Attributes: `journal_samples`, `journal_base_samples`. |
| Reset pump throttle learning | Button. |
| Pump throttle (event) | Event entity: `triggered`, `corrected`, `ended` (in `observe` only `triggered` and `ended`). Attributes: `mode`, `shot_time`, `target_time`, `predicted_shot_time`, `predicted_at_trigger`, `power`, `applied`, `target_flow`, `target_weight`, `unreachable`, `unreachable_reason`, `would_set`, `would_need_floor`, `grind_finer`, `bean`. On `ended`, also `end_reason`. |

The *Stop deviation* sensor of the auto-stop gets `throttled` and the mean deviation of the throttled brews (`throttled_deviation_mean`, `throttled_deviation_count`). The auto-stop model stays shared. The integration marks its journal entries of throttled brews as `throttled`. A profile shot that decreased the pump also counts as `throttled` there.

## Stored with every brew

### Relay timing (stored with every brew)

Each brew with a matched relay start stores these fields, in each mode (also `off`):

| Field | Meaning |
|---|---|
| `relay_offset` | s from relay on to the scale timer start |
| `first_drop_shot` | relay on → first drop |
| `shot_time` | relay on → end of the brew time |
| `since_last_relay_off` | s since the machine switch last turned off before this relay start. The integration remembers it through restarts. It is null until the integration sees a switch-off. The field cannot see flushes with the button of the machine and steaming. |

### Throttle and profile record

If the mode is not `off`, a brew also stores `throttle`:

- Throttle fields:
  - `mode`, `active`.
  - `reason`: why the throttle did not act. For example, `no_pump_minimum`: mode `throttle` without a measured pump minimum, only observed.
  - `target_time`, `applied`.
  - `controlled`: the throttle controlled the pump (mode `throttle` and a usable pump entity), also if it wrote no value. The card uses it for the line style.
  - `pump`: a *Pump power* entity was configured at the brew start. Without one, the `power` trace is an assumption. The integration did not set or read it, and the card draws no band.
  - `triggered`, `too_late`, `trigger_shot_time`, `predicted_at_trigger`, `prediction_exponent`, `unreachable`, `unreachable_reason`, `would_set`, `would_need_floor`, `grind_finer`, `end_shot_time`, `end_reason`.
  - `power`: `[t, %]`, t in profile time.
  - `learned`.
  - `sample`: `d_from`, `d_to` in physical %, `ratio`, and also `pump_min` of the shot (always the *Pump minimum*). The integration fits the model with the pump model's minimum that it calculates from the current settings. See [How to measure the flow at pump minimum](#how-to-measure-the-flow-at-pump-minimum).
  - `sample_reason`: for example `outlier`, `no_response`, `below_pump_minimum`.
- Profile fields:
  - `profile`: the label of the active profile.
  - For a profile run other than Target time, also:
    - `applied`: the run wrote a value.
    - `controlled`: the run controlled the pump.
    - `power`: `[t, %]` at each change.
    - `phases`: `[t, index, name, exit reason]`. Reasons: `volumetric`, `flow`, `ratio`, `duration`, `end`.
    - `profile_end_reason`: `relay_off`, `relay_lost`, `cut`, `profile_end` (the last phase ended the shot), `unloaded`, `options` (machine switch or pump entity changed), `mode`, `no_weight`, `error`.
    - `profile_ignored_targets`, `bloom_not_possible`, `scale_auto_stop_timing`.
    - `reason` `profile`. If a profile in `throttle` mode was only observed because there was no usable pump entity: `no_pump` or `pump_unavailable`.
    - `target_time` null.
  - `flow_phases`: one record for each flow phase that started:
    - `phase`: the index of the phase, and `target_flow`.
    - `start_power`: the start power in physical %.
    - `source`: where the start power came from. `measured_flow` (from the flow of the scale), `recipe_pair` (from the last steady pair of the recipe), `full_flow` (from *Flow at 100 %* after a pause or a flow that runs up) or `previous` (the power before).
    - `start_floored`: the lower limit of half of 100 % (profile %) raised the start power from *Flow at 100 %*.
    - `flow_unreliable`: why the flow of the scale was not used for the start power: `power_changed` (power changed in the last 3.5 s), `few_frames` (too few frames of this shot), `disturbed` (a weight jump) or `running_up` (the flow still rose). Null if there was no reason.
  - Without *Prepare brew*: `profile_reason` `not_prepared` and no trace.

The websocket API and the [brew-completed event](brews.md#event-coffee_assistant_brew_completed) have the same fields. `subscribe_live` has them as the current value `throttle`, with `profile`, the current `phase` and the power trace. The card does these things (see [card](card.md#pump-power-band)):

- It draws the power in the pump band (dashed when observed).
- It marks the target shot time.
- It uses the shot time for the time and the first drop.

## Limits

- The throttle acts only after the first drop + 3 s, and the remaining main phase is short. Thus very fast shots stay too fast (marked `unreachable`). Nobody measured the effect of a throttled shot on the taste.
- Flow targets use the scale flow, which comes late. The controller is slow on purpose and cannot follow fast changes.
- Profiles control only the pump power (no pressure, no temperature, no valve). Nobody tested them on a machine.
- With the weight unit "gering", there is no auto-stop, no throttle and no pump profile. A running throttle or profile ends with `no_weight`, the pump returns to full power, and the integration logs a warning.
