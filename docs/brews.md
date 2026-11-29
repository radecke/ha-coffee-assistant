# Brew detection, brew data and the websocket API

Reference for [Coffee Assistant for Home Assistant](../README.md). The README has the overview; this page has the exact rules.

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

A brew starts with the **scale's own timer** or with the station's [Brew switch](#brew-switch) and ends when the timer stops, the switch is turned off or the auto-stop cuts.

- **Start and end.** A brew starts when the timer starts and ends when it stops, plus a short capture tail (`tail_seconds`, default 3 s).
  - With the [auto-stop](auto-stop.md) the tail is extra weighing *after the weight is calm*, before the integration stops the timer.
  - Without it (timer stopped by hand or by the scale) recording goes on for `tail_seconds` after the stop, but the paused scale sends no weight, so drops after the stop are not counted: stop the timer once the drips are in.
- **Discarded runs.** Runs shorter than `min_duration` (5 s) or with less than `min_yield` (5 g) are not saved. Resetting the timer without a run is not a brew.
- **Dose** = the last stable weight between `dose_min` and `dose_max` (12–25 g), stable within ±`stability_tolerance` (0.3 g) for at least `stability_seconds` (3 s), seen within `dose_lookback_minutes` (30 min) before the brew. Each weighed dose is used for one saved brew only; a discarded run (e.g. a purge) does not use it up. Without such a plateau the brew takes the dose set in the number *Dose* (the value at the brew's start; a weighed dose found for the brew later replaces it), and without one dose and ratio stay unknown.
- **Yield** = the last weight recorded (with the auto-stop: at the end of the extra weighing after the weight is calm). If the cup is lifted after the timer stop (weight drops by more than 5 g or below zero), the yield is the last weight before the drop, even if the lift comes before the stop was noticed.
- **Ratio** = yield / dose.
- **Connection drops** during a brew do not split it. The brew waits for the scale to reconnect and continues if the scale's timer is still running from the same start.
  - If the timer was reset meanwhile, or the scale is not back within 30 s, the brew is saved with the data up to the drop; if the same timer turns up later (still running, or stopped at a higher count), that brew is updated.
  - If the timer stopped while the link was down, the first weight after the reconnect counts as the yield (unless the cup was already lifted).
  - A link that goes silent before the drop is reported is treated the same way, not as a timer stop.
  - When Home Assistant connects while the timer is already running, the brew starts at the timer's start.
  - A reload of the integration or a Home Assistant restart mid-brew (or during a pause) hands the brew to the new instance. **Exception:** in [basic mode](#basic-mode) a brew started by the timer entity (not by the Brew switch) is split by a reload or restart: the part before and the part after are saved as two brews, and the auto-stop does not stop the second part automatically. A brew started with the Brew switch is handed over.
- **Held-back data**. If Home Assistant or the connection to the scale stalls for a moment, the scale's readings arrive late and all at once. The integration puts them back at the time the scale took them (to within about a second), so the saved profile, its [metrics](#brew-metrics) and the live curve show no gap or jump. The [auto-stop](auto-stop.md#learning) does not learn from a shot whose stop fell on such late data.
- **Pause and resume** (e.g. pour-over): if the timer is stopped and later counts on from where it stopped (not reset to 0) within 5 minutes, it is the same brew. The saved brew is updated in place (same id and brew count; the coffee total only grows if a larger dose is weighed when resuming) and `coffee_assistant_brew_completed` fires again with `updated: true`. Resetting the timer ends that possibility, and so does lifting the cup or weighing a new dose during the pause: a timer that then counts on from its stop value is a new brew.

All thresholds in brackets are the defaults; change them under **Settings → Devices & services → Coffee Assistant → Configure → Brew detection and machine switch**. Each option has an explanation in the form.

## Brew switch

Every station has a switch **Brew** (`switch.<station>_brew`). It is on while a brew runs, however the brew was started: by the scale's timer or by the switch itself. Its attribute `start_source` is `switch` or `timer`.

- **Turn on:** a brew starts now (in addition to the scale's timer) and, if a machine switch is set up, the machine switch is turned on. Without a timer on the scale, for example in basic mode without a timer entity, this is the only way to start a brew. If a brew is already running, nothing happens.
- **Only with a scale that delivers weight:** without weight there is no yield and nothing can end the brew, so turning the switch on fails with an error when the scale is not connected or has sent no weight in the last few seconds (in basic mode: the weight sensor does not show a number in a mass unit right now). The switch stays off and the machine switch is not turned on. Nothing is waited for: wake the scale and try again. A scale whose timer is paused (DiFluid sends no weight then) counts as silent too: reset the scale's timer, then try again.
- **Turn off by hand:** the same as a stop: the machine switch is turned off and the brew ends after the drips are captured.
- **Auto-stop at the target:** the brew ends and the switch turns itself off.
- **Failed start:** if the machine switch cannot be turned on (error or no answer in time), the brew is ended again (a very short run is discarded), the machine switch is turned **off** again so the machine does not run without a brew, and the switch reports an error.
- A brew started with the switch ignores the scale's timer until it ends: a timer that starts or stops meanwhile neither starts a second brew nor ends this one.
- **Restart or reload mid-brew:** a brew started with the switch is handed to the new instance like any other brew. It goes on when the scale sends weight again, and the auto-stop still cuts it at the target.
- **A brew that ends without a cut:** if a brew started with the switch ends in any other way than the auto-stop cutting it (for example the scale was lost for too long), the machine switch is turned off, so the machine does not keep running.

The [brew card](card.md#brew-button) shows the same control as a button.

## Basic mode

A station without a scale integration reads the scale from entities: a weight sensor (required), optionally a flow sensor, a tare button and a timer (a binary sensor that is on while the scale's timer runs). What differs from a station with a scale integration:

- Weight and flow arrive as often as the entities update, not frame by frame. The flow comes from the flow sensor when it reports mass per second (g/s, kg/s, oz/s, ...); otherwise it is derived from the weight.
- The timer entity is optional; it starts and ends brews like the scale's own timer. Without it only the [Brew switch](#brew-switch) starts a brew. A timer entity that is off or unavailable is treated like a paused scale timer: if it comes back within a few minutes the brew continues, after a longer break the next start is a new brew.
- The station cannot stop a scale's timer. The auto-stop still switches the machine off and ends the brew at the cut, even if the timer entity keeps running; that timer then starts no new brew. A brew that was not cut by the auto-stop ends when the timer entity goes off. **Limit:** while that timer entity keeps running after the auto-stop (also if it goes `unavailable` and comes back, or Home Assistant restarts meanwhile), no further shot is recorded from it. The next shot is captured only after the timer entity went off and on again, or when you use the Brew switch. As such a further shot is not recorded, the auto-stop does not stop it either. The same holds when a brew started by the timer entity was ended with the Brew switch while the timer entity keeps running. The station keeps the state "this run belongs to an ended brew" in its store, not at the entity: if you change the timer entity in the options, the new entity counts as that run until it has been `off` once (the first `off` releases it), and if you remove the timer entity the state stays until a timer entity that was `off` once is set again.
- The weight sensor must have a mass unit (g, kg, oz, ...). The setup refuses a sensor with another unit.
- The dose is detected from the weight readings before the brew. A weight sensor that only writes a new state when the value changes sends too few readings for that: set the number *Dose* yourself.
- The station's **Tare** button works when you choose a tare button entity for the scale (see [Tare button](#tare-button)).
- Weight in ounces is converted to grams. `unavailable`, `unknown` and values that are not a weight are never used as a weight; an `unavailable` weight sensor counts as a lost connection.
- The auto-stop is less precise than with a scale integration, and the card says so.

## Tare button

A station has a button **Tare** (`button.<station>_tare`) that tares the scale. It is available when the scale can tare: a scale integration that offers it, or, in basic mode, a tare button entity chosen in the setup. Without it the button is unavailable, and in basic mode it is also unavailable while the tare button entity itself is unavailable.

The scale integration's own tare button is a different entity. If you name the station like the scale (for example *Microbalance*, as recommended in the [upgrade guide](upgrading.md)), the scale keeps `button.microbalance_tare` and the station's button becomes `button.microbalance_tare_2`, because the ID is taken. Rename the entity in its settings if you want another ID.

## Brew entities

| Entity | Description |
|---|---|
| Last dose / Last yield | Grams, from the latest brew |
| Brew ratio | Yield / dose of the latest brew |
| Brew duration | Seconds from timer start to timer stop (a paused and resumed brew includes the pause); with the auto-stop up to the cut (pump off), not to the timer stop after the drips |
| Brew count | Total number of brews (total increasing) |
| Coffee ground total | Sum of all known doses in grams (total increasing); a dose set in the number *Dose* counts too — only for brews that started with *Prepare brew* on, so flushes and rinses add nothing — and a smaller dose later (weighed or corrected) does not lower the sum |
| Dose correction | Number, 1–60 g: sets the dose of the latest brew manually; the ratio is recomputed. Correcting a dose down and up again does not add to the coffee total twice. |
| Brew | Switch: on while a brew runs, however it was started; turning it on or off starts or ends a brew, see [Brew switch](#brew-switch) |
| Tare | Button: tares the scale, see [Tare button](#tare-button) |
| Prepare brew | Switch: a brew is about to start. The [card](card.md#ready-mode) shows an empty live chart, and [pump profiles](pump-control.md#prepare-brew-gate) run only if it is on at the pump relay start. Available while the scale is off. Turns itself off when the brew ends (saved or discarded) or after 10 minutes without a brew starting. Starts off after a restart. |

These entities keep their values while the scale is off. The last 20 brews, including their flow profiles, are stored in Home Assistant.

`brew_count` and `coffee_total` are *total increasing* sensors: Home Assistant's long-term statistics read a decrease as a meter reset. Deleting a brew therefore does not reduce them; they count every brew made.

## Brew metrics

Every saved brew gets `metrics`, computed from its stored profile:

| Key | Meaning |
|---|---|
| `first_drop` | Seconds from the timer start to the first drop: the weight is at least 1.5 g above the baseline and stays there for 1 s (the profile must show that second). Baseline: the median weight of the first second, at most 0; if it is above 1.5 g (cup not tared) there is no `first_drop`. Pump vibration moves an empty cup by 0.1–1.0 g, which does not count. |
| `peak_flow` | Highest flow in g/s |
| `mean_flow` | Mean flow in g/s in the main phase: weight gained ÷ time between 20 % and 90 % of the final weight (the ramp of the first drops and the end of the shot left out) |
| `flow_cv` | Variation of the flow in the main phase: standard deviation ÷ mean (0.15 = ±15 %) |

The flow is the one the brew card draws by default (`flow_smoothing: 3`): the weight made monotone (a drop is ignored), then the slope over the preceding 3 s. A value that cannot be computed (no drop, too little in the cup) is null.

## Stored brew

Each stored brew has `id`, `start`, `dose`, `yield`, `ratio`, `duration`, the flow `profile` (points `[seconds since start, weight g, flow g/s]`, one per 0.25 s), and:

| Field | Meaning |
|---|---|
| `dose_source` | Where `dose` comes from: `auto` (weighed on the scale before the brew), `set` (the number *Dose*, used when nothing was weighed and *Prepare brew* was on when the brew started on the scale — the switch that also lets pump profiles run; a flush or rinse without it gets no dose; kept for the brew across a reload, restart or connection drop; a brew that carries on the same shot after a Bluetooth gap shows that dose but does not add it to *Coffee ground total* again), `manual` (corrected afterwards with *Dose correction*), or null (no dose) |
| `bean` | Name of the active [bean profile](../README.md#bean-profiles) at the brew, or null |
| `recipe` | Name of the [recipe](../README.md#recipes) chosen at the brew's start, or null (brews saved before have none). `recipe_modified: true` when the settings differed from it then |
| `grind` | The *Grind setting* at the brew's start; only present when it was set (choosing a recipe without one clears it). `grind_step`: the range's step then (how many decimals the card shows) |
| `target`, `target_source` | The [auto-stop](auto-stop.md) target in g and `ratio` or `profile` (the last phase's exit of the pump profile, see [Target from the pump profile](auto-stop.md#target-from-the-pump-profile)). Both null with the auto-stop off; `target` null and `target_source` `none` when a machine switch is set but the brew had [no target](auto-stop.md#no-target). The target it cut at if it fired, otherwise the target shown live (the profile's exit or ratio × the brew's dose, at the end of the brew). It records what was aimed at: it stays when the dose is corrected later or the auto-stop is turned off afterwards. Brews saved before 0.5.0 have none. |
| `metrics` | See [Brew metrics](#brew-metrics) |
| `switch_latency` | Seconds from the auto-stop's `turn_off` call until the machine switch reported `off` (null without a cut). A cut whose latency could not be measured is marked `switch_latency_unknown: true`. Brews saved before 0.5.1 have neither key. |
| `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off` | Relay timing, stored for every brew with a pump relay start, in every throttle mode: see [Pump control → relay timing](pump-control.md#relay-timing-stored-with-every-brew) |
| `throttle` | Pump throttle and pump profile record (throttle mode not `off`): see [Pump control → stored fields](pump-control.md#stored-with-every-brew) |

## Stored pour-over brew

A [pour-over](../README.md#pour-over) brew is stored in the same list as espresso brews, with the same `id`, `start`, `dose`, `yield`, `ratio`, `duration` and `profile`, but these mean:

| Field | Meaning for a pour-over brew |
|---|---|
| `dose` | The dose weighed before the first pour. Without a recognised dose (e.g. started with the Brew switch) the reference dose (the *Dose* setting, else the middle of the dose range of the options), with `dose_source` `set`; otherwise `auto` |
| `yield` | The water poured, in g |
| `ratio` | Water divided by dose (a number such as 15.0 for 1 : 15) |
| `duration` | The total time from the first pour to the end, in seconds |
| `profile` | Points `[seconds since start, water g, flow g/s]`, at most 400, 0.5 s apart |
| `method` | `pourover` (present only on pour-over brews) |
| `recipe` | The name of the recipe the brew started with, or null when only a pour-over profile was chosen; `recipe_modified: true` when ratio, temperature, bean, grind or dose differed from it |
| `profile_name` | The pour-over profile's name (present only on pour-over brews). `profile` stays the weight curve, as for espresso |
| `temperature` | The temperature in degC as it ran: the recipe's, else the profile's (display only) |
| `time_window` | `{min, max}` the profile's target window for the total time, in seconds |
| `pours` | One entry per pour: `n` (from 1), `start` and `target` as planned (seconds; g of water: the pour's share of the final water; the last pour's target is dose × ratio), `flow_min` and `flow_max` (the pour's target pace band in g/s; null without one; brews stored before the band was kept have none, the card then draws an even rise), `actual_start` (seconds; the first rise of at least 1 g in that pour; 0.0 for the first), `end_weight` (g of water when the next pour began or the brew ended) and `flow_mean` (g/s over the pouring) |

`metrics`, `target`, `target_source`, `switch_latency` and `throttle` are null (the relay fields too; `metrics` also stays absent when the brews are loaded again): there is no auto-stop, pump or machine involved. A pour-over brew counts in `brew_count` and in the coffee total (with its dose) like an espresso, and it is not used for the auto-stop or throttle learning. Espresso brews are stored exactly as before and have no `method` key. The brew list and `coffee_assistant/brew` pass the new fields through.

## Pour-over run

How a run starts and ends, for developers of automations and frontends. The user-facing description is in the [README](../README.md#pour-over).

- **Dose.** The newest samples within 0.5 g of each other for 2 s give the dose (their mean), if it lies between 0.5 and 2 times the reference dose (not bound to the dose range of the options; a stable weight of 1 g or more outside the range gives `dose_hint` `out_of_range`). Coffee added afterwards that makes the weight stand again (for 0.8 s) raises the dose: it is no pour.
- **Zero plateau.** Samples within 1 g of 0 g for 2 s are a start point as well (coffee weighed beforehand, or the scale tared after filling). The dose is then the dose seen before the tare, else the reference dose (`dose_known` false in the result, like after a start with the Brew switch). Targets and the water refer to the weight poured from the plateau on. **Without a dose seen before, this start works only while *Prepare brew* is on**; without it `armed` stays false at 0 g and a rise starts nothing (a tared cup that is being filled, a rinse). The start from a dose weighed on the scale and the tare after such a dose need no switch.
- **Tare from a steady weight.** With *Prepare brew* on, a weight that was steady (2 s) and falls to within 1 g of 0 g within a second of that is the start point at once, also when the steady weight was no dose (the dripper untared, 350 g for example): no 2 s plateau at 0 g is awaited, so a pour half a second after the tare is caught. A slow drain to 0 g is no tare.
- **Tare after the dose.** The weight falling from a known dose to within 1 g of 0 g in one go is a tare: the dose stays remembered (`dose_source` `remembered` in `live_pour`; `measured` for a dose weighed on the scale). It is forgotten when the weight goes more than 1 g below 0 (the dripper was lifted off), when a stable weight outside the dose range shows up, or after 5 minutes without a start. A tare cannot be told from taking the coffee off a bare scale; that case is covered by the 5 minutes only.
- **Start.** The first sample more than 0.5 g above the plateau is the onset. A *pour* is a rise that goes on: the run is recognised when, at least 2.5 s after the onset, the weight is at least 3 g above the plateau and is still rising (0.4 g within the last 0.5 s). The time starts at the onset and the samples since are part of the run, so the wait delays only the recognition. A rise that falls back, or a jump after which the weight stands again for 0.8 s (more coffee, a kettle set down), is not a start. The amount does not decide: a 14 g portion of coffee is more than a bloom's first seconds, but it stops, a pour does not.
- **Pours change by time**, at each pour's `start`; the flow is rated (`slow`, `ok`, `fast`) against the pour's band while water is being poured and after 1.5 s of continuous pouring (at least 0.5 g/s). Once the pour's target is reached the rating is at most `fast` (or null): the thin stream of the last drops is never `slow`.
- **Targets.** A pour's target is its profile share × the final water; the final water is the dose × the ratio (the recipe's own ratio, else the profile's). The dose is the measured one, else the remembered one (after a tare), else the reference dose.
- **Tare during a run:** a drop of 5 g or more between two samples waits for 1 s before it counts. If the weight comes back within that second (a glitch sample) nothing happened: no tare, no water. If the drop stays, the water stays continuous (a tare, or something taken off the scale); it is counted as a tare when it lands near 0 g (below the larger of 1 g and a quarter of the earlier weight). Smaller drops are real.
- **Pouring finished (`pour_end`).** In the last pour, once water has flowed and then stopped (1 s without flow; sources that write only on change count by the clock) and the water is within 3 g of the final target.
- **End:** `finish` (the card's Done, `coffee_assistant/pourover/finish`), `switch` (Brew switch off), `timer` (the scale's timer stopped after it had run), `lost` (the link to the scale was gone for 60 s, and after a reload; with a scale integration also when it stays connected but sends no samples for 60 s) or `timeout` (1 hour). A connection loss shorter than 60 s does not end it; the clock goes on and the run resumes. In [basic mode](#basic-mode) silence does not end a run, because a weight entity may write nothing while the weight stands (the drawdown): the run ends as `lost` when the weight entity is `unavailable`, `unknown` or no number for 60 s.
- **Not stored:** shorter than 5 s (`too_short`) or less than 5 g of water (`low_yield`).
- **Scale timer.** With a pour-over profile chosen, starting the scale's timer (no pour-over run going on, no espresso brew pending) turns *Prepare brew* on, with the same 10-minute backstop as the switch; stopping or resetting it before the first pour turns it off. Stopping it during a run ends the run as before. An unavailable timer is neither a start nor a stop.
- **Prepare brew** goes off when the run ends (stored or not); while a run goes on its 10-minute backstop does not run. With a pour-over profile chosen the Brew switch never starts an espresso brew, also not while the tail of one is still captured (then it does nothing).
- **Brew switch:** on starts the run at once; off ends it. Neither switches the machine or the pump, and nothing in a pour-over run calls the machine switch, the pump or the auto-stop.
- **Reload or restart mid-run:** the running session is saved on unload and taken over by the next instance (it counts as link lost since then). The brew gets the bean, grind, recipe and profile of the run's start.

## Event `coffee_assistant_brew_completed`

Fired when a brew is saved, and again with `updated: true` when a resumed brew replaces its earlier version. Data: `entry_id`, `device_id`, `brew_id`, `start`, `dose`, `dose_source`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `recipe_modified`, `method` (`espresso` or `pourover`), `profile` (the pour-over profile's name; null for espresso), `temperature` (null for espresso), `time_window` (null for espresso), `pours` (null for espresso), `grind` (null when not set), `grind_step` (null when not set), `target`, `target_source`, `metrics`, `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off`, `throttle` and `updated`. The pour-over fields (`temperature`, `time_window`, `pours` and `profile`) are always present; see [Stored pour-over brew](#stored-pour-over-brew) for what they and `yield`, `ratio` and `duration` mean then. Deleting a brew or correcting its dose fires no brew-completed event.

## Websocket API

For your own frontends. All commands accept an optional `entry_id` or `device_id`; with a single scale both can be omitted.

| Command | Result |
|---|---|
| `coffee_assistant/brews` | Brew summaries (no profiles), newest first; each with `bean`, `target`, `target_source`, `metrics` and `learned` (true: its sample is in the auto-stop learning journal) |
| `coffee_assistant/brew` | One brew including its profile, `bean`, `metrics` and `learned` (`brew_id`, default newest) |
| `coffee_assistant/subscribe_brews` | Event with the newest brew summary whenever a brew is saved or its dose corrected |
| `coffee_assistant/subscribe_live` | Live data of the running brew (below) |
| `coffee_assistant/recipes` | The scale's recipes: `recipes` (each `id`, `name`, `bean`, `bean_name`, `profile` (id), `profile_label`, `profile_name`, `ratio` (stored also for a profile whose last phase ends the shot, but ignored for it), `params`, `grind` (null: none), `dose` (null: none)), `active` (the chosen recipe's id or null), `modified_fields` (may contain `grind`; `dose`; `ratio` and `temperature` for a recipe of the chosen pour-over profile; `target_ratio` when an espresso recipe is chosen and the global target ratio differs while a pour-over profile is the brew profile), `current` (the current settings in the same form, as *save* would store them; its `ratio` is null when the active profile ends the shot by itself; `grind` null while not set), `grind_config` (`min`, `max`, `step` from the options), `dose_config` (the dose range from the options, step 0.5), `param_entities` and `param_info` (per own profile id, its settings' `phase` name and `field`). Pour-over additions: each entry has `method` (`espresso` or `pourover`: the kind of its profile), `temperature` (the recipe's own value or null) and, for a recipe whose profile is a pour-over profile, `pourover` (`ratio` and `temperature` as the recipe runs them: its own value, else the profile's default); `profile` is then the pour-over profile's id, `profile_label` the option in the *Pump profile* select and `profile_name` its name, `params` is `{}`, and `ratio` is the recipe's own value or null (no own value). Top level: `method` (the kind of the current brew profile), `pourover_profiles` (every pour-over profile: `id`, `name`, `builtin`, `ratio`, `temperature`, `time_min`, `time_max`, `pours` — each `start`, `share`, optional `flow_min` / `flow_max`), `pourover_running` (`ratio` and `temperature` of the chosen pour-over profile as it runs, else null; also without a recipe), `pourover_limits` (`ratio`, `temperature` with `min` / `max` / `step`, `time`, `pours`, `flow_max`, `name_max`; there is no dose limit, the profile has no dose) and `beans` (`id`, `name` of every bean of the station, in the order of the bean select); `current` has `method`, `profile`, `ratio` and `temperature` for a pour-over profile. Accepts `entity_id` like `profile` and an optional `language` for built-in profile names |
| `coffee_assistant/recipe/set_param` | Sets an adjustable value of the chosen recipe (`key` from `profile`'s `param_details`, `value` a number; `entity_id` or `entry_id` / `device_id` as for `profile`): the recipe runs with it from the next brew on, a running brew is not changed; *save recipe* stores it. The value is rounded to two decimals and checked against the `min` / `max` of its `param_details` entry (flow at least 0.1, duration at least 0.5), and a value equal to the recipe's stored one is not modified. Result `entry_id`, `key`, `value` (as set), `modified_fields`. Errors (the `code` and the `message` are the translation key; translate it on the client with the error's `translation_key` and `translation_placeholders`): `recipe_param_no_recipe` (no recipe chosen), `recipe_param_profile` (the recipe is for another profile than the active one), `recipe_param_unknown` (not an adjustable value of the active own profile; built-ins have none), `recipe_param_value` (not a number), `recipe_param_range` (outside `min` / `max`) With a pour-over profile chosen (and a recipe for that profile), `key` is `ratio` (10 to 20, steps of 0.5) or `temperature` (70 to 100, steps of 1) and `value` must lie on the step grid (it is refused, not rounded); any other key is `recipe_param_unknown`, with an espresso recipe `ratio` and `temperature` are unknown keys. Further errors: `recipe_param_step`. |
| `coffee_assistant/pourover_profile/list` | The pour-over profiles (built-in first) and the `limits`: each `id`, `name`, `builtin`, `revision`, `ratio`, `temperature`, `time_min`, `time_max`, `pours` (each `start` (s), `share` (0 to 1, the last is 1), optional `flow_min` / `flow_max` (g/s)) |
| `coffee_assistant/pourover_profile/save` | Creates (without `profile_id`) or changes an own profile: `name`, `ratio` (10 to 20, steps of 0.5), `temperature` (70 to 100, steps of 1), `time_min` and `time_max` (s, `time_min` below `time_max`), `pours` (1 to 10; the first `start` is 0 and the starts rise; the `share`s rise strictly and the last is exactly 1; optional `flow_min` / `flow_max`, above 0 and up to 50, `flow_min` below `flow_max`). An optional `revision` (from `list`) refuses the save when the profile was changed meanwhile (`pour_profile_revision_conflict`). Result `created` and `profile`. A wrong value gives a translated error (`pour_profile_number`, `_range`, `_step`, `_count`, `_first_start`, `_start_order`, `_share_range`, `_share_order`, `_share_last`, `_flow`, `_window`, `_unknown_field`, `_name_empty`, `_name_too_long`, `_name_reserved`, `_name_taken`, `_unknown`, `_builtin`, `_revision_conflict`), nothing is saved then |
| `coffee_assistant/pourover_profile/rename` | Renames an own profile (`profile`, `name`); recipes that use it follow, the id stays |
| `coffee_assistant/pourover_profile/duplicate` | Stores a copy of any profile (also a built-in) under a free name ("… (copy)", "… (copy 2)", in the language of the request) and returns it |
| `coffee_assistant/pourover_profile/delete` | Deletes an own profile (`profile`); refused for a built-in one and for one that recipes use (`pour_profile_in_use`, naming the recipes) |
| `coffee_assistant/pourover/finish` | Ends the running pour-over as "Done" (`entity_id` or `entry_id` / `device_id`). Result `entry_id` and `brew_id` (null when the run was too short or had too little water to be stored). Error `pour_not_running` when none runs. |
| `coffee_assistant/profile` | A pump profile's definition (for the [profile preview](card.md#profile-preview-tile-feature)): `profile` (`label` (a built-in's id), `name` (for people, built-ins in `language`), `revision`, `builtin`, `standard` (the built-in Standard), `throttle` = `target_time` for Target time, `phases` with `name` (built-ins translated), `key` (the stored name), `duration`, `power` (profile %) or `flow`, `pause` (true for a pause, pump off; `power` is 0 then), `transition`, `transition_duration`, `targets`; `stop_exits`: the last phase's `gte` weight/ratio exits that end the shot, each `type` and `value`, `[]` for none; `manual_stop`: `true` for an own profile without them, which is stopped by hand — no auto-stop target, no Brew Ratio), `pump_min` (replaces `floor`: the *Pump minimum*, physical %, 0 = not measured), `full_flow` (the *Flow at 100 %* setting in g/s, or null), `pump_min_entity` (replaces `floor_entity`), `target_time_entity`, `standard_power_entity`, `ratio_entity` (the target ratio number), `pump_controllable` (mode `throttle` and a usable pump power entity), `auto_stop_target` (a machine switch and a target ratio or yield, or the profile's `stop_exits`), `params` (the profile's settings a recipe stores), `stop_param_keys` (those of them that hold a stop exit's value) and `param_entities` (their numbers), `param_details` (an own profile's adjustable values in the order of the phases, `[]` for a built-in: each `key`, `phase` (index), `phase_key` (stored name), `phase_name` (for people, in `language`), `field` (`power`, `flow`, `duration` or `target`), for an exit `target_type` and `target_index`, `unit`, `min`, `max`, `step`, `value` (as it runs), `definition_value`, `recipe_value` (the chosen recipe's stored value, else null), `stop` (it is a stop exit's value) and `modified` (`value` differs from `recipe_value`)) and `recipe` (`id` and `name` of the chosen recipe when it is for this profile, else null: the values are then read-only; `recipe` is not null when the chosen recipe belongs to the requested profile, and its values can be set with `recipe/set_param` only if that profile is also the active one). The definition shows the profile as it runs with those settings (e.g. Allongé's flow target). The active profile, or `label` (an id, an old German label or an imported label); optional `language` (e.g. `en-GB`, `de`; default: the server's). Also accepts `entity_id` (any entity of the scale, e.g. the profile select) instead of `entry_id`/`device_id` |

**Profile editor.** These commands also accept `entity_id` (any entity of the scale) and an optional `language`. `profile` is a profile's id (or label); a draft is a profile definition in the [profile format](pump-control.md#profile-format).

| Command | Result |
|---|---|
| `coffee_assistant/profile/list` | `profiles` (each `id`, `label`, `name`, `builtin`, `revision`), built-ins first, and `active` (the active profile's id) |
| `coffee_assistant/profile/get` | One profile for editing (`profile`): `id`, `label`, `name`, `builtin`, `revision`, `draft` (its definition; built-ins with names in `language`), `recipes` (names of the recipes that use it), `preview` (as `coffee_assistant/profile`'s `profile`), `pump_min` (was `floor`), `full_flow`, `auto_stop_target` (for this profile, its own stop exits included), `stop_switch` (a machine switch is configured), `limits`, `copyable` (false for Target time) and `recipe_overrides` (the chosen recipe's values that run instead of this own profile's stored ones: `recipe` (its name) and `values`, each `key`, `phase`, `field`, `value`; null without) |
| `coffee_assistant/profile/validate` | Every problem of a draft (`profile`; `profile_id` of the profile it was loaded from): `valid` and `errors`, each with `path` (e.g. `phases[2].duration`, `x_params[0].field`, `label`), `code` (`required`, `number`, `range`, `choice`, `type`, `too_long`, `too_many`, `too_few`, `reserved`, `taken`, `stage2`, `param`, `invalid`), `params` (e.g. `min`, `max`) and an English `message`. A label another profile has is `taken`, a built-in's `reserved`; phase names are at most 40 characters here |
| `coffee_assistant/profile/preview` | The curve of an unsaved draft (`profile`): `profile` in the shape of `coffee_assistant/profile`'s (null while a phase has a problem), `valid`, `errors`, `pump_min` (was `floor`), `full_flow`, `auto_stop_target`, `stop_switch`. Name and `x_params` do not affect it. Optional `profile_id` — when it names a built-in, the draft is previewed as that built-in (stops at the Brew Ratio, `manual_stop: false`), otherwise as an own profile |
| `coffee_assistant/profile/save` | Stores a draft (`profile`): with `profile_id` and the `revision` it was loaded at over that own profile (error `revision_conflict` if it changed since; `profile_builtin` for a built-in), without (`profile_id` missing or null) as a new profile (the editor's *New*; a draft without a phase is refused with the error `phases`/`too_few`). Result `saved: true` plus what `get` returns, or `saved: false` with `errors`. New `x_params` entries without `key` get one |
| `coffee_assistant/profile/duplicate` | Stores a copy of a profile (`profile`, built-in or own; not Target time: error `profile_not_copyable`) under a free label ("… (copy)", "… (copy 2)", the word in `language`) and returns it like `get`. The copy of a built-in gets a `ratio` `gte` exit at the original's ratio in its last phase (the ratio the built-in would stop at if chosen now: for the active profile the ratio in use (also after changing it by hand while a recipe is chosen); otherwise the chosen recipe's ratio if that recipe uses this built-in, else the active bean's remembered ratio for it, else the bean's ratio, else (no bean) the Brew Ratio; none at 0: then it is stopped by hand), listed in `x_params`; an own profile is copied unchanged |
| `coffee_assistant/profile/delete` | Deletes an own profile (`profile`): `deleted`, `active`. Error `profile_in_recipe` (message: the recipes' names) while a recipe uses it, `profile_builtin` for a built-in |

`subscribe_live` events (`type` field):

- `live_start`: `start`, `start_ts`, `dose` (the dose this brew will get, or null), `points` (everything recorded so far, so a client subscribing mid-brew can draw the whole curve), plus the current values.
- `live_points`: only the new `points` since the last event, sent at most every 0.25 s, plus the current values. `replace_from`: normally `null`; a number (seconds since start) after [held-back data](#brew-detection) was put back in place: drop your points with `t >= replace_from`, then append `points`. Clients that ignore the field keep working. Apart from this, points once sent never change.
- `live_end`: `brew_id` and `brew` (summary) if saved, otherwise `reason` (`too_short`, `low_yield`, `no_samples`, `unloaded`) and `detail`, or `reason` `ended` without `detail` when the live brew ended without a result of its own (e.g. a parked brew taken over by another run).
- `live_idle`: sent once on subscribe when no brew is running.
- `live_ready`: `ready` (true/false, the state of the Prepare brew switch), `dose` (the dose the next brew would get, or null) and `target` / `target_source` (its auto-stop target, or null with the auto-stop off); `dose` and `target` are null while `ready` is false. Sent on subscribe right after `live_start` / `live_idle`, and again whenever the switch, the dose or the target changes; when a brew ends, `ready: false` comes just before `live_end`.

- `live_pour`: the state of a pour-over, in the same subscription (a pour-over run sends no `live_start`, `live_points` or `live_end`). Sent on subscribe while a pour-over profile is chosen, at once on a change of `phase`, and otherwise at most every 0.25 s while the state changes; `{"type": "live_pour", "phase": "idle"}` once when no pour-over profile is chosen any more. Always present when not idle: `phase` (`ready`, `dose`, `running`, `done`), `recipe` (the recipe's name or null), `profile_name` and `profile_id` (the pour-over profile), `temperature`, `ratio`, `time_window` (`min`, `max`), `ref_dose` (the reference dose) and `ref_dose_source` (where it comes from: `recipe` the chosen recipe's dose, `setting` the *Dose* number, `range` the middle of the dose range of the options, null when unknown), `weight`, `signal` (samples arrive), `discarded` (`too_short` / `low_yield` once after a run that was not stored), `brew_id`, `bean` (name or null), `grind` and `grind_step` (null when no grind setting is set; those of the run's start while it runs). The snapshot a new subscriber gets while `running` also carries `profile`: the curve so far as `[seconds, water g, flow g/s]` points, at most 400. The first `running` message of a run carries it too (the run is recognised about 2.5 s after the first pour, and this is the curve from the start of the run); later messages carry only `point`. In `ready` and `dose`: `dose` (g: weighed on the scale, or remembered across a tare; null when none), `dose_source` (`measured`, `remembered` or null), `armed` (a start point is known: the next pour starts the run, with the reference dose when `dose` is null; at 0 g without a dose only while *Prepare brew* is on), `dose_hint` (`out_of_range` or null), `total` (the end weight, g) and `steps` (each `n`, `start`, `target` (scaled to the dose), `flow_min`, `flow_max`, `last`, `state`). While `running` and `done`: `steps` (also with `actual_start`, `end_weight`, `flow_mean` once started; `state` is `pending`, `current` or `done`), `elapsed`, `water`, `pour` (the current one, from 1) and `pours` (their number), `target`, `deviation` (water minus target; positive is over), `progress` (0 to 1), `pour_start`, `next_in` (seconds to the next pour, null in the last), `flow`, `flow_state` (`slow`, `ok`, `fast` or null; at most `fast` once the pour's target is reached), `pour_end` (true once the pouring has finished: last pour, no flow for 1 s, within 3 g of the final target), `flow_min`, `flow_max`, `dose_known`, `point` (`[seconds, water g, flow g/s]`, the newest point of the curve, or null; the card appends it to its curve); and in `done`: `end_reason` (`finish`, `switch`, `timer`, `lost`, `timeout`) and `window_state` (`under`, `within`, `over`).

Points are `[seconds since start, weight g, flow g/s]`. Current values:

| Key | Meaning |
|---|---|
| `weight`, `flow`, `timer` | Latest values from the scale |
| `elapsed` | Seconds; stops at the auto-stop cut, else at the timer stop |
| `phase` | `brewing`, `tail`, `parked` (waiting for a reconnect) |
| `stop` | Seconds at the timer stop, or null |
| `cut` | Seconds at the auto-stop cut, or null |
| `target`, `target_source` | The brew's auto-stop target, or null with the auto-stop off |
| `throttle` | Live pump throttle / pump profile data (`profile`, the current `phase`, the power trace, `pump`: a pump power entity is set up, `controlled`: the pump is controlled), or null |
