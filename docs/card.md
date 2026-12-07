# Brew card

Reference for [Coffee Assistant for Home Assistant](../README.md). The card shows the **flow rate** of a brew over time, with the weight as a second curve. You can also browse the stored brews in the card.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brew-card-dark.png">
  <img alt="Brew card showing a real espresso: 16.0 g dose, 48.7 g yield (target 48.0 g from the profile), ratio 1:3.04, 25.6 s shot time, with the recipe chip, the Start brew button, bean, grind setting, pump profile Slow soup, shot metrics, the smoothed flow line and the pump power band" src="brew-card-light.png" width="720">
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

## Resource

For dashboards in storage mode, the integration registers the card as a dashboard resource automatically. The resource URL contains the version as `?v=`. Thus browsers load the new card after an update.

For dashboards in YAML mode, add the resource manually:

1. Add the resource to your YAML configuration.
2. Add the version of the integration as `?v=`.
3. Change the version with each update.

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

**`chart_height`.** Without this option, the chart is 200 px high. A number sets the height in pixels (100–2000). With `fill`, the card fills the rest of the screen:

- The chart becomes larger until the card ends at the bottom of the visible window. It is never less than 200 px.
- The chart adapts when the window size changes or the device rotates.
- The live figures (time, flow, weight) become larger.

`fill` is for a dashboard section that is visible only during a brew, for example on a tablet next to the machine. With a custom height, the row of the card in a sections view becomes larger with the card (`rows: auto`). The card editor does not accept other values and shows an error.

**`flow_smoothing`** (seconds, default `3`). The flow value of the scale has two problems:

- It is 1–1.5 s later than the weight. The scale calculates it as a trailing regression over approximately 3 s.
- During a brew, the weight can decrease by a few grams after upward jumps.

With `flow_smoothing`, the card calculates the flow curve from the weight:

