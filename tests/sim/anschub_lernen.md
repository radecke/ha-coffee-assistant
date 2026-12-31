# Learning the drive strength from short pulls (decision 0094, item 7)

`anschub_lernen_sim.py`; plant and runtime of `fluss_anschub_sim.py`, weight noise 0.2 g per frame
(recorded brews: about 0.22 g), 3 frames per second on half of the 81 plants. Every pull is followed
by a 10-s fall to 2 g/s. "old" is the rule of 1.7.0b1.

## Rule and constants

Each window's flow (slope of the stored weight) is divided by the pump model's flow, lagged by 2 s.
"Soon": 2 s, starting 1.5 s after the drive's end. "Later": the next 3 s, at least 2 s.
Stronger below soon/later 0.88 (only if the water need ended the drive and the peak stayed under
110 % of the target), weaker above 1.12 or when the peak (2.5-s slope) passes the target by more
than 10 %. Steps: +0.15 s, -0.1 to -0.25 s.

The comparison ends where the model flow leaves 0.3 to 1.3 of its value right after the drive. A
next flow phase whose target is not above the pull's asks for nothing more: what the pump delivers
there above the target (the pressure falls after a strong drive) is the drive's flow. From the start
of any other next phase, the peak counts only until the pump is asked for 1.1 times the target's
model flow, and there is no comparison if the pump is asked for that much (of the target, or of what
the pull itself asked for if that was more) before the window "soon" has ended. Without a comparison
because of such a higher phase, the peak up to 0.5 s into that phase still makes the drive weaker
when it passed the target by more than 10 % (never stronger, and not with a pump model that does not
fit). A window with a gap in its frames takes pairs half the data apart instead of half the window.

## Verdicts against the truth (strengths 0.4 to 2.0, held-out noise seeds)

Truth from the noise-free cup flow of a long pull. Too weak: more than 15 % of the settled flow is
missing 1.5-3.5 s after the drive and the strength 2.0 does better. Too strong: the peak passes the
settled flow by more than 10 % and the strength 0.4 does better. Right: deficit under 10 %, peak
under 8 %. "none": share of brews without a verdict. "WRONG": share of all brews with the opposite
direction. The constants of the two windows and the thresholds were chosen on the 81 plants with other seeds
(no variants, glitches or device).

