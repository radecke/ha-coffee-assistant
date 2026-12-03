# Flow phase start power and learning: simulation

Decision 0067. Column "old" is the code before fix round 1 (b64a17d, learning on), "new" is the code
with the reliable-flow rule for the start power (P1a) and the 4 s flow history for learning (P2).
Reproduce (run the same in a copy of the old tree):

```
python3 tests/sim/flow_phase_sim.py run new.json
python3 tests/sim/flow_phase_sim.py compare old.json new.json
python3 tests/sim/learning_quality_sim.py run new_lq.json
python3 tests/sim/learning_quality_sim.py compare old_lq.json new_lq.json
python3 tests/sim/target_time_sim.py run tt_new.json
python3 tests/sim/target_time_sim.py compare tt_old.json tt_new.json
```

## Set-up

Profile: phase 1 at 100 % (1 s or 6 s), optionally a 4 s pause, then one flow phase of 15 s. Machine:
`tests/throttle_sim.py` (dead time and lag, scale delay, noise, outlier frames, no idle frames before the
pump). Axes: pump exponent gamma 0.7 / 1 / 1.5 / 2.2 (the model starts at 1), pump dead time 1 / 1.5 / 2.5 s,
puck "free" (no puck, 5.4 g/s at 100 %) and "espresso" (flow at 100 % rises to ~2.5-3 g/s), target flow
1.5 / 2 / 3 / 4.5 g/s, pump minimum 10 % and 0 %, 3 seeds, with and without a pause before. *Flow at 100 %* is
5.4 g/s. Measures (true flow of the simulated pump): *reach* = first time the flow stays within
+-0.3 g/s for 2 s (mean over runs that reach), *no-reach* = runs that never do in 15 s, *over* / *under* =
largest excess / shortfall from the phase start + dead time + 1.5 s, *err last 5 s* = mean |flow - target|.
The columns "new (no learn)" and "new-L" are learning off / on.

## Reading (pump minimum 10 %)

* Before the fix the sim let a flow phase use the flow at the phase change even 1 s after the pump
  start. The real signal path does not give such a flow (see the test on the stored real brew: the
  estimate at 1 s reads 0 to 6 g/s depending on idle frames, and the start would be 34 % or 100 % by
  chance). The reliability rule makes the start the power before in that case.
* Free flow, 1 s full power before: old overshoot 1.90 g/s, new 2.65 g/s (the same as 94a5db7, where the
  start was always 100 %); reach 7.6 -> 9.1 s, never in band 59 -> 72 of 144. Against 94a5db7 the gain of
  1.1.3b5 remains only after a pause and after longer phases.
* Free flow, 6 s full power: overshoot 0.35 -> 0.82 g/s, never in band 36 -> 41; in 4 of 12 sampled runs the
  rule rejected the flow because a vibration frame (a fall back and return of > 3 g) looked like a jump.
* Espresso and after a pause: unchanged (the start does not use the scale flow there).
* Learning: see the learning quality table. The 4 s rule removes the samples with a short flow history
  (mid puck, 6 s before: 24-27 of 27 runs learned before, none now); with 10 s before nothing changes.
  In this simulation those short-history samples were not biased (mean gamma 1.00 for a true 1.0); the
  bias reported in the review was not reproduced with these pucks.
* Target time is untouched: last section.

## Flow phase tables

### pump minimum 10 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 6.8 | 7.1 | 7.1 | 90/106/106 | 0.85 / 0.99 / 0.99 | 0.63 / 0.62 / 0.62 | 0.60 / 0.68 / 0.68 | 20-100 / 20-100 |
| 1.0 | 288 | 5.4 | 5.8 | 5.8 | 80/92/92 | 0.65 / 0.83 / 0.83 | 0.78 / 0.74 / 0.74 | 0.51 / 0.55 / 0.55 | 22-100 / 22-100 |
| 1.5 | 288 | 7.3 | 7.3 | 7.3 | 85/81/81 | 0.59 / 0.75 / 0.75 | 1.04 / 0.99 / 0.99 | 0.49 / 0.49 / 0.49 | 22-100 / 22-100 |
| 2.2 | 288 | 8.3 | 8.4 | 8.4 | 129/123/123 | 0.63 / 0.77 / 0.77 | 1.36 / 1.30 / 1.30 | 0.59 / 0.57 / 0.57 | 22-100 / 22-100 |

