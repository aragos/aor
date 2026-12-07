"""Verify that reconnecting new transport lanes preserves completed scientific work."""
import asyncio
import io
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import market_bids
import qualify


class CutoverTest(unittest.TestCase):
    def test_only_missing_receipts_are_leased_after_cutover(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
           CREATE TABLE games(stage TEXT,roster TEXT,cell INTEGER,idx INTEGER,arm INTEGER,seed INTEGER,
             win REAL,digest TEXT,steps INTEGER,turns INTEGER,overrides INTEGER,opportunities INTEGER,
             completed REAL,initialDigest TEXT,preTokenDigest TEXT,UNIQUE(stage,roster,cell,idx,arm));""")
        c=dict(count=4,map="standard",drawThree=False,deckModification=False,initialCard="any",
               immediateMasterArtDiscard=False,rebuiltMarkerBonus="exclude")
        q=market_bids.request(c,"B","incumbent",0,0,0)
        db.execute("INSERT INTO games VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("B","incumbent",0,0,0,q["seed"],0.0,"existing",100,4,0,10,time.time(),"start","cap"))
        db.commit()
        requests=[]
        class Fake:
            def __init__(self,cmd,log):
                self.remote=cmd[0]=="ssh"
            async def play(self,req):
                await asyncio.sleep(.001)
                requests.append((req["seed"],tuple(req["adopters"])))
                return dict(winShare=0,commandDigest="new",steps=100,turns=4,changedBids=[0]*4,
                            bidOpportunities=[2]*4,initialDealDigest="start",capitalSetupDigest="cap")
            async def close(self): pass
        class Frozen:
            Engine=Fake
        qualify.bind_pool(Frozen,1,{"host":"example","worker":"/frozen/run","remote_workers":2})
        log=io.BytesIO()
        async def resumed_bank():
            lanes=[Frozen.Engine(["java"],log) for _ in range(3)]
            await market_bids.bank(db,"B",[c],{0:8},lanes)
        asyncio.run(resumed_bank())
        self.assertEqual(15,len(requests))
        self.assertEqual(15,len(set(requests)))
        self.assertNotIn((q["seed"],()),requests)
        self.assertEqual(16,db.execute("SELECT COUNT(*) FROM games").fetchone()[0])
        self.assertEqual("existing",db.execute("SELECT digest FROM games WHERE idx=0 AND arm=0").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
