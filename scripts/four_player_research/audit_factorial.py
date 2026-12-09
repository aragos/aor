"""Independent replay, intervention, and sealed-batch checks on eight fresh four-player deals."""
import argparse
import gzip
import hashlib
import json
import subprocess
from collections import Counter
from contextlib import contextmanager
from pathlib import Path


HERE = Path(__file__).resolve().parent
ARMS = ("00", "10", "01", "11")
BASE_SEED = 1_598_700_000  # Outside the campaign's 30-bit seed banks.


def require(ok, explanation):
    if not ok:
        raise ValueError(explanation)


@contextmanager
def peer(command):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as child:
        def call(request):
            child.stdin.write(json.dumps(request, separators=(",", ":")) + "\n")
            child.stdin.flush()
            line = child.stdout.readline()
            require(line, f"Peer exited before replying: {command[0]}")
            reply = json.loads(line)
            require("error" not in reply, f"Rejected request: {reply.get('error')}")
            return reply
        try:
            yield call
        finally:
            child.stdin.close()


def shares(scores):
    best = max((score for score in scores if score is not None), default=None)
    winners = [i for i, score in enumerate(scores) if score is not None and score == best]
    return winners, [1 / len(winners) if i in winners else 0.0 for i in range(len(scores))]


def audit_game(game, job, referee, header):
    require(all(job[k] == game.get(k) for k in job if k != "trace"), "Request identity changed")
    entries = game["replay"]
    prefix = hashlib.sha256()
    offsets = {prefix.hexdigest(): 0}
    for i, entry in enumerate(entries, 1):
        prefix.update((entry + "\n").encode())
        offsets[prefix.hexdigest()] = i
    require(prefix.hexdigest() == game["commandDigest"], "Terminal replay digest differs")
    require(game["replayVerified"] is True, "Arena replay failed")
    frame = referee(dict(op="restore", header=header, seed=job["seed"], entries=entries))
    require(frame["stage"] == "FINISHED" and frame["cursor"] == len(entries),
            "Independent referee did not replay to the terminal cursor")
    scores = [row["total"] for row in frame["scores"]]
    winners, fractions = shares(scores)
    require(scores == game["scores"] and winners == game["winners"], "Terminal placement differs")
    require(winners == [i for i, r in enumerate(frame["scores"]) if r["winner"]],
            "Terminal winner flags differ from highest eligible score")
    focal = job["seat"]
    require(game["winShare"] == fractions[focal] and game["score"] == scores[focal],
            "Focal score or tie share differs")
    step = 0
    expected = None
    overrides = Counter()
    sealed = 0
    for batch in game["trace"]:
        start = offsets[batch["preDigest"]]
        if expected is None:
            opening = entries[:start]
            require("p1: start" in opening, "Opening omitted start")
            require(all(s.startswith(("p1: set-option ", "!", "p1: start")) for s in opening),
                    "Trace skipped an opening decision")
        else:
            require(start == expected, "Trace omitted or repeated one or more actions")
        require(batch["step"] == step, "Decision index inconsistent")
        moves = batch["moves"]
        actors = {m["seat"] for m in moves}
        require(len(moves) == len(actors) and actors <= set(range(4)), "Illegal batch actors")
        sealed += len(moves) > 1
        for i, move in enumerate(moves):
            actor = move["seat"]
            require(entries[start + i] == f'p{actor + 1}: {move["selected"]}',
                    "Trace command absent from canonical engine history")
            if move["hard"] != move["selected"]:
                decision = batch["decision"]
                require(actor == focal, "Rival deviated from released Hard")
                require((decision == "buy-tokens" and job["bids"])
                        or (decision == "expand" and job["follow"]),
                        f"Unexpected intervention in {decision}")
                overrides[decision] += 1
        expected = start + len(moves)
        while expected < len(entries) and entries[expected].startswith("!"):
            expected += 1
        step += len(moves)
    require(step == game["steps"] and expected == len(entries), "Trace ends before replay")
    require(overrides == game["overrides"], "Intervention counts disagree")
    require(sealed > 0, "No sealed actions recorded")
    return {"steps": step, "sealedBatches": sealed, "entries": len(entries),
            "historySHA256": prefix.hexdigest(), "overrides": dict(overrides),
            "winnerCount": len(winners)}


