# Flow feed-forward simulation (1.5.0b1, decision 0089)

Base: 1.4.3 (e6a6bff), the scale controller. New: the flow feed-forward with a pressure sensor. Harness: `tests/sim/fluss_vorsteuerung_sim.py` (plant: `pressure_sim.Machine`, calibrated line and sensor, gradual puck seal; the integration's scale pipeline). Each case runs 27 plants (nominal plus 26 drawn from 672 combinations, the same for base and new); case e draws 81 because few plants are feasible under its cap. Only runs where the plant can deliver the target (feasible) count; a plant that channels must deliver it before and after the channel. Values are base / new. Band = true flow within ±0.2 g/s for 1.5 s. Cases: a2/a3 flow 2.0/3.0 after a 3-bar preinfusion and a 3-s pause; b 1.5 g/s without pause; c step 2 to 4 g/s (judged on 4 g/s); d flow limit 2.5 g/s in a 9-bar phase (its "peak over cap" is against 9 bar); e flow 1.5 g/s with a 2-bar cap and a start pair at 100 % (the open point; 3 g/s is infeasible under 2 bar for any puck with R of 1 bar per g/s or more, so only the low puck is feasible, and the puck does not seal so the cap can act); f 4.5 g/s. The Ulka plant is one concave curve fitted to the data sheet points of the research (evidence A; the points themselves are not concave, the fit is a pool-adjacent-violators regression of the slopes, largest distance to a point 0.97 ml/s).

## Before and after

| case | n | feasible | time to band s (base / new) | never in band | overshoot g/s | MAE after band g/s | MAE last 10 s g/s | ripple (std %) | cap violation s | peak over cap bar, mean (max) |
|---|---|---|---|---|---|---|---|---|---|---|
| a2 | 27 | 27/27 | 8.3 / 2.2 | 0 / 0 | 1.46 / 0.17 | 0.11 / 0.10 | 0.08 / 0.05 | 0.6 / 0.4 | 0.0 / 0.0 | - / - |
| a3 | 17 | 17/27 | 7.9 / 9.6 | 0 / 0 | 0.39 / 0.28 | 0.09 / 0.13 | 0.04 / 0.09 | 0.6 / 0.5 | 0.0 / 0.0 | - / - |
| b | 27 | 27/27 | 13.9 / 2.4 | 0 / 0 | 3.93 / 0.96 | 0.08 / 0.08 | 0.06 / 0.06 | 0.5 / 0.3 | 0.0 / 0.0 | - / - |
| c | 11 | 11/27 | 8.5 / 6.2 | 0 / 1 | 0.20 / 0.19 | 0.12 / 0.11 | 0.17 / 0.16 | 0.6 / 0.5 | 0.0 / 0.0 | - / - |
| d | 24 | 24/27 | 15.8 / 2.5 | 2 / 0 | 2.41 / 0.66 | 0.34 / 0.13 | 0.44 / 0.04 | 3.1 / 1.1 | 0.0 / 0.0 | -3.31 (-0.41) / -4.92 (-1.23) |
| e | 17 | 17/81 | 20.0 / 16.5 | 9 / 2 | 2.76 / 0.04 | 0.35 / 0.24 | 0.43 / 0.28 | 4.0 / 3.6 | 2.8 / 0.0 | 2.26 (3.32) / -0.49 (-0.23) |
| f | 3 | 3/27 | 12.1 / 10.3 | 0 / 0 | 0.08 / 0.10 | 0.09 / 0.08 | 0.06 / 0.07 | 0.3 / 0.4 | 0.0 / 0.0 | - / - |


Peak over cap: case e base 2.8 s above the cap and up to 3.3 bar over it; new 0.0 s and never over (the highest pressure stays 0.23 bar below the cap). Ripple in case e (3.6 %) is the cap loop's ceiling reacting to the raw sensor ripple (see "R6" below), not the feed-forward.

#### by start slope error

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| -0.4 | 43 | 10.6 / 7.1 | 5 / 2 | 1.86 / 0.24 | 0.16 / 0.13 | 0.19 / 0.11 |
| 0.0 | 47 | 12.1 / 3.9 | 3 / 1 | 1.94 / 0.43 | 0.14 / 0.11 | 0.18 / 0.07 |
| 0.4 | 36 | 13.2 / 6.0 | 3 / 0 | 2.44 / 0.67 | 0.19 / 0.13 | 0.21 / 0.12 |

#### by HA dead time s

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| 0.3 | 63 | 11.0 / 4.7 | 4 / 1 | 1.93 / 0.29 | 0.15 / 0.13 | 0.19 / 0.08 |
| 0.6 | 63 | 12.8 / 6.4 | 7 / 2 | 2.19 / 0.58 | 0.18 / 0.12 | 0.20 / 0.11 |

#### by scale Hz / lag

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| 10 Hz / 1 s | 30 | 13.2 / 6.5 | 4 / 0 | 2.77 / 0.44 | 0.12 / 0.11 | 0.21 / 0.09 |
| 10 Hz / 1.5 s | 28 | 11.8 / 3.8 | 2 / 1 | 2.00 / 0.47 | 0.19 / 0.12 | 0.20 / 0.09 |
| 4.5 Hz / 1 s | 32 | 10.7 / 4.7 | 2 / 1 | 1.75 / 0.50 | 0.14 / 0.11 | 0.17 / 0.09 |
| 4.5 Hz / 1.5 s | 36 | 12.1 / 6.9 | 3 / 1 | 1.78 / 0.33 | 0.19 / 0.13 | 0.20 / 0.11 |

#### by puck

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| channel | 29 | 10.4 / 3.7 | 1 / 0 | 2.24 / 0.61 | 0.19 / 0.09 | 0.20 / 0.04 |
| high | 13 | 12.0 / 4.3 | 0 / 0 | 3.08 / 0.64 | 0.08 / 0.13 | 0.06 / 0.09 |
| low | 52 | 12.7 / 7.7 | 9 / 2 | 1.91 / 0.29 | 0.19 / 0.13 | 0.24 / 0.14 |
| medium | 32 | 12.1 / 4.5 | 1 / 1 | 1.72 / 0.41 | 0.14 / 0.13 | 0.18 / 0.08 |

#### by pump curve

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| affine q0 10 p0 12 | 19 | 11.8 / 8.8 | 3 / 0 | 2.04 / 0.51 | 0.15 / 0.12 | 0.18 / 0.12 |
| affine q0 10 p0 15 | 17 | 10.9 / 7.1 | 1 / 1 | 1.57 / 0.56 | 0.13 / 0.09 | 0.15 / 0.09 |
| affine q0 6 p0 12 | 20 | 13.4 / 3.6 | 2 / 1 | 2.51 / 0.33 | 0.17 / 0.11 | 0.20 / 0.10 |
| affine q0 6 p0 15 | 13 | 10.5 / 3.0 | 0 / 0 | 0.94 / 0.17 | 0.17 / 0.14 | 0.14 / 0.08 |
| affine q0 8 p0 12 | 20 | 13.0 / 6.0 | 3 / 1 | 2.42 / 0.44 | 0.15 / 0.14 | 0.21 / 0.12 |
| affine q0 8 p0 15 | 22 | 12.3 / 4.5 | 2 / 0 | 2.23 / 0.53 | 0.15 / 0.13 | 0.27 / 0.07 |
| ulka q0 8 p0 15 | 15 | 10.8 / 5.6 | 0 / 0 | 2.26 / 0.40 | 0.21 / 0.13 | 0.19 / 0.09 |

## Device path (mode `flow` on the pump device)

The device is modelled from the firmware sources (`esphome/components/psm_pump/pump_logic.h`, `psm_pump.cpp`, `__init__.py`), each constant with its source line in the harness: control and ADC read at 100 Hz (10 Hz is only the publish rate to Home Assistant), pressure filter tau 0.15 s for the feed-forward and the raw value for the cap loop, `FlowFeedForward::power`, the `CapLoop` with the device constants, the lower of the two as the power, whole-percent quantisation, 25 ms from the device's command to the pump (its own path, not Home Assistant's dead time); the target flow and the levels reach the device after Home Assistant's dead time. (The review named a filter tau of about 0.04 s and a 10 Hz pressure input; the firmware has 0.15 s and 100 Hz, so the harness uses those.) Values base / device:

