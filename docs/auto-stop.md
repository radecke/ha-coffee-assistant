# Auto-stop

This page describes the auto-stop of [Coffee Assistant](../README.md#auto-stop): its entities, its targets and its events. The README has the setup.

The auto-stop turns off the **machine switch** early, so that the cup has the target weight after the drips stop. You choose the machine switch and its **switch type** (*relay* or *socket*) in the options of the station. Cut, learning, retries and repair issues are the same for both types. A socket can only stop. The Brew switch never switches it, and pump profiles do not run with it. See [Brew switch](brews.md#brew-switch).

With a scale from [basic mode](brews.md#basic-mode), the auto-stop works too. Its timing is less exact, because the weight arrives only when the entity updates.

## Contents

- [Entities](#entities)
- [Targets](#targets)
- [Event entity "Auto-stop"](#event-entity-auto-stop)
- [Learning](#learning)
- [Failed cuts](#failed-cuts)
- [Notify on a failed cut](#notify-on-a-failed-cut)
- [Repair issues](#repair-issues)

## Entities

| Entity | Description |
|---|---|
| Target ratio | Number, 0–5. 0 = no ratio target. On a new installation, the value is 0. The target is ratio × dose. A [recipe](../README.md#recipes) with a ratio sets the value. A profile whose last phase ends the shot has its own target (see [Targets](#targets)). |
| Learned stop latency | Diagnostic. The learned stop latency in seconds. |
| Stop drip | Diagnostic. The learned extra weight in grams that arrives after the cut. |
| Last switch latency | The seconds from the switch-off call until the machine switch reported `off`. The state is unknown if the switch did not report `off` within 5 s. |
| Stop learning samples | Diagnostic. The number of shots that the auto-stop learned from. |
| Stop deviation | The yield after the drips stop minus the target, for the last shot that the auto-stop stopped. The attributes show the target, its source, the dose, and the weight and flow at the cut. |
| Auto-stop | Event entity. See [below](#event-entity-auto-stop). |
| Reset stop learning | Button. It sets the learned values back to the start values. |

There is no fixed target in grams. For a target in grams, use a *weight ≥* exit in the last phase of the pump profile.

## Targets

The target of a shot comes from one of these sources:

1. **Pump profile.** The **last phase** of the active pump profile has an exit *weight ≥* or *ratio ≥*. That exit is the target instead of the target ratio. You set it in the [profile editor](card.md#profile-editor-card). If the phase has both exits, the exit that the shot reaches first is the target. A ratio exit needs a dose. If the exit is *adjustable in recipe*, the value of the chosen recipe applies.
2. **Target ratio.** The target is target ratio × dose. The dose is the weighed dose. If the station did not weigh a dose, it is the set *Dose* of a brew that starts with *Prepare brew* on.
3. **No target.** See below.

A recipe for a profile with its own target stores the ratio but ignores it.

**End of the profile.** With a relay, the end of the last phase of the pump profile also ends the shot. The integration turns off the machine switch like at a cut, and the pump does not go back to 100 %. The `cut` event has `target_source: profile_end`. The brew card shows "profile end" instead of a target. The auto-stop learns nothing from such a shot.

**Stop by hand.** An own profile whose last phase has no *weight ≥* and no *ratio ≥* exit has no auto-stop target. You stop it manually. The recipe tile shows the read-only row **Manual**. The auto-stop does not report this as "no target". The attribute `auto_stop_target` of the *Brew profile* select is `false`. A copy of a built-in profile gets the exit *ratio ≥* with the ratio of the original. Delete that exit in the editor to stop the copy by hand.

**No target.** A brew has no target if it has no dose for the ratio (or the ratio is 0) and no *weight ≥* exit. The auto-stop does **not stop** such a brew. The card shows "no target". The saved brew has `target_source: none`. The event `no_target` fires one time. Flushes and rinses have no dose, so they fire it too. The attribute `prepared` tells if *Prepare brew* was on when the brew started. Without a machine switch, the auto-stop is off and reports nothing.

**Cup not tared.** The auto-stop does not cut if the weight is more than 5 g above the target. This applies if the weight was never below the target in this brew. The event `cut_skipped` reports this one time for each brew.

## Event entity "Auto-stop"

The entity fires one event for each step. Event entities restore their last event after a restart. A state trigger on it must have `not_from: ["unavailable", "unknown"]`. See the [example below](#notify-on-a-failed-cut).

| Event type | Meaning |
|---|---|
| `cut` | The machine switch went off. `attempt` 1 is the cut. A higher number is a successful retry. The event also fires when the machine stops without a target. This occurs if you turn off the Brew switch or the last phase of a profile ends the shot (`target_source: profile_end`). |
| `switch_failed` | The switch-off call did not operate correctly, or the switch does not exist or is unavailable. The auto-stop tries again. |
| `cut_failed` | The auto-stop stopped the retries after 2 minutes. The machine can still run. |
| `no_target` | The machine switch is set, but the brew has no target. |
| `cut_skipped` | The cup is not tared. The attribute `weight` has the weight at that time. |
| `learned` | The auto-stop learned from the shot. |
| `outlier`, `not_settled`, `cup_lifted`, `brew_discarded`, `brew_truncated`, `switch_latency_unknown`, `delayed_data` | The auto-stop did not learn from the shot. The event type gives the reason. |

Attributes: `target`, `target_source` (`ratio`, `profile`, `profile_end`, `hand` or `none`), `dose`, `dose_source` (`auto` for a weighed dose, `set` for the number *Dose*) and `bean`. Also `cut_weight`, `cut_flow`, `predicted_overshoot`, `final_yield` and `deviation` when known. The events `cut`, `switch_failed` and `cut_failed` also have `attempt`. The result events also have `switch_latency`.

## Learning

After the switch goes off, the weight continues to increase. The auto-stop learns how much from each saved shot. It switches off before the target to compensate. The learning data is for the whole scale and not for each bean.

- The auto-stop does not learn from a shot that it did not stop. It does not learn from a bumped or lifted cup or from a gap in the scale data. The event type gives the reason.
- After the cut, the timer of the scale continues to run until the weight is stable, plus `tail_seconds` (3 s by default). The saved yield includes the drips. The brew time ends at the cut.
- If you delete a brew, the auto-stop removes its sample from the learning data. The station keeps the last 50 samples for this.
- The service [`learn_stop_from_brew`](services.md#coffee_assistantlearn_stop_from_brew) teaches the auto-stop from a past brew.
- **Reset stop learning** starts again from the start values.

The auto-stop measures the delay of the machine switch at each cut. If the switch does not report `off` within 5 s, the auto-stop does not learn from that cut. After three such cuts in sequence, a repair issue appears.

## Failed cuts

The switch-off call can fail, or the switch can be absent or unavailable. Then the event `switch_failed` fires, and the auto-stop tries again for **2 minutes**. It also tries again at once when the switch is available again. A reload or a restart of Home Assistant does not stop the retries.

- A successful retry fires `cut` with `attempt` above 1.
- After 2 minutes, the auto-stop fires `cut_failed`. In `throttle` mode, the pump then returns to full power.
- If Home Assistant was down for more than 10 minutes, the auto-stop does not try again. It fires `cut_failed` with `reason: handover_expired`.
- If a connection drop parks a brew below its target, the auto-stop cuts that brew at once when the weight comes back past the target.

## Notify on a failed cut

The repair issue appears in the settings. During a shot, nobody looks at the settings. This example sends a notification. It also covers the brews that the auto-stop does not stop (no target, cup not tared).

```yaml
automation:
  - alias: "Coffee: auto-stop could not switch off"
    triggers:
      - trigger: state
        entity_id: event.kitchen_auto_stop
        # Event entities restore their last event after a restart.
        not_from: ["unavailable", "unknown"]
    conditions:
      - condition: template
        value_template: >
          {{ trigger.to_state.attributes.event_type in
             ['switch_failed', 'cut_failed', 'no_target', 'cut_skipped'] }}
      # Flushes and rinses have no dose. Report "no target"
      # only for brews that start with "Prepare brew" on.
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

The second condition uses the attribute `prepared`. If you have no *Prepare brew* automation, remove that condition. Then you get a notification for each brew without a target.

## Repair issues

| Issue | When | Goes away |
|---|---|---|
| Machine switch could not be used | The machine switch does not exist or is unavailable when the auto-stop tries to turn it off. | The switch is available again, you select a different switch, or you empty the option |
| Machine switch does not report off in time | Three auto-stops in sequence without an `off` report within 5 s. | At the next measured latency |
| Auto-stop cannot / could not switch the machine off | The first cut attempt did not work ("still trying"). The text changes when the auto-stop stops the retries. | The switch reports `off`, or an auto-stop works |
