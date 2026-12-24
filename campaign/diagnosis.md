# Automatic strategy diagnosis

Pairing preserves the opening, focal seat, seed and opponent policies. Choices and subsequent draws can diverge. Descriptive loss groups can suggest a test. Only fresh, matched comparisons measure the effect of changing a policy.

## Where the original learner gained or lost

First-place changes are percentage points against Hard. The two contributions divide by every matched deal, including those where both versions entered Chaos. The observed split does not predict the wins a fix would recover.

| Seats | Pairs | Change | Only one eliminated | Both survived | Chaos, learner / Hard | Fatal overrides |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 7,680 | +3.82 | +1.28 | +2.54 | 5.26% / 8.54% | 17 |
| 4 | 19,200 | +3.78 | -0.75 | +4.53 | 19.87% / 15.78% | 209 |
| 5 | 6,720 | -0.94 | -1.38 | +0.44 | 22.96% / 20.71% | 113 |
| 6 | 5,760 | -7.43 | -4.70 | -2.73 | 52.69% / 27.64% | 142 |

## Development evidence

- [replication](results/replication.md)
- [purchase-controls](results/purchase-controls.md)
- [purchase-1-fit](development.md#purchase-1-fit) used these sampling priorities for 3 seats (survival), 4 seats (survival), 5 seats (survival), 6 seats (survival).
- [purchase-1-test](results/purchase-1-test.md)
- [purchase-2-fit](development.md#purchase-2-fit) used these sampling priorities for 3 seats (survival), 4 seats (ordinary), 5 seats (ordinary), 6 seats (ordinary).
- [purchase-2-test](results/purchase-2-test.md)
- [purchase-ablation](results/purchase-ablation.md)
- [bid-1-test](results/bid-1-test.md)
- [expansion-1-test](results/expansion-1-test.md)
- [bid-2-test](results/bid-2-test.md)
- [expansion-2-test](results/expansion-2-test.md)
- [expansion-3-test](results/expansion-3-test.md)
- [joint-markets](results/joint-markets.md)
- [commodity-1-test](results/commodity-1-test.md)
- [commodity-2-test](results/commodity-2-test.md)
- [commodity-3-test](results/commodity-3-test.md)
- [commodity-4-test](results/commodity-4-test.md)
- [joint-cards](results/joint-cards.md)
- [reply-test](results/reply-test.md)
- [ablation](results/ablation.md)
- [confirm](results/confirm.md)

## Controlled follow-ups

Forecast tests suppress the new features in one group without refitting. Each estimate concerns that intervention as played. Other policies or table sizes may respond differently.

| Seats | Change | Changed games | Win gain (pp) | Development result |
| ---: | --- | ---: | ---: | --- |
| 3 | Block fatal overrides | 10 | +0.00 | Benefit unconfirmed |
| 4 | Block fatal overrides | 53 | +0.08 | Benefit unconfirmed |
| 5 | Block fatal overrides | 72 | +0.08 | Benefit unconfirmed |
| 6 | Block fatal overrides | 127 | +0.08 | Benefit unconfirmed |
| 3 | Plan when at risk | 185 | -0.03 | Benefit unconfirmed |
| 4 | Plan when at risk | 779 | +0.35 | Benefit unconfirmed |
| 5 | Plan when at risk | 909 | +0.53 | Benefit unconfirmed |
| 6 | Plan when at risk | 1,621 | +0.25 | Benefit unconfirmed |
| 3 | Keep survival forecasts | 5,486 | -3.02 | Benefit unconfirmed |
| 4 | Keep survival forecasts | 4,167 | +0.40 | Benefit unconfirmed |
| 5 | Keep survival forecasts | 4,173 | +0.25 | Benefit unconfirmed |
| 6 | Keep survival forecasts | 4,767 | -0.11 | Benefit unconfirmed |
| 3 | Keep economic forecasts | 5,347 | +4.42 | Positive adjusted lower bound |
| 4 | Keep economic forecasts | 4,698 | +2.69 | Positive adjusted lower bound |
| 5 | Keep economic forecasts | 4,554 | +1.25 | Benefit unconfirmed |
| 6 | Keep economic forecasts | 4,815 | +15.86 | Positive adjusted lower bound |
| 3 | Keep learned purchases with other decisions fixed | 9,811 | +3.54 | Positive adjusted lower bound |
| 4 | Keep learned purchases with other decisions fixed | 9,274 | +6.62 | Positive adjusted lower bound |
| 5 | Keep learned purchases with other decisions fixed | 9,246 | +10.83 | Positive adjusted lower bound |
| 6 | Keep learned purchases with other decisions fixed | 9,335 | +7.04 | Positive adjusted lower bound |

## Independent evidence

The controller was locked before screening. No result here steered training.

- [All screened setups](results/screen.md)
- [final-incumbent](results/final-incumbent.md)
- [final-adopting](results/final-adopting.md)
- [final-mixed](results/final-mixed.md)
- [final-counter](results/final-counter.md)

See [development results](development.md) for each paired test.

See [the decision](report.md) for qualification.