### pump minimum 10 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 6.9 | 7.1 | 7.1 | 82/91/91 | 0.59 / 0.74 / 0.74 | 0.96 / 0.92 / 0.92 | 0.40 / 0.43 / 0.43 | 24-100 / 24-100 |
| 1.5 | 384 | 7.2 | 7.4 | 7.4 | 111/116/116 | 0.66 / 0.81 / 0.81 | 0.95 / 0.91 / 0.91 | 0.49 / 0.52 / 0.52 | 23-100 / 23-100 |
| 2.5 | 384 | 6.3 | 6.6 | 6.6 | 191/195/195 | 0.79 / 0.95 / 0.95 | 0.95 / 0.90 / 0.90 | 0.75 / 0.77 / 0.77 | 20-100 / 20-100 |

### pump minimum 10 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.9 | 6.9 | 6.9 | 216/216/216 | 0.33 / 0.33 / 0.33 | 1.42 / 1.42 / 1.42 | 0.65 / 0.65 / 0.65 | 41-100 / 41-100 |
| free | 576 | 6.8 | 7.2 | 7.2 | 168/186/186 | 1.03 / 1.34 / 1.34 | 0.49 / 0.41 / 0.41 | 0.45 / 0.50 / 0.50 | 20-100 / 20-100 |

### pump minimum 10 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 7.0 | 7.3 | 7.3 | 92/100/100 | 1.09 / 1.34 / 1.34 | 0.38 / 0.32 / 0.32 | 0.51 / 0.57 / 0.57 | 20-96 / 20-96 |
| 2.0 | 288 | 6.0 | 6.2 | 6.2 | 50/60/60 | 0.86 / 1.07 / 1.07 | 0.63 / 0.57 / 0.57 | 0.43 / 0.46 / 0.46 | 26-100 / 26-100 |
| 3.0 | 288 | 8.4 | 8.7 | 8.7 | 75/77/77 | 0.47 / 0.59 / 0.59 | 1.17 / 1.12 / 1.12 | 0.35 / 0.35 / 0.35 | 42-100 / 42-100 |
| 4.5 | 288 | 5.4 | 5.6 | 5.6 | 167/165/165 | 0.31 / 0.33 / 0.33 | 1.64 / 1.63 / 1.63 | 0.91 / 0.91 / 0.91 | 74-100 / 74-100 |

### pump minimum 10 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 6.8 | 6.8 | 36/36/36 | 0.48 / 0.48 / 0.48 | 1.75 / 1.75 / 1.75 | 0.81 / 0.81 / 0.81 | 64-97 / 64-97 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 56/56/56 | 0.48 / 0.48 / 0.48 | 0.83 / 0.83 / 0.83 | 0.54 / 0.54 / 0.54 | 50-97 / 50-97 |
| espresso / pause 1 s full power | 144 | 8.1 | 8.1 | 8.1 | 72/72/72 | 0.16 / 0.16 / 0.16 | 1.74 / 1.74 / 1.74 | 0.67 / 0.67 / 0.67 | 47-100 / 47-100 |
| espresso / pause 6 s full power | 144 | 8.4 | 8.4 | 8.4 | 52/52/52 | 0.20 / 0.20 / 0.20 | 1.35 / 1.35 / 1.35 | 0.57 / 0.57 / 0.57 | 41-100 / 41-100 |
| free / 1 s full power | 144 | 7.6 | 9.1 | 9.1 | 59/72/72 | 1.90 / 2.65 / 2.65 | 0.36 / 0.19 / 0.19 | 0.60 / 0.74 / 0.74 | 20-100 / 44-100 |
| free / 6 s full power | 144 | 5.8 | 6.4 | 6.4 | 36/41/41 | 0.35 / 0.82 / 0.82 | 0.76 / 0.59 / 0.59 | 0.34 / 0.39 / 0.39 | 20-100 / 20-100 |
| free / pause 1 s full power | 144 | 7.0 | 7.0 | 7.0 | 37/37/37 | 0.95 / 0.95 / 0.95 | 0.40 / 0.40 / 0.40 | 0.43 / 0.43 / 0.43 | 24-100 / 24-100 |
| free / pause 6 s full power | 144 | 7.0 | 7.0 | 7.0 | 36/36/36 | 0.93 / 0.93 / 0.93 | 0.43 / 0.43 / 0.43 | 0.43 / 0.43 / 0.43 | 24-100 / 24-100 |

