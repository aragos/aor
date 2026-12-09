# Agent strategy research

The offline referee runs the production engine. An agent receives its own hand, public board,
legal choices, the last 40 seat-visible replay entries, and its own saved plan. It may submit
any legal text command, including an amount outside the suggested list. Released Hard seats
use the production decision projection and browser selector. The study records the released
controller version and asset digest for the game and carries them into rematches.

## Play and inspect

Run from the research checkout with JDK 21+, Node 26, Python 3.9+ with a time zone database,
and a signed-in Codex CLI for model seats. Build the two local executables once.

```sh
./gradlew :server:installDist :ai:jsBrowserProductionLibraryDistribution
study_db="$PWD/.aor-training/strategy-lab/campaign.sqlite3"
python3 -m scripts.strategy_lab --db "$study_db" new example --players 4 --option map=standard
python3 -m scripts.strategy_lab --db "$study_db" status example
python3 -m scripts.strategy_lab --db "$study_db" view example p1
```

Use the cursor returned by the view for `move GAME CURSOR SEAT COMMAND --plan TEXT`.
The cursor counts committed canonical entries. Each position stores only the new entries,
including actual authority outcomes. Open bids stay private and durable until all required
seats have answered against the same pre-reveal board. A stale or conflicting write is
rejected. Resubmitting the same answer and plan returns the current position.

`fork SOURCE CURSOR NAME` copies a committed position and earlier seat memory. The rematch
starts before any sealed answers at that position. Its chance source is keyed by the private
game seed and the current entry count. Divergent plays can request different future outcomes.
`import-prefix NAME FILE --id GAME_ID --entries N` copies an exact engine-decision prefix
from a local exported game or bundle. It retains historical rule activation and anonymizes seats.
Choose a boundary after any pending authority work and sealed reveal. The source is read-only.
Use `view --full` for the full seat catalog and forecasts.

## Run the research loop

```sh
python3 -m scripts.strategy_lab --db "$study_db" work --steps 12
python3 -m scripts.strategy_lab --db "$study_db" notebook
python3 -m scripts.strategy_lab --db "$study_db" report --live
```

The worker resumes numbered campaign tables. It rotates the model seats within each table
size and plays each size on both maps with both opening draw options. Two reasoning seats
play among released opponents, and the three-player table uses only agents.
Each Codex decision starts in an empty directory with only the seat packet, public rules
and its brief. The coordinator rejects replies that used tools. Own plans persist per seat.
A completed game's reviewer can see the saved decisions and outcome. It nominates a turning
point for a rematch. The designated seat receives its own earlier choice, and rival seats
retain their own histories. A rematch review compares the actual choices and final standings
with the original and updates the same notebook topic. Independent later deals draw on the
most recent assessment of each topic.
Use `brief GAME SEAT INSTRUCTION` to steer a seat's next requested decision.
Use `note --help` to record a hypothesis, counter, evidence, next test or a refutation.
Repeated entries for a topic retain its evidence history.

The private database owns games, model choices, plans, findings and report receipts. A worker
lock serializes batches. Each accepted move commits independently. Model failures back off
and resume from the last accepted decision. Keep the research checkout and database available
across runs. Results from a game and its rematch are discovery evidence. Qualify a candidate
against released Hard on independent deals and opponent mixes before following the project's
[release procedure](deployment.md).

## Join a running investigation

Open the project in a new local agent session with access to the same Mac. Read the campaign's
private `HANDOFF.md` beside its database for the checkout, the exact database path, and the
research objective. Use `report --live` and `notebook` with that database, then `status` or
`brief` to inspect or steer the current table. Save continuing feedback in the notebook or
seat brief so other sessions and the scheduled researcher can act on it. The LaunchAgent owns
game execution independently of the interactive sessions.

## Deliver reports

The reporter computes 9 a.m. and 9 p.m. windows in `America/New_York`. It stores each digest
before queuing it in the selected local Codex thread. Sleeping through a window delays
delivery until the Mac is awake and logged in. A busy thread retains its queued receipt.
The reporter checks again without adding a second copy. A queue receipt confirms acceptance.
The client controls when it displays the message. Replies enter the same research conversation.

Prepare the two macOS LaunchAgents for the intended database and thread.

```sh
python3 -m scripts.strategy_lab.schedule prepare --db "$study_db" \
  --thread "$CODEX_THREAD_ID" --output "$PWD/.aor-training/strategy-lab/launch"
```

Install the generated plists in the user's `~/Library/LaunchAgents` and bootstrap each in
that user's GUI domain. The worker takes 12 steps per invocation and the reporter checks its
outbox every five minutes as well as at the two scheduled times. Each has its own log beside
the database. To pause, boot out the corresponding job with `launchctl bootout` and its
`gui/<uid>/dev.aragos.aor.agent-strategy-worker` or
`gui/<uid>/dev.aragos.aor.agent-strategy-reports` service target. Bootstrapping the same
plist resumes from the database. Keep the plists out of `LaunchAgents` to stop future login starts.

### Email

Each email gives the takeaway from the research, the evidence against released Hard, and one
experiment worth running next. The standings count each completed original deal with both research
and Hard seats once. Shared first places are identified. Record held-out results under a notebook
topic naming the candidate and released Hard so later emails can report the evidence for that
candidate even after the campaign moves on to a different question.

To route reports to one email recipient, connect Gmail with a send action in the Codex account
used by the Mac scheduler. Configure the recipient and prepare its separate email LaunchAgent.

```sh
python3 -m scripts.strategy_lab.schedule configure-email --db "$study_db" \
  --to "$report_recipient" --output "$study_db.launch"
python3 -m scripts.strategy_lab.schedule email-status --db "$study_db"
```

Install and bootstrap `dev.aragos.aor.agent-strategy-email.plist` from that output directory
in the same GUI domain. The first email contains the most recently closed reporting window.
The scheduler records a Gmail message ID after acceptance. The chat schedule continues until
the first confirmed send. Subsequent research checkpoints run independently on the Mac and
save their results in `checkpoints/` beside the database. Any local project session can read them.

The email service retries missing connections and catches up after sleep. If a send has an
ambiguous outcome, it checks Sent for that report's unique reference before recording delivery.
Use the local agent session for feedback and playtesting questions.
