# Saturating look-ahead after a marked step (1.4.0b5): simulation, base against new

Decision 0053, entry 2026-12-16. After a marked step up of the pressure target, the loop predicts the
pressure `PRESSURE_LEAD` (1.6 s) ahead as an approach to the maximum machine pressure
(`pmax - (pmax - p) x exp(-lead x rise / (pmax - p))`) and not on a straight line. The prediction is
used for the hand-over test, the error and the kick. It lasts until the filtered pressure first comes within
0.1 bar of the target (or the target changes, or the phase ends). Everywhere else the line is used as before.
Reproduce, from the root of a tree (about 20 s each):

```
python3 tests/sim/sprung_annaeherung_sim.py run out.json        # base tree: git archive c550d80
python3 tests/sim/sprung_annaeherung_sim.py table base.json new.json
```

## Set-up

The repo's plant (`pressure_sim.Machine`, 16 Hz sensor with noise and ripple, scale into the run's own filter,
command dead time 0.1 / 0.2 / 0.3 s), 27 runs per case (3 pucks or plant limits x 3 dead times x 3 noise seeds).
Cases (b), (c), (d), (e), (f), (g) are the cases of `druckphase_anlauf_sim.py` (the linear plant of 1.4.0b4).
Cases (a), (a2), (h), (i1), (i2) use `PlantNL`: the same pump (8 mL/s at 0 bar, 15 bar at no flow, lag 0.185 s,
compliance 0.57 mL/bar) and a puck that lets through `Q = A x P^2.9` (low flow at low pressure: 3 bar holds at
about 12 % power, as in the brew), with `A` set so that the pressure at 100 % power settles at the plant limit
(7.6 / 8.0 / 8.4 bar in (a) and (a2)). In (h), (i1), (i2) an overpressure valve (opens above its setting, 6 mL/s per
bar over it) gives the dead-head pressure of the machine: 9.2 (h), 10.0 (i1), 9.0 bar (i2), with a puck limit
about 0.8 bar above it.

| case | profile | maximum pressure (option) | plant |
|---|---|---|---|
| (a) | 3 bar for 12 s, bloom 2 s at 0 %, 9 bar for 8 s, then 9 to 6 bar | 9 | limit 8, pressure at the step 2.4 bar |
| (a2) | 3.7 bar for 12 s, 9 bar for 8 s, then 9 to 6 bar | 9 | limit 8, pressure at the step 3.5 bar |
| (d) | 2 bar for 10 s, 6 bar (wet puck) | 9 | linear plant, fine / medium / coarse |
| (h) | 3 bar for 12 s, then 9 bar | 9 | valve 9.2 |
| (i1) | 3 bar for 12 s, then 9 bar | 8 (set too low) | valve 10.0 |
| (i2) | 3 bar for 12 s, then 9 bar | 12 (set too high) | valve 9.0 |
| (b) (c) (e) (f) (g) | as in 1.4.0b4 | 9 | linear plant |

Columns: time to 100 % power and time to 90 % of the goal are from the start of the phase looked at. The goal is
`min(target, plant limit)`: the pressure the plant can reach (the valve setting in (h), (i1), (i2)). Overshoot is the
pressure above the goal (mean and worst of the runs), the steady error the mean of the last 3 s against the goal.
The minimum power is the lowest command from the first 100 % to the 90 % point (physical %, pump minimum 10 %).
"identical runs" counts the runs whose true pressure and commands equal the base's to 6 digits.

## Result