| case | n | feasible | time to band s (base / new) | never in band | overshoot g/s | MAE after band g/s | MAE last 10 s g/s | ripple (std %) | cap violation s | peak over cap bar, mean (max) |
|---|---|---|---|---|---|---|---|---|---|---|
| a2 | 27 | 27/27 | 8.3 / 2.2 | 0 / 0 | 1.46 / 0.19 | 0.11 / 0.09 | 0.08 / 0.05 | 0.6 / 0.3 | 0.0 / 0.0 | - / - |
| a3 | 17 | 17/27 | 7.9 / 8.7 | 0 / 0 | 0.39 / 0.23 | 0.09 / 0.12 | 0.04 / 0.08 | 0.6 / 0.4 | 0.0 / 0.0 | - / - |
| b | 27 | 27/27 | 13.9 / 2.3 | 0 / 0 | 3.93 / 1.00 | 0.08 / 0.07 | 0.06 / 0.05 | 0.5 / 0.2 | 0.0 / 0.0 | - / - |
| c | 11 | 11/27 | 8.5 / 6.7 | 0 / 1 | 0.20 / 0.16 | 0.12 / 0.08 | 0.17 / 0.12 | 0.6 / 0.4 | 0.0 / 0.0 | - / - |
| d | 24 | 24/27 | 15.8 / 2.5 | 2 / 0 | 2.41 / 0.66 | 0.34 / 0.13 | 0.44 / 0.04 | 3.1 / 1.1 | 0.0 / 0.0 | -3.31 (-0.41) / -4.92 (-1.23) |
| e | 17 | 17/81 | 20.0 / 7.1 | 9 / 0 | 2.76 / 0.07 | 0.35 / 0.10 | 0.43 / 0.11 | 4.0 / 2.0 | 2.8 / 0.0 | 2.26 (3.32) / -0.44 (-0.25) |
| f | 3 | 3/27 | 12.1 / 8.6 | 0 / 0 | 0.08 / 0.05 | 0.09 / 0.05 | 0.06 / 0.04 | 0.3 / 0.3 | 0.0 / 0.0 | - / - |

