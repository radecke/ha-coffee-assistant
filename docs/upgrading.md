# Upgrading

This page lists what you must do when you update [Coffee Assistant](../README.md), and how to go back. The first section is for users of DiFluid Microbalance 0.7.0 or 1.0.0b with brew features. From 1.1.0 to 1.1.2, you do not need to do anything. The section "From 1.1.5 to 1.2.0" also applies if you use a 1.2.0 pre-release.

## Contents

- [From DiFluid 0.7.0 / 1.0.0b to DiFluid 1.0.0 + Coffee Assistant 1.0.0](#from-difluid-070--100b-to-difluid-100--coffee-assistant-100)
- [From 1.0.x to 1.1.0](#from-10x-to-110)
- [From 1.1.2 to 1.1.3](#from-112-to-113)
- [From 1.1.3 to 1.1.4](#from-113-to-114)
- [From 1.1.4 to 1.1.5](#from-114-to-115)
- [From 1.1.5 to 1.2.0](#from-115-to-120)
- [From 1.2.0 to 1.2.1](#from-120-to-121)
- [From 1.2.1 to 1.2.2](#from-121-to-122)
- [From 1.2.2 to 1.3.0](#from-122-to-130)
- [From 1.3.0 to 1.3.1](#from-130-to-131)
- [From 1.3.1 to 1.4.0](#from-131-to-140)
- [From 1.4.0 to 1.4.1](#from-140-to-141)
- [From 1.4.1 to 1.4.2](#from-141-to-142)
- [From 1.4.2 to 1.4.3](#from-142-to-143)
- [From 1.4.3 to 1.4.4](#from-143-to-144)
- [From 1.4.4 to 1.5.0](#from-144-to-150)
- [From 1.5.0 to 1.7.0](#from-150-to-170)

## From DiFluid 0.7.0 / 1.0.0b to DiFluid 1.0.0 + Coffee Assistant 1.0.0

DiFluid Microbalance 1.0.0 is only a scale integration (weight, flow, timer, battery, tare and timer buttons, scale settings, key presses). All brew functions moved to **Coffee Assistant**. Your data moves with them. Coffee Assistant imports it from DiFluid.

If you have DiFluid 0.5.1 or older, update to the versions above in one step. The import converts the old layouts of beans, profiles and the learning store.

### What changes for you

- The brew entities, services, the event, the card and the websocket commands now belong to Coffee Assistant. They have **new names** (tables below). You must change the dashboards, automations and scripts that use them.
- The entities are on a new device, the **coffee station**, not on the device of the scale.
- The entities of the scale (weight, flow rate, timer, battery, tare, timer buttons and so on) do not change.
- New: a **Brew** switch per station (see [Brew switch](brews.md#brew-switch)) and a **Tare** button per station (see [Tare button](brews.md#tare-button)). If the station has the same name as the scale, the ID of the Tare button is `button.<station>_tare_2`. The tare button of the scale already has `button.<station>_tare`.
- The customisations of the old brew entities (names, icons, areas, labels, disabled state) do not move. DiFluid removes the old entities when it updates. Set the customisations again on the new entities.

### Steps

1. **Back up.** Make a Home Assistant backup, or at least copy `.storage/core.config_entries` and `.storage/difluid_scale.*`. See [Going back](#going-back).
2. **Update DiFluid Microbalance to 1.0.0** in HACS, then restart Home Assistant. DiFluid removes the brew entities from the entity registry and shows the repair issue *Brew features of … moved to Coffee Assistant*. It does not change your stored brews, learning, beans, recipes and options yet.
3. **Install Coffee Assistant** in HACS (see the [README](../README.md#installation)), then restart Home Assistant.
4. **Add the station.** Go to Settings → Devices & services → Add integration → Coffee Assistant → **Import data from DiFluid**. Select your scale and give the station a name.
   - The flow offers the import only for a DiFluid that you updated to 1.0.0 and restarted.
   - If the import cannot read a file, it creates nothing.
   - The import moves the stored brews, the learned stop model and the pump throttle learning. It also moves the beans, the recipes, your own pump profiles and all brew options.
5. **Give the station the same name as your old scale** (for example *Microbalance*). Then the new entity IDs are the old IDs, and dashboards and automations continue to work for most entities. The tables below show the exceptions.
6. **Update dashboards, automations and scripts** with the tables below.
7. **Done.** After the import, DiFluid deletes its old stores and the old brew options. The repair issue closes automatically.

An import never overwrites data. It always creates a **new** station. If another station already has data or uses the same scale, the flow asks for confirmation first. You can import a DiFluid scale one time. After the import, you can remove the DiFluid scale, and the station continues to work.

In the German interface, the names are:

| English | German |
|---|---|
| Import data from DiFluid | Daten aus DiFluid übernehmen |
| Brew features of … moved to Coffee Assistant | Brühfunktionen von … sind zu Coffee Assistant umgezogen |

### Entities

`<old device>` is the name of the device of your DiFluid scale (for example `microbalance`). `<station>` is the name that you gave the station. Names, keys and units do not change. Only the part before the name changes.

| Platform | Name | Old entity ID | New entity ID |
|---|---|---|---|
| sensor | Last dose | `sensor.<old device>_last_dose` | `sensor.<station>_last_dose` |
| sensor | Last yield | `sensor.<old device>_last_yield` | `sensor.<station>_last_yield` |
| sensor | Brew ratio | `sensor.<old device>_brew_ratio` | `sensor.<station>_brew_ratio` |
| sensor | Brew duration | `sensor.<old device>_brew_duration` | `sensor.<station>_brew_duration` |
| sensor | Brew count | `sensor.<old device>_brew_count` | `sensor.<station>_brew_count` |
| sensor | Coffee ground total | `sensor.<old device>_coffee_ground_total` | `sensor.<station>_coffee_ground_total` |
| sensor | Learned stop latency | `sensor.<old device>_learned_stop_latency` (*) | `sensor.<station>_learned_stop_latency` |
| sensor | Last switch latency | `sensor.<old device>_last_switch_latency` | `sensor.<station>_last_switch_latency` |
| sensor | Stop drip | `sensor.<old device>_stop_drip` | `sensor.<station>_stop_drip` |
| sensor | Stop learning samples | `sensor.<old device>_stop_learning_samples` | `sensor.<station>_stop_learning_samples` |
| sensor | Stop deviation | `sensor.<old device>_stop_deviation` | `sensor.<station>_stop_deviation` |
| sensor | Predicted shot time | `sensor.<old device>_predicted_shot_time` | `sensor.<station>_predicted_shot_time` |
| sensor | Last pump power | `sensor.<old device>_last_pump_power` | `sensor.<station>_last_pump_power` |
| sensor | Pump power exponent | `sensor.<old device>_pump_power_exponent` | `sensor.<station>_pump_power_exponent` |
| sensor | Pump throttle learning samples | `sensor.<old device>_pump_throttle_learning_samples` | `sensor.<station>_pump_throttle_learning_samples` |
| number | Dose correction | `number.<old device>_dose_correction` | `number.<station>_dose_correction` |
| number | Target ratio | `number.<old device>_target_ratio` | `number.<station>_target_ratio` |
| number | Target shot time | `number.<old device>_target_shot_time` | `number.<station>_target_shot_time` |
| number | Pump minimum | `number.<old device>_pump_minimum` (*) | `number.<station>_pump_minimum` |
| number | Standard pump power | `number.<old device>_standard_pump_power` | `number.<station>_standard_pump_power` |
| number | Allongé flow target | `number.<old device>_allonge_flow_target` | `number.<station>_allonge_flow_target` |
| number | Flow at 100 % | `number.<old device>_flow_at_100` | `number.<station>_flow_at_100` |
| number | Grind setting | `number.<old device>_grind_setting` | `number.<station>_grind_setting` |
| number | Dose | `number.<old device>_dose` | `number.<station>_dose` |
| select | Bean | `select.<old device>_bean` | `select.<station>_bean` |
| select | Pump throttle | `select.<old device>_pump_throttle` | `select.<station>_pump_throttle` |
| select | Brew profile | `select.<old device>_pump_profile` | `select.<station>_pump_profile` |
| select | Recipe | `select.<old device>_recipe` | `select.<station>_recipe` |
| switch | Prepare brew | `switch.<old device>_prepare_brew` | `switch.<station>_prepare_brew` |
| switch | Pump throttle learning | `switch.<old device>_pump_throttle_learning` | `switch.<station>_pump_throttle_learning` |
| switch | Brew | – (new) | `switch.<station>_brew` |
| button | Tare | – (new. The tare button of the scale stays `button.<old device>_tare`.) | `button.<station>_tare`, or `button.<station>_tare_2` if the station has the same name as the old scale |
| button | Reset stop learning | `button.<old device>_reset_stop_learning` | `button.<station>_reset_stop_learning` |
| button | Reset pump throttle learning | `button.<old device>_reset_pump_throttle_learning` | `button.<station>_reset_pump_throttle_learning` |
| event | Auto-stop | `event.<old device>_auto_stop` | `event.<station>_auto_stop` |
| event | Pump throttle | `event.<old device>_pump_throttle` | `event.<station>_pump_throttle` |

(*) An installation can still have the old entity ID if you updated it from a version in which the entity had another name. The *Pump minimum* number had the name *Pump throttle floor* (`…_pump_throttle_floor`). The *Learned stop latency* sensor had the name *Stop latency* (`…_stop_latency`).

Entity IDs follow the name of the station. If the name of the station is different from the old device name, search your automations, scripts and dashboards for the old prefix.

### Event

| Old | New |
|---|---|
| `difluid_scale_brew_completed` | `coffee_assistant_brew_completed` |

The data fields do not change. `entry_id` and `device_id` now name the station. If an automation filters on the `device_id` of the scale, change it to the `device_id` of the station. The event types of the event entities *Auto-stop* and *Pump throttle* do not change.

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

The card options (`title`, `chart_height`, `expand_when_active`, `flow_smoothing`, `entity`, `profile`) do not change. `device_id` (and `entry_id`) must name the **station**, not the scale. Coffee Assistant registers its resource by itself (storage mode). DiFluid 1.0.0 removes its old resource. In YAML mode, change the `url` manually and remove the old resource:

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.0.0
      type: module
```

### Options

The import moves all brew options as they are. They are now the options of the station (Settings → Devices & services → Coffee Assistant → Configure). The menu entry for brew detection and the machine switch is *Brew detection and machine switch*.

### Repair issues

The repair issues of the brew functions now belong to Coffee Assistant. The repair issue of DiFluid closes after the import.

### Going back

A backup is the safe way back.

- **Back before the import:** DiFluid deleted nothing. DiFluid 0.7.0 and 1.0.0b9 load the old stores and options and create their brew entities again.
- **Back after the import:** DiFluid 1.0.0 deleted its old stores and the brew options. The older version then starts **without** brews, learning, beans and recipes. To get the old state back, restore the backup from step 1.
- If you remove a station in Coffee Assistant, Coffee Assistant deletes its brews, learning, beans and recipes. If you remove the DiFluid scale, DiFluid deletes its old files and its import marker.
- You can do the import again only while DiFluid still has its data.

## From 1.0.x to 1.1.0

1.1.0 adds [pour-over](../README.md#pour-over). Espresso recipes, stored brews and options stay as they are.

- **Pour-over is new.** The *Brew profile* select also lists the pour-over profiles, and the *Recipe* select also contains pour-over recipes. You do not have to change anything. See [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **The select has the name *Brew profile*.** Its old name was *Pump profile*. Its entity ID (`select.<station>_pump_profile`) does not change.
- **A bean is only a bean** (name, note, target shot time). **Before you update, write down the ratio and the pump profile of each bean.** The bean form does not show them any more. Put them into a **recipe**, or set the number *Target ratio* and the *Brew profile* select yourself.
- **The integration moves your beans at the first start** to the bean file of Coffee Assistant. You do not have to do anything.
- **`add_bean`** still accepts the fields `ratio` and `profile` and ignores them. The response does not contain `ratio`, `ratios` and `profile` any more.
- **The default dose range is 12 to 40 g** (it was 12 to 25 g). An installation that saved the detection options keeps its range.
- **A new installation has a target ratio of 0.** The auto-stop sets no target. Set the number *Target ratio* or choose a recipe with a ratio.

### Going back from 1.1.0

Make a backup before you return to the older version. Versions before 1.1.0 do not know pour-over.

- **Recipes.** 1.0.x shows a recipe with a pour-over profile as an espresso recipe without its pump profile. If you choose it, the older version applies only its bean, grind setting and dose. **Delete the recipes that use a pour-over profile before you return**, if you do not want them in the list of the older version.
- **Stored pour-over brews** stay in the brew list. A pour-over brew that runs at that moment is gone the next time the older version writes the brew store.
- **Beans.** 1.0.1 reads its beans from the options of the integration, as they were when you updated. A bean that you added in 1.1.0 is not there. A bean that you renamed shows its old name. A bean that you deleted is still there. Add or correct these beans again in the older version.
- **Several changes between the versions can lose bean changes.** When 1.0.1 writes the bean file, it drops the list of beans. A later update copies the beans from the options again.

## From 1.1.2 to 1.1.3

You do not need to do anything. The stored data keep their format.

- A weight target is at least 1 g. A stored profile or recipe with less than 1 g continues to load and runs with 1 g.
- New setting *Flow at pump minimum* (g/s, number entity of the station, 0 = not measured). See [How to measure the flow at pump minimum](pump-control.md#how-to-measure-the-flow-at-pump-minimum).
- The card plays a stored pour-over brew in the pour-over view (*Replay*).

## From 1.1.3 to 1.1.4

You do not need to do anything. The entities, the services and the options do not change. Your stored profiles, recipes and brews load as before. Read these changes:

- **Time is an exit.** A phase of a pump profile ends at one of its exits: weight, flow, ratio or time. The profile editor has no *Max. duration* field any more. *Time ≥* is an exit in the exit list. A stored phase keeps its duration as its time exit.
- **The last phase ends the shot.** With a machine switch, the end of the last phase turns off the machine switch, like an auto-stop cut. The pump does not return to 100 %. See [Targets](auto-stop.md#targets).
  - Your own profile with a short last phase now ends after the time of that phase. Before, the pump returned to 100 % and the shot continued.
  - To keep a long last phase, give it a longer time exit or a weight or ratio exit.
- **New end reason `profile_end`.** The `cut` event has `target_source: profile_end`. The brew card shows "profile end" instead of a target.
- **The "no coffee" deadline is removed.** The attributes `first_drop_deadline`, `running_first_drop_deadline` and `running_first_drop_deadline_at` of the *Brew profile* select no longer exist. Change an automation or template that reads them.
- **Card colours.** The pump line is petrol. To get the yellow pump line back, set `coffee-assistant-pump-color: var(--yellow-color)` in your theme.

### Going back to 1.1.3

1.1.3 needs a `duration` in each phase. It does not load a profile that has a phase without one.

1. Before you go back, give each phase a time exit in the profile editor. Then save the profile.
2. Or restore the stores of the profiles and recipes from a backup that you made before the update.

## From 1.1.4 to 1.1.5

You do not need to do anything. The entities, the services, the options and the data format do not change.

- A phase has *Weight*, *Ratio* and *Time* once, and *Flow* two times (one *≥* and one *≤*). A profile with repeated exits still loads and runs. The editor shows the error when you open the profile. Remove the repeated exit before you save.

### Going back to 1.1.4

The data format did not change. Install 1.1.4 over 1.1.5.

## From 1.1.5 to 1.2.0

1.2.0 adds the optional [pressure sensor](pressure.md), a switch type for the machine switch, the recipe picker and a brew history of 200 brews. Without a pressure sensor, the pressure features stay off. One change can break your automations.

### Breaking change: pump entities only with a relay

A station without a **machine switch** no longer has the 14 pump entities. A station whose machine switch is a **socket** does not have them either. At the first start with 1.2.0, the integration removes them from the entity registry:

- Select: *Pump throttle*.
- Numbers: *Target shot time*, *Pump minimum*, *Standard pump power*, *Allongé flow target*, *Flow at 100 %*, *Flow at pump minimum*.
- Sensors: *Predicted shot time*, *Last pump power*, *Pump power exponent*, *Pump throttle learning samples*.
- Switch: *Pump throttle learning*.
- Button: *Reset pump throttle learning*.
- Event: *Pump throttle*.

What this means for you:

- An automation, script or dashboard card that uses one of these entities finds no entity. Remove the entity from it, or set a machine switch.
- The select *Brew profile* stays on every station. The learned data stay stored.
- A station that already has a machine switch does not change. It gets the new option *Switch type* with the value *Relay*. The Brew switch turns on the machine switch as before, and the 14 entities stay.

**If your machine switch is a smart socket,** go to **Configure → Brew detection and machine switch** and set *Switch type* to *Socket*. A socket can only stop. The station reloads and removes the 14 pump entities. After that, the Brew switch only starts the recording. It does not turn the socket on or off. The auto-stop still turns the socket off at the target. Start the machine yourself. A socket cannot have pump power: remove the *Pump power* entity first, or the form shows an error. You can set the type back to *Relay* at any time. The entities come back with the same entity IDs, names, icons, areas and labels.

### Other changes

- **Pump power needs a relay.** Without a machine switch of the type *Relay*, the form shows an error for a pump power entity. A station that already has this combination loads as before.
- **New setup pages.** A new station shows the step *Pump values* and the page *Station ready*. See [Setup](../README.md#setup).
- **New option step *Pressure sensor*** (**Configure → Pressure sensor**). The option is empty by default. See [Set up the sensor](pressure.md#set-up-the-sensor).
- **Recipe tile.** The recipe row is now a button that opens a picker. The picker has no choice for "no recipe". To set no recipe, choose — in the more-info dialog of the *Recipe* select, or call `select.select_option` with `none`. See [Recipe picker](card.md#recipe-picker).
- **Profile dropdown in the recipe tile (optional).** In your YAML for the recipe tile, replace the feature `select-options` with `custom:coffee-assistant-profile-select`. The dropdown then has a profile icon.
- **Flow phases and flow exits are faster.** A `flow` exit fires after 0.5 s (before: 1 s). Flow phases correct the pump power sooner. The first brews can differ from 1.1.5. *Reset pump throttle learning* also deletes the new learned values. See [Flow phases](pump-control.md#flow-phases).
- **Pressure control on the pump device.** If your pump runs the ESPHome component `psm_pump` and you set a pressure sensor, pressure phases and caps run on the ESP32. The new option *Pressure control on the pump device* (**Configure → Pressure sensor**) is on by default. Turn it off to run the control in Home Assistant. See [Device mode](pressure.md#device-mode-pressure-control-on-the-esp32).
- **Live messages (only for your own frontends).** A frontend that reads `throttle.power` from `live_start` or `live_points` must read `power_points` and `power_reset` instead. It must also keep the last value of a key that is absent. See [Websocket API](brews.md#websocket-api).
- **Brew history.** The station stores the last 200 brews (before: 20).
- **YAML dashboards.** Change `?v=` in the resource URL to 1.2.0.

### Going back from 1.2.0

Make a backup before you return to 1.1.5.

- **1.1.5 keeps only 20 brews.** When it starts, it cuts the brew history to the newest 20 brews. At its next save, the other brews are gone for good. The recipe use counts are lost too. Restore the backup to get them back.
- Delete the pump profiles with pressure phases, caps or exits first, and change the recipes that use them. 1.1.5 does not know them.
- Restore the backup if 1.1.5 shows a problem with the new brew fields, the pressure options or the learning store.
- Set a pump device that runs `psm_pump` back to the mode `power` first. The integration does this at the end of each shot.
- After the return, a station with a socket counts as a relay again. The Brew switch turns the socket on, and the 14 pump entities come back.

## From 1.2.0 to 1.2.1

You do not need to do anything. The entities, the services, the options and the data format do not change.

- **The Brew switch prepares the brew.** *Start brew* in the card turns on *Prepare brew* and then starts the shot. A brew that you start with the Brew switch always runs the pump profile. Its dose counts, also in *Coffee ground total*. To rinse the machine, use the button on the machine or the machine switch. Do not use the Brew switch.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.2.1.

### Going back to 1.2.0

The data format did not change. Install 1.2.0 over 1.2.1.

## From 1.2.1 to 1.2.2

You do not need to do anything. The entities, the services, the options and the data format do not change.

- **Pressure curve.** A pressure sensor that sends no new value keeps its last value. The curve and the record continue. The sensor counts as failed only when it shows no number for 2 s. A pump profile still needs a new value every 2 s.
- **Live chart.** The pressure line moves with the flow and weight lines.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.2.2.

### Going back to 1.2.1

The data format did not change. Install 1.2.1 over 1.2.2.

## From 1.2.2 to 1.3.0

You do not need to do anything. The entities, the services and the existing options do not change.

- **Heat for steam after brew.** New optional station option **Steam switch**. With it, each espresso recipe gets a checkbox that turns on the steam switch at the end of each brew. See [Heat for steam after brew](../README.md#heat-for-steam-after-brew). Without a steam switch, you see nothing of this function.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.3.0.

### Going back to 1.2.2

Install 1.2.2 over 1.3.0. Version 1.2.2 does not use the value *Heat for steam after brew* of a recipe. It can remove the value when it saves the recipes.

## From 1.3.0 to 1.3.1

You do not need to do anything in Home Assistant. The entities, the services, the options and the data format do not change. Stored brews stay as they are.

- **Device mode: flash the ESP32.** If your pump runs the ESPHome component `psm_pump` (see [Device mode](pressure.md#device-mode-pressure-control-on-the-esp32)), copy the new `esphome/components/psm_pump/` folder to your ESPHome configuration. Compile the firmware again and flash the ESP32. Your YAML does not change. The options `fill_fraction` and `fill_boost` have no effect any more. Without the flash, the pump keeps the old start behaviour.
- **Pump power in the brew graph.** If the pump device has a `Controller power` sensor, the graph and the replay show the power that the device reports. Without it, they show the power that Home Assistant sets, as before.
- **Pressure cap and pressure phase.** The pump starts at full power or at the power of the phase. The control takes over when the pressure nears the target or the cap. This applies in Home Assistant and on the ESP32.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.3.1.

### Going back to 1.3.0

Install 1.3.0 over 1.3.1. Flash the 1.3.0 component to the ESP32 again if you updated it. Brews that you recorded in 1.3.1 keep the additive field `power_measured`. Version 1.3.0 does not read it.

## From 1.3.1 to 1.4.0

You do not need to do anything in Home Assistant. The entities, the services and the options do not change. The changes of the stores are additive.

- **Stored brews.** The station calculates the peak pressure and the mean pressure of old brews again, up to the timer stop. The new values are saved. A brew that has a pressure sensor can show a lower peak than before.
- **Recipes.** The recipe store gets the minor version 2. A recipe now keeps the pair of power and flow of its newest stored brew. The pair that 1.3.1 saved stays as a fallback value. A pair at 100 % power is not used. The pair is also in each stored brew as the additive field `flow_pair`.
- **Device mode: flash the ESP32.** If your pump runs the ESPHome component `psm_pump` (see [Device mode](pressure.md#device-mode-pressure-control-on-the-esp32)), copy the new `esphome/components/psm_pump/` folder to your ESPHome configuration. Compile the firmware again and flash the ESP32. Your YAML does not change. The component now needs **ESPHome 2026.2.0 or newer**. It creates two optional entities: the button *Pressure step* and the number *Max pressure*. Coffee Assistant uses them when they exist. Without the flash, the pump works as in 1.3.1.
- **Max pressure.** After the flash, set the option *Maximum machine pressure* (**Configure → Pressure sensor**) to the real maximum of your machine. The integration writes it to the number *Max pressure* of the pump device. The option no longer only sets the pressure axis.
- **Brew card.** The espresso chart and the pour-over chart have a new grid and new transitions. See [Chart](card.md#chart) and [Transitions](card.md#transitions).
- **YAML dashboards.** Change `?v=` in the resource URL to 1.4.0.

### Going back to 1.3.1

Install 1.3.1 over 1.4.0. Flash the 1.3.1 component to the ESP32 again if you updated it. Version 1.3.1 does not read the new data. It ignores the recipe values `legacy_pairs` and the brew field `flow_pair`. After the return, a recipe can start its flow phases from another pair of power and flow. Peak pressures that 1.4.0 calculated again stay as they are.

## From 1.4.0 to 1.4.1

You do not need to do anything in Home Assistant. Only the card changes.

- **Profile preview.** The ramp into a flow phase or a pressure phase is hatched, as the phase itself is.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.4.1.

### Going back to 1.4.0

Install 1.4.0 over 1.4.1.

## From 1.4.1 to 1.4.2

You do not need to do anything in Home Assistant, unless a pump profile has a pause without a time.

- **Pause.** A pause ends only by time. It has no other exit. The profile editor gives a new pause a time of 5 s.
- **Stored profiles.** At the load, the integration removes other exits from a pause. It skips a profile with a pause without a time, and the log names that profile. Before you update, give each such pause a time in the profile editor.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.4.2.

### Going back to 1.4.1

Install 1.4.1 over 1.4.2. Exits that 1.4.2 removed from a pause do not come back.

## From 1.4.2 to 1.4.3

You do not need to do anything in Home Assistant. Only the card changes.

- **Transition.** The profile editor shows the curve of each transition as a picture on its button. The name of the transition is the tooltip and the label for screen readers.
- **Narrow screens.** A narrow screen shows the same buttons. It no longer shows a list.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.4.3.

### Going back to 1.4.2

Install 1.4.2 over 1.4.3.

## From 1.4.3 to 1.4.4

You do not need to do anything in Home Assistant. Only the card changes.

- **Recipe button.** A pour-over recipe no longer shows a second pour-over icon next to the recipe button. The button shows the icon. The button is wider.
- **YAML dashboards.** Change `?v=` in the resource URL to 1.4.4.

### Going back to 1.4.3

Install 1.4.3 over 1.4.4.

## From 1.4.4 to 1.5.0

You do not need to do anything in Home Assistant. The entities, the services and the options do not change. The changes of the stores are additive.

- **License.** From 1.5.0, Coffee Assistant is licensed under GPL-3.0. Versions up to 1.4.4 stay under MIT.
- **Flow phases with a pressure sensor.** With a working pressure sensor and the setting *Flow at 100 %*, flow phases use a pump model. The model learns your pump after each stored brew when the switch *Pump throttle learning* is on. See [Pump control](pump-control.md#flow-phases-with-a-pressure-sensor-flow-feed-forward).
- **Device mode: flash the ESP32 (optional).** For the pump mode `flow` on the device, copy the new `esphome/components/psm_pump/` folder to your ESPHome configuration. Compile the firmware again and flash the ESP32. Your YAML does not change. The component creates nine more numbers for the mode `flow`. Without the flash, Home Assistant computes the flow model and sets the pump power.
- **Brew card.** The chart shows the phases of the pump profile. The pour-over chart shows the pour numbers in the plot. The bar above the plot is gone. See [Chart](card.md#chart).
- **YAML dashboards.** Change `?v=` in the resource URL to 1.5.0.

### Going back to 1.4.4

Install 1.4.4 over 1.5.0. Flash the 1.4.4 component to the ESP32 again if you updated it. Version 1.4.4 ignores the learned pump model and the field `flow_model` of stored brews.

## From 1.5.0 to 1.7.0

There is no public version 1.6.0. You update from 1.5.0 to 1.7.0 in one step. The entities, the services and the options of 1.5.0 stay. The new ones are optional.

### Before and after the update

1. Make a backup.
2. Update Coffee Assistant in HACS and restart Home Assistant.
3. Reload the browser page one time, so that it loads the new cards.
4. With a YAML dashboard, change `?v=` in the resource URL to 1.7.0.

### Stored brews

- **All brews.** The station now stores every brew, not only the last 200.
- **New files.** At the first start, the station copies the brew history into new files. It does not change the old file.
- **Short pushes and lifts.** A push on the cup, or a lift before the timer stop, no longer counts as coffee. The station corrects stored brews one time, so a yield can change. The brew count and the coffee total do not change.
- **Older brews.** Brews from 1.5.0 did not save all set values. The [analysis page](analysis.md) shows them and marks what it does not know.

### Changes that you can see

- **Coffee analysis.** A new page in the sidebar shows the brews. You can also [rate](card.md#rating) each brew.
- **Brew time.** The espresso chart, the time tile and the replay count from the start of the pump. The stored record, the entities and the events stay on the timer clock.
- **Recipe card.** *Bean* and *Brew profile* are now buttons that open a dialog. Your YAML does not change. The [bean dialog](card.md#bean-dialog) adds, renames and deletes beans.
- **Profile editor.** It uses the same [brew profile dialog](card.md#brew-profile-dialog) to choose a profile.
- **Phase names.** They stand in a strip above the plot, so no curve runs through them.

### Changes in pump control

These changes apply only with pump control. Those for flow phases and pressure caps also need a pressure sensor.

- **Drive.** With the setting *Flow at 100 %*, a flow phase without a transition starts with the pump at 100 %. For a softer start, give the phase a transition. The strength is learned only with the switch *Pump throttle learning*. See [Flow phases](pump-control.md#flow-phases-with-a-pressure-sensor-flow-feed-forward).
- **Pressure cap.** In a power or flow phase, the cap now lets a rising power through while the pressure is well below the cap.
- **Correction during a brew.** The scale counts water that is still on its way to the cup less as a sign of a weaker pump. This also applies to *Max. flow* of a pressure phase. If *Flow at 100 %* is clearly too high, the correction can take more time. Make sure that the value is correct.
- **Flow at 50 % (optional).** A new pump value describes the curve of your pump. See [How to measure the flow at 50 %](pump-control.md#how-to-measure-the-flow-at-50-).
- **After you enter it:** if the integration already learned from brews, press *Reset pump throttle learning*.

### Pump device (ESP32)

Flash the new `psm_pump` component only if you use [device mode](pressure.md#device-mode-pressure-control-on-the-esp32) and want these two functions on the device:

- the drive of flow phases,
- the pressure cap that lets a rising power through.

1. Copy the new `esphome/components/psm_pump/` folder to your ESPHome configuration.
2. Compile the firmware again and flash the ESP32. Your YAML does not change.

The component creates three more numbers: `Flow drive`, `Flow drive water` and `Cap free`. Without the flash, pressure phases, caps and the mode `flow` of 1.5.0 work as before. Flow phases that the device controls then have no drive.

### For your own frontends and scripts

- The event of `coffee_assistant/subscribe_brews` now also reports changed and deleted brews, in the field `change`. See [Websocket API](brews.md#websocket-api).
- The new service [`coffee_assistant.rename_bean`](services.md#coffee_assistantrename_bean) renames a bean. `delete_bean` has the new field `delete_recipes`.

### Going back to 1.5.0

1.5.0 reads the old file. 1.7.0 never changes it, so 1.5.0 shows the history as it was at the upgrade:

- The brews, ratings, **Do not evaluate** marks, deletions and dose corrections that you made in 1.7.0 are not there.
- The brew count and the coffee total go back to their values at the upgrade.

Brews made in 1.7.0 are back when you install 1.7.0 again. Then, at the next start, the station also adds the brews that you made in 1.5.0. It counts them in the brew count and in the coffee total. It does not apply changes or deletions that you made in 1.5.0 to older brews. A brew that is in progress during that restart is not resumed.

After the return, reload the browser page. With a YAML dashboard, set `?v=` in the resource URL back to 1.5.0.

If you flashed the new `psm_pump` component, flash the 1.5.0 component again. If you used *Flow at 50 %*, press *Reset pump throttle learning* after you return.

If you remove the integration, it deletes the old and the new files.
