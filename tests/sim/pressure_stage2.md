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
limited to +-25 %, a 0.15 s low pass on the reading, a 0.1 bar noise tolerance, anti-windup by back-calculation. A pressure
cap is the same loop with the cap as its target and a ceiling for the wanted power (it follows the wanted power while the
pressure is below the cap, anticipates a rising pressure by 0.5 s at its least-squares slope and bites faster above the cap).
The flow limit of a pressure phase is a ceiling from the scale flow, as slow as the flow controller (one step
per 3.5 s, at most 15 points), released as soon as the pressure loop wants less than the ceiling.

## Reading

Acceptance (task T2): no sustained oscillation up to 0.3 s dead time; overshoot at most 0.5 bar at 9 bar.

* **Pressure phase, step from rest on a wet puck (27 rows):** no row oscillates (largest swing in the last 5 s
  0.31 bar, the 1 % grid at 3 bar on a fine puck); overshoot at most **0.11 bar at 9 bar** and at most
  0.27 bar at 3 / 6 bar; steady-state error at most 0.06 bar; settling into +-0.3 bar in 2.6-8.5 s, slowest
  for a coarse puck at 9 bar (the pump has to reach 80 % and the loop rises by at most 25 % per second).
  This is slow on purpose: a faster loop overshoots on the fine puck (an earlier setting with 40 % overshot 0.55 bar).
* **Cap (flow phase 4 g/s, cap 9 bar, and a power phase at 100 %, cap 9 bar):** no oscillation; overshoot at most
  **0.25 bar** (at 0.3 s dead time, fine puck: the pressure there rises about 13 bar/s, so
  0.45 s of dead time and lag is 6 bar if nothing anticipated it; without the anticipation the same
  runs overshot 1.3-1.75 bar). The cap holds 0.2 bar *below* its value (a limiter with a noise tolerance and a lead),
  swing 0.15-0.32 bar. The flow phase settles slowly because the flow controller itself needs 3.5 s per step; the
  "never" notes of the settling column are the 0.2 bar offset plus swing leaving the +-0.3 bar band, not an oscillation.
* **Cap that does not limit in the end (flow 0.8 g/s):** the cap only bites the start at 100 % (highest pressure 9.25 bar);
  the steady pressure is the one the flow needs (7.1 / 4.8 / 2.8 bar).
* **Flow limit 1.2 g/s in a 9 bar phase:** a fine puck never reaches it (1.0 g/s at 9 bar); on the medium and coarse
  puck the flow ends at 1.2 g/s (swing at most 0.26 g/s from 25 s on, no oscillation); the highest flow after the
  first drops is 1.9 g/s (the limit acts only after the first drops and one 3.5 s step at a time).
* **Built-ins on a dry puck (holds back after 5 mL):** this is the case the model handles worst. The preinfusion at
  3 bar overshoots up to **5.1 bar** while the puck fills (a dry puck gives no pressure for the first mL, the loop raises the power,
  then the puck holds back within 1 s). The 9 bar of Classic is reached 5.9-6.8 s after the preinfusion, its peak is at most 9.12 bar;
  Lever follows its ramp to 6 bar within 0.4 bar and ends at 5.95-6.04 bar. The fill overshoot is the
  first thing to look at in the device test (the seed power and the integral limit are the knobs).

Not simulated (and so not claimed): a real vibration pump's dependence on supply voltage, thermal drift of the
puck, a sensor with a slow filter in ESPHome (it adds to the dead time), HA events that are late in bunches.

## Existing control unchanged

Without a pressure sensor the flow controller and the target time simulations give **byte-identical result
files** against 0942169 (release 1.1.3): `flow_phase_sim.py` 3456 runs, `target_time_sim.py` 1152 shots (`cmp` of the two
JSON files; `target_time_sim.py compare`: 1152 of 1152 shots identical).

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
| cap 9 | fine | 0.1 | 5.9 | -0.03 | -0.19 | 0.18 | no |
| cap 9 | fine | 0.2 | 6.4 | -0.03 | -0.18 | 0.15 | no |
| cap 9 | fine | 0.3 | 7.5 | 0.25 | -0.18 | 0.18 | no |
| cap 9 | medium | 0.1 | 10.4 (1/3 never) | -0.05 | -0.19 | 0.19 | no |
| cap 9 | medium | 0.2 | 15.1 | -0.04 | -0.19 | 0.20 | no |
| cap 9 | medium | 0.3 | 15.4 | -0.04 | -0.18 | 0.22 | no |
| cap 9 | coarse | 0.1 | 23.6 (1/3 never) | -0.02 | -0.22 | 0.30 | no |
| cap 9 | coarse | 0.2 | 23.8 (1/3 never) | -0.02 | -0.21 | 0.32 | no |
| cap 9 | coarse | 0.3 | 23.9 (1/3 never) | -0.03 | -0.19 | 0.31 | no |

