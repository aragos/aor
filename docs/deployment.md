# Deployment and operation

Production is a Render Docker service, PostgreSQL 18 and Firebase email/password or Google auth.
[render.yaml](../render.yaml), [Dockerfile](../Dockerfile), [CI](../.github/workflows/checks.yml) and
[deployment/](../deployment/) own exact settings; [follow-ups](follow-ups.md) tracks provider checks.

## Configure hosting

1. Register Firebase web app; enable Email/Password and Google, support email, enumeration protection
   and a 12-character minimum password policy. Configure verification/reset templates. Play requires
   verified email and a unique registered handle. Limit the public web API key to
   `identitytoolkit.googleapis.com` and `securetoken.googleapis.com`; the administration CLI also
   uses it, so browser-referrer restrictions would need a separate CLI key.
   The lobby at `/` and `/play` describes the app without JavaScript. Visitors with JavaScript can
   browse and spectate hosted games without signing in. The lobby links to `/privacy.html`. Keep its
   contact address and data practices current, and use that same URL in Google Auth Platform →
   Branding → Privacy policy. Set the app name to **AoR online**, supply the homepage URL, then
   verify and publish branding ([Google's requirements](https://support.google.com/cloud/answer/15549049)).
2. Supply a dedicated `roles/firebaseauth.viewer` service-account JSON as Render secret file
   `/etc/secrets/firebase-admin.json` for application-default token/revocation checks; never commit it.
3. Connect Blueprint to `release`, enable Auto Sync and **After CI Checks Pass** auto-deploy. Co-locate
   app/database; provide Firebase project/API key. Confirm actual plans, costs, storage and recovery
   retention against [scope](requirements.md). Keep internal database access, no public IP allowlist.
4. Verify the initial admin's Firebase account, put its UID in `AOR_ADMIN_UIDS`, authorize Render/custom
   domains in Firebase and register the handle. Approve organizers in Player creation permissions.
5. Add a Render custom domain/CNAME in Squarespace if desired, retaining website/mail records. Render
   supplies TLS. Test actual sign-in, verification/reset, privacy, restart persistence and recovery;
   monitor CPU, memory, database size/connections, traffic and billing.

| Runtime variable | Meaning/default |
| --- | --- |
| `AOR_AUTH_MODE` | Image: `firebase`; development: `local` |
| `AOR_FIREBASE_PROJECT_ID` / `AOR_FIREBASE_WEB_API_KEY` | Required auth project / public web config |
| `GOOGLE_APPLICATION_CREDENTIALS` | `/etc/secrets/firebase-admin.json` |
| `AOR_ADMIN_UIDS` | Exact stable UIDs; empty grants no admin |
| `AOR_FEEDBACK_RESEND_API_KEY` | Server-side Resend sending key for feedback notifications |
| `AOR_FEEDBACK_EMAIL_FROM` / `AOR_FEEDBACK_EMAIL_TO` | Verified sender address / administrator mailbox |
| `AOR_PUBLIC_ORIGIN` | HTTPS origin for inbox links, defaults to `RENDER_EXTERNAL_URL` |
| `AOR_STRATEGY_POLICY` | Defaults to `true`. Set `false` and restart to return new ordinary games to the preceding Hard routes. Existing games retain the recorded version. |
| `AOR_PURCHASE_POLICY` | Defaults to `true`. Set `false` to stop new December 19 assignments and enrollment. The strategy switch is independent. |
| `AOR_GAME_CREATION_POLICY` | `approved` (default) or `registered` |
| `AOR_STORAGE` | Image: `postgres`; local: inferred from database URL, else `file` |
| `AOR_DATABASE_URL` / `DATABASE_URL` | Secret PostgreSQL URL; first takes precedence |
| `AOR_DATABASE_TLS` | `verify-full`; Blueprint: `require` for Render internal certificates; `disable` only on loopback |
| `AOR_DATABASE_SCHEMA` / `AOR_DATABASE_POOL_SIZE` | `aor` (lowercase SQL identifier, ≤63 chars) / 4 connections (1–20) |
| `AOR_DATA_DIR` / `AOR_WEB_DIR` | File backend: `.aor-data` / image assets: `/app/web` |
| `AOR_HTTP_HOST` / `PORT`, `AOR_HTTP_PORT` | Image: `0.0.0.0` / Render port; explicit application port wins |

Startup applies Flyway before traffic; `/api/health` checks SQL and answers 503 within two seconds
when the database is unreachable, inside Render's five-second health check limit. The image runs
UID 10001 with 256 MB heap/bounded direct memory and no writable application volume. Database URLs allow only `sslmode`/
`sslrootcert`; TLS defaults to hostname verification/JVM trust, with an optional provider CA file.

## Release and maintenance

[AGENTS.md](../AGENTS.md#verification-and-release) owns promotion and live verification. A merge to
`main` alone does not deploy. CI runs source tests/catalogs/browser checks and production-container
build/SQL smoke in parallel; `verify` requires both. The container covers web typecheck/bundling.
Push checks run on `main`; promotion to `release` reuses that exact commit's successful checks.
Pull requests and scheduled/manual release verification still run.
Both `main` and `release` require the GitHub Actions `verify` check, including for administrators;
force pushes and deletion are blocked. `main` requires a pull request with resolved conversations.
As a single-maintainer repository it does not require an independent approval. `release` permits
fast-forward promotion of an already verified commit without a separate pull request.

[Dependabot](../.github/dependabot.yml) and [dependency graph](../.github/workflows/dependency-graph.yml)
own dependency monitoring; Kotlin/JS tooling has a separate `kotlin-js-store/yarn.lock`.
GitHub secret scanning and push protection are enabled. CodeQL default setup scans Actions, Java/Kotlin,
JavaScript/TypeScript and Python with the extended query suite. Workflow actions are pinned to commit
SHAs and checkout credentials are not persisted.
[Patch auto-merge](../.github/workflows/patch-updates.yml) needs `AUTO_MERGE_PATCHES=true`,
`DEPENDENCY_MERGE_TOKEN`, GitHub auto-merge and classic protection requiring `verify`. Scope the bot token
to contents/PR write and protection read; review major/minor updates.
Weekly/manual runtime refresh needs `RENDER_API_KEY` and `RENDER_SERVICE_ID`: it verifies selected
`release` and rebuilds that exact commit with cleared cache only if the branch has not moved.
Push/PR runs do not refresh. Missing credentials disable refresh; monitor failures and rotate secrets.

Never edit applied [Flyway migrations](../server/src/main/resources/db/migration/). New schemas must
support overlapping old instances or require a maintenance cutover; schema updates cannot change rules.

Rules v5 startup archives current-format rules v4 saves and enables pre-draw Renaissance from the
turn after the latest recorded turn, including removed history (turn 1 for setup saves).
Historical draws and the current turn retain their original timing until the persisted activation
turn; see [engine replay](engine.md#replay-and-identity).
Use a maintenance cutover when an older instance could still write: v4-only readers cannot load the
upgraded header. Rollbacks require a v5-compatible reader or restoration of the complete preceding
archive.

Automatic Chaos ordering archives existing saves and starts at the first turn without a recorded
token reveal. Recorded reveals, including any pending tie decisions, retain their original rules.
The upgrade checkpoint requires a compatible reader.

Parallel opening returns are recorded in new game headers. Existing games replay their recorded
opening deal. A rollback after starting a parallel opening requires a reader that understands the
new header flag and deal sequence.

Before players save [private notes](design.md#private-notes), drain older game writers.
Older versions discard the notes field when rewriting game metadata. Rollbacks must preserve
that field, including its per-seat versions.

## Import file storage

Stop the format-7 file server, privately copy its complete directory, configure SQL secrets and run:

```sh
./gradlew :server:importFileStorage -PstorageImport=/absolute/path/to/stopped-data
```

The target schema must be empty. [StorageImport.kt](../server/src/main/kotlin/dev/aragos/aor/StorageImport.kt)
imports all repositories/exact archives in one transaction without changing the source. Retain the
Firebase project for UID continuity. Private-link games keep credentials, require local mode and gain
no memberships. Unsupported active versions require an explicit upgrade first. Verify counts, private
views and archives before traffic; keep the source stopped once SQL accepts moves.

## Game operations and programmatic access

[HostedRoutes.kt](../server/src/main/kotlin/dev/aragos/aor/HostedRoutes.kt) owns hosted routes;
[GameAdministration.kt](../server/src/main/kotlin/dev/aragos/aor/GameAdministration.kt) validates log
changes. Authenticate with `Authorization: Bearer <Firebase ID token>`. Admins cannot impersonate seats;
log exports include authoritative secrets.

| Admin endpoint | Contract |
| --- | --- |
| `GET /api/admin/games?status=all&limit=50&after=…` | Games/status/revision, UUID cursor |
| `GET /api/admin/players` | Directory/effective creation permissions |
| `POST /api/admin/players/{uid}/creation` | `{"allowed":true}` grants/revokes creation |
| `GET /api/admin/playtests?limit=20&after=…` | Current opt-ins, outcomes, controller versions, timing totals and private surveys |
| `GET /api/admin/logs?limit=20&after=…` | Effective logs, headers, audit and automated seat assignments |
| `GET /api/admin/games/{id}/log[?archive=<name>]` | Current log/archive list or preceding archive |
| `POST /api/admin/games/{id}/log` | `expectedRevision`, complete `entries`, optional `dryRun:true` |
| `POST /api/admin/games/{id}/status` | `expectedRevision`, `action:"cancel"` or `"abandon"`; retain history/read access |
| `POST /api/admin/games/{id}/purge` | `expectedRevision`; remove game/archives, retain audit receipt |

On the Administration tab, set **Created from** or **Through** to limit the download by game
creation date. Each date includes the whole UTC day. Leave both empty to export all games.
Exports include every status regardless of the directory filter. The same options are
`--created-from` and `--created-through` on the CLI, or `createdFrom` and `createdThrough` on
`GET /api/admin/logs`. Use `YYYY-MM-DD` and keep the same bounds on every cursor page.
Each log includes `createdAt` in Unix milliseconds. Historical documents with no creation time
have a null timestamp and appear only in unfiltered downloads.

Each private log includes a `bots` object keyed by the player IDs in `header.players`. For example,
`"bots":{"p3":{"difficulty":"HARD","policyVersion":"aor-hard-2026-12-19-1"}}` identifies the
controller assigned to seat three. The browser and command-line exports use the saved assignment
from the requested game or archive, including during a blinded playtest. Rules and history edits
can affect which adjustments apply at a decision. The assignment alone cannot establish that
a particular command came from the worker or that a player enrolled in a study. Logs omit
credentials, bot seeds, runner state and playtest responses.

An empty `bots` object means the save has no automated seats. Older exports lacking the field
give no information about automation. Download the game again to retrieve the saved assignments.

[scripts/game-admin.py](../scripts/game-admin.py) provides login/export/validate/apply/purge; use
`--help` and subcommand help. It avoids shell passwords, writes 0600 without overwriting and stores
no passwords/refresh tokens. Use HTTPS. Tokens last about an hour; automation may use `AOR_ADMIN_TOKEN`.

```sh
python3 scripts/game-admin.py --url https://play.example.com --token-file /tmp/aor.admin-token.json login --email admin@example.com
python3 scripts/game-admin.py --url https://play.example.com --token-file /tmp/aor.admin-token.json export --include-archives --output /tmp/aor-games.json
./gradlew :server:verifyGameLogs -PgameLogs=/tmp/aor-games.json
```

For [automata playtests](design.md#optional-playtesting), use the same admin login with
`playtests --output /tmp/aor-playtests.json`. Treat the export as private. It includes game
IDs for separate authorized review, omits seat credentials and game logs, and never feeds
the training workers. Times are milliseconds. Compare finished games separately from
abandonments and report both. Worker times are browser measurements excluding network waits.
Use the assignment switch above for rollback. Once new games exist, keep a server and client
that understand the December 19 controller and optional study fields in version 7 saves.

## Player feedback

In the hosted lobby, **Feedback** shows how many reports are waiting across all administrators.
The inbox opens directly at `/play?feedback=1` after sign-in. **Download ZIP** exports one
report with `report.md`, `game-log.json` and, when attached, `selected-area.png`. **Mark reviewed**
removes the report from the waiting count and keeps it available to download.

To enable email, configure the Resend sending key, sender, recipient and public origin above and
restart the server. Resend must authorize the sender. The first report in an empty waiting queue
schedules one email linking to the inbox. Additional reports accumulate under the same notification
until the last waiting report is reviewed. Clearing the queue cancels any unsent notification.
Failed deliveries retry in the background. After a lost acknowledgement, Resend deduplicates
retries for 24 hours. [Resend idempotency keys](https://resend.com/docs/dashboard/emails/idempotency-keys)

The inbox works independently of email configuration and availability and refreshes every 30 seconds.

For a local private-link installation, the operator can access the file-backed inbox with the
server stopped. Pass its data directory and the report ID from the listing.

```sh
./gradlew :server:localFeedback --args="/path/to/data list"
./gradlew :server:localFeedback --args="/path/to/data export REPORT_ID /private/path/report.zip"
./gradlew :server:localFeedback --args="/path/to/data review REPORT_ID"
```

Back up the complete data directory or PostgreSQL database to retain feedback, attachments, review
status and pending email delivery. Keep a restored copy's email delivery disabled while the
original installation is serving traffic.

## Saved-game compatibility

[Game.kt](../core/src/commonMain/kotlin/dev/aragos/aor/Game.kt) owns the current rules/data versions;
[CatalogVersion.kt](../core/src/commonMain/kotlin/dev/aragos/aor/CatalogVersion.kt) owns supported
historical catalogs. Ordinary play decodes file format **7** only. Recorded catalogs retain their
topology/matching drawings; unknown combinations never substitute current geometry. Header edits are
not migrations. [AGENTS.md](../AGENTS.md#invariants) owns preservation requirements;
[Friendly game policy conversion](design.md#friendly-game) has its separate private-state-preserving contract.
Retired format-6 conversion endpoints/legacy decoders are unavailable; already-upgraded files retain
audit revisions/exact archives. Unsupported files remain admin-exportable.

The [expansion bonus correction](engine.md#replay-and-identity) checkpoints active, unfinished
games at startup. Keep older writers offline after cutover. They cannot replay the new upgrade
revision or reliably reproduce draws in newly created games.

1. Before an engine change, retain a complete private backup, export logs and run `:server:verifyGameLogs`
   with the proposed engine. It replays all active logs without writes/live randomness.
2. A syntax/rules/catalog upgrade needs an implemented, tested event mapping. Preserve every `!` outcome
   exactly/in order, bound to its original logical request. Reject unprovable source continuity; replay
   must finish without a pending authority request or incomplete simultaneous transaction.
3. With the corresponding engine deployed, validate/apply canonical replacement entries against the
   current revision:

   ```sh
   python3 scripts/game-admin.py --url https://play.example.com --token-file /tmp/aor.admin-token.json validate GAME_ID --revision 42 --file /tmp/replacement.json
   python3 scripts/game-admin.py --url https://play.example.com --token-file /tmp/aor.admin-token.json apply GAME_ID --revision 42 --file /tmp/replacement.json
   ```

4. Publication checkpoints at revision 43 and archives the complete predecessor under revision/content
   SHA-256; subsequent revisions are deltas/scoped suffixes. Preserve name, credentials/memberships,
   creation time, lifecycle and undo policy; clear unrevealed submissions for resubmission. Attribute
   admin/time/action. Failed replay/write changes nothing. Inspect pre-checkpoint history through exact
   archives, not a mismatched engine. This replacement operation does not replace the required upgrade
   implementation/preservation tests.

Rules-2/3 Renaissance histories may contain removed windows; reject unproved upgrades. Finish with a
matching engine or implement a validated mapping, rather than changing the header.

## Recovery and deletion

Cancellation/abandonment retain history. `game-admin.py … purge GAME_ID --revision 43` deletes game,
revisions, memberships and archives atomically, retaining a committed audit receipt; stale/failed
purge changes nothing. Imported file-backend `REQUESTED` receipts do not prove completion. PostgreSQL
vacuum reuses space but does not shrink provisioned disk/billing.

Keep encrypted complete logical backups (`pg_dump`/provider exports) alongside managed point-in-time
recovery: whole schema, accounts, permissions, archives, receipts and pending secrets. Game-log exports
alone are insufficient. Retain the same Firebase project and deployment secrets. Restore to a separate
database, validate, stop writes and repoint; never allow both databases to accept play. Temporarily
allow a trusted IP if external backup tools need access. Test recovery before launch and set retention
beyond the provider window as needed. Restore loses subsequent moves; [follow-ups](follow-ups.md) tracks
actual hosted recovery/identity verification.
