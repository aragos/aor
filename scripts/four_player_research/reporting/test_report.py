"""Regression checks for blinded report generation."""
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

import report


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        dbdir = self.root / "factorial"
        dbdir.mkdir()
        self.db = sqlite3.connect(dbdir / "campaign.sqlite3")
        self.addCleanup(self.db.close)
        self.db.executescript("""CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE results(stage TEXT,idx INT,config TEXT,roster TEXT,
              arm TEXT,result TEXT,completed REAL,PRIMARY KEY(stage,idx,config,roster,arm));""")
        now = time.time()
        for k,v in (("calibration_start",now-10),("frozen",{"deadline":now+50}),
                    ("selected","balanced"),("targets",{"primary":256,"replication":32})):
            self.db.execute("INSERT INTO meta VALUES(?,?)",(k,json.dumps(v)))
        self.db.commit()

    def insert_games(self,n):
        for i in range(n):
            for arm in report.ARMS:
                win = float(arm=="10" or (i // 16) % 2)
                receipt = {"winShare":win,"commandDigest":str(win)}
                self.db.execute("INSERT INTO results VALUES(?,?,?,?,?,?,?)",
                    ("primary",i,"balanced","released",arm,json.dumps(receipt),time.time()))
        self.db.commit()

    def test_unfinished_primary_never_reads_outcomes(self):
        self.db.execute("INSERT INTO results VALUES('primary',0,'balanced','released','00','invalid_json',?)",
                        (time.time(),))
        self.db.commit()
        data = report.snapshot(self.root)
        self.assertNotIn("primary/balanced",data["analysis"])
        self.assertIn("The primary bank has no completed comparison.",report.markdown(data))

    def test_completed_primary_reports_intervals_and_adjusted_decision(self):
        self.insert_games(256)
        self.db.execute("INSERT INTO meta VALUES('done_primary','true')")
        self.db.commit()
        data = report.snapshot(self.root)
        stats = data["analysis"]["primary/balanced"]
        self.assertEqual([1.0,1.0],stats["marginalWinShareCI95"]["10"])
        lo,hi = stats["marginalWinShareCI95"]["00"]
        self.assertLess(lo,0.5)
        self.assertGreater(hi,0.5)
        self.assertEqual(50,stats["contrasts"]["10-00"]["estimate_pp"])
        result = report.markdown(data)
        self.assertIn("Planned bid gained 50.00 percentage points",result)
        self.assertIn("Adjusted lower (pp)",result)
        self.assertIn("Interaction",result)


if __name__=="__main__":
    unittest.main()
