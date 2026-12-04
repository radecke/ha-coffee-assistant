# Pressure control: simulation 1.2.0a1 (pressure sensor, stage 2)

Decision 0053 (stage 2). The loop for pressure phases, the cap and the flow
limit are **untuned starting values**, chosen in this simulation only, never on a
machine. Reproduce, from the repository root (about 2 s):

```
python3 tests/sim/pressure_sim.py run out.json
python3 tests/sim/pressure_sim.py table out.json
```

The same file is a test (`tests/test_pressure_profiles.py::test_simulation_acceptance_holds`).

## Set-up

`tests/sim/pressure_sim.py`: a closed-loop model of the machine. The profile run
(`ProfileRun`, the integration's own code) is updated with every sensor sample
(16 Hz), every scale frame and every 0.25 s tick, as `ProfileControl` does.
Its commands go to the pump after a **dead time of 0.1 / 0.2 / 0.3 s** (call, WLAN, HA), on the
pump entity's 1 % grid, with a pump minimum of 10 %:

* pump: drive = (power - minimum) / (100 - minimum), first-order lag 0.15 s;
  `Q_pump = 8 mL/s * drive * (1 - P / 15 bar)` (a vibration pump delivers less against more pressure);
* puck: `Q = P / R` with **R = 9 / 6 / 3.5 bar per mL/s (fine / medium / coarse)**: 9 bar lets
  through 1.0 / 1.5 / 2.6 mL/s; line and puck compliance 0.25 mL/bar;
* cup: the integral of `Q` (1 mL = 1 g) through the scale's pipeline as in `throttle_sim` (delay
  0.4 s, noise, rounding, 0.2-0.35 s frames) into the integration's filter and flow estimator;
* sensor: noise 0.05 bar and pump vibration 0.25 bar (aliased: random per sample);
* 3 seeds per row; the figures are the worst of them (overshoot, swing) or the mean (settle time).

**All machine numbers are assumptions of the model, not measurements** (no pressure sensor exists on the
target machine yet). The model has the gain of a real pump/puck: the pressure per percent of power differs
by 10 times between a fine puck at 3 bar (about 0.4 bar per %) and a coarse one at 9 bar (about 0.04 bar per %).

