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

Feasible plants only (`feasible(p, 3.0)`): low and medium puck, four pump curves (two affine, two Ulka-like). "L" marks a shot that learned (updated the band factors). **Convergence is shown only by the medium-puck rows** (7 to 10 of 10 shots learned): at +40 % slope error s_hi goes from 1.15 to 1.47 and MAE from 0.28 to 0.05 (affine q0 8 p0 15). **The low-puck rows are not evidence**: 3 g/s at 1 bar per g/s needs about 3 bar, below the 4-bar gate, so nothing is learned in 10 of 10 shots (they show that the learning gate holds, and that the in-shot trim alone gives MAE 0.04 to 0.13 there). Medium puck, Ulka q0 10 p0 15, +40 %: 7 of 10 learned, mean MAE 0.67 g/s: the weakest row. An earlier version of this table also had six high-puck rows (3 bar per g/s). Those plants cannot deliver 3 g/s (about 9 bar, above the 8.5-bar band limit) and were removed.

| slope err | puck | pump | shots that learned (of 10) | shot 1 | shot 3 | shot 5 | shot 10 | MAE g/s, mean of shots in band (1-10) |
|---|---|---|---|---|---|---|---|---|
| -40% | low | affine q0 8 p0 15 | 0 | s 1.00/1.00, MAE 0.04 | s 1.00/1.00, MAE 0.05 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.05 | 0.05 |
| -40% | low | affine q0 10 p0 12 | 0 | s 1.00/1.00, MAE 0.10 | s 1.00/1.00, MAE 0.10 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.06 | 0.10 |
| -40% | low | ulka q0 8 p0 15 | 0 | s 1.00/1.00, MAE 0.03 | s 1.00/1.00, MAE 0.06 | s 1.00/1.00, MAE 0.02 | s 1.00/1.00, MAE 0.05 | 0.05 |
| -40% | low | ulka q0 10 p0 15 | 0 | s 1.00/1.00, MAE 0.06 | s 1.00/1.00, MAE 0.09 | s 1.00/1.00, MAE 0.05 | s 1.00/1.00, MAE 0.05 | 0.07 |
| -40% | medium | affine q0 8 p0 15 | 10 | s 0.95/0.95, MAE 0.06 L | s 0.88/0.95, MAE 0.27 L | s 0.83/0.95, MAE 0.15 L | s 0.76/0.95, MAE 0.17 L | 0.14 |
| -40% | medium | affine q0 10 p0 12 | 10 | s 0.92/1.00, MAE 0.15 L | s 0.81/1.00, MAE 0.14 L | s 0.74/1.00, MAE 0.13 L | s 0.62/1.00, MAE 0.12 L | 0.14 |
| -40% | medium | ulka q0 8 p0 15 | 10 | s 0.95/0.95, MAE 0.06 L | s 0.88/0.95, MAE 0.28 L | s 0.83/0.95, MAE 0.14 L | s 0.77/0.95, MAE 0.18 L | 0.14 |
| -40% | medium | ulka q0 10 p0 15 | 10 | s 0.95/1.00, MAE 0.09 L | s 0.88/0.96, MAE 0.04 L | s 0.83/0.96, MAE 0.09 L | s 0.77/0.93, MAE 0.05 L | 0.08 |
| +40% | low | affine q0 8 p0 15 | 0 | s 1.00/1.00, MAE 0.06 | s 1.00/1.00, MAE 0.09 | s 1.00/1.00, MAE 0.04 | s 1.00/1.00, MAE 0.06 | 0.09 |
| +40% | low | affine q0 10 p0 12 | 0 | s 1.00/1.00, MAE 0.04 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.04 | s 1.00/1.00, MAE 0.05 | 0.05 |
| +40% | low | ulka q0 8 p0 15 | 0 | s 1.00/1.00, MAE 0.10 | s 1.00/1.00, MAE 0.14 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.08 | 0.10 |
| +40% | low | ulka q0 10 p0 15 | 0 | s 1.00/1.00, MAE 0.11 | s 1.00/1.00, MAE 0.08 | s 1.00/1.00, MAE 0.11 | s 1.00/1.00, MAE 0.13 | 0.11 |
| +40% | medium | affine q0 8 p0 15 | 10 | s 1.08/1.15, MAE 0.28 L | s 1.16/1.35, MAE 0.28 L | s 1.19/1.42, MAE 0.21 L | s 1.20/1.47, MAE 0.05 L | 0.21 |
| +40% | medium | affine q0 10 p0 12 | 10 | s 1.02/1.03, MAE 0.15 L | s 1.04/1.07, MAE 0.13 L | s 1.04/1.09, MAE 0.09 L | s 1.04/1.14, MAE 0.06 L | 0.09 |
| +40% | medium | ulka q0 8 p0 15 | 10 | s 1.08/1.16, MAE 0.35 L | s 1.16/1.37, MAE 0.27 L | s 1.20/1.43, MAE 0.22 L | s 1.23/1.49, MAE 0.15 L | 0.21 |
| +40% | medium | ulka q0 10 p0 15 | 7 | s 1.07/1.00, MAE 0.39 L | s 1.14/1.00, MAE - L | s 1.16/1.00, MAE 0.83 | s 1.21/1.24, MAE 0.34 L | 0.67 |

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

