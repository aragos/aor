# Independent purchase evaluation

Frozen design for the follow-up to the [four-seat pilot](README.md). The pilot's 22 weights
and threshold zero are fixed in [purchase-v1.json](purchase-v1.json). The controller keeps
Hard's command on ties and uses the same offer filter and feature implementation at every
count. No fitting, changes to hosted play or automatic release occur in this study.

## Questions and controls

- Can the pilot improvement replicate against the current routed Hard player?
- Can exactly the same purchase policy transfer to three, five and six seats?
- Does looking ahead through newly unlocked purchases improve on scoring the current offers?

The arena gives each actor its own information. Held promises take precedence. The
[verified hosted inventory](routed_check.py) determines the applicable Hard checkpoint, market
bids and six-seat surplus policy for every arm. The arena field `adopters` controls the
released market-bid rule only. Purchase adoption uses the separate `roster` field.
Each comparison reuses a synthetic opening, seed and focal seat. Future chance requests
can diverge with play. Only the focal policy changes between arms. Final first-place
share splits ties equally. Keep all unchanged deals. A deal is one independent observation.

## Fixed banks

**Planning.** Compare four policies on 160 new deals per four-seat setup, 9,600 matched deals
and 38,400 full games. The four arms use Hard, the frozen evaluator, an economic planner
and a planner with the frozen evaluator. Both planners explore the same bounded tree of
at most 64 prefixes and three purchases. Re-quote follow-ups through the acting seat's
private plan preview. Reconsider at the next actual decision. Economic search estimates
net points, current income, stabilization and misery. Learned search sums gains relative
to stopping at each node. This is a heuristic for longer plans. The primary exploratory
contrast is combined minus learner. Plan minus Hard also changes the economic scoring rule.
Report paired differences, interaction, switches, nodes and incremental JVM computation.
The separate [browser measurement](browser/README.md) covers worker computation on prepared inputs. It cannot
establish real network, projection or human handoff latency.

**Setup risk and transfer.** Test the same frozen learner versus Hard in 720 paired deals
per supported setup with all other seats on Hard. Start with four seats and transfer
unchanged to three, five and six. Across 228 cells this costs 328,320 games. Report each
count's full-inventory estimate including failed cells. Select only cells gaining at least
1 percentage point with a one-sided adjusted lower bound above −5 points. Require a positive
bound for an individual claim of superiority. Allocate 0.025 divided by 228 to each bound.

**Independent final.** Before any final deals, lock those selected cells and their sample
sizes in selection.json. Skip counts with empty selections. For each remaining count and
roster, use the smallest multiple of that count reaching at least 120 pairs per cell and
7,200 pairs across its selected cells. Rotate the focal seat equally in every cell.
Keep identical rivals in both arms.

| Roster | Other seats |
| --- | --- |
| Incumbent | All play the routed Hard controller. |
| Adopting | All use the frozen purchase evaluator. |
| Mixed | Alternate evaluator and Hard by cyclic distance from the focal seat, starting with the evaluator. |
| Counter | Hard buys two additional tokens when offered, otherwise one extra when available. |

Use equal setup weights and equal seat weights within each setup. Estimate paired variance
within each seat and setup. Use one-sided normal lower bounds with 0.025 divided over
20 tests, including four counts, four lineups each and four transfer subset tests. Keep
the allocation if some comparisons are unavailable. Require an estimated gain of at least
1 point and a lower bound above zero against incumbents and bounds above −2.5 points
against each other roster. For a transfer claim additionally require a positive bound
against incumbents on the selected Standard draw-three setups withheld from pilot fitting.
An empty subset or zero variance provides insufficient evidence. The selection step limits
the scope of any claim. None of these tests measures play against people.

## Execution and review

Use JDK 21 and the [pilot prerequisites](README.md). RUN is a new private directory.
PILOT is the completed pilot. The reference checks cover all current routes, including an
actual six-seat surplus override. Both hosts must reproduce all seven fixture games and
the same experimental decisions, ignoring timing differences.

```sh
p=scripts/automata_campaign/purchase
python3 -B -m unittest discover -s "$p"
python3 -B "$p/baseline.py" --jdk "$JDK" --output build/study-reference
python3 -B "$p/routed_check.py" --jdk "$JDK" --output build/study-reference
python3 -B "$p/prepare.py" "$RUN" --jdk "$JDK" --evidence build/study-reference --qualify-pilot "$PILOT"
# For Callisto, stage the frozen runtime and configure remote.json as in the pilot.
python3 -B "$RUN/runtime/study.py" verify
python3 -B "$RUN/runtime/study.py" run
```

The [design](study_design.py) checks all potential 48-bit seed IDs against each other,
pilot games, branch streams, route fixtures and browser seeds before dispatch. The maximum
planned cost is 606,568 games. Reserve the balance of 650,000 for interruptions. Allow seven
elapsed days from ledger creation. Fixture checks and browser benchmarks are separate.
Use the [pilot recovery contract](README.md#monitoring-and-recovery) with study.py as
the entry point. The ledger accepts one completed receipt per matched deal. An interrupted
attempt remains fully charged. The original deadline, seeds and evaluator survive restart.

Read status.json during play, planning.md and risk.md after their respective banks,
then report.md after final validation. IDs refer to runtime/cells.json. Use the adjusted
bounds for decisions. Keep a negative result or an incomplete study visible and retain
the incumbent. Any later model, planner or mask change needs independent evidence.