```
== held_plants.pkl
3 s         old: n=405, none 30 %, weak(130) up/stay/down 100/0/0, right(23) up/stay/down 48/39/13, strong(12) up/stay/down 0/0/100, WRONG 0.0 %
3 s         new: n=405, none 0 %, weak(189) up/stay/down 96/4/0, right(27) up/stay/down 4/96/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
4 s         old: n=405, none 37 %, weak(119) up/stay/down 99/1/0, right(21) up/stay/down 43/38/19, strong(7) up/stay/down 0/0/100, WRONG 0.0 %
4 s         new: n=405, none 2 %, weak(180) up/stay/down 94/6/0, right(27) up/stay/down 4/96/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
5 s         old: n=405, none 39 %, weak(119) up/stay/down 96/3/2, right(21) up/stay/down 29/43/29, strong(7) up/stay/down 0/0/100, WRONG 0.5 %
5 s         new: n=405, none 3 %, weak(176) up/stay/down 94/6/0, right(27) up/stay/down 0/100/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
exit 3 g/s  old: n=405, none 50 %, weak(77) up/stay/down 95/3/3, right(24) up/stay/down 38/38/25, strong(9) up/stay/down 0/0/100, WRONG 0.5 %
exit 3 g/s  new: n=405, none 4 %, weak(175) up/stay/down 93/7/0, right(27) up/stay/down 4/96/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
8 s         old: n=405, none 71 %, weak(55) up/stay/down 93/7/0, right(23) up/stay/down 35/61/4, strong(2) up/stay/down 0/100/0, WRONG 0.0 %
8 s         new: n=405, none 4 %, weak(175) up/stay/down 93/7/0, right(27) up/stay/down 0/100/0, strong(12) up/stay/down 0/75/25, WRONG 0.0 %
12 s        old: n=405, none 66 %, weak(68) up/stay/down 94/6/0, right(22) up/stay/down 41/55/5, strong(2) up/stay/down 0/0/100, WRONG 0.0 %
12 s        new: n=405, none 4 %, weak(175) up/stay/down 93/7/0, right(27) up/stay/down 0/100/0, strong(12) up/stay/down 0/83/17, WRONG 0.0 %
== held_variants.pkl
3 s         old: n=745, none 35 %, weak(159) up/stay/down 100/0/0, right(52) up/stay/down 19/67/13, strong(53) up/stay/down 2/8/91, WRONG 0.1 %
3 s         new: n=745, none 2 %, weak(248) up/stay/down 90/10/0, right(74) up/stay/down 1/95/4, strong(63) up/stay/down 2/32/67, WRONG 0.1 %
4 s         old: n=745, none 38 %, weak(161) up/stay/down 96/3/1, right(52) up/stay/down 10/75/15, strong(46) up/stay/down 0/2/98, WRONG 0.3 %
4 s         new: n=745, none 5 %, weak(227) up/stay/down 88/12/0, right(74) up/stay/down 1/88/11, strong(63) up/stay/down 2/35/63, WRONG 0.1 %
5 s         old: n=745, none 44 %, weak(147) up/stay/down 96/1/3, right(52) up/stay/down 8/77/15, strong(45) up/stay/down 0/2/98, WRONG 0.5 %
5 s         new: n=745, none 8 %, weak(217) up/stay/down 86/14/0, right(74) up/stay/down 1/88/11, strong(63) up/stay/down 2/38/60, WRONG 0.1 %
exit 3 g/s  old: n=745, none 58 %, weak(78) up/stay/down 81/14/5, right(49) up/stay/down 24/59/16, strong(49) up/stay/down 0/2/98, WRONG 0.5 %
exit 3 g/s  new: n=745, none 10 %, weak(212) up/stay/down 86/14/0, right(74) up/stay/down 1/95/4, strong(63) up/stay/down 2/33/65, WRONG 0.1 %
8 s         old: n=745, none 73 %, weak(49) up/stay/down 86/14/0, right(45) up/stay/down 13/76/11, strong(27) up/stay/down 11/4/85, WRONG 0.4 %
8 s         new: n=745, none 10 %, weak(212) up/stay/down 85/15/0, right(74) up/stay/down 0/89/11, strong(63) up/stay/down 2/63/35, WRONG 0.1 %
12 s        old: n=745, none 71 %, weak(69) up/stay/down 88/12/0, right(47) up/stay/down 11/74/15, strong(28) up/stay/down 7/4/89, WRONG 0.3 %
12 s        new: n=745, none 10 %, weak(212) up/stay/down 85/15/0, right(74) up/stay/down 0/89/11, strong(63) up/stay/down 2/63/35, WRONG 0.1 %
== held_glitches.pkl
3 s         old: n=405, none 26 %, weak(139) up/stay/down 66/0/34, right(25) up/stay/down 24/28/48, strong(12) up/stay/down 0/0/100, WRONG 11.6 %
3 s         new: n=405, none 1 %, weak(189) up/stay/down 95/5/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
4 s         old: n=405, none 33 %, weak(134) up/stay/down 50/0/50, right(21) up/stay/down 14/33/52, strong(7) up/stay/down 0/0/100, WRONG 16.5 %
4 s         new: n=405, none 2 %, weak(182) up/stay/down 93/7/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
5 s         old: n=405, none 40 %, weak(125) up/stay/down 48/2/50, right(21) up/stay/down 14/24/62, strong(7) up/stay/down 0/0/100, WRONG 15.6 %
5 s         new: n=405, none 3 %, weak(181) up/stay/down 93/7/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/58/42, WRONG 0.0 %
exit 3 g/s  old: n=405, none 51 %, weak(71) up/stay/down 52/0/48, right(26) up/stay/down 23/23/54, strong(9) up/stay/down 0/0/100, WRONG 8.4 %
exit 3 g/s  new: n=405, none 3 %, weak(181) up/stay/down 93/7/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/42/58, WRONG 0.0 %
8 s         old: n=405, none 75 %, weak(43) up/stay/down 44/2/53, right(23) up/stay/down 17/22/61, strong(2) up/stay/down 0/100/0, WRONG 5.7 %
8 s         new: n=405, none 3 %, weak(181) up/stay/down 92/8/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/75/25, WRONG 0.0 %
12 s        old: n=405, none 68 %, weak(63) up/stay/down 48/2/51, right(22) up/stay/down 18/14/68, strong(2) up/stay/down 0/0/100, WRONG 7.9 %
12 s        new: n=405, none 3 %, weak(181) up/stay/down 92/8/0, right(27) up/stay/down 7/93/0, strong(12) up/stay/down 0/83/17, WRONG 0.0 %
== held_device.pkl
3 s         old: n=200, none 35 %, weak(41) up/stay/down 100/0/0, right(21) up/stay/down 43/38/19, WRONG 0.0 %
3 s         new: n=200, none 0 %, weak(63) up/stay/down 95/5/0, right(31) up/stay/down 23/77/0, WRONG 0.0 %
4 s         old: n=200, none 42 %, weak(40) up/stay/down 100/0/0, right(20) up/stay/down 40/35/25, WRONG 0.0 %
4 s         new: n=200, none 0 %, weak(63) up/stay/down 95/5/0, right(31) up/stay/down 6/94/0, WRONG 0.0 %
5 s         old: n=200, none 50 %, weak(40) up/stay/down 100/0/0, right(19) up/stay/down 37/37/26, WRONG 0.0 %
5 s         new: n=200, none 0 %, weak(63) up/stay/down 90/10/0, right(31) up/stay/down 3/97/0, WRONG 0.0 %
exit 3 g/s  old: n=200, none 58 %, weak(24) up/stay/down 96/0/4, right(16) up/stay/down 31/38/31, WRONG 0.5 %
exit 3 g/s  new: n=200, none 0 %, weak(63) up/stay/down 90/10/0, right(31) up/stay/down 19/81/0, WRONG 0.0 %
8 s         old: n=200, none 62 %, weak(20) up/stay/down 80/20/0, right(18) up/stay/down 11/72/17, WRONG 0.0 %
8 s         new: n=200, none 0 %, weak(63) up/stay/down 90/10/0, right(31) up/stay/down 0/100/0, WRONG 0.0 %
12 s        old: n=200, none 60 %, weak(24) up/stay/down 92/8/0, right(18) up/stay/down 33/50/17, WRONG 0.0 %
12 s        new: n=200, none 0 %, weak(63) up/stay/down 90/10/0, right(31) up/stay/down 0/100/0, WRONG 0.0 %
```