The earlier sentence "with the right slope the new path is equal or better in every row" was wrong for the default draw: in a3 with the right slope the new path is worse in MAE after band (0.09 / 0.13) and in MAE over the last 10 s (0.04 / 0.07). Causes found by experiments (scripts in the review fix round's scratch directory; not stored in the repository):

1. **The draw is small and the metric depends on when the band is first hit.** The draw has only 8 feasible a3 plants with slope 0. On all 168 feasible a3 plants with slope 0 (whole plant space) the two are equal: MAE after band 0.088 / 0.087, MAE from 10 s into the phase 0.083 / 0.080, last 10 s 0.045 / 0.050, time to band 6.8 / 6.2 s, overshoot 0.48 / 0.21. The new path enters the band about 1 s after the pump starts, the base path after about 11 s. "MAE after band" therefore includes the new path's later seal and trim excursion but not the base path's own approach, and it is not comparable between the two.
2. **A real but small effect: the first in-shot trim update.** About 17 s into a3 the line compliance (about 0.57 ml/bar) and the puck seal make the scale show 0.75 to 0.85 of the model flow while the pressure still rises at 0.4 bar/s (below the 0.5 bar/s gate). The trim drops to 0.84 to 0.92, the flow runs 0.2 to 0.4 g/s too high for 15 to 20 s while the trim recovers by 0.03 to 0.05 per update (one update every 4 s). The trim is needed: with trim gain 0, 48 of 168 a3 plants never reach the band. Not the cause: noise (the fast share of the error is 0.01 g/s), the pressure filter (tau 0.15 / 0.4 / 0.8 s gives MAE 0.081 / 0.087 / 0.097), quantisation, missing integral action, the band factors.
3. **With a wrong start slope (all slopes, 504 plants) the new path is really worse in a3**: MAE from 10 s into the phase 0.154 / 0.084, last 10 s 0.084 / 0.047, 10 of 504 plants never in band. That is the known cost of the slow trim after a wrong first guess, and it is what the learning rows show going away.
4. **Overshoot in f with the right slope (0.27 vs 0.10 over all 64 plants) is the channelling plant.** The resistance falls by 40 % at 15 s and the flow jumps from 3.6 to 6.1 g/s within one step. The new path is already in the band then, the base path is still approaching. In the default draw (2 plants, low puck) it is 0.16 / 0.12.
5. After 10 learning shots with a wrong start slope the new MAE over the last 10 s is 0.07 against 0.17 in shot 1 (base 0.047); a3 MAE after band stays above the base for the same reason as in 1.

**Control change: none.** The best candidate (a trim-only pressure-slope gate of 0.3 bar/s plus an averaged ratio) is equal or better at slope 0 (a3 MAE 0.087 to 0.076, last 10 s 0.050 to 0.038) but worse over all slopes (case c never in band 7 to 11 of 144) and it tightens the gate of decision 0089 D3. It is not adopted. A correction of the ratio with the line compliance needs a compliance that is unknown per machine (D2). The trade-off stays accepted by decision 0089: feed-forward plus slow scale correction instead of fast feedback. Stated plainly: on the user's profile "Slow soup" (a3) with the right model the new path is as accurate as 1.4.3 in steady state (0.080 against 0.083) and reaches the band earlier; with a wrong start slope it is less accurate until the learning has run for a few shots.

### R6: ripple in case e

The case e ripple (3.6 %, 5.3 % before the harness fix) comes from the cap loop's ceiling, not from the feed-forward and not from the lower-of-two choice: the feed-forward power is flat (std 1.3 %), the ceiling of `CapLoop` swings 17 to 66 % with a period of 1.2 s (std 17 %) because the loop gets the raw sensor value with the pump's own pressure ripple (±0.25 bar, 12 % of a 2-bar cap) and its rise lead, and it is the smaller of the two in 331 of 371 calls. The 1.4.3 cap loop does the same (static puck, last 20 s: ripple 5.61 base / 5.86 new). Feeding it the filtered pressure cuts the ripple to a third or less (6.08 to 2.41 in the 27-plant draw) but the mean pressure rises from 1.87 to 2.33 bar with a 2-bar cap and the peak over the cap from 0.67 to 1.25 bar: the loop was tuned on the raw signal. Not changed; a cap loop re-tune is a separate task.
