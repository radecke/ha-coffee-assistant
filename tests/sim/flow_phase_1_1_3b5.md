# Flow phase start power and learning: simulation 94a5db7 against 1.1.3b5

Decision 0067. "old" is the code of 94a5db7 (1.1.3b4, run from a copy of that commit with the same
simulation files); "new" is this change. Reproduce:

```
python3 tests/sim/flow_phase_sim.py run new.json          # in each tree
python3 tests/sim/flow_phase_sim.py compare old.json new.json
python3 tests/sim/target_time_sim.py run tt_new.json      # and the same in the old tree
python3 tests/sim/target_time_sim.py compare tt_old.json tt_new.json
```

## Set-up

Profile: phase 1 at 100 % (1 s or 6 s), optionally a 4 s pause, then one flow phase of 15 s. Machine:
`tests/throttle_sim.py` (dead time and lag, scale delay, noise, outlier frames). Axes: pump exponent
gamma 0.7 / 1 / 1.5 / 2.2 (the model starts at 1), pump dead time 1 / 1.5 / 2.5 s, puck "free" (no puck:
5.4 g/s at 100 % from the first second) and "espresso" (flow at 100 % rises to ~2.5-3 g/s, first drop at
5 s), target flow 1.5 / 2 / 3 / 4.5 g/s, pump minimum 10 % (with a 10 % dead zone) and 0 %, entity step 1 %,
3 seeds, with and without a pause before, with and without pump throttle learning. *Flow at 100 %*
is 5.4 g/s in every run (measured without coffee, as on the real machine). Old code has no learning:
its column is one run set.