Case d is the same as in the table above: it is a pressure phase, the device path acts only in flow phases. In case e the device's cap loop never had to engage (0.0 s over the cap, highest pressure 0.25 bar below it).

## Stage 2 (no pressure sensor): byte-identical

`flow_phase_sim.py run` (3456 runs) and `flow_latency_sim.py run both` (1512 runs) give files that are identical (`cmp`) in base and new. The test `test_golden_stage_2_is_identical_to_1_4_3` compares 32 scenarios with a golden file made in the base tree.

## Trim stress (dead time 0.6–4 s)

| puck | dead time s | trim | n | trim updates | reversals > 0.05 | trim swing last 15 s | flow swing last 10 s g/s | power std last 10 s % | MAE g/s |
|---|---|---|---|---|---|---|---|---|---|
| static | 0.6 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.01 | 0.1 | 0.53 |
| static | 0.6 | on | 18 | 6.1 | 0.1 (max 2) | 0.12 (max 0.56) | 0.26 | 1.9 | 0.37 |
| static | 1.5 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.01 | 0.1 | 0.57 |
| static | 1.5 | on | 18 | 6.2 | 0.2 (max 2) | 0.17 (max 0.69) | 0.25 | 2.8 | 0.37 |
| static | 2.5 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.02 | 0.1 | 0.63 |
| static | 2.5 | on | 18 | 6.0 | 0.3 (max 1) | 0.26 (max 0.77) | 0.22 | 2.3 | 0.48 |
| static | 4 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.13 | 1.0 | 0.73 |
| static | 4 | on | 18 | 5.4 | 0.3 (max 2) | 0.30 (max 0.70) | 0.31 | 3.3 | 0.63 |
| sealing | 0.6 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.01 | 0.1 | 0.56 |
| sealing | 0.6 | on | 18 | 6.5 | 0.1 (max 1) | 0.11 (max 0.33) | 0.34 | 3.0 | 0.41 |
| sealing | 1.5 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.01 | 0.1 | 0.67 |
| sealing | 1.5 | on | 18 | 6.1 | 0.2 (max 1) | 0.26 (max 0.79) | 0.24 | 2.7 | 0.51 |
| sealing | 2.5 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.03 | 0.1 | 0.79 |
| sealing | 2.5 | on | 18 | 6.0 | 0.3 (max 1) | 0.32 (max 0.83) | 0.17 | 1.7 | 0.67 |
| sealing | 4 | off | 18 | 0.0 | 0.0 (max 0) | 0.00 (max 0.00) | 0.24 | 2.5 | 1.00 |
| sealing | 4 | on | 18 | 4.9 | 0.2 (max 1) | 0.25 (max 0.73) | 0.34 | 3.1 | 0.90 |

## Learning: 10 shots from a wrong start slope (-40 % and +40 %)

