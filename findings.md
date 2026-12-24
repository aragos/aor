# What the strategy experiments taught us

## Purchasing across table sizes

The [four-player pilot](purchases/pilot.md) tested how often to apply a learned
purchase evaluator. A single intervention gained 0.42 percentage points of
first-place share over Hard. Repeated evaluation gained 3.61 points on the
same 40,960 deals. A handwritten rule lost 1.53 points.

The [purchase study](purchases/qualification.md) exposed a transfer problem.
Across all setups the four-player evaluator gained 3.40 and 4.02 points at
three and four seats, then lost 1.13 and 7.75 at five and six. Only the selected
three- and four-seat groups qualified, covering 39 and 44 setups respectively.
In a separate four-player experiment, planning with a heuristic lost 4.27 points
against Hard. Scoring plans with the learner gained 5.73, but cost about 48 ms
of additional JVM work per game for the focal seat.

[Replication](campaign/diagnosis.md) showed why a narrow safety fix was unlikely
to recover the losses. At six seats the learner entered Chaos in 52.69% of games,
versus 27.64% for Hard. Of the 7.43 points lost, 4.70 came from deals where only
one version was eliminated and 2.73 from deals where both survived. Blocking
immediately fatal overrides gained just 0.08 points at six seats with inconclusive
evidence. Keeping economic forecasts in the fitted purchase scorer showed a
larger effect there, +15.86 points in the [forecast comparison](campaign/development.md#purchase-ablation).
These comparisons use different baselines.

## Which components earned a place

The [joint market tests](campaign/development.md#joint-markets) compared new
bid and expansion policies with a common purchase background. A separate
[ablation](campaign/development.md#ablation) removed one component of the
combined candidate at a time. Entries are changes in first-place share in
percentage points. The effects overlap and should not be added.

| Intervention | 3 seats | 4 seats | 5 seats | 6 seats |
| --- | ---: | ---: | ---: | ---: |
| Add bidding to the purchase base | +15.89 | +12.10 | +10.61 | +7.22 |
| Add expansion to that base | −17.71 | −7.89 | −21.36 | −28.88 |
| Add both to that base | −14.45 | +7.77 | −8.05 | −15.88 |
| Keep bidding in the combined policy | +15.80 | +15.37 | +15.66 | +3.76 |
| Keep learned purchases in the combined policy | +3.54 | +6.62 | +10.83 | +7.04 |

Bidding added the most at three through five seats in the ablation. Purchases
added more at six. The candidate retained the existing expansion policy at all
counts. [Commodity timing](campaign/results/joint-cards.md) helped only at three
seats, where removing it in the ablation cost 1.23 points. Its effects at four,
five and six seats were −1.30, −0.11 and +0.08 in the joint card test.

The [fresh incumbent comparison](qualification/results/final-incumbent.md)
shows that better survival explains part of the gains. At six seats, deals
with one elimination contributed 5.10 points and deals with both versions
surviving contributed 5.24. Both contributions use all deals as the denominator.
Greater marker holdings and cash through turn seven are descriptive observations
among surviving pairs. They do not isolate the value of a particular action.

## Bids worth investigating

A separate diagnostic ran the frozen strategy at every seat under the original
campaign rules. Within each player count, take every fifth setup in [inventory
order](screens.tsv) starting with the first. For one-based within-count position
`i`, the synthetic seed is `3995536 + i` and the focal seat is `i % count`.
Keep the setup's earlier market and card-surplus routing. Count all seats' token
bids against the stock and available cash at the time of the offer.

| Seats | Games | Bids | Above stock | Negative | Negative using all cash | Largest such spend |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 13 | 681 | 20 | 72 | 69 | 345 |
| 4 | 12 | 603 | 7 | 12 | 0 | — |
| 5 | 12 | 675 | 1 | 29 | 4 | 386 |
| 6 | 10 | 642 | 0 | 81 | 80 | 258 |

On these same decisions the underlying Hard choice never exceeded stock.
Negative bids can spend the entire cash balance for earlier play. A useful
paired test would cap those bids or reserve stabilization cash and compare
first-place share, Chaos and lost purchase opportunities. The sample does
not measure a causal effect or how often people can exploit the behavior.

## Card play remains experimental

The [reference audit](https://github.com/aragos/aor/blob/90b7f9a36ece93b60ac378049c2e79328dcf46f9/scripts/automata_campaign/strategy/README.md#build-the-reference)
observed all seats in eight Standard games per player count under the older
reference. The [card definitions](https://github.com/aragos/aor/blob/90b7f9a36ece93b60ac378049c2e79328dcf46f9/docs/automata-campaign.md#card-play)
specify the alternative-area test, affordability after play and Patronage exposure.

| Seats | Black Death plays | Self-hits | Avoidable | Ordinary leader plays | Unfunded | Exposed | Protection paid |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 14 | 13 | 5 | 129 | 36 | 35 | 0 |
| 4 | 14 | 12 | 1 | 152 | 33 | 66 | 11 |
| 5 | 16 | 12 | 1 | 149 | 41 | 71 | 21 |
| 6 | 15 | 11 | 1 | 140 | 33 | 59 | 0 |

Only 8 of 48 self-hits had a less damaging alternative that preserved losses to
each rival. Later cards could still fund a leader discount. Avoiding these flags
alone could reward passing up valuable plays. The 220-game rehearsal checked the
experiment machinery. Any strength claim needs fresh paired tests against the
current controller, with agreements honored and final-play constraints preserved.
