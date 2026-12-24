## Diagnostics for purchase-ablation

Each pair follows the heading order. Tied winners share first place. Effects give equal weight to setups and lineups, then seats. Shared setups have the same options and lineups at all compared counts.

Intervals are nominal paired 95% estimates. A dash means no comparison or zero variance. These exploratory patterns cannot establish a cause or qualify a policy.

### candidate minus hard

| Seats | Deals | First place | Change (pp) | Losing setups | Shared setups (pp) | Chaos | Extra Chaos (pp) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 5,616 | 40.56% / 36.00% | +4.56 [+3.17, +5.95] | 4/48 | 40 · +4.53 [+3.02, +6.04] | 4.6% / 8.4% | -3.76 [-4.57, -2.95] |
| 4 | 5,520 | 29.10% / 23.93% | +5.17 [+3.84, +6.50] | 6/46 | 40 · +4.70 [+3.27, +6.13] | 11.3% / 16.0% | -4.66 [-5.63, -3.68] |
| 5 | 5,280 | 23.43% / 17.71% | +5.72 [+4.53, +6.91] | 3/44 | 40 · +5.48 [+4.24, +6.72] | 16.0% / 22.4% | -6.40 [-7.48, -5.32] |
| 6 | 5,040 | 24.79% / 20.34% | +4.45 [+3.10, +5.81] | 7/40 | 40 · +4.45 [+3.10, +5.81] | 11.9% / 26.3% | -14.40 [-15.66, -13.15] |

First-place contributions use **all** deals as the denominator. Two eliminations contribute zero.

| Seats | Only one eliminated | Contribution (pp) | Both survive | Contribution (pp) |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 170 / 381 | +1.21 [+0.84, +1.59] | 4,977 | +3.35 [+2.00, +4.69] |
| 4 | 251 / 508 | +1.45 [+0.99, +1.91] | 4,388 | +3.72 [+2.47, +4.98] |
| 5 | 267 / 605 | +1.57 [+1.08, +2.06] | 3,832 | +4.15 [+3.06, +5.23] |
| 6 | 222 / 948 | +2.71 [+2.18, +3.24] | 3,491 | +1.75 [+0.50, +2.99] |

Through turn seven, among deals where both versions were still active. Means show spaces moved on the misery track, ownership proportions, markers and cash. Recovery includes relief.

| Seats | Pairs | Card damage | Recovery | Relief | Human Body | Holy Indulgence | Markers | Cash |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 5,616 | 3.90 / 4.10 | 1.10 / 0.86 | 0.51 / 0.44 | 0.64 / 0.39 | 0.77 / 0.88 | 15.41 / 14.64 | 71.57 / 64.39 |
| 4 | 5,516 | 8.53 / 8.83 | 1.49 / 1.19 | 0.78 / 0.53 | 0.66 / 0.60 | 0.90 / 0.89 | 14.19 / 13.84 | 79.12 / 76.61 |
| 5 | 5,274 | 12.14 / 12.36 | 1.46 / 1.30 | 0.56 / 0.38 | 0.83 / 0.83 | 0.86 / 0.82 | 13.03 / 12.41 | 87.80 / 83.14 |
| 6 | 5,028 | 13.22 / 14.24 | 2.06 / 2.00 | 1.02 / 0.82 | 0.93 / 0.94 | 0.95 / 0.94 | 12.76 / 12.56 | 103.71 / 97.64 |

Eliminations where the other version earned first-place credit. These raw counts describe selected losses. The final trigger may follow many earlier choices.

| Seats | Cards | Final cards | Purchase | Stabilization | Other |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 6 / 22 | 15 / 60 | 0 / 0 | 3 / 10 | 0 / 0 |
| 4 | 16 / 47 | 26 / 67 | 0 / 0 | 2 / 10 | 0 / 0 |
| 5 | 20 / 63 | 21 / 50 | 0 / 0 | 5 / 15 | 0 / 1 |
| 6 | 19 / 101 | 6 / 50 | 0 / 0 | 3 / 14 | 0 / 0 |

### Additional comparisons

Planning nodes and measured JVM decision time are means per game for each arm. Timings depend on the host and exclude the incumbent's base decision.

| Comparison | Seats | First place (pp) | Extra Chaos (pp) | Planning nodes | Time (ms) | Suggested test |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| baseline minus hard | 3 | +4.24 [+2.81, +5.67] | -3.69 [-4.53, -2.84] | 368.8 / 0.0 | 29.068 / 0.002 | ordinary |
| baseline minus hard | 4 | +4.58 [+3.15, +6.02] | +0.34 [-0.84, +1.52] | 371.7 / 0.0 | 42.454 / 0.001 | ordinary |
| baseline minus hard | 5 | +0.00 [—] | +0.00 [—] | 0.0 / 0.0 | 0.001 / 0.001 | ordinary |
| baseline minus hard | 6 | +0.00 [—] | +0.00 [—] | 0.0 / 0.0 | 0.001 / 0.001 | ordinary |
| candidate minus hard | 3 | +4.56 [+3.17, +5.95] | -3.76 [-4.57, -2.95] | 0.0 / 0.0 | 2.556 / 0.002 | ordinary |
| candidate minus hard | 4 | +5.17 [+3.84, +6.50] | -4.66 [-5.63, -3.68] | 0.0 / 0.0 | 2.259 / 0.001 | ordinary |
| candidate minus hard | 5 | +5.72 [+4.53, +6.91] | -6.40 [-7.48, -5.32] | 0.0 / 0.0 | 2.148 / 0.001 | ordinary |
| candidate minus hard | 6 | +4.45 [+3.10, +5.81] | -14.40 [-15.66, -13.15] | 0.0 / 0.0 | 2.960 / 0.001 | ordinary |
| candidate minus without-economy | 3 | +4.42 [+3.30, +5.54] | +0.62 [+0.05, +1.20] | 0.0 / 0.0 | 2.556 / 2.501 | survival |
| candidate minus without-economy | 4 | +2.69 [+1.42, +3.96] | +1.11 [+0.28, +1.93] | 0.0 / 0.0 | 2.259 / 2.250 | survival |
| candidate minus without-economy | 5 | +1.25 [+0.11, +2.39] | +5.15 [+4.25, +6.05] | 0.0 / 0.0 | 2.148 / 2.141 | survival |
| candidate minus without-economy | 6 | +15.86 [+14.69, +17.04] | -0.38 [-1.30, +0.55] | 0.0 / 0.0 | 2.960 / 2.607 | ordinary |
| candidate minus without-survival | 3 | -3.02 [-4.18, -1.86] | -2.64 [-3.33, -1.94] | 0.0 / 0.0 | 2.556 / 2.476 | economy |
| candidate minus without-survival | 4 | +0.40 [-0.57, +1.36] | -2.30 [-2.97, -1.63] | 0.0 / 0.0 | 2.259 / 2.199 | ordinary |
| candidate minus without-survival | 5 | +0.25 [-0.62, +1.12] | -5.97 [-6.78, -5.15] | 0.0 / 0.0 | 2.148 / 2.044 | ordinary |
| candidate minus without-survival | 6 | -0.11 [-1.15, +0.93] | -3.97 [-4.91, -3.03] | 0.0 / 0.0 | 2.960 / 2.893 | ordinary |