## 20 brews one after the other, learning (held-out noise seeds, Home Assistant path, 81 plants)

t90: a long pull without noise at the learned strength, paired over the plants.

| pull | model error | rule | verdict share | tau after 5 | after 10 | after 20 | sd after 20 | scatter brews 11-20 | at 2.0 | end too weak / too strong | t90 s paired (n) | t90 reach | overshoot mean / worst % brews 11-20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3 s | -25 % | old | 48 % | 0.90 | 0.98 | 1.04 | 0.52 | 0.03 | 3/27 | 6 / 0 | 5.82 (27) | 100 % | 6.8 / 25 |
| 3 s | -25 % | new | 100 % | 1.13 | 1.28 | 1.37 | 0.61 | 0.04 | 8/27 | 0 / 0 | 5.56 (27) | 100 % | 7.5 / 25 |
| 3 s | +0 % | old | 100 % | 1.64 | 1.89 | 1.93 | 0.21 | 0.03 | 23/27 | 0 / 0 | 6.48 (27) | 100 % | 0.6 / 10 |
| 3 s | +0 % | new | 100 % | 1.57 | 1.78 | 1.84 | 0.32 | 0.02 | 19/27 | 1 / 0 | 6.61 (27) | 100 % | 0.2 / 9 |
| 3 s | +25 % | old | 62 % | 1.44 | 1.67 | 1.80 | 0.34 | 0.04 | 18/27 | 5 / 0 | 8.82 (27) | 100 % | 0.0 / 0 |
| 3 s | +25 % | new | 100 % | 1.62 | 1.86 | 1.90 | 0.24 | 0.01 | 22/27 | 2 / 0 | 9.07 (27) | 100 % | 0.0 / 0 |
| 3 s | all | old | 70 % | 1.33 | 1.51 | 1.59 | 0.54 | 0.03 | 44/81 | 11 / 0 | 7.04 (81) | 100 % | 2.5 / 25 |
| 3 s | all | new | 100 % | 1.44 | 1.64 | 1.70 | 0.48 | 0.02 | 49/81 | 3 / 0 | 7.08 (81) | 100 % | 2.6 / 25 |
| 4 s | -25 % | old | 39 % | 0.89 | 0.91 | 0.90 | 0.51 | 0.03 | 3/27 | 5 / 0 | 5.93 (27) | 100 % | 8.0 / 28 |
| 4 s | -25 % | new | 100 % | 1.10 | 1.24 | 1.32 | 0.62 | 0.04 | 8/27 | 0 / 1 | 5.60 (27) | 100 % | 8.6 / 28 |
| 4 s | +0 % | old | 100 % | 1.59 | 1.87 | 1.90 | 0.22 | 0.03 | 21/27 | 0 / 0 | 6.48 (27) | 100 % | 0.6 / 11 |
| 4 s | +0 % | new | 100 % | 1.54 | 1.77 | 1.83 | 0.33 | 0.02 | 19/27 | 1 / 0 | 6.62 (27) | 100 % | 0.4 / 11 |
| 4 s | +25 % | old | 59 % | 1.43 | 1.65 | 1.77 | 0.35 | 0.04 | 18/27 | 5 / 0 | 8.85 (27) | 100 % | 0.0 / 0 |
| 4 s | +25 % | new | 100 % | 1.61 | 1.86 | 1.89 | 0.26 | 0.01 | 21/27 | 2 / 0 | 9.11 (27) | 100 % | 0.0 / 0 |
| 4 s | all | old | 66 % | 1.31 | 1.48 | 1.53 | 0.58 | 0.03 | 42/81 | 10 / 0 | 7.09 (81) | 100 % | 2.9 / 28 |
| 4 s | all | new | 100 % | 1.42 | 1.62 | 1.68 | 0.50 | 0.02 | 48/81 | 3 / 1 | 7.11 (81) | 100 % | 3.0 / 28 |
| 5 s | -25 % | old | 30 % | 0.93 | 0.91 | 0.90 | 0.49 | 0.01 | 3/27 | 7 / 0 | 5.93 (27) | 100 % | 8.5 / 30 |
| 5 s | -25 % | new | 100 % | 1.13 | 1.24 | 1.32 | 0.62 | 0.05 | 8/27 | 0 / 1 | 5.60 (27) | 100 % | 9.1 / 30 |
| 5 s | +0 % | old | 100 % | 1.54 | 1.76 | 1.82 | 0.37 | 0.05 | 19/27 | 1 / 0 | 6.57 (27) | 100 % | 0.6 / 13 |
| 5 s | +0 % | new | 100 % | 1.53 | 1.76 | 1.84 | 0.32 | 0.03 | 19/27 | 1 / 0 | 6.62 (27) | 100 % | 0.5 / 13 |
| 5 s | +25 % | old | 54 % | 1.38 | 1.58 | 1.71 | 0.38 | 0.04 | 15/27 | 6 / 0 | 8.89 (27) | 100 % | 0.0 / 0 |
| 5 s | +25 % | new | 100 % | 1.60 | 1.85 | 1.88 | 0.27 | 0.01 | 21/27 | 2 / 0 | 9.10 (27) | 100 % | 0.0 / 0 |
| 5 s | all | old | 61 % | 1.28 | 1.42 | 1.48 | 0.58 | 0.03 | 37/81 | 14 / 0 | 7.13 (81) | 100 % | 3.0 / 30 |
| 5 s | all | new | 100 % | 1.42 | 1.61 | 1.68 | 0.50 | 0.03 | 48/81 | 3 / 1 | 7.10 (81) | 100 % | 3.2 / 30 |
| exit 3 g/s | -25 % | old | 37 % | 0.83 | 0.83 | 0.85 | 0.36 | 0.03 | 0/27 | 7 / 0 | 5.91 (27) | 100 % | 7.8 / 27 |
| exit 3 g/s | -25 % | new | 100 % | 1.11 | 1.26 | 1.37 | 0.60 | 0.04 | 8/27 | 0 / 0 | 5.56 (27) | 100 % | 8.4 / 27 |
| exit 3 g/s | +0 % | old | 65 % | 1.37 | 1.55 | 1.62 | 0.44 | 0.03 | 13/27 | 7 / 0 | 6.63 (27) | 100 % | 0.6 / 10 |
| exit 3 g/s | +0 % | new | 99 % | 1.53 | 1.76 | 1.82 | 0.32 | 0.02 | 18/27 | 1 / 0 | 6.63 (27) | 100 % | 0.3 / 10 |
| exit 3 g/s | +25 % | old | 34 % | 1.24 | 1.38 | 1.44 | 0.47 | 0.02 | 11/27 | 14 / 0 | 8.72 (27) | 100 % | 0.0 / 0 |
| exit 3 g/s | +25 % | new | 99 % | 1.57 | 1.84 | 1.87 | 0.26 | 0.01 | 20/27 | 2 / 0 | 9.10 (27) | 100 % | 0.0 / 0 |
| exit 3 g/s | all | old | 46 % | 1.15 | 1.25 | 1.30 | 0.54 | 0.03 | 24/81 | 28 / 0 | 7.09 (81) | 100 % | 2.8 / 27 |
| exit 3 g/s | all | new | 99 % | 1.40 | 1.62 | 1.69 | 0.48 | 0.02 | 46/81 | 3 / 0 | 7.10 (81) | 100 % | 2.9 / 27 |
| 8 s | -25 % | old | 7 % | 1.03 | 1.04 | 1.05 | 0.12 | 0.01 | 0/27 | 8 / 0 | 5.78 (27) | 100 % | 9.2 / 30 |
| 8 s | -25 % | new | 100 % | 1.19 | 1.31 | 1.40 | 0.52 | 0.05 | 8/27 | 0 / 1 | 5.53 (27) | 100 % | 9.3 / 30 |
| 8 s | +0 % | old | 59 % | 1.24 | 1.41 | 1.53 | 0.45 | 0.06 | 10/27 | 8 / 0 | 6.68 (27) | 100 % | 0.7 / 13 |
| 8 s | +0 % | new | 99 % | 1.49 | 1.73 | 1.80 | 0.34 | 0.03 | 17/27 | 2 / 0 | 6.65 (27) | 100 % | 0.5 / 13 |
| 8 s | +25 % | old | 20 % | 1.16 | 1.25 | 1.38 | 0.44 | 0.04 | 7/27 | 15 / 0 | 8.74 (27) | 100 % | 0.0 / 0 |
| 8 s | +25 % | new | 99 % | 1.57 | 1.82 | 1.87 | 0.28 | 0.02 | 20/27 | 2 / 0 | 9.10 (27) | 100 % | 0.0 / 0 |
| 8 s | all | old | 29 % | 1.14 | 1.23 | 1.32 | 0.42 | 0.04 | 17/81 | 31 / 0 | 7.06 (81) | 100 % | 3.3 / 30 |
| 8 s | all | new | 99 % | 1.42 | 1.62 | 1.69 | 0.44 | 0.03 | 45/81 | 4 / 1 | 7.09 (81) | 100 % | 3.3 / 30 |
| 12 s | -25 % | old | 10 % | 1.06 | 1.08 | 1.11 | 0.24 | 0.01 | 0/27 | 5 / 0 | 5.69 (27) | 100 % | 9.4 / 30 |
| 12 s | -25 % | new | 100 % | 1.20 | 1.35 | 1.47 | 0.43 | 0.04 | 7/27 | 0 / 1 | 5.50 (27) | 100 % | 9.4 / 30 |
| 12 s | +0 % | old | 64 % | 1.25 | 1.45 | 1.56 | 0.44 | 0.06 | 11/27 | 6 / 0 | 6.68 (27) | 100 % | 0.7 / 13 |
| 12 s | +0 % | new | 99 % | 1.49 | 1.73 | 1.80 | 0.34 | 0.03 | 17/27 | 2 / 0 | 6.65 (27) | 100 % | 0.5 / 13 |
| 12 s | +25 % | old | 21 % | 1.14 | 1.24 | 1.38 | 0.46 | 0.04 | 7/27 | 15 / 0 | 8.76 (27) | 100 % | 0.0 / 0 |
| 12 s | +25 % | new | 99 % | 1.57 | 1.82 | 1.87 | 0.28 | 0.02 | 20/27 | 2 / 0 | 9.10 (27) | 100 % | 0.0 / 0 |
| 12 s | all | old | 32 % | 1.15 | 1.26 | 1.35 | 0.43 | 0.04 | 18/81 | 26 / 0 | 7.04 (81) | 100 % | 3.3 / 30 |
| 12 s | all | new | 99 % | 1.42 | 1.63 | 1.71 | 0.40 | 0.03 | 44/81 | 4 / 1 | 7.08 (81) | 100 % | 3.3 / 30 |

