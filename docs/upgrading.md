# Upgrading from DiFluid Microbalance

## From DiFluid 0.7.0 / 1.0.0b to DiFluid 1.0.0 + Coffee Assistant 1.0.0

DiFluid Microbalance 1.0.0 is only a scale integration (weight, flow, timer, battery, tare and timer buttons, scale settings, key presses). All brew functions moved to **Coffee Assistant**: brew detection and history, the auto-stop, pump profiles and pump throttle, beans, recipes, the brew card and the profile editor. Your data moves with them. Coffee Assistant imports it from DiFluid.

If you have an older version (0.5.1 and before), update to the versions above in one step. The import converts the old layouts of beans, profiles and the learning store. It does this in the same way as the older DiFluid versions at their first start.

### What changes for you

- The brew entities, services, the event, the card and the websocket commands now belong to Coffee Assistant. They have **new names** (tables below). You must change the dashboards, automations and scripts that use them.
- The entities are on a new device, the **coffee station**, not on the device of the scale.
- The entities of the scale (weight, flow rate, timer, battery, device state, connected, tare, timer buttons, auto timer start/stop, weight unit, key press) do not change.
- New: a **Brew** switch per station. It starts and ends a brew from Home Assistant (see [Brew switch](brews.md#brew-switch)). It starts only with a scale that is connected and sends a weight.
- New: a **Tare** button per station. It tares the scale (see [Tare button](brews.md#tare-button)). If the station has the same name as the scale, its ID is `button.<station>_tare_2`. The reason: the tare button of the scale already has `button.<station>_tare`.
- Not moved: the customisations of the old brew entities (their names, icons, areas, labels and disabled state). DiFluid removes them from the entity registry when it updates. Set them again on the new entities.

### Steps

1. **Back up.** Make a Home Assistant backup, or at least copy `.storage/core.config_entries` and `.storage/difluid_scale.*`. See [Going back](#going-back).
2. **Update DiFluid Microbalance to 1.0.0** in HACS, then restart Home Assistant.
   - At the first start, DiFluid removes the brew entities from the entity registry.
   - It shows the repair issue *Brew features of &lt;scale&gt; moved to Coffee Assistant*.
   - It does **not** change your stored brews, learning, beans, recipes and options yet.
3. **Install Coffee Assistant** in HACS (see the [README](../README.md#installation)), then restart Home Assistant.
4. **Add the station.** Go to Settings → Devices & services → Add integration → Coffee Assistant → **Import data from DiFluid** (German: *Daten aus DiFluid übernehmen*). Select your scale and give the station a name.
   - The flow offers the import only for a DiFluid that you updated to 1.0.0 and restarted, as in step 2.
   - With an older DiFluid, the flow tells you to update it first. It offers no import.
   - The import reads all data first. If it cannot read a file, it creates nothing.
   - The import moves these data:
     - the stored brews (with their flow profiles),
     - the learned stop model with its journal, the pump throttle learning, the measured switch latencies,
     - beans, recipes and your own pump profiles,
     - all brew options: brew detection, dose range, grind range, bean definitions, the machine switch and the pump power entity.
5. **Give the station the same name as your old scale** (for example *Microbalance*). Then the new entity IDs are the old IDs, and dashboards and automations continue to operate for most entities. The tables below show the exceptions, for example the new Tare button, whose ID then gets a `_2`.
6. **Update dashboards, automations and scripts** with the tables below: brew card, tile features, services, the event, and the entity IDs that changed.
7. **Done.** After the import, DiFluid deletes its old stores and the old brew options. The repair issue closes automatically.

An import never overwrites data. It always creates a **new** station. If another station already has data or uses the same scale, the flow asks for confirmation first. You can import a DiFluid scale one time. When the import is complete, the station does not use the data of DiFluid any more. You can remove the DiFluid scale later, and the station continues to operate.

### Entities

`<old device>` is the name of the device of your DiFluid scale (for example `microbalance`). `<station>` is the name that you gave the station. Names, keys and units do not change. Only the part before the name changes. The brew card and the integration use the **key** internally.

| Platform | Key | Name | Old entity ID | New entity ID |
|---|---|---|---|---|
| sensor | `last_dose` | Last dose | `sensor.<old device>_last_dose` | `sensor.<station>_last_dose` |
| sensor | `last_yield` | Last yield | `sensor.<old device>_last_yield` | `sensor.<station>_last_yield` |
| sensor | `brew_ratio` | Brew ratio | `sensor.<old device>_brew_ratio` | `sensor.<station>_brew_ratio` |
| sensor | `brew_duration` | Brew duration | `sensor.<old device>_brew_duration` | `sensor.<station>_brew_duration` |
| sensor | `brew_count` | Brew count | `sensor.<old device>_brew_count` | `sensor.<station>_brew_count` |
| sensor | `coffee_total` | Coffee ground total | `sensor.<old device>_coffee_ground_total` | `sensor.<station>_coffee_ground_total` |
| sensor | `stop_latency` | Learned stop latency | `sensor.<old device>_learned_stop_latency` (*) | `sensor.<station>_learned_stop_latency` |
| sensor | `stop_switch_latency` | Last switch latency | `sensor.<old device>_last_switch_latency` | `sensor.<station>_last_switch_latency` |
| sensor | `stop_drip` | Stop drip | `sensor.<old device>_stop_drip` | `sensor.<station>_stop_drip` |
| sensor | `stop_samples` | Stop learning samples | `sensor.<old device>_stop_learning_samples` | `sensor.<station>_stop_learning_samples` |
| sensor | `stop_deviation` | Stop deviation | `sensor.<old device>_stop_deviation` | `sensor.<station>_stop_deviation` |
| sensor | `predicted_shot_time` | Predicted shot time | `sensor.<old device>_predicted_shot_time` | `sensor.<station>_predicted_shot_time` |
| sensor | `last_pump_power` | Last pump power | `sensor.<old device>_last_pump_power` | `sensor.<station>_last_pump_power` |
| sensor | `throttle_power_exponent` | Pump power exponent | `sensor.<old device>_pump_power_exponent` | `sensor.<station>_pump_power_exponent` |
| sensor | `throttle_samples` | Pump throttle learning samples | `sensor.<old device>_pump_throttle_learning_samples` | `sensor.<station>_pump_throttle_learning_samples` |
| number | `dose_correction` | Dose correction | `number.<old device>_dose_correction` | `number.<station>_dose_correction` |
| number | `target_ratio` | Target ratio | `number.<old device>_target_ratio` | `number.<station>_target_ratio` |
| number | `target_shot_time` | Target shot time | `number.<old device>_target_shot_time` | `number.<station>_target_shot_time` |
| number | `throttle_floor` | Pump minimum | `number.<old device>_pump_minimum` (*) | `number.<station>_pump_minimum` |
| number | `standard_pump_power` | Standard pump power | `number.<old device>_standard_pump_power` | `number.<station>_standard_pump_power` |
| number | `allonge_flow` | Allongé flow target | `number.<old device>_allonge_flow_target` | `number.<station>_allonge_flow_target` |
| number | `full_flow` | Flow at 100 % | `number.<old device>_flow_at_100` | `number.<station>_flow_at_100` |
| number | `grind_setting` | Grind setting | `number.<old device>_grind_setting` | `number.<station>_grind_setting` |
| number | `fallback_dose` | Dose | `number.<old device>_dose` | `number.<station>_dose` |
| select | `bean` | Bean | `select.<old device>_bean` | `select.<station>_bean` |
| select | `throttle_mode` | Pump throttle | `select.<old device>_pump_throttle` | `select.<station>_pump_throttle` |
| select | `pump_profile` | Brew profile | `select.<old device>_pump_profile` | `select.<station>_pump_profile` |
| select | `recipe` | Recipe | `select.<old device>_recipe` | `select.<station>_recipe` |
| switch | `brew_ready` | Prepare brew | `switch.<old device>_prepare_brew` | `switch.<station>_prepare_brew` |
| switch | `throttle_learning` | Pump throttle learning | `switch.<old device>_pump_throttle_learning` | `switch.<station>_pump_throttle_learning` |
| switch | `brew` | Brew | – (new) | `switch.<station>_brew` |
| button | `tare` | Tare | – (new. The tare button of the scale stays `button.<old device>_tare`.) | `button.<station>_tare`, or `button.<station>_tare_2` if the station has the same name as the old scale |
| button | `reset_stop_learning` | Reset stop learning | `button.<old device>_reset_stop_learning` | `button.<station>_reset_stop_learning` |
| button | `reset_throttle_learning` | Reset pump throttle learning | `button.<old device>_reset_pump_throttle_learning` | `button.<station>_reset_pump_throttle_learning` |
| event | `auto_stop` | Auto-stop | `event.<old device>_auto_stop` | `event.<station>_auto_stop` |
| event | `throttle` | Pump throttle | `event.<old device>_pump_throttle` | `event.<station>_pump_throttle` |

(*) An installation can still have the old entity ID if you updated it from a version in which the entity had another name:

- The *Pump minimum* number had the name *Pump throttle floor* (`…_pump_throttle_floor`).
- The *Learned stop latency* sensor had the name *Stop latency* (`…_stop_latency`).

The new entities get their IDs from their current name.

Entity IDs follow the name of the station. If the name of the station is different from the old device name, search your automations, scripts and dashboards for the old prefix. Home Assistant keeps history per entity ID. Thus, if you use the same IDs again, your graphs stay (not tested for each statistic).

The unique IDs of the entities are new, because they follow the station. For this reason, the integration cannot keep the old entities.

### Event

| Old | New |
|---|---|
| `difluid_scale_brew_completed` | `coffee_assistant_brew_completed` |

The data fields are the same: `entry_id`, `device_id`, `brew_id`, `start`, `dose`, `dose_source`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `recipe_modified`, `grind`, `grind_step`, `target`, `target_source`, `metrics`, `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off`, `throttle`, `updated`. `entry_id` and `device_id` now name the station. If an automation filters on the `device_id` of the scale, change it to the `device_id` of the station.

The event entities *Auto-stop* and *Pump throttle* are in the entity table above. Their event types do not change.

### Services

The fields do not change. Only the domain changes. `entry_id`, `device_id` and `config_entry_id` now name the station.

| Old | New |
|---|---|
| `difluid_scale.delete_brew` | `coffee_assistant.delete_brew` |
| `difluid_scale.learn_stop_from_brew` | `coffee_assistant.learn_stop_from_brew` |
| `difluid_scale.add_bean` | `coffee_assistant.add_bean` |
| `difluid_scale.delete_bean` | `coffee_assistant.delete_bean` |
| `difluid_scale.import_profile` | `coffee_assistant.import_profile` |
| `difluid_scale.delete_profile` | `coffee_assistant.delete_profile` |
| `difluid_scale.export_profile` | `coffee_assistant.export_profile` |
| `difluid_scale.save_recipe` | `coffee_assistant.save_recipe` |
| `difluid_scale.rename_recipe` | `coffee_assistant.rename_recipe` |
| `difluid_scale.delete_recipe` | `coffee_assistant.delete_recipe` |
| `difluid_scale.clear_value` | `coffee_assistant.clear_value` |

### Websocket commands

For your own frontends: the prefix changes. The commands and their data stay the same.

| Old | New |
|---|---|
| `difluid_scale/brews` | `coffee_assistant/brews` |
| `difluid_scale/brew` | `coffee_assistant/brew` |
| `difluid_scale/subscribe_brews` | `coffee_assistant/subscribe_brews` |
| `difluid_scale/subscribe_live` | `coffee_assistant/subscribe_live` |
| `difluid_scale/profile` | `coffee_assistant/profile` |
| `difluid_scale/recipes` | `coffee_assistant/recipes` |
| `difluid_scale/profile/list` | `coffee_assistant/profile/list` |
| `difluid_scale/profile/get` | `coffee_assistant/profile/get` |
| `difluid_scale/profile/validate` | `coffee_assistant/profile/validate` |
| `difluid_scale/profile/preview` | `coffee_assistant/profile/preview` |
| `difluid_scale/profile/save` | `coffee_assistant/profile/save` |
| `difluid_scale/profile/duplicate` | `coffee_assistant/profile/duplicate` |
| `difluid_scale/profile/delete` | `coffee_assistant/profile/delete` |

The live message `live_ready` has one additional field, `basic_mode`.

### Card

| Old | New |
|---|---|
| Resource `/difluid_scale/difluid-brew-card.js?v=<version>` | `/coffee_assistant/coffee-assistant-card.js?v=<version>` |
| `type: custom:difluid-brew-card` | `type: custom:coffee-assistant-brew-card` |
| `type: custom:difluid-profile-editor` | `type: custom:coffee-assistant-profile-editor` |
| tile feature `custom:difluid-profile-preview` | `custom:coffee-assistant-profile-preview` |
| tile feature `custom:difluid-bean-select` | `custom:coffee-assistant-bean-select` |
| tile feature `custom:difluid-recipe-select` | `custom:coffee-assistant-recipe-select` |
| tile feature `custom:difluid-grind-select` | `custom:coffee-assistant-grind-select` |
| theme variable `--difluid-pump-color` | `--coffee-assistant-pump-color` |

The card options (`title`, `chart_height`, `expand_when_active`, `flow_smoothing`, `entity`, `profile`) do not change. `device_id` (and `entry_id`) must name the **station**, not the scale. The cards find their entities through it. Coffee Assistant registers its resource by itself (storage mode). DiFluid 1.0.0 removes its old resource. In YAML mode, change the `url` manually and remove the old resource:

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.0.0
      type: module
```

### Options

The option keys do not change. The import moves them as they are: `tail_seconds`, `min_duration`, `min_yield`, `dose_min`, `dose_max`, `stability_tolerance`, `stability_seconds`, `dose_lookback_minutes`, `stop_switch` (the **machine switch**, the key keeps its old name), `pump_power`, `beans`, `grind_min`, `grind_max`, `grind_step`. They are now the options of the station (Settings → Devices & services → Coffee Assistant → Configure). The menu entry for brew detection and the switch is *Brew detection and machine switch*.

### Repair issues

The repair issues of the brew functions get new IDs under Coffee Assistant:

- The machine switch is missing or unavailable, or does not report off in time.
- The auto-stop could not turn off the machine.
- A pump profile with a pause and the auto stop timing of the scale.
- The pump minimum is not measured.

The repair issue of DiFluid (*Brew features of &lt;scale&gt; moved to Coffee Assistant*, German: *Brühfunktionen von … sind zu Coffee Assistant umgezogen*) closes after the import.

### Going back

A backup is the safe way back. Without a backup, this occurs:

- **DiFluid 1.0.0 stores its config entry as version 1.6.** DiFluid 0.7.0 and 1.0.0b9 convert only entries with an *older* minor version. Thus they accept an entry that is already at 1.6 and load it without a change. (This version does not accept a DiFluid version with a newer major version. That does not apply here.)
- **Back before the import:** DiFluid deleted nothing. DiFluid 1.0.0 keeps the old stores and options as they are until the import is complete. The older version loads them and creates its brew entities again.
- **Back after the import:** DiFluid 1.0.0 deleted its old stores and the brew options when the import was complete. The older version then starts **without** brews, learning, beans and recipes. The data is now in the files of Coffee Assistant. DiFluid 0.7.0 / 1.0.0b9 cannot read them. To get the old state back, restore the backup from step 1.
- **If you remove a station** in Coffee Assistant, Coffee Assistant deletes its brews, learning, beans and recipes. If you remove the DiFluid scale, DiFluid deletes its old files and its import marker.
- You can do the import again only while DiFluid still has its data. After the import, DiFluid marks the scale as imported, and the flow does not offer it again.

## From 1.0.x to 1.1.0

1.1.0 adds [pour-over](../README.md#pour-over): pour-over profiles, pour-over recipes and a guided brew on the card. Espresso recipes, stored brews and options stay as they are. The data format only got optional fields. Read the points below about your beans, your automations and your dose range.

- **Pour-over is new.**
  - The select for the profile now also lists the pour-over profiles (after the pump profiles).
  - The *Recipe* select also contains pour-over recipes.
  - A pour-over starts only with the timer of the scale or the *Brew* switch. A countdown of 5 seconds comes first.
  - A pour-over never operates the machine.
  - You do not have to change anything for it. See [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **The select has the name *Brew profile*.** Its old name was *Pump profile*. Its entity ID (`select.<station>_pump_profile`) and the existing options do not change.
- **A bean is only a bean** (name, note, target shot time).
  - **Before you update, write down the ratio and the pump profile of each bean.** The bean form does not show them any more. The values stay in your data, but the integration does not use them.
  - A new bean choice, in each brew method, changes only the bean. It does not change the ratio or the pump profile any more.
  - Put the ratio and the pump profile into a **recipe**, or set the number *Target ratio* and the *Brew profile* select yourself.
  - The integration does not remember a manually set ratio per bean any more.
- **The integration moves your beans at the first start.**
  - The integration does not save beans in its options any more. It saves them in the bean file of Coffee Assistant.
  - The first start of 1.1.0 copies your beans into this file. You do not have to do anything, and the options stay as they were.
  - From then on, the bean file counts. *Configure* and the services `add_bean` and `delete_bean` change it. The integration ignores beans that are still in the options.
  - The select, the entities and the active bean do not change. See [Going back from 1.1.0](#going-back-from-110).
- **`add_bean`.** The service still accepts the fields `ratio` and `profile` and ignores them. Thus existing automations continue to operate. The response does not contain `ratio`, `ratios` and `profile` any more.
- **The default dose range is 12 to 40 g** (it was 12 to 25 g).
  - This applies to an installation that has no stored value, that is, an installation that never saved the detection options in *Configure*.
  - An installation that saved them keeps the saved range.
  - If you want the old range, set the maximum back to 25 g in *Configure*.
  - With the larger range, a cup with the yield that you put back on the scale after the brew can become the dose of the next brew. Weigh the coffee again before the next brew, or make the range smaller.
- **A new installation has a target ratio of 0.** Thus the auto-stop sets no target until you set the ratio (number *Target ratio*) or choose a recipe with a ratio.

### Going back from 1.1.0

Make a backup before you return to the older version. Versions before 1.1.0 do not know pour-over and ignore it.

**Recipes.** 1.0.x does not know pour-over profiles. Thus it shows a recipe with a pour-over profile as an espresso recipe without its pump profile.

- If you choose such a recipe, the older version applies only its bean, grind setting and dose.
- It does not apply a pour-over ratio. When it starts, the older version fills the empty ratio of the recipe with its current target ratio.
- The ratio and the temperature that you changed on such a recipe are lost the **next time the older version writes the recipe store**. When you update later, the recipe then uses the defaults of the profile again.
- **Delete the recipes that use a pour-over profile before you return to the older version**, if you do not want them in the recipe list of the older version.
- The older version does not read the pour-over profiles. They cause no problem. The file stays in place, and 1.1.0 uses it again.

**Stored pour-over brews** stay in the brew list. Nobody tested how the older version shows them. A pour-over brew that **runs** at that moment stays in the brew store. It is gone the next time the older version writes that store.

**Beans.** In 1.1.0, the beans are in the bean file of Coffee Assistant. 1.0.1 reads its beans from the options of the integration, and 1.1.0 does not change these options any more. 1.1.0 copies the beans that are in the options at its first start.

- Thus 1.0.1 sees the beans **as they were when you updated**:
  - A bean that you **added** in 1.1.0 is not there.
  - A bean that you **renamed or edited** shows its old name and values.
  - A bean that you **deleted** is still there.
- Add or correct these beans again in the older version.
- A **recipe** that uses a bean that you added in 1.1.0 still loads in 1.0.1, but 1.0.1 does not know the bean. If you choose the recipe:
  - 1.0.1 applies its other settings.
  - The active bean stays.
  - The recipe counts as changed in its bean.
  - A warning ("its bean is gone") goes to the log.
- If you change between the versions more than one time, you can lose bean changes. When 1.0.1 writes the bean file, it drops the list of beans. A later update then copies the beans from the options again, as they are at that time.

(Read from the code of v1.0.1, not tested on an installation.)

## From 1.1.2 to 1.1.3

1.1.3 changes the pump profiles (flow phases, weight exits) and the pour-over chart. It adds the replay of stored pour-over brews and one setting. You do not need to do anything. The stored data keep their format. Without the new setting, everything works as before, except the changes below.

- **Replay of a stored pour-over brew.** The card plays a stored pour-over brew in the pour-over view, in real time. The badge says *Replay*. There is no countdown. See [Pour-over](card.md).
- **Smoother pour-over chart.** The *now* line and the end of the curves move with the clock. The axes grow smoothly when the brew needs more room. With the system setting "reduce motion", the chart changes at once.
- **Hold − and + to repeat the step.** A tap is still one step. If you hold the button, the card repeats the step, and it gets faster after some time. This applies to the tile, the grind and dose rows, the recipe values, the target time and ratio buttons of the profile preview, and the values in the profile editor. The card sends the value when you let go.
- **Profile editor.** An open phase keeps the position of its number, name, handle and fold button. To close the open phase, tap it in the preview again. Then no phase is open or highlighted.
- **Weight and ratio exits.**
  - A phase with a weight or ratio exit in the middle of a profile now ends at the **second fresh scale frame in a row** that meets the target. Before, the target had to hold for 1 s. This removes an overshoot of 4 to 5 g at 3 to 4 g/s.
  - A repeated frame (a clock tick without new scale data) does not count. A frame below the target starts the count again.
  - A flow exit still needs 1 s. The last phase and the auto-stop work as before.
- **Minimum of 1 g.** A weight target is at least 1 g. The profile editor, `import_profile` and the value of a recipe do not accept less. A stored profile or recipe with less than 1 g continues to load and runs with 1 g. The stored value does not change.
- **Start of a flow phase.**
  - The flow phase starts at the power that the pump model predicts for its target flow. The model works from the first shot, also if it learned nothing yet.
  - The scale flow counts only if it is reliable: frames of this shot, no power change and no weight jump in the last 3.5 s, and the flow does not still rise.
  - After a pause (for example a bloom), the flow phase uses *Flow at 100 %*. The start power is at least half of 100 % in profile %. Without that setting, it starts at 100 %, as before.
  - After a pause, the controller does not turn the power up while the flow that the scale shows is still rising. It waits for this at most 9 s. It turns the power down as before.
  - A flow phase does not change the learned pump model. Only the Target time throttle learns, as before.
- **Start pair for each recipe.** At the end of a shot, the integration stores the last steady pair (physical power and flow) of the shot's flow phases or of its Target time throttle for the chosen recipe. The next shot with this recipe starts a flow phase from this pair. A pair counts only if the power was stable for 3.5 s and the flow was flat for 4 s. A pair at a power where the pump model has hardly any flow is not used. A recipe without a pair, and a shot without a recipe, start as before. The pairs are in the recipe storage (key `pairs`). When you delete a recipe, its pair is deleted too.
- **Stronger correction.** The controller corrects a flow that is off target with a gain of 0.85 (before: 0.7). The wait between two changes, the largest step and the tolerance do not change.
- **New setting *Flow at pump minimum*** (g/s, a number entity of the station, 0 = not measured). It is the flow that your pump supplies at the *Pump minimum*. It needs *Flow at 100 %*. With both values, the pump model knows the flow at low powers and chooses start powers more exactly. Without it, the pump model is the same as in 1.1.2. To measure it:
  1. Remove the portafilter. Put the cup on the scale.
  2. Set the pump to the *Pump minimum* and run it for 10 s.
  3. Enter the steady flow that the scale shows.
- **Stored brews.** A brew with flow phases now also stores `flow_phases` (start power, source, lower limit, reason for not using the scale flow). Older brews have no `flow_phases`. They load as before.

Tested on an installation.

## From 1.1.3 to 1.1.4

1.1.4 changes how a pump profile ends. It also changes the flow controller after a pause, the card colours and one attribute of the *Brew profile* select. You do not need to do anything. The entities, the services and the options do not change. Your stored profiles, recipes and brews load as before.

- **Time is an exit.** A phase of a pump profile ends at one of its exits: weight, flow, ratio or time.
  - The profile editor has no *Max. duration* field any more. *Time ≥* is an exit in the exit list. It has 0.5 to 600 s, one for each phase. A new phase starts with *Time ≥ 30 s*.
  - A phase needs at least one exit. The editor does not remove the last exit of a phase.
  - A stored phase keeps its duration as its time exit. A recipe value "duration" now sets that time exit.
- **The last phase ends the shot.** With a machine switch, the end of the last phase turns off the machine switch, in the same way as an auto-stop cut. The pump does not return to 100 %. See [Auto-stop → End of the profile](auto-stop.md#end-of-the-profile).
  - Your own profile with a short last phase now ends after the time of that phase. Before, the pump returned to 100 % and the shot continued until you stopped it or the auto-stop cut.
  - To keep a long last phase, give it a longer time exit or a weight or ratio exit.
  - The profile previews and the brew chart end with the last phase. They show no return to 100 %.
- **A phase without a time exit ends after 600 s at the latest.** The export writes `duration: 600` for such a phase, because the GaggiMate format needs a `duration`.
- **New end reason `profile_end`.** The profile record of a stored brew has `profile_end_reason: profile_end`. The `cut` event has `target_source: profile_end`. The brew card shows "profile end" in place of a target. The stored brew keeps its planned `target` and `target_source`.
- **Flow phase after a pause: the controller waits for a flat flow.** Before, the controller waited only while the flow rose. Now it turns the power up only when the flow of the last 3 s is flat. It still waits 9 s at the most. It turns the power down as before. A scale that sends fewer than about 8 values in 3 s never gives a flat flow. The controller then raises the power 9 s after the start of the phase.
- **The "no coffee" deadline is removed.** The integration does not calculate or publish it any more.
  - The attributes `first_drop_deadline`, `running_first_drop_deadline` and `running_first_drop_deadline_at` of the *Brew profile* select are removed. An automation or template that reads them must change.
  - A new brew has no `first_drop_deadline` field. A stored brew keeps the field.
  - A profile with `x_first_drop_deadline` still loads. The integration ignores the key and does not write it.
- **New card colours.** The pump line is petrol. A light area shows under it in the brew chart. Hints and "modified" marks use the warning text colour `ha-color-on-warning-quiet` of Home Assistant. The legend does not name the profile any more. To get the yellow pump line back, set `coffee-assistant-pump-color: var(--yellow-color)` in your theme.

### Going back to 1.1.3

1.1.3 needs a `duration` in each phase. It does not load a profile that has a phase without one.

1. Before you go back, give each phase a time exit in the profile editor. Then save the profile.
2. Or restore the stores of the profiles and recipes from a backup that you made before the update.

Tested on an installation.

## From 1.1.4 to 1.1.5

1.1.5 changes the exit conditions in the profile editor. You do not need to do anything. The entities, the services, the options and the data format do not change. Your stored profiles, recipes and brews load as before.

- **Exits keep the order of use.** A new exit is the last row. A type change keeps the row in place.
- **Each type once.** A phase has *Weight*, *Ratio* and *Time* once, and *Flow* twice (one *≥* and one *≤*). The editor turns off a type that is taken.
- **Band for a second flow.** A second *Flow* exit gets a start value that forms a band: half or double the other flow.
- **No exit counter.** The "n of m" counter is removed.
- **Built-in profiles.** The *≥* button of the *Time* row is off.
- **A profile with repeated exits.** The profile still runs. The editor shows the error when you open the profile. Remove the repeated exit before you save.

### Going back to 1.1.4

The data format did not change. Install 1.1.4 over 1.1.5. Stored profiles, recipes and brews load as before.

## From 1.1.5 to 1.2.0a3

1.2.0a3 is a **pre-release** for the first test of the optional [pressure sensor](pressure.md) on a machine. You do not need to do anything. Without a pressure sensor, the integration works as in 1.1.5. The stored data keep their format, and the new fields are additive.

- **New option step *Pressure sensor*** (**Configure → Pressure sensor**): the pressure sensor and the *Maximum machine pressure* (1–16 bar, default 9). The option is empty by default. See [Set up the sensor](pressure.md#set-up-the-sensor).
- **With a sensor:**
  - The brew record gets the fields `pressure`, `pressure_lost` and the metrics `peak_pressure` and `mean_pressure`. Brews that you recorded before have none of them.
  - The brew card shows the pressure line, the tile *Pressure* and more. See [Pressure on the brew card](pressure.md#pressure-on-the-brew-card).
  - Pump profiles can have pressure phases, pressure caps and pressure exits. Two new built-in profiles, *Classic 9 bar* and *Lever 9→6 bar*, are in the list.
  - The *Brew profile* select has the attributes `pressure_sensor` and `max_pressure`.
- **Without a sensor:** a profile with a pressure phase or a pressure exit is unavailable (select attribute `unavailable_profiles`). The import and the editor refuse such a profile. The two new built-in profiles are not in the list.
- **Colours in the profile preview and the profile editor.** The pump line stays petrol as in 1.1.5. The pressure line and the pressure phases are raspberry. The theme variable `coffee-assistant-pressure-color` (fallback `color-36`) sets the raspberry. You do not need to change anything.
- **Websocket keys.** The new keys for your own frontends are in [Websocket API](brews.md#websocket-api).
- **Live messages changed (only for your own frontends).** The brew card of this version reads the new format. A frontend of your own that reads `throttle.power` from `live_start` or `live_points` must read `power_points` and `power_reset` instead. It must also keep the last value of a key that is absent. See [Websocket API](brews.md#websocket-api). The brew card and the card resource need no change.
- **Pressure control on the pump device (optional).** If the pump runs the new ESPHome component `psm_pump` ([`esphome/README.md`](../esphome/README.md)) and has a working pressure sensor in the options, pressure phases and caps run on the ESP32. The integration finds the device itself. A new option **Pressure control on the pump device** is in **Configure → Pressure sensor**. It is on by default. It does nothing when the device does not have the five entities of the component. Turn it off to run the control in Home Assistant again. See [Device mode](pressure.md#device-mode-pressure-control-on-the-esp32). The component is new: your ESP32 keeps its firmware until you change its configuration and flash it. Nothing changes on a device that you do not update.
- **Flow control and flow exits are faster.** This applies to pump profiles. Flow phases wait about 2.75 s between corrections (before: 3.5 s) and learn the lag of your pump. A `flow` exit fires after 0.5 s (before: 1 s). The first shots can differ from 1.1.5. The pump throttle with a target time starts a shot with the dead time that it measured in the shot before. See [Flow phases](pump-control.md#flow-phases). The new learned values (flow lag, dead time, and with a pressure sensor the pair of power and pressure) are additive keys in the learning store. *Reset pump throttle learning* deletes them.
- **Pressure control in Home Assistant.** It reads every new sensor value and looks ahead about 0.2 s. A sensor value that is older than 2.5 report intervals (at least 0.5 s) no longer steers. See [Report rate of the sensor](pressure.md#report-rate-of-the-sensor).
- **Brew button on the card.** The button changes its label and state when you tap it, not when the answer comes. If the call fails, it goes back. It is not greyed any more while the call runs. A second tap during the call does nothing.
- **Brew card load.** The card redraws less often, and it stops when you cannot see it (other tab, other view, scrolled away). It draws again at once when you come back. You do not need to change anything.
- **Version.** The card version and the integration version are both 1.2.0a3. For a dashboard in YAML mode, change `?v=` in the resource URL.

### Going back from 1.2.0a3

Make a backup before you return to 1.1.5.

- Delete the pump profiles with pressure phases, pressure caps or pressure exits first. 1.1.5 does not know them. Nobody tested what 1.1.5 does with such a profile.
- A recipe that uses such a profile also needs a change. Choose another profile for it.
- The new brew fields (`pressure`, `pressure_lost`, `peak_pressure`, `mean_pressure`) are additional keys in the brew store. Nobody tested how 1.1.5 handles them.
- The option *Pressure sensor* stays in the options of the entry. This includes the new option for the pump device. Nobody tested what 1.1.5 does with it.
- The learning store has new keys (`flow_delays`, `dead_time`, `pressure_pair`, `pressure_exp`). Nobody tested what 1.1.5 does with them.
- Set a pump device that runs `psm_pump` back to the mode `power` first (the integration does this at the end of each shot). 1.1.5 does not use the mode.

Not tested on an installation.

## From 1.2.0a3 to 1.2.0a4

1.2.0a4 is a **pre-release**. It makes the first steps easier and removes a group of entities that did nothing on some stations. One change can break your automations.

### Breaking change: pump entities only with a relay

A station without a **machine switch** no longer has the 14 pump entities. A station whose machine switch is a **socket** does not have them either (see below). At the first start with 1.2.0a4, the integration removes them from the entity registry:

- Select: *Pump throttle*.
- Numbers: *Target shot time*, *Pump minimum*, *Standard pump power*, *Allongé flow target*, *Flow at 100 %*, *Flow at pump minimum*.
- Sensors: *Predicted shot time*, *Last pump power*, *Pump power exponent*, *Pump throttle learning samples*.
- Switch: *Pump throttle learning*.
- Button: *Reset pump throttle learning*.
- Event: *Pump throttle*.

What this means for you:

- An automation, script or dashboard card that uses one of these entities runs into nothing. It finds no entity. Remove the entity from it, or set a machine switch (see below).
- The select *Brew profile* stays on every station. It also lists the pour-over profiles.
- The learned data stay stored. Nothing is deleted from the stores (the learning store, the brews and the recipes). The data are in use again when the entities come back.
- A station that already has a machine switch does not change. It has the new option *Switch type* with the value *Relay*, because no type was stored: the Brew switch turns on the machine switch as before, and the 14 entities stay.

**If your machine switch is a smart socket,** go to **Configure → Brew detection and machine switch** and set *Switch type* to *Socket*. A socket can only stop. The station reloads and removes the 14 pump entities. After that, the Brew switch only starts the recording: it does not turn the socket on, and not off, and the auto-stop still turns the socket off at the target. Start the machine yourself. A socket cannot have pump power: remove the *Pump power* entity first, or the form shows an error. You can set the type back to *Relay* at any time. The entities come back with the same entity IDs, names, icons, areas and labels that they had before: Home Assistant keeps these data of a removed entity as long as the Coffee Assistant entry exists.

To get the entities back, go to **Settings → Devices & services → Coffee Assistant → Configure** and choose a **machine switch** with the type *Relay* in **Brew detection and machine switch**. The station reloads, and it makes the entities again. Home Assistant gives them back the entity ID, name, icon, area, labels and *disabled* state that they had before (it keeps them in `deleted_entities`). If you delete the Coffee Assistant entry itself, Home Assistant keeps these data for 30 days only. (Checked in the source of Home Assistant 2026.5.4 and 2026.12.0.)

### Other changes

- **New last page in the setup.** A new station shows the page **Station ready** before it is created. The page lists the next steps, and it has four versions: no machine switch, socket, relay, and relay with a pump power entity and an empty pump value. The import from DiFluid does not show it. The import takes over a machine switch as a relay.
- **New option *Switch type*** (*Relay* or *Socket*) for the machine switch. It is required in the setup and in the options when a machine switch is set, and it has no preset value. Only a relay has pump profiles, the pump throttle and the pump entities.
- **New setup step *Pump values*** for a relay with a pump power entity: the measured pump minimum, flow at 100 % and flow at pump minimum, all optional. The station takes the values over one time into its store, and it never writes them into the options afterwards.
- **Pump power needs a relay.** The pump power entity now needs a machine switch of the type *Relay*. When you save the setup or the options with a pump power entity and no machine switch, the form shows the error *Pump power needs a relay* at the field *Pump power* (before, it showed it only for a socket). A station that already has this combination loads as before: the integration changes nothing and shows no error. The error appears when you save the options of this station. Remove the pump power entity, or set a machine switch of the type *Relay*.
- **No more *experimental* label** on the pump profiles and the pump throttle (README, documentation and the text of the pump power option).
- **Brew card.** The dialog *Save as new recipe* names the *Target shot time* setting only when the station has this setting.
- **Version.** The card version and the integration version are both 1.2.0a4. For a dashboard in YAML mode, change `?v=` in the resource URL.

### Going back from 1.2.0a4

Make a backup before you return to 1.2.0a3. The stores do not change their format. Nobody tested a return on an installation.

After the return, 1.2.0a3 ignores the option *Switch type*. A station with a socket is treated as a relay again: the Brew switch turns the socket on, and the 14 pump entities are made again.

## From 1.2.0a5 to 1.2.0a6

1.2.0a6 counts the uses of each recipe for life, and it stores the last 200 brews (before: 20). The recipe store gets two new keys, `usage` and `usage_seeded`. Nothing else changes in the stores. The first start sets the counts from the stored brews. See [Brews](brews.md).

### Going back to 1.2.0a5

Make a backup before you return to 1.2.0a5.

- **1.2.0a5 keeps only 20 brews.** When it starts, it cuts the brew history to the newest 20 brews. At its next save, the other brews are gone for good. A restore of the backup is the only way to get them back.
- **The counts are lost.** 1.2.0a5 ignores the keys `usage` and `usage_seeded` and drops them at its next save of the recipe store.
- **A new update counts again from 20 brews.** When you update to 1.2.0a6 again, it sets the counts from the brews that are stored then. These are at most the 20 brews that 1.2.0a5 kept. Brews that were already gone are not counted.
