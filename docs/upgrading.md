# Upgrading from DiFluid Microbalance

## From DiFluid 0.7.0 / 1.0.0b to DiFluid 1.0.0 + Coffee Assistant 1.0.0

DiFluid Microbalance 1.0.0 is a pure scale integration (weight, flow, timer, battery, tare and timer buttons, scale settings, key presses). Everything around the brew moved to **Coffee Assistant**: brew detection and history, the auto-stop, pump profiles and throttle, beans, recipes, the brew card and the profile editor. Your data comes along: Coffee Assistant imports it from DiFluid.

Coming from an older version (0.5.1 and before): update to the versions above in one step; the import converts the old layouts of beans, profiles and the learning store the same way the older DiFluid versions did on their first start.

### What changes for you

- The brew entities, services, the event, the card and the websocket commands now belong to Coffee Assistant and have **new names** (tables below). Dashboards, automations and scripts that use them have to be changed.
- The entities live on a new device, the **coffee station**, not on the scale's device.
- Entities of the scale itself (weight, flow rate, timer, battery, device state, connected, tare, timer buttons, auto timer start/stop, weight unit, key press) stay as they are.
- New: a **Brew** switch per station that starts and ends a brew from Home Assistant (see [Brew switch](brews.md#brew-switch)). It only starts with a scale that is connected and delivers a weight.
- New: a **Tare** button per station that tares the scale (see [Tare button](brews.md#tare-button)). If the station is named like the scale, its ID is `button.<station>_tare_2`, because the scale's own tare button already has `button.<station>_tare`.
- Not carried over: customisations of the old brew entities (their names, icons, areas, labels and disabled state). They are removed from the entity registry when DiFluid updates; set them again on the new ones.

### Steps

1. **Back up.** Make a Home Assistant backup (or at least copy `.storage/core.config_entries` and `.storage/difluid_scale.*`). See [Going back](#going-back).
2. **Update DiFluid Microbalance to 1.0.0** (HACS, then restart). On the first start it removes the brew entities from the entity registry and raises a repair issue *Brew features of &lt;scale&gt; moved to Coffee Assistant*. Your stored brews, learning, beans, recipes and options are **not** touched yet.
3. **Install Coffee Assistant** (HACS, see the [README](../README.md#installation)) and restart.
4. **Add the station** (the import is offered only for a DiFluid that has been updated to 1.0.0 and restarted, as in step 2; with an older DiFluid the flow tells you to update it first and offers no import): Settings → Devices & services → Add integration → Coffee Assistant → **Import data from DiFluid** (German: *Daten aus DiFluid übernehmen*), choose your scale and give the station a name. The import reads everything first; if a file cannot be read, nothing is created. It takes over:
   - the stored brews (with their flow profiles),
   - the learned stop model with its journal, the pump throttle learning, the measured switch latencies,
   - beans, recipes and your own pump profiles,
   - all brew options: brew detection, dose range, grind range, bean definitions, the machine switch and the pump power entity.
5. **Name the station like your old scale** (for example *Microbalance*): then the new entity IDs are the old ones, and dashboards and automations keep working for most entities. Check the tables below for the exceptions (for example the new Tare button, whose ID gets a `_2` then).
6. **Update dashboards, automations and scripts** with the tables below: brew card, tile features, services, the event, entity IDs of the entities that changed.
7. **Done:** after the import DiFluid deletes its old stores and the old brew options and the repair issue disappears by itself.

An import never overwrites anything: it always creates a **new** station. If another station already holds data or uses the same scale, the flow asks for confirmation first. A DiFluid scale can be imported once. When the import is complete, the station no longer depends on DiFluid's data: you can remove the DiFluid scale later without breaking the station.

### Entities

`<old device>` is the name of your DiFluid scale's device (for example `microbalance`), `<station>` the name you gave the station. Names, keys and units are unchanged; only the part before the name changes. The **key** is what the brew card and the integration use internally.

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
| button | `tare` | Tare | – (new; the scale's own tare button stays `button.<old device>_tare`) | `button.<station>_tare`, or `button.<station>_tare_2` when the station is named like the old scale |
| button | `reset_stop_learning` | Reset stop learning | `button.<old device>_reset_stop_learning` | `button.<station>_reset_stop_learning` |
| button | `reset_throttle_learning` | Reset pump throttle learning | `button.<old device>_reset_pump_throttle_learning` | `button.<station>_reset_pump_throttle_learning` |
| event | `auto_stop` | Auto-stop | `event.<old device>_auto_stop` | `event.<station>_auto_stop` |
| event | `throttle` | Pump throttle | `event.<old device>_pump_throttle` | `event.<station>_pump_throttle` |

(*) An installation that was updated from a version in which the entity had another name may still have its old entity ID: the *Pump minimum* number was called *Pump throttle floor* (`…_pump_throttle_floor`) and the *Learned stop latency* sensor *Stop latency* (`…_stop_latency`). The new entities are named after their current name.

Entity IDs follow the station's name. If the station's name differs from the old device name, search your automations, scripts and dashboards for the old prefix. Home Assistant keeps history per entity ID, so reusing the IDs keeps your graphs (not verified for every statistic).

The entity unique IDs are new (they follow the station), which is why the old entities cannot be kept.

### Event

| Old | New |
|---|---|
| `difluid_scale_brew_completed` | `coffee_assistant_brew_completed` |

The data fields are the same (`entry_id`, `device_id`, `brew_id`, `start`, `dose`, `dose_source`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `recipe_modified`, `grind`, `grind_step`, `target`, `target_source`, `metrics`, `relay_offset`, `first_drop_shot`, `shot_time`, `since_last_relay_off`, `throttle`, `updated`); `entry_id` and `device_id` now name the station. Automations that filter on the scale's `device_id` have to use the station's.

The event entities *Auto-stop* and *Pump throttle* are in the entity table above; their event types are unchanged.

### Services

The fields are unchanged; only the domain changes. `entry_id`, `device_id` and `config_entry_id` now name the station.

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

For your own frontends: the prefix changes, the commands and their data stay.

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

Card options (`title`, `chart_height`, `expand_when_active`, `flow_smoothing`, `entity`, `profile`) are unchanged. `device_id` (and `entry_id`) must name the **station**, not the scale; the cards find their entities through it. Coffee Assistant registers its resource by itself (storage mode); DiFluid 1.0.0 removes its old resource. In YAML mode change the `url` by hand and remove the old one:

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.0.0
      type: module
```

### Options

The option keys are unchanged and carried over as they are: `tail_seconds`, `min_duration`, `min_yield`, `dose_min`, `dose_max`, `stability_tolerance`, `stability_seconds`, `dose_lookback_minutes`, `stop_switch` (the **machine switch**; the key keeps its old name), `pump_power`, `beans`, `grind_min`, `grind_max`, `grind_step`. They are now the options of the station (Settings → Devices & services → Coffee Assistant → Configure). The menu entry for brew detection and the switch is *Brew detection and machine switch*.

### Repair issues

Repair issues of the brew features get new IDs under Coffee Assistant (the machine switch is missing or unavailable or does not report off in time; the auto-stop could not switch the machine off; pump profile with a pause and the scale's auto stop timing; pump minimum not measured). The repair issue of DiFluid (*Brew features of &lt;scale&gt; moved to Coffee Assistant*; German: *Brühfunktionen von … sind zu Coffee Assistant umgezogen*) goes away after the import.

### Going back

Backups are the safe way back. What happens without one:

- **DiFluid 1.0.0 stores its config entry as version 1.6.** DiFluid 0.7.0 and 1.0.0b9 only convert entries with an *older* minor version, so they accept an entry that is already at 1.6 and load it without changing it. (A DiFluid version with a newer major version is refused by this one; that does not apply here.)
- **Going back before the import:** nothing was deleted. DiFluid 1.0.0 leaves the old stores and options as they are until the import is complete. The older version loads them and creates its brew entities again.
- **Going back after the import:** DiFluid 1.0.0 deleted its old stores and the brew options once the import was complete. The older version then starts **without** brews, learning, beans and recipes. The data now lives in Coffee Assistant's own files and is not readable by DiFluid 0.7.0 / 1.0.0b9. Restore the backup from step 1 to get the old state back.
- **Removing a station** in Coffee Assistant deletes its brews, learning, beans and recipes. Removing the DiFluid scale deletes its old files and its import marker.
- The import itself can be repeated only while DiFluid still has its data: after the import the DiFluid scale is marked as imported and is not offered again.

## From Coffee Assistant 1.0.x to 1.1.0 (pour-over)

1.1.0 adds [pour-over profiles and recipes](../README.md#pour-over). Nothing has to be changed: espresso recipes, brews and options are used as they are, and the data format only gained optional fields. The select for the profile (since 1.1.0 named *Brew profile*, before *Pump profile*) now also lists the pour-over profiles (after the pump profiles); its entity ID and the existing options are unchanged.

These changes reach espresso too:

- **A bean is only a bean** (name, note, target shot time). **Before you update, note each bean's ratio and pump profile**: the bean form no longer shows them (the values stay in your data, unused). Choosing a bean changes neither the ratio nor the pump profile any more; put them into a **recipe**, or set the number *Target ratio* and the *Brew profile* select yourself. A ratio you set by hand is no longer remembered per bean. See [From 1.1.0b3 to 1.1.0b4](#from-110b3-to-110b4) for the other points.
- **Your beans are taken over at the first start.** From 1.1.0b4 the beans are kept in Coffee Assistant's own bean file instead of the integration's options. The first start copies them, nothing to do; the options are left as they were. See [Going back from 1.1.0](#going-back-from-110).
- **The default dose range is 12 to 40 g** (it was 12 to 25 g) for a new installation. An installation that has saved the detection options in *Configure* keeps the range it saved. An installation that never saved them has no stored value and uses the new default: set the maximum back to 25 g in *Configure* if you want the old range.

### From 1.1.0b1 to 1.1.0b2

1.1.0b1 (a pre-release) had two built-in pour-over *recipes*. In 1.1.0b2 they are built-in pour-over *profiles* (One and Done, Two and Done) and a pour-over recipe is made like an espresso recipe: bean, grind setting, dose and a profile. What happens when you update:

- Your espresso recipes, beans and brews stay as they are.
- If a built-in pour-over recipe was chosen, no recipe is chosen afterwards and the *Brew profile* select shows the pour-over profile of the same name. The ratio and temperature you changed on it are dropped (they need a recipe).
- Your own pour-over recipes from 1.1.0b1, if you made any, are converted without loss: each becomes an own pour-over profile (shares computed from its target weights) and a recipe with the same name that uses it.
- The card `custom:coffee-assistant-pourover-editor` no longer edits anything and shows a note; use the [profile editor](card.md#pour-over-profiles-in-the-profile-editor) instead.
- Stored brews are kept.

### From 1.1.0b2 to 1.1.0b3

1.1.0b3 (a pre-release) changes how a pour-over brew is guided. Nothing has to be changed: recipes, profiles and stored brews are used as they are, and the profiles' pace ranges stay.

- **Countdown.** Starting the scale's timer with a pour-over profile chosen now starts a 5-second countdown (an empty phase before 0:00 in the chart, the time reads −0:04 …). The brew time begins at 0:00 when it ends, also if you have not poured yet; pour 1 is then due and the card shows how far you are behind the plan. Pouring during the countdown ends it and the brew time begins where the weight left its level (a gain of at least 3 g that holds for a second); a weight that jumps and comes back, such as the knock of the scale's timer button or a tap, is no gain: the countdown goes on and nothing is counted. (1.1.0b4 starts a pour-over only with the timer or the *Brew* switch, see below.) A brew into which no water ever came is not stored; a timer that nobody stops ends it after 5 minutes if less than 5 g of water has come. See [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **Every gain after the timer start is water.** In 1.1.0b2 a quick jump of the weight with the timer running was still taken for more coffee. From the timer start on, 1.1.0b3 counts every gain as water, in the countdown and after it: the dripper, the cup or more coffee put on the scale count too, so **weigh the dose before you start the timer**. Without the timer the earlier rules held (a quick jump that stands is more coffee); 1.1.0b4 changes that, see below.
- **No verdict on the pace any more.** The *Too slow* / *On pace* / *Too fast* rating, the action line (*Pour now …*), the notes *catching up* / *evening out* and, in the history, the chip for the time against the target time (and its text) are gone. The chart carries the information: the weight line against the target ramps. The pace ranges of the pours stay in the profile and set the slope of the target ramp.
- **For your own cards and automations.** The live field `flow_state` of the `live_pour` message is gone (it is not null, the key is missing). New are `countdown`, `countdown_left` and `countdown_total`; the stored brew, the event and the entities are unchanged. See [Live state of a pour-over](brews.md#websocket-api).

### From 1.1.0b3 to 1.1.0b4

1.1.0b4 (a pre-release) makes a pour-over start and prepare like an espresso brew, and a bean only a bean. Recipes, profiles and stored brews are used as they are; check the points that touch your automations and your beans.

- **No automatic start.** A pour-over starts only with the scale's timer or the *Brew* switch; pouring, a bloom or taring a scale starts nothing. Start the timer or the switch before the first pour. See [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **Countdown with the switch too.** The 5-second countdown now comes with the *Brew* switch as well; before, the switch started the brew at once. The switch is on from the start of the countdown, and turning it off during the countdown drops the start. Its attribute `start_source` is `switch` or `timer` (`weight` is gone).
- **Dose as for espresso.** A pour-over dose is found like an espresso dose, with the same options (dose range, stability, lookback time), and the dose you weighed stays valid for the lookback time, also after a tare. The default dose range is now 12 to 40 g on a new installation, so the 30 g of *Two and Done* is found; an installation that saved a smaller **Dose range maximum** keeps it (nothing is changed in your options), so for a larger pour-over dose extend the range in *Configure* (it applies to espresso as well). Without a weighed dose the recipe's dose or the *Dose* number is used.
- **No dose, no guidance.** The middle of the dose range of the options no longer serves as the dose for the guidance. Without a dose (none weighed, no recipe dose, no *Dose* number) the card shows a hint that says where to set it instead of the plan and the chart; the scale's timer starts no countdown and the *Brew* switch refuses to start with an error.
- **A bean is only a bean.** Choosing a bean, in every brew method, changes only the bean. The ratio comes from the recipe or the number *Target ratio*, the pump profile from the recipe or the *Brew profile* select. The bean form has no ratio and no pump profile any more; values stored in existing beans stay in your data and are not used. If you relied on a bean's ratio, put it into a recipe or set *Target ratio*. A new installation starts with a target ratio of 0, so the auto-stop sets no target until you set the ratio or choose a recipe with one.
- **Beans are kept in the bean file.** Beans are no longer saved in the options. The first start of 1.1.0b4 copies the beans you have (from 1.0.x or 1.1.0b1 to b3) into Coffee Assistant's own bean file; nothing has to be done and the options are not changed. From then on the bean file counts: *Configure* and the services `add_bean` and `delete_bean` change it, and beans still found in the options are ignored. Select, entities and the active bean are unchanged.
- **`add_bean`.** The fields `ratio` and `profile` are still accepted and ignored, so existing automations keep working. The response no longer contains `ratio`, `ratios` and `profile`.
- **Renamed select.** The select that chooses the profile is now called *Brew profile*; its entity ID (`select.<station>_pump_profile`) is unchanged.
- **Countdown fix.** The countdown no longer stays at 0 with scales that report only on change.
- **For your own cards and automations.** In `live_pour` the fields `armed` and `dose_hint` are gone, `dose_source` is `auto` or null (it was `measured` or `remembered`), and `dose_missing` is new (true while no dose is known). See [Live state of a pour-over](brews.md#websocket-api).

### From 1.1.0b4 to 1.1.0b5

1.1.0b5 (a pre-release) makes the chart of a pour-over show the scale's weight, as an espresso does. Recipes, profiles and stored brews are used as they are; nothing has to be done.

- **The chart is the scale's weight.** Lifting the dripper for a moment, or a weight that drops below zero, used to make the chart jump up when the weight came back (the lift counted as a tare and the weight put back as water). Now the lift is a dip in the chart and the weight is back where it was. The water of a run is the weight on the scale minus the weight at the start.
- **A tare during the pour** is now a step down in the chart (the water goes negative and rises again from there); before, the water was carried on over it. A tare before the start or in the countdown sets the start level; in the pour it sets the chart down.
- **A lift before the stop** (dripper up, then the timer stopped) ends the brew at the weight before the lift, as for an espresso, however long the dripper was off. The result stays shown until the weight drops again or is reset.
- **For your own automations.** A stored profile can contain negative water values.

### Going back from 1.1.0b2

Make a backup before going back.

Both older versions have the same effect on your pour-over recipes: they do not know pour-over profiles, so a recipe that uses one shows up as an espresso recipe whose pump profile is missing. Choosing it applies only its bean, grind setting and dose; no pour-over ratio is carried over (the older version fills the recipe's empty ratio with its current target ratio when it starts). The ratio and temperature you changed on such a recipe are lost the next time the older version writes the recipe store, and the recipe then follows the profile's defaults again when you update later. **Delete the recipes that use a pour-over profile before going back** if you do not want them in the recipe list of the older version. The pour-over profiles themselves are not read by either version and do no harm (the file stays in place and is used again by 1.1.0b2 or later).

- **To 1.1.0b1:** the built-in pour-over recipes are back, and no pour-over is active after the step back until you choose one.
- **To 1.0.x:** pour-over is unknown.
- Stored pour-over brews stay in the brew list; how an older version shows them has not been tested. A pour-over brew that is **running** at that moment is kept in the brew store and is gone the next time the older version writes that store.

### Going back from 1.1.0

Versions before 1.1.0 do not know pour-over and ignore it.

**Beans.** From 1.1.0b4 on, the beans are kept in Coffee Assistant's own bean file, while 1.0.1 reads its beans from the integration's options, which 1.1.0 no longer changes. What is copied is what stands in the options when 1.1.0b4 first starts. So 1.0.1 sees the beans **as they were when you updated**: a bean you **added** in 1.1.0 is not there, a bean you **renamed or edited** shows its old name and values, and a bean you **deleted** is still there. Add or fix them again in the older version. A **recipe** that uses a bean you added in 1.1.0 still loads in 1.0.1, but the bean is unknown there: choosing the recipe applies its other settings, the active bean stays, the recipe counts as changed in its bean, and a warning ("its bean is gone") goes to the log. Going back and forth can lose bean changes: when 1.0.1 writes the bean file it drops the list of beans, and a later update then copies the beans from the options again, as they stand then. (Read from the code of v1.0.1, not tried on an installation.) **Make a backup before going back.**

**Recipes.** The **next time the older version writes the recipe store**, your own pour-over recipes stay as espresso recipes without a pump profile; the ratio and temperature you changed on them are lost. See above for what to delete first.
