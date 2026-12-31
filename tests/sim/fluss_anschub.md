# Drive-up of flow phases and the free cap (1.7.0b1, decision 0094)

Base: 1.6.0b3 (d4b39a6). 2023a60: the first build of the drive. New: this tree. All three are measured
with the same tool, `tests/sim/fluss_anschub_sim.py` (with `pump_shim.cpp`):

    python3 tests/sim/fluss_anschub_sim.py run out.json          # in each tree
    python3 tests/sim/fluss_anschub_sim.py compare base.json 2023a60.json new.json

## Plant, noise and paths

`BrewPlant`: pump (lag 0.185 s, dead zone at 10 %) -> line pressure with compliance 1.84 mL/bar -> puck
(flow = pressure / R) -> cup (first-order lag) -> scale (delay, rounding, noise). Calibrated to three
recorded brews (pressure MAE 0.06-0.21 bar; 4 g/s on the scale 4.9 s after the phase start, recorded
4.9). Sensor noise: `quiet` 0.01 bar per reading (local residual 0.009 bar; the recorded sensor shows
0.008-0.010), `noisy` 0.055 bar. 81 plants per case and path: puck R 0.35 / 0.9 / 2.0 bar per g/s,
three pump curves, model error -25 / 0 / +25 %, total flow lag 1.0 / 1.5 / 1.71 s, dead time 0.3 / 0.6 s,
scale 4.5 or 10 Hz. `HA`: `ProfileRun` steers the pump. `device`: `ProfileRun` in device mode writes its
setpoints (after the dead time) to the firmware's own `PumpController` (pump_logic.h), which runs at
100 Hz. Times and errors are of the true cup flow (cases h and m: of the pressure). "paired t90" is over
the runs that reach 90 % in the base and in the state of the row. A puck of R = 2.0 cannot give 4 g/s.

> **The learned strength in this file is that of the 1.7.0b1 rule** (the drive's peak against the
> target): every "learned" value, the learning tables and the paragraph "Learning". The rule of this
> tree compares the flow soon after the drive with the flow later; its tables are in
> [`anschub_lernen.md`](anschub_lernen.md). Values with the cautious strength do not depend on the rule.

## Summary

**Cap (limit: mean pressure over the cap at most 0.2 bar above the base).** Held in every cap case, at
both noise levels and on both paths, with the cautious and with the learned strength. The largest mean
differences (new cautious / learned, signed): HA h +0.12 / +0.12, HA m +0.05 / +0.11 bar, device m
+0.02 / +0.08, device n 0.00. The worst run of h on the HA path passes the cap by 1.18 bar (base 0.30,
2023a60 1.20). The whole-shot cap runs differ by at most 0.01 bar.

**Two capped phases in a row (cases o, p, q: 100 % with a cap, then 100 % with a cap).** Mean / worst
pressure over the first cap during the second phase, bar, quiet sensor:

| caps | HA, base and new | device, base | device, new | device with a restart of the cap loop (e53f8ae) |
|---|---|---|---|---|
| 2 then 2 | 1.21 / 2.52 | 0.00 / 0.04 | 0.00 / 0.04 | 0.39 / 1.12 |
| 3 then 3 | 0.88 / 2.28 | 0.01 / 0.07 | 0.01 / 0.07 | 0.29 / 0.73 |
| 3 then 2 | 0.34 / 1.13 | 0.01 / 0.07 | 0.01 / 0.07 | 0.20 / 0.56 |

The device keeps its cap loop across phases, as the base does. Home Assistant's own loop starts again
at every phase, in the base too (a follow-up).

**The learned strength on the calibrated plant.** Mean time to 90 % at model error 0 (HA path, all
runs that reach it): a 5.1 s learned (cautious 6.2, 2023a60 5.1, base 7.2), b 7.2 (8.2, 6.8, 8.1),
c 3.7 (4.4, 3.7, 5.3), d 7.6 (8.9, 7.5, 10.0).

**Where the new code is worse than the base, and why.**

- High-resistance pucks (R = 2.0), cases b and c, mostly with the learned strength: fewer runs reach
  90 % (b, HA, all errors: 19 of 27 against 27; c: 15 against 17) and b is about 1 s later at model
  error 0. Cause: the in-shot trim. Without the drive the pressure rises slowly, the trim drifts down
  (to 0.85 in the base) and raises the power; the drive fills the line, the trim drifts less (0.87 to
  0.80). With the trim frozen base and new reach the same number of runs (15 of 27, and 6 of 9 at model
  error 0) and the new code is faster (t90 at error 0: 9.1 s learned strength 2.0, 10.7 s strength 1.0,
  11.8 s base). The trim logic is unchanged.
- The soft line with the slow cup (learning sequences): base reaches 90 % after 9.4 s with 11 %
  overshoot, new after 13 s without; the same trim effect.
- Case h (100 % with a 1.5 s ramp into a 2 bar cap), HA path: worst run 1.18 bar over (base 0.30). The
  ceiling follows the ramp while the predicted pressure is low; mean within the limit.
- Case m (1 s of flow, then a 3 bar pressure phase): mean overshoot over 3 bar 0.05-0.11 bar higher
  (the line holds more after the drive); worst 1.60 against 1.51 bar.
- Case c, model error 0, learned strength: worst overshoot 23 against 11 %.
- A very stiff line with a fast cup: up to 11 % mean overshoot (base 0-5 %). The drive ends by its 2 s
  backstop there, so a weaker strength does not change it on the device path.

**Unchanged.** Cases i, j, k and l (the line just filled) have no drive and are the base to the digit on
both paths. Their high overshoot is the base's own.

**Learning.** See the last table. The strength starts at 1.0 s, converges on the calibrated plant to
1.75-2.0 s in 10-15 brews, falls to 0.4 s on the stiff and fast one, stays with a wrong pump model on
long phases, and does not swing after a change of grind or recipe. A wrong model on a short phase (no
steady seconds) is not detected: there the strength rises when the model is high (under-delivers).

## Rejected for the cap (mean over the base, HA case h, quiet / noisy)

| variant | h | note |
|---|---|---|
| 2023a60: band 0.3 until the pressure has risen, then 0.7 | +0.26 / +0.27 | holds the power down for the rest of the phase |
| ceiling follows the wish below 0.7 of the cap | +0.23 / +0.29 | over the limit |
| below 0.6 / 0.65 | +0.21 / +0.22 (0.6: +0.16 noisy) | over the limit |
| below 0.5 | +0.01 / +0.01 | the recorded case (1.0-1.1 bar under 2 bar) sits at the edge |
| by a power 0.6 of the wish's factor | 0.00 / +0.02 | the recorded case follows only to 35 of 81 % |
| **fully below 0.5, fading out to 0.7** | **+0.12 / +0.10** | chosen |

## Tables

### A cap that limits the whole shot, quiet sensor

| phase | cap bar | path | state | runs | max over cap bar, mean (worst) | last 5 s against the cap, mean |
|---|---|---|---|---|---|---|
| power 100 % | 2 | HA | base | 18 | 0.32 (0.55) | 0.01 |
| power 100 % | 2 | HA | 2023a60 | 18 | 0.31 (0.55) | -0.00 |
| power 100 % | 2 | HA | new | 18 | 0.32 (0.55) | 0.01 |
| power 100 % | 2 | device | base | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 2 | device | 2023a60 | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 2 | device | new | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 3 | HA | base | 18 | 0.49 (1.08) | -0.00 |
| power 100 % | 3 | HA | 2023a60 | 18 | 0.49 (1.08) | -0.00 |
| power 100 % | 3 | HA | new | 18 | 0.49 (1.08) | -0.00 |
| power 100 % | 3 | device | base | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 3 | device | 2023a60 | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 3 | device | new | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 9 | HA | base | 18 | -0.00 (0.12) | -0.02 |
| power 100 % | 9 | HA | 2023a60 | 18 | -0.00 (0.12) | -0.02 |
| power 100 % | 9 | HA | new | 18 | -0.00 (0.12) | -0.02 |
| power 100 % | 9 | device | base | 18 | 2.20 (3.41) | 2.20 |
| power 100 % | 9 | device | 2023a60 | 18 | 2.20 (3.41) | 2.20 |
| power 100 % | 9 | device | new | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 2 | HA | base | 18 | 0.52 (1.02) | 0.02 |
| flow 4 g/s | 2 | HA | 2023a60 | 18 | 0.52 (1.02) | 0.02 |
| flow 4 g/s | 2 | HA | new | 18 | 0.52 (1.02) | 0.02 |
| flow 4 g/s | 2 | device | base | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 2 | device | 2023a60 | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 2 | device | new | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 3 | HA | base | 18 | 0.43 (0.53) | 0.01 |
| flow 4 g/s | 3 | HA | 2023a60 | 18 | 0.43 (0.53) | 0.01 |
| flow 4 g/s | 3 | HA | new | 18 | 0.43 (0.53) | 0.01 |
| flow 4 g/s | 3 | device | base | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 3 | device | 2023a60 | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 3 | device | new | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 9 | HA | base | 18 | 0.02 (0.15) | -0.03 |
| flow 4 g/s | 9 | HA | 2023a60 | 18 | 0.02 (0.15) | -0.03 |
| flow 4 g/s | 9 | HA | new | 18 | 0.02 (0.15) | -0.03 |
| flow 4 g/s | 9 | device | base | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 9 | device | 2023a60 | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 9 | device | new | 18 | 2.20 (3.41) | 2.20 |

### A cap that limits the whole shot, noisy sensor

| phase | cap bar | path | state | runs | max over cap bar, mean (worst) | last 5 s against the cap, mean |
|---|---|---|---|---|---|---|
| power 100 % | 2 | HA | base | 18 | 0.34 (0.45) | 0.01 |
| power 100 % | 2 | HA | 2023a60 | 18 | 0.32 (0.49) | 0.01 |
| power 100 % | 2 | HA | new | 18 | 0.34 (0.45) | 0.01 |
| power 100 % | 2 | device | base | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 2 | device | 2023a60 | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 2 | device | new | 18 | 9.20 (10.41) | 9.20 |
| power 100 % | 3 | HA | base | 18 | 0.32 (0.75) | 0.00 |
| power 100 % | 3 | HA | 2023a60 | 18 | 0.32 (0.75) | 0.00 |
| power 100 % | 3 | HA | new | 18 | 0.32 (0.75) | 0.00 |
| power 100 % | 3 | device | base | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 3 | device | 2023a60 | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 3 | device | new | 18 | 8.20 (9.41) | 8.20 |
| power 100 % | 9 | HA | base | 18 | 0.03 (0.18) | -0.03 |
| power 100 % | 9 | HA | 2023a60 | 18 | 0.03 (0.18) | -0.03 |
| power 100 % | 9 | HA | new | 18 | 0.03 (0.18) | -0.03 |
| power 100 % | 9 | device | base | 18 | 2.20 (3.41) | 2.20 |
| power 100 % | 9 | device | 2023a60 | 18 | 2.20 (3.41) | 2.20 |
| power 100 % | 9 | device | new | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 2 | HA | base | 18 | 0.30 (0.79) | 0.01 |
| flow 4 g/s | 2 | HA | 2023a60 | 18 | 0.30 (0.79) | 0.01 |
| flow 4 g/s | 2 | HA | new | 18 | 0.30 (0.79) | 0.01 |
| flow 4 g/s | 2 | device | base | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 2 | device | 2023a60 | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 2 | device | new | 18 | 9.20 (10.41) | 9.20 |
| flow 4 g/s | 3 | HA | base | 18 | 0.36 (0.58) | -0.01 |
| flow 4 g/s | 3 | HA | 2023a60 | 18 | 0.36 (0.58) | -0.01 |
| flow 4 g/s | 3 | HA | new | 18 | 0.36 (0.58) | -0.01 |
| flow 4 g/s | 3 | device | base | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 3 | device | 2023a60 | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 3 | device | new | 18 | 8.20 (9.41) | 8.20 |
| flow 4 g/s | 9 | HA | base | 18 | 0.03 (0.16) | -0.03 |
| flow 4 g/s | 9 | HA | 2023a60 | 18 | 0.03 (0.16) | -0.03 |
| flow 4 g/s | 9 | HA | new | 18 | 0.03 (0.16) | -0.03 |
| flow 4 g/s | 9 | device | base | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 9 | device | 2023a60 | 18 | 2.20 (3.41) | 2.20 |
| flow 4 g/s | 9 | device | new | 18 | 2.20 (3.41) | 2.20 |

### Cap cases, noisy sensor

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| f 3 g/s, 2-bar cap | HA | base | 81 | 27 | 5.80 | 5.80 -> 5.80 (27) | 0.09 / 3.1 % | 0.98 / 33 % | 1.32 | -0.17, 0.11, 1.01 | no drive 81 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 81 | 27 | 5.57 | 5.80 -> 5.57 (27) | 0.09 / 3.1 % | 0.98 / 33 % | 1.31 | -0.11, 0.16, 1.11 | cap 49, filled 18, no drive 14 |
| f 3 g/s, 2-bar cap | HA | new | 81 | 27 | 5.64 | 5.80 -> 5.64 (27) | 0.09 / 3.1 % | 0.98 / 33 % | 1.31 | -0.16, 0.13, 1.01 | cap 49, filled 18, no drive 14 |
| f 3 g/s, 2-bar cap | device | base | 81 | 27 | 5.29 | 5.29 -> 5.29 (27) | 0.06 / 1.9 % | 0.75 / 25 % | 1.28 | -0.31, 0.02, 0.31 | no drive 81 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 81 | 27 | 4.93 | 5.29 -> 4.93 (27) | 0.06 / 1.9 % | 0.75 / 25 % | 1.25 | -0.31, 0.02, 0.31 | no drive 69, cancelled 4, filled 4, cap 4 |
| f 3 g/s, 2-bar cap | device | new | 81 | 27 | 5.20 | 5.29 -> 5.20 (27) | 0.06 / 1.9 % | 0.75 / 25 % | 1.27 | -0.31, 0.02, 0.31 | no drive 69, filled 10, cancelled 1, cap 1 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 81 | 19 | 13.61 | 13.61 -> 13.61 (19) | 0.06 / 1.6 % | 1.05 / 26 % | 2.96 | -0.12, 0.07, 0.59 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 81 | 26 | 7.92 | 13.61 -> 6.63 (19) | 0.12 / 2.9 % | 1.29 / 32 % | 2.30 | -0.08, 0.08, 0.71 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 81 | 26 | 7.80 | 13.61 -> 6.42 (19) | 0.12 / 2.9 % | 1.29 / 32 % | 2.29 | -0.09, 0.07, 0.59 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 81 | 27 | 7.95 | 7.95 -> 7.95 (27) | 0.07 / 1.8 % | 1.00 / 25 % | 2.26 | -0.19, 0.01, 0.31 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 81 | 27 | 6.84 | 7.95 -> 6.84 (27) | 0.07 / 1.7 % | 1.00 / 25 % | 2.14 | -0.19, 0.01, 0.31 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 81 | 27 | 7.27 | 7.95 -> 7.27 (27) | 0.07 / 1.7 % | 1.00 / 25 % | 2.16 | -0.20, 0.01, 0.31 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 81 | 78 | 11.07 | 11.07 -> 11.07 (78) | 0.08 / 4.1 % | 0.59 / 30 % | 0.86 | 0.05, 0.08, 0.59 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 81 | 80 | 4.20 | 11.01 -> 3.95 (77) | 0.34 / 16.8 % | 1.43 / 71 % | 0.54 | 0.32, 0.34, 1.43 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 81 | 80 | 5.22 | 11.01 -> 5.01 (77) | 0.17 / 8.5 % | 1.18 / 59 % | 0.55 | 0.15, 0.17, 1.18 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 81 | 81 | 7.71 | 7.71 -> 7.71 (81) | 0.01 / 0.6 % | 0.31 / 15 % | 0.48 | -0.06, 0.01, 0.31 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 81 | 81 | 4.86 | 7.71 -> 4.86 (81) | 0.01 / 0.6 % | 0.31 / 15 % | 0.29 | -0.05, 0.01, 0.31 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 81 | 81 | 5.39 | 7.71 -> 5.39 (81) | 0.01 / 0.6 % | 0.31 / 15 % | 0.32 | -0.05, 0.01, 0.31 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 81 | 62 | 2.45 | 2.45 -> 2.45 (62) | 0.29 / 9.8 % | 1.46 / 49 % | 0.58 | 0.07, 0.29, 1.46 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 81 | 63 | 1.58 | 2.45 -> 1.51 (62) | 0.43 / 14.4 % | 1.96 / 65 % | 0.53 | 0.21, 0.43, 1.96 | phase_end 50, filled 31 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 81 | 63 | 2.01 | 2.45 -> 1.94 (62) | 0.37 / 12.2 % | 1.48 / 49 % | 0.52 | 0.14, 0.37, 1.48 | filled 62, phase_end 19 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 81 | 63 | 1.49 | 1.49 -> 1.49 (63) | 0.49 / 16.4 % | 1.65 / 55 % | 0.54 | 0.27, 0.49, 1.65 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 81 | 63 | 0.94 | 1.49 -> 0.94 (63) | 0.86 / 28.8 % | 2.38 / 79 % | 0.61 | 0.64, 0.86, 2.38 | cancelled 50, pressure 22, filled 8, no drive 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 81 | 63 | 1.04 | 1.49 -> 1.04 (63) | 0.48 / 16.0 % | 1.80 / 60 % | 0.47 | 0.26, 0.48, 1.80 | filled 42, cancelled 30, pressure 8, no drive 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.28 / 9.4 % | 1.63 / 54 % | 1.21 | -0.06, 0.14, 1.47 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.25 / 8.5 % | 1.63 / 54 % | 1.20 | -0.07, 0.13, 1.47 | cap 62, filled 19 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.27 / 9.1 % | 1.62 / 54 % | 1.21 | -0.07, 0.13, 1.47 | cap 54, filled 27 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 11.0 % | 1.74 / 58 % | 1.10 | -0.23, 0.00, 0.00 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.34 / 11.3 % | 1.84 / 61 % | 1.10 | -0.23, 0.00, 0.00 | no drive 49, cancelled 21, filled 7, cap 4 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 11.0 % | 1.72 / 57 % | 1.10 | -0.23, 0.00, 0.00 | no drive 49, cancelled 16, filled 15, cap 1 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 81 | 78 | 0.28 | 0.28 -> 0.28 (78) | 1.17 / 58.7 % | 2.43 / 121 % | 0.64 | 1.15, 1.17, 2.43 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 81 | 78 | 0.28 | 0.28 -> 0.28 (78) | 1.17 / 58.7 % | 2.43 / 121 % | 0.64 | 1.15, 1.17, 2.43 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 81 | 78 | 0.28 | 0.28 -> 0.28 (78) | 1.17 / 58.7 % | 2.43 / 121 % | 0.64 | 1.15, 1.17, 2.43 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 81 | 78 | 0.08 | 0.08 -> 0.08 (78) | 0.00 / 0.0 % | 0.02 / 1 % | 0.16 | -0.08, 0.00, 0.02 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 81 | 78 | 0.08 | 0.08 -> 0.08 (78) | 0.00 / 0.0 % | 0.02 / 1 % | 0.15 | -0.08, 0.00, 0.02 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 81 | 78 | 0.08 | 0.08 -> 0.08 (78) | 0.00 / 0.0 % | 0.02 / 1 % | 0.16 | -0.08, 0.00, 0.02 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 81 | 59 | 0.23 | 0.23 -> 0.23 (59) | 0.88 / 29.3 % | 2.29 / 76 % | 0.71 | 0.65, 0.88, 2.29 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 81 | 59 | 0.23 | 0.23 -> 0.23 (59) | 0.88 / 29.3 % | 2.29 / 76 % | 0.71 | 0.65, 0.88, 2.29 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 81 | 59 | 0.23 | 0.23 -> 0.23 (59) | 0.88 / 29.3 % | 2.29 / 76 % | 0.71 | 0.65, 0.88, 2.29 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 81 | 60 | 0.22 | 0.22 -> 0.22 (60) | 0.00 / 0.0 % | 0.00 / 0 % | 0.28 | -0.27, 0.00, -0.01 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 81 | 60 | 0.22 | 0.22 -> 0.22 (60) | 0.00 / 0.0 % | 0.00 / 0 % | 0.28 | -0.27, 0.00, -0.01 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 81 | 60 | 0.22 | 0.22 -> 0.22 (60) | 0.00 / 0.0 % | 0.00 / 0 % | 0.28 | -0.27, 0.00, -0.01 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 81 | 55 | 0.07 | 0.07 -> 0.07 (55) | 0.34 / 11.3 % | 1.18 / 39 % | 0.90 | 0.09, 0.34, 1.18 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 81 | 55 | 0.07 | 0.07 -> 0.07 (55) | 0.34 / 11.3 % | 1.18 / 39 % | 0.90 | 0.09, 0.34, 1.18 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 81 | 55 | 0.07 | 0.07 -> 0.07 (55) | 0.34 / 11.3 % | 1.18 / 39 % | 0.90 | 0.09, 0.34, 1.18 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 81 | 55 | 0.02 | 0.02 -> 0.02 (55) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.27, 0.00, -0.01 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 81 | 55 | 0.02 | 0.02 -> 0.02 (55) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.27, 0.00, -0.01 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 81 | 55 | 0.02 | 0.02 -> 0.02 (55) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.27, 0.00, -0.01 | no drive 81 |

