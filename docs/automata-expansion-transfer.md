# Expansion transfer confirmation

The four-player Hard finalist learned an expansion choice that improved its sealed games. A
512-pair screen transferred just those expansion coefficients to the three- and five-player
November 21 opponents. Estimated win-share gains were 7.81 and 2.15 percentage points
respectively. The five-player interval included zero.

The [frozen protocol](../scripts/automata-campaign/transfer-plan.json) keeps each count's own
model and initiative settings and tests the same transfer on the rules of release `1efe8fb2`.
The coordinator confirms three players first, then five. Each confirmation uses 4,096 fresh pairs,
both maps, both opening modes and 64 setups. For each successful count it runs independent
16,384-pair finals against November 21 Hard and November 20 Hard across four rival rosters.
The [score review](../scripts/automata-campaign/scores.py) applies the campaign's existing
paired win-share, rival and opening thresholds. The export must then pass byte size,
JVM/browser decision equivalence and browser p95 latency checks. Qualification leaves a local
checkpoint for a separate release.

## Operations

From this research checkout, `.aor-training/transfer-20261122/state.json` records charged and
completed games. The coordinator saves compressed per-shard receipts, aggregate results in
`comparisons/`, and a decision with the selected checkpoint in `final/<count>.json`. Sealed
comparisons start only after both confirmations have finished. The plan contains the seed ranges
and fixed resource limits. The two confirmations require 16,384 games in total. If both counts
advance through every comparison the run uses 147,456 completed games. The charged allowance
includes room for failed shards and is bounded by a 24-hour deadline from first start.

The one-run LaunchAgent resumes after login and retires after success or terminal failure.
`completed.json` records the count decisions. For an incomplete run inspect `stopped.json`,
`campaign.log`, and the shard logs. After the cause of a failure is resolved, a manual restart
uses the frozen copy in the original output directory:

```sh
python3 -B .aor-training/transfer-20261122/bundle/transfer.py .aor-training/transfer-20261122
```

The coordinator lock protects concurrent launches. Completed shard receipts and finished
comparisons are reused. A restart preserves the original game allowance and deadline.
