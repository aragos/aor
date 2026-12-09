# An unattended campaign for stronger Hard opponents

The experiment asks whether a policy trained entirely on simulated games can win more often than
`aor-hard-2026-11-20-1` across unfamiliar tables. Select a challenger independently for each of
three through six players. The output is a local, browser-compatible checkpoint and an evaluation
report for each count that qualifies. A run can also finish with the incumbent in every slot.

## Starting evidence

The November 20 overnight queue already screens changes to market valuation, advance purchases and
initiative, then confirms promising candidates on fresh games against adopting rivals. In its
`overnight-5-1-confirm` bank, a higher market-marker income weight gained 2.79 percentage points of
paired win share (95% interval +1.57 to +4.01, 3,584 pairs). At six players the corresponding
`overnight-6-2-confirm` result was +2.28 points (+1.18 to +3.38, 3,136 pairs). Both comparisons
were against that round's research incumbent. Earlier Navigation lost 2.49 points in a subsequent
six-player confirmation. The November 19 public-threat network also failed its held-out test.
Use the market winners as challengers and train the next learned policy on the consequences of
actual choices.

Begin the full-worker timing runs and league after the existing queue releases each machine.
Its scheduled deadline is November 21 at 11:05 a.m. Eastern. Import completed receipts by content
hash, including the final preview comparisons if available. Freeze the shipped control from the
[worker](../web/src/ai/botWorker.ts)
and [Hard selector](../ai/src/jsMain/kotlin/dev/aragos/aor/ai/HardBotSelector.kt). The base assets
match the queue's inputs byte for byte, but the selector also applies count-specific overrides,
bidding and finishing rules. Replay identical legal observations on the browser and training runner
before measuring gains. Run research candidates and controls under the same current engine and rules.
The overnight `package-marker-range` treats white pieces as occupying a Caravan intermediate.
Current new games count only coloured pieces for that restriction. Across 867 expansion positions
from 32 simulated games, the current engine added 4,007 non-shipping routes. The ordered lists differed in 334 positions,
and 238 gained a destination reachable by land. All 32 games contained at least one difference.
Some destinations may already have been reachable by ship. The corpus measures the rule change
on the same boards. Its effect on winning needs fresh whole games.

## Compute budget

| Machine | Verified resources | Initial assignment |
| --- | --- | --- |
| Mac | M1 Max, 10 cores, 64 GiB RAM, 18 GiB free disk at inspection | Six simulation workers, initially three- and four-player tables. Keep manifests, compact scores and finalists here. |
| Callisto | Ryzen 7 9800X3D, 8 cores / 16 threads, 27 GiB visible to Linux, RTX 4090 with 24 GiB, 838 GiB free disk | Ten simulation workers, initially five- and six-player tables. Keep compressed rollout data here and fit the student on the GPU. |

The throughput calibration recorded 8.30 and 14.73 completed games/second respectively. At half
that combined rate, five million ordinary games take about five days. Branching from a decision,
GPU fitting, cross-host verification and outages change that estimate. After the execution pilot,
budget seven elapsed days or five million games, whichever comes first. Count each terminal rollout
as one game. End discovery at day six or 4.4 million games to reserve the final day and 600,000
games for evaluation. Use the execution pilot's full-game and rollout rates to schedule the first banks.
Reassign shards by measured completion time, while balancing hosts across evaluation strata. Keep
the existing supervisor's resource limits, a 10 GiB free floor on the Mac and 20 GiB on Callisto.
Throttle simulation workers if concurrent GPU fitting slows total throughput or causes swapping.

## Execution pilot before launch

Spend up to six hours testing the training execution path. In the archived 50-second Mac recording
of a four-player confirmation, 51.7% of 20,469 execution samples included `viewForDecision`, 28.9%
included `ExpansionReach.routesTo`, and 6.5% included `BotPolicy.chooseCandidate`. These stacks
overlap. The recording predates the catalog cache. That cache improved whole-game throughput
11.4% on the Mac and 5.8% on Callisto in a matched, single-worker test.

Callisto already fitted two purchase-value networks on 722,579 simulated training rows in 366
seconds of fitting. A separate timing probe used the archived public-threat model with prepared
training positions and the overnight queue running. Times are medians in microseconds per batch.

| Positions | One Ryzen thread | RTX 4090, host input to host choice |
| ---: | ---: | ---: |
| 1 | 64 | 477 |
| 64 | 132 | 480 |
| 256 | 251 | 470 |
| 1,024 | 1,321 | 639 |

Both used the same warmed PyTorch model and selected the same seats in the timed inputs.
Normalization, game execution, observation construction, and waiting to collect a batch are outside
these timings. The archived scorer is a proxy for a small learned evaluator. Measure the actual
expansion scorer when available. The local timings, probe and stack counts are in
`.aor-training/automata-gpu-feasibility-20261121/`.

