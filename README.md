<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/dark_logo@2x.png">
    <img alt="Coffee Assistant" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/logo@2x.png" width="412">
  </picture>
</p>

# Coffee Assistant for Home Assistant

Coffee Assistant is a custom integration for Home Assistant. It makes a coffee scale into a brew assistant. It records each brew, stops the machine at the target weight, controls the pump power and keeps your beans, recipes and grind settings.

It works with **any scale that has a weight sensor in Home Assistant** (basic mode). A **scale integration that provides the Coffee Assistant scale interface** gives the station every frame of the scale, its timer and its commands. An example is [DiFluid Microbalance](https://github.com/radecke/ha-difluid-microbalance) 1.0.

- **Brew history:** The station saves each brew automatically with the dose, yield, ratio, brew time, the flow profile and the shot metrics. Sensors show the latest brew, the totals and the dose of the next brew. An event starts your own automations.
- **Brew switch:** A switch starts and ends a brew from Home Assistant, with or without a timer on the scale.
- **Auto-stop:** The auto-stop turns off the machine switch early, so that the cup has the target weight (a ratio × the dose) after the drips stop. It learns from each shot.
- **Pump profiles and pump throttle:** For machines whose pump power Home Assistant can set. Profiles shape the shot: preinfusion, blooming, allongé, a lever-like decline, or your own profiles. The pump throttle makes a shot slower if it would end too early.
- **Beans, recipes and grind setting:** A recipe saves a bean, a brew profile, a ratio, a grind setting, a dose and the profile settings under a name. One choice sets all of them.
- **Pour-over:** The station guides a hand pour on the scale with a countdown, a target for each pour and the time to the next pour. Built-in profiles are *One and Done* and *Two and Done*. You can make your own.
- **Profile editor:** A dashboard card to make and change your own pump profiles and pour-over profiles, with a live preview.
- **Brew card:** A dashboard card with the live flow curve, the metrics of each brew and the last 200 brews. You can browse, replay and delete brews. Tile features show the profile, bean, recipe and grind setting.
- **Pressure sensor (optional, not tuned):** The card shows the pressure of each brew. Pump profiles can hold a pressure, limit it in a phase and end a phase at a pressure value.
- **Import from DiFluid:** The station takes brews, learning data, beans, recipes and options from DiFluid Microbalance 0.7.0 / 1.0.0b.
- **Services, events, diagnostics** and repair issues.

> Not affiliated with or endorsed by DiFluid or any other scale or machine maker.

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Setup](#setup)
- [First brew](#first-brew)
- [Entities](#entities)
- [Brew recording](#brew-recording)
- [Brew switch](#brew-switch)
- [Brew card](#brew-card)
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
  - **Basic mode:** A weight sensor from any integration. The sensor must have the device class `weight` and a mass unit, for example grams or ounces. Optional: a flow sensor, a tare button and a timer. The timer is a binary sensor that is on while the timer of the scale runs. Without a timer entity, a brew starts with the [Brew switch](#brew-switch).
- For the auto-stop: a **machine switch** and its **type**. This is a switch that supplies power to the machine or its pump. When the switch is off, the pump must stop. The type is *relay* (a relay in the brew circuit: it starts and stops the brew) or *socket* (a smart socket: it can only stop).
- For pump profiles and the pump throttle, also: a machine switch of the type *relay*, and a number entity for the pump power (for mode `throttle`).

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
4. Optional: In **Machine control**, choose the **machine switch** for the [auto-stop](#auto-stop) and its **switch type**. There is no preset type. *Relay*: a relay in the brew circuit, which starts and stops the brew. *Socket*: a smart socket, which can only stop.
5. Optional: In **Machine control**, choose the **pump power** entity for [pump control](#pump-profiles-and-pump-throttle). This needs a *relay*. Without a machine switch, or with a *socket*, the form shows an error at this field.
6. Only with a relay and a pump power entity: the step **Pump values** asks for the *Pump minimum*, the *Flow at 100 %* and the *Flow at pump minimum*. All fields are optional. Leave a field empty to measure it later (see [how to measure](docs/pump-control.md#how-to-measure-the-flow-at-100-)). After the setup, only the entities hold the values.
7. Read the last page, **Station ready**. It lists the next steps for your choices. A new station shows this page. An import from DiFluid does not.
8. Add the [brew card](#brew-card) to a dashboard.

**Import from DiFluid.** If you used the brew features of DiFluid Microbalance 0.7.0 or 1.0.0b, choose **Import data from DiFluid** instead of a new station. Update DiFluid Microbalance first. See [Upgrading](docs/upgrading.md).

**Options.** To change the options later, go to **Settings → Devices & services → Coffee Assistant → Configure**:

- **Scale source:** Change between scale integration and entities, or choose other entities.
- **Brew detection and machine switch:** The brew detection thresholds, the **machine switch** with its **switch type**, and the **pump power** entity. A change of the type reloads the station. The pump entities exist only with a relay. The form explains each threshold.
- **Grind setting range:** The minimum, maximum and step of the number *Grind setting*. The default is 0–100 in steps of 1.
- **Pressure sensor:** See [Pressure sensor](#pressure-sensor).
- **Add / Edit / Delete bean profile:** See [Bean profiles](#bean-profiles).

Several stations can work at the same time, for example one for each machine. You can use basic mode stations and scale-integration stations together.

## First brew

1. Add the card: edit a dashboard, choose **Add card**, then pick **Coffee Assistant brew profile**. See [Brew card](#brew-card).
2. Weigh the dose: tare the portafilter or dosing cup and add the beans. See [Brew recording](#brew-recording).
3. Start a brew. How depends on the machine switch:
   - No machine switch: start the timer of the scale. Without a timer, turn on the **Brew** switch of the station.
   - Relay: turn on the **Brew** switch of the station (or use the button on the card). It turns on the relay and so starts the brew.
   - Socket: start the machine itself. The station records the brew with the timer of the scale. Without a timer, turn on the **Brew** switch. It only starts the recording.
4. For the auto-stop, set a target ratio first. See [Auto-stop](#auto-stop).

## Entities

The entity IDs in the examples are for a station with the name "Kitchen". The entities of the scale (for example weight and battery) belong to the scale integration, not to the station.

| Group | Entities |
|---|---|
| Brews | **Next dose** (sensor), **Last dose**, **Last yield**, **Brew ratio**, **Brew duration**, **Brew count**, **Coffee ground total**, **Dose correction** (number: sets the dose of the latest brew), **Brew** (switch: on while a brew runs, turn it on or off to start or end a brew), **Prepare brew** (switch), **Tare** (button) — [details](docs/brews.md#brew-entities) |
| Auto-stop | **Target ratio**, **Learned stop latency**, **Stop drip**, **Last switch latency**, **Stop learning samples**, **Stop deviation**, **Auto-stop** (event), **Reset stop learning** — [details](docs/auto-stop.md#entities) |
| Beans and recipes | **Bean**, **Recipe** (selects), **Grind setting** (number), **Dose** (number: the dose that a brew uses when the station did not weigh one) — [recipes](#recipes) |
| Pump control | **Brew profile** (select, each station has it), and only with a [machine switch of the type relay](#auto-stop): **Pump throttle** (mode select), **Target shot time**, **Pump minimum**, **Standard pump power**, **Allongé flow target**, **Flow at 100 %**, **Flow at pump minimum**, **Pump throttle learning**, **Predicted shot time**, **Last pump power**, **Pump power exponent**, **Pump throttle learning samples**, **Reset pump throttle learning**, **Pump throttle** (event) — [details](docs/pump-control.md#entities) |

The brew entities keep their values while the scale is off.

## Brew recording

The station records each brew automatically. It uses the **timer of the scale** (or a timer entity in basic mode). A brew starts when the timer starts. It ends when the timer stops, plus a short capture tail (`tail_seconds`, default 3 s). You can also start and end a brew with the [Brew switch](#brew-switch).

- The station does not save a run that is shorter than 5 s or that has less than 5 g yield.
- **Dose:** the last stable weight between 12 and 40 g in the 30 minutes before the brew. Stable means within ±0.3 g for a minimum of 3 s. To weigh the dose, tare the dosing cup or portafilter, add the beans, then brew.
  - The station uses each weighed dose for one saved brew only.
  - A cup with the yield can become the dose of the next brew if you put it back on the scale after the brew. Weigh the coffee again before the next brew, or make the range smaller.
  - If the station did not weigh a dose, the brew uses the number *Dose* (see [Recipes](#recipes)), if it has a value.
- **Yield:** the last recorded weight. If you lift the cup after the stop, the station ignores that weight. **Ratio:** yield ÷ dose.
- Without the auto-stop, stop the timer when the last drips are in the cup. The paused scale sends no weight.
- A Bluetooth drop, a Home Assistant restart during the brew and a pause of less than 5 minutes do not split a brew. Exception: [basic mode](#limitations) with a timer entity.
- Home Assistant stores the last 200 brews with their flow profiles. Each brew gets shot metrics: `first_drop`, `peak_flow`, `mean_flow`, `flow_cv`.

All rules and stored fields: [Brews](docs/brews.md).

## Brew switch

Each station has a switch **Brew** (`switch.kitchen_brew`). The switch is on while a brew runs, independent of how the brew started.

- Turn the switch on to start a brew from Home Assistant. With a *relay*, the station also turns it on. With a *socket*, the switch only starts the recording: start the machine itself.
- Turn the switch off to end the brew. With a relay, the station also turns the machine switch off. With a socket, it does not.
- At the target, the auto-stop turns the switch off.
- With a scale that has no timer, use this switch to record brews.

The scale must be connected and must send a weight. If not, the switch does not turn on and shows an error. The brew card has the same control as a button. The station also has a button **Tare** that tares the scale if the scale has this function. Details: [Brew switch](docs/brews.md#brew-switch).

## Brew card

The integration includes a dashboard card. It adds the card as a dashboard resource automatically (storage mode). The card shows the **flow rate** of a brew over time, with the weight as a second curve. Browse the stored brews with the arrow buttons. On touch devices, swipe to the right for older brews and to the left for newer brews.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-dark.png">
  <img alt="Brew card showing a real espresso: 16.0 g dose, 48.7 g yield (target 48.0 g from the profile), ratio 1:3.04, 25.6 s shot time, with the recipe chip, the Start brew button, bean, grind setting, pump profile Slow soup, shot metrics, the smoothed flow line and the pump power band" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-light.png" width="100%">
</picture>

<sub>A real brew recorded by the integration with a pump profile: 16.0 g dose, 48.7 g yield (target 48.0 g from the profile), 25.6 s shot time (pump on to off).</sub>

```yaml
type: custom:coffee-assistant-brew-card
device_id: <your scale's device id>   # optional with a single scale
title: Espresso                       # optional
chart_height: fill                    # optional: pixels (100–2000) or fill
expand_when_active: true              # optional: full screen while ready or brewing
flow_smoothing: 3                     # optional: seconds (0–10), 0 = raw scale flow
```

- **Live:** When a brew starts, the card shows that brew with the auto-stop target below the weight.
- **Ready:** While **Prepare brew** is on and no brew runs, the card shows the weighed dose and the target for the next brew.
- **Full screen** (`expand_when_active: true`): The card covers the dashboard view while a brew is ready or runs.
- **Stored brews:** Each brew shows a smoothed flow line, the bean, the metrics, the target and the recipe. **Replay** plays the brew again in real time. **Delete** removes the brew after a confirmation.
- **Pump control:** A band below the chart shows the commanded pump power (with a *Pump power* entity).

For a dashboard in YAML mode, add the resource manually. Add the version of the integration as `?v=`. Change this value at each update.

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.2.0
      type: module
```

All options and views: [Brew card](docs/card.md). The card also guides a [pour-over](#pour-over).

### Profile preview

A tile feature for the *Brew profile* select. Below the dropdown, it draws the selected profile: the pump power of each phase, the condition that ends each phase and the phase names. For *Target time*, it shows the target shot time. For *Standard*, it shows the Standard pump power. Below it, a **Brew Ratio** row sets the target ratio. A profile whose last phase ends the shot shows a read-only row *Target 1 : 2.7 (from profile)*. An own profile that you stop manually shows *Manual*. A value of your own profile with the mark *adjustable in recipe* gets its own − / + row.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-dark.png">
  <img alt="Recipe tile for the Brew profile select with the profile preview: Blooming - fill at full power until 1.5 g or 12 s, bloom with the pump off for 30 s, then a flow phase at 2.2 g/s until the target weight, Brew Ratio 1 : 2.7" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-light.png" width="480">
</picture>

<sub>The built-in profile Blooming with a target ratio of 1 : 2.7 (43.2 g for a 16 g dose).</sub>

More tile features: **bean select** (the *Bean* select, only the bean changes), **recipe select** (the *Recipe* as the first row, with a ⋮ menu to save, rename and delete recipes), **grind select** (the *Grind setting* and the *Dose* as rows with − and +) and **profile select** (the dropdown of the profile).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-dark.png">
  <img alt="Recipe tile for the Brew profile select with all five features: the recipe Tres Potros Turbo with its menu button, the bean 19grams Tres Potros, the pump profile Turbo, its preview (full power until the target 1 : 3 or 30 s), the read-only row Target 1 : 3 (from profile), grind setting 17 and dose 16.0 g and the line Yield 48 g" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-light.png" width="480">
</picture>

<sub>Real settings of a station: the recipe Tres Potros Turbo with its bean, its own profile Turbo (one phase at full power, stops at 1 : 3), grind setting 17 and dose 16.0 g.</sub>

Add the features to a tile card of the select:

```yaml
type: tile
entity: select.<your scale>_pump_profile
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

In a sections view, the card must have `rows: auto`. The three `none` actions prevent the more-info dialog of the tile. All details: [Brew card](docs/card.md#profile-preview-tile-feature).

### Profile editor

A card to make and change pump profiles and [pour-over profiles](#pour-over-profiles) without JSON. Choose a profile at the top. **New** asks which kind you want.

- Each phase of a pump profile is a card with the pump (*Power* in %, *Flow* in g/s or *Pause*), the transition and the exit conditions (weight, flow, ratio or time). A phase needs at least one exit.
- Drag a phase by its handle to change the order.
- The card shows each problem at its field and does not save while a problem remains.
- Built-in profiles are read-only. **Duplicate** makes a copy that you can edit (not for *Target time*). The copy gets the exit *Ratio ≥* with the ratio that the built-in would stop at if you chose it now.
- **Delete** asks first. You cannot delete a profile that a recipe uses.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Blooming (copy): the preview of its pump course with the phases Fill, Bloom and Flow, the collapsed phases Fill and Bloom, and the open phase Flow with pump Flow 2.2 g/s, a linear transition of 5 s, and the exit conditions Ratio ≥ 2.7 (adjustable in recipe) and Time ≥ 120 s, which end the shot" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-light.png" width="100%">
</picture>

<sub>The copy that **Duplicate** makes of the built-in Blooming, with *Ratio ≥ 2.7* added to its last phase (the ratio Blooming ran with on a real station). The last phase is open.</sub>

```yaml
type: custom:coffee-assistant-profile-editor
entity: select.<your scale>_pump_profile   # optional with a single scale
grid_options:
  columns: full
  rows: auto
```

All details: [Brew card → Profile editor](docs/card.md#profile-editor-card).

## Auto-stop

To use the auto-stop:

1. Set a **target ratio** (for example 2.5, yield ÷ dose).
2. Go to **Configure → Brew detection and machine switch**.
3. In *Machine switch*, choose the switch that supplies power to the machine or its pump.
4. In *Switch type*, choose *Relay* or *Socket*. There is no preset type.

The pump must stop immediately when this switch turns off. While a brew runs, the integration turns off that switch early. The weight in the cup **after the drips stop** is then at the target. Without a machine switch, the feature is off.

**Relay or socket.** A *relay* is a relay in the brew circuit. It starts and stops the brew. The Brew switch turns it on, and pump profiles and the pump throttle work with it. A *socket* is a smart socket that can only stop. The Brew switch never switches it. Pump profiles do not control the pump with a socket. You start the machine yourself. After the cut, a socket stays off. Turn it on again before the next brew. The auto-stop is the same for both types. A station that you set up before the option existed has a relay.

**Target.** The target is ratio × dose. The dose is the weighed dose. If the station did not weigh a dose, it is the set [dose](#recipes) (number *Dose*) for a brew that starts with *Prepare brew* on. For a fixed target in grams, use a pump profile whose last phase has a *weight ≥* exit. On a new installation, the target ratio is 0. Thus the auto-stop sets no target until you set the number **Target ratio** or choose a recipe with a ratio.

**No target.** A brew can have no target: no dose for the ratio (or ratio 0) and no *weight ≥* exit. The auto-stop does **not stop** such a brew. The card shows "no target", and the event entity **Auto-stop** fires `no_target` one time.

**Target from the pump profile.** The last phase of the active pump profile can have an exit *weight ≥* or *ratio ≥*. If it has one, that exit is the target instead of the target ratio. No built-in profile has such an exit. An own profile without such an exit has no target: you stop it manually (see [Targets](docs/auto-stop.md#targets)).

**End of the profile.** With a relay, the end of the last phase of the pump profile also ends the shot. The integration turns off the machine switch like at a cut, and the brew card shows "profile end" instead of a target.

**Cup not tared.** The auto-stop does not cut if the weight is more than 5 g above the target and was never below the target in this brew. The event `cut_skipped` reports this one time for each brew.

**Failed switch-off.** If the switch stays on, the auto-stop tries again for 2 minutes. A repair issue appears with the first attempt that does not work.

The event entity **Auto-stop** reports each step: `cut`, `switch_failed`, `cut_failed`, `no_target`, `cut_skipped`, then the result (`learned` or a reason).

### Notify on a failed cut

The repair issue appears in the settings. During a shot, nobody looks at the settings. This example sends a notification. It also covers the brews that the auto-stop does not stop (no target, cup not tared):

```yaml
automation:
  - alias: "Coffee: auto-stop could not switch off"
    triggers:
      - trigger: state
        entity_id: event.kitchen_auto_stop
        # Event entities restore their last event after a restart. Without this
        # line the last switch_failed/cut_failed would notify again after every restart.
        not_from: ["unavailable", "unknown"]
    conditions:
      - condition: template
        value_template: >
          {{ trigger.to_state.attributes.event_type in
             ['switch_failed', 'cut_failed', 'no_target', 'cut_skipped'] }}
      # Flushes and rinses have no dose, so they have no target either:
      # report "no target" only for brews started with "Prepare brew" on.
      - condition: template
        value_template: >
          {{ trigger.to_state.attributes.event_type != 'no_target'
             or trigger.to_state.attributes.prepared == true }}
    actions:
      - action: notify.mobile_app_my_phone
        data:
          title: "Coffee machine"
          message: >
            {% set kind = trigger.to_state.attributes.event_type %}
            {% if kind == 'cut_failed' %}Gave up switching it off
            {% elif kind == 'switch_failed' %}Could not switch it off, still trying
            {% elif kind == 'no_target' %}No target for this brew (no dose?), it will not stop
            {% else %}Cup not tared, it will not stop{% endif %} – check the cup!
```

If a machine switch is set, `no_target` fires for each brew without a target. This includes flushes and rinses, because they have no dose. The attribute `prepared` tells if *Prepare brew* was on when that brew started. The second condition uses it. If you have no *Prepare brew* automation, remove that condition. Then you get a notification for each brew without a target.

All entities, attributes, events and repair issues: [Auto-stop](docs/auto-stop.md).

## Bean profiles

In **Configure → Add / Edit / Delete bean profile**, each coffee gets a name. Optionally, it gets a note and a target shot time (pump throttle). The select **Bean** sets the active bean. A bean is only a bean. The ratio comes from the recipe or the number *Target ratio*. The pump profile comes from the recipe or the select *Brew profile*.

- A new bean choice changes only the bean.
- The active bean stays active after a restart.
- When a bean profile exists, one bean profile is always active.
  - The first profile that you add becomes active.
  - If you delete the active profile, the newest profile that remains becomes active.
  - After you delete the last profile, no bean is active. The select shows `none` only while there are no profiles.
- Each saved brew stores the name of the bean. If you rename or delete a profile, the brews that you saved before do not change.

You can also add and delete beans from a dashboard with the services [`add_bean` and `delete_bean`](#services). For example, use a text helper for the name and two buttons. If the service shows an error (empty name or name in use), the frontend shows it as a notification.

```yaml
# Helper: input_text.new_bean, max length 60 (Settings → Devices & services → Helpers)
script:
  add_bean:
    alias: Add bean
    sequence:
      - action: coffee_assistant.add_bean   # empty/taken names are rejected with a message
        data:
          name: "{{ states('input_text.new_bean') }}"
      - action: input_text.set_value
        target: {entity_id: input_text.new_bean}
        data: {value: ""}
```

## Recipes

A recipe is a named set of values: a **bean**, a **pump profile** (or pour-over profile), a **brew ratio** and the **settings of that profile**. If set, it also has a **grind setting** and a **dose**. The profile settings are:

- Standard: *Standard pump power*.
- Target time: *Target shot time*.
- Allongé: *Allongé flow target*.
- Your own profiles: the values that you made adjustable in the [profile editor](#profile-editor) (see [below](#recipes-with-your-own-profiles)).

Other profiles have no settings of their own. Your own profiles have no ratio if their last phase ends the shot or if you stop them manually. Their recipes keep the current ratio stored but ignore it.

- **Choose a recipe** with the select **Recipe** or with the recipe button in the recipe tile. The button opens the **recipe picker**: a dialog with a search field, filters for the method (*All*, *Espresso*, *Pour-over*) and for the bean, the three recipes you used last, and the list in groups by bean. Each row shows the name, the dose, the grind setting, the time of the last brew and the number of brews. See [Recipe picker](docs/card.md#recipe-picker). The station sets the bean first, then the pump profile of the recipe, then its ratio and settings. During a brew, the running shot keeps its target. The values of the recipe apply from the next brew.
- **Modified.** If you change the bean, the profile, the ratio or a setting after you chose a recipe, the recipe shows **modified**. The select has the attribute `modified`, and `modified_fields` names the values that are different. The recipe tile marks the changed row. A recipe never changes automatically. *Save* stores a manual change of the ratio. If you choose the recipe again, the station discards it.
- **Recipe actions** (the same actions are available as [services](#services)):
  - **Save** stores the current settings in the chosen recipe.
  - **Save as new recipe…** asks for a name. It suggests the bean and the pump profile, for example *Pacandé Caicedonia Blooming*. The dialog lists the values that the new recipe takes. Then the new recipe becomes the chosen recipe.
  - **Discard changes** sets the chosen recipe again.
  - **Rename…** changes the name.
  - **Delete…** asks first. The current settings do not change.
- **No recipe** ("—"): The station applies no recipe. A choice of "—" does **not** reset values. The target ratio and the profile settings keep the values that the last recipe (or you) set.
- You cannot delete a bean or an imported pump profile that a recipe uses. The error names the recipes.
- Each saved brew stores the name of the recipe that was chosen at its start.
- **Grind setting.** The number *Grind setting* holds the current setting of your grinder. In the recipe tile, the feature *Grind setting* has a row with − and +.
  - On a new installation, it has no value (state `unknown`, the tile shows "—"). From "—", the first + sets the minimum of the range. − at the minimum clears the value.
  - You set the range and the step in the options (*Grind setting range*). A value outside a new range stays, and the number has the attribute `in_range: false`.
  - A recipe stores the grind setting. A recipe without a grind setting clears the number.
  - Each brew stores the grind setting at its start. The brew card shows it after the bean.
- **Dose.** The number *Dose* is the dose that a brew uses if the station did not weigh a dose. A weighed dose always has priority.
  - It works like the grind setting (row *Dose* below *Grind setting*, steps of 0.5 g). From "—", the first + starts at the dose of your last brew. To clear the value, push − at the minimum, or call `coffee_assistant.clear_value`.
  - Below the dose, the recipe tile shows the expected yield, for example *Yield 48 g*.
  - The set dose counts only for a brew that starts with *Prepare brew* on. A flush or rinse without it gets no dose, no ratio target and adds nothing to *Coffee ground total*.

The station keeps the recipes for each scale through restarts.

### Recipes with your own profiles

In the [profile editor](#profile-editor), turn on **adjustable in recipe** next to a value of your own profile. This can be the pump power or flow of a phase, its time exit or an exit value.

- **Save** and **Save as new recipe…** store the value that the profile uses now.
- **Recipe choice.** If you choose the recipe, the profile runs with the values of the recipe instead of the values of the definition. The profile preview shows them. Several recipes can use the same profile with different values.
- **Modified.** If you change such a value in the profile editor and save the profile, the new value applies from then on. The chosen recipe shows **modified** until you save the recipe or choose it again.
- If you move phases, each value stays with its phase. The profile loses the value if you turn the value off, remove its phase or exit, or change the pump between power and flow. Recipes keep their stored value, but the station ignores it from then on.
- **Recipe tile.** If you choose a recipe of the active own profile, each such value has a row with − and + below the profile preview. The exit that ends the shot is the *Target* row. A change marks the row and the recipe as **modified** and applies from the next brew. *Save* stores the change. Without a chosen recipe, the rows only show the values.

## Pour-over

A **pour-over recipe** guides a hand pour (V60 or similar) on the scale:

- It finds the dose.
- It gives a 5-second countdown when you start the timer of the scale or the **Brew** switch.
- It shows the poured weight against the plan, the next target and the time to the next pour. A chart shows the target ramps and your pace.
- When you are finished, the station stores the brew like each other brew.

A pour-over recipe has a **bean**, a **grind setting**, a **dose** and a **brew profile**. For pour-over, the brew profile is a **pour-over profile**. The **ratio** and the **water temperature** of the profile are default values, and a recipe can set its own values. Pour-over recipes are in the same **Recipe** select as your espresso recipes.

**Pour-over never controls the machine.** The station never operates a machine switch or a pump, and there is no auto-stop. The espresso settings (target ratio, target shot time, pump profile, standard pump power) do not change.

### Pour-over profiles

A pour-over profile has a name, one to ten **pours**, a default **ratio** (1 : 10 to 1 : 20, steps of 0.5), a default **water temperature** (70 to 100 °C) and a **target time**. Each pour has a **start**, a **share of the final water** and, optionally, a **pace range** (slowest and fastest, in g/s). The first pour starts at 0:00. The pace range sets the slope of the target ramp that the chart draws. It does not rate how you pour.

- **The final water is the dose × the ratio.** The target of a pour is its share of the final water. For example, with a first share of 20 %, a dose of 15 g and a ratio of 1 : 15 (225 g of water), the first pour ends at 45 g. The **last pour is always 100 %**.
- **Built-in profiles.** The integration includes two profiles by Lance Hedrick. They are read-only. *Duplicate* in the profile editor makes a copy that you can edit.

  | Profile | Ratio | Water temperature | Target time | Pours (share of the final water) |
  |---|---|---|---|---|
  | **One and Done** | 1 : 15 | 93 °C | 2:00 – 2:30 | 0:00 to 20 % (5–10 g/s) · 0:30 to 40 % (5–10 g/s) · 1:00 to 100 % (9–10 g/s) |
  | **Two and Done** | 1 : 15 | 87 °C | 2:00 – 2:10 | 0:00 to 20 % (4–6 g/s) · 0:20 to 34.4 % · 0:40 to 45.6 % · 1:00 to 100 % |

  Source: Lance Hedrick's recipes "One and Done" and "Two and Done". The integration shows the temperature so that you can heat the water. It does not control the temperature.
- **Create your own** in the profile editor. *New* asks if it is a pump profile or a pour-over profile. You cannot change the kind after that.
- **Choose a profile** with the *Brew profile* select. It lists the pour-over profiles after the pump profiles. Its attribute `method` is `pourover` or `espresso`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-editor-dark.png">
  <img alt="Profile editor showing the own pour-over profile One and Done (copy): ratio 1:15, temperature 93 °C, target time 2:00 to 2:30, a preview of the water over time for a 15 g dose, and its three pours with start, share of the final water, the grams and the pace range" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-editor-light.png" width="100%">
</picture>

<sub>The copy that **Duplicate** makes of the built-in One and Done, shown with a 15 g dose (final water 225 g). Real profile values. The editor state is not a recording.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-tile-dark.png">
  <img alt="Recipe tile with the pour-over recipe Pacandé Caicedonia Pourover chosen: its bean, the profile One and Done with the water over time and the three pour targets, the Ratio and Temperature rows, grind setting 9, dose 15.0 g and the line with final water 225 g, target time 2:00 to 2:30" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-tile-light.png" width="480">
</picture>

<sub>Real recipe and profile of a station (bean, grind setting 9, built-in profile One and Done). The dose is that of the real brew of 2026-11-30 (15.0 g).</sub>

### Pour-over recipes

- The choice of a pour-over profile, or of a recipe for one, makes the next brew a pour-over. The *Recipe* select has the attribute `method` (`pourover` or `espresso`).
- A recipe stores the bean, the grind setting, the dose and the pour-over profile. It stores the **ratio** and the **temperature** only if you changed them for this recipe. Else the recipe uses the defaults of the profile.
- In the recipe tile, the rows **Ratio** and **Temperature** have − and + while a recipe of this profile is chosen. A change marks the recipe **modified**, and *Save* stores it. If you choose a different profile, the station discards the values that you changed manually.
- **Save, Save as new, Rename, Delete** and the [services](#services) work as for espresso recipes. There are no built-in recipes.

### How a pour-over brew goes

1. **Choose the profile or the recipe.**
2. **Turn on *Prepare brew*.** The card shows the pours and waits for the start. The start turns it on automatically if it is off, and the end of the brew turns it off.
3. **Weigh the dose** as for espresso (see [Brew recording](#brew-recording)) before you start. Without a weighed dose, the station uses the dose of the recipe or the *Dose* number. If there is none of them, the card shows a hint where to set the dose, and the brew does not start. To weigh a larger pour-over dose, increase the **Dose range maximum** in the options (the default is 40 g). The change also applies to espresso.
4. **Start the brew** with the timer of the scale or the **Brew** switch. Without a timer entity (basic mode), only the switch starts the brew. Both starts give a **5-second countdown**. Then the brew time starts at 0:00, **also if you did not pour yet**. Until the water comes, the card shows how far you are behind the plan.
   - If you start to pour during the countdown, the countdown ends there.
   - If you turn off the **Brew** switch, or stop or reset the timer, during the countdown, the station drops the start.
   - From the start, **each increase of the weight counts as water**. Thus weigh the dose before you start.
   - For each pour, the card shows the pour number, the target weight, the distance to the target and the time to the next pour. The next pour is due **by time**. The last pour has no next pour. Its target is the end weight. Let the water run through.
5. **End the brew.** Push **Done** on the card, turn off the **Brew** switch, or stop the timer of the scale. The station stores the brew and the card shows it in the history.
   - Some scales have an automatic timer function that stops the timer, for example during the pause after the bloom. Such a scale can end the brew too early. Turn off that function on the scale.
   - If the timer of the scale runs again within 5 minutes and you did not reset it, the same brew continues. A reset of the timer, a lifted cup, a newly weighed dose, or 5 minutes make the next start a new brew.

The card during a pour-over brew:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-countdown-dark.png">
  <img alt="Brew card in the countdown of a pour-over: 3 seconds left, time -0:03, the first pour with a target of 45 g, the target ramps of the three pours and the target time band" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-countdown-light.png" width="100%">
</picture>

<sub>Simulated: the countdown of a 15 g One and Done brew, 3 s before the start.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-live-dark.png">
  <img alt="Brew card during a pour-over: LIVE, 82 g poured of the 90 g target of pour 2, the next pour in 26 s, time 0:34, and the chart with the weight against the target ramps" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-live-light.png" width="100%">
</picture>

<sub>Simulated: the first 33 s of the real One and Done brew of 2026-11-30 (15 g, 224.5 g, 127.1 s) shown as a running brew.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-result-dark.png">
  <img alt="Brew card with the stored pour-over brew: 15.0 g dose, 224.5 g water, ratio 1:15.0, time 2:07, the weight against the target ramps of the three pours and the target time band" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-result-light.png" width="100%">
</picture>

<sub>A real brew recorded by the integration on 2026-11-30: One and Done, 15.0 g dose, 224.5 g water, 2:07 (127.1 s).</sub>

Press **Replay** on a stored pour-over brew. The card plays the brew in real time in the pour-over view, with the badge *Replay*.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-replay-dark.png">
  <img alt="Brew card replaying a stored pour-over brew: badge Replay, 106 g poured of the 225 g target of pour 3 at time 1:04, the next figure Last pour, and the chart with the weight against the target ramps" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/pourover-replay-light.png" width="100%">
</picture>

<sub>The replay of a real brew recorded by the integration on 2026-12-04: One and Done, 15.0 g dose, 229.0 g water, 3:14 (193.6 s). The image shows the replay at 1:04.</sub>

**End of the brew and stored data.**

- The card shows *Let it drain* when you are in the last pour, the water stopped and you are not more than 3 g below the final water.
- The result is the highest stable weight. If you remove the dripper before you stop, the result does not change.
- A brew also ends if the scale was out of range for 1 minute, or after 1 hour.
- The station does not store a run that is shorter than 5 seconds or that has less than 5 g of water. The card tells this one time.
- A stored pour-over brew counts in the brew count and in the coffee total. Its *yield* is the poured water, its *ratio* is water per gram of coffee and its *duration* is the total time. Fields: [Stored brews](docs/brews.md#stored-brews).
- Pour-over also works in [basic mode](docs/brews.md#basic-mode).

### Return to an earlier version

Version 1.0.x does not know pour-over profiles. A recipe that uses one appears as an espresso recipe with a missing pump profile. A choice of this recipe applies only the bean, the grind setting and the dose. The ratio and the temperature that you changed in the recipe are lost.

1. Make a backup.
2. If you do not want these recipes in the list of the older version, delete them before you return.

Details, and the effect on your beans: [Upgrading](docs/upgrading.md#going-back-from-110).

## Pump profiles and pump throttle

These features need hardware that most machines do not have. All built-in values are start values. Try each function in `observe` first.

**Necessary hardware:**

- The **machine switch** of the auto-stop must be a **relay** that starts and stops the pump (switch type *Relay*). The Brew switch of the station turns it on. With a socket, the pump entities do not exist.
- A **number entity that sets the pump power**. Choose it as *Pump power* in the options. For example, an ESPHome phase-angle or pulse-skip dimmer in the pump circuit. Powers are in % of its maximum.

CAUTION: Use only a pump that returns to full power **by itself** when Home Assistant or the connection is not available. In `throttle` mode, the integration sets the pump to its maximum at each shot start and end. It also remembers a pump that it left at low power. But it cannot guarantee full power.

**Mode** (select *Pump throttle*, applies to each profile): `off` (nothing runs), `observe` (default: a dry run that stores the values with the brew and never writes to the pump) and `throttle` (the integration sets the pump power).

**Brew profile** (select): the profile for the next shot. The powers of the built-in profiles are profile % (0 % = the pump minimum, see below).

| Profile | Shape (start values) |
|---|---|
| `standard` — Standard | The *Standard pump power* for the whole shot (default 100 %: as without profiles) |
| `soft_preinfusion` — Soft preinfusion | 40 % until 2 g in the cup or 15 s, then a 4 s ramp to 100 % |
| `blooming` — Blooming | 100 % until the first drops or 12 s, pump off for 30 s, 5 s ramp into a flow target of 2.2 g/s |
| `allonge` — Allongé | 100 % until the first drops or 12 s, then the *Allongé flow target* (default 4.5 g/s, coarse grind, approximately 1:5) |
| `lever` — Lever approximation | 100 % until 4 g (maximum 20 s), hold 8 s, then a 20 s decline to 60 % |
| `target_time` — Target time | 100 %, plus the **pump throttle** below |

Built-in profiles stop at the target ratio. Create your own profiles in the [profile editor](#profile-editor). You can also import them with the [profile services](#services) in a subset of the [GaggiMate profile format](https://docs.gaggimate.eu/docs/profiles/). An exit *weight ≥* or *ratio ≥* in the **last** phase of a profile is the target of the auto-stop instead of the target ratio. You stop an own profile without such an exit manually (see [Auto-stop](#auto-stop)).

**Prepare brew gate.** A profile runs only if the **Prepare brew** switch is **on when the pump relay turns on**. If not, the shot runs at full power. Thus flushes, rinses and cleaning programs run at full power. Turn on the switch before the shot, manually or from an automation (for example the automation that tares the cup). The card shows a skipped profile, and the brew stores it (`not_prepared`). *Target time* does not use the switch.

**Pump throttle (profile *Target time*).** The throttle predicts when the auto-stop will cut.

- If a shot would end **5 s or more before the target shot time**, the throttle makes the shot slower. The target shot time comes from the entity *Target shot time* (10–90 s, default 30) or from the bean.
- The power never goes below the *Pump minimum*. The throttle acts only after you measured the pump minimum. If the pump minimum is 0 (not measured), mode `throttle` only observes, and a repair issue tells you this.
- If *Pump throttle learning* is on, the throttle learns how your pump responds.
- If a shot was too fast, the card shows **grind finer**.

**Settings to measure.** Measure these values one time and enter them in the entities of the station (0 = not measured). The steps are in [Pump control](docs/pump-control.md#pump-minimum-and-scaled-powers).

- **Pump minimum:** the lowest power at which your pump still supplies water. The integration scales the profile powers (0–100 %) to the range from the pump minimum to full power. With a pump minimum of 40 %, 0 % gives 40 % and 50 % gives 70 %. A **pause** (pump off) is a separate kind, not 0 %. At 0, profiles apply their values 1:1, and *Target time* only observes.
- **[Flow at 100 %](docs/pump-control.md#how-to-measure-the-flow-at-100-):** the flow of your pump at full power. The profile previews then draw flow phases at the correct height.
- **[Flow at pump minimum](docs/pump-control.md#how-to-measure-the-flow-at-pump-minimum)** (optional): the flow at the *Pump minimum*. It needs *Flow at 100 %*.

**Flow phases.** A flow phase holds a target flow on the scale flow. It starts at a power that a pump model predicts, and a slow controller corrects the power.

For profiles with a pause, turn off the **Auto timer stop** of the scale. If not, the scale can end the brew during the pause. A repair issue tells you when this function is on, or when the pump entity cannot go to 0.

Safety rules, the profile format, all entities and stored fields: [Pump control](docs/pump-control.md).

## Pressure sensor

**Status: not tuned.** The pressure features are tested with simulations and in software only. An optional pressure sensor on the brew line adds pressure to the brew card and to the pump profiles. Without the sensor, nothing changes.

**Set up:** Go to **Settings → Devices & services → Coffee Assistant → Configure → Pressure sensor**.

- **Pressure sensor:** A sensor with the device class `pressure`. The integration converts its unit to bar. If it cannot convert the unit, it switches the pressure features off and shows a repair issue. Leave the option empty to switch the features off.
- **Maximum machine pressure:** The setting of the overpressure valve, in bar (1–16, default 9). It is the top of the pressure axis on the card. It does not limit the pump.
- **Report rate:** The sensor must report a value at least every 2 s, and every 0.1 s to 0.2 s for a good control. For an ESPHome sensor, set `update_interval` to 100–200 ms and use no `delta` or `throttle` filter. See [Report rate of the sensor](docs/pressure.md#report-rate-of-the-sensor).

**What you get:**

- **Brew card:** A raspberry pressure line with its own scale at the right edge, the tile **Pressure**, the peak pressure in the detail line and the pressure at your pointer.
- **Pressure phase:** A pump kind next to Power, Flow and Pause. The integration steers the pump power to a pressure target in bar. An optional **Max. flow** limits the scale flow from the first drop.
- **Pressure cap:** A power or flow phase can have a maximum pressure (**Max. pressure**). The integration reduces the power when the pressure reaches it. The value `0` means no cap.
- **Pressure exit:** A phase can end when the pressure is at or above (or at or below) a value for 0.3 s. It ends only the phase, not the brew.
- **Built-in profiles:** *Classic 9 bar* and *Lever 9→6 bar*. They are in the list only with a working sensor.

If the sensor fails during a brew, the line ends, a pressure phase keeps its last power, and caps and pressure exits stop. Without a sensor, a profile with a pressure phase or a pressure exit cannot start, and the select lists it as unavailable.

**Device mode (optional):** If your pump runs the ESPHome component `psm_pump` from [`esphome/`](esphome/README.md) with a pressure sensor, the pressure loop runs on the ESP32. The integration finds the device by itself. You can turn it off in the same option step. See [Device mode](docs/pressure.md#device-mode-pressure-control-on-the-esp32).

Details: [Pressure sensor](docs/pressure.md).

## Services

All services except `clear_value` return response data. With one station, you can omit the station. With more stations, give `entry_id`/`device_id` for the brew services and `config_entry_id` for the other services.

| Service | Purpose |
|---|---|
| `coffee_assistant.delete_brew` | Delete a saved brew and remove it from the learning data (`brew_id`). Brew count and coffee total do not change. |
| `coffee_assistant.learn_stop_from_brew` | Teach the auto-stop from a past brew (`brew_id`, `cut_offset`, optional `target`, `switch_latency`). |
| `coffee_assistant.add_bean` | Add a bean profile (`name`, optional `note`, `shot_time`, `activate`). |
| `coffee_assistant.delete_bean` | Delete a bean profile (exactly one of `name`, `bean_id`, `active: true`). |
| `coffee_assistant.import_profile` | Import a pump profile (`profile` as JSON, optional `overwrite`, `activate`). |
| `coffee_assistant.delete_profile` | Delete an imported pump profile (`label`). |
| `coffee_assistant.export_profile` | Return the JSON of a pump profile (`label`, default the active one). |
| `coffee_assistant.save_recipe` | Save the current settings in the chosen recipe, or as a new recipe (`name`). |
| `coffee_assistant.rename_recipe` | Rename a recipe (`recipe`, `name`). |
| `coffee_assistant.delete_recipe` | Delete a recipe (`recipe`). |
| `coffee_assistant.clear_value` | Clear the value of the number *Grind setting* or *Dose* (target: entities, a device, an area or a label). |

Fields, rules and responses: [Services](docs/services.md).

## Events

| Event | Fires |
|---|---|
| `coffee_assistant_brew_completed` (bus event) | When the station saves a brew. It fires again with `updated: true` when a continued brew replaced it. Data: `brew_id`, `start`, `dose`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `method`, `target`, `target_source`, `metrics` and more — [all fields](docs/brews.md#event-coffee_assistant_brew_completed) |
| **Auto-stop** (event entity) | `cut`, `switch_failed`, `cut_failed`, then `learned`, `outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown` or `delayed_data` — [details](docs/auto-stop.md#event-entity-auto-stop) |
| **Pump throttle** (event entity) | `triggered`, `corrected`, `ended` — [details](docs/pump-control.md#entities) |

Event entities restore their last event after a restart. A state trigger on them must have `not_from: ["unavailable", "unknown"]` (see the [example](#notify-on-a-failed-cut)).

Your own frontends can use the [websocket API](docs/brews.md#websocket-api).

## Upgrading

Read [Upgrading](docs/upgrading.md) before you update. It lists the changes that need an action, and how to go back to an earlier version. It also has the mapping of names for users of DiFluid Microbalance 0.7.0 / 1.0.0b.

## Limitations

- **Basic mode** is less precise.
  - The weight arrives only as often as the weight entity updates.
  - The station calculates the flow from the weight, except when the flow sensor reports mass per second.
  - The station cannot stop the timer of the scale. The card shows "Basic mode".
  - The timer entity can continue to run after the auto-stop. Then the station records a further shot only after the timer entity turned off and on again. The Brew switch also starts a new record. The auto-stop does not stop a shot that the station does not record.
  - A weight sensor that writes a new state only when the value changes sends too few readings for automatic dose detection. Set the number *Dose* yourself.
  - A restart during a brew splits a brew that the timer entity started (not the Brew switch). The station saves the part before and the part after as two brews, and the auto-stop does not stop the second part. Use the Brew switch for the brews that you want to protect.
- **Two stations with the same pump power entity** both write to that pump. Use one pump entity for each station. The same applies to two stations that use the same machine switch.
- If you reload the integration (or restart) during a brew, the brew gets the bean that is active when it ends.
- With a scale integration: a reload, restart or connection drop between an auto-stop cut and the timer stop leaves the timer running until you stop it manually. The saved brew time is then the full timer time.
- **Pour-over:** There is no auto-stop and no control of the water temperature.
- With bean profiles, there is no "no bean" choice. To brew without a bean, delete all profiles.
- The pump throttle acts only after the first drop + 3 s. Very fast shots stay too fast (marked `unreachable`).
- Pump profiles control the pump power and, with a pressure sensor, the pressure. They do not control temperature or valve.
- A scale value without a usable weight (for example a unit that the station cannot convert to grams) gives no auto-stop, no throttle and no pump profile. A running throttle or profile ends with `no_weight`, and the pump returns to full power.
- In the recipe tile, the pump profile dropdown has no mark when it differs from the chosen recipe. The **modified** badge shows the difference. The pump minimum and the Allongé flow target have no control in the tile. Change them on their entities.
- The bean select tile feature contains the *Select options* feature of Home Assistant. If a Home Assistant version no longer has this feature, the bean select stays hidden and the browser console shows a warning.

## Troubleshooting

- **The setup does not show the scale when I add a station.** The option *Scale integration* appears only while a scale integration with the scale interface is loaded (DiFluid Microbalance 1.0.0 or newer). Else use *Entities*.
- **The card still shows the old version after an update.** Reload the dashboard (in the companion app: refresh). For dashboards in YAML mode, update `?v=` in the resource URL.
- **No dose or ratio.** The dose must be a stable weight between 12 and 40 g within 30 minutes before the brew. An installation that set another range keeps it. If your doses are different, change the range in Configure.
- **The station records no brew (basic mode).** A brew starts with the timer entity or the Brew switch. Make sure that the weight sensor has the device class `weight` and a value.
- **The auto-stop does nothing.** Make sure of these points:
  - A machine switch is configured.
  - The brew has a target. The target comes from a dose for the target ratio, or from a *weight ≥* exit in the last phase of the profile. The dose is weighed, or it is the set *Dose* with *Prepare brew* on. If not, the card shows "no target".
  - The cup was tared. A weight more than 5 g above the target never causes a cut.

  Look at the **Auto-stop** event entity (`no_target`, `cut_skipped`) and at **Settings → Repairs**.
- **A pump profile never runs.** *Prepare brew* must be on when the pump relay turns on. If not, the attribute `last_outcome` of the *Brew profile* select is `not_prepared`.
- **Repair issues** disappear automatically when the cause is gone. They cover a missing or unavailable machine switch, a machine switch that does not report `off` in time, a failed switch-off, a profile with a pause and the automatic timer stop of the scale, a pump entity whose `min` is above 0, and *Target time* in mode `throttle` without a measured pump minimum.
- **Diagnostics:** **Settings → Devices & services → Coffee Assistant → ⋮ → Download diagnostics** gives the options, the learned auto-stop values, the bean profiles, the last brews and the pump settings.

Issues: [github.com/radecke/ha-coffee-assistant/issues](https://github.com/radecke/ha-coffee-assistant/issues)

## Development and tests

Run `pytest` from the repository root. The full suite needs the Home Assistant test helpers: `pytest-homeassistant-custom-component` up to Home Assistant 2026.10, and `pytest-homeassistant` (same version as Home Assistant) from 2026.11. The CI runs the suite against the minimum version from `hacs.json` and the current release (see `.github/workflows/tests.yml`). Card tests run with `pytest` if node is installed, for example `node tests/card_retry_test.mjs`. Some tests run without Home Assistant, for example `python3 tests/test_brew.py` and `python3 tests/test_stop_model.py`.

Scale integrations: [docs/scale_provider.md](docs/scale_provider.md) describes the interface. `tests/test_provider_api.py` tests it.

## License

MIT