### All plants, quiet sensor

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 81 | 56 | 8.15 | 8.15 -> 8.15 (56) | 0.17 / 4.2 % | 1.32 / 33 % | 1.27 | - | no drive 81 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 81 | 55 | 6.60 | 7.69 -> 6.11 (52) | 0.19 / 4.7 % | 1.48 / 37 % | 1.09 | - | filled 54, backstop 17, pressure 10 |
| a 4 g/s after a 3-s pause | HA | new | 81 | 55 | 7.36 | 7.66 -> 6.96 (52) | 0.16 / 4.1 % | 1.32 / 33 % | 1.15 | - | filled 72, backstop 7, pressure 2 |
| a 4 g/s after a 3-s pause | device | base | 81 | 64 | 7.20 | 7.20 -> 7.20 (64) | 0.15 / 3.7 % | 1.20 / 30 % | 1.05 | - | no drive 81 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 81 | 65 | 6.11 | 7.14 -> 5.85 (63) | 0.15 / 3.8 % | 1.20 / 30 % | 0.88 | - | pressure 42, backstop 26, filled 12, no drive 1 |
| a 4 g/s after a 3-s pause | device | new | 81 | 66 | 6.72 | 7.14 -> 6.35 (63) | 0.15 / 3.7 % | 1.20 / 30 % | 0.93 | - | filled 51, pressure 15, backstop 14, no drive 1 |
| b 3 g/s after a 3-s pause | HA | base | 81 | 80 | 8.46 | 8.46 -> 8.46 (80) | 0.23 / 7.7 % | 2.36 / 79 % | 0.84 | - | no drive 81 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 81 | 70 | 7.94 | 7.67 -> 7.85 (69) | 0.16 / 5.2 % | 0.98 / 33 % | 0.76 | - | filled 58, no drive 17, backstop 6 |
| b 3 g/s after a 3-s pause | HA | new | 81 | 81 | 8.75 | 8.46 -> 8.69 (80) | 0.17 / 5.8 % | 0.98 / 33 % | 0.77 | - | filled 62, no drive 17, backstop 2 |
| b 3 g/s after a 3-s pause | device | base | 81 | 81 | 7.31 | 7.31 -> 7.31 (81) | 0.21 / 7.0 % | 0.95 / 32 % | 0.71 | - | no drive 81 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 81 | 78 | 6.44 | 7.15 -> 6.44 (78) | 0.16 / 5.5 % | 0.95 / 32 % | 0.59 | - | filled 26, pressure 22, no drive 21, backstop 12 |
| b 3 g/s after a 3-s pause | device | new | 81 | 81 | 7.32 | 7.31 -> 7.32 (81) | 0.18 / 6.1 % | 0.95 / 32 % | 0.65 | - | filled 55, no drive 21, backstop 3, pressure 2 |
| c 2 -> 4 g/s | HA | base | 81 | 71 | 4.80 | 4.80 -> 4.80 (71) | 0.16 / 4.1 % | 1.19 / 30 % | 0.63 | - | no drive 81 |
| c 2 -> 4 g/s | HA | 2023a60 | 81 | 69 | 3.64 | 4.60 -> 3.64 (69) | 0.25 / 6.3 % | 1.07 / 27 % | 0.57 | - | filled 77, backstop 39, pressure 17 |
| c 2 -> 4 g/s | HA | new | 81 | 71 | 4.18 | 4.80 -> 4.18 (71) | 0.18 / 4.4 % | 0.80 / 20 % | 0.58 | - | filled 109, backstop 16, pressure 6 |
| c 2 -> 4 g/s | device | base | 81 | 72 | 4.44 | 4.44 -> 4.44 (72) | 0.10 / 2.5 % | 0.64 / 16 % | 0.55 | - | no drive 81 |
| c 2 -> 4 g/s | device | 2023a60 | 81 | 72 | 3.77 | 4.44 -> 3.77 (72) | 0.13 / 3.1 % | 0.59 / 15 % | 0.52 | - | filled 52, pressure 50, backstop 31 |
| c 2 -> 4 g/s | device | new | 81 | 72 | 3.63 | 4.44 -> 3.63 (72) | 0.15 / 3.6 % | 0.59 / 15 % | 0.51 | - | filled 71, pressure 34, backstop 22 |
| d 4 g/s first phase, dry puck | HA | base | 81 | 68 | 10.56 | 10.56 -> 10.56 (68) | 0.23 / 5.9 % | 1.34 / 34 % | 1.35 | - | no drive 81 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 81 | 70 | 8.92 | 10.56 -> 8.62 (68) | 0.26 / 6.4 % | 1.69 / 42 % | 1.07 | - | backstop 54, filled 27 |
| d 4 g/s first phase, dry puck | HA | new | 81 | 69 | 9.71 | 10.56 -> 9.58 (68) | 0.24 / 6.0 % | 1.34 / 34 % | 1.18 | - | filled 63, backstop 18 |
| d 4 g/s first phase, dry puck | device | base | 81 | 69 | 9.57 | 9.57 -> 9.57 (69) | 0.24 / 6.0 % | 1.35 / 34 % | 1.16 | - | no drive 81 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 81 | 69 | 6.40 | 9.57 -> 6.40 (69) | 0.38 / 9.5 % | 2.53 / 63 % | 0.93 | - | backstop 71, filled 10 |
| d 4 g/s first phase, dry puck | device | new | 81 | 69 | 9.32 | 9.57 -> 9.32 (69) | 0.24 / 6.0 % | 1.35 / 34 % | 1.12 | - | filled 39, no drive 27, backstop 15 |
| e 4 g/s, 1-s transition | HA | base | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | HA | new | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | base | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | 2023a60 | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | new | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| f 3 g/s, 2-bar cap | HA | base | 81 | 27 | 5.87 | 5.87 -> 5.87 (27) | 0.08 / 2.8 % | 0.97 / 32 % | 1.31 | -0.17, 0.12, 0.75 | no drive 81 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 81 | 27 | 5.52 | 5.87 -> 5.52 (27) | 0.09 / 2.9 % | 0.98 / 33 % | 1.30 | -0.11, 0.17, 1.20 | cap 47, filled 17, no drive 17 |
| f 3 g/s, 2-bar cap | HA | new | 81 | 27 | 5.71 | 5.87 -> 5.71 (27) | 0.08 / 2.8 % | 0.97 / 32 % | 1.31 | -0.15, 0.14, 0.75 | cap 46, filled 18, no drive 17 |
| f 3 g/s, 2-bar cap | device | base | 81 | 27 | 5.70 | 5.70 -> 5.70 (27) | 0.05 / 1.7 % | 0.69 / 23 % | 1.27 | -0.30, 0.02, 0.20 | no drive 81 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 81 | 27 | 5.37 | 5.70 -> 5.37 (27) | 0.05 / 1.7 % | 0.68 / 23 % | 1.24 | -0.30, 0.02, 0.20 | no drive 70, cap 5, filled 4, cancelled 2 |
| f 3 g/s, 2-bar cap | device | new | 81 | 27 | 5.62 | 5.70 -> 5.62 (27) | 0.05 / 1.7 % | 0.69 / 23 % | 1.26 | -0.30, 0.02, 0.20 | no drive 70, filled 9, cancelled 2 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 81 | 22 | 11.92 | 11.92 -> 11.92 (22) | 0.10 / 2.4 % | 1.30 / 33 % | 2.82 | -0.08, 0.10, 0.30 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 81 | 26 | 7.35 | 11.92 -> 6.94 (22) | 0.11 / 2.7 % | 1.30 / 33 % | 2.26 | -0.07, 0.10, 0.77 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 81 | 27 | 7.72 | 11.92 -> 7.05 (22) | 0.11 / 2.7 % | 1.30 / 33 % | 2.28 | -0.07, 0.10, 0.30 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 81 | 27 | 8.36 | 8.36 -> 8.36 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.25 | -0.19, 0.01, 0.14 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 81 | 27 | 7.17 | 8.36 -> 7.17 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.12 | -0.18, 0.02, 0.14 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 81 | 27 | 7.61 | 8.36 -> 7.61 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.15 | -0.18, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 81 | 81 | 10.04 | 10.04 -> 10.04 (81) | 0.11 / 5.4 % | 0.30 / 15 % | 0.81 | 0.09, 0.11, 0.30 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 81 | 81 | 4.02 | 10.04 -> 4.02 (81) | 0.36 / 18.0 % | 1.20 / 60 % | 0.54 | 0.35, 0.36, 1.20 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 81 | 81 | 4.97 | 10.04 -> 4.97 (81) | 0.22 / 10.9 % | 1.18 / 59 % | 0.55 | 0.21, 0.22, 1.18 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 81 | 81 | 7.52 | 7.52 -> 7.52 (81) | 0.01 / 0.4 % | 0.14 / 7 % | 0.46 | -0.04, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 81 | 81 | 4.85 | 7.52 -> 4.85 (81) | 0.01 / 0.6 % | 0.14 / 7 % | 0.26 | -0.02, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 81 | 81 | 5.53 | 7.52 -> 5.53 (81) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 81 |
| i 100 % for 2 s, then 3 g/s | HA | base | 81 | 77 | 4.33 | 4.33 -> 4.33 (77) | 0.51 / 16.9 % | 2.46 / 82 % | 0.57 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 81 | 78 | 1.74 | 3.99 -> 1.70 (74) | 1.36 / 45.4 % | 4.45 / 148 % | 0.71 | - | backstop 54, filled 27 |
| i 100 % for 2 s, then 3 g/s | HA | new | 81 | 77 | 4.33 | 4.33 -> 4.33 (77) | 0.51 / 16.9 % | 2.46 / 82 % | 0.57 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | device | base | 81 | 75 | 2.64 | 2.64 -> 2.64 (75) | 0.77 / 25.6 % | 3.44 / 115 % | 0.53 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 81 | 78 | 1.27 | 2.25 -> 1.19 (72) | 1.50 / 50.0 % | 4.52 / 151 % | 0.69 | - | backstop 51, filled 30 |
| i 100 % for 2 s, then 3 g/s | device | new | 81 | 75 | 2.64 | 2.64 -> 2.64 (75) | 0.77 / 25.6 % | 3.44 / 115 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | HA | base | 81 | 76 | 1.53 | 1.53 -> 1.53 (76) | 1.05 / 35.0 % | 3.86 / 129 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 81 | 81 | 0.95 | 1.53 -> 0.88 (76) | 1.64 / 54.8 % | 4.50 / 150 % | 0.69 | - | backstop 48, filled 33 |
| j 100 % for 3 s, then 3 g/s | HA | new | 81 | 76 | 1.53 | 1.53 -> 1.53 (76) | 1.05 / 35.0 % | 3.86 / 129 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | device | base | 81 | 80 | 1.19 | 1.19 -> 1.19 (80) | 1.26 / 42.1 % | 4.28 / 143 % | 0.54 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 81 | 81 | 0.67 | 1.19 -> 0.66 (80) | 1.67 / 55.7 % | 4.28 / 143 % | 0.66 | - | backstop 39, filled 37, no drive 5 |
| j 100 % for 3 s, then 3 g/s | device | new | 81 | 80 | 1.19 | 1.19 -> 1.19 (80) | 1.26 / 42.1 % | 4.28 / 143 % | 0.54 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 81 | 49 | 0.97 | 0.97 -> 0.97 (49) | 0.45 / 11.3 % | 2.51 / 63 % | 0.84 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 81 | 55 | 0.84 | 0.97 -> 0.73 (49) | 0.95 / 23.8 % | 3.60 / 90 % | 0.88 | - | backstop 56, filled 23, no drive 2 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new | 81 | 49 | 0.97 | 0.97 -> 0.97 (49) | 0.45 / 11.3 % | 2.51 / 63 % | 0.84 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 81 | 62 | 1.96 | 1.96 -> 1.96 (62) | 0.48 / 12.1 % | 2.50 / 62 % | 0.64 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 81 | 60 | 1.21 | 1.49 -> 1.19 (59) | 0.98 / 24.5 % | 3.59 / 90 % | 0.75 | - | backstop 66, filled 13, no drive 2 |
| k pause, 100 % for 2 s, then 4 g/s | device | new | 81 | 62 | 1.96 | 1.96 -> 1.96 (62) | 0.48 / 12.1 % | 2.50 / 62 % | 0.64 | - | no drive 81 |
| l built-in Allongé | HA | base | 81 | 54 | 1.58 | 1.58 -> 1.58 (54) | 0.42 / 9.2 % | 2.24 / 50 % | 0.51 | - | no drive 81 |
| l built-in Allongé | HA | 2023a60 | 81 | 54 | 0.75 | 1.58 -> 0.75 (54) | 0.78 / 17.2 % | 3.13 / 69 % | 0.56 | - | backstop 56, no drive 14, filled 11 |
| l built-in Allongé | HA | new | 81 | 54 | 1.58 | 1.58 -> 1.58 (54) | 0.42 / 9.2 % | 2.24 / 50 % | 0.51 | - | no drive 81 |
| l built-in Allongé | device | base | 81 | 54 | 1.33 | 1.33 -> 1.33 (54) | 0.42 / 9.4 % | 2.22 / 49 % | 0.51 | - | no drive 81 |
| l built-in Allongé | device | 2023a60 | 81 | 54 | 0.75 | 1.33 -> 0.75 (54) | 0.78 / 17.3 % | 3.12 / 69 % | 0.55 | - | backstop 56, no drive 14, filled 11 |
| l built-in Allongé | device | new | 81 | 54 | 1.33 | 1.33 -> 1.33 (54) | 0.42 / 9.4 % | 2.22 / 49 % | 0.51 | - | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 81 | 63 | 2.80 | 2.80 -> 2.80 (63) | 0.31 / 10.3 % | 1.51 / 50 % | 0.62 | 0.09, 0.31, 1.51 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 81 | 63 | 1.72 | 2.80 -> 1.72 (63) | 0.46 / 15.3 % | 1.69 / 56 % | 0.57 | 0.24, 0.46, 1.69 | phase_end 47, filled 34 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 81 | 63 | 2.11 | 2.80 -> 2.11 (63) | 0.36 / 12.0 % | 1.44 / 48 % | 0.55 | 0.14, 0.36, 1.44 | filled 64, phase_end 17 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 81 | 63 | 1.48 | 1.48 -> 1.48 (63) | 0.47 / 15.6 % | 1.58 / 53 % | 0.53 | 0.25, 0.47, 1.58 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 81 | 63 | 0.91 | 1.48 -> 0.91 (63) | 0.86 / 28.7 % | 2.32 / 77 % | 0.61 | 0.64, 0.86, 2.32 | cancelled 49, pressure 24, filled 7, no drive 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 81 | 63 | 1.01 | 1.48 -> 1.01 (63) | 0.49 / 16.2 % | 1.75 / 58 % | 0.47 | 0.26, 0.49, 1.75 | filled 41, cancelled 30, pressure 9, no drive 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.29 / 9.7 % | 1.65 / 55 % | 1.21 | -0.06, 0.14, 0.69 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 81 | 27 | 0.01 | 0.00 -> 0.01 (27) | 0.26 / 8.6 % | 1.60 / 53 % | 1.20 | -0.07, 0.14, 0.71 | cap 61, filled 20 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.27 / 9.2 % | 1.53 / 51 % | 1.21 | -0.05, 0.14, 0.69 | cap 50, filled 31 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.32 / 10.6 % | 1.67 / 56 % | 1.08 | -0.21, 0.01, 0.05 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 10.9 % | 1.75 / 58 % | 1.07 | -0.21, 0.01, 0.05 | no drive 50, cancelled 20, filled 6, cap 5 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.32 / 10.6 % | 1.66 / 55 % | 1.08 | -0.21, 0.01, 0.05 | no drive 50, cancelled 16, filled 15 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 81 | 79 | 0.11 | 0.11 -> 0.11 (79) | 1.21 / 60.3 % | 2.52 / 126 % | 0.60 | 1.19, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 81 | 81 | 0.14 | 0.11 -> 0.11 (79) | 1.21 / 60.4 % | 2.52 / 126 % | 0.60 | 1.20, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 81 | 79 | 0.11 | 0.11 -> 0.11 (79) | 1.21 / 60.3 % | 2.52 / 126 % | 0.60 | 1.19, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.04 / 2 % | 0.12 | -0.06, 0.00, 0.04 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.03 / 2 % | 0.10 | -0.06, 0.00, 0.03 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.04 / 2 % | 0.12 | -0.06, 0.00, 0.04 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.3 % | 0.07 / 2 % | 0.25 | -0.24, 0.01, 0.07 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.82 | -0.23, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.3 % | 0.07 / 2 % | 0.82 | -0.24, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.82 | -0.23, 0.01, 0.07 | no drive 81 |

### Model error 0 %

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 27 | 18 | 7.20 | 7.20 -> 7.20 (18) | 0.02 / 0.5 % | 0.17 / 4 % | 1.19 | - | no drive 27 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 27 | 18 | 5.06 | 7.20 -> 5.06 (18) | 0.07 / 1.7 % | 0.65 / 16 % | 0.98 | - | filled 19, backstop 5, pressure 3 |
| a 4 g/s after a 3-s pause | HA | new | 27 | 18 | 6.21 | 7.20 -> 6.21 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.05 | - | filled 26, backstop 1 |
| a 4 g/s after a 3-s pause | device | base | 27 | 21 | 6.38 | 6.38 -> 6.38 (21) | 0.04 / 1.1 % | 0.30 / 7 % | 0.97 | - | no drive 27 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 27 | 22 | 5.35 | 6.38 -> 4.86 (21) | 0.06 / 1.4 % | 0.31 / 8 % | 0.78 | - | pressure 14, backstop 8, filled 5 |
| a 4 g/s after a 3-s pause | device | new | 27 | 22 | 5.82 | 6.38 -> 5.37 (21) | 0.05 / 1.3 % | 0.31 / 8 % | 0.83 | - | filled 18, pressure 5, backstop 4 |
| b 3 g/s after a 3-s pause | HA | base | 27 | 27 | 8.14 | 8.14 -> 8.14 (27) | 0.10 / 3.4 % | 0.79 / 26 % | 0.77 | - | no drive 27 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 27 | 22 | 6.82 | 6.84 -> 6.82 (22) | 0.02 / 0.8 % | 0.13 / 4 % | 0.68 | - | filled 20, no drive 6, backstop 1 |
| b 3 g/s after a 3-s pause | HA | new | 27 | 27 | 8.21 | 8.14 -> 8.21 (27) | 0.08 / 2.6 % | 0.35 / 12 % | 0.69 | - | filled 21, no drive 6 |
| b 3 g/s after a 3-s pause | device | base | 27 | 27 | 6.85 | 6.85 -> 6.85 (27) | 0.11 / 3.7 % | 0.70 / 23 % | 0.64 | - | no drive 27 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 27 | 25 | 5.07 | 6.53 -> 5.07 (25) | 0.06 / 2.1 % | 0.27 / 9 % | 0.50 | - | filled 9, no drive 7, pressure 7, backstop 4 |
| b 3 g/s after a 3-s pause | device | new | 27 | 27 | 6.85 | 6.85 -> 6.85 (27) | 0.09 / 3.0 % | 0.24 / 8 % | 0.58 | - | filled 20, no drive 7 |
| c 2 -> 4 g/s | HA | base | 27 | 24 | 5.33 | 5.33 -> 5.33 (24) | 0.09 / 2.3 % | 0.45 / 11 % | 0.63 | - | no drive 27 |
| c 2 -> 4 g/s | HA | 2023a60 | 27 | 23 | 3.75 | 5.03 -> 3.75 (23) | 0.22 / 5.5 % | 1.07 / 27 % | 0.54 | - | filled 26, backstop 14, pressure 5 |
| c 2 -> 4 g/s | HA | new | 27 | 24 | 4.40 | 5.33 -> 4.40 (24) | 0.12 / 2.9 % | 0.56 / 14 % | 0.55 | - | filled 38, backstop 4, pressure 2 |
| c 2 -> 4 g/s | device | base | 27 | 24 | 4.41 | 4.41 -> 4.41 (24) | 0.07 / 1.7 % | 0.57 / 14 % | 0.53 | - | no drive 27 |
| c 2 -> 4 g/s | device | 2023a60 | 27 | 24 | 3.96 | 4.41 -> 3.96 (24) | 0.07 / 1.8 % | 0.34 / 9 % | 0.48 | - | filled 18, pressure 16, backstop 11 |
| c 2 -> 4 g/s | device | new | 27 | 24 | 3.47 | 4.41 -> 3.47 (24) | 0.10 / 2.6 % | 0.57 / 14 % | 0.48 | - | filled 23, pressure 12, backstop 6 |
| d 4 g/s first phase, dry puck | HA | base | 27 | 24 | 9.99 | 9.99 -> 9.99 (24) | 0.02 / 0.5 % | 0.14 / 3 % | 1.20 | - | no drive 27 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 27 | 24 | 7.54 | 9.99 -> 7.54 (24) | 0.05 / 1.3 % | 0.57 / 14 % | 0.89 | - | backstop 18, filled 9 |
| d 4 g/s first phase, dry puck | HA | new | 27 | 24 | 8.89 | 9.99 -> 8.89 (24) | 0.03 / 0.7 % | 0.14 / 4 % | 1.00 | - | filled 27 |
| d 4 g/s first phase, dry puck | device | base | 27 | 24 | 8.71 | 8.71 -> 8.71 (24) | 0.03 / 0.8 % | 0.16 / 4 % | 1.00 | - | no drive 27 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 27 | 24 | 6.11 | 8.71 -> 6.11 (24) | 0.28 / 7.0 % | 2.00 / 50 % | 0.76 | - | backstop 27 |
| d 4 g/s first phase, dry puck | device | new | 27 | 24 | 8.53 | 8.71 -> 8.53 (24) | 0.03 / 0.7 % | 0.16 / 4 % | 0.96 | - | filled 18, no drive 9 |
| e 4 g/s, 1-s transition | HA | base | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | HA | new | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | base | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | 2023a60 | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | new | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| f 3 g/s, 2-bar cap | HA | base | 27 | 9 | 4.36 | 4.36 -> 4.36 (9) | 0.02 / 0.6 % | 0.13 / 4 % | 1.25 | -0.23, 0.09, 0.38 | no drive 27 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 27 | 9 | 4.39 | 4.36 -> 4.39 (9) | 0.02 / 0.7 % | 0.13 / 4 % | 1.24 | -0.18, 0.13, 0.68 | cap 16, no drive 6, filled 5 |
| f 3 g/s, 2-bar cap | HA | new | 27 | 9 | 4.21 | 4.36 -> 4.21 (9) | 0.02 / 0.6 % | 0.13 / 4 % | 1.25 | -0.22, 0.10, 0.38 | cap 16, no drive 6, filled 5 |
| f 3 g/s, 2-bar cap | device | base | 27 | 9 | 4.71 | 4.71 -> 4.71 (9) | 0.01 / 0.3 % | 0.06 / 2 % | 1.24 | -0.32, 0.01, 0.14 | no drive 27 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 27 | 9 | 4.30 | 4.71 -> 4.30 (9) | 0.01 / 0.4 % | 0.06 / 2 % | 1.21 | -0.31, 0.02, 0.14 | no drive 24, filled 2, cap 1 |
| f 3 g/s, 2-bar cap | device | new | 27 | 9 | 4.61 | 4.71 -> 4.61 (9) | 0.01 / 0.3 % | 0.06 / 2 % | 1.23 | -0.32, 0.01, 0.14 | no drive 24, filled 3 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 27 | 9 | 12.12 | 12.12 -> 12.12 (9) | 0.01 / 0.2 % | 0.14 / 3 % | 2.82 | -0.10, 0.10, 0.27 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 27 | 9 | 6.12 | 12.12 -> 6.12 (9) | 0.01 / 0.3 % | 0.17 / 4 % | 2.21 | -0.11, 0.09, 0.35 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 27 | 9 | 6.24 | 12.12 -> 6.24 (9) | 0.01 / 0.3 % | 0.17 / 4 % | 2.22 | -0.10, 0.10, 0.30 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 27 | 9 | 7.15 | 7.15 -> 7.15 (9) | 0.01 / 0.3 % | 0.10 / 2 % | 2.21 | -0.20, 0.01, 0.14 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 27 | 9 | 5.95 | 7.15 -> 5.95 (9) | 0.01 / 0.2 % | 0.10 / 2 % | 2.08 | -0.20, 0.01, 0.14 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 27 | 9 | 6.43 | 7.15 -> 6.43 (9) | 0.01 / 0.2 % | 0.06 / 2 % | 2.11 | -0.20, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 27 | 27 | 10.25 | 10.25 -> 10.25 (27) | 0.11 / 5.4 % | 0.27 / 14 % | 0.82 | 0.09, 0.11, 0.27 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 27 | 27 | 4.04 | 10.25 -> 4.04 (27) | 0.34 / 17.2 % | 1.14 / 57 % | 0.53 | 0.33, 0.34, 1.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 27 | 27 | 5.00 | 10.25 -> 5.00 (27) | 0.20 / 9.8 % | 1.10 / 55 % | 0.54 | 0.19, 0.20, 1.10 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 27 | 27 | 7.54 | 7.54 -> 7.54 (27) | 0.01 / 0.4 % | 0.14 / 7 % | 0.46 | -0.05, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 27 | 27 | 4.86 | 7.54 -> 4.86 (27) | 0.01 / 0.5 % | 0.14 / 7 % | 0.26 | -0.03, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 27 | 27 | 5.55 | 7.54 -> 5.55 (27) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 27 |
| i 100 % for 2 s, then 3 g/s | HA | base | 27 | 27 | 4.23 | 4.23 -> 4.23 (27) | 0.36 / 12.0 % | 2.36 / 79 % | 0.39 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 27 | 27 | 1.91 | 4.23 -> 1.91 (27) | 1.35 / 45.0 % | 4.05 / 135 % | 0.54 | - | backstop 18, filled 9 |
| i 100 % for 2 s, then 3 g/s | HA | new | 27 | 27 | 4.23 | 4.23 -> 4.23 (27) | 0.36 / 12.0 % | 2.36 / 79 % | 0.39 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | device | base | 27 | 27 | 2.76 | 2.76 -> 2.76 (27) | 0.66 / 21.9 % | 2.94 / 98 % | 0.34 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 27 | 27 | 1.40 | 2.76 -> 1.40 (27) | 1.47 / 49.1 % | 4.11 / 137 % | 0.51 | - | backstop 18, filled 9 |
| i 100 % for 2 s, then 3 g/s | device | new | 27 | 27 | 2.76 | 2.76 -> 2.76 (27) | 0.66 / 21.9 % | 2.94 / 98 % | 0.34 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | HA | base | 27 | 27 | 1.59 | 1.59 -> 1.59 (27) | 0.97 / 32.4 % | 3.84 / 128 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 27 | 27 | 0.93 | 1.59 -> 0.93 (27) | 1.62 / 53.9 % | 4.06 / 135 % | 0.52 | - | backstop 17, filled 10 |
| j 100 % for 3 s, then 3 g/s | HA | new | 27 | 27 | 1.59 | 1.59 -> 1.59 (27) | 0.97 / 32.4 % | 3.84 / 128 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | device | base | 27 | 27 | 0.95 | 0.95 -> 0.95 (27) | 1.19 / 39.8 % | 4.09 / 136 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 27 | 27 | 0.67 | 0.95 -> 0.67 (27) | 1.63 / 54.3 % | 4.09 / 136 % | 0.47 | - | backstop 13, filled 11, no drive 3 |
| j 100 % for 3 s, then 3 g/s | device | new | 27 | 27 | 0.95 | 0.95 -> 0.95 (27) | 1.19 / 39.8 % | 4.09 / 136 % | 0.35 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 27 | 17 | 1.22 | 1.22 -> 1.22 (17) | 0.39 / 9.7 % | 2.49 / 62 % | 0.72 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 27 | 18 | 0.75 | 1.22 -> 0.71 (17) | 0.96 / 23.9 % | 3.48 / 87 % | 0.79 | - | backstop 21, filled 6 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new | 27 | 17 | 1.22 | 1.22 -> 1.22 (17) | 0.39 / 9.7 % | 2.49 / 62 % | 0.72 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 27 | 21 | 1.96 | 1.96 -> 1.96 (21) | 0.43 / 10.7 % | 2.48 / 62 % | 0.53 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 27 | 20 | 1.23 | 1.51 -> 1.23 (20) | 0.97 / 24.2 % | 3.43 / 86 % | 0.66 | - | backstop 23, filled 4 |
| k pause, 100 % for 2 s, then 4 g/s | device | new | 27 | 21 | 1.96 | 1.96 -> 1.96 (21) | 0.43 / 10.7 % | 2.48 / 62 % | 0.53 | - | no drive 27 |
| l built-in Allongé | HA | base | 27 | 18 | 0.83 | 0.83 -> 0.83 (18) | 0.30 / 6.6 % | 1.73 / 38 % | 0.40 | - | no drive 27 |
| l built-in Allongé | HA | 2023a60 | 27 | 18 | 0.75 | 0.83 -> 0.75 (18) | 0.76 / 16.9 % | 3.07 / 68 % | 0.45 | - | backstop 23, filled 2, no drive 2 |
| l built-in Allongé | HA | new | 27 | 18 | 0.83 | 0.83 -> 0.83 (18) | 0.30 / 6.6 % | 1.73 / 38 % | 0.40 | - | no drive 27 |
| l built-in Allongé | device | base | 27 | 18 | 0.79 | 0.79 -> 0.79 (18) | 0.32 / 7.2 % | 1.74 / 39 % | 0.39 | - | no drive 27 |
| l built-in Allongé | device | 2023a60 | 27 | 18 | 0.74 | 0.79 -> 0.74 (18) | 0.76 / 17.0 % | 3.06 / 68 % | 0.46 | - | backstop 23, filled 2, no drive 2 |
| l built-in Allongé | device | new | 27 | 18 | 0.79 | 0.79 -> 0.79 (18) | 0.32 / 7.2 % | 1.74 / 39 % | 0.39 | - | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 27 | 21 | 3.13 | 3.13 -> 3.13 (21) | 0.30 / 10.0 % | 1.51 / 50 % | 0.65 | 0.08, 0.30, 1.51 | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 27 | 21 | 1.69 | 3.13 -> 1.69 (21) | 0.42 / 14.1 % | 1.60 / 53 % | 0.56 | 0.20, 0.42, 1.60 | phase_end 16, filled 11 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 27 | 21 | 2.36 | 3.13 -> 2.36 (21) | 0.32 / 10.7 % | 1.44 / 48 % | 0.53 | 0.10, 0.32, 1.44 | filled 23, phase_end 4 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 27 | 21 | 1.60 | 1.60 -> 1.60 (21) | 0.43 / 14.5 % | 1.28 / 43 % | 0.54 | 0.21, 0.43, 1.28 | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 27 | 21 | 0.91 | 1.60 -> 0.91 (21) | 0.86 / 28.8 % | 2.28 / 76 % | 0.61 | 0.64, 0.86, 2.28 | cancelled 17, pressure 7, filled 3 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 27 | 21 | 0.98 | 1.60 -> 0.98 (21) | 0.46 / 15.4 % | 1.34 / 45 % | 0.46 | 0.24, 0.46, 1.34 | filled 14, cancelled 11, pressure 2 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.31 / 10.2 % | 1.15 / 38 % | 1.16 | -0.10, 0.10, 0.50 | no drive 27 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.26 / 8.7 % | 1.11 / 37 % | 1.15 | -0.10, 0.10, 0.49 | cap 21, filled 6 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.28 / 9.3 % | 1.02 / 34 % | 1.15 | -0.11, 0.10, 0.49 | cap 16, filled 11 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.30 / 10.0 % | 1.04 / 35 % | 1.05 | -0.21, 0.01, 0.05 | no drive 27 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.31 / 10.2 % | 1.05 / 35 % | 1.03 | -0.21, 0.01, 0.05 | no drive 17, cancelled 6, filled 3, cap 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.30 / 10.1 % | 1.04 / 35 % | 1.04 | -0.21, 0.01, 0.05 | no drive 17, cancelled 6, filled 4 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.3 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.4 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.3 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.04 / 2 % | 0.13 | -0.07, 0.00, 0.04 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.03 / 2 % | 0.11 | -0.06, 0.00, 0.03 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.04 / 2 % | 0.13 | -0.07, 0.00, 0.04 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.3 % | 0.07 / 2 % | 0.25 | -0.24, 0.01, 0.07 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.06 / 2 % | 0.82 | -0.23, 0.01, 0.06 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.3 % | 0.06 / 2 % | 0.82 | -0.24, 0.01, 0.06 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.06 / 2 % | 0.82 | -0.23, 0.01, 0.06 | no drive 27 |

