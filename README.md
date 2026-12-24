# Automata research · December 24, 2026

**The December 23 Hard strategy qualified at all four table sizes.** It changes token
bids and advance purchases at 3–6 seats and commodity timing at 3 seats. The
[December 24 release](https://github.com/aragos/aor/commit/dc61c9d000931b9900c6c4a08753eaad993dc3f1)
uses it for all 228 supported new-game setups. Existing assignments and the two
opt-in purchase study arms remain intact.

## What changed in simulated play

Each row compares the same focal seat on paired deals against incumbent opponents.
Ties split first place. Changes and adjusted one-sided lower bounds use percentage
points. A negative Chaos change means fewer eliminations.

| Seats | Setups | Pairs | Earlier Hard → strategy first place | Gain | Lower bound | Chaos change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 64 | 60,096 | 33.19% → 54.98% | +21.793 | +20.946 | −4.356 |
| 4 | 60 | 60,000 | 25.27% → 42.38% | +17.107 | +16.272 | −4.103 |
| 5 | 56 | 60,200 | 20.14% → 44.65% | +24.512 | +23.722 | −12.537 |
| 6 | 48 | 60,192 | 16.76% → 27.10% | +10.341 | +9.638 | −17.619 |

The [independent evaluation](qualification/report.md) also passed against opponents
using the candidate, a mix of both policies and opponents with a fixed bidding
counterstrategy. The withheld Standard draw-three setups supported transfer at
every table size. These results apply to groups of simulated setups. Strength
against people remains unknown.

## How to use the evidence

- [Research findings](findings.md) explain the purchase pilot, failed expansion
  experiments, component comparisons, extreme bids and open card-play questions.
- [Development](campaign/development.md) and [diagnostics](campaign/diagnosis.md)
  cover the fits, controls and paired comparisons that informed model selection.
- [Original evaluation](campaign/report.md) and [fresh qualification](qualification/report.md)
  show why 227 setups became 228 with the same model. [Setup results](screens.tsv)
  pair the two screens by zero-based setup ID.
- [Release checks](qualification/checks.md) connect the model, opponent versions,
  independent audit, browser parity and [latency measurements](qualification/latency.tsv).

## Source snapshots

The archive keeps these histories as ancestors. Each link opens the implementation
at its recorded commit. The two experimental branches developed independently from
the December 18 campaign code.

| Snapshot | Contents |
| --- | --- |
| [Campaign plan](https://github.com/aragos/aor/blob/01c140892fa9c4cec25be4de0b68ff72ea9ea8b7/docs/automata-campaign.md) | Purchase study, experiment design, budgets and qualification rules |
| [Briefings](https://github.com/aragos/aor/tree/0ffaf0a695fd9690c76324d9b3fa3c3bad3e2a59/scripts/automata_campaign/notifications) | Reporting completed comparisons and keeping independent outcomes sealed |
| [Card experiments](https://github.com/aragos/aor/blob/90b7f9a36ece93b60ac378049c2e79328dcf46f9/docs/automata-campaign.md#card-play) | Black Death and leader diagnostics, proposed interventions and rehearsal |
| [Qualification harness](https://github.com/aragos/aor/tree/9da5e3b70f557a101b44421a7473ec731ad975a1/scripts/automata_campaign/strategy) | Fresh paired comparison, verification and ledger audit |
| [Production integration](https://github.com/aragos/aor/tree/2743294038cd405bd0c533fe520b0978d51f999c) | Frozen scorer, routing, compatibility and browser checks |

The [branch map](refs.tsv) includes the earlier snapshots. See the
[December 19 archive](https://github.com/aragos/aor/tree/913abd7ded79fc3aa5b0163c69ac443ba2ad9b69)
for the prior campaign index and release handoffs. To inspect a snapshot in isolation,
fetch this archive and use a full commit ID from the map.

```sh
git fetch origin archive/automata-research-20261224
git worktree add -b inspect/qualification ../aor-qualification 9da5e3b70f557a101b44421a7473ec731ad975a1
```

The tables summarize completed simulations. Private run directories, per-deal
receipts, playtest data, worker configuration and mail state stay outside Git.
