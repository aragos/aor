# From the frozen model to the December 24 release

## Why there are two evaluations

The [December 18 campaign](../campaign/report.md) used
[the earlier Hard policy](https://github.com/aragos/aor/commit/a07d0a9b976292b25d18388f2352c5ef58af4fe8)
and excluded markers rebuilt after events from expansion scoring. It completed
8,772,616 game executions across development and qualification, with another 136
charged for retries. Its screen retained 227 setups.

The [December 23 requalification](report.md) used
[the release at freeze](https://github.com/aragos/aor/commit/141f392c1f89e7fb628c918b63a9c1697fe8a1b7).
Hard now applied the December 19 purchase policy in 83 setups. The challenger
applied its own evaluator directly to the earlier purchase choice. Both arms
counted rebuilt markers from turn one. The model stayed fixed. Fresh deals
came from a disjoint part of the campaign's seed permutation. Changes between
the two estimates cannot be attributed to a single rule or policy.

[Screening](../screens.tsv) used 1,800 matched pairs per setup per run.
Better and worse count increases and decreases in the focal seat's first-place
credit. Split wins can be fractional. A pass required at least +1 percentage
point and an adjusted lower bound above −5. Setup 208 was the only change.
At six seats on the Standard map with the no-Crusades initial-card option
and the three switches off, +0.389 points (lower −3.979) became +2.667
(lower −1.433). Eight six-seat setups passed the new screen with a lower
bound at or below zero.

Final tests used separate deals after locking the selections. In the fresh run,
410,400 screening pairs plus 240,488 pairs in each of four lineups required
2,744,704 game executions. No retries were charged. The incumbent lineup
uses routed Hard opponents. Adopting uses candidate copies. Mixed alternates
candidate and Hard around the focal seat. Counter changes rival bidding using
revealed bids and a cash reserve. The withheld comparison is a subset of
incumbent deals. Each table size passed the win, Chaos and transfer tests.
Individual setups can still lose ground. For example, the [counter lineup](results/final-counter.md)
had negative estimates in four of the 64 three-seat setups.

## Provenance

The SHA-256 of the canonical controller is
`7ea962bee2f69deadbea1c16b79b522f45193d2de28b97e788fa147910203afc`.
The [released weights](https://github.com/aragos/aor/blob/dc61c9d000931b9900c6c4a08753eaad993dc3f1/ai/src/commonMain/kotlin/dev/aragos/aor/ai/StrategyWeights.kt)
identify the same controller. The following SHA-256 values identify the original
private files for a local [ledger audit](https://github.com/aragos/aor/blob/9da5e3b70f557a101b44421a7473ec731ad975a1/scripts/automata_campaign/strategy/audit.py).

| Input | SHA-256 |
| --- | --- |
| Original manifest | `e031ef1ac78214b1f0510505d782f9f50b2c833d0fef9dfa51b45a3395ebe726` |
| Fresh manifest | `db1a9251fabcd20b99bafbda2d6f7009110db226366ec55f50a381df4165b662` |
| Fresh review | `96a01c020323a2be2d49d81e2048be0108ec6618f9f11b03c0165c45d2b06060` |

The audit reproduced all four qualification and transfer decisions and
[228 assignments](https://github.com/aragos/aor/blob/dc61c9d000931b9900c6c4a08753eaad993dc3f1/server/src/main/resources/automata/strategy-2026-12-23.json).
It needs the original ledger to verify individual receipts. To cross-check the
assignments from aggregate results, take the rows with a true qualification
pass in ID order, retain the six setup fields and add `rebuiltMarkerBonus=include`.
All four counts qualified, so no additional rows drop out.

## Parity and latency

The two worker environments matched on 40 deterministic fixtures. Production
parity covered all 228 openings and 18 full games across the routing contexts.
The hosted and browser implementations matched the reference traces over
16,202 decisions with zero mismatches. The traces exercised 10,584 negotiation
decisions, 1,465 agreement writes and 80 promised plays. This checks consistency
across implementations. It leaves the strategic value of agreements open.

The [local browser benchmark](https://github.com/aragos/aor/blob/dc61c9d000931b9900c6c4a08753eaad993dc3f1/web/tests/strategyLatency.browser.mjs)
ran five games per table size per controller and device profile, 80 in total.
The 95th percentile time until control returned to the human rose from 473 to
921 ms on desktop and from 942 to 1,623 ms on a phone profile with 4× CPU
throttling. The longest strategy worker job was 180 ms. Physical phones and
production network conditions remain unmeasured.

[Latency columns](latency.tsv) give sample counts and elapsed milliseconds.
Cold is the opening handoff, serial includes handoffs spanning multiple
decisions, and warmWorker omits the first worker job per game.
