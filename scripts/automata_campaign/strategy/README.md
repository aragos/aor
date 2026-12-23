# Requalify the December strategy candidate

The [packager](freeze.py) pins the completed strategy campaign and its controller by SHA-256.
The incumbent uses the released December 19 purchase policy on its eligible setups. The
challenger applies its own fitted purchases to the predecessor's choice. Both arms count
event rebuilds from turn one. Rivals use the same assignment in each arm of a pair.

Reuse the original campaign, purchase pilot and purchase study directories without modifying
them. The default sibling names are `purchase-pilot-20261217` and `purchase-qualification-20261218`.
Use `--pilot` and `--study` to specify other locations. Set `OLD` to the completed strategy
campaign directory, `RUN` to a new private directory, and `JDK` to a JDK 21 home. Run from
a checkout of the target release with the qualification scripts present. The release
modules and model assets must be clean.

```sh
export PATH="$JDK/bin:$PATH"
./gradlew :server:installDist :ai:jsBrowserProductionLibraryDistribution
a=scripts/automata_campaign
python3 -B "$a/arena_parity/current.py" "$OLD"
AOR_FROZEN_STRATEGY="$OLD" python3 -B "$a/strategy/test_qualification.py"
python3 -B "$a/strategy/freeze.py" "$RUN" --campaign "$OLD" --jdk "$JDK"
shasum -a 256 "$RUN/manifest.json"
git rev-parse HEAD
```

Record the manifest digest and release commit separately for the final audit. The old ledger,
private metadata, raw playtests and historical evidence stay local. The new ledger uses
a separate interval of the original campaign's 48-bit seed permutation. Its full interval
avoids every reserved training deal, pilot and purchase stream, and parity fixture.

## Dispatch

For Callisto, check its existing trusted SSH host key and hostname before staging the bundle.
For local-only operation, omit this block.

```sh
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$HOST" hostname
python3 -B "$a/callisto/stage.py" "$RUN" --stage --host "$HOST"
python3 -B -c 'import json,sys; print(json.dumps({"host":sys.argv[1]}))' "$HOST" > "$RUN/remote.json"
```

Verify the 40 matched fixtures on the configured hosts. A different terminal result, command
digest, discussion, intervention count or diagnostic stops verification. For foreground
operation use the following commands.

```sh
tool="$RUN/runtime/campaign.py"
python3 -B "$tool" verify
python3 -B "$tool" run --local 8 --remote 10
```

For automatic restart on macOS, replace the foreground `run` command with the following
after verification. A process lock allows one writer. Use the generated job's label for
`launchctl print` and `launchctl kickstart`.

```sh
plist=$(python3 -B "$tool" agent --local 8 --remote 10)
plutil -lint "$plist"
job="$HOME/Library/LaunchAgents/$(basename "$plist")"
install -m 600 "$plist" "$job"
launchctl bootstrap "gui/$(id -u)" "$job"
```

Inspect `status.json` or run `python3 -B "$tool" status`. Creating `pause` in the run directory
drains in-flight games. Move the marker aside before restarting. Preserve the runtime,
manifest, SQLite database with its WAL, decisions, status and stop markers together.
Resuming retries only missing receipts on their original seeds and charges interrupted
attempts. A lost remote connection leaves local work running. The limits are three
million game executions, one million retries counted in executions, and 14 days from
first dispatch. Stop after four attempts on one deal. A `stopped` marker means incomplete.

## Release evidence

Qualification calls the original campaign's frozen `program.qualify` directly. No policy is
trained or tuned during this comparison. Screen 1,800 paired deals at each of 228 setups.
Freeze selected setups and sample sizes before opening the independent banks. At each
selected player count, allocate at least 60,000 matched deals to each of the incumbent,
adopting, mixed and counter lineups. The same simultaneous win and elimination bounds
from the original evaluation apply. Analyze all four final banks together.

Once `finished` exists, run the [read-only audit](audit.py) with the values recorded at freeze.

```sh
python3 -B "$a/strategy/audit.py" "$RUN" --manifest "$MANIFEST" --release "$RELEASE"
```

The audit reconstructs the selection and win and elimination decisions from the ledger.
Check `report.md` and use only the verified `review.json` routes for table sizes that
qualified. Unselected or failed setups retain their existing Hard assignment. A new
release also requires browser parity, latency, privacy, saved-game and rollback checks.
