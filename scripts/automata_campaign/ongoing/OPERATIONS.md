# Ongoing paired strategy research

The worker compares one focal controller with the live release's incumbent on the same deal, setup and seat. Other players retain that exact setup's incumbent. A legal difference must occur at the same canonical history prefix with the same unrevealed rival commands. Both arms settle public offers before each card decision using the released browser policy. A promised card takes precedence over the focal seat's ordinary research intervention. Identical choices must yield identical command and public discussion digests. The seed couples the initial conditions. Action changes may lead to different later chance requests. Each receipt contains both terminal results and the first changed action at its command and discussion prefixes. Each arm records separate digests for game commands and public negotiations, plus counts of responses, agreements and promised card plays. A changed public response counts even when both games play the same cards. The ledger saves the seed before attempting either arm. A retry reuses that seed and inserts the completed pair once.

The two initial cash-card proposals preserve spendable cash after stabilization, or buy an optional card with a surplus. The other two cash in a commodity card when its public quote beats the largest rival payout, or substitute a peaceful completed market for a costly uncertain attack. The commodity trade proposal declines an otherwise acceptable offer or counteroffer when the lower bound of the incoming payout band falls below $5 or $15. Both seats use the scale frozen at the time of the original offer. The first cycle tests two thresholds per family across three through six seats, both maps and both draw settings. Each exact setup has its own bank and release routing. The other public game options can be requested explicitly.

Write a proposal as a JSON file in the paired home's `inbox/`, using a temporary filename followed by an atomic rename to `.json`. The scheduler first finishes the current bank and any earned replication on its release. For the next discovery, an untried mechanism and exact setup get precedence, followed by new thresholds on tried mechanisms, then approved retests. Within each group, user and investigator proposals precede untouched built-ins. Prior attempts count across releases. Equal executable rules and setups are deduplicated regardless of title. The scheduler leaves an accepted or rejected receipt beside the proposal. Supported families are `card-cash-reserve`, `cash-card-surplus`, `commodity-pay-now` (integer dollars from 1 to 300), `payout-return-floor` (1–300 dollars), and `peaceful-market` (1–100% minimum success probability). The research checkpoint uses accumulated evidence to propose novel hypotheses and, when needed, implements an additional registered family. To add a new executable family, extend the typed Java rule, declare its threshold range and generator in `ongoing.py`, register the new immutable runtime, then run `cutover.py upgrade` with the installed paths. Verify an actual first divergence before admission. Existing banks and their independent replications retain their saved runtime. When all known hypotheses are closed, the worker waits for a new proposal or release.

```json
{
  "rationale": "Preserve $35 after stabilization before buying an optional cash card.",
  "rule": {"family": "card-cash-reserve", "threshold": 35},
  "setup": {"count": 4, "map": "european", "drawThree": false,
            "deckModification": false, "initialCard": "any",
            "immediateMasterArtDiscard": false, "rebuiltMarkerBonus": "exclude"}
}
```

Discover on 240 fresh paired deals with rotating focal seats. A gain of at least one percentage point with at least 12 changed deals opens a fresh 1,680-pair replication using the same frozen controller and specification. Replication requires at least 40 changed deals, a gain of one point, and a positive one-sided 99% seat-stratified normal lower bound. A single deal, including its two terminal arms, is one statistical observation. Open banks expose progress without efficacy estimates. Repeated independent discovery programs produce leads for qualification, and the reported 99% bound applies within a replication trial.

Use the paired campaign home from the live HANDOFF. The evidence and frozen runtimes stay in that home.

```sh
python3 -B ongoing.py --home "$study_dir" report --prose
python3 -B ongoing.py --home "$study_dir" report
python3 -B ongoing.py --home "$study_dir" leads
python3 -B ongoing.py --home "$study_dir" enqueue proposal.json
```

