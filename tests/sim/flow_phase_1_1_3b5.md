# Flow phase start power: simulation 94a5db7 against 1.1.3b5

Decision 0067. "old" is 94a5db7 (1.1.3b4, run from a copy of that commit with the same simulation
files), "new" is this change (start power only; flow phases do not learn). Reproduce, in each tree:

```
python3 tests/sim/flow_phase_sim.py run out.json
python3 tests/sim/flow_phase_sim.py compare old.json new.json
python3 tests/sim/target_time_sim.py run tt.json
python3 tests/sim/target_time_sim.py compare tt_old.json tt_new.json
```

## Set-up

Profile: phase 1 at 100 % (1 s or 6 s), optionally a 4 s pause, then one flow phase of 15 s. Machine:
`tests/throttle_sim.py` (dead time and lag, scale delay, noise, outlier frames; no idle frames before the
pump). Axes: pump exponent gamma 0.7 / 1 / 1.5 / 2.2 (the model starts at 1), pump dead time 1 / 1.5 / 2.5 s,
puck "free" (no puck, 5.4 g/s at 100 % from the first second) and "espresso" (flow at 100 % rises to ~2.5-3 g/s),
target flow 1.5 / 2 / 3 / 4.5 g/s, pump minimum 10 % and 0 %, 3 seeds, with and without a pause before.
*Flow at 100 %* is 5.4 g/s. Measures (true flow of the simulated pump): *reach* = first time the flow stays
within +-0.3 g/s for 2 s (mean over the runs that reach), *no-reach* = runs that never do in 15 s, *over* /
*under* = largest excess / shortfall from the phase start + dead time + 1.5 s, *err last 5 s* = mean
|flow - target|, *power span* = lowest-highest command in the phase.

## Reading (pump minimum 10 %)

* Free flow, 6 s full power before, and after a pause: the start from the measured flow or from *Flow at
  100 %* removes the old 100 % start. Overshoot 1.76 -> 0.35 g/s (6 s), 2.65 -> 0.93-0.95 g/s (after a
  pause); never in band 55 -> 36 and 90-92 -> 36-37 of 144; undershoot rises 0.15-0.28 -> 0.40-0.76 g/s.
* Free flow, 1 s full power before: unchanged (2.65 g/s overshoot). A flow phase directly after a short
  phase has no reliable flow yet (the scale flow has no frames of the shot and does not show the power
  yet), so it starts at the power before, as in 94a5db7. The real stored brew (1 s phase 1) is such a case.
* Espresso puck: unchanged without a pause (the start is the power before). After a pause the start comes
  from *Flow at 100 %* with a floor of half the power before: overshoot 1.00-1.25 -> 0.32-0.40 g/s, never
  in band 33 -> 10 and 24 -> 6 of 72 (targets 1.5 and 2 g/s), reach 8.5 -> 7.6 s and 10.2 -> 7.0 s; the
  undershoot rises 0.12-0.14 -> 0.64-0.94 g/s.
* Flow phases do not teach the pump model (decision 0067): a first version did; the review showed that the
  sample of a flow phase is biased when the puck flattens, so it was removed. Target time is untouched
  (last section).

## Flow phase tables

### pump minimum 10 %: by puck and what comes before the flow phase

| puck / before | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 / 6.8 | 36 / 36 | 0.48 / 0.48 | 1.75 / 1.75 | 0.81 / 0.81 | 64-97 / 64-97 |
| espresso / 6 s full power | 144 | 4.4 / 4.4 | 56 / 56 | 0.48 / 0.48 | 0.83 / 0.83 | 0.54 / 0.54 | 50-97 / 50-97 |
| espresso / pause 1 s full power | 144 | 7.7 / 8.1 | 69 / 72 | 0.50 / 0.16 | 0.98 / 1.74 | 0.60 / 0.67 | 52-100 / 47-100 |
| espresso / pause 6 s full power | 144 | 7.2 / 8.4 | 60 / 52 | 0.62 / 0.20 | 0.60 / 1.35 | 0.58 / 0.57 | 49-100 / 41-100 |
| free / 1 s full power | 144 | 9.1 / 9.1 | 72 / 72 | 2.65 / 2.65 | 0.19 / 0.19 | 0.74 / 0.74 | 44-100 / 44-100 |
| free / 6 s full power | 144 | 7.9 / 5.8 | 55 / 36 | 1.76 / 0.35 | 0.28 / 0.76 | 0.50 / 0.34 | 30-100 / 20-100 |
| free / pause 1 s full power | 144 | 11.0 / 7.0 | 90 / 37 | 2.65 / 0.95 | 0.15 / 0.40 | 0.94 / 0.43 | 44-100 / 24-100 |
| free / pause 6 s full power | 144 | 10.9 / 7.0 | 92 / 36 | 2.65 / 0.93 | 0.15 / 0.43 | 0.93 / 0.43 | 44-100 / 24-100 |