The loop (`pressure_model.py`): a PI controller in the *logarithm* of the pump power on the *relative* pressure
error (so one gain fits both ends), proportional part on the measurement only, integral part on the error
limited to +-25 %, a 0.15 s low pass on the reading, a 0.1 bar noise tolerance, anti-windup by back-calculation. A **fill guard** (review round 1, F4): as long as the pressure has never reached 25 % of the target (at least 0.5 bar, seen through a 0.6 s low pass), the power may not rise above twice its start value, and that ceiling grows only by 5 % per second; this keeps a dry puck from winding the integral part up while no pressure builds. A pressure
cap is the same loop with the cap as its target and a ceiling for the wanted power (it follows the wanted power while the
pressure is below the cap, anticipates a rising pressure by 0.5 s at its least-squares slope and bites faster above the cap).
The cap starts soft (F5): if no pressure has built when it begins, its ceiling starts at the power a pressure phase of that value would start with (20 % of the cap's share of the maximum machine pressure), not at the wanted power, because 100 % into a stiff line rises faster than the command's dead time lets any loop react; the lead uses a least-squares rise over the last samples (0.4 s, or 2.5 sensor intervals for a slow sensor; a value that comes again on a clock tick is not a new sample). The flow limit of a pressure phase is a ceiling from the scale flow, as slow as the flow controller (one step
per 3.5 s, at most 15 points), released as soon as the pressure loop wants less than the ceiling.

## Reading

Acceptance (task T2): no sustained oscillation up to 0.3 s dead time; overshoot at most 0.5 bar at 9 bar.

* **Pressure phase, step from rest on a wet puck (27 rows):** no row oscillates (largest swing in the last 5 s
  0.31 bar, the 1 % grid at 3 bar on a fine puck); overshoot at most **0.11 bar at 9 bar** and at most
  0.27 bar at 3 / 6 bar; steady-state error at most 0.06 bar; settling into +-0.3 bar in 2.6-8.5 s, slowest
  for a coarse puck at 9 bar (the pump has to reach 80 % and the loop rises by at most 25 % per second).
  This is slow on purpose: a faster loop overshoots on the fine puck (an earlier setting with 40 % overshot 0.55 bar).
* **Cap (flow phase 4 g/s, cap 9 bar, and a power phase at 100 %, cap 9 bar):** no oscillation; no overshoot above the cap
  (at most -0.01 bar; before the soft start 0.25 bar at 0.3 s dead time on a fine puck, and 1.3-1.75 bar without any lead). The cap
  holds 0.2 bar *below* its value (a limiter with a noise tolerance and a lead), swing 0.2-0.36 bar. The flow phase settles
  slowly because the flow controller itself needs 3.5 s per step; the "never" notes of the settling column are the 0.2 bar
  offset plus swing leaving the +-0.3 bar band, not an oscillation.
  Variants (review round 1, F5, see the section below): a stiff line (compliance 0.08 mL/bar), a pump of 11 mL/s and sensors
  of 10 / 4 / 1 Hz overshoot 2.6 / 1.6 / 0.3 / 1.7 / 3.3 bar before the change and at most 0.3 bar after it. What stays: at 4 and
  1 Hz and on the stiff line the pressure swings 0.55-0.96 bar around the cap in the last 5 s, and the simulation's oscillation
  flag (swing above 0.5 bar with at least 4 crossings) still marks 3 / 2 / 3 of 27 shots; a sensor that slow is a limit of the method.
* **Cap that does not limit in the end (flow 0.8 g/s):** the cap only bites the start (highest pressure 8.96 bar);
  the steady pressure is the one the flow needs (7.1 / 4.8 / 2.8 bar).
* **Flow limit 1.2 g/s in a 9 bar phase:** a fine puck never reaches it (1.0 g/s at 9 bar); on the medium and coarse
  puck the flow ends at 1.2 g/s (swing at most 0.26 g/s from 25 s on, no oscillation); the highest flow after the
  first drops is 1.9 g/s (the limit acts only after the first drops and one 3.5 s step at a time).
* **Built-ins on a dry puck (holds back after 5 / 15 / 30 mL):** this is the case the model handles worst. Before the fill guard
  the preinfusion at 3 bar overshot to **5.1 / 8.6 / 10.1 bar** (a dry puck gives no pressure for the first mL, the integral part
  raised the power, then the puck held back within 1 s). With the guard: **4.0 / 2.1 / 0.5 bar**. The price: the water comes
  more slowly, the 12 s preinfusion ends by its time limit from 15 mL on and has not reached 3 bar then (the 9 bar phase
  follows with a puck that is still filling: for 30 mL it needs 11.4 s on average, before 4.4 s, to reach 9 bar). The peak of the
  9 bar phase is at most 9.17 bar (before up to 10.43). Lever follows its ramp to 6 bar within 0.4 bar and ends at 6.0 bar.
  How much a real puck takes before it holds back is unknown: the factor 2 and the 5 % per second are the knobs to look at in the device test.

Not simulated (and so not claimed): a real vibration pump's dependence on supply voltage, thermal drift of the
puck, a sensor with a slow filter in ESPHome (it adds to the dead time), HA events that are late in bunches.

## Existing control unchanged

Without a pressure sensor the flow controller and the target time simulations give **byte-identical result
files** against 0942169 (release 1.1.3): `flow_phase_sim.py` 3456 runs, `target_time_sim.py` 1152 shots (`cmp` of the two
JSON files; `target_time_sim.py compare`: 1152 of 1152 shots identical).

## Review round 1 (F4, F5): before and after

`afc99d6` is the head before the change, "after" the head with fill guard, soft cap start and rise estimator. Machine variants:
`c0.08` compliance 0.08 mL/bar (stiff line, 0.25 normal), `q11` pump 11 mL/s at 0 bar (8 normal), sensor 10 / 4 / 1 Hz (16 normal;
between two values the loop gets the last one again, as in the integration). The nominal acceptance holds unchanged: the
pressure step, the cap and the flow limit give the same numbers as before (identical rows), except the cap and the preinfusion of the built-ins, which are better.
Not changed: the pressure phase itself at 1 Hz (swing 0.85 bar, one shot never settles, see `docs/pressure.md`).

### Dry puck, Classic 9 bar and the first phase of Lever (worst of 3 pucks x 3 dead times x 3 seeds = 27 shots)

| fill mL | version | peak during the 3 bar preinfusion bar | preinfusion ends s (mean) | peak after bar (target 9) | 9 bar reached s after the preinfusion (mean) |
|---|---|---|---|---|---|
| 5 | afc99d6 | 5.12 | 6.7 | 9.12 | 6.3 |
| 5 | after | 3.97 | 7.8 | 9.15 | 6.6 |
| 15 | afc99d6 | 8.57 | 9.2 | 9.46 | 4.4 |
| 15 | after | 2.13 | 12.1 | 9.17 | 5.2 |
| 30 | afc99d6 | 10.09 | 11.5 | 10.43 | 4.4 |
| 30 | after | 0.47 | 12.1 | 9.12 | 11.4 |

### Cap 9 bar on a power phase at 100 % (worst of 27 shots; oscillation = shots the simulation flags)

| variant | version | overshoot bar | swing last 5 s bar | oscillation flagged |
|---|---|---|---|---|
| nominal | afc99d6 | 0.25 | 0.32 | 0/27 |
| nominal | after | -0.01 | 0.36 | 0/27 |
| flow phase 4 g/s, nominal | afc99d6 | 0.25 | 0.32 | 0/27 |
| flow phase 4 g/s, nominal | after | -0.01 | 0.33 | 0/27 |
| compliance 0.08 mL/bar | afc99d6 | 2.60 | 0.70 | 5/27 |
| compliance 0.08 mL/bar | after | 0.05 | 0.59 | 3/27 |
| pump 11 mL/s | afc99d6 | 1.58 | 0.32 | 0/27 |
| pump 11 mL/s | after | -0.01 | 0.35 | 0/27 |
| sensor 10 Hz | afc99d6 | 0.33 | 0.37 | 0/27 |
| sensor 10 Hz | after | 0.01 | 0.34 | 0/27 |
| sensor 4 Hz | afc99d6 | 1.70 | 0.62 | 4/27 |
| sensor 4 Hz | after | 0.05 | 0.55 | 2/27 |
| sensor 1 Hz | afc99d6 | 3.26 | 1.11 | 5/27 |
| sensor 1 Hz | after | 0.30 | 0.96 | 3/27 |

### Pressure step to the target, sensor rates (worst of 81 shots: 3 targets x 3 pucks x 3 dead times x 3 seeds)

| variant | version | overshoot bar | swing last 5 s bar | oscillation flagged | never settled |
|---|---|---|---|---|---|
| sensor 16 Hz (nominal) | afc99d6 | 0.27 | 0.31 | 0/81 | 0 |
| sensor 16 Hz (nominal) | after | 0.27 | 0.31 | 0/81 | 0 |
| compliance 0.08 mL/bar | afc99d6 | 0.29 | 0.44 | 0/81 | 0 |
| compliance 0.08 mL/bar | after | 0.29 | 0.44 | 0/81 | 0 |
| pump 11 mL/s | afc99d6 | 0.35 | 0.37 | 0/81 | 0 |
| pump 11 mL/s | after | 0.35 | 0.37 | 0/81 | 0 |
| sensor 10 Hz | afc99d6 | 0.36 | 0.24 | 0/81 | 0 |
| sensor 10 Hz | after | 0.36 | 0.24 | 0/81 | 0 |
| sensor 4 Hz | afc99d6 | 0.32 | 0.49 | 0/81 | 0 |
| sensor 4 Hz | after | 0.32 | 0.49 | 0/81 | 0 |
| sensor 1 Hz | afc99d6 | 0.83 | 0.85 | 0/81 | 1 |
| sensor 1 Hz | after | 0.83 | 0.85 | 0/81 | 1 |

### Other scenarios (nominal machine, worst of their shots)

| scenario | version | value |
|---|---|---|
| Cap that does not limit: highest pressure | afc99d6 | 9.25 |
| Cap that does not limit: highest pressure | after | 8.96 |
| Flow limit: highest flow after the first drops | afc99d6 | 1.89 |
| Flow limit: highest flow after the first drops | after | 1.89 |
| Flow limit: flow swing 25-40 s | afc99d6 | 0.26 |
| Flow limit: flow swing 25-40 s | after | 0.26 |
| Lever: largest gap to the ramp | afc99d6 | 0.40 |
| Lever: largest gap to the ramp | after | 0.39 |

## Tables

### Pressure phase: step to the target (14 s, wet puck, from rest)

| target bar | puck | dead s | settle s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|---|
| 3 | fine | 0.1 | 2.6 | 0.21 | 0.01 | 0.29 | no |
| 3 | fine | 0.2 | 2.7 | 0.25 | 0.01 | 0.30 | no |
| 3 | fine | 0.3 | 2.7 | 0.27 | 0.02 | 0.31 | no |
| 3 | medium | 0.1 | 3.5 | 0.14 | 0.01 | 0.21 | no |
| 3 | medium | 0.2 | 3.5 | 0.16 | 0.02 | 0.20 | no |
| 3 | medium | 0.3 | 3.5 | 0.19 | 0.02 | 0.23 | no |
| 3 | coarse | 0.1 | 4.8 | 0.14 | 0.01 | 0.25 | no |
| 3 | coarse | 0.2 | 4.8 | 0.15 | 0.01 | 0.29 | no |
| 3 | coarse | 0.3 | 4.8 | 0.15 | 0.01 | 0.30 | no |
| 6 | fine | 0.1 | 3.6 | 0.19 | 0.00 | 0.15 | no |
| 6 | fine | 0.2 | 3.6 | 0.22 | 0.01 | 0.17 | no |
| 6 | fine | 0.3 | 3.6 | 0.24 | 0.01 | 0.16 | no |
| 6 | medium | 0.1 | 4.6 | 0.09 | 0.01 | 0.18 | no |
| 6 | medium | 0.2 | 4.5 | 0.11 | 0.01 | 0.20 | no |
| 6 | medium | 0.3 | 4.5 | 0.11 | 0.01 | 0.20 | no |
| 6 | coarse | 0.1 | 6.1 | 0.12 | 0.00 | 0.19 | no |
| 6 | coarse | 0.2 | 6.0 | 0.12 | 0.01 | 0.22 | no |
| 6 | coarse | 0.3 | 5.9 | 0.14 | 0.01 | 0.25 | no |
| 9 | fine | 0.1 | 5.0 | 0.09 | 0.02 | 0.09 | no |
| 9 | fine | 0.2 | 5.0 | 0.11 | 0.02 | 0.10 | no |
| 9 | fine | 0.3 | 5.0 | 0.10 | 0.01 | 0.10 | no |
| 9 | medium | 0.1 | 6.5 | 0.08 | -0.01 | 0.13 | no |
| 9 | medium | 0.2 | 6.4 | 0.08 | -0.00 | 0.13 | no |
| 9 | medium | 0.3 | 6.2 | 0.08 | 0.00 | 0.15 | no |
| 9 | coarse | 0.1 | 8.2 | 0.08 | -0.06 | 0.26 | no |
| 9 | coarse | 0.2 | 8.1 | 0.08 | -0.05 | 0.24 | no |
| 9 | coarse | 0.3 | 7.9 | 0.08 | -0.04 | 0.25 | no |

### Cap: flow phase 4 g/s with a cap of 9 bar (30 s)

| target bar | puck | dead s | settle s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|---|
| cap 9 | fine | 0.1 | 8.4 | -0.05 | -0.18 | 0.18 | no |
| cap 9 | fine | 0.2 | 8.0 | -0.05 | -0.17 | 0.19 | no |
| cap 9 | fine | 0.3 | 8.1 | -0.04 | -0.17 | 0.19 | no |
| cap 9 | medium | 0.1 | 16.0 | -0.04 | -0.19 | 0.19 | no |
| cap 9 | medium | 0.2 | 10.9 | -0.06 | -0.18 | 0.21 | no |
| cap 9 | medium | 0.3 | 17.9 | -0.04 | -0.17 | 0.24 | no |
| cap 9 | coarse | 0.1 | 23.6 (1/3 never) | -0.02 | -0.21 | 0.26 | no |
| cap 9 | coarse | 0.2 | 25.3 | -0.02 | -0.20 | 0.27 | no |
| cap 9 | coarse | 0.3 | 25.5 | -0.01 | -0.18 | 0.33 | no |

### Cap: power phase 100 % with a cap of 9 bar

| target bar | puck | dead s | settle s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|---|
| cap 9 | fine | 0.1 | 8.4 | -0.05 | -0.18 | 0.21 | no |
| cap 9 | fine | 0.2 | 8.0 | -0.05 | -0.18 | 0.20 | no |
| cap 9 | fine | 0.3 | 8.1 | -0.04 | -0.18 | 0.19 | no |
| cap 9 | medium | 0.1 | 10.3 | -0.04 | -0.18 | 0.25 | no |
| cap 9 | medium | 0.2 | 10.9 | -0.06 | -0.18 | 0.22 | no |
| cap 9 | medium | 0.3 | 12.9 | -0.06 | -0.18 | 0.24 | no |
| cap 9 | coarse | 0.1 | 16.3 | -0.02 | -0.19 | 0.27 | no |
| cap 9 | coarse | 0.2 | 18.2 | -0.02 | -0.19 | 0.30 | no |
| cap 9 | coarse | 0.3 | 18.4 | -0.01 | -0.20 | 0.36 | no |

### Cap that does not limit in the end: flow phase 0.8 g/s (needs 7.2 / 4.8 / 2.8 bar), cap 9 bar (40 s)

| puck | dead s | highest pressure bar (the start at 100 % is capped) | mean pressure 35-40 s | mean flow 35-40 s |
|---|---|---|---|---|
| fine | 0.1 | 8.95 | 7.07 | 0.79 |
| fine | 0.2 | 8.95 | 6.99 | 0.78 |
| fine | 0.3 | 8.96 | 7.05 | 0.78 |
| medium | 0.1 | 8.93 | 4.74 | 0.79 |
| medium | 0.2 | 8.93 | 4.82 | 0.80 |
| medium | 0.3 | 8.92 | 4.64 | 0.77 |
| coarse | 0.1 | 8.50 | 2.90 | 0.83 |
| coarse | 0.2 | 8.50 | 2.80 | 0.80 |
| coarse | 0.3 | 8.50 | 2.81 | 0.80 |

### Flow limit 1.2 g/s in a pressure phase of 9 bar (40 s)

| puck | dead s | first drop s | highest flow after drop+3 s | mean flow 25-40 s | flow swing 25-40 s | mean pressure at 35-40 s |
|---|---|---|---|---|---|---|
| fine | 0.1 | 3.6 | 1.01 | 1.00 | 0.02 | 9.00 |
| fine | 0.2 | 3.6 | 1.01 | 1.00 | 0.02 | 9.00 |
| fine | 0.3 | 3.7 | 1.01 | 1.00 | 0.02 | 9.01 |
| medium | 0.1 | 3.0 | 1.47 | 1.25 | 0.15 | 7.31 |
| medium | 0.2 | 3.0 | 1.49 | 1.33 | 0.20 | 7.72 |
| medium | 0.3 | 3.2 | 1.49 | 1.27 | 0.16 | 7.27 |
| coarse | 0.1 | 2.5 | 1.83 | 1.19 | 0.12 | 4.12 |
| coarse | 0.2 | 2.7 | 1.84 | 1.21 | 0.05 | 4.15 |
| coarse | 0.3 | 2.8 | 1.86 | 1.20 | 0.06 | 4.20 |

### Built-in Classic 9 bar (dry puck: holds back after 5 mL; 40 s)

| puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | peak after bar (target 9) | 9 bar reached (+-0.3) s after the preinfusion |
|---|---|---|---|---|---|
| fine | 0.1 | 8.0 | 3.86 | 9.11 | 6.1 |
| fine | 0.2 | 8.0 | 3.93 | 9.12 | 6.1 |
| fine | 0.3 | 8.2 | 3.97 | 9.15 | 6.4 |
| medium | 0.1 | 7.8 | 3.53 | 9.10 | 6.5 |
| medium | 0.2 | 7.9 | 3.65 | 9.10 | 6.5 |
| medium | 0.3 | 7.9 | 3.63 | 9.10 | 6.4 |
| coarse | 0.1 | 7.3 | 2.99 | 9.12 | 7.2 |
| coarse | 0.2 | 7.4 | 3.05 | 9.12 | 7.1 |
| coarse | 0.3 | 7.7 | 3.03 | 9.12 | 7.0 |

### Built-in Lever 9->6 bar (dry puck; 40 s)

| puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | highest pressure after bar (target 9) | largest gap to the ramp 10-25 s after bar | mean pressure 35-40 s (target 6) |
|---|---|---|---|---|---|---|
| fine | 0.1 | 8.0 | 3.86 | 9.10 | 0.36 | 6.00 |
| fine | 0.2 | 8.0 | 3.93 | 9.11 | 0.36 | 6.01 |
| fine | 0.3 | 8.2 | 3.97 | 9.14 | 0.39 | 6.01 |
| medium | 0.1 | 7.8 | 3.53 | 9.00 | 0.33 | 6.00 |
| medium | 0.2 | 7.9 | 3.65 | 9.03 | 0.34 | 6.00 |
| medium | 0.3 | 7.9 | 3.63 | 9.04 | 0.36 | 6.00 |
| coarse | 0.1 | 7.3 | 2.99 | 8.92 | 0.33 | 6.00 |
| coarse | 0.2 | 7.4 | 3.05 | 8.94 | 0.34 | 6.00 |
| coarse | 0.3 | 7.7 | 3.03 | 8.98 | 0.34 | 6.01 |

### Dry puck: Classic 9 bar after a fill of 5 / 15 / 30 mL (40 s)

| fill mL | puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | peak after bar (target 9) | 9 bar reached s after |
|---|---|---|---|---|---|---|
| 5 | fine | 0.1 | 8.0 | 3.86 | 9.11 | 6.1 |
| 5 | fine | 0.2 | 8.0 | 3.93 | 9.12 | 6.1 |
| 5 | fine | 0.3 | 8.2 | 3.97 | 9.15 | 6.4 |
| 5 | medium | 0.1 | 7.8 | 3.53 | 9.10 | 6.5 |
| 5 | medium | 0.2 | 7.9 | 3.65 | 9.10 | 6.5 |
| 5 | medium | 0.3 | 7.9 | 3.63 | 9.10 | 6.4 |
| 5 | coarse | 0.1 | 7.3 | 2.99 | 9.12 | 7.2 |
| 5 | coarse | 0.2 | 7.4 | 3.05 | 9.12 | 7.1 |
| 5 | coarse | 0.3 | 7.7 | 3.03 | 9.12 | 7.0 |
| 15 | fine | 0.1 | 12.1 | 2.13 | 9.10 | 3.9 |
| 15 | fine | 0.2 | 12.1 | 1.77 | 9.11 | 4.0 |
| 15 | fine | 0.3 | 12.1 | 1.37 | 9.17 | 3.9 |
| 15 | medium | 0.1 | 12.1 | 1.96 | 9.10 | 5.2 |
| 15 | medium | 0.2 | 12.1 | 1.62 | 9.10 | 5.1 |
| 15 | medium | 0.3 | 12.1 | 1.26 | 9.10 | 5.0 |
| 15 | coarse | 0.1 | 12.1 | 1.69 | 9.12 | 6.7 |
| 15 | coarse | 0.2 | 12.1 | 1.40 | 9.12 | 6.6 |
| 15 | coarse | 0.3 | 12.1 | 1.10 | 9.12 | 6.7 |
| 30 | fine | 0.1 | 12.1 | 0.47 | 9.10 | 9.8 |
| 30 | fine | 0.2 | 12.1 | 0.46 | 9.10 | 9.9 |
| 30 | fine | 0.3 | 12.1 | 0.45 | 9.10 | 9.9 |
| 30 | medium | 0.1 | 12.1 | 0.47 | 9.10 | 11.4 |
| 30 | medium | 0.2 | 12.1 | 0.46 | 9.10 | 11.4 |
| 30 | medium | 0.3 | 12.1 | 0.45 | 9.10 | 11.3 |
| 30 | coarse | 0.1 | 12.1 | 0.47 | 9.12 | 12.9 |
| 30 | coarse | 0.2 | 12.1 | 0.46 | 9.12 | 12.9 |
| 30 | coarse | 0.3 | 12.1 | 0.45 | 9.12 | 12.8 |

### Cap 9 bar on a power phase at 100 %, machine and sensor variants (20 s)

| variant | puck | dead s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|
| c0.08 | fine | 0.1 | 0.01 | -0.20 | 0.31 | no |
| c0.08 | fine | 0.2 | -0.01 | -0.20 | 0.36 | no |
| c0.08 | fine | 0.3 | 0.03 | -0.20 | 0.45 | no |
| c0.08 | medium | 0.1 | -0.00 | -0.21 | 0.37 | no |
| c0.08 | medium | 0.2 | 0.03 | -0.21 | 0.43 | no |
| c0.08 | medium | 0.3 | 0.03 | -0.22 | 0.48 | no |
| c0.08 | coarse | 0.1 | 0.02 | -0.24 | 0.50 | no |
| c0.08 | coarse | 0.2 | 0.00 | -0.25 | 0.55 | yes |
| c0.08 | coarse | 0.3 | 0.05 | -0.21 | 0.59 | yes |
| q11 | fine | 0.1 | -0.05 | -0.18 | 0.21 | no |
| q11 | fine | 0.2 | -0.05 | -0.17 | 0.21 | no |
| q11 | fine | 0.3 | -0.02 | -0.18 | 0.21 | no |
| q11 | medium | 0.1 | -0.05 | -0.18 | 0.21 | no |
| q11 | medium | 0.2 | -0.06 | -0.18 | 0.22 | no |
| q11 | medium | 0.3 | -0.05 | -0.18 | 0.25 | no |
| q11 | coarse | 0.1 | -0.01 | -0.19 | 0.30 | no |
| q11 | coarse | 0.2 | -0.02 | -0.19 | 0.29 | no |
| q11 | coarse | 0.3 | -0.02 | -0.20 | 0.35 | no |
| hz4 | fine | 0.1 | -0.01 | -0.19 | 0.29 | no |
| hz4 | fine | 0.2 | 0.04 | -0.20 | 0.27 | no |
| hz4 | fine | 0.3 | 0.03 | -0.20 | 0.28 | no |
| hz4 | medium | 0.1 | 0.01 | -0.21 | 0.36 | no |
| hz4 | medium | 0.2 | 0.00 | -0.21 | 0.36 | no |
| hz4 | medium | 0.3 | 0.05 | -0.21 | 0.34 | no |
| hz4 | coarse | 0.1 | 0.03 | -0.22 | 0.45 | no |
| hz4 | coarse | 0.2 | 0.03 | -0.23 | 0.50 | yes |
| hz4 | coarse | 0.3 | 0.04 | -0.23 | 0.55 | yes |
| hz1 | fine | 0.1 | 0.28 | -0.16 | 0.74 | no |
| hz1 | fine | 0.2 | 0.29 | -0.17 | 0.77 | no |
| hz1 | fine | 0.3 | 0.22 | -0.18 | 0.80 | no |
| hz1 | medium | 0.1 | 0.25 | -0.16 | 0.71 | no |
| hz1 | medium | 0.2 | 0.24 | -0.16 | 0.82 | no |
| hz1 | medium | 0.3 | 0.30 | -0.18 | 0.96 | no |
| hz1 | coarse | 0.1 | 0.30 | -0.14 | 0.63 | yes |
| hz1 | coarse | 0.2 | 0.27 | -0.14 | 0.73 | yes |
| hz1 | coarse | 0.3 | 0.24 | -0.16 | 0.90 | no |
| hz10 | fine | 0.1 | -0.02 | -0.18 | 0.18 | no |
| hz10 | fine | 0.2 | -0.02 | -0.17 | 0.17 | no |
| hz10 | fine | 0.3 | -0.01 | -0.17 | 0.17 | no |
| hz10 | medium | 0.1 | -0.02 | -0.19 | 0.23 | no |
| hz10 | medium | 0.2 | -0.01 | -0.18 | 0.22 | no |
| hz10 | medium | 0.3 | 0.01 | -0.17 | 0.20 | no |
| hz10 | coarse | 0.1 | -0.03 | -0.21 | 0.34 | no |
| hz10 | coarse | 0.2 | -0.02 | -0.21 | 0.34 | no |
| hz10 | coarse | 0.3 | -0.01 | -0.20 | 0.32 | no |

### Pressure step to the target with other sensor rates (14 s)

| rate | target bar | puck | dead s | settle s | overshoot bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|---|
| hz10 | 3 | fine | 0.1 | 3.3 | 0.31 | 0.24 | no |
| hz10 | 3 | fine | 0.2 | 3.4 | 0.32 | 0.21 | no |
| hz10 | 3 | fine | 0.3 | 3.5 | 0.36 | 0.22 | no |
| hz10 | 3 | medium | 0.1 | 3.4 | 0.11 | 0.14 | no |
| hz10 | 3 | medium | 0.2 | 3.4 | 0.16 | 0.13 | no |
| hz10 | 3 | medium | 0.3 | 3.4 | 0.17 | 0.13 | no |
| hz10 | 3 | coarse | 0.1 | 4.5 | 0.08 | 0.18 | no |
| hz10 | 3 | coarse | 0.2 | 4.6 | 0.10 | 0.17 | no |
| hz10 | 3 | coarse | 0.3 | 4.7 | 0.11 | 0.17 | no |
| hz10 | 6 | fine | 0.1 | 3.6 | 0.26 | 0.14 | no |
| hz10 | 6 | fine | 0.2 | 3.6 | 0.29 | 0.15 | no |
| hz10 | 6 | fine | 0.3 | 4.3 | 0.31 | 0.18 | no |
| hz10 | 6 | medium | 0.1 | 4.5 | 0.07 | 0.13 | no |
| hz10 | 6 | medium | 0.2 | 4.5 | 0.11 | 0.13 | no |
| hz10 | 6 | medium | 0.3 | 4.5 | 0.13 | 0.13 | no |
| hz10 | 6 | coarse | 0.1 | 5.9 | 0.07 | 0.13 | no |
| hz10 | 6 | coarse | 0.2 | 5.9 | 0.06 | 0.13 | no |
| hz10 | 6 | coarse | 0.3 | 5.9 | 0.08 | 0.16 | no |
| hz10 | 9 | fine | 0.1 | 4.9 | 0.07 | 0.12 | no |
| hz10 | 9 | fine | 0.2 | 4.9 | 0.08 | 0.12 | no |
| hz10 | 9 | fine | 0.3 | 4.9 | 0.10 | 0.11 | no |
| hz10 | 9 | medium | 0.1 | 6.2 | 0.05 | 0.10 | no |
| hz10 | 9 | medium | 0.2 | 6.2 | 0.04 | 0.09 | no |
| hz10 | 9 | medium | 0.3 | 6.0 | 0.04 | 0.09 | no |
| hz10 | 9 | coarse | 0.1 | 8.0 | 0.03 | 0.20 | no |
| hz10 | 9 | coarse | 0.2 | 7.9 | 0.03 | 0.20 | no |
| hz10 | 9 | coarse | 0.3 | 7.8 | 0.04 | 0.18 | no |
| hz4 | 3 | fine | 0.1 | 2.4 | 0.21 | 0.36 | no |
| hz4 | 3 | fine | 0.2 | 2.4 | 0.26 | 0.30 | no |
| hz4 | 3 | fine | 0.3 | 2.4 | 0.23 | 0.27 | no |
| hz4 | 3 | medium | 0.1 | 3.4 | 0.25 | 0.34 | no |
| hz4 | 3 | medium | 0.2 | 3.5 | 0.29 | 0.38 | no |
| hz4 | 3 | medium | 0.3 | 4.3 | 0.32 | 0.40 | no |
| hz4 | 3 | coarse | 0.1 | 4.5 | 0.21 | 0.49 | no |
| hz4 | 3 | coarse | 0.2 | 4.5 | 0.24 | 0.49 | no |
| hz4 | 3 | coarse | 0.3 | 4.5 | 0.29 | 0.48 | no |
| hz4 | 6 | fine | 0.1 | 4.6 | 0.30 | 0.21 | no |
| hz4 | 6 | fine | 0.2 | 3.6 | 0.29 | 0.24 | no |
| hz4 | 6 | fine | 0.3 | 4.5 | 0.31 | 0.22 | no |
| hz4 | 6 | medium | 0.1 | 4.5 | 0.18 | 0.28 | no |
| hz4 | 6 | medium | 0.2 | 4.5 | 0.22 | 0.31 | no |
| hz4 | 6 | medium | 0.3 | 4.5 | 0.25 | 0.31 | no |
| hz4 | 6 | coarse | 0.1 | 5.6 | 0.17 | 0.33 | no |
| hz4 | 6 | coarse | 0.2 | 5.5 | 0.19 | 0.34 | no |
| hz4 | 6 | coarse | 0.3 | 5.5 | 0.20 | 0.36 | no |
| hz4 | 9 | fine | 0.1 | 4.9 | 0.15 | 0.21 | no |
| hz4 | 9 | fine | 0.2 | 4.8 | 0.17 | 0.20 | no |
| hz4 | 9 | fine | 0.3 | 4.9 | 0.18 | 0.20 | no |
| hz4 | 9 | medium | 0.1 | 5.9 | 0.12 | 0.22 | no |
| hz4 | 9 | medium | 0.2 | 5.8 | 0.13 | 0.19 | no |
| hz4 | 9 | medium | 0.3 | 5.7 | 0.13 | 0.21 | no |
| hz4 | 9 | coarse | 0.1 | 7.8 | 0.13 | 0.21 | no |
| hz4 | 9 | coarse | 0.2 | 7.8 | 0.11 | 0.25 | no |
| hz4 | 9 | coarse | 0.3 | 7.7 | 0.12 | 0.25 | no |
| hz1 | 3 | fine | 0.1 | 11.1 | 0.61 | 0.70 | no |
| hz1 | 3 | fine | 0.2 | 11.9 | 0.69 | 0.81 | no |
| hz1 | 3 | fine | 0.3 | 12.1 | 0.83 | 0.85 | no |
| hz1 | 3 | medium | 0.1 | 6.2 | 0.36 | 0.56 | no |
| hz1 | 3 | medium | 0.2 | 6.3 | 0.45 | 0.57 | no |
| hz1 | 3 | medium | 0.3 | 10.6 (1/3 never) | 0.48 | 0.62 | no |
| hz1 | 3 | coarse | 0.1 | 7.7 | 0.30 | 0.51 | no |
| hz1 | 3 | coarse | 0.2 | 9.5 | 0.37 | 0.51 | no |
| hz1 | 3 | coarse | 0.3 | 6.5 | 0.47 | 0.53 | no |
| hz1 | 6 | fine | 0.1 | 5.7 | 0.49 | 0.39 | no |
| hz1 | 6 | fine | 0.2 | 7.0 | 0.56 | 0.51 | no |
| hz1 | 6 | fine | 0.3 | 11.8 | 0.58 | 0.61 | no |
| hz1 | 6 | medium | 0.1 | 4.2 | 0.24 | 0.35 | no |
| hz1 | 6 | medium | 0.2 | 4.3 | 0.28 | 0.35 | no |
| hz1 | 6 | medium | 0.3 | 4.3 | 0.29 | 0.43 | no |
| hz1 | 6 | coarse | 0.1 | 5.7 | 0.23 | 0.40 | no |
| hz1 | 6 | coarse | 0.2 | 5.6 | 0.27 | 0.43 | no |
| hz1 | 6 | coarse | 0.3 | 6.4 | 0.31 | 0.43 | no |
| hz1 | 9 | fine | 0.1 | 4.7 | 0.19 | 0.21 | no |
| hz1 | 9 | fine | 0.2 | 4.7 | 0.22 | 0.25 | no |
| hz1 | 9 | fine | 0.3 | 4.8 | 0.23 | 0.25 | no |
| hz1 | 9 | medium | 0.1 | 5.8 | 0.17 | 0.26 | no |
| hz1 | 9 | medium | 0.2 | 5.7 | 0.17 | 0.26 | no |
| hz1 | 9 | medium | 0.3 | 5.7 | 0.19 | 0.24 | no |
| hz1 | 9 | coarse | 0.1 | 7.2 | 0.18 | 0.28 | no |
| hz1 | 9 | coarse | 0.2 | 6.7 | 0.17 | 0.28 | no |
| hz1 | 9 | coarse | 0.3 | 6.6 | 0.17 | 0.29 | no |
