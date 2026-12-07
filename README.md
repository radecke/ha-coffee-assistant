<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/dark_logo@2x.png">
    <img alt="Coffee Assistant" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/logo@2x.png" width="412">
  </picture>
</p>

# Coffee Assistant for Home Assistant

Coffee Assistant is a custom integration for Home Assistant. It makes a coffee scale into a brew assistant. It records each brew, stops the machine at the target weight, controls the pump power and keeps your beans, recipes and grind settings.

It operates with **any scale that has a weight sensor in Home Assistant** (basic mode). It is precise with **scale integrations that provide the Coffee Assistant scale interface**, for example [DiFluid Microbalance](https://github.com/radecke/ha-difluid-microbalance) 1.0.

- **Brew detection and history:** The station saves each brew automatically. It saves the dose, yield, ratio, brew time, the full flow profile and the shot metrics (first drop, peak flow, mean flow and its variation). Sensors show the latest brew, the totals and the dose of the next brew. An event lets you start your own automations.
- **Brew switch:** Each station has a switch that starts and ends a brew from Home Assistant. It operates with or without a timer on the scale.
- **Auto-stop:** The auto-stop turns off the espresso machine through the *machine switch*. The machine switch is a switch that powers the machine or its pump. It is a *relay* in the brew circuit or a smart *socket*, and you choose which when you set it up. The auto-stop turns it off early. Then the cup stops at a target ratio (× the dose) at the *weight ≥* exit of the last phase of the pump profile, or when the last phase ends. It learns its timing from each shot and measures the delay of the machine switch. If a switch-off does not operate correctly, it tries again. It reports each attempt on an event entity and in repair issues.
- **Pump profiles and pump throttle:** These features are for machines whose pump power Home Assistant can set. This is a number entity, for example a dimmer in the pump circuit. Pump profiles shape the shot: gentle preinfusion, blooming, allongé, a lever-like decline, or your own profiles in a subset of the GaggiMate format. A flow phase holds a target flow. It starts at a power that a pump model predicts, and it gets more exact with two measured flows of your pump. A weight or ratio exit ends a phase at the second fresh scale frame. Time is an exit too. The last phase ends the shot. The pump throttle makes a shot slower if the shot would end too early (profile *Target time*).
- **Beans, recipes and grind setting:** A bean is a name, a note and optionally a target shot time. A recipe saves these values under a name: a bean, a brew profile (pump or pour-over), a ratio, a grind setting, a dose and the settings of the profile. One choice sets all of them again.
- **Pour-over:** The station guides a hand pour on the scale. You choose a pour-over profile or a recipe that uses one. The pour-over profiles are the built-in *One and Done* and *Two and Done*, or your own. The card gives a 5-second countdown. Then it shows the poured weight against the target of each pour and the time to the next pour. The chart moves smoothly with the clock. The station stores the brew like each other brew, and the card replays it in the same view. Pour-over does not control the machine.
- **Profile editor:** A dashboard card lets you create and change your own profiles. Each profile has a live preview.
  - Pump profiles: phases, pump power or flow, transitions and exit conditions.
  - Pour-over profiles: pours with their start and share of the final water, ratio, temperature and target time.
- **Brew card:** The integration includes a dashboard card. The card draws the flow curve live. It shows the target, bean, profile, pump power and metrics of each brew (espresso and pour-over). You can browse the last 200 brews (also with a swipe), replay them and delete them. The card can expand to full screen while a brew is prepared or runs. A hold on a − or + button repeats its step.
- **Pressure sensor (optional, pre-release):** With a pressure sensor on the brew line, the card shows the pressure of each brew. Pump profiles can steer by pressure, limit the pressure of a phase and end a phase at a pressure value. See [Pressure sensor](docs/pressure.md).
- **Provider or basic mode:** With a scale integration, the station gets every frame, the timer of the scale and its commands (precise). Without a scale integration, the station reads the scale from entities (basic mode, less precise).
- **Import from DiFluid:** The station takes brews, learning data, beans, recipes and options from DiFluid Microbalance 0.7.0 / 1.0.0b. You must update DiFluid Microbalance to the new version first. The setup offers the import only after that update (see the [upgrade guide](docs/upgrading.md)).
- **Diagnostics** download and repair issues.

> Not affiliated with or endorsed by DiFluid or any other scale or machine maker.

## Quick start

1. Install Coffee Assistant with HACS and restart Home Assistant. See [Installation](#installation).
2. Go to **Settings → Devices & services → Add integration → Coffee Assistant**. Type a name for the station. See [Setup](#setup).
3. Choose the scale: a scale integration, or the weight sensor of your scale (basic mode). See [Requirements](#requirements).
4. Optional, for the auto-stop: in **Machine control**, choose the **machine switch** of your espresso machine, and its **switch type**: *relay* (it starts and stops the brew) or *socket* (it can only stop). The type is required with a switch. You can set both later in the options. See [Auto-stop](#auto-stop).
5. Only with a relay and a pump power entity: enter the pump values that you measured (pump minimum, flow at 100 %, flow at pump minimum). Leave a field empty to measure it later. See [Pump profiles and pump throttle](#pump-profiles-and-pump-throttle).
6. Read the last page, **Station ready**, and finish the setup.
7. Add the card: edit a dashboard, choose **Add card**, then pick **Coffee Assistant brew profile**. The card name in the list is exactly this text. See [Brew card](#brew-card).
8. Weigh the dose: tare the portafilter or dosing cup and add the beans. See [Brew recording](#brew-recording).
9. Start a brew. How depends on the machine switch. See [Brew switch](#brew-switch).
   - No machine switch: start the timer of the scale. Without a timer, turn on the **Brew** switch of the station.
   - Relay: turn on the **Brew** switch of the station (or use the button on the card). It turns on the relay and so starts the brew. A start with the timer of the scale only records the brew and does not switch the relay.
   - Socket: start the machine itself. The station records the brew with the timer of the scale. Without a timer, turn on the **Brew** switch. It only starts the recording and does not switch the socket.
10. Let the auto-stop learn. It needs the machine switch and gets more exact in the first brews. See [Auto-stop](#auto-stop).

**Do you use DiFluid Microbalance 0.7.0 or 1.0.0b?** See [Upgrading from DiFluid](docs/upgrading.md) (names that changed, how to import, how to return to the old version).

**Reference documentation:** [Brew detection, brew switch and websocket API](docs/brews.md) · [Brew card](docs/card.md) · [Auto-stop](docs/auto-stop.md) · [Pump control](docs/pump-control.md) · [Pressure sensor](docs/pressure.md) · [Services](docs/services.md) · [Upgrading from DiFluid](docs/upgrading.md) · [Scale interface for scale integrations](docs/scale_provider.md) (for developers of scale integrations)

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Setup](#setup)
- [Quick start](#quick-start)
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
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development and tests](#development-and-tests)

## Requirements

- **Home Assistant 2026.5.4 or newer.**
- **A scale** in one of two ways:
  - A scale integration that provides the Coffee Assistant [scale interface](docs/scale_provider.md) (today: DiFluid Microbalance 1.0.0 or newer). This way is precise.
  - **Basic mode:** A weight sensor from any integration. The sensor must have the device class `weight` and a mass unit, for example grams or ounces. Optional: a flow sensor, a tare button and a timer. The timer is a binary sensor that is on while the timer of the scale runs. Without a timer entity, a brew starts with the [Brew switch](#brew-switch) of the station.
- For the auto-stop: the **machine switch** and its **type**. This is a switch that supplies power to the machine or its pump. When the switch is off, the pump must stop. The type is *relay* (a relay in the brew circuit: it starts and stops the brew) or *socket* (a smart socket: it can only stop).
- For pump profiles and the pump throttle, also: the machine switch must be a *relay*. A socket does not work for them. To set the pump power (mode `throttle`), a number entity for the pump power is necessary. The mode `observe` operates without one.

## Installation

### HACS (recommended)

1. In HACS, search for **Coffee Assistant**.
2. Download **Coffee Assistant**.
3. Restart Home Assistant.

### HACS custom repository (fallback)

Use this procedure if the HACS search does not show the integration yet.

1. In HACS, open the menu → **Custom repositories**.
2. Add `https://github.com/radecke/ha-coffee-assistant` with type **Integration**.
3. Download **Coffee Assistant**.
4. Restart Home Assistant.

### Manual

1. Copy `custom_components/coffee_assistant` into your `config/custom_components/` folder.
2. Restart Home Assistant.

## Setup

Each **coffee station** is one entry. It has its own device, entities, brews, learning data, beans and recipes.

To make a new station:

1. Go to **Settings → Devices & services → Add integration → Coffee Assistant**.
2. Type a name for the station. The name becomes the prefix of its entity IDs. For example, *Kitchen* gives `sensor.kitchen_last_dose`.
3. Choose the scale:
   - **Scale integration:** Select the scale. The setup shows this choice only while a scale integration with the scale interface is loaded.
   - **Entities (basic mode):** Choose the weight sensor. Optionally, choose the flow sensor, the tare button and the timer.
4. Optional: In **Machine control**, choose the **machine switch** for the [auto-stop](#auto-stop). Then choose its **switch type**. There is no preset type, and the form does not continue without one. *Relay*: a relay in the brew circuit, which starts and stops the brew. *Socket*: a smart socket, which can only stop. You can also set both later in the options.
5. Optional: In **Machine control**, choose the **pump power** entity for [pump control](#pump-profiles-and-pump-throttle). This needs a *relay*. Without a machine switch, or with a *socket*, the form shows an error at this field. You can also set it later in the options.
6. Only with a relay and a pump power entity: the step **Pump values** asks for the *Pump minimum*, the *Flow at 100 %* and the *Flow at pump minimum*. All fields are optional. Leave a field empty to measure it later. The step links the instructions ([how to measure](docs/pump-control.md#how-to-measure-the-flow-at-100-)). The values you enter are the start values of the entities with the same names. After the setup, only the entities hold the values: change them there.
7. Read the last page, **Station ready**. It lists the next steps: add the card and start a brew. The text depends on your choices:
   - No machine switch: it tells you to set one in **Configure** for the auto-stop.
   - Socket: you start the brew at the machine. The auto-stop turns off the socket at the target. The socket stays off: turn it on again before the next brew. The **Brew** switch does not do that.
   - Relay: the **Brew** switch (or the button on the card) turns on the relay and so starts the brew. A start with the timer of the scale only records the brew and does not switch the relay. The auto-stop learns.
   - Relay with a pump power entity and an empty pump value: it has the same text as the relay, and it also tells you to measure the missing values, with the instructions.

   A new station shows this page. An import from DiFluid does not.
8. Add the [brew card](#brew-card) to a dashboard.

To import from DiFluid: if you used the brew features of DiFluid Microbalance 0.7.0 or 1.0.0b, choose **Import data from DiFluid** instead of a new station. The station takes the brews, the learned stop model, the beans, the recipes and the options. It uses that DiFluid scale. See [Upgrading from DiFluid](docs/upgrading.md).

To change the options later, go to **Settings → Devices & services → Coffee Assistant → Configure**:

- **Scale source:** Change between scale integration and entities, or choose other entities.
- **Brew detection and machine switch:** The brew detection thresholds, the **machine switch** with its **switch type**, and the **pump power** entity. A change of the type reloads the station. The pump entities exist only with a relay. The default thresholds are correct for espresso. The form explains each threshold.
- **Grind setting range:** The minimum, maximum and step of the number *Grind setting*. The default is 0–100 in steps of 1. Another example is 0–40 in steps of 0.5. See [Recipes](#recipes).
- **Pressure sensor:** The optional pressure sensor and the *Maximum machine pressure* (bar). See [Pressure sensor](#pressure-sensor).
- **Add / Edit / Delete bean profile:** See [Bean profiles](#bean-profiles).

Several stations can operate at the same time, for example one station for each machine. You can use basic mode stations and scale-integration stations together.

## Entities

The entity IDs in the examples are for a station with the name "Kitchen". The entities of the scale (for example weight and battery) belong to the scale integration, not to the station.

| Group | Entities |
|---|---|
| Brews | **Next dose** (sensor: the dose of the next brew, with the attribute `dose_source`), **Last dose**, **Last yield**, **Brew ratio**, **Brew duration**, **Brew count**, **Coffee ground total**, **Dose correction** (number: sets the dose of the latest brew), **Brew** (switch: on while a brew runs. Turn it on to start a brew. Turn it off to end the brew.), **Prepare brew** (switch) — [details](docs/brews.md#brew-entities) |
| Auto-stop | **Target ratio**, **Learned stop latency**, **Stop drip**, **Last switch latency**, **Stop learning samples**, **Stop deviation**, **Auto-stop** (event), **Reset stop learning** — [details](docs/auto-stop.md#entities) |
| Beans and recipes | **Bean**, **Recipe** (selects. The *Brew profile* select also lists the [pour-over profiles](#pour-over-profiles)), **Grind setting** (number), **Dose** (number: the station uses it when it did not weigh a dose) — [recipes](#recipes) |
| Pump control | **Brew profile** (select; each station has it), and only with a [machine switch of the type relay](#auto-stop): **Pump throttle** (mode select), **Target shot time**, **Pump minimum**, **Standard pump power**, **Allongé flow target**, **Flow at 100 %**, **Flow at pump minimum**, **Pump throttle learning**, **Predicted shot time**, **Last pump power**, **Pump power exponent**, **Pump throttle learning samples**, **Reset pump throttle learning**, **Pump throttle** (event) — [details](docs/pump-control.md#entities) |

The brew entities keep their values while the scale is off.

## Brew recording

The station records each brew automatically. It uses the **timer of the scale** (or a timer entity in basic mode). A brew starts when the timer starts. It ends when the timer stops, plus a short capture tail (`tail_seconds`, default 3 s). You can also start and end a brew with the **Brew** switch of the station, see [Brew switch](#brew-switch).

- The station does not save a run that is shorter than 5 s or that has less than 5 g yield.
- **Dose** = the last stable weight between 12 and 40 g in the 30 minutes before the brew. Stable means within ±0.3 g for a minimum of 3 s. To weigh the dose, tare the dosing cup or portafilter, add the beans, then brew.
  - The station uses each weighed dose for one saved brew only.
  - The default range goes up to 40 g. Thus a cup with the yield can become the dose of the next brew if you put it back on the scale after the brew. To prevent this, weigh the coffee again before the next brew, or make the range smaller.
  - If the station did not weigh a dose, the brew uses the dose in the number *Dose* (see [Recipes](#recipes)), if it has a value.
- **Yield** = the last recorded weight. If you lift the cup after the stop, the station ignores that weight. **Ratio** = yield / dose.
- Without the auto-stop, stop the timer when the last drips are in the cup. The paused scale sends no weight.
- These events do not split a brew: a Bluetooth drop, a Home Assistant restart during the brew, and pause/resume within 5 minutes (for example in pour-over). Exception: in basic mode, a brew that the timer entity started, see [Limitations](#limitations).
- Home Assistant stores the last 200 brews with their flow profiles. Each brew gets shot metrics: `first_drop`, `peak_flow`, `mean_flow`, `flow_cv`.

All rules and stored fields: [Brew detection and brew data](docs/brews.md).

## Brew switch

Each station has a switch **Brew** (`switch.kitchen_brew`). The switch is on while a brew runs, independent of how the brew started.

- Turn the switch on to start a brew from Home Assistant. If the machine switch is a *relay*, the station also turns it on. If it is a *socket*, the switch only starts the recording and never switches the socket: start the machine itself.
- Turn the switch off to end the brew. This has the same effect as a stop. With a relay, the station also turns the machine switch off. With a socket, it does not.
- At the target, the auto-stop turns the switch off.
- With a scale that has no timer, use this switch to record brews.

The scale must be connected and must send a weight. If not, the switch does not turn on and shows an error. The machine also stays off. With a relay: if the machine switch does not turn on, the station turns it off again. If a brew that the switch started ends without a cut from the auto-stop, the station also turns off the relay. With a socket, the station switches it only at a cut. The brew card has the same control as a button. The station also has a button **Tare**. It tares the scale if the scale has this function. Details: [Brew switch](docs/brews.md#brew-switch).

## Brew card

The integration includes a Lovelace card. It adds the card as a dashboard resource automatically (storage mode). The card shows the **flow rate** of a brew over time, with the weight as a second curve. You can browse the stored brews with the arrow buttons. On touch devices, you can also swipe: to the right for older brews, to the left for newer brews.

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

- **Live:** When a brew starts, the card shows that brew. It shows time, flow and weight in large figures, with the auto-stop target below the weight.
- **Ready:** While **Prepare brew** is on and no brew runs, the card shows empty axes, the weighed dose and the target for the next brew.
- **Full screen** (`expand_when_active: true`): The card covers the dashboard view in the states ready and brew. When the station saves the brew, the card returns to its usual size.
- **Stored brews:** A smoothed flow line, the bean, the metrics, the target and the recipe of the brew as a chip next to the title. **Replay** shows the brew again in real time. **Delete** removes the brew after a confirmation in the card.
- **Pump control:** A band below the chart shows the commanded pump power (with a *Pump power* entity). The band is dashed if the station only observed the pump. If the station controlled the pump, the card shows the pump power at the position of your pointer.
- **Profile preview**, **bean select** and **recipe select:** Tile features for the *Brew profile* select, see [below](#profile-preview).
- **Profile editor:** A second card, see [Profile editor](#profile-editor).

For a dashboard in YAML mode, add the resource manually. Add the version of the integration as `?v=`. Change this value at each update. Then the browsers load the new card.

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.1.0
      type: module
```

All options and views: [Brew card](docs/card.md). The card also guides a [pour-over](#pour-over).

### Profile preview

A tile feature for the *Brew profile* select. Below the dropdown of the select, it draws the selected profile:

- The pump power of each phase.
- Above the graph: the condition that ends each phase (weight, time, flow).
- Below the graph: the phase names.

For *Target time*, it shows the target shot time instead. For *Standard*, it shows the Standard pump power instead. Each value has − and + buttons.

Below each profile, a **Brew Ratio** row sets the target ratio. There are two exceptions:

- A profile whose last phase ends the shot (see [Auto-stop](#auto-stop)): A row shows the target of the profile, for example *Target 1 : 2.7 (from profile)*. The row is read-only. If you choose a recipe of the profile and the exit is adjustable in that recipe, the row has − and + (see [Recipes with your own profiles](#recipes-with-your-own-profiles)).
- Your own profile without such an exit: You stop it manually. A read-only row shows *Manual*.

If a value of your own profile has the mark *adjustable in recipe*, it gets its own − / + row below the preview.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-dark.png">
  <img alt="Recipe tile for the Brew profile select with the profile preview: Blooming - fill at full power until 1.5 g or 12 s, bloom with the pump off for 30 s, then a flow phase at 2.2 g/s until the target weight, Brew Ratio 1 : 2.7" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-light.png" width="480">
</picture>

<sub>The built-in profile Blooming with a target ratio of 1 : 2.7 (43.2 g for a 16 g dose).</sub>

The second tile feature, **bean select**, puts the *Bean* select of the station into the same tile. It shows a dropdown with a coffee icon, above the dropdown of the profile. It looks and operates like the *Select options* feature of Home Assistant. When you choose a bean, only the bean changes (see [Bean profiles](#bean-profiles)). The feature finds the bean of the same station automatically. To use another select, set `entity:` (YAML only, the feature has no editor). Without bean profiles, the feature is hidden. It appears with the first bean. The dropdown shows a coffee bean icon. In place of the *Select options* feature, the tile uses **profile select** (`custom:coffee-assistant-profile-select`). It is the same dropdown of the profile with a profile icon in front. It works like the native feature.

The third tile feature, **recipe select**, adds the *Recipe* of the scale as the first row. The row has a ⋮ menu to save, rename and delete recipes, see [Recipes](#recipes).

The fourth tile feature, **grind select** (`custom:coffee-assistant-grind-select`), adds the *Grind setting* of the station as the last row below the preview, with − and +. Below it, the same feature adds a row *Dose*.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-dark.png">
  <img alt="Recipe tile for the Brew profile select with all five features: the recipe Tres Potros Turbo with its menu button, the bean 19grams Tres Potros, the pump profile Turbo, its preview (full power until the target 1 : 3 or 30 s), the read-only row Target 1 : 3 (from profile), grind setting 17 and dose 16.0 g and the line Yield 48 g" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-light.png" width="480">
</picture>

<sub>Real settings of a station: the recipe Tres Potros Turbo with its bean, its own profile Turbo (one phase at full power, stops at 1 : 3), grind setting 17 and dose 16.0 g.</sub>

Add them to a tile card of the select:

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

In a sections view, the card must have `rows: auto`. If not, the preview covers part of the next card.

A recipe is a bean, a pump profile with its settings, a brew ratio, a grind setting and a dose (see [Recipes](#recipes)). The tile chooses and shows these values. You set the course of a profile in the [profile editor](#profile-editor). The three `none` actions prevent the more-info dialog of the tile. The *Select options* feature keeps the pump profile dropdown in the tile.

### Profile editor

A card to create and change pump profiles and [pour-over profiles](#pour-over-profiles) without JSON. Choose a profile at the top. The card shows the pump profiles and the pour-over profiles in groups and marks the kind of each profile. **New** asks which kind you want.

A pour-over profile has its own form: name, ratio, temperature, target time, and the pours. Each pour has a start, a share of the final water in percent and an optional pace range. The form has a preview of the water over time. [Brew card → Profile editor](docs/card.md#profile-editor-card) describes this form. The rest of this section is about pump profiles.

- Select a pump profile at the top. Below the preview of its pump course, each phase is a card.
- Open a phase card to set its values:
  - the pump: *Power* in %, *Flow* in g/s or *Pause*
  - the transition
  - the exit conditions: weight, flow, ratio or time (a phase needs at least one exit). Each phase has weight, ratio and time once, and flow twice (one ≥ and one ≤).
- To change the order of the phases, drag a phase by its handle. You can also use the arrow keys or the up and down buttons.
- To open a phase, tap it in the preview. Tap it again to close it.
- The card shows each problem at its field. While a problem remains, the card does not save.
- Built-in profiles are read-only. **Duplicate** makes a copy that you can edit (not for *Target time*). The last phase of the copy gets *Ratio ≥ <the ratio the built-in would stop at if chosen now>*. For the active profile, this is the ratio in use. For another profile, it is the ratio of the chosen recipe if that recipe uses the profile, else the ratio in use. Thus the copy stops at that ratio automatically.
- **New** starts an empty own profile. You can save it when it has a phase.
- **Delete** asks first. You cannot delete a profile that a recipe uses.
- If you choose another profile while changes are not saved, the card asks if it must discard them.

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

The pump must stop immediately when this switch turns off.

**Relay or socket.** A *relay* is a relay in the brew circuit. It starts and stops the brew: the Brew switch turns it on, and pump profiles and the pump throttle work with it. A *socket* is a smart socket that can only stop. The Brew switch never switches it, neither on nor off. Pump profiles do not control the pump with a socket, and there is no pump power; a *weight ≥* or *ratio ≥* exit in the last phase of the chosen profile stays the target of the auto-stop. Without such an exit, the target ratio applies, and an own profile is stopped by hand. You start the machine yourself. The auto-stop works the same with both: it turns the switch off at the target, learns, measures the latency, tries again and raises repair issues. After the cut, a socket stays off. Turn it on again before the next brew: the Brew switch does not do that. A station that you set up before the option existed has a relay. If you have a socket, change the type under **Configure**.

While a brew runs, the integration turns off that switch early. The weight in the cup **after the drips stop** must then be at the target. Without a machine switch, the feature is off.

The target is ratio × dose. The dose is the weighed dose. If the station did not weigh a dose, it is the [set dose](#recipes) (number *Dose*) for a brew that starts with *Prepare brew* on. For a fixed target in grams, use a pump profile whose last phase has a *weight ≥* exit (below). There is no separate target yield. On a new installation, the target ratio is 0. Thus, without a recipe that has a ratio, the auto-stop sets no target and does not cut until you set the number **Target ratio**.

**No target.** A brew can have no target: no dose for the ratio (or ratio 0) and no *weight ≥* exit. If a machine switch is set, the auto-stop does **not stop** such a brew. The card shows "no target" and the brew stores `target_source: none`. The event entity **Auto-stop** fires `no_target` one time for that brew. The auto-stop does not report a profile that you stop manually on purpose (an own profile without an exit in its last phase).

**Target from the pump profile.** The last phase of the active pump profile can have an exit *weight ≥* or *ratio ≥* (for example *ratio ≥ 2.7*). If it has one, that exit is the target instead of the target ratio. The auto-stop stops the shot there, with a prediction as always. If the phase has both exits, the exit that the shot reaches first is the target. A ratio exit must have the dose. Without a dose, there is no target. The target ratio and the ratio of a recipe do not apply to such a profile. Details: [Auto-stop → Target from the pump profile](docs/auto-stop.md#target-from-the-pump-profile).

**End of the profile.** With a relay as machine switch, the end of the last phase of the pump profile also ends the shot: the integration turns off the machine switch like at a cut, and the pump does not go back to 100 %. The brew card shows "profile end" instead of a target. Time is an exit like weight, flow and ratio, so a last phase with a time exit ends the shot when that time is over. A phase without a time exit ends at its other exits, and after 600 s at the latest (an export writes 600 then). Details: [Auto-stop → End of the profile](docs/auto-stop.md#end-of-the-profile).

**How it works, briefly.** After the switch turns off, the weight continues to increase (switch latency, pump, drips). The model for this overshoot is `c + tau × flow at the cut`. The auto-stop learns the model from each saved shot (recursive least squares). Approximately the last 14 shots count. After the cut, the timer of the scale continues to run until the weight is stable, plus `tail_seconds`. Thus the saved yield includes the drips. The brew time ends at the cut. The auto-stop does not learn from bad weight samples, lifted cups and unclear shots. If you delete a brew, the auto-stop removes its sample from the learning data.

**Machine switch latency.** At each cut, the auto-stop measures the time until the switch reports `off`. The learning data includes a correction for this latency. If a switch does not report `off` within 5 s three times in sequence, a repair issue appears.

**Failed switch-off.** The switch can stay on: the call did not operate correctly, the switch did not answer within 5 s, or the switch is missing or unavailable. Then the auto-stop tries the cut again for 2 minutes. It also tries again immediately when the switch is available again. A reload or restart during this time does not stop the retries. A repair issue appears with the first attempt that does not operate correctly.

**Cup not tared.** The auto-stop does not cut if the weight is more than 5 g above the target and was never below the target in this brew. Without this rule, the auto-stop would stop a full cup that is not tared immediately. The event `cut_skipped` reports this one time for each brew.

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

If a machine switch is set, `no_target` fires for each brew without a target. This includes flushes and rinses, because they have no dose. Its attribute `prepared` tells if *Prepare brew* was on when that brew started on the scale. The brew keeps this value through a reload or restart. The second condition uses it. If you have no *Prepare brew* automation, remove that condition. Then you get a notification for each brew without a target.

The model, every attribute, the retry timing, late cuts after a Bluetooth gap and the repair issues: [Auto-stop](docs/auto-stop.md).

## Bean profiles

In **Configure → Add / Edit / Delete bean profile**, each coffee gets a name. Optionally, it gets a note and a target shot time (pump throttle). The select **Bean** sets the active bean. Coffee Assistant saves the beans in its own bean file, not in the options of the integration. If you update a station from an earlier version, the station moves its beans into this file at the first start. A bean is only a bean. The ratio comes from the recipe or the number *Target ratio*. The pump profile comes from the recipe or the select *Brew profile*.

- **A new bean choice changes only the bean**, in each brew method. A pump profile or a ratio that you chose does not change.
- The active bean stays active after a restart.
- When a bean profile exists, one bean profile is always active.
  - The first profile that you add becomes active.
  - If you delete the active profile, the newest profile that remains becomes active. The newest profile is the profile that you created last. An edit does not change this order.
  - After you delete the last profile, no bean is active. The select shows `none` only while there are no profiles.
- If there is no stored active bean (for example after an update), the newest bean becomes active at startup.
- Each saved brew stores the name of the bean (`bean`, or null). If you rename or delete a profile, the brews that you saved before do not change.

You can also add and delete beans from a dashboard with the services [`add_bean` and `delete_bean`](#services). For example, use a text helper for the name and two buttons. If you push a button on a dashboard and the service shows an error (empty name or name in use), the frontend shows the error as a notification.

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

# Dashboard
type: vertical-stack
cards:
  - type: entities
    entities:
      - select.kitchen_bean        # your scale's "Bean" entity
      - input_text.new_bean
  - type: horizontal-stack
    cards:
      - type: button
        name: Add bean
        icon: mdi:seed-plus-outline
        tap_action: {action: perform-action, perform_action: script.add_bean}
      - type: button
        name: Delete bean
        icon: mdi:seed-off-outline
        tap_action:
          action: perform-action
          perform_action: coffee_assistant.delete_bean
          data: {active: true}           # the bean selected above
```

## Recipes

A recipe is a named set of values: a **bean**, a **pump profile**, a **brew ratio** and the **settings of that profile**. If set, it also has a **grind setting** and a **dose**. The profile settings are:

- Standard: *Standard pump power*.
- Target time: *Target shot time*.
- Allongé: *Allongé flow target*.
- Your own profiles: the values that you made adjustable in the [profile editor](#profile-editor) (see [below](#recipes-with-your-own-profiles)).

Other profiles have no settings of their own. Their recipes store the bean, the profile and the ratio (plus grind setting and dose, if set). Your own profiles have no ratio. If the last phase ends the shot (an exit *weight ≥* or *ratio ≥*, see [Auto-stop](#auto-stop)), the profile stops there. If the profile has no such exit, you stop it manually. Their recipes keep the current ratio stored but ignore it. The exit is a setting if you make it adjustable in recipe.

- **Choose a recipe** with the select **Recipe** or with the recipe button in the recipe tile. The button opens the **recipe picker**, a dialog with a search field, filters for the method (*All*, *Espresso*, *Pour-over*) and for the bean, the three recipes you used last, and the list in groups by bean. Each row shows the name without the bean, the dose and the grind setting, the time of the last brew and the number of brews. The picker always opens with an empty search and no filter. The list shows the groups in alphabetical order, with *No bean* last. Each recipe has a count for life: a new brew adds 1 if the recipe was chosen at its start, also after a rename and also if its values were changed. When you delete a brew, its recipe loses 1. The first start of this version sets the counts from the stored brews (by recipe ID, older brews by the current name of the recipe). See [Recipe picker](docs/card.md#recipe-picker). The station sets the bean first, then the pump profile of the recipe, then its ratio and settings. For your own profiles, the station sets no ratio: their last phase ends the shot, or you stop them manually. The station then ignores the stored ratio of the recipe. During a brew, the running shot keeps its target. The ratio of the recipe applies from the next brew.
- **Modified.** If you change the bean, the profile, the ratio or a setting of the recipe manually, the recipe shows **modified**. For *Target time* recipes, the setting is the target shot time. The select has the attribute `modified`, and `modified_fields` names the values that are different. The recipe tile marks a changed bean, ratio, target shot time or Standard pump power. A recipe never changes automatically.
- **Recipe actions.** The same actions are available as [services](#services).
  - **Save** stores the current settings in the chosen recipe.
  - **Save as new recipe…** asks for a name. It suggests the bean and the pump profile, for example *Pacandé Caicedonia Blooming*. If that name is in use, it adds a number *(2)*. It shortens a long bean name to 60 characters. The dialog lists the values that the new recipe takes. Then the new recipe becomes the chosen recipe.
  - **Discard changes** sets the chosen recipe again.
  - **Rename…** changes the name.
  - **Delete…** asks first. The current settings do not change.
- **No recipe** ("—"): The station applies no recipe. The beans and the pump profile settings operate as without recipes. A choice of "—" does **not** reset values. The target ratio and the profile settings keep the values that the last recipe (or you) set. If you never use recipes, nothing changes.
- **Manual ratio.** If you change the ratio manually while a recipe is chosen, the ratio is a live value, like the grind setting. The recipe shows **modified**. *Save* stores the ratio. If you choose the recipe again, the station discards the ratio. The target shot time operates the same way for a recipe that stores one (profile *Target time*). With each other recipe, a changed target shot time applies to the next shots. But the recipe does not show it as modified, and *Save* does not store it. After you choose a recipe again or after a restart, the value is gone.
- **Target shot time.** The *Target shot time* number shows the value for the next shot.
  - While a recipe that stores a target shot time is chosen (profile *Target time*), the value comes from the recipe. The own target shot time of a bean does not apply.
  - With each other recipe or with no recipe, the own target shot time of a bean applies as before.
  - If you change the value without a recipe, the new value becomes the own target shot time of the active bean. Without a bean, it becomes the global value.
  - *Save* stores the target shot time for the next shot (the own value of the bean, if it has one). *Save* also sets the *Target shot time* entity to that value. Thus a save never changes the next shot.
  - After a choice of "—", the value stays on the entity, like each value that a recipe set.
- You cannot delete a bean or an imported pump profile that a recipe uses. The error names the recipes.
- Each saved brew stores the name of the recipe that was chosen at its start (`recipe`, or null).
- **Grind setting**. The number *Grind setting* holds the current setting of your grinder. You can set it with or without a recipe. In the recipe tile, use the feature *Grind setting*: a row with − and + below the profile preview.
  - On a new installation, it has no value (state `unknown`, the tile shows "—").
  - From "—", the first + sets the minimum of the range. There, − has no effect. After that, each push changes the value by one step.
  - + stops at the maximum. − at the minimum clears the value again ("—").
  - You set the range and the step in the options (*Grind setting range*). The state shows as many decimals as the step (step 1: `14`, step 0.5: `14.5`).
  - A recipe stores the grind setting like its other values. A recipe choice sets the number. If the number is different, the recipe shows **modified** and the tile marks the row. *Save* and *Save as new recipe…* store the value (the dialog lists it).
  - A recipe without a grind setting (saved while no grind setting was set) means "not set". A choice of this recipe clears the number (`unknown`, the tile shows "—"). If you then set a grind setting, the recipe shows **modified**, and *Save* stores the value.
  - No recipe ("—") does not change the number.
  - If a value is outside a new range (in the number or in a recipe), the station **keeps it and does not change it**. The number shows it with the attribute `in_range: false`, and the tile shows it in the warning colour. The first step in the direction of the range goes to the edge of the range.
  - Each brew stores the grind setting at its start (`grind`, nothing if not set). The brew card shows it after the bean.
- **Dose**. This is for brews **without a dose that you weigh on the scale**. The number *Dose* is the dose that a brew uses if the station did not weigh a dose. A weighed dose always has priority.
  - If the station does not recognize a weighed dose, it counts as no weighed dose. This occurs if the weight is outside the dose range of the options, or if the weight is older than the lookback time. The station then uses the set dose.
  - The number operates like the grind setting. You can set it with or without a recipe (row *Dose* below *Grind setting* in the recipe tile, steps of 0.5 g). Recipes store it. A recipe choice sets it, and a recipe without a dose clears it. A different value shows the recipe **modified**. *Save* and *Save as new recipe…* store it.
  - Until you set it, it has no value (`unknown`, the tile shows "—"). From "—", the first + starts at the dose of your last brew, rounded to 0.5 g and within the range. Without a last brew, it starts at the minimum. The attribute `first_step` of the number shows that value. There, − has no effect.
  - To **clear** the value, push − at the minimum (this also clears the grind setting), or call `coffee_assistant.clear_value`.
  - Its range is the dose range of the brew detection options. The station keeps a value outside the range (`in_range: false`).
  - Below the dose, the recipe tile shows the expected yield, for example *Yield 48 g*: the dose × the Brew Ratio, or from the one stop target of the profile. See [Grind setting](docs/card.md#grind-setting-tile-feature).
  - For the auto-stop target, the live view and the saved brew, the station uses this order: the weighed dose, else the set dose (at the start of the brew), else no dose (no target).
  - The set dose counts only for a brew that starts like a coffee brew: *Prepare brew* is on when the brew starts on the scale (timer start). The same switch lets pump profiles run, but a profile reads it when the pump relay turns on. Usually both see the same state, because the switch stays on until the brew ends. The brew keeps this result, also through a reload, a restart or a connection drop.
  - A flush or rinse without *Prepare brew* gets no dose. It gets no ratio target from the set dose and adds nothing to *Coffee ground total*. The number keeps its value.
  - A brew without a weighed dose saves the set dose as its dose and calculates its ratio from it. The card shows this dose like each other dose. A dose that you corrected manually does not change.

The station keeps the recipes for each scale through restarts.

A recipe can also use a [pour-over profile](#pour-over-profiles) instead of a pump profile. It then stores the bean, the grind setting, the dose and, if changed, the ratio and the temperature for the pour-over (see [Pour-over recipes](#pour-over-recipes)).

### Recipes with your own profiles

In the [profile editor](#profile-editor), turn on **adjustable in recipe** next to a value of your own profile. This can be the pump power or flow of a phase, its time exit or an exit value. Such a value has no entity of its own. The definition of the profile holds it.

- **Save** and **Save as new recipe…** store the value that the profile uses now. This is the value of the definition or of the chosen recipe (see the next point). The dialog lists it as "phase · value".
- **Recipe choice.** If you choose the recipe, the profile runs with the values of the recipe instead of the values of the definition. The profile preview shows them. The definition does not change. The profile editor shows the value of the recipe below the field. Several recipes can use the same profile with different values. If you import the profile again over itself, this counts like a save in the editor.
- **Modified.** If you change such a value in the profile editor and save the profile, the new value applies from then on. The chosen recipe shows **modified** until you save the recipe (it stores the new value) or choose it again (it returns to the value of the recipe).
- If you move phases, each value stays with its phase. The profile loses the value if you turn the value off, remove its phase or exit, or change the pump between power and flow. Recipes keep their stored value, but the station ignores it from then on.
- **Adjustment in the recipe tile.** You can choose a recipe of the active own profile. Then each such value has a row with − and + below the profile preview. The exit that ends the shot is the *Target* row.
  - A change marks the row and the recipe as **modified**. It applies from the next brew (a brew that runs keeps its values).
  - *Save* stores the change in the recipe. If you choose the recipe again, the station discards the change.
  - The limits are the same as in the profile editor (flow minimum 0.1, duration minimum 0.5).
  - Without a chosen recipe, the rows only show the values. Built-in profiles have no such rows.
- With no chosen recipe, the profile runs as defined.

## Pour-over

A **pour-over recipe** guides a hand pour (V60 or similar) on the scale:

- It finds the dose.
- It gives a 5-second countdown when you start the timer of the scale or the **Brew** switch. When the countdown ends, it starts the clock.
- It shows the poured weight against the plan, the next target and the time to the next pour. A chart shows the target ramps and your pace.
- When you are finished, the station stores the brew like each other brew.

A pour-over recipe has the same parts as an espresso recipe: a **bean**, a **grind setting**, a **dose** and a **brew profile**. For pour-over, the brew profile is a **pour-over profile** instead of a pump profile. It describes the pours. The **ratio** and the **water temperature** of the profile are default values, and a recipe can set its own values for them. Pour-over recipes are in the same **Recipe** select as your espresso recipes.

**Pour-over never controls the machine.** The station never operates a machine switch or a pump, and there is no auto-stop. The integration guides and records, and you decide when to stop. While a pour-over profile is chosen, the espresso settings (target ratio, target shot time, pump profile, standard pump power) operate as with no recipe.

### Pour-over profiles

A pour-over profile has these parts:

- A name.
- One to ten **pours**.
- A default **ratio** (1 : 10 to 1 : 20, steps of 0.5).
- A default **water temperature** (70 to 100 °C, steps of 1).
- A **target time** (from – to).

Each pour has a **start**, a **share of the final water** and, optionally, a **pace range** (slowest and fastest, in g/s). The first pour starts at 0:00. Each subsequent pour starts later than the pour before it. The pace range does not rate how you pour. It sets the slope of the target ramp that the chart draws for the pour.

- **The final water is the dose times the ratio.** The target of a pour is its share of the final water. For example, with a first share of 20 %, a dose of 15 g and a ratio of 1 : 15 (225 g of water), the first pour ends at 45 g. The shares increase from pour to pour, and the **last pour is always 100 %** (end = dose × ratio). Thus the same profile is correct for each dose and each ratio.
- **Built-in profiles.** The integration includes two profiles by Lance Hedrick. They are read-only. *Duplicate* in the [profile editor](#profile-editor) makes a copy that you can edit.

  | Profile | Ratio | Water temperature | Target time | Pours (share of the final water) |
  |---|---|---|---|---|
  | **One and Done** | 1 : 15 | 93 °C | 2:00 – 2:30 | 0:00 to 20 % (5–10 g/s) · 0:30 to 40 % (5–10 g/s) · 1:00 to 100 % (9–10 g/s) |
  | **Two and Done** | 1 : 15 | 87 °C | 2:00 – 2:10 | 0:00 to 20 % (4–6 g/s) · 0:20 to 34.4 % · 0:40 to 45.6 % · 1:00 to 100 % |

  Example at 15 g and 1 : 15 (225 g of water): One and Done pours 45 g, 90 g, then to 225 g. Two and Done at 30 g and 1 : 15 (450 g): 90 g, 155 g, 205 g, then to 450 g. Source: Lance Hedrick's recipes "One and Done" and "Two and Done". The integration shows the temperature so that you can heat the water. It does not control the temperature.
- **Create your own** in the [profile editor](#profile-editor). *New* asks if it is a pump profile or a pour-over profile. You cannot change the kind after that. The editor shows the shares in percent with the grams for a dose that you choose, and a preview of the water over time. The share of the last pour is always 100 %.
- **Choose a profile** with the *Brew profile* select. It lists the pour-over profiles after the pump profiles. Its attribute `method` is `pourover` or `espresso`. You cannot delete a profile that a recipe uses. The error names the recipes.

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

- **Choice of a pour-over profile or a recipe for one.** This choice makes the next brew a pour-over. The station applies the bean of the recipe as with each recipe. The pump profile, the brew ratio and the other espresso settings do not change. The *Recipe* select also has the attribute `method`: `pourover` for a recipe whose profile is a pour-over profile, else `espresso`, and no value without a recipe.
- **A recipe stores** the bean, the grind setting (if set), the dose (if set) and the pour-over profile, like an espresso recipe. It stores the **ratio** and the **temperature** only if you changed them for this recipe. Else the recipe uses the default values of the profile. A subsequent change of these default values also applies to the recipe.
- **Adjustment.** In the recipe tile, the pour-over profile shows its preview and the rows **Ratio** and **Temperature**. Then come the grind setting and the dose as for espresso, and a line with the final water and the target time.
  - The rows have − and + only while a recipe of this profile is chosen. Else they show the values that the profile uses.
  - A change applies immediately and marks the recipe **modified**. *Save* stores it.
  - A change of the ratio changes the final water and thus each target. See [Recipe select](docs/card.md#recipe-select-tile-feature).
- **If you choose a different profile, the station discards the values that you changed manually.** The new profile uses its own default values. Values that a recipe stores apply again each time you choose the profile of that recipe.
- **Save, Save as new, Rename, Delete** and the [services](#services) operate as for espresso recipes. There are no built-in recipes. The built-in pour-over profiles are available instead.

### How a pour-over brew goes

1. **Choose the profile or the recipe** (see above). When the brew is ready, the [brew card](docs/card.md#pour-over-guidance) names the kind of coffee.
2. **Turn on *Prepare brew*** (as for espresso). The card shows the pours and waits for the start. If you start the timer of the scale or the **Brew** switch, *Prepare brew* turns on automatically. It turns off automatically when the brew ends or when the station drops the start.
3. **Weigh the dose** as for espresso (see [Brew recording](#brew-recording)). Put the coffee on the scale before you start. The last stable weight in the dose range counts, also after you tare. Without a weighed dose, the station uses the dose of the recipe or the *Dose* number.

   The dose range is 12 to 40 g on a new installation. If an installation already stored a smaller **Dose range maximum**, it keeps that value. To weigh a larger pour-over dose, increase this value in the options. The change also applies to espresso.

   **No dose, no guidance.** The station can have no weighed dose, no recipe dose and no *Dose* number. Then the card does not show the plan and the chart. It shows a hint where to set the dose. The timer of the scale starts no countdown. The *Brew* switch does not start and tells why. The station counts nothing.
4. **Start the brew** with the timer of the scale or the **Brew** switch, as for espresso. If you only pour, the station records nothing. Without a timer entity (basic mode), only the switch starts the brew.

   Different from espresso, both starts first give a **5-second countdown**. The time shows −0:04, −0:03 …, and the chart shows an empty phase before 0:00. Then the brew time starts at 0:00, **also if you did not pour yet**. Pour 1 is then due. Until the water comes, the card shows how far you are behind the plan ("n g behind plan"). The subsequent pours are due by that clock.

   If you start to pour during the countdown, the countdown ends there. The brew time starts where the weight left its level, so no water is lost. A weight that jumps and returns is not a pour, for example the knock of the timer button on the scale or a tap on the dripper.

   The **Brew** switch is on from the start of the countdown. If you turn it off during the countdown, the station drops the start. The same occurs if you stop or reset the timer of the scale that started the countdown.

   From the start, **each increase of the weight counts as water**. The station cannot tell a quick jump, the cup or more coffee on the scale apart from water. Thus **weigh the dose before you start.**

   For each pour, the card shows the pour number, the target weight, the distance to the target and the time to the next pour. The chart shows your pace against the range of the profile. The last pour has no next pour. Its target is the end weight. Let the water run through.

   The station does not store or count a brew that got no water. If nobody ends a brew and less than 5 g of water came, the station drops the brew after 5 minutes.
5. **End the brew.** Push **Done** on the card, turn off the **Brew** switch, or stop the timer of the scale. The station stores the brew and the card shows it in the history. *Prepare brew* turns off.

   A stop of the timer of the scale ends the brew. Some scales have an automatic timer function that stops the timer, for example during the pause after the bloom. Such a scale can end the brew too early. If you see this, turn off that function on the scale.

   If the timer of the scale runs again within 5 minutes and you did not reset it, the same brew continues. There is no countdown, and the pause counts in the brew time. The station updates the brew in the history and does not add it two times. After one of these events, a start is a new brew with the countdown: a reset of the timer, a lifted cup, a newly weighed dose, or 5 minutes. See [Pour-over run](docs/brews.md#pour-over-run).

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

The card announces the next pour **by time**, not by weight. The pour is due at the start time of the profile, independent of the water in the cup. If a pour goes above its target, the card shows it as over target. The targets of the subsequent pours do not move, and the end weight does not change.

**Scale to your dose.** Each target is the share of the pour times the final water. The final water is *measured dose × ratio* (the ratio of the recipe, else the ratio of the profile). Thus 18 g of coffee at 1 : 15 gives 270 g of final water, and a pour at 45 % ends at 121.5 g. If the station did not weigh a dose, it uses the dose of the recipe or the *Dose* number.

**End of the brew and stored data.**

- If you turn off the **Brew** switch, the brew ends. The start and the end do not control the machine.
- The pour counts as ended when you are in the last pour, the water stopped and you are not more than 3 g below the final water. The card then shows *Let it drain*. A pause farther below the final water is only a pause.
- The chart shows the weight of the scale, as for espresso. The result is the highest stable weight. If you remove the dripper before you stop, the result does not change. You can tare during the pour and then pour again. Then the result is the weight before the tare. This applies while the weight after the tare is not higher than that value. Details: [docs/brews.md](docs/brews.md).
- A brew also ends if the scale was out of range for 1 minute, or after 1 hour (a forgotten run).
- The station does not store a run that is shorter than 5 seconds or that has less than 5 g of water. The card tells this one time.
- A stored pour-over brew counts in the brew count and in the coffee total like an espresso. Its *yield* is the poured water, its *ratio* is water per gram of coffee and its *duration* is the total time. It names the recipe (if one was chosen) and the profile. The card shows the total time and a chart with the curves, the target ramps and the pace range of each pour. Fields: [Stored brew](docs/brews.md#stored-pour-over-brew).
- Pour-over also operates in [basic mode](docs/brews.md#basic-mode). Without a flow sensor, the station calculates the flow from the weight.

### Return to an earlier version

Version 1.0.x does not know pour-over profiles. A recipe that uses one appears as an espresso recipe with a missing pump profile. A choice of this recipe applies only the bean, the grind setting and the dose. The ratio and the temperature that you changed in the recipe are lost.

1. Make a backup.
2. If you do not want these recipes in the list of the older version, delete them before you return.

Stored pour-over brews stay in the brew list. Details, and the effect on your beans: [Upgrading](docs/upgrading.md#going-back-from-110).

## Pump profiles and pump throttle

These features need hardware that most machines do not have. All built-in values are start values. Try each function in `observe` first.

**Necessary hardware:**

- The **machine switch** of the auto-stop must be a **relay** that starts and stops the pump (switch type *Relay*). Shot time 0 is its `off → on`. The Brew switch of the station turns it on. A socket does not work for pump profiles and the pump throttle: it can only stop. With a socket, the pump entities do not exist.
- A **number entity that sets the pump power**. Choose it as *Pump power* in the options. For example, an ESPHome phase-angle or pulse-skip dimmer in the pump circuit. Powers are in % of its maximum.

CAUTION: Use only a pump that returns to full power **by itself** when Home Assistant or the connection is not available. In `throttle` mode, the integration sets the pump to its maximum at each shot start and end. It also remembers a pump that it left at low power. But it cannot guarantee full power.

**Mode** (select *Pump throttle*, applies to each profile):

- `off`: Nothing runs. The integration does not change the pump.
- `observe` (default): A dry run. The integration calculates the values and stores them with the brew. It never writes to the pump.
- `throttle`: The integration sets the pump power.

**Brew profile** (select): the profile for the next shot.

The powers in the table are profile % (0 % = the pump minimum, see below).

| Profile | Shape (start values) |
|---|---|
| `standard` — Standard | The *Standard pump power* for the whole shot (default 100 %: as without profiles) |
| `soft_preinfusion` — Soft preinfusion | 40 % until 2 g in the cup or 15 s, then a 4 s ramp to 100 % |
| `blooming` — Blooming | 100 % until the first drops or 12 s, pump off for 30 s, 5 s ramp into a flow target of 2.2 g/s |
| `allonge` — Allongé | 100 % until the first drops or 12 s, then the *Allongé flow target* (default 4.5 g/s, coarse grind, approximately 1:5) |
| `lever` — Lever approximation | 100 % until 4 g (maximum 20 s), hold 8 s, then a 20 s decline to 60 % |
| `target_time` — Target time | 100 %, plus the **pump throttle** below |

The integration stores, selects and exports built-in profiles by their ID. It shows them in the language of Home Assistant. Imported profiles keep their label.

A profile shapes the pump power during the shot. With a relay as machine switch, the end of the last phase ends the shot, and the auto-stop can end it earlier at its target (see [Auto-stop](#auto-stop)). An exit *weight ≥* or *ratio ≥* in the **last** phase of a profile is the target of the auto-stop instead of the target ratio. No built-in profile has such an exit. You **stop** an **own** profile without such an exit **manually**: there is no auto-stop target and no target ratio, and the recipe tile shows *Manual*. See [Auto-stop](docs/auto-stop.md#own-profiles-without-a-target-stop-by-hand). Built-in profiles stop at the target ratio. Create your own profiles in the [profile editor](#profile-editor). You can also import them with the [profile services](#services) in a subset of the [GaggiMate profile format](https://docs.gaggimate.eu/docs/profiles/). Pressure targets, pressure caps and pressure exits work only with a [pressure sensor](#pressure-sensor).

**Prepare brew gate.** A profile runs only if the **Prepare brew** switch is **on when the pump relay turns on**. If not, the shot runs at full power. Thus flushes, rinses and cleaning programs run at full power. Turn on the switch before the shot, manually or from an automation (for example the automation that tares the cup). The card shows a skipped profile, and the brew stores it (`not_prepared`). Target time does not use the switch.

**Pump throttle (profile *Target time*).** From the first drop + 3 s, the throttle predicts when the auto-stop will cut.

- A shot can end **5 s or more before the target shot time**. The target shot time comes from the entity *Target shot time* (10–90 s, default 30) or from the bean. In this case, the throttle makes the shot slower: it decreases the pump power so that the shot ends at the target.
- The power never goes below the *Pump minimum*. The throttle acts only after you measured the pump minimum. If the pump minimum is 0 (not measured), mode `throttle` only observes, and a repair issue tells you this.
- If *Pump throttle learning* is on, the throttle learns how your pump responds.
- If a shot was too fast, the card shows **grind finer**.

**Pump minimum** (setting): the lowest power at which your pump still supplies water. Measure it one time:

1. Remove the portafilter.
2. Increase the pump power manually until water comes.
3. Enter this value plus a few % as a margin.

See [Pump control](docs/pump-control.md#pump-minimum-and-scaled-powers).

Profile powers are **profile %**. The integration scales 0–100 % to the range from the pump minimum to full power. For example, with a pump minimum of 40 %: 0 % → 40 %, 50 % → 70 %. Thus each value supplies water. A **pause** (pump off) is a separate kind, not 0 %. At 0 (not measured, the default), profiles apply their values 1:1, and Target time in mode `throttle` only observes (a repair issue tells you this).

**Flow at 100 %** (setting): Measure one time how much your pump supplies at full power:

1. Put the cup on the scale.
2. Run the pump at 100 %.
3. Read the steady flow.
4. Enter the value (0 = not measured).

The profile previews then draw flow phases at the correct height, and the transitions into and out of them. See [Pump control](docs/pump-control.md#how-to-measure-the-flow-at-100-).

**Flow at pump minimum** (setting, optional): Measure one time how much water your pump still supplies at the *Pump minimum*. The pump model then knows that low powers still give some flow, and it chooses better start powers for flow phases and for Target time. You need *Flow at 100 %* for this.

1. Remove the portafilter.
2. Set the pump to the *Pump minimum* and run it for 10 s on the scale.
3. Read the steady flow.
4. Enter the value in g/s (0 = not measured, then everything works as before).

**Flow phases:** A flow phase starts at the power that the pump model predicts for its target flow. The prediction uses the flow that the scale shows, but only if this flow is reliable (frames of this shot, no power change or weight jump in the last 3.5 s, and the flow does not still rise).

- After a pause, the phase uses *Flow at 100 %* (at least half of 100 % in profile %). Without that setting, it starts at 100 %.
- After a pause, the controller does not turn the power up until the flow is flat. It waits for this at most 9 s.
- A recipe also remembers the power and the steady flow at the end of each flow phase. The next shot with this recipe starts from that pair.
- The controller reacts a little stronger to a flow that is off target.
- A flow phase does not change the learned pump model.

For profiles with a pause, turn off the **Auto timer stop** of the scale. If not, the scale can end the brew during the pause. A repair issue tells you when this function is on, or when the pump entity cannot go to 0.

Requirements, safety rules, the profile format, the maths of the throttle and the simulation results, all entities and stored fields: [Pump control](docs/pump-control.md).

## Pressure sensor

**Status: pre-release (1.2.0a3), not tuned.** An optional pressure sensor on the brew line adds pressure to the brew card and to the pump profiles. Without the sensor, nothing changes.

**Set up:** Go to **Settings → Devices & services → Coffee Assistant → Configure → Pressure sensor**.

- **Pressure sensor:** A sensor with the device class `pressure`. The integration converts its unit to bar. If it cannot convert the unit, it switches the pressure features off and shows a repair issue. Leave the option empty to switch the features off.
- **Maximum machine pressure:** The setting of the overpressure valve, in bar (1–16, default 9). It is the top of the pressure axis on the card and the reference for the preview. It does not limit the pump.
- **Report rate:** The sensor must report a value at least every 2 s, and every 0.1 s to 0.2 s for a good control. For an ESPHome sensor, set `update_interval` to 100–200 ms and use no `delta` or `throttle` filter. See [Report rate of the sensor](docs/pressure.md#report-rate-of-the-sensor).

**What you get:**

- **Brew card:** A raspberry pressure line with its own fixed scale at the right edge, the tile **Pressure**, the peak pressure in the detail line and the pressure at your pointer. The line grows live. Brews without pressure data look as before.
- **Pressure phase:** A pump kind next to Power, Flow and Pause. The integration steers the pump power to a pressure target in bar. An optional **Max. flow** limits the scale flow from the first drop.
- **Pressure cap:** A power or flow phase can have a maximum pressure (**Max. pressure**). The integration reduces the power when the pressure reaches it. The value `0` means no cap.
- **Pressure exit:** A phase can end when the pressure is at or above (or at or below) a value for 0.3 s. It ends only the phase, not the brew.
- **Built-in profiles:** *Classic 9 bar* and *Lever 9→6 bar*. They are in the list only with a working sensor.

If the sensor fails during a brew, the line ends, a pressure phase keeps its last power, and caps and pressure exits stop. Weight, ratio and time exits work as before. Without a sensor, a profile with a pressure phase or a pressure exit cannot start and the select lists it as unavailable.

**Device mode (optional):** If your pump runs the ESPHome component `psm_pump` from [`esphome/`](esphome/README.md) with a pressure sensor, the pressure loop runs on the ESP32 and reacts faster. The integration finds the device by itself. You can turn it off in the same option step. See [Device mode](docs/pressure.md#device-mode-pressure-control-on-the-esp32).

Details: [Pressure sensor](docs/pressure.md).

## Services

All services except `clear_value` return response data. With one station, you can omit the station. With more stations, give `entry_id`/`device_id` for the brew services and `config_entry_id` for the other services.

| Service | Purpose |
|---|---|
| `coffee_assistant.delete_brew` | Delete a saved brew and remove it from the learning data of the auto-stop and the throttle (`brew_id`). Brew count and coffee total do not change. |
| `coffee_assistant.learn_stop_from_brew` | Teach the auto-stop from a past brew (`brew_id`, `cut_offset`, optional `target`, `switch_latency`). |
| `coffee_assistant.add_bean` | Add a bean profile (`name`, optional `note`, `shot_time`, `activate`). |
| `coffee_assistant.delete_bean` | Delete a bean profile (exactly one of `name`, `bean_id`, `active: true`). |
| `coffee_assistant.import_profile` | Import a pump profile (`profile` as JSON, optional `overwrite`, `activate`). |
| `coffee_assistant.delete_profile` | Delete an imported pump profile (`label`). |
| `coffee_assistant.export_profile` | Return a pump profile's JSON (`label`, default the active one). |
| `coffee_assistant.save_recipe` | Save the current settings in the chosen recipe, or as a new recipe (`name`). |
| `coffee_assistant.rename_recipe` | Rename a recipe (`recipe`, `name`). |
| `coffee_assistant.delete_recipe` | Delete a recipe (`recipe`). |
| `coffee_assistant.clear_value` | Clear the value of the number *Grind setting* or *Dose* (target: entities, a device, an area or a label). |

Fields, rules and responses: [Services](docs/services.md).

## Events

| Event | Fires |
|---|---|
| `coffee_assistant_brew_completed` (bus event) | When the station saves a brew. It fires again with `updated: true` when a continued brew replaced it. Data: `brew_id`, `start`, `dose`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `method`, `target`, `target_source`, `metrics`, relay timing and pump data — [all fields](docs/brews.md#event-coffee_assistant_brew_completed) |
| **Auto-stop** (event entity) | `cut`, `switch_failed`, `cut_failed`, then `learned`, `outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown` or `delayed_data` — [details](docs/auto-stop.md#event-entity-auto-stop) |
| **Pump throttle** (event entity) | `triggered`, `corrected`, `ended` — [details](docs/pump-control.md#entities) |

Event entities restore their last event after a restart. Thus a state trigger on them must have `not_from: ["unavailable", "unknown"]` (see the [example](#notify-on-a-failed-cut)).

Your own frontends can use the [websocket API](docs/brews.md#websocket-api).

## Limitations

- **Basic mode is less precise.**
  - The weight arrives only as frequently as the weight entity updates.
  - The station calculates the flow from the weight, except when the flow sensor reports mass per second.
  - The station cannot stop the timer of the scale.
  - The auto-stop operates, but its timing is less exact than with a scale integration. The card shows "Basic mode".
  - The station never uses a weight sensor value `unavailable` or `unknown` as a weight.
  - The timer entity can continue to run after the auto-stop. Then the station records a further shot only after the timer entity turned off and on again. The Brew switch also starts a new record. Because the station does not record that shot, the auto-stop does not stop it.
  - The same applies if the Brew switch ended a brew that the timer entity started, while the timer entity continues to run.
  - The station keeps the state "the run of the timer entity belongs to an ended brew", not the entity. If you change the timer entity in the options, the new entity counts as that run until it was `off` one time. If you remove the timer entity, the state stays until you set a timer entity that was `off` one time.
- **A weight sensor that writes a new state only when the value changes** (basic mode) sends too few readings for automatic dose detection. Set the number *Dose* yourself.
- **Basic mode must have** a weight sensor with device class `weight` and a mass unit. The setup does not accept other units. To start a brew, basic mode must have a timer entity or the Brew switch of the station. A flow sensor, a tare button and a timer entity are optional.
- **Two stations with the same pump power entity** both write to that pump. Use one pump entity for each station. The same applies to two stations that use the same machine switch.
- **Basic mode with a timer entity: a restart during a brew splits it.** This applies if the timer entity started the brew (not the Brew switch). A reload or restart during the brew saves the part before and the part after as two brews. The auto-stop does not stop the second part automatically. Brews that the Brew switch started continue after a reload or restart. Use the Brew switch for the brews that you want to protect. If you restart during a brew, stop the machine manually.
- If you reload the integration (or restart) during a brew, the brew gets the bean that is active when it ends, not the bean at its start.
- With a scale integration: a reload, restart or connection drop can occur between an auto-stop cut and the timer stop. Then the timer continues to run until you stop it manually. The saved brew time is the full timer time, because the station keeps the cut time only in memory.
- **Pour-over:** There is no auto-stop and no control of the water temperature. A weight entity that writes only when the value changes (basic mode) gives no weighed dose, as for espresso. Set the dose of the recipe or the number *Dose*.
- With bean profiles, there is no "no bean" choice. To brew without a bean, delete all profiles.
- The pump throttle acts only after the first drop + 3 s, and the main phase that remains is short. Thus very fast shots stay too fast (marked `unreachable`). Its prediction and controller are tuned on one machine. Other machines can need other values. Nobody measured the effect of a throttled shot on taste.
- Pump profiles control the pump power and, with a pressure sensor, the pressure (no temperature, no valve). They run only if *Prepare brew* is on at the relay start.
- A scale value without a usable weight (for example a unit that the station cannot convert to grams) gives no auto-stop, no throttle and no pump profile. A throttle or profile that runs ends with `no_weight`, the pump returns to full power, and the log shows a warning.
- After a stall of Home Assistant or of the connection, the station corrects the time of the delayed readings (scale integrations only). The difference to the time when the scale took them is then approximately 1 second or less.
- In the recipe tile, the pump profile dropdown has no mark when it is different from the chosen recipe. The **modified** badge and `modified_fields` still show the difference. The pump minimum and the Allongé flow target have no control in the tile. Change them on their entities.
- The bean select tile feature contains the *Select options* feature of Home Assistant. If a Home Assistant version no longer has this feature, the bean select stays hidden and the browser console shows a warning.

## Troubleshooting

- **The setup does not show the scale when I add a station.** The option *Scale integration* appears only while a scale integration with the scale interface is loaded (DiFluid Microbalance 1.0.0 or newer). Else use *Entities*.
- **The card still shows the old version after an update.** Reload the dashboard (in the companion app: refresh). For dashboards in YAML mode, update `?v=` in the resource URL.
- **No dose or ratio.** The dose must be a stable weight between 12 and 40 g within 30 minutes before the brew. An installation that set another range keeps it. If your doses are different, change the range in Configure.
- **The station records no brew (basic mode).** A brew starts with the timer entity or the Brew switch. Without one of them, no brew starts. Make sure that the weight sensor has the device class `weight` and a value.
- **The auto-stop does nothing.** Make sure of these points:
  - A machine switch is configured.
  - The brew has a target. The target comes from a dose for the target ratio, or from a *weight ≥* exit in the last phase of the profile. The dose is weighed, or it is the set *Dose* with *Prepare brew* on. If not, the card shows "no target".
  - The cup was tared. A weight more than 5 g above the target never causes a cut.

  Look at the **Auto-stop** event entity (`no_target`, `cut_skipped`) and at **Settings → Repairs**.
- **A pump profile never runs.** *Prepare brew* must be on when the pump relay turns on. If not, the attribute `last_outcome` of the *Brew profile* select is `not_prepared`. In `throttle` mode, the log shows the first skip at info level.
- **Repair issues.** They disappear automatically when the cause is gone:
  - The machine switch is missing or unavailable.
  - The machine switch does not report `off` in time.
  - The auto-stop cannot or could not turn off the machine.
  - A profile with a pause, and the auto stop timing of the scale is on.
  - A profile with a pause, and a pump entity whose `min` is above 0.
  - Target time in mode `throttle` without a measured pump minimum.
- **Diagnostics:** **Settings → Devices & services → Coffee Assistant → ⋮ → Download diagnostics** gives:
  - the options and the scale source (also if the station is in basic mode)
  - the learned stop model (`tau`, `c`, covariance, sample count) with its learning journal
  - the measured switch latencies and the last auto-stop result
  - the targets and the bean profiles
  - the last five brews without their profiles
  - the pump throttle (settings, pump entity and its range, model, journal, prediction exponent)
  - the active pump profile and the number of imported profiles (not their contents)
  - the shot timing of the last ten brews with their flow profile and throttle record

Issues: [github.com/radecke/ha-coffee-assistant/issues](https://github.com/radecke/ha-coffee-assistant/issues)

## Development and tests

Tests without Home Assistant: `python3 tests/test_brew.py` (brew detection), `python3 tests/test_stop_model.py` (auto-stop model), `python3 tests/test_throttle.py` (pump throttle on simulated shots of two different machines, see `tests/throttle_sim.py`) and `python3 tests/test_profiles.py` (pump profile format, executor, each built-in profile on the two simulated machines with a fine and a coarse grind).

The full suite must have the Home Assistant test helpers:

- Up to Home Assistant 2026.10: `pytest-homeassistant-custom-component`.
- From Home Assistant 2026.11: `pytest-homeassistant` (same version as Home Assistant).

Then run `pytest` from the repository root. The CI runs the suite against the minimum version from `hacs.json` and the current release (see `.github/workflows/tests.yml`). Its fixtures in `tests/fixtures` are copies of real stores (brews with profiles, the learned model, the restored targets).

Card tests (`pytest` also runs them if node is installed): `node tests/card_retry_test.mjs` (reconnect handling), `node tests/card_flow_test.mjs` (flow smoothing, the smoothed flow line, the ready view, brew deletion), `node tests/card_expand_test.mjs` (expansion while a brew is active), `node tests/card_throttle_test.mjs` (the pump power band, also of pump profiles with the profile's name, and the shot time), `node tests/card_profile_preview_test.mjs` (the profile preview tile feature), `node tests/card_swipe_test.mjs` (swipe between brews), `node tests/card_station_test.mjs` (the Brew button and the basic-mode hint).

Scale integrations: [docs/scale_provider.md](docs/scale_provider.md) describes the interface. `tests/test_provider_api.py` tests it.

## License

MIT