Measures (true flow of the simulated pump, not the scale's estimate): *reach* = first time the flow
stays within +-0.3 g/s of the target for 2 s in a row (seconds from the phase start, mean over the
runs that reach; *no-reach* counts runs that never do within the 15 s); *over* / *under* = largest
excess / shortfall from the phase start + dead time + 1.5 s on; *err last 5 s* = mean |flow - target|
in the last 5 s; *power span* = lowest-highest command in the phase (physical %). "new" has two
columns for learning off / on, "new-L" is learning on.

Reading (pump minimum 10 %, the real machine's class):

* Free flow (no puck): the start from the measured flow or *Flow at 100 %* removes the old behaviour
  (100 % and 14 points per 3.5 s): overshoot 2.4 -> 0.5 g/s, runs that never reach the band 309 -> 115 of
  576, error in the last 5 s 0.78 -> 0.35 g/s; undershoot rises 0.2 -> 0.7 g/s because the start is not limited.
* Espresso puck, start from *Flow at 100 %* (no flow yet, "1 s full power" and after a pause): the start
  is too LOW, because *Flow at 100 %* was measured without a puck. Targets the puck can deliver (1.5 and
  2 g/s), 1 s full power before: reach 4.7 -> 7.9 s, undershoot 0.75 -> 1.22 g/s, 24 of 72 runs never reach
  the band (old: 0). The controller then holds until the first drops and climbs by at most 15 points
  per 3.5 s. This is the caveat of decision 0067 (P1b) made visible; not limited or changed here.
* Espresso puck, start from the measured flow (6 s full power before): same as old where the flow is below
  the target (start 100 %), otherwise lower start; no samples with a 10 % pump minimum (see below).
* Learning on vs off: identical in nearly every run. A sample needs a first large step (>= 15 physical
  points) after enough flow history (no_trend: a 1 s phase before has too few frames), a tared cup and
  a first drop after the start; with a 10 % pump minimum the controller's corrections (<= 15 profile
  points = 13.5 physical) never reach 15, so only a clean start step teaches. The effect of learning is
  across shots (table "gamma already learned"): with the right exponent the start is right at once.
* Target time is untouched: see the last section (1152 of 1152 shots identical).

## Flow phase tables

### pump minimum 10 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 7.0 | 6.8 | 6.8 | 181/69/69 | 1.54 / 0.51 / 0.51 | 0.50 / 0.72 / 0.72 | 1.00 / 0.43 / 0.43 | 30-100 / 19-100 |
| 1.0 | 288 | 7.6 | 4.8 | 4.8 | 146/62/62 | 1.50 / 0.29 / 0.29 | 0.52 / 0.92 / 0.92 | 0.77 / 0.43 / 0.43 | 33-100 / 22-100 |
| 1.5 | 288 | 7.9 | 7.7 | 7.7 | 91/118/118 | 1.45 / 0.28 / 0.28 | 0.63 / 1.29 / 1.29 | 0.56 / 0.54 / 0.54 | 38-100 / 22-100 |
| 2.2 | 288 | 8.1 | 9.0 | 9.0 | 112/155/155 | 1.41 / 0.35 / 0.35 | 0.82 / 1.62 / 1.62 | 0.50 / 0.71 / 0.71 | 46-100 / 22-100 |

### pump minimum 10 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.7 | 6.8 | 6.8 | 137/91/91 | 1.46 / 0.27 / 0.27 | 0.62 / 1.12 / 1.12 | 0.60 / 0.39 / 0.39 | 33-100 / 24-100 |
| 1.5 | 384 | 7.8 | 7.2 | 7.2 | 174/122/122 | 1.47 / 0.35 / 0.35 | 0.62 / 1.13 / 1.13 | 0.66 / 0.48 / 0.48 | 32-100 / 23-100 |
| 2.5 | 384 | 7.7 | 6.3 | 6.3 | 219/191/191 | 1.49 / 0.45 / 0.45 | 0.61 / 1.16 / 1.16 | 0.86 / 0.71 / 0.71 | 30-100 / 19-100 |

### pump minimum 10 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.5 | 7.8 | 7.8 | 221/289/289 | 0.52 / 0.19 / 0.19 | 1.04 / 1.60 / 1.60 | 0.63 / 0.70 / 0.70 | 49-100 / 35-100 |
| free | 576 | 9.4 | 6.2 | 6.2 | 309/115/115 | 2.43 / 0.52 / 0.52 | 0.19 / 0.68 / 0.68 | 0.78 / 0.35 / 0.35 | 30-100 / 19-100 |

### pump minimum 10 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 | 7.2 | 7.2 | 168/79/79 | 2.43 / 0.47 / 0.47 | 0.13 / 0.70 / 0.70 | 0.97 / 0.39 / 0.39 | 30-100 / 19-96 |
| 2.0 | 288 | 6.5 | 6.4 | 6.4 | 135/65/65 | 2.01 / 0.41 / 0.41 | 0.27 / 0.90 / 0.90 | 0.70 / 0.40 / 0.40 | 34-100 / 26-97 |
| 3.0 | 288 | 8.1 | 7.8 | 7.8 | 60/91/91 | 1.07 / 0.29 / 0.29 | 0.67 / 1.26 / 1.26 | 0.27 / 0.41 / 0.41 | 45-100 / 42-100 |
| 4.5 | 288 | 7.6 | 5.1 | 5.1 | 167/169/169 | 0.38 / 0.25 / 0.25 | 1.41 / 1.69 / 1.69 | 0.89 / 0.91 / 0.91 | 75-100 / 72-100 |

### pump minimum 10 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 8.7 | 8.7 | 36/80/80 | 0.48 / 0.19 / 0.19 | 1.75 / 2.10 / 2.10 | 0.81 / 0.91 / 0.91 | 64-97 / 35-100 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 56/56/56 | 0.48 / 0.48 / 0.48 | 0.83 / 0.83 / 0.83 | 0.54 / 0.54 / 0.54 | 50-97 / 50-97 |
| espresso / pause 1 s full power | 144 | 7.7 | 9.4 | 9.4 | 69/97/97 | 0.50 / 0.04 / 0.04 | 0.98 / 1.90 / 1.90 | 0.60 / 0.78 / 0.78 | 52-100 / 35-100 |
| espresso / pause 6 s full power | 144 | 7.2 | 9.6 | 9.6 | 60/56/56 | 0.62 / 0.07 / 0.07 | 0.60 / 1.55 / 1.55 | 0.58 / 0.57 / 0.57 | 49-100 / 35-100 |
| free / 1 s full power | 144 | 9.1 | 5.9 | 5.9 | 72/32/32 | 2.65 / 0.33 / 0.33 | 0.19 / 0.75 / 0.75 | 0.74 / 0.34 / 0.34 | 44-100 / 19-100 |
| free / 6 s full power | 144 | 7.9 | 5.8 | 5.8 | 55/36/36 | 1.76 / 0.35 / 0.35 | 0.28 / 0.76 / 0.76 | 0.50 / 0.34 / 0.34 | 30-100 / 20-100 |
| free / pause 1 s full power | 144 | 11.0 | 6.4 | 6.4 | 90/25/25 | 2.65 / 0.70 / 0.70 | 0.15 / 0.58 / 0.58 | 0.94 / 0.36 / 0.36 | 44-100 / 24-100 |
| free / pause 6 s full power | 144 | 10.9 | 6.5 | 6.5 | 92/22/22 | 2.65 / 0.71 / 0.71 | 0.15 / 0.61 / 0.61 | 0.93 / 0.38 / 0.38 | 44-100 / 24-100 |

### pump minimum 10 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.7 | 6.9 | 6.9 | 108/112/112 | 1.56 / 0.26 / 0.26 | 0.97 / 1.43 / 1.43 | 0.77 / 0.62 / 0.62 | 44-100 / 19-100 |
| 6 s full power | 288 | 6.2 | 5.2 | 5.2 | 111/92/92 | 1.12 / 0.41 / 0.41 | 0.55 / 0.80 / 0.80 | 0.52 / 0.44 / 0.44 | 30-100 / 20-100 |
| pause 1 s full power | 288 | 9.1 | 7.2 | 7.2 | 159/122/122 | 1.57 / 0.37 / 0.37 | 0.56 / 1.24 / 1.24 | 0.77 / 0.57 / 0.57 | 44-100 / 24-100 |
| pause 6 s full power | 288 | 8.6 | 7.8 | 7.8 | 152/78/78 | 1.64 / 0.39 / 0.39 | 0.38 / 1.08 / 1.08 | 0.76 / 0.47 / 0.47 | 44-100 / 24-100 |

### pump minimum 0 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 6.8 | 6.5 | 6.5 | 184/82/82 | 1.54 / 0.52 / 0.52 | 0.50 / 0.72 / 0.72 | 1.02 / 0.43 / 0.45 | 25-100 / 11-100 |
| 1.0 | 288 | 7.5 | 4.8 | 4.8 | 148/62/62 | 1.50 / 0.29 / 0.29 | 0.52 / 0.91 / 0.91 | 0.79 / 0.43 / 0.44 | 26-100 / 14-100 |
| 1.5 | 288 | 7.9 | 7.6 | 7.6 | 95/122/126 | 1.45 / 0.28 / 0.28 | 0.62 / 1.28 / 1.27 | 0.58 / 0.53 / 0.54 | 31-100 / 14-100 |
| 2.2 | 288 | 8.1 | 8.9 | 9.0 | 112/157/155 | 1.41 / 0.35 / 0.35 | 0.80 / 1.62 / 1.61 | 0.50 / 0.71 / 0.71 | 40-100 / 14-100 |

### pump minimum 0 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.6 | 6.7 | 6.8 | 141/95/95 | 1.46 / 0.27 / 0.27 | 0.62 / 1.11 / 1.11 | 0.62 / 0.39 / 0.40 | 26-100 / 15-100 |
| 1.5 | 384 | 7.8 | 6.9 | 6.9 | 179/131/132 | 1.47 / 0.35 / 0.35 | 0.62 / 1.12 / 1.12 | 0.68 / 0.48 / 0.49 | 25-100 / 15-100 |
| 2.5 | 384 | 7.7 | 6.1 | 6.1 | 219/197/198 | 1.50 / 0.45 / 0.45 | 0.60 / 1.16 / 1.15 | 0.87 / 0.71 / 0.72 | 25-100 / 11-100 |

### pump minimum 0 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.5 | 7.6 | 7.6 | 222/302/304 | 0.52 / 0.20 / 0.20 | 1.04 / 1.59 / 1.59 | 0.64 / 0.70 / 0.71 | 44-100 / 28-100 |
| free | 576 | 9.3 | 6.1 | 6.1 | 317/121/121 | 2.43 / 0.52 / 0.52 | 0.18 / 0.67 / 0.67 | 0.81 / 0.35 / 0.35 | 25-100 / 11-100 |

### pump minimum 0 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 | 7.1 | 7.1 | 171/82/84 | 2.43 / 0.47 / 0.47 | 0.12 / 0.70 / 0.69 | 1.00 / 0.39 / 0.41 | 25-100 / 11-95 |
| 2.0 | 288 | 6.4 | 6.3 | 6.3 | 138/66/66 | 2.02 / 0.42 / 0.42 | 0.26 / 0.89 / 0.88 | 0.73 / 0.40 / 0.40 | 28-100 / 18-97 |
| 3.0 | 288 | 8.0 | 7.6 | 7.6 | 64/106/106 | 1.08 / 0.29 / 0.29 | 0.66 / 1.25 / 1.25 | 0.28 / 0.41 / 0.41 | 39-100 / 36-100 |
| 4.5 | 288 | 7.6 | 5.1 | 5.1 | 166/169/169 | 0.38 / 0.25 / 0.25 | 1.41 / 1.69 / 1.69 | 0.88 / 0.91 / 0.91 | 73-100 / 69-100 |

### pump minimum 0 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 8.4 | 8.4 | 36/84/84 | 0.48 / 0.19 / 0.19 | 1.75 / 2.10 / 2.10 | 0.81 / 0.91 / 0.91 | 61-97 / 28-100 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 56/56/58 | 0.48 / 0.48 / 0.48 | 0.83 / 0.83 / 0.80 | 0.55 / 0.55 / 0.59 | 46-97 / 48-97 |
| espresso / pause 1 s full power | 144 | 7.6 | 9.1 | 9.1 | 71/103/103 | 0.50 / 0.04 / 0.04 | 0.98 / 1.89 / 1.89 | 0.60 / 0.78 / 0.78 | 47-100 / 28-100 |
| espresso / pause 6 s full power | 144 | 7.3 | 9.6 | 9.6 | 59/59/59 | 0.62 / 0.07 / 0.07 | 0.60 / 1.55 / 1.55 | 0.59 / 0.58 / 0.58 | 44-100 / 28-100 |
| free / 1 s full power | 144 | 9.1 | 5.7 | 5.7 | 72/34/34 | 2.65 / 0.33 / 0.33 | 0.18 / 0.75 / 0.75 | 0.77 / 0.34 / 0.34 | 40-100 / 11-100 |
| free / 6 s full power | 144 | 7.8 | 5.7 | 5.7 | 56/38/38 | 1.78 / 0.35 / 0.35 | 0.27 / 0.76 / 0.76 | 0.52 / 0.34 / 0.34 | 25-100 / 11-100 |
| free / pause 1 s full power | 144 | 10.9 | 6.4 | 6.4 | 93/24/24 | 2.65 / 0.70 / 0.70 | 0.14 / 0.57 / 0.57 | 0.97 / 0.35 / 0.35 | 40-100 / 15-100 |
| free / pause 6 s full power | 144 | 10.7 | 6.3 | 6.3 | 96/25/25 | 2.65 / 0.71 / 0.71 | 0.14 / 0.61 / 0.61 | 0.97 / 0.37 / 0.37 | 40-100 / 15-100 |

### pump minimum 0 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.7 | 6.7 | 6.7 | 108/118/118 | 1.56 / 0.26 / 0.26 | 0.97 / 1.43 / 1.43 | 0.79 / 0.62 / 0.62 | 40-100 / 11-100 |
| 6 s full power | 288 | 6.1 | 5.1 | 5.1 | 112/94/96 | 1.13 / 0.42 / 0.42 | 0.55 / 0.79 / 0.78 | 0.54 / 0.44 / 0.47 | 25-100 / 11-100 |
| pause 1 s full power | 288 | 8.9 | 7.1 | 7.1 | 164/127/127 | 1.57 / 0.37 / 0.37 | 0.56 / 1.23 / 1.23 | 0.79 / 0.57 / 0.57 | 40-100 / 15-100 |
| pause 6 s full power | 288 | 8.5 | 7.7 | 7.7 | 155/84/84 | 1.64 / 0.39 / 0.39 | 0.37 / 1.08 / 1.08 | 0.78 / 0.47 / 0.47 | 40-100 / 15-100 |

### pump minimum 10 %: espresso puck, targets the puck can deliver (1.5 and 2 g/s), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 72 | 4.7 | 7.9 | 7.9 | 0/24/24 | 0.96 / 0.38 / 0.38 | 0.75 / 1.22 / 1.22 | 0.74 / 0.69 / 0.69 | 64-97 / 35-94 |
| 6 s full power | 72 | 3.4 | 3.4 | 3.4 | 20/20/20 | 0.96 / 0.96 / 0.96 | 0.15 / 0.15 / 0.15 | 0.33 / 0.33 / 0.33 | 50-97 / 50-97 |
| pause 1 s full power | 72 | 8.5 | 8.8 | 8.8 | 33/35/35 | 1.00 / 0.07 / 0.07 | 0.12 / 1.25 / 1.25 | 0.45 / 0.51 / 0.51 | 52-100 / 35-83 |
| pause 6 s full power | 72 | 10.2 | 8.6 | 8.6 | 24/10/10 | 1.25 / 0.14 / 0.14 | 0.14 / 1.05 / 1.05 | 0.39 / 0.23 / 0.23 | 49-100 / 35-96 |

### pump minimum 10 %: free flow (no puck), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 144 | 9.1 | 5.9 | 5.9 | 72/32/32 | 2.65 / 0.33 / 0.33 | 0.19 / 0.75 / 0.75 | 0.74 / 0.34 / 0.34 | 44-100 / 19-100 |
| 6 s full power | 144 | 7.9 | 5.8 | 5.8 | 55/36/36 | 1.76 / 0.35 / 0.35 | 0.28 / 0.76 / 0.76 | 0.50 / 0.34 / 0.34 | 30-100 / 20-100 |
| pause 1 s full power | 144 | 11.0 | 6.4 | 6.4 | 90/25/25 | 2.65 / 0.70 / 0.70 | 0.15 / 0.58 / 0.58 | 0.94 / 0.36 / 0.36 | 44-100 / 24-100 |
| pause 6 s full power | 144 | 10.9 | 6.5 | 6.5 | 92/22/22 | 2.65 / 0.71 / 0.71 | 0.15 / 0.61 / 0.61 | 0.93 / 0.38 / 0.38 | 44-100 / 24-100 |

### pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 5.4 | 4.6 | 4.6 | 145/66/66 | 1.18 / 0.28 / 0.28 | 0.58 / 0.92 / 0.92 | 0.86 / 0.45 / 0.45 | 15-100 / 15-100 |
| 1.0 | 288 | 6.3 | 4.8 | 4.8 | 122/62/62 | 1.18 / 0.29 / 0.29 | 0.58 / 0.92 / 0.92 | 0.71 / 0.43 / 0.43 | 22-100 / 22-100 |
| 1.5 | 288 | 6.8 | 5.3 | 5.3 | 97/37/37 | 1.18 / 0.32 / 0.32 | 0.60 / 0.92 / 0.92 | 0.57 / 0.43 / 0.43 | 34-100 / 34-100 |
| 2.2 | 288 | 7.4 | 5.0 | 5.0 | 71/41/41 | 1.18 / 0.36 / 0.36 | 0.62 / 0.92 / 0.92 | 0.48 / 0.43 / 0.43 | 46-100 / 46-100 |

### Start power source and samples (new, learning on, fresh model)

| pump | before | puck | source | runs | with sample | learned | top reasons |
|---|---|---|---|---|---|---|---|
| F0 | 1 s | espresso | full_flow | 96 | 0 | 0 | no_trend 96 |
| F0 | 1 s | espresso | measured_flow | 48 | 2 | 2 | no_step 27, phase_ended 19 |
| F0 | 1 s | free | full_flow | 96 | 0 | 0 | no_trend 96 |
| F0 | 1 s | free | measured_flow | 48 | 0 | 0 | no_trend 36, no_step 10, timer_after_first_drop 2 |
| F0 | 6 s | espresso | measured_flow | 144 | 59 | 59 | no_step 82, outlier 3 |
| F0 | 6 s | free | measured_flow | 144 | 0 | 0 | timer_after_first_drop 144 |
| F0 | pause 1 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 1 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | 1 s | espresso | full_flow | 96 | 0 | 0 | no_trend 96 |
| F10 | 1 s | espresso | measured_flow | 48 | 0 | 0 | no_step 48 |
| F10 | 1 s | free | full_flow | 96 | 0 | 0 | no_trend 96 |
| F10 | 1 s | free | measured_flow | 48 | 0 | 0 | no_trend 36, no_step 12 |
| F10 | 6 s | espresso | measured_flow | 144 | 0 | 0 | no_step 144 |
| F10 | 6 s | free | measured_flow | 144 | 0 | 0 | timer_after_first_drop 144 |
| F10 | pause 1 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 1 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 6 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | pause 6 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |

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
