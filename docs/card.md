# Brew card

This page describes the dashboard cards and tile features of [Coffee Assistant](../README.md). The brew card shows the **flow rate** of a brew over time, with the weight as a second curve. You can also browse the stored brews in the card.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brew-card-dark.png">
  <img alt="Brew card showing a real espresso: 16.0 g dose, 48.7 g yield (target 48.0 g from the profile), ratio 1:3.04, 25.6 s shot time, with the recipe chip, the Start brew button, bean, grind setting, pump profile Slow soup, shot metrics, the smoothed flow line and the pump power band" src="brew-card-light.png" width="720">
</picture>

## Contents

- [Resource](#resource)
- [Options](#options)
- [Brew button](#brew-button)
- [Live mode](#live-mode)
- [Ready mode](#ready-mode)
- [Pour-over guidance](#pour-over-guidance)
- [Full screen while active](#full-screen-while-active)
- [Stored brews](#stored-brews)
- [Pressure](#pressure)
- [Pump power band](#pump-power-band)
- [Profile preview (tile feature)](#profile-preview-tile-feature)
- [Recipe select (tile feature)](#recipe-select-tile-feature)
- [Grind setting (tile feature)](#grind-setting-tile-feature)
- [Profile editor (card)](#profile-editor-card)

## Resource

For dashboards in storage mode, the integration registers the card as a dashboard resource automatically. The resource URL contains the version as `?v=`, so browsers load the new card after an update.

For dashboards in YAML mode, add the resource manually. Change the `?v=` value to the version of the integration at each update.

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.1.0
      type: module
```

## Options

```yaml
type: custom:coffee-assistant-brew-card
device_id: <your station's device id>  # optional with a single station
title: Espresso                       # optional
chart_height: fill                    # optional: pixels (100–2000) or fill
expand_when_active: true              # optional: full screen while ready or brewing
flow_smoothing: 3                     # optional: seconds (0–10), 0 = raw scale flow
```

- **`title`:** Without a title, the card names the type of coffee: *Pour-over* while it guides or waits for a pour-over, else *Espresso*.
- **`chart_height`:** The default height is 200 px. A number sets the height in pixels (100–2000). With `fill`, the chart grows until the card ends at the bottom of the window. It is never less than 200 px. `fill` is for a dashboard section that is visible only during a brew, for example on a tablet next to the machine.
- **`flow_smoothing`:** The card calculates the flow curve from the weight over the last `flow_smoothing` seconds. The default is 3. A value of `0` shows the raw flow and weight of the scale. The stored profiles and the `Flow rate` sensor do not change.
- **`expand_when_active`:** See [Full screen while active](#full-screen-while-active).

The card editor does not accept values outside the ranges.

## Brew button

If the station has a **Brew** switch, the header of the card shows a button *Start brew* / *Stop brew*.

- The button shows the state of the switch. On means a brew runs, also if something else started it.
- A tap turns the switch on or off, like the [Brew switch](brews.md#brew-switch). If the call fails, the button goes back.
- With more stations, set `device_id` (or `entry_id`). Without a target, the card does not show the button.

With a station in [basic mode](brews.md#basic-mode), the card shows a line that tells that the auto-stop is less precise. The line appears in the ready view and during a brew.

## Live mode

When a brew starts, the card changes to this brew, also while you look at an older brew.

- The card shows the elapsed time, the flow rate and the weight in large figures. It draws the flow curve and the dashed weight curve while the data arrives.
- If the auto-stop is on, the card shows the **target** of the brew below the weight, for example `target 40.0 g`.
- If the scale disconnects during the brew, the card tells you. The card continues when the scale connects again.
- If the connection to Home Assistant is lost, the card tries again automatically.

When the brew ends, the card shows the saved brew with dose, yield and ratio. For a run that the station does not save (too short or too little yield), the card shows a short message and then the latest brew.

## Ready mode

Turn on **Prepare brew** directly before a brew, manually or with an automation. While the switch is on and no brew runs, the card shows:

- empty axes, and time, flow and weight at 0
- the dose for the next brew, or "–"
- the text "Ready – brew starts soon"
- if the auto-stop is on, the target for the next brew, or "no target"

When the brew ends, the switch turns off and the card shows the saved brew. The same switch also controls the [pump profiles](pump-control.md#prepare-brew-gate).

To show a full-screen brew section only around a brew, make the section visible while the timer runs **or** the switch is on:

```yaml
visibility:
  - condition: or
    conditions:
      - condition: numeric_state
        entity: sensor.kitchen_timer
        above: 0
      - condition: state
        entity: switch.kitchen_prepare_brew
        state: "on"
```

## Pour-over guidance

If a [pour-over profile](../README.md#pour-over-profiles) is chosen (or a recipe that uses one), the card shows guidance in the same frame as the espresso view. `expand_when_active` and `chart_height: fill` work the same. The README describes [how a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).

- **Ready.** The card shows four figures (**Dose**, **Target** with the number of pours, **Ratio**, **Target time**), a table of the pours and a chart with the target ramp of each pour. If the station did not weigh a dose, the dose has a label with its source ("recipe dose" or "Dose number").
- **No dose.** The card shows *No dose yet* and a note where to set the dose. It shows no plan and starts no countdown.
- **Countdown.** The time shows −0:04, −0:03 … The line below the title shows *Ready – brew starts soon*. Pour 1 is due at 0:00.
- **Pouring.** The card shows these items:
  - the recipe (without a recipe, the profile), a **Live** mark, the **Done** button and the pours as a bar of segments
  - **Poured**: the weight, the weight that remains, a progress bar and the distance to the plan in words ("on plan", "16 g behind plan")
  - **Target**: the weight of the current pour. When you reach it or pause, it becomes **Next target**.
  - **Next pour**: the time to the start of the next pour. In the last pour it shows "Last pour". When the pouring ended, it shows "Let it drain".
  - **Time**: the elapsed time
  - a chart with the weight, the pace, the dashed target ramps, the hatched target pace range, the target time and a mark for each pour

  The card does not rate your pace. Compare the weight line with the target ramps.
- **After the end.** The card shows the history with the new brew on top. A stored pour-over brew shows **Dose**, **Water**, **Ratio** and **Time**, and the chart with the curves and the target ramps.

## Full screen while active

With `expand_when_active: true`, the card covers the dashboard view while it is active. It is active while the ready view shows, while a brew runs and while a pour-over counts down or pours. A replay does not make it active.

- When the brew ends (or *Prepare brew* turns off), the card returns to its place and shows the saved brew.
- The card never expands in dashboard edit mode or in the card editor.
- This replaces two card instances with section visibility conditions.

## Stored brews

- **Browse.** Use the arrow buttons. On touch devices, swipe to the right for the older brew and to the left for the newer brew.
- **Smoothed flow.** A stored brew has a second, dotted flow line (*Smoothed flow*). It runs from the first drop to the end of the brew. The card does not show it live or in a replay.
- **Recipe chip.** If a recipe was chosen at the start of the brew, the card shows its name as a chip next to the title. The tooltip adds "changed from the recipe" if the settings were different.
- **Detail line.** The line below the date shows the bean, the grind setting (if the brew stored one), the pump profile and the [metrics](brews.md#brew-metrics). Example: `Kenya · Grind setting 14 · Allongé · first drop 8.8 s · peak flow 3.3 g/s · Ø 2.8 g/s ±19 %`. The card omits unknown parts.
- **Target.** Below the yield, the card shows the stored target, for example "target 48.6 g (profile)". If the last phase of the profile ended the shot, it shows "profile end". For a brew without a stored target, it shows nothing.
- **Ratio.** The card shows the ratio with two decimals (`1:2.43`).
- **Replay.** The play button plays a stored brew in real time. The stop button ends the replay. If a brew starts during the replay, the card shows the new brew. A pour-over brew replays in the pour-over view with the badge *Replay*.
- **Delete.** Select the bin icon and confirm the message in the card. If the auto-stop learned from the brew, the message tells that the auto-stop removes the sample. The card does not show the icon in the live view, the ready view or during a replay. The icon calls the service [`delete_brew`](services.md#coffee_assistantdelete_brew). The totals do not decrease.

## Pressure

With a [pressure sensor](pressure.md), the card shows the pressure of a brew in the history, live and in the replay. Without pressure data, none of these items shows.

- **Line:** A raspberry line in the main chart with its own fixed scale at the right edge, in bar. The scale goes from 0 to the *Maximum machine pressure* of the options, with 10 % more room.
- **Tile Pressure:** In the history, it shows the peak pressure and the mean pressure of the main phase. Live, it shows the current pressure and the maximum so far.
- **Detail line:** *peak pressure x bar* after the metrics.
- **Hover:** The readout names the pressure at the position of your pointer.
- **Sensor loss:** The line ends at the last good value. The card shows *pressure sensor lost at x s*.

The theme variable `coffee-assistant-pressure-color` changes the colour of the line.

## Pump power band

For brews with a pump relay start, the card uses the shot time (from the relay start) for the time and the first drop. With the pump throttle or a pump profile, the card shows:

- the pump power as a step line in a band below the chart
- a dashed line if the integration only observed the pump (mode `observe`, or no usable pump entity)
- the target shot time of the *Target time* profile
- the pump power at the position of your pointer ("Pump 62 %"), only if the integration controlled the pump
- **grind finer** below the time, if the throttle found the shot too fast
- "*profile* skipped (not prepared): full power", if *Prepare brew* was off at the relay start

The band needs a *Pump power* entity. The theme variable `coffee-assistant-pump-color` changes the colour. See [Pump control](pump-control.md).

## Profile preview (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-profile-preview`). Below the dropdown, it shows the pump power course of the chosen profile. The feature is part of the card resource.

```yaml
type: tile
entity: select.<your scale>_pump_profile
features:
  - type: custom:coffee-assistant-profile-select
  - type: custom:coffee-assistant-profile-preview
grid_options:
  rows: auto   # sections view: let the card grow with the preview
```

In a sections view, the card must have `rows: auto`. If not, the preview covers part of the next card.

From top to bottom:

- **Chips.** At each phase end, a chip shows what ends the phase: a weight ("1.5 g"), a flow ("≥ 1.5 g/s"), a ratio ("1 : 2") or a time ("12 s"). "≤" means that the phase ends when the value decreases to it. At the right end, "Target weight" or "Target 1 : 2.7" shows the target of the shot.
- **Graph.** The graph shows what the integration sets.
  - The height is **profile %**. 0 % is the *Pump minimum*, and 100 % is full power.
  - A **pause** (pump off) is a dotted line on the axis below a dashed frame.
  - A flow phase is hatched in the primary colour of the theme, and a pressure phase in raspberry.
  - The drawing ends with the last phase. The graph shows no return to 100 %.
- **Names.** The name of each phase, below its section.
- **Rows.** The rows below the graph depend on the profile:
  - *Target time*: the **Target shot time** with − and +.
  - *Standard*: the **Standard pump power** with − and +. You can use it only if the integration controls the pump power (mode `throttle` and an available pump power entity).
  - A profile without its own target: the **Brew Ratio** row with − and +.
  - A profile whose last phase ends the shot, with a machine switch: a row "Target 1 : 2.7 (from profile)". It is read-only until you choose a recipe of the active own profile and the exit is *adjustable in recipe*.
  - An own profile without such an exit: a read-only row **Manual**.
  - Each value of an own profile with the mark *adjustable in recipe* gets its own row (see [Recipe select](#recipe-select-tile-feature)).

If a pour-over profile is chosen, the feature draws the water of that profile over time with the target time, and the **Ratio** and **Temperature** rows. Profile and phase names use the language of Home Assistant (built-ins). The preview shows the chosen profile in each mode.

## Recipe select (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-recipe-select`). It shows the **Recipe** select of the station as a button, followed by a ⋮ menu. It is for the first row of the recipe tile. The other features of the recipe tile are:

- `custom:coffee-assistant-bean-select`: the *Bean* select with a coffee bean icon. It changes only the bean. Without bean profiles, it is hidden.
- `custom:coffee-assistant-profile-select`: the profile dropdown with a profile icon.
- `custom:coffee-assistant-profile-preview`: see [above](#profile-preview-tile-feature).
- `custom:coffee-assistant-grind-select`: see [below](#grind-setting-tile-feature).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-tile-dark.png">
  <img alt="Recipe tile for the Brew profile select with all five features: the recipe Tres Potros Turbo with its menu button, the bean 19grams Tres Potros, the pump profile Turbo, its preview (full power until the target 1 : 3 or 30 s), the row Target 1 : 3 (from profile), grind setting 17 and dose 16.0 g and the line Yield 48 g" src="profile-tile-light.png" width="480">
</picture>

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
  rows: auto
```

The three `none` actions prevent the more-info dialog of the tile. The features find the entities of the same station automatically. To use another select, set `entity:` on the bean select feature (YAML only).

- **Recipe button.** The button shows the method (espresso or pour-over), the bean, the name of the recipe, and the dose and grind setting. Without a chosen recipe, it shows *No recipe*. The picker has no choice for "no recipe". To set no recipe, choose — (option `none`) in the more-info dialog of the *Recipe* select.
- **modified.** A badge next to the recipe button shows when the bean, the pump profile, the ratio or a setting is different from the chosen recipe. The changed row is marked. The pump profile dropdown has no mark.
- **<a id="recipe-picker"></a>Recipe picker.** The recipe button opens a dialog with these items:
  - a **search** field (it finds a recipe by its name or the name of its bean)
  - filters for the method (*All*, *Espresso*, *Pour-over*) and for the bean. They show only if the list has more than one choice.
  - **Recently used**: the three recipes that you brewed last. It shows only without a search or filter.
  - the list in groups by bean in alphabetical order, with *No bean* last
  - for each recipe: the name, the dose, the grind setting, the time of the last brew and the number of brews

  A tap on a row sets the recipe and closes the dialog. The dialog always opens with an empty search and no filter. Each recipe has a count for life. A new brew with the recipe adds 1, and a deleted brew subtracts 1.
- **Adjustable values.** In the [profile editor](#profile-editor-card), you can mark values of your own profile as *adjustable in recipe*. Each such value gets a row "Phase · Value" with − and + below the profile preview. The exit that ends the shot is the **Target** row. If a recipe of the active profile is chosen, you can set the rows. A change marks the recipe as **modified** and applies from the next brew. *Save* stores it. Without a chosen recipe, the rows only show the values.
- **Pour-over profiles.** The *Brew profile* dropdown lists the pour-over profiles after the pump profiles. If one is chosen, the tile shows the water over time, the rows **Ratio** and **Temperature**, the grind setting and the dose. The last line shows the final water and the target time, for example *Final water 225 g · Target time 2:00–2:30*. The rows have − and + only while a recipe of this profile is chosen.
- **⋮ menu.**
  - **Save** stores the current settings in the chosen recipe.
  - **Save as new recipe…** opens a dialog with a suggested name (*<bean> <pump profile>*) and the list of the values that the recipe takes.
  - **Discard changes** sets the chosen recipe again. It shows only while the recipe is modified.
  - **Rename…**
  - **Delete…** asks for a confirmation.

  The dialog does not accept an empty name or a name that is in use. It shows the reason.

## Grind setting (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-grind-select`). It shows the number *Grind setting* of the station as a row with − / value / +, below the profile preview.

- While the value is not set, the row shows "—". From "—", + sets the minimum of the range. − at the minimum clears the value.
- Fast taps lose no value. The card sends them when you pause.
- A value outside the range (after you made the range smaller) shows in the warning colour.
- If the value is different from the chosen recipe, the row has a mark.
- **Dose.** A second row for the number *Dose*: the dose that a brew uses when the station did not weigh a dose. It works like the grind row, in steps of 0.5 g. From "—", the first + starts at the dose of your last brew, rounded to 0.5 g.
- **Info line.** Below the dose row, an espresso tile can show the expected yield, for example *Yield 48 g*. It is the dose × the Brew Ratio, or the one stop target of the profile. The line does not show for a profile with two or more stop targets or for a profile that you stop manually.

## Profile editor (card)

A separate card to make and change pump profiles and [pour-over profiles](../README.md#pour-over-profiles) without JSON. It is part of the card resource.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Blooming (copy): the preview of its pump course with the phases Fill, Bloom and Flow, the collapsed phases Fill and Bloom, and the open phase Flow with pump Flow 2.2 g/s, a linear transition of 5 s, and the exit conditions Ratio ≥ 2.7 (adjustable in recipe) and Time ≥ 120 s, which end the shot" src="profile-editor-light.png" width="720">
</picture>

```yaml
type: custom:coffee-assistant-profile-editor
entity: select.<your scale>_pump_profile   # optional with a single scale (any entity of the scale)
profile: allonge                           # optional: the profile shown first (id or label), default the active one
grid_options:
  columns: full
  rows: auto
```

- **Header.** Choose the profile to edit. The badge shows *built-in* or *own*. The buttons are **Save**, **New**, **Duplicate** and **Delete profile**. If you choose another profile or *New* while there are unsaved changes, the card asks first.
- **New.** *New* asks for the type (*Pump profile* or *Pour-over profile*). You cannot change the type after that. A new pump profile has no phase. You can save it when it has at least one phase.
- **Built-in profiles** are read-only. **Duplicate** makes a copy that you can edit. You cannot duplicate *Target time*. The copy of a built-in pump profile gets the exit *Ratio ≥ <the original's ratio>* in its last phase (adjustable in recipe). Delete that exit to stop the copy by hand. If the ratio is 0, the copy gets no exit.
- **Save, Reload, Delete.** **Save** keeps the profile with the same id, so recipes and the select keep it, also after a rename. If the profile was changed elsewhere after you opened it, the card does not save it. **Reload** shows the stored version. **Delete** asks for a confirmation. You cannot delete a profile that a recipe uses. The card names the recipes.
- **Problems.** The card shows each problem at its field. While a problem remains, the card does not save.
- **Adjustable in recipe** (own profiles): a switch next to the pump power or flow of a phase, its time exit and each exit value. If you turn it on, a [recipe](../README.md#recipes) stores the value. See [Recipes with your own profiles](../README.md#recipes-with-your-own-profiles). Below such a field, the card shows the value of the chosen recipe.

**Pump profile.**

- **Preview.** The pump power course of the profile, drawn as in the [profile preview](#profile-preview-tile-feature). Tap a phase in the preview to open it in the list. Tap it again to close it.
- **Phases** (1–20), each as a card. A closed card shows the pump and the exits. One card is open with the full form:
  - **Name** of the phase (at most 40 characters).
  - **Pump:** *Power* (0–100 %, profile %), *Flow* (g/s, a target on the scale flow) or *Pause* (pump off).
  - **Transition:** *instant*, *linear*, *ease-in*, *ease-out* or *ease-in-out*, with its duration in seconds.
  - **Exit conditions.** *Weight* (g), *Ratio* (× the dose) and *Time* (s) once each, and *Flow* (g/s) up to two times (one *≥* and one *≤*). The first condition that is true ends the phase. A phase needs at least one exit. A new phase starts with *Time ≥ 30 s*. A phase without a *Time* exit ends at its other exits and at 600 s at the latest.
  - In the **last** phase, a *Weight ≥* or *Ratio ≥* exit ends the shot (see [Targets](auto-stop.md#targets)). If an own profile has no such exit, the card shows "Stopped by hand: the last phase has no target (Weight ≥ or Ratio ≥)."
- **Reorder** a phase: drag its handle, use the arrow keys on the focused handle, or use the up and down buttons. **Add phase** adds a phase at the end. The bin removes the open phase.
- **Pressure.** With a [pressure sensor](pressure.md), the card adds the pump kind **Pressure** (bar), the limit **Max. flow**, the limit **Max. pressure**, and the exit **Pressure** with `≥` or `≤`. A profile that needs the sensor is in the list greyed out with *needs pressure sensor* while no sensor works.

**Pour-over profile.** The chooser lists four groups: own and built-in pump profiles, own and built-in pour-over profiles. The form has these fields:

- name, default ratio (1 : x, steps of 0.5), default temperature (steps of 1 °C) and the target time from – to (`m:ss` or seconds)
- **Pours** (one to ten): a **start** (`m:ss` or seconds, the first is 0:00), a **share of the final water** in percent, and optionally the **slowest** and **fastest pace** in g/s. The card shows the grams for a **dose for the preview** that you enter. The share of the last pour is fixed at 100 %.
- a preview of the water over time with the target ramps, the pace ranges and the target time

If you save the chosen pour-over profile, the card discards the ratio or temperature that you changed manually in the recipe tile for each value whose default changed.

All colours come from the theme. Texts use the language of Home Assistant (English or German).
