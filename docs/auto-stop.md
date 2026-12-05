# Auto-stop at a target ratio or weight

Reference for [Coffee Assistant for Home Assistant](../README.md#auto-stop). The README has the setup and the overview. This page has the model, the learning rules, each entity attribute and each event.

**Machine switch.** The *machine switch* is the switch that you select in the options of the station. It is a *relay* in the brew circuit or a smart *socket*: you choose the **switch type** together with the switch, and there is no preset type. The auto-stop turns it off early, so that the cup stops at the target. The machine or the pump stops at that point. The brew ends when the station has the drips. If the switch is a relay and you start a brew from Home Assistant, the [Brew switch](brews.md#brew-switch) of the station turns on the machine switch. A socket can only stop: the Brew switch never switches it, and there are no pump profiles with it. Cut, learning, latency measurement, retries and repair issues are the same for both types. A station that has a machine switch and no stored type has a relay.

**Basic mode.** A scale can come from plain entities (no scale integration). With such a scale, the auto-stop operates in the same way, but it is less precise:

- The weight arrives only as frequently as the entity updates.
- The station cannot stop the timer of the scale.
- The card shows "Basic mode".
- The saved brew ends at the cut, also if the timer entity continues to run.
- Without a cut, the saved brew ends when the timer entity goes off or when you turn off the Brew switch (see [Basic mode](brews.md#basic-mode)).

- [Entities](#entities)
- [Target from the pump profile](#target-from-the-pump-profile)
  - [Own profiles without a target: stop by hand](#own-profiles-without-a-target-stop-by-hand)
- [No target](#no-target)
- [Event entity "Auto-stop"](#event-entity-auto-stop)
- [The cut](#the-cut)
- [Learning](#learning)
- [Learning journal](#learning-journal)
- [Machine switch latency](#machine-switch-latency)
- [Failed cuts and retries](#failed-cuts-and-retries)
- [Late cuts after a gap in the scale data](#late-cuts-after-a-gap-in-the-scale-data)
- [Repair issues](#repair-issues)
- [Notes](#notes)

## Entities

| Entity | Description |
|---|---|
| Target ratio | Number, 0–5. 0 = off. A profile whose last phase ends the shot has its own target, also at 0 (see [below](#target-from-the-pump-profile)). An own profile without such an exit is [stopped manually](#own-profiles-without-a-target-stop-by-hand) and has no target. If the station detected a dose for the running brew, the target is ratio × dose. If not, the target uses the dose in the number *Dose*. The station reads this dose at the start of the brew, and only if *Prepare brew* is on at that time. Without this dose, there is [no target](#no-target). On a new installation, the value is 0. Thus there is no target until you set it or choose a [recipe](../README.md#recipes) with a ratio. If a recipe is chosen, a changed ratio is a live value and marks the recipe as modified. |
| Learned stop latency | Learned `tau` in seconds (diagnostic). It includes the nominal latency of the machine switch. Its key is `stop_latency`. Its entity ID ends in `_learned_stop_latency`. |
| Last switch latency | Last auto-stop: the seconds from the `turn_off` call until the machine switch reported `off`. Unknown: no report within 5 s, the switch was `off` or unavailable at the cut, or the call did not operate correctly. Attributes: `nominal_switch_latency` (median of the last 15 measurements, 0.07 s until 3 measurements are known), `measurements` (diagnostic) |
| Stop drip | Learned `c` in grams (diagnostic) |
| Stop learning samples | Number of shots that the model learned from (diagnostic). Attributes: `journal_samples` (the samples of this number that are in the learning journal. If you delete their brew, the model removes the sample again.) and `journal_base_samples` (the older samples). The sum of the two attributes is the state. |
| Stop deviation | Yield after the drips stop − target, for the last shot that the auto-stop stopped. Attributes: `target`, `target_source` (`ratio`, `profile`, or `hand`), `dose`, `dose_source`, `bean`, `cut_weight`, `cut_flow`, `predicted_overshoot`, `lead`, `final_yield`, `overshoot`, `accepted`, `reason` (`outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown`, `delayed_data`), `delayed_data` (true: the stop occurred on held-back data), `switch_latency`, `nominal_switch_latency`, `adjusted_overshoot` (the learned value: overshoot − flow × (switch latency − nominal)), and for the pump throttle `throttled`, `throttled_deviation_mean`, `throttled_deviation_count` (mean deviation of the throttled brews) |
| Auto-stop | Event entity, see below |
| Reset stop learning | Button: sets the model back to the start values. It also empties the learning journal. |

The integration stores the target ratio together with the learned model. Thus the auto-stop keeps its target when the entity is disabled. There is no fixed target in grams. For a target in grams, use a *weight ≥* exit in the last phase of the pump profile (next section).

## Target from the pump profile

The **last phase** of the active pump profile can have an exit *weight ≥* or *ratio ≥*. You set it in the [profile editor](../README.md#profile-editor) or in the profile JSON. If the last phase has such an exit, that exit is the target of the shot instead of the target ratio (`target_source: profile`):

- The auto-stop stops the shot at that exit in the same way as always. It uses a prediction with the learned overshoot. It does not stop when the weight gets to the target.
- A ratio exit is the dose × ratio. The dose is the weighed dose. If there is no weighed dose, it is the set *Dose* of a prepared brew. **Without one of the two**, the exit cannot give a weight. Then there is [no target](#no-target), as for each brew without a dose.
- If the phase has a weight exit and a ratio exit, the target is the exit that the shot gets to first. That is the smaller weight for the dose of the brew.
- If the exit is *adjustable in recipe*, the value of the selected recipe for the exit is the target.
- The target ratio does not apply to such a profile. With a machine switch, the recipe tile shows the target of the profile instead of the Brew Ratio.
- A recipe for such a profile stores the current target ratio, but ignores it while the profile ends the shot. The ratio does not apply, never shows as "modified", and the dialog does not list it.
- If an own profile loses that exit later, it is [stopped manually](#own-profiles-without-a-target-stop-by-hand). The recipe continues to ignore the stored ratio.
- *≤* exits and flow exits end only the phase. The exits of earlier phases end only their phase.
- Until the stop, the pump keeps the power of the last phase. The exit does not end the phase.
- Without a machine switch, there is no auto-stop. Then the exit ends the phase and the pump returns to 100 %. With a socket, no pump profile runs (see [Machine switch](../README.md#auto-stop)), so the exit only gives the auto-stop its target.

## End of the profile

With a relay as machine switch, the end of the **last** phase of the pump profile also ends the shot. The last phase can end at its time exit, or at an exit that ends only the phase. This also applies to a profile that you [stop by hand](#own-profiles-without-a-target-stop-by-hand).

- The integration turns off the machine switch in the same way as at a cut (same call, timeout, retries and repair issue). The pump does not return to 100 %, and the power trace of the brew has no 100 % end point.
- The `cut` event has `target_source: profile_end`. The stored brew keeps the planned `target` and `target_source` (for example `profile`, or `none`). The profile record of the brew has `profile_end_reason: profile_end`. The brew card shows "profile end" instead of a target.
- The auto-stop learns nothing from such a shot.
- Without a machine switch, or with a socket, no profile run starts. The pump profile needs a relay as machine switch.

- This applies in each [pump control mode](pump-control.md#modes) (`off`, `observe`, `throttle`). The profile is the source of the target, also if it does not control the pump. With a machine switch, a target ratio of 0 does not turn off the auto-stop for such a profile. To turn it off, select a different profile or remove the machine switch.

The profile of the running shot counts. If you select a profile during a brew, it applies to the next brew. The stored brew keeps the target of the profile that it ran with. No built-in profile has such an exit.

### Own profiles without a target: stop by hand

An **own** profile is an imported profile, a profile that you made in the editor with **New**, or a copy. If the last phase of an own profile has **no** *weight ≥* or *ratio ≥* exit, you stop it **manually**:

- The auto-stop has no target for the shots of this profile. The target ratio does not apply, also without a dose. This is intentional, thus the auto-stop does not report it as [no target](#no-target).
- There is no cut. Thus the auto-stop learns nothing from such a shot. Stored brews have no `target`.
- While the profile is active, the attribute `auto_stop_target` of the *Brew profile* select is `false`. In the [diagnostics](../README.md#troubleshooting), `auto_stop` shows `enabled: false` and `stop_by_hand: true`.
- A recipe for such a profile stores the current target ratio as a number, but ignores it.
- The recipe tile shows a read-only row **Manual** instead of the Brew Ratio row. The previews show no *Target weight*.
- The pump does what the profile tells it, and the profile needs a relay as machine switch. The shot ends when the last phase ends, see [End of the profile](#end-of-the-profile).

**Built-in profiles** do not change: they stop at the target ratio as before.

- **Duplicate** (and the export of a built-in) gives the copy an exit *ratio ≥ <the ratio of the original>* in its last phase. The exit is adjustable in recipe.
- This ratio is the ratio that the built-in would stop at if you selected it now:
  - For the active profile, it is the ratio in use. This also applies after you change the ratio manually while a recipe is chosen.
  - For a different profile, it is the ratio of the selected recipe if that recipe uses this built-in. If not, it is the Brew Ratio.
  - At 0, the copy gets no exit. You stop that copy manually.
- The copy keeps the value from the time of the copy. It stops at that ratio, or at the value of a recipe for the exit. It does not stop at a ratio that the built-in gets later from a different recipe. Thus it stops at the ratio that the original had at the time of the copy.
- To stop the copy manually, delete that exit in the editor.
- If you duplicate an own profile, the copy is identical.

A GaggiMate profile can have a `ratio` target at the **top level** of its JSON:

- At the import, the profile gets that ratio as a *ratio ≥* exit of its last phase, adjustable in recipe.
- If the last phase already has a *weight ≥* or *ratio ≥* exit, that exit applies and the profile drops the top-level value.
- The value must be 0.5–5 (as the target ratio). If not, the import stops with an error.
- A stored profile with a value outside this range keeps the entry, logs a warning and is stopped manually. See [Profile format](pump-control.md#profile-format).

## No target

If a machine switch is set and the auto-stop finds no target for a brew, the auto-stop does **not stop** that brew. A target is available in one of these cases:

- The target ratio is not 0 and there is a dose. The dose is a weighed dose or the set *Dose* of a brew that starts with *Prepare brew* on.
- The last phase of the profile has a *weight ≥* exit.

Without one of the two:

- The event `no_target` fires one time for that brew (attributes `profile`, `ratio`, `dose`, `dose_source`, `prepared`, `bean`).
- The card shows "no target" below the weight (live and ready view) and below the yield of the saved brew.
- The saved brew has `target: null`, `target_source: none`.

Flushes and rinses usually have no dose. Thus they also fire `no_target` while a machine switch is set. The attribute `prepared` tells if *Prepare brew* was on at the start of the brew, so you can tell the two apart. The auto-stop does not report an own profile that you stop manually. Without a machine switch, the auto-stop is off and reports nothing.

## Event entity "Auto-stop"

One event per step of an auto-stop. Event types:

| Event type | Meaning |
|---|---|
| `cut` | The switch went off. `attempt` 1 = the cut, > 1 = a retry that was successful. The event fires when the call returns, usually before the switch reports. Thus it has no `switch_latency`. It also fires when the machine switch goes off and the auto-stop did not get to a target: you turn off the [Brew switch](brews.md#brew-switch), a brew that the Brew switch started ends without a cut, or a start is not successful. These events have `target_source: hand` and `target` 0. The auto-stop learns nothing from them. When the last phase of a pump profile ends the shot, the `cut` event has `target_source: profile_end`. Thus an automation on `cut` sees each stop of the machine, not only the stops at the target. |
| `switch_failed` | The `turn_off` call did not operate correctly, or the switch is missing or unavailable. The auto-stop then tries the cut again (see [Failed cuts and retries](#failed-cuts-and-retries)). Retries that are not successful only write to the log. |
| `cut_failed` | The auto-stop stopped the retries after 2 minutes. `attempt` = number of attempts. The machine can still run. `reason: handover_expired`: Home Assistant was down for more than 10 minutes during the retries, thus the auto-stop did not continue them. |
| `no_target` | One time for each brew: a machine switch is set, but the brew has [no target](#no-target). The auto-stop does not stop the machine. |
| `cut_skipped` | One time for each brew: the weight is more than 5 g above the target and was not below the target in this brew (a cup that is not tared). The auto-stop does not stop the machine. Attribute `weight`: the weight at that time. |
| `learned` | Result: the auto-stop learned from the shot. |
| `outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown`, `delayed_data` | Result: the auto-stop did not learn from the shot. The event type tells why (see [Learning](#learning)). `switch_latency_unknown`: the switch did not report `off` within 5 s, was not `on`, or the call did not operate correctly. |

Attributes:

- `target`, `target_source`, `dose`, `dose_source` (`auto` = weighed, `set` = the number *Dose*, or null), `cut_weight`, `cut_flow`, `predicted_overshoot`, `final_yield` and `deviation` (when known), `bean`.
- The result events also have `switch_latency`.
- `cut`, `switch_failed` and `cut_failed` also have `attempt`.
- `no_target` and `cut_skipped` have `target`, `target_source`, `dose`, `dose_source`, `bean` and their own attributes in the table above.

Event entities restore their last state after a restart. Thus an automation with a state trigger on this entity must ignore the change from `unavailable`/`unknown` (`not_from`). If not, it fires again after each restart. See the [example in the README](../README.md#notify-on-a-failed-cut).

## The cut

After the switch goes off, the weight continues to increase. The command takes time (scale → Home Assistant → plug → pump), and the puck drips. The model for the overshoot is `c + tau × flow at the cut`.

**Flow.** The auto-stop calculates the flow from the weight. It does not use the flow value of the scale, because that value is 1–1.5 s late. The flow is the median of the slopes between all pairs of weight samples of the last 2 s (Theil–Sen). Thus a sample that falls back by up to approximately 3 g after a jump (pump vibration) changes the flow only a little. The auto-stop treats a flow above 8 g/s as broken. For comparison, espresso runs at 1–3 g/s, and the fastest recorded shot had a peak of 4.7 g/s. With a broken flow, the cut uses only `weight + c`.

**Sample filter.** A single weight sample can jump further than a shot can pour:

- more than 5 g down, or
- more than 5 g + 8 g/s × the time since the last sample up. The calculation uses a maximum of 1 s for that time.

The auto-stop holds back such a sample, and the next sample decides:

- If the next sample is on the old level, the auto-stop drops the held sample. That sample never causes a cut.
- If the next sample is on the new level (cup lifted or put on the scale), the two samples count.

A sample more than 3 g above the robust line through the flow window does not start the cut alone. The next sample decides.

**Rule.** On each weight sample of a running brew (the timer of the scale counts), the integration calculates

`weight + c + tau × flow + flow × dt/2 ≥ target`

If the condition is true, the integration turns off the switch. It does this one time for each brew. The sample handler does not wait for the switch. The term `dt/2` compensates for the sample interval. The scale sends a weight only approximately every 0.3 s. Thus a cut at the first sample past the threshold would be up to one sample interval of flow late (0–1 g). `dt` is the median of the last 15 sample intervals of the running brew. Until 3 intervals are known, it is 0.3 s. Its range is 0.1–1 s. This term is fixed. The auto-stop does not learn it.

In these cases, the auto-stop never cuts (a cup that is not tared):

- The weight is more than 5 g above the target. The auto-stop then fires `cut_skipped` one time.
- The weight is already past the threshold when the brew starts.

Exception: [late cuts after a gap in the scale data](#late-cuts-after-a-gap-in-the-scale-data).

**After the cut**, the timer of the scale continues to run. While the timer is paused, the scale sends no weight, and the station would not get the drips. The auto-stop stops the timer at the first of these times:

- The weight is stable (changes by a maximum of 0.2 g within 2 s), and after that, `tail_seconds` passed (default 3 s, for late drops).
- 20 s passed after the cut (a backstop).
- You lift the cup. Then the auto-stop stops the timer immediately.

The weight at that time is the saved yield. Thus the yield includes the drips. In the live view and in the saved brew, the brew time ends at the cut (pump off), while the weighing continues. The display of the scale continues to count until the timer stops. The station saves the brew immediately at that timer stop. There is no extra capture tail, because the drips are already in the cup.

The station sets the pump power (pump throttle, pump profiles) back to full power only when the machine switch reports `off` after the cut. It does not do this while the pump still runs. Without an `off` report, it sets the pump power back at the first of these times:

- 5 s after a successful `turn_off` call,
- when the auto-stop stops the retries of a cut that is not successful,
- when the switch shows `on` again and no retry is pending.

## Learning

If the station saved the brew normally, the shot is one learning sample:

- `x` = flow at the cut.
- `y` = final weight − weight at the cut, with a correction for the [switch latency](#machine-switch-latency). The final weight is the weight at the timer stop above. If you lifted the cup after the weight was stable, it is the weight before the lift.

Thus the overshoot includes late drops.

The auto-stop calculates `tau` and `c` with recursive least squares and a forgetting factor of 0.93. Thus approximately the last 14 shots count. The start values are `tau` = 1.0 s and `c` = 0.3 g. The first 3 samples change only `tau`, and `c` stays at 0.3 g. The reason is that the flow of the first shots is usually too similar to separate the two values. From the fourth sample, the auto-stop calculates the two values. The range of `tau` is 0–3 s. The range of `c` is −0.5–3 g.

In these cases, the auto-stop does not learn from the shot. The result event names the reason:

- `outlier`, one of these:
  - an overshoot outside 0–5 g (cup bumped or lifted),
  - a flow at the cut above 8 g/s,
  - a cut that is not *clean*. That is a confirmed weight jump within the 2 s before the cut, or fewer than 4 frames in that window. A weight jump is a touched or lifted cup, or also a gap in the scale data. The flow ignores a single dropped frame, and such a frame does not make the cut unclean.
- `not_settled`: the weight did not become stable within the 20 s after the cut, or you stopped the timer manually before that. The saved yield still includes all weight up to the timer stop.
- `cup_lifted`: you lifted the cup before the drips stopped.
- `brew_discarded`: the station did not save the run (too short, too little yield).
- `brew_truncated`: the station saved the brew, but a connection drop cut its data short (see [Connection drops](brews.md#brew-detection)).
- `switch_latency_unknown`: see [Machine switch latency](#machine-switch-latency).
- `delayed_data`: the stop occurred on [held-back scale data](brews.md#brew-detection). Home Assistant or the connection to the scale stalled immediately before the stop. Thus the stop used old readings. A stall earlier in the shot has no effect.
- The auto-stop never learns from shots that stopped in a different way, and from [late cuts](#late-cuts-after-a-gap-in-the-scale-data).

There is one model for all beans. The station stores the bean with each brew only for your own analysis. Throttled shots (pump throttle, or a pump profile that decreased the pump power) use the same model. Their journal entries have the mark `throttled`.

## Learning journal

The station keeps each accepted sample in a journal of the last 50 samples. The journal is stored with the model. Each entry has the flow at the cut, the overshoot that the auto-stop learned and the brew of the sample.

If you delete a brew (card or [`delete_brew`](services.md#coffee_assistantdelete_brew)), the station removes its sample and calculates the model again:

1. The calculation starts from the model before the first sample of the journal.
2. It applies the same update to all other samples in the journal, in their sequence.

Without a deletion, the result is exactly the model that the auto-stop learned shot by shot. The start model contains all samples older than the last 50. You cannot remove these samples. With the forgetting factor, their weight is below 0.93^50 ≈ 2.6 %.

[`learn_stop_from_brew`](services.md#coffee_assistantlearn_stop_from_brew) teaches the model from a past brew, for example a brew that an earlier automation stopped.

## Machine switch latency

On each cut, the integration measures the seconds from its `turn_off` call until the machine switch reports `off`. `tau` is the total effective latency. It includes a *nominal* switch latency: the median of the last 15 measured cuts (0.07 s until 3 cuts are known). The switch latency can be different from the nominal value. The auto-stop corrects each learning sample by the part of its overshoot that this difference caused: `adjusted_overshoot` = overshoot − flow × (switch latency − nominal).

The latency of a cut can be unknown:

- no `off` report within 5 s,
- the switch was already `off` or unavailable at the cut,
- the call did not operate correctly.

The auto-stop does not learn from such a cut (`switch_latency_unknown`). After 3 auto-stops in sequence without an `off` report in time, a repair issue appears. The issue closes at the next measured latency.

Each brew stores its `switch_latency` (or `switch_latency_unknown: true`), see [Stored brew](brews.md#stored-brew).

## Failed cuts and retries

The `turn_off` call can be unsuccessful: an error, or no answer within 5 s. The switch can also be missing or unavailable. Then `switch_failed` fires, and the auto-stop tries the cut again for **2 minutes**:

- every second for the first 10 attempts,
- then every 5 s,
- and immediately each time the switch shows `on` again (for example a Zigbee or ESPHome relay that connects again).

What occurs during and after the retries:

- A successful retry fires `cut` with `attempt` > 1. Retries that are not successful only write to the log.
- If the switch reports `off`, the retries stop.
- Until the cut is successful, the station does not set the pump power back to full power.
- After 2 minutes, the auto-stop stops the retries and fires `cut_failed`. With a *Pump power* entity in `throttle` mode, the pump then returns to **full power**, as at the end of each shot.
- A reload of the integration or a Home Assistant restart does not stop the retries. This also applies while the first attempt waits for an answer. The retries continue after the setup within the same 2 minutes, counted from the first error. If the 2 minutes passed, the auto-stop stops the retries immediately. Until then, the pump power does not change.
- If Home Assistant was down for more than 10 minutes, the auto-stop does not try the cut again. It reports that it stopped the retries:
  - `cut_failed` with `reason: handover_expired`,
  - the repair issue tells that the auto-stop stopped,
  - the station sets the pump back as after each shot.
- If the switch reports `off` at the start, or a different switch is configured, the auto-stop reports nothing and the issue closes.
- If the switch reports `off` between two attempts, the retries stop and the pump returns to full power immediately.
- A repair issue appears already with the **first** attempt that is not successful ("still trying"). Its text changes when the auto-stop stops the retries. The issue closes when the switch reports `off` or an auto-stop is successful.

## Late cuts after a gap in the scale data

A gap in the scale data can occur during a brew (connection drop, the brew continued). The prediction of that brew was below the target, and the auto-stop did not cut it yet. If its weight comes back past the target after the gap, the auto-stop cuts it immediately.

The same applies to a new brew only if all of these conditions are true:

- The gap parked the last brew. The brew did not end regularly (timer stopped, saved or discarded).
- Between the two brews, the machine switch never reported `off` and never was unavailable/unknown (the same relay start).
- The new brew starts within 120 s.
- Its first weight continues the old weight. It is a maximum of 5 g lower. It is a maximum of 5 g plus 1.5 × the last flow (minimum 1 g/s) × the time between, higher. The shot keeps its flow. A full mug that is not tared is far above that value.

Thus a shot that stopped at the machine below the target never continues into the next cup. The auto-stop never learns from such a late cut.

## Repair issues

| Issue | When | Goes away |
|---|---|---|
| Machine switch could not be used | The configured machine switch does not exist, or it is missing or unavailable when the auto-stop tries to turn off the machine. The integration looks for the switch when Home Assistant started, when the integration reloads and when the options change. The issue does not appear if the switch only becomes unavailable while no brew runs. An example is a relay that gets power from the socket of the machine and closes each time the machine is off. | The switch is available again, you select a different switch, or you empty the option |
| Machine switch does not report off in time | 3 auto-stops in sequence without an `off` report within 5 s | At the next measured latency |
| Auto-stop cannot / could not switch the machine off | First cut attempt that is not successful ("still trying"). The text changes when the auto-stop stops the retries. It also tells if the pump went back to full power. | The switch reports `off`, or an auto-stop is successful |

## Notes

- The station stores the learned model for each scale. It removes the model together with the integration.
- The timer continues to run until the weight is stable, plus `tail_seconds`. Thus the yield of the saved brew includes the drips. The brew time ends at the cut.
- With a weighed dose or a *weight ≥* exit, the auto-stop also operates without *Prepare brew*. The set *Dose* counts only for brews that start on the scale with *Prepare brew* on.
- A reload, restart or connection drop can occur between a cut and the timer stop. Then the timer continues to run until you stop it manually. The saved brew time is the full timer time, because the station keeps the cut time only in memory.