### Puck low (R = 0.35 bar per g/s), model error 0 %

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 9 | 9 | 4.37 | 4.37 -> 4.37 (9) | 0.04 / 0.9 % | 0.17 / 4 % | 0.57 | - | no drive 9 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 9 | 9 | 2.90 | 4.37 -> 2.90 (9) | 0.18 / 4.4 % | 0.65 / 16 % | 0.42 | - | filled 6, pressure 3 |
| a 4 g/s after a 3-s pause | HA | new | 9 | 9 | 3.67 | 4.37 -> 3.67 (9) | 0.06 / 1.4 % | 0.17 / 4 % | 0.48 | - | filled 9 |
| a 4 g/s after a 3-s pause | device | base | 9 | 9 | 4.46 | 4.46 -> 4.46 (9) | 0.02 / 0.5 % | 0.07 / 2 % | 0.57 | - | no drive 9 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 9 | 9 | 3.59 | 4.46 -> 3.59 (9) | 0.05 / 1.3 % | 0.11 / 3 % | 0.46 | - | pressure 6, filled 3 |
| a 4 g/s after a 3-s pause | device | new | 9 | 9 | 3.90 | 4.46 -> 3.90 (9) | 0.04 / 1.0 % | 0.11 / 3 % | 0.48 | - | filled 7, pressure 2 |
| b 3 g/s after a 3-s pause | HA | base | 9 | 9 | 4.20 | 4.20 -> 4.20 (9) | 0.04 / 1.4 % | 0.13 / 4 % | 0.40 | - | no drive 9 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 9 | 9 | 3.82 | 4.20 -> 3.82 (9) | 0.04 / 1.3 % | 0.13 / 4 % | 0.36 | - | no drive 6, filled 3 |
| b 3 g/s after a 3-s pause | HA | new | 9 | 9 | 4.05 | 4.20 -> 4.05 (9) | 0.05 / 1.5 % | 0.13 / 4 % | 0.38 | - | no drive 6, filled 3 |
| b 3 g/s after a 3-s pause | device | base | 9 | 9 | 4.37 | 4.37 -> 4.37 (9) | 0.04 / 1.4 % | 0.11 / 4 % | 0.40 | - | no drive 9 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 9 | 9 | 4.10 | 4.37 -> 4.10 (9) | 0.04 / 1.3 % | 0.11 / 4 % | 0.37 | - | no drive 7, filled 2 |
| b 3 g/s after a 3-s pause | device | new | 9 | 9 | 4.26 | 4.37 -> 4.26 (9) | 0.05 / 1.8 % | 0.13 / 4 % | 0.39 | - | no drive 7, filled 2 |
| c 2 -> 4 g/s | HA | base | 9 | 9 | 4.03 | 4.03 -> 4.03 (9) | 0.03 / 0.7 % | 0.26 / 6 % | 0.44 | - | no drive 9 |
| c 2 -> 4 g/s | HA | 2023a60 | 9 | 9 | 1.67 | 4.03 -> 1.67 (9) | 0.48 / 12.0 % | 1.07 / 27 % | 0.31 | - | pressure 5, filled 4 |
| c 2 -> 4 g/s | HA | new | 9 | 9 | 1.99 | 4.03 -> 1.99 (9) | 0.12 / 3.0 % | 0.29 / 7 % | 0.27 | - | filled 7, pressure 2 |
| c 2 -> 4 g/s | device | base | 9 | 9 | 3.36 | 3.36 -> 3.36 (9) | 0.05 / 1.2 % | 0.21 / 5 % | 0.39 | - | no drive 9 |
| c 2 -> 4 g/s | device | 2023a60 | 9 | 9 | 2.17 | 3.36 -> 2.17 (9) | 0.10 / 2.6 % | 0.21 / 5 % | 0.28 | - | pressure 9 |
| c 2 -> 4 g/s | device | new | 9 | 9 | 2.18 | 3.36 -> 2.18 (9) | 0.10 / 2.6 % | 0.21 / 5 % | 0.28 | - | pressure 8, filled 1 |
| d 4 g/s first phase, dry puck | HA | base | 9 | 9 | 6.17 | 6.17 -> 6.17 (9) | 0.01 / 0.3 % | 0.05 / 1 % | 0.84 | - | no drive 9 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 9 | 9 | 3.53 | 6.17 -> 3.53 (9) | 0.12 / 3.0 % | 0.57 / 14 % | 0.53 | - | backstop 6, filled 3 |
| d 4 g/s first phase, dry puck | HA | new | 9 | 9 | 4.98 | 6.17 -> 4.98 (9) | 0.03 / 0.8 % | 0.09 / 2 % | 0.63 | - | filled 9 |
| d 4 g/s first phase, dry puck | device | base | 9 | 9 | 5.12 | 5.12 -> 5.12 (9) | 0.05 / 1.3 % | 0.16 / 4 % | 0.66 | - | no drive 9 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 9 | 9 | 2.69 | 5.12 -> 2.69 (9) | 0.80 / 20.0 % | 2.00 / 50 % | 0.50 | - | backstop 9 |
| d 4 g/s first phase, dry puck | device | new | 9 | 9 | 4.92 | 5.12 -> 4.92 (9) | 0.04 / 1.0 % | 0.16 / 4 % | 0.62 | - | filled 6, no drive 3 |
| e 4 g/s, 1-s transition | HA | base | 9 | 9 | 5.00 | 5.00 -> 5.00 (9) | 0.05 / 1.2 % | 0.17 / 4 % | 0.71 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 9 | 9 | 5.00 | 5.00 -> 5.00 (9) | 0.05 / 1.2 % | 0.17 / 4 % | 0.71 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | new | 9 | 9 | 5.00 | 5.00 -> 5.00 (9) | 0.05 / 1.2 % | 0.17 / 4 % | 0.71 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | base | 9 | 9 | 5.09 | 5.09 -> 5.09 (9) | 0.05 / 1.1 % | 0.09 / 2 % | 0.70 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | 2023a60 | 9 | 9 | 5.09 | 5.09 -> 5.09 (9) | 0.05 / 1.1 % | 0.09 / 2 % | 0.70 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | new | 9 | 9 | 5.09 | 5.09 -> 5.09 (9) | 0.05 / 1.1 % | 0.09 / 2 % | 0.70 | - | no drive 9 |
| f 3 g/s, 2-bar cap | HA | base | 9 | 9 | 4.36 | 4.36 -> 4.36 (9) | 0.05 / 1.7 % | 0.13 / 4 % | 0.41 | -0.93, 0.00, -0.90 | no drive 9 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 9 | 9 | 4.39 | 4.36 -> 4.39 (9) | 0.06 / 2.0 % | 0.13 / 4 % | 0.39 | -0.91, 0.00, -0.79 | no drive 6, filled 3 |
| f 3 g/s, 2-bar cap | HA | new | 9 | 9 | 4.21 | 4.36 -> 4.21 (9) | 0.05 / 1.8 % | 0.13 / 4 % | 0.39 | -0.93, 0.00, -0.90 | no drive 6, filled 3 |
| f 3 g/s, 2-bar cap | device | base | 9 | 9 | 4.71 | 4.71 -> 4.71 (9) | 0.03 / 1.0 % | 0.06 / 2 % | 0.42 | -0.94, 0.00, -0.93 | no drive 9 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 9 | 9 | 4.30 | 4.71 -> 4.30 (9) | 0.04 / 1.2 % | 0.06 / 2 % | 0.38 | -0.93, 0.00, -0.88 | no drive 7, filled 2 |
| f 3 g/s, 2-bar cap | device | new | 9 | 9 | 4.61 | 4.71 -> 4.61 (9) | 0.03 / 1.0 % | 0.06 / 2 % | 0.41 | -0.94, 0.00, -0.93 | no drive 7, filled 2 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 9 | 9 | 12.12 | 12.12 -> 12.12 (9) | 0.02 / 0.5 % | 0.14 / 3 % | 2.10 | -0.60, 0.00, -0.54 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 9 | 9 | 6.12 | 12.12 -> 6.12 (9) | 0.03 / 0.8 % | 0.17 / 4 % | 0.87 | -0.59, 0.00, -0.54 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 9 | 9 | 6.24 | 12.12 -> 6.24 (9) | 0.03 / 0.8 % | 0.17 / 4 % | 0.89 | -0.59, 0.00, -0.54 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 9 | 9 | 7.15 | 7.15 -> 7.15 (9) | 0.04 / 1.0 % | 0.10 / 2 % | 1.07 | -0.59, 0.00, -0.56 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 9 | 9 | 5.95 | 7.15 -> 5.95 (9) | 0.03 / 0.7 % | 0.10 / 2 % | 0.85 | -0.59, 0.00, -0.57 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 9 | 9 | 6.43 | 7.15 -> 6.43 (9) | 0.02 / 0.6 % | 0.06 / 2 % | 0.90 | -0.59, 0.00, -0.58 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 9 | 9 | 13.19 | 13.19 -> 13.19 (9) | 0.01 / 0.7 % | 0.11 / 6 % | 1.06 | -0.03, 0.01, 0.11 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 9 | 9 | 6.51 | 13.19 -> 6.51 (9) | 0.04 / 2.0 % | 0.14 / 7 % | 0.60 | 0.01, 0.04, 0.14 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 9 | 9 | 7.27 | 13.19 -> 7.27 (9) | 0.03 / 1.4 % | 0.11 / 6 % | 0.59 | 0.00, 0.03, 0.11 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 9 | 9 | 10.73 | 10.73 -> 10.73 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.71 | -0.09, 0.00, -0.07 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 9 | 9 | 8.17 | 10.73 -> 8.17 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.41 | -0.07, 0.00, -0.06 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 9 | 9 | 8.37 | 10.73 -> 8.37 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.44 | -0.07, 0.00, -0.06 | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | base | 9 | 9 | 0.69 | 0.69 -> 0.69 (9) | 0.88 / 29.2 % | 2.36 / 79 % | 0.23 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 0.60 | 0.69 -> 0.60 (9) | 2.71 / 90.2 % | 4.05 / 135 % | 0.66 | - | filled 6, backstop 3 |
| i 100 % for 2 s, then 3 g/s | HA | new | 9 | 9 | 0.69 | 0.69 -> 0.69 (9) | 0.88 / 29.2 % | 2.36 / 79 % | 0.23 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | base | 9 | 9 | 0.27 | 0.27 -> 0.27 (9) | 1.49 / 49.7 % | 2.94 / 98 % | 0.29 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 9 | 9 | 0.25 | 0.27 -> 0.25 (9) | 2.84 / 94.8 % | 4.11 / 137 % | 0.66 | - | filled 6, backstop 3 |
| i 100 % for 2 s, then 3 g/s | device | new | 9 | 9 | 0.27 | 0.27 -> 0.27 (9) | 1.49 / 49.7 % | 2.94 / 98 % | 0.29 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 2.13 / 70.9 % | 3.84 / 128 % | 0.41 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 2.99 / 99.6 % | 4.06 / 135 % | 0.70 | - | filled 7, backstop 2 |
| j 100 % for 3 s, then 3 g/s | HA | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 2.13 / 70.9 % | 3.84 / 128 % | 0.41 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | base | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 2.52 / 84.1 % | 4.09 / 136 % | 0.48 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 2.93 / 97.6 % | 4.09 / 136 % | 0.63 | - | filled 6, no drive 3 |
| j 100 % for 3 s, then 3 g/s | device | new | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 2.52 / 84.1 % | 4.09 / 136 % | 0.48 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 9 | 9 | 0.20 | 0.20 -> 0.20 (9) | 1.08 / 26.9 % | 2.49 / 62 % | 0.28 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 9 | 9 | 0.20 | 0.20 -> 0.20 (9) | 2.18 / 54.5 % | 3.48 / 87 % | 0.67 | - | backstop 6, filled 3 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new | 9 | 9 | 0.20 | 0.20 -> 0.20 (9) | 1.08 / 26.9 % | 2.49 / 62 % | 0.28 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 9 | 9 | 0.21 | 0.21 -> 0.21 (9) | 1.09 / 27.2 % | 2.48 / 62 % | 0.27 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 9 | 9 | 0.21 | 0.21 -> 0.21 (9) | 2.14 / 53.5 % | 3.43 / 86 % | 0.62 | - | backstop 5, filled 4 |
| k pause, 100 % for 2 s, then 4 g/s | device | new | 9 | 9 | 0.21 | 0.21 -> 0.21 (9) | 1.09 / 27.2 % | 2.48 / 62 % | 0.27 | - | no drive 9 |
| l built-in Allongé | HA | base | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 0.83 / 18.6 % | 1.73 / 38 % | 0.12 | - | no drive 9 |
| l built-in Allongé | HA | 2023a60 | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 1.82 / 40.5 % | 3.07 / 68 % | 0.25 | - | backstop 7, filled 2 |
| l built-in Allongé | HA | new | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 0.83 / 18.6 % | 1.73 / 38 % | 0.12 | - | no drive 9 |
| l built-in Allongé | device | base | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 0.90 / 20.1 % | 1.74 / 39 % | 0.11 | - | no drive 9 |
| l built-in Allongé | device | 2023a60 | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 1.83 / 40.6 % | 3.06 / 68 % | 0.25 | - | backstop 7, filled 2 |
| l built-in Allongé | device | new | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 0.90 / 20.1 % | 1.74 / 39 % | 0.11 | - | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 9 | 3 | 6.69 | 6.69 -> 6.69 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.90 | -0.67, 0.00, -0.29 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 9 | 3 | 4.78 | 6.69 -> 4.78 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.82 | -0.67, 0.00, -0.29 | filled 5, phase_end 4 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 9 | 3 | 5.96 | 6.69 -> 5.96 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.67, 0.00, -0.29 | filled 9 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 9 | 3 | 4.98 | 4.98 -> 4.98 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.95 | -0.67, 0.00, -0.29 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 9 | 3 | 3.76 | 4.98 -> 3.76 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.80 | -0.67, 0.00, -0.29 | pressure 6, filled 3 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 9 | 3 | 3.84 | 4.98 -> 3.84 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.81 | -0.67, 0.00, -0.29 | filled 7, pressure 2 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.92 / 30.6 % | 1.15 / 38 % | 0.29 | -0.61, 0.00, -0.54 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.79 / 26.2 % | 1.11 / 37 % | 0.26 | -0.62, 0.00, -0.54 | filled 5, cap 4 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.83 / 27.8 % | 1.02 / 34 % | 0.28 | -0.61, 0.00, -0.56 | filled 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.90 / 30.1 % | 1.04 / 35 % | 0.28 | -0.61, 0.00, -0.58 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.92 / 30.7 % | 1.05 / 35 % | 0.27 | -0.61, 0.00, -0.58 | cancelled 6, filled 3 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 9 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.91 / 30.2 % | 1.04 / 35 % | 0.28 | -0.61, 0.00, -0.58 | cancelled 5, filled 4 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 9 | 9 | 0.24 | 0.24 -> 0.24 (9) | 0.19 / 9.5 % | 0.53 / 27 % | 0.31 | 0.16, 0.19, 0.53 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 9 | 9 | 0.24 | 0.24 -> 0.24 (9) | 0.20 / 9.8 % | 0.53 / 27 % | 0.31 | 0.17, 0.20, 0.53 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 9 | 9 | 0.24 | 0.24 -> 0.24 (9) | 0.19 / 9.5 % | 0.53 / 27 % | 0.31 | 0.16, 0.19, 0.53 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.08 | -0.06, 0.00, -0.05 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.08 | -0.06, 0.00, -0.05 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.08 | -0.06, 0.00, -0.05 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 9 | 2 | 1.57 | 1.57 -> 1.57 (2) | 0.00 / 0.0 % | 0.00 / 0 % | 0.74 | -0.68, 0.00, -0.29 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 9 | 2 | 1.57 | 1.57 -> 1.57 (2) | 0.00 / 0.0 % | 0.00 / 0 % | 0.74 | -0.68, 0.00, -0.29 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 9 | 2 | 1.57 | 1.57 -> 1.57 (2) | 0.00 / 0.0 % | 0.00 / 0 % | 0.74 | -0.68, 0.00, -0.29 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.67 | -0.67, 0.00, -0.29 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.67 | -0.67, 0.00, -0.29 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.67 | -0.67, 0.00, -0.29 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.12 | -0.72, 0.00, -0.32 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.12 | -0.72, 0.00, -0.32 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.12 | -0.72, 0.00, -0.32 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.97 | -0.67, 0.00, -0.29 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.97 | -0.67, 0.00, -0.29 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 9 | 3 | 0.01 | 0.01 -> 0.01 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 0.97 | -0.67, 0.00, -0.29 | no drive 9 |