def first_difference(control, changed, allowed):
    focal = control["seat"]
    for left, right in zip(control["trace"], changed["trace"]):
        require(left["preDigest"] == right["preDigest"] and left["decision"] == right["decision"],
                "Arms diverged before the first changed command")
        a, b = left["moves"], right["moves"]
        require([(m["seat"], m["hard"]) for m in a] == [(m["seat"], m["hard"]) for m in b],
                "Sealed participants or Hard choices differed at a paired prefix")
        diffs = [(x, y) for x, y in zip(a, b) if x["selected"] != y["selected"]]
        if diffs:
            require(len(diffs) == 1 and diffs[0][0]["seat"] == focal, "First divergence involved rival")
            require(left["decision"] in allowed, f'Unexpected first divergence in {left["decision"]}')
            x, y = diffs[0]
            return {"step": left["step"], "turn": left["turn"], "decision": left["decision"],
                    "historyPrefixSHA256": left["preDigest"], "focal": focal,
                    "before": x["selected"], "after": y["selected"],
                    "unchangedSealedRivals": {str(m["seat"]): m["selected"] for m in a
                                               if m["seat"] != focal}}
    require(control["commandDigest"] == changed["commandDigest"], "Unexplained terminal divergence")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--referee-lib", type=Path, required=True)
    parser.add_argument("--java", default="java")
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    require(shares([20, None, 20, 7]) == ([0, 2], [0.5, 0, 0.5, 0]), "Tie example failed")
    observed = Counter()
    receipts = []
    coverage = {"buy-tokens": set(), "expand": set()}
    referee_cmd = [options.java, "-Xmx512m", "-XX:ActiveProcessorCount=2", "-cp",
                   str(options.referee_lib.resolve() / "*"), "dev.aragos.aor.StrategyReferee"]
    with peer(["bash", str(HERE / "arena.sh"), "run"]) as arena, peer(referee_cmd) as referee:
        header = referee({"op": "create", "players": 4, "seed": BASE_SEED, "options": {}})["header"]
        for i in range(8):
            seat = i % 4
            base = {"seed": BASE_SEED + i, "seat": seat, "map": ("standard", "european")[i // 4],
                    "drawThree": bool((i // 2 + i // 4) % 2), "roster": "released",
                    "configuration": "bold"}
            games = {}
            verified = {}
            for arm in ARMS:
                job = dict(base, bids=arm[0] == "1", follow=arm[1] == "1", trace=True)
                game = arena(job)
                verified[arm] = audit_game(game, job, referee, header)
                games[arm] = game
                path = options.output / f"{base['seed']}-{arm}.json.gz"
                with gzip.open(path, "wt", encoding="utf-8", compresslevel=3) as stream:
                    json.dump(game, stream, separators=(",", ":"))
            comparisons = {}
            for a, b, allowed in [("00", "10", {"buy-tokens"}), ("00", "01", {"expand"}),
                                  ("00", "11", {"buy-tokens", "expand"}),
                                  ("01", "11", {"buy-tokens"}), ("10", "11", {"expand"})]:
                divergence = first_difference(games[a], games[b], allowed)
                comparisons[f"{a}/{b}"] = divergence
                if divergence:
                    observed[divergence["decision"]] += 1
                    if a == "00" and b in ("10", "01"):
                        coverage[divergence["decision"]].add((seat, base["map"]))
            receipts.append(dict(base, games=verified, comparisons=comparisons))
            print(f"Verified four arms for seed {base['seed']}", flush=True)
    expected = {(seat, board) for seat in range(4) for board in ("standard", "european")}
    require(all(cells == expected for cells in coverage.values()),
            "A seat and map combination did not exercise a bid or route first divergence")
    summary = {"deals": len(receipts), "games": len(receipts) * 4, "comparisonsWithChange": observed,
               "actualTiedGames": sum(g["winnerCount"] > 1 for r in receipts for g in r["games"].values()),
               "syntheticSplitTieCheck": True, "receipts": receipts}
    (options.output / "audit.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
