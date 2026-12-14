# Brew card

This page describes the dashboard cards and tile features of [Coffee Assistant](../README.md). The brew card shows the **flow rate** of a brew over time, with the weight as a second curve. You can also browse the stored brews in the card.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brew-card-dark.png">
  <img alt="Brew card of a real espresso: 16.9 g dose, 50.4 g yield (target 50.7 g from the profile), ratio 1:2.98, 34.2 s shot time, 5.3 bar peak pressure, with the recipe chip, the Start brew button, bean, grind setting, pump profile Lever approximation with preinfusion, shot metrics, the smoothed flow line, the pump power band that shows the measured pump power, and the pressure line" src="brew-card-light.png" width="720">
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
- [Chart](#chart)
- [Transitions](#transitions)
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
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.2.2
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
- **`chart_height`:** The default is 200 px. With `fill`, the chart grows until the card ends at the bottom of the window. Use `fill` for a section that is visible only during a brew, for example on a tablet.
- **`flow_smoothing`:** The card calculates the flow curve from the weight over the last `flow_smoothing` seconds (default 3). A value of `0` shows the raw flow of the scale. The stored profiles and the `Flow rate` sensor do not change.
- **`expand_when_active`:** See [Full screen while active](#full-screen-while-active).

## Brew button

If the station has a **Brew** switch, the header of the card shows a button *Start brew* / *Stop brew*.

- The button shows the state of the switch. On means a brew runs, also if something else started it.
- A tap turns the switch on or off, like the [Brew switch](brews.md#brew-switch).
- With more stations, set `device_id` (or `entry_id`). Without a target, the card does not show the button.

With a station in [basic mode](brews.md#basic-mode), the card shows the line "Basic mode" in the ready view and during a brew.

## Live mode

When a brew starts, the card changes to this brew, also while you look at an older brew.

- The card shows the elapsed time, the flow rate and the weight. It draws the flow curve and the dashed weight curve while the data arrives.
- If the auto-stop is on, the card shows the **target** below the weight, for example `target 40.0 g`.
- If the scale disconnects, the card tells you and continues when the scale connects again.
- **Line end.** The end of the live line follows the brew clock a short time behind the newest point. The card measures that time from how late the points arrive, so the end keeps moving and does not stop between two arrivals. The end never goes past the newest point, never goes back and never stays more than 1.5 s behind it. A late message or a time that the station rounds does not set the clock back. After the auto-stop cuts the flow, the brew clock keeps running while the weight settles, so the end keeps following the new points. If you open the card during a brew, the end starts at the place of the clock and not at the newest point. The pour-over chart uses the same rule. With reduced motion the line ends at the newest point.

When the brew ends, the card shows the saved brew. For a run that the station does not save, the card shows a short message and then the latest brew.

## Ready mode

Turn on **Prepare brew** directly before a brew, manually or with an automation. While the switch is on and no brew runs, the card shows:

- empty axes, and time, flow and weight at 0
- the dose for the next brew, or "–"
- the text "Ready – brew starts soon"
- if the auto-stop is on, the target for the next brew, or "no target"

When the brew ends, the switch turns off and the card shows the saved brew. The same switch also controls the [pump profiles](pump-control.md#prepare-brew-gate).

## Pour-over guidance

If a [pour-over profile](../README.md#pour-over-profiles) is chosen (or a recipe that uses one), the card shows guidance in the same frame as the espresso view. `expand_when_active` and `chart_height: fill` work the same. The README describes [how a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).

- **Ready.** The card shows the **Dose**, the **Target** with the number of pours, the **Ratio** and the **Target time**. A table lists the pours. A chart shows the target ramp of each pour.
- **No dose.** The card shows *No dose yet* and a note where to set the dose. It starts no countdown.
- **Countdown.** The time shows −0:04, −0:03 and so on. Pour 1 is due at 0:00.
- **Pouring.** The card shows the **Live** mark, the **Done** button and the poured weight with its distance to the plan. It also shows the **Target** of the current pour, the time to the **Next pour** and the elapsed time. A chart shows the weight, the target ramps and the target time.
- **After the end.** The card shows the history with the new brew on top. A stored pour-over brew shows **Dose**, **Water**, **Ratio** and **Time**.

## Full screen while active

With `expand_when_active: true`, the card covers the dashboard view while it is active. It is active while the ready view shows, while a brew runs and while a pour-over counts down or pours. A replay does not make it active.

- When the brew ends (or *Prepare brew* turns off), the card returns to its place and shows the saved brew.
- The card never expands in dashboard edit mode or in the card editor.

## Stored brews

- **Browse.** Use the arrow buttons. On touch devices, swipe to the right for the older brew.
- **Smoothed flow.** A stored brew has a second, dotted flow line (*Smoothed flow*). The card does not show it live or in a replay.
- **Recipe chip.** If a recipe was chosen at the start of the brew, the card shows its name as a chip next to the title.
- **Detail line.** The line below the date shows the bean, the grind setting, the pump profile and the [metrics](brews.md#brew-metrics). Example: `Kenya · Grind setting 14 · Allongé · first drop 8.8 s · peak flow 3.3 g/s · Ø 2.8 g/s ±19 %`.
- **Target.** Below the yield, the card shows the stored target, for example "target 48.6 g (profile)", or "profile end".
- **Replay.** The play button plays a stored brew in real time. The stop button ends the replay. While a replay runs, the card hides the **Start brew** button. It comes back when the replay ends. A pour-over brew replays in the pour-over view with the badge *Replay*.
- **Delete.** Select the bin icon and confirm the message in the card. If the auto-stop learned from the brew, the message tells that the auto-stop removes the sample. The totals do not decrease. See [`delete_brew`](services.md#coffee_assistantdelete_brew).

## Chart

The espresso chart and the pour-over chart follow the same rules. Both have one shared grid. The flow lines are the grid lines. The weight scale (and, for espresso, the pressure scale) has no lines of its own. Its labels sit on the flow lines.

- **Scales.** The card divides the flow axis into 3, 4 or 5 equal intervals. The card takes the number that leaves the least free space above the flow, the weight and (with a pressure sensor) the pressure. The flow counts a little less than the weight and the pressure, because the labels of those two are what you read. If two numbers leave the same space, the card takes 4, then 5, then 3. For example, a pour-over plan of 225 g gets a weight axis of 0 to 250 g, and a pace of up to 4 g/s gets a flow axis of 0 to 5 g/s. During a live brew the card keeps the scales it has as long as they cover the flow, the weight and the pressure of the brew. When they do not, it takes the next scales with room to grow. No range gets smaller during a brew, and the card does not go back to a number of intervals it has left. A change glides. When the brew ends, the stored view chooses its own best scales. The card chooses the smallest whole-gram weight step that covers the brew. With a pressure sensor it also chooses the smallest pressure step (1, 2, 3, 4 or 5 bar). Each weight label and each pressure label is on a flow line.
- **Time axis.** The time axis shows whole seconds. Below a minute a label reads *45s*, from 60 s on it reads *1:00*, *2:00*, *3:30*. It uses only exact steps (1, 2, 5, 10, 15, 30 and 60 s, then whole minutes) and has at most 9 intervals. The width of the widest label decides how many labels fit. A short tick marks each time label. The tick points up from the 0 line. With a pump band, a second tick points up from the bottom line of the band.
- **Units.** The axes show no unit except *s* on the time labels below a minute. The legend names the units. The pour-over chart keeps the unit at its target and *now* figures (for example *47 g*, *91 g*, *4.2 g/s*) and at the seconds left of the countdown.
- **Flow labels.** All labels of the flow axis have the same number of decimals (*0.0 0.5 1.0*, *0 5 10*).
- **Curve symbols.** The espresso chart draws the flow as a line and the weight as a dashed line. The pour-over chart draws the pace as a thinner line and the weight as a thick solid line. The legend names them *Flow* and *Pace*.
- **Dose tile.** In the live, ready and replay views, the Dose tile looks like the Time tile. The figure tiles of the pour-over views look like those of the espresso views.
- **Pour-over.** The pour-over chart also shows the pours (the numbers above the plot), the target time, the target pace band, the target ramp, the target weight of each pour and, while a brew runs, a mark for *now*.

The espresso chart works with each hardware stage:

- **Scale only.** The chart has no pump band and no pressure axis.
- **Pump power.** The chart has the pump band. It has no pressure axis.
- **Pressure sensor.** The chart has the pressure axis.
- **Device mode.** The chart is the same as with a pressure sensor.

## Transitions

The card changes between its states in calm transitions. Nothing jumps.

- **Prepare brew.** The axes move to the range of the live view. The tiles change to the live tiles.
- **Brew start.** The *Live* badge, the detail line and the legend appear. The first lines draw in.
- **Brew end.** With `expand_when_active` on, the card shows the result large for one second. Then it collapses into its place. With `expand_when_active` off, the card stays in its place and the live view changes to the result with the same transitions, without the pause.
- **Replay start.** The stored curves stay as a faint trace under the replay. The axes keep the stored scale.
- **Replay end.** The stored curves return to full strength. The tiles and the navigation come back.

The pour-over views use the same transitions. This includes the chart: the axes move to the range of the new view, the ticks and labels fade in and out, and the stored curves stay as a faint trace under a replay of a pour-over brew.

An espresso brew and a pour-over brew can be in one list. When you move from one to the other (with the buttons or with a swipe), the title, the recipe chip, the tiles and the keys of the legend crossfade, and the old chart fades out as a whole picture while the new chart fades in. The frame glides from the old chart to the new one: the grid, the axis labels and the space around the plot (the strip above it for the pour numbers). The curves, bands, target marks and figures of the new chart do not glide. They fade in at the place where they stay. A swipe also slides the old content out and the new content in.

If a new state starts during a transition, the card continues from what is on screen. This includes the cancel of *Prepare brew* at any moment: the card glides back from what is on screen, and the stored curve is never seen at a scale it does not keep. A pace band of the pour-over chart belongs to its pour: when the next pour starts, the old band fades out and the new band fades in. With the system setting *Reduce motion*, the card only crossfades, and the axes change at once. A move of the chart or of the legend then also happens under a crossfade. With `expand_when_active` off, the same transitions run in the space of the card.

This is the same at every card width, on a phone and in a narrow dashboard column. When the layout of the card changes in a transition (for example, the legend has two rows in the history and one row in the live view), the chart and its labels glide to their new place. When the full-screen view is wider than the card, the card grows to the full screen and shrinks back, and its content fades to the new look. The result of a brew shrinks into the card without a blank card between.

## Pressure

With a [pressure sensor](pressure.md), the card shows the pressure of a brew in the history, live and in the replay. Without pressure data, none of these items shows.

- **Line:** A raspberry line in the main chart. It uses the [shared grid](#chart). The scale covers at least the *Maximum machine pressure* of the options.
- **Tile Pressure:** In the history, it shows the peak pressure and the mean pressure of the main phase. Live, it shows the current pressure and the maximum so far.
- **Detail line:** *peak pressure x bar* after the metrics.
- **Silent sensor:** If the sensor shows a value but sends no new one, the line continues with the last value.
- **Sensor loss:** If the sensor shows no value (`unavailable`, `unknown`) for 2 s, the line ends at the last good value. The card shows *pressure sensor lost at x s*.

The theme variable `coffee-assistant-pressure-color` changes the colour of the line.

## Pump power band

With the pump throttle or a pump profile, the card uses the shot time (from the relay start). It shows:

- the pump power as a step line in a band below the chart. If the pump device has a `Controller power` sensor (ESPHome component `psm_pump`, see [Device mode](pressure.md#device-mode-pressure-control-on-the-esp32)), the line is the power that the device reports. Otherwise it is the power that Home Assistant sets. Brews that were recorded before this feature show the power that Home Assistant set.
- a dashed line if the integration only observed the pump (mode `observe`)
- the target shot time of the *Target time* profile
- **grind finer** below the time, if the throttle found the shot too fast
- "*profile* skipped (not prepared): full power", if *Prepare brew* was off at the relay start

A replay of a stored brew plays the same line. The band needs a *Pump power* entity. The theme variable `coffee-assistant-pump-color` changes the colour. See [Pump control](pump-control.md).

## Profile preview (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-profile-preview`). Below the dropdown, it shows the pump power course of the chosen profile. The feature is part of the card resource.

```yaml
type: tile
entity: select.<your station>_pump_profile
features:
  - type: custom:coffee-assistant-profile-select
  - type: custom:coffee-assistant-profile-preview
grid_options:
  rows: auto   # sections view: let the card grow with the preview
```

In a sections view, the card must have `rows: auto`. If not, the preview covers part of the next card.

From top to bottom:

- **Chips.** At each phase end, a chip shows what ends the phase, for example a weight ("1.5 g") or a time ("12 s"). At the right end, "Target weight" or "Target 1 : 2.7" shows the target of the shot.
- **Graph.** The graph shows what the integration sets.
  - The height is **profile %**. 0 % is the *Pump minimum*, and 100 % is full power.
  - A **pause** (pump off) is a dotted line on the axis.
  - A flow phase is hatched in the primary colour of the theme, and a pressure phase in raspberry.
- **Names.** The name of each phase, below its section.
- **Rows.** The rows below the graph depend on the profile:
  - *Target time*: the **Target shot time** with − and +.
  - *Standard*: the **Standard pump power** with − and +. It works only in mode `throttle` with a pump power entity.
  - A profile without its own target: the **Brew Ratio** row with − and +.
  - A profile whose last phase ends the shot, with a machine switch: a read-only row "Target 1 : 2.7 (from profile)".
  - An own profile without such an exit: a read-only row **Manual**.
  - Each value of an own profile with the mark *adjustable in recipe* gets its own row (see [Recipe select](#recipe-select-tile-feature)).

If a pour-over profile is chosen, the feature draws the water over time with the target time. It also shows the **Ratio** and **Temperature** rows.

## Recipe select (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-recipe-select`). It shows the **Recipe** select of the station as a button, followed by a ⋮ menu. It is for the first row of the recipe tile. The other features of the recipe tile are:

- `custom:coffee-assistant-bean-select`: the *Bean* select with a coffee bean icon. It changes only the bean. Without bean profiles, it is hidden.
- `custom:coffee-assistant-profile-select`: the profile dropdown with a profile icon.
- `custom:coffee-assistant-profile-preview`: see [above](#profile-preview-tile-feature).
- `custom:coffee-assistant-grind-select`: see [below](#grind-setting-tile-feature).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-tile-dark.png">
  <img alt="Recipe tile with the recipe button, the bean and profile selects with icons, the profile preview, and the rows Target, Grind setting, Dose and Heat for steam after brew" src="profile-tile-light.png" width="480">
</picture>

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
  rows: auto
```

The three `none` actions prevent the more-info dialog of the tile. The features find the entities of the same station automatically. To use another select, set `entity:` on the bean select feature (YAML only).

- **Recipe button.** The button shows the method (espresso or pour-over), the bean, the name of the recipe, and the dose and grind setting. Without a chosen recipe, it shows *No recipe*. The picker has no choice for "no recipe". To set no recipe, choose — (the option `none`) in the more-info dialog of the *Recipe* select.
- **modified.** A badge shows when a value differs from the chosen recipe. The value can be the bean, the pump profile, the ratio or a setting. The changed row is marked, but the pump profile dropdown is not.
- **<a id="recipe-picker"></a>Recipe picker.** The recipe button opens a dialog with these items:
  - a **search** field (it finds a recipe by its name or the name of its bean)
  - filters for the method (*All*, *Espresso*, *Pour-over*) and for the bean
  - **Recently used**: the three recipes that you brewed last
  - the list in groups by bean, with *No bean* last
  - for each recipe: the name, the dose, the grind setting, the time of the last brew and the number of brews

  A tap on a row sets the recipe and closes the dialog. A new brew with the recipe adds 1 to its number of brews. A deleted brew subtracts 1.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="recipe-picker-dark.png">
    <img alt="Recipe picker with a search field, filters, the recently used recipes and the recipes in groups by bean" src="recipe-picker-light.png" width="480">
  </picture>

  <sub>The recipe picker with the real recipes and beans of a station.</sub>
- **Adjustable values.** Each value of your own profile that you marked *adjustable in recipe* gets a row "Phase · Value" with − and +. The exit that ends the shot is the **Target** row. The rows work while a recipe of the active profile is chosen. A change marks the recipe as **modified** and applies from the next brew. Without a chosen recipe, the rows only show the values.
- **Pour-over profiles.** If a pour-over profile is chosen, the tile shows the water over time, the rows **Ratio** and **Temperature**, the grind setting and the dose. The last line reads *Final water 225 g · Target time 2:00–2:30*. The rows have − and + only with a recipe of this profile.
- **Heat for steam after brew.** The row directly below the dose has a checkbox with this label. It shows only if the station has a **Steam switch** in its options and an espresso recipe is chosen. The row works like the other recipe values. A change applies from the next brew and marks the recipe as **modified**. **Save** stores it in the recipe. If the station does not accept the change, the checkbox goes back and the card shows the message. A tap on the label also changes the checkbox. See [Heat for steam after brew](../README.md#heat-for-steam-after-brew).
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
- A value outside the range shows in the warning colour. A value that differs from the chosen recipe has a mark.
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
entity: select.<your station>_pump_profile   # optional with a single station (any entity of the station)
profile: allonge                           # optional: the profile shown first (id or label), default the active one
grid_options:
  columns: full
  rows: auto
```

- **Header.** Choose the profile to edit. The badge shows *built-in* or *own*. The buttons are **Save**, **New**, **Duplicate** and **Delete profile**. If you choose another profile or *New* while there are unsaved changes, the card asks first.
- **New.** *New* asks for the type (*Pump profile* or *Pour-over profile*). You cannot change the type after that. A new pump profile needs at least one phase.
- **Built-in profiles** are read-only. **Duplicate** makes a copy that you can edit. You cannot duplicate *Target time*. The copy of a built-in pump profile gets the exit *Ratio ≥ <the original's ratio>* in its last phase. Delete that exit to stop the copy by hand.
- **Save, Reload, Delete.** **Save** keeps the profile with the same id, so recipes and the select keep it, also after a rename. If the profile was changed elsewhere, the card does not save it. **Reload** shows the stored version. You cannot delete a profile that a recipe uses. The card names the recipes.
- **Problems.** The card shows each problem at its field. While a problem remains, the card does not save.
- **Adjustable in recipe** (own profiles): a switch next to the pump power or flow of a phase, its time exit and each exit value. If you turn it on, a [recipe](../README.md#recipes) stores the value. See [Recipes with your own profiles](../README.md#recipes-with-your-own-profiles). Below such a field, the card shows the value of the chosen recipe.

**Pump profile.**

- **Preview.** The pump power course of the profile, drawn as in the [profile preview](#profile-preview-tile-feature). Tap a phase in the preview to open it in the list. Tap it again to close it.
- **Phases** (1–20), each as a card. One card is open with the full form:
  - **Name** of the phase.
  - **Pump:** *Power* (0–100 %, profile %), *Flow* (g/s, a target on the scale flow) or *Pause* (pump off).
  - **Transition:** *instant*, *linear*, *ease-in*, *ease-out* or *ease-in-out*, with its duration in seconds.
  - **Exit conditions.** *Weight* (g), *Ratio* (× the dose) and *Time* (s) once each, and *Flow* (g/s) up to two times (one *≥* and one *≤*). The first condition that is true ends the phase. A phase needs at least one exit. A phase without a *Time* exit ends after 600 s at the latest.
  - In the **last** phase, a *Weight ≥* or *Ratio ≥* exit ends the shot (see [Targets](auto-stop.md#targets)). If an own profile has no such exit, the card shows "Stopped by hand: the last phase has no target (Weight ≥ or Ratio ≥)."
- **Reorder** a phase: drag its handle or use the up and down buttons. **Add phase** adds a phase at the end. The bin removes the open phase.
- **Pressure.** With a [pressure sensor](pressure.md), the card adds the pump kind **Pressure** (bar), the limits **Max. flow** and **Max. pressure**, and the exit **Pressure**. A profile that needs the sensor is greyed out with *needs pressure sensor* while no sensor works.

**Pour-over profile.** The chooser lists four groups: own and built-in pump profiles, own and built-in pour-over profiles. The form has these fields:

- name, default ratio (1 : x, steps of 0.5), default temperature (steps of 1 °C) and the target time from – to (`m:ss` or seconds)
- **Pours** (one to ten): a **start** (`m:ss` or seconds, the first is 0:00) and a **share of the final water** in percent. Optional: the **slowest** and **fastest pace** in g/s. The card shows the grams for a **dose for the preview** that you enter. The share of the last pour is 100 %.
- a preview of the water over time with the target ramps, the pace ranges and the target time

If you save the chosen pour-over profile, the card discards a ratio or temperature that you changed by hand, if its default changed. All colours come from the theme. Texts use the language of Home Assistant (English or German).