A second probe applied packed route masks to real expansion positions from both maps and all four
player counts. It compared every ordered local, land and Caravan route against Kotlin in current
and historical transit modes (1,024,140 route checks per mode). One native CPU thread and a fused
CUDA kernel matched both references. For ten positions the median across layouts was 13 µs on
Callisto's CPU, 29 µs with data on the GPU, and 102 µs with the result back on the host. At 64
positions those times were 68, 30 and 108 µs. These measurements used prepacked inputs while the
campaign ran. Keep this operation on the CPU for synchronous JVM play. Try GPU-resident routing
when the next stage can consume its device output directly. Fixtures, sources and measurements
are in the `routes/` directory of the same local experiment.

The Kotlin prototype on `perf/automata-caravan-geometry` precomputes the two-edge paths per printed
map and player count. The game still applies ownership, access and the versioned transit rule at
decision time. Its ordered routes matched current and historical Kotlin on the sampled boards.
The project benchmark ran on one low-priority worker per host, with 48 timed games per arm from
eight fixed cases and the order reversed for the second pair. Game behavior and directed-regret
results matched across both arms and both hosts.

| Host | Whole games per second, change | Thread CPU time, change | Bytes allocated, change |
| --- | ---: | ---: | ---: |
| Mac | +14.9% | −11.1% | −16.0% |
| Callisto | +6.8% | −6.2% | −19.8% |

Use the full game and branched rollout mix at normal worker counts for the adoption decision.
These fixed cases use the generic trainer's Normal and Hard opponents. Qualification needs the
versioned browser opponent and the current rules.

1. Warm both hosts and measure 30 minutes of the intended workload at six and ten workers. Separate
   full games from completed terminal branches per sampled decision. Sample three through six
   players. Record CPU time and allocations as well as queue wait, feature packing, device
   transfers, GPU work, host result decoding and peak memory.
2. Trial a compact CPU path that projects only fields consumed by the current decision, indexes
   board and feature lookups numerically, and reuses the immutable position up to the branch point.
   Start where the new profile finds repeated route or offer work. Compare against the warmed
   production rules on identical seeds, including fallback decisions and ties.
3. On Callisto, batch independent rollout positions for policy or leaf-value scoring. Ten
   synchronous workers offering one position each can supply only ten positions per dispatch.
   Multiplex more in-flight worlds or score all branches of many saved positions together. Sweep
   batch sizes and allow a CPU fallback for underfilled batches. Fit on GPU concurrently only
   while the combined rollout and fitting time improves.
4. Alternate baseline and candidate measurements on the same worlds. Adopt an exact execution
   optimization if it matches legal offers and their order, actor-visible inputs, chance outcomes,
   chosen commands and final results, and saves more campaign time than it costs to finish.
   A practical target is a repeatable 15% gain in combined host throughput on the planned mix.
   Over five days of simulation, that would save about 16 hours before the cost of the pilot.
   End the pilot at six hours and proceed with the fastest verified path. Keep final strength
   qualification on the reference engine.