- The weight can only increase. The card ignores a decrease and keeps the last maximum.
- The flow at each point is the slope of that weight over the previous `flow_smoothing` seconds.
- Until the weight increases by more than 1 g for the first time, the flow is 0.
- The card uses only earlier readings. Thus in live mode, a point does not change after the card draws it. Exception: [held-back data](brews.md#brew-detection).

The dashed weight curve, the hover readout and the live flow and weight figures use these values. The axes become larger with them. `0` shows the raw flow and weight of the scale. The stored profiles and the `Flow rate` sensor do not change. The card editor does not accept values outside 0–10 and shows an error.

**`expand_when_active`** (default off): see [Full screen while active](#full-screen-while-active).

## Brew button

If the station has a **Brew** switch, the header of the card shows a button *Start brew* / *Stop brew*.

- The button shows the state of the switch. On = a brew runs, also if something else started it.
- The button turns the switch on or off. This starts or ends a brew, as when you turn the switch on or off manually (see [Brew switch](brews.md#brew-switch)). The label and the state change when you tap. If the call fails, the button goes back. A second tap while the call runs does nothing.
- While the switch is unavailable, you cannot use the button.
- With more stations, set `device_id` (or `entry_id`). Then the card knows which switch to use. Without a target, the card does not show the button.

With a station in [basic mode](brews.md#basic-mode), the card shows a line below the header. The line tells that the auto-stop is less precise in this mode. The line appears in the ready view and during a brew. It does not appear while you browse stored brews.

## Live mode

When a brew starts, the card changes to this brew. This also occurs while you look at an older brew.

- The card shows the elapsed time, the flow rate and the weight in large figures.
- It draws the flow curve and the dashed weight curve while the data arrives.
- The axes start at an espresso range (30 s, 3 g/s, 40 g). They can only become larger.
- If the scale disconnects during the brew, the card tells you. The card continues when the scale connects again.
- If the connection to Home Assistant is lost, the card tries again automatically.

When the brew ends, the card shows the saved brew with dose, yield and ratio. Some runs are not saved, for example if they are too short or have too little yield. The card shows a short message for such a run and then shows the latest brew again.

If the auto-stop is on, the card shows the **target** of the brew in small text below the weight, for example `target 40.0 g`.

## Ready mode

Turn on **Prepare brew** (`switch.kitchen_prepare_brew` for a station with the name "Kitchen") directly before a brew. You can do this manually or with an automation.

While the switch is on and no brew runs, the card shows the live view with these items:

- empty axes (30 s, 3 g/s, 40 g)
- time, flow and weight at 0
- the dose for the next brew: the weighed dose as in brew detection, or "–"
- the text "Ready – brew starts soon"
- if the auto-stop is on: the target for the next brew (ratio × the dose, or the *weight ≥* exit of the profile). If there is no target, the card shows "no target". The card shows changes of the target immediately.

When the brew starts, the curves appear in that view. When the brew ends, the switch turns off and the card shows the saved brew. If you turn off the switch without a brew, the card shows the brew history again. `chart_height: fill` applies as in live mode.

These events end a replay:

- You turn on "Prepare brew".
- A pour-over starts (dose or pouring phase).

The same switch also controls the [pump profiles](pump-control.md#prepare-brew-gate).

You can show a full-screen brew section only around a brew, without `expand_when_active`. To do this, make the section visible while the timer runs **or** the switch is on. Use section → Visibility, or YAML:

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

A pour-over is active in the same conditions as an espresso: while **Prepare brew** is on, during the countdown and during the brew. A weighed dose alone does not make it active.

## Pour-over guidance

If a [pour-over profile](../README.md#pour-over-profiles) is chosen (or a recipe that uses one), the card operates as for espresso. Usually it shows the stored brews. During a brew, it shows the brew. The views use the same frame as the espresso live view: title with the recipe or profile, figures, legend, chart. Thus they look the same, and `expand_when_active` and `chart_height: fill` operate the same.

**Title.** If you do not set `title`, the title names the type of coffee that the card shows:

- *Pour-over* (*Pourover* in German): while the card guides or waits for a pour-over, and for a stored pour-over brew
- *Espresso*: in all other cases

If you set a title, the card always shows your title.

- **Ready.** This view shows while **Prepare brew** is on and no brew runs.
  - The timer of the scale and the **Brew** switch turn on **Prepare brew** automatically and start the countdown (see below). If the start is cancelled, **Prepare brew** turns off again.
  - The card shows four figures: **Dose**, **Target** with the number of pours, **Ratio**, **Target time**.
  - The card shows a table of the pours of the profile: start, target weight, target pace.
  - The card shows a chart with the target ramp and the pace band of each pour.
  - This view has no history.
  - The figures show the values for the brew. If no dose is weighed, the dose has a label with its source: "recipe dose" or "Dose number". A weighed dose shows the same table.
  - The line below the title tells how the brew starts: *Start the scale's timer or turn on the Brew switch*. For the start of the brew, see [How a pour-over brew goes](../README.md#how-a-pour-over-brew-goes).
- **No dose.** This applies while there is no weighed dose, no recipe dose and no *Dose* number.
  - The line below the title shows *No dose yet*.
  - A note tells where to set the dose: weigh the coffee on the scale, or set the dose with the *Dose* number or in the dose row of the recipe.
  - The card shows no figures, table, plan or chart. No countdown starts.
  - When a dose is available, the card shows the guidance again.
- **Countdown.** When you start the timer of the scale or turn on the **Brew** switch, you have 5 seconds to prepare.
  - The card shows the pouring view immediately, with an empty phase before 0:00 in the chart.
  - The **Time** shows −0:04, −0:03 … The plot shows the seconds that remain to the right of that phase.
  - The line below the title shows *Ready – brew starts soon*. The plan line stays empty until the brew time starts.
  - **Next pour** already shows pour 1, due at 0:00.
  - When the countdown ends, the brew time starts at 0:00, also if you did not pour yet. Then pour 1 is due. The plan line shows how far you are behind it ("12 g behind plan"). This value increases until the water comes.
  - If you start to pour during the countdown, the countdown ends at that moment. The brew time starts where the weight left its level. Thus no data is lost.
  - A weight that jumps and comes back is not a pour, for example the knock of the timer button or a tap. The countdown continues and the card counts nothing.
  - These actions cancel the countdown: you turn off the Brew switch, or you stop or reset the timer that started the countdown.
  - From the start, each increase in weight counts as water. Thus weigh the dose before you start.
- **Pouring.** From the start of the countdown, the card shows the guidance:
  - **Head.** The head contains these items:
    - the title
    - the recipe (without a recipe, the profile)
    - a **Live** mark. It appears when the brew time starts.
    - the **Done** button at the position of *Stop brew* for espresso. It ends the brew without a confirmation.
    - the pour as a bar of segments ("Pour" ● ● ○)

    Below the head, the card shows the date and a line with the bean, the grind setting, the dose, the ratio and the temperature.
  - **Poured** shows these items:
    - the poured weight
    - the weight that remains, or "Target reached". After the last pour, "Final weight".
    - a progress bar
    - the distance to the plan in words ("on plan", "16 g behind plan", "9 g ahead of plan")

    The line has a colour only when you must act: behind plan, or far ahead of plan.
  - **Target** is the weight of the current pour. When you reach it or pause, it becomes **Next target** with the weight of the next pour ("Pour 2 · from 0:30"). Thus you can prepare.
  - **Next pour** counts down to the start of the next pour. The card highlights the last 5 seconds.
    - In the last pour, it shows "Last pour".
    - When the pouring ended, it shows "Let it drain" with the time until the target time starts or ends.
    - After the end of the target time, it shows the time since then ("+0:10 · over the target time"). This is neutral text, not an alarm.
  - The pouring ended when these conditions are true: you are in the last pour, the water stopped, and the weight is not more than 3 g below the final target. A pause farther below, for example at 151 of 225 g, is only a pause.
  - **Time** is the elapsed time.
  - **No verdict on the pace.** The card does not rate your pace and has no action line. The chart shows the pace. Compare the weight line with the dashed target ramps and the hatched target pace range. The plan line below **Poured** tells in words how far you are from the plan.
  - **Chart.** The chart contains these items:
    - The weight is the heavy line.
    - The pace is a thin line with a tinted area.
    - The **target** is a dashed line of ramps. During the countdown, the chart starts 5 seconds before 0:00 with the empty countdown phase.
      - From the start of each pour, the target increases with the middle of the pace range of the pour. It stops at the target of the pour and stays at that value.
      - Without a range, the target increases evenly until the next pour. For the last pour, it increases until the target time starts.
      - If the pace cannot reach a target in time, the ramp ends where the pace reaches the target.
    - The **target pace range** of the current pour is hatched over the length of its ramp.
    - The target time is a tinted zone with a name.
    - Each pour has a mark with its number.
    - The "now" line is at the current time. It moves with the clock, also during the countdown, and never moves back. Beside it, the chart shows the weight and the pace. The weight is the same value as the **Poured** figure. The pace is the value of the curve at its end, where its marker is.
    - The end of the curves follows the clock a short time behind the newest point, so that it moves all the time and does not stop between two points. If no new point arrives, the end stays at the newest point. In the replay of a stored brew, the end is at the replay time exactly, and the **Poured** figure and the value beside the line show the curve at that time.
    - When the run starts, the start of the time axis moves smoothly from the countdown to 0:00.
    - The curve starts at the first water. The first update of a run contains the curve from that point.
    - For a very long run, the card removes points evenly. The time ticks (30 s, then 1, 2, 5, 10 … minutes) never overlap.
    - On a very narrow card, the card names the target time by its range, above the plot.
    - The axes start at: time to the end of the target time plus 10 %, weight above the final target, pace above the highest range. They grow only if the brew needs more room, for example a longer brew or a faster pace, and then they change smoothly. The ticks of the two value axes are on the same grid lines.
    - With the system setting "reduce motion", the chart does not move smoothly: the end of the curves and the axes change at once, and the "now" line changes once a second.
    - Between updates, the countdown and the time continue in the browser. At each update, the card uses the value of the server.
    - The colours come from the theme. No information depends only on colour.
- **After the end.** The card shows the history again with the new brew on top, as after an espresso.
  - A stored pour-over brew shows four figures: **Dose**, **Water** with "Target 225 g · +6 g", **Ratio**, **Time**.
  - The chart shows the curves, the target ramps, a pace range for each pour and the end as a mark on the time axis.
  - Brews from before the version that stores the pace ranges show an even increase and no range.
  - If a run was not stored (too short, too little water), the card shows a message one time.

On a narrow card, the figures use two columns and the legend wraps.

The card shows only one brew view at a time. While an espresso brew runs, the espresso view has priority. The brew card does not have a setting for pour-over. It is not necessary.

## Full screen while active

With `expand_when_active: true`, the card moves out of its place while it is active. The card is active in these conditions:

- The ready view shows ("Prepare brew" on, no brew yet).
- A brew runs, with its tail.
- A pour-over counts down or pours.

The replay of a stored brew does not make the card active.

- The expanded card covers the dashboard view below the app header. In kiosk mode, it covers the whole screen. It keeps the padding of the view and lies on an opaque backdrop in the background colour of the theme. The chart fills the height, independent of `chart_height`.
- The place of the card in the grid keeps its size. Thus nothing below moves.
- When the brew ends (or "Prepare brew" turns off), the card returns to its place and shows the saved brew. `chart_height` applies again.
- The card opens and closes with an animation. It opens immediately in these cases:
  - The "reduce motion" setting of the system is on.
  - The card appears while it is already active. For example, you open the page or return to the dashboard view during a brew or with "Prepare brew" on.
- While the card is expanded, a swipe or scroll on the card does not scroll the dashboard below it.
- The card never expands in dashboard edit mode or in the card editor.

This replaces two card instances with section visibility conditions.

## Stored brews

**Swipe between brews.** On touch devices you can swipe between the stored brews: to the right for the older one, to the left for the newer one.

**Smoothed flow.** A stored brew also gets a second, smoothed flow line. The line is dotted, with "Smoothed flow" in the legend. The hover readout adds its value as `(Ø 2.1)`.

The card knows the whole brew. Thus the line is centred, not trailing:

- The card replaces single outlier frames.
- The card fits the weight so that it does not decrease.
- The flow is the slope of a Gaussian-weighted local fit (σ 2.5 s).
- The line goes from the first drop to the brew end (auto-stop cut, else timer stop). Thus the drips after the cut do not make it lower.

The card does not show the line live, in the ready view or during a replay.

**Recipe chip.** A saved brew can have a chosen [recipe](../README.md#recipes). Then the card shows the name of the recipe as a chip next to the title. When you point at the chip, it shows "Recipe of this brew". If the settings at the start of the brew were different from the recipe, it adds "changed from the recipe". Brews without a recipe show no chip.

**Detail line.** Below the date of a stored brew, the card shows these items:

- the bean
- the grind setting, as plain text. Only if the brew stored a grind setting. The value has the decimals of the step at the time of the brew, for example `14.0` at step 0.5. Older records without a step show the decimals of the value.
- the pump profile
- the [metrics](brews.md#brew-metrics)

Example: `Kenya · Grind setting 14 · Allongé · first drop 8.8 s · peak flow 3.3 g/s · Ø 2.8 g/s ±19 %`. The card omits unknown parts.

- The card shortens long bean and profile names with an ellipsis. The measurements are always complete.
- On a narrow card, the line uses two rows: bean, grind setting and profile above, the measurements below. The buttons (*Start brew* / *Stop brew*, delete, replay, browse) move to their own row below the title and the recipe. Thus both stay readable.
- In that row, the *Start brew* / *Stop brew* button shows its full text or a short word. On a very narrow card, it shows a play or stop symbol. The full text stays as its tooltip and accessible name.
- The pump profile is the profile at the start of the brew. The card shows it when a machine switch or a pump power entity is configured. With the scale only, there is no pump profile. Older brews possibly have no pump profile.
- During a live brew, the line shows the profile of the current brew.

**Target.** Below the yield of a stored brew, the card shows the stored target of the brew (`target`, see [Stored brew](brews.md#stored-brew)). If the target came from the exit of the last phase of the pump profile, the card adds "(profile)" (`target_source: profile`, see [Target from the pump profile](auto-stop.md#target-from-the-pump-profile)). Example: "target 48.6 g (profile)". If the last phase of the profile ended before a target was reached, the card shows "profile end" instead of a target (`profile_end_reason: profile_end` in the profile record of the brew, see [End of the profile](auto-stop.md#end-of-the-profile)). For brews without a stored target, the card shows nothing (auto-stop off, or saved with an earlier version).

**Ratio.** Stored brews show the ratio with two decimals (`1:2.43`), as saved.

**Replay.** The play button next to the brew navigation plays a stored brew in real time, the same as a live brew: the curves appear, the axes become larger, and time, flow and weight change. The stop button ends the replay early. If a brew starts during the replay, the card shows the new brew.

For a stored pour-over brew, the replay shows the pour-over view of a running brew, not the espresso view. The card plays the stored brew in real time: the recipe, the bean, grind setting, dose, ratio and temperature, the pour segments, the four figures (poured, target, next pour, time), the legend and the chart with the now line, the target time and the target ramps. The current pour changes at the planned time of the pour, as in a live brew. The ratio is the final target divided by the dose. If the brew did not weigh its dose, the dose shows the note "(reference dose)". The card shows no device notes in the replay, for example "no signal". There is no countdown: the replay starts at 0:00. The badge says "Replay" and the *Done* button does not show. When the last point and the brew time have played, the card shows the stored brew again. A brew without pours or without a curve replays like an espresso brew. The events in the list above end this replay as well. Other changes of the pour-over state leave the replay as it is.

**Delete.** The bin icon next to the navigation of a stored brew deletes that brew.

1. Select the bin icon.
2. Confirm the message in the card ("Delete the brew of Nov 23, 07:47 PM?").

If the auto-stop learned from the brew, the message adds "It is also removed from the auto-stop learning.". After the delete, the card shows the next older brew. If the deleted brew was the oldest, the card shows the newer brew.

The card does not show the icon in the live view, the ready view or during a replay. The icon calls the [`delete_brew`](services.md#coffee_assistantdelete_brew) service. The totals do not decrease.

## Pressure

With a [pressure sensor](pressure.md), the card shows the pressure of a brew in the history, on the live card and in the replay. Without pressure data (no sensor, or an older brew), none of the items below shows, and the card looks as in 1.1.3.

- **Line:** A raspberry line in the main chart. The scale is at the right edge, in bar, in the same colour (a little darker, so that it is easy to read). The pressure value in the tile is darker in the same way. The line grows live.
- **Fixed scale:** The scale never scales by itself. It goes from 0 to the *Maximum machine pressure* of the options, with 10 % more room above. The card cuts a line that goes higher. The flow and weight scales scale by themselves as before.
- **Tile Pressure:** It is next to Dose, Yield, Ratio and Time (live: Time, Flow, Weight, Dose). In the history, it shows the peak pressure, and below it *max · Ø x bar main phase*. On the live card, it shows the current pressure, and below it *max x bar so far*. The tile keeps its space while it has no value.
- **Detail line** of a stored brew: *peak pressure x bar* after the metrics.
- **Hover:** The readout names the pressure at the position of your pointer.
- **Legend:** The key *Pressure (bar)*.
- **Sensor loss:** The line ends at the last good value. Under the time, the card shows *pressure sensor lost at x s*.

The line is raspberry by default (the colour 36 of the chart colours of Home Assistant). The theme variable `coffee-assistant-pressure-color` changes it (fallback `color-36`).

## Pump power band

For brews with a pump relay start, the card uses the shot time (from the relay start) for the time and the first drop.

With the pump throttle or a pump profile, the card does these steps:

- It draws the pump power as a step line with a light area under it in a band below the chart.
- If the power was only observed, the line and its legend key are dashed. The area stays. Observed means: the integration did not control the pump (mode `observe` or no usable pump entity).
- It marks the target shot time of the Target time throttle.
- When you point at the chart, it also shows the pump power at that time ("Pump 62 %") with a marker on the line. This occurs only if the integration controlled the pump. The integration never set an observed power.

The band, its legend key and the hover value must have a *Pump power* entity. Without this entity, the integration does not set or read the power, and the card draws nothing.

The line is petrol by default. It uses the chart colours of Home Assistant. A light area under the line shows the power. The theme variable `coffee-assistant-pump-color` changes the colour of the line and of the area. In the profile preview and in the profile editor, the colours are the same everywhere: pump power petrol, flow in the primary colour of the theme (the colour of the flow line), pressure raspberry. Below the time, the card can show these texts:

- **grind finer**: the throttle found the shot too fast. The throttle triggered, also in `observe`, and the record contains `grind_finer`.
- "*profile* skipped (not prepared): full power": the profile was skipped.

Details: [Pump control](pump-control.md).


## Profile preview (tile feature)

A tile feature for the **Brew profile** select. Below the dropdown of the select, it shows the pump power course of the chosen profile. Two profiles have no fixed course and show − value + buttons of the same station instead:

- *Target time* (the adaptive throttle): the **Target shot time**
- *Standard*: the **Standard pump power**

Below each view, one of these rows shows:

- a **Brew Ratio** row. It sets the target ratio ("1 : 2.8", − and +).
- for a profile whose last phase ends the shot: a **Target** row. It is read-only. With a [recipe chosen](#recipe-select-tile-feature), you can set it with − and +.
- for an own profile without such an exit: a read-only **Manual** row (stopped manually).

Below the preview, each value of an own profile with the mark *adjustable in recipe* gets a row, see [below](#recipe-select-tile-feature). When you change the profile, the feature shows the new profile. The feature is part of the resource of the card. An additional setup is not necessary. Screenshot: [README, Profile preview](../README.md#profile-preview).

If a [pour-over profile](../README.md#pour-over-profiles) is chosen in the select, the feature draws the water of that profile over time instead. It shows the pours as ramps and the target time. It gives the **Ratio** and **Temperature** rows, see [Recipe select](#recipe-select-tile-feature).

```yaml
type: tile
entity: select.<your scale>_pump_profile
features:
  - type: custom:coffee-assistant-profile-select
  - type: custom:coffee-assistant-profile-preview
grid_options:
  rows: auto   # sections view: let the card grow with the preview
```

In a sections view, the grid calculates the size of a tile card from the number of its features, one row for each feature. The preview is taller than one row and would go into the next card. Thus the card must have `rows: auto`.

From top to bottom:

- **Chips:** At each phase end, a chip shows what ends that phase. The chip is centred on the border. It shows the exits of the phase in their order, then its time exit, separated by " / ":
  - "1.5 g / 12 s": the cup weight that the scale shows, after the tare
  - "≥ 1.5 g/s" or "≤ 0.8 g/s": the scale flow, counted after the first drops
  - "1 : 2": × the dose of the brew
  - "≤" before a weight or ratio exit: the exit ends the phase when the value decreases to it
  - only a time exit: "30 s"
  - flow values have their own decimals ("2.25 g/s")

  At the right end, the preview shows these chips:
  - the exits of an open last phase. An open last phase has a maximum of more than 60 s, for example "1 : 2.7". These exits always show.
  - "Target weight": the last phase runs until the auto-stop ends the shot. This chip shows only if the auto-stop has a target (a machine switch and a target ratio or yield).
  - The *weight ≥* or *ratio ≥* exit of the last phase can be the target of the shot ([Target from the pump profile](auto-stop.md#target-from-the-pump-profile)). Then the end chip shows that target instead, for example "Target 1 : 2.7". The chip does not show that exit again as a phase exit.
  - A last phase with a maximum of up to 60 s shows the target in its own chip ("Target 1 : 3 / 60 s").
  - Without exits and without a target, there is no end chip.

  If chips would overlap, the preview moves them apart, at most half their width from their border. If a chip still does not fit, the preview omits the whole chip and never shortens it. It omits the end chip first, then the latest chip in the way. Thus a chip never shows only a part of what ends a phase. The preview shows a ratio exit, although the engine ignores it in a brew without a detected dose.
- **Graph:** The graph shows what the integration would set: steps and ramps with their curves.
  - The height is **profile %**. 0 % is the *Pump minimum* (the lowest power at which the pump delivers water). 100 % is full power. The integration scales the profile to that range, see [Pump minimum and scaled powers](pump-control.md#pump-minimum-and-scaled-powers).
  - The graph draws a **pause** (pump off) separately from 0 %: a dotted line on the axis below an unfilled, dashed frame, never a solid line.
  - A pause that can end early (exits) has a stronger dashed frame. A very short pause keeps a visible width.
  - A pause directly after a pause stays off. There is no ramp between them.
  - A phase with a set pump power is always a solid line to its time exit. This also applies when a weight, flow or ratio exit can end it earlier. Each phase has at least one exit. The ramps of the phase are also solid lines.
  - **The drawing ends with the last phase.** When the last phase ends, the shot ends (the machine switch goes off, see [End of the profile](auto-stop.md#end-of-the-profile)). The graph shows no return to 100 % after it.
  - A phase without a time exit ends at a weight, flow or ratio exit. If it is the last phase, the graph draws it open, like a long last phase: it runs until the shot ends. If another phase follows it, the graph draws it with a schematic length of 10 s. This length is not a time.
  - A pressure phase (with a [pressure sensor](pressure.md)) is hatched in raspberry up to its target as a share of the maximum machine pressure, with the target in the middle (for example "9 bar"). The chips show the exits of a phase, then its limits ("≤ 9 bar" for a pressure cap, "≤ 4 g/s" for the flow limit of a pressure phase), then its duration. The preview draws a flow phase in the primary colour of the theme, as the flow line of the card.
  - The graph hatches these items over the full height: a flow phase (the controller sets the power live) with its target flow in the middle, and a transition that starts from a flow phase. If the area is too narrow, the graph omits the target flow.
  - A flow phase with an exit (weight, flow or ratio) gets a dashed outline.
  - With the **Flow at 100 %** setting (see [Pump control](pump-control.md#how-to-measure-the-flow-at-100-)), the graph hatches a flow phase only up to the height of its flow on the profile % axis. This is flow ÷ flow at 100 % × 100, at most 100 %. The pump model also uses profile %, with no flow at 0 % = the pump minimum. With a measured *Flow at pump minimum*, the graph places the flow phase with the pump model of the integration. The graph draws the transitions into and out of the flow phase as curves, the same as other transitions.
  - The profile editor draws its preview in the same way, with the same chips and words.
  - The end fades out. Its length there is not a time.
  - The graph has fine ticks at the phase borders and no axis labels.
- **Names:** The `name` of each phase, centred below its section, with its own transition. The engine runs the transition of a phase from the start of that phase. The preview shortens a long name with an ellipsis and omits it where the space is too narrow. The return to full power after a short last phase is not a phase and has no name.
- **Labelled inputs:** Target time shows "Target time", and Standard shows "Pump power", next to a compact − value + (as the Brew Ratio row). The inputs are right-aligned, and the label is outside the grey area.
- **Standard:** The *Standard pump power* shows instead of a graph.
  - You can operate it only if the integration really controls the pump power: mode `throttle` and an available pump power entity.
  - Else it is grey at a fixed 100 %, and you cannot use the buttons. The pump then runs at 100 %.
  - It shows changes of the mode, the options and the availability of the pump without a page reload.
- **Brew Ratio:** The target ratio of the same station ("off" at 0, "–" while unavailable). Without that entity, there is no row. Without the Target time or Standard number, the row shows alone.
- **Target from the profile:** This applies when these two conditions are true:
  - The last phase of the selected profile has a *weight ≥* or *ratio ≥* exit.
  - The auto-stop has a target (a machine switch).
  - That exit is the target of the shot. The target ratio does not apply to it.
  - Instead of the Brew Ratio row, the tile shows a row "Target 1 : 2.7 (from profile)". Other forms are "Target 40 g (from profile)" and, with both exits, "Target 1 : 2.7 or 40 g (from profile)".
  - If the exit is adjustable in recipe, the row shows the value of the chosen recipe for the exit.
  - If the current value is different from the value of the chosen recipe, the row has the mark "modified", as the other rows.
  - The row is read-only until you choose a recipe of the active profile and the exit is *adjustable in recipe*. Then the row has − and +. Its label is only "Target", and each such exit gets one row, see [Adjustable values](#recipe-select-tile-feature). In other cases, change the value in the profile editor.
  - If only some of the exits that end the shot have the mark, the readable "Target … (from profile)" line stays for all of them. Each marked exit also has its own row with the name of its phase and field (as in the [adjustable values](#recipe-select-tile-feature)).
  - If all exits have the mark and no recipe is chosen, each exit gets its own readable "Target … (from profile)" line.
  - Built-in profiles do not change.
  - Without a machine switch, the normal Brew Ratio row shows.
- **Manual:** An own profile whose last phase has no *weight ≥* or *ratio ≥* exit is [stopped manually](auto-stop.md#own-profiles-without-a-target-stop-by-hand). Instead of the Brew Ratio row, the tile shows a read-only row "Manual" ("Manuell"), also without a machine switch. The graph has no "Target weight" chip. Built-in profiles always keep the Brew Ratio row.

Profile and phase names use the language of Home Assistant (built-ins). Imported names stay as they are. The preview shows the chosen profile independent of the mode, the pump entity or *Prepare brew*. It uses the same colour as the pump line of the card (`coffee-assistant-pump-color`).

## Recipe select (tile feature)

A tile feature for the **Brew profile** select. It shows the **Recipe** select of the station as a **recipe button**, followed by a ⋮ button. It is for the first row of the recipe tile. The button opens the [recipe picker](#recipe-picker).

- The button shows the icon of the method (espresso cup or pour-over), the line *Recipe · bean*, the name of the recipe, the line *Dose 17.0 g · Grind setting 18* and a chevron.
  - The name has no bean name at its start. The bean is in the line above.
  - If the recipe does not have a value, the line shows "–" for it.
  - Without a chosen recipe, the button shows *No recipe* and no values.
  - The picker has no choice for "no recipe". To set no recipe, use the Recipe select entity: choose — (option `none`) in its more-info dialog, or call `select.select_option` with `none` in an automation.
  - If the recipe select is not available, the button is disabled.
- Touching the button sends a grind setting or dose that you tapped before and ends that series of taps. A recipe that you choose after the taps wins.
- It finds the recipe select of the same station automatically. Without a recipe select, it does not show.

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

`custom:coffee-assistant-profile-select` shows the *Select options* dropdown of the tile's own pump profile select with a profile icon in front. It works like the native feature: it shows the options, it is disabled while the profile is unavailable, and a choice sets the profile.

A recipe is a bean, a pump profile with its settings, a brew ratio, a grind setting and a dose (see [Recipes](../README.md#recipes)). The tile chooses and shows them. To set the course of a profile, use the [profile editor](#profile-editor-card). With the three `none` actions, the tile does not open more-info. The `custom:coffee-assistant-profile-select` feature keeps the pump profile dropdown, with the profile icon, in the tile.

- **modified:** A badge next to the recipe button. It shows when the current bean, pump profile, brew ratio or one of the settings of the recipe is different from the chosen recipe.
  - The profile preview marks the changed **Brew Ratio**, **Target time** or **Pump power** row. The label and the outline use the warning text colour of the theme.
  - The bean select marks its dropdown.
  - The bean dropdown shows a coffee bean icon.
  - The pump profile dropdown has no mark. Only the badge shows a different profile.
- **<a id="recipe-picker"></a>Recipe picker:** The recipe button opens a dialog above the dashboard. On a tablet it is 620 px wide. On a phone it fills the screen. To close it, use the close button, Escape or a click next to it. It opens always with an empty search, the method *All* and *All beans*. The whole dialog scrolls as one surface. Only the title row with the close button stays at the top. The method chips show only when the list has both espresso and pour-over recipes. The bean chips show only when the list has more than one bean group (a bean, or *No bean*).
  - **Search:** the field finds a recipe by its name or the name of its bean. Upper and lower case and accents do not matter. Every word must match. On a device with a mouse, the search field has the focus when the dialog opens. On a touch device it does not, so that no on-screen keyboard opens.
  - **Filters:** *All*, *Espresso* and *Pour-over* limit the list by method. The bean chips limit it to one bean. Only beans that have a recipe show. *No bean* is last.
  - **Recently used:** up to three recipes that you brewed last, newest first, each with bean, name and the time of the last brew. The area shows only if no search or filter is active and at least one recipe was brewed.
  - **List:** the recipes are in groups by bean. The groups are in alphabetical order. The group *No bean* is last. It holds the recipes without a bean and the recipes whose bean does not exist any more. In a group, the recipes are in alphabetical order of their name without the bean. Numbers sort as numbers (*Soup 2* before *Soup 10*). The order follows the language of the card.
  - **Row:** the icon of the method, the name, *Dose … · Grind setting …*, the time of the last brew and the number of brews (*brewed 4×*, empty for no brew). The chosen recipe has a check mark and a highlight.
  - **Time of the last brew:** *today 08:25*, *yesterday*, *3 days ago* (2 to 6 days), then the date (*28.11.*), or *never*. The days are calendar days of the time zone of the browser.
  - **Count:** each recipe has a count for life. A new brew with a recipe adds 1, also if the recipe was changed at the start. A brew that continues after a pause does not add again. A rename keeps the count. The count stays when old brews leave the history of 200 brews. If you delete a brew, the count of its recipe goes down by 1. If you delete a recipe, its count is gone. The first time the station starts with this version, it sets the counts from the stored brews: a brew counts for the recipe by its ID, an older brew by the name that the recipe has now. A brew of a deleted recipe counts for no recipe. See [Brews](brews.md).
  - **Choice:** a tap on a row sets the recipe and closes the dialog. The tap on the chosen recipe only closes the dialog. To set the chosen recipe again, use *Discard changes* in the ⋮ menu. A recipe cannot be saved, renamed or deleted in the dialog. Use the ⋮ menu.
  - The dialog does not show a ratio or a stop condition.
- **Grind setting:** a feature of its own, `custom:coffee-assistant-grind-select`, see [Grind setting](#grind-setting-tile-feature) below.
- **Adjustable values in the recipe tile:** In the [profile editor](#profile-editor-card), you can mark values of your own profile as *adjustable in recipe*: the pump power or flow of a phase, its time exit, an exit value. Each such value gets a row "Phase · Value" (for example "Bloom · Pump power") with − and +. The rows are below the profile preview, in the order of the phases.
  - The exit that ends the shot is the **Target** row.
  - If a recipe of the active profile is chosen, you can set the rows. The step buttons operate as in the grind row: taps show immediately and the card sends them when you pause. A value from a different source has priority.
  - The limits are the same as in the profile editor (flow at minimum 0.1, duration at minimum 0.5 s). The buttons stop at the limit.
  - A changed value marks its row and the recipe as **modified**. *Save* stores the value in the recipe. If you choose the recipe again, the card discards the value.
  - When you save the profile in the editor, the card discards only some values: values whose definition changed, and values that no longer have the mark *adjustable in recipe*. The other values stay.
  - The value applies from the next brew. A brew that runs does not change.
  - Without a chosen recipe, or with a recipe for a different profile, the rows only show the values of the profile.
  - Built-in profiles have no adjustable values.
- **Pour-over profiles in the recipe tile:** The *Brew profile* dropdown lists the [pour-over profiles](../README.md#pour-over-profiles) after the pump profiles. The built-in profiles come first, then your own.
  - The dropdown does not mark them. Since frontend 20260930, the select feature of Home Assistant takes its labels from its own contexts. Thus a card cannot change them.
  - The tile marks them. If a pour-over profile is chosen (with or without a recipe), the tile has the same layout and order as the espresso tile. The profile is the profile in the shared profile dropdown. There is no separate profile line.
  - At the position of the pump profile preview and the pump rows, the tile shows these items:
    - the **preview** of the profile (water over time, with the target time)
    - the row **Ratio** (1 : 10 to 1 : 20, step 0.5)
    - the row **Temperature** (70 to 100 °C, step 1)
  - If a recipe of this profile is chosen, the rows have − and +. They operate as the adjustable values above: taps show immediately and the card sends them when you pause. A value from a different source has priority. A changed value marks its row and the recipe as **modified**. *Save* stores it. If you choose the recipe again, the card discards it.
  - Without a recipe, or with a recipe for a different profile, the rows only show the values of the profile, as for the espresso rows.
  - The grind setting and the dose follow as for espresso.
  - The last line of the tile gives the final water (dose × ratio, when a dose is set) and the target time of the profile. The ratio and the temperature are not in the line, because the rows above show them. Example: *Final water 225 g · Target time 2:00–2:30*. Without a dose, the line shows only the target time. The line is the same one as for espresso (see [Dose](#grind-setting-tile-feature)).
  - While the tile still shows the values of the previous choice, the buttons are locked.
  - If you choose a different profile, the card discards the ratio and temperature that you changed manually.
- **⋮ menu:** The menu has these entries:
  - **Save**: saves the current settings in the chosen recipe.
  - **Save as new recipe…**
  - **Discard changes**: sets the chosen recipe again.
  - **Rename…**
  - **Delete…**

  Without a chosen recipe, you cannot use the entries that must have a chosen recipe. *Discard changes* shows only while the recipe is modified. Only *Delete…* asks for a confirmation.
- **Save as new recipe…** opens a dialog.
  - The dialog suggests a name *<bean> <pump profile>*, for example *Pacandé Caicedonia Blooming*.
    - Built-in profiles have their name in the UI language. Your own profiles have their label.
    - Without a bean, the name is only the profile.
    - If the name is already in use, the dialog adds a number *(2)*, *(3)* …
    - The name has at most 60 characters. The dialog shortens a long bean name with "…". The profile name stays complete.
    - The suggestion is selected. Thus your text replaces it.
  - The dialog lists the values that the recipe copies: bean, pump profile, brew ratio, the grind setting (when set), the dose (when set) and the settings of the profile.
  - For a profile whose last phase ends the shot, the brew ratio does not apply. The dialog omits it. The recipe stores the current ratio but ignores it. The dialog lists the exit if it is adjustable in recipe.
  - With a recipe for a **pour-over profile**, the dialog lists the same type of values: bean, the pour-over profile (shown as *Pour-over profile*), the current ratio and temperature, the grind setting and the dose.
  - The dialog does not accept an empty name, a name that is already in use or a name that is not permitted. It shows the reason. This also applies when you rename a recipe.
  - The dialog also tells that a target shot time becomes the *Target shot time* setting. The setting keeps the value also without a recipe.

All colours come from the theme: the warning text colour for "modified", the warning colour for the pour-over icons, the error colour for delete, the primary colour for the buttons of the dialog and for the chosen chip and recipe. All controls of the picker are buttons with a touch target of at least 44 px. The menu opens below the ⋮ button, above the dashboard. It closes when the page scrolls. In older browsers (for example Safari before 17), it opens as a small dialog. The name dialog opens over the dashboard.

## Grind setting (tile feature)

A tile feature for the **Brew profile** select (`custom:coffee-assistant-grind-select`). It shows the number *Grind setting* of the station as a row with − / value / +. It is for the last row of the recipe tile, below the profile preview (see the YAML above). It finds the number of the same station automatically. Without the number, it shows nothing.

- While the value is not set, the row shows "—".
  - From "—", only + starts (at the minimum of the range). You cannot use −.
  - + stops at the maximum.
  - − at the minimum clears the value ("—", through the service `clear_value`). The button then has the label *Clear grind setting* for screen readers.
- Taps show immediately. The card sends them when you pause (approximately 0.4 s). Thus fast taps lose no value. There is no confirmation.
- Before each action in the recipe feature of the same station, the card first sends a value that waits. Such actions are: choose a recipe, a menu entry, a dialog. Thus *Save* stores the value and the dialog lists it.
- A value from a different source (an automation, a recipe, *Discard changes*) has priority.
  - Taps can wait or be on their way. If then a value arrives that does not confirm a value from the row, the row discards the taps. The row shows the new value.
  - If a value of the row that was already confirmed arrives again, it counts as a value from a different source.
- When you choose a recipe or a menu action, the tap series ends. The card first sends a value that waits. If the taps end on the value that the number has anyway, the card sends nothing.
- If a value is outside the range (after you made the range smaller in the options), the row shows it in the warning text colour. The first step in the direction of the range goes to the edge of the range.
- If the value is different from the chosen recipe, the row has a mark, as the other recipe values. When you choose a recipe without a grind setting, the recipe clears the value ("—"). Thus each value that you set after that has a mark.
- The row is 32 px high. At a width of 390 px, the tile with all five features fits and does not scroll horizontally.
- **Dose**: a second row below the grind setting in the same feature. It is for the number *Dose* of the station: the dose that a brew uses when no dose was weighed. It operates as the grind row:
  - steps of 0.5 g, shown with the unit
  - "—" while not set
  - from "—", only + starts, at the dose of the last brew. This is the attribute `first_step` of the number: rounded to 0.5 g, within the range. Without this attribute, + starts at the minimum.
  - − at the minimum clears the value again (label *Clear dose*).
  - the row has a mark when the value is different from the chosen recipe.
  - the card sends the value before each recipe action.

  Without the number (older integration), only the grind row shows. A new configuration is not necessary. The brew card shows a set dose as a weighed dose, without a mark.

  **Info line.** Below the dose row, an espresso tile can show one small line with the yield, for example *Yield 48 g*. The line comes from what the profile preview of the same tile shows:
  - If the preview has the adjustable *Brew Ratio* row, the yield is the dose × the Brew Ratio. The dose must be known.
  - If the profile has exactly one stop target and the auto-stop has a target (a machine switch), the yield comes from this target. For a ratio target, the yield is the dose × the target value, and the dose must be known. For a weight target, the yield is the target value, and no dose is needed. The value is the one that the preview shows, with a tap on the *Target* row.
  
  The line does not show for a profile with two or more stop targets, for a profile that you stop manually, if the value is 0 or less, or, for a profile with the *Brew Ratio* row, if there is no Brew Ratio number. A tap on the ratio, on the target or on the dose changes the line at once. If you change to another espresso profile, the line shows no value while the new profile loads, but it keeps its empty space, so the tile does not change its height twice. After that, only the new profile decides: its value, or no line. If the profile gives an error, the space goes away at once. If there is no answer, it goes away after 5 seconds. Pour-over uses the same line (see above).
- The grind feature and the recipe feature of the same station share one state for each grind number (in the module of the card). Thus the order of operations stays correct across the two features, and in more tiles of the same station.

## Profile editor (card)

A separate card to make and change pump profiles without JSON. It is part of the resource of the card. An additional setup is not necessary.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="profile-editor-dark.png">
  <img alt="Profile editor showing the own profile Blooming (copy): the preview of its pump course with the phases Fill, Bloom and Flow, the collapsed phases Fill and Bloom, and the open phase Flow with pump Flow 2.2 g/s, a linear transition of 5 s, and the exit conditions Ratio ≥ 2.7 (adjustable in recipe) and Time ≥ 120 s, which end the shot" src="profile-editor-light.png" width="720">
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

- **Header:** The header contains these items:
  - the profile to edit (built-in profiles first, then your own)
  - a badge *built-in* or *own*
  - **modified** while there are unsaved changes
  - the buttons **Save**, **New**, **Duplicate** and **Delete profile**. *Delete profile* is always an icon. On a phone, *New* and *Duplicate* are also icons.

  If you choose a different profile or *New* while there are unsaved changes, the card asks first: **Keep editing** or **Discard**.
- **New** starts an empty own profile:
  - It has no phase yet.
  - Its name is "New profile" ("Neues Profil"). If the name is already in use, the card adds a number: "New profile 2", … You can change the name. When you save, the name field does not accept a name of a built-in or of a different profile.
  - The chooser shows the profile as "(not saved yet)" until you save it. The card stores nothing before that.
  - You cannot use **Save** until the profile has at minimum one phase. The phase list shows "At least one phase".
  - Without a *weight ≥* or *ratio ≥* exit in its last phase, the profile is [stopped manually](auto-stop.md#own-profiles-without-a-target-stop-by-hand).
- **Name** of your own profile.
  - Built-in profiles are read-only. The card shows their fields, but you cannot change them.
  - **Duplicate** makes a copy that you can edit ("Standard (copy)").
  - The copy of a built-in gets *Ratio ≥ <the original's ratio>* in its last phase (adjustable in recipe). Thus it stops as the original does. To stop the copy manually, delete that exit. The ratio is the ratio at which the built-in would stop if you chose it now:
    - For the active profile, it is the ratio in use. This also applies after you changed the ratio manually while a recipe is chosen.
    - For a different profile, it is the ratio of the chosen recipe if that recipe uses this built-in. If not, it is the target ratio.
    - If that ratio is 0, the copy gets no *Ratio ≥* exit.
  - You cannot duplicate *Target time*. It is an adaptive throttle, not a course of phases.
  - If you duplicate your own profile while it has unsaved changes, the copy opens with those changes. You must still save the copy. The original stays as stored.
- **Preview:** The pump power course of the profile while you edit it. The card draws it as the [profile preview](#profile-preview-tile-feature) and draws it again a moment after each change. The phase that is open below is highlighted. **Tap a phase in the preview** to open it in the list. The open phase closes, and the list scrolls to the new phase. Tap the phase that is already open to close it. Then no phase is open or highlighted. You can also tap very short phases.
- **Phases** (1–20) as cards. A closed card shows one line: pump and exits, in the order of the rows. One card is open with the full form:
  - **Name** of the phase (at most 40 characters).
  - **Pump:** one of these types:
    - *Power* (0–100 %, profile %). A hint below the field shows "0 % = pump minimum (F %)". Without a measured pump minimum, it shows "Pump minimum not measured: 0 % = pump at 0 %; use Pause for a bloom".
    - *Flow* (g/s, a target on the scale flow).
    - *Pause* (pump off). This is a separate type, no longer 0 %.

    The editor saves profiles in the current format (`x_format: 2`, see [Profile format](pump-control.md#profile-format)).
  - **Transition:** *instant*, *linear*, *ease-in*, *ease-out* or *ease-in-out*, with its duration (s).
  - **Exit conditions** (*Weight*, *Ratio* and *Time* once each, *Flow* twice as one *≥* and one *≤*): *Weight* (g), *Flow* (g/s), *Ratio* (× the dose) or *Time* (s), then *≥* or *≤*, and a value. The first condition that is true ends the phase.
    - *Time* is an exit like the others. It has only *≥*, 0.5–600 s, in steps of 0.5 s. A phase has at most one *Time* exit. A new phase starts with *Time ≥ 30 s*.
    - The editor keeps the exits in the order of use. A new exit is the last row. A type change keeps the row in place.
    - The editor turns off a type that the phase already has. A second *Flow* gets a start value that forms a band: half or double the other flow.
    - The editor does not save a repeated exit. It shows the error when a profile opens. Earlier profiles with repeated exits still load and run.
    - A phase needs at least one exit. The button that removes the last exit is off, and a note tells why ("A phase needs at least one exit").
    - A phase without a *Time* exit ends at one of its other exits, and at 600 s at the latest.
    - In the **last** phase, a *Weight ≥* or *Ratio ≥* exit ends the shot instead.
    - If a machine switch is configured, a note below the exit tells this ("Ends the shot. Without a target in the last phase the shot is stopped by hand."). The end chip of the preview shows the exit as the target.
    - If the last phase of an own profile has no such exit, the card shows the line "Stopped by hand: the last phase has no target (Weight ≥ or Ratio ≥)." below the name of the profile.
- **Reorder** a phase in one of these ways:
  - Drag its handle.
  - Use the arrow keys on the focused handle.
  - Use the up and down buttons of the open card.

  **Add phase** adds a phase at the end. The bin removes the open phase.
- **Recipe values:** This applies while a recipe is chosen whose values run instead of the values of the profile (see below). Each such field shows the value of the recipe below it, for example "Recipe Morning: 70 %". The field itself keeps the stored value of the profile.
- **Adjustable in recipe** (own profiles only): a switch next to these values of a phase: the pump power or flow, the time exit and each exit value. If you turn on the switch, the value becomes one of the settings of the profile that a [recipe](../README.md#recipes) stores. When that recipe is chosen, you can set the value in the [recipe tile](#recipe-select-tile-feature) (−/+ below the profile preview). See [Recipes with your own profiles](../README.md#recipes-with-your-own-profiles).

You can type values (comma or point as the decimal sign) or change them with − and +.

- The card shows problems at the field (for example "Must be > 0 and ≤ 600 s").
- The phase card gets an outline, and the header shows the number of problems.
- While a problem remains, the card does not save the profile.
- The card does not accept a name that a different profile has.
- **Save** stores the profile with the same id. Recipes and the profile select keep it, also after a rename.
- If the profile was changed elsewhere after you opened it (a different device, an import), the card does not save it. **Reload** shows the stored version.
- **Delete** asks for a confirmation. You cannot delete a profile that a recipe uses. The card names the recipes.
- With a [pressure sensor](pressure.md), the card offers these additions. Without a sensor, none of them shows.
  - **Pump kind Pressure** next to Power, Flow and Pause. The value is in bar, with − and +. The limits and the step come from the integration. The switch *adjustable in recipe* works as for the other kinds.
  - **Max. flow:** a switch *limit* and a value in g/s, with the note *via scale flow, from the first drop*.
  - **Max. pressure:** a switch *limit* and a value in bar for a power or flow phase. A new cap starts at the maximum machine pressure.
  - **Exit Pressure** next to Weight, Flow and Ratio, with `≥` or `≤` and a value in bar.
  - The summary line of a phase names the target, the limit and the exits, for example *Pump 9 bar · max. 30 s · ≤ 4 g/s · Ratio ≥ 2 ×*.
  - A profile that needs the sensor, while none works, is in the list greyed out with *needs pressure sensor*.
  - A profile that already has pressure phases shows them, also without a sensor.

On a phone, the form uses one column, the transition is a dropdown and the switch has the label *Recipe*. Buttons and fields have a size for touch.

All colours come from the theme:

- fields and surfaces: a mix of the text and card colours
- selection: the primary colour
- problems: the error colour
- the curve: the pump colour (`coffee-assistant-pump-color`, petrol by default) for power, the colour of the flow line for flow phases, and `coffee-assistant-pressure-color` for pressure phases

Texts use the language of Home Assistant (English or German).

### Pour-over profiles in the profile editor

The editor also edits [pour-over profiles](../README.md#pour-over-profiles). The profile chooser lists four groups: pump profiles (own, built-in) and pour-over profiles (own, built-in). Each entry has a mark for its type. **New** first asks for the type (*Pump profile* or *Pour-over profile*). You cannot change the type after that. **Duplicate** keeps it.

<!-- screenshot: pour-over profile open in the profile editor, light and dark -->

- **Fields:** name, default ratio (1 : x, steps of 0.5), default temperature (steps of 1 °C) and the target time from – to (`m:ss` or seconds).
- **Pours** (one to ten): each pour has these values:
  - a **start** (`m:ss` or seconds). The first start is 0:00 and fixed.
  - a **share of the final water** in percent (two decimals)
  - optional: the **slowest** and **fastest pace** in g/s

  Next to the share, the card shows the grams for the **dose for the preview** that you enter. That dose is only for the view. The profile has no dose. The grams follow the dose of the recipe.
  - The share of the last pour is fixed at 100 % (*end = dose × ratio*).
  - If you add a pour, the previous last pour gets an intermediate share.
  - You can add and remove pours.
- **Preview:** the water over time for the dose and ratio that the card shows. It shows the ramp of each pour, the pace ranges and the target time, in the same style as the pump profile preview.
- **Built-in profiles** (One and Done, Two and Done) are read-only. **Duplicate** makes a copy that you can edit.
  - **Save** keeps a profile with the same id. Thus recipes and the profile select keep it, also after a rename.
  - If the profile was changed elsewhere after you opened it, the card does not save it. **Reload** shows the stored version.
  - **Delete** asks for a confirmation. You cannot delete a profile that a recipe uses. The card names the recipes.
  - The card does not accept a name that a different profile (pump or pour-over) has.
  - The card makes sure that each value is valid in the same way as the integration. The message appears at the field.
- If you save the chosen profile, the card discards the ratio or temperature that you changed manually in the recipe tile. This applies to each value whose default changed.