A release change never automatically reopens a past discovery. To revisit a prior trial on a new release, the checkpoint must identify a changed rule, controller or strategic interaction, explain why it affects that particular hypothesis, and cite evidence such as a changed bid on a matched replay or a rules diff. Use the trial ID printed in the report. The worker records this request with its exact target runtime and rejects a repeat when any prior attempt used the same registered JVM libraries, evaluator classes, exact-setup controller, and checkpoint asset. Different bytes can reflect packaging, so the operator must still identify a behavioral reason. The original trial and its receipts retain their release. If only the user interface changed, continue with untested mechanisms.

```sh
python3 -B ongoing.py --home "$study_dir" request-retest --trial "$prior_trial" \
  --reason "$mechanism_affected_by_release" --evidence "$matched_replay_or_rules_diff"
```

The twice-daily research checkpoint owns follow-up on the qualification queue. It should implement each lead on a feature branch, compare against the verified current deployed release, and test the intended seat counts and rule combinations on independent sealed banks. Require a legal intervention, scope-specific result, production selector parity, saved-game load/replay/continuation and the project's normal PR, main CI, release and live Render verification before promotion. A release also requires the project's authorization. Claim the study before dispatch with `record-qualification --trial ID --status qualifying --evidence STUDY_MANIFEST`. Repeating the same claim is safe. A later checkpoint reads `formalEvidence` from `leads` to resume the existing local ledger. After closure, use `record-qualification --trial ID --status not-qualified|qualified|released --evidence REFERENCE` with the durable report, PR or live deployment verification. The existing mail and checkpoint services own delivery, recipients and receipts.

When recording a qualification decision or a change in its release blockers, include
`--outcome "OBSERVED RESULT"` and `--next-step "NEXT ACTION"` alongside the status and evidence.
These sentences appear in the scheduled email. Give the independent first-place result and deal
count when available. Name the remaining check or decision and who needs to act. Keep private
paths and operational logs in the evidence reference. Each update takes effect at its recording
time. Use `report --prose` to preview the reader’s summary and `report` for detailed trials.

### Bid experiments and the discovery queue

`after-tied-rival` uses threshold 1. When the highest-scoring rival is already in the tied
sequence, it takes the first legal slot after that rival if Hard would precede them. The token
bid, cash and pool stay fixed. `bid-past-rival` uses the threshold as the maximum additional
dollars per bid. It targets a reachable market owned by the highest-scoring rival when that
rival bid the same amount on the last two public reveals. It offers one more than that amount
if the market is funded and the bid preserves stabilization cash. Both use only seat-visible
information. Each exact setup runs its own independent comparison.

The first changed bid also records both arms’ expansion order, whether the focal player could
enter the same target market, the offered attack chance, captures and losses, and who owned the
market when its commodities were played that turn. The target is fixed from the common pre-bid
board. These replay observations explain how a bid worked after both games have finished.

Before a new discovery opens, replay one archived control per seat where available plus one
fixed diagnostic deal per seat. Prefer archived examples of the same rule family that changed
a command. Record the first changed legal action in `proposal_screens` for that proposal,
release and immutable runtime. A screen with no changes defers the proposal on that runtime.
A successful screen earns the ordinary 240 fresh deals. Screening data never count toward a win
estimate, replication or qualification. Existing open banks resume at their saved seeds.

With `automaticFollowUp` enabled, the five-minute checkpoint runs `prepare-queue` during
discovery and replication. This imports proposals and screens them on the current release.
The target is six eligible, unstarted discoveries with a witnessed change. At three or fewer,
the private investigator plays matched continuations and submits candidates to refill the queue.
The worker can claim a passing candidate as soon as its next discovery opens. To prepare the batch
manually, run `python3 -B ongoing.py --home "$study_dir" prepare-queue` and read the ready IDs.

