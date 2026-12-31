# Brews: detection, switch, entities and stored data

This page describes how [Coffee Assistant](../README.md) detects and stores a brew. It also lists the brew entities, the brew event and the websocket commands.

## Contents

- [Brew detection](#brew-detection)
- [Brew switch](#brew-switch)
- [Basic mode](#basic-mode)
- [Tare button](#tare-button)
- [Brew entities](#brew-entities)
- [Brew metrics](#brew-metrics)
- [Stored brews](#stored-brews)
- [Event `coffee_assistant_brew_completed`](#event-coffee_assistant_brew_completed)
- [Websocket API](#websocket-api)

## Brew detection

A brew starts with the **timer of the scale** or with the [Brew switch](#brew-switch) of the station. It ends when the timer stops, when you turn off the switch or when the [auto-stop](auto-stop.md) cuts.

- **Start and end.** A brew ends when the timer stops, plus a short capture tail (`tail_seconds`, default 3 s). With the auto-stop, the station weighs after the cut until the weight is stable. Without the auto-stop, stop the timer when the last drips are in the cup. A paused scale sends no weight.
- **Discarded runs.** The station does not save a run that is shorter than `min_duration` (5 s) or that has less than `min_yield` (5 g). A reset of the timer without a run is not a brew.
- **Dose.** The dose is the last stable weight between `dose_min` and `dose_max` in the `dose_lookback_minutes` (30 min) before the brew. Stable means within ±`stability_tolerance` (0.3 g) for a minimum of `stability_seconds` (3 s).
  - The range is 12–40 g on a new installation. An installation keeps the range that it stored.
  - The station uses each weighed dose for one saved brew only.
  - Without a weighed dose, the brew uses the number *Dose*. Without both, dose and ratio stay unknown.
  - A cup with the yield can become the dose of the next brew if you put it back on the scale. Weigh the coffee again before the next brew, or make the range smaller.
- **Yield.** The yield is the last recorded weight. If you lift the cup after the timer stop, the yield is the last weight before the lift. A short push on the cup or the scale that lets go again does not change the yield.
- **Ratio.** The ratio is yield ÷ dose.
- **Connection drops.** A connection drop during a brew does not split it. The brew continues when the scale connects again and its timer still runs from the same start. If the scale does not come back within 30 s, the station saves the brew with the data up to the drop. A reload of the integration or a restart of Home Assistant during a brew does not split it.
- **Delayed data.** If Home Assistant or the connection stalls, the readings arrive late. The station puts them back at the time when the scale measured them. The saved curve shows no gap.
- **Pause and resume.** The timer can stop and continue from its stop value. If this occurs within 5 minutes, it is the same brew. The station updates the saved brew and fires `coffee_assistant_brew_completed` again with `updated: true`. A reset of the timer, a lifted cup or a newly weighed dose ends this possibility.

To change the thresholds, go to **Settings → Devices & services → Coffee Assistant → Configure → Brew detection and machine switch**. The form explains each option.

## Brew switch

Each station has a switch **Brew** (`switch.<station>_brew`). The switch is on while a brew runs, independent of how the brew started. Its attribute `start_source` is `switch` or `timer`. The [brew card](card.md#brew-button) has the same control as a button.

- **Turn on:** a brew starts immediately. The station also turns on *Prepare brew* (pump profile, set dose). With a *relay* as machine switch, the station also turns on the machine switch. With a *socket*, the switch only starts the recording and never switches the socket: start the machine yourself. Without a timer on the scale, this is the only way to start a brew.
- **Turn off:** this has the same effect as a stop. With a relay, the station also turns off the machine switch. With a socket, it does not. The brew ends after the station has the drips.
- **At the target,** the auto-stop turns the switch off.
- **No weight, no start.** The switch does not turn on and shows an error in these cases:
  - The scale is not connected.
  - The scale sent no weight in the last seconds.
  - (Basic mode) The weight sensor has no number in a mass unit.

  The machine switch stays off. Wake the scale and try again.
- **Failed start (relay).** If the machine switch does not turn on, the station ends the brew and discards a very short run. It turns the machine switch **off** again and shows an error.
- A brew that the switch started ignores the timer of the scale until the brew ends.
- After a restart or a reload during a brew, the brew continues when the scale sends a weight again. The auto-stop still cuts it at the target.
- If a brew that the switch started ends without a cut, the station turns off a relay. It does not switch a socket. An example is a scale that was gone for too long.

## Basic mode

A station without a scale integration reads the scale from entities:

- a weight sensor (mandatory),
- optional: a flow sensor, a tare button and a timer. The timer is a binary sensor that is on while the timer of the scale runs.

The differences from a station with a scale integration:

- Weight and flow arrive as often as the entities update, not frame by frame. If the flow sensor reports mass per second, the flow comes from it. If not, the station calculates the flow from the weight.
- The timer entity starts and ends brews like the timer of a scale. Without it, only the Brew switch starts a brew.
- The station cannot stop the timer of a scale. The auto-stop still turns off the machine and ends the brew at the cut, also if the timer entity continues to run.
- The weight sensor must have the device class `weight` and a mass unit. The setup does not accept other units. The station converts ounces to grams. It never uses `unavailable` or `unknown` as a weight.
- A weight sensor that writes a new state only when the value changes sends too few readings for automatic dose detection. Set the number *Dose* yourself.
- The **Tare** button works if you choose a tare button entity in the setup.
- The auto-stop is less precise, and the card shows "Basic mode".

**Limits.** See [Limitations](../README.md#limitations) in the README for the timer entity that continues to run after the auto-stop, and for a restart during a brew.

## Tare button

A station has a button **Tare** (`button.<station>_tare`) that tares the scale. The button is available when the scale can tare. This needs a scale integration with a tare function, or in basic mode a tare button entity from the setup.

If the station has the same name as the scale, the entity ID of the station button gets the suffix `_2`. The scale already uses `button.<scale>_tare`. To change the ID, rename the entity.

## Brew entities

| Entity | Description |
|---|---|
| Next dose | Grams: the dose that the next brew gets. It is the weighed dose. Without a weighed dose, it is the number *Dose*. Without both, the state is `unknown`. The attribute `dose_source` is `auto` (weighed) or `set` (number *Dose*). During a brew, the sensor shows the dose of that brew. |
| Last dose / Last yield | Grams, from the latest brew |
| Brew ratio | Yield ÷ dose of the latest brew |
| Brew duration | Seconds from the timer start to the end. With the auto-stop, the duration ends at the cut. |
| Brew count | Total number of brews |
| Coffee ground total | Sum of all known doses in grams. A dose from the number *Dose* counts only for brews that *Prepare brew* prepared. Runs that it did not prepare add nothing. An example is a flush that you start with the machine button. A start with the **Brew** switch always counts as a prepared brew. |
| Dose correction | Number, 1–60 g. Sets the dose of the latest brew. The station calculates the ratio again. |
| Brew | Switch. See [Brew switch](#brew-switch). |
| Tare | Button. See [Tare button](#tare-button). |
| Prepare brew | Switch. It tells the station that a brew starts soon. The [card](card.md#ready-mode) shows an empty live chart. [Pump profiles](pump-control.md#prepare-brew-gate) run only if the switch is on when the pump relay turns on. The switch turns off when the brew ends, or after 10 minutes without a brew. After a restart, it is off. |

The brew entities keep their values while the scale is off. Home Assistant stores every brew with its flow profile. `brew_count` and `coffee_total` are *total increasing* sensors. A deleted brew does not decrease them.

## Brew metrics

Each saved brew gets `metrics`:

| Key | Meaning |
|---|---|
| `first_drop` | Seconds from the timer start to the first drop. Null if the cup was not tared. |
| `peak_flow` | Highest flow in g/s |
| `mean_flow` | Mean flow in g/s in the main phase of the shot |
| `flow_cv` | Variation of the flow in the main phase (0.15 = ±15 %) |
| `peak_pressure`, `mean_pressure` | Only if the [pressure sensor](pressure.md) works: highest and mean pressure in bar |

A metric that the station cannot calculate is null.

## Stored brews

Each stored brew has `id`, `start`, `dose`, `yield`, `ratio`, `duration` and the flow `profile`. The profile has points of seconds since start, weight in g and flow in g/s. These fields add more information:

| Field | Meaning |
|---|---|
| `dose_source` | `auto` (weighed), `set` (number *Dose*), `manual` (corrected with *Dose correction*) or null |
| `bean` | Name of the active [bean](../README.md#bean-profiles) at the brew, or null |
| `recipe`, `recipe_id`, `recipe_modified` | The [recipe](../README.md#recipes) that was chosen at the start, or null. `recipe_modified` is true if the settings were different from the recipe. |
| `grind`, `grind_step` | The *Grind setting* at the start, if it had a value |
| `target`, `target_source` | The [auto-stop](auto-stop.md#targets) target in g and its source (`ratio`, `profile`, `none`), or null with the auto-stop off |
| `metrics` | See [Brew metrics](#brew-metrics) |
| `pressure`, `pressure_lost` | Only with a pressure sensor: the pressure curve in bar, and the brew time of the last good value if the sensor failed |
| `switch_latency` | Seconds from the switch-off call until the machine switch reported `off` |
| `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off` | Timing of a brew that the pump relay started, in seconds. `relay_offset`: relay on to the timer start of the scale. `first_drop_shot`: relay on to the first drop. `shot_time`: relay on to the end of the brew time. `since_last_relay_off`: since the machine switch last turned off |
| `throttle` | The record of the pump throttle and of the pump profile |
| `rating` | The [rating](analysis.md#rating): `overall`, `tastes`, `flavor`, `aftertaste`, `acidity`, `sweetness`, `mouthfeel`, `note`. Null without a rating |
| `excluded` | True with **Do not evaluate** |

**Pour-over brews** are in the same list. They have `method: pourover` and these differences:

| Field | Meaning for a pour-over brew |
|---|---|
| `dose` | The weighed dose. Without one, the dose of the recipe or the number *Dose*. |
| `yield` | The poured water in g |
| `ratio` | Water ÷ dose (15.0 for 1 : 15) |
| `duration` | The brew time in seconds, from the end of the countdown to the end |
| `profile_name`, `temperature`, `time_window` | The name of the pour-over profile, its temperature and its target time window |
| `pours` | One entry for each pour: `n`, `start`, `target`, `flow_min`, `flow_max`, `actual_start`, `end_weight`, `flow_mean` |

A pour-over brew has no `metrics`, `target` or `throttle` in the record. It counts in `brew_count` and in the coffee total. The auto-stop learning does not use it.

## Event `coffee_assistant_brew_completed`

The event fires when the station saves a brew. It fires again with `updated: true` when a continued brew replaces its earlier version. The data has `entry_id`, `device_id`, `brew_id`, the fields of the [stored brew](#stored-brews) without the flow profile, `method` (`espresso` or `pourover`) and `updated`.

## Websocket API

Your own frontends can use these commands. Each command accepts an optional `entry_id` or `device_id`. With a single station, you can omit both.

| Command | Result |
|---|---|
| `coffee_assistant/brews` | The brew summaries (no profiles), newest first. With `limit` (and `before`, a brew id) one page of them, and `total` |
| `coffee_assistant/brew` | One brew with its profile (`brew_id`, default the newest) |
| `coffee_assistant/subscribe_brews` | An event with the newest summary each time the stored brews change. `change` says which brew was `added`, `updated` or `deleted`. Without `change`, load the list again |
| `coffee_assistant/stations` | The loaded stations |
| `coffee_assistant/brew_index` | One row for each brew with its values and metrics, in pages (`limit`, `before`) |
| `coffee_assistant/brew_curves` | The curves of up to 25 brews (`brew_ids`) |
| `coffee_assistant/brew_update` | Sets the rating or **Do not evaluate** of a brew (`brew_id`, `rating`, `excluded`) |
| `coffee_assistant/subscribe_live` | The live data of the brew or pour-over in progress |
| `coffee_assistant/recipes` | The recipes of the scale, the chosen recipe and its modified fields |
| `coffee_assistant/recipe/set_param` | Sets an adjustable value of the chosen recipe (`key`, `value`) |
| `coffee_assistant/recipe/set_steam` | Sets *Heat for steam after brew* for the chosen espresso recipe (`value`, a boolean) |
| `coffee_assistant/choices` | The brew profiles and beans with their use, for the selection dialogs of the card |
| `coffee_assistant/profile` | The definition of a pump profile |
| `coffee_assistant/profile/list`, `get`, `validate`, `preview`, `save`, `duplicate`, `delete` | The commands of the pump profile editor |
| `coffee_assistant/pourover_profile/list`, `save`, `rename`, `duplicate`, `delete` | The commands of the pour-over profile editor |
| `coffee_assistant/pourover/finish` | Ends the pour-over in progress as "Done" |

**`coffee_assistant/choices`.** One request gives all brew profiles and all beans of a station. Add `entity_id` (any entity of the station), `entry_id` or `device_id` to choose the station. `language` sets the language of the names (default: the server language). The error code is `not_found` when no loaded station matches.

The answer has these keys:

| Key | Content |
|---|---|
| `entry_id` | The config entry of the station |
| `pump_min`, `full_flow`, `model_min` | As in `coffee_assistant/profile`. `full_flow` is `null` when not measured |
| `max_pressure` | In bar. `null` without a pressure sensor that works |
| `profiles` | One entry for each option of the brew profile select, in the same order |
| `beans` | One entry for each bean, in the order of the bean select |
| `bean_name` | The name rules: `max` (length) and `reserved` (names in lower case) |

A profile entry has:

| Key | Content |
|---|---|
| `id` | Profile id |
| `label` | The option of the select |
| `name` | The name in `language` |
| `method` | `espresso` or `pourover` |
| `builtin` | `true` for a built-in profile |
| `unavailable` | `null`, or `needs_pressure_sensor` |
| `group` | `pourover` for a pour-over profile. Else the control of the last phase: `flow`, `pressure` or `power` (fixed pump power, pause, target time) |
| `phases` | The phase names (empty for pour-over) |
| `definition` | For espresso, the `profile` of `coffee_assistant/profile` with the settings in effect. For pour-over, the entry of `pourover_profiles` in `coffee_assistant/recipes` |
| `uses` | The number of saved brews with the profile |
| `last_used` | Start of the latest of these brews, or `null` |
| `recipes` | The number of recipes with the profile |

A bean entry has `id`, `name`, `uses`, `last_used` and `recipes`. Each recipe has `id`, `name`, `method` and `follows_rename`. `follows_rename` is `true` when `rename_bean` also renames the recipe.

The counts come from the saved brews. A brew counts by the id that it saved at its start. An older brew counts by the current name. A brew that you delete no longer counts.

**`coffee_assistant/recipe/set_steam`.** The parameter `value` must be a boolean (`true` or `false`). Add `entity_id` (any entity of the station), `entry_id` or `device_id` to choose the station. The value applies from the next brew and does not change the stored recipe. The command needs a steam switch in the options and a chosen espresso recipe.

| Part | Content |
|---|---|
| Result | `entry_id`, `value` (the value that was set), `steam_after_brew` (the value that the next brew uses), `steam_recipe` (the value stored in the recipe), `modified_fields` |
| Error `recipe_steam_no_switch` | The options have no steam switch |
| Error `recipe_steam_no_recipe` | No espresso recipe is chosen |
| Error `invalid_format` | `value` is not a boolean |

The answer of `coffee_assistant/recipes` has the same keys `steam_switch`, `steam_after_brew` and `steam_recipe` as the attributes below. Each espresso recipe in its list has `steam_after_brew`. A pour-over recipe does not have this key. Without a steam switch in the options, `steam_after_brew` and `steam_recipe` are empty and the recipes in the list do not have the key. A value that is stored in a recipe is kept.

The *Recipe* select has these attributes for the same function:

| Attribute | Content |
|---|---|
| `steam_switch` | The entity ID of the steam switch. Empty if the options have none. |
| `steam_after_brew` | The value that a brew that starts now uses. Empty without a chosen espresso recipe and without a steam switch. |
| `steam_recipe` | The value stored in the chosen recipe. Empty without a chosen espresso recipe and without a steam switch. |

`modified_fields` contains `steam_after_brew` if `steam_after_brew` and `steam_recipe` differ. If the value is on, the station turns on the steam switch at the end of every real brew. This includes a manual stop of a real brew before the target. A run that is too short or has too little coffee to be saved as a brew (a flush or a rinse, a timer without flow) does not turn it on. See [Heat for steam after brew](../README.md#heat-for-steam-after-brew).

The station sends the full field lists of these commands in its answers. Read the answers of a command to see its fields.

The messages of `subscribe_live` carry changes only. `live_start` has `live_format: 2` and the full state. In a later message, a key that is absent keeps its last value. `power_points` lists the new points `[t, %]` of the pump power. If `power_reset` is `true`, drop your list and use `power_points` as the whole list. `measured_points` and `measured_reset` work in the same way for the measured pump power. They are present only if the pump device reports its controller power. The stored `power_measured` trace is part of the brew detail (`coffee_assistant/brew`), not of the brew list or the `coffee_assistant_brew_completed` event.