If expansion still dominates across counts and more campaigns are planned, the first experiment
for a specialized engine is a batch of expansion transitions with integer-indexed board arrays,
shared map topology and separate per-world state and chance inputs. Compare a packed CPU
implementation with the same batch resident on the GPU for several steps. Compare each transition
to Kotlin on recorded and randomly reached positions. Commit to additional phases only when the
measured share of time, end-to-end savings and expected number of campaigns repay the build and
verification effort. Hardware-accelerated board-game environments demonstrate this design for other
games. [Pgx](https://proceedings.neurips.cc/paper_files/paper/2023/hash/8f153093758af93861a74a1305dfdc18-Abstract.html)
and [NVIDIA's data-transfer guidance](https://docs.nvidia.com/cuda/cuda-c-best-practices-guide/index.html#data-transfer-between-host-and-device).

## What the coordinator trains

1. **Establish the league.** Re-evaluate the overnight finalists against the shipped control on
   fresh development seeds. Seed each count's opponent pool with shipped Hard, its confirmed
   research incumbent, and the existing ordinary, low-bid, investor and combined rivals. Draw
   fixed opponents for half the development tables. Split the remainder equally between archived
   champions and the profiles with the largest measured advantage over the current champion.
   Include mixed tables and tables where several rivals adopt the latest strategy. Rotate the
   focal seat. Keep at least one rival composition per count sealed for the final evaluation.
   Training against a mixture of past policies and approximate best responses follows the
   [policy-space response oracle approach](https://papers.neurips.cc/paper_files/paper/2017/hash/3323fe11e9595c09af38fe67567a9394-Abstract.html).
2. **Generate three kinds of challenger.** Start with the confirmed market policy. Every generation,
   propose bounded joint changes to market income, commodity denial, initiative and advance timing.
   Also train a rival to beat the current champion and keep it in the opponent pool if it succeeds
   on fresh development worlds. For the third challenger, learn **when** an expansion commitment
   is worthwhile. At sampled legal offers, compare the incumbent's move with up to three distinct
   alternatives, including a peaceful market, a contested market or saving the tokens when legal.
   Play each branch to terminal against the same opponents using matched future randomness. Fit
   a small action scorer to the resulting differences in awarded win share. Features come only
   from the deciding seat's observation and legal offers. Sample hidden continuations conditional
   on that observation. Keep every branch from an originating game in the same data split.
3. **Spend games where decisions change.** Start with 4,096 independent expansion positions and
   four sampled futures per action. Compare the learned scorer with a linear correction to the
   incumbent on unseen positions. Admit it to whole-game screens only if its selected actions
   improve mean held-out rollout return over the incumbent. Fall back to the incumbent on
   unsupported offers. Use the better validation scorer, including the linear one if it wins.
   If the expansion scorer fails twice on independent development batches, move this allocation
   to advance purchase versus saving cash, using the same protocol. Preserve a random sample of
   ordinary positions alongside contested decisions. Archive proposal identities and suppress
   duplicates.
4. **Select automatically.** Screen at most eight candidates per count on 512 paired worlds each.
   Send the best two with positive mean win-share gain to fresh 4,096-pair comparisons. Rank by the
   equal-weight mean over rival groups, breaking ties by worst-group gain and then policy size.
   Advance a development champion only if its paired 95% lower bound exceeds zero and it passes
   the existing rival and opening safeguards below. Repeat around that champion. After three
   generations without an advance, shift that count's remaining discovery games to the
   counter-strategy and rollout learners. After three more unsuccessful generations, freeze its
   best checkpoint and return spare games to the other counts. Once all counts freeze, evaluate.

## The result that counts

Before discovery, reserve disjoint seed streams for development, confirmation and final evaluation.
Record engine, policies, setup manifest, opponent rosters and seed derivation. Enumerate legal
setups from the rules, including both opening deals where supported. The research matrix includes
248 setups. The broad overnight loop excludes one four-player standard setup from its estimates.
Score it as an explicit separate stratum on fresh seeds and require its coverage for a full claim.

Freeze at most one finalist per count. Compare it with shipped Hard and the strongest qualified
starting incumbent. Use 16,384 independent paired worlds per count per distinct comparator,
balanced across legal setups, focal seats, both openings and fixed, archived, adopting and unseen
rival compositions. In each pair change only the focal policy, holding the deal, chance stream,
seat and other players' policies fixed. At adopting tables hold the adopting rivals fixed on both
sides as well. Score tied wins fractionally. Weight the four rival groups equally. Use stratified
paired intervals, resampling whole originating worlds or entire rematch series together. Reserve
the final banks for one evaluation after selection.

Proposed success requires at least **+1 percentage point** mean win share over shipped Hard and a
positive one-sided 98.75% lower bound per count (four planned comparisons). Require a positive
paired 95% lower bound against a distinct starting incumbent. Retain the existing 95% lower-bound
floors of −2.5 points against ordinary rivals, −4.5 for each rival group and −5 for each opening.
Report rank, changes in actual decisions and the weakest setup alongside win share. Enforce legal
commands, replay determinism, zero optional self-only Black Death plays, and browser/JVM agreement
on fixed observations. Each exported asset must fit the worker's 150,000-byte cap. Benchmark
candidate and control on the same browser positions and require candidate p95 decision time
within 10% of control. A failed or incomplete gate retains the incumbent for that count.

## Unattended operation

The two-host research distribution already supplies the `playtest-response` simulator, and the
overnight coordinator already knows how to launch, collect and retry banks. The November 11
expansion-opportunity diagnostic already paired alternatives and futures within 115 originating
positions. Reuse its branching and origin accounting. The later `expansion_on_policy_data.py`
reader validates complete episodes for one specific four-player setup. Give the broader collection
its own versioned schema covering legal setups and rival identities. The starting local artifacts
are under `.aor-training/commodity-response-20261120/` (`overnight_training.py`,
`package-catalog-cache` and its checksum manifest) and
`.aor-training/automata-expansion-opportunity-analysis-20261111/`.

Before launch, assemble the research runner and observation adapters into a reproducible build
alongside the [generic supervisor](../scripts/train-opponents.py). Implement the wider rollout
collection, compact scorer export, league scheduler and sealed evaluation. Run a small end-to-end
trial through collection, fitting, rejection, export and browser replay, including loading separate
four- and five-player policies through the versioned selector when they differ.

Use one persistent coordinator ledger with immutable job specifications, logical shard IDs, host
leases, bytecode/model hashes and atomic receipts. On restart reconcile finished and live jobs
before issuing work. Retry a lost shard with the same seed and a fenced lease, and accept its result
once. Test by interrupting a worker and the coordinator during the trial. On a host outage, continue
eligible work on the other machine. On memory pressure reduce worker count, and on low disk pause
that host after verifying remote copies of completed campaign shards. Keep each supervisor job
within its existing 72-hour allowance and persist the campaign budget across all jobs and restarts.
Finish with per-count checkpoints, hashes, coverage, confidence bounds, rejected candidates and
actual resource use. Publication is a separate release decision.