### pump minimum 10 %: espresso puck, targets it can deliver (1.5 and 2 g/s)

| before | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1 s full power | 72 | 4.7 / 4.7 | 0 / 0 | 0.96 / 0.96 | 0.75 / 0.75 | 0.74 / 0.74 | 64-97 / 64-97 |
| 6 s full power | 72 | 3.4 / 3.4 | 20 / 20 | 0.96 / 0.96 | 0.15 / 0.15 | 0.33 / 0.33 | 50-97 / 50-97 |
| pause 1 s full power | 72 | 8.5 / 7.6 | 33 / 10 | 1.00 / 0.32 | 0.12 / 0.94 | 0.45 / 0.29 | 52-100 / 47-96 |
| pause 6 s full power | 72 | 10.2 / 7.0 | 24 / 6 | 1.25 / 0.40 | 0.14 / 0.64 | 0.39 / 0.22 | 49-100 / 41-100 |

### pump minimum 10 %: by true gamma

| gamma | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 7.0 / 6.9 | 181 / 99 | 1.54 / 0.93 | 0.50 / 0.63 | 1.00 / 0.65 | 30-100 / 20-100 |
| 1.0 | 288 | 7.6 / 5.6 | 146 / 86 | 1.50 / 0.75 | 0.52 / 0.76 | 0.77 / 0.54 | 33-100 / 22-100 |
| 1.5 | 288 | 7.9 / 7.3 | 91 / 85 | 1.45 / 0.69 | 0.63 / 1.01 | 0.56 / 0.50 | 38-100 / 22-100 |
| 2.2 | 288 | 8.1 / 8.4 | 112 / 127 | 1.41 / 0.73 | 0.82 / 1.33 | 0.50 / 0.59 | 46-100 / 22-100 |

### pump minimum 10 %: by dead time (s)

| dead | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.7 / 7.0 | 137 / 88 | 1.46 / 0.68 | 0.62 / 0.94 | 0.60 / 0.42 | 33-100 / 24-100 |
| 1.5 | 384 | 7.8 / 7.4 | 174 / 115 | 1.47 / 0.75 | 0.62 / 0.93 | 0.66 / 0.51 | 32-100 / 23-100 |
| 2.5 | 384 | 7.7 / 6.4 | 219 / 194 | 1.49 / 0.89 | 0.61 / 0.93 | 0.86 / 0.77 | 30-100 / 20-100 |

### pump minimum 10 %: by target flow (g/s)

| target | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 / 7.2 | 168 / 97 | 2.43 / 1.24 | 0.13 / 0.35 | 0.97 / 0.55 | 30-100 / 20-96 |
| 2.0 | 288 | 6.5 / 6.1 | 135 / 56 | 2.01 / 0.98 | 0.27 / 0.60 | 0.70 / 0.45 | 34-100 / 26-100 |
| 3.0 | 288 | 8.1 / 8.5 | 60 / 77 | 1.07 / 0.55 | 0.67 / 1.14 | 0.27 / 0.36 | 45-100 / 42-100 |
| 4.5 | 288 | 7.6 / 5.6 | 167 / 167 | 0.38 / 0.33 | 1.41 / 1.64 | 0.89 / 0.91 | 75-100 / 74-100 |

### pump minimum 0 %: by puck and what comes before the flow phase

