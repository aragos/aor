# Human-feedback Hard campaign

The Mac and Callisto share a queue of paired full games. Four- and five-player tables are the
first playtest targets. Six players has an independent decision and an additional comparator.
The objective is to reduce human win share while preserving the strength of an individual bot.
Only an opt-in game against a person supplies a human outcome.

## Start or resume the prepared wave

Run these commands from the campaign checkout. The coordinator, worker, behavioral schedules,
release assets, prior six-player finalist and thresholds are frozen under the run directory.

```sh
run_dir=.aor-training/wave-01
python3 -B "$run_dir/bundle/runner/campaign.py" run --run "$run_dir"
```

Run the same command after an interruption. An optional `--hours 8` stops new dispatches after
eight hours and drains in-flight batches. Without a time limit the wave ends when all three table
sizes have a decision. The Mac uses six game threads and Callisto ten. Either worker can take any
ready batch. A disconnected worker can rejoin, and each verified receipt is credited once. The
second candidate can reuse the first candidate's incumbent score on the identical deal and roster.

```sh
python3 -B "$run_dir/bundle/runner/campaign.py" status --run "$run_dir"
```

`live/status.json` reports the stage by table size, paired results, actual games, reused control
games, worker busy time and when each decision was made. Review it weekly and whenever a seat
count finishes. A ready count can proceed while the others continue. Compare elapsed time to a
qualified challenger across waves. Workload mix and game length affect throughput.

## What the first wave tests

The first candidate buys at least 30 tokens from turn four when cash is at least $50, stock is at
least 30 and that purchase is offered. The second adds the pilot's $10 card-buying weight.
Otherwise both use the exact released checkpoint for that table size. Two proxy comparisons put
one human-style rival against a table of incumbent or candidate bots. Both rivals buy cards and
use the pilot's expansion-card and leader-protection behavior. One has a scripted bidding pattern.
The other uses de-identified schedules from completed online games of the same size. Contributors
rotate across focal seats and supported setups. The self-play comparison changes one focal bot
at a table of released bots. Six players also compares that seat against the previous qualified
six-player finalist. The two arms share the setup, focal seat and starting random seed.

| Decision | Pairs per rival and candidate | Rule |
| --- | ---: | --- |
| Screen | 256 | Continue if an improvement against proxies and acceptable self-play remain plausible at a two-sided 95% interval. The six-player bid-only candidate always gets its precision check. |
| Confirm | 1,024 at four and five, 1,440 at six | Among survivors with positive average proxy gain and self-play point estimates within one point of each comparator, freeze the best proxy result. A tie favors bid-only. |
| Sealed evaluation | 8,192 per proxy, 16,384 per self-play comparator | Accept a playtest challenger if average proxy win share falls by at least two percentage points with a positive lower bound on improvement, each proxy's lower bound is at least −2.5 points, and every self-play lower bound is at least −1 point. |

The final bounds use paired win-share differences and an equal-weight mean across the two human
styles. Ties share wins. For wave number (w) the one-sided error allocation per seat count is
`0.05 / (3 × w × (w + 1))`. Each count has one frozen finalist. Reading partial progress does
not change its sealed sample size. Screen, confirmation, sealed and rehearsal deals have disjoint
seeds, exclude the online study's pilot seeds and use a different seed space from the November
campaign. Keep all waves under the same parent so their live seed registry travels with them.

## Human playtest handoff

For each qualifying count, export its frozen asset and controller registration. The registration
identifies the incumbent, the exact candidate bytes and the sealed evidence.

```sh
python3 -B "$run_dir/bundle/runner/playtest.py" --run "$run_dir" export \
  --seats 4 --destination "$run_dir/playtest-four"
```

The export includes a hash-addressed web asset and its server registration under their repository
paths. Include both trees and the campaign selector in the playtest release before enrolling
people. On new opt-in games set each entry's `bots[].policyVersion` in the normal create-game
request to the assigned version. Ordinary new games default to the incumbent. Existing games keep
their pinned version. Retain the web asset for existing games when retiring a registration.
The local ledger balances incumbent and challenger in randomized pairs within participant and
table size. Use opaque participant and table labels. Repeating an assignment returns the same arm.

```sh
python3 -B "$run_dir/bundle/runner/playtest.py" --run "$run_dir" assign \
  --participant tester-1 --table game-1 --seats 4
python3 -B "$run_dir/bundle/runner/playtest.py" --run "$run_dir" record \
  --table game-1 --policy "$observed_policy" --human-win-share 0
python3 -B "$run_dir/bundle/runner/playtest.py" --run "$run_dir" report
```

Use the version actually observed on the table. Record a tied human win as its fractional share
and an abandoned game with `--abandoned`. Compare completed games within player and table size
and report enrollment and abandonment by arm. Keep the incumbent available while games finish.

## Prepare future experiments

Use the attached-export study and the completed November campaign as local inputs. Preparation
extracts bid sequences by contributor and reconstructs each paid Patronage claim. Only game
libraries, models and per-game input needed for a batch go to Callisto. `patronage-cases.json`
contains the quoted fee, affordable next-purchase savings and whether that buyer subsequently
bought a matching advance in the same turn. `readiness.json` also includes constructed positions
with a useful paid claim. Test a rule that requires a planned, affordable discounted purchase
against both useful and wasted fees before allocating whole games to it.

The unchanged expansion fitter has no work in wave one. `expansion-baseline.json` records the
archived learning curve and the starting sizes for a changed feature set or rollout target.
Start with 2,048 independent origins, keep entire origins together across train and holdout,
and expand to 4,096 when the initial curve warrants another batch. Use fresh whole-game comparisons
to decide whether an expansion candidate earns playtest time.

Build the training, server and JS distributions before freezing a new wave. Use a new wave number
for a changed hypothesis. A changed release needs a fresh incumbent and parity reference.

```sh
./gradlew :training:installDist :server:installDist :ai:jsBrowserProductionLibraryDistribution
python3 -B scripts/feedback-campaign/campaign.py prepare --run "$run_dir" --wave 1 \
  --archive "$completed_campaign" --study "$online_study" --export "$private_export"
python3 -B "$run_dir/bundle/runner/campaign.py" check --run "$run_dir"
python3 -B "$run_dir/bundle/runner/campaign.py" rehearse --run "$run_dir"
```

The checks compare archived pilot outcomes and browser/JVM choices on both maps. Rehearsal uses
its own ledger and can exercise every stage with a small sample. Its decisions are ineligible for
human enrollment. Run the coordinator tests with
`python3 -B -m unittest discover -s scripts/feedback-campaign -p 'test_*.py'`.
