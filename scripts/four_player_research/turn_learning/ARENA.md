# Single-turn intervention and learned gate

The turn arena uses the exact frozen four-player simulator and its released controller. The source derivation verifies the SHA-256 of the original arena, inserts the focal policy hook, and writes a separate Java class in the private build directory. The released adapter, market planner and rival script compile unchanged alongside it. The game engine, random draws, simultaneous submission, selector seed, scoring and replay loop come from the original arena. The standalone build can run concurrently with the original.

From the research worktree run:

```sh
bash scripts/four_player_research/turn_learning/turn_arena.sh build
python3 scripts/four_player_research/turn_learning/verify_overlay.py
bash scripts/four_player_research/turn_learning/turn_arena.sh run
```

The persistent process reads JSON lines. Use the same seed, seat, configuration, rules, roster and arm flags as the main arena. Add exactly one of the following fields.

* `"targetTurn":4` gives all actions to Hard except the nominated focal turn. At its sealed bid the focal planner initializes using the arm flags. Its follow-up is eligible only within that same game turn. Every tied or sole first place gives its ordinary fractional reward. A game that ends early, or a focal seat without that bid, yields a null context and prefix. Deal selection belongs to the experiment coordinator.
* `"gate":{"bid":{"feature":"deltaBid","op":"gt","threshold":0},"follow":{"constant":true}}` evaluates one Boolean rule per component at each focal token bid. Each real-valued finite threshold supports `le` or `gt`. Each component must also be enabled by its arm flag. The two resulting choices last through that turn. Constant true/false gates support positive and negative controls.

The context is computed before the rival bids become visible and before any command is chosen with a treatment. It contains the focal actor’s turn and epoch numbers, cash, signed public score margin against the highest-scoring live rival, signed ordinary Hard bid, the signed difference between the preview and Hard bid, the preview's target count, counts of peaceful and contested legal *forecast* markets, the actor’s stock of unused market markers, and the public deck size. The signed difference and target count use an independent throwaway planner with both components enabled, using only that actor’s ordinary view. The same preview is computed for all four training arms. If no scored comparison exists the public score margin is zero. The preview has no access to the proposed rule, actual rivals’ unrevealed bids, seed or future draws.

`turnContext` and `targetPrefix` identify the actual target opportunity. The prefix is the reference arena's digest of all preceding canonical entries. It is recorded after context calculation and never enters the gate. `gateCounts` counts actually enabled component pairs at observed bids. `turnGates` lists each observed bid's feature vector, prefix and effective choices. Optional `trace:true` reproduces terminal state from the canonical entry stream and returns the ordinary complete audit trace. The terminal win share on four matched arms is the training outcome. Ordinary turns in a single-turn trial always choose Hard; after a changed decision, trajectories can diverge and later Hard commands can differ.

The diagnostic checks the four constant-on digests against the original whole-game arms, a constant-off game and an unreachable turn against baseline, all four arms' identical prefix/context and unchanged sealed rivals at a nominated bid, allowed override windows, threshold directions and replay. All runs use one diagnostic deal. Scientific banks must exclude its seed.