| puck / before | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 / 6.8 | 36 / 36 | 0.48 / 0.48 | 1.75 / 1.75 | 0.81 / 0.81 | 61-97 / 61-97 |
| espresso / 6 s full power | 144 | 4.4 / 4.4 | 56 / 56 | 0.48 / 0.48 | 0.83 / 0.83 | 0.55 / 0.55 | 46-97 / 46-97 |
| espresso / pause 1 s full power | 144 | 7.6 / 7.9 | 71 / 78 | 0.50 / 0.16 | 0.98 / 1.74 | 0.60 / 0.68 | 47-100 / 39-100 |
| espresso / pause 6 s full power | 144 | 7.3 / 8.3 | 59 / 56 | 0.62 / 0.20 | 0.60 / 1.35 | 0.59 / 0.57 | 44-100 / 34-100 |
| free / 1 s full power | 144 | 9.1 / 9.1 | 72 / 72 | 2.65 / 2.65 | 0.18 / 0.18 | 0.77 / 0.77 | 40-100 / 40-100 |
| free / 6 s full power | 144 | 7.8 / 5.7 | 56 / 38 | 1.78 / 0.35 | 0.27 / 0.76 | 0.52 / 0.34 | 25-100 / 11-100 |
| free / pause 1 s full power | 144 | 10.9 / 7.1 | 93 / 36 | 2.65 / 0.95 | 0.14 / 0.40 | 0.97 / 0.42 | 40-100 / 16-100 |
| free / pause 6 s full power | 144 | 10.7 / 6.9 | 96 / 40 | 2.65 / 0.93 | 0.14 / 0.43 | 0.97 / 0.42 | 40-100 / 16-100 |

### pump minimum 0 %: espresso puck, targets it can deliver (1.5 and 2 g/s)

| before | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1 s full power | 72 | 4.7 / 4.7 | 0 / 0 | 0.96 / 0.96 | 0.75 / 0.75 | 0.74 / 0.74 | 61-97 / 61-97 |
| 6 s full power | 72 | 3.4 / 3.4 | 20 / 20 | 0.96 / 0.96 | 0.14 / 0.14 | 0.34 / 0.34 | 46-97 / 46-97 |
| pause 1 s full power | 72 | 8.3 / 7.5 | 35 / 10 | 1.01 / 0.32 | 0.12 / 0.94 | 0.45 / 0.29 | 47-100 / 39-95 |
| pause 6 s full power | 72 | 10.3 / 6.8 | 23 / 7 | 1.25 / 0.40 | 0.13 / 0.64 | 0.39 / 0.22 | 44-100 / 34-100 |

### pump minimum 0 %: by true gamma

| gamma | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 6.8 / 6.7 | 184 / 108 | 1.54 / 0.93 | 0.50 / 0.63 | 1.02 / 0.65 | 25-100 / 11-100 |
| 1.0 | 288 | 7.5 / 5.6 | 148 / 86 | 1.50 / 0.75 | 0.52 / 0.76 | 0.79 / 0.54 | 26-100 / 14-100 |
| 1.5 | 288 | 7.9 / 7.3 | 95 / 88 | 1.45 / 0.69 | 0.62 / 1.01 | 0.58 / 0.50 | 31-100 / 14-100 |
| 2.2 | 288 | 8.1 / 8.3 | 112 / 130 | 1.41 / 0.73 | 0.80 / 1.33 | 0.50 / 0.58 | 40-100 / 14-100 |

### pump minimum 0 %: by dead time (s)

| dead | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.6 / 7.1 | 141 / 89 | 1.46 / 0.68 | 0.62 / 0.94 | 0.62 / 0.43 | 26-100 / 16-100 |
| 1.5 | 384 | 7.8 / 7.2 | 179 / 122 | 1.47 / 0.76 | 0.62 / 0.93 | 0.68 / 0.51 | 25-100 / 15-100 |
| 2.5 | 384 | 7.7 / 6.2 | 219 / 201 | 1.50 / 0.89 | 0.60 / 0.92 | 0.87 / 0.77 | 25-100 / 11-100 |

### pump minimum 0 %: by target flow (g/s)

| target | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 / 7.0 | 171 / 101 | 2.43 / 1.24 | 0.12 / 0.35 | 1.00 / 0.56 | 25-100 / 11-95 |
| 2.0 | 288 | 6.4 / 6.1 | 138 / 56 | 2.02 / 0.99 | 0.26 / 0.60 | 0.73 / 0.46 | 28-100 / 18-100 |
| 3.0 | 288 | 8.0 / 8.4 | 64 / 88 | 1.08 / 0.54 | 0.66 / 1.14 | 0.28 / 0.36 | 39-100 / 36-100 |
| 4.5 | 288 | 7.6 / 5.7 | 166 / 167 | 0.38 / 0.33 | 1.41 / 1.65 | 0.88 / 0.91 | 73-100 / 71-100 |

### pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)

| gamma | n | reach s old / new | no-reach old / new | over g/s old / new | under g/s old / new | err last 5 s old / new | power span % old / new |
|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 5.4 / 5.9 | 145 / 106 | 1.18 / 0.84 | 0.58 / 0.71 | 0.86 / 0.63 | 15-100 / 15-100 |
| 1.0 | 288 | 6.3 / 5.6 | 122 / 86 | 1.18 / 0.75 | 0.58 / 0.76 | 0.71 / 0.54 | 22-100 / 22-100 |
| 1.5 | 288 | 6.8 / 6.1 | 97 / 53 | 1.18 / 0.68 | 0.60 / 0.81 | 0.57 / 0.46 | 34-100 / 34-100 |
| 2.2 | 288 | 7.4 / 5.7 | 71 / 42 | 1.18 / 0.69 | 0.62 / 0.84 | 0.48 / 0.45 | 46-100 / 46-100 |

### Start power source (new, fresh model)

| pump | before | puck | source | floored | scale flow not used | runs |
|---|---|---|---|---|---|---|
| F0 | 1 s full power | espresso | previous | False | - | 96 |
| F0 | 1 s full power | espresso | previous | False | power_changed | 48 |
| F0 | 1 s full power | free | previous | False | - | 96 |
| F0 | 1 s full power | free | previous | False | power_changed | 48 |
| F0 | 6 s full power | espresso | measured_flow | False | - | 144 |
| F0 | 6 s full power | free | measured_flow | False | - | 144 |
| F0 | pause 1 s full power | espresso | full_flow | False | - | 72 |
| F0 | pause 1 s full power | espresso | full_flow | True | - | 72 |
| F0 | pause 1 s full power | free | full_flow | False | - | 72 |
| F0 | pause 1 s full power | free | full_flow | True | - | 72 |
| F0 | pause 6 s full power | espresso | full_flow | False | - | 72 |
| F0 | pause 6 s full power | espresso | full_flow | True | - | 72 |
| F0 | pause 6 s full power | free | full_flow | False | - | 72 |
| F0 | pause 6 s full power | free | full_flow | True | - | 72 |
| F10 | 1 s full power | espresso | previous | False | - | 96 |
| F10 | 1 s full power | espresso | previous | False | power_changed | 48 |
| F10 | 1 s full power | free | previous | False | - | 96 |
| F10 | 1 s full power | free | previous | False | power_changed | 48 |
| F10 | 6 s full power | espresso | measured_flow | False | - | 144 |
| F10 | 6 s full power | free | measured_flow | False | - | 144 |
| F10 | pause 1 s full power | espresso | full_flow | False | - | 72 |
| F10 | pause 1 s full power | espresso | full_flow | True | - | 72 |
| F10 | pause 1 s full power | free | full_flow | False | - | 72 |
| F10 | pause 1 s full power | free | full_flow | True | - | 72 |
| F10 | pause 6 s full power | espresso | full_flow | False | - | 72 |
| F10 | pause 6 s full power | espresso | full_flow | True | - | 72 |
| F10 | pause 6 s full power | free | full_flow | False | - | 72 |
| F10 | pause 6 s full power | free | full_flow | True | - | 72 |

## Target time (unchanged)

1152 of 1152 shots identical (end, trigger, powers, sample, reason)

| pump | learning | shots | triggered | mean end s old / new | samples old / new | identical |
|---|---|---|---|---|---|---|
| F40 | off | 192 | 64/64 | 22.34 / 22.34 | 0/0 | 192/192 |
| F40 | on | 192 | 64/64 | 21.81 / 21.81 | 30/30 | 192/192 |
| F10 | off | 192 | 64/64 | 21.69 / 21.69 | 0/0 | 192/192 |
| F10 | on | 192 | 64/64 | 21.47 / 21.47 | 28/28 | 192/192 |
| F0 | off | 192 | 64/64 | 21.40 / 21.40 | 0/0 | 192/192 |
| F0 | on | 192 | 64/64 | 21.15 / 21.15 | 26/26 | 192/192 |