### pump minimum 10 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.1 | 7.7 | 7.7 | 95/108/108 | 1.19 / 1.56 / 1.56 | 1.06 / 0.97 / 0.97 | 0.70 / 0.77 / 0.77 | 20-100 / 44-100 |
| 6 s full power | 288 | 5.2 | 5.5 | 5.5 | 92/97/97 | 0.41 / 0.65 / 0.65 | 0.80 / 0.71 / 0.71 | 0.44 / 0.47 / 0.47 | 20-100 / 20-100 |
| pause 1 s full power | 288 | 7.5 | 7.5 | 7.5 | 109/109/109 | 0.55 / 0.55 / 0.55 | 1.07 / 1.07 / 1.07 | 0.55 / 0.55 / 0.55 | 24-100 / 24-100 |
| pause 6 s full power | 288 | 7.7 | 7.7 | 7.7 | 88/88/88 | 0.57 / 0.57 / 0.57 | 0.89 / 0.89 / 0.89 | 0.50 / 0.50 / 0.50 | 24-100 / 24-100 |

### pump minimum 0 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 6.6 | 6.8 | 6.8 | 99/116/116 | 0.85 / 0.99 / 0.99 | 0.63 / 0.63 / 0.63 | 0.62 / 0.69 / 0.70 | 11-100 / 11-100 |
| 1.0 | 288 | 5.4 | 5.8 | 5.8 | 80/92/92 | 0.65 / 0.83 / 0.83 | 0.77 / 0.74 / 0.74 | 0.53 / 0.56 / 0.57 | 14-100 / 14-100 |
| 1.5 | 288 | 7.2 | 7.3 | 7.2 | 93/83/87 | 0.59 / 0.75 / 0.75 | 1.03 / 0.98 / 0.97 | 0.50 / 0.50 / 0.50 | 14-100 / 14-100 |
| 2.2 | 288 | 8.2 | 8.4 | 8.4 | 131/126/124 | 0.63 / 0.78 / 0.78 | 1.35 / 1.29 / 1.28 | 0.59 / 0.57 / 0.57 | 14-100 / 14-100 |

### pump minimum 0 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 6.9 | 7.2 | 7.2 | 84/92/92 | 0.59 / 0.74 / 0.74 | 0.95 / 0.92 / 0.92 | 0.41 / 0.44 / 0.45 | 16-100 / 16-100 |
| 1.5 | 384 | 7.1 | 7.4 | 7.4 | 120/123/124 | 0.66 / 0.81 / 0.81 | 0.95 / 0.91 / 0.90 | 0.50 / 0.52 / 0.53 | 15-100 / 15-100 |
| 2.5 | 384 | 6.0 | 6.3 | 6.3 | 199/202/203 | 0.79 / 0.95 / 0.95 | 0.94 / 0.90 / 0.89 | 0.76 / 0.77 / 0.78 | 11-100 / 11-100 |

### pump minimum 0 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.8 | 6.8 | 6.8 | 228/226/228 | 0.33 / 0.33 / 0.33 | 1.41 / 1.42 / 1.41 | 0.66 / 0.65 / 0.66 | 34-100 / 34-100 |
| free | 576 | 6.8 | 7.3 | 7.3 | 175/191/191 | 1.03 / 1.34 / 1.34 | 0.49 / 0.40 / 0.40 | 0.45 / 0.50 / 0.50 | 11-100 / 11-100 |

