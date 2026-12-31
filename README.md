<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/dark_logo@2x.png">
    <img alt="Coffee Assistant" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/logo@2x.png" width="412">
  </picture>
</p>

# Coffee Assistant for Home Assistant

Coffee Assistant is a custom integration for Home Assistant. It makes a coffee scale into a brew assistant. It records each brew, stops the machine at the target weight, controls the pump power and keeps your beans, recipes and grind settings.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-dark.png">
  <img alt="Brew card of a real espresso: 16.9 g dose, 33.4 g yield (target 33.8 g from the profile), ratio 1:1.98, 33.6 s, 8.8 bar peak pressure, with the recipe chip, the Start brew button, the Rate button, the phase names above the plot, the pump power band and the pressure line" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-light.png" width="100%">
</picture>

It works with **any scale that has a weight sensor in Home Assistant** (basic mode). A **scale integration that provides the Coffee Assistant scale interface** gives the station every frame of the scale, its timer and its commands. An example is [DiFluid Microbalance](https://github.com/radecke/ha-difluid-microbalance) 1.0.

- **Brew history:** The station saves each brew automatically with the dose, yield, ratio, brew time, the flow profile and the shot metrics. Sensors show the latest brew and the totals. An event starts your own automations.
- **Brew switch:** A switch starts and ends a brew from Home Assistant.
- **Auto-stop:** The auto-stop turns off the machine switch early. The cup then has the target weight (a ratio × the dose) after the drips stop. It learns from each shot.
- **Pump profiles and pump throttle:** For machines whose pump power Home Assistant can set. Profiles shape the shot: preinfusion, blooming, allongé, a lever-like decline, or your own profiles. The pump throttle slows a shot that would end too early.
- **Beans, recipes and grind setting:** A recipe saves a bean, a brew profile, a ratio, a grind setting, a dose and the profile settings. One choice sets them all. A picker with search and filters finds a recipe.
- **Steam after brew (optional):** An espresso recipe can turn on a steam switch at the end of each brew. The machine is then hot for steam when the cup is out.
- **Pour-over:** The station guides a hand pour on the scale with a countdown, a target for each pour and the time to the next pour. Built-in profiles are *One and Done* and *Two and Done*. You can make your own.
- **Dashboard cards:** The **brew card** shows the live flow curve, the pump power, the phases of the profile, the metrics of each brew and the stored brews. A replay plays a brew again. The **recipe card** sets the recipe, bean, profile, grind setting and dose, and shows a preview of the profile. The **profile editor** makes and changes your own pump profiles and pour-over profiles.
- **Coffee analysis:** A page in the sidebar lists all brews with filters, shows one shot in detail, lays the same shots over each other, compares up to four shots and shows trends. You can rate each brew. See [Coffee analysis](docs/analysis.md).
- **Pressure sensor (optional, not tuned):** The card shows the pressure of each brew. Pump profiles can hold a pressure, limit it in a phase and end a phase at a pressure value. In flow phases, a learned pump model sets the pump power for the target flow.
- **Device mode (optional):** An ESP32 with the ESPHome component `psm_pump` controls the pump pressure itself. It can also control the flow of a flow phase. The card then shows the pump power that the device reports.
- **Import from DiFluid:** The station takes brews, learning data, beans, recipes and options from DiFluid Microbalance 0.7.0 / 1.0.0b.
- **Services, events, diagnostics** and repair issues.

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Setup](#setup)
- [First brew](#first-brew)
- [Entities](#entities)
- [Brew recording](#brew-recording)
- [Brew switch](#brew-switch)
- [Dashboard cards](#dashboard-cards)
  - [Brew card](#brew-card)
  - [Recipe card](#recipe-card)
  - [Profile editor](#profile-editor)
- [Coffee analysis](#coffee-analysis)
- [Auto-stop](#auto-stop)
- [Bean profiles](#bean-profiles)
- [Recipes](#recipes)
- [Pour-over](#pour-over)
- [Pump profiles and pump throttle](#pump-profiles-and-pump-throttle)
- [Pressure sensor](#pressure-sensor)
- [Services](#services)
- [Events](#events)
- [Upgrading](#upgrading)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development and tests](#development-and-tests)
- [License](#license)

## Requirements

- **Home Assistant 2026.5.4 or newer.**
- **A scale** in one of two ways:
  - A scale integration that provides the Coffee Assistant [scale interface](docs/scale_provider.md) (today: DiFluid Microbalance 1.0.0 or newer).
  - **Basic mode:** A weight sensor from any integration. The sensor must have the device class `weight` and a mass unit. Optional: a flow sensor, a tare button and a timer (a binary sensor that is on while the timer runs). Without a timer entity, a brew starts with the [Brew switch](#brew-switch).
- For the auto-stop: a **machine switch** and its **type**. This is a switch that supplies power to the machine or its pump. When the switch is off, the pump must stop. The type is *relay* (a relay in the brew circuit: it starts and stops the brew) or *socket* (a smart socket: it can only stop).
- For pump profiles and the pump throttle, also: a machine switch of the type *relay*, and a number entity for the pump power.

## Installation

### HACS (recommended)

1. In HACS, search for **Coffee Assistant**.
2. Download **Coffee Assistant**.
3. Restart Home Assistant.

### HACS custom repository (fallback)

If the HACS search does not find the integration yet, do these steps:

1. In HACS, open the menu → **Custom repositories**.
2. Add `https://github.com/radecke/ha-coffee-assistant` with type **Integration**.
3. Download **Coffee Assistant**.
4. Restart Home Assistant.

### Manual

1. Copy `custom_components/coffee_assistant` into your `config/custom_components/` folder.
2. Restart Home Assistant.

## Setup

Each **coffee station** is one entry. It has its own device, entities, brews, learning data, beans and recipes. To make a station:

1. Go to **Settings → Devices & services → Add integration → Coffee Assistant**.
2. Type a name for the station. The name becomes the prefix of its entity IDs. For example, *Kitchen* gives `sensor.kitchen_last_dose`.
3. Choose the scale:
   - **Scale integration:** Select the scale. The setup shows this choice only while a scale integration with the scale interface is loaded.
   - **Entities (basic mode):** Choose the weight sensor. Optionally, choose the flow sensor, the tare button and the timer.
4. Optional: In **Machine control**, choose the **machine switch** for the [auto-stop](#auto-stop) and its **switch type**. There is no preset type.
5. Optional: In **Machine control**, choose the **pump power** entity for [pump control](#pump-profiles-and-pump-throttle). This needs a *relay*. Without a machine switch, or with a *socket*, the form shows an error at this field.
6. Only with a relay and a pump power entity: the step **Pump values** asks for four values. They are the *Pump minimum*, the *Flow at 100 %*, the *Flow at 50 %* and the *Flow at pump minimum*. All fields are optional. To measure later, leave a field empty (see [how to measure](docs/pump-control.md#how-to-measure-the-flow-at-100-)).
7. Read the last page, **Station ready**. It lists the next steps for your choices. An import from DiFluid does not show it.
8. Add the [brew card](#brew-card) to a dashboard.

**Import from DiFluid.** If you used the brew features of DiFluid Microbalance 0.7.0 or 1.0.0b, choose **Import data from DiFluid** instead of a new station. Update DiFluid Microbalance first. See [Upgrading](docs/upgrading.md).

**Options.** To change the options later, go to **Settings → Devices & services → Coffee Assistant → Configure**:

- **Scale source:** Change between scale integration and entities, or choose other entities.
- **Brew detection and machine switch:** The brew detection thresholds, the **machine switch** with its **switch type**, the **pump power** entity and the **steam switch**. The steam switch is for [Heat for steam after brew](#heat-for-steam-after-brew). The optional **boiler temperature** sensor adds the temperature to each brew in the [analysis](docs/analysis.md).
- **Grind setting range:** The minimum, maximum and step of the number *Grind setting*.
- **Pressure sensor:** See [Pressure sensor](#pressure-sensor).
- **Add / Edit / Delete bean profile:** See [Bean profiles](#bean-profiles).

Several stations can work at the same time, for example one for each machine.

## First brew

1. Add the card: edit a dashboard, choose **Add card**, then pick **Coffee Assistant brew profile**. See [Brew card](#brew-card). Add the [recipe card](#recipe-card) to set the bean, profile and dose.
2. Weigh the dose: tare the portafilter or dosing cup and add the beans. See [Brew recording](#brew-recording).
3. Start a brew. How depends on the machine switch:
   - No machine switch: start the timer of the scale. Without a timer, turn on the **Brew** switch of the station.
   - Relay: turn on the **Brew** switch of the station (or use the button on the card). It turns on the relay and so starts the brew. A start with the timer of the scale only records the brew.
   - Socket: start the machine itself. The station records the brew with the timer of the scale. Without a timer, turn on the **Brew** switch.
4. For the auto-stop, set a target ratio first. See [Auto-stop](#auto-stop).

## Entities

The entity IDs in the examples are for a station with the name "Kitchen". The entities of the scale (for example weight and battery) belong to the scale integration, not to the station.

| Group | Entities |
|---|---|
| Brews | Sensors: **Next dose**, **Last dose**, **Last yield**, **Brew ratio**, **Brew duration**, **Brew count**, **Coffee ground total**. Also **Dose correction** (number: sets the dose of the latest brew), **Brew** and **Prepare brew** (switches) and **Tare** (button) — [details](docs/brews.md#brew-entities) |
| Auto-stop | **Target ratio**, **Learned stop latency**, **Stop drip**, **Last switch latency**, **Stop learning samples**, **Stop deviation**, **Auto-stop** (event), **Reset stop learning** — [details](docs/auto-stop.md#entities) |
| Beans and recipes | **Bean**, **Recipe** (selects), **Grind setting** (number), **Dose** (number: the dose that a brew uses when the station did not weigh one) — [recipes](#recipes) |
| Pump control | **Brew profile** (select, each station has it). Only with a [machine switch of the type relay](#auto-stop): the select and event **Pump throttle**, the learning switch, button and sensors. The numbers are *Target shot time*, *Pump minimum*, *Standard pump power*, *Allongé flow target*, *Flow at 100 %*, *Flow at 50 %* and *Flow at pump minimum*. [Details](docs/pump-control.md#entities) |

The brew entities keep their values while the scale is off.

## Brew recording

The station records each brew automatically. It uses the **timer of the scale** (or a timer entity in basic mode). A brew starts when the timer starts. It ends when the timer stops, plus a short capture tail. You can also start and end a brew with the [Brew switch](#brew-switch).

- The station does not save a very short run or a run with a very small yield.
- **Dose:** the last stable weight that the scale showed before the brew (12–40 g by default). To weigh the dose, tare the dosing cup or portafilter, add the beans, then brew.
  - The station uses each weighed dose for one saved brew only. Weigh the coffee again before the next brew.
  - If the station did not weigh a dose, the brew uses the number *Dose* (see [Recipes](#recipes)), if it has a value.
- **Yield:** the last recorded weight. If you lift the cup after the stop, the station ignores that weight. **Ratio:** yield ÷ dose.
- Without the auto-stop, stop the timer when the last drips are in the cup.
- A Bluetooth drop or a Home Assistant restart during the brew does not split a brew. Exception: [basic mode](#limitations) with a timer entity.
- Home Assistant stores every brew with its flow profile and shot metrics. The [analysis page](docs/analysis.md) in the sidebar shows them.

All rules and stored fields: [Brews](docs/brews.md).

## Brew switch

Each station has a switch **Brew** (`switch.kitchen_brew`). The switch is on while a brew runs, independent of how the brew started.

- Turn the switch on to start a brew from Home Assistant. The station also turns on *Prepare brew* (pump profile, set dose). With a *relay*, the station also turns on the machine switch. With a *socket*, the switch only starts the recording: start the machine itself.
- Turn the switch off to end the brew. With a relay, the station also turns the machine switch off.
- At the target, the auto-stop turns the switch off.
- With a scale that has no timer, use this switch to record brews.

A start with the timer of the scale only records the brew. It does not switch the relay. The scale must be connected and must send a weight. The brew card has the same control as a button. Details: [Brew switch](docs/brews.md#brew-switch).

## Dashboard cards

The integration includes three dashboard cards. It adds them as a dashboard resource automatically (storage mode).

- [Brew card](#brew-card): the live brew and the stored brews.
- [Recipe card](#recipe-card): the settings for the next brew, with a preview of the profile.
- [Profile editor](#profile-editor): your own pump profiles and pour-over profiles.

For a dashboard in YAML mode, add the resource manually. Add the version of the integration as `?v=`. Change this value at each update.

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.7.0
      type: module
```

### Brew card

The brew card shows the **flow rate** of a brew over time, with the weight as a second curve. Browse the stored brews with the arrow buttons. On touch devices, swipe to the right for older brews.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-dark.png">
  <img alt="Brew card of a real espresso: 16.9 g dose, 33.4 g yield (target 33.8 g from the profile), ratio 1:1.98, 33.6 s, 8.8 bar peak pressure, with the recipe chip, the Start brew button, the Rate button, the phase names above the plot, the pump power band and the pressure line" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-light.png" width="100%">
</picture>

<sub>A real brew with a pump profile, a pressure sensor and a pump device that reports its power. The dose is 16.9 g, the yield is 33.4 g (target 33.8 g from the profile), the ratio is 1:1.98, the time is 33.6 s and the peak pressure is 8.8 bar.</sub>

```yaml
type: custom:coffee-assistant-brew-card
device_id: <your station's device id>   # optional with a single station
title: Espresso                         # optional
chart_height: fill                      # optional: pixels (100–2000) or fill
expand_when_active: true                # optional: full screen while ready or brewing
flow_smoothing: 3                       # optional: seconds (0–10), 0 = raw scale flow
```

- **Live:** When a brew starts, the card shows that brew with the auto-stop target below the weight.
- **Ready:** While **Prepare brew** is on and no brew runs, the card shows the weighed dose and the target for the next brew.
- **Stored brews:** Each brew shows a smoothed flow line, the bean, the metrics, the target and the recipe. **Replay** plays the brew again in real time. **Delete** removes the brew after a confirmation.
- **Chart:** The espresso chart and the pour-over chart follow the same rules. The weight scale (and the pressure scale) share the flow grid. The chart shows no unit except *s* on the time axis. The card changes between states with calm transitions. See [Chart](docs/card.md#chart) and [Transitions](docs/card.md#transitions).
- **Pump control:** A band below the chart shows the pump power (with a *Pump power* entity). If the pump device reports its controller power, the band shows that measured power. Otherwise it shows the commanded power.

All options and views: [Brew card](docs/card.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/rating-dark.png">
  <img alt="Brew card with the open rating window: the score from 1 to 9 with 9 chosen, the main taste with sweet chosen, Scores and note, and Open analysis" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/rating-light.png" width="100%">
</picture>

<sub>The rating window on a real brew. See [Rating](docs/card.md#rating).</sub>

### Recipe card

The recipe card is a tile card of the *Brew profile* select with five tile features. Together, they set everything for the next brew:

- **Recipe select:** The *Recipe* as a button in the first row. The ⋮ menu is in the top right corner of the button. The button opens the [recipe picker](#recipes).
- **Bean select:** A button that opens the [bean dialog](docs/card.md#bean-dialog). There you choose, add, rename and delete beans.
- **Profile select:** A button that opens the [brew profile dialog](docs/card.md#brew-profile-dialog). Below the name, it draws the pump power of the profile, the condition that ends each phase and the phase names. Flow phases and pressure phases are hatched, also during the ramp into them.
- **Profile preview:** Rows with − and + set the target and the values that the profile makes *adjustable in recipe*. It draws the graph itself only on a card without the profile button.
- **Grind select:** The *Grind setting* and the *Dose* as rows with − and +. With a steam switch in the options, it also has the checkbox [Heat for steam after brew](#heat-for-steam-after-brew).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/recipe-card-dark.png">
  <img alt="Recipe card with a real espresso recipe: the recipe button, the Bean button, the Brew profile button with the graph of the profile, the rows Target, Grind setting and Dose, and the checkbox Heat for steam after brew" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/recipe-card-light.png" width="480">
</picture>

<sub>A real recipe with an own flow profile. The target is 1 : 3.2, the grind setting is 17 and the dose is 16.0 g.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-picker-dark.png">
  <img alt="Brew profile dialog with a search field, filters, three recently used profiles and the profiles in groups, each with a small graph" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-picker-light.png" width="480">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/bean-picker-dark.png">
  <img alt="Bean dialog with the Add button, a search field, filters and the beans in the groups New and Recently used" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/bean-picker-light.png" width="480">
</picture>

<sub>The brew profile dialog and the bean dialog with the real profiles and beans of a station.</sub>

Add the recipe card as a tile card with these features:

```yaml
type: tile
entity: select.<your station>_pump_profile
name: Recipe
icon: mdi:file-document-outline
tap_action:
  action: none
icon_tap_action:
  action: none
hold_action:
  action: none
features:
  - type: custom:coffee-assistant-recipe-select
  - type: custom:coffee-assistant-bean-select
  - type: custom:coffee-assistant-profile-select
  - type: custom:coffee-assistant-profile-preview
  - type: custom:coffee-assistant-grind-select
grid_options:
  columns: full
  rows: auto   # sections view: lets the card grow with the preview
```

In a sections view, the card must have `rows: auto`. The three `none` actions prevent the more-info dialog of the tile. All details: [Profile preview](docs/card.md#profile-preview-tile-feature) and [Recipe select](docs/card.md#recipe-select-tile-feature).

### Profile editor

A card to make and change pump profiles and [pour-over profiles](#pour-over-profiles) without JSON, with a live preview. Built-in profiles are read-only. **Duplicate** makes a copy that you can edit.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Lever 9→6 bar enhanced: the preview with the phases Preinfusion, bloom, Peak and Decline, and the open phase Decline with a pressure of 6 bar, a flow limit of 3.2 g/s and the exit Ratio ≥ 2.8" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-light.png" width="100%">
</picture>

<sub>A real own profile. The last phase is open.</sub>

```yaml
type: custom:coffee-assistant-profile-editor
entity: select.<your station>_pump_profile   # optional with a single station
grid_options:
  columns: full
  rows: auto
```

All details: [Brew card → Profile editor](docs/card.md#profile-editor-card).

## Coffee analysis

The **Coffee analysis** page in the sidebar shows all stored brews. It has the views *Brews*, *One brew*, *Same shots*, *Comparison* and *Trends*. All details: [Coffee analysis](docs/analysis.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/analysis-dark.png">
  <img alt="Coffee analysis page, view Brews: search, filters, a summary of the brews and the list with bean, brew profile, grind setting, dose and yield, time, maximum pressure, curve and rating" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/analysis-light.png" width="100%">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/analysis-brew-dark.png">
  <img alt="Coffee analysis page, view One brew: the chart of the brew with its phases, the puck resistance and the buttons Same shots, Add to comparison and Do not evaluate" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/analysis-brew-light.png" width="100%">
</picture>

<sub>The real brews of a station: the list and one brew with a pressure profile.</sub>

## Auto-stop

To use the auto-stop:

1. Set a **target ratio** (for example 2.5, yield ÷ dose).
2. Go to **Configure → Brew detection and machine switch**.
3. In *Machine switch*, choose the switch that supplies power to the machine or its pump. Choose its *Switch type*.

The pump must stop immediately when this switch turns off. While a brew runs, the integration turns off that switch early. The weight in the cup **after the drips stop** is then at the target. Without a machine switch, the feature is off.

**Relay or socket.** A *relay* starts and stops the brew. The Brew switch turns it on, and pump profiles and the pump throttle work with it. A *socket* can only stop. The Brew switch never switches it, and pump profiles do not run with it. After the cut, a socket stays off. Turn it on again before the next brew.

**Target.** The target is ratio × dose. The dose is the weighed dose. If the station did not weigh a dose, it is the set [dose](#recipes) (number *Dose*) for a brew that starts with *Prepare brew* on. For a fixed target in grams, use a pump profile whose last phase has a *weight ≥* exit. On a new installation, the target ratio is 0. The auto-stop sets no target until you set the number **Target ratio** or choose a recipe with a ratio.

**Target from the pump profile.** The last phase of the active pump profile can have an exit *weight ≥* or *ratio ≥*. That exit is then the target instead of the target ratio. No built-in profile has such an exit. You stop an own profile without such an exit manually.

**No target.** A brew can have no target: no dose for the ratio (or ratio 0) and no *weight ≥* exit. The auto-stop does **not stop** such a brew. The card shows "no target".

**Cup not tared.** The auto-stop does not cut if the cup holds much more than the target. An example is a cup that you did not tare.

**Failed switch-off.** If the switch stays on, the auto-stop tries again. A repair issue tells you.

The event entity **Auto-stop** reports each step. To get a notification on a failed cut, use the [example automation](docs/auto-stop.md#notify-on-a-failed-cut). All entities, targets, events and repair issues: [Auto-stop](docs/auto-stop.md).

## Bean profiles

In **Configure → Add / Edit / Delete bean profile**, each coffee gets a name. Optionally, it gets a note and a target shot time (pump throttle). The select **Bean** sets the active bean. A bean is only a bean. The ratio comes from the recipe or the number *Target ratio*. The pump profile comes from the recipe or the select *Brew profile*.

- When a bean profile exists, one bean profile is always active. The first profile that you add becomes active. If you delete the active profile, the newest profile that remains becomes active.
- Each saved brew stores the name of the bean. If you rename or delete a profile, the brews that you saved before do not change.

On a dashboard, the bean button of the recipe card opens the [bean dialog](docs/card.md#bean-dialog) to choose, add, rename and delete beans. The services [`add_bean`, `rename_bean` and `delete_bean`](docs/services.md#bean-services) do the same from automations.

## Recipes

A recipe is a named set of values: a **bean**, a **pump profile** (or pour-over profile), a **brew ratio** and the **settings of that profile**. If set, it also has a **grind setting** and a **dose**. The profile settings are:

- Standard: *Standard pump power*.
- Target time: *Target shot time*.
- Allongé: *Allongé flow target*.
- Your own profiles: the values that you made *adjustable in recipe* in the [profile editor](#profile-editor).

- **Choose a recipe** with the select **Recipe** or with the recipe button in the recipe tile. The button opens the **recipe picker**. It is a dialog with a search field, filters and the list of recipes. See [Recipe picker](docs/card.md#recipe-picker). The values of the recipe apply from the next brew.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/recipe-picker-dark.png">
  <img alt="Recipe picker with a search field, filters, the recently used recipes and the recipes in groups by bean" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/recipe-picker-light.png" width="480">
</picture>

<sub>The recipe picker with the real recipes and beans of a station.</sub>

- **Modified.** If you change the bean, the profile, the ratio or a setting after you chose a recipe, the recipe shows **modified**. The recipe tile marks the changed row. A recipe never changes automatically.
- **Attributes for automations.** The *Recipe* select has `modified` (true if a value differs from the recipe) and `modified_fields` (the names of those values). The *Recipe* and *Brew profile* selects have `method` (`espresso` or `pourover`). On the *Recipe* select, `method` is empty without a chosen recipe. The *Recipe* select also has `steam_switch` (the entity ID of the steam switch, or empty without one), `steam_after_brew` (the value that the next brew uses) and `steam_recipe` (the value stored in the recipe). The last two are empty without a chosen espresso recipe. `modified_fields` contains `steam_after_brew` if the two values differ. The numbers *Grind setting* and *Dose* have `in_range`. It is false outside the range of the number and empty without a value. *Dose* also has `first_step`, the value where the first + of the card starts.
- **Recipe actions** (also available as [services](docs/services.md#recipe-services)): **Save**, **Save as new recipe…**, **Discard changes**, **Rename…** and **Delete…**.
- **No recipe:** To set no recipe, choose — in the more-info dialog of the *Recipe* select (the option `none`). This does **not** reset values. The target ratio and the profile settings keep their values.
- You cannot delete a pump profile that a recipe uses. The error names the recipes. A bean with recipes is deleted only together with them: in the bean dialog, or with `delete_recipes` of `delete_bean`.
- **Grind setting.** The number *Grind setting* holds the current setting of your grinder. A recipe stores it. The brew card shows it after the bean.
- **Dose.** The number *Dose* is the dose that a brew uses if the station did not weigh a dose. It counts only for a brew that *Prepare brew* prepared. A run that *Prepare brew* did not prepare gets no dose and no ratio target. An example is a flush or rinse that you start with the machine button or the machine switch. A start with the **Brew** switch always counts as a prepared brew, so do not use it to flush.

### Heat for steam after brew

An espresso recipe can turn on a switch that heats the machine for steam. The machine is then hot for steam when the cup is out.

1. Go to **Settings → Devices & services → Coffee Assistant → Configure**.
2. In the step for brew detection, choose the **Steam switch**. It is a switch entity. Leave the field empty to turn the function off.
3. Choose an espresso recipe. The recipe tile shows the new row **Heat for steam after brew** below the dose with a checkbox.
4. Select the checkbox. Select **Save** in the ⋮ menu to store the value in the recipe.

- The value belongs to the recipe. A recipe from before this function (without the setting) has the checkbox off.
- A change applies from the next brew. It marks the recipe as **modified**, like the other values. **Discard changes** or a new choice of the recipe sets the stored value again.
- **Save as new recipe…** stores the value that the checkbox shows.
- The checkbox shows only with a steam switch in the options and with an espresso recipe chosen. A pour-over recipe has no such value.
- The station reads the value when the brew starts. A change during the brew applies from the next brew.

If the value is on, the station turns on the steam switch at the end of every real brew. This includes the auto-stop, a stop with the **Brew** switch, the end of a pump profile and a stop of the scale timer by hand. A manual stop of a real brew before the target weight also turns the steam on. The station turns the steam on at the end of the run, not after the saving. A run that is too short or has too little coffee for the station to save as a brew does not turn the steam on (the limits of the brew detection). This is, for example, a flush or a rinse with the **Brew** switch, or a scale timer that runs a few seconds without flow. If the machine switch does not start a brew, the station does not turn the steam on.

The station never turns the steam switch off. If the switch is missing or `unavailable`, or if the call does not finish in 10 seconds, the station writes a warning to the log. It does not try again. The brew is saved as usual.

### Recipes with your own profiles

In the [profile editor](#profile-editor), turn on **adjustable in recipe** next to a value of your own profile. Several recipes can then use the same profile with different values. If you choose a recipe of the active profile, the recipe tile shows a row with − and + for each such value. The exit that ends the shot is the *Target* row.

## Pour-over

A **pour-over recipe** guides a hand pour (V60 or similar) on the scale:

- It finds the dose.
- It gives a 5-second countdown when you start the timer of the scale or the **Brew** switch.
- It shows the poured weight against the plan, the next target and the time to the next pour.
- When you are finished, the station stores the brew like each other brew.

A pour-over recipe has a **bean**, a **grind setting**, a **dose** and a **pour-over profile**. The **ratio** and the **water temperature** of the profile are default values, and a recipe can set its own values. Pour-over recipes are in the same **Recipe** select as your espresso recipes.

**Pour-over never controls the machine.** The station never operates a machine switch or a pump, and there is no auto-stop.

### Pour-over profiles

A pour-over profile has a name, one to ten **pours**, a default **ratio**, a default **water temperature** and a **target time**. Each pour has a **start**, a **share of the final water** and, optionally, a **pace range** in g/s. The pace range sets the slope of the target ramp that the chart draws.

- **The final water is the dose × the ratio.** The target of a pour is its share of the final water. For example, take a dose of 15 g and a ratio of 1 : 15. The final water is 225 g. With a first share of 20 %, the first pour ends at 45 g. The **last pour is always 100 %**.
- **Built-in profiles.** The integration includes two profiles by Lance Hedrick. They are read-only.

  | Profile | Ratio | Water temperature | Target time | Pours (share of the final water) |
  |---|---|---|---|---|
  | **One and Done** | 1 : 15 | 93 °C | 2:00 – 2:30 | 0:00 to 20 % (5–10 g/s) · 0:30 to 40 % (5–10 g/s) · 1:00 to 100 % (9–10 g/s) |
  | **Two and Done** | 1 : 15 | 87 °C | 2:00 – 2:10 | 0:00 to 20 % (4–6 g/s) · 0:20 to 34.4 % · 0:40 to 45.6 % · 1:00 to 100 % |

  The integration shows the temperature so that you can heat the water. It does not control the temperature.
- **Create your own** in the profile editor. *New* asks if it is a pump profile or a pour-over profile.
- **Choose a profile** with the *Brew profile* select.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-editor-dark.png">
  <img alt="Profile editor showing the own pour-over profile One and Done (copy): ratio 1:15, temperature 93 °C, target time 2:00 to 2:30, a preview of the water over time for a 15 g dose, and its three pours with start, share of the final water, the grams and the pace range" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-editor-light.png" width="100%">
</picture>

<sub>The copy that **Duplicate** makes of the built-in One and Done, with a dose of 15 g for the preview (final water 225 g).</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-tile-dark.png">
  <img alt="Recipe tile with a real pour-over recipe: the recipe button, the Bean button, the Brew profile button with the water over time for One and Done, the rows Ratio, Temperature, Grind setting and Dose, and the line with final water 225 g and target time 2:00 to 2:30" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-tile-light.png" width="480">
</picture>

<sub>A real pour-over recipe with the built-in profile One and Done, grind setting 62 and a dose of 15.0 g.</sub>

A pour-over recipe stores the **ratio** and the **temperature** only if you changed them for this recipe. In the recipe tile, the rows **Ratio** and **Temperature** have − and + while a recipe of this profile is chosen. If you choose another profile, the station discards a ratio or temperature that you changed by hand. If you save the chosen pour-over profile with a new default ratio or temperature, it discards only the value whose default changed.

### How a pour-over brew goes

1. **Choose the profile or the recipe.**
2. **Turn on *Prepare brew*.** The card shows the pours and waits for the start. The start turns it on automatically if it is off, and the end of the brew turns it off.
3. **Weigh the dose** as for espresso (see [Brew recording](#brew-recording)) before you start. Without a weighed dose, the station uses the dose of the recipe or the *Dose* number. If there is none of them, the brew does not start. For a larger pour-over dose, increase the **Dose range maximum** in the options.
4. **Start the brew** with the timer of the scale or the **Brew** switch. Without a timer entity (basic mode), only the switch starts the brew. Both starts give a **5-second countdown**. Then the brew time starts at 0:00, **also if you did not pour yet**.
   - If you start to pour during the countdown, the countdown ends there.
   - If you turn off the **Brew** switch, or stop or reset the timer, during the countdown, the station drops the start.
   - From the start, **each increase of the weight counts as water**. Thus weigh the dose before you start.
5. **End the brew.** Push **Done** on the card, turn off the **Brew** switch, or stop the timer of the scale. The station stores the brew and the card shows it in the history.
   - Some scales have an automatic timer function that stops the timer, for example during the pause after the bloom. Turn off that function on the scale.
   - If the timer of the scale runs again within 5 minutes and you did not reset it, the same brew continues.

The card during a pour-over brew:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-countdown-dark.png">
  <img alt="Brew card in the countdown of a pour-over: 3 seconds left, the dose 13.9 g, the first pour with a target of 42 g, the target ramps of the three pours and the target time band" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-countdown-light.png" width="100%">
</picture>

<sub>The countdown, 3 s before a One and Done brew with a dose of 13.9 g. The image uses the data of a real brew, fed to the integration again.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-live-dark.png">
  <img alt="Brew card during a pour-over: LIVE, 72 g poured of the 83 g target of pour 2, the next pour in 24 s, time 0:36, and the chart with the weight against the target ramps" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-live-light.png" width="100%">
</picture>

<sub>The same brew at 36 s, with 72 g poured. The card shows it as a brew in progress.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-result-dark.png">
  <img alt="Brew card with a stored pour-over brew: 13.9 g dose, 198.5 g water, ratio 1:14.3, time 2:17, the weight against the target ramps of the three pours and the target time band" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-result-light.png" width="100%">
</picture>

<sub>A real brew from 2026-12-19: One and Done, 13.9 g dose, 198.5 g water, 2:17.</sub>

Press **Replay** on a stored pour-over brew. The card plays the brew in real time in the pour-over view, with the badge *Replay*.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-replay-dark.png">
  <img alt="Brew card replaying a stored pour-over brew: badge Replay, 115 g poured of the 195 g target of pour 3 at time 1:04, and the chart with the weight against the target ramps" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-replay-light.png" width="100%">
</picture>

<sub>The replay of the brew from 2026-12-19 at 1:04, in the last pour.</sub>

**End of the brew and stored data.**

- The card shows *Let it drain* when you are in the last pour and the water stopped.
- The station does not store a run with very little water.
- A stored pour-over brew counts in the brew count and in the coffee total. Its *yield* is the poured water, its *ratio* is water per gram of coffee and its *duration* is the total time. Fields: [Stored brews](docs/brews.md#stored-brews).
- Pour-over also works in [basic mode](docs/brews.md#basic-mode).

To go back to an earlier version, see [Upgrading](docs/upgrading.md#going-back-from-110).

## Pump profiles and pump throttle

These features need hardware that most machines do not have. All built-in values are start values. Try each function in `observe` first.

**Necessary hardware:**

- The **machine switch** of the auto-stop must be a **relay** that starts and stops the pump (switch type *Relay*). With a socket, the pump entities do not exist.
- A **number entity that sets the pump power**. Choose it as *Pump power* in the options. For example, an ESPHome phase-angle or pulse-skip dimmer in the pump circuit. Powers are in % of its maximum.

CAUTION: Use only a pump that returns to full power **by itself** when Home Assistant or the connection is not available. In `throttle` mode, the integration sets the pump to its maximum at each shot start and end. But it cannot guarantee full power.

**Mode** (select *Pump throttle*): `off` (nothing runs), `observe` (default: a dry run that never writes to the pump) and `throttle` (the integration sets the power).

**Brew profile** (select): the profile for the next shot. The built-in profiles are *Standard*, *Soft preinfusion*, *Blooming*, *Allongé*, *Lever approximation* and *Target time*. Their phases are in [Pump control](docs/pump-control.md#built-in-profiles). Create your own profiles in the [profile editor](#profile-editor). You can also import them with the [profile services](docs/services.md#pump-profile-services). The format is a subset of the [GaggiMate profile format](https://docs.gaggimate.eu/docs/profiles/).

**Prepare brew gate.** A profile runs only if the **Prepare brew** switch is **on when the pump relay turns on**. If not, the shot runs at full power. Thus a flush or rinse that *Prepare brew* did not prepare runs at full power. An example is a flush that you start with the machine button or the machine switch. Turn on the switch before the shot, manually or from an automation. The **Brew** switch turns on *Prepare brew* when it starts a shot. Do not use the **Brew** switch to flush. *Target time* does not use the switch.

**Pump throttle (profile *Target time*).** The throttle predicts when the auto-stop will cut. If a shot would end too early, the throttle makes the shot slower. The target shot time comes from the entity *Target shot time* (10–90 s, default 30) or from the bean. The throttle acts only after you measured the pump minimum. If the shot is still too fast, the card shows **grind finer**. See [Pump throttle](docs/pump-control.md#pump-throttle-profile-target-time).

**Settings to measure.** Measure these values one time and enter them in the entities of the station (0 = not measured). The steps are in [Pump control](docs/pump-control.md#pump-minimum-and-scaled-powers).

- **Pump minimum:** the lowest power at which your pump still supplies water.
- **[Flow at 100 %](docs/pump-control.md#how-to-measure-the-flow-at-100-):** the flow of your pump at full power. The profile previews then draw flow phases at the correct height.
- **[Flow at 50 %](docs/pump-control.md#how-to-measure-the-flow-at-50-)** (optional): the flow of your pump at half power. It gives the pump model the shape of your pump curve. It needs *Flow at 100 %*.
- **[Flow at pump minimum](docs/pump-control.md#how-to-measure-the-flow-at-pump-minimum)** (optional): the flow at the *Pump minimum*. It needs *Flow at 100 %*.

For profiles with a pause, turn off the **Auto timer stop** of the scale. If not, the scale can end the brew during the pause. A repair issue tells you when this function is on.

**Flow phases with a pressure sensor.** A pump model turns the target flow and the measured pressure into pump power at once. The scale corrects the model slowly. After each stored brew, the integration learns the level of your pump curve (switch *Pump throttle learning*). With *Flow at 100 %* set, a flow phase without a transition starts at 100 % pump power (see [the drive](docs/pump-control.md#flow-phases-with-a-pressure-sensor-flow-feed-forward)). Without a sensor, nothing changes. See [Pump control](docs/pump-control.md#flow-phases-with-a-pressure-sensor-flow-feed-forward).

Safety rules, the profile format, all entities and flow phases: [Pump control](docs/pump-control.md).

## Pressure sensor

**Status: not tuned.** An optional pressure sensor on the brew line adds pressure to the brew card and to the pump profiles. Without the sensor, nothing changes.

**Set up:** Go to **Settings → Devices & services → Coffee Assistant → Configure → Pressure sensor**.

- **Pressure sensor:** A sensor with the device class `pressure`. Leave the option empty to switch the features off.
- **Maximum machine pressure:** The setting of the overpressure valve, in bar. It is the top of the pressure axis on the card. After a step up of a pressure target, the pressure control also uses it to expect the pressure. It does not limit the pump.
- **Report rate:** The sensor must report a value often. See [Report rate of the sensor](docs/pressure.md#report-rate-of-the-sensor).

**What you get:**

- **Brew card:** A raspberry pressure line, the tile **Pressure** and the peak pressure of each brew.
- **Pressure phase:** A pump kind next to Power, Flow and Pause. The integration steers the pump power to a pressure target in bar.
- **Pressure cap and exit:** A phase can have a maximum pressure. A phase can end at a pressure value.
- **Pause:** A pause ends only by time. It has no other exit, also not a pressure exit.
- **Built-in profiles:** *Classic 9 bar* and *Lever 9→6 bar*. They are in the list only if the pressure sensor works.

**Device mode (optional):** If your pump runs the ESPHome component `psm_pump` from [`esphome/`](esphome/README.md), the pressure loop runs on the ESP32. The component needs ESPHome 2026.2.0 or newer. See [Device mode](docs/pressure.md#device-mode-pressure-control-on-the-esp32).

Details: [Pressure sensor](docs/pressure.md).

## Services

Services let you control beans, profiles, recipes and stored brews from automations and scripts. Fields, rules and responses: [Services](docs/services.md).

| Service | Purpose |
|---|---|
| `coffee_assistant.delete_brew` | Delete a saved brew |
| `coffee_assistant.learn_stop_from_brew` | Teach the auto-stop from a past brew |
| `coffee_assistant.add_bean`, `rename_bean`, `delete_bean` | Add, rename or delete a bean profile |
| `coffee_assistant.import_profile`, `export_profile`, `delete_profile` | Import, export or delete a pump profile |
| `coffee_assistant.save_recipe`, `rename_recipe`, `delete_recipe` | Save, rename or delete a recipe |
| `coffee_assistant.clear_value` | Clear the number *Grind setting* or *Dose* |

## Events

| Event | Fires |
|---|---|
| `coffee_assistant_brew_completed` (bus event) | When the station saves a brew. Data: `brew_id`, `dose`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `method` and more — [all fields](docs/brews.md#event-coffee_assistant_brew_completed) |
| **Auto-stop** (event entity) | `cut`, `switch_failed`, `cut_failed`, `no_target`, `cut_skipped`, then the learning result — [details](docs/auto-stop.md#event-entity-auto-stop) |
| **Pump throttle** (event entity) | `triggered`, `corrected`, `ended` — [details](docs/pump-control.md#entities) |

Event entities restore their last event after a restart. A state trigger on them must have `not_from: ["unavailable", "unknown"]`. Your own frontends can use the [websocket API](docs/brews.md#websocket-api).

## Upgrading

Read [Upgrading](docs/upgrading.md) before you update. It lists the changes that need an action, and how to go back to an earlier version. It also has the mapping of names for users of DiFluid Microbalance 0.7.0 / 1.0.0b.

## Limitations

- **Basic mode** is less precise.
  - The weight arrives only as often as the weight entity updates.
  - The station cannot stop the timer of the scale.
  - The timer entity can continue to run after the auto-stop. Then the station records a further shot only after the timer entity turned off and on again. The Brew switch also starts a new record.
  - A weight sensor that writes a new state only when the value changes sends too few readings for automatic dose detection. Set the number *Dose* yourself.
  - A restart during a brew splits a brew that the timer entity started (not the Brew switch). The auto-stop does not stop the second part. Use the Brew switch for the brews that you want to protect.
- **Two stations with the same pump power entity or machine switch** both write to it. Use one entity for each station.
- If you reload the integration (or restart) during a brew, the brew gets the bean that is active when it ends.
- With a scale integration, a reload, restart or connection drop can occur between an auto-stop cut and the timer stop. Then the timer stays on until you stop it manually.
- **Pour-over:** There is no auto-stop and no control of the water temperature.
- With bean profiles, there is no "no bean" choice. To brew without a bean, delete all profiles.
- The pump throttle (profile *Target time*) cannot slow a very fast shot enough. The shot stays too fast and is marked `unreachable`.
- Pump profiles control the pump power and, with a pressure sensor, the pressure. They do not control temperature or valve.
- Flow phases without a pressure sensor react slowly: the scale flow comes late. With a sensor, the model reacts at once but learns your pump over a few stored brews.
- A scale value without a usable weight gives no auto-stop, no throttle and no pump profile. An example is a unit that the station cannot convert to grams.
- In the recipe tile, the *Brew profile* button has no mark when it differs from the chosen recipe. The **modified** badge shows the difference. The pump minimum and the Allongé flow target have no control in the tile. Change them on their entities.

## Troubleshooting

- **The setup does not show the scale.** The option *Scale integration* appears only while a scale integration with the scale interface is loaded (DiFluid Microbalance 1.0.0 or newer). Else use *Entities*.
- **The card still shows the old version after an update.** Reload the dashboard. For dashboards in YAML mode, update `?v=` in the resource URL.
- **No dose or ratio.** The scale must show a stable weight in the dose range before the brew (12–40 g by default). If your doses are different, change the range in Configure.
- **The station records no brew (basic mode).** A brew starts with the timer entity or the Brew switch. Make sure that the weight sensor has the device class `weight` and a value.
- **The auto-stop does nothing.** Make sure of these points:
  - A machine switch is configured.
  - The brew has a target (see [Auto-stop](#auto-stop)). If not, the card shows "no target".
  - The cup was tared.

  Look at the **Auto-stop** event entity and at **Settings → Repairs**.
- **A pump profile never runs.** *Prepare brew* must be on when the pump relay turns on. If not, the attribute `last_outcome` of the *Brew profile* select is `not_prepared`.
- **Repair issues** disappear automatically when the cause is gone. Each issue names its cause and its fix.
- **Diagnostics:** Go to **Settings → Devices & services → Coffee Assistant → ⋮ → Download diagnostics**. The file has the options, the learned values, the last brews and the pump settings.

Issues: [github.com/radecke/ha-coffee-assistant/issues](https://github.com/radecke/ha-coffee-assistant/issues)

## Development and tests

Run `pytest` from the repository root. The CI runs the suite against the minimum Home Assistant version from `hacs.json` and the current release (see `.github/workflows/tests.yml`). Card tests need node, for example `node tests/card_retry_test.mjs`.

Scale integrations: [docs/scale_provider.md](docs/scale_provider.md) describes the interface. `tests/test_provider_api.py` tests it.

## License

GPL-3.0. See [LICENSE](LICENSE). Versions up to 1.4.4 were released under MIT.