For parallel discovery, install the six per-strategy jobs and the shared prescreen job generated by the strategy lab's
`python3 -m scripts.strategy_lab.schedule prepare-investigators --db "$notebook" --output "$launch_dir"`
and set both `parallelDiscovery` and `automaticFollowUp` to true in `schedule.json`.
The jobs check every minute and share a target of 24 screened discoveries. At 12 or fewer,
each investigates its own share of the deficit. Turn order, peaceful markets, expansion cards,
treasury, commodities and agreements have separate work records and locks. Each assignment gets
replay fixtures from closed games on setups with an untried rule family. Researchers submit
as they find playable alternatives. The prescreen job imports and tests them every 30 seconds.
Within the same scheduling priority, the worker claims a ready candidate while the next one is being screened.
Inspect `prepare-queue` for current supply and the paired
ledger's `awaiting-new-hypothesis` intervals to measure time the simulation spent waiting.
The prose report summarizes those waits over the preceding three hours.

When at most four proposals are available, the scheduler can refill up to eight with follow-up
experiments. Each keeps a previously investigated rule and changes one decision-relevant game
option on a setup where that family has never been proposed. Its source must come from a
completed independent retest on the current runtime with a positive point estimate. Sources
retired in formal qualification are excluded. The ledger rationale names the source trial and
option. These experiments pass ordinary replay screening and enter fresh discovery at lower
priority than investigator proposals. They cannot generate further follow-ups themselves.

A newly started discovery permits another assignment in the same hour. Interrupted assignments
resume on the same runtime. The central checkpoint owns qualification and release and keeps
its own schedule. Turning off `parallelDiscovery` returns new assignments to the single investigator.

### Callisto for formal qualification

Ordinary discovery and replication stay on the one-core local worker. An active formal study gets priority on Callisto. Each newly replicated policy needs a fresh qualification bundle. The market-bid bundle evaluates its frozen bold planner.

1. Freeze fresh deal identities, the intervention, eligible setups, and their currently deployed controller versions and assets. Stage the exact runtime under its own manifest identity. Before using Linux receipts, match complete local and remote results on both arms, including an observed legal intervention for the intended scope. The market-bid study supplies the [stager](../callisto/stage.py) and [fixture audit](../callisto/fixtures.py).
2. Invoke the shared launcher with the verified bundle's classpath and entry point. Each persistent JVM leases one effective CPU and a 600 MiB heap. All studies share ten Linux slots. Full occupancy or less than 20 GiB free returns exit 75. [Slot launcher](../callisto/slot-java)
3. Pass `pool.engines(local_command, log, local_workers, config, engine_type=StudyEngine)` the host, installed absolute worker path, 0–10 remote workers and optional retry delay. The study supplies async `play(request)` and `close()` methods. Its engine validates the same request identity and terminal semantics on both hosts. [Hybrid worker pool](../callisto/pool.py)
4. Keep the ledger, deal iterator and stage advancement on one local coordinator. On SSH failure, the pool sends the original request to an existing local lane. The coordinator records each valid game once and resumes missing arms after a restart. [Market-bid coordinator example](../callisto/qualify.py)

Run the following from the project checkout for a prepared market-bid directory. The operator supplies the SSH account or alias and worker budgets. The stage command writes the content-addressed endpoint to `$RUN_DIR/callisto/installed.json`. Staging retains the transport and installation receipts. Run the same command without `--stage` or `--host` to export the reproducible archive locally. The fixture command accepts `--verify-existing` for offline verification.

```sh
python3 scripts/automata_campaign/callisto/stage.py "$RUN_DIR" --stage --host "$WORKER_HOST"
python3 scripts/automata_campaign/callisto/fixtures.py "$RUN_DIR" --host "$WORKER_HOST"
python3 -B scripts/automata_campaign/callisto/qualify.py --output "$RUN_DIR" --host "$WORKER_HOST" \
  --local-workers "$LOCAL_WORKERS" --remote-workers "$REMOTE_WORKERS"
```

### Register the released runtime

The release handoff reads the Render workspace and service IDs from `renderWorkspace` and `renderService` in the local paired home’s `handoff.json`.