Feasible plants only (`feasible(p, 3.0)`): low and medium puck, four pump curves (two affine, two Ulka-like). "L" marks a shot that learned (updated a band factor). The cells give `s_lo/s_hi/s_vlo` (bands 4-6, 6-8.5 and below 4 bar) and the MAE after the band. With the third band (fix round 2) the **low-puck rows now learn too** (3 g/s at 1 bar per g/s needs about 3 bar, which is the band below 4 bar): 10 of 10 shots learned, in `s_vlo` only (`s_lo`/`s_hi` stay 1.00). Before, nothing was learned there. The slope error moves `s_vlo` by only a few per cent (-40 % slope: 0.98 to 0.82 after 10 shots; the model error at 2-3 bar is larger than at 1.4 bar), so MAE there stays 0.04 to 0.10 as it was with the trim alone.

**Medium-puck rows.** At +40 % slope error the factors converge and MAE falls in all four rows (affine q0 8 p0 15: `s_hi` 1.15 to 1.45, MAE 0.28 to 0.18; Ulka q0 10 p0 15: 0.39 to 0.06). At -40 % the factor `s_lo` converges too (0.92-0.95 in shot 1, 0.63-0.80 in shot 10, falling by about a quarter of the remaining error per shot), but **MAE does not improve**: it is low from shot 1 (0.06, 0.15, 0.06, 0.09) and ends at 0.05, 0.15, 0.06, 0.06; in affine q0 10 p0 12 it stays at 0.15 although `s_lo` goes 0.92 to 0.63. There the in-shot trim already holds the flow, so learning removes little error. Convergence is therefore shown by the factors in every row, by MAE at +40 % only.

| slope err | puck | pump | shots that learned (of 10) | shot 1 | shot 3 | shot 5 | shot 10 | MAE g/s, mean of shots in band (1-10) |
|---|---|---|---|---|---|---|---|---|
| -40% | low | affine q0 8 p0 15 | 10 | s 1.00/1.00/0.97, MAE 0.04 L | s 1.00/1.00/0.94, MAE 0.05 L | s 1.00/1.00/0.91, MAE 0.06 L | s 1.00/1.00/0.88, MAE 0.08 L | 0.07 |
| -40% | low | affine q0 10 p0 12 | 10 | s 1.00/1.00/0.96, MAE 0.10 L | s 1.00/1.00/0.91, MAE 0.07 L | s 1.00/1.00/0.87, MAE 0.05 L | s 1.00/1.00/0.82, MAE 0.04 L | 0.08 |
| -40% | low | ulka q0 8 p0 15 | 10 | s 1.00/1.00/0.98, MAE 0.03 L | s 1.00/1.00/0.94, MAE 0.09 L | s 1.00/1.00/0.92, MAE 0.07 L | s 1.00/1.00/0.88, MAE 0.08 L | 0.08 |
| -40% | low | ulka q0 10 p0 15 | 10 | s 1.00/1.00/0.98, MAE 0.06 L | s 1.00/1.00/0.94, MAE 0.07 L | s 1.00/1.00/0.92, MAE 0.05 L | s 1.00/1.00/0.89, MAE 0.04 L | 0.06 |
| -40% | medium | affine q0 8 p0 15 | 10 | s 0.95/0.95/1.00, MAE 0.06 L | s 0.87/0.91/1.00, MAE 0.04 L | s 0.83/0.86/1.00, MAE 0.03 L | s 0.80/0.81/1.00, MAE 0.05 L | 0.06 |
| -40% | medium | affine q0 10 p0 12 | 10 | s 0.92/1.00/1.00, MAE 0.15 L | s 0.81/1.00/1.00, MAE 0.13 L | s 0.73/1.00/1.00, MAE 0.10 L | s 0.63/1.00/1.00, MAE 0.15 L | 0.14 |
| -40% | medium | ulka q0 8 p0 15 | 10 | s 0.95/0.95/1.00, MAE 0.06 L | s 0.87/0.91/1.00, MAE 0.08 L | s 0.83/0.89/1.00, MAE 0.03 L | s 0.80/0.82/1.00, MAE 0.06 L | 0.07 |
| -40% | medium | ulka q0 10 p0 15 | 10 | s 0.95/1.00/1.00, MAE 0.09 L | s 0.88/0.96/1.00, MAE 0.05 L | s 0.83/0.96/1.00, MAE 0.07 L | s 0.76/0.94/1.00, MAE 0.06 L | 0.08 |
| +40% | low | affine q0 8 p0 15 | 10 | s 1.00/1.00/1.03, MAE 0.06 L | s 1.00/1.00/1.07, MAE 0.09 L | s 1.00/1.00/1.09, MAE 0.06 L | s 1.00/1.00/1.13, MAE 0.09 L | 0.09 |
| +40% | low | affine q0 10 p0 12 | 10 | s 1.00/1.00/1.01, MAE 0.04 L | s 1.00/1.00/1.02, MAE 0.07 L | s 1.00/1.00/1.03, MAE 0.03 L | s 1.00/1.00/1.04, MAE 0.06 L | 0.05 |
| +40% | low | ulka q0 8 p0 15 | 10 | s 1.00/1.00/1.03, MAE 0.10 L | s 1.00/1.00/1.08, MAE 0.09 L | s 1.00/1.00/1.10, MAE 0.05 L | s 1.00/1.00/1.14, MAE 0.07 L | 0.08 |
| +40% | low | ulka q0 10 p0 15 | 10 | s 1.00/1.00/1.03, MAE 0.11 L | s 1.00/1.00/1.07, MAE 0.10 L | s 1.00/1.00/1.10, MAE 0.06 L | s 1.00/1.00/1.14, MAE 0.07 L | 0.08 |
| +40% | medium | affine q0 8 p0 15 | 10 | s 1.08/1.15/1.00, MAE 0.28 L | s 1.15/1.34/1.00, MAE 0.19 L | s 1.17/1.40/1.00, MAE 0.18 L | s 1.19/1.45/1.00, MAE 0.18 L | 0.18 |
| +40% | medium | affine q0 10 p0 12 | 10 | s 1.02/1.03/1.00, MAE 0.15 L | s 1.04/1.07/1.00, MAE 0.12 L | s 1.05/1.09/1.00, MAE 0.09 L | s 1.05/1.13/1.00, MAE 0.07 L | 0.09 |
| +40% | medium | ulka q0 8 p0 15 | 10 | s 1.08/1.16/1.00, MAE 0.35 L | s 1.13/1.34/1.00, MAE 0.26 L | s 1.16/1.42/1.00, MAE 0.17 L | s 1.18/1.49/1.00, MAE 0.11 L | 0.19 |
| +40% | medium | ulka q0 10 p0 15 | 10 | s 1.07/1.00/1.00, MAE 0.39 L | s 1.16/1.29/1.00, MAE 0.21 L | s 1.20/1.36/1.00, MAE 0.10 L | s 1.22/1.43/1.00, MAE 0.06 L | 0.18 |

