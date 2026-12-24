# Offline strategy campaign

This runner adds [card play](../../../docs/automata-campaign.md#card-play) to the next
offline campaign. Keep the December 18 campaign running from its own frozen directory.
Use fresh directories for rehearsal and any separately authorized full run. Nothing
here edits production policies, saved games or release routing.

## Build the reference

Use the strategy branch with the [purchase prerequisites](../purchase/README.md), Python 3.9+
and a JDK 21 home in `JDK`. Use absolute paths for the private pilot, study and new run
directories. Set `PREVIOUS` to the December 18 campaign directory. Repeat `--previous`
for each earlier strategy run, including rehearsals. The packager verifies each
manifest against its verification receipt and excludes all reserved seeds without
reading the ledger. Use the matching built distributions for the pinned reference. Repeat
parity after arena or release changes. The reference check requires clean production sources.

```sh
s=scripts/automata_campaign/strategy
p=scripts/automata_campaign/purchase
e=build/strategy-reference
PYTHONPATH="$p:$s" python3 -B -m unittest discover -s "$s"
python3 -B "$p/baseline.py" --jdk "$JDK" --output "$e"
python3 -B "$p/routed_check.py" --jdk "$JDK" --output "$e"
```

Run the purchase, card and observation regressions with the same installed libraries and the
Truth jar from the JVM test dependencies.

```sh
truth=$(find "$HOME/.gradle/caches/modules-2/files-2.1/com.google.truth/truth/1.4.5" -name 'truth-1.4.5.jar' -print -quit)
cp="$e/reference:server/build/install/server/lib/*:$truth"
"$JDK/bin/javac" -proc:none --release 21 -cp "$cp" -d "$e/reference" "$s"/Strategy*Test.java
"$JDK/bin/java" -XX:ActiveProcessorCount=1 -cp "$cp" StrategyOptionsTest
"$JDK/bin/java" -XX:ActiveProcessorCount=1 -cp "$cp" StrategyDiagnosticsTest
"$JDK/bin/java" -XX:ActiveProcessorCount=1 -cp "$cp" StrategyEventsTest
"$JDK/bin/java" -XX:ActiveProcessorCount=1 -cp "$cp" StrategyLeadersTest
```

To reproduce the [card play observations](../../../docs/automata-campaign.md#card-play),
run the audit from the repository root. It observes all seats across 32 synthetic games,
counts leaders only during ordinary card play and leaves Hard’s decisions unchanged.

```sh
"$JDK/bin/javac" -proc:none --release 21 -cp "$cp" -d "$e/reference" "$s/CardAudit.java"
"$JDK/bin/java" -XX:ActiveProcessorCount=1 -cp "$cp" CardAudit
```

## Rehearse locally

```sh
python3 -B "$s/freeze.py" "$DEMO" --smoke --previous "$PREVIOUS" --pilot "$PILOT" --study "$STUDY" --jdk "$JDK" --evidence "$e"
python3 -B "$DEMO/runtime/campaign.py" verify
python3 -B "$DEMO/runtime/campaign.py" run
```

Verification checks the seven real Hard routes, matches the prior learner and available
planner traces, and exercises all seven intervention families, focused purchases and
rival configurations. Fixed examples must exercise a Black Death self-hit with a
safer alternative, a usable leader discount and a model that changes card play.
Timing is excluded from cross-host equality. The local rehearsal executes 220 additional
games across eight small blocks. Replication uses one setup per count and the seven sampling
checks use four players. It never reads unfinished study outcomes and cannot issue
a qualification. Its frozen manifest cannot be promoted to a full run.

## Prepare a full campaign after review

Choose a fresh private `RUN`. Supply a completed pilot and study. The
[packager](freeze.py) verifies inputs, replays the earlier decision from the read-only
ledger and checks the locked selection, report and routes. The original fast policy stays frozen for
the full-inventory replication and controls. The campaign evaluates guarded purchases
and new fits independently. A missing or failed qualification retains Hard.

```sh
python3 -B "$s/freeze.py" "$RUN" --previous "$PREVIOUS" --previous "$DEMO" --pilot "$PILOT" --study "$STUDY" --jdk "$JDK" --evidence "$e"
```

An optional repeated `--lead` takes `bid`, `expansion`, `black-death`, `leader` or
`commodity` as a development priority. The input contains no player data. Keep the
[playtest reports](../../../docs/automata-playtest.md) outside the run. Reproduce a suspected weakness using simulated play.

For Callisto, verify its identity against the trusted SSH host key and expected hostname.
Use the [installer](../callisto/stage.py) and an SSH alias already configured for unattended
access. The manifest lists the frozen code, libraries, model and synthetic evidence.
Local databases, credentials and human feedback stay outside the package.

```sh
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$HOST" hostname
python3 -B scripts/automata_campaign/callisto/stage.py "$RUN" --stage --host "$HOST"
python3 -B -c 'import json,sys; print(json.dumps({"host":sys.argv[1]}))' "$HOST" > "$RUN/remote.json"
```

Skip the three remote commands for a local-only run. Verify the configured hosts before
dispatch. The default worker count is one local plus ten remote when configured.
On a Mac the optional `agent` command writes an uninstalled login job with the chosen counts.

```sh
tool="$RUN/runtime/campaign.py"
python3 -B "$tool" verify
plist=$(python3 -B "$tool" agent --local 8 --remote 10)
plutil -lint "$plist"
```

When authorized to start, use one launch method. For automatic resume on login, install
that job once and load it in the current session. For foreground operation, use
`python3 -B "$tool" run --local 8 --remote 10` instead.

```sh
job="$HOME/Library/LaunchAgents/$(basename "$plist")"
install -m 600 "$plist" "$job"
launchctl bootstrap "gui/$(id -u)" "$job"
```

## What runs automatically

The [schedule](program.py) uses a maximum of 12 million executions in 14 elapsed days.
The clock starts at the first game reservation. Verification is separate. Limits are
ceilings, so early stops and unused capacity are expected. The scheduler does not pad
the experiment to reach those limits.

- Replicate Hard, fast and planned purchases on 39,360 deals with balanced focal seats.
  The replication reports transfer at each player count. All training and selection use
  separate development deals, excluding the Standard draw-three combination. Each block
  includes three to six players, with a separate Hard fallback at each size.
- [Diagnose](diagnosis.py) each whole-game comparison by count. The referee records
  outcome and turn-seven observations for the focal player while the game is running.
  Diagnose discrepancies in first-place share and Chaos, including the exact trigger
  of an elimination and whether an override replaced a safe purchase. Compare common
  setups, recovery, defensive advances, cash and board markers. These extra observations
  cannot enter a decision. No analysis replay or worker request is needed.
- [Compare purchases](purchases.py) on fresh deals. Test a fatal-purchase guard alone
  and the cost and benefit of searching when close to Chaos. Keep the command-name,
  economic, short search, locked-offer and basket controls. Run two rounds of up to
  24,000 paired interventions per count. Sample Hard first and then a policy from the
  first round, with guarded play as fallback. The first choice of sampling emphasis
  uses the learner versus Hard in the controls. The next uses the challenger versus Hard.
  Evidence of danger prioritizes near-Chaos examples. Losses among survivors can prioritize
  market access, income and Holy Indulgence. See the [sampling proportions](../../../docs/automata-campaign.md#how-automatic-diagnosis-changes-the-next-experiment).
  Retain ordinary and late opportunities. Misses remain in the denominator.
- [Fit](fit.py) one shared predictor, a shared predictor with regularized adjustments by
  count, and separate predictors for each count. Use three deterministic bootstrap
  weightings, a 60/20/20 split by deal and a test of a proposed reversal on withheld
  origins. Tune overrides separately by count. Keep the one-move intervention distinct
  from repeated use throughout a game. Test the incremental effect of the new survival
  and economic forecasts by removing each feature group on fresh games.
- Use natural play in all policy comparisons. Preserve the opening, focal seat, seed,
  and rival policies within each pair. Later decisions and draws can diverge. During
  development, a fatal override or a nominal 95% lower bound of at least +2.5 points
  on extra Chaos can veto a candidate against Hard. At least one count must earn a
  one-point gain and a positive adjusted lower bound in the purchase comparison before
  spending on other decisions.
- The first implementation balances sample counts across incumbent, mixed and pressure
  rivals in a 2:1:1 ratio. It ranks revisits by a positive lower bound per measured
  worker CPU second. Each family stops after two consecutive misses or three rounds.
  After bids and expansion, sample the first eligible Black Death decision and one
  of the first three eligible decisions for leaders and commodities. Compare the
  fitted card models individually and together against the selected background.
  Check per-player-count self-hits, unfunded discounts and protection spending
  in the sealed comparison reports.
  The scheduler meters CPU and uses fixed blocks, with no exact CPU percentage quotas.
- Train a bid response to a table of candidate copies. Compare removing each component,
  including reverting just purchases to Hard, under common rivals and confirm the selected combination on fresh games. The dedicated
  counter style stays outside development. The controller replans on the next real offer.
  Leader forecasts add the offered credit to the existing price quote. Other
  affordability forecasts outside Purchase omit unquoted leader discounts.
  Expansion alternatives hold routes fixed and account for available pieces and slots.
- Lock the complete controller and its per-count choices. Independently screen 1,800 pairs per setup. Lock selected IDs
  and balanced sample sizes before any final games. Each selected count receives at least
  60,000 deals per lineup. The focal policy alone changes. Include the cheaper comparator
  for a planned controller against incumbents. The [adjusted evidence rules](evidence.py)
  include a veto unless the excess Chaos upper bound is below +2.5 points for every
  lineup at that count. Open final outcomes only after every final bank is complete.
  Transfer refers to the subset excluded from fitting. No simulated result proves strength
  against human players.

## Observe and recover

Use `python3 -B "$tool" status` after dispatch. The snapshot refreshes every minute during
dispatch and at transitions. Inspect `development.md` and `results/` for sealed blocks.
Each whole-game comparison has a JSON record and a Markdown diagnosis. The development
log records the emphasis used for each purchase fit. After each development block,
`diagnosis.md` links the evidence and reports which controlled changes helped. The final comparisons
are stored in `evaluation.json` and rendered under `results/`. Only the independent
tests decide qualification.
The ledger tracks spend, receipts, retries and available CPU measurements. Worker CPU
covers the JVM game thread. The memory snapshot covers the coordinator. Neither measures
browser latency. The low-disk guard preserves 10 GiB locally and the slot launcher checks
20 GiB on Callisto.

A file named `pause` at the run root stops dispatch and drains current work. Move it aside
to resume. Use the same foreground command or `launchctl kickstart` with the loaded job's
service name. The lock admits a single coordinator. Unfinished attempts stay charged.
Retry only their missing deals on the same seeds. Remote connection losses allow local
progress and a later reconnection. Four failed attempts on a deal, expired time or exhausted
reserves end the run as incomplete. Preserve the database with its WAL, runtime, manifest,
selection, logs and stop markers together. Never edit a frozen controller in place.

The [shared worker transport](../purchase/pilot.py) discards a process that returns a broken
JSON message. It resubmits the same job under a new reservation and counts the retry against
the existing allowance. A second malformed reply on a fresh remote triggers the usual
cooldown and gap recovery. A mismatched seed or invalid game outcome stops the campaign.

After `finished`, check `report.md`. A failed gate leaves an explanation. Only qualifying
results can produce `review.json`, an offline specification with weights, routes and
evidence digests. Browser integration, privacy and latency checks, save compatibility,
rollback and approval are still required before any release.
