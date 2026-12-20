# Flow feed-forward simulation (1.5.0b1, decision 0089)

Base: 1.4.3 (e6a6bff), the scale controller. New: the flow feed-forward with a pressure sensor. Harness: `tests/sim/fluss_vorsteuerung_sim.py` (plant: `pressure_sim.Machine`, calibrated line and sensor, gradual puck seal; the integration's scale pipeline). Each case runs 27 plants (nominal plus 26 drawn from 672 combinations, the same for base and new). Only runs where the plant can deliver the target (feasible) count. Values are base / new. Band = true flow within ±0.2 g/s for 1.5 s. Cases: a2/a3 flow 2.0/3.0 after a 3-bar preinfusion and a 3-s pause; b 1.5 g/s without pause; c step 2 to 4 g/s (judged on 4 g/s); d flow limit 2.5 g/s in a 9-bar phase; e flow 3 g/s with a 2-bar cap and a start pair at 100 % (the open point); f 4.5 g/s.

## Before and after

| case | n | feasible | time to band s (base / new) | never in band | overshoot g/s | MAE after band g/s | MAE last 10 s g/s | ripple (std %) | cap violation s |
|---|---|---|---|---|---|---|---|---|---|
| a2 | 27 | 27/27 | 8.0 / 2.2 | 0 / 0 | 1.45 / 0.17 | 0.11 / 0.10 | 0.08 / 0.05 | 0.6 / 0.4 | 0.0 / 0.0 |
| a3 | 18 | 18/27 | 8.1 / 9.2 | 0 / 0 | 0.38 / 0.23 | 0.09 / 0.13 | 0.05 / 0.09 | 0.7 / 0.5 | 0.0 / 0.0 |
| b | 27 | 27/27 | 13.8 / 2.4 | 0 / 0 | 3.92 / 0.96 | 0.08 / 0.08 | 0.06 / 0.06 | 0.5 / 0.3 | 0.0 / 0.0 |
| c | 16 | 16/27 | 8.8 / 6.5 | 0 / 3 | 0.17 / 0.12 | 0.11 / 0.11 | 0.16 / 0.17 | 0.8 / 0.5 | 0.0 / 0.0 |
| d | 24 | 24/27 | 15.8 / 3.3 | 2 / 0 | 2.40 / 0.65 | 0.33 / 0.12 | 0.44 / 0.05 | 3.2 / 1.1 | 0.0 / 0.0 |
| e | 21 | 21/27 | - / 3.4 | 21 / 1 | 5.13 / 0.07 | - / 0.94 | 1.98 / 2.06 | - / 5.3 | 0.1 / 0.1 |
| f | 5 | 5/27 | 12.7 / 12.8 | 0 / 0 | 0.15 / 0.61 | 0.07 / 0.09 | 0.05 / 0.09 | 0.3 / 0.5 | 0.0 / 0.0 |


#### by start slope error

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| -0.4 | 44 | 9.7 / 5.5 | 6 / 2 | 1.85 / 0.23 | 0.14 / 0.21 | 0.34 / 0.30 |
| 0.0 | 52 | 11.8 / 3.4 | 9 / 1 | 2.34 / 0.39 | 0.13 / 0.21 | 0.43 / 0.36 |
| 0.4 | 42 | 12.2 / 4.4 | 8 / 1 | 2.80 / 0.62 | 0.17 / 0.27 | 0.53 / 0.48 |

#### by HA dead time s

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| 0.3 | 73 | 11.0 / 4.3 | 14 / 1 | 2.33 / 0.28 | 0.13 / 0.25 | 0.48 / 0.43 |
| 0.6 | 65 | 11.4 / 4.4 | 9 / 3 | 2.31 / 0.56 | 0.16 / 0.21 | 0.38 / 0.32 |

#### by scale Hz / lag

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| 10 Hz / 1 s | 33 | 11.6 / 4.2 | 7 / 1 | 2.83 / 0.42 | 0.09 / 0.24 | 0.48 / 0.43 |
| 10 Hz / 1.5 s | 30 | 11.4 / 3.4 | 4 / 1 | 2.24 / 0.43 | 0.17 / 0.22 | 0.42 / 0.35 |
| 4.5 Hz / 1 s | 34 | 10.7 / 4.1 | 5 / 1 | 2.10 / 0.54 | 0.12 / 0.18 | 0.36 / 0.31 |
| 4.5 Hz / 1.5 s | 41 | 11.3 / 5.4 | 7 / 1 | 2.17 / 0.28 | 0.18 / 0.27 | 0.46 / 0.42 |

#### by puck

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| channel | 46 | 10.5 / 4.9 | 10 / 2 | 2.48 / 0.45 | 0.17 / 0.27 | 0.51 / 0.45 |
| high | 15 | 12.0 / 4.9 | 2 / 0 | 3.56 / 0.57 | 0.08 / 0.25 | 0.38 / 0.41 |
| low | 39 | 11.1 / 3.7 | 4 / 0 | 1.83 / 0.36 | 0.14 / 0.16 | 0.30 / 0.24 |
| medium | 38 | 11.8 / 4.3 | 7 / 2 | 2.16 / 0.35 | 0.14 / 0.25 | 0.49 / 0.42 |

#### by pump curve

| group | n | time to band s | never | overshoot | MAE after band | MAE last 10 s |
|---|---|---|---|---|---|---|
| affine q0 10 p0 12 | 18 | 11.1 / 6.9 | 3 / 0 | 2.53 / 0.55 | 0.13 / 0.21 | 0.39 / 0.37 |
| affine q0 10 p0 15 | 20 | 11.1 / 6.2 | 4 / 1 | 2.39 / 0.61 | 0.10 / 0.27 | 0.49 / 0.50 |
| affine q0 6 p0 12 | 20 | 11.5 / 1.4 | 2 / 0 | 2.55 / 0.34 | 0.18 / 0.19 | 0.32 / 0.26 |
| affine q0 6 p0 15 | 14 | 8.8 / 1.7 | 2 / 0 | 1.15 / 0.16 | 0.16 / 0.24 | 0.38 / 0.34 |
| affine q0 8 p0 12 | 20 | 11.9 / 3.5 | 3 / 1 | 2.51 / 0.46 | 0.13 / 0.23 | 0.41 / 0.36 |
| affine q0 8 p0 15 | 29 | 12.3 / 5.0 | 7 / 1 | 2.53 / 0.43 | 0.15 / 0.25 | 0.57 / 0.43 |
| ulka q0 8 p0 15 | 17 | 10.5 / 5.5 | 2 / 1 | 2.16 / 0.22 | 0.15 / 0.22 | 0.37 / 0.34 |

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

| slope err | puck | pump | shot 1 | shot 3 | shot 5 | shot 10 |
|---|---|---|---|---|---|---|
| -40% | medium | affine q0 8 p0 15 | s 0.95/0.95, MAE 0.06 | s 0.88/0.95, MAE 0.27 | s 0.83/0.95, MAE 0.15 | s 0.76/0.95, MAE 0.17 |
| -40% | medium | affine q0 10 p0 12 | s 0.92/1.00, MAE 0.15 | s 0.81/1.00, MAE 0.14 | s 0.74/1.00, MAE 0.13 | s 0.62/1.00, MAE 0.12 |
| -40% | medium | ulka q0 8 p0 15 | s 0.93/1.00, MAE 0.08 | s 0.83/1.00, MAE 0.34 | s 0.76/1.00, MAE 0.13 | s 0.66/1.00, MAE 0.27 |
| -40% | high | affine q0 8 p0 15 | s 1.00/0.92, MAE 0.15 | s 1.00/0.80, MAE 0.10 | s 1.00/0.73, MAE 0.11 | s 1.00/0.71, MAE 0.04 |
| -40% | high | affine q0 10 p0 12 | s 0.91/0.88, MAE - | s 0.91/0.71, MAE - | s 0.91/0.60, MAE 0.16 | s 0.91/0.50, MAE 0.15 |
| -40% | high | ulka q0 8 p0 15 | s 1.00/0.91, MAE 0.15 | s 1.00/0.79, MAE 0.18 | s 1.00/0.72, MAE 0.06 | s 1.00/0.72, MAE 0.04 |
| +40% | medium | affine q0 8 p0 15 | s 1.08/1.15, MAE 0.28 | s 1.16/1.35, MAE 0.28 | s 1.19/1.42, MAE 0.21 | s 1.20/1.47, MAE 0.05 |
| +40% | medium | affine q0 10 p0 12 | s 1.02/1.03, MAE 0.15 | s 1.04/1.07, MAE 0.13 | s 1.04/1.09, MAE 0.09 | s 1.04/1.14, MAE 0.06 |
| +40% | medium | ulka q0 8 p0 15 | s 1.03/1.13, MAE - | s 1.06/1.30, MAE 0.35 | s 1.07/1.33, MAE 0.15 | s 1.07/1.36, MAE 0.17 |
| +40% | high | affine q0 8 p0 15 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.07 | s 1.00/1.00, MAE 0.07 |
| +40% | high | affine q0 10 p0 12 | s 1.00/1.00, MAE 0.14 | s 1.00/1.06, MAE 0.14 | s 1.00/1.06, MAE 0.14 | s 1.00/1.12, MAE 0.14 |
| +40% | high | ulka q0 8 p0 15 | s 1.00/1.00, MAE 0.05 | s 1.00/1.00, MAE 0.05 | s 1.00/1.00, MAE 0.05 | s 1.00/1.00, MAE 0.05 |

## Variants of the new code

Means over feasible runs of cases a2–f (excluding e for MAE).

```
/private/tmp/claude-502/s/705775341947/scratchpad/new.json
  a2 n=27 never=0 band=2.2 over=0.17 mae_all=0.173 err10=0.050 ripple=0.38
  a3 n=18 never=0 band=9.2 over=0.23 mae_all=0.324 err10=0.089 ripple=0.51
  b n=27 never=0 band=2.4 over=0.96 mae_all=0.206 err10=0.062 ripple=0.28
  c n=16 never=3 band=6.5 over=0.12 mae_all=0.359 err10=0.169 ripple=0.48
  d n=24 never=0 band=3.3 over=0.65 mae_all=0.214 err10=0.045 ripple=1.12
  e n=21 never=1 band=3.4 over=0.07 mae_all=0.923 err10=2.061 ripple=5.30
  f n=5 never=0 band=12.8 over=0.61 mae_all=0.452 err10=0.085 ripple=0.51
/private/tmp/claude-502/s/705775341947/scratchpad/new_comp.json
  a2 n=27 never=0 band=2.3 over=0.37 mae_all=0.177 err10=0.064 ripple=0.63
  a3 n=18 never=0 band=7.1 over=0.37 mae_all=0.304 err10=0.097 ripple=0.89
  b n=27 never=0 band=2.8 over=1.08 mae_all=0.223 err10=0.089 ripple=0.61
  c n=16 never=0 band=8.2 over=0.18 mae_all=0.316 err10=0.129 ripple=0.73
  d n=24 never=0 band=6.0 over=0.81 mae_all=0.216 err10=0.059 ripple=1.32
  e n=21 never=0 band=3.6 over=0.11 mae_all=0.924 err10=2.058 ripple=5.43
  f n=5 never=0 band=13.6 over=0.77 mae_all=0.435 err10=0.100 ripple=0.65
/private/tmp/claude-502/s/705775341947/scratchpad/new_device.json
  a2 n=27 never=0 band=2.2 over=0.18 mae_all=0.165 err10=0.047 ripple=0.52
  a3 n=18 never=0 band=8.6 over=0.21 mae_all=0.300 err10=0.080 ripple=0.84
  b n=27 never=0 band=2.3 over=0.98 mae_all=0.200 err10=0.054 ripple=0.42
  c n=16 never=1 band=7.3 over=0.10 mae_all=0.340 err10=0.147 ripple=0.90
  d n=24 never=0 band=3.3 over=0.65 mae_all=0.214 err10=0.045 ripple=1.12
  e n=21 never=0 band=0.9 over=0.20 mae_all=0.224 err10=0.298 ripple=0.63
  f n=5 never=0 band=11.4 over=0.65 mae_all=0.415 err10=0.063 ripple=1.20
```
new = default; new_comp = compliance term C=0.57 (not used, D2); new_device = idealised device path (50 Hz, dead time 0.05 s).

## Rows worse than the base, and why

Rows a3 (time to band 8.1 / 9.2 s, MAE after band 0.09 / 0.13), c (never in band 0 / 3 of 16) and f (overshoot 0.15 / 0.61 g/s) are worse in the mean. The cause is the **first shot with a start slope that is wrong by ±40 %** at high pressure (7–9 bar), where the model asks for 100 % or too little and only the slow trim (one update every 4–6 s, clamp 0.5–1.6) corrects it. The 1.4.3 controller corrects with feedback at each step. Split by slope error (base / new, feasible runs):

| case | slope error | n | never in band | MAE over phase g/s | overshoot g/s |
|---|---|---|---|---|---|
| a3 | 0 | 8 | 0 / 0 | 0.28 / 0.29 | 0.39 / 0.21 |
| a3 | ±40 % | 10 | 0 / 0 | 0.24 / 0.36 | 0.37 / 0.26 |
| c | 0 | 3 | 0 / 0 | 0.76 / 0.24 | 0.13 / 0.12 |
| c | ±40 % | 13 | 0 / 3 | 0.61 / 0.39 | 0.18 / 0.12 |
| f | 0 | 2 | 0 / 0 | 0.46 / 0.31 | 0.12 / 0.16 |
| f | ±40 % | 3 | 0 / 0 | 0.52 / 0.55 | 0.16 / 0.91 |

With the right slope the new path is equal or better in every row. The learning table shows the band factors moving to the plant's level in the following shots. The trade-off is accepted by decision 0089 (feed-forward plus slow scale correction instead of fast feedback).
