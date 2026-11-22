# Current-rules Hard campaign

The campaign compares browser-compatible Hard opponents in full games under the rules for new
tables. Job specifications call the November 20 controller `shipped` and the November 21 starting
incumbent `market`. They share the November 20 assets. The November 21 controller adds the market
and initiative settings qualified separately for three, four, five and six players. Existing
tables retain their saved controller version.

## Prepare and run

Build the JVM simulator from the feature checkout. The Mac coordinator needs Node, JDK 21 or
later, Python, SSH and rsync. Callisto needs Java, Python and its
existing CUDA PyTorch environment. The prepared bundle pins the evaluator, assets, scripts,
browser comparator and starting policies by SHA-256. For optimized discovery, pass the frozen
release qualification bundle as the reference. Its original JVM evaluator runs every sealed final
and its browser and JVM selectors check the exported models. Preparation stages both evaluators. The
seven-day clock starts when the coordinator first enters `run`.

```sh
./gradlew :training:installDist
python3 scripts/automata-campaign/campaign.py prepare --market 3 4 5 6 \
  --reference-bundle ../current-rules-automata-playtest/.aor-training/seven-day-current-rules/bundle \
  --output .aor-training/seven-day-current-rules
```

A fresh standalone pilot can omit the reference after also building
`:server:installDist` and `:ai:jsBrowserProductionLibraryDistribution`. It then uses its own evaluator
for every stage.

The prepared package can run independently of subsequent builds and source edits. To start or
resume this specific campaign, from the same checkout use:

```sh
caffeinate -i python3 .aor-training/seven-day-current-rules/bundle/campaign.py run --output .aor-training/seven-day-current-rules
```

A `pilot` in a separate output directory runs collection, fitting, selection and export across all four
counts on a small set of deals. Its seeds are separate from those used in the full campaign.
Override the worker address or PyTorch interpreters with `--callisto`, `--gpu-python` and
`--cpu-python`. Confirming different starting policies requires another output directory.

## Games, workers and selection

The Mac runs six simulation workers and Callisto ten, with a 6 GiB JVM heap per host. Each host
takes the next available shard. The Mac keeps 10 GiB of free disk and Callisto 20 GiB.

The coordinator fits a twelve-input expansion scorer from matched terminal continuations. It tries
local CPU PyTorch first and uses the RTX 4090 on failure. Use `--fit-first cuda` to reverse the
order. Validation scores the legal alternatives from many origins in one batch, keeping the
strict adoption threshold and tie order. Game execution and online inference run on CPUs.

For each table size, challengers vary market-marker income, commodity opportunity and initiative
together. On alternate generations the learner samples at least 4,096 originating worlds, then
compares up to three legal alternatives to the ordinary expansion. It attempts four matched
continuations for each choice at the sampled position. Each origin has one sampled hidden world.
The simulator retains the immutable game state at the selected expansion. Each continuation uses
the same future chance seed and absolute decision index as a replay from setup. All alternatives
and continuations for an origin stay in the same partition. Some games never present
an eligible alternative. A correction enters whole-game screening only if it improves held-out
terminal win share. The trained coefficients fit in a versioned browser model.

Each generation screens joint parameter proposals against the current champion on at least 512
paired worlds, then confirms up to two on at least 4,096 fresh pairs. Each pair changes only the
focal seat's policy. The two development rosters use shipped Hard or an adopting policy. The
coordinator freezes a count after six generations without an advance. Discovery ends at six days
or 4.4 million games. The entire run has seven days and a five-million-game cap, including terminal
rollouts. Failed attempts reserve their worst-case game count.

After selection, a frozen finalist faces shipped Hard and any distinct starting incumbent on at
least 16,384 paired worlds per comparator. Four equally weighted rosters include mixed tables and
an archived base policy. The matrix covers both maps and every supported opening across 248 setups.
Seeds for qualification, training, confirmation, rollout fitting and final evaluation occupy
separate ranges. Tied winners split one win. Record rank difference and the weakest setup alongside
the stratified paired win-share interval.

Admission requires a gain of at least one percentage point over shipped Hard with a positive
one-sided 98.75% lower bound. A distinct starting incumbent requires a positive two-sided 95%
lower bound. The 95% lower bounds must exceed −2.5 points against shipped rivals, −4.5 per roster
and −5 per opening. The exported asset must fit 150,000 bytes. The production JS selector must
agree with the JVM on both maps, finish the games, and have p95 decision time within 10% of control.
A failed gate retains the starting checkpoint for that count.

