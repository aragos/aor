# Strategy development

Completed development blocks only. Effects are paired differences in first-place share. Independent qualification requires separate games.

## replication

118,080 executions, 79,023.2 worker CPU seconds on completed deals

[Paired diagnosis](results/replication.md)

- At 3 seats, combined cleared replication.
- At 4 seats, combined cleared replication.
- At 5 seats, combined cleared replication.
- At 6 seats, neither policy cleared replication.

## names-fit

92,512 executions, 58,831.6 worker CPU seconds on completed deals

Found 44,157 eligible interventions in this block. Fitted 3 candidate policies.
No testable interaction was selected.

## purchase-controls

177,168 executions, 117,514.3 worker CPU seconds on completed deals

[Paired diagnosis](results/purchase-controls.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adaptive | 3,744 | 3,744 | +3.29 | +0.80 | — |
| 3 | adaptive-over-guarded | 3,744 | 185 | -0.03 | -0.25 | — |
| 3 | basket | 3,744 | 3,744 | +7.85 | +5.33 | — |
| 3 | combined | 3,744 | 3,744 | +7.37 | +4.84 | — |
| 3 | combined-over-basket | 3,744 | 3,736 | -0.48 | -2.66 | — |
| 3 | combined-over-guarded | 3,744 | 3,439 | +4.06 | +2.33 | — |
| 3 | combined-over-locked | 3,744 | 1,884 | +1.28 | +0.36 | — |
| 3 | combined-over-short | 3,744 | 2,240 | +0.00 | -0.94 | — |
| 3 | guarded | 3,744 | 3,744 | +3.31 | +0.83 | — |
| 3 | guarded-over-learner | 3,744 | 10 | +0.00 | unknown | — |
| 3 | learner | 3,744 | 3,744 | +3.31 | +0.83 | Yes |
| 3 | locked | 3,744 | 3,744 | +6.09 | +3.57 | — |
| 3 | names0 | 3,744 | 3,744 | -1.15 | -3.48 | — |
| 3 | names1 | 3,744 | 3,744 | -2.35 | -4.56 | Yes |
| 3 | names2 | 3,744 | 3,744 | -2.70 | -5.04 | — |
| 3 | rule | 3,744 | 3,743 | -1.27 | -3.62 | — |
| 3 | short | 3,744 | 3,744 | +7.37 | +4.86 | — |
| 3 | short-over-guarded | 3,744 | 3,419 | +4.06 | +2.35 | — |
| 4 | adaptive | 3,680 | 3,679 | +2.21 | -0.38 | Yes |
| 4 | adaptive-over-guarded | 3,680 | 779 | +0.35 | -0.20 | — |
| 4 | basket | 3,680 | 3,678 | +3.60 | +0.99 | — |
| 4 | combined | 3,680 | 3,679 | +5.79 | +3.19 | — |
| 4 | combined-over-basket | 3,680 | 3,644 | +2.19 | -0.17 | — |
| 4 | combined-over-guarded | 3,680 | 3,449 | +3.93 | +1.82 | — |
| 4 | combined-over-locked | 3,680 | 1,471 | +0.60 | -0.28 | — |
| 4 | combined-over-short | 3,680 | 2,268 | +0.69 | -0.57 | — |
| 4 | guarded | 3,680 | 3,679 | +1.86 | -0.72 | Yes |
| 4 | guarded-over-learner | 3,680 | 53 | +0.08 | -0.05 | — |
| 4 | learner | 3,680 | 3,679 | +1.78 | -0.81 | Yes |
| 4 | locked | 3,680 | 3,679 | +5.19 | +2.59 | — |
| 4 | names0 | 3,680 | 3,680 | -2.28 | -4.71 | Yes |
| 4 | names1 | 3,680 | 3,680 | -3.23 | -5.66 | Yes |
| 4 | names2 | 3,680 | 3,680 | -1.14 | -3.63 | — |
| 4 | rule | 3,680 | 3,667 | -3.42 | -5.89 | — |
| 4 | short | 3,680 | 3,679 | +5.10 | +2.50 | — |
| 4 | short-over-guarded | 3,680 | 3,434 | +3.23 | +1.18 | — |
| 5 | adaptive | 3,740 | 3,729 | -1.70 | -3.85 | — |
| 5 | adaptive-over-guarded | 3,740 | 909 | +0.53 | -0.02 | — |
| 5 | basket | 3,740 | 3,728 | +2.06 | -0.11 | — |
| 5 | combined | 3,740 | 3,731 | +1.90 | -0.35 | — |
| 5 | combined-over-basket | 3,740 | 3,615 | -0.16 | -2.08 | — |
| 5 | combined-over-guarded | 3,740 | 3,296 | +4.13 | +2.34 | — |
| 5 | combined-over-locked | 3,740 | 1,114 | +0.44 | -0.29 | — |
| 5 | combined-over-short | 3,740 | 1,870 | +0.17 | -0.88 | — |
| 5 | guarded | 3,740 | 3,729 | -2.23 | -4.38 | — |
| 5 | guarded-over-learner | 3,740 | 72 | +0.08 | -0.05 | — |
| 5 | learner | 3,740 | 3,729 | -2.31 | -4.46 | Yes |
| 5 | locked | 3,740 | 3,731 | +1.46 | -0.78 | — |
| 5 | names0 | 3,740 | 3,740 | -3.74 | -5.88 | Yes |
| 5 | names1 | 3,740 | 3,740 | -5.04 | -7.15 | Yes |
| 5 | names2 | 3,740 | 3,740 | -3.06 | -5.23 | — |
| 5 | rule | 3,740 | 3,687 | +2.18 | -0.02 | — |
| 5 | short | 3,740 | 3,731 | +1.72 | -0.50 | — |
| 5 | short-over-guarded | 3,740 | 3,279 | +3.96 | +2.26 | — |
| 6 | adaptive | 3,600 | 3,588 | -6.44 | -8.46 | Yes |
| 6 | adaptive-over-guarded | 3,600 | 1,621 | +0.25 | -0.35 | — |
| 6 | basket | 3,600 | 3,588 | -6.78 | -8.75 | Yes |
| 6 | combined | 3,600 | 3,587 | -4.00 | -6.04 | Yes |
| 6 | combined-over-basket | 3,600 | 3,412 | +2.78 | +1.16 | — |
| 6 | combined-over-guarded | 3,600 | 3,256 | +2.69 | +1.15 | — |
| 6 | combined-over-locked | 3,600 | 844 | +0.14 | -0.57 | — |
| 6 | combined-over-short | 3,600 | 1,706 | +0.19 | -0.80 | — |
| 6 | guarded | 3,600 | 3,588 | -6.69 | -8.70 | Yes |
| 6 | guarded-over-learner | 3,600 | 127 | +0.08 | -0.05 | — |
| 6 | learner | 3,600 | 3,588 | -6.78 | -8.78 | Yes |
| 6 | locked | 3,600 | 3,587 | -4.14 | -6.19 | Yes |
| 6 | names0 | 3,600 | 3,596 | -7.29 | -9.09 | Yes |
| 6 | names1 | 3,600 | 3,596 | -8.11 | -9.88 | Yes |
| 6 | names2 | 3,600 | 3,596 | -10.61 | -12.43 | Yes |
| 6 | rule | 3,600 | 3,574 | -10.14 | -12.03 | — |
| 6 | short | 3,600 | 3,587 | -4.19 | -6.24 | Yes |
| 6 | short-over-guarded | 3,600 | 3,237 | +2.50 | +1.02 | — |

## purchase-1-fit

189,856 executions, 121,040.1 worker CPU seconds on completed deals

### 3 seats

Sampling emphasis is **survival**.
Found 11,269 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **survival.relief** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 781 paired deals yielded +0.77 pp.
- Increased with 398 paired deals yielded -0.25 pp.

### 4 seats

Sampling emphasis is **survival**.
Found 11,485 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **survival.tiers** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,073 paired deals yielded +0.84 pp.
- Increased with 178 paired deals yielded +0.00 pp.

### 5 seats

Sampling emphasis is **survival**.
Found 10,799 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **survival.eventSpaces** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,096 paired deals yielded +1.19 pp.
- Increased with 88 paired deals yielded +2.27 pp.

### 6 seats

Sampling emphasis is **survival**.
Found 13,296 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **pass** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,202 paired deals yielded -0.33 pp.
- Increased with 306 paired deals yielded +1.31 pp.

## purchase-1-test

133,080 executions, 83,204.7 worker CPU seconds on completed deals

[Paired diagnosis](results/purchase-1-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 6,912 | 0 | +0.00 | unknown | — |
| 3 | independent | 6,912 | 6,748 | +0.77 | -0.56 | Yes |
| 3 | shared | 6,912 | 0 | +0.00 | unknown | — |
| 3 | trajectory | 6,912 | 0 | +0.00 | unknown | — |
| 4 | adjusted | 6,624 | 6,217 | +5.74 | +4.30 | — |
| 4 | independent | 6,624 | 0 | +0.00 | unknown | — |
| 4 | shared | 6,624 | 0 | +0.00 | unknown | — |
| 4 | trajectory | 6,624 | 0 | +0.00 | unknown | — |
| 5 | adjusted | 6,600 | 5,984 | +7.33 | +6.04 | — |
| 5 | independent | 6,600 | 0 | +0.00 | unknown | — |
| 5 | shared | 6,600 | 0 | +0.00 | unknown | — |
| 5 | trajectory | 6,600 | 0 | +0.00 | unknown | — |
| 6 | adjusted | 6,480 | 6,476 | +5.83 | +4.42 | — |
| 6 | independent | 6,480 | 6,479 | +5.17 | +3.75 | — |
| 6 | shared | 6,480 | 6,447 | +7.16 | +5.75 | — |
| 6 | trajectory | 6,480 | 0 | +0.00 | unknown | — |

## purchase-2-fit

189,856 executions, 123,095.5 worker CPU seconds on completed deals

### 3 seats

Sampling emphasis is **survival**.
Found 12,502 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **reliefTier** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 801 paired deals yielded +0.37 pp.
- Increased with 385 paired deals yielded +4.16 pp.

### 4 seats

Sampling emphasis is **ordinary**.
Found 15,200 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **unlocked** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,517 paired deals yielded +0.89 pp.
- Increased with 169 paired deals yielded +1.78 pp.

### 5 seats

Sampling emphasis is **ordinary**.
Found 13,684 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **savings** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,480 paired deals yielded -0.03 pp.
- Increased with 24 paired deals yielded +8.33 pp.

### 6 seats

Sampling emphasis is **ordinary**.
Found 17,117 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **survival.headroom** changes when **cashCost** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,302 paired deals yielded +0.61 pp.
- Increased with 502 paired deals yielded +1.20 pp.

## purchase-2-test

133,080 executions, 85,027.1 worker CPU seconds on completed deals

[Paired diagnosis](results/purchase-2-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 6,912 | 6,911 | +0.68 | -0.82 | — |
| 3 | independent | 6,912 | 6,903 | +0.95 | -0.55 | — |
| 3 | shared | 6,912 | 6,855 | +6.11 | +4.64 | — |
| 3 | trajectory | 6,912 | 6,761 | +1.55 | +0.18 | Yes |
| 4 | adjusted | 6,624 | 0 | +0.00 | unknown | — |
| 4 | independent | 6,624 | 0 | +0.00 | unknown | — |
| 4 | shared | 6,624 | 0 | +0.00 | unknown | — |
| 4 | trajectory | 6,624 | 6,234 | +5.77 | +4.38 | — |
| 5 | adjusted | 6,600 | 0 | +0.00 | unknown | — |
| 5 | independent | 6,600 | 0 | +0.00 | unknown | — |
| 5 | shared | 6,600 | 0 | +0.00 | unknown | — |
| 5 | trajectory | 6,600 | 5,948 | +6.51 | +5.29 | — |
| 6 | adjusted | 6,480 | 6,236 | +1.71 | +0.41 | — |
| 6 | independent | 6,480 | 0 | +0.00 | unknown | — |
| 6 | shared | 6,480 | 0 | +0.00 | unknown | — |
| 6 | trajectory | 6,480 | 6,460 | +5.08 | +3.72 | — |

## purchase-ablation

107,280 executions, 68,787.4 worker CPU seconds on completed deals

[Paired diagnosis](results/purchase-ablation.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | baseline | 5,616 | 5,616 | +4.24 | +2.60 | — |
| 3 | candidate | 5,616 | 5,571 | +4.56 | +2.97 | — |
| 3 | economy | 5,616 | 5,347 | +4.42 | +3.13 | — |
| 3 | survival | 5,616 | 5,486 | -3.02 | -4.35 | — |
| 4 | baseline | 5,520 | 5,520 | +4.58 | +2.94 | — |
| 4 | candidate | 5,520 | 5,178 | +5.17 | +3.65 | — |
| 4 | economy | 5,520 | 4,698 | +2.69 | +1.23 | — |
| 4 | survival | 5,520 | 4,167 | +0.40 | -0.70 | — |
| 5 | baseline | 5,280 | 0 | +0.00 | unknown | — |
| 5 | candidate | 5,280 | 4,740 | +5.72 | +4.36 | — |
| 5 | economy | 5,280 | 4,554 | +1.25 | -0.06 | — |
| 5 | survival | 5,280 | 4,173 | +0.25 | -0.75 | — |
| 6 | baseline | 5,040 | 0 | +0.00 | unknown | — |
| 6 | candidate | 5,040 | 5,023 | +4.45 | +2.91 | — |
| 6 | economy | 5,040 | 4,815 | +15.86 | +14.52 | — |
| 6 | survival | 5,040 | 4,767 | -0.11 | -1.30 | — |

## bid-1-fit

195,392 executions, 125,353.9 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **income** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,236 paired deals yielded +3.49 pp.
- Increased with 1,699 paired deals yielded +24.01 pp.

### 4 seats

Found 24,288 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **publicCommodity** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,473 paired deals yielded +3.86 pp.
- Increased with 1,295 paired deals yielded +17.88 pp.

### 5 seats

Found 24,639 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **marginalValue** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 4,783 paired deals yielded +5.44 pp.
- Increased with 135 paired deals yielded +10.37 pp.

### 6 seats

Found 23,995 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 872 paired deals yielded +12.04 pp.
- Increased with 3,856 paired deals yielded +6.28 pp.

## bid-1-test

193,440 executions, 130,600.9 worker CPU seconds on completed deals

[Paired diagnosis](results/bid-1-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 12,096 | +10.50 | +9.25 | — |
| 3 | independent | 12,096 | 0 | +0.00 | unknown | — |
| 3 | shared | 12,096 | 12,096 | +17.94 | +16.72 | — |
| 4 | adjusted | 12,144 | 12,144 | +15.45 | +14.22 | — |
| 4 | independent | 12,144 | 12,144 | +10.63 | +9.42 | — |
| 4 | shared | 12,144 | 12,144 | +3.32 | +2.12 | — |
| 5 | adjusted | 11,880 | 11,880 | +15.29 | +14.13 | — |
| 5 | independent | 11,880 | 11,864 | +8.84 | +7.73 | — |
| 5 | shared | 11,880 | 11,519 | -5.97 | -6.90 | — |
| 6 | adjusted | 12,240 | 12,240 | +3.47 | +2.36 | — |
| 6 | independent | 12,240 | 12,240 | -4.73 | -5.79 | — |
| 6 | shared | 12,240 | 12,240 | +8.11 | +7.00 | — |

## expansion-1-fit

195,392 executions, 130,565.6 worker CPU seconds on completed deals

### 3 seats

Found 24,766 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **preservesMarket** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,097 paired deals yielded -2.78 pp.
- Increased with 28 paired deals yielded +14.29 pp.

### 4 seats

Found 24,285 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **deniedCommodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 606 paired deals yielded -1.82 pp.
- Increased with 627 paired deals yielded -0.64 pp.

### 5 seats

Found 24,631 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **viableMarkets** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,198 paired deals yielded -2.30 pp.
- Increased with 182 paired deals yielded +1.65 pp.

### 6 seats

Found 23,997 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **deniedCommodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 719 paired deals yielded -0.14 pp.
- Increased with 706 paired deals yielded -1.77 pp.

## expansion-1-test

193,440 executions, 140,305.1 worker CPU seconds on completed deals

[Paired diagnosis](results/expansion-1-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 12,096 | -31.01 | -32.16 | — |
| 3 | independent | 12,096 | 12,096 | -34.49 | -35.62 | — |
| 3 | shared | 12,096 | 12,096 | -20.10 | -21.27 | — |
| 4 | adjusted | 12,144 | 12,144 | -36.21 | -37.20 | — |
| 4 | independent | 12,144 | 12,144 | -40.88 | -41.82 | — |
| 4 | shared | 12,144 | 12,144 | -23.42 | -24.51 | — |
| 5 | adjusted | 11,880 | 11,880 | -7.90 | -8.99 | — |
| 5 | independent | 11,880 | 11,880 | -7.66 | -8.75 | — |
| 5 | shared | 11,880 | 11,880 | -15.15 | -16.20 | — |
| 6 | adjusted | 12,240 | 12,240 | -19.56 | -20.53 | — |
| 6 | independent | 12,240 | 12,240 | -25.84 | -26.77 | — |
| 6 | shared | 12,240 | 12,240 | -23.97 | -24.90 | — |

## bid-2-fit

195,392 executions, 130,524.8 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **income** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,569 paired deals yielded +2.13 pp.
- Increased with 1,404 paired deals yielded +28.45 pp.

### 4 seats

Found 24,288 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,019 paired deals yielded +4.61 pp.
- Increased with 3,861 paired deals yielded +10.90 pp.

### 5 seats

Found 24,639 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,080 paired deals yielded +4.63 pp.
- Increased with 3,806 paired deals yielded +8.04 pp.

### 6 seats

Found 23,998 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **income** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,330 paired deals yielded +0.29 pp.
- Increased with 1,486 paired deals yielded +18.30 pp.

## bid-2-test

198,108 executions, 132,068.8 worker CPU seconds on completed deals

[Paired diagnosis](results/bid-2-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 16,416 | 0 | +0.00 | unknown | — |
| 3 | shared | 16,416 | 16,414 | -1.12 | -1.97 | — |
| 4 | adjusted | 16,560 | 0 | +0.00 | unknown | — |
| 4 | shared | 16,560 | 0 | +0.00 | unknown | — |
| 5 | adjusted | 16,500 | 16,497 | -2.56 | -3.36 | — |
| 5 | shared | 16,500 | 16,494 | -11.68 | -12.47 | — |
| 6 | adjusted | 16,560 | 16,545 | -0.57 | -1.33 | — |
| 6 | shared | 16,560 | 16,316 | +1.07 | +0.30 | — |

## bid-3-fit

195,392 executions, 129,970.0 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **cashShare** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 640 paired deals yielded +27.34 pp.
- Increased with 4,216 paired deals yielded +7.78 pp.

### 4 seats

Found 24,288 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 985 paired deals yielded +6.45 pp.
- Increased with 3,833 paired deals yielded +10.88 pp.

### 5 seats

Found 24,638 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,041 paired deals yielded +3.46 pp.
- Increased with 3,789 paired deals yielded +9.67 pp.

### 6 seats

Found 23,998 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **cashShare** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 761 paired deals yielded +13.27 pp.
- Increased with 4,068 paired deals yielded +4.94 pp.

## expansion-2-fit

195,392 executions, 133,353.6 worker CPU seconds on completed deals

### 3 seats

Found 24,766 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **tokenShare** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 272 paired deals yielded -5.15 pp.
- Increased with 845 paired deals yielded -3.55 pp.

### 4 seats

Found 24,287 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **progress** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 909 paired deals yielded -2.20 pp.
- Increased with 322 paired deals yielded -2.80 pp.

### 5 seats

Found 24,634 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **preservesMarket** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,266 paired deals yielded -0.63 pp.
- Increased with 70 paired deals yielded +17.14 pp.

### 6 seats

Found 23,998 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **preservesMarket** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,408 paired deals yielded -1.42 pp.
- Increased with 53 paired deals yielded +11.32 pp.

## expansion-2-test

193,440 executions, 134,504.7 worker CPU seconds on completed deals

[Paired diagnosis](results/expansion-2-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 12,096 | -3.76 | -4.93 | — |
| 3 | independent | 12,096 | 12,096 | -6.30 | -7.47 | — |
| 3 | shared | 12,096 | 12,096 | -6.60 | -7.77 | — |
| 4 | adjusted | 12,144 | 12,144 | -5.36 | -6.50 | — |
| 4 | independent | 12,144 | 12,144 | -10.09 | -11.23 | — |
| 4 | shared | 12,144 | 12,144 | +3.67 | +2.49 | — |
| 5 | adjusted | 11,880 | 0 | +0.00 | unknown | — |
| 5 | independent | 11,880 | 0 | +0.00 | unknown | — |
| 5 | shared | 11,880 | 0 | +0.00 | unknown | — |
| 6 | adjusted | 12,240 | 12,240 | -12.44 | -13.46 | — |
| 6 | independent | 12,240 | 0 | +0.00 | unknown | — |
| 6 | shared | 12,240 | 12,240 | -12.21 | -13.21 | — |

## expansion-3-fit

195,392 executions, 132,853.5 worker CPU seconds on completed deals

### 3 seats

Found 24,764 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **publicCommodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 644 paired deals yielded -1.79 pp.
- Increased with 435 paired deals yielded -0.23 pp.

### 4 seats

Found 24,285 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **commodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 494 paired deals yielded -4.05 pp.
- Increased with 746 paired deals yielded -0.27 pp.

### 5 seats

Found 24,635 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **publicCommodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 826 paired deals yielded +1.45 pp.
- Increased with 588 paired deals yielded +0.68 pp.

### 6 seats

Found 23,997 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **attack** changes when **deniedCommodity** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 753 paired deals yielded +1.20 pp.
- Increased with 659 paired deals yielded +0.15 pp.

## expansion-3-test

193,440 executions, 136,905.9 worker CPU seconds on completed deals

[Paired diagnosis](results/expansion-3-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 12,095 | -1.01 | -2.16 | — |
| 3 | independent | 12,096 | 12,096 | -9.03 | -10.19 | — |
| 3 | shared | 12,096 | 12,095 | -2.48 | -3.64 | — |
| 4 | adjusted | 12,144 | 12,144 | -9.71 | -10.81 | — |
| 4 | independent | 12,144 | 12,144 | -3.80 | -4.92 | — |
| 4 | shared | 12,144 | 0 | +0.00 | unknown | — |
| 5 | adjusted | 11,880 | 11,880 | -13.72 | -14.81 | — |
| 5 | independent | 11,880 | 0 | +0.00 | unknown | — |
| 5 | shared | 11,880 | 11,880 | -13.65 | -14.71 | — |
| 6 | adjusted | 12,240 | 12,240 | -8.66 | -9.62 | — |
| 6 | independent | 12,240 | 12,240 | -11.25 | -12.22 | — |
| 6 | shared | 12,240 | 12,240 | -11.58 | -12.54 | — |

## joint-markets

193,484 executions, 143,048.8 worker CPU seconds on completed deals

[Paired diagnosis](results/joint-markets.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | bid | 12,096 | 12,096 | +15.89 | +14.72 | — |
| 3 | both | 12,096 | 12,096 | -14.45 | -15.64 | — |
| 3 | expansion | 12,096 | 12,096 | -17.71 | -18.84 | — |
| 4 | bid | 12,144 | 12,144 | +12.10 | +10.92 | — |
| 4 | both | 12,144 | 12,144 | +7.77 | +6.57 | — |
| 4 | expansion | 12,144 | 12,144 | -7.89 | -8.98 | — |
| 5 | bid | 11,880 | 11,880 | +10.61 | +9.50 | — |
| 5 | both | 11,880 | 11,880 | -8.05 | -9.16 | — |
| 5 | expansion | 11,880 | 11,880 | -21.36 | -22.37 | — |
| 6 | bid | 12,240 | 12,240 | +7.22 | +6.16 | — |
| 6 | both | 12,240 | 12,240 | -15.88 | -16.86 | — |
| 6 | expansion | 12,240 | 12,240 | -28.88 | -29.83 | — |

## commodity-1-fit

195,392 executions, 131,521.3 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,225 paired deals yielded +3.28 pp.
- Increased with 1,647 paired deals yielded -0.15 pp.

### 4 seats

Found 24,287 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **payout** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,507 paired deals yielded +1.46 pp.
- Increased with 1,564 paired deals yielded +0.96 pp.

### 5 seats

Found 24,633 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **fundedPurchases** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,659 paired deals yielded -0.13 pp.
- Increased with 1,586 paired deals yielded +1.45 pp.

### 6 seats

Found 23,970 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **leaderPayout** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,655 paired deals yielded -0.19 pp.
- Increased with 1,491 paired deals yielded -0.74 pp.

## commodity-1-test

193,440 executions, 131,748.6 worker CPU seconds on completed deals

[Paired diagnosis](results/commodity-1-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 0 | +0.00 | unknown | — |
| 3 | independent | 12,096 | 0 | +0.00 | unknown | — |
| 3 | shared | 12,096 | 0 | +0.00 | unknown | — |
| 4 | adjusted | 12,144 | 0 | +0.00 | unknown | — |
| 4 | independent | 12,144 | 0 | +0.00 | unknown | — |
| 4 | shared | 12,144 | 0 | +0.00 | unknown | — |
| 5 | adjusted | 11,880 | 9,551 | -0.74 | -1.42 | — |
| 5 | independent | 11,880 | 8,920 | -0.65 | -1.25 | — |
| 5 | shared | 11,880 | 10,599 | -0.84 | -1.53 | — |
| 6 | adjusted | 12,240 | 0 | +0.00 | unknown | — |
| 6 | independent | 12,240 | 0 | +0.00 | unknown | — |
| 6 | shared | 12,240 | 0 | +0.00 | unknown | — |

## commodity-2-fit

195,392 executions, 131,073.5 worker CPU seconds on completed deals

### 3 seats

Found 24,767 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,257 paired deals yielded +1.22 pp.
- Increased with 1,739 paired deals yielded -0.60 pp.

### 4 seats

Found 24,287 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **payout** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 2,515 paired deals yielded +1.31 pp.
- Increased with 1,620 paired deals yielded +2.72 pp.

### 5 seats

Found 24,633 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **payout** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 2,622 paired deals yielded -0.59 pp.
- Increased with 1,638 paired deals yielded -0.92 pp.

### 6 seats

Found 23,982 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 1,104 paired deals yielded -0.91 pp.
- Increased with 3,125 paired deals yielded +0.83 pp.

## commodity-2-test

198,135 executions, 177,249.7 worker CPU seconds on completed deals

[Paired diagnosis](results/commodity-2-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 16,416 | 14,014 | +1.32 | +0.82 | — |
| 3 | independent | 16,416 | 0 | +0.00 | unknown | — |
| 4 | adjusted | 16,560 | 0 | +0.00 | unknown | — |
| 4 | independent | 16,560 | 12,241 | -1.31 | -1.75 | — |
| 5 | adjusted | 16,500 | 0 | +0.00 | unknown | — |
| 5 | independent | 16,500 | 0 | +0.00 | unknown | — |
| 6 | adjusted | 16,560 | 0 | +0.00 | unknown | — |
| 6 | independent | 16,560 | 0 | +0.00 | unknown | — |

## commodity-3-fit

195,392 executions, 133,472.9 worker CPU seconds on completed deals

### 3 seats

Found 24,767 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,288 paired deals yielded +3.45 pp.
- Increased with 1,750 paired deals yielded -0.69 pp.

### 4 seats

Found 24,288 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **growthForegone** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,116 paired deals yielded +2.42 pp.
- Increased with 955 paired deals yielded -0.68 pp.

### 5 seats

Found 24,617 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **fundedPurchases** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 2,631 paired deals yielded +0.86 pp.
- Increased with 1,660 paired deals yielded +0.18 pp.

### 6 seats

Found 23,971 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 1,116 paired deals yielded -0.13 pp.
- Increased with 3,027 paired deals yielded -0.68 pp.

## commodity-3-test

193,440 executions, 131,852.9 worker CPU seconds on completed deals

[Paired diagnosis](results/commodity-3-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,096 | 0 | +0.00 | unknown | — |
| 3 | independent | 12,096 | 0 | +0.00 | unknown | — |
| 3 | shared | 12,096 | 10,276 | -0.35 | -0.90 | — |
| 4 | adjusted | 12,144 | 11,953 | -3.70 | -4.63 | — |
| 4 | independent | 12,144 | 0 | +0.00 | unknown | — |
| 4 | shared | 12,144 | 11,943 | -2.80 | -3.72 | — |
| 5 | adjusted | 11,880 | 0 | +0.00 | unknown | — |
| 5 | independent | 11,880 | 0 | +0.00 | unknown | — |
| 5 | shared | 11,880 | 11,412 | -2.91 | -3.63 | — |
| 6 | adjusted | 12,240 | 11,884 | -0.44 | -1.29 | — |
| 6 | independent | 12,240 | 11,562 | -0.76 | -1.57 | — |
| 6 | shared | 12,240 | 11,773 | -0.49 | -1.30 | — |

## commodity-4-fit

195,392 executions, 129,908.5 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **maxRival** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 2,281 paired deals yielded +0.13 pp.
- Increased with 1,757 paired deals yielded +1.94 pp.

### 4 seats

Found 24,287 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **growthForegone** increases. The held-out result was **inconclusive**. This association does not establish causality.

- Unchanged or decreased with 3,051 paired deals yielded +0.79 pp.
- Increased with 977 paired deals yielded +0.72 pp.

### 5 seats

Found 24,627 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **leaderPayout** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 2,633 paired deals yielded +0.65 pp.
- Increased with 1,652 paired deals yielded -1.91 pp.

### 6 seats

Found 23,977 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **sell** changes when **futureMatch** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,140 paired deals yielded +1.19 pp.
- Increased with 1,168 paired deals yielded -0.34 pp.

## commodity-4-test

198,108 executions, 132,150.2 worker CPU seconds on completed deals

[Paired diagnosis](results/commodity-4-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 16,416 | 10,226 | +0.37 | -0.03 | — |
| 3 | independent | 16,416 | 11,855 | +0.44 | +0.00 | — |
| 4 | adjusted | 16,560 | 0 | +0.00 | unknown | — |
| 4 | independent | 16,560 | 0 | +0.00 | unknown | — |
| 5 | adjusted | 16,500 | 0 | +0.00 | unknown | — |
| 5 | independent | 16,500 | 0 | +0.00 | unknown | — |
| 6 | adjusted | 16,560 | 0 | +0.00 | unknown | — |
| 6 | independent | 16,560 | 0 | +0.00 | unknown | — |

## joint-cards

196,728 executions, 132,119.0 worker CPU seconds on completed deals

[Paired diagnosis](results/joint-cards.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | candidate | 24,624 | 21,408 | +1.28 | +0.90 | — |
| 4 | candidate | 24,840 | 18,393 | -1.30 | -1.61 | — |
| 5 | candidate | 24,420 | 18,757 | -0.11 | -0.44 | — |
| 6 | candidate | 24,480 | 23,688 | +0.08 | -0.38 | — |

## reply-fit

197,936 executions, 136,381.6 worker CPU seconds on completed deals

### 3 seats

Found 24,768 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **contested** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 658 paired deals yielded +7.14 pp.
- Increased with 4,343 paired deals yielded +3.50 pp.

### 4 seats

Found 24,839 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **publicCommodity** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 3,786 paired deals yielded +2.39 pp.
- Increased with 1,181 paired deals yielded +8.13 pp.

### 5 seats

Found 24,633 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **heldCommodity** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 4,794 paired deals yielded +1.87 pp.
- Increased with 154 paired deals yielded +9.74 pp.

### 6 seats

Found 24,704 eligible interventions in this block. Fitted 3 candidate policies.
Tested whether the preference for higher **amount** changes when **marginalValue** increases. The held-out result was **no reversal predicted**. This association does not establish causality.

- Unchanged or decreased with 4,531 paired deals yielded +1.24 pp.
- Increased with 366 paired deals yielded +10.11 pp.

## reply-test

198,048 executions, 139,264.5 worker CPU seconds on completed deals

[Paired diagnosis](results/reply-test.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | adjusted | 12,384 | 0 | +0.00 | unknown | — |
| 3 | independent | 12,384 | 0 | +0.00 | unknown | — |
| 3 | shared | 12,384 | 0 | +0.00 | unknown | — |
| 4 | adjusted | 12,328 | 12,328 | +1.84 | +1.02 | — |
| 4 | independent | 12,328 | 12,328 | +6.79 | +5.90 | — |
| 4 | shared | 12,328 | 12,328 | +1.95 | +1.12 | — |
| 5 | adjusted | 12,320 | 12,317 | +1.34 | +0.64 | — |
| 5 | independent | 12,320 | 12,280 | +7.20 | +6.41 | — |
| 5 | shared | 12,320 | 0 | +0.00 | unknown | — |
| 6 | adjusted | 12,480 | 12,480 | -1.87 | -2.52 | — |
| 6 | independent | 12,480 | 12,480 | -0.54 | -1.21 | — |
| 6 | shared | 12,480 | 12,478 | -1.87 | -2.50 | — |

## ablation

195,725 executions, 141,403.7 worker CPU seconds on completed deals

[Paired diagnosis](results/ablation.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | candidate | 9,936 | 9,936 | +22.71 | +21.25 | — |
| 3 | over-without-bid | 9,936 | 9,936 | +15.80 | +14.28 | — |
| 3 | over-without-commodity | 9,936 | 8,771 | +1.23 | +0.34 | — |
| 3 | over-without-purchase | 9,936 | 9,811 | +3.54 | +2.32 | — |
| 3 | without-bid | 9,936 | 9,936 | +6.91 | +5.72 | — |
| 3 | without-commodity | 9,936 | 9,936 | +21.48 | +20.03 | — |
| 3 | without-purchase | 9,936 | 9,936 | +19.17 | +17.72 | — |
| 4 | candidate | 9,936 | 9,936 | +19.23 | +17.74 | — |
| 4 | over-without-bid | 9,936 | 9,936 | +15.37 | +13.85 | — |
| 4 | over-without-commodity | 9,936 | 0 | +0.00 | unknown | — |
| 4 | over-without-purchase | 9,936 | 9,274 | +6.62 | +5.37 | — |
| 4 | without-bid | 9,936 | 8,877 | +3.86 | +2.69 | — |
| 4 | without-commodity | 9,936 | 9,936 | +19.23 | +17.74 | — |
| 4 | without-purchase | 9,936 | 9,936 | +12.61 | +11.13 | — |
| 5 | candidate | 9,900 | 9,900 | +22.10 | +20.71 | — |
| 5 | over-without-bid | 9,900 | 9,900 | +15.66 | +14.23 | — |
| 5 | over-without-commodity | 9,900 | 0 | +0.00 | unknown | — |
| 5 | over-without-purchase | 9,900 | 9,246 | +10.83 | +9.67 | — |
| 5 | without-bid | 9,900 | 8,385 | +6.43 | +5.39 | — |
| 5 | without-commodity | 9,900 | 9,900 | +22.10 | +20.71 | — |
| 5 | without-purchase | 9,900 | 9,900 | +11.26 | +9.94 | — |
| 6 | candidate | 9,360 | 9,360 | +9.51 | +8.28 | — |
| 6 | over-without-bid | 9,360 | 9,360 | +3.76 | +2.44 | — |
| 6 | over-without-commodity | 9,360 | 0 | +0.00 | unknown | — |
| 6 | over-without-purchase | 9,360 | 9,335 | +7.04 | +5.96 | — |
| 6 | without-bid | 9,360 | 9,304 | +5.75 | +4.69 | — |
| 6 | without-commodity | 9,360 | 9,360 | +9.51 | +8.28 | — |
| 6 | without-purchase | 9,360 | 9,360 | +2.47 | +1.33 | — |

## confirm

197,312 executions, 164,177.8 worker CPU seconds on completed deals

[Paired diagnosis](results/confirm.md)

| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 3 | candidate | 24,768 | 24,768 | +23.94 | +23.31 | — |
| 4 | candidate | 24,288 | 24,288 | +18.67 | +18.06 | — |
| 5 | candidate | 24,640 | 24,640 | +17.86 | +17.32 | — |
| 6 | candidate | 24,960 | 24,960 | +12.46 | +11.93 | — |