### pump minimum 0 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 6.9 | 7.2 | 7.2 | 99/103/105 | 1.10 / 1.35 / 1.35 | 0.37 / 0.32 / 0.31 | 0.54 / 0.58 / 0.60 | 11-95 / 11-95 |
| 2.0 | 288 | 6.0 | 6.2 | 6.2 | 51/60/60 | 0.86 / 1.07 / 1.07 | 0.61 / 0.57 / 0.56 | 0.44 / 0.47 / 0.47 | 18-100 / 18-100 |
| 3.0 | 288 | 8.3 | 8.6 | 8.6 | 86/88/88 | 0.46 / 0.59 / 0.59 | 1.16 / 1.11 / 1.11 | 0.35 / 0.35 / 0.35 | 36-100 / 36-100 |
| 4.5 | 288 | 5.4 | 5.7 | 5.7 | 167/166/166 | 0.30 / 0.33 / 0.33 | 1.65 / 1.64 / 1.64 | 0.91 / 0.91 / 0.91 | 71-100 / 71-100 |

### pump minimum 0 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 6.8 | 6.8 | 36/36/36 | 0.48 / 0.48 / 0.48 | 1.75 / 1.75 / 1.75 | 0.81 / 0.81 / 0.81 | 61-97 / 61-97 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 58/56/58 | 0.48 / 0.48 / 0.48 | 0.80 / 0.83 / 0.80 | 0.59 / 0.55 / 0.59 | 48-97 / 48-97 |
| espresso / pause 1 s full power | 144 | 7.9 | 7.9 | 7.9 | 78/78/78 | 0.16 / 0.16 / 0.16 | 1.74 / 1.74 / 1.74 | 0.68 / 0.68 / 0.68 | 39-100 / 39-100 |
| espresso / pause 6 s full power | 144 | 8.3 | 8.3 | 8.3 | 56/56/56 | 0.20 / 0.20 / 0.20 | 1.35 / 1.35 / 1.35 | 0.57 / 0.57 / 0.57 | 34-100 / 34-100 |
| free / 1 s full power | 144 | 7.4 | 9.1 | 9.1 | 61/72/72 | 1.89 / 2.65 / 2.65 | 0.35 / 0.18 / 0.18 | 0.63 / 0.77 / 0.77 | 11-100 / 40-100 |
| free / 6 s full power | 144 | 5.7 | 6.4 | 6.4 | 38/43/43 | 0.35 / 0.83 / 0.83 | 0.76 / 0.59 / 0.59 | 0.34 / 0.40 / 0.40 | 11-100 / 11-100 |
| free / pause 1 s full power | 144 | 7.1 | 7.1 | 7.1 | 36/36/36 | 0.95 / 0.95 / 0.95 | 0.40 / 0.40 / 0.40 | 0.42 / 0.42 / 0.42 | 16-100 / 16-100 |
| free / pause 6 s full power | 144 | 6.9 | 6.9 | 6.9 | 40/40/40 | 0.93 / 0.93 / 0.93 | 0.43 / 0.43 / 0.43 | 0.42 / 0.42 / 0.42 | 16-100 / 16-100 |

### pump minimum 0 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.0 | 7.7 | 7.7 | 97/108/108 | 1.19 / 1.56 / 1.56 | 1.05 / 0.97 / 0.97 | 0.72 / 0.79 / 0.79 | 11-100 / 40-100 |
| 6 s full power | 288 | 5.1 | 5.5 | 5.5 | 96/99/101 | 0.42 / 0.65 / 0.65 | 0.78 / 0.71 / 0.69 | 0.47 / 0.47 / 0.50 | 11-100 / 11-100 |
| pause 1 s full power | 288 | 7.4 | 7.4 | 7.4 | 114/114/114 | 0.56 / 0.56 / 0.56 | 1.07 / 1.07 / 1.07 | 0.55 / 0.55 / 0.55 | 16-100 / 16-100 |
| pause 6 s full power | 288 | 7.5 | 7.5 | 7.5 | 96/96/96 | 0.57 / 0.57 / 0.57 | 0.89 / 0.89 / 0.89 | 0.50 / 0.50 / 0.50 | 16-100 / 16-100 |

