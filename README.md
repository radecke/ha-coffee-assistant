<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/dark_logo@2x.png">
    <img alt="Coffee Assistant" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/custom_components/coffee_assistant/brand/logo@2x.png" width="412">
  </picture>
</p>

# Coffee Assistant for Home Assistant

A Home Assistant custom integration that turns a coffee scale into a brewing assistant: it records every brew, stops the machine at the right weight, shapes the pump, and keeps your beans, recipes and grind settings.

It works with **any scale that has a weight sensor in Home Assistant** (basic mode), and **precisely with scale integrations that provide the Coffee Assistant scale interface**, such as [DiFluid Microbalance](https://github.com/radecke/ha-difluid-microbalance) 1.0.

- **Brew detection and history:** every brew is saved automatically with dose, yield, ratio, brew time, the full flow profile and shot metrics (first drop, peak flow, mean flow and its variation); sensors for the latest brew and running totals; an event for your own automations.
- **Brew switch:** a switch per station that starts and ends a brew from Home Assistant, with or without a timer on the scale.
- **Auto-stop:** switches the espresso machine (any switch, e.g. its smart plug; the *machine switch*) off early enough that the cup ends on a target ratio (× the dose) or on the *weight ≥* exit of the pump profile's last phase. It learns its timing from every shot, measures the machine switch's delay, retries a failed switch-off and reports every attempt on an event entity and in repair issues.
- **Pump profiles and pump throttle (experimental):** on machines whose pump power can be set from Home Assistant (a number entity, e.g. a dimmer in the pump circuit), shape the shot — gentle preinfusion, blooming, allongé, a lever-like decline, or your own profiles in a subset of the GaggiMate format — or slow down a shot that would end too early (profile *Target time*).
- **Beans, recipes and grind setting:** per coffee a target ratio for each pump profile (and optionally a target shot time); a bean remembers its pump profile. A recipe saves a bean, a pump profile, a ratio, a grind setting, a dose and the profile's own settings under a name and sets them all again with one choice.
- **Profile editor:** a dashboard card to create and change your own pump profiles — phases, pump power or flow, transitions and exit conditions — with a live preview of the pump course.
- **Brew card:** a bundled dashboard card draws the flow curve live, shows each brew's target, bean, pump profile and metrics, lets you browse (also by swiping), replay and delete the last 20 brews, and can expand to full screen while a brew is prepared or running.
- **Provider or basic mode:** with a scale integration the station gets every frame, the scale's timer and its commands (precise). Without one it reads the scale from entities (basic mode, less precise).
- **Import from DiFluid:** takes over brews, learning, beans, recipes and options from DiFluid Microbalance 0.7.0 / 1.0.0b. DiFluid Microbalance has to be updated to the new version first; the import is offered only then (see the [upgrade guide](docs/upgrading.md)).
- **Diagnostics** download and repair issues.

> Not affiliated with or endorsed by DiFluid or any other scale or machine maker.

**Coming from DiFluid Microbalance 0.7.0 or 1.0.0b?** See [Upgrading from DiFluid](docs/upgrading.md) (names that changed, how to import, how to go back).

**Reference documentation:** [Brew detection, brew switch and websocket API](docs/brews.md) · [Brew card](docs/card.md) · [Auto-stop](docs/auto-stop.md) · [Pump control](docs/pump-control.md) · [Services](docs/services.md) · [Upgrading from DiFluid](docs/upgrading.md) · [Scale interface for scale integrations](docs/scale_provider.md) (for developers of scale integrations)

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Setup](#setup)
- [Entities](#entities)
- [Brew recording](#brew-recording)
- [Brew switch](#brew-switch)
- [Brew card](#brew-card)
- [Auto-stop](#auto-stop)
- [Bean profiles](#bean-profiles)
- [Recipes](#recipes)
- [Pour-over](#pour-over)
- [Pump profiles and pump throttle (experimental)](#pump-profiles-and-pump-throttle-experimental)
- [Services](#services)
- [Events](#events)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development and tests](#development-and-tests)

## Requirements

- **Home Assistant 2026.5.4 or newer.**
- **A scale** in one of two ways:
  - a scale integration that provides the Coffee Assistant [scale interface](docs/scale_provider.md) (today: DiFluid Microbalance 1.0.0 or newer) — precise; or
  - **basic mode:** a weight sensor (device class `weight`, with a mass unit such as grams or ounces) from any integration. Optional: a flow sensor, a tare button and a timer (a binary sensor that is on while the scale's timer runs). Without a timer entity a brew starts with the station's [Brew switch](#brew-switch).
- For the auto-stop: a switch that powers the machine or its pump, so that turning it off stops the pump (e.g. the machine's smart plug or pump relay): the **machine switch**.
- For pump profiles and the pump throttle, additionally: the machine switch is the pump relay. Setting the pump power (mode `throttle`) needs a number entity for it; `observe` works without one.

## Installation

### HACS (recommended)

1. In HACS, search for **Coffee Assistant**.
2. Download it and restart Home Assistant.

### HACS custom repository (fallback)

If the integration does not show up in the search yet:

1. In HACS, open the menu → **Custom repositories**.
2. Add `https://github.com/radecke/ha-coffee-assistant` with type **Integration**.
3. Download **Coffee Assistant** and restart Home Assistant.

### Manual

Copy `custom_components/coffee_assistant` into your `config/custom_components/` folder and restart Home Assistant.

## Setup

Add the integration: **Settings → Devices & services → Add integration → Coffee Assistant**. Each **coffee station** is one entry with its own device, entities, brews, learning, beans and recipes.

1. **New station.** Give it a name (it becomes the prefix of its entity IDs, e.g. *Kitchen* gives `sensor.kitchen_last_dose`) and choose the scale:
   - **Scale integration:** pick the scale. Only offered while a scale integration with the scale interface is loaded.
   - **Entities (basic mode):** pick the weight sensor and optionally the flow sensor, the tare button and the timer.
2. **Machine control** (both optional, also later in the options): the **machine switch** for the [auto-stop](#auto-stop) and the **pump power** entity for [pump control](#pump-profiles-and-pump-throttle-experimental).
3. **Import data from DiFluid** instead of a new station, if you used the brew features of DiFluid Microbalance 0.7.0 or 1.0.0b: the station takes over brews, learned stop model, beans, recipes and options and uses that DiFluid scale. See [Upgrading from DiFluid](docs/upgrading.md).
4. Optional: **Settings → Devices & services → Coffee Assistant → Configure**:
   - **Scale source:** switch between scale integration and entities, or choose other entities.
   - **Brew detection and machine switch:** the brew detection thresholds (the defaults fit espresso; each has an explanation in the form), the **machine switch** and the **pump power** entity.
   - **Grind setting range:** minimum, maximum and step of the number *Grind setting* (default 0–100 in steps of 1; e.g. 0–40 in steps of 0.5), see [Recipes](#recipes).
   - **Add / Edit / Delete bean profile:** see [Bean profiles](#bean-profiles).
5. Add the [brew card](#brew-card) to a dashboard.

Several stations can run side by side (for example one per machine). Basic mode and scale-integration stations can be mixed.

## Entities

Entity IDs in the examples assume a station named "Kitchen". The entities of the scale itself (weight, battery, ...) belong to the scale integration, not to the station.

| Group | Entities |
|---|---|
| Brews | **Last dose**, **Last yield**, **Brew ratio**, **Brew duration**, **Brew count**, **Coffee ground total**, **Dose correction** (number: sets the dose of the latest brew), **Brew** (switch: a brew runs; turn it on or off to start or end one), **Prepare brew** (switch) — [details](docs/brews.md#brew-entities) |
| Auto-stop | **Target ratio**, **Learned stop latency**, **Stop drip**, **Last switch latency**, **Stop learning samples**, **Stop deviation**, **Auto-stop** (event), **Reset stop learning** — [details](docs/auto-stop.md#entities) |
| Beans and recipes | **Bean**, **Recipe** (selects; the *Brew profile* select also lists the [pour-over profiles](#pour-over-profiles)), **Grind setting** (number), **Dose** (number: used when no dose was weighed) — [recipes](#recipes) |
| Pump control | **Brew profile**, **Pump throttle** (mode select), **Target shot time**, **Pump minimum**, **Standard pump power**, **Allongé flow target**, **Flow at 100 %**, **Pump throttle learning**, **Predicted shot time**, **Last pump power**, **Pump power exponent**, **Pump throttle learning samples**, **Reset pump throttle learning**, **Pump throttle** (event) — [details](docs/pump-control.md#entities) |

The brew entities keep their values while the scale is off.

## Brew recording

The station records each brew automatically, following the **scale's own timer** (or a timer entity in basic mode): a brew starts when the timer starts and ends when it stops, plus a short capture tail (`tail_seconds`, default 3 s). You can also start and end a brew with the station's **Brew** switch, see [Brew switch](#brew-switch).

- Runs shorter than 5 s or with less than 5 g yield are discarded.
- **Dose** = the last stable weight between 12 and 25 g (stable within ±0.3 g for at least 3 s) within 30 minutes before the brew: tare the dosing cup or portafilter, add the beans, then brew. Each weighed dose is used for one saved brew only. Without a weighed dose the brew uses the dose set in the number *Dose* (see [Recipes](#recipes)), if any.
- **Yield** = the last weight recorded; lifting the cup after the stop does not count. **Ratio** = yield / dose.
- Without the auto-stop, stop the timer once the drips are in: the paused scale sends no weight.
- Bluetooth drops, a Home Assistant restart mid-brew and pause/resume (e.g. pour-over, within 5 minutes) do not split a brew. Exception: basic mode, brew started by the timer entity, see [Limitations](#limitations).
- The last 20 brews, including their flow profiles, are stored in Home Assistant. Each gets shot metrics: `first_drop`, `peak_flow`, `mean_flow`, `flow_cv`.

All rules and stored fields: [Brew detection and brew data](docs/brews.md).

## Brew switch

Every station has a switch **Brew** (`switch.kitchen_brew`) that is on while a brew runs, however it was started. Turn it on to start a brew from Home Assistant (the machine switch is turned on too, if one is set up); turn it off to end the brew like a stop. The auto-stop turns it off by itself at the target. It is also the way to record brews with a scale that has no timer. The scale has to be connected and deliver a weight: otherwise turning the switch on fails with an error, the switch stays off and the machine is not turned on. If the machine switch cannot be turned on, it is turned off again; if a brew started with the switch ends without the auto-stop cutting it, the machine is turned off too. The brew card has the same control as a button. A button **Tare** on the station tares the scale when the scale can do it. Details: [Brew switch](docs/brews.md#brew-switch).

## Brew card

The integration ships a Lovelace card and registers it as a dashboard resource automatically (storage mode). It plots the **flow rate** of a brew over time, with the weight as a second curve, and lets you browse the stored brews — with the arrow buttons or, on touch devices, by swiping (to the right for older brews, to the left for newer ones).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-dark.png">
  <img alt="Brew card showing a real espresso: 16.0 g dose, 48.5 g yield (target 48.0 g from the profile), ratio 1:3.03, 17.7 s shot time, with the recipe chip, the Start brew button, bean, grind setting, pump profile Turbo, shot metrics and the smoothed flow line" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/brew-card-light.png" width="100%">
</picture>

<sub>A real brew recorded by the integration with the auto-stop: 16.0 g dose, 48.5 g yield (target 48.0 g from the profile), 17.7 s shot time (pump on to off).</sub>

```yaml
type: custom:coffee-assistant-brew-card
device_id: <your scale's device id>   # optional with a single scale
title: Espresso                       # optional
chart_height: fill                    # optional: pixels (100–2000) or fill
expand_when_active: true              # optional: full screen while ready or brewing
flow_smoothing: 3                     # optional: seconds (0–10), 0 = raw scale flow
```

- **Live:** as soon as a brew starts, the card switches to it and shows time, flow and weight in large figures, with the auto-stop target under the weight.
- **Ready:** while **Prepare brew** is on and no brew runs, the card shows empty axes, the weighed dose and the target the next brew would get.
- **Full screen** (`expand_when_active: true`): the card covers the dashboard view while ready or brewing and shrinks back when the brew is saved.
- **Stored brews:** a calm smoothed flow line, bean and metrics, the target, the brew's recipe as a chip next to the title, **replay** in real time, and **delete** (with a confirmation in the card).
- **Pump control:** the commanded pump power as a band under the chart (with a *Pump power* entity; dashed when only observed), and its value where you point when the pump was controlled.
- **Profile preview**, **bean select** and **recipe select:** tile features for the *Brew profile* select, see [below](#profile-preview).
- **Profile editor:** a second card, see [Profile editor](#profile-editor).

Dashboards in YAML mode need the resource by hand, with the integration's version as `?v=` (change it with every update so that browsers load the new card):

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.0.0b1
      type: module
```

All options and views: [Brew card](docs/card.md). The card also guides a [pour-over](#pour-over).

### Profile preview

A tile feature for the *Brew profile* select. Under the select's dropdown it draws the selected profile: the pump power of each phase, what ends each phase (weight, time, flow) above the graph and the phase names below it. For *Target time* it shows the target shot time and for *Standard* the Standard pump power instead, each with − and + buttons. Under every profile a **Brew Ratio** row sets the target ratio — except for a profile whose last phase ends the shot (see [Auto-stop](#auto-stop)): then a row shows its target, e.g. *Target 1 : 2.7 (from profile)*, read-only until a recipe of the profile is chosen and the exit is adjustable in it (then it has − and +, see [Recipes with your own profiles](#recipes-with-your-own-profiles)) — and except for your own profile without such an exit: it is stopped by hand, and a read-only row shows *Manual*. Values of your own profile marked *adjustable in recipe* get their own − / + rows under the preview.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-dark.png">
  <img alt="Recipe tile for the Brew profile select with the profile preview: Blooming - fill at full power until 1.5 g or 12 s, bloom with the pump off for 30 s, then a flow phase at 2.2 g/s until the target weight; Brew Ratio 1 : 2.7" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-preview-light.png" width="480">
</picture>

<sub>The built-in profile Blooming with a target ratio of 1 : 2.7 (43.2 g for a 16 g dose).</sub>

The second tile feature, **bean select**, puts the station's *Bean* select into the same tile as a dropdown with a coffee icon, above the profile's own dropdown. It looks and works like Home Assistant's *Select options* feature; choosing a bean also selects its pump profile and ratio (see [Bean profiles](#bean-profiles); with a pour-over profile chosen only the bean, see [Pour-over recipes](#pour-over-recipes)), and the tile shows the new profile right away; during a running brew the new profile applies from the next brew. It finds the bean of the same station by itself; `entity:` (YAML only, the feature has no editor) sets another select. Without bean profiles it stays hidden and appears with the first bean.

The third, **recipe select**, adds the scale's *Recipe* as the first row, with a ⋮ menu for saving, renaming and deleting recipes — see [Recipes](#recipes).

The fourth, **grind select** (`custom:coffee-assistant-grind-select`), adds the station's *Grind setting* as the last row, under the preview, with − and +; a row *Dose* follows under it (same feature).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-dark.png">
  <img alt="Recipe tile for the Brew profile select with all five features: the recipe Tres Potros Turbo with its menu button, the bean 19grams Tres Potros, the pump profile Turbo, its preview (full power until the target 1 : 3 or 30 s), the read-only row Target 1 : 3 (from profile), grind setting 17 and dose 16.0 g" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-tile-light.png" width="480">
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
  - type: select-options
  - type: custom:coffee-assistant-profile-preview
  - type: custom:coffee-assistant-grind-select
grid_options:
  columns: full
  rows: auto   # sections view: lets the card grow with the preview
```

In a sections view the card needs `rows: auto`, otherwise the preview overlaps the next card.

A recipe is a bean, a pump profile with its settings, a brew ratio, a grind setting and a dose (see [Recipes](#recipes)); the tile chooses and shows them. The course of a profile itself is set in the [profile editor](#profile-editor). The three `none` actions keep the tile from opening more-info; the *Select options* feature keeps the pump profile dropdown in the tile.

### Profile editor

A card to create and change pump profiles and [pour-over profiles](#pour-over-profiles) without JSON. Pick a profile at the top (the pump profiles and the pour-over profiles are listed in groups, each profile marked with its kind); **New** asks which kind you want. The rest of this paragraph is about pump profiles; a pour-over profile has its own form (name, ratio, temperature, target time, and the pours with start, share of the final water in percent and an optional pace range, with a water-over-time preview) that is described in [Brew card → Profile editor](docs/card.md#profile-editor-card). Pick a pump profile at the top; below the preview of its pump course each phase is a card — open one to set its pump (*Power* in %, *Flow* in g/s or *Pause*), transition, maximum duration and exit conditions (weight, flow or ratio). Drag phases by their handle (or use the arrow keys or the up and down buttons) to reorder them; tap a phase in the preview to open it. Problems are shown at the field and nothing is saved while any remain. Built-in profiles are read-only: **Duplicate** makes an editable copy (not for *Target time*); the copy of a built-in gets *Ratio ≥ <the ratio the built-in would stop at if chosen now>* (the active profile: the ratio in use; another: recipe, bean or Brew Ratio) in its last phase, so it stops at that ratio by itself. **New** starts an empty own profile; it can be saved once it has a phase. **Delete** asks first, and a profile a recipe uses cannot be deleted; choosing another profile with unsaved changes asks whether to discard them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Blooming (copy): the preview of its pump course with the phases Fill, Bloom and Flow, the collapsed phases Fill and Bloom, and the open phase Flow with pump Flow 2.2 g/s, a linear transition of 5 s, a maximum duration of 120 s and the exit condition Ratio ≥ 2.7, adjustable in recipe, which ends the shot" src="https://raw.githubusercontent.com/radecke/ha-coffee-assistant/main/docs/profile-editor-light.png" width="100%">
</picture>

<sub>The copy that **Duplicate** makes of the built-in Blooming, with *Ratio ≥ 2.7* added to its last phase (the bean's ratio for Blooming on a real station); the last phase is open.</sub>

```yaml
type: custom:coffee-assistant-profile-editor
entity: select.<your scale>_pump_profile   # optional with a single scale
grid_options:
  columns: full
  rows: auto
```

All details: [Brew card → Profile editor](docs/card.md#profile-editor-card).

## Auto-stop

Set a **target ratio** (e.g. 2.5, yield ÷ dose) and choose a **machine switch** (Configure → Brew detection and machine switch → *Machine switch*: the switch that powers the machine or its pump, usually the machine's smart plug; turning it off must stop the pump at once). While a brew runs, the integration turns that switch off early enough that the weight in the cup **after the dripping has settled** lands on the target. Without a machine switch the feature is off. The target is ratio × dose: the weighed dose, else the [set dose](#recipes) (number *Dose*) for a brew that starts with *Prepare brew* on. For a fixed target in grams, use a pump profile whose last phase has a *weight ≥* exit (below); there is no separate target yield.

**No target.** With a machine switch set, a brew for which no target can be found — no dose for the ratio (or ratio 0) and no *weight ≥* exit — is **not stopped**: the card shows "no target", the brew stores `target_source: none`, and the event entity **Auto-stop** fires `no_target` once for that brew. A profile you stop by hand on purpose (an own profile without an exit in its last phase) is not reported.

**Target from the pump profile.** If the last phase of the active pump profile has an exit *weight ≥* or *ratio ≥* (e.g. *ratio ≥ 2.7*), that exit is the target instead of the target ratio: the shot is stopped there, predictively as always. With both, the one reached first wins; a ratio exit needs the dose (without one there is no target). The Brew Ratio, the bean's ratio and a recipe's ratio do not apply to such a profile. Details: [Auto-stop → Target from the pump profile](docs/auto-stop.md#target-from-the-pump-profile).

**How it works, briefly.** After the switch goes off the weight still rises (switching delay, pump, drips). The overshoot is modelled as `c + tau × flow at the cut` and learned from every saved shot (recursive least squares; roughly the last 14 shots count). The scale's timer keeps running after the cut until the weight is calm plus `tail_seconds`, so the saved yield includes the drips; the brew time ends at the cut. Broken weight samples, lifted cups and unclear shots are not learned. Deleting a brew takes its sample out of the learning again.

**Machine switch delay.** Each cut measures how long the switch takes to report `off`, and the learning is corrected for it. A switch that does not report `off` within 5 s three times in a row raises a repair issue.

**Failed switch-off.** If the switch cannot be turned off (call failed or did not answer within 5 s, switch missing or unavailable), the cut is retried for 2 minutes, and at once when the switch comes back; a reload or restart in between does not end the retries. A repair issue appears with the first failed attempt.

**Cup not tared.** A weight more than 5 g above the target that was never below it in this brew is not cut (a full, untared cup would be stopped at once otherwise); the event `cut_skipped` reports it once per brew.

Every step is reported on the event entity **Auto-stop**: `cut`, `switch_failed`, `cut_failed`, `no_target`, `cut_skipped`, then how it ended (`learned` or a reason).

### Notify on a failed cut

The repair issue shows up in the settings, which nobody watches mid-shot. Example, also for the brews the auto-stop does not stop (no target, cup not tared):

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

`no_target` fires for every brew without a target while a machine switch is set, flushes and rinses included (they have no dose). Its attribute `prepared` says whether *Prepare brew* was on when that brew started on the scale (kept for the brew across a reload or restart); the second condition uses it. Without a *Prepare brew* automation, remove that condition to be told about every brew without a target.

The model, every attribute, the retry timing, late cuts after a Bluetooth gap and the repair issues: [Auto-stop](docs/auto-stop.md).

## Bean profiles

Under **Configure → Add / Edit / Delete bean profile** each coffee gets a name, a target ratio and optionally a note, a target shot time (pump throttle) and a pump profile. The select **Bean** picks the active one:

- **A bean remembers its pump profile**. Choose a pump profile while a bean is active and it becomes that bean's profile; choosing the bean later selects it again. A bean without a profile leaves the active profile as it is.
- **One target ratio per bean and pump profile**, e.g. Pacandé with *Standard* 1 : 2.7 and with *Allongé* 1 : 5. Choosing a bean or a profile loads the matching ratio; changing the target ratio stores it for the active bean and profile (not while a recipe is chosen, see [Recipes](#recipes)). A profile the bean has no ratio for yet starts with the bean's current ratio. This holds for the **built-in** profiles: your own profiles either end the shot by their last phase or are stopped by hand, see [Auto-stop](#auto-stop); they get no ratio from the bean and none is remembered for them. The ratio in the bean form belongs to the profile chosen in that form. Existing beans are taken over unchanged.
- **During a brew** the running shot keeps its target: a bean or profile chosen meanwhile applies from the next brew. A target ratio set by hand applies at once.
- The active bean is kept across restarts.
- As soon as there is a bean profile, one is always active: the first one you add becomes active, and if the active one is deleted the newest remaining one (the one created last; editing does not move a profile) takes over — its ratio becomes the target (during a brew only once that brew has ended, see below; the brew keeps the bean it started with). After deleting the last profile no bean is active and the target ratio stays; `none` is offered only while there are no profiles.
- If no active bean is stored (e.g. after an update) the newest one becomes active at startup; otherwise a restart keeps the stored target ratio, also one set by hand.
- Every saved brew stores the bean's name (`bean`, or null). Renaming or deleting a profile does not change brews saved before.

Beans can also be added and deleted from a dashboard with the services [`add_bean` and `delete_bean`](#services), e.g. a text helper for the name and two buttons. When a button is pressed on a dashboard, a service error (empty or taken name) shows up as a notification in the frontend.

```yaml
# Helper: input_text.new_bean, max length 60 (Settings → Devices & services → Helpers)
script:
  add_bean:
    alias: Add bean
    sequence:
      - action: coffee_assistant.add_bean   # ratio: the current target ratio; empty/taken names are rejected with a message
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

A recipe is a named set of a **bean**, a **pump profile**, a **brew ratio**, the **settings of that profile**, and, when set, a **grind setting** and a **dose**. The profile settings are: *Standard pump power* for Standard; *Target shot time* for Target time; *Allongé flow target* for Allongé; for your own profiles the values you made adjustable in the [profile editor](#profile-editor) (see [below](#recipes-with-your-own-profiles)). Other profiles have no settings of their own, so their recipes store bean, profile, ratio (plus grind setting and dose, when set). Your own profiles have no ratio: one whose last phase ends the shot (an exit *weight ≥* or *ratio ≥*, see [Auto-stop](#auto-stop)) stops there, one without such an exit is stopped by hand. Their recipes keep the current ratio stored but ignore it; the exit is a setting if you make it adjustable in recipe.

- **Choose a recipe** with the select **Recipe** (or the recipe row in the recipe tile): the bean is selected first (with its own profile and ratio, as when you pick the bean), then the recipe's pump profile, then its ratio and settings (no ratio for your own profiles — their last phase ends the shot, or they are stopped by hand: the recipe's stored ratio is ignored then). During a brew the running shot keeps its target; the recipe's ratio applies from the next brew, like a bean's.
- **Modified.** Change the bean, the profile, the ratio or one of the recipe's settings (for *Target time* recipes: the target shot time) by hand and the recipe shows **modified** (the select's attribute `modified`; `modified_fields` names what differs). In the recipe tile the changed bean, ratio, target shot time or Standard pump power is marked. A recipe never changes by itself.
- **Save** stores the current settings in the chosen recipe; **Save as new recipe…** asks for a name (suggested: bean and pump profile, e.g. *Pacandé Caicedonia Blooming*; numbered *(2)* when taken; a long bean name is shortened to fit 60 characters), lists the values it takes over and makes the new recipe the chosen one; **Discard changes** sets the chosen recipe again; **Rename…**; **Delete…** asks first and leaves the current settings as they are. The same actions are available as [services](#services).
- **No recipe** ("—"): no recipe is applied; the beans and the pump profile settings work as without recipes. Choosing "—" does **not** reset anything: the target ratio and the profile settings keep the values the last recipe (or you) set. If you never use recipes, nothing changes at all.
- **Beans with recipes.** A recipe's own profile, ratio and settings are not stored in the bean. A ratio you change by hand while a recipe is chosen is a live value, like the grind setting: the recipe shows **modified**, *Save* takes it over, choosing the recipe again discards it, and the bean's remembered ratio stays as it is. The target shot time works the same way for a recipe that stores one (profile *Target time*). With any other recipe a changed target shot time applies to the next shots, but the recipe does not show it as modified, *Save* does not store it, and it is gone after choosing a recipe again or a restart. Choosing a recipe selects its bean like picking the bean by hand, though: a bean that has no ratio yet for its own pump profile remembers the ratio it gets then.
- **Target shot time.** The *Target shot time* number shows the value the next shot gets. While a recipe that stores a target shot time is chosen (profile *Target time*), that is the recipe's value (the recipe sets it), not a bean's own target shot time. With any other recipe or none, a bean's own target shot time applies as before. Changed without a recipe, the new value becomes the active bean's own target shot time (without a bean: the global one). *Save* stores the target shot time the next shot would get (a bean's own, if it has one) and also sets the *Target shot time* entity to that value, so saving never changes the next shot. That value stays on the entity after choosing "—", like every value a recipe set.
- A bean or an imported pump profile that a recipe uses cannot be deleted; the error names the recipes.
- Every saved brew stores the name of the recipe chosen at its start (`recipe`, or null).
- **Grind setting**. The number *Grind setting* holds your grinder's current setting; you can set it with or without a recipe (in the recipe tile: the feature *Grind setting*, a row with − and + under the profile preview). On a new installation it has no value (state `unknown`, the tile shows "—"); from "—" the first + sets the range's minimum (− does nothing there), from there one step at a time; + stops at the maximum, and − at the minimum clears the value again ("—"). Range and step are set in the options (*Grind setting range*); the state shows as many decimals as the step (step 1: `14`, step 0.5: `14.5`). A recipe stores the grind setting like its other values: choosing it sets the number, a different number shows the recipe **modified** (and marks the row), *Save* and *Save as new recipe…* take it over (the dialog lists it). A recipe without a grind setting (saved while none was set) means "not set": choosing it clears the number (`unknown`, the tile shows "—"); any grind setting set then shows the recipe **modified**, and *Save* takes it over. No recipe ("—") leaves the number as it is. A value outside a new range (in the number or in a recipe) is **kept, not changed**: the number shows it with the attribute `in_range: false`, the tile shows it in the warning colour, and the first step towards the range lands on its edge. Every brew stores the grind setting of its start (`grind`; nothing when not set), and the brew card shows it after the bean.
- **Dose**. For brewing **without weighing the beans on the scale**: the number *Dose* is the dose a brew uses when no dose was weighed. A weighed dose always wins. A weighing that is not recognised — outside the dose range of the options, or longer ago than the lookback time — counts as no weighed dose, so the set dose is used then. It works like the grind setting: set it with or without a recipe (row *Dose* under *Grind setting* in the recipe tile, steps of 0.5 g), stored in recipes (choosing a recipe sets it, one without a dose clears it, a different value shows the recipe **modified**, *Save* and *Save as new recipe…* take it over). Until set it has no value (`unknown`, the tile shows "—"); from "—" the first + starts at the dose of your last brew (rounded to 0.5 g, within the range; without one at the minimum; the number's attribute `first_step` shows that value), − does nothing there. To **clear** it, press − at the minimum (the same clears the grind setting), or call `coffee_assistant.clear_value`. Its range is the dose range of the brew detection options; a value outside it is kept (`in_range: false`). Order for the auto-stop target, the live view and the saved brew: the weighed dose, else the set dose (taken at the brew's start), else none (no target). The set dose counts only for a brew that starts like a coffee brew: *Prepare brew* is on when the brew starts on the scale (timer start). It is the same switch that lets pump profiles run, but a profile checks it when the pump relay goes on; normally both see the same state, since the switch stays on until the brew ends. The answer is kept for that brew, also across a reload, a restart or a connection drop. A flush or rinse without it gets no dose: no ratio target from the set dose, nothing added to *Coffee ground total*; the number keeps its value. A brew without a weighed dose saves the set dose as its dose and computes its ratio from it, shown like any other dose; a dose corrected by hand stays.

Recipes are kept per scale across restarts.

A recipe can also use a [pour-over profile](#pour-over-profiles) instead of a pump profile: it then stores the bean, the grind setting, the dose and, when changed, the ratio and the temperature for the pour-over (see [Pour-over recipes](#pour-over-recipes)).

### Recipes with your own profiles

In the [profile editor](#profile-editor), switch on **adjustable in recipe** next to a phase's pump power or flow, its maximum duration or an exit value of your own profile. Such a value has no entity of its own; the profile's definition holds it:

- **Save** and **Save as new recipe…** store the value the profile runs with now (the definition's, or the chosen recipe's, see next point). The dialog lists it as "phase · value".
- **Choosing the recipe** runs the profile with the recipe's values instead of the definition's, and the profile preview shows them; the definition itself is not changed (the profile editor shows the recipe's value under the field). Several recipes can use the same profile with different values. Importing the profile again over itself counts like a save in the editor.
- **Modified.** Change such a value in the profile editor and save the profile: from then on the new value runs, and the chosen recipe shows **modified** until you save the recipe (it takes the new value) or choose it again (back to the recipe's value).
- Moving phases keeps each value with its phase. Switching a value off, removing its phase or exit, or changing the pump between power and flow takes it out of the profile; recipes keep their stored value, which is ignored from then on.
- **Adjusting in the recipe tile.** With a recipe of the active own profile chosen, each such value has a row with − and + under the profile preview (the exit that ends the shot is the *Target* row). A change marks the row and the recipe as **modified** and counts from the next brew on (a brew that is running keeps its values); *Save* stores it in the recipe, choosing the recipe again discards it. Limits are those of the profile editor (flow at least 0.1, duration at least 0.5). Without a chosen recipe the rows only show the values. Built-in profiles have none.
- With no recipe chosen the profile runs as defined.

## Pour-over

A **pour-over recipe** guides a hand pour (V60 or similar) on the scale: it finds the dose (or starts from a scale at 0 g), starts the clock with your first pour (or, when you start the scale's timer, gives you a 5-second countdown first: the clock starts when it ends, or earlier with your first pour), and shows the weight poured against the plan, the next target and the time to the next pour, with a chart of the target ramps and your pace. When you are done, the brew is stored like any other.

A pour-over recipe is built like an espresso recipe: a **bean**, a **grind setting**, a **dose** and a **brew profile**. For pour-over the brew profile is a **pour-over profile** instead of a pump profile. It describes the pours; the **ratio** and the **water temperature** are its defaults, and a recipe can set its own values for them. Pour-over recipes live in the same **Recipe** select as your espresso recipes.

**Pour-over never touches the machine.** No machine switch and no pump is ever switched, and there is no auto-stop: the integration guides and records, you decide when to stop. While a pour-over profile is chosen, the espresso settings (target ratio, target shot time, pump profile, standard pump power) behave as with no recipe.

### Pour-over profiles

A pour-over profile has a name, one to ten **pours**, a default **ratio** (1 : 10 to 1 : 20, steps of 0.5), a default **water temperature** (70 to 100 °C, steps of 1) and a **target time** (from – to). Each pour has a **start** (the first pour starts at 0:00, each later one later than the one before), a **share of the final water** and, optionally, a **pace range** (slowest and fastest, in g/s). The pace range is not a verdict on how you pour: it sets the slope of the target ramp that the chart draws for the pour.

- **The final water is the dose times the ratio.** A pour's target is its share of the final water: with a first share of 20 %, a dose of 15 g and a ratio of 1 : 15 (225 g of water) the first pour ends at 45 g. The shares rise from pour to pour, and the **last pour is always 100 %** (end = dose × ratio). The same profile therefore fits any dose and any ratio.
- **Built-in profiles.** Two profiles by Lance Hedrick ship with the integration. They are read-only; *Duplicate* in the [profile editor](#profile-editor) makes an editable copy.

  | Profile | Ratio | Water temperature | Target time | Pours (share of the final water) |
  |---|---|---|---|---|
  | **One and Done** | 1 : 15 | 93 °C | 2:00 – 2:30 | 0:00 to 20 % (5–10 g/s) · 0:30 to 40 % (5–10 g/s) · 1:00 to 100 % (9–10 g/s) |
  | **Two and Done** | 1 : 15 | 87 °C | 2:00 – 2:10 | 0:00 to 20 % (4–6 g/s) · 0:20 to 34.4 % · 0:40 to 45.6 % · 1:00 to 100 % |

  Example at 15 g and 1 : 15 (225 g of water): One and Done pours 45 g, 90 g, then to 225 g. Two and Done at 30 g and 1 : 15 (450 g): 90 g, 155 g, 205 g, then to 450 g. Source: Lance Hedrick's recipes "One and Done" and "Two and Done". The temperature is shown for you to heat the water; the integration does not control it.
- **Create your own** in the [profile editor](#profile-editor): *New* asks whether it is a pump profile or a pour-over profile (the kind cannot be changed afterwards). The editor shows the shares in percent with the grams for a dose you pick, and a preview of the water over time. The last pour's share is fixed at 100 %.
- **Choose a profile** with the *Brew profile* select, which lists the pour-over profiles after the pump profiles. Its attribute `method` says `pourover` or `espresso`. A profile that a recipe uses cannot be deleted; the error names the recipes.

<!-- screenshot: profile editor with a pour-over profile open (pours with start, share in % and grams for a chosen dose, ratio, temperature, target time, water-over-time preview), light and dark, like docs/profile-editor-*.png -->
<!-- screenshot: recipe tile with a pour-over profile chosen (profile preview, ratio and temperature rows, grind setting, dose, hint line), light and dark, like docs/profile-tile-*.png -->

### Pour-over recipes

- **Choosing a pour-over profile or a recipe for one** makes the next brew a pour-over. The recipe's bean is applied as with any recipe; the pump profile, the brew ratio and the other espresso settings stay as they are. Likewise, choosing a bean while a pour-over profile is the brew profile sets only the bean, not its pump profile or ratio. The *Recipe* select has the attribute `method` too (`pourover` for a recipe whose profile is a pour-over profile, `espresso` otherwise, none without a recipe).
- **A recipe stores** the bean, the grind setting (when set), the dose (when set) and the pour-over profile, like an espresso recipe. **Ratio** and **temperature** are stored only when you changed them for this recipe; otherwise the recipe follows the profile's defaults (and a later change of the profile's defaults reaches it).
- **Adjusting.** In the recipe tile the pour-over profile shows its preview, plus **Ratio** and **Temperature** rows, then the grind setting and the dose as for espresso, and a line with the final water, the target time and the profile's defaults. The rows have − and + only while a recipe of this profile is chosen; otherwise they show the values the profile runs with. A change applies at once, marks the recipe **modified** and is kept by *Save*. Changing the ratio changes the final water and with it every target. See [Recipe select](docs/card.md#recipe-select-tile-feature).
- **Choosing a different profile drops the values you changed by hand**; the new profile brings its own defaults. Values stored in a recipe apply again whenever that recipe's profile is chosen.
- **Save, Save as new, Rename, Delete** and the [services](#services) work as for espresso recipes. There are no built-in recipes; the built-in pour-over profiles take their place.

### How a pour-over brew goes

1. **Choose the profile or the recipe** (see above). The [brew card](docs/card.md#pour-over-guidance) names the kind of coffee once the brew is ready.
2. **Turn on *Prepare brew*** (like for espresso) **or start the scale's timer**: starting the timer with a pour-over profile chosen turns *Prepare brew* on and starts a 5-second countdown (step 4); stopping or resetting it before the first pour turns *Prepare brew* off again. The card shows the pours and waits. It is optional when you weigh the coffee in the filter on the scale; it is needed to start from a scale at 0 g (below). It goes off by itself when the brew ends.
3. **Dose the coffee,** in one of two ways:
   - **Weigh it in the filter on the scale.** A weight that stays steady (within 0.5 g for 2 seconds) between half and double the reference dose counts as the dose. The reference dose is the recipe's dose (the *Dose* setting), or the middle of the dose range of the options when none is set. A weight outside that range is not taken as a dose. The targets are worked out from the dose. A small top-up of coffee afterwards stays coffee and raises the dose; a larger portion counts as the first pour (see step 4). Once you have started the scale's timer every gain is water, so **weigh the dose before you start the timer** (see step 4). If you tare the scale after dosing, the dose is remembered (for a few minutes) and the water is counted from 0 g.
   - **Weigh it beforehand, then tare the dripper with the coffee in it.** With *Prepare brew* on, a scale resting at about 0 g (within 1 g for 2 seconds) is a start point too, and so is a scale you tare while a steady weight is on it (the dripper with the coffee you weighed beforehand, even if it is outside the dose range): the first pour right after the tare starts the brew. The dose is then the one seen before the tare, otherwise the *Dose* number (see *No dose, no guidance* below). The targets always refer to the water poured from the start point on. Without *Prepare brew*, a scale at 0 g starts nothing, so filling a tared cup or rinsing the filter is not taken for a brew; a tare right after a dose the integration saw on the scale needs no switch.

   Lifting the dripper off (the weight goes clearly below 0 g), a weight outside the dose range or a long wait forgets the dose.

   **No dose, no guidance.** A dose is known when you weighed it in the filter, when it is remembered after a tare, or when the *Dose* number (or the recipe's dose) is set. While none is known the card shows a hint instead of the plan and the chart. Starting the scale's timer then starts no countdown, pouring starts no brew and nothing is counted; the *Brew* switch refuses to start and says why. Weigh the coffee into the filter or set the dose and the guidance starts.
4. **Start pouring.** The brew starts with a pour that goes on: the weight rises steadily for about 2.5 seconds. With a dose known (see step 3), a gain that holds counts as water and starts the brew, also without the scale's timer: a bloom poured and left standing is the first pour. Only while no dose is known can a jump that stands be coffee going into the filter. The time counts from the moment the weight started to rise, so the wait costs no accuracy. For each pour the card shows the pour number, the target weight, how far you are from it and the time to the next pour; the chart shows your pace against the profile's range. This guidance appears about 2.5 seconds after you start pouring, when the brew is recognised; the curve on the chart is drawn from the first pour on. The last pour has no next pour: its target is the end weight, let the water run through.

   **With the scale's timer: a 5-second countdown.** If you started the scale's timer, the card counts down 5 seconds first (the time reads −0:04, −0:03 …, with an empty phase before 0:00 in the chart), then the brew time begins at 0:00, **also if you have not poured yet**: pour 1 is then due, and the card shows how far you are behind the plan ("n g behind plan") until the water comes. The clock therefore starts with the end of the countdown, and the later pours are due by that clock. Start pouring during the countdown and it ends there: a gain of at least 3 g that holds for a second starts the brew, and the brew time begins where the weight left its level, so no water is lost. A weight that jumps and comes back (the knock of the timer button on the scale, a tap on the dripper) is no gain at all: it neither ends the countdown nor counts as water. From the timer start on, **every gain in weight counts as water**, in the countdown and after it: a quick jump, the dripper, the cup or more coffee put on the scale are not told apart from water. So **weigh the dose before you start the timer.** Stopping or resetting the timer during the countdown ends it like a stop before the first pour. A brew into which no water ever came is not stored and not counted; a timer that nobody stops ends the brew after 5 minutes if less than 5 g of water has come.

5. **End it.** Tap **Done** on the card, turn the **Brew** switch off, or stop the scale's timer. The brew is stored and shown in the history on the card, and *Prepare brew* goes off. Stopping the scale's timer ends the brew: a scale whose automatic timing stops the timer on its own (for example during the pause after the bloom) may therefore end the brew early; turn that off on the scale if you see it.

The next pour is announced **by time**, not by weight: it is due at the start time the profile gives, wherever you are with the water. A pour that goes over its target is shown as over target; the targets of the later pours do not move and the end weight stays fixed.

**Scaling to your dose.** Every target is the pour's share times the final water, and the final water is *measured dose × ratio* (the recipe's ratio, else the profile's). So 18 g of coffee at 1 : 15 gives 270 g of final water, and a pour at 45 % ends at 121.5 g. If no dose was weighed (for example when you start with the **Brew** switch), the *Dose* number is used.

**Ending and what is stored.**

- Turning the **Brew** switch on starts the brew at once (the clock starts now) instead of waiting for the first pour; turning it off ends it. Neither touches the machine.
- The pouring counts as ended when you are in the last pour, the water has stopped and you are within 3 g of the final water; the card then shows *Let it drain*. A pause further below the final water is just a pause.
- A single weight sample that drops and comes back is a measurement glitch and counts neither as a tare nor as water; a drop that stays is taken as a tare (or as something taken off the scale) and the water stays continuous.
- A brew also ends when the scale was out of reach for a minute, or after an hour (a forgotten run).
- A run shorter than 5 seconds, or with less than 5 g of water, is not stored; the card says so once.
- A stored pour-over brew counts in the brew count and in the coffee total like an espresso. Its *yield* is the water poured, its *ratio* water per gram of coffee and its *duration* the total time. It names the recipe (if one was chosen) and the profile. The card shows the total time and a chart with the curves, the target ramps and each pour's pace range. Fields: [Stored brew](docs/brews.md#stored-pour-over-brew).
- Works in [basic mode](docs/brews.md#basic-mode) too. Without a flow sensor the flow is derived from the weight.

### Going back to an earlier version

Neither older version knows pour-over profiles: a recipe that uses one shows up as an espresso recipe with a missing pump profile (choosing it applies only bean, grind setting and dose), and the ratio and temperature you changed on it are lost. **Delete such recipes before going back** if you do not want them in the older version's list. Make a backup first. Stored pour-over brews stay in the brew list. Details: [Upgrading](docs/upgrading.md#going-back-from-110b2).

- **To 1.1.0b1** (pre-release): its built-in pour-over recipes are back; no pour-over is active until you choose one. The file with your pour-over profiles is not read (and not deleted).
- **To 1.0.x:** pour-over is unknown.

## Pump profiles and pump throttle (experimental)

**Status: experimental, untuned.** Needs hardware most machines do not have. No profile has been run on a real machine yet; all built-in values are starting points. Try everything in `observe` first.

**What you need:** the auto-stop's **machine switch** is the relay that starts and stops the pump (shot time 0 = its `off → on`; the station's Brew switch turns it on), and a **number entity that sets the pump power**, chosen as *Pump power* in the options (e.g. an ESPHome phase-angle or pulse-skip dimmer in the pump circuit; powers are in % of its maximum). The pump must fall back to full power **on its own** when Home Assistant or the connection is gone. In `throttle` mode the integration sets it to its maximum at every shot start and end and remembers a pump it left low, but it cannot guarantee it.

**Mode** (select *Pump throttle*, applies to every profile): `off` – nothing runs, the pump is untouched; `observe` (default) – a dry run: computed and stored with the brew, the pump is never written; `throttle` – the pump power is set.

**Brew profile** (select): the profile for the next shot.

Powers in the table are profile % (0 % = the pump minimum, see below).

| Profile | Shape (untuned starting values) |
|---|---|
| `standard` — Standard | The *Standard pump power* for the whole shot (default 100 %: as without profiles) |
| `soft_preinfusion` — Soft preinfusion | 40 % until 2 g in the cup or 15 s, then a 4 s ramp to 100 % |
| `blooming` — Blooming | 100 % until the first drops or 12 s, pump off for 30 s, 5 s ramp into a flow target of 2.2 g/s |
| `allonge` — Allongé | 100 % until the first drops or 12 s, then the *Allongé flow target* (default 4.5 g/s; coarse grind, ~1:5) |
| `lever` — Lever approximation | 100 % until 4 g (at most 20 s), hold 8 s, then a 20 s decline to 60 % |
| `target_time` — Target time | 100 %, plus the **pump throttle** below |

Built-in profiles are stored, selected and exported by their id and shown in Home Assistant's language. Imported profiles keep their label.

The auto-stop still ends the shot; a profile only shapes the pump power on the way. An exit *weight ≥* or *ratio ≥* in a profile's **last** phase is the auto-stop's target instead of the Brew Ratio (none of the built-ins has one). An **own** profile without such an exit is **stopped by hand**: no auto-stop target, no Brew Ratio, the recipe tile shows *Manual* — see [Auto-stop](docs/auto-stop.md#own-profiles-without-a-target-stop-by-hand). Built-in profiles stop at the Brew Ratio. Create your own profiles in the [profile editor](#profile-editor), or import them in a subset of the [GaggiMate profile format](https://docs.gaggimate.eu/docs/profiles/) (no pressure targets: there is no pressure sensor) with the [profile services](#services).

**Prepare brew gate.** A profile runs only if the **Prepare brew** switch is **on when the pump relay goes on**; otherwise the shot runs at full power. This keeps flushes, rinsing and cleaning programs at full power. Turn the switch on before the shot, by hand or from an automation (e.g. the one that tares the cup). A skipped profile is shown on the card and stored with the brew (`not_prepared`). Target time does not need the switch.

**Pump throttle (profile *Target time*).** From the first drop + 3 s the throttle predicts when the auto-stop will cut. A shot that would end at least **5 s before the target shot time** (entity *Target shot time*, 10–90 s, default 30, or the bean's own) is slowed down by lowering the pump power so that it ends at the target. It never goes below the *Pump minimum*, and it acts only once that is measured: with the pump minimum at 0 (not measured) mode `throttle` only observes, and a repair issue says so. With *Pump throttle learning* on it learns how your pump responds. A shot it found too fast shows **grind finer** on the card.

**Pump minimum** (setting): the lowest power at which your pump still delivers, measured once (portafilter out, raise the pump power by hand until water comes, enter a few % more as a margin; see [Pump control](docs/pump-control.md#pump-minimum-and-scaled-powers)). Profile powers are **profile %**: 0–100 % is scaled onto the range from the pump minimum to full power (pump minimum 40 %: 0 % → 40 %, 50 % → 70 %), so every value delivers; a **pause** (pump off) is its own kind, not 0 %. At 0 (not measured, the default) profiles act 1:1 and Target time in mode `throttle` only observes (a repair issue says so).

**Flow at 100 %** (setting): measure once how much your pump gives at full power (cup on the scale, pump at 100 %, read the steady flow) and enter it (0 = not measured); the profile previews then draw flow phases at the height they need and the transitions into and out of them. See [Pump control](docs/pump-control.md#how-to-measure-the-flow-at-100-).

For profiles with a pause, turn off the scale's **Auto timer stop** (it may end the brew during the pause); a repair issue tells you when it is on, or when the pump entity cannot go to 0.

Requirements, safety rules, the profile format, the first-drop deadline for "no coffee" automations, the throttle's maths and simulation results, all entities and stored fields: [Pump control](docs/pump-control.md).

## Services

All services except `clear_value` return response data. With a single station it can be omitted (else `entry_id`/`device_id` for the brew services, `config_entry_id` for the others).

| Service | Purpose |
|---|---|
| `coffee_assistant.delete_brew` | Delete a saved brew and take it out of the auto-stop and throttle learning (`brew_id`). Brew count and coffee total stay. |
| `coffee_assistant.learn_stop_from_brew` | Teach the auto-stop from a past brew (`brew_id`, `cut_offset`; optional `target`, `switch_latency`). |
| `coffee_assistant.add_bean` | Add a bean profile (`name`; optional `ratio`, `note`, `shot_time`, `profile`, `activate`). |
| `coffee_assistant.delete_bean` | Delete a bean profile (exactly one of `name`, `bean_id`, `active: true`). |
| `coffee_assistant.import_profile` | Import a pump profile (`profile` as JSON; optional `overwrite`, `activate`). |
| `coffee_assistant.delete_profile` | Delete an imported pump profile (`label`). |
| `coffee_assistant.export_profile` | Return a pump profile's JSON (`label`, default the active one). |
| `coffee_assistant.save_recipe` | Save the current settings in the chosen recipe, or as a new recipe (`name`). |
| `coffee_assistant.rename_recipe` | Rename a recipe (`recipe`, `name`). |
| `coffee_assistant.delete_recipe` | Delete a recipe (`recipe`). |
| `coffee_assistant.clear_value` | Leave the number *Grind setting* or *Dose* without a value (target: entities, a device, an area or a label;). |

Fields, rules and responses: [Services](docs/services.md).

## Events

| Event | Fires |
|---|---|
| `coffee_assistant_brew_completed` (bus event) | When a brew is saved (again with `updated: true` when a resumed brew replaced it). Data: `brew_id`, `start`, `dose`, `yield`, `ratio`, `duration`, `bean`, `recipe`, `method`, `target`, `target_source`, `metrics`, relay timing and pump data — [all fields](docs/brews.md#event-coffee_assistant_brew_completed) |
| **Auto-stop** (event entity) | `cut`, `switch_failed`, `cut_failed`, then `learned`, `outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown` or `delayed_data` — [details](docs/auto-stop.md#event-entity-auto-stop) |
| **Pump throttle** (event entity) | `triggered`, `corrected`, `ended` — [details](docs/pump-control.md#entities) |

Event entities restore their last event after a restart: a state trigger on them needs `not_from: ["unavailable", "unknown"]` (see the [example](#notify-on-a-failed-cut)).

Own frontends can use the [websocket API](docs/brews.md#websocket-api).

## Limitations

- **Basic mode is less precise.** The weight arrives only as often as the weight entity updates, the flow is derived from the weight unless the flow sensor reports mass per second, and the station cannot stop the scale's timer. The auto-stop works, but its timing is less exact than with a scale integration; the card says "Basic mode". A weight sensor that is `unavailable` or `unknown` is never used as a weight. If the timer entity keeps running after the auto-stop, a further shot is only captured once the timer entity went off and on again, or with the Brew switch; as that shot is not recorded, the auto-stop does not stop it either. The same holds when a brew started by the timer entity was ended with the Brew switch while the timer entity keeps running. The state "the timer entity's run belongs to an ended brew" is kept by the station, not by the entity: if you change the timer entity in the options, the new entity counts as that run until it has been `off` once, and if you remove the timer entity the state stays until a timer entity that was `off` once is set again.
- **A weight sensor that only writes a new state when the value changes** (basic mode) sends too few readings for automatic dose detection: set the number *Dose* yourself.
- **Basic mode needs** a weight sensor with device class `weight` and a mass unit (the setup refuses other units), and either a timer entity or the station's Brew switch to start a brew. A flow sensor, a tare button and a timer entity are optional.
- **Two stations with the same pump power entity** both write to that pump; use one pump entity per station. The same holds for two stations that use the same machine switch.
- **Basic mode with a timer entity: a restart in the middle of a brew splits it.** If the brew was started by the timer entity (not by the Brew switch), a reload or restart while it runs saves the part before and the part after as two brews, and the auto-stop does not stop the second part automatically. Brews started with the Brew switch survive a reload or restart. Use the Brew switch for the brews you want protected, or stop the machine by hand if you restart mid-brew.
- A reload of the integration (or a restart) in the middle of a brew gives that brew the bean that is active when it ends, not the one at its start.
- With a scale integration: a reload, restart or connection drop between an auto-stop cut and the timer stop leaves the timer running until it is stopped by hand, and the saved brew time is the full timer time (the cut time is only kept in memory).
- **Pour-over:** the dose is recognised from a steady weight and the start from a rise that goes on (about 2.5 seconds); coffee tipped into the filter more slowly than that, or a kettle that is lifted onto the scale slowly, looks like a pour and starts a brew. With *Prepare brew* on, a scale resting at 0 g starts a brew with the first pour even if no coffee was weighed (the *Dose* number is used then; without one there is no guidance); without it, only a dose the integration saw on the scale (also across a tare) lets the first pour start a brew. These thresholds were chosen without measurements on a real hand pour and may change after testing. There is no auto-stop and no control of the water temperature.
- With bean profiles there is no "no bean" choice; delete all profiles to brew without one.
- The pump throttle only acts after the first drop + 3 s, and the remaining main phase is short: very fast shots stay too fast (marked `unreachable`). Its prediction and controller were developed in simulation; the effect on taste of a throttled shot is not measured.
- Pump profiles are untuned and untested on a machine; they control the pump power only (no pressure, no temperature, no valve). They run only while *Prepare brew* is on at the relay start.
- A scale reading without a usable weight (for example a unit that cannot be converted to grams) gives no auto-stop, no throttle and no pump profile: a running throttle or profile ends with `no_weight`, the pump goes back to full power, and a warning is logged.
- After a Home Assistant or connection stall, the delayed readings (scale integrations only) are put back to within about a second of when the scale took them.
- In the recipe tile, the pump profile dropdown is not marked when it differs from the chosen recipe; the **modified** badge and `modified_fields` still show it. The pump minimum and the Allongé flow target have no control in the tile: change them on their entities.
- The bean select tile feature hosts Home Assistant's own *Select options* feature; should a Home Assistant version no longer provide it, the bean select stays hidden (with a warning in the browser console).

## Troubleshooting

- **The scale is not offered when I add a station.** The option *Scale integration* appears only while a scale integration with the scale interface is loaded (DiFluid Microbalance 1.0.0 or newer). Otherwise use *Entities*.
- **The card still shows the old version after an update.** Reload the dashboard (in the companion app: refresh). With dashboards in YAML mode, update `?v=` in the resource URL.
- **No dose or ratio.** The dose must be a stable weight between 12 and 25 g within 30 minutes before the brew; adjust the range under Configure if your doses differ.
- **No brew is recorded (basic mode).** A brew starts with the timer entity or the Brew switch; without either nothing starts one. Check that the weight sensor has the device class `weight` and a value.
- **The auto-stop does nothing.** Check that a machine switch is configured, the brew has a target (a dose for the target ratio — weighed, or the set *Dose* with *Prepare brew* on — or a *weight ≥* exit in the profile's last phase; the card shows "no target" otherwise) and the cup was tared (a weight more than 5 g above the target never triggers a cut). Watch the **Auto-stop** event entity (`no_target`, `cut_skipped`) and **Settings → Repairs**.
- **A pump profile never runs.** *Prepare brew* must be on when the pump relay goes on; otherwise the *Brew profile* select's attribute `last_outcome` is `not_prepared`, and the first skip in `throttle` mode is logged at info level.
- **Repair issues** (they disappear by themselves once the cause is gone): machine switch missing or unavailable; machine switch does not report `off` in time; auto-stop cannot / could not switch the machine off; profile with a pause and the scale's auto stop timing on; profile with a pause and a pump entity whose `min` is above 0; Target time in mode `throttle` without a measured pump minimum.
- **Diagnostics:** **Settings → Devices & services → Coffee Assistant → ⋮ → Download diagnostics** gives the options, the scale source (including whether the station is in basic mode), the learned stop model (`tau`, `c`, covariance, sample count) with its learning journal, the measured switch latencies, the last auto-stop result, targets and bean profiles, the last five brews without their profiles, the pump throttle (settings, pump entity and its range, model, journal, prediction exponent), the active pump profile and the number of imported profiles (not their contents), and the shot timing of the last ten brews with their flow profile and throttle record.

Issues: [github.com/radecke/ha-coffee-assistant/issues](https://github.com/radecke/ha-coffee-assistant/issues)

## Development and tests

Without Home Assistant: `python3 tests/test_brew.py` (brew detection), `python3 tests/test_stop_model.py` (auto-stop model), `python3 tests/test_throttle.py` (pump throttle on simulated shots of two different machines, see `tests/throttle_sim.py`) and `python3 tests/test_profiles.py` (pump profile format, executor, every built-in profile on both simulated machines with a fine and a coarse grind).

The full suite needs the Home Assistant test helpers: `pytest-homeassistant-custom-component` up to Home Assistant 2026.10, `pytest-homeassistant` (same version as Home Assistant) from 2026.11 on; then `pytest` from the repository root. It is run against the minimum version from `hacs.json` and the current release (see `.github/workflows/tests.yml`). Its fixtures in `tests/fixtures` are copies of real stores (brews with profiles, the learned model, the restored targets).

Card tests (also run by `pytest` when node is installed): `node tests/card_retry_test.mjs` (reconnect handling), `node tests/card_flow_test.mjs` (flow smoothing, the smoothed flow line, the ready view, deleting a brew), `node tests/card_expand_test.mjs` (expansion while active), `node tests/card_throttle_test.mjs` (the pump power band, also of pump profiles with the profile's name, and the shot time), `node tests/card_profile_preview_test.mjs` (the profile preview tile feature), `node tests/card_swipe_test.mjs` (swiping between brews), `node tests/card_station_test.mjs` (the Brew button and the basic-mode hint).

Scale integrations: [docs/scale_provider.md](docs/scale_provider.md) describes the interface, `tests/test_provider_api.py` tests it.

## License

MIT