## The pump device (27 plants, held-out seeds)

| pull | model error | rule | verdict share | tau after 5 | after 10 | after 20 | sd after 20 | scatter brews 11-20 | at 2.0 | end too weak / too strong | t90 s paired (n) | t90 reach | overshoot mean / worst % brews 11-20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3 s | -25 % | old | 46 % | 0.81 | 0.78 | 0.83 | 0.37 | 0.04 | 0/9 | 0 / 0 | 4.14 (9) | 100 % | 5.6 / 24 |
| 3 s | -25 % | new | 100 % | 1.04 | 1.04 | 1.04 | 0.12 | 0.02 | 0/9 | 0 / 0 | 3.97 (9) | 100 % | 6.2 / 24 |
| 3 s | +0 % | old | 100 % | 1.36 | 1.54 | 1.65 | 0.43 | 0.04 | 4/9 | 0 / 1 | 4.46 (9) | 100 % | 0.8 / 8 |
| 3 s | +0 % | new | 100 % | 1.10 | 1.15 | 1.15 | 0.24 | 0.00 | 0/9 | 0 / 0 | 4.66 (9) | 100 % | 0.4 / 8 |
| 3 s | +25 % | old | 32 % | 1.12 | 1.18 | 1.23 | 0.31 | 0.01 | 1/9 | 4 / 0 | 7.05 (9) | 100 % | 0.1 / 7 |
| 3 s | +25 % | new | 100 % | 1.30 | 1.39 | 1.47 | 0.37 | 0.03 | 2/9 | 2 / 0 | 7.49 (9) | 100 % | 0.1 / 7 |
| 3 s | all | old | 59 % | 1.09 | 1.17 | 1.23 | 0.50 | 0.03 | 5/27 | 4 / 1 | 5.21 (27) | 100 % | 2.2 / 24 |
| 3 s | all | new | 100 % | 1.15 | 1.19 | 1.22 | 0.32 | 0.02 | 2/27 | 2 / 0 | 5.37 (27) | 100 % | 2.3 / 24 |
| exit 3 g/s | -25 % | old | 42 % | 0.84 | 0.80 | 0.92 | 0.44 | 0.04 | 0/9 | 0 / 0 | 4.08 (9) | 100 % | 6.8 / 27 |
| exit 3 g/s | -25 % | new | 100 % | 1.02 | 1.02 | 1.06 | 0.11 | 0.01 | 0/9 | 0 / 0 | 3.97 (9) | 100 % | 6.9 / 27 |
| exit 3 g/s | +0 % | old | 83 % | 1.27 | 1.43 | 1.54 | 0.52 | 0.05 | 4/9 | 1 / 1 | 4.59 (9) | 100 % | 1.0 / 11 |
| exit 3 g/s | +0 % | new | 100 % | 1.09 | 1.14 | 1.14 | 0.25 | 0.01 | 0/9 | 0 / 0 | 4.66 (9) | 100 % | 0.6 / 11 |
| exit 3 g/s | +25 % | old | 12 % | 1.02 | 1.03 | 1.05 | 0.10 | 0.00 | 0/9 | 5 / 0 | 7.80 (9) | 100 % | 0.1 / 11 |
| exit 3 g/s | +25 % | new | 100 % | 1.25 | 1.37 | 1.44 | 0.38 | 0.03 | 2/9 | 2 / 0 | 7.54 (9) | 100 % | 0.1 / 11 |
| exit 3 g/s | all | old | 46 % | 1.04 | 1.09 | 1.17 | 0.48 | 0.03 | 4/27 | 6 / 1 | 5.49 (27) | 100 % | 2.6 / 27 |
| exit 3 g/s | all | new | 100 % | 1.12 | 1.18 | 1.21 | 0.31 | 0.02 | 2/27 | 2 / 0 | 5.39 (27) | 100 % | 2.5 / 27 |
| 8 s | -25 % | old | 21 % | 1.03 | 1.08 | 1.14 | 0.31 | 0.02 | 0/9 | 0 / 0 | 3.97 (9) | 100 % | 8.0 / 30 |
| 8 s | -25 % | new | 100 % | 1.02 | 1.02 | 1.04 | 0.09 | 0.01 | 0/9 | 0 / 0 | 3.98 (9) | 100 % | 7.7 / 30 |
| 8 s | +0 % | old | 79 % | 1.23 | 1.37 | 1.49 | 0.45 | 0.05 | 3/9 | 1 / 1 | 4.60 (9) | 100 % | 1.1 / 11 |
| 8 s | +0 % | new | 100 % | 1.09 | 1.11 | 1.11 | 0.26 | 0.01 | 0/9 | 0 / 0 | 4.71 (9) | 100 % | 0.8 / 11 |
| 8 s | +25 % | old | 13 % | 1.02 | 1.03 | 1.07 | 0.10 | 0.01 | 0/9 | 5 / 0 | 7.75 (9) | 100 % | 0.1 / 12 |
| 8 s | +25 % | new | 100 % | 1.25 | 1.37 | 1.41 | 0.38 | 0.02 | 2/9 | 2 / 0 | 7.54 (9) | 100 % | 0.1 / 12 |
| 8 s | all | old | 38 % | 1.09 | 1.16 | 1.23 | 0.37 | 0.03 | 3/27 | 6 / 1 | 5.44 (27) | 100 % | 3.1 / 30 |
| 8 s | all | new | 100 % | 1.12 | 1.17 | 1.18 | 0.32 | 0.01 | 2/27 | 2 / 0 | 5.41 (27) | 100 % | 2.9 / 30 |