## Rows worse than the base, and why

Review round 1 asked for the cause of a3 (flow 3.0 g/s after preinfusion and pause, the profile "Slow soup") and f being worse than 1.4.3 with the right slope. Split by start slope error (base / new, feasible runs of the default draw):

| case | slope error | n | never in band | MAE after band g/s | MAE last 10 s g/s | MAE over phase g/s | overshoot g/s |
|---|---|---|---|---|---|---|---|
| a3 | 0 | 8 | 0 / 0 | 0.09 / 0.13 | 0.04 / 0.07 | 0.28 / 0.29 | 0.39 / 0.21 |
| a3 | ±40 % | 9 | 0 / 0 | 0.08 / 0.13 | 0.05 / 0.12 | 0.22 / 0.37 | 0.38 / 0.35 |
| c | 0 | 2 | 0 / 0 | 0.07 / 0.09 | 0.17 / 0.07 | 0.74 / 0.25 | 0.10 / 0.18 |
| c | ±40 % | 9 | 0 / 1 | 0.14 / 0.12 | 0.17 / 0.18 | 0.58 / 0.36 | 0.22 / 0.19 |
| f | 0 | 2 | 0 / 0 | 0.09 / 0.08 | 0.06 / 0.06 | 0.46 / 0.31 | 0.12 / 0.16 |
| f | ±40 % | 1 | 0 / 0 | 0.10 / 0.07 | 0.06 / 0.08 | 0.53 / 0.59 | 0.00 / 0.00 |