| case | state | runs | time to 100 % (s) | time to 90 % of goal (s) | overshoot mean / max (bar) | steady error (bar) | min power 100 % to 90 % (%) mean / min | identical runs |
|---|---|---|---|---|---|---|---|---|
| a | base | 27 | 0.04 | 2.06 | -0.01 / -0.00 | -0.05 | 43 / 34 | |
| a | new | 27 | 0.04 | 1.43 | -0.00 / -0.00 | -0.02 | 73 / 67 | 0 of 27 |
| a2 | base | 27 | 0.09 | 1.95 | -0.01 / -0.00 | -0.06 | 46 / 37 | |
| a2 | new | 27 | 0.09 | 1.56 | -0.01 / -0.00 | -0.03 | 70 / 63 | 0 of 27 |
| d | base | 27 | 0.12 (22/27) | 1.11 | 1.59 / 3.21 | -0.17 | - | |
| d | new | 27 | 0.12 (22/27) | 1.10 | 1.47 / 3.66 | -0.17 | - | 1 of 27 |
| h | base | 27 | 0.09 | 1.47 | 0.02 / 0.26 | -0.21 | 42 / 34 | |
| h | new | 27 | 0.09 | 1.19 | 0.09 / 0.26 | -0.21 | 70 / 62 | 0 of 27 |
| i1 | base | 27 | 0.09 | 1.04 | 0.41 / 0.78 | -0.21 | 42 / 30 | |
| i1 | new | 27 | 0.09 | 1.02 | 0.66 / 1.05 | -0.21 | 71 / 65 | 0 of 27 |
| i2 | base | 27 | 0.09 | 1.70 | -0.06 / 0.07 | -0.21 | 42 / 34 | |
| i2 | new | 27 | 0.09 | 1.46 | -0.11 / -0.06 | -0.21 | 53 / 47 | 0 of 27 |
| b | base | 27 | 0.04 | 12.19 | 0.30 / 0.83 | -0.18 | - | |
| b | new | 27 | 0.04 | 12.19 | 0.30 / 0.83 | -0.18 | - | 27 of 27 |
| c | base | 27 | 0.04 | 10.34 | 2.00 / 2.96 | -0.08 | - | |
| c | new | 27 | 0.04 | 10.34 | 2.00 / 2.96 | -0.08 | - | 27 of 27 |
| e | base | 27 | 0.18 (18/27) | 0.66 | 0.04 / 0.14 | -0.17 | - | |
| e | new | 27 | 0.18 (18/27) | 0.66 | 0.04 / 0.14 | -0.17 | - | 27 of 27 |
| f | base | 27 | 0.04 | 11.51 | 0.22 / 0.60 | -0.07 | - | |
| f | new | 27 | 0.04 | 11.51 | 0.22 / 0.60 | -0.07 | - | 27 of 27 |
| g5 | base | 27 | 0.57 | 12.54 | 0.32 / 0.84 | -0.28 | - | |
| g5 | new | 27 | 0.57 | 12.54 | 0.32 / 0.84 | -0.28 | - | 27 of 27 |
| g2 | base | 27 | 0.72 | 12.40 | 0.30 / 0.69 | 0.02 | - | |
| g2 | new | 27 | 0.72 | 12.40 | 0.30 / 0.69 | 0.02 | - | 27 of 27 |
| g1 | base | 27 | 0.99 | 12.48 | 0.53 / 1.17 | -0.02 | - | |
| g1 | new | 27 | 0.99 | 12.48 | 0.53 / 1.17 | -0.02 | - | 27 of 27 |


## Reading

* **(b) (c) (e) (f) (g)** are identical to the base in all 27 runs each (and in all three sensor rates of (g)):
  the saturating form never acts without a mark; a plain cap, a linear transition and a start from rest have none.
* **(a) (a2) (h)**: the minimum power between the first 100 % and the 90 % point rises from 43 / 46 / 42 % to
  73 / 70 / 70 %, and the 90 % point comes earlier (2.06 to 1.43 s in (a)). The remaining cut is the kick of the
  prediction itself (`-kp x change of the predicted pressure`): the kick uses the saturating form too. On the recorded
  pressure of the brew (`tests/test_sprung_annaeherung.py`) the cut is to 85 % instead of 46 %.
* **(d)** (step 2 to 6 bar): the mean overshoot is 1.47 against 1.59 bar (not worse); the worst run is 3.66 against 3.21 bar.
* **(i1)** (maximum set too low: 8 bar for a plant whose valve opens at 10 bar): the mean overshoot above 9 bar grows from
  0.41 to 0.66 bar (worst 0.78 to 1.05). The prediction brakes later than the line. A maximum below the target is read as
  the target (see `decisions.md`); the plant here goes above the target, so the option cannot be right for it.
  **(i2)** (set too high): the prediction is close to the line and the overshoot stays at 0, as before.

Case (a) against the brew of 2026-12-16 07:22 (seconds from the start of the peak phase):
| | to 6.3 bar | to 7.0 bar | peak (bar) | pressure at the step (bar) | min power (%) |
|---|---|---|---|---|---|
| recorded, 1.4.0b4 | 1.3 | 1.65 | 8.03 | 2.8 | 57 |
| sim base (mean of 9) | 0.91 | 1.73 | 7.99 | 2.40 | 44 |
| sim new (mean of 9) | 0.89 | 1.17 | 8.00 | 2.40 | 73 |

## How close is the model to the brew (case a)

The peak pressure (7.99 against 8.03 bar), the time to 7.0 bar (1.73 against 1.65 s) and the plateau (100 % power holds
about 8 bar) agree within 5 %. The model reaches 6.3 bar faster (0.91 against 1.3 s), the pressure at the step is lower
(2.4 against 2.8 bar) and the base cuts deeper (43 % mean of 9 runs against 57 % recorded). The puck of the model is a power
law fitted to the plateau and to the preinfusion power, not to the flow of the scale (the recorded flow of 0.4 to 0.6 g/s
at 3 bar is not reproduced). The base run is therefore a little harsher than the brew; the order of the change (less
cut, earlier 90 % point) does not depend on it. The recorded pressure fed to the loop open loop gives a base cut to
46 to 58 % (recorded 57 %) and 85 % for the new loop.
