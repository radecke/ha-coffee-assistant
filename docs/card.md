# Brew card

Reference for [Coffee Assistant for Home Assistant](../README.md). The card plots the **flow rate** of a brew over time, with the weight as a second curve, and lets you browse the stored brews.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brew-card-dark.png">
  <img alt="Brew card showing a real espresso: 16.0 g dose, 48.5 g yield (target 48.0 g from the profile), ratio 1:3.03, 17.7 s shot time, with the recipe chip, the Start brew button, bean, grind setting, pump profile Turbo, shot metrics and the smoothed flow line" src="brew-card-light.png" width="720">
</picture>

- [Resource](#resource)
- [Options](#options)
- [Brew button](#brew-button)
- [Live mode](#live-mode)
- [Ready mode](#ready-mode)
- [Pour-over guidance](#pour-over-guidance)
- [Full screen while active](#full-screen-while-active)
- [Stored brews](#stored-brews)
- [Pump power band](#pump-power-band)
- [Profile preview (tile feature)](#profile-preview-tile-feature)
- [Recipe select (tile feature)](#recipe-select-tile-feature)
- [Profile editor (card)](#profile-editor-card)
- [Pour-over editor card (replaced)](#pour-over-editor-card-replaced)

## Resource

The integration registers the card as a dashboard resource automatically (dashboards in storage mode), with its version as `?v=` so that browsers load the new card after an update.

Dashboards in YAML mode need the resource by hand. Add the integration's version as `?v=` and change it with every update:

```yaml
lovelace:
  resources:
    - url: /coffee_assistant/coffee-assistant-card.js?v=1.0.0b1
      type: module
```

## Options

```yaml
type: custom:coffee-assistant-brew-card
device_id: <your station's device id>  # optional with a single station
title: Espresso                       # optional
chart_height: fill                    # optional: pixels (100–2000) or fill
expand_when_active: true              # optional: full screen while ready or brewing (pour-over: from the dose on)
flow_smoothing: 3                     # optional: seconds (0–10), 0 = raw scale flow
```

**`chart_height`.** Without it the chart is 200 px high. A number sets the height in pixels (100–2000). `fill` makes the card fill the rest of the screen: the chart grows until the card ends at the bottom of the visible window (never below 200 px), follows window resizes and rotation, and the live figures (time, flow, weight) get larger. Meant for a dashboard section that is shown only during a brew, e.g. on a tablet next to the machine. With a custom height the card lets its row in a sections view grow with it (`rows: auto`). Other values are rejected with an error in the card editor.

**`flow_smoothing`** (seconds, default `3`). The scale's own flow value lags the weight by 1–1.5 s (it is a trailing regression over about 3 s), and the weight jumps back by up to a few grams after upward jumps during a brew. With `flow_smoothing` the card computes the flow curve from the weight instead: the weight may only rise (a drop is ignored, the last maximum is held), and the flow at each point is the slope of that weight over the preceding `flow_smoothing` seconds. Before the weight first rises by more than 1 g the flow is 0. Only earlier readings are used, so in live mode a point once drawn never changes (except after [held-back data](brews.md#brew-detection)). The dashed weight curve, the hover readout and the live flow and weight figures use these values; the axes grow with them. `0` shows the scale's raw flow and weight. The stored profiles and the `Flow rate` sensor are not changed. Values outside 0–10 are rejected with an error in the card editor.

**`expand_when_active`** (default off): see [Full screen while active](#full-screen-while-active).

## Brew button

When the station has a **Brew** switch, the card's header shows a button *Start brew* / *Stop brew*. It follows the switch (on = a brew runs, however it was started) and turns it on or off, which starts a brew or ends it like turning the switch off by hand (see [Brew switch](brews.md#brew-switch)). It is disabled while the switch is unavailable. With several stations, set `device_id` (or `entry_id`) so the card knows which switch is meant; without a target it stays hidden.

With a station in [basic mode](brews.md#basic-mode) the card shows a line under the header that the auto-stop is less precise there. It appears in the ready view and during a brew, not when browsing stored brews.

## Live mode

As soon as a brew starts, the card switches to it (also when you are looking at an older brew), shows elapsed time, flow rate and weight in large figures and draws the flow curve and the dashed weight curve as they come in. The axes start at an espresso range (30 s, 3 g/s, 40 g) and only grow. If the scale disconnects mid-brew, the card says so and continues when the scale is back. If the connection to Home Assistant fails, the card retries on its own. When the brew ends, the card shows the saved brew with dose, yield and ratio; a run that is not saved (too short, too little yield) is noted briefly and the card returns to the latest brew.

With the auto-stop on, the card shows the brew's **target** in small text under the weight, e.g. `target 40.0 g`.

## Ready mode

Turn on **Prepare brew** (`switch.kitchen_prepare_brew` for a station named "Kitchen") just before a brew, by hand or from an automation. While it is on and no brew runs, the card shows the live view with empty axes (30 s, 3 g/s, 40 g), time, flow and weight at 0, the dose the next brew would get (the weighed dose as in brew detection, or "–") and "Ready – brew starts soon". With the auto-stop on it also shows the target the next brew would get (ratio × the dose, or the profile's *weight ≥* exit), or "no target" when there is none, and follows changes of the target at once. When the brew starts, the curves grow into that view; when it ends, the switch turns off and the card shows the saved brew. Turned off without a brew, the card returns to the brew history. `chart_height: fill` applies as in live mode. Turning on "Prepare brew" during a replay ends the replay; so does the start of a pour-over (dose or pouring phase).

The same switch gates the [pump profiles](pump-control.md#prepare-brew-gate).

To show a full-screen brew section only around a brew without `expand_when_active`, make it visible while the timer runs **or** the switch is on (section → Visibility, or in YAML):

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

A pour-over counts as active from its dose phase on, also without **Prepare brew**. The condition above does not see that: for pour-over use `expand_when_active`, or add a condition of your own that fits how you start (this card does not expose one for the dose phase).

## Pour-over guidance

With a [pour-over profile](../README.md#pour-over-profiles) chosen (or a recipe that uses one), the card behaves as it does for espresso: normally it shows the stored brews, and it takes over for a brew. The views use the same frame as the espresso live view (title with the recipe or profile, figures, legend, chart), so they look alike and `expand_when_active` and `chart_height: fill` work the same.

**Title.** Unless you set `title`, the title names the kind of coffee the card shows: *Pour-over* (*Pourover* in German) while it guides or waits for a pour-over and for a stored pour-over brew, *Espresso* otherwise. A title you set stays.

- **Ready.** While **Prepare brew** is on (also when you start the scale's timer with a pour-over profile chosen, which then starts the countdown below; stopping or resetting the timer before the first pour ends it) and no brew runs, the card shows four figures (**Dose**, **Target** with the number of pours, **Ratio**, **Target time**), a table of the profile's pours (start, target weight, target pace) and a chart with every pour's target ramp and pace band. There is no history in this view. The figures show the values the brew will run with (the dose is labelled with its source: "recipe dose" or "dose setting") until a dose is recognised. The line under the title says what to do: with **Prepare brew** on, *Tare and pour* (the dose weighed before the tare counts, otherwise the set dose); without it, *Coffee in the dripper on the scale* and, once the dose is recognised, *Tare, then pour* (or just pour). Starting from an empty, tared scale needs **Prepare brew**: without it only a dose in the dripper, or a tare after a recognised dose, starts a pour, so beans in the cup or rinsing the filter do not. A weight that does not fit the expected dose is reported as such (for the recipe, or "for this profile" when no recipe is chosen). With a dose known, a gain that holds starts the brew, also without the scale's timer; see [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **No dose.** While no dose is known (none weighed or remembered, none set) the line under the title reads *No dose yet* and a note says to weigh the coffee into the filter or to set the dose. The card shows no figures, table, plan or chart, and no countdown starts; it returns to the guidance once a dose is there. What counts as a known dose: [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **Countdown.** Starting the scale's timer with a pour-over profile chosen gives you 5 seconds to get ready. The card shows the pouring view at once, with an empty phase before 0:00 in the chart; the **Time** reads −0:04, −0:03 … and the seconds left are shown in the plot, to the right of that phase. The line under the title reads *Ready – brew starts soon* and the plan line stays empty until the brew time begins. **Next pour** already shows pour 1, due at 0:00. When the countdown ends the brew time begins at 0:00, even if you have not poured yet: pour 1 is then due and the plan line reads how far you are behind it ("12 g behind plan"), growing until the water comes. If you start to pour during the countdown, it ends there (a gain of at least 3 g that holds for a second) and the brew time begins where the weight left its level, so nothing is lost; the card follows the backend and never ends the countdown on the weight alone. A weight that jumps and comes back (the knock of the timer button, a tap) is no gain: the countdown goes on and nothing is counted. Stopping or resetting the timer during the countdown ends it like a stop before the first pour. From the timer start on every gain in weight counts as water, so weigh the dose before you start the timer. Without a timer start there is no countdown: the brew time begins with your first pour, as before.
- **Pouring.** From a recognised dose (also without **Prepare brew**) the card shows the guidance:
  - **Head.** The title, the recipe (or, without one, the profile), a **Live** mark that appears when the brew time begins, the **Done** button where espresso has *Stop brew* (no confirmation; it ends the brew), and the pour as a bar of segments ("Pour" ● ● ○). Under it the date and a line with the bean, the grind setting, the dose, the ratio and the temperature.
  - **Poured** shows the weight poured, how much is still to go (or "Target reached", then "Final weight" once the last pour is over), a progress bar and the distance to the plan in words ("on plan", "16 g behind plan", "9 g ahead of plan"). Between the first rise of the weight and the confirmed start of the run (about 2.5 s) it already shows the weight over the starting weight, so the figure moves while you pour and does not jump afterwards; without a known starting weight it stays at 0. The line is coloured only when you have to act: behind plan, or far ahead of it.
  - **Target** is the weight of the running pour. As soon as it is reached, or you pause, it becomes **Next target** with the next pour's weight ("Pour 2 · from 0:30"), so you can get ready. **Next pour** counts down to the next pour's start (the last five seconds are highlighted); in the last pour it reads "Last pour" and, once the pouring has ended, "Let it drain" with the time until the target time begins or ends, and after its end the time since then ("+0:10 · over the target time", calm, no alarm). The pouring has ended when you are in the last pour, the water has stopped and the weight is within 3 g of the final target: a pause further below it, e.g. at 151 of 225 g, is just a pause. **Time** is the running time.
  - **No verdict on the pace.** The card does not rate your pace and has no action line: the chart carries it. Compare the weight line with the dashed target ramps and the hatched target pace range; the plan line under **Poured** says in words how far you are from the plan.
  - **Chart.** The weight is the heavy line, the pace a thin line with a tinted area, the **target** a dashed line of ramps (during the countdown the chart starts 5 seconds before 0:00 with the empty countdown phase): from each pour's start it rises with the middle of the pour's pace range up to the pour's target, then stays; without a range it rises evenly until the next pour (the last one until the target time begins). A target the pace cannot reach in time ends where the pace gets it. The **target pace range** of the running pour is hatched over the length of its ramp. The target time is a tinted, named zone, the pours are marked with their numbers, the "now" line stands at the running clock and carries the weight and the pace (the curves end at the last point received). The curve starts at the first water (the first update of a run carries the curve since then); a very long run is thinned evenly, and the time ticks (30 s, then 1, 2, 5, 10 … minutes) never overlap. On a very narrow card the target time is named by its range above the plot. The axes stay put: time to the end of the target time plus 10 %, weight above the final target, pace above the highest range; the ticks of both value axes sit on the same grid lines. The countdown and the time run on in the browser between updates; the server's value wins at each update. Colours are the theme's, and nothing depends on colour alone.
- **After the end.** The card goes back to the history with the new brew on top, as after an espresso. A stored pour-over brew shows four figures (**Dose**, **Water** with "Target 225 g · +6 g", **Ratio**, **Time**), and the chart with the curves, the target ramps, a pace range for every pour and the end as a mark on the time axis. Brews stored before the pace ranges were kept show an even rise and no range. A run that was not stored (too short, too little water) is noted once.

On a narrow card the figures use two columns and the legend wraps.

The card shows only one brew view at a time: while an espresso brew runs, the espresso view has priority. The brew card needs no setting for pour-over.

## Full screen while active

With `expand_when_active: true` the card lifts itself out of its place while it is active, that is while the ready view shows ("Prepare brew" on, no brew yet) or a brew runs, including its tail, or a pour-over is in its dose or pouring phase (also without "Prepare brew"); replaying a stored brew does not count.

- It then covers the dashboard view below the app header (the whole screen in kiosk mode), keeps the view's padding, lies on an opaque backdrop in the theme's background, and the chart fills the height whatever `chart_height` says.
- Its place in the grid keeps its size, so nothing below moves.
- When the brew ends (or "Prepare brew" is turned off), the card shrinks back into its place and shows the saved brew; `chart_height` applies again.
- Opening and closing are animated; it opens instantly with the system's "reduce motion" setting and whenever the card appears while already active (page opened, or the dashboard view switched back, during a brew or with "Prepare brew" on).
- While the card is expanded, swiping or scrolling on it does not scroll the dashboard underneath.
- The card never expands in dashboard edit mode or in the card editor.

This replaces two card instances with section visibility conditions.

## Stored brews

**Swipe between brews.** On touch devices you can swipe between the stored brews: to the right for the older one, to the left for the newer one.

**Smoothed flow.** A stored brew also gets a second, calm flow line (dotted, "Smoothed flow" in the legend; the hover readout adds its value as `(Ø 2.1)`). Since the whole brew is known, it is centred rather than trailing: single outlier frames are replaced, the weight is fitted non-decreasing, and the flow is the slope of a Gaussian-weighted local fit (σ 2.5 s). It spans the brew from the first drop to the brew end (auto-stop cut, else timer stop), so the drips after the cut do not pull it down. Not shown live, in the ready view or during a replay.

**Recipe chip.** A brew saved with a [recipe](../README.md#recipes) chosen shows the recipe's name as a chip next to the title (pointing at it: "Recipe of this brew", with "changed from the recipe" when the settings differed from it at the brew's start). Brews without a recipe show none.

**Detail line.** Under the date of a stored brew the card shows its bean, its grind setting (plain text, only when the brew stored one; with the decimals of the step in force at the brew, e.g. `14.0` at step 0.5; older records without a step: the value's own decimals), its pump profile and [metrics](brews.md#brew-metrics), e.g. `Kenya · Grind setting 14 · Allongé · first drop 8.8 s · peak flow 3.3 g/s · Ø 2.8 g/s ±19 %`; parts that are not known are left out. Long bean and profile names are shortened with an ellipsis, the measurements always stay complete; on a narrow card the line takes two rows (bean, grind setting and profile above, the measurements below) and the buttons (brew switch, delete, replay, browse) move to a row of their own below the title and the recipe, so both stay readable. The brew switch keeps its full text there and shortens to a short word, on a very narrow card to a play or stop symbol; the full text stays as its tooltip and accessible name. The pump profile is the one the brew started with, shown when a machine switch or a pump power entity is set up (with the scale alone there is none); older brews may not have one. During a live brew the line shows the running brew's profile.

**Target.** Under the yield of a stored brew the card shows the brew's stored target (`target`, see [Stored brew](brews.md#stored-brew)), with "(profile)" when it came from the last phase's exit of the pump profile (`target_source: profile`, see [Target from the pump profile](auto-stop.md#target-from-the-pump-profile)): "target 48.6 g (profile)". Nothing is shown for brews stored without one (auto-stop off, or saved before).

**Ratio.** Stored brews show the ratio with two decimals (`1:2.43`), as saved.

**Replay.** The play button next to the brew navigation plays a stored brew back in real time, exactly like a live brew (curves building up, growing axes, time, flow and weight). The stop button ends it early; a brew that starts in the meantime takes over the card.

**Delete.** The bin icon next to the navigation of a stored brew deletes that brew after a confirmation in the card ("Delete the brew of Nov 23, 07:47 PM?"; for a brew the auto-stop learned from, followed by "It is also removed from the auto-stop learning."). The card then shows the next older brew (or the newer one if it was the oldest). The icon is not shown in the live view, the ready view or during a replay. It calls the [`delete_brew`](services.md#coffee_assistantdelete_brew) service; the totals are not reduced.

## Pump power band

For brews with a pump relay start, the card uses the shot time (from the relay start) for the time and the first drop. With the pump throttle or a pump profile it draws the pump power as a step line in a band under the chart (dashed when only observed, i.e. the integration did not control the pump: mode `observe` or no usable pump entity; the legend key too), names the profile in the legend and marks the target shot time of the Target time throttle. Pointing at the chart also shows the pump power at that time ("Pump 62 %") with a marker on the line, only when the pump was controlled (an observed power was never set). The band, its legend key and the hover value need a *Pump power* entity: without one the power is neither set nor read, and nothing is drawn.

The line is yellow by default; the theme variable `coffee-assistant-pump-color` changes it (fallback `yellow-color`). A shot the throttle found too fast (it triggered, also in `observe`; `grind_finer` in the record) shows **grind finer** under the time, a skipped profile "*profile* skipped (not prepared): full power" under the time. Details: [Pump control](pump-control.md).


## Profile preview (tile feature)

A tile feature for the **Brew profile** select: under the select's own dropdown it shows the selected profile's pump power course; for *Target time* (the adaptive throttle, it has no fixed course) the **Target shot time** and for *Standard* the **Standard pump power** of the same station as − value + buttons instead. Under every view a **Brew Ratio** row sets the target ratio ("1 : 2.8", − and +); for a profile whose last phase ends the shot a **Target** row instead (read-only; with a [recipe chosen](#recipe-select-tile-feature) you can set it with − and +), for an own profile without such an exit a read-only **Manual** row (stopped by hand). Under the preview, an own profile's values marked *adjustable in recipe* get a row each, see [below](#recipe-select-tile-feature). It follows the profile when you change it. Part of the card's resource, no extra setup. Screenshot: [README, Profile preview](../README.md#profile-preview).

With a [pour-over profile](../README.md#pour-over-profiles) chosen in the select, the feature draws that profile's water over time instead (the pours as ramps, the target time) and gives the **Ratio** and **Temperature** rows, see [Recipe select](#recipe-select-tile-feature).

```yaml
type: tile
entity: select.<your scale>_pump_profile
features:
  - type: select-options
  - type: custom:coffee-assistant-profile-preview
grid_options:
  rows: auto   # sections view: let the card grow with the preview
```

In a sections view the grid sizes a tile card from the number of its features, one feature row each; the preview is taller than one row and would overflow into the next card, so the card needs `rows: auto`.

From top to bottom:

- **Chips:** at every phase end what ends that phase, centred on the border: its exits in their order, then its duration, separated by " / " — "1.5 g / 12 s" (the cup weight the scale shows, after the tare), "≥ 1.5 g/s" or "≤ 0.8 g/s" (the scale flow, counted after the first drops), "1 : 2" (× the brew's dose); "≤" before a weight or ratio exit that ends the phase when the value falls to it. Only a duration: "30 s"; flow values with the decimals they have ("2.25 g/s"). At the right end the exits of an open last phase (one with a maximum over 60 s, e.g. "1 : 2.7"; always shown) and "Target weight": the last phase runs until the auto-stop ends the shot — the latter only when the auto-stop has a target (a machine switch and a target ratio or yield); when the last phase's *weight ≥* or *ratio ≥* exit is the shot's target ([Target from the pump profile](auto-stop.md#target-from-the-pump-profile)), the end chip shows that target instead, e.g. "Target 1 : 2.7", and that exit is not repeated as a phase exit; a last phase with a maximum of up to 60 s carries it in its own chip ("Target 1 : 3 / 60 s"); without exits and without a target there is no end chip. Chips that would overlap are moved apart, at most half their width from their border; what still does not fit is left out whole, never shortened (first the end chip, then the latest chip in the way): no chip rather than one that tells only part of what ends a phase. A ratio exit is shown even though the engine ignores it in a brew without a detected dose.
- **Graph:** what the integration would set: steps and ramps with their curves. The height is **profile %**: 0 % is the *Pump minimum* (the lowest power at which the pump delivers), 100 % full power — the integration scales the profile onto that range, see [Pump minimum and scaled powers](pump-control.md#pump-minimum-and-scaled-powers). A **pause** (pump off) is drawn apart from 0 %: a dotted line on the axis under an unfilled, dashed frame, never a solid line; a pause that may end early (exits) has a stronger dashed frame; a very short pause keeps a visible width. A pause right after a pause stays off (no ramp between them). A phase with a set pump power is always a solid line drawn to its maximum duration, also when a weight, flow or ratio exit may end it earlier (every phase has an exit, at least its duration); its ramps too. Hatched over the full height: a flow phase (the controller sets the power live), with its target flow in the middle (left out where the area is too narrow), and a transition that starts from it; a flow phase with an exit (weight, flow or ratio) gets a dashed outline. With the **Flow at 100 %** setting (see [Pump control](pump-control.md#how-to-measure-the-flow-at-100-)) a flow phase is hatched only up to the height its flow needs on the profile % axis (flow ÷ flow at 100 % × 100, at most 100 %: the pump model works in profile % too, with no flow at 0 % = the pump minimum), and the transitions into and out of it are drawn as curves like any other. The profile editor draws its preview the same way, with the same chips and wording. The end fades out (its length there is not a time). Fine ticks at the phase borders, no axis labels.
- **Names:** each phase's `name`, centred under its section including its own transition (the engine runs a phase's transition from that phase's start); cut with an ellipsis, left out where too narrow. The return to full power after a short last phase is no phase and has no name.
- **Labelled inputs:** Target time shows "Target time" and Standard "Pump power" next to a compact − value + (like the Brew Ratio row), right-aligned, the label outside the grey area.
- **Standard:** the *Standard pump power* instead of a graph, operable only when the pump power is really controlled (mode `throttle` and a pump power entity that is available); otherwise greyed out at a fixed 100 % with disabled buttons (that is what the pump then runs at). It follows mode, options and the pump's availability without a page reload.
- **Brew Ratio:** the target ratio of the same station ("off" at 0, "–" while unavailable); no row without that entity. Without the Target time or Standard number the row is shown alone.
- **Target from the profile:** when the selected profile's last phase has a *weight ≥* or *ratio ≥* exit and the auto-stop has a target (a machine switch), that exit is the shot's target and the Brew Ratio does not apply to it. Instead of the Brew Ratio row the tile shows a row "Target 1 : 2.7 (from profile)" ("Target 40 g (from profile)"; with both "Target 1 : 2.7 or 40 g (from profile)"), with a chosen recipe's value for the exit when it is adjustable in recipe; marked "modified" like the other rows when the current value differs from the chosen recipe's. It is read-only until you choose a recipe of the active profile and the exit is *adjustable in recipe*: the row then has − and + (labelled just "Target", one row for each such exit, see [Adjustable values](#recipe-select-tile-feature)); otherwise change the value in the profile editor. If only some of the shot-ending exits are marked, the readable "Target … (from profile)" line stays for all of them and each marked exit also has its own row named after its phase and field (as in the [adjustable values](#recipe-select-tile-feature)); if all are marked and no recipe is chosen, each exit gets its own readable "Target … (from profile)" line. Built-in profiles stay as they are. Without a machine switch the normal Brew Ratio row shows.
- **Manual:** an own profile whose last phase has no *weight ≥* or *ratio ≥* exit is [stopped by hand](auto-stop.md#own-profiles-without-a-target-stop-by-hand): instead of the Brew Ratio row the tile shows a read-only row "Manual" ("Manuell"), also without a machine switch, and the graph has no "Target weight" chip. Built-in profiles always keep the Brew Ratio row.

Profile and phase names follow Home Assistant's language (built-ins; imported ones as they are). The preview shows the selected profile whatever the mode, the pump entity or *Prepare brew*, in the same colour as the card's pump line (`coffee-assistant-pump-color`).

## Recipe select (tile feature)

A tile feature for the **Brew profile** select: the station's **Recipe** select as a dropdown with a recipe icon, meant as the first row of the recipe tile, followed by a ⋮ button. It looks and works like Home Assistant's *Select options* feature; "—" is no recipe. It finds the recipe select of the same station by itself and stays hidden without one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-tile-dark.png">
  <img alt="Recipe tile for the Brew profile select with all five features: the recipe Tres Potros Turbo with its menu button, the bean 19grams Tres Potros, the pump profile Turbo, its preview (full power until the target 1 : 3 or 30 s), the row Target 1 : 3 (from profile), grind setting 17 and dose 16.0 g" src="profile-tile-light.png" width="480">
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
  - type: select-options
  - type: custom:coffee-assistant-profile-preview
  - type: custom:coffee-assistant-grind-select
grid_options:
  columns: full
  rows: auto
```

A recipe is a bean, a pump profile with its settings, a brew ratio, a grind setting and a dose (see [Recipes](../README.md#recipes)); the tile chooses and shows them. The course of a profile itself is set in the [profile editor](#profile-editor-card). The three `none` actions keep the tile from opening more-info; the *Select options* feature keeps the pump profile dropdown in the tile.

- **modified:** a badge in the dropdown when the current bean, pump profile, brew ratio or one of the recipe's settings differs from the chosen recipe. The profile preview marks the changed **Brew Ratio**, **Target time** or **Pump power** row (label and outline in the theme's warning colour), the bean select its dropdown. The pump profile dropdown is not marked; a different profile shows only through the badge.
- **Grind setting:** a feature of its own, `custom:coffee-assistant-grind-select`, see [Grind setting](#grind-setting-tile-feature) below.
- **Adjustable values in the recipe tile:** every value of your own profile marked *adjustable in recipe* in the [profile editor](#profile-editor-card) (a phase's pump power or flow, its maximum duration, an exit value) gets a row "Phase · Value" (e.g. "Bloom · Pump power") with − and + under the profile preview, in the order of the phases. The exit that ends the shot is the **Target** row. With a recipe of the active profile chosen the rows can be set: the step buttons work like the grind row (taps show at once and are sent once you pause, a value from elsewhere wins), within the limits of the profile editor (flow at least 0.1, duration at least 0.5 s), and the buttons stop at the limit. A changed value marks its row and the recipe as **modified**; *Save* stores it in the recipe, choosing the recipe again drops it. Saving the profile in the editor drops it only for a value whose definition changed or that is no longer marked *adjustable in recipe*; the other values stay. The value counts from the next brew on; a brew that is running is not changed. Without a chosen recipe, or with one for another profile, the rows only show the values the profile runs with. Built-in profiles have no adjustable values.
- **Pour-over profiles in the recipe tile:** the *Brew profile* dropdown lists the [pour-over profiles](../README.md#pour-over-profiles) after the pump profiles (the built-in ones first, then your own). The dropdown itself does not mark them (Home Assistant's select feature takes its labels from its own contexts since frontend 20260930, so a card cannot change them); the tile does: with a pour-over profile chosen (with or without a recipe) the tile is laid out like the espresso tile, in the same order, and the profile is the one in the shared profile dropdown (there is no profile line of its own). Where the espresso tile shows the pump profile preview and the pump rows, it shows the profile's **preview** (water over time, with the target time) and two rows: **Ratio** (1 : 10 to 1 : 20, step 0.5) and **Temperature** (70 to 100 °C, step 1). With a recipe of this profile chosen the rows have − and + and work like the adjustable values above (taps show at once and are sent once you pause, a value from elsewhere wins, a changed value marks its row and the recipe as **modified**, *Save* stores it, choosing the recipe again drops it). Without a recipe, or with one for another profile, the rows only show the values the profile runs with, as for the espresso rows. The grind setting and the dose follow as for espresso, and the last line of the tile gives the final water (dose × ratio, once a dose is set), the target time and the profile's default ratio and temperature, e.g. *Final water 225 g · Target time 2:00–2:30 · Default 1 : 15 · 93 °C*. The buttons are locked while the tile still shows the previous choice's values. Choosing a different profile drops the ratio and temperature you changed by hand.
- **⋮ menu:** **Save** (the current settings into the chosen recipe), **Save as new recipe…**, **Discard changes** (sets the chosen recipe again), **Rename…**, **Delete…**. Entries that need a chosen recipe are disabled without one; *Discard changes* is offered only while modified. Only *Delete…* asks for a confirmation.
- **Save as new recipe…** opens a dialog with the name (suggested *<bean> <pump profile>*, e.g. *Pacandé Caicedonia Blooming* — built-in profiles by their name in the UI language, your own by their label; only the profile without a bean; numbered *(2)*, *(3)* … when taken; at most 60 characters — a long bean name is shortened with "…", the profile stays whole; the suggestion is selected, so typing replaces it) and the values it takes over: bean, pump profile, brew ratio, the grind setting (when set), the dose (when set) and the profile's settings. For a profile whose last phase ends the shot the brew ratio does not apply: the dialog leaves it out (the recipe stores the current ratio anyway and ignores it), and the exit is listed if it is adjustable in recipe. With a recipe for a **pour-over profile** the dialog lists the same kind of values: bean, the pour-over profile (shown as *Pour-over profile*), the ratio and temperature as they run now, the grind setting and the dose. An empty name, or one that is taken or not allowed, is refused with the reason in the dialog (also when renaming). The dialog also notes that a target shot time is set as the *Target shot time* setting and stays there without a recipe.

All colours come from the theme (warning colour for "modified", error colour for delete, the primary colour for the dialog's buttons). The menu opens under the ⋮ button above the dashboard (it closes when the page scrolls); in older browsers (e.g. Safari before 17) it opens as a small dialog instead. The name dialog opens over the dashboard.

## Grind setting (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-grind-select`): the station's number *Grind setting* as a row with − / value / +, meant as the last row of the recipe tile, under the profile preview (see the YAML above). It finds the number of the same station by itself and shows nothing without one (an integration older than).

- "—" while not set; from there only + starts (at the range's minimum), − is disabled; + stops at the maximum, − at the minimum clears the value ("—", through the service `clear_value`; the button is then labelled *Clear grind setting* for screen readers). Taps show at once and are sent once you pause (about 0.4 s), so fast tapping loses nothing; no confirmation. Before any action in the recipe feature of the same station (choosing a recipe, a menu entry, a dialog) a waiting value is sent first, so *Save* stores it and the dialog lists it. A value from elsewhere (an automation, a recipe, *Discard changes*) wins: while taps wait or are on their way, any value that is not the confirmation of one the row sent drops them, and the row shows it; a value of the row's that was already confirmed counts as from elsewhere when it comes again. Choosing a recipe or any menu action ends the tap series (a waiting value is sent first); taps that end on the value the number ends with anyway send nothing. A value outside the range (after narrowing it in the options) is shown in the warning colour, the first step towards the range lands on its edge. When it differs from the chosen recipe the row is marked like the other recipe values; a recipe without a grind setting clears it when chosen ("—"), so any value set then is marked. The row is 32 px high; at 390 px width the tile with all five features fits without horizontal scrolling.
- **Dose**: a second row under the grind setting in the same feature, for the station's number *Dose* (the dose a brew uses when none was weighed). It works like the grind row: steps of 0.5 g, shown with the unit, "—" while not set, from "—" only + starts, at the dose of the last brew (the number's attribute `first_step`: rounded to 0.5 g, within the range; without one the minimum), − at the minimum clears it again (labelled *Clear dose*), marked when it differs from the chosen recipe, sent before any recipe action. Without the number (older integration) only the grind row shows; the feature needs no new configuration. The brew card shows a set dose like a weighed one, without a mark.
- The grind feature and the recipe feature of the same station share one state per grind number (in the card's module), so the order of operations holds across both features, and in several tiles of the same station.

## Profile editor (card)

A card of its own to create and change pump profiles without writing JSON. Part of the card's resource, no extra setup.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Blooming (copy): the preview of its pump course with the phases Fill, Bloom and Flow, the collapsed phases Fill and Bloom, and the open phase Flow with pump Flow 2.2 g/s, a linear transition of 5 s, a maximum duration of 120 s and the exit condition Ratio ≥ 2.7, adjustable in recipe, which ends the shot" src="profile-editor-light.png" width="720">
</picture>

```yaml
type: custom:coffee-assistant-profile-editor
entity: select.<your scale>_pump_profile   # optional with a single scale (any entity of the scale)
profile: allonge                           # optional: the profile shown first (id or label); default the active one
grid_options:
  columns: full
  rows: auto
```

From top to bottom:

- **Header:** the profile to edit (built-in profiles first, then your own), a badge *built-in* or *own*, **modified** while there are unsaved changes, and the buttons **Save**, **New**, **Duplicate** and **Delete** (on a phone *New* and *Duplicate* are icons). Choosing another profile, or *New*, while there are unsaved changes asks first: **Keep editing** or **Discard**.
- **New** starts an own profile from scratch: no phase yet, the name "New profile" ("Neues Profil"; numbered "New profile 2", … when taken — you can change it, a name a built-in or another profile has is refused at the name field when saving). The chooser shows it as "(not saved yet)" until it is saved; nothing is stored before. **Save** stays disabled until it has at least one phase, and the phase list says "At least one phase". Without a *weight ≥* or *ratio ≥* exit in its last phase it is [stopped by hand](auto-stop.md#own-profiles-without-a-target-stop-by-hand).
- **Name** of your own profile. Built-in profiles are read-only: their fields are shown but cannot be changed; **Duplicate** makes an editable copy ("Standard (copy)"); the copy of a built-in gets *Ratio ≥ <the original's ratio>* (the ratio the built-in would stop at if chosen now: for the active profile the ratio in use (also after changing it by hand while a recipe is chosen); otherwise the chosen recipe's ratio if that recipe uses this built-in, else the active bean's remembered ratio for it, else the bean's ratio, else (no bean) the Brew Ratio; none at 0) in its last phase (adjustable in recipe), so it stops like the original — delete that exit to stop the copy by hand. *Target time* cannot be duplicated: it is an adaptive throttle, not a course of phases. Duplicating your own profile while it has unsaved changes opens the copy with those changes (still to be saved); the original stays as stored.
- **Preview:** the pump power course of the profile as you edit it, drawn like the [profile preview](#profile-preview-tile-feature) (redrawn a moment after each change). The phase that is open below is highlighted. **Tap a phase in the preview** to open it in the list (the open one closes) and scroll to it; very short phases can be tapped too.
- **Phases** (1–20) as cards. A closed card shows one line: pump, maximum duration and exits. One card is open with the full form:
  - **Name** of the phase (at most 40 characters);
  - **Pump:** *Power* (0–100 %, profile %: a hint under the field says "0 % = pump minimum (F %)", or without a measured pump minimum "Pump minimum not measured: 0 % = pump at 0 %; use Pause for a bloom"), *Flow* (g/s, a target on the scale flow) or *Pause* (pump off; its own kind, no longer 0 %). The editor saves profiles in the current format (`x_format: 2`, see [Profile format](pump-control.md#profile-format));
  - **Transition:** *instant*, *linear*, *ease-in*, *ease-out* or *ease-in-out*, with its duration (s);
  - **max. duration** (s, required): the phase ends at the latest after it;
  - **Exit conditions** (0–8): *Weight* (g), *Flow* (g/s) or *Ratio* (× the dose), *≥* or *≤*, a value. The first one met ends the phase. In the **last** phase a *Weight ≥* or *Ratio ≥* exit ends the shot instead — with a machine switch configured, a note under it says so ("Ends the shot. Without a target in the last phase the shot is stopped by hand."), and the preview's end chip shows it as the target. An own profile whose last phase has no such exit shows the line "Stopped by hand: the last phase has no target (Weight ≥ or Ratio ≥)." under its name.
- **Reorder** a phase by dragging its handle, with the arrow keys on the focused handle, or with the up and down buttons of the open card. **Add phase** appends one, the bin removes the open one.
- **Recipe values:** while a recipe is chosen whose values run instead of the profile's (see below), each such field shows the recipe's value under it, e.g. "Recipe Morning: 70 %". The field itself keeps the profile's stored value.
- **Adjustable in recipe** (own profiles only): a switch next to a phase's pump power or flow, its maximum duration and each exit value. Switched on, the value becomes one of the profile's settings that a [recipe](../README.md#recipes) stores, and with that recipe chosen it can be set in the [recipe tile](#recipe-select-tile-feature) (−/+ under the profile preview). See [Recipes with your own profiles](../README.md#recipes-with-your-own-profiles).

Values can be typed (comma or point as the decimal sign) or changed with − and +. Problems are shown at the field (e.g. "Must be > 0 and ≤ 600 s"), the phase card is outlined and the header says how many there are; the profile is not saved while any remain. A name that another profile has is refused. **Save** stores the profile under the same id: beans, recipes and the profile select keep it, also after a rename. If the profile was changed elsewhere since you opened it (another device, an import), saving is refused and **Reload** shows the stored version. **Delete** asks for a confirmation; a profile a recipe uses cannot be deleted and the card names the recipes. Pressure options are not offered (no pressure sensor).

On a phone the form uses one column, the transition is a dropdown and the switch is labelled *Recipe*; buttons and fields are sized for touch. All colours come from the theme: fields and surfaces are mixed from the text and card colours, selection from the primary colour, problems in the error colour, the curve in the pump colour (`coffee-assistant-pump-color`). Texts follow Home Assistant's language (English or German).

### Pour-over profiles in the profile editor

The editor edits [pour-over profiles](../README.md#pour-over-profiles) too. The profile chooser lists four groups: pump profiles (own, built-in) and pour-over profiles (own, built-in), each entry marked with its kind. **New** first asks for the kind (*Pump profile* or *Pour-over profile*); the kind cannot be changed afterwards, and **Duplicate** keeps it.

<!-- screenshot: pour-over profile open in the profile editor, light and dark -->

- **Fields:** name, default ratio (1 : x, steps of 0.5), default temperature (steps of 1 °C) and the target time from – to (`m:ss` or seconds).
- **Pours** (one to ten): each has a **start** (`m:ss` or seconds; the first is 0:00 and fixed), a **share of the final water** in percent (two decimals), and optionally the **slowest** and **fastest pace** in g/s. Next to the share the grams for the **dose for the preview** you enter are shown. That dose is only for viewing: the profile has no dose, the grams follow the dose of the recipe. The last pour's share is fixed at 100 % (*end = dose × ratio*); adding a pour moves the former last one to an intermediate share. Pours can be added and removed.
- **Preview:** the water over time for the dose and ratio shown, with each pour's ramp, the pace ranges and the target time, in the same style as the pump profile preview.
- **Built-in profiles** (One and Done, Two and Done) are read-only; **Duplicate** makes an editable copy. **Save** keeps a profile under the same id, so recipes and the profile select keep it, also after a rename. If it was changed elsewhere since you opened it, saving is refused and **Reload** shows the stored version. **Delete** asks for a confirmation; a profile a recipe uses cannot be deleted and the card names the recipes. A name that another profile has (pump or pour-over) is refused. Every value is checked as the integration checks it; the message appears at the field.
- Saving the profile that is chosen drops the ratio or temperature you changed by hand in the recipe tile for every value whose default changed.

## Pour-over editor card (replaced)

The card `custom:coffee-assistant-pourover-editor` of 1.1.0b1 no longer edits anything: if a dashboard still has it, it shows a note that it was replaced by the [profile editor](#profile-editor-card), where pour-over profiles are created and changed. Replace it with `custom:coffee-assistant-profile-editor`.
