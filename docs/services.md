# Services

This page lists the services of [Coffee Assistant](../README.md#services). Every service except `clear_value` returns response data. To get the data, use one of these methods:

- In a script, call the service with `response_variable`.
- In **Developer tools → Actions**, call the service with "return response".

**Choose the station.** With one station, you can omit the target. With more stations, give these fields:

- `delete_brew`, `learn_stop_from_brew`: `entry_id` (config entry) or `device_id`.
- Bean, profile and recipe services: `config_entry_id`.

## Contents

- [Brews and the auto-stop](#brews-and-the-auto-stop)
- [Bean services](#bean-services)
- [Pump profile services](#pump-profile-services)
- [Recipe services](#recipe-services)

## Brews and the auto-stop

### `coffee_assistant.delete_brew`

| Field | Required | Meaning |
|---|---|---|
| `brew_id` | yes | Id of a stored brew |
| `entry_id` / `device_id` | no | The station |

Removes a saved brew. The auto-stop and the pump throttle remove its learning sample and calculate their models again.

- Brew count and coffee ground total do not change.
- The service does not delete a brew that still runs or whose auto-stop result is still pending.

Returns `brew_id`, `removed_from_learning` (false if the brew was not in a learning journal) and the auto-stop `model`. The bin icon of the card calls this service.

### `coffee_assistant.learn_stop_from_brew`

| Field | Required | Meaning |
|---|---|---|
| `brew_id` | yes | Id of a stored brew |
| `cut_offset` | yes | Seconds after the brew start (0–600) at which the cut occurred |
| `target` | no | Target in g (0–100). Adds `deviation` to the result. |
| `switch_latency` | no | Seconds (0–5). Replaces the latency stored with the brew. Necessary to learn a brew with the mark `switch_latency_unknown`. |
| `entry_id` / `device_id` | no | The station |

Teaches the auto-stop from a past brew, for example a brew that an earlier automation stopped. The service applies the same checks as for a live shot. A `cut_offset` before the first profile point, or a brew without yield, is an error.

Returns `brew_id`, `cut_offset`, `weight_at_cut`, `flow_at_cut`, `clean_cut`, `final_yield`, `overshoot`, `accepted`, `reason` (null, `outlier` or `switch_latency_unknown`), `deviation` and the `model` after the update.

## Bean services

### `coffee_assistant.add_bean`

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Unique (case-insensitive), at most 60 characters, not `none`, `unknown` or `unavailable` |
| `note` | no | Free text |
| `shot_time` | no | 10–90 s: the target shot time of the pump throttle for this bean |
| `activate` | no | Default true |
| `ratio`, `profile` | no | The service accepts and ignores these fields. Automations for earlier versions continue to work. |
| `config_entry_id` | no | The station |

Adds a bean profile like *Configure* does. With `activate`, the bean becomes the active bean. The first bean always becomes active. Returns `bean_id`, `name`, `active` (and `shot_time` when it is set). If a dashboard button calls the service, the frontend shows an error (for example an empty name) as a notification.

### `coffee_assistant.rename_bean`

| Field | Required | Meaning |
|---|---|---|
| `bean` | yes | Bean id or current name |
| `name` | yes | New name. The rules of `add_bean` apply |
| `config_entry_id` | no | Only with more than one station |

Gives a bean a new name. The id, note, target shot time and use of the bean stay. You can change only the capitals of a name.

A [recipe](#recipe-services) of the bean gets the new name when its name starts with the old bean name and a space. The capitals do not matter. For example, "Old Bag Morning" becomes "New Bag Morning". Other recipes keep their names. A recipe also keeps its name when the new name is taken or too long. The chosen recipe stays chosen. Saved brews keep the old name.

Returns `bean_id`, `name`, `renamed_recipes` (`recipe_id`, `old_name`, `name`) and `skipped_recipes` (`recipe_id`, `name`, `reason`). The `reason` is `recipe_name_taken` or `recipe_name_too_long`.

A new name in *Configure* does the same.

### `coffee_assistant.delete_bean`

Give exactly one of these fields, and optionally `config_entry_id`:

| Field | Meaning |
|---|---|
| `name` | Bean name (case-insensitive) |
| `bean_id` | Bean id |
| `active: true` | The active bean |

| Field | Required | Meaning |
|---|---|---|
| `delete_recipes` | no | Default: off. Also delete the recipes of the bean |

Without `delete_recipes`, the service does not delete a bean that a [recipe](#recipe-services) uses. The error names the recipes. With `delete_recipes`, the service deletes these recipes and the bean. If one of the recipes was chosen, no recipe is chosen after that. *Configure* does not delete a bean that a recipe uses.

Saved brews keep the name. If the bean was the active bean, the newest bean that remains becomes active. Returns `bean_id`, `name`. With `delete_recipes`, it also returns `deleted_recipes` (`recipe_id`, `name`).

## Pump profile services

For the profile format, see [Pump control](pump-control.md#profile-format).

### `coffee_assistant.import_profile`

| Field | Required | Meaning |
|---|---|---|
| `profile` | yes | JSON object or JSON text |
| `overwrite` | no | Default false |
| `activate` | no | Default false |
| `config_entry_id` | no | The station |

Checks a profile and stores it.

- A label that exists (case-insensitive) is an error, except with `overwrite`. You cannot overwrite a built-in label.
- Each error names the reason, for example *needs a pressure sensor*.
- A profile without `"x_format": 2` is a legacy profile (a GaggiMate export, or an earlier export). Its numeric `"pump": 0` becomes a pause. A numeric 0 with the marker is 0 %. The import and the load of a stored profile remove other exits from a pause. A pause without a `duration` is refused.
- A GaggiMate `ratio` target at the **top level** (0.5 to 5) becomes a *ratio ≥* exit of the last phase, adjustable in the recipe. If the last phase already has a *weight ≥* or *ratio ≥* exit, that exit wins.

Returns `label`, `replaced`, `active` and `phases`.

### `coffee_assistant.delete_profile`

| Field | Required | Meaning |
|---|---|---|
| `label` | yes | A user profile (not a built-in) |
| `config_entry_id` | no | The station |

Deletes a user profile. If it was active, Standard becomes active. The service does not delete a profile that a [recipe](#recipe-services) uses. The error names the recipes. Returns `label`, `active`.

### `coffee_assistant.export_profile`

| Field | Required | Meaning |
|---|---|---|
| `label` | no | Default: the active profile |
| `config_entry_id` | no | The station |

Returns `label`, `builtin`, `active` and `profile` (the JSON with `x_params` and `"x_format": 2`). If you import the export again, you get the same profile. The export of a **built-in** profile has the exit *ratio ≥ <its ratio>* in its last phase (adjustable in the recipe). Thus the imported copy stops like the built-in. If that ratio is 0, the export has no exit. The service exports *Target time* without changes.

The [profile editor card](card.md#profile-editor-card) does the same without JSON.

## Recipe services

For the definition of a recipe, see [Recipes](../README.md#recipes). `recipe` is the name of a recipe (case-insensitive) or its id. The id is the attribute `recipe_id` of the *Recipe* select.

### `coffee_assistant.save_recipe`

| Field | Required | Meaning |
|---|---|---|
| `name` | no | Without `name` (or with an empty one), the service saves the current settings in the chosen recipe. If no recipe is chosen, this is an error. With `name`, the service makes a new recipe with this name and chooses it. The name must be unique (case-insensitive), have at most 60 characters and must not be `none`, `—`, `unknown` or `unavailable`. |
| `config_entry_id` | no | The station |

Stores the active bean, the active pump profile, the target ratio, the grind setting and the dose (when set), and the settings of the profile. A recipe for a profile that has its own target stores the ratio but ignores it. Returns `recipe_id`, `name`, `created`.

### `coffee_assistant.rename_recipe`

| Field | Required | Meaning |
|---|---|---|
| `recipe` | yes | The recipe |
| `name` | yes | Its new name (same rules as above) |
| `config_entry_id` | no | The station |

Returns `recipe_id`, `name`.

### `coffee_assistant.delete_recipe`

| Field | Required | Meaning |
|---|---|---|
| `recipe` | yes | The recipe |
| `config_entry_id` | no | The station |

Deletes the recipe. If it was the chosen recipe, no recipe is chosen afterwards. The current settings do not change. Saved brews keep the name. Returns `recipe_id`, `name`.

Recipes for a [pour-over profile](../README.md#pour-over) are also recipes. `save_recipe` stores their bean, grind setting, dose, and the ratio and temperature that you changed. There is no service for pour-over profiles. Use the [profile editor card](card.md#profile-editor-card).

To choose a recipe from an automation, use `select.select_option` on the *Recipe* select (`none` for no recipe).

### `coffee_assistant.clear_value`

Target: the number *Grind setting* or *Dose* of a station, as entities, device, area or label.

Removes the value of the number. The state becomes `unknown`, and the tile shows "—". `number.set_value` cannot do this. The service does not accept another number of the integration. If the chosen recipe has a value for this number, the recipe then shows as modified. No response data.
