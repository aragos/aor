# Strategy campaign email

This helper runs alongside one [offline strategy campaign](../strategy/README.md). It reads
the published status and completed reports. It never edits the experiment, queries the
game ledger, makes policy decisions or deploys a release. Recipients and delivery records
stay on the Mac, outside the frozen worker package.

## Timing and evidence

- The 9 a.m. America/New_York briefing compares the current status with the last
  successfully delivered briefing. Setup after 9 a.m. sends the current day's report
  immediately. After a longer absence, only the most recent due day is scheduled.
- The subject and opening give the main finding since the last delivered email, or
  the current research question if testing continues. A completed comparison shows
  first-place share by player count, with the reference strategy first. Changes are
  in percentage points. Joint tests take priority over individual training rounds.
  Game counts and budget usage follow the findings.
- Development gains are preliminary. Independent outcomes wait for a completed status,
  report and finish marker. The final message identifies the table sizes that qualify
  for review and where to keep Hard. These decisions cover only the selected setups.
- A separate user LaunchAgent watches the status and terminal files, runs at login and
  checks every minute as a fallback. Stops, pauses, explicit requests for input and final
  results trigger immediate mail once detected. A candidate for review never triggers a
  release. The final message replaces future daily updates.
- The helper distinguishes a temporary disconnect from a problem. It checks for a
  missing coordinator or status twice, flags five minutes without a fresh status or
  progress from a worker pool, and checks for ten minutes without game receipts. During
  analysis it allows an hour for a block to finish. Disk space below 12 GiB and a burst
  of 60 retry executions between checks also warrant attention.
- Timeliness depends on an awake, logged-in Mac and a working Gmail connection. The
  monitor retains pending messages and looks for a unique reference in Sent when a
  delivery acknowledgement is missing. Repeated checks of one incident do not send
  repeated alerts. A recurrence after recovery can trigger a new message.

## Install or inspect

Use a verified, full run directory and the owner's confirmed Gmail address. The monitor
checks the connected account before sending and never supplies Gmail credentials to
workers or prompts a model with local evidence. Run the following from this folder
when setting up a new campaign whose notifications have been authorized.

```sh
/usr/bin/python3 -B -m unittest discover -s .
plist=$(/usr/bin/python3 -B install.py "$RUN" "$RECIPIENT")
plutil -lint "$plist"
job="$HOME/Library/LaunchAgents/$(basename "$plist")"
test ! -e "$job" && install -m 600 "$plist" "$job" && launchctl bootstrap "gui/$(id -u)" "$job"
```

The private `notifications/` directory contains `state.json`, the installed Python files,
configuration, the plist and the monitor logs. Check the last run time, active incident
keys, delivery errors, pending messages and sent receipts there. The scheduling job
normally exits between checks. Keep the state file to preserve deduplication across
restarts. Unloading the mail job leaves the campaign coordinator running.
