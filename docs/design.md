# Application architecture

Pure [engine](engine.md), application authority and presentation are separate. Paths below are
relative to [server/src/main/kotlin/dev/aragos/aor](../server/src/main/kotlin/dev/aragos/aor/).

## Request flow and file map

| Layer | Owner |
| --- | --- |
| Client requests / viewer-safe table | [api.ts](../web/src/api.ts), [GameTable.tsx](../web/src/GameTable.tsx) |
| Transport / identity and access | `Application.kt`, `HostedRoutes.kt` / `Authentication.kt`, `Accounts.kt` |
| Authorization / live engine progression and randomness | `GameService.kt` / `GameDriver.kt` |
| Atomic storage / encoding and replay | `GameStore.kt`, `PostgresGameStore.kt` / `GameDocuments.kt`, `GameLogReplay.kt` |
| Authorized history and activity | `HistoryProjection.kt`, `HistoryEvents.kt`; clients render typed data |

## Stored truth and concurrency

Headers record seat identities, explicit creator and versions. Creation stores resolved options in
revision 1 and automatic setup/outcomes in revision 2. Name/lifecycle are application metadata;
snapshots, readiness and directory status are derived.

Ordinary revisions are **deltas**. History edits retain `replaceFrom` effective entries and replace
the suffix; reconstruct history in revision order. An administrative engine upgrade archives the
exact preceding document and begins a full checkpoint at the existing revision offset, then resumes
deltas. Prior revisions and archives remain immutable.

Public writes check `expectedRevision`. PostgreSQL locks the game row and commits history, metadata,
pending state and directory projections together. Every mutation, including private-only writes,
advances a storage generation; repeatable reads and generation-checked caches keep processes consistent.
File storage permits one writer per directory. Failed writes change neither state nor receipts;
retries must not generate replacement outcomes. `PostgresDatabase.kt` and [Flyway](../server/src/main/resources/db/migration/)
own schema evolution: never edit applied migrations or use schema changes as game-engine upgrades.

Warm SQL state reuse checks generation under the row lock and publishes only after its transaction
commits; enclosing transactions bypass the cache. Restart/eviction replays and validates. Ordinary
SQL writes validate new revisions against the verified prefix and encode row metadata separately
from the revision deltas. Shared immutable histories contain public entry-time audit facts; private
history is projected per reader.
Bounded replay checkpoints discard superseded suffixes and fall back to full replay after eviction.
Static shipping adjacency is keyed by exact map/count; advances, ownership and capacity stay live.

## Identities, privacy and private submissions

Hosted Firebase UIDs map to game-local seat IDs through memberships; creator/admin roles are explicit.
Current handles may change, but recorded names/capital symbols retain entry-time identity. Admins do
not impersonate seats. Anyone can browse hosted games and spectate live or historical positions without an account.
Spectators receive public projections without hands, private choices or edit access. Local games
continue to require a private seat link.
Master Art discards reveal the card identity to all players and spectators, including when replaying
existing histories; automatic hand losses remain private. Apply audiences to outcomes, diagnostics,
plans and historical reads too. Only administrative exports include complete hidden outcomes; public
ETags exclude other players' private writes.

Simultaneous bids/purchases persist outside the log until all seats submit; validate and append the
whole batch atomically in stable player order. During a draw-three-keep-two opening, players can
submit a sealed capital bid after their own return, while others still choose cards. Opening writes
can cross revisions containing only other seats' parallel returns. Pending values have no game
effect and may be replaced or withdrawn. Private writes compare public revision and an opaque owner receipt under the lock;
other owners' private writes do not conflict. Bounded UUID receipts reconcile lost responses without
retaining amounts. [Commands](commands.md) owns API fields and diagnostics.

## Private notes

Each human seat has one plain-text note per game. `GET /api/games/{id}/notes` returns the
authenticated seat’s text and version. `POST` replaces the text (up to 10,000 UTF-16 code units)
when `expectedVersion` matches under the game lock. Clearing the text also advances the version.
Older games start with empty notes at version zero.