The output directory contains atomic compressed shard receipts, budget and attempt totals in
`state.json`, screen and fit results under `rounds/`, frozen finalists, and per-count comparisons
and export hashes under `final/`. The coordinator retries an unavailable shard on the other
machine. Restart using the same directory to reuse completed work. Final exports stay local until a
separate release.

## Proposed 28-day research campaign

The next transfer experiment tests whether the four-player expansion weights improve the other
player counts. This longer program would maintain a population across runs and test new
decisions. Its objective is a repeatable increase in full-game win share over the released Hard
opponent for each count. Everything in this section is a proposed change to the runner.

### Where to spend the next game

The November 21 league used 1,564,237 games in 16 hours 48 minutes. All four counts reached six
generations without an advance. Of 18 expansion fits, one cleared the fit gate. Rollouts consumed
815,021 games (52%). The four-player winner gained 5.23 percentage points over its starting
incumbent in sealed games. Six players gained 0.02 points. Another local search with the same
proposal generator and seed offsets would reproduce the same comparisons.

| Proposal family | First experiment | Evidence that earns a larger allocation |
| --- | --- | --- |
| Transfer and ablation | Transplant the four-player expansion weights alone, keeping the receiving count's market and bid settings. Remove each component from confirmed combinations. | Gain on fresh paired whole games and a measurable change in the relevant decisions. |
| Expansion alternatives | Sample early, middle and late decisions. Add a legal expansion that opens a future route to a market, alongside the existing contested market, safe market and pass candidates. Compare with the existing action set at identical origins. | Gain on independent origins, then whole games. Record opportunity frequency, switch rate and yield by epoch. |
| Purchases and initiative | Fork a decision over legal advance purchases or token bids. Compare retaining cash for a later purchase with spending it for earlier order. Fit a bounded, observation-only scorer for **one** decision type at a time. | An individual module improves a whole-game comparison. Test a combination against both component policies before keeping it. |
| Population search | Restart from a released ancestor or a confirmed specialist. Recombine one proven decision module with another parent's policy, vary the search radius, and include development rosters with undercutting or switching rivals. | Gains against different opponents survive rematches with the leading generalist. A specialist may remain an opponent even if it fails this test. |

Retain up to eight active policies per count, including the released incumbent, the best
development challenger, and opponents with distinct matchup results. Archive all hashes, parents,
count, rules, module versions, and matchups. Use all-incumbent, mixed, and adopting tables in
development. In an adoption test the same candidate occupies the other automated seats in both
arms and only the focal seat changes. Deduplicate serialized policies and check their
action disagreement on development observations before paying for full games.

Budget 25% of discovery games for screening new families, transfer and restarts, 50% for
paired comparisons and confirmation of promising candidates, and up to 25% for rollout labels.
Return unused rollout capacity to whole games. Give every count and implemented family an initial
screen. After six stale rounds rotate the parent or family. A family can rest after two distinct
parents and two fresh screen blocks produce no candidate for confirmation. Reopen it when a new
parent, action set or opponent changes the hypothesis. Infrastructure failures leave the trial
pending. Stop discovery when the time or game budget reaches the reserved final allowance, or all
implemented hypotheses have been tried under those rules.

### Human play observations to test first

Use synthetic legal positions to reproduce the reported decisions, then collect naturally
occurring opportunities on development deals. Report the denominator of eligible decisions and
track per-game incidence. Use the responding seat's information at the decision for every input.
Use matched continuations to measure the consequences of each legal alternative.