## Reading the tables

The numbers below that are not in the tables come from noise-free long pulls and from extra sequences
on the same plants (pull with exit at 3 g/s, then the fall).

- Strength at 2.0 (the limit): 46 of 81 plants after the exit pull here, more than with the old rule.
  At those plants the flow soon after the drive is still under the settled flow at strength 2.0: by
  2 to 58 % per plant (mean 23, 28 and 31 % for a model error of -25, 0 and +25 %). 4 of the 46 pass
  the settled flow, by up to 6 %. So for most of them this is the limit and not a runaway. Within one
  machine the strength scatters by 0.01-0.05 s over brews 11-20.
- A part of the "up" verdicts comes from the lag of the cup, not from a weak drive. Where the puck
  passes its settled flow already at the drive's end (0.9 to 1.1 of it), so only the cup is behind,
  23 % of the brews still say "up", and 61 % with a cup lag of 3 s. With a slow cup, 21 of 27 plants
  end at 2.0 (old rule 6).
- What the higher strength brings (81 plants, long pull at the learned strength): 80 % of the settled
  flow after 4.73 s (old rule 5.02 s, cautious start 5.35 s), 13.9 g after 6 s (13.5 g, 13.2 g).
  90 % comes no sooner on average (7.08 s with both rules).
- What it costs: mean overshoot in the first 8 s 3.1 % (old 3.0 %), worst 27 % with both. With the
  model 25 % low, 31 % of the late brews pass the target by more than 15 % (old 26 %). With a fast
  cup (0.6 s), 90 % comes after 5.6 s (old 5.2 s).