### Puck mid (R = 0.9 bar per g/s), model error 0 %

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 9 | 9 | 10.03 | 10.03 -> 10.03 (9) | 0.02 / 0.6 % | 0.13 / 3 % | 1.04 | - | no drive 9 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 9 | 9 | 7.22 | 10.03 -> 7.22 (9) | 0.03 / 0.8 % | 0.17 / 4 % | 0.75 | - | filled 5, backstop 4 |
| a 4 g/s after a 3-s pause | HA | new | 9 | 9 | 8.74 | 10.03 -> 8.74 (9) | 0.02 / 0.4 % | 0.13 / 3 % | 0.85 | - | filled 9 |
| a 4 g/s after a 3-s pause | device | base | 9 | 9 | 6.27 | 6.27 -> 6.27 (9) | 0.11 / 2.7 % | 0.30 / 7 % | 0.83 | - | no drive 9 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 9 | 9 | 4.30 | 6.27 -> 4.30 (9) | 0.11 / 2.9 % | 0.31 / 8 % | 0.63 | - | pressure 8, backstop 1 |
| a 4 g/s after a 3-s pause | device | new | 9 | 9 | 4.94 | 6.27 -> 4.94 (9) | 0.11 / 2.8 % | 0.31 / 8 % | 0.67 | - | filled 5, pressure 3, backstop 1 |
| b 3 g/s after a 3-s pause | HA | base | 9 | 9 | 7.02 | 7.02 -> 7.02 (9) | 0.21 / 6.9 % | 0.79 / 26 % | 0.71 | - | no drive 9 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 9 | 9 | 6.81 | 7.02 -> 6.81 (9) | 0.03 / 1.0 % | 0.12 / 4 % | 0.51 | - | filled 9 |
| b 3 g/s after a 3-s pause | HA | new | 9 | 9 | 8.15 | 7.02 -> 8.15 (9) | 0.05 / 1.7 % | 0.14 / 5 % | 0.60 | - | filled 9 |
| b 3 g/s after a 3-s pause | device | base | 9 | 9 | 5.97 | 5.97 -> 5.97 (9) | 0.09 / 3.1 % | 0.23 / 8 % | 0.58 | - | no drive 9 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 9 | 9 | 3.63 | 5.97 -> 3.63 (9) | 0.11 / 3.7 % | 0.27 / 9 % | 0.40 | - | pressure 6, filled 3 |
| b 3 g/s after a 3-s pause | device | new | 9 | 9 | 5.10 | 5.97 -> 5.10 (9) | 0.12 / 3.9 % | 0.24 / 8 % | 0.48 | - | filled 9 |
| c 2 -> 4 g/s | HA | base | 9 | 9 | 4.27 | 4.27 -> 4.27 (9) | 0.24 / 6.1 % | 0.45 / 11 % | 0.52 | - | no drive 9 |
| c 2 -> 4 g/s | HA | 2023a60 | 9 | 9 | 2.69 | 4.27 -> 2.69 (9) | 0.18 / 4.4 % | 0.37 / 9 % | 0.39 | - | filled 13, backstop 5 |
| c 2 -> 4 g/s | HA | new | 9 | 9 | 3.64 | 4.27 -> 3.64 (9) | 0.23 / 5.8 % | 0.56 / 14 % | 0.47 | - | filled 17, backstop 1 |
| c 2 -> 4 g/s | device | base | 9 | 9 | 4.30 | 4.30 -> 4.30 (9) | 0.15 / 3.8 % | 0.57 / 14 % | 0.50 | - | no drive 9 |
| c 2 -> 4 g/s | device | 2023a60 | 9 | 9 | 2.88 | 4.30 -> 2.88 (9) | 0.12 / 2.9 % | 0.34 / 9 % | 0.37 | - | filled 9, pressure 7, backstop 2 |
| c 2 -> 4 g/s | device | new | 9 | 9 | 3.00 | 4.30 -> 3.00 (9) | 0.21 / 5.3 % | 0.57 / 14 % | 0.43 | - | filled 13, pressure 4, backstop 1 |
| d 4 g/s first phase, dry puck | HA | base | 9 | 9 | 9.31 | 9.31 -> 9.31 (9) | 0.05 / 1.3 % | 0.14 / 3 % | 1.10 | - | no drive 9 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 9 | 9 | 6.92 | 9.31 -> 6.92 (9) | 0.04 / 1.1 % | 0.13 / 3 % | 0.78 | - | backstop 6, filled 3 |
| d 4 g/s first phase, dry puck | HA | new | 9 | 9 | 8.21 | 9.31 -> 8.21 (9) | 0.05 / 1.3 % | 0.14 / 4 % | 0.90 | - | filled 9 |
| d 4 g/s first phase, dry puck | device | base | 9 | 9 | 7.81 | 7.81 -> 7.81 (9) | 0.04 / 1.0 % | 0.13 / 3 % | 0.90 | - | no drive 9 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 9 | 9 | 4.43 | 7.81 -> 4.43 (9) | 0.04 / 1.0 % | 0.14 / 4 % | 0.61 | - | backstop 9 |
| d 4 g/s first phase, dry puck | device | new | 9 | 9 | 7.60 | 7.81 -> 7.60 (9) | 0.04 / 1.0 % | 0.09 / 2 % | 0.86 | - | filled 6, no drive 3 |
| e 4 g/s, 1-s transition | HA | base | 9 | 9 | 10.63 | 10.63 -> 10.63 (9) | 0.02 / 0.5 % | 0.14 / 3 % | 1.17 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 9 | 9 | 10.63 | 10.63 -> 10.63 (9) | 0.02 / 0.5 % | 0.14 / 3 % | 1.17 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | new | 9 | 9 | 10.63 | 10.63 -> 10.63 (9) | 0.02 / 0.5 % | 0.14 / 3 % | 1.17 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | base | 9 | 9 | 6.88 | 6.88 -> 6.88 (9) | 0.11 / 2.7 % | 0.29 / 7 % | 0.96 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | 2023a60 | 9 | 9 | 6.88 | 6.88 -> 6.88 (9) | 0.11 / 2.7 % | 0.29 / 7 % | 0.96 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | new | 9 | 9 | 6.88 | 6.88 -> 6.88 (9) | 0.11 / 2.7 % | 0.29 / 7 % | 0.96 | - | no drive 9 |
| f 3 g/s, 2-bar cap | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.20 | 0.02, 0.04, 0.17 | no drive 9 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.21 | 0.17, 0.18, 0.68 | cap 7, filled 2 |
| f 3 g/s, 2-bar cap | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.23 | 0.05, 0.07, 0.17 | cap 7, filled 2 |
| f 3 g/s, 2-bar cap | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.21 | -0.06, 0.00, -0.03 | no drive 9 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.16 | -0.04, 0.00, -0.02 | no drive 8, cap 1 |
| f 3 g/s, 2-bar cap | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.20 | -0.06, 0.00, -0.03 | no drive 8, filled 1 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.93 | 0.09, 0.09, 0.12 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.38 | 0.04, 0.05, 0.14 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.40 | 0.08, 0.08, 0.14 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.39 | -0.05, 0.00, -0.04 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.25 | -0.04, 0.00, -0.03 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.27 | -0.05, 0.00, -0.04 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 9 | 9 | 11.14 | 11.14 -> 11.14 (9) | 0.09 / 4.3 % | 0.12 / 6 % | 0.79 | 0.09, 0.09, 0.12 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 9 | 9 | 1.95 | 11.14 -> 1.95 (9) | 0.58 / 29.2 % | 1.14 / 57 % | 0.49 | 0.58, 0.58, 1.14 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 9 | 9 | 3.79 | 11.14 -> 3.79 (9) | 0.33 / 16.7 % | 1.10 / 55 % | 0.50 | 0.33, 0.33, 1.10 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 9 | 9 | 7.77 | 7.77 -> 7.77 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.43 | -0.07, 0.00, -0.06 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 9 | 9 | 4.07 | 7.77 -> 4.07 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.21 | -0.04, 0.00, -0.03 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 9 | 9 | 5.04 | 7.77 -> 5.04 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.24 | -0.05, 0.00, -0.03 | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | base | 9 | 9 | 2.24 | 2.24 -> 2.24 (9) | 0.14 / 4.8 % | 0.56 / 19 % | 0.26 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 1.41 | 2.24 -> 1.41 (9) | 1.28 / 42.7 % | 2.14 / 71 % | 0.53 | - | backstop 6, filled 3 |
| i 100 % for 2 s, then 3 g/s | HA | new | 9 | 9 | 2.24 | 2.24 -> 2.24 (9) | 0.14 / 4.8 % | 0.56 / 19 % | 0.26 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | base | 9 | 9 | 1.23 | 1.23 -> 1.23 (9) | 0.39 / 13.0 % | 0.95 / 32 % | 0.22 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 9 | 9 | 0.99 | 1.23 -> 0.99 (9) | 1.44 / 48.0 % | 2.21 / 74 % | 0.51 | - | backstop 6, filled 3 |
| i 100 % for 2 s, then 3 g/s | device | new | 9 | 9 | 1.23 | 1.23 -> 1.23 (9) | 0.39 / 13.0 % | 0.95 / 32 % | 0.22 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | base | 9 | 9 | 0.51 | 0.51 -> 0.51 (9) | 0.72 / 24.1 % | 1.58 / 53 % | 0.26 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 0.47 | 0.51 -> 0.47 (9) | 1.64 / 54.6 % | 2.23 / 74 % | 0.57 | - | backstop 6, filled 3 |
| j 100 % for 3 s, then 3 g/s | HA | new | 9 | 9 | 0.51 | 0.51 -> 0.51 (9) | 0.72 / 24.1 % | 1.58 / 53 % | 0.26 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | base | 9 | 9 | 0.21 | 0.21 -> 0.21 (9) | 1.01 / 33.5 % | 1.81 / 60 % | 0.31 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 9 | 9 | 0.20 | 0.21 -> 0.20 (9) | 1.68 / 56.2 % | 2.19 / 73 % | 0.54 | - | filled 5, backstop 4 |
| j 100 % for 3 s, then 3 g/s | device | new | 9 | 9 | 0.21 | 0.21 -> 0.21 (9) | 1.01 / 33.5 % | 1.81 / 60 % | 0.31 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 9 | 8 | 2.37 | 2.37 -> 2.37 (8) | 0.09 / 2.2 % | 0.43 / 11 % | 0.40 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 9 | 9 | 1.30 | 2.37 -> 1.29 (8) | 0.69 / 17.2 % | 1.42 / 36 % | 0.45 | - | backstop 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new | 9 | 8 | 2.37 | 2.37 -> 2.37 (8) | 0.09 / 2.2 % | 0.43 / 11 % | 0.40 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 9 | 9 | 1.53 | 1.53 -> 1.53 (9) | 0.20 / 4.9 % | 0.48 / 12 % | 0.28 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 9 | 9 | 1.32 | 1.53 -> 1.32 (9) | 0.77 / 19.2 % | 1.42 / 36 % | 0.43 | - | backstop 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | new | 9 | 9 | 1.53 | 1.53 -> 1.53 (9) | 0.20 / 4.9 % | 0.48 / 12 % | 0.28 | - | no drive 9 |
| l built-in Allongé | HA | base | 9 | 9 | 1.48 | 1.48 -> 1.48 (9) | 0.05 / 1.1 % | 0.10 / 2 % | 0.13 | - | no drive 9 |
| l built-in Allongé | HA | 2023a60 | 9 | 9 | 1.31 | 1.48 -> 1.31 (9) | 0.46 / 10.3 % | 0.96 / 21 % | 0.18 | - | backstop 9 |
| l built-in Allongé | HA | new | 9 | 9 | 1.48 | 1.48 -> 1.48 (9) | 0.05 / 1.1 % | 0.10 / 2 % | 0.13 | - | no drive 9 |
| l built-in Allongé | device | base | 9 | 9 | 1.40 | 1.40 -> 1.40 (9) | 0.07 / 1.6 % | 0.13 / 3 % | 0.13 | - | no drive 9 |
| l built-in Allongé | device | 2023a60 | 9 | 9 | 1.30 | 1.40 -> 1.30 (9) | 0.47 / 10.4 % | 0.96 / 21 % | 0.19 | - | backstop 9 |
| l built-in Allongé | device | new | 9 | 9 | 1.40 | 1.40 -> 1.40 (9) | 0.07 / 1.6 % | 0.13 / 3 % | 0.13 | - | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 9 | 9 | 4.08 | 4.08 -> 4.08 (9) | 0.15 / 4.8 % | 0.22 / 7 % | 0.65 | 0.15, 0.15, 0.22 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 9 | 9 | 2.07 | 4.08 -> 2.07 (9) | 0.37 / 12.5 % | 0.85 / 28 % | 0.42 | 0.37, 0.37, 0.85 | phase_end 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 9 | 9 | 2.92 | 4.08 -> 2.92 (9) | 0.25 / 8.3 % | 0.56 / 19 % | 0.40 | 0.25, 0.25, 0.56 | filled 6, phase_end 3 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 9 | 9 | 1.26 | 1.26 -> 1.26 (9) | 0.33 / 10.8 % | 0.49 / 16 % | 0.23 | 0.33, 0.33, 0.49 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 9 | 9 | 0.58 | 1.26 -> 0.58 (9) | 0.70 / 23.3 % | 1.32 / 44 % | 0.24 | 0.70, 0.70, 1.32 | cancelled 8, pressure 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 9 | 9 | 0.67 | 1.26 -> 0.67 (9) | 0.35 / 11.7 % | 0.51 / 17 % | 0.15 | 0.35, 0.35, 0.51 | cancelled 5, filled 4 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.03 | 0.18, 0.18, 0.34 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.03 | 0.18, 0.18, 0.31 | cap 8, filled 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.01 | 0.18, 0.18, 0.34 | cap 7, filled 2 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.05, 0.00, -0.03 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.84 | -0.04, 0.00, -0.03 | no drive 8, cap 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.05, 0.00, -0.03 | no drive 8, cancelled 1 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.37 / 68.7 % | 1.95 / 97 % | 0.64 | 1.37, 1.37, 1.95 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.37 / 68.7 % | 1.95 / 97 % | 0.64 | 1.37, 1.37, 1.95 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.37 / 68.7 % | 1.95 / 97 % | 0.64 | 1.37, 1.37, 1.95 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.05 | -0.04, 0.00, 0.00 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.04 | -0.04, 0.00, -0.00 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.05 | -0.04, 0.00, 0.00 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 0.86 / 28.7 % | 1.30 / 43 % | 0.68 | 0.86, 0.86, 1.30 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 0.86 / 28.7 % | 1.30 / 43 % | 0.68 | 0.86, 0.86, 1.30 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 9 | 9 | 0.18 | 0.18 -> 0.18 (9) | 0.86 / 28.7 % | 1.30 / 43 % | 0.68 | 0.86, 0.86, 1.30 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.07 | -0.06, 0.00, -0.04 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.07 | -0.06, 0.00, -0.04 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.07 | -0.06, 0.00, -0.04 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 0.21 / 7.0 % | 0.44 / 15 % | 1.03 | 0.19, 0.21, 0.44 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 0.21 / 7.0 % | 0.44 / 15 % | 1.03 | 0.19, 0.21, 0.44 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 9 | 9 | 0.19 | 0.19 -> 0.19 (9) | 0.21 / 7.0 % | 0.44 / 15 % | 1.03 | 0.19, 0.21, 0.44 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.83 | -0.07, 0.00, -0.05 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.83 | -0.06, 0.00, -0.04 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.00 / 0.0 % | 0.00 / 0 % | 0.83 | -0.07, 0.00, -0.05 | no drive 9 |

### Puck high (R = 2.0 bar per g/s), model error 0 %

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.95 | - | no drive 9 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.77 | - | filled 8, backstop 1 |
| a 4 g/s after a 3-s pause | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.83 | - | filled 8, backstop 1 |
| a 4 g/s after a 3-s pause | device | base | 9 | 3 | 12.43 | 12.43 -> 12.43 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.52 | - | no drive 9 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 9 | 4 | 11.69 | 12.43 -> 10.31 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.26 | - | backstop 7, filled 2 |
| a 4 g/s after a 3-s pause | device | new | 9 | 4 | 12.10 | 12.43 -> 11.10 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.34 | - | filled 6, backstop 3 |
| b 3 g/s after a 3-s pause | HA | base | 9 | 9 | 13.19 | 13.19 -> 13.19 (9) | 0.06 / 1.9 % | 0.45 / 15 % | 1.21 | - | no drive 9 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 9 | 4 | 13.60 | 12.38 -> 13.60 (4) | 0.00 / 0.1 % | 0.03 / 1 % | 1.17 | - | filled 8, backstop 1 |
| b 3 g/s after a 3-s pause | HA | new | 9 | 9 | 12.42 | 13.19 -> 12.42 (9) | 0.13 / 4.5 % | 0.35 / 12 % | 1.09 | - | filled 9 |
| b 3 g/s after a 3-s pause | device | base | 9 | 9 | 10.22 | 10.22 -> 10.22 (9) | 0.20 / 6.5 % | 0.70 / 23 % | 0.94 | - | no drive 9 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 9 | 7 | 8.15 | 10.03 -> 8.15 (7) | 0.04 / 1.2 % | 0.12 / 4 % | 0.73 | - | backstop 4, filled 4, pressure 1 |
| b 3 g/s after a 3-s pause | device | new | 9 | 9 | 11.20 | 10.22 -> 11.20 (9) | 0.10 / 3.4 % | 0.22 / 7 % | 0.87 | - | filled 9 |
| c 2 -> 4 g/s | HA | base | 9 | 6 | 8.85 | 8.85 -> 8.85 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 0.92 | - | no drive 9 |
| c 2 -> 4 g/s | HA | 2023a60 | 9 | 5 | 9.39 | 8.19 -> 9.39 (5) | 0.00 / 0.0 % | 0.00 / 0 % | 0.92 | - | filled 9, backstop 9 |
| c 2 -> 4 g/s | HA | new | 9 | 6 | 9.16 | 8.85 -> 9.16 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 0.92 | - | filled 14, backstop 3 |
| c 2 -> 4 g/s | device | base | 9 | 6 | 6.17 | 6.17 -> 6.17 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 0.71 | - | no drive 9 |
| c 2 -> 4 g/s | device | 2023a60 | 9 | 6 | 8.29 | 6.17 -> 8.29 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 0.80 | - | filled 9, backstop 9 |
| c 2 -> 4 g/s | device | new | 9 | 6 | 6.11 | 6.17 -> 6.11 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 0.72 | - | filled 9, backstop 5 |
| d 4 g/s first phase, dry puck | HA | base | 9 | 6 | 16.77 | 16.77 -> 16.77 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.65 | - | no drive 9 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 9 | 6 | 14.51 | 16.77 -> 14.51 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.35 | - | backstop 6, filled 3 |
| d 4 g/s first phase, dry puck | HA | new | 9 | 6 | 15.76 | 16.77 -> 15.76 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.46 | - | filled 9 |
| d 4 g/s first phase, dry puck | device | base | 9 | 6 | 15.45 | 15.45 -> 15.45 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.43 | - | no drive 9 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 9 | 6 | 13.75 | 15.45 -> 13.75 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.17 | - | backstop 9 |
| d 4 g/s first phase, dry puck | device | new | 9 | 6 | 15.36 | 15.45 -> 15.36 (6) | 0.00 / 0.0 % | 0.00 / 0 % | 1.39 | - | filled 6, no drive 3 |
| e 4 g/s, 1-s transition | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.12 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.12 | - | no drive 9 |
| e 4 g/s, 1-s transition | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.12 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | base | 9 | 3 | 13.23 | 13.23 -> 13.23 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.64 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | 2023a60 | 9 | 3 | 13.23 | 13.23 -> 13.23 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.64 | - | no drive 9 |
| e 4 g/s, 1-s transition | device | new | 9 | 3 | 13.23 | 13.23 -> 13.23 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.64 | - | no drive 9 |
| f 3 g/s, 2-bar cap | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.14 | 0.22, 0.22, 0.38 | no drive 9 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.13 | 0.21, 0.21, 0.38 | cap 9 |
| f 3 g/s, 2-bar cap | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.14 | 0.22, 0.22, 0.38 | cap 9 |
| f 3 g/s, 2-bar cap | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.09 | 0.04, 0.04, 0.14 | no drive 9 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.08 | 0.05, 0.05, 0.14 | no drive 9 |
| f 3 g/s, 2-bar cap | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.09 | 0.04, 0.04, 0.14 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.43 | 0.22, 0.22, 0.27 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.37 | 0.23, 0.23, 0.35 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.37 | 0.22, 0.22, 0.30 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.17 | 0.04, 0.04, 0.14 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.15 | 0.04, 0.04, 0.14 | no drive 9 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 3.16 | 0.04, 0.04, 0.14 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 9 | 9 | 6.41 | 6.41 -> 6.41 (9) | 0.22 / 11.2 % | 0.27 / 14 % | 0.60 | 0.22, 0.22, 0.27 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 9 | 9 | 3.65 | 6.41 -> 3.65 (9) | 0.41 / 20.5 % | 1.00 / 50 % | 0.49 | 0.41, 0.41, 1.00 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new | 9 | 9 | 3.93 | 6.41 -> 3.93 (9) | 0.22 / 11.2 % | 0.28 / 14 % | 0.52 | 0.22, 0.22, 0.28 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 9 | 9 | 4.13 | 4.13 -> 4.13 (9) | 0.02 / 1.2 % | 0.14 / 7 % | 0.24 | 0.02, 0.02, 0.14 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 9 | 9 | 2.36 | 4.13 -> 2.36 (9) | 0.03 / 1.6 % | 0.14 / 7 % | 0.16 | 0.03, 0.03, 0.14 | no drive 9 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new | 9 | 9 | 3.24 | 4.13 -> 3.24 (9) | 0.03 / 1.7 % | 0.14 / 7 % | 0.19 | 0.03, 0.03, 0.14 | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | base | 9 | 9 | 9.76 | 9.76 -> 9.76 (9) | 0.06 / 2.0 % | 0.19 / 6 % | 0.69 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 3.74 | 9.76 -> 3.74 (9) | 0.07 / 2.2 % | 0.21 / 7 % | 0.44 | - | backstop 9 |
| i 100 % for 2 s, then 3 g/s | HA | new | 9 | 9 | 9.76 | 9.76 -> 9.76 (9) | 0.06 / 2.0 % | 0.19 / 6 % | 0.69 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | base | 9 | 9 | 6.78 | 6.78 -> 6.78 (9) | 0.09 / 3.0 % | 0.20 / 7 % | 0.50 | - | no drive 9 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 9 | 9 | 2.95 | 6.78 -> 2.95 (9) | 0.14 / 4.6 % | 0.37 / 12 % | 0.36 | - | backstop 9 |
| i 100 % for 2 s, then 3 g/s | device | new | 9 | 9 | 6.78 | 6.78 -> 6.78 (9) | 0.09 / 3.0 % | 0.20 / 7 % | 0.50 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | base | 9 | 9 | 4.26 | 4.26 -> 4.26 (9) | 0.06 / 2.1 % | 0.15 / 5 % | 0.37 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 9 | 9 | 2.31 | 4.26 -> 2.31 (9) | 0.22 / 7.4 % | 0.45 / 15 % | 0.29 | - | backstop 9 |
| j 100 % for 3 s, then 3 g/s | HA | new | 9 | 9 | 4.26 | 4.26 -> 4.26 (9) | 0.06 / 2.1 % | 0.15 / 5 % | 0.37 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | base | 9 | 9 | 2.66 | 2.66 -> 2.66 (9) | 0.05 / 1.7 % | 0.13 / 4 % | 0.26 | - | no drive 9 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 9 | 9 | 1.81 | 2.66 -> 1.81 (9) | 0.28 / 9.2 % | 0.54 / 18 % | 0.25 | - | backstop 9 |
| j 100 % for 3 s, then 3 g/s | device | new | 9 | 9 | 2.66 | 2.66 -> 2.66 (9) | 0.05 / 1.7 % | 0.13 / 4 % | 0.26 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.48 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.26 | - | backstop 6, filled 3 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.48 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 9 | 3 | 8.53 | 8.53 -> 8.53 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.04 | - | no drive 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 9 | 2 | 5.43 | 7.28 -> 5.43 (2) | 0.00 / 0.0 % | 0.00 / 0 % | 0.93 | - | backstop 9 |
| k pause, 100 % for 2 s, then 4 g/s | device | new | 9 | 3 | 8.53 | 8.53 -> 8.53 (3) | 0.00 / 0.0 % | 0.00 / 0 % | 1.04 | - | no drive 9 |
| l built-in Allongé | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.95 | - | no drive 9 |
| l built-in Allongé | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.93 | - | backstop 7, no drive 2 |
| l built-in Allongé | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.95 | - | no drive 9 |
| l built-in Allongé | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.94 | - | no drive 9 |
| l built-in Allongé | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.93 | - | backstop 7, no drive 2 |
| l built-in Allongé | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 0.94 | - | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 9 | 9 | 0.99 | 0.99 -> 0.99 (9) | 0.76 / 25.2 % | 1.51 / 50 % | 0.41 | 0.76, 0.76, 1.51 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 9 | 9 | 0.29 | 0.99 -> 0.29 (9) | 0.89 / 29.8 % | 1.60 / 53 % | 0.43 | 0.89, 0.89, 1.60 | filled 6, phase_end 3 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new | 9 | 9 | 0.61 | 0.99 -> 0.61 (9) | 0.71 / 23.6 % | 1.44 / 48 % | 0.34 | 0.71, 0.71, 1.44 | filled 8, phase_end 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 9 | 9 | 0.82 | 0.82 -> 0.82 (9) | 0.98 / 32.6 % | 1.28 / 43 % | 0.43 | 0.98, 0.98, 1.28 | no drive 9 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 9 | 9 | 0.30 | 0.82 -> 0.30 (9) | 1.89 / 63.1 % | 2.28 / 76 % | 0.80 | 1.89, 1.89, 2.28 | cancelled 9 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new | 9 | 9 | 0.33 | 0.82 -> 0.33 (9) | 1.04 / 34.6 % | 1.34 / 45 % | 0.40 | 1.04, 1.04, 1.34 | cancelled 6, filled 3 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.16 | 0.12, 0.13, 0.50 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.16 | 0.13, 0.14, 0.49 | cap 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 2.16 | 0.12, 0.13, 0.49 | cap 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.99 | 0.02, 0.02, 0.05 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.99 | 0.02, 0.02, 0.05 | no drive 9 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new | 9 | 0 | - | - -> - (0) | 0.00 / 0.0 % | 0.00 / 0 % | 1.99 | 0.02, 0.02, 0.05 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 9 | 9 | 0.09 | 0.09 -> 0.09 (9) | 2.06 / 102.8 % | 2.41 / 120 % | 0.83 | 2.06, 2.06, 2.41 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 9 | 9 | 0.09 | 0.09 -> 0.09 (9) | 2.06 / 102.8 % | 2.41 / 120 % | 0.83 | 2.06, 2.06, 2.41 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new | 9 | 9 | 0.09 | 0.09 -> 0.09 (9) | 2.06 / 102.8 % | 2.41 / 120 % | 0.83 | 2.06, 2.06, 2.41 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 9 | 7 | 0.01 | 0.01 -> 0.01 (7) | 0.01 / 0.3 % | 0.04 / 2 % | 0.27 | -0.09, 0.01, 0.04 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 9 | 7 | 0.01 | 0.01 -> 0.01 (7) | 0.01 / 0.3 % | 0.03 / 2 % | 0.22 | -0.07, 0.01, 0.03 | no drive 9 |
| o 100 % twice, 2-bar cap then 2-bar | device | new | 9 | 7 | 0.01 | 0.01 -> 0.01 (7) | 0.01 / 0.3 % | 0.04 / 2 % | 0.27 | -0.09, 0.01, 0.04 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.74 / 58.1 % | 2.28 / 76 % | 0.75 | 1.74, 1.74, 2.28 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.74 / 58.1 % | 2.28 / 76 % | 0.75 | 1.74, 1.74, 2.28 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 1.74 / 58.1 % | 2.28 / 76 % | 0.75 | 1.74, 1.74, 2.28 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.04 / 1.3 % | 0.07 / 2 % | 0.04 | 0.03, 0.04, 0.07 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.02 / 0.8 % | 0.07 / 2 % | 0.03 | 0.02, 0.02, 0.07 | no drive 9 |
| p 100 % twice, 3-bar cap then 3-bar | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.04 / 1.3 % | 0.07 / 2 % | 0.04 | 0.03, 0.04, 0.07 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.83 / 27.6 % | 1.13 / 38 % | 0.59 | 0.83, 0.83, 1.13 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.83 / 27.6 % | 1.13 / 38 % | 0.59 | 0.83, 0.83, 1.13 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.83 / 27.6 % | 1.13 / 38 % | 0.59 | 0.83, 0.83, 1.13 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.04 / 1.2 % | 0.06 / 2 % | 0.65 | 0.03, 0.04, 0.06 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.02 / 0.8 % | 0.06 / 2 % | 0.66 | 0.01, 0.02, 0.06 | no drive 9 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new | 9 | 9 | 0.01 | 0.01 -> 0.01 (9) | 0.04 / 1.2 % | 0.06 / 2 % | 0.65 | 0.03, 0.04, 0.06 | no drive 9 |