| Family | Paired alternatives and cost | Counterexample to preserve |
| --- | --- | --- |
| Paying for an unused leader | At Purchase, compare claiming an exposed leader and completing an affordable qualifying purchase sequence with the best available sequence without that claim. Use actual advance prices, prerequisites, remaining cash, and the rival receiving the protection payment. Record paid claims that expire unused and realized incremental savings net of the fee. | A claim can enable a valuable advance before game end. Cover zero fees, Written Record, stacked discounts and overlapping discounts capped by the advance price. |
| Attacking a commodity capital | Compare the foreign-capital attack to a feasible ordinary market, saving tokens, and other reachable uses of the same pool. Use the engine's exact commitment, win odds, original-owner doubling on attack and defence, recapture opportunity, and commodity value over the likely holding period. Record committed tokens, capture, retention through the owner's next opportunity, and forgone income. | Include a weakened or unreachable original owner and a high-value immediate payout. Include the focal seat reclaiming its own capital. A worthwhile attack remains available. |
| Choosing the Black Death area | Score every legal area by projected token returns and loss of marker control per owner, the focal seat's lost income, and pressure on the public leader. Include stock/pool replacements and subsequent recovery in continuations. Track selections that cause own losses while an alternative spares the focal seat and removes at least as much from the leader. | Include a justified sacrifice that breaks an imminent win, a near-tied second rival, and tables where every effective area hurts the focal seat. |
| Buying expansion tokens on turn one | Compare legal signed purchases at the same starting capital and hand. Use the resulting cash, actual pool, likely order, and extra expansion opportunities each additional token buys. | Equal cash and stock can warrant different bids from different capitals. Include a cheap uncontested market, a contested opening where acting first matters, and a market reachable only with a larger pool. |

**Opening token experiment.** The baseline token preference aims at one quarter of available cash,
with a minimum target of two, capped by stock and 16 tokens. Three-, four- and five-player
checkpoints can apply a bounded learned adjustment on turn one. Six players lacks that opening
adjustment. The history-based timing policy requires two revealed purchase rounds. Measure actual
checkpoint choices per count so changes to this prior can be distinguished from changes to its
learned adjustment.

Build matched turn-one deals for every legal starting capital on both maps and each supported
opening. Vary the acting seat's hand, cash left by the capital auction, capital-choice order, and
opponents. Enumerate legal bid quotes on a diagnostic subset, including zero, negative bids and
bids beyond stock where legal. For training, sample the incumbent, its neighbors, the cheapest
bid unlocking each plausible market or card purchase, and bids on either side of those thresholds.
Keep the signed bid, cash paid, and tokens actually received distinct. Apply the same sampled
rival bids and chance in both arms and resolve ties using the game's order rules.

Estimate the marginal value of each move between bids. Record the change in attainable expansion
plans from that capital, realized rank in play order, markets won or preempted, spare tokens, cash
available for advances, and terminal win share. Include a pair of hands for which a held commodity
changes the relative value of two reachable markets. Use the deciding seat's own hand and public
board, rivals' capitals, capital-choice order and setup as inputs. Rivals' private hands, sealed
bids and draws supply sampled outcomes only. Verify identical pre-reveal inputs and decisions
when just those hidden values change at a fixed policy seed. Keep a deal and its capital, hand,
bid and hidden-world variations in the same data partition.

Compare the incumbent with both a cash-and-stock-only fit and a scorer using the geographic, hand
and timing inputs. Report paired gain per capital and count, split by opening and map. Track the
worst predeclared capital/map stratum and show examples where a larger pool pays and where buying
fewer tokens wins. Apply the critical-stratum and whole-game gates below before qualification.

For each family split held-out probes into the reported failure and its counterexample. Cross the
applicable map, opening, count, phase, rival strength and resource constraints. Include the
no-events setup as a whole-game control for the Black Death change. Require zero paid expired
claims in fixtures with **no** usable qualifying purchase and zero avoidable self-hits in fixtures
with otherwise identical public consequences. For strategic tradeoffs, predeclare material strata
and check paired terminal win share. Budget at least 256 independent natural or constructed deals
per critical stratum and require its 95% lower bound on gain to exceed −5 percentage points.
If precision or coverage is inadequate, report the unresolved stratum and collect fresh deals
under a new fixed-size probe plan. Preserve the positive-case decisions on deterministic fixtures.
Report synthetic coverage, naturally observed frequency, and the worst predeclared stratum
separately. A probe win earns whole-game screening. Qualification requires an independent final.

### Learn the decision that will run in the browser

Today the simulator calls the rollout hook after the incumbent checkpoint chooses its command. Once
an incumbent has learned expansion weights, that command may already include a correction. A newly
exported weight vector **replaces** the old vector and is applied to the original base-policy
command. Fitting alternatives relative to the corrected command can therefore teach a different
choice from the one the export will make. Fix this before iterative expansion fitting.