### pump minimum 10 %: espresso puck, targets the puck can deliver (1.5 and 2 g/s), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 72 | 4.7 | 4.7 | 4.7 | 0/0/0 | 0.96 / 0.96 / 0.96 | 0.75 / 0.75 / 0.75 | 0.74 / 0.74 / 0.74 | 64-97 / 64-97 |
| 6 s full power | 72 | 3.4 | 3.4 | 3.4 | 20/20/20 | 0.96 / 0.96 / 0.96 | 0.15 / 0.15 / 0.15 | 0.33 / 0.33 / 0.33 | 50-97 / 50-97 |
| pause 1 s full power | 72 | 7.6 | 7.6 | 7.6 | 10/10/10 | 0.32 / 0.32 / 0.32 | 0.94 / 0.94 / 0.94 | 0.29 / 0.29 / 0.29 | 47-96 / 47-96 |
| pause 6 s full power | 72 | 7.0 | 7.0 | 7.0 | 6/6/6 | 0.40 / 0.40 / 0.40 | 0.64 / 0.64 / 0.64 | 0.22 / 0.22 / 0.22 | 41-100 / 41-100 |

### pump minimum 10 %: free flow (no puck), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 144 | 7.6 | 9.1 | 9.1 | 59/72/72 | 1.90 / 2.65 / 2.65 | 0.36 / 0.19 / 0.19 | 0.60 / 0.74 / 0.74 | 20-100 / 44-100 |
| 6 s full power | 144 | 5.8 | 6.4 | 6.4 | 36/41/41 | 0.35 / 0.82 / 0.82 | 0.76 / 0.59 / 0.59 | 0.34 / 0.39 / 0.39 | 20-100 / 20-100 |
| pause 1 s full power | 144 | 7.0 | 7.0 | 7.0 | 37/37/37 | 0.95 / 0.95 / 0.95 | 0.40 / 0.40 / 0.40 | 0.43 / 0.43 / 0.43 | 24-100 / 24-100 |
| pause 6 s full power | 144 | 7.0 | 7.0 | 7.0 | 36/36/36 | 0.93 / 0.93 / 0.93 | 0.43 / 0.43 / 0.43 | 0.43 / 0.43 / 0.43 | 24-100 / 24-100 |

### pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 5.7 | 6.2 | 6.2 | 97/113/113 | 0.74 / 0.92 / 0.92 | 0.73 / 0.69 / 0.69 | 0.59 / 0.65 / 0.65 | 15-100 / 15-100 |
| 1.0 | 288 | 5.4 | 5.8 | 5.8 | 80/92/92 | 0.65 / 0.83 / 0.83 | 0.78 / 0.74 / 0.74 | 0.51 / 0.55 / 0.55 | 22-100 / 22-100 |
| 1.5 | 288 | 5.8 | 6.3 | 6.3 | 49/54/54 | 0.58 / 0.74 / 0.74 | 0.83 / 0.80 / 0.80 | 0.46 / 0.46 / 0.46 | 34-100 / 34-100 |
| 2.2 | 288 | 5.4 | 5.9 | 5.9 | 40/44/44 | 0.59 / 0.74 / 0.74 | 0.85 / 0.83 / 0.83 | 0.45 / 0.44 / 0.44 | 46-100 / 46-100 |

### Start power source and samples (new, learning on, fresh model)

| pump | before | puck | source | runs | with sample | learned | top reasons |
|---|---|---|---|---|---|---|---|
| F0 | 1 s | espresso | previous | 144 | 8 | 8 | no_step 82, phase_ended 54 |
| F0 | 1 s | free | previous | 144 | 0 | 0 | timer_after_first_drop 109, no_step 35 |
| F0 | 6 s | espresso | measured_flow | 144 | 59 | 59 | no_step 82, outlier 3 |
| F0 | 6 s | free | measured_flow | 96 | 0 | 0 | timer_after_first_drop 96 |
| F0 | 6 s | free | previous | 48 | 0 | 0 | timer_after_first_drop 36, no_step 12 |
| F0 | pause 1 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 1 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | 1 s | espresso | previous | 144 | 0 | 0 | no_step 144 |
| F10 | 1 s | free | previous | 144 | 0 | 0 | no_step 144 |
| F10 | 6 s | espresso | measured_flow | 144 | 0 | 0 | no_step 144 |
| F10 | 6 s | free | measured_flow | 96 | 0 | 0 | timer_after_first_drop 96 |
| F10 | 6 s | free | previous | 48 | 0 | 0 | no_step 48 |
| F10 | pause 1 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 1 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 6 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 6 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |

## Learning quality (gamma learned from one shot with a fresh model, true gamma for reference)

A fresh model starts at gamma 1 and one sample moves it only part of the way (RLS with a prior), so compare the flow-phase columns with the Target time column and with each other.

| pump | puck | phase before | true gamma | Target time | flow phase before | flow phase after |
|---|---|---|---|---|---|---|
| F10 | espresso | 6 s | 0.7 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | espresso | 6 s | 1.0 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | espresso | 6 s | 1.5 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | espresso | 6 s | 2.2 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | espresso | 10 s | 0.7 | 0/9 learned | 7/27 learned, mean 0.89 [0.85-0.93], mean |error| 0.19 | 7/27 learned, mean 0.89 [0.85-0.93], mean |error| 0.19 |
| F10 | espresso | 10 s | 1.0 | 0/9 learned | 8/27 learned, mean 0.98 [0.95-1.03], mean |error| 0.03 | 8/27 learned, mean 0.98 [0.95-1.03], mean |error| 0.03 |
| F10 | espresso | 10 s | 1.5 | 0/9 learned | 9/27 learned, mean 1.15 [1.10-1.20], mean |error| 0.35 | 9/27 learned, mean 1.15 [1.10-1.20], mean |error| 0.35 |
| F10 | espresso | 10 s | 2.2 | 0/9 learned | 9/27 learned, mean 1.39 [1.33-1.44], mean |error| 0.81 | 9/27 learned, mean 1.39 [1.33-1.44], mean |error| 0.81 |
| F10 | espresso_hi | 6 s | 0.7 | 1/9 learned, mean 0.99 [0.99-0.99], mean |error| 0.29 | 7/27 learned, mean 0.87 [0.80-0.95], mean |error| 0.17 | 0/27 learned |
| F10 | espresso_hi | 6 s | 1.0 | 2/9 learned, mean 1.21 [1.20-1.21], mean |error| 0.21 | 8/27 learned, mean 1.01 [0.94-1.08], mean |error| 0.03 | 0/27 learned |
| F10 | espresso_hi | 6 s | 1.5 | 3/9 learned, mean 1.57 [1.56-1.60], mean |error| 0.07 | 9/27 learned, mean 1.25 [1.17-1.35], mean |error| 0.25 | 0/27 learned |
| F10 | espresso_hi | 6 s | 2.2 | 3/9 learned, mean 2.08 [2.06-2.13], mean |error| 0.12 | 9/27 learned, mean 1.57 [1.48-1.64], mean |error| 0.63 | 0/27 learned |
| F10 | espresso_hi | 10 s | 0.7 | 1/9 learned, mean 0.99 [0.99-0.99], mean |error| 0.29 | 24/27 learned, mean 0.87 [0.78-1.01], mean |error| 0.17 | 24/27 learned, mean 0.87 [0.78-1.01], mean |error| 0.17 |
| F10 | espresso_hi | 10 s | 1.0 | 2/9 learned, mean 1.21 [1.20-1.21], mean |error| 0.21 | 27/27 learned, mean 1.05 [1.00-1.11], mean |error| 0.05 | 27/27 learned, mean 1.05 [1.00-1.11], mean |error| 0.05 |
| F10 | espresso_hi | 10 s | 1.5 | 3/9 learned, mean 1.57 [1.56-1.60], mean |error| 0.07 | 27/27 learned, mean 1.37 [1.20-1.53], mean |error| 0.13 | 27/27 learned, mean 1.37 [1.20-1.53], mean |error| 0.13 |
| F10 | espresso_hi | 10 s | 2.2 | 3/9 learned, mean 2.08 [2.06-2.13], mean |error| 0.12 | 27/27 learned, mean 1.80 [1.42-2.12], mean |error| 0.40 | 27/27 learned, mean 1.80 [1.42-2.12], mean |error| 0.40 |
| F10 | mid | 6 s | 0.7 | 0/9 learned | 24/27 learned, mean 0.81 [0.73-0.92], mean |error| 0.11 | 0/27 learned |
| F10 | mid | 6 s | 1.0 | 0/9 learned | 27/27 learned, mean 1.00 [0.95-1.06], mean |error| 0.02 | 0/27 learned |
| F10 | mid | 6 s | 1.5 | 0/9 learned | 27/27 learned, mean 1.30 [1.10-1.46], mean |error| 0.20 | 0/27 learned |
| F10 | mid | 6 s | 2.2 | 0/9 learned | 27/27 learned, mean 1.73 [1.29-2.15], mean |error| 0.47 | 0/27 learned |
| F10 | mid | 10 s | 0.7 | 0/9 learned | 24/27 learned, mean 0.82 [0.74-0.93], mean |error| 0.12 | 24/27 learned, mean 0.82 [0.74-0.93], mean |error| 0.12 |
| F10 | mid | 10 s | 1.0 | 0/9 learned | 27/27 learned, mean 0.99 [0.94-1.04], mean |error| 0.02 | 27/27 learned, mean 0.99 [0.94-1.04], mean |error| 0.02 |
| F10 | mid | 10 s | 1.5 | 0/9 learned | 27/27 learned, mean 1.28 [1.10-1.45], mean |error| 0.22 | 27/27 learned, mean 1.28 [1.10-1.45], mean |error| 0.22 |
| F10 | mid | 10 s | 2.2 | 0/9 learned | 27/27 learned, mean 1.69 [1.24-2.12], mean |error| 0.51 | 27/27 learned, mean 1.69 [1.24-2.12], mean |error| 0.51 |
| F10 | free | 6 s | 0.7 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 6 s | 1.0 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 6 s | 1.5 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 6 s | 2.2 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 10 s | 0.7 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 10 s | 1.0 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 10 s | 1.5 | 0/9 learned | 0/27 learned | 0/27 learned |
| F10 | free | 10 s | 2.2 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | espresso | 6 s | 0.7 | 0/9 learned | 16/27 learned, mean 1.00 [0.97-1.04], mean |error| 0.30 | 16/27 learned, mean 1.00 [0.97-1.04], mean |error| 0.30 |
| F0 | espresso | 6 s | 1.0 | 0/9 learned | 18/27 learned, mean 1.04 [0.99-1.09], mean |error| 0.04 | 18/27 learned, mean 1.04 [0.99-1.09], mean |error| 0.04 |
| F0 | espresso | 6 s | 1.5 | 0/9 learned | 16/27 learned, mean 1.11 [1.05-1.16], mean |error| 0.39 | 16/27 learned, mean 1.11 [1.05-1.16], mean |error| 0.39 |
| F0 | espresso | 6 s | 2.2 | 0/9 learned | 15/27 learned, mean 1.14 [1.02-1.22], mean |error| 1.06 | 15/27 learned, mean 1.14 [1.02-1.22], mean |error| 1.06 |
| F0 | espresso | 10 s | 0.7 | 0/9 learned | 16/27 learned, mean 0.96 [0.85-1.06], mean |error| 0.26 | 16/27 learned, mean 0.96 [0.85-1.06], mean |error| 0.26 |
| F0 | espresso | 10 s | 1.0 | 0/9 learned | 17/27 learned, mean 1.02 [0.95-1.09], mean |error| 0.04 | 17/27 learned, mean 1.02 [0.95-1.09], mean |error| 0.04 |
| F0 | espresso | 10 s | 1.5 | 0/9 learned | 17/27 learned, mean 1.13 [1.07-1.19], mean |error| 0.37 | 17/27 learned, mean 1.13 [1.07-1.19], mean |error| 0.37 |
| F0 | espresso | 10 s | 2.2 | 0/9 learned | 15/27 learned, mean 1.28 [1.02-1.44], mean |error| 0.92 | 15/27 learned, mean 1.28 [1.02-1.44], mean |error| 0.92 |
| F0 | espresso_hi | 6 s | 0.7 | 1/9 learned, mean 1.01 [1.01-1.01], mean |error| 0.31 | 25/27 learned, mean 0.98 [0.81-1.08], mean |error| 0.28 | 12/27 learned, mean 1.05 [1.00-1.08], mean |error| 0.35 |
| F0 | espresso_hi | 6 s | 1.0 | 2/9 learned, mean 1.22 [1.21-1.23], mean |error| 0.22 | 27/27 learned, mean 1.04 [0.96-1.10], mean |error| 0.05 | 12/27 learned, mean 1.07 [1.04-1.10], mean |error| 0.07 |
| F0 | espresso_hi | 6 s | 1.5 | 2/9 learned, mean 1.54 [1.53-1.55], mean |error| 0.04 | 27/27 learned, mean 1.15 [1.05-1.35], mean |error| 0.35 | 12/27 learned, mean 1.12 [1.05-1.16], mean |error| 0.38 |
| F0 | espresso_hi | 6 s | 2.2 | 3/9 learned, mean 2.01 [1.99-2.05], mean |error| 0.19 | 23/27 learned, mean 1.32 [1.11-1.65], mean |error| 0.88 | 8/27 learned, mean 1.17 [1.11-1.21], mean |error| 1.03 |
| F0 | espresso_hi | 10 s | 0.7 | 1/9 learned, mean 1.01 [1.01-1.01], mean |error| 0.31 | 24/27 learned, mean 0.87 [0.77-1.01], mean |error| 0.17 | 24/27 learned, mean 0.87 [0.77-1.01], mean |error| 0.17 |
| F0 | espresso_hi | 10 s | 1.0 | 2/9 learned, mean 1.22 [1.21-1.23], mean |error| 0.22 | 27/27 learned, mean 1.05 [1.00-1.11], mean |error| 0.05 | 27/27 learned, mean 1.05 [1.00-1.11], mean |error| 0.05 |
| F0 | espresso_hi | 10 s | 1.5 | 2/9 learned, mean 1.54 [1.53-1.55], mean |error| 0.04 | 27/27 learned, mean 1.37 [1.20-1.51], mean |error| 0.13 | 27/27 learned, mean 1.37 [1.20-1.51], mean |error| 0.13 |
| F0 | espresso_hi | 10 s | 2.2 | 3/9 learned, mean 2.01 [1.99-2.05], mean |error| 0.19 | 27/27 learned, mean 1.80 [1.42-2.16], mean |error| 0.40 | 27/27 learned, mean 1.80 [1.42-2.16], mean |error| 0.40 |
| F0 | mid | 6 s | 0.7 | 0/9 learned | 24/27 learned, mean 0.81 [0.72-0.93], mean |error| 0.11 | 0/27 learned |
| F0 | mid | 6 s | 1.0 | 0/9 learned | 27/27 learned, mean 1.00 [0.94-1.05], mean |error| 0.02 | 0/27 learned |
| F0 | mid | 6 s | 1.5 | 0/9 learned | 27/27 learned, mean 1.30 [1.11-1.47], mean |error| 0.20 | 0/27 learned |
| F0 | mid | 6 s | 2.2 | 0/9 learned | 27/27 learned, mean 1.72 [1.28-2.14], mean |error| 0.48 | 0/27 learned |
| F0 | mid | 10 s | 0.7 | 0/9 learned | 24/27 learned, mean 0.82 [0.72-0.95], mean |error| 0.12 | 24/27 learned, mean 0.82 [0.72-0.95], mean |error| 0.12 |
| F0 | mid | 10 s | 1.0 | 0/9 learned | 26/27 learned, mean 0.99 [0.95-1.03], mean |error| 0.02 | 26/27 learned, mean 0.99 [0.95-1.03], mean |error| 0.02 |
| F0 | mid | 10 s | 1.5 | 0/9 learned | 27/27 learned, mean 1.28 [1.10-1.44], mean |error| 0.22 | 27/27 learned, mean 1.28 [1.10-1.44], mean |error| 0.22 |
| F0 | mid | 10 s | 2.2 | 0/9 learned | 27/27 learned, mean 1.69 [1.25-2.07], mean |error| 0.51 | 27/27 learned, mean 1.69 [1.25-2.07], mean |error| 0.51 |
| F0 | free | 6 s | 0.7 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 6 s | 1.0 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 6 s | 1.5 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 6 s | 2.2 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 10 s | 0.7 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 10 s | 1.0 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 10 s | 1.5 | 0/9 learned | 0/27 learned | 0/27 learned |
| F0 | free | 10 s | 2.2 | 0/9 learned | 0/27 learned | 0/27 learned |

Target time before = after: True (288 shots)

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
