# Four-player purchase pilot

This implements the first two milestones of the [strategy plan](../../../docs/automata-strategy-plan.md).
The experiment uses simulated play exclusively. Its model stays offline. The next review decides
whether to qualify a policy or spend more time on search.

The [independent follow-up](STUDY.md) tests the frozen model across counts and planning budgets.

## Frozen experiment

[Protocol](protocol.py) assigns independent streams by stage, group, index and purpose. Each setup
rotates the four focal seats. Training and tuning rotate target turns 1–8. The original setup is
four players, European map, modified deck, commodity-only opening, ordinary draw, immediate Master
Art discard and rebuilt markers excluded. Use the routed Hard controller for each hosted setup.

| Stage | Independent deals | Maximum executions |
| --- | ---: | ---: |
| Capacity and opportunity check | 512 | 512 |
| A. Original setup, two interventions each on and off | 20,480 | 81,920 |
| B. Purchase forks, 30,720 training and 10,240 tuning | 40,960 | 696,320 |
| C. Four policies applied throughout play | 40,960 | 163,840 |
| Unallocated reserve for failed attempts | | 57,408 |

Cap the run at one million executions and seven elapsed days from the first ledger initialization.
Development tests and preflight parity use separate seeds outside the run. The probe must find
a real decision in half the deals and sustain the planned volume at its measured rate. This
estimate includes startup and assumes later branches cost as much as full games.

A changes A to N and Belgrade to Seville independently. B excludes decisions simultaneously
offering Caravan and Overland East or Patronage and Urban Ascendancy. The [referee](../arena/PurchasePilot.java)
samples Hard, the best other handwritten alternative and up to two uniform outsiders without
replacement. It replays the same prefix, varies one purchase, uses four matched chance streams
per action and returns control to Hard. Misses stay in the denominator. Each completed fork
charges one execution plus one per branch. The primary ridge fit gives each eligible deal equal
weight over its sampled alternatives. It estimates gains on this slate. No extrapolation to all
legal moves is implied. Only the tuning group chooses the switch threshold, with at least 30
switches and positive mean gain less one standard error. Otherwise the policy stays with Hard.

C compares Hard, A to N, the [handwritten rule](../arena/PurchaseOptions.java) and the frozen
learner on all eligible offers, including alternatives outside the training slate. Half the deals
have familiar settings. Each remaining group gets 5,120 deals. Setup uses Standard with draw-three.
Rival uses opponents that reduce token bids by up to three. Choice restricts overrides to withheld
co-offers. Joint combines all three challenges. Initial action, setup and rival effects can
interact. Keep each result visible. A spending screen requires changed behavior, at least one
percentage point gain over Hard overall, positive gain on pooled withheld games and no group
below minus five points. Do not promote the pilot model automatically.

## Start a separate run

From the project root with a built server, production JS, JDK 21, Node 26 and Python 3.9+,
set JDK to the JDK home and RUN to a new absolute private output path.

```sh
./gradlew :server:installDist :ai:jsBrowserProductionLibraryDistribution
pilot=scripts/automata_campaign/purchase
python3 -B -m unittest discover -s "$pilot"
python3 -B "$pilot/baseline.py" --jdk "$JDK"
python3 -B "$pilot/prepare.py" "$RUN" --jdk "$JDK"
python3 -B "$RUN/runtime/pilot.py" verify
python3 -B "$RUN/runtime/pilot.py" run
```

For an existing campaign compute host, before verify, use the
[verified installer](../callisto/stage.py) with `"$RUN" --stage --host "$HOST"` and put
`{"host":"your-ssh-alias"}` in `$RUN/remote.json`. Both hosts must reproduce the original reference
digest and identical purchase results. The coordinator only sends the frozen runtime and synthetic
requests to that host. Local workers keep running when a remote lane disconnects.

## Monitoring and recovery

Use `python3 -B "$RUN/runtime/pilot.py" status`. The status file updates every minute while
dispatching and after stage transitions. The local SQLite ledger commits each receipt once.
The frozen run script can resume after interruption. Open attempts remain charged at maximum
cost. The fourth failed attempt on a deal ends the run as incomplete. A file named `pause`
stops dispatch after current requests finish. Move it aside and restart to resume. Elapsed
time continues while paused. A stopped or expired run cannot qualify. Preserve the database
and WAL together, the manifest, runtime, parity receipts and logs.

Workers send one newline-terminated JSON object per request. The coordinator routes JVM
diagnostics to stderr and tolerates a bounded number of recognizable startup messages.
Malformed or incomplete replies discard the process and count against the existing retry
limit. A fresh process receives the same deal and seed. Repeated remote failures leave the
gap for other workers. A well-formed reply that violates the comparison rules still stops
the study. Review `worker.err.log` for the worker, deal, seed and error.

Review `probe.json`, the frozen `model.json` after B and `report.md` after C. The final report
uses paired first-place shares including ties. Keep the original bank intact for audit.
