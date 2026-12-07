# Ongoing paired strategy research

The worker compares one focal controller with the live release's incumbent on the same deal, setup and seat. Other players retain that exact setup's incumbent. A legal difference must occur at the same canonical history prefix with the same unrevealed rival commands. When both policies make the same choices, their complete replay digests must match. The seed couples the initial conditions. Action changes may lead to different later chance requests. Each receipt contains two terminal results, the first actual intervention, and both replay digests. The ledger saves the seed before attempting either arm. A retry reuses that seed and inserts the completed pair once.

The two initial cash-card proposals preserve spendable cash after stabilization, or buy an optional card with a surplus. The other two cash in a commodity card when its public quote beats the largest rival payout, or substitute a peaceful completed market for a costly uncertain attack. The first cycle tests two thresholds per family across three through six seats, both maps and both draw settings. Each exact setup has its own bank and release routing. The other public game options can be requested explicitly.

Write a proposal as a JSON file in the paired home's `inbox/`, using a temporary filename followed by an atomic rename to `.json`. The scheduler first finishes the current bank and any earned replication on its release. For the next discovery, an untried mechanism and exact setup get precedence, followed by new thresholds on tried mechanisms, then approved retests. Within each group, user and investigator proposals precede untouched built-ins. Prior attempts count across releases. Equal executable rules and setups are deduplicated regardless of title. The scheduler leaves an accepted or rejected receipt beside the proposal. Supported families are `card-cash-reserve`, `cash-card-surplus`, `commodity-pay-now` (integer dollars from 1 to 300), and `peaceful-market` (1–100% minimum success probability). The research checkpoint uses accumulated evidence to propose novel hypotheses and, when needed, implements an additional registered family. To add a new executable family, extend the typed Java rule, declare its threshold range and generator in `ongoing.py`, register the new immutable runtime, then run `cutover.py upgrade` with the installed paths. Verify an actual first divergence before admission. Existing banks and their independent replications retain their saved runtime. When all known hypotheses are closed, the worker waits for a new proposal or release.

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

### Callisto for formal qualification

Ordinary proposal discovery and replication use the installed one-core local worker. Give an active formal qualification priority on Callisto. For a new replicated lead, freeze the independent protocol, fresh deal identities, intervention, exact supported settings and their **currently deployed** incumbent versions and assets in a new study manifest. Stage the matching local and Linux worker inputs under that manifest's own identity. The existing market-bid bundle implements only its frozen bold policy. Each new policy needs its own arena entry point, request/receipt validation and production parity.

Reuse the shared Linux [slot launcher](../callisto/slot-java) with the new bundle's fixed classpath and main class. Every persistent JVM uses one of ten kernel leases shared across studies, a 600 MiB heap and one effective CPU. A busy host or a disk reserve below 20 GiB gives exit 75. Use the [staging and verification code](../callisto/stage.py) and [cross-host fixture check](../callisto/fixtures.py) as implemented for market bids. Before dispatching a different policy, compare complete local and remote receipts on fixed baseline and candidate examples, including a witnessed intervention in each newly supported scope. Use `pool.engines(local_command, log, local_workers, config, engine_type=StudyEngine)` with the new arena's semantic receipt validation. The [hybrid worker pool](../callisto/pool.py) accepts an operator-provided SSH host, the installed absolute worker path, 0–10 remote workers and an optional retry delay. The study supplies its persistent NDJSON engine with async `play(request)` and `close()` methods; `play` validates the identity and semantics on both hosts. The [market-bid coordinator wrapper](../callisto/qualify.py) demonstrates how to attach it to a study. Keep each study's manifest, SQLite ledger, seeds and stage progression on that one coordinator. Workers receive only assigned game requests and return validated terminal receipts over SSH. The local pool remains available when a remote lease cannot be acquired or the link drops. A lost request returns to the same queue under its original identity. Never treat an unavailable remote arm as a loss or substitute another seed.

The relative source links here refer to `scripts/automata_campaign/` in the project checkout. For a prepared market-bid qualification directory, run the verified staging and cross-host fixture commands from the project checkout. The SSH account or alias comes from the operator. Configure the coordinator with the content-addressed worker path returned in `$RUN_DIR/callisto/installed.json`; never infer it from a release tag. The same bundle's local coordinator can verify existing fixture receipts with `--verify-existing`.

```sh
python3 scripts/automata_campaign/callisto/stage.py "$RUN_DIR" --stage --host "$WORKER_HOST"
python3 scripts/automata_campaign/callisto/fixtures.py "$RUN_DIR" --host "$WORKER_HOST"
python3 -B scripts/automata_campaign/callisto/qualify.py --output "$RUN_DIR" --host "$WORKER_HOST" \
  --local-workers "$LOCAL_WORKERS" --remote-workers "$REMOTE_WORKERS"
```

The research checkpoint also owns the release handoff. If the report shows `awaiting-current-runtime`, verify which Git revision is live on Render, use a clean checkout of that revision, build its server distribution and browser AI, run `scripts/automata_campaign/arena_parity/check.py` and register its attestation from the checkout's copy of `ongoing.py`. The stable paired home holds the installed scheduler and ledgers. The registrar needs the source checkout's Java adapter files and arena. Perform this step after verifying each deployment, including unrelated project releases. Registration verifies the exact Git revision; all library checksums; released asset bytes; and the compiled server's creation and effective-decision policy on every supported setup. The registrar also plays fresh full pairs on fixed audit seeds on both sides of every player count's active controller boundary. Nearest-neighbor settings differ in the fewest rule options. It retains the changed incumbent bid and seat exposure counts for eligible examples, and confirms zero incumbent overrides in predecessor examples. These smoke receipts live in each runtime's `route-smoke.json`. Supply a JDK 21+ and the actual release's compiled distribution. The administration scripts have no hardcoded machine paths. The published release ref is queried on each bounded tick. If it has changed, only a runtime registered for that revision may run. Re-register when promoting a release; the next tick automatically selects the new baseline. An unsupported controller needs a parity-tested update to the arena adapter.

```sh
python3 -B ongoing.py --home "$study_dir" register --repo "$checkout" --release "$release_sha" \
  --server-lib "$checkout/server/build/install/server/lib" \
  --assets "$checkout/web/public/assets/automata" --jdk "$jdk_dir" \
  --parity "$evidence_dir/parity.json" --attestation "$evidence_dir/attestation.json"
python3 -B ongoing.py --home "$study_dir" work --pairs 8
```

For an existing strategy-lab Mac scheduler, `cutover.py install --home "$study_dir" --legacy "$legacy_checkout" --database "$original_db"` installs a conditional adapter on its worker, report and email entry points. Installation requires successful paired receipts with a changed command, saves the previous handoff, source and registered job definitions, and preserves the old ledger. Effective cutover is an atomic marker change. `cutover.py rollback` with the same paths restores the original worker, reporting behavior and handoff. The legacy notebook and both campaign ledgers remain available. A clean independent installation can schedule the bounded `work` command directly on its own cadence.