### Learning: brews one after the other

*1.7.0b1 learning rule; the rule of this tree: [`anschub_lernen.md`](anschub_lernen.md).*

| machine | case | path | state | brew 1 | brew 2 | brew 3 | brew 5 | brew 8 | brew 10 | brew 12 | brew 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| calibrated | 4 g/s, 16 s | HA | base | 12.0 s (5), 0 % | 12.5 s (5), 0 % | 12.3 s (5), 0 % | 10.9 s (5), 0 % | 11.5 s (5), 0 % | 11.1 s (5), 3 % | 12.7 s (5), 0 % | 12.1 s (5), 0 % |
| calibrated | 4 g/s, 16 s | HA | 2023a60 | 9.9 s (5), 0 % | 10.6 s (5), 0 % | 10.9 s (5), 0 % | 9.3 s (5), 0 % | 9.4 s (5), 0 % | 11.3 s (5), 0 % | 12.0 s (5), 0 % | 10.2 s (5), 0 % |
| calibrated | 4 g/s, 16 s | HA | new | 1.00: 10.7 s (5), 0 % | 1.15: 11.1 s (5), 0 % | 1.30: 10.7 s (5), 0 % | 1.45: 9.2 s (5), 0 % | 1.75: 9.4 s (5), 0 % | 1.75: 11.2 s (5), 0 % | 1.90: 11.9 s (5), 0 % | 2.00: 10.2 s (5), 0 % |
| calibrated | 4 g/s, 16 s | device | base | 8.0 s (5), 3 % | 8.1 s (5), 2 % | 8.1 s (5), 3 % | 8.0 s (5), 3 % | 5.8 s (4), 5 % | 7.9 s (5), 3 % | 8.1 s (5), 2 % | 8.1 s (5), 3 % |
| calibrated | 4 g/s, 16 s | device | 2023a60 | 6.9 s (5), 3 % | 7.0 s (5), 2 % | 6.9 s (5), 3 % | 6.9 s (5), 2 % | 6.9 s (5), 5 % | 6.7 s (5), 2 % | 7.1 s (5), 3 % | 4.9 s (4), 2 % |
| calibrated | 4 g/s, 16 s | device | new | 1.00: 6.7 s (5), 3 % | 1.00: 6.8 s (5), 2 % | 1.00: 6.9 s (5), 3 % | 1.00: 6.7 s (5), 2 % | 1.00: 6.6 s (5), 5 % | 1.00: 6.7 s (5), 2 % | 1.00: 6.8 s (5), 3 % | 1.00: 6.7 s (5), 2 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.60: - s (0), 0 % | 1.75: - s (0), 0 % | 1.75: - s (0), 0 % | 1.90: - s (0), 0 % | 2.00: - s (0), 0 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.45: - s (0), 0 % | 1.45: - s (0), 0 % | 1.45: - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | HA | base | 9.4 s (5), 11 % | 9.3 s (5), 11 % | 9.4 s (5), 11 % | 9.4 s (5), 11 % | 9.5 s (5), 11 % | 9.3 s (5), 11 % | 9.3 s (5), 11 % | 9.3 s (5), 11 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | HA | 2023a60 | 13.5 s (5), 0 % | 13.3 s (5), 0 % | 13.9 s (5), 0 % | 13.4 s (5), 0 % | 13.9 s (5), 0 % | 13.0 s (5), 0 % | 13.2 s (5), 0 % | 13.2 s (5), 0 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | HA | new | 1.00: 13.2 s (5), 2 % | 1.00: 13.8 s (5), 0 % | 1.00: 13.4 s (5), 2 % | 1.00: 14.0 s (5), 0 % | 1.00: 13.2 s (5), 2 % | 1.15: 13.6 s (5), 0 % | 1.15: 13.7 s (5), 0 % | 1.15: 13.6 s (5), 0 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | device | base | 9.7 s (5), 11 % | 10.0 s (5), 10 % | 9.7 s (5), 11 % | 9.9 s (5), 10 % | 9.8 s (5), 11 % | 9.7 s (5), 11 % | 9.7 s (5), 11 % | 9.7 s (5), 11 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | device | 2023a60 | 14.2 s (5), 0 % | 14.9 s (4), 0 % | 14.1 s (5), 0 % | 14.4 s (5), 0 % | 14.1 s (5), 0 % | 14.3 s (5), 0 % | 13.8 s (5), 0 % | 14.1 s (5), 0 % |
| slow (soft line, slow cup) | 4 g/s, 16 s | device | new | 1.00: 13.8 s (5), 0 % | 1.00: 13.3 s (5), 2 % | 1.00: 14.2 s (5), 0 % | 1.00: 13.3 s (5), 2 % | 1.00: 13.4 s (5), 2 % | 1.00: 12.7 s (5), 4 % | 1.00: 12.5 s (5), 3 % | 1.00: 13.6 s (5), 2 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.60: - s (0), 0 % | 1.75: - s (0), 0 % | 1.90: - s (0), 0 % | 1.90: - s (0), 0 % | 1.90: - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| slow (soft line, slow cup) | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.45: - s (0), 0 % | 1.75: - s (0), 0 % | 1.75: - s (0), 0 % | 1.75: - s (0), 0 % | 1.75: - s (0), 0 % |
| fast cup | 4 g/s, 16 s | HA | base | 7.5 s (5), 1 % | 7.2 s (5), 1 % | 8.2 s (5), 1 % | 7.0 s (5), 1 % | 8.0 s (5), 0 % | 8.3 s (5), 0 % | 8.3 s (5), 1 % | 8.7 s (5), 0 % |
| fast cup | 4 g/s, 16 s | HA | 2023a60 | 2.9 s (5), 1 % | 2.9 s (5), 2 % | 4.6 s (5), 0 % | 2.9 s (5), 1 % | 2.9 s (5), 0 % | 2.9 s (5), 0 % | 2.9 s (5), 1 % | 4.6 s (5), 0 % |
| fast cup | 4 g/s, 16 s | HA | new | 1.00: 5.8 s (5), 1 % | 1.15: 5.1 s (5), 2 % | 1.15: 6.4 s (5), 0 % | 1.30: 3.9 s (5), 1 % | 1.45: 2.9 s (5), 0 % | 1.45: 4.2 s (5), 0 % | 1.60: 2.9 s (5), 1 % | 1.60: 4.6 s (5), 0 % |
| fast cup | 4 g/s, 16 s | device | base | 4.4 s (5), 6 % | 4.0 s (5), 8 % | 4.0 s (5), 8 % | 3.6 s (5), 12 % | 3.6 s (5), 12 % | 3.7 s (5), 10 % | 4.2 s (5), 6 % | 4.2 s (5), 9 % |
| fast cup | 4 g/s, 16 s | device | 2023a60 | 2.8 s (5), 6 % | 2.8 s (5), 8 % | 2.8 s (5), 8 % | 2.8 s (5), 12 % | 2.8 s (5), 12 % | 2.8 s (5), 10 % | 2.8 s (5), 6 % | 2.8 s (5), 8 % |
| fast cup | 4 g/s, 16 s | device | new | 1.00: 2.8 s (5), 6 % | 1.00: 2.8 s (5), 8 % | 1.00: 2.8 s (5), 8 % | 1.00: 2.8 s (5), 12 % | 1.00: 2.8 s (5), 12 % | 1.00: 2.8 s (5), 10 % | 1.00: 2.8 s (5), 6 % | 1.00: 2.8 s (5), 8 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | 2.9 s (5), 0 % | 2.9 s (5), 0 % | 2.9 s (4), 0 % | 2.9 s (5), 0 % | 2.9 s (5), 0 % | 2.9 s (5), 0 % | 2.9 s (5), 0 % | 2.9 s (4), 0 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: 2.8 s (1), 0 % | 1.15: 2.8 s (2), 0 % | 1.15: 2.9 s (2), 0 % | 1.30: 2.9 s (4), 0 % | 1.45: 2.9 s (5), 0 % | 1.45: 2.9 s (4), 0 % | 1.60: 2.9 s (5), 0 % | 1.60: 2.9 s (4), 0 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | device | base | 3.2 s (1), 0 % | 3.3 s (2), 0 % | 3.3 s (2), 0 % | 3.4 s (3), 0 % | 3.4 s (3), 0 % | 3.2 s (3), 0 % | 3.4 s (1), 0 % | 3.4 s (2), 0 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | 2.8 s (5), 0 % | 2.8 s (5), 1 % | 2.8 s (5), 0 % | 2.8 s (5), 0 % | 2.8 s (5), 0 % | 2.8 s (5), 1 % | 2.8 s (5), 0 % | 2.8 s (5), 0 % |
| fast cup | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: 2.8 s (5), 0 % | 1.00: 2.8 s (5), 1 % | 1.00: 2.8 s (5), 0 % | 1.00: 2.8 s (5), 0 % | 1.00: 2.8 s (5), 0 % | 1.00: 2.8 s (5), 1 % | 1.00: 2.8 s (5), 0 % | 1.00: 2.8 s (5), 0 % |
| stiff + fast | 4 g/s, 16 s | HA | base | 2.7 s (5), 5 % | 2.8 s (5), 3 % | 3.0 s (5), 1 % | 2.9 s (5), 1 % | 2.7 s (5), 3 % | 2.8 s (5), 2 % | 2.7 s (5), 4 % | 3.0 s (5), 2 % |
| stiff + fast | 4 g/s, 16 s | HA | 2023a60 | 1.7 s (5), 11 % | 1.6 s (5), 11 % | 1.7 s (5), 11 % | 1.6 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.6 s (5), 11 % |
| stiff + fast | 4 g/s, 16 s | HA | new | 1.00: 1.7 s (5), 11 % | 1.00: 1.6 s (5), 11 % | 0.88: 1.7 s (5), 11 % | 0.68: 1.6 s (5), 11 % | 0.56: 1.7 s (5), 9 % | 0.45: 1.7 s (5), 9 % | 0.44: 1.7 s (5), 11 % | 0.40: 2.0 s (5), 2 % |
| stiff + fast | 4 g/s, 16 s | device | base | 2.6 s (5), 0 % | 2.6 s (5), 1 % | 2.6 s (5), 1 % | 2.6 s (5), 1 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 1 % | 2.6 s (5), 1 % |
| stiff + fast | 4 g/s, 16 s | device | 2023a60 | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % |
| stiff + fast | 4 g/s, 16 s | device | new | 1.00: 1.7 s (5), 11 % | 0.89: 1.7 s (5), 11 % | 0.77: 1.7 s (5), 11 % | 0.55: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | HA | base | 2.7 s (5), 0 % | 2.8 s (5), 0 % | 3.0 s (5), 0 % | 2.9 s (5), 0 % | 2.7 s (5), 0 % | 2.8 s (5), 0 % | 2.7 s (5), 1 % | 2.9 s (4), 0 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | 1.7 s (5), 11 % | 1.6 s (5), 11 % | 1.7 s (5), 11 % | 1.6 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.6 s (5), 11 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: 1.7 s (5), 11 % | 0.88: 1.6 s (5), 11 % | 0.77: 1.7 s (5), 11 % | 0.54: 1.6 s (5), 11 % | 0.43: 1.7 s (5), 9 % | 0.47: 1.7 s (5), 7 % | 0.45: 1.7 s (5), 7 % | 0.40: 2.1 s (5), 0 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | device | base | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % | 2.6 s (5), 0 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % | 1.7 s (5), 11 % |
| stiff + fast | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: 1.7 s (5), 11 % | 0.88: 1.7 s (5), 11 % | 0.77: 1.7 s (5), 11 % | 0.54: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % | 0.40: 1.7 s (5), 11 % |
| calibrated, model 25 % low | 4 g/s, 16 s | HA | base | 8.0 s (5), 2 % | 8.2 s (5), 1 % | 8.5 s (5), 1 % | 7.7 s (5), 4 % | 7.0 s (5), 2 % | 7.9 s (5), 1 % | 8.4 s (5), 1 % | 7.9 s (5), 2 % |
| calibrated, model 25 % low | 4 g/s, 16 s | HA | 2023a60 | 6.4 s (5), 2 % | 5.8 s (5), 1 % | 6.4 s (5), 1 % | 6.1 s (5), 3 % | 5.2 s (5), 1 % | 5.6 s (5), 0 % | 6.4 s (5), 0 % | 5.7 s (5), 1 % |
| calibrated, model 25 % low | 4 g/s, 16 s | HA | new | 1.00: 6.8 s (5), 1 % | 1.00: 6.8 s (5), 1 % | 1.00: 7.1 s (5), 2 % | 1.00: 6.3 s (5), 4 % | 1.00: 5.5 s (5), 1 % | 1.00: 6.4 s (5), 1 % | 1.00: 7.0 s (5), 1 % | 1.00: 6.5 s (5), 1 % |
| calibrated, model 25 % low | 4 g/s, 16 s | device | base | 6.3 s (5), 11 % | 6.6 s (5), 11 % | 6.7 s (5), 11 % | 6.4 s (5), 11 % | 6.5 s (5), 12 % | 6.4 s (5), 11 % | 6.7 s (5), 11 % | 8.3 s (5), 8 % |
| calibrated, model 25 % low | 4 g/s, 16 s | device | 2023a60 | 6.0 s (5), 11 % | 6.2 s (5), 11 % | 5.9 s (5), 11 % | 5.5 s (5), 11 % | 6.0 s (5), 12 % | 5.6 s (5), 11 % | 6.0 s (5), 11 % | 7.6 s (5), 8 % |
| calibrated, model 25 % low | 4 g/s, 16 s | device | new | 1.00: 5.7 s (5), 11 % | 1.00: 6.1 s (5), 11 % | 1.00: 5.9 s (5), 11 % | 1.00: 5.6 s (5), 11 % | 1.00: 5.9 s (5), 12 % | 1.00: 5.7 s (5), 11 % | 1.00: 5.9 s (5), 11 % | 1.00: 7.6 s (5), 8 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % low | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | HA | base | 11.8 s (5), 3 % | 11.9 s (5), 4 % | 14.7 s (4), 0 % | 12.1 s (4), 2 % | 11.2 s (5), 5 % | 10.1 s (5), 6 % | 13.6 s (5), 1 % | 15.0 s (5), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | HA | 2023a60 | 14.4 s (5), 0 % | 14.7 s (5), 0 % | 14.4 s (5), 0 % | 13.2 s (4), 0 % | 14.1 s (5), 0 % | 14.5 s (5), 0 % | 15.2 s (5), 0 % | 14.2 s (5), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | HA | new | 1.00: 13.7 s (5), 0 % | 1.00: 14.1 s (5), 0 % | 1.00: 13.8 s (5), 0 % | 1.00: 13.5 s (5), 0 % | 1.00: 13.5 s (5), 0 % | 1.00: 13.6 s (5), 0 % | 1.00: 14.3 s (5), 0 % | 1.00: 13.9 s (5), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | device | base | 10.5 s (4), 0 % | 10.4 s (4), 0 % | 10.1 s (4), 0 % | 11.4 s (5), 0 % | 8.8 s (4), 0 % | 10.0 s (4), 0 % | 10.3 s (4), 0 % | 11.0 s (5), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | device | 2023a60 | 8.8 s (4), 0 % | 8.0 s (4), 0 % | 7.7 s (4), 0 % | 7.6 s (4), 0 % | 6.3 s (4), 0 % | 7.4 s (4), 0 % | 7.7 s (4), 0 % | 7.7 s (4), 0 % |
| calibrated, model 25 % high | 4 g/s, 16 s | device | new | 1.00: 10.1 s (5), 0 % | 1.00: 10.1 s (5), 0 % | 1.00: 9.6 s (5), 0 % | 1.00: 9.8 s (5), 0 % | 1.00: 8.7 s (5), 0 % | 1.00: 9.4 s (5), 0 % | 1.00: 8.5 s (4), 0 % | 1.00: 9.5 s (5), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.60: - s (0), 0 % | 2.00: - s (0), 0 % | 2.00: - s (0), 0 % | 2.00: - s (0), 0 % | 2.00: - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, model 25 % high | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.45: - s (0), 0 % | 1.60: - s (0), 0 % | 1.60: - s (0), 0 % | 1.60: - s (0), 0 % |
| calibrated, scale bumps | 4 g/s, 16 s | HA | base | 11.9 s (5), 0 % | 12.4 s (5), 0 % | 12.5 s (5), 1 % | 10.2 s (5), 3 % | 11.5 s (5), 0 % | 12.3 s (5), 0 % | 12.5 s (5), 0 % | 12.1 s (5), 0 % |
| calibrated, scale bumps | 4 g/s, 16 s | HA | 2023a60 | 10.0 s (5), 0 % | 10.7 s (5), 0 % | 11.0 s (5), 0 % | 9.7 s (5), 0 % | 9.1 s (5), 0 % | 10.7 s (5), 0 % | 11.0 s (5), 0 % | 10.4 s (5), 0 % |
| calibrated, scale bumps | 4 g/s, 16 s | HA | new | 1.00: 10.8 s (5), 0 % | 1.15: 11.0 s (5), 0 % | 1.30: 10.9 s (5), 0 % | 1.45: 9.4 s (5), 0 % | 1.75: 9.2 s (5), 0 % | 1.75: 10.6 s (5), 0 % | 1.90: 10.9 s (5), 0 % | 1.90: 10.4 s (5), 0 % |
| calibrated, scale bumps | 4 g/s, 16 s | device | base | 9.6 s (5), 3 % | 6.6 s (5), 3 % | 8.1 s (5), 2 % | 7.8 s (5), 2 % | 5.9 s (4), 4 % | 7.9 s (5), 3 % | 6.2 s (4), 3 % | 9.8 s (5), 2 % |
| calibrated, scale bumps | 4 g/s, 16 s | device | 2023a60 | 8.9 s (5), 3 % | 5.1 s (5), 2 % | 6.9 s (5), 2 % | 6.7 s (5), 3 % | 6.9 s (5), 3 % | 6.6 s (5), 3 % | 7.1 s (5), 3 % | 8.9 s (5), 1 % |
| calibrated, scale bumps | 4 g/s, 16 s | device | new | 1.00: 8.4 s (5), 3 % | 1.00: 5.1 s (5), 2 % | 1.00: 6.7 s (5), 2 % | 1.00: 6.5 s (5), 3 % | 1.03: 6.7 s (5), 3 % | 1.03: 6.6 s (5), 3 % | 1.03: 6.9 s (5), 3 % | 1.03: 8.6 s (5), 1 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.60: - s (0), 0 % | 1.90: - s (0), 0 % | 1.90: - s (0), 0 % | 1.90: - s (0), 0 % | 2.00: - s (0), 0 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, scale bumps | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.15: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.45: - s (0), 0 % | 1.60: - s (0), 0 % | 1.60: - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | HA | base | 12.0 s (5), 0 % | 12.5 s (5), 0 % | 12.3 s (5), 0 % | 10.9 s (5), 0 % | 4.3 s (5), 3 % | 4.3 s (5), 3 % | 13.6 s (5), 1 % | 13.8 s (5), 1 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | HA | 2023a60 | 9.9 s (5), 0 % | 10.6 s (5), 0 % | 10.9 s (5), 0 % | 9.3 s (5), 0 % | 3.1 s (5), 3 % | 3.1 s (5), 3 % | 15.4 s (5), 0 % | 15.6 s (3), 0 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | HA | new | 1.00: 10.7 s (5), 0 % | 1.15: 11.1 s (5), 0 % | 1.30: 10.7 s (5), 0 % | 1.45: 9.2 s (5), 0 % | 1.75: 3.1 s (5), 3 % | 1.75: 3.2 s (5), 3 % | 1.75: 14.9 s (4), 0 % | 1.75: 15.4 s (5), 0 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | device | base | 8.0 s (5), 3 % | 8.1 s (5), 2 % | 8.1 s (5), 3 % | 8.0 s (5), 3 % | 4.5 s (5), 1 % | 4.5 s (5), 1 % | 7.8 s (5), 15 % | 8.0 s (5), 15 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | device | 2023a60 | 6.9 s (5), 3 % | 7.0 s (5), 2 % | 6.9 s (5), 3 % | 6.9 s (5), 2 % | 3.9 s (5), 2 % | 3.9 s (5), 1 % | 10.4 s (5), 2 % | 10.8 s (5), 1 % |
| calibrated, grind and recipe change | 4 g/s, 16 s | device | new | 1.00: 6.7 s (5), 3 % | 1.00: 6.8 s (5), 2 % | 1.00: 6.9 s (5), 3 % | 1.00: 6.7 s (5), 2 % | 1.30: 3.9 s (5), 2 % | 1.60: 3.9 s (5), 1 % | 1.75: 10.4 s (5), 2 % | 1.90: 10.8 s (5), 1 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | HA | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | HA | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | 3.1 s (5), 0 % | 3.1 s (5), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | HA | new | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.30: - s (0), 0 % | 1.60: - s (0), 0 % | 1.75: 3.1 s (5), 0 % | 1.90: 3.1 s (5), 0 % | 2.00: - s (0), 0 % | 2.00: - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | device | base | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | device | 2023a60 | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % | - s (0), 0 % |
| calibrated, grind and recipe change | 4 g/s for 3 s, then 2 g/s | device | new | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.00: - s (0), 0 % | 1.15: - s (0), 0 % | 1.45: - s (0), 0 % | 1.75: - s (0), 0 % | 1.90: - s (0), 0 % | 2.00: - s (0), 0 % |

### The learned strength: all plants, quiet sensor