Notes live in game metadata and survive rewinds and checkpoints. Saving them leaves the game
revision, polling validators and pending actions unchanged. Snapshots, bot inputs, administrative
game logs and feedback omit them. Full storage backups and checkpoint archives include them.

## Player feedback

A human seat can submit feedback independently of its turn. A report carries the game revision
the player was viewing, their message, their seat-visible history and an optional PNG crop.
The server resolves seat identity and builds the log from recorded game history. Reports belong
to the administrator inbox and remain available after subsequent moves, history edits and game purges.
Submitting and reviewing feedback leave the game revision and pending player actions intact.

The inbox counts unreviewed reports across administrators. Reading or downloading a report
preserves its review status. The transition from zero waiting reports to one records a pending
email delivery with the report write. Delivery uses a lease and a stable provider idempotency key.
The email contains the signed-in inbox link. [Deployment](deployment.md#player-feedback) covers
operator access and mail configuration.

## History and undo

`HistoryEdits.kt` owns suffix edits, `OutcomeIdentity.kt` random-request continuity and
`LinearHistory.kt` prefix rewind. [Commands](commands.md#application-history-commands) owns syntax/API.

| Policy | Scope |
| --- | --- |
| Competitive | Committed actions are final. |
| Regular turn (default) | Own open phase activity, until another player acts or an outcome is recorded. |
| Friendly turn | Active player's phase activity including nested responses; preserve random events/outcomes. |
| Friendly game | Creator: any complete post-setup prefix, even after completion. Others: their open phase activity. |

An activity covers one phase, including interruptions under the outer owner. Setup through capital
selection is protected. Suffix edits can retain others' actions with `@entry`, never invent their
answers. Validate the entire suffix and original logical random requests/outcomes; reject added,
removed, ambiguous or incompatible requests atomically. Historical reads retain the viewer's audience.

### Friendly game

The current policy uses the identifier `linear-game`. The older `friendly-game` identifier
retains its legacy meaning for historical replay.

Rewind retains an exact shorter prefix with no redo/suffix replacement. A unit includes the action,
required outcomes and automatic transitions; simultaneous reveal is indivisible. Targets derive
from replay boundaries, not activity rows/revisions. Check permission at the live position;
cancelled/abandoned games cannot rewind. Metadata, membership and lifecycle remain outside the prefix.
Rewind consumes no randomness: subsequent live rolls/selections are fresh, draws follow the restored
deck and only a re-requested removed shuffle gets a fresh permutation. Retained outcomes stay fixed;
players retain discarded knowledge.

Publish an attributed `undo N` revision (`replaceFrom=N`, empty suffix). Revisions increase and removed
entry identities are never reused. Under the same lock, clear submissions/rotate receipts,
disarm plans/rotate versions (only the undoing player’s plans when turn and phase are unchanged),
expire out-of-scope work and invalidate previews. In-scope saved actions may remain unarmed drafts; execution receipts remain facts. Workers must not recreate undone play;
stale/uncertain requests reconcile before new explicit confirmation.

`LinearGameMigration.kt` converts the legacy `friendly-game` policy with an archived, audited zero-entry
revision, preserving chain, identities, outcomes, prompts, secrets, receipts and valid plan authority.
Validate old edits under their revision-time policy. Conversion alone does not clear/disarm work.
Migration is atomic, resumable and idempotent for restored/imported games too. All readers must support
both policies first; rollback needs compatible code or a restore that loses later play. Deployed
continuity remains a separate [operational check](follow-ups.md).

## Private plans

`ActivityPlans.kt` owns saved Purchase/Buy Card plans; core `ActivityPlanning.kt` owns viewer-safe
simulation. Canonical commands bind intended decisions. Saving reserves nothing and never executes;
explicit authorization binds the saved version to exact previewed consequences, including offline.
Writes check public revision/owner version; arming also checks preview token. Execution/cancellation
serialize under the lock. Disarm/delete tolerate public appends with an unchanged owner receipt;
editing an armed plan requires confirmed disarm. A durable worker scans armed-plan metadata at startup/
every five seconds, decoding only recovery candidates; unrelated legacy files produce no recovery
warnings. Reads/replay never execute.

Validate a whole deterministic segment, then atomically append owner-authored command revisions and
progress. Stop at missing answers, authority outcomes or the activity boundary. Draws resolve normally
and disarm the suffix; changed consequences pause without substituting commands. Manual actions
cancel owner authorization, except answering Renaissance before the planned activity. Its pending
authorization survives any Renaissance answer and still checks consequences before execution. Edits disarm,
phase completion expires, and inactive games cannot execute.
Failed writes consume no progress.

## Table agreements

Agreements are public table talk in every supported game. Players choose whether to participate.
Only the ordinary Play Cards phase admits proposals and responses, from its opening through the
last player's entire round, including interruptions. Playing a card leaves the window open.
A seat that has finished its round can read the discussion and answer a counteroffer to its
own payout proposal. At phase end the record remains available for inspection, and invitations
and reminders cease. Final Card Play has its own timing.

- **Payout favor.** The proposer names a recipient and the size of the payout they can offer.
  The recipient declines or names the payout they can offer the proposer in return. For example,
  Venice offers Genoa a high payout and Genoa offers Venice a medium payout. Both players
  are recorded as agreed only when Venice accepts those terms. Either player's decline ends
  that negotiation. Both bands use the scale frozen with the original proposal. Players choose
  their bands freely. The table can infer a commodity from public holdings, and ordinary play
  still pays everyone eligible.
- **Coordinated attack.** Name any active opponent and ask for one or two additional volunteers
  to direct hostile player-targeted events against them. Everyone, including the target, can see
  the invitation. The proposer counts as the first signatory. The proposal records an agreement
  once the requested number of additional seats have signed. An event's eventual outcome has
  no bearing on that record.

The size of a payout is relative to the current table. Compare the positive payouts that each
commodity would give each seat, with one observation per seat and commodity. Split the ranked
amounts into thirds, assigning equal amounts together at their midpoint rank. Each band runs
from its lowest to its highest observed payout, inclusive. A single amount stands alone and
a band with no positive payouts shows no range. New proposals use the current public table.
Both sides of an offer keep its original ranges even when payouts change. Older offers saved
with thresholds alone retain their original dollar boundaries and open-ended high band.

During each Play Cards window a player can offer one payout to **each** eligible opponent
and separately propose one coordinated attack per distinct target. Replying to an offer uses
none of the recipient's proposal slots. The full exchange, including both payout sizes and the
sender's final decision, is public. A conditional attack signatory can withdraw before quorum.
**Always decline agreement offers** is a private seat preference. It publicly declines
outstanding invitations and counteroffers the seat can
answer and future invitations, including while offline.

Store negotiation alongside the game, separately from the engine command log. Agreement writes
must preserve gameplay revisions, sealed submissions, prepared moves and random outcomes. A
recorded agreement means only that its participants assented. The service never checks hands to
prove a claim, tracks performance, or rewards or penalizes a participant. Human players retain
all ordinary card choices. Rewinds and history replacements start a fresh negotiation window.
The earlier discussion stays visible. Reloading a save restores the public record and personal
preferences. Older saves without agreement data start with an empty discussion. Previously
accepted one-step payout deals retain their original terms, including an unspecified positive
return payout. Outstanding unanswered offers use the counteroffer flow. Historical views show
the public discussion through the selected revision and omit the seat's current personal preference.

Automata use their own possible card plays, the quoted payout band, turn order, public scores
and outstanding promises to decide whether to propose or sign. Each bot takes on one live plan
at a time. For a favor it weighs its own and its rivals' payouts, quotes a return band from its
own possible card plays, and considers the proposed exchange before accepting. For an attack it considers
opponents whose score is at least its own. Humans can name any active opponent.

The creator’s browser negotiates for every eligible bot throughout ordinary Play Cards. A change
in the discussion wakes the runner even if the current player hasn’t played a card or passed.
The first time a bot would play ahead of a human in that window, it waits for the creator to
let play proceed. This gives the table time to initiate offers even when the bots have proposed
nothing. Bots keep negotiating while they wait. A new invitation or counteroffer that needs a
human reply gives the table another opportunity to negotiate before bot play continues.
The creator’s own **Always decline** preference skips the wait when no other human remains.
Permission to proceed is local to the running table and discussion window. Reloading or taking over
in another tab can prompt the creator again.

Once the required players agree, a matching legal card takes precedence over the bot's ordinary
card choice. After a reload the bot consults its public plays since quorum or its own signature,
whichever came later. If the round ends or immunity makes the play impossible, ordinary play
continues. The service exposes public card history and seat-private options to the leased browser
runner. It never annotates an agreement with an execution result.

## Automated seats

New local and hosted games can include Hard automated seats in their 3–6 seats. Only humans
receive memberships or private links. Archives and checkpoints preserve controllers and pending
decisions. Each new seat records its versioned policy in the game document.

The [browser runner](../web/src/ai/botRunner.ts) runs decisions in a worker while the creator
has the game open. The server supplies one automated seat's own observation, public information
and authoritative quotes. The worker loads the recorded policy and chooses a canonical command.
The server validates and records it and supplies actual randomness. Each command response can
carry the next automated decision. During consecutive moves the runner limits full table refreshes
to once per second and refreshes immediately when it reaches a human decision, pauses or finishes.
Writes atomically check lease epoch, revision, decision and private-submission version. UUID/hash
receipts reconcile retries. Sealed amounts stay private from the other humans until ordinary reveal.
The creator can inspect the automated seats' inputs and alter their commands.

Only the creator claims, pauses, resumes or takes over the 30-second lease. Regular-turn undo and
edits retain the runner and its pause state. Other edits and rewinds pause bots and rotate the
epoch until explicit resume. Completion and closure stop bots. When every human seat enters Chaos
in an unfinished game with automated seats, the server records abandonment with the triggering
play and revokes the bot lease. Older active saves in this state close on the next bot write, before
any further bot command can commit. Creator-requested abandonment records separate bot consent.
Each human still consents to these requests.

The creator can opt into phase pauses during setup or in Game options. The server pauses the
runner when an automated seat finishes its own phase activity containing a decision in public
Activity. A shared sealed batch counts once, on reveal. Urban Ascendancy card purchases, passes
omitted from Activity, turn-order tie choices, and automatic outcomes do not trigger a pause.
Activity offers Resume for phase reviews and explicit pauses, including after rewinds.
A successful human game command or turning the setting off also releases a review pause. During
an automatic review in ordinary Play Cards, the creator can hold a lease for agreements alone.
The review still blocks game commands from automated seats. Resume or a human game command
invalidates the agreement-only lease. Manual and history-edit pauses also stop negotiation and
require explicit resume. The setting and pause survive reload. Older saves
can omit the reviewed seat, and games without this setting default to continuous play. When a qualifying
activity hands off to pending authority outcomes in the next turn phase, its revision commits the
action and holds those outcomes. Resume appends the outcomes in a new authority revision. This
keeps expansion bonus draws and analogous next-phase draws or rolls out of Activity until resume.

[The worker](../web/src/ai/botWorker.ts) selects one hashed, immutable checkpoint model by
policy version and player count. New three-player Hard seats use the qualified Genoa opening.
New four-player Hard seats use the qualified paid Patronage guard and combined attack targeting.
Five-player tables use the leader-timing checkpoint and six-player tables use the December 1
expansion checkpoint. New games use the December 7 bid rule in 52 four-player and 35
six-player [qualified setups](../server/src/main/resources/automata/market-bids-2026-12-07.json).
It can adjust a sealed token bid to
fund a more valuable set of expansion markets. The route checks
the seat count, map, opening draw, deck modification, initial-card filter and Master Art discard
timing. The server checks the effective setup
again at each token purchase so history edits to a December 7 game use the appropriate bid.
Saved seats retain their recorded controller and receive initiative and finish quotes. Each worker
downloads one model per applicable version and player count. HTTP caching reuses each immutable
asset URL.
Startup, setup, human-only games and read-only visits do not initialize the worker or fetch the
models. Replays use recorded commands and outcomes. Keep older policy files available while
saved games reference them. [Training](contributing.md#opponent-training) runs independently of
production storage.

The December 19 controller adds the frozen [purchase evaluator](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/QualifiedPurchasePolicy.kt)
in [39 three-player and 44 four-player setups](../server/src/main/resources/automata/advance-purchases-2026-12-19.json).
It preserves existing opening, Patronage, attack and applicable market-bid behavior. The server
uses the acting seat's current offers and projections to map the worker's choice to a legal
alternative with a positive predicted gain. Patronage commands and ties keep Hard's choice.
After a history edit the server checks the effective setup again before applying an adjustment.
Other setups keep their existing route. Research runs with a frozen earlier opponent still
measure that opponent. Verify equivalence or compare afresh before adopting a later candidate.

The December 23 [strategy controller](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/StrategyPolicy.kt)
adjusts token bids and advance purchases at three through six seats, plus commodity timing at
three seats. The [selection](../server/src/main/resources/automata/strategy-2026-12-23.json)
applies to ordinary new games that count event rebuilds. The worker uses its existing checkpoint.
The server composes the strategy with any applicable market bid and replaces the December 19
purchase evaluator. It uses the acting seat’s offers, current projections and publicly revealed
discards. An agreed card play takes precedence. Threshold ties keep the predecessor’s choice.
A strategy seat outside the selection after a history edit falls back to the earlier Hard
controller for those settings. Existing seats and both opt-in purchase study arms keep their
recorded behavior.

### Optional playtesting

Only the sole human in an eligible new game can opt in. Every automated seat in that game
gets the same version. The first assignment is random. Subsequent independent hosted enrollments
alternate from the account's latest participating game, including unfinished games. Local links
have no cross-game account. After a completed or abandoned game, the creator can rate difficulty
and optionally comment, or skip. Either action reveals the assignment and enables one explicitly
requested, opposite-version rematch with fresh randomness and credentials. Retries open that
same successor. The creator must still have permission to start games.

The interface hides the assignment during play. This is a courtesy blind comparison because
the creator controls the browser that runs the bots and can inspect their inputs. Enrollment,
aggregate client-reported decision time and the revision-bound response live outside replay.
Responses stay out of player views, logs and feedback attachments. Withdrawal clears current
study metadata without changing the game's controller or history. Historical backups may retain
earlier records. [Admin results](deployment.md#game-operations-and-programmatic-access) link
rematches and distinguish abandonment, edited histories and skipped responses. Keep private
reports and identifiers out of training and off research hosts.

## Lifecycle and activity

`GameOperations.kt` defines the lifecycle statuses. `GameAbandonment.kt` handles player consent
and automatic abandonment.
Proposing agrees; every seat (including Chaos/offline) must agree to the same request while play
continues. Decline, withdrawal, edits, policy upgrades, closure and completion expire obsolete consent.
Unanimity atomically abandons without scoring/private revelation, clears submissions, rotates receipts
and disarms plans. UUID receipts reconcile retries, including archived checkpoints.

Public statistics sample authoritative scores, advance counts, cash and misery at the start of each
turn and at completion during the existing effective-history replay. They require no new stored data
and exclude discarded rewind suffixes.

Activity preserves entry-time facts/identities as history grows; only explicit edits replace affected
entries. Separate direct-action and automatic-phase receipts, even when resource changes cancel.
