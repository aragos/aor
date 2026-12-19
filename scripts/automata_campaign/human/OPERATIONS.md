# Four-player human strategy campaign

The worker uses the European map, modified deck, commodity-only opening, immediate Master Art
discard and ordinary one-card draw. Its release, setup-specific Hard route, compiled challengers,
input hashes, random seed namespace and bank sizes are recorded in the private study.json.
Each local lane plays a matched pair to completion. A terminal receipt is committed once per
strategy, opponent, phase and deal. An interrupted tick can resume the same deals.

## Evidence

The initial export is split by a hash of the whole game ID. Six of its nine matching games
are for development. Each mechanism forks a changed decision per game, preferring the human
seat. The referee compares Hard, challenger and recorded moves from the same state and seed,
then finishes with Hard play. The policies receive the acting seat's information. Unopened
reserved games remain sealed for the next finalist across batches. Once used for evaluation,
a reserved game is retired from later batches.

Each new challenger faces released Hard, copies of itself, and each earlier independently
successful challenger. Only the focal seat changes between arms. Discovery uses 48 fresh deals
per opponent, rotating all four focal seats evenly. A positive paired first-place gain against
each lineup earns 160 new deals per lineup. Retain a strategy as an opponent if the one-sided
95% normal lower bound for its paired gain is positive against every lineup. This is a
research screen across several hypotheses. Results include ties as fractional wins.

Open the reserved games once for the finalist with the strongest worst-matchup replication
bound. Inspect the changed actions and paired continuations. Log agreement comes from one
historical player. The decisive human evidence comes from fresh games.

## Running and reporting

The existing LaunchAgent runs the continuous coordinator. It uses ten local CPU lanes for
full games, with reusable JVMs. On the private Callisto host eight shared leases play full
games and two screen the installed policies for new leads. When those screens finish, the
tournament can claim all ten leases. Historical human replays run locally. Each new study
stages its compiled classes on Callisto and verifies a terminal pair against the local result.
Available local workers continue during a remote interruption. Both machines use the same
frozen Hard opponent and exact rules throughout.

The local and scheduled reports summarize strength against Hard, the most recent closed
finding and the current experiment. Run `python3 -B worker/campaign.py --home . report`
from the active study. Add `--details` for the ledger breakdown. The original delivery
schedule and recipients continue to receive the short version.

## Keeping the queue supplied

The scheduler's private research checkpoint checks the authored queue every five minutes.
When fewer than 14 unused authored ideas remain, it requests a refill toward 24. Candidate
files go in `exploration/challengers` beside the campaign notebook; the feature checkout's
`human/challengers` directory supplies the initial reserve. Each self-contained
`ChallengerName.java` implements `ChallengerPolicy`, has a public zero-argument constructor,
and describes its mechanism in one plain-English Javadoc sentence. Publish a completed file
with an atomic rename. Examine development replays and closed matchups for new mechanisms.
Callisto also proposes policies that improve first-place share in 32 exploratory paired
deals with at least three changed decisions. These leads face the ordinary independent
discovery and replication banks. When supply falls below twelve ideas, the worker can also
combine two policies that changed different kinds of moves in completed games. One must have
gained against Hard and the other against copies of itself. Each combination must earn its
own results on fresh deals. The worker can also isolate an opening, midgame, late-game or action
condition when at least four changed discovery deals inside and outside the condition suggest
different performance. The worker tests each resulting hypothesis on independent deals.
A reproducible failure inside a challenger's decision code retires that candidate and allows
the other experiments to continue. A stalled active bank triggers the scheduler's health check.

A background worker compiles submissions and looks for an actual changed move on four
diagnostic deals. Its receipts are separate from tournament evidence. Corrections to deferred
source files are automatically eligible for another screen. The coordinator selects up to four
screened ideas per batch, mixes authored ideas with Callisto leads, retains independently
replicated opponents, and resumes the next batch directly. Use
`explore.py NOTEBOOK queue` to inspect supply. A successor reuses the frozen private replay
inputs and receives a new seed namespace.

After held-out review, `python3 -B worker/campaign.py --home . playtest --participant CODE`
runs a fresh local human table. Use a stable pseudonym. The human receives their private
view and offered text commands. The referee handles chance and uses the existing Hard
agreement behavior. Each two games for a participant balance challenger and Hard in random
order on the same seat with new deals. The ledger records abandoned starts and completed
first-place shares separately. Review results by participant before proposing a wider run.

## Cutover

Prepare a private run with `campaign.py --home RUN init --paired OLD --release SHA --export FILE`,
then run `parity` and `work --pairs 9` there. Parity compares the entire action and agreement
digests and terminal outcome of the rebuilt referee to the registered release on the chosen setup.
Use `activate.py --home RUN --notebook NOTEBOOK --scheduler SCHEDULER_CHECKOUT` to switch the
existing worker and report routing. Stop the old model-review and release-handoff agents that
target the previous ledger directly. Investigator and prescreen jobs read the routing marker
and idle on this setup. Restart the scheduled worker and verify its new terminal receipts.
The previous routing marker and handoff are saved under `RUN/previous` for rollback.
