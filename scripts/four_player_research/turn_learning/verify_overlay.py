"""Decision-level wiring controls on one designated diagnostic deal outside the scientific banks."""
import json
from pathlib import Path
import subprocess
from contextlib import contextmanager

HERE = Path(__file__).resolve().parent
JOB = dict(seed=833445566, seat=1, map="standard", drawThree=True,
           configuration="balanced", roster="released", trace=True)


@contextmanager
def arena(wrapper):
    worker = subprocess.Popen(["bash", str(wrapper), "run"], text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE)
    try:
        def run(bids, follow, **extra):
            worker.stdin.write(json.dumps(dict(JOB, bids=bids, follow=follow, **extra)) + "\n")
            worker.stdin.flush()
            result = json.loads(worker.stdout.readline())
            if not result["replayVerified"]:
                raise AssertionError("Diagnostic did not replay")
            return result
        yield run
    finally:
        worker.stdin.close()
        if worker.wait() != 0:
            raise RuntimeError("Arena worker failed")


def validate():
    arms = [(False, False), (True, False), (False, True), (True, True)]
    with arena(HERE.parent / "arena.sh") as original:
        base = [original(*arm) for arm in arms]
    with arena(HERE / "turn_arena.sh") as overlay:
        always = dict(bid={"constant": True}, follow={"constant": True})
        for arm, expected in zip(arms, base):
            actual = overlay(*arm, gate=always)
            if actual["commandDigest"] != expected["commandDigest"]:
                raise AssertionError(f"Constant-on overlay diverged from main arm {arm}")
        never = overlay(True, True, gate=dict(bid={"constant": False}, follow={"constant": False}))
        assert never["commandDigest"] == base[0]["commandDigest"]
        missed = overlay(True, True, targetTurn=1000)
        assert missed["turnContext"] is None and missed["commandDigest"] == base[0]["commandDigest"]
        turns = [overlay(*a, targetTurn=4) for a in arms]
        assert all(g["turnContext"] == turns[0]["turnContext"] and
                   g["targetPrefix"] == turns[0]["targetPrefix"] for g in turns)
        for arm, trial in zip(arms, turns):
            [entry] = trial["turnGates"]
            assert (entry["bidEnabled"], entry["followEnabled"]) == arm
            index = next(i for i,b in enumerate(trial["trace"]) if b["preDigest"] == trial["targetPrefix"])
            assert trial["trace"][index]["turn"] == 4
            assert trial["trace"][index]["decision"] == "buy-tokens"
            assert all(a["preDigest"] == b["preDigest"] for a,b in zip(base[0]["trace"][:index],trial["trace"][:index]))
            assert [(m["seat"],m["selected"]) for m in trial["trace"][index]["moves"] if m["seat"] != JOB["seat"]] == [
                (m["seat"],m["selected"]) for m in base[0]["trace"][index]["moves"] if m["seat"] != JOB["seat"]]
            for batch in trial["trace"]:
                for move in batch["moves"]:
                    if move["selected"] == move["hard"]:
                        continue
                    assert move["seat"] == JOB["seat"] and batch["turn"] == 4
                    assert (batch["decision"] == "buy-tokens" and arm[0]) or (batch["decision"] == "expand" and arm[1])
        indirect = overlay(True, True, gate=dict(bid=dict(feature="turn", op="le", threshold=3),
                                                 follow=dict(feature="deltaBid", op="gt", threshold=0)))
        for candidate in indirect["turnGates"]:
            assert candidate["bidEnabled"] == (candidate["turn"] <= 3)
            assert candidate["followEnabled"] == (candidate["context"]["deltaBid"] > 0)
    print(json.dumps(dict(seed=JOB["seed"], exactDigests=[b["commandDigest"] for b in base],
                          targetPrefix=turns[0]["targetPrefix"], context=turns[0]["turnContext"],
                          targetOverrides=[g["overrides"] for g in turns], verifiedGames=15)))


if __name__ == "__main__":
    validate()
