"""No-network coverage of frozen receipt validation and bounded failover."""
import asyncio
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import market_bids
import pool


class PoolTest(unittest.IsolatedAsyncioTestCase):
    async def test_ssh_loss_falls_back_once_then_remote_lane_reconnects(self):
        first = {"seed": 1, "seat": 0, "adopters": []}
        second = {"seed": 2, "seat": 0, "adopters": [0]}
        remote_receipt = {**second, "commandDigest": "d"*64}
        local_receipt = {**first, "commandDigest": "c"*64}
        remote = Mock(play=AsyncMock(side_effect=[ConnectionResetError("lost SSH"), remote_receipt]),
                      close=AsyncMock())
        local = Mock(play=AsyncMock(return_value=local_receipt))
        log = io.BytesIO()
        lane = pool.RemoteLane(remote, local, 0, 0, log)
        self.assertEqual(local_receipt, await lane.play(first))
        self.assertEqual(remote_receipt, await lane.play(second))
        local.play.assert_awaited_once_with(first)
        remote.close.assert_awaited_once_with()
        records = [json.loads(line) for line in log.getvalue().splitlines()]
        self.assertEqual(["ssh-fallback", "ssh-receipt"], [row["event"] for row in records])
        expected = [
            {"event": "ssh-fallback", "lane": 0, "seed": 1, "error": "lost SSH"},
            {"event": "ssh-receipt", "lane": 0, "completed": 1, "seed": 2, "seat": 0,
             "adopters": [0], "commandDigest": "d"*64},
        ]
        self.assertEqual("".join(json.dumps(row)+"\n" for row in expected).encode(), log.getvalue())

    async def test_pair_validator_can_return_a_receipt_with_separate_control_and_candidate_digests(self):
        game = {"seed": 37, "seat": 2, "count": 4}
        request = {"game": game, "version": "test", "rule": {"kind": "test"}}
        result = {"game": game, "controlDigest": "c"*64, "candidateDigest": "d"*64,
                  "control": 1.0, "candidate": 0.0}

        async def validated_pair(query):
            self.assertEqual(query["game"], result["game"])
            for name in ("controlDigest", "candidateDigest"):
                self.assertRegex(result[name], r"^[0-9a-f]{64}$")
            return result

        log = io.BytesIO()
        fallback = Mock(play=AsyncMock())
        lane = pool.RemoteLane(Mock(play=validated_pair), fallback, 3, 30, log)
        self.assertIs(result, await lane.play(request))
        self.assertEqual({"event": "ssh-receipt", "lane": 3, "completed": 1, "seed": 37, "seat": 2,
                          "controlDigest": "c"*64, "candidateDigest": "d"*64}, json.loads(log.getvalue()))
        fallback.play.assert_not_awaited()

    async def test_receipt_without_audit_identifiers_still_logs_progress(self):
        receipt = {"terminal": True}
        log = io.BytesIO()
        lane = pool.RemoteLane(Mock(play=AsyncMock(return_value=receipt)), None, 0, 30, log)
        self.assertIs(receipt, await lane.play({"job": 5}))
        self.assertEqual({"event": "ssh-receipt", "lane": 0, "completed": 1}, json.loads(log.getvalue()))

    async def test_remote_validation_failure_replays_identical_request_on_bounded_local_engine(self):
        request = dict(count=3, map="standard", drawThree=False, deckModification=False,
                       initialCard="any", immediateMasterArtDiscard=False, rebuiltMarkerBonus="exclude",
                       seat=0, seed=70001, adopters=[0])
        # Both workers use the real Engine.play, including its JSON exchange and validate().
        # The remote deliberately returns a wrong seat for every request.
        program = """
import json, sys, time
for line in sys.stdin:
    q = json.loads(line)
    with open(sys.argv[2], "a") as log:
        log.write(json.dumps([sys.argv[1],q])+"\\n")
    r = dict(q, winners=[0], scores=[10,5,2], winShare=1.0, stage="FINISHED", steps=1,
             physicalInventoryVerified=True,seatIds=["p1","p2","p3"], initialDealDigest="a"*64,
             capitalSetupDigest="b"*64, changedBids=[0,0,0], commandDigest="c"*64)
    if sys.argv[1]=="remote": r["seat"]=2
    time.sleep(.01)
    print(json.dumps(r),flush=True)
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"requests"
            kinds = []
            with tempfile.TemporaryFile("w+b") as log:
                def frozen_engine(cmd, sink):
                    kind = "remote" if cmd[0]=="ssh" else "local"
                    kinds.append(kind)
                    return market_bids.Engine([sys.executable,"-u","-c",program,kind,str(path)],sink)

                lanes = pool.engines(["local-jvm"],log,1,dict(host="worker",worker="/bundle/run",remote_workers=2),
                                     engine_type=frozen_engine)
                try:
                    batch = [dict(request,seed=request["seed"]+i) for i in range(4)]
                    receipts = await asyncio.gather(*(lanes[i%3].play(q) for i,q in enumerate(batch)))
                    self.assertEqual([q["seed"] for q in batch],[r["seed"] for r in receipts])
                    await lanes[1].play(batch[1])
                    self.assertEqual(2,lanes[1].fallback_completed)
                    self.assertEqual(0,lanes[1].remote_completed)
                finally:
                    await asyncio.gather(*(lane.close() for lane in lanes))
                log.seek(0)
                self.assertIn(b"Receipt identity differs from its job",log.read())
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(["local","remote","remote"],kinds)
            self.assertCountEqual([q for kind,q in records if kind=="remote"],batch[1:3])
            self.assertCountEqual([q for kind,q in records if kind=="local"],[*batch,batch[1]])


if __name__=="__main__":
    unittest.main()
