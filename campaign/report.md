# December 18 campaign

Win gains are changes in simulated first-place share in percentage points. Tied winners split one win. Each paired deal contributes once. Seats receive equal weight within setups and setups receive equal weight within a count.

## Purchase checkpoint

The three development comparisons share a 5% one-sided error allowance at each table size. A count can succeed or fail independently.

- At 3 seats, **combined** cleared the checkpoint.
- At 4 seats, **combined** cleared the checkpoint.
- At 5 seats, **combined** cleared the checkpoint.
- At 6 seats, neither policy cleared the checkpoint.

| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 3 seats, learner minus hard | 7,680 | 1,339 | 1,048 | +3.815 | +2.463 | Development |
| 3 seats, combined minus hard | 7,680 | 1,507 | 905 | +7.845 | +6.497 | Development |
| 3 seats, combined minus learner | 7,680 | 734 | 423 | +4.030 | +3.093 | Development |
| 4 seats, learner minus hard | 19,200 | 3,454 | 2,729 | +3.779 | +2.910 | Development |
| 4 seats, combined minus hard | 19,200 | 3,808 | 2,573 | +6.414 | +5.535 | Development |
| 4 seats, combined minus learner | 19,200 | 2,276 | 1,771 | +2.635 | +1.932 | Development |
| 5 seats, learner minus hard | 6,720 | 759 | 822 | -0.945 | -2.204 | Development |
| 5 seats, combined minus hard | 6,720 | 942 | 731 | +3.132 | +1.838 | Development |
| 5 seats, combined minus learner | 6,720 | 661 | 387 | +4.077 | +3.058 | Development |
| 6 seats, learner minus hard | 5,760 | 319 | 747 | -7.431 | -8.620 | Development |
| 6 seats, combined minus hard | 5,760 | 413 | 695 | -4.896 | -6.120 | Development |
| 6 seats, combined minus learner | 5,760 | 378 | 232 | +2.535 | +1.626 | Development |

## Independent evaluation

Setup screening spends 0.025 across 228 tests. Final one-sided bounds spend 0.025 across 24 win and 16 Chaos tests even when some are unavailable. Win tests use paired normal bounds. Zero variance is inconclusive. For fewer than 100 differing win outcomes a conservative stratified bootstrap check can veto a pass.

A selected group needs at least +1 point and a positive lower bound against incumbents. Each other lineup requires a lower bound above −2.5 points. Extra compute requires a positive bound over the cheaper arm when included. Transfer also requires a positive bound against incumbents on the selected withheld setups.

Every lineup also needs an upper bound on excess Chaos strictly below +2.5 points. This measures the candidate's elimination rate minus Hard's. The two counts show how often only one arm entered Chaos. Each direction gets half the test allowance for a finite-sample Chernoff bound, including when neither arm ever enters Chaos.

### 3 seats

Qualifies for review for the group of 64 selected setups. Transfer supported.

| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,096 | 22,553 | 6,054 | +27.451 | +26.619 | Pass |
| adopting | 60,096 | 16,638 | 4,275 | +20.569 | +19.842 | Pass |
| mixed | 60,096 | 19,594 | 5,266 | +23.842 | +23.057 | Pass |
| counter | 60,096 | 15,347 | 7,968 | +12.280 | +11.477 | Pass |
| withheld | 15,024 | 5,701 | 1,507 | +27.909 | +26.241 | Pass |

| Opponents | Deals | Candidate only | Hard only | Excess Chaos (pp) | Upper (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,096 | 760 | 4,718 | -6.586 | -5.961 | Pass |
| adopting | 60,096 | 2,471 | 9,787 | -12.174 | -11.241 | Pass |
| mixed | 60,096 | 1,435 | 6,913 | -9.115 | -8.341 | Pass |
| counter | 60,096 | 1,494 | 5,612 | -6.852 | -6.119 | Pass |

### 4 seats

Qualifies for review for the group of 60 selected setups. Transfer supported.

| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,000 | 20,064 | 6,805 | +22.097 | +21.266 | Pass |
| adopting | 60,000 | 12,923 | 4,061 | +14.767 | +14.095 | Pass |
| mixed | 60,000 | 14,552 | 4,979 | +15.947 | +15.227 | Pass |
| counter | 60,000 | 17,130 | 6,889 | +17.066 | +16.264 | Pass |
| withheld | 14,000 | 4,756 | 1,497 | +23.271 | +21.566 | Pass |

| Opponents | Deals | Candidate only | Hard only | Excess Chaos (pp) | Upper (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,000 | 2,826 | 8,121 | -8.825 | -7.915 | Pass |
| adopting | 60,000 | 5,214 | 11,147 | -9.888 | -8.787 | Pass |
| mixed | 60,000 | 4,297 | 9,950 | -9.422 | -8.387 | Pass |
| counter | 60,000 | 3,504 | 8,563 | -8.432 | -7.472 | Pass |

### 5 seats

Qualifies for review for the group of 56 selected setups. Transfer supported.

| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,200 | 19,875 | 5,237 | +24.312 | +23.527 | Pass |
| adopting | 60,200 | 9,712 | 2,690 | +11.659 | +11.084 | Pass |
| mixed | 60,200 | 13,059 | 3,492 | +15.884 | +15.227 | Pass |
| counter | 60,200 | 17,652 | 4,968 | +21.064 | +20.308 | Pass |
| withheld | 12,900 | 4,355 | 1,117 | +25.097 | +23.391 | Pass |

| Opponents | Deals | Candidate only | Hard only | Excess Chaos (pp) | Upper (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,200 | 2,881 | 10,480 | -12.623 | -11.650 | Pass |
| adopting | 60,200 | 4,605 | 14,576 | -16.563 | -15.424 | Pass |
| mixed | 60,200 | 3,769 | 12,091 | -13.824 | -12.769 | Pass |
| counter | 60,200 | 3,340 | 11,030 | -12.774 | -11.764 | Pass |

### 6 seats

Qualifies for review for the group of 47 selected setups. Transfer supported.

| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,066 | 12,019 | 5,815 | +10.319 | +9.621 | Pass |
| adopting | 60,066 | 8,486 | 3,267 | +8.682 | +8.112 | Pass |
| mixed | 60,066 | 9,476 | 4,511 | +8.264 | +7.641 | Pass |
| counter | 60,066 | 8,623 | 5,045 | +5.948 | +5.325 | Pass |
| withheld | 10,224 | 1,821 | 975 | +8.275 | +6.634 | Pass |

| Opponents | Deals | Candidate only | Hard only | Excess Chaos (pp) | Upper (pp) | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| incumbent | 60,066 | 3,033 | 13,874 | -18.048 | -16.995 | Pass |
| adopting | 60,066 | 5,895 | 20,647 | -24.560 | -23.289 | Pass |
| mixed | 60,066 | 4,934 | 17,954 | -21.676 | -20.472 | Pass |
| counter | 60,066 | 5,046 | 16,439 | -18.967 | -17.778 | Pass |

These group decisions apply only to the selected setups. The results do not establish strength against people or authorize deployment.

Independent evaluation complete.

See [development](development.md) and [automatic diagnostics](diagnosis.md).

[Setup screen](../screens.tsv) · [Screen diagnostics](results/screen.md)

Final diagnostics for [incumbent](results/final-incumbent.md), [adopting](results/final-adopting.md), [mixed](results/final-mixed.md), [counter](results/final-counter.md).