*1.7.0b1 learning rule; the rule of this tree: [`anschub_lernen.md`](anschub_lernen.md).*

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 81 | 56 | 8.15 | 8.15 -> 8.15 (56) | 0.17 / 4.2 % | 1.32 / 33 % | 1.27 | - | no drive 81 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 81 | 55 | 6.60 | 7.69 -> 6.11 (52) | 0.19 / 4.7 % | 1.48 / 37 % | 1.09 | - | filled 54, backstop 17, pressure 10 |
| a 4 g/s after a 3-s pause | HA | new cautious | 81 | 55 | 7.36 | 7.66 -> 6.96 (52) | 0.16 / 4.1 % | 1.32 / 33 % | 1.15 | - | filled 72, backstop 7, pressure 2 |
| a 4 g/s after a 3-s pause | HA | new learned | 81 | 56 | 7.09 | 7.80 -> 6.66 (53) | 0.17 / 4.2 % | 1.32 / 33 % | 1.10 | - | filled 68, backstop 10, pressure 3 |
| a 4 g/s after a 3-s pause | device | base | 81 | 64 | 7.20 | 7.20 -> 7.20 (64) | 0.15 / 3.7 % | 1.20 / 30 % | 1.05 | - | no drive 81 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 81 | 65 | 6.11 | 7.14 -> 5.85 (63) | 0.15 / 3.8 % | 1.20 / 30 % | 0.88 | - | pressure 42, backstop 26, filled 12, no drive 1 |
| a 4 g/s after a 3-s pause | device | new cautious | 81 | 66 | 6.72 | 7.14 -> 6.35 (63) | 0.15 / 3.7 % | 1.20 / 30 % | 0.93 | - | filled 51, pressure 15, backstop 14, no drive 1 |
| a 4 g/s after a 3-s pause | device | new learned | 81 | 66 | 6.34 | 7.14 -> 5.95 (63) | 0.15 / 3.8 % | 1.20 / 30 % | 0.89 | - | pressure 34, filled 29, backstop 17, no drive 1 |
| b 3 g/s after a 3-s pause | HA | base | 81 | 80 | 8.46 | 8.46 -> 8.46 (80) | 0.23 / 7.7 % | 2.36 / 79 % | 0.84 | - | no drive 81 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 81 | 70 | 7.94 | 7.67 -> 7.85 (69) | 0.16 / 5.2 % | 0.98 / 33 % | 0.76 | - | filled 58, no drive 17, backstop 6 |
| b 3 g/s after a 3-s pause | HA | new cautious | 81 | 81 | 8.75 | 8.46 -> 8.69 (80) | 0.17 / 5.8 % | 0.98 / 33 % | 0.77 | - | filled 62, no drive 17, backstop 2 |
| b 3 g/s after a 3-s pause | HA | new learned | 81 | 71 | 8.17 | 7.78 -> 8.09 (70) | 0.15 / 5.1 % | 0.98 / 33 % | 0.77 | - | filled 62, no drive 17, backstop 2 |
| b 3 g/s after a 3-s pause | device | base | 81 | 81 | 7.31 | 7.31 -> 7.31 (81) | 0.21 / 7.0 % | 0.95 / 32 % | 0.71 | - | no drive 81 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 81 | 78 | 6.44 | 7.15 -> 6.44 (78) | 0.16 / 5.5 % | 0.95 / 32 % | 0.59 | - | filled 26, pressure 22, no drive 21, backstop 12 |
| b 3 g/s after a 3-s pause | device | new cautious | 81 | 81 | 7.32 | 7.31 -> 7.32 (81) | 0.18 / 6.1 % | 0.95 / 32 % | 0.65 | - | filled 55, no drive 21, backstop 3, pressure 2 |
| b 3 g/s after a 3-s pause | device | new learned | 81 | 79 | 6.84 | 7.20 -> 6.84 (79) | 0.17 / 5.8 % | 0.95 / 32 % | 0.63 | - | filled 47, no drive 21, pressure 10, backstop 3 |
| c 2 -> 4 g/s | HA | base | 81 | 71 | 4.80 | 4.80 -> 4.80 (71) | 0.16 / 4.1 % | 1.19 / 30 % | 0.63 | - | no drive 81 |
| c 2 -> 4 g/s | HA | 2023a60 | 81 | 69 | 3.64 | 4.60 -> 3.64 (69) | 0.25 / 6.3 % | 1.07 / 27 % | 0.57 | - | filled 77, backstop 39, pressure 17 |
| c 2 -> 4 g/s | HA | new cautious | 81 | 71 | 4.18 | 4.80 -> 4.18 (71) | 0.18 / 4.4 % | 0.80 / 20 % | 0.58 | - | filled 109, backstop 16, pressure 6 |
| c 2 -> 4 g/s | HA | new learned | 81 | 69 | 3.85 | 4.60 -> 3.85 (69) | 0.19 / 4.8 % | 0.90 / 23 % | 0.57 | - | filled 99, backstop 24, pressure 9 |
| c 2 -> 4 g/s | device | base | 81 | 72 | 4.44 | 4.44 -> 4.44 (72) | 0.10 / 2.5 % | 0.64 / 16 % | 0.55 | - | no drive 81 |
| c 2 -> 4 g/s | device | 2023a60 | 81 | 72 | 3.77 | 4.44 -> 3.77 (72) | 0.13 / 3.1 % | 0.59 / 15 % | 0.52 | - | filled 52, pressure 50, backstop 31 |
| c 2 -> 4 g/s | device | new cautious | 81 | 72 | 3.63 | 4.44 -> 3.63 (72) | 0.15 / 3.6 % | 0.59 / 15 % | 0.51 | - | filled 71, pressure 34, backstop 22 |
| c 2 -> 4 g/s | device | new learned | 81 | 72 | 3.65 | 4.44 -> 3.65 (72) | 0.14 / 3.4 % | 0.66 / 17 % | 0.51 | - | filled 56, pressure 48, backstop 24 |
| d 4 g/s first phase, dry puck | HA | base | 81 | 68 | 10.56 | 10.56 -> 10.56 (68) | 0.23 / 5.9 % | 1.34 / 34 % | 1.35 | - | no drive 81 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 81 | 70 | 8.92 | 10.56 -> 8.62 (68) | 0.26 / 6.4 % | 1.69 / 42 % | 1.07 | - | backstop 54, filled 27 |
| d 4 g/s first phase, dry puck | HA | new cautious | 81 | 69 | 9.71 | 10.56 -> 9.58 (68) | 0.24 / 6.0 % | 1.34 / 34 % | 1.18 | - | filled 63, backstop 18 |
| d 4 g/s first phase, dry puck | HA | new learned | 81 | 69 | 8.96 | 10.56 -> 8.82 (68) | 0.24 / 6.0 % | 1.34 / 34 % | 1.09 | - | filled 47, backstop 34 |
| d 4 g/s first phase, dry puck | device | base | 81 | 69 | 9.57 | 9.57 -> 9.57 (69) | 0.24 / 6.0 % | 1.35 / 34 % | 1.16 | - | no drive 81 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 81 | 69 | 6.40 | 9.57 -> 6.40 (69) | 0.38 / 9.5 % | 2.53 / 63 % | 0.93 | - | backstop 71, filled 10 |
| d 4 g/s first phase, dry puck | device | new cautious | 81 | 69 | 9.32 | 9.57 -> 9.32 (69) | 0.24 / 6.0 % | 1.35 / 34 % | 1.12 | - | filled 39, no drive 27, backstop 15 |
| d 4 g/s first phase, dry puck | device | new learned | 81 | 70 | 8.46 | 9.57 -> 8.30 (69) | 0.25 / 6.4 % | 1.42 / 35 % | 1.03 | - | filled 56, backstop 25 |
| e 4 g/s, 1-s transition | HA | base | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | HA | new cautious | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | HA | new learned | 81 | 52 | 8.46 | 8.46 -> 8.46 (52) | 0.16 / 4.0 % | 1.32 / 33 % | 1.41 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | base | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | 2023a60 | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | new cautious | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| e 4 g/s, 1-s transition | device | new learned | 81 | 61 | 7.55 | 7.55 -> 7.55 (61) | 0.15 / 3.7 % | 1.19 / 30 % | 1.18 | - | no drive 81 |
| f 3 g/s, 2-bar cap | HA | base | 81 | 27 | 5.87 | 5.87 -> 5.87 (27) | 0.08 / 2.8 % | 0.97 / 32 % | 1.31 | -0.17, 0.12, 0.75 | no drive 81 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 81 | 27 | 5.52 | 5.87 -> 5.52 (27) | 0.09 / 2.9 % | 0.98 / 33 % | 1.30 | -0.11, 0.17, 1.20 | cap 47, filled 17, no drive 17 |
| f 3 g/s, 2-bar cap | HA | new cautious | 81 | 27 | 5.71 | 5.87 -> 5.71 (27) | 0.08 / 2.8 % | 0.97 / 32 % | 1.31 | -0.15, 0.14, 0.75 | cap 46, filled 18, no drive 17 |
| f 3 g/s, 2-bar cap | HA | new learned | 81 | 27 | 5.74 | 5.87 -> 5.74 (27) | 0.09 / 2.9 % | 0.97 / 32 % | 1.31 | -0.13, 0.16, 0.94 | cap 46, filled 18, no drive 17 |
| f 3 g/s, 2-bar cap | device | base | 81 | 27 | 5.70 | 5.70 -> 5.70 (27) | 0.05 / 1.7 % | 0.69 / 23 % | 1.27 | -0.30, 0.02, 0.20 | no drive 81 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 81 | 27 | 5.37 | 5.70 -> 5.37 (27) | 0.05 / 1.7 % | 0.68 / 23 % | 1.24 | -0.30, 0.02, 0.20 | no drive 70, cap 5, filled 4, cancelled 2 |
| f 3 g/s, 2-bar cap | device | new cautious | 81 | 27 | 5.62 | 5.70 -> 5.62 (27) | 0.05 / 1.7 % | 0.69 / 23 % | 1.26 | -0.30, 0.02, 0.20 | no drive 70, filled 9, cancelled 2 |
| f 3 g/s, 2-bar cap | device | new learned | 81 | 27 | 5.59 | 5.70 -> 5.59 (27) | 0.05 / 1.7 % | 0.69 / 23 % | 1.26 | -0.30, 0.02, 0.20 | no drive 70, filled 6, cancelled 5 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 81 | 22 | 11.92 | 11.92 -> 11.92 (22) | 0.10 / 2.4 % | 1.30 / 33 % | 2.82 | -0.08, 0.10, 0.30 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 81 | 26 | 7.35 | 11.92 -> 6.94 (22) | 0.11 / 2.7 % | 1.30 / 33 % | 2.26 | -0.07, 0.10, 0.77 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new cautious | 81 | 27 | 7.72 | 11.92 -> 7.05 (22) | 0.11 / 2.7 % | 1.30 / 33 % | 2.28 | -0.07, 0.10, 0.30 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new learned | 81 | 27 | 7.72 | 11.92 -> 7.05 (22) | 0.11 / 2.7 % | 1.30 / 33 % | 2.28 | -0.07, 0.10, 0.30 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 81 | 27 | 8.36 | 8.36 -> 8.36 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.25 | -0.19, 0.01, 0.14 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 81 | 27 | 7.17 | 8.36 -> 7.17 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.12 | -0.18, 0.02, 0.14 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new cautious | 81 | 27 | 7.61 | 8.36 -> 7.61 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.15 | -0.18, 0.01, 0.14 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new learned | 81 | 27 | 7.61 | 8.36 -> 7.61 (27) | 0.06 / 1.6 % | 0.89 / 22 % | 2.15 | -0.18, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 81 | 81 | 10.04 | 10.04 -> 10.04 (81) | 0.11 / 5.4 % | 0.30 / 15 % | 0.81 | 0.09, 0.11, 0.30 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 81 | 81 | 4.02 | 10.04 -> 4.02 (81) | 0.36 / 18.0 % | 1.20 / 60 % | 0.54 | 0.35, 0.36, 1.20 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new cautious | 81 | 81 | 4.97 | 10.04 -> 4.97 (81) | 0.22 / 10.9 % | 1.18 / 59 % | 0.55 | 0.21, 0.22, 1.18 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new learned | 81 | 81 | 4.97 | 10.04 -> 4.97 (81) | 0.22 / 10.9 % | 1.18 / 59 % | 0.55 | 0.21, 0.22, 1.18 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 81 | 81 | 7.52 | 7.52 -> 7.52 (81) | 0.01 / 0.4 % | 0.14 / 7 % | 0.46 | -0.04, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 81 | 81 | 4.85 | 7.52 -> 4.85 (81) | 0.01 / 0.6 % | 0.14 / 7 % | 0.26 | -0.02, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new cautious | 81 | 81 | 5.53 | 7.52 -> 5.53 (81) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new learned | 81 | 81 | 5.53 | 7.52 -> 5.53 (81) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 81 |
| i 100 % for 2 s, then 3 g/s | HA | base | 81 | 77 | 4.33 | 4.33 -> 4.33 (77) | 0.51 / 16.9 % | 2.46 / 82 % | 0.57 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 81 | 78 | 1.74 | 3.99 -> 1.70 (74) | 1.36 / 45.4 % | 4.45 / 148 % | 0.71 | - | backstop 54, filled 27 |
| i 100 % for 2 s, then 3 g/s | HA | new cautious | 81 | 77 | 4.33 | 4.33 -> 4.33 (77) | 0.51 / 16.9 % | 2.46 / 82 % | 0.57 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | HA | new learned | 81 | 77 | 4.33 | 4.33 -> 4.33 (77) | 0.51 / 16.9 % | 2.46 / 82 % | 0.57 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | device | base | 81 | 75 | 2.64 | 2.64 -> 2.64 (75) | 0.77 / 25.6 % | 3.44 / 115 % | 0.53 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 81 | 78 | 1.27 | 2.25 -> 1.19 (72) | 1.50 / 50.0 % | 4.52 / 151 % | 0.69 | - | backstop 51, filled 30 |
| i 100 % for 2 s, then 3 g/s | device | new cautious | 81 | 75 | 2.64 | 2.64 -> 2.64 (75) | 0.77 / 25.6 % | 3.44 / 115 % | 0.53 | - | no drive 81 |
| i 100 % for 2 s, then 3 g/s | device | new learned | 81 | 75 | 2.64 | 2.64 -> 2.64 (75) | 0.77 / 25.6 % | 3.44 / 115 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | HA | base | 81 | 76 | 1.53 | 1.53 -> 1.53 (76) | 1.05 / 35.0 % | 3.86 / 129 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 81 | 81 | 0.95 | 1.53 -> 0.88 (76) | 1.64 / 54.8 % | 4.50 / 150 % | 0.69 | - | backstop 48, filled 33 |
| j 100 % for 3 s, then 3 g/s | HA | new cautious | 81 | 76 | 1.53 | 1.53 -> 1.53 (76) | 1.05 / 35.0 % | 3.86 / 129 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | HA | new learned | 81 | 76 | 1.53 | 1.53 -> 1.53 (76) | 1.05 / 35.0 % | 3.86 / 129 % | 0.53 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | device | base | 81 | 80 | 1.19 | 1.19 -> 1.19 (80) | 1.26 / 42.1 % | 4.28 / 143 % | 0.54 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 81 | 81 | 0.67 | 1.19 -> 0.66 (80) | 1.67 / 55.7 % | 4.28 / 143 % | 0.66 | - | backstop 39, filled 37, no drive 5 |
| j 100 % for 3 s, then 3 g/s | device | new cautious | 81 | 80 | 1.19 | 1.19 -> 1.19 (80) | 1.26 / 42.1 % | 4.28 / 143 % | 0.54 | - | no drive 81 |
| j 100 % for 3 s, then 3 g/s | device | new learned | 81 | 80 | 1.19 | 1.19 -> 1.19 (80) | 1.26 / 42.1 % | 4.28 / 143 % | 0.54 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 81 | 49 | 0.97 | 0.97 -> 0.97 (49) | 0.45 / 11.3 % | 2.51 / 63 % | 0.84 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 81 | 55 | 0.84 | 0.97 -> 0.73 (49) | 0.95 / 23.8 % | 3.60 / 90 % | 0.88 | - | backstop 56, filled 23, no drive 2 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new cautious | 81 | 49 | 0.97 | 0.97 -> 0.97 (49) | 0.45 / 11.3 % | 2.51 / 63 % | 0.84 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new learned | 81 | 49 | 0.97 | 0.97 -> 0.97 (49) | 0.45 / 11.3 % | 2.51 / 63 % | 0.84 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 81 | 62 | 1.96 | 1.96 -> 1.96 (62) | 0.48 / 12.1 % | 2.50 / 62 % | 0.64 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 81 | 60 | 1.21 | 1.49 -> 1.19 (59) | 0.98 / 24.5 % | 3.59 / 90 % | 0.75 | - | backstop 66, filled 13, no drive 2 |
| k pause, 100 % for 2 s, then 4 g/s | device | new cautious | 81 | 62 | 1.96 | 1.96 -> 1.96 (62) | 0.48 / 12.1 % | 2.50 / 62 % | 0.64 | - | no drive 81 |
| k pause, 100 % for 2 s, then 4 g/s | device | new learned | 81 | 62 | 1.96 | 1.96 -> 1.96 (62) | 0.49 / 12.2 % | 2.50 / 62 % | 0.64 | - | no drive 80, backstop 1 |
| l built-in Allongé | HA | base | 81 | 54 | 1.58 | 1.58 -> 1.58 (54) | 0.42 / 9.2 % | 2.24 / 50 % | 0.51 | - | no drive 81 |
| l built-in Allongé | HA | 2023a60 | 81 | 54 | 0.75 | 1.58 -> 0.75 (54) | 0.78 / 17.2 % | 3.13 / 69 % | 0.56 | - | backstop 56, no drive 14, filled 11 |
| l built-in Allongé | HA | new cautious | 81 | 54 | 1.58 | 1.58 -> 1.58 (54) | 0.42 / 9.2 % | 2.24 / 50 % | 0.51 | - | no drive 81 |
| l built-in Allongé | HA | new learned | 81 | 54 | 1.58 | 1.58 -> 1.58 (54) | 0.42 / 9.2 % | 2.24 / 50 % | 0.51 | - | no drive 81 |
| l built-in Allongé | device | base | 81 | 54 | 1.33 | 1.33 -> 1.33 (54) | 0.42 / 9.4 % | 2.22 / 49 % | 0.51 | - | no drive 81 |
| l built-in Allongé | device | 2023a60 | 81 | 54 | 0.75 | 1.33 -> 0.75 (54) | 0.78 / 17.3 % | 3.12 / 69 % | 0.55 | - | backstop 56, no drive 14, filled 11 |
| l built-in Allongé | device | new cautious | 81 | 54 | 1.33 | 1.33 -> 1.33 (54) | 0.42 / 9.4 % | 2.22 / 49 % | 0.51 | - | no drive 81 |
| l built-in Allongé | device | new learned | 81 | 54 | 1.33 | 1.33 -> 1.33 (54) | 0.42 / 9.4 % | 2.22 / 49 % | 0.51 | - | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 81 | 63 | 2.80 | 2.80 -> 2.80 (63) | 0.31 / 10.3 % | 1.51 / 50 % | 0.62 | 0.09, 0.31, 1.51 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 81 | 63 | 1.72 | 2.80 -> 1.72 (63) | 0.46 / 15.3 % | 1.69 / 56 % | 0.57 | 0.24, 0.46, 1.69 | phase_end 47, filled 34 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new cautious | 81 | 63 | 2.11 | 2.80 -> 2.11 (63) | 0.36 / 12.0 % | 1.44 / 48 % | 0.55 | 0.14, 0.36, 1.44 | filled 64, phase_end 17 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new learned | 81 | 63 | 1.74 | 2.80 -> 1.74 (63) | 0.42 / 13.9 % | 1.60 / 53 % | 0.55 | 0.20, 0.42, 1.60 | filled 44, phase_end 37 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 81 | 63 | 1.48 | 1.48 -> 1.48 (63) | 0.47 / 15.6 % | 1.58 / 53 % | 0.53 | 0.25, 0.47, 1.58 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 81 | 63 | 0.91 | 1.48 -> 0.91 (63) | 0.86 / 28.7 % | 2.32 / 77 % | 0.61 | 0.64, 0.86, 2.32 | cancelled 49, pressure 24, filled 7, no drive 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new cautious | 81 | 63 | 1.01 | 1.48 -> 1.01 (63) | 0.49 / 16.2 % | 1.75 / 58 % | 0.47 | 0.26, 0.49, 1.75 | filled 41, cancelled 30, pressure 9, no drive 1 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new learned | 81 | 63 | 0.92 | 1.48 -> 0.92 (63) | 0.55 / 18.4 % | 1.75 / 58 % | 0.48 | 0.33, 0.55, 1.75 | cancelled 46, pressure 18, filled 16, no drive 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.29 / 9.7 % | 1.65 / 55 % | 1.21 | -0.06, 0.14, 0.69 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 81 | 27 | 0.01 | 0.00 -> 0.01 (27) | 0.26 / 8.6 % | 1.60 / 53 % | 1.20 | -0.07, 0.14, 0.71 | cap 61, filled 20 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new cautious | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.27 / 9.2 % | 1.53 / 51 % | 1.21 | -0.05, 0.14, 0.69 | cap 50, filled 31 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new learned | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.27 / 8.8 % | 1.58 / 53 % | 1.21 | -0.06, 0.14, 0.69 | cap 56, filled 25 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.32 / 10.6 % | 1.67 / 56 % | 1.08 | -0.21, 0.01, 0.05 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 10.9 % | 1.75 / 58 % | 1.07 | -0.21, 0.01, 0.05 | no drive 50, cancelled 20, filled 6, cap 5 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new cautious | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.32 / 10.6 % | 1.66 / 55 % | 1.08 | -0.21, 0.01, 0.05 | no drive 50, cancelled 16, filled 15 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new learned | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.32 / 10.6 % | 1.66 / 55 % | 1.08 | -0.21, 0.01, 0.05 | no drive 50, cancelled 23, filled 8 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 81 | 79 | 0.11 | 0.11 -> 0.11 (79) | 1.21 / 60.3 % | 2.52 / 126 % | 0.60 | 1.19, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 81 | 81 | 0.14 | 0.11 -> 0.11 (79) | 1.21 / 60.4 % | 2.52 / 126 % | 0.60 | 1.20, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new cautious | 81 | 79 | 0.11 | 0.11 -> 0.11 (79) | 1.21 / 60.3 % | 2.52 / 126 % | 0.60 | 1.19, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new learned | 81 | 79 | 0.11 | 0.11 -> 0.11 (79) | 1.21 / 60.3 % | 2.52 / 126 % | 0.60 | 1.19, 1.21, 2.52 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.04 / 2 % | 0.12 | -0.06, 0.00, 0.04 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.03 / 2 % | 0.10 | -0.06, 0.00, 0.03 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | new cautious | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.04 / 2 % | 0.12 | -0.06, 0.00, 0.04 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | new learned | 81 | 77 | 0.09 | 0.09 -> 0.09 (77) | 0.00 / 0.1 % | 0.04 / 2 % | 0.12 | -0.06, 0.00, 0.04 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new cautious | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new learned | 81 | 62 | 0.29 | 0.29 -> 0.29 (62) | 0.88 / 29.3 % | 2.28 / 76 % | 0.71 | 0.66, 0.88, 2.28 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.3 % | 0.07 / 2 % | 0.25 | -0.24, 0.01, 0.07 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | new cautious | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | new learned | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new cautious | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new learned | 81 | 57 | 0.06 | 0.06 -> 0.06 (57) | 0.34 / 11.3 % | 1.13 / 38 % | 0.91 | 0.09, 0.34, 1.13 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.82 | -0.23, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.3 % | 0.07 / 2 % | 0.82 | -0.24, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new cautious | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.82 | -0.23, 0.01, 0.07 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new learned | 81 | 63 | 0.01 | 0.01 -> 0.01 (63) | 0.01 / 0.4 % | 0.07 / 2 % | 0.82 | -0.23, 0.01, 0.07 | no drive 81 |

### The learned strength: model error 0 %