### Cap: power phase 100 % with a cap of 9 bar

| target bar | puck | dead s | settle s | overshoot bar | steady error bar | swing last 5 s bar | oscillation |
|---|---|---|---|---|---|---|---|
| cap 9 | fine | 0.1 | 5.9 | -0.03 | -0.18 | 0.19 | no |
| cap 9 | fine | 0.2 | 6.4 | -0.03 | -0.18 | 0.18 | no |
| cap 9 | fine | 0.3 | 7.5 | 0.25 | -0.18 | 0.20 | no |
| cap 9 | medium | 0.1 | 12.8 | -0.05 | -0.19 | 0.19 | no |
| cap 9 | medium | 0.2 | 10.0 | -0.04 | -0.19 | 0.22 | no |
| cap 9 | medium | 0.3 | 15.4 | -0.05 | -0.19 | 0.24 | no |
| cap 9 | coarse | 0.1 | 16.5 | -0.02 | -0.20 | 0.26 | no |
| cap 9 | coarse | 0.2 | 16.6 | -0.02 | -0.19 | 0.32 | no |
| cap 9 | coarse | 0.3 | 18.4 | -0.03 | -0.20 | 0.31 | no |

### Cap that does not limit in the end: flow phase 0.8 g/s (needs 7.2 / 4.8 / 2.8 bar), cap 9 bar (40 s)

| puck | dead s | highest pressure bar (the start at 100 % is capped) | mean pressure 35-40 s | mean flow 35-40 s |
|---|---|---|---|---|
| fine | 0.1 | 8.97 | 7.12 | 0.79 |
| fine | 0.2 | 8.97 | 6.90 | 0.77 |
| fine | 0.3 | 9.25 | 7.00 | 0.78 |
| medium | 0.1 | 8.94 | 4.78 | 0.80 |
| medium | 0.2 | 8.96 | 4.80 | 0.80 |
| medium | 0.3 | 8.95 | 4.89 | 0.82 |
| coarse | 0.1 | 8.70 | 2.77 | 0.79 |
| coarse | 0.2 | 8.68 | 2.79 | 0.80 |
| coarse | 0.3 | 8.65 | 2.82 | 0.81 |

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
| fine | 0.1 | 6.8 | 4.43 | 9.10 | 5.9 |
| fine | 0.2 | 6.9 | 4.72 | 9.09 | 5.9 |
| fine | 0.3 | 7.0 | 5.12 | 9.10 | 5.9 |
| medium | 0.1 | 6.7 | 4.10 | 9.10 | 6.4 |
| medium | 0.2 | 6.7 | 4.40 | 9.10 | 6.3 |
| medium | 0.3 | 6.8 | 4.73 | 9.10 | 6.3 |
| coarse | 0.1 | 6.3 | 3.56 | 9.12 | 6.7 |
| coarse | 0.2 | 6.5 | 3.80 | 9.12 | 6.7 |
| coarse | 0.3 | 6.5 | 4.05 | 9.12 | 6.8 |

### Built-in Lever 9->6 bar (dry puck; 40 s)

| puck | dead s | preinfusion ends s | peak during preinfusion bar (target 3) | highest pressure after bar (target 9) | largest gap to the ramp 10-25 s after bar | mean pressure 35-40 s (target 6) |
|---|---|---|---|---|---|---|
| fine | 0.1 | 6.8 | 4.43 | 9.06 | 0.37 | 6.01 |
| fine | 0.2 | 6.9 | 4.72 | 9.06 | 0.39 | 6.01 |
| fine | 0.3 | 7.0 | 5.12 | 9.09 | 0.40 | 6.01 |
| medium | 0.1 | 6.7 | 4.10 | 8.97 | 0.34 | 6.01 |
| medium | 0.2 | 6.7 | 4.40 | 8.99 | 0.33 | 6.01 |
| medium | 0.3 | 6.8 | 4.73 | 9.01 | 0.37 | 6.01 |
| coarse | 0.1 | 6.3 | 3.56 | 8.89 | 0.34 | 6.00 |
| coarse | 0.2 | 6.5 | 3.80 | 8.92 | 0.35 | 6.00 |
| coarse | 0.3 | 6.5 | 4.05 | 8.93 | 0.36 | 6.01 |
