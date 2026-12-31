# Coffee analysis

The **Coffee analysis** page in the sidebar shows the stored brews of [Coffee Assistant](../README.md). You can filter them, open one shot, lay the same shots over each other, compare shots and see trends. The integration adds the page by itself. Every Home Assistant user can use it. The page follows your theme and shows German or English.

The page shows only what your hardware records. With a scale only, it has no rows, charts, filters or switches for pressure or pump.

## Contents

- [Views](#views)
- [Filters](#filters)
- [Brew time](#brew-time)
- [Rating](#rating)
- [Metrics](#metrics)

## Views

Each view has its own address, so you can reload or bookmark it. The back key of the browser does the same as the back arrow. With more than one station, choose the station at the top.

| View | Content |
|---|---|
| **Brews** | All brews with a summary (number, median time, median ratio, target hit, median rating). Search, filter and sort them. Tick up to four brews to compare them. |
| **One brew** | The chart of the [brew card](card.md), the puck resistance, the phases or pours, the metrics and the rating. You can delete the brew or set **Do not evaluate**. |
| **Same shots** | The brews with the same bean, grind setting, set dose, target, recipe values and brew profile as the chosen one, drawn over each other with their median. Release a value to see what it changes. |
| **Comparison** | Two to four brews in one chart and one table. A line pattern marks each brew. |
| **Trends** | One value against another, for example time by grind setting, and the typical values for each taste. |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="analysis-dark.png">
  <img alt="Coffee analysis page, view Brews: search, filters, a summary of the brews and the list with bean, brew profile, grind setting, dose and yield, time, maximum pressure, curve and rating" src="analysis-light.png" width="720">
</picture>

**Brews.** More brews appear while you scroll down. A new search, filter or sort order starts again at the top. Back from a brew, you are at the same place.

**Search.** Type in the search field to find brews by bean, recipe or brew profile. Upper and lower case and accents do not matter ("cafe" finds "Café", "suss" finds "Süß"). With several words, each word must be in one of the three names. The search works together with the filters, and the summary and the counts in the filters follow it. It applies to **Brews** only.

**Sorting.** Select a column title to sort by it, and select it again to reverse the order. On the phone, use the **Sort** list. Names sort from A to Z first, numbers and dates from high or new first. **Bean and recipe** sorts by bean, then by recipe. **Dose → yield** sorts by yield. Brews without a value are always at the end. Brews with equal values show the newest first. The curve cannot be sorted.

**One brew.** The arrows go to the older and the newer brew of the filtered list. Point at the chart to read the values. The puck resistance shows the same moment.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="analysis-brew-dark.png">
  <img alt="Coffee analysis page, view One brew: the chart of the brew with its phases, the puck resistance and the buttons Same shots, Add to comparison and Do not evaluate" src="analysis-brew-light.png" width="720">
</picture>

**Same shots.** The page draws the newest 20 brews. Espresso and pour-over are never mixed.

The **Recipe** list has every recipe with evaluated brews, also a deleted one under its name of that time, in alphabetical order. The view opens with the recipe of your newest brew. It shows one recipe at a time and starts with the newest brew of the recipe that saved its set values. If there is none, it starts with the newest brew.

Brews from before version 1.7.0 did not save all set values. If the chosen brew is one of them, the older brews are included at once, and only bean, grind setting, recipe name and brew profile name are compared. If the chosen brew saved its set values, select **Also older brews without a saved profile** to add the older ones.

**Charts with several brews.** Choose weight, flow, pressure or puck resistance. Start the curves at the pump start or at the first drop. A brew without a saved pump start begins at the timer and has the mark *from the timer*, also an older brew. A brew without a first drop is not drawn when you start at the first drop.

**Do not evaluate.** A brew with this mark stays in the list. It does not count in the summary, in medians or in trends. The brew count, the coffee total and the [auto-stop](auto-stop.md) do not change.

**Medians.** A median of fewer than 8 brews is grey. It is only a first hint. Trends show a median from 8 brews, and only for a single recipe.

## Filters

Filter by bean, recipe, brew profile, phase type, grind setting, rating and period. **More filters** adds, among others, taste, method, phase features, time, ratio, target hit and evaluation. A filter appears only if your brews have values for it.

Several choices in one filter widen the result. Different filters narrow it. For phase type, phase feature and phase change, a brew must have all chosen values. The phase type **unknown** is only for brews without any known phase type.

**Clear all** removes all filters of the view, and in **Brews** also the search. In **Same shots** it fixes all released values again. It appears only if there is something to clear. The sort order, the station, the comparison and the chosen recipe stay.

## Brew time

A brew time counts from the start of the pump, as on the [brew card](card.md). This is true in every view: list, filter, sorting, medians, same shots, comparison and trends. First drop and the time of the peak pressure count from the same moment. A brew without a saved pump start counts from the start of the timer and has the mark *from the timer*. Pour-over counts from the start of the timer. Durations of phases do not change.

The chart in **One brew** uses the same clock, as does the brew card: axis, readout, phase marks, stop mark and replay. **One brew** has the replay of the brew card for espresso and pour-over. The puck resistance chart draws along with it. In a pour-over replay here the tiles show the large values only, without the bar and the small guidance lines of the card. The replay ends when you leave the brew, delete it, hide the page or start a real brew. A rating does not end it.

## Rating

Rate a brew in the view **One brew**, or with the **Rate** button of the [brew card](card.md#rating).

- **Overall score** from 1 to 9.
- **Main taste:** up to two of sweet, sour, bitter, salty and umami.
- **Optional scores** for flavour, aftertaste, acidity, sweetness and mouthfeel, from 1 (not at all) to 9 (very much).
- **Note** with up to 500 characters.

Each change is saved at once.

## Metrics

| Metric | Meaning |
|---|---|
| Time | The brew time, see [Brew time](#brew-time). |
| Ratio | Final weight (or water) divided by the dose. |
| Target hit | The share of brews that ended within 1 g of the target. |
| Deviation from target | Final weight minus target weight. For pour-over, poured water minus the target of the last pour. |
| Drip after the stop | The weight that reached the cup after the brew time ended. |
| Time vs same shots | The brew time minus the median time of the same shots. It needs at least three of them. |
| Deviation from profile | The mean distance from the set flow or pressure in the last phase, after it has settled. Only with pump control. |
| First drop | The time from the start of the pump to the first drop. |
| Peak flow | The highest flow. |
| Mean flow | The mean flow in the main phase, with its variation in percent. |
| Peak pressure | The highest pressure. |
| Peak pressure after | The time from the start of the pump to the highest pressure. |
| Pressure at the end | The pressure when the brew ends. |
| Puck resistance | Pressure divided by flow. A higher value means that the coffee bed holds back more. The page shows the median and the change over the shot. |
| Boiler temperature | The temperature at the start, if you chose a boiler temperature sensor in the options. |
| First pour | The water of the first pour and, with a dose, how many times the dose it is. |
| Water temperature, Target time | The values of the pour-over profile. |

A value shows **–** when the brew has no basis for it.

### A cup lifted while the timer still runs

After the pump has stopped, the weight only rises by the last drops. If you lift or swap the cup, or put something on the scale, while the scale timer still runs, the weight jumps. The brew then counts up to the jump: final weight, ratio, deviation from target and the other metrics come from the weight before it, and the chart ends there. The brew time does not change, and the recorded curve stays stored. A single missed reading that comes back is ignored.

A short push on the cup or the scale is not coffee. If the weight rises after the pump has stopped and then goes back, the push does not count: final weight and metrics ignore it, and so does the chart. A push just before you lift the cup is ignored too if it adds clearly more than the shot could still pour. A small one can count. Weight that stays on the scale counts. A stored curve ends where the lift begins: a cup half off the scale, or a push that goes straight into the lift, is part of the lift.

This also applies to stored brews: after the update they are corrected once. The count of brews and the coffee total do not change. Values that Home Assistant has already recorded in its history stay as they were.