*1.7.0b1 learning rule; the rule of this tree: [`anschub_lernen.md`](anschub_lernen.md).*

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a 4 g/s after a 3-s pause | HA | base | 27 | 18 | 7.20 | 7.20 -> 7.20 (18) | 0.02 / 0.5 % | 0.17 / 4 % | 1.19 | - | no drive 27 |
| a 4 g/s after a 3-s pause | HA | 2023a60 | 27 | 18 | 5.06 | 7.20 -> 5.06 (18) | 0.07 / 1.7 % | 0.65 / 16 % | 0.98 | - | filled 19, backstop 5, pressure 3 |
| a 4 g/s after a 3-s pause | HA | new cautious | 27 | 18 | 6.21 | 7.20 -> 6.21 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.05 | - | filled 26, backstop 1 |
| a 4 g/s after a 3-s pause | HA | new learned | 27 | 18 | 5.11 | 7.20 -> 5.11 (18) | 0.04 / 0.9 % | 0.24 / 6 % | 0.98 | - | filled 22, backstop 4, pressure 1 |
| a 4 g/s after a 3-s pause | device | base | 27 | 21 | 6.38 | 6.38 -> 6.38 (21) | 0.04 / 1.1 % | 0.30 / 7 % | 0.97 | - | no drive 27 |
| a 4 g/s after a 3-s pause | device | 2023a60 | 27 | 22 | 5.35 | 6.38 -> 4.86 (21) | 0.06 / 1.4 % | 0.31 / 8 % | 0.78 | - | pressure 14, backstop 8, filled 5 |
| a 4 g/s after a 3-s pause | device | new cautious | 27 | 22 | 5.82 | 6.38 -> 5.37 (21) | 0.05 / 1.3 % | 0.31 / 8 % | 0.83 | - | filled 18, pressure 5, backstop 4 |
| a 4 g/s after a 3-s pause | device | new learned | 27 | 22 | 5.36 | 6.38 -> 4.89 (21) | 0.06 / 1.4 % | 0.31 / 8 % | 0.79 | - | pressure 14, filled 8, backstop 5 |
| b 3 g/s after a 3-s pause | HA | base | 27 | 27 | 8.14 | 8.14 -> 8.14 (27) | 0.10 / 3.4 % | 0.79 / 26 % | 0.77 | - | no drive 27 |
| b 3 g/s after a 3-s pause | HA | 2023a60 | 27 | 22 | 6.82 | 6.84 -> 6.82 (22) | 0.02 / 0.8 % | 0.13 / 4 % | 0.68 | - | filled 20, no drive 6, backstop 1 |
| b 3 g/s after a 3-s pause | HA | new cautious | 27 | 27 | 8.21 | 8.14 -> 8.21 (27) | 0.08 / 2.6 % | 0.35 / 12 % | 0.69 | - | filled 21, no drive 6 |
| b 3 g/s after a 3-s pause | HA | new learned | 27 | 23 | 7.24 | 7.22 -> 7.24 (23) | 0.03 / 0.9 % | 0.13 / 4 % | 0.69 | - | filled 21, no drive 6 |
| b 3 g/s after a 3-s pause | device | base | 27 | 27 | 6.85 | 6.85 -> 6.85 (27) | 0.11 / 3.7 % | 0.70 / 23 % | 0.64 | - | no drive 27 |
| b 3 g/s after a 3-s pause | device | 2023a60 | 27 | 25 | 5.07 | 6.53 -> 5.07 (25) | 0.06 / 2.1 % | 0.27 / 9 % | 0.50 | - | filled 9, no drive 7, pressure 7, backstop 4 |
| b 3 g/s after a 3-s pause | device | new cautious | 27 | 27 | 6.85 | 6.85 -> 6.85 (27) | 0.09 / 3.0 % | 0.24 / 8 % | 0.58 | - | filled 20, no drive 7 |
| b 3 g/s after a 3-s pause | device | new learned | 27 | 26 | 6.06 | 6.70 -> 6.06 (26) | 0.08 / 2.8 % | 0.27 / 9 % | 0.54 | - | filled 17, no drive 7, pressure 3 |
| c 2 -> 4 g/s | HA | base | 27 | 24 | 5.33 | 5.33 -> 5.33 (24) | 0.09 / 2.3 % | 0.45 / 11 % | 0.63 | - | no drive 27 |
| c 2 -> 4 g/s | HA | 2023a60 | 27 | 23 | 3.75 | 5.03 -> 3.75 (23) | 0.22 / 5.5 % | 1.07 / 27 % | 0.54 | - | filled 26, backstop 14, pressure 5 |
| c 2 -> 4 g/s | HA | new cautious | 27 | 24 | 4.40 | 5.33 -> 4.40 (24) | 0.12 / 2.9 % | 0.56 / 14 % | 0.55 | - | filled 38, backstop 4, pressure 2 |
| c 2 -> 4 g/s | HA | new learned | 27 | 23 | 3.73 | 5.03 -> 3.73 (23) | 0.18 / 4.5 % | 0.90 / 23 % | 0.54 | - | filled 30, backstop 11, pressure 4 |
| c 2 -> 4 g/s | device | base | 27 | 24 | 4.41 | 4.41 -> 4.41 (24) | 0.07 / 1.7 % | 0.57 / 14 % | 0.53 | - | no drive 27 |
| c 2 -> 4 g/s | device | 2023a60 | 27 | 24 | 3.96 | 4.41 -> 3.96 (24) | 0.07 / 1.8 % | 0.34 / 9 % | 0.48 | - | filled 18, pressure 16, backstop 11 |
| c 2 -> 4 g/s | device | new cautious | 27 | 24 | 3.47 | 4.41 -> 3.47 (24) | 0.10 / 2.6 % | 0.57 / 14 % | 0.48 | - | filled 23, pressure 12, backstop 6 |
| c 2 -> 4 g/s | device | new learned | 27 | 24 | 3.80 | 4.41 -> 3.80 (24) | 0.09 / 2.2 % | 0.56 / 14 % | 0.48 | - | filled 18, pressure 17, backstop 7 |
| d 4 g/s first phase, dry puck | HA | base | 27 | 24 | 9.99 | 9.99 -> 9.99 (24) | 0.02 / 0.5 % | 0.14 / 3 % | 1.20 | - | no drive 27 |
| d 4 g/s first phase, dry puck | HA | 2023a60 | 27 | 24 | 7.54 | 9.99 -> 7.54 (24) | 0.05 / 1.3 % | 0.57 / 14 % | 0.89 | - | backstop 18, filled 9 |
| d 4 g/s first phase, dry puck | HA | new cautious | 27 | 24 | 8.89 | 9.99 -> 8.89 (24) | 0.03 / 0.7 % | 0.14 / 4 % | 1.00 | - | filled 27 |
| d 4 g/s first phase, dry puck | HA | new learned | 27 | 24 | 7.56 | 9.99 -> 7.56 (24) | 0.03 / 0.7 % | 0.13 / 3 % | 0.89 | - | backstop 15, filled 12 |
| d 4 g/s first phase, dry puck | device | base | 27 | 24 | 8.71 | 8.71 -> 8.71 (24) | 0.03 / 0.8 % | 0.16 / 4 % | 1.00 | - | no drive 27 |
| d 4 g/s first phase, dry puck | device | 2023a60 | 27 | 24 | 6.11 | 8.71 -> 6.11 (24) | 0.28 / 7.0 % | 2.00 / 50 % | 0.76 | - | backstop 27 |
| d 4 g/s first phase, dry puck | device | new cautious | 27 | 24 | 8.53 | 8.71 -> 8.53 (24) | 0.03 / 0.7 % | 0.16 / 4 % | 0.96 | - | filled 18, no drive 9 |
| d 4 g/s first phase, dry puck | device | new learned | 27 | 24 | 6.98 | 8.71 -> 6.98 (24) | 0.05 / 1.3 % | 0.36 / 9 % | 0.82 | - | filled 22, backstop 5 |
| e 4 g/s, 1-s transition | HA | base | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | HA | 2023a60 | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | HA | new cautious | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | HA | new learned | 27 | 18 | 7.82 | 7.82 -> 7.82 (18) | 0.02 / 0.6 % | 0.17 / 4 % | 1.33 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | base | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | 2023a60 | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | new cautious | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| e 4 g/s, 1-s transition | device | new learned | 27 | 21 | 7.02 | 7.02 -> 7.02 (21) | 0.05 / 1.3 % | 0.29 / 7 % | 1.10 | - | no drive 27 |
| f 3 g/s, 2-bar cap | HA | base | 27 | 9 | 4.36 | 4.36 -> 4.36 (9) | 0.02 / 0.6 % | 0.13 / 4 % | 1.25 | -0.23, 0.09, 0.38 | no drive 27 |
| f 3 g/s, 2-bar cap | HA | 2023a60 | 27 | 9 | 4.39 | 4.36 -> 4.39 (9) | 0.02 / 0.7 % | 0.13 / 4 % | 1.24 | -0.18, 0.13, 0.68 | cap 16, no drive 6, filled 5 |
| f 3 g/s, 2-bar cap | HA | new cautious | 27 | 9 | 4.21 | 4.36 -> 4.21 (9) | 0.02 / 0.6 % | 0.13 / 4 % | 1.25 | -0.22, 0.10, 0.38 | cap 16, no drive 6, filled 5 |
| f 3 g/s, 2-bar cap | HA | new learned | 27 | 9 | 4.37 | 4.36 -> 4.37 (9) | 0.02 / 0.7 % | 0.13 / 4 % | 1.25 | -0.18, 0.13, 0.68 | cap 16, no drive 6, filled 5 |
| f 3 g/s, 2-bar cap | device | base | 27 | 9 | 4.71 | 4.71 -> 4.71 (9) | 0.01 / 0.3 % | 0.06 / 2 % | 1.24 | -0.32, 0.01, 0.14 | no drive 27 |
| f 3 g/s, 2-bar cap | device | 2023a60 | 27 | 9 | 4.30 | 4.71 -> 4.30 (9) | 0.01 / 0.4 % | 0.06 / 2 % | 1.21 | -0.31, 0.02, 0.14 | no drive 24, filled 2, cap 1 |
| f 3 g/s, 2-bar cap | device | new cautious | 27 | 9 | 4.61 | 4.71 -> 4.61 (9) | 0.01 / 0.3 % | 0.06 / 2 % | 1.23 | -0.32, 0.01, 0.14 | no drive 24, filled 3 |
| f 3 g/s, 2-bar cap | device | new learned | 27 | 9 | 4.64 | 4.71 -> 4.64 (9) | 0.01 / 0.3 % | 0.06 / 2 % | 1.23 | -0.32, 0.01, 0.14 | no drive 24, filled 2, cancelled 1 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 27 | 9 | 12.12 | 12.12 -> 12.12 (9) | 0.01 / 0.2 % | 0.14 / 3 % | 2.82 | -0.10, 0.10, 0.27 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | 2023a60 | 27 | 9 | 6.12 | 12.12 -> 6.12 (9) | 0.01 / 0.3 % | 0.17 / 4 % | 2.21 | -0.11, 0.09, 0.35 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new cautious | 27 | 9 | 6.24 | 12.12 -> 6.24 (9) | 0.01 / 0.3 % | 0.17 / 4 % | 2.22 | -0.10, 0.10, 0.30 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new learned | 27 | 9 | 6.24 | 12.12 -> 6.24 (9) | 0.01 / 0.3 % | 0.17 / 4 % | 2.22 | -0.10, 0.10, 0.30 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 27 | 9 | 7.15 | 7.15 -> 7.15 (9) | 0.01 / 0.3 % | 0.10 / 2 % | 2.21 | -0.20, 0.01, 0.14 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | 2023a60 | 27 | 9 | 5.95 | 7.15 -> 5.95 (9) | 0.01 / 0.2 % | 0.10 / 2 % | 2.08 | -0.20, 0.01, 0.14 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new cautious | 27 | 9 | 6.43 | 7.15 -> 6.43 (9) | 0.01 / 0.2 % | 0.06 / 2 % | 2.11 | -0.20, 0.01, 0.14 | no drive 27 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new learned | 27 | 9 | 6.43 | 7.15 -> 6.43 (9) | 0.01 / 0.2 % | 0.06 / 2 % | 2.11 | -0.20, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 27 | 27 | 10.25 | 10.25 -> 10.25 (27) | 0.11 / 5.4 % | 0.27 / 14 % | 0.82 | 0.09, 0.11, 0.27 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | 2023a60 | 27 | 27 | 4.04 | 10.25 -> 4.04 (27) | 0.34 / 17.2 % | 1.14 / 57 % | 0.53 | 0.33, 0.34, 1.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new cautious | 27 | 27 | 5.00 | 10.25 -> 5.00 (27) | 0.20 / 9.8 % | 1.10 / 55 % | 0.54 | 0.19, 0.20, 1.10 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new learned | 27 | 27 | 5.00 | 10.25 -> 5.00 (27) | 0.20 / 9.8 % | 1.10 / 55 % | 0.54 | 0.19, 0.20, 1.10 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 27 | 27 | 7.54 | 7.54 -> 7.54 (27) | 0.01 / 0.4 % | 0.14 / 7 % | 0.46 | -0.05, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | 2023a60 | 27 | 27 | 4.86 | 7.54 -> 4.86 (27) | 0.01 / 0.5 % | 0.14 / 7 % | 0.26 | -0.03, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new cautious | 27 | 27 | 5.55 | 7.54 -> 5.55 (27) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 27 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new learned | 27 | 27 | 5.55 | 7.54 -> 5.55 (27) | 0.01 / 0.6 % | 0.14 / 7 % | 0.29 | -0.03, 0.01, 0.14 | no drive 27 |
| i 100 % for 2 s, then 3 g/s | HA | base | 27 | 27 | 4.23 | 4.23 -> 4.23 (27) | 0.36 / 12.0 % | 2.36 / 79 % | 0.39 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | HA | 2023a60 | 27 | 27 | 1.91 | 4.23 -> 1.91 (27) | 1.35 / 45.0 % | 4.05 / 135 % | 0.54 | - | backstop 18, filled 9 |
| i 100 % for 2 s, then 3 g/s | HA | new cautious | 27 | 27 | 4.23 | 4.23 -> 4.23 (27) | 0.36 / 12.0 % | 2.36 / 79 % | 0.39 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | HA | new learned | 27 | 27 | 4.23 | 4.23 -> 4.23 (27) | 0.36 / 12.0 % | 2.36 / 79 % | 0.39 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | device | base | 27 | 27 | 2.76 | 2.76 -> 2.76 (27) | 0.66 / 21.9 % | 2.94 / 98 % | 0.34 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | device | 2023a60 | 27 | 27 | 1.40 | 2.76 -> 1.40 (27) | 1.47 / 49.1 % | 4.11 / 137 % | 0.51 | - | backstop 18, filled 9 |
| i 100 % for 2 s, then 3 g/s | device | new cautious | 27 | 27 | 2.76 | 2.76 -> 2.76 (27) | 0.66 / 21.9 % | 2.94 / 98 % | 0.34 | - | no drive 27 |
| i 100 % for 2 s, then 3 g/s | device | new learned | 27 | 27 | 2.76 | 2.76 -> 2.76 (27) | 0.66 / 21.9 % | 2.94 / 98 % | 0.34 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | HA | base | 27 | 27 | 1.59 | 1.59 -> 1.59 (27) | 0.97 / 32.4 % | 3.84 / 128 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | HA | 2023a60 | 27 | 27 | 0.93 | 1.59 -> 0.93 (27) | 1.62 / 53.9 % | 4.06 / 135 % | 0.52 | - | backstop 17, filled 10 |
| j 100 % for 3 s, then 3 g/s | HA | new cautious | 27 | 27 | 1.59 | 1.59 -> 1.59 (27) | 0.97 / 32.4 % | 3.84 / 128 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | HA | new learned | 27 | 27 | 1.59 | 1.59 -> 1.59 (27) | 0.97 / 32.4 % | 3.84 / 128 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | device | base | 27 | 27 | 0.95 | 0.95 -> 0.95 (27) | 1.19 / 39.8 % | 4.09 / 136 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | device | 2023a60 | 27 | 27 | 0.67 | 0.95 -> 0.67 (27) | 1.63 / 54.3 % | 4.09 / 136 % | 0.47 | - | backstop 13, filled 11, no drive 3 |
| j 100 % for 3 s, then 3 g/s | device | new cautious | 27 | 27 | 0.95 | 0.95 -> 0.95 (27) | 1.19 / 39.8 % | 4.09 / 136 % | 0.35 | - | no drive 27 |
| j 100 % for 3 s, then 3 g/s | device | new learned | 27 | 27 | 0.95 | 0.95 -> 0.95 (27) | 1.19 / 39.8 % | 4.09 / 136 % | 0.35 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | HA | base | 27 | 17 | 1.22 | 1.22 -> 1.22 (17) | 0.39 / 9.7 % | 2.49 / 62 % | 0.72 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | HA | 2023a60 | 27 | 18 | 0.75 | 1.22 -> 0.71 (17) | 0.96 / 23.9 % | 3.48 / 87 % | 0.79 | - | backstop 21, filled 6 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new cautious | 27 | 17 | 1.22 | 1.22 -> 1.22 (17) | 0.39 / 9.7 % | 2.49 / 62 % | 0.72 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | HA | new learned | 27 | 17 | 1.22 | 1.22 -> 1.22 (17) | 0.39 / 9.7 % | 2.49 / 62 % | 0.72 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | device | base | 27 | 21 | 1.96 | 1.96 -> 1.96 (21) | 0.43 / 10.7 % | 2.48 / 62 % | 0.53 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | device | 2023a60 | 27 | 20 | 1.23 | 1.51 -> 1.23 (20) | 0.97 / 24.2 % | 3.43 / 86 % | 0.66 | - | backstop 23, filled 4 |
| k pause, 100 % for 2 s, then 4 g/s | device | new cautious | 27 | 21 | 1.96 | 1.96 -> 1.96 (21) | 0.43 / 10.7 % | 2.48 / 62 % | 0.53 | - | no drive 27 |
| k pause, 100 % for 2 s, then 4 g/s | device | new learned | 27 | 21 | 1.96 | 1.96 -> 1.96 (21) | 0.43 / 10.7 % | 2.48 / 62 % | 0.53 | - | no drive 27 |
| l built-in Allongé | HA | base | 27 | 18 | 0.83 | 0.83 -> 0.83 (18) | 0.30 / 6.6 % | 1.73 / 38 % | 0.40 | - | no drive 27 |
| l built-in Allongé | HA | 2023a60 | 27 | 18 | 0.75 | 0.83 -> 0.75 (18) | 0.76 / 16.9 % | 3.07 / 68 % | 0.45 | - | backstop 23, filled 2, no drive 2 |
| l built-in Allongé | HA | new cautious | 27 | 18 | 0.83 | 0.83 -> 0.83 (18) | 0.30 / 6.6 % | 1.73 / 38 % | 0.40 | - | no drive 27 |
| l built-in Allongé | HA | new learned | 27 | 18 | 0.83 | 0.83 -> 0.83 (18) | 0.30 / 6.6 % | 1.73 / 38 % | 0.40 | - | no drive 27 |
| l built-in Allongé | device | base | 27 | 18 | 0.79 | 0.79 -> 0.79 (18) | 0.32 / 7.2 % | 1.74 / 39 % | 0.39 | - | no drive 27 |
| l built-in Allongé | device | 2023a60 | 27 | 18 | 0.74 | 0.79 -> 0.74 (18) | 0.76 / 17.0 % | 3.06 / 68 % | 0.46 | - | backstop 23, filled 2, no drive 2 |
| l built-in Allongé | device | new cautious | 27 | 18 | 0.79 | 0.79 -> 0.79 (18) | 0.32 / 7.2 % | 1.74 / 39 % | 0.39 | - | no drive 27 |
| l built-in Allongé | device | new learned | 27 | 18 | 0.79 | 0.79 -> 0.79 (18) | 0.32 / 7.2 % | 1.74 / 39 % | 0.39 | - | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 27 | 21 | 3.13 | 3.13 -> 3.13 (21) | 0.30 / 10.0 % | 1.51 / 50 % | 0.65 | 0.08, 0.30, 1.51 | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | 2023a60 | 27 | 21 | 1.69 | 3.13 -> 1.69 (21) | 0.42 / 14.1 % | 1.60 / 53 % | 0.56 | 0.20, 0.42, 1.60 | phase_end 16, filled 11 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new cautious | 27 | 21 | 2.36 | 3.13 -> 2.36 (21) | 0.32 / 10.7 % | 1.44 / 48 % | 0.53 | 0.10, 0.32, 1.44 | filled 23, phase_end 4 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new learned | 27 | 21 | 1.70 | 3.13 -> 1.70 (21) | 0.41 / 13.5 % | 1.60 / 53 % | 0.55 | 0.18, 0.41, 1.60 | phase_end 14, filled 13 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 27 | 21 | 1.60 | 1.60 -> 1.60 (21) | 0.43 / 14.5 % | 1.28 / 43 % | 0.54 | 0.21, 0.43, 1.28 | no drive 27 |
| m 4 g/s for 1 s, then 3 bar pressure | device | 2023a60 | 27 | 21 | 0.91 | 1.60 -> 0.91 (21) | 0.86 / 28.8 % | 2.28 / 76 % | 0.61 | 0.64, 0.86, 2.28 | cancelled 17, pressure 7, filled 3 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new cautious | 27 | 21 | 0.98 | 1.60 -> 0.98 (21) | 0.46 / 15.4 % | 1.34 / 45 % | 0.46 | 0.24, 0.46, 1.34 | filled 14, cancelled 11, pressure 2 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new learned | 27 | 21 | 0.91 | 1.60 -> 0.91 (21) | 0.55 / 18.5 % | 1.45 / 48 % | 0.48 | 0.33, 0.55, 1.45 | cancelled 17, pressure 7, filled 3 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.31 / 10.2 % | 1.15 / 38 % | 1.16 | -0.10, 0.10, 0.50 | no drive 27 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | 2023a60 | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.26 / 8.7 % | 1.11 / 37 % | 1.15 | -0.10, 0.10, 0.49 | cap 21, filled 6 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new cautious | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.28 / 9.3 % | 1.02 / 34 % | 1.15 | -0.11, 0.10, 0.49 | cap 16, filled 11 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new learned | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.25 / 8.4 % | 1.00 / 33 % | 1.14 | -0.11, 0.10, 0.49 | cap 20, filled 7 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.30 / 10.0 % | 1.04 / 35 % | 1.05 | -0.21, 0.01, 0.05 | no drive 27 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | 2023a60 | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.31 / 10.2 % | 1.05 / 35 % | 1.03 | -0.21, 0.01, 0.05 | no drive 17, cancelled 6, filled 3, cap 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new cautious | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.30 / 10.1 % | 1.04 / 35 % | 1.04 | -0.21, 0.01, 0.05 | no drive 17, cancelled 6, filled 4 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new learned | 27 | 9 | 0.00 | 0.00 -> 0.00 (9) | 0.30 / 10.0 % | 1.04 / 35 % | 1.05 | -0.21, 0.01, 0.05 | no drive 17, cancelled 7, filled 3 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.3 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | HA | 2023a60 | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.4 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new cautious | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.3 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new learned | 27 | 27 | 0.11 | 0.11 -> 0.11 (27) | 1.21 / 60.3 % | 2.41 / 120 % | 0.59 | 1.20, 1.21, 2.41 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.04 / 2 % | 0.13 | -0.07, 0.00, 0.04 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | 2023a60 | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.03 / 2 % | 0.11 | -0.06, 0.00, 0.03 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | new cautious | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.04 / 2 % | 0.13 | -0.07, 0.00, 0.04 | no drive 27 |
| o 100 % twice, 2-bar cap then 2-bar | device | new learned | 27 | 25 | 0.01 | 0.01 -> 0.01 (25) | 0.00 / 0.1 % | 0.04 / 2 % | 0.13 | -0.07, 0.00, 0.04 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | 2023a60 | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new cautious | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new learned | 27 | 20 | 0.25 | 0.25 -> 0.25 (20) | 0.87 / 28.9 % | 2.28 / 76 % | 0.72 | 0.64, 0.87, 2.28 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | 2023a60 | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.3 % | 0.07 / 2 % | 0.25 | -0.24, 0.01, 0.07 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | new cautious | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 27 |
| p 100 % twice, 3-bar cap then 3-bar | device | new learned | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.07 / 2 % | 0.26 | -0.23, 0.01, 0.07 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | 2023a60 | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new cautious | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new learned | 27 | 18 | 0.10 | 0.10 -> 0.10 (18) | 0.35 / 11.5 % | 1.13 / 38 % | 0.91 | 0.10, 0.35, 1.13 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.06 / 2 % | 0.82 | -0.23, 0.01, 0.06 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | 2023a60 | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.3 % | 0.06 / 2 % | 0.82 | -0.24, 0.01, 0.06 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new cautious | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.06 / 2 % | 0.82 | -0.23, 0.01, 0.06 | no drive 27 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new learned | 27 | 21 | 0.01 | 0.01 -> 0.01 (21) | 0.01 / 0.4 % | 0.06 / 2 % | 0.82 | -0.23, 0.01, 0.06 | no drive 27 |

### Cap cases with the learned strength, noisy sensor

*1.7.0b1 learning rule; the rule of this tree: [`anschub_lernen.md`](anschub_lernen.md).*