- Model 25 % high, exit pull: t90 0.38 s later than old. About 70 % of that comes from 4 plants whose
  strength ended lower than with the old rule, most of it from one (2.0 to 1.15, 6.6 s later);
  15 plants with a higher strength add 0.2 s each.
- Model 25 % low: mean overshoot 0.0-0.7 points higher than old in the tables (the old rule mostly
  gave no verdict there); worst case equal.
- Too strong on 8-s and longer pulls: a drive whose excess stays under 10 % of the *target* is kept,
  even if it passes a settled flow under the target.

## Next phases, overshoot and right drives

A probe outside the tool: 96 random machines (half of them overshoot easily), both control paths, 19
shapes, strengths 0.5 to 2.0, a seed set that was not used to choose anything. "old" is the first
version of this rule (peak and comparison running on into any next phase), "before" the version
without the two points above (lower next flow phase, peak before a higher phase).

| 19 shapes, both paths | old | before | this rule |
|---|---|---|---|
| brews where the cup really passed the target by more than 15 %: judged "weaker" | 596 of 1054 | 384 | 707 |
| right drives judged "weaker" | 274 of 1792 | 84 | 87 |
| weak drives judged "stronger" | 1408 of 2262 | 1226 | 1226 |
| brews with a verdict | 80 % | 65 % | 68 % |
| wrong direction | 0.43 % | 0.05 % | 0.05 % |

Limits:

- "No right drive is judged weaker" does not hold. Most of the 87 come from two shapes and are the
  same under all three rules: a 2.5-s pull followed at once by 2 g/s (the cup drains slower than the
  model: 16 of 36 right drives in Home Assistant, 28 of 65 on the device), and a pause followed by a
  new phase, whose own drive is judged (16 of 36 and 16 of 64). The rest: single brews, among them 5 of
  65 for a 2.5-s pull and then 5 g/s on the device, and 3 of 35 for a 6-s pull and then 6 g/s in Home
  Assistant, where the cup really was 8 to 10 % over.
- "Right" here means right against the settled flow of a long pull. On another set, with a falling
  next phase, a few right drives pass the *target* by 10 to 13 % for a moment and are judged weaker
  (as in the first version of the rule).
- A next phase that needs much more pump soon after the pull still leaves most brews without a
  comparison, so a weak drive there rarely gets stronger.
- A 2.5-s pull before a higher phase shows little of an overshoot (the slope takes 2.5 s): in Home
  Assistant 12 of 19 brews more than 25 % over are judged weaker.
- The limit 1.1, the comparison bound 1.3 and the 0.5 s into the next phase were chosen on other
  seed sets; the other constants on the 81 plants with other seeds than the held-out ones.