The earlier sentence "with the right slope the new path is equal or better in every row" was wrong for the default draw: in a3 with the right slope the new path is worse in MAE after band (0.09 / 0.13) and in MAE over the last 10 s (0.04 / 0.07). Causes found by experiments (scripts in the review fix rounds' scratch directories; not stored in the repository). Numbers below are re-measured with the committed harness in fix round 2 on all 480 feasible a3 plants of the 672-plant space (160 with slope 0), values base / new:

1. **The draw is small and the metric depends on when the band is first hit.** With slope 0 (160 plants) the new path is *not* equal in steady state, it is a little worse: MAE from 10 s into the phase 0.078 / 0.088, after the band 0.083 / 0.092, last 10 s 0.048 / 0.052; none misses the band in either. Per pump curve (slope 0, MAE from 10 s into the phase): affine q0 8 p0 15 0.051 / 0.099 and Ulka q0 8 p0 15 0.056 / 0.097 are the worst (the new path about twice the base), affine q0 10 p0 12 0.053 / 0.075; the others are equal or better (affine q0 6 p0 12 0.127 / 0.083). The new path enters the band about 1 s after the pump starts, the base path about 11 s later, so "MAE after band" is not comparable between the two.
2. **A real but small effect: the first in-shot trim update.** About 17 s into a3 the line compliance (about 0.57 ml/bar) and the puck seal make the scale show 0.75 to 0.85 of the model flow while the pressure still rises at 0.4 bar/s (below the 0.5 bar/s gate). The trim drops to 0.84 to 0.92, the flow runs 0.2 to 0.4 g/s too high for 15 to 20 s while the trim recovers by 0.03 to 0.05 per update (one update every 4 s). The trim is needed: with trim gain 0, 48 of 168 a3 plants never reach the band. Not the cause: noise (the fast share of the error is 0.01 g/s), the pressure filter, quantisation, missing integral action, the band factors.
3. **With a wrong start slope (all 480 plants) the new path is really worse in a3**: MAE from 10 s into the phase 0.077 / 0.157, last 10 s 0.047 / 0.083, 0 / 8 plants never in band. That is the known cost of the slow trim after a wrong first guess, and it is what the learning rows show going away (on a plant that learns).
4. **Overshoot in f with the right slope (0.27 vs 0.10 over all 64 plants) is the channelling plant.** The resistance falls by 40 % at 15 s and the flow jumps from 3.6 to 6.1 g/s within one step. The new path is already in the band then, the base path is still approaching. In the default draw (2 plants, low puck) it is 0.16 / 0.12.
5. After 10 learning shots with a wrong start slope the new MAE over the last 10 s is 0.07 against 0.17 in shot 1 (base 0.047); a3 MAE after band stays above the base for the same reason as in 1.

**Control change: none.** The best candidate (a trim-only pressure-slope gate of 0.3 bar/s plus an averaged ratio) is equal or better at slope 0 (a3 MAE 0.087 to 0.076, last 10 s 0.050 to 0.038) but worse over all slopes (case c never in band 7 to 11 of 144) and it tightens the gate of decision 0089 D3. It is not adopted. A correction of the ratio with the line compliance needs a compliance that is unknown per machine (D2). The trade-off stays accepted by decision 0089: feed-forward plus slow scale correction instead of fast feedback. Stated plainly: on a3 with the right model the new path is slightly less accurate than 1.4.3 in steady state (MAE from 10 s into the phase 0.078 against 0.088, last 10 s 0.048 against 0.052, base / new order as everywhere in this file) and reaches the band much earlier; with a wrong start slope it is less accurate until the learning has run for a few shots.

### R6: ripple in case e

The case e ripple (3.6 %, 5.3 % before the harness fix) comes from the cap loop's ceiling, not from the feed-forward and not from the lower-of-two choice: the feed-forward power is flat (std 1.3 %), the ceiling of `CapLoop` swings 17 to 66 % with a period of 1.2 s (std 17 %) because the loop gets the raw sensor value with the pump's own pressure ripple (±0.25 bar, 12 % of a 2-bar cap) and its rise lead, and it is the smaller of the two in 331 of 371 calls. The 1.4.3 cap loop does the same (static puck, last 20 s: ripple 5.61 base / 5.86 new). Feeding it the filtered pressure cuts the ripple to a third or less (6.08 to 2.41 in the 27-plant draw) but the mean pressure rises from 1.87 to 2.33 bar with a 2-bar cap and the peak over the cap from 0.67 to 1.25 bar: the loop was tuned on the raw signal. Not changed; a cap loop re-tune is a separate task.

## Fix round 2: a third learning band below 4 bar (Matthias 2026-12-20)

The user's profile "Slow soup" (3 g/s after preinfusion and pause) runs at 0.7-1.6 bar in all 8 stored shots (`tests/fixtures/shots_pressure_flow_2026-12-20.json`), below both bands. Review N2 showed at about 1.4 bar: a correct model clearly better than 1.4.3, a model 10 % off about a draw, 25 % too high a late bias, 25 % too low clearly worse. A third band (0.5 to 4 bar, centre 2 bar, own factor `s_vlo`, own device level `Flow level very low`) lets the model learn there. Parameters and reasons are in decisions.md ("Fix round 2").

**Case table and device table: unchanged against the state before this round (c963dec).** With all factors at 1 the three-level `s(P)` is 1 everywhere, so every case row is identical: the per-run metrics (time to band, overshoot, MAE, ripple, cap violation, trim) of all 243 runs are equal in the default and in the device variant (compared run by run). No row is worse than c963dec. The tables above are the result of this round's re-run (base / new). Stage 2 is unchanged: `flow_phase_sim.py run` (3456 runs) and `flow_latency_sim.py run both` (1512 runs) give files that are `cmp`-identical to an archive of e6a6bff.

**Low-pressure learning table.** Plant: puck R = 1.4 / 3 bar per g/s (3 g/s at 1.4 bar), pump set so that its real flow at 1.4 bar is the model's flow times (1 + error); 10 shots in sequence, the learned `s_vlo` carried from shot to shot. MAE in g/s over the whole a3 phase (11 s to 41 s) / after the band / last 10 s. "1.4.3" is the scale controller (mean of 10 shots), "c963dec" the state before this round (no learning below 4 bar, mean of 10 shots). Cells of the new path: `s_vlo`, MAE whole / after band / last 10 s, L = the shot learned.

| model error at 1.4 bar / slope err | 1.4.3: MAE whole phase / after band / last 10 s | c963dec (no learning below 4 bar), mean of 10 shots | new shot 1: s_vlo, MAE whole / after band / last 10 s | shot 3 | shot 5 | shot 10 | shots that learned (of 10) |
|---|---|---|---|---|---|---|---|
| -25% | 0.15 / 0.09 / 0.05 | 0.26 / 0.05 / 0.04 | 0.94, 0.22 / 0.03 / 0.02 L | 0.85, 0.19 / 0.09 / 0.12 L | 0.81, 0.14 / 0.08 / 0.02 L | 0.76, 0.15 / 0.09 / 0.06 L | 10 |
| -10% | 0.15 / 0.07 / 0.06 | 0.17 / 0.05 / 0.04 | 0.97, 0.18 / 0.03 / 0.03 L | 0.94, 0.17 / 0.10 / 0.07 L | 0.92, 0.16 / 0.07 / 0.10 L | 0.90, 0.15 / 0.08 / 0.04 L | 10 |
| +0% | 0.18 / 0.05 / 0.05 | 0.13 / 0.04 / 0.04 | 1.00, 0.11 / 0.03 / 0.01 L | 1.00, 0.12 / 0.04 / 0.06 L | 1.00, 0.12 / 0.04 / 0.05 L | 1.00, 0.13 / 0.05 / 0.04 L | 10 |
| +10% | 0.24 / 0.06 / 0.06 | 0.17 / 0.06 / 0.04 | 1.02, 0.17 / 0.06 / 0.04 L | 1.06, 0.13 / 0.04 / 0.03 L | 1.08, 0.14 / 0.06 / 0.02 L | 1.09, 0.13 / 0.04 / 0.05 L | 10 |
| +25% | 0.30 / 0.07 / 0.06 | 0.29 / 0.06 / 0.04 | 1.06, 0.28 / 0.05 / 0.03 L | 1.14, 0.17 / 0.05 / 0.06 L | 1.19, 0.16 / 0.08 / 0.03 L | 1.23, 0.13 / 0.04 / 0.05 L | 10 |
| slope -40% | 0.18 / 0.05 / 0.05 | 0.14 / 0.06 / 0.06 | 0.99, 0.12 / 0.03 / 0.01 L | 0.98, 0.11 / 0.03 / 0.06 L | 0.97, 0.14 / 0.07 / 0.10 L | 0.96, 0.14 / 0.06 / 0.05 L | 10 |
| slope +40% | 0.18 / 0.05 / 0.05 | 0.14 / 0.06 / 0.04 | 1.01, 0.12 / 0.04 / 0.03 L | 1.02, 0.13 / 0.05 / 0.02 L | 1.03, 0.12 / 0.03 / 0.03 L | 1.04, 0.16 / 0.08 / 0.08 L | 10 |

Reading, with the whole-phase MAE per shot (new path, g/s):

| model error | shots 1 to 10 | 1.4.3 (10 shots) | c963dec (10 shots) |
|---|---|---|---|
| -25 % | 0.22 0.20 0.19 0.19 0.14 0.15 0.14 0.17 0.15 0.15 | 0.14 to 0.18 | 0.21 to 0.35 |
| +25 % | 0.28 0.25 0.17 0.17 0.16 0.14 0.14 0.16 0.12 0.13 | 0.28 to 0.35 | 0.21 to 0.32 |

**The N2 regression (-25 % at about 1.4 bar) is gone after learning, and it takes about 5 shots**: the whole-phase MAE is 0.22 in shot 1 against 0.14 for 1.4.3 (c963dec mean 0.26), 0.19 to 0.20 in shots 2 to 4, and 0.14 to 0.17 from shot 5 on, which equals 1.4.3 (0.15). `s_vlo` goes 0.94, 0.89, 0.85, ... 0.76 (true value about 0.75). The learning rate is the one of the other bands (gain 0.25 per shot), so the factor closes about a quarter of the remaining error per shot. With -10 %: 0.18 in shot 1 (1.4.3: 0.15), at the level of 1.4.3 (0.15 to 0.17) from shot 3. With +10 % and +25 % the new path is better than 1.4.3 from shot 1 or 3 on (+25 %: 0.16 against 0.31 from shot 3; the late bias of +0.1 g/s of review N2 is gone as `s_vlo` rises to 1.24). With the right model the new path is better (0.11 to 0.14 against 0.18). A slope error of +-40 % moves the model by only about 3.6 % at 1.4 bar, so those rows are nearly the same as with the right model.

Honest limit: in the first 3 to 4 shots after a model that is 25 % too high, the new path is still worse than 1.4.3 (0.19 to 0.22 against 0.14, whole phase); after a model that is 10 % off it is about equal. The real model error of the user's installation was measured at about +10 % (scale / model 0.97-1.16, median 1.10).

## Fix round 3: the lowest band learns only from steered flow (review M1)

Learning gate change: the band below 4 bar takes steady ticks only from flow phases and from pressure phases with a flow limit (`vlo_learn` in `FlowFeedForward.sample`, set in `ProfileRun._ff_after`); preinfusion, bloom, pause and pressure phases without a flow limit no longer teach it. Their steady seconds count as `vlo_other_seconds` and the brew record gives the reason `vlo_other_phase` when nothing else was learned. The two upper bands (4-6 and 6-8.5 bar) are unchanged: ticks of every phase of an applied run.

**Case and device tables: unchanged.** With all factors at 1 the gate has no effect on the control (it only decides which ticks go into the sums), so the 243 runs are the same as in fix round 2.

**Learning tables re-run** (3fa8d02 against this state, `learn` and `low` of the sim, deterministic: two runs give equal files). The sim profile has a preinfusion and a pause before a3; their low-pressure ticks taught `s_vlo` before. Now only a3 does. Effect: `s_vlo` moves by at most 0.01 in any cell (for example -40 % slope, affine q0 8 p0 15, shot 1: 0.98 to 0.97; +10 % model error, shot 10: 1.10 to 1.09; -25 %: 0.76 both). The final `s_vlo` after 10 shots is within 0.01 of 3fa8d02 in all 7 low-pressure rows and all low-puck learning rows. Single MAE cells move both ways by up to 0.03 to 0.04 (no cell by more than that): a different shot (the `s_vlo` that a shot starts with differs by 0.01) gives a different draw of the same plant, so a single cell is noise. Cells that are worse than 3fa8d02, for that reason: -10 % shot 3 after band 0.09 to 0.10, slope -40 % shot 5 and 10 (whole phase 0.13 to 0.14, last 10 s 0.05 to 0.10 and 0.04 to 0.05), slope +40 % shot 10 (0.13 to 0.16 whole phase, 0.07 to 0.08 last 10 s). The means over 10 shots and the convergence stay: -25 % reaches 0.76 (true about 0.75) in 10 shots, +25 % 1.23; the whole-phase MAE from shot 5 on is 0.14 to 0.17 (-25 %) and 0.12 to 0.16 (+25 %) against 0.15 / 0.12 to 0.16 before. The tables above are replaced by this state.

**Real shots** (`tests/fixtures/shots_pressure_flow_2026-12-20.json`, 23 shots replayed through the learning in order, stored scale flow): final factors before and after are equal (`s_vlo` 1.1148, `s_lo` 0.9827, `s_hi` 1.0239, 19 of 23 shots learned); all low-pressure ticks of these shots that passed the gates lie in flow phases.
