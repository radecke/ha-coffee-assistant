# Services

Reference for [Coffee Assistant for Home Assistant](../README.md#services). Every service except `clear_value` returns response data. To get the data, use one of these methods:

- In a script, call the service with `response_variable`.
- In **Developer tools → Actions**, call the service with "return response".

`export_profile` only returns data.

**Choose the station.** With one station, you can omit the target. With more stations, give these fields:

- `delete_brew`, `learn_stop_from_brew`: `entry_id` (config entry) or `device_id`.
- Bean, profile and recipe services: `config_entry_id`.

- [Brews and the auto-stop](#brews-and-the-auto-stop)
  - [`coffee_assistant.delete_brew`](#coffee_assistantdelete_brew)
  - [`coffee_assistant.learn_stop_from_brew`](#coffee_assistantlearn_stop_from_brew)
- [Bean services](#bean-services)
  - [`coffee_assistant.add_bean`](#coffee_assistantadd_bean)
  - [`coffee_assistant.delete_bean`](#coffee_assistantdelete_bean)
- [Pump profile services](#pump-profile-services)
  - [`coffee_assistant.import_profile`](#coffee_assistantimport_profile)
  - [`coffee_assistant.delete_profile`](#coffee_assistantdelete_profile)
  - [`coffee_assistant.export_profile`](#coffee_assistantexport_profile)
- [Recipe services](#recipe-services)
  - [`coffee_assistant.save_recipe`](#coffee_assistantsave_recipe)
  - [`coffee_assistant.rename_recipe`](#coffee_assistantrename_recipe)
  - [`coffee_assistant.delete_recipe`](#coffee_assistantdelete_recipe)
  - [`coffee_assistant.clear_value`](#coffee_assistantclear_value)

## Brews and the auto-stop

### `coffee_assistant.delete_brew`

| Field | Required | Meaning |
|---|---|---|
| `brew_id` | yes | Id of a stored brew |
| `entry_id` / `device_id` | no | The station (coffee station) |

Removes a saved brew and removes its learning sample from the auto-stop. The auto-stop calculates its model again from the other samples (see [Learning journal](auto-stop.md#learning-journal)). The pump throttle does the same for its power model and prediction exponent.

- Brew count and coffee ground total do not change. They count every brew.
- The card and the sensors update.
- The service sends no brew-completed event.
- You cannot delete a brew that still runs (it continued after a pause).
- You cannot delete a brew while its auto-stop result is still pending.

Returns these items:

- `brew_id`
- `removed_from_learning`. If it is false, the brew was not in a learning journal and the model does not change. It is also true for a sample of the pump power model.
- the auto-stop `model` (`tau`, `c`, `count`) after the change

The bin icon of the card calls this service.

### `coffee_assistant.learn_stop_from_brew`

| Field | Required | Meaning |
|---|---|---|
| `brew_id` | yes | Id of a stored brew |
| `cut_offset` | yes | Seconds after the brew start (0–600) at which the cut occurred |
| `target` | no | Target in g (0–100). Adds `deviation` to the result |
| `switch_latency` | no | Seconds (0–5). Replaces the latency stored with the brew. Necessary to learn a brew with the mark `switch_latency_unknown`. |
| `entry_id` / `device_id` | no | The station (coffee station) |

Teaches the auto-stop from a past brew, for example a brew that an earlier automation stopped.

- The cut is the profile point at `cut_offset` or directly before it. The service uses its weight and its flow. It calculates the flow in the same way as during a live brew (same sample filter).
- The learning sample is the saved yield − that weight. If the latency is known, the service corrects the sample to the nominal switch latency.
- The service applies the same acceptance checks as for a live shot.

Rules:

- If the measurement of a brew ended without a value, the service does not learn the brew (reason `switch_latency_unknown`). Exception: you give `switch_latency`.
- If the sample of the brew is still in the learning journal, the service replaces the sample and does not count it two times. "In the learning journal" means: within the last 50 samples, learned live or by this service. The service counts an older sample again.
- While the auto-stop result of the brew is still pending, the service does not accept the call.
- A `cut_offset` before the first profile point is an error. A brew without yield is also an error.

Returns these items:

- `brew_id`
- `cut_offset`
- `cut_point_t`: the time of the profile point that the service used
- `weight_at_cut`
- `flow_at_cut`
- `clean_cut`: false if there was a confirmed weight jump within 2 s before the cut, or fewer than 4 frames in that window. Then the service does not learn the brew. One dropped frame does not count.
- `final_yield`
- `overshoot`
- `switch_latency`
- `nominal_switch_latency`
- `adjusted_overshoot`: the overshoot that the service learned. It is null when the latency is unknown.
- `predicted_overshoot_before`: the prediction of the model for this flow before the update
- `target`
- `deviation`: final yield − target, if you give `target`
- `accepted`
- `reason`: null, `outlier` or `switch_latency_unknown`
- the `model` (`tau`, `c`, `count`) after the update

A stored profile keeps one point per 0.25 s. If a later frame in the same 0.25 s bucket overwrote a bad frame, the service does not see the bad frame. Thus `clean_cut` can be different for the live brew and for the service.

## Bean services

### `coffee_assistant.add_bean`

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Unique (case-insensitive), at most 60 characters, not `none`, `Keine`, `unknown` or `unavailable` |
| `note` | no | Free text |
| `shot_time` | no | 10–90 s: the target shot time of the pump throttle for this bean |
| `activate` | no | Default true |
| `ratio`, `profile` | no | The service accepts and ignores these fields. Thus automations for earlier versions continue to operate. A bean has no ratio and no profile (see [bean profiles](../README.md#bean-profiles)) |
| `config_entry_id` | no | The station (coffee station) |

Adds a bean profile in the same way as *Configure*.

- Coffee Assistant saves the name, the note and the target shot time in its own bean file, not in the options of the integration.
- The service does not reload the integration and does not change a brew that runs.
- With `activate`, the bean becomes the active bean. The first bean always becomes active.

Returns `bean_id`, `name`, `active` (and `shot_time` when it is set). If a dashboard button calls the service, the frontend shows an error as a notification. Examples are an empty name or a name that is already in use.

### `coffee_assistant.delete_bean`

Exactly one of:

| Field | Meaning |
|---|---|
| `name` | Bean name (case-insensitive) |
| `bean_id` | Bean id |
| `active: true` | The active bean |

plus optional `config_entry_id`.

- The service does not delete a bean that a [recipe](#recipe-services) uses. *Configure* also does not delete it. The error names the recipes.
- As a delete in *Configure*, the service changes only the bean file of Coffee Assistant. Saved brews keep the name.
- If the bean was the active bean, the newest bean that remains becomes active.
- After you delete the last bean, no bean is active.

Returns `bean_id`, `name`.

## Pump profile services

Profile format: [Pump control → Profile format](pump-control.md#profile-format).

### `coffee_assistant.import_profile`

| Field | Required | Meaning |
|---|---|---|
| `profile` | yes | JSON object or JSON text |
| `overwrite` | no | Default false |
| `activate` | no | Default false |
| `config_entry_id` | no | The station (coffee station) |

Makes sure that a user profile is valid and stores it.

- A label that exists (case-insensitive) is an error, except with `overwrite`. You can never overwrite a built-in label.
- Each error names the reason, for example *needs a pressure sensor*.
- The service makes sure that the `x_params` of the profile are valid and keeps them. These are the values that a recipe can store. An export imports again with them.

Format:

- A profile without `"x_format": 2` is **legacy**. This is a GaggiMate export, or a profile from an earlier export. Its numeric `"pump": 0` becomes a pause (`{"target": "pause"}`). The stored profile gets the marker.
- With the marker, a numeric 0 is 0 % (the pump minimum).
- A GaggiMate `ratio` target at the **top level** becomes a *ratio ≥* exit of the last phase. You can adjust it in the recipe.
  - The value must be a number from 0.5 to 5.
  - The last phase must have room for one more exit (at most 8).
  - If one of these conditions is false, the import stops with an error that names the reason. The service stores nothing.
- If the last phase already has a *weight ≥* or *ratio ≥* exit, the service keeps that exit and drops the top-level ratio.

See [Profile format](pump-control.md#profile-format). Returns `label`, `replaced`, `active` (the label of the active profile), `phases` (number of phases).

### `coffee_assistant.delete_profile`

| Field | Required | Meaning |
|---|---|---|
| `label` | yes | A user profile (not a built-in) |
| `config_entry_id` | no | The station (coffee station) |

Deletes a user profile. If it was active, Standard becomes active. The service does not delete a profile that a [recipe](#recipe-services) uses. The error names the recipes. Returns `label`, `active`.

### `coffee_assistant.export_profile`

| Field | Required | Meaning |
|---|---|---|
| `label` | no | Default: the active profile |
| `config_entry_id` | no | The station (coffee station) |

Returns (response data only) `label`, `builtin`, `active` and `profile`. `profile` is the JSON with these items:

- unknown fields as imported
- the `x_params` from the profile editor
- the format marker `"x_format": 2` (pauses as `{"target": "pause"}`)

If you import the export again, you get the same profile. There is one exception: a profile that still has a top-level `ratio` target that the integration could not convert. Possible causes:

- a value outside 0.5–5
- no room in the last phase
- no room for one more adjustable value

An older version stored such a profile, and it stays as stored. The import does not accept it, and the error names the reason. Before you import it, do one of these steps:

- In the editor, add *Ratio ≥* to the last phase.
- Remove the top-level entry.

The export of a **built-in** profile has *ratio ≥ <its ratio>* in its last phase (in `x_params`, adjustable in the recipe). This is the ratio at which the built-in would stop if you chose it now:

- For the active profile, it is the ratio in use. This also applies after you changed the ratio manually while a recipe is chosen.
- For a different profile, it is the ratio of the chosen recipe if that recipe uses this built-in. If not, it is the target ratio.
- If that ratio is 0, the export has no *ratio ≥* exit.

Thus the imported copy (with its own label) stops automatically, as the built-in does. A duplicate in the profile editor does the same. The service exports *Target time* without changes.

The [profile editor card](card.md#profile-editor-card) does the same without JSON. It communicates with the integration through the [websocket API](brews.md#websocket-api) (`coffee_assistant/profile/…`).

## Recipe services

For the definition of a recipe, see [Recipes](../README.md#recipes). `recipe` is the name of a recipe (case-insensitive) or its id. The id is the attribute `recipe_id` of the *Recipe* select.

### `coffee_assistant.save_recipe`

| Field | Required | Meaning |
|---|---|---|
| `name` | no | Without `name`, or with an empty `name` (for example from an empty template), the service saves the current settings in the chosen recipe. If no recipe is chosen, this is an error. With `name`, the service makes a new recipe with this name and chooses it. The name must be unique (case-insensitive) and have at most 60 characters. It must not be `none`, `—`, `unknown` or `unavailable` |
| `config_entry_id` | no | The station (coffee station) |

Stores these values:

- the active bean
- the active pump profile
- the target ratio
- the grind setting (when it is set)
- the dose (when it is set)
- the values of the settings of the profile

The service stores the ratio but ignores it in these cases (see [Target from the pump profile](auto-stop.md#target-from-the-pump-profile)):

- a profile whose last phase ends the shot
- an own profile without such an exit. You stop this profile manually.

The stored target shot time is the target shot time of the next shot. If the bean has its own target shot time, it is that value. The service sets the *Target shot time* entity to this value. The entity keeps the value also after you choose no recipe.

Returns `recipe_id`, `name`, `created`.

### `coffee_assistant.rename_recipe`

| Field | Required | Meaning |
|---|---|---|
| `recipe` | yes | The recipe |
| `name` | yes | Its new name (same rules as above) |
| `config_entry_id` | no | The station (coffee station) |

Returns `recipe_id`, `name`.

### `coffee_assistant.delete_recipe`

| Field | Required | Meaning |
|---|---|---|
| `recipe` | yes | The recipe |
| `config_entry_id` | no | The station (coffee station) |

Deletes the recipe. If it was the chosen recipe, no recipe is chosen after the delete. The current settings do not change. Saved brews keep the name of the recipe. Returns `recipe_id`, `name`.

Recipes for a [pour-over profile](../README.md#pour-over-recipes) are also recipes:

- If such a recipe is chosen, `save_recipe` saves its bean, grind setting and dose, and the ratio and temperature that you changed. With `name`, it saves them in a new recipe.
- `rename_recipe` and `delete_recipe` operate for them as for espresso recipes.
- There are no built-in recipes.

There is no service for pour-over profiles. To make and edit them, use the [profile editor card](card.md#pour-over-profiles-in-the-profile-editor). It uses the [websocket commands](brews.md#websocket-api) `pourover_profile/*`.

To choose a recipe from an automation, use `select.select_option` on the *Recipe* select (`none` for no recipe).

### `coffee_assistant.clear_value`

Target: the number *Grind setting* or *Dose* of a station. Give it as entities, or as a device, area or label.

- Removes the value of the number. The state becomes `unknown`, and the tile shows "—". `number.set_value` cannot do this.
- The − of the card at the minimum of the range calls this service.
- If the chosen recipe has a value for this number, the recipe then shows as modified.
- If the target is a device, area or label, the service skips the other numbers of the integration.
- If you name a different number of the integration directly, the service does not accept it.
- No response data.
