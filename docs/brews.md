# Brew detection, brew data and the websocket API

Reference for [Coffee Assistant for Home Assistant](../README.md). The README has the overview. This page has the exact rules.

- [Brew detection](#brew-detection)
- [Brew switch](#brew-switch)
- [Basic mode](#basic-mode)
- [Tare button](#tare-button)
- [Brew entities](#brew-entities)
- [Brew metrics](#brew-metrics)
- [Stored brew](#stored-brew)
- [Stored pour-over brew](#stored-pour-over-brew)
- [Pour-over run](#pour-over-run)
- [Event `coffee_assistant_brew_completed`](#event-coffee_assistant_brew_completed)
- [Websocket API](#websocket-api)

## Brew detection

A brew starts with the **timer of the scale** or with the [Brew switch](#brew-switch) of the station. It ends when the timer stops, when you turn off the switch or when the auto-stop cuts.

- **Start and end.** A brew starts when the timer starts. It ends when the timer stops, plus a short capture tail (`tail_seconds`, default 3 s).
  - With the [auto-stop](auto-stop.md), the tail is extra weighing *after the weight is stable*, before the integration stops the timer.
  - Without the auto-stop, you or the scale stop the timer. The station records for `tail_seconds` after the stop. But the paused scale sends no weight, thus the station does not count drops after the stop. Stop the timer when the drips are in the cup.
- **Discarded runs.** The station does not save runs that are shorter than `min_duration` (5 s) or that have less than `min_yield` (5 g). A reset of the timer without a run is not a brew.
- **Dose** = the last stable weight between `dose_min` and `dose_max`.
  - The range is 12–40 g on a new installation. An installation keeps the range that it stored.
  - Stable means within ±`stability_tolerance` (0.3 g) for a minimum of `stability_seconds` (3 s).
  - The station looks for the weight within `dose_lookback_minutes` (30 min) before the brew.
  - The station uses each weighed dose for one saved brew only. A discarded run (for example a purge) does not use it.
  - Without such a stable weight, the brew uses the dose in the number *Dose*. That is the value at the start of the brew. If the station finds a weighed dose for the brew later, the weighed dose replaces it. Without a dose in the number, dose and ratio stay unknown.
  - The default range goes up to 40 g. Thus a cup with the yield can become the dose of the next brew if you put it back on the scale after the brew. To prevent this, weigh the coffee again before the next brew, or make the range smaller.
- **Yield** = the last recorded weight. With the auto-stop, this is the weight at the end of the extra weighing after the weight is stable. You can lift the cup after the timer stop (the weight decreases by more than 5 g or to below zero). Then the yield is the last weight before the decrease. A jump up by more than 50 g after the timer stop (for example when you swap the cup) counts as a lift too. This also applies if you lift the cup before the station detects the stop.
- **Ratio** = yield / dose.
- **Connection drops** during a brew do not split it. The brew waits until the scale connects again. It continues if the timer of the scale still runs from the same start.
  - The timer can be reset during the drop, or the scale does not come back within 30 s. Then the station saves the brew with the data up to the drop. If the same timer comes back later (it still runs, or it stopped at a higher count), the station updates that brew.
  - If the timer stopped during the drop, the first weight after the new connection is the yield. This does not apply if you already lifted the cup.
  - A connection can become silent before the station reports the drop. The station treats this as a drop, not as a timer stop.
  - If Home Assistant connects while the timer already runs, the brew starts at the start of the timer.
  - A reload of the integration or a Home Assistant restart during a brew (or during a pause) gives the brew to the new instance.
  - **Exception:** in [basic mode](#basic-mode), a reload or restart splits a brew that the timer entity started (not the Brew switch). The station saves the part before and the part after as two brews. The auto-stop does not stop the second part automatically. The new instance gets a brew that the Brew switch started.
- **Held-back data**. Home Assistant or the connection to the scale can stall for a moment. Then the readings of the scale arrive late and all at the same time. The integration puts them back at the time when the scale measured them (with an accuracy of approximately 1 second). Thus the saved profile, its [metrics](#brew-metrics) and the live curve show no gap or jump. The [auto-stop](auto-stop.md#learning) does not learn from a shot whose stop occurred on such late data.
- **Pause and resume** (for example pour-over): the timer can stop and continue later from its stop value (not reset to 0). If this occurs within 5 minutes, it is the same brew.
  - The station updates the saved brew in place (same id and brew count). The coffee total increases only if the station weighs a larger dose when the brew continues.
  - `coffee_assistant_brew_completed` fires again with `updated: true`.
  - These actions during the pause end this possibility: a reset of the timer, a lifted cup, or a newly weighed dose. If the timer then continues from its stop value, it is a new brew.
  - A discarded run (too short or too light) also counts. If it continues and ends correctly, the station saves it as a new brew, not as an update.
  - In [basic mode](#basic-mode), a weight entity can go `unavailable` or `unknown` during the pause. This counts as a lost connection and also ends this possibility.

All thresholds in brackets are the defaults. To change them, go to **Settings → Devices & services → Coffee Assistant → Configure → Brew detection and machine switch**. The form explains each option.

## Brew switch

Each station has a switch **Brew** (`switch.<station>_brew`). The switch is on while a brew runs, independent of how the brew started: with the timer of the scale or with the switch. Its attribute `start_source` is `switch` or `timer`. For a pour-over brew, the switch is on from the start of the [countdown](#pour-over-run).

- **Turn on:** a brew starts immediately (in addition to the timer of the scale). If the machine switch is a *relay*, the station also turns on the machine switch. If it is a *socket*, the switch only starts the recording and never switches the socket: start the machine yourself. Without a timer on the scale, this is the only method to start a brew. An example is basic mode without a timer entity. If a brew already runs, nothing occurs.
- **Only with a scale that sends a weight:** without a weight, there is no yield and nothing can end the brew. Thus the switch does not turn on and shows an error in these cases:
  - The scale is not connected.
  - The scale sent no weight in the last few seconds.
  - In basic mode: the weight sensor does not show a number in a mass unit at this time.

  The switch stays off, and the station does not turn on the machine switch. The station does not wait. Wake the scale and try again. A scale whose timer is paused is also silent (DiFluid then sends no weight). Reset the timer of the scale, then try again.
- **Turn off manually:** this has the same effect as a stop. With a relay, the station turns off the machine switch. With a socket, it does not switch the socket. The brew ends after the station has the drips.
- **Auto-stop at the target:** the brew ends and the switch turns off.
- **Start not successful** (relay only; a socket is not switched at the start): the machine switch does not turn on (error, or no answer in time). Then:
  - The station ends the brew again and discards a very short run.
  - The station turns the machine switch **off** again, so that the machine does not run without a brew.
  - The switch reports an error.
- A brew that the switch started ignores the timer of the scale until the brew ends. If the timer starts or stops during the brew, it does not start a second brew and does not end this brew.
- **Restart or reload during a brew:** the new instance gets a brew that the switch started, as each other brew. The brew continues when the scale sends a weight again. The auto-stop still cuts it at the target.
- **A brew that ends without a cut:** a brew that the switch started can end in a different way than a cut of the auto-stop, for example if the station lost the scale for too long. Then the station turns off a relay, so that the machine does not continue to run. It does not switch a socket in this case.

The [brew card](card.md#brew-button) shows the same control as a button.

## Basic mode

A station without a scale integration reads the scale from entities:

- a weight sensor (mandatory),
- optional: a flow sensor, a tare button and a timer. The timer is a binary sensor that is on while the timer of the scale runs.

Differences from a station with a scale integration:

- Weight and flow arrive as frequently as the entities update, not frame by frame. If the flow sensor reports mass per second (g/s, kg/s, oz/s, and other units), the flow comes from the flow sensor. If not, the station calculates the flow from the weight.
- The timer entity is optional. It starts and ends brews as the timer of a scale does. Without it, only the [Brew switch](#brew-switch) starts a brew. The station treats a timer entity that is off or unavailable as a paused timer of the scale. If the entity comes back within a few minutes, the brew continues. After a longer break, the next start is a new brew.
- The station cannot stop the timer of a scale. The auto-stop still turns off the machine and ends the brew at the cut, also if the timer entity continues to run. That timer then starts no new brew. If the auto-stop did not cut a brew, the brew ends when the timer entity goes off.
- **Limit:** the timer entity can continue to run after the auto-stop. While it runs, the station records no further shot from it. This also applies if the entity goes `unavailable` and comes back, or if Home Assistant restarts during that time.
  - The station records the next shot only after the timer entity went off and on again, or when you use the Brew switch.
  - The station does not record such a further shot, thus the auto-stop also does not stop it.
  - The same applies in this case: the timer entity started a brew, you ended the brew with the Brew switch, and the timer entity continues to run.
- The station keeps the state "this run belongs to an ended brew" in its store, not at the entity:
  - If you change the timer entity in the options, the new entity counts as that run until it was `off` one time. The first `off` releases it.
  - If you remove the timer entity, the state stays until you set a timer entity that was `off` one time.
- The weight sensor must have a mass unit (g, kg, oz, and other units). The setup does not accept a sensor with a different unit.
- The station detects the dose from the weight readings before the brew. A weight sensor that writes a new state only when the value changes sends too few readings for that. Then set the number *Dose* yourself.
- The **Tare** button of the station operates when you choose a tare button entity for the scale (see [Tare button](#tare-button)).
- The station converts a weight in ounces to grams. The station never uses `unavailable`, `unknown` and values that are not a weight as a weight. An `unavailable` weight sensor counts as a lost connection.
- The auto-stop is less precise than with a scale integration, and the card tells this.

## Tare button

A station has a button **Tare** (`button.<station>_tare`) that tares the scale. The button is available when the scale can tare: a scale integration with a tare function, or in basic mode, a tare button entity that you chose in the setup. Without a tare function, the button is unavailable. In basic mode, it is also unavailable while the tare button entity is unavailable.

The tare button of the scale integration is a different entity. You can give the station the same name as the scale (for example *Microbalance*, as the [upgrade guide](upgrading.md) recommends). Then the scale keeps `button.microbalance_tare`, and the button of the station becomes `button.microbalance_tare_2`, because the first ID is already in use. For a different ID, rename the entity in its settings.

## Brew entities

| Entity | Description |
|---|---|
| Next dose | Grams: the dose that the next brew gets. It is the weighed dose. Without a weighed dose, it is the number *Dose*. Without both, the state is `unknown`. The attribute `dose_source` is `auto` (weighed) or `set` (number *Dose*). During a brew, the sensor shows the dose of that brew. A brew that starts without *Prepare brew* and without a weighed dose has no dose. During that brew, the state is `unknown`, also when the number *Dose* is set. Outside a brew, the sensor does not need *Prepare brew*. The sensor works the same with an espresso profile and with a pour-over profile. The weighed dose stops after `dose_lookback_minutes`. Then the sensor shows the number *Dose* again. The same happens when a brew uses the weighed dose. A weight outside the dose range changes nothing. |
| Last dose / Last yield | Grams, from the latest brew |
| Brew ratio | Yield / dose of the latest brew |
| Brew duration | Seconds from timer start to timer stop. For a paused brew that continued, the duration includes the pause. With the auto-stop, the duration ends at the cut (pump off), not at the timer stop after the drips. |
| Brew count | Total number of brews (total increasing) |
| Coffee ground total | Sum of all known doses in grams (total increasing). A dose in the number *Dose* also counts, but only for brews that started with *Prepare brew* on. Thus flushes and rinses add nothing. A smaller dose later (weighed or corrected) does not decrease the sum. |
| Dose correction | Number, 1–60 g: sets the dose of the latest brew manually. The station calculates the ratio again. If you correct a dose down and then up again, the coffee total does not increase two times. |
| Brew | Switch: on while a brew runs, independent of how the brew started. Turn it on or off to start or end a brew, see [Brew switch](#brew-switch). |
| Tare | Button: tares the scale, see [Tare button](#tare-button) |
| Prepare brew | Switch: a brew will start soon. The [card](card.md#ready-mode) shows an empty live chart. [Pump profiles](pump-control.md#prepare-brew-gate) run only if the switch is on at the pump relay start. The switch is available while the scale is off. It turns off when the brew ends (saved or discarded), or after 10 minutes without a brew. After a restart, it is off. |

These entities keep their values while the scale is off. Home Assistant stores the last 200 brews with their flow profiles. Version 1.2.0a5 and older store only the last 20 brews. See [Going back to 1.2.0a5](upgrading.md#going-back-to-120a5).

`brew_count` and `coffee_total` are *total increasing* sensors. The long-term statistics of Home Assistant read a decrease as a meter reset. Thus a deleted brew does not decrease them. They count each brew.

## Brew metrics

Each saved brew gets `metrics`. The station calculates them from the stored profile of the brew:

| Key | Meaning |
|---|---|
| `first_drop` | Seconds from the timer start to the first drop. The first drop is when the weight is a minimum of 1.5 g above the baseline and stays there for 1 s. The profile must show that second. Baseline: the median weight of the first second, a maximum of 0. If the baseline is above 1.5 g (cup not tared), there is no `first_drop`. Pump vibration moves an empty cup by 0.1–1.0 g. This does not count. |
| `peak_flow` | Highest flow in g/s |
| `mean_flow` | Mean flow in g/s in the main phase: weight increase ÷ time between 20 % and 90 % of the final weight. The calculation ignores the ramp of the first drops and the end of the shot. |
| `flow_cv` | Variation of the flow in the main phase: standard deviation ÷ mean (0.15 = ±15 %) |
| `peak_pressure`, `mean_pressure` | Only with a working [pressure sensor](pressure.md). The highest pressure of the brew in bar (1 decimal), and the mean pressure in the same main phase as `mean_flow` (2 decimals). Null if there are no points or no main phase. |

The flow is the flow that the brew card shows by default (`flow_smoothing: 3`). The calculation makes the weight monotone (it ignores a decrease), then it uses the slope over the last 3 s. If the station cannot calculate a value (no drop, too little in the cup), the value is null.

## Stored brew

Each stored brew has `id`, `start`, `dose`, `yield`, `ratio`, `duration`, the flow `profile` (points `[seconds since start, weight g, flow g/s]`, one per 0.25 s), and:

| Field | Meaning |
|---|---|
| `dose_source` | The source of `dose`: `auto` (weighed on the scale before the brew), `set`, `manual` (corrected later with *Dose correction*), or null (no dose). `set` is the number *Dose*. The station uses it when it weighed nothing and *Prepare brew* was on when the brew started on the scale. *Prepare brew* is the switch that also lets pump profiles run. A flush or rinse without it gets no dose. The brew keeps the `set` dose after a reload, restart or connection drop. A brew that continues the same shot after a Bluetooth gap shows that dose, but does not add it to *Coffee ground total* again. |
| `bean` | Name of the active [bean profile](../README.md#bean-profiles) at the brew, or null |
| `recipe` | Name of the [recipe](../README.md#recipes) that was chosen at the start of the brew, or null. Brews that were saved before this field have no recipe. `recipe_modified: true` if the settings at that time were different from the recipe. |
| `recipe_id` | The id of that recipe, or null. The id stays when you rename the recipe. Brews that were saved before this field have no `recipe_id`. |
| `grind` | The *Grind setting* at the start of the brew. The field is present only if the setting had a value. If you choose a recipe without a grind setting, the value is cleared. `grind_step`: the step of the range at that time (the number of decimals that the card shows) |
| `target`, `target_source` | The [auto-stop](auto-stop.md) target in g, and `ratio` or `profile` (the exit of the last phase of the pump profile, see [Target from the pump profile](auto-stop.md#target-from-the-pump-profile)). With the auto-stop off, the two are null. If a machine switch is set but the brew had [no target](auto-stop.md#no-target), `target` is null and `target_source` is `none`. If the auto-stop cut, it is the target of the cut. If not, it is the target that the live view showed at the end of the brew (the exit of the profile, or ratio × the dose of the brew). The field records the planned target. It does not change if you correct the dose later or turn off the auto-stop after the brew. Brews saved before 0.5.0 have no target. If the last phase of the pump profile ended the shot, the stored `target` and `target_source` do not change. The profile record of the brew shows the end with `profile_end_reason: profile_end` (see [End of the profile](auto-stop.md#end-of-the-profile)). |
| `metrics` | See [Brew metrics](#brew-metrics) |
| `pressure`, `pressure_lost` | Only with a working [pressure sensor](pressure.md). `pressure` is a list of `[seconds since the brew start, bar]`: the mean of each 0.1 s, at most 1500 points. The time is negative before the start. The list is empty if the sensor gave no value. `pressure_lost` is the brew time of the last good value, only if the sensor failed in this brew. Brews without a sensor and older brews have neither field. The list of brews (`coffee_assistant/brews`) has `pressure_points` (the number of points) instead of `pressure`. |
| `switch_latency` | Seconds from the `turn_off` call of the auto-stop until the machine switch reported `off` (null without a cut). If the station could not measure the latency of a cut, the brew has `switch_latency_unknown: true`. Brews saved before 0.5.1 have neither key. |
| `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off` | Relay timing. The station stores it for each brew with a pump relay start, in each throttle mode: see [Pump control → relay timing](pump-control.md#relay-timing-stored-with-every-brew) |
| `throttle` | Record of the pump throttle and pump profile (throttle mode not `off`): see [Pump control → stored fields](pump-control.md#stored-with-every-brew) |

## Stored pour-over brew

The station stores a [pour-over](../README.md#pour-over) brew in the same list as espresso brews. It has the same `id`, `start`, `dose`, `yield`, `ratio`, `duration` and `profile`, but these fields have a different meaning:

| Field | Meaning for a pour-over brew |
|---|---|
| `dose` | The dose that the station weighed before the start, with `dose_source` `auto`. Without a weighed dose, it is the dose of the recipe or the *Dose* number, with `dose_source` `set`. |
| `yield` | The poured water, in g |
| `ratio` | Water divided by dose (a number such as 15.0 for 1 : 15) |
| `duration` | The brew time in seconds, from the end of the countdown to the end. If the first pour started during the countdown, the brew time starts at the start of the first pour. If the timer of the scale continued a run after a pause, the duration includes the pause. |
| `profile` | Points `[seconds since start, water g, flow g/s]`, a maximum of 400, 0.5 s apart |
| `method` | `pourover` (only on pour-over brews) |
| `recipe` | The name of the recipe that the brew started with. Null if only a pour-over profile was chosen. `recipe_modified: true` if ratio, temperature, bean, grind or dose were different from the recipe. |
| `recipe_id` | The id of that recipe. Null if only a pour-over profile was chosen. |
| `profile_name` | The name of the pour-over profile (only on pour-over brews). `profile` stays the weight curve, as for espresso. |
| `temperature` | The temperature in degC as it ran: the temperature of the recipe, else of the profile (display only) |
| `time_window` | `{min, max}`: the target window of the profile for the total time, in seconds |
| `pours` | One entry for each pour. See the list below this table. |

Fields of each entry in `pours`:

- `n`: the number of the pour, from 1.
- `start` and `target`: as planned. `start` is in seconds. `target` is in g of water: the share of the final water for this pour. The target of the last pour is dose × ratio.
- `flow_min` and `flow_max`: the target pace band of the pour in g/s. Null without a band. Brews that the station stored before it kept the band have no band. The card then shows an even increase.
- `actual_start`: in seconds, the first increase of a minimum of 1 g in that pour. 0.0 for the first pour.
- `end_weight`: g of water that was stable at the change to the next pour, or at the end of the brew. If a pour continues at the change, it counts with the water that was poured until then.
- `flow_mean`: g/s over the pour.

`metrics`, `target`, `target_source`, `switch_latency` and `throttle` are null. The relay fields are also null. When the station loads the brews again, `metrics` stays absent. The reason is that a pour-over brew has no auto-stop, pump or machine. A pour-over brew counts in `brew_count` and in the coffee total (with its dose) as an espresso does. The auto-stop learning and the throttle learning do not use it. The station stores espresso brews exactly as before, and they have no `method` key. The brew list and `coffee_assistant/brew` include the new fields.

## Pour-over run

This section tells how a run starts and ends. It is for developers of automations and frontends. The description for users is in the [README](../README.md#pour-over).

- **Start.** Only two things start a run: the timer of the scale or the Brew switch, as for an espresso brew. The weight never starts a run.
  - The timer starts a run only if a pour-over profile is chosen, no run is active and no espresso brew is pending.
  - The two starts begin with the [countdown](#pour-over-run) below.
  - Without a timer entity (basic mode), only the switch starts a run.
  - The Brew switch is on from the start of the countdown. Its attribute `start_source` (`switch` or `timer`) tells what started the run. The value stays the same for the run.
  - If you turn off the switch during the countdown, the station drops the countdown. It stores nothing and shows no notice. If you turn on the switch during the countdown, nothing changes.
  - With a pour-over profile chosen, the Brew switch never starts an espresso brew. This also applies while the station still records the tail of an espresso brew. Then the switch does nothing.
  - A stop or reset of the timer of the scale drops only a countdown that the timer started.
  - The two starts do not turn on the machine or the pump. Nothing in a pour-over run calls the machine switch, the pump or the auto-stop.
- **Prepare brew.** The two starts turn it on. Thus the card shows the ready view with the countdown. The same 10-minute backstop as for espresso applies, but it does not run during a run. *Prepare brew* goes off when the run ends (stored or not) or when the station drops the countdown.
- **Dose.** The detection is the same as for an espresso brew (see *Dose* above):
  - The dose is the last stable weight within `dose_min` and `dose_max`. Stable is as `stability_tolerance` and `stability_seconds` tell. The station looks for it within `dose_lookback_minutes` before the start.
  - The station reads the dose one time, at the start of the countdown. The dose belongs to one stored run. A discarded run does not use it.
  - `live_pour` has the dose as `dose` with `dose_source` `auto`.
  - The station does not find a dose above `dose_max`. The default is 40 g on a new installation. An installation that stored a smaller `dose_max` keeps it. To weigh a larger pour-over dose, increase it. The change also applies to espresso.
  - Without a weighed dose, the dose of the recipe or the *Dose* number is the guide (`dose_known` false in the result).
- **No dose.** If there is no dose to guide by, `live_pour` has `dose_missing` true in `ready`, with empty `steps` and no `total`. That is: no weighed dose, and the dose of the recipe and the *Dose* number are empty. Then the station counts nothing. The timer of the scale starts no countdown. If you turn on the Brew switch, it does not turn on and shows an error. A weighed or set dose ends this state.
- **Pours change by time**, at the `start` of each pour. The station does not rate the flow. The band of a pour (`flow_min`, `flow_max`) only gives the shape of the target ramp that a client shows.
- **Targets.** The target of a pour is its profile share × the final water. The final water is the dose × the ratio. The ratio is the ratio of the recipe, else the ratio of the profile. The dose is the weighed dose, else the *Dose* number.
- **Weight in the run.** The chart is the weight of the scale minus the level at the start, up to the stop, as for an espresso brew. The station cuts nothing and carries nothing over a decrease. Thus a lifted dripper shows as a dip, and a tare shows as a step down. The chart can show negative water.
  - The result of the run (`water`, the yield) is the highest stable weight. Stable means that the weight stayed the same for a moment.
  - These events do not change the result:
    - You remove the dripper before the stop.
    - You tare, and no more water comes.
    - A knock on the scale.
    - A reload.
    - A stopped run continues.
  - A pour that ends with the stop, or when you lift the dripper, counts with its last weight.
  - If you tare during a pour and then pour again, the result is the weight before the tare. This applies while the stable weight after the tare is not higher.
  - The same weight also ends a pour (`end_weight`), starts the next pour (`actual_start`, where the increase started) and ends the pouring (`pour_end`). It also decides "no water" and the discard by `min_yield`. The flow comes from the scale.
- **Pouring finished (`pour_end`).** This occurs in the last pour, when these conditions are true:
  - Water flowed and then stopped (1 s without flow). For sources that write only on a change, the station measures this second with the clock.
  - The water is within 3 g of the final target.
- **End:** the run ends with one of these reasons:
  - `finish`: Done on the card, or `coffee_assistant/pourover/finish`.
  - `switch`: Brew switch off.
  - `timer`: the timer of the scale stopped after it ran.
  - `lost`: the connection to the scale was gone for 60 s, and after a reload. With a scale integration also when the scale stays connected but sends no samples for 60 s.
  - `timeout`: 1 hour.

  A connection loss shorter than 60 s does not end the run. The clock continues and the run continues. In [basic mode](#basic-mode), silence does not end a run, because a weight entity can write nothing while the weight is stable (the drawdown). The run ends as `lost` when the weight entity is `unavailable`, `unknown` or not a number for 60 s.
- **Not stored:** runs shorter than `min_duration` (`too_short`) or with less water than `min_yield` (`low_yield`). These are the options of the espresso, see *Discarded runs* above (default 5 s and 5 g). If no water came at all (a countdown run that stopped before the first pour), the station drops the run without `discarded`.
- **Countdown.** The two starts give 5 seconds to get ready. This applies in phase `ready` or `dose`, or when a result shows (a new start replaces the result), and only with a dose to guide by. During the countdown, `countdown` is true, `countdown_left` counts down and `countdown_total` is 5.
  - A timer that already runs when Home Assistant starts is not a start.
  - The countdown ends when it gets to 0, when a pour starts, or when the station drops it. The station drops it when you turn off the Brew switch, or when the timer stops or resets and the timer started the countdown.
  - When the countdown gets to 0, the brew time starts. `phase` becomes `running`, `elapsed` starts at 0 and pour 1 is due. Its `actual_start` stays null until water comes. Then it tells how late the pour started. The delay is `actual_start` minus its `start`.
  - **From the start, each increase of the weight is water**, in the countdown and after it. An increase that stays ends the countdown, and the brew time starts where the weight left its level. The station never takes an increase for more coffee, because you weigh the dose before the start.
  - A weight that goes up and back immediately (the knock of the timer button, a tap) is not an increase. It does not end the countdown and does not count as water.
  - A smaller increase that stays is also water, counted from the end of the countdown.
  - A brew without water ends when you stop the timer or clear the selection of the recipe. If too little water came, it ends 5 minutes after time 0 (`timeout`). The station does not store it.
  - A reload during the countdown keeps the countdown, and the clock continues.
  - An unavailable timer is not a start and not a stop.
- **Pause and resume.** As for an espresso brew (see *Pause and resume* under [Brew detection](#brew-detection)): the timer of the scale can stop a run and continue within 5 minutes without a reset. Then the same run continues, and the station updates its stored brew in place. Differences for pour-over:
  - A run that continues has no countdown.
  - These runs cannot continue:
    - a run that you ended manually (Done, Brew switch off),
    - a run that the Brew switch started,
    - a lost run (no samples for 60 s),
    - a run without water.
  - After a reload or a lost connection, a run can continue only when the scale reports its timer as stopped (not reset) again.
- **Reload or restart during a run:** the station saves the running session when it unloads. The next instance continues the session, and the time since the unload counts as a lost connection. The brew gets the bean, grind, recipe and profile of the start of the run.

## Event `coffee_assistant_brew_completed`

The event fires when the station saves a brew. It fires again with `updated: true` when a brew that continued replaces its earlier version. Data: `entry_id`, `device_id`, `brew_id`, `start`, `dose`, `dose_source`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `recipe_modified`, `method` (`espresso` or `pourover`), `profile` (the name of the pour-over profile, null for espresso), `temperature` (null for espresso), `time_window` (null for espresso), `pours` (null for espresso), `grind` (null when not set), `grind_step` (null when not set), `target`, `target_source`, `metrics`, `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off`, `throttle` and `updated`. The pour-over fields (`temperature`, `time_window`, `pours` and `profile`) are always present. For their meaning, and for the meaning of `yield`, `ratio` and `duration` in a pour-over brew, see [Stored pour-over brew](#stored-pour-over-brew). If you delete a brew or correct its dose, no brew-completed event fires.

## Websocket API

The websocket API is for your own frontends. All commands accept an optional `entry_id` or `device_id`. With a single scale, you can omit the two.

| Command | Result |
|---|---|
| `coffee_assistant/brews` | Brew summaries (no profiles), newest first. Each summary has `bean`, `target`, `target_source`, `metrics` and `learned` (true: its sample is in the auto-stop learning journal). With a working [pressure sensor](pressure.md), the answer has `pressure: {"max_pressure": bar}` (the axis of the card) and each summary has `pressure_points`. |
| `coffee_assistant/brew` | One brew with its profile, `bean`, `metrics` and `learned` (`brew_id`, default newest) |
| `coffee_assistant/subscribe_brews` | Event with the newest brew summary each time the station saves a brew or you correct the dose of a brew |
| `coffee_assistant/subscribe_live` | Live data of the running brew (below) |
| `coffee_assistant/recipes` | The recipes of the scale. Fields:<br>• `recipes`: each with `id`, `name`, `bean`, `bean_name`, `profile` (id), `profile_label`, `profile_name`, `ratio` (also stored for a profile whose last phase ends the shot, but ignored for it), `params`, `grind` (null: none), `dose` (null: none), `uses` (how many brews were started with the recipe, 0 if none) and `last_used` (the start of the latest of these brews as an ISO time, null if none).<br>• `active`: the id of the chosen recipe, or null.<br>• `modified_fields`: can contain `grind`, `dose`, `ratio` and `temperature` (for a recipe of the chosen pour-over profile), and `target_ratio` (when an espresso recipe is chosen, a pour-over profile is the brew profile, and the global target ratio is different).<br>• `current`: the current settings in the same form, as *save* would store them. Its `ratio` is null when the active profile ends the shot itself. `grind` is null while it has no value.<br>• `grind_config`: `min`, `max`, `step` from the options.<br>• `dose_config`: the dose range from the options, step 0.5.<br>• `param_entities` and `param_info`: for each own profile id, the `phase` name and `field` of its settings.<br>Pour-over additions:<br>• Each entry has `method` (`espresso` or `pourover`: the kind of its profile) and `temperature` (the own value of the recipe, or null).<br>• A recipe whose profile is a pour-over profile also has `pourover`: `ratio` and `temperature` as the recipe runs them (its own value, else the default of the profile). Then `profile` is the id of the pour-over profile, `profile_label` is the option in the *Brew profile* select and `profile_name` is its name. `params` is `{}`, and `ratio` is the own value of the recipe, or null (no own value).<br>Top level:<br>• `method`: the kind of the current brew profile.<br>• `pourover_profiles`: each pour-over profile with `id`, `name`, `builtin`, `ratio`, `temperature`, `time_min`, `time_max`, `pours` (each `start`, `share`, optional `flow_min` / `flow_max`).<br>• `pourover_running`: `ratio` and `temperature` of the chosen pour-over profile as it runs, also without a recipe. Else null.<br>• `pourover_limits`: `ratio`, `temperature` with `min` / `max` / `step`, `time`, `pours`, `flow_max`, `name_max`. There is no dose limit, because the profile has no dose.<br>• `beans`: `id`, `name` of each bean of the station, in the sequence of the bean select.<br>• `uses` and `last_used` are a lifetime count per recipe. The recipe keeps its count when you rename it, and the count stays when old brews leave the history of 200 brews. Each new brew with a recipe adds 1, also a brew that started with a changed recipe. A brew that continues after a pause does not add again. When you delete a brew, the count of its recipe goes down by 1 (not below 0). If the deleted brew was the latest use, `last_used` becomes the start of the latest brew of that recipe that is still stored (null at 0 uses). When you delete a recipe, its count is gone. The first time the station starts with this version, it sets the counts from the stored brews. A brew with a `recipe_id` counts for that recipe. A brew without it counts for the recipe that has the name of the brew now. A brew of a deleted recipe counts for no recipe. The station keeps the counts in the recipe store as `usage`. An older version ignores them and drops them at its next save. The newer version then sets them again from the stored brews. See [Going back to 1.2.0a5](upgrading.md#going-back-to-120a5).<br>Delete edge cases: (1) You delete an old brew that has no `recipe_id` (stored before 1.2.0a6) after you renamed its recipe. The brew counts for a recipe by its name now, and no recipe has the old name. Nothing is subtracted. (2) You delete a recipe and make a new recipe with the same name. A brew without `recipe_id` that has this name counts for the new recipe. Deleting such a brew subtracts 1 from the new recipe. A brew with the `recipe_id` of the deleted recipe counts for no recipe. (3) If no stored brew of the recipe is left, `last_used` stays at the start of the deleted brew. This can happen because the count can be higher than the stored brews.<br>For a pour-over profile, `current` has `method`, `profile`, `ratio` and `temperature`.<br>The command accepts `entity_id` as `profile` does, and an optional `language` for the names of built-in profiles. |
| `coffee_assistant/recipe/set_param` | Sets an adjustable value of the chosen recipe. Parameters: `key` from `param_details` of `profile`, `value` a number, and `entity_id` or `entry_id` / `device_id` as for `profile`.<br>• The recipe runs with the value from the next brew. A running brew does not change. *save recipe* stores the value.<br>• The command rounds the value to two decimals. It compares the value with `min` / `max` of its `param_details` entry (flow minimum 0.1, duration minimum 0.5). A value that is equal to the stored value of the recipe does not mark the recipe as modified.<br>• Result: `entry_id`, `key`, `value` (as set), `modified_fields`.<br>• Errors: the `code` and the `message` are the translation key. Translate it on the client with `translation_key` and `translation_placeholders` of the error. `recipe_param_no_recipe` (no recipe chosen), `recipe_param_profile` (the recipe is for a profile that is not the active profile), `recipe_param_unknown` (not an adjustable value of the active own profile. Built-ins have no adjustable values.), `recipe_param_value` (not a number), `recipe_param_range` (outside `min` / `max`).<br>• With a pour-over profile chosen (and a recipe for that profile), `key` is `ratio` (10 to 20, steps of 0.5) or `temperature` (70 to 100, steps of 1). `value` must be on the step grid. The command does not accept other values and does not round them. Each other key gives `recipe_param_unknown`. With an espresso recipe, `ratio` and `temperature` are unknown keys. Further errors: `recipe_param_step`. |
| `coffee_assistant/pourover_profile/list` | The pour-over profiles (built-in profiles first) and the `limits`. Each profile has `id`, `name`, `builtin`, `revision`, `ratio`, `temperature`, `time_min`, `time_max`, `pours` (each `start` (s), `share` (0 to 1, the last is 1), optional `flow_min` / `flow_max` (g/s)). |
| `coffee_assistant/pourover_profile/save` | Creates an own profile (without `profile_id`) or changes it. Fields:<br>• `name`<br>• `ratio`: 10 to 20, steps of 0.5<br>• `temperature`: 70 to 100, steps of 1<br>• `time_min` and `time_max`: in s, `time_min` below `time_max`<br>• `pours`: 1 to 10. The first `start` is 0, and the starts increase. The `share`s increase strictly (each is higher than the one before), and the last is exactly 1. Optional `flow_min` / `flow_max`: above 0 and up to 50, `flow_min` below `flow_max`.<br>• An optional `revision` (from `list`): if the profile changed after that revision, the command does not save (`pour_profile_revision_conflict`).<br>Result: `created` and `profile`. A wrong value gives a translated error (`pour_profile_number`, `_range`, `_step`, `_count`, `_first_start`, `_start_order`, `_share_range`, `_share_order`, `_share_last`, `_flow`, `_window`, `_unknown_field`, `_name_empty`, `_name_too_long`, `_name_reserved`, `_name_taken`, `_unknown`, `_builtin`, `_revision_conflict`). Then the command saves nothing. |
| `coffee_assistant/pourover_profile/rename` | Renames an own profile (`profile`, `name`). Recipes that use the profile continue to use it. The id does not change. |
| `coffee_assistant/pourover_profile/duplicate` | Stores a copy of a profile (also a built-in profile) under a free name ("… (copy)", "… (copy 2)", in the language of the request) and returns the copy |
| `coffee_assistant/pourover_profile/delete` | Deletes an own profile (`profile`). The command does not accept a built-in profile or a profile that recipes use (`pour_profile_in_use`, with the names of the recipes). |
| `coffee_assistant/pourover/finish` | Ends the running pour-over as "Done" (`entity_id` or `entry_id` / `device_id`). Result: `entry_id` and `brew_id`. `brew_id` is null if the station did not store the run, because it was too short or had too little water. Error `pour_not_running` when no pour-over runs. |
| `coffee_assistant/profile` | The definition of a pump profile (for the [profile preview](card.md#profile-preview-tile-feature)). Fields:<br>• `profile`: `label` (the id of a built-in), `name` (for persons, built-ins in `language`), `revision`, `builtin`, `standard` (the built-in Standard), `throttle` = `target_time` for Target time, `phases` with `name` (built-ins translated), `key` (the stored name), `duration` (the time exit, or 600 as the limit if `time_exit` is false), `time_exit` (false: the phase has no time exit), `power` (profile %) or `flow`, `pause` (true for a pause, pump off, then `power` is 0), `transition`, `transition_duration`, `targets`. Also `stop_exits`: the `gte` weight/ratio exits of the last phase that end the shot, each with `type` and `value`, `[]` for none. Also `manual_stop`: `true` for an own profile without such exits, which you stop manually (no auto-stop target, no target ratio).<br>• `pump_min` (replaces `floor`): the *Pump minimum*, physical %, 0 = not measured.<br>• `full_flow`: the *Flow at 100 %* setting in g/s, or null.<br>• `model_min`: the power (physical %) at which the pump model has no flow. It is the *Pump minimum*, or lower with a measured *Flow at pump minimum*.<br>• `pump_min_entity` (replaces `floor_entity`), `target_time_entity`, `standard_power_entity`, `ratio_entity` (the target ratio number).<br>• `pump_controllable`: mode `throttle` and a usable pump power entity.<br>• `auto_stop_target`: a machine switch and a target ratio or yield, or the `stop_exits` of the profile.<br>• `params`: the settings of the profile that a recipe stores. `stop_param_keys`: the settings that hold the value of a stop exit. `param_entities`: their numbers.<br>• `param_details`: the adjustable values of an own profile in the sequence of the phases, `[]` for a built-in. Each has `key`, `phase` (index), `phase_key` (stored name), `phase_name` (for persons, in `language`), `field` (`power`, `flow`, `duration` or `target`), for an exit `target_type` and `target_index`, `unit`, `min`, `max`, `step`, `value` (as it runs), `definition_value`, `recipe_value` (the stored value of the chosen recipe, else null), `stop` (it is the value of a stop exit) and `modified` (`value` is different from `recipe_value`).<br>• `recipe`: `id` and `name` of the chosen recipe if the recipe is for this profile. Else null, and the values are read-only. `recipe` is not null when the chosen recipe belongs to the requested profile. You can set its values with `recipe/set_param` only if that profile is also the active profile.<br>The definition shows the profile as it runs with those settings (for example the flow target of Allongé).<br>Parameters: the active profile, or `label` (an id, an old German label or an imported label). Optional `language` (for example `en-GB`, `de`, default: the language of the server). The command also accepts `entity_id` (any entity of the scale, for example the profile select) instead of `entry_id`/`device_id`. |

**Profile editor.** These commands also accept `entity_id` (any entity of the scale) and an optional `language`. `profile` is the id (or label) of a profile. A draft is a profile definition in the [profile format](pump-control.md#profile-format).

| Command | Result |
|---|---|
| `coffee_assistant/profile/list` | `profiles` (each `id`, `label`, `name`, `builtin`, `revision`), built-ins first, and `active` (the id of the active profile) |
| `coffee_assistant/profile/get` | One profile for the editor (`profile`). Fields:<br>• `id`, `label`, `name`, `builtin`, `revision`<br>• `draft`: its definition. Built-ins have names in `language`.<br>• `recipes`: names of the recipes that use it<br>• `preview`: as `profile` of `coffee_assistant/profile`<br>• `pump_min` (was `floor`), `full_flow`, `model_min` (as in `coffee_assistant/profile`)<br>• `auto_stop_target`: for this profile, with its own stop exits<br>• `stop_switch`: a machine switch is configured<br>• `limits`, `copyable` (false for Target time)<br>• `recipe_overrides`: the values of the chosen recipe that run instead of the stored values of this own profile. `recipe` (its name) and `values`, each `key`, `phase`, `field`, `value`. Null without such values. |
| `coffee_assistant/profile/validate` | Each problem of a draft (`profile`, and `profile_id` of the profile that the draft came from): `valid` and `errors`. Each error has `path` (for example `phases[2].duration`, `x_params[0].field`, `label`), `code` (`required`, `number`, `range`, `choice`, `type`, `too_long`, `too_many`, `too_few`, `reserved`, `taken`, `stage2`, `param`, `invalid`), `params` (for example `min`, `max`) and an English `message`. The label of a different profile is `taken`. The label of a built-in is `reserved`. Here, phase names have a maximum of 40 characters. |
| `coffee_assistant/profile/preview` | The curve of a draft that is not saved (`profile`): `profile` in the shape of `profile` of `coffee_assistant/profile` (null while a phase has a problem), `valid`, `errors`, `pump_min` (was `floor`), `full_flow`, `model_min` (as in `coffee_assistant/profile`), `auto_stop_target`, `stop_switch`. Name and `x_params` have no effect on it. Optional `profile_id`: if it names a built-in, the preview shows the draft as that built-in (stops at the target ratio, `manual_stop: false`). If not, the preview shows it as an own profile. |
| `coffee_assistant/profile/save` | Stores a draft (`profile`).<br>• With `profile_id` and the `revision` that the draft came from, the draft replaces that own profile. Error `revision_conflict` if the profile changed after that revision. Error `profile_builtin` for a built-in.<br>• Without `profile_id` (missing or null), the draft becomes a new profile (*New* in the editor). The command does not accept a draft without a phase (error `phases`/`too_few`).<br>Result: `saved: true` and the fields of `get`, or `saved: false` with `errors`. New `x_params` entries without `key` get a `key`. |
| `coffee_assistant/profile/duplicate` | Stores a copy of a profile (`profile`, built-in or own) under a free label ("… (copy)", "… (copy 2)", the word in `language`). It returns the copy as `get` does. You cannot copy Target time (error `profile_not_copyable`).<br>• The copy of a built-in gets a `ratio` `gte` exit at the ratio of the original in its last phase. `x_params` lists this exit.<br>• This is the ratio that the built-in would stop at if you chose it now. For the active profile, it is the ratio in use, also after you changed it manually while a recipe was chosen. For a different profile, it is the ratio of the chosen recipe if that recipe uses this built-in. If not, it is the target ratio. At 0, there is no exit, and you stop the copy manually.<br>• The copy of an own profile is identical. |
| `coffee_assistant/profile/delete` | Deletes an own profile (`profile`): `deleted`, `active`. Error `profile_in_recipe` (message: the names of the recipes) while a recipe uses it. Error `profile_builtin` for a built-in. |

`subscribe_live` events (`type` field):

- `live_start`: `start`, `start_ts`, `dose` (the dose that this brew will get, or null), `points` (all data recorded until now, so that a client that subscribes during a brew can show the full curve), plus the current values.
- `live_points`: only the new `points` since the last event, a maximum of one event every 0.25 s, plus the current values.
  - `replace_from`: usually `null`. After the station put [held-back data](#brew-detection) back in place, it is a number (seconds since start). Then remove your points with `t >= replace_from` and add `points` at the end.
  - Clients that ignore the field continue to operate. Apart from this, points that the station sent never change.
- With a working [pressure sensor](pressure.md), `live_start` and `live_points` also have `pressure_points` (`[seconds, bar]`, each 0.1 s, ascending, without duplicates; `live_start` has all points so far, `live_points` only the new ones). `live_start` has `max_pressure`. Each event with current values has `pressure` (bar now, null while there is no value) and `pressure_lost` (the brew time of the last good value after a failure, else null). Without a sensor, none of these keys is present.
- **Delta format (1.2.0a3).** `live_start` has `live_format: 2`. The station sends only what changed:
  - `power_points`: the new points `[t, %]` of the pump power since the last event (profile time). `power_reset: true` means: drop your list and take `power_points` as the whole list. `live_start` always has it, also for a client that subscribes during a brew. A `live_points` event has it only if the station thinned the trace or moved its time offset.
  - `flow_phases` and `pressure_phases`: whole lists, only when they changed (and in `live_start`). If the key is absent, keep your list.
  - `open_point`: `[t, weight, flow]` of the 0.25 s step that is not closed yet, or null. It is provisional. Each event replaces it. Draw it as the last point after `points`. When the step closes, its end point comes in `points`.
  - `throttle` has the other fields, without `power`, `flow_phases` and `pressure_phases` (before 1.2.0a3 it had them). In `live_points`, the keys `throttle`, `target`, `target_source`, `timer`, `phase`, `stop`, `cut` and `pressure_lost` are absent when they did not change. Absent means: keep the last value. `replace_from` is absent when it is null.
- `live_end`: `brew_id` and `brew` (summary) if the station saved the brew. If not, `reason` (`too_short`, `low_yield`, `no_samples`, `unloaded`) and `detail`. `reason` is `ended` without `detail` when the live brew ended without its own result (for example a parked brew that a different run continued).
- `live_idle`: sent one time on subscribe when no brew runs.
- `live_ready`: `ready` (true/false, the state of the Prepare brew switch), `dose` (the dose that the next brew would get, or null) and `target` / `target_source` (its auto-stop target, or null with the auto-stop off). `dose` and `target` are null while `ready` is false.
  - The station sends it on subscribe immediately after `live_start` / `live_idle`.
  - It sends it again each time the switch, the dose or the target changes.
  - When a brew ends, `ready: false` comes immediately before `live_end`.

- `live_pour`: the state of a pour-over, in the same subscription. A pour-over run sends no `live_start`, `live_points` or `live_end`.
  - **When the station sends it:** on subscribe while a pour-over profile is chosen, immediately on a change of `phase`, and at the start and the end of the countdown. Else a maximum of one event every 0.25 s while the state changes. When a pour-over profile is no longer chosen, it sends `{"type": "live_pour", "phase": "idle"}` one time.
  - **Always present when not idle:**
    - `phase`: `ready`, `dose`, `running`, `done`. The countdown below keeps `ready` / `dose`.
    - `recipe`: the name of the recipe, or null.
    - `profile_name` and `profile_id`: the pour-over profile.
    - `temperature`, `ratio`, `time_window` (`min`, `max`).
    - `ref_dose`: the reference dose. `ref_dose_source`: its source. `recipe` is the dose of the chosen recipe. `setting` is the *Dose* number. `range` is the middle of the dose range of the options, which is no dose to guide by. Null when unknown.
    - `dose_missing`: true while no dose is known, that is, in the `ready` phase. See *No dose*.
    - `weight`, `signal` (samples arrive).
    - `countdown`: true while the 5-second countdown counts, before the first pour. The countdown starts with the timer of the scale or the Brew switch. Only in `ready` and `dose`.
    - `countdown_left`: seconds left, one decimal. Null when `countdown` is false.
    - `countdown_total`: 5 while `countdown` is true, else null.
    - `discarded`: `too_short` / `low_yield`, one time after a run that the station did not store.
    - `brew_id`, `bean` (name or null).
    - `grind` and `grind_step`: null when no grind setting has a value. While a run runs, the values from the start of the run.
  - **Curve:** while `running`, the snapshot for a new subscriber also has `profile`. That is the curve until now as `[seconds, water g, flow g/s]` points, a maximum of 400. The first `running` message of a run also has it. Later messages have only `point`.
  - **In `ready` and `dose`:**
    - `dose`: g, weighed on the scale. Null when there is no weighed dose.
    - `dose_source`: `auto` or null.
    - `total`: the end weight, g.
    - `steps`: each with `n`, `start`, `target` (scaled to the dose), `flow_min`, `flow_max`, `last`, `state`.
  - **While `running` and `done`:**
    - `steps`: when a pour started, also with `actual_start`, `end_weight` and `flow_mean`. `actual_start` is the second when the water of the pour started. It is null until water comes. After a countdown, the run starts at 0:00 with `actual_start` of pour 1 null. `state` is `pending`, `current` or `done`. In `done`, each step is `done`.
    - `dose`, `dose_known`, `total`, `elapsed`, `water`.
    - `pours`: the number of pours.
    - `flow`. In `done`, it is null.
  - **Only while `running`:**
    - `pour`: the current pour, from 1.
    - `target`, `deviation` (water minus target, positive is over), `progress` (0 to 1), `pour_start`.
    - `next_in`: seconds to the next pour, null in the last pour.
    - `pour_end`: true when the pouring finished: last pour, no flow for 1 s, not more than 3 g below the final target.
    - `flow_min`, `flow_max`: the flow range of the current pour.
    - `point`: `[seconds, water g, flow g/s]`, the newest point of the curve, or null. The card adds it to its curve.
  - **Only in `done`:** `end_reason` (`finish`, `switch`, `timer`, `lost`, `timeout`) and `window_state` (`under`, `within`, `over`).
  - **No water:** the station does not store a run that never got water (stopped with the timer, or `timeout` after 5 minutes). Such a run sends no `done`. The phase goes back to `ready`, without `discarded`.

Points are `[seconds since start, weight g, flow g/s]`. Current values:

| Key | Meaning |
|---|---|
| `weight`, `flow`, `timer` | Latest values from the scale |
| `elapsed` | Seconds. Stops at the auto-stop cut, else at the timer stop. |
| `phase` | `brewing`, `tail`, `parked` (the station waits for a new connection) |
| `stop` | Seconds at the timer stop, or null |
| `cut` | Seconds at the auto-stop cut, or null |
| `target`, `target_source` | The brew's auto-stop target, or null with the auto-stop off |
| `throttle` | Live pump throttle / pump profile data (`profile`, the current `phase`, the power trace, `pump`: a pump power entity is set up, `controlled`: the pump is controlled), or null |