| case | path | state | runs | reach 90 % | t90 s | paired t90 s, base -> state (n) | overshoot mean | overshoot worst | MAE | max over cap bar: mean, mean above 0, worst | drive end |
|---|---|---|---|---|---|---|---|---|---|---|---|
| f 3 g/s, 2-bar cap | HA | base | 81 | 27 | 5.80 | 5.80 -> 5.80 (27) | 0.09 / 3.1 % | 0.98 / 33 % | 1.32 | -0.17, 0.11, 1.01 | no drive 81 |
| f 3 g/s, 2-bar cap | HA | new learned | 81 | 27 | 5.71 | 5.80 -> 5.71 (27) | 0.09 / 3.1 % | 0.98 / 33 % | 1.32 | -0.15, 0.13, 1.01 | cap 49, filled 18, no drive 14 |
| f 3 g/s, 2-bar cap | device | base | 81 | 27 | 5.29 | 5.29 -> 5.29 (27) | 0.06 / 1.9 % | 0.75 / 25 % | 1.28 | -0.31, 0.02, 0.31 | no drive 81 |
| f 3 g/s, 2-bar cap | device | new learned | 81 | 27 | 5.21 | 5.29 -> 5.21 (27) | 0.06 / 1.8 % | 0.75 / 25 % | 1.27 | -0.31, 0.02, 0.31 | no drive 69, filled 7, cancelled 4, cap 1 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | base | 81 | 19 | 13.61 | 13.61 -> 13.61 (19) | 0.06 / 1.6 % | 1.05 / 26 % | 2.96 | -0.12, 0.07, 0.59 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | HA | new learned | 81 | 26 | 7.80 | 13.61 -> 6.42 (19) | 0.12 / 2.9 % | 1.29 / 32 % | 2.29 | -0.09, 0.07, 0.59 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | base | 81 | 27 | 7.95 | 7.95 -> 7.95 (27) | 0.07 / 1.8 % | 1.00 / 25 % | 2.26 | -0.19, 0.01, 0.31 | no drive 81 |
| g 4 g/s, 2-bar cap, 2-s ramp | device | new learned | 81 | 27 | 7.27 | 7.95 -> 7.27 (27) | 0.07 / 1.7 % | 1.00 / 25 % | 2.16 | -0.20, 0.01, 0.31 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | base | 81 | 78 | 11.07 | 11.07 -> 11.07 (78) | 0.08 / 4.1 % | 0.59 / 30 % | 0.86 | 0.05, 0.08, 0.59 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | HA | new learned | 81 | 80 | 5.22 | 11.01 -> 5.01 (77) | 0.17 / 8.5 % | 1.18 / 59 % | 0.55 | 0.15, 0.17, 1.18 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | base | 81 | 81 | 7.71 | 7.71 -> 7.71 (81) | 0.01 / 0.6 % | 0.31 / 15 % | 0.48 | -0.06, 0.01, 0.31 | no drive 81 |
| h 100 %, 2-bar cap, 1.5-s ramp | device | new learned | 81 | 81 | 5.39 | 7.71 -> 5.39 (81) | 0.01 / 0.6 % | 0.31 / 15 % | 0.32 | -0.05, 0.01, 0.31 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | base | 81 | 62 | 2.45 | 2.45 -> 2.45 (62) | 0.29 / 9.8 % | 1.46 / 49 % | 0.58 | 0.07, 0.29, 1.46 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | HA | new learned | 81 | 63 | 1.67 | 2.45 -> 1.60 (62) | 0.40 / 13.2 % | 1.51 / 50 % | 0.52 | 0.17, 0.40, 1.51 | filled 43, phase_end 38 |
| m 4 g/s for 1 s, then 3 bar pressure | device | base | 81 | 63 | 1.49 | 1.49 -> 1.49 (63) | 0.49 / 16.4 % | 1.65 / 55 % | 0.54 | 0.27, 0.49, 1.65 | no drive 81 |
| m 4 g/s for 1 s, then 3 bar pressure | device | new learned | 81 | 63 | 0.95 | 1.49 -> 0.95 (63) | 0.55 / 18.3 % | 1.80 / 60 % | 0.48 | 0.33, 0.55, 1.80 | cancelled 46, filled 18, pressure 16, no drive 1 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.28 / 9.4 % | 1.63 / 54 % | 1.21 | -0.06, 0.14, 1.47 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | HA | new learned | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.27 / 8.9 % | 1.62 / 54 % | 1.21 | -0.07, 0.13, 1.47 | cap 59, filled 22 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | base | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 11.0 % | 1.74 / 58 % | 1.10 | -0.23, 0.00, 0.00 | no drive 81 |
| n 4 g/s then 3 g/s, both with a 2-bar cap | device | new learned | 81 | 27 | 0.00 | 0.00 -> 0.00 (27) | 0.33 / 11.0 % | 1.72 / 57 % | 1.10 | -0.23, 0.00, 0.00 | no drive 49, cancelled 25, filled 6, cap 1 |
| o 100 % twice, 2-bar cap then 2-bar | HA | base | 81 | 78 | 0.28 | 0.28 -> 0.28 (78) | 1.17 / 58.7 % | 2.43 / 121 % | 0.64 | 1.15, 1.17, 2.43 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | HA | new learned | 81 | 78 | 0.28 | 0.28 -> 0.28 (78) | 1.17 / 58.7 % | 2.43 / 121 % | 0.64 | 1.15, 1.17, 2.43 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | base | 81 | 78 | 0.08 | 0.08 -> 0.08 (78) | 0.00 / 0.0 % | 0.02 / 1 % | 0.16 | -0.08, 0.00, 0.02 | no drive 81 |
| o 100 % twice, 2-bar cap then 2-bar | device | new learned | 81 | 78 | 0.08 | 0.08 -> 0.08 (78) | 0.00 / 0.0 % | 0.02 / 1 % | 0.16 | -0.08, 0.00, 0.02 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | base | 81 | 59 | 0.23 | 0.23 -> 0.23 (59) | 0.88 / 29.3 % | 2.29 / 76 % | 0.71 | 0.65, 0.88, 2.29 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | HA | new learned | 81 | 59 | 0.23 | 0.23 -> 0.23 (59) | 0.88 / 29.3 % | 2.29 / 76 % | 0.71 | 0.65, 0.88, 2.29 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | base | 81 | 60 | 0.22 | 0.22 -> 0.22 (60) | 0.00 / 0.0 % | 0.00 / 0 % | 0.28 | -0.27, 0.00, -0.01 | no drive 81 |
| p 100 % twice, 3-bar cap then 3-bar | device | new learned | 81 | 60 | 0.22 | 0.22 -> 0.22 (60) | 0.00 / 0.0 % | 0.00 / 0 % | 0.28 | -0.27, 0.00, -0.01 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | base | 81 | 55 | 0.07 | 0.07 -> 0.07 (55) | 0.34 / 11.3 % | 1.18 / 39 % | 0.90 | 0.09, 0.34, 1.18 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | HA | new learned | 81 | 55 | 0.07 | 0.07 -> 0.07 (55) | 0.34 / 11.3 % | 1.18 / 39 % | 0.90 | 0.09, 0.34, 1.18 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | base | 81 | 55 | 0.02 | 0.02 -> 0.02 (55) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.27, 0.00, -0.01 | no drive 81 |
| q 100 % twice, 3-bar cap then 2-bar (over the first) | device | new learned | 81 | 55 | 0.02 | 0.02 -> 0.02 (55) | 0.00 / 0.0 % | 0.00 / 0 % | 0.86 | -0.27, 0.00, -0.01 | no drive 81 |

Strength learned over the 162 machine/path pairs: median 1.75, 0.40 to 2.00 s (start 1.00).

### Other machines (model error 0 %, 9 plants each)

| machine | case | path | strength learned | base: overshoot mean / worst %, t90 s (reach) | 2023a60: overshoot mean / worst %, t90 s (reach) | new: overshoot mean / worst %, t90 s (reach) |
|---|---|---|---|---|---|---|
| fit | a | HA | no | 0.1 / 0, 8.47 (6/9) | 0.3 / 2, 6.44 (6/9) | 0.4 / 2, 7.52 (6/9) |
| fit | a | HA | yes | 0.1 / 0, 8.47 (6/9) | 0.3 / 2, 6.44 (6/9) | 0.3 / 2, 6.44 (6/9) |
| fit | a | device | no | 0.5 / 4, 7.60 (7/9) | 1.1 / 4, 6.18 (7/9) | 0.9 / 4, 6.84 (7/9) |
| fit | a | device | yes | 0.5 / 4, 7.60 (7/9) | 1.1 / 4, 6.18 (7/9) | 1.1 / 4, 6.18 (7/9) |
| fit | b | HA | no | 2.3 / 14, 9.19 (9/9) | 0.9 / 4, 6.63 (6/9) | 2.2 / 12, 9.08 (9/9) |
| fit | b | HA | yes | 2.3 / 14, 9.19 (9/9) | 0.9 / 4, 6.63 (6/9) | 0.9 / 4, 7.69 (7/9) |
| fit | b | device | no | 4.6 / 23, 7.40 (9/9) | 1.8 / 4, 6.25 (8/9) | 2.9 / 8, 7.90 (9/9) |
| fit | b | device | yes | 4.6 / 23, 7.40 (9/9) | 1.8 / 4, 6.25 (8/9) | 2.4 / 5, 6.50 (8/9) |
| fit | c | HA | no | 4.1 / 11, 5.03 (8/9) | 4.5 / 14, 4.04 (8/9) | 3.8 / 14, 4.28 (8/9) |
| fit | c | HA | yes | 4.1 / 11, 5.03 (8/9) | 4.5 / 14, 4.04 (8/9) | 3.7 / 11, 4.07 (8/9) |
| fit | c | device | no | 3.8 / 14, 4.63 (8/9) | 2.2 / 8, 4.48 (8/9) | 4.3 / 14, 3.83 (8/9) |
| fit | c | device | yes | 3.8 / 14, 4.63 (8/9) | 2.2 / 8, 4.48 (8/9) | 3.4 / 14, 4.17 (8/9) |
| fit | d | HA | no | 0.4 / 2, 10.56 (8/9) | 0.4 / 1, 8.12 (8/9) | 0.8 / 2, 9.40 (8/9) |
| fit | d | HA | yes | 0.4 / 2, 10.56 (8/9) | 0.4 / 1, 8.12 (8/9) | 0.4 / 1, 8.09 (8/9) |
| fit | d | device | no | 1.0 / 3, 9.31 (8/9) | 4.9 / 31, 6.50 (8/9) | 0.5 / 2, 9.13 (8/9) |
| fit | d | device | yes | 1.0 / 3, 9.31 (8/9) | 4.9 / 31, 6.50 (8/9) | 0.8 / 5, 7.18 (8/9) |
| stiff C0.6 | a | HA | no | 0.6 / 3, 6.14 (7/9) | 0.1 / 1, 5.03 (7/9) | 0.3 / 2, 6.39 (8/9) |
| stiff C0.6 | a | HA | yes | 0.6 / 3, 6.14 (7/9) | 0.1 / 1, 5.03 (7/9) | 0.1 / 1, 6.34 (8/9) |
| stiff C0.6 | a | device | no | 1.0 / 3, 6.09 (8/9) | 1.2 / 4, 5.56 (8/9) | 1.2 / 4, 5.56 (8/9) |
| stiff C0.6 | a | device | yes | 1.0 / 3, 6.09 (8/9) | 1.2 / 4, 5.56 (8/9) | 1.2 / 4, 5.56 (8/9) |
| stiff C0.6 | b | HA | no | 3.1 / 15, 6.26 (9/9) | 2.0 / 5, 4.52 (9/9) | 2.6 / 6, 5.77 (9/9) |
| stiff C0.6 | b | HA | yes | 3.1 / 15, 6.26 (9/9) | 2.0 / 5, 4.52 (9/9) | 2.1 / 6, 5.59 (9/9) |
| stiff C0.6 | b | device | no | 1.7 / 5, 5.52 (9/9) | 1.9 / 7, 4.90 (9/9) | 2.1 / 7, 4.72 (9/9) |
| stiff C0.6 | b | device | yes | 1.7 / 5, 5.52 (9/9) | 1.9 / 7, 4.90 (9/9) | 1.9 / 7, 4.90 (9/9) |
| stiff C0.6 | c | HA | no | 0.7 / 3, 6.13 (8/9) | 2.8 / 10, 2.65 (8/9) | 1.0 / 4, 2.95 (8/9) |
| stiff C0.6 | c | HA | yes | 0.7 / 3, 6.13 (8/9) | 2.8 / 10, 2.65 (8/9) | 2.4 / 10, 2.83 (8/9) |
| stiff C0.6 | c | device | no | 0.3 / 2, 5.18 (8/9) | 0.3 / 1, 3.10 (7/9) | 0.9 / 4, 3.03 (7/9) |
| stiff C0.6 | c | device | yes | 0.3 / 2, 5.18 (8/9) | 0.3 / 1, 3.10 (7/9) | 0.4 / 2, 4.28 (8/9) |
| stiff C0.6 | d | HA | no | 0.5 / 2, 8.50 (8/9) | 0.6 / 2, 6.38 (8/9) | 0.6 / 2, 7.53 (8/9) |
| stiff C0.6 | d | HA | yes | 0.5 / 2, 8.50 (8/9) | 0.6 / 2, 6.38 (8/9) | 0.6 / 2, 6.79 (8/9) |
| stiff C0.6 | d | device | no | 0.2 / 1, 7.40 (8/9) | 7.0 / 38, 4.84 (8/9) | 0.9 / 2, 7.24 (8/9) |
| stiff C0.6 | d | device | yes | 0.2 / 1, 7.40 (8/9) | 7.0 / 38, 4.84 (8/9) | 1.9 / 13, 4.85 (8/9) |
| soft C4 | a | HA | no | 4.9 / 19, 9.17 (7/9) | 0.2 / 2, 10.89 (7/9) | 0.3 / 3, 9.90 (5/9) |
| soft C4 | a | HA | yes | 4.9 / 19, 9.17 (7/9) | 0.2 / 2, 10.89 (7/9) | 0.2 / 2, 10.93 (7/9) |
| soft C4 | a | device | no | 2.3 / 14, 9.08 (7/9) | 0.9 / 6, 8.79 (6/9) | 1.0 / 6, 8.74 (6/9) |
| soft C4 | a | device | yes | 2.3 / 14, 9.08 (7/9) | 0.9 / 6, 8.79 (6/9) | 0.9 / 6, 8.88 (6/9) |
| soft C4 | b | HA | no | 8.5 / 20, 9.10 (9/9) | 3.1 / 10, 10.05 (9/9) | 9.7 / 20, 8.97 (9/9) |
| soft C4 | b | HA | yes | 8.5 / 20, 9.10 (9/9) | 3.1 / 10, 10.05 (9/9) | 3.4 / 10, 10.02 (9/9) |
| soft C4 | b | device | no | 7.9 / 19, 8.36 (8/9) | 3.4 / 10, 10.01 (9/9) | 7.3 / 18, 9.28 (9/9) |
| soft C4 | b | device | yes | 7.9 / 19, 8.36 (8/9) | 3.4 / 10, 10.01 (9/9) | 4.1 / 12, 9.90 (9/9) |
| soft C4 | c | HA | no | 10.4 / 37, 5.83 (8/9) | 7.3 / 14, 5.00 (8/9) | 6.7 / 16, 5.45 (8/9) |
| soft C4 | c | HA | yes | 10.4 / 37, 5.83 (8/9) | 7.3 / 14, 5.00 (8/9) | 6.7 / 14, 5.10 (8/9) |
| soft C4 | c | device | no | 6.6 / 14, 6.08 (8/9) | 6.0 / 14, 5.15 (8/9) | 6.0 / 14, 6.24 (8/9) |
| soft C4 | c | device | yes | 6.6 / 14, 6.08 (8/9) | 6.0 / 14, 5.15 (8/9) | 6.1 / 14, 5.24 (8/9) |
| soft C4 | d | HA | no | 1.8 / 5, 12.34 (7/9) | 1.2 / 5, 11.32 (8/9) | 0.9 / 4, 11.12 (7/9) |
| soft C4 | d | HA | yes | 1.8 / 5, 12.34 (7/9) | 1.2 / 5, 11.32 (8/9) | 1.4 / 7, 11.71 (8/9) |
| soft C4 | d | device | no | 1.3 / 5, 12.25 (8/9) | 3.4 / 15, 9.58 (8/9) | 0.8 / 3, 12.10 (8/9) |
| soft C4 | d | device | yes | 1.3 / 5, 12.25 (8/9) | 3.4 / 15, 9.58 (8/9) | 1.7 / 6, 11.40 (8/9) |
| fast cup 0.6 s | a | HA | no | 2.1 / 15, 6.24 (7/9) | 13.0 / 41, 2.00 (6/9) | 4.4 / 19, 3.09 (6/9) |
| fast cup 0.6 s | a | HA | yes | 2.1 / 15, 6.24 (7/9) | 13.0 / 41, 2.00 (6/9) | 5.0 / 16, 2.02 (6/9) |
| fast cup 0.6 s | a | device | no | 3.1 / 13, 5.49 (7/9) | 8.8 / 27, 3.62 (7/9) | 5.3 / 27, 4.07 (7/9) |
| fast cup 0.6 s | a | device | yes | 3.1 / 13, 5.49 (7/9) | 8.8 / 27, 3.62 (7/9) | 7.7 / 23, 3.65 (7/9) |
| fast cup 0.6 s | b | HA | no | 2.7 / 15, 6.85 (9/9) | 14.2 / 47, 3.59 (7/9) | 2.6 / 16, 6.03 (8/9) |
| fast cup 0.6 s | b | HA | yes | 2.7 / 15, 6.85 (9/9) | 14.2 / 47, 3.59 (7/9) | 3.2 / 16, 3.85 (7/9) |
| fast cup 0.6 s | b | device | no | 4.1 / 12, 6.35 (9/9) | 10.6 / 28, 4.73 (9/9) | 4.6 / 15, 5.50 (9/9) |
| fast cup 0.6 s | b | device | yes | 4.1 / 12, 6.35 (9/9) | 10.6 / 28, 4.73 (9/9) | 3.8 / 12, 5.03 (9/9) |
| fast cup 0.6 s | c | HA | no | 0.1 / 1, 4.94 (8/9) | 11.6 / 38, 3.46 (8/9) | 4.2 / 15, 3.61 (8/9) |
| fast cup 0.6 s | c | HA | yes | 0.1 / 1, 4.94 (8/9) | 11.6 / 38, 3.46 (8/9) | 4.8 / 14, 3.47 (8/9) |
| fast cup 0.6 s | c | device | no | 0.3 / 2, 4.15 (8/9) | 3.1 / 7, 3.86 (8/9) | 3.0 / 8, 3.68 (8/9) |
| fast cup 0.6 s | c | device | yes | 0.3 / 2, 4.15 (8/9) | 3.1 / 7, 3.86 (8/9) | 3.1 / 9, 3.87 (8/9) |
| fast cup 0.6 s | d | HA | no | 0.6 / 2, 8.40 (8/9) | 6.9 / 32, 6.03 (8/9) | 0.8 / 3, 7.36 (8/9) |
| fast cup 0.6 s | d | HA | yes | 0.6 / 2, 8.40 (8/9) | 6.9 / 32, 6.03 (8/9) | 0.8 / 2, 6.81 (8/9) |
| fast cup 0.6 s | d | device | no | 0.2 / 1, 7.10 (8/9) | 18.3 / 80, 4.92 (8/9) | 0.9 / 3, 6.90 (8/9) |
| fast cup 0.6 s | d | device | yes | 0.2 / 1, 7.10 (8/9) | 18.3 / 80, 4.92 (8/9) | 0.9 / 3, 6.08 (8/9) |
| slow cup 3 s | a | HA | no | 5.7 / 21, 7.78 (6/9) | 1.7 / 10, 9.35 (6/9) | 1.7 / 10, 9.63 (6/9) |
| slow cup 3 s | a | HA | yes | 5.7 / 21, 7.78 (6/9) | 1.7 / 10, 9.35 (6/9) | 1.7 / 10, 9.33 (6/9) |
| slow cup 3 s | a | device | no | 6.0 / 31, 7.52 (6/9) | 2.7 / 10, 7.02 (6/9) | 2.7 / 10, 8.44 (7/9) |
| slow cup 3 s | a | device | yes | 6.0 / 31, 7.52 (6/9) | 2.7 / 10, 7.02 (6/9) | 2.7 / 10, 7.02 (6/9) |
| slow cup 3 s | b | HA | no | 9.5 / 25, 9.90 (9/9) | 5.2 / 15, 10.47 (9/9) | 7.9 / 15, 9.55 (9/9) |
| slow cup 3 s | b | HA | yes | 9.5 / 25, 9.90 (9/9) | 5.2 / 15, 10.47 (9/9) | 5.2 / 15, 10.41 (9/9) |
| slow cup 3 s | b | device | no | 15.6 / 46, 8.19 (9/9) | 6.6 / 12, 8.50 (9/9) | 7.4 / 14, 8.35 (9/9) |
| slow cup 3 s | b | device | yes | 15.6 / 46, 8.19 (9/9) | 6.6 / 12, 8.50 (9/9) | 7.1 / 12, 8.43 (9/9) |
| slow cup 3 s | c | HA | no | 9.0 / 22, 6.28 (8/9) | 6.2 / 14, 5.25 (8/9) | 6.4 / 16, 5.98 (8/9) |
| slow cup 3 s | c | HA | yes | 9.0 / 22, 6.28 (8/9) | 6.2 / 14, 5.25 (8/9) | 6.3 / 14, 5.40 (8/9) |
| slow cup 3 s | c | device | no | 6.4 / 22, 5.89 (8/9) | 5.2 / 14, 5.39 (8/9) | 6.0 / 20, 5.24 (8/9) |
| slow cup 3 s | c | device | yes | 6.4 / 22, 5.89 (8/9) | 5.2 / 14, 5.39 (8/9) | 5.2 / 14, 5.34 (8/9) |
| slow cup 3 s | d | HA | no | 1.9 / 4, 11.98 (7/9) | 1.9 / 5, 10.96 (8/9) | 1.5 / 4, 10.87 (7/9) |
| slow cup 3 s | d | HA | yes | 1.9 / 4, 11.98 (7/9) | 1.9 / 5, 10.96 (8/9) | 2.0 / 5, 10.99 (8/9) |
| slow cup 3 s | d | device | no | 1.1 / 4, 11.93 (8/9) | 1.3 / 3, 8.99 (8/9) | 1.6 / 5, 11.77 (8/9) |
| slow cup 3 s | d | device | yes | 1.1 / 4, 11.93 (8/9) | 1.3 / 3, 8.99 (8/9) | 1.2 / 3, 10.87 (8/9) |
| stiff + fast | a | HA | no | 0.3 / 2, 4.63 (8/9) | 22.7 / 78, 3.17 (8/9) | 14.5 / 35, 3.18 (8/9) |
| stiff + fast | a | HA | yes | 0.3 / 2, 4.63 (8/9) | 22.7 / 78, 3.17 (8/9) | 5.9 / 20, 3.17 (8/9) |
| stiff + fast | a | device | no | 0.6 / 2, 4.10 (8/9) | 6.9 / 30, 3.31 (8/9) | 6.9 / 30, 3.31 (8/9) |
| stiff + fast | a | device | yes | 0.6 / 2, 4.10 (8/9) | 6.9 / 30, 3.31 (8/9) | 4.9 / 12, 3.31 (8/9) |
| stiff + fast | b | HA | no | 1.2 / 4, 4.18 (9/9) | 41.6 / 82, 2.45 (9/9) | 15.2 / 53, 2.76 (9/9) |
| stiff + fast | b | HA | yes | 1.2 / 4, 4.18 (9/9) | 41.6 / 82, 2.45 (9/9) | 4.9 / 18, 2.76 (9/9) |
| stiff + fast | b | device | no | 1.3 / 4, 3.54 (9/9) | 24.4 / 73, 1.43 (9/9) | 16.6 / 45, 2.20 (9/9) |
| stiff + fast | b | device | yes | 1.3 / 4, 3.54 (9/9) | 24.4 / 73, 1.43 (9/9) | 9.1 / 21, 2.32 (9/9) |
| stiff + fast | c | HA | no | 1.2 / 4, 4.10 (8/9) | 18.8 / 54, 1.40 (8/9) | 9.8 / 23, 2.47 (8/9) |
| stiff + fast | c | HA | yes | 1.2 / 4, 4.10 (8/9) | 18.8 / 54, 1.40 (8/9) | 5.8 / 18, 1.40 (8/9) |
| stiff + fast | c | device | no | 0.8 / 2, 3.98 (8/9) | 1.5 / 8, 1.49 (8/9) | 2.4 / 8, 1.49 (8/9) |
| stiff + fast | c | device | yes | 0.8 / 2, 3.98 (8/9) | 1.5 / 8, 1.49 (8/9) | 1.4 / 8, 1.52 (8/9) |
| stiff + fast | d | HA | no | 0.7 / 2, 6.49 (8/9) | 16.3 / 54, 4.20 (8/9) | 2.8 / 20, 4.98 (8/9) |
| stiff + fast | d | HA | yes | 0.7 / 2, 6.49 (8/9) | 16.3 / 54, 4.20 (8/9) | 0.8 / 5, 5.14 (8/9) |
| stiff + fast | d | device | no | 0.8 / 2, 5.00 (8/9) | 28.0 / 91, 3.60 (8/9) | 0.8 / 2, 4.82 (8/9) |
| stiff + fast | d | device | yes | 0.8 / 2, 5.00 (8/9) | 28.0 / 91, 3.60 (8/9) | 18.3 / 68, 4.37 (8/9) |
| soft + slow | a | HA | no | 8.9 / 21, 8.36 (6/9) | 5.9 / 21, 10.00 (6/9) | 8.1 / 21, 8.83 (6/9) |
| soft + slow | a | HA | yes | 8.9 / 21, 8.36 (6/9) | 5.9 / 21, 10.00 (6/9) | 6.2 / 21, 9.88 (6/9) |
| soft + slow | a | device | no | 8.6 / 27, 8.44 (6/9) | 4.6 / 23, 9.18 (6/9) | 4.6 / 23, 9.41 (6/9) |
| soft + slow | a | device | yes | 8.6 / 27, 8.44 (6/9) | 4.6 / 23, 9.18 (6/9) | 5.2 / 23, 9.02 (6/9) |
| soft + slow | b | HA | no | 13.9 / 27, 8.98 (9/9) | 11.2 / 17, 9.09 (9/9) | 13.1 / 24, 8.83 (9/9) |
| soft + slow | b | HA | yes | 13.9 / 27, 8.98 (9/9) | 11.2 / 17, 9.09 (9/9) | 11.7 / 18, 9.01 (9/9) |
| soft + slow | b | device | no | 14.2 / 28, 6.69 (8/9) | 11.1 / 23, 6.88 (8/9) | 13.9 / 27, 6.71 (8/9) |
| soft + slow | b | device | yes | 14.2 / 28, 6.69 (8/9) | 11.1 / 23, 6.88 (8/9) | 11.3 / 23, 6.95 (8/9) |
| soft + slow | c | HA | no | 10.4 / 37, 7.40 (8/9) | 6.4 / 20, 6.48 (8/9) | 6.7 / 20, 7.09 (8/9) |
| soft + slow | c | HA | yes | 10.4 / 37, 7.40 (8/9) | 6.4 / 20, 6.48 (8/9) | 6.4 / 20, 6.82 (8/9) |
| soft + slow | c | device | no | 8.8 / 28, 7.60 (8/9) | 6.0 / 19, 6.82 (8/9) | 5.7 / 17, 7.72 (8/9) |
| soft + slow | c | device | yes | 8.8 / 28, 7.60 (8/9) | 6.0 / 19, 6.82 (8/9) | 6.5 / 20, 6.90 (8/9) |
| soft + slow | d | HA | no | 1.3 / 7, 13.48 (6/9) | 1.6 / 4, 11.36 (6/9) | 1.4 / 5, 12.43 (6/9) |
| soft + slow | d | HA | yes | 1.3 / 7, 13.48 (6/9) | 1.6 / 4, 11.36 (6/9) | 1.3 / 4, 11.99 (6/9) |
| soft + slow | d | device | no | 1.7 / 4, 12.33 (6/9) | 1.5 / 4, 10.77 (7/9) | 1.8 / 5, 12.14 (6/9) |
| soft + slow | d | device | yes | 1.7 / 4, 12.33 (6/9) | 1.5 / 4, 10.77 (7/9) | 2.2 / 5, 11.58 (6/9) |