The research checkpoint also owns the release handoff. If the report shows `awaiting-current-runtime`, verify which Git revision is live on Render, use a clean checkout of that revision, build its server distribution and browser AI, run `scripts/automata_campaign/arena_parity/check.py` and register its attestation from the checkout's copy of `ongoing.py`. The stable paired home holds the installed scheduler and ledgers. The registrar needs the source checkout's Java adapter files and arena. Perform this step after verifying each deployment, including unrelated project releases. Each registered pack owns its manifest and can be replayed independently. Registrations hard-link identical, read-only libraries and assets from previous frozen packs when the filesystem supports it. Writable inputs from older packs keep their original permissions and are copied independently. Registration verifies the exact Git revision; all library checksums; released asset bytes; and the compiled server's creation and effective-decision policy on every supported setup. The registrar also plays fresh full pairs on fixed audit seeds on both sides of every player count's active controller boundary. Nearest-neighbor settings differ in the fewest rule options. It retains the changed incumbent bid and seat exposure counts for eligible examples, and confirms zero incumbent overrides in predecessor examples. These smoke receipts live in each runtime's `route-smoke.json`. Supply a JDK 21+ and the actual release's compiled distribution. The administration scripts have no hardcoded machine paths. The published release ref is queried on each bounded tick. If it has changed, only a runtime registered for that revision may run. Re-register when promoting a release; the next tick automatically selects the new baseline. An unsupported controller needs a parity-tested update to the arena adapter.

```sh
python3 -B ongoing.py --home "$study_dir" register --repo "$checkout" --release "$release_sha" \
  --server-lib "$checkout/server/build/install/server/lib" \
  --assets "$checkout/web/public/assets/automata" --jdk "$jdk_dir" \
  --parity "$evidence_dir/parity.json" --attestation "$evidence_dir/attestation.json"
python3 -B ongoing.py --home "$study_dir" work --pairs 8
```

For an existing strategy-lab Mac scheduler, `cutover.py install --home "$study_dir" --legacy "$legacy_checkout" --database "$original_db"` installs a conditional adapter on its worker, report and email entry points. Installation requires successful paired receipts with a changed command, saves the previous handoff, source and registered job definitions, and preserves the old ledger. Effective cutover is an atomic marker change. `cutover.py rollback` with the same paths restores the original worker, reporting behavior and handoff. The legacy notebook and both campaign ledgers remain available. A clean independent installation can schedule the bounded `work` command directly on its own cadence.

### Campaign priority and capacity

Finish earned replications on their original runtime, including while a new release waits for
registration. When the active runtime supports agreements, prioritize the first four payout-floor
discoveries before the recorded-game proposals in `schedule.json`. The recorded-game proposals
cover buying an expansion card before a risky attack, buying from a cash surplus and keeping cash
late. Resume an interrupted lower-priority discovery at its saved seeds. The remaining discovery
queue retains the ordinary novelty and model-pilot ordering.

Set `localLanes`, `remoteLanes`, `continuous` and `priorityProposals` in the paired home's
`schedule.json`. Run up to six Mac lanes and eight Callisto lanes at the current installation.
The local coordinator reserves each index and seed before dispatch and writes completed pairs
individually. Its next batch fills missing indices, including gaps from out-of-order completion.
The Linux launcher shares the existing ten-slot lease pool. Exact-runtime cross-host receipts
gate those lanes, an SSH failure retries the same request locally, and a formal qualification
claim reserves the Callisto pool for that study. See `compute.jsonl` for lane and fallback events.

The five-minute release watcher checks the exact published release against the deployment record
reported live by Render. It builds and attests the new revision, records its tested decisions and
registers the immutable runtime. The campaign admits agreement experiments only when that
capability is registered on the released baseline. The watcher stages an attested Linux bundle
and requires identical full paired receipts before enabling its Callisto lanes. Preview runtime
evidence remains in `capability-preview/`. The worker keeps screening and independent
qualification as separate steps before a policy update is promoted.

Model reviews give new capability trials first call on the daily budget. The installed job can
review four trials per day and remain enabled after the seven-day comparison window. The model
receives only the acting seat's offered negotiation replies and payout bands when replaying
agreements. The two-arm pilot tallies discoveries started during its original window.