Collect origins along incumbent games. At the fork expose the base-policy command and the
incumbent's final command separately. Generate the same bounded alternatives and feature
differences as the exported selector, anchored at the base command. Evaluate the base command,
incumbent choice and distinct alternatives under matched future seeds with the incumbent
continuing play. Train on returns relative to the base and measure the replacement's gain against
the actual incumbent. Key labels by origin, rules, base model, continuation policy, opponent
roster, and feature/action-set version. Sample several hidden worlds for materially uncertain
positions when they earn their cost. The scorer may see only the deciding seat's observations.
Keep all branches, hidden worlds from one position, and futures from one deal in one partition.
Before scaling, replay positions where the incumbent changes the base command and require the
collector, fitted selector, exported JVM selector and production browser to agree on candidate
order, features where exposed, tie handling, and chosen command for the same weights.

### Keep evaluation independent across runs

Build a persistent ledger of deal ranges for pilots, fitting, tuning, screening, confirmation and
sealed finals. Import the prior league and transfer experiments before allocating fresh ranges.
The existing world generator accepts a bounded integer repetition index and derives a 32-bit
seed. Reserve nonoverlapping ranges transactionally, verify the actual generated seeds across
purposes and stop allocation before the domain wraps. A new output directory or bundle hash alone
does not change a deal. Compare both arms on matched deals with the same focal seat. Reusing
screen deals to compare proposals is intentional. Subsequent selection stages need fresh deals.

Screen cheaply on at least 512 pairs, then confirm survivors on at least 4,096 fresh pairs.
Allow adaptive sampling and matchup analysis in development. Freeze at most one finalist per count
when discovery closes. Register its hash, reference evaluator, comparator hashes, rosters, sample
size, and decision rule before opening a sealed bank. Any model, rules or evaluator change begins
a new qualification. A failed final consumes that bank.

Use at least 16,384 sealed pairs per comparator, stratified by roster and supported setup. Size the
bank from development paired variance for 80% power to detect a one-point gain over the current
release using the prespecified lower bound. Round up to complete strata before freezing. Reserve
up to 65,536 pairs per comparator (rounded up). Report the
detectable gain if more would be needed. Retain the existing roster/opening floors, legacy-Hard
one-point threshold, asset, browser timing and parity checks. Require a positive lower bound against
the actual current release as well. For a planned quarterly series with three 28-day campaigns
and four counts, use a one-sided 99.5833% lower bound for each overall promotion comparison
(0.05 / 12 per count and campaign). Apply the criterion to every required comparator. Keep
finals fixed-size, with a fresh bank for each predeclared comparison. Publish development trends
per million charged games and sealed outcomes separately.

### Resources, recovery and implementation order

Start with a ceiling of 24 million charged terminal games over 28 days and at most six million
per seven-day period on the two existing machines. Reserve the final 1.2 million games and the
last three days for qualification and retries. Four counts, two comparators, roughly 65,536 pairs
and two games per pair cost about 1.05 million games at the largest proposed final. The last
league sustained about 26 games/second including coordination. At that rate the monthly ceiling
would consume about 11 days with both machines working. Measure throughput for each new family.
Use six Mac and ten Callisto simulation workers, the existing heap and free-disk limits, and CPU
game execution. Consider GPU fitting when batches are large enough to reduce end-to-end time.
Share host capacity with any active transfer run before assigning slots.

1. Implement import of released per-count assets, parentage, the deal ledger, and a queue with
   immutable specifications. Reserve an attempt before dispatch. On completion, atomically credit
   its verified receipt and release any unused reservation. Recover a shard after coordinator failure
   without rerunning it or charging it twice. Keep unresolved attempts charged at their maximum.
2. Pilot restart and cross-host recovery, disk exhaustion and a rules-version change. Restore
   the ledger, bundle, archived policies, receipts and finalists from a second host. Expose the
   remaining budget, last receipt, pending retries, unique worlds, and projected time to finish.
3. Pilot transfer, archive selection, the four human-play probe families, and the corrected
   expansion collector on both hosts. Include an origin where the incumbent changes the base
   move. Verify export parity, eligibility coverage
   and throughput before raising the allocation. Add bids and purchases after the first family
   completes this cycle.
4. Review every seven days. Allocate the next block using development evidence, spend and
   opponent coverage. A new operator or rules revision gets a new pinned bundle. Carry compatible
   policies and provenance forward and re-evaluate old champions on the active rules before using
   them as baselines. A successful sealed finalist remains a separate, versioned release decision.
