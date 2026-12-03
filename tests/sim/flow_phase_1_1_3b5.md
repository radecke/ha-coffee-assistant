# Flow phase start power and learning: simulation 94a5db7 against 1.1.3b5

Decision 0067. "old" is the code of 94a5db7 (1.1.3b4, run from a copy of that commit with the same
simulation files); "new" is this change (start from the measured flow; after a pause from *Flow at 100 %* with a floor of half the power before; else the power before - variants V1+V2 of the variant study). Reproduce:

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

Reading (pump minimum 10 %, the real machine's class; table "by puck and before" below):

* Free flow (no puck): overshoot falls from 2.4-2.65 to 0.3-0.9 g/s against 94a5db7; without a pause and
  without a flow yet (1 s full power) the start stays at the power before (as old), so there the gain is
  smaller than with the unlimited start; after a pause the flow at 100 % is used.
* Espresso puck: the unlimited start from *Flow at 100 %* (undershoot up to 1.25 g/s) is replaced by
  the power before without a pause (same as old) and by at least half of it after a pause.
* Learning on vs off: identical in nearly every run (a sample needs a flow history, a tared cup, a first
  drop after the start and a large first step; with a 10 % pump minimum corrections never reach 15 points).
* Target time is untouched: last section (1152 of 1152 shots identical).

## Flow phase tables

### pump minimum 10 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 7.0 | 6.8 | 6.8 | 181/90/90 | 1.54 / 0.85 / 0.85 | 0.50 / 0.63 / 0.63 | 1.00 / 0.60 / 0.60 | 30-100 / 20-100 |
| 1.0 | 288 | 7.6 | 5.4 | 5.4 | 146/80/80 | 1.50 / 0.65 / 0.65 | 0.52 / 0.78 / 0.78 | 0.77 / 0.51 / 0.51 | 33-100 / 22-100 |
| 1.5 | 288 | 7.9 | 7.3 | 7.3 | 91/85/85 | 1.45 / 0.59 / 0.59 | 0.63 / 1.04 / 1.04 | 0.56 / 0.49 / 0.49 | 38-100 / 22-100 |
| 2.2 | 288 | 8.1 | 8.3 | 8.3 | 112/129/129 | 1.41 / 0.63 / 0.63 | 0.82 / 1.36 / 1.36 | 0.50 / 0.59 / 0.59 | 46-100 / 22-100 |

### pump minimum 10 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.7 | 6.9 | 6.9 | 137/82/82 | 1.46 / 0.59 / 0.59 | 0.62 / 0.96 / 0.96 | 0.60 / 0.40 / 0.40 | 33-100 / 24-100 |
| 1.5 | 384 | 7.8 | 7.2 | 7.2 | 174/111/111 | 1.47 / 0.66 / 0.66 | 0.62 / 0.95 / 0.95 | 0.66 / 0.49 / 0.49 | 32-100 / 23-100 |
| 2.5 | 384 | 7.7 | 6.3 | 6.3 | 219/191/191 | 1.49 / 0.79 / 0.79 | 0.61 / 0.95 / 0.95 | 0.86 / 0.75 / 0.75 | 30-100 / 20-100 |

### pump minimum 10 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.5 | 6.9 | 6.9 | 221/216/216 | 0.52 / 0.33 / 0.33 | 1.04 / 1.42 / 1.42 | 0.63 / 0.65 / 0.65 | 49-100 / 41-100 |
| free | 576 | 9.4 | 6.8 | 6.8 | 309/168/168 | 2.43 / 1.03 / 1.03 | 0.19 / 0.49 / 0.49 | 0.78 / 0.45 / 0.45 | 30-100 / 20-100 |

### pump minimum 10 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 | 7.0 | 7.0 | 168/92/92 | 2.43 / 1.09 / 1.09 | 0.13 / 0.38 / 0.38 | 0.97 / 0.51 / 0.51 | 30-100 / 20-96 |
| 2.0 | 288 | 6.5 | 6.0 | 6.0 | 135/50/50 | 2.01 / 0.86 / 0.86 | 0.27 / 0.63 / 0.63 | 0.70 / 0.43 / 0.43 | 34-100 / 26-100 |
| 3.0 | 288 | 8.1 | 8.4 | 8.4 | 60/75/75 | 1.07 / 0.47 / 0.47 | 0.67 / 1.17 / 1.17 | 0.27 / 0.35 / 0.35 | 45-100 / 42-100 |
| 4.5 | 288 | 7.6 | 5.4 | 5.4 | 167/167/167 | 0.38 / 0.31 / 0.31 | 1.41 / 1.64 / 1.64 | 0.89 / 0.91 / 0.91 | 75-100 / 74-100 |

### pump minimum 10 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 6.8 | 6.8 | 36/36/36 | 0.48 / 0.48 / 0.48 | 1.75 / 1.75 / 1.75 | 0.81 / 0.81 / 0.81 | 64-97 / 64-97 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 56/56/56 | 0.48 / 0.48 / 0.48 | 0.83 / 0.83 / 0.83 | 0.54 / 0.54 / 0.54 | 50-97 / 50-97 |
| espresso / pause 1 s full power | 144 | 7.7 | 8.1 | 8.1 | 69/72/72 | 0.50 / 0.16 / 0.16 | 0.98 / 1.74 / 1.74 | 0.60 / 0.67 / 0.67 | 52-100 / 47-100 |
| espresso / pause 6 s full power | 144 | 7.2 | 8.4 | 8.4 | 60/52/52 | 0.62 / 0.20 / 0.20 | 0.60 / 1.35 / 1.35 | 0.58 / 0.57 / 0.57 | 49-100 / 41-100 |
| free / 1 s full power | 144 | 9.1 | 7.6 | 7.6 | 72/59/59 | 2.65 / 1.90 / 1.90 | 0.19 / 0.36 / 0.36 | 0.74 / 0.60 / 0.60 | 44-100 / 20-100 |
| free / 6 s full power | 144 | 7.9 | 5.8 | 5.8 | 55/36/36 | 1.76 / 0.35 / 0.35 | 0.28 / 0.76 / 0.76 | 0.50 / 0.34 / 0.34 | 30-100 / 20-100 |
| free / pause 1 s full power | 144 | 11.0 | 7.0 | 7.0 | 90/37/37 | 2.65 / 0.95 / 0.95 | 0.15 / 0.40 / 0.40 | 0.94 / 0.43 / 0.43 | 44-100 / 24-100 |
| free / pause 6 s full power | 144 | 10.9 | 7.0 | 7.0 | 92/36/36 | 2.65 / 0.93 / 0.93 | 0.15 / 0.43 / 0.43 | 0.93 / 0.43 / 0.43 | 44-100 / 24-100 |

### pump minimum 10 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.7 | 7.1 | 7.1 | 108/95/95 | 1.56 / 1.19 / 1.19 | 0.97 / 1.06 / 1.06 | 0.77 / 0.70 / 0.70 | 44-100 / 20-100 |
| 6 s full power | 288 | 6.2 | 5.2 | 5.2 | 111/92/92 | 1.12 / 0.41 / 0.41 | 0.55 / 0.80 / 0.80 | 0.52 / 0.44 / 0.44 | 30-100 / 20-100 |
| pause 1 s full power | 288 | 9.1 | 7.5 | 7.5 | 159/109/109 | 1.57 / 0.55 / 0.55 | 0.56 / 1.07 / 1.07 | 0.77 / 0.55 / 0.55 | 44-100 / 24-100 |
| pause 6 s full power | 288 | 8.6 | 7.7 | 7.7 | 152/88/88 | 1.64 / 0.57 / 0.57 | 0.38 / 0.89 / 0.89 | 0.76 / 0.50 / 0.50 | 44-100 / 24-100 |

### pump minimum 0 %: by true gamma

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 6.8 | 6.6 | 6.6 | 184/99/99 | 1.54 / 0.85 / 0.85 | 0.50 / 0.63 / 0.63 | 1.02 / 0.61 / 0.62 | 25-100 / 11-100 |
| 1.0 | 288 | 7.5 | 5.4 | 5.4 | 148/80/80 | 1.50 / 0.65 / 0.65 | 0.52 / 0.77 / 0.77 | 0.79 / 0.52 / 0.53 | 26-100 / 14-100 |
| 1.5 | 288 | 7.9 | 7.2 | 7.2 | 95/89/93 | 1.45 / 0.59 / 0.59 | 0.62 / 1.04 / 1.03 | 0.58 / 0.50 / 0.50 | 31-100 / 14-100 |
| 2.2 | 288 | 8.1 | 8.2 | 8.2 | 112/133/131 | 1.41 / 0.63 / 0.63 | 0.80 / 1.36 / 1.35 | 0.50 / 0.59 / 0.59 | 40-100 / 14-100 |

### pump minimum 0 %: by dead time (s)

| dead | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 384 | 7.6 | 6.9 | 6.9 | 141/84/84 | 1.46 / 0.59 / 0.59 | 0.62 / 0.95 / 0.95 | 0.62 / 0.41 / 0.41 | 26-100 / 16-100 |
| 1.5 | 384 | 7.8 | 7.1 | 7.1 | 179/119/120 | 1.47 / 0.66 / 0.66 | 0.62 / 0.95 / 0.95 | 0.68 / 0.49 / 0.50 | 25-100 / 15-100 |
| 2.5 | 384 | 7.7 | 6.1 | 6.0 | 219/198/199 | 1.50 / 0.79 / 0.79 | 0.60 / 0.95 / 0.94 | 0.87 / 0.76 / 0.76 | 25-100 / 11-100 |

### pump minimum 0 %: by puck

| puck | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso | 576 | 6.5 | 6.8 | 6.8 | 222/226/228 | 0.52 / 0.33 / 0.33 | 1.04 / 1.42 / 1.41 | 0.64 / 0.65 / 0.66 | 44-100 / 34-100 |
| free | 576 | 9.3 | 6.8 | 6.8 | 317/175/175 | 2.43 / 1.03 / 1.03 | 0.18 / 0.49 / 0.49 | 0.81 / 0.45 / 0.45 | 25-100 / 11-100 |

### pump minimum 0 %: by target flow (g/s)

| target | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 288 | 8.8 | 6.9 | 6.9 | 171/97/99 | 2.43 / 1.10 / 1.10 | 0.12 / 0.37 / 0.37 | 1.00 / 0.52 / 0.54 | 25-100 / 11-95 |
| 2.0 | 288 | 6.4 | 6.0 | 6.0 | 138/51/51 | 2.02 / 0.86 / 0.86 | 0.26 / 0.62 / 0.61 | 0.73 / 0.43 / 0.44 | 28-100 / 18-100 |
| 3.0 | 288 | 8.0 | 8.3 | 8.3 | 64/86/86 | 1.08 / 0.46 / 0.46 | 0.66 / 1.16 / 1.16 | 0.28 / 0.35 / 0.35 | 39-100 / 36-100 |
| 4.5 | 288 | 7.6 | 5.4 | 5.4 | 166/167/167 | 0.38 / 0.30 / 0.30 | 1.41 / 1.65 / 1.65 | 0.88 / 0.91 / 0.91 | 73-100 / 71-100 |

### pump minimum 0 %: by puck and what comes before the flow phase

| puck / before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| espresso / 1 s full power | 144 | 6.8 | 6.8 | 6.8 | 36/36/36 | 0.48 / 0.48 / 0.48 | 1.75 / 1.75 / 1.75 | 0.81 / 0.81 / 0.81 | 61-97 / 61-97 |
| espresso / 6 s full power | 144 | 4.4 | 4.4 | 4.4 | 56/56/58 | 0.48 / 0.48 / 0.48 | 0.83 / 0.83 / 0.80 | 0.55 / 0.55 / 0.59 | 46-97 / 48-97 |
| espresso / pause 1 s full power | 144 | 7.6 | 7.9 | 7.9 | 71/78/78 | 0.50 / 0.16 / 0.16 | 0.98 / 1.74 / 1.74 | 0.60 / 0.68 / 0.68 | 47-100 / 39-100 |
| espresso / pause 6 s full power | 144 | 7.3 | 8.3 | 8.3 | 59/56/56 | 0.62 / 0.20 / 0.20 | 0.60 / 1.35 / 1.35 | 0.59 / 0.57 / 0.57 | 44-100 / 34-100 |
| free / 1 s full power | 144 | 9.1 | 7.4 | 7.4 | 72/61/61 | 2.65 / 1.89 / 1.89 | 0.18 / 0.35 / 0.35 | 0.77 / 0.63 / 0.63 | 40-100 / 11-100 |
| free / 6 s full power | 144 | 7.8 | 5.7 | 5.7 | 56/38/38 | 1.78 / 0.35 / 0.35 | 0.27 / 0.76 / 0.76 | 0.52 / 0.34 / 0.34 | 25-100 / 11-100 |
| free / pause 1 s full power | 144 | 10.9 | 7.1 | 7.1 | 93/36/36 | 2.65 / 0.95 / 0.95 | 0.14 / 0.40 / 0.40 | 0.97 / 0.42 / 0.42 | 40-100 / 16-100 |
| free / pause 6 s full power | 144 | 10.7 | 6.9 | 6.9 | 96/40/40 | 2.65 / 0.93 / 0.93 | 0.14 / 0.43 / 0.43 | 0.97 / 0.42 / 0.42 | 40-100 / 16-100 |

### pump minimum 0 %: by what comes before the flow phase

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 288 | 7.7 | 7.0 | 7.0 | 108/97/97 | 1.56 / 1.19 / 1.19 | 0.97 / 1.05 / 1.05 | 0.79 / 0.72 / 0.72 | 40-100 / 11-100 |
| 6 s full power | 288 | 6.1 | 5.1 | 5.1 | 112/94/96 | 1.13 / 0.42 / 0.42 | 0.55 / 0.79 / 0.78 | 0.54 / 0.44 / 0.47 | 25-100 / 11-100 |
| pause 1 s full power | 288 | 8.9 | 7.4 | 7.4 | 164/114/114 | 1.57 / 0.56 / 0.56 | 0.56 / 1.07 / 1.07 | 0.79 / 0.55 / 0.55 | 40-100 / 16-100 |
| pause 6 s full power | 288 | 8.5 | 7.5 | 7.5 | 155/96/96 | 1.64 / 0.57 / 0.57 | 0.37 / 0.89 / 0.89 | 0.78 / 0.50 / 0.50 | 40-100 / 16-100 |

### pump minimum 10 %: espresso puck, targets the puck can deliver (1.5 and 2 g/s), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 72 | 4.7 | 4.7 | 4.7 | 0/0/0 | 0.96 / 0.96 / 0.96 | 0.75 / 0.75 / 0.75 | 0.74 / 0.74 / 0.74 | 64-97 / 64-97 |
| 6 s full power | 72 | 3.4 | 3.4 | 3.4 | 20/20/20 | 0.96 / 0.96 / 0.96 | 0.15 / 0.15 / 0.15 | 0.33 / 0.33 / 0.33 | 50-97 / 50-97 |
| pause 1 s full power | 72 | 8.5 | 7.6 | 7.6 | 33/10/10 | 1.00 / 0.32 / 0.32 | 0.12 / 0.94 / 0.94 | 0.45 / 0.29 / 0.29 | 52-100 / 47-96 |
| pause 6 s full power | 72 | 10.2 | 7.0 | 7.0 | 24/6/6 | 1.25 / 0.40 / 0.40 | 0.14 / 0.64 / 0.64 | 0.39 / 0.22 / 0.22 | 49-100 / 41-100 |

### pump minimum 10 %: free flow (no puck), by what comes before

| before | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 1 s full power | 144 | 9.1 | 7.6 | 7.6 | 72/59/59 | 2.65 / 1.90 / 1.90 | 0.19 / 0.36 / 0.36 | 0.74 / 0.60 / 0.60 | 44-100 / 20-100 |
| 6 s full power | 144 | 7.9 | 5.8 | 5.8 | 55/36/36 | 1.76 / 0.35 / 0.35 | 0.28 / 0.76 / 0.76 | 0.50 / 0.34 / 0.34 | 30-100 / 20-100 |
| pause 1 s full power | 144 | 11.0 | 7.0 | 7.0 | 90/37/37 | 2.65 / 0.95 / 0.95 | 0.15 / 0.40 / 0.40 | 0.94 / 0.43 / 0.43 | 44-100 / 24-100 |
| pause 6 s full power | 144 | 10.9 | 7.0 | 7.0 | 92/36/36 | 2.65 / 0.93 / 0.93 | 0.15 / 0.43 / 0.43 | 0.93 / 0.43 / 0.43 | 44-100 / 24-100 |

### pump minimum 10 %: gamma already learned (model gamma = true, 6 samples)

| gamma | n | reach s old | reach s new (no learn) | reach s new (learn) | no-reach old/new/new-L | over g/s old / new / new-L | under g/s old / new / new-L | err last 5 s old / new / new-L | power span % old / new-L |
|---|---|---|---|---|---|---|---|---|---|
| 0.7 | 288 | 5.4 | 5.7 | 5.7 | 145/97/97 | 1.18 / 0.74 / 0.74 | 0.58 / 0.73 / 0.73 | 0.86 / 0.59 / 0.59 | 15-100 / 15-100 |
| 1.0 | 288 | 6.3 | 5.4 | 5.4 | 122/80/80 | 1.18 / 0.65 / 0.65 | 0.58 / 0.78 / 0.78 | 0.71 / 0.51 / 0.51 | 22-100 / 22-100 |
| 1.5 | 288 | 6.8 | 5.8 | 5.8 | 97/49/49 | 1.18 / 0.58 / 0.58 | 0.60 / 0.83 / 0.83 | 0.57 / 0.46 / 0.46 | 34-100 / 34-100 |
| 2.2 | 288 | 7.4 | 5.4 | 5.4 | 71/40/40 | 1.18 / 0.59 / 0.59 | 0.62 / 0.85 / 0.85 | 0.48 / 0.45 / 0.45 | 46-100 / 46-100 |

### Start power source and samples (new, learning on, fresh model)

| pump | before | puck | source | runs | with sample | learned | top reasons |
|---|---|---|---|---|---|---|---|
| F0 | 1 s | espresso | measured_flow | 48 | 2 | 2 | no_step 27, phase_ended 19 |
| F0 | 1 s | espresso | previous | 96 | 6 | 6 | no_step 55, phase_ended 35 |
| F0 | 1 s | free | measured_flow | 48 | 0 | 0 | no_trend 36, no_step 10, timer_after_first_drop 2 |
| F0 | 1 s | free | previous | 96 | 0 | 0 | timer_after_first_drop 73, no_step 23 |
| F0 | 6 s | espresso | measured_flow | 144 | 59 | 59 | no_step 82, outlier 3 |
| F0 | 6 s | free | measured_flow | 144 | 0 | 0 | timer_after_first_drop 144 |
| F0 | pause 1 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 1 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | espresso | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F0 | pause 6 s | free | full_flow | 144 | 0 | 0 | below_pump_minimum 144 |
| F10 | 1 s | espresso | measured_flow | 48 | 0 | 0 | no_step 48 |
| F10 | 1 s | espresso | previous | 96 | 0 | 0 | no_step 96 |
| F10 | 1 s | free | measured_flow | 48 | 0 | 0 | no_trend 36, no_step 12 |
| F10 | 1 s | free | previous | 96 | 0 | 0 | no_step 96 |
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
