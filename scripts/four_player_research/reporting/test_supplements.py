import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import report
import supplements


class SupplementalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run = Path(tmp.name)

    def render(self):
        studies = supplements.collect(self.run)
        return "\n".join(supplements.sections(studies,report.NAMES,report.num,report.interval,report.table))

    def test_open_learning_stage_ignores_invalid_private_efficacy(self):
        d = self.run/"turn-learning"
        d.mkdir()
        (d/"validation.json").write_text("invalid JSON")
        self.assertEqual(supplements.collect(self.run)["turnLearning"],{"status":"unclosed"})

    def test_committed_abstention_is_read_from_metadata(self):
        d = self.run/"turn-learning"
        d.mkdir()
        with sqlite3.connect(d/"study.sqlite3") as db:
            db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)")
            db.execute("INSERT INTO meta VALUES('result',?)",(json.dumps({
                "status":"both learned gates always abstain",
                "wholeGameTransfer":"identical to released by construction"}),))
        self.assertIn("always abstain",self.render())

    def test_bid_mechanism_uses_only_full_report(self):
        d = self.run/"bid-mechanism"
        d.mkdir()
        (d/"games.sqlite3").write_bytes(b"must never be opened")
        self.assertEqual(supplements.collect(self.run)["bidMechanism"], {"status":"unclosed"})
        (d/"summary.json").write_text(json.dumps({"deals":2000,"games":10000}))
        self.assertEqual(supplements.collect(self.run)["bidMechanism"], {"status":"unclosed"})
        comparisons = {k:{"estimate_pp":1.5,"simultaneous_95_pp":[0.15,2.85]}
                       for k in ("FULL-HARD","DOWN-HARD","UP-HARD","CAP-HARD","FULL-CAP","DOWN-UP")}
        (d/"summary.json").write_text(json.dumps({"deals":2048,"games":10240,
                                                   "comparisons":comparisons}))
        self.assertIn("Full planner minus fixed cap",self.render())
        self.assertIn("favors the full planner",self.render())

    def test_floor_ablation_requires_full_comparison(self):
        d = self.run/"floor-ablation"
        d.mkdir()
        (d/"games.sqlite3").write_bytes(b"never open active games")
        self.assertEqual(supplements.collect(self.run)["floorAblation"],{"status":"unclosed"})
        path = d/"summary.json"
        path.write_text(json.dumps({"deals":4096,"games":16383}))
        self.assertEqual(supplements.collect(self.run)["floorAblation"],{"status":"unclosed"})
        summary = {"deals":4096,"games":16384,
                   "winShare":dict(HARD=.25,FULL=.28,NO_FLOOR=.27,FULL_AT_FLOOR=.29),
                   "comparisons":{k:{"estimate_pp":1,"simultaneous_95_pp":[-.5,2.5]}
                                  for k in ("FULL-NO_FLOOR","NO_FLOOR-HARD","FULL_AT_FLOOR-FULL")}}
        path.write_text(json.dumps(summary))
        text=self.render()
        for k in summary["comparisons"]:
            self.assertIn(k.replace("-"," minus "),text)
        self.assertIn("Three-comparison adjusted 95% interval",text)
        self.assertIn("29.00%",text)

    def test_precision_only_uses_published_complete_summary(self):
        d = self.run/"bid-precision"
        d.mkdir()
        (d/"games.sqlite3").write_bytes(b"never open the live ledger")
        self.assertEqual(supplements.collect(self.run)["bidPrecision"],{"status":"unclosed"})
        path = d/"summary.json"
        path.write_text(json.dumps({"pairs":12000,"games":24000}))
        self.assertEqual(supplements.collect(self.run)["bidPrecision"],{"status":"unclosed"})
        full = {"estimate_pp":0.22,"se_pp":0.13,"ci95_pp":[-0.04,0.48],
                "equivalenceWithinOnePoint":True,"fullBetterByMoreThanOnePoint":False}
        path.write_text(json.dumps({"pairs":12288,"games":24576,"fullMinusCap":full}))
        text=self.render()
        self.assertIn("Equivalence within one point was established",text)
        self.assertIn("advantage exceeding one point was unestablished",text)

    def test_bid_adoption_reads_only_two_complete_rosters(self):
        d = self.run/"bid-adoption"
        d.mkdir()
        (d/"games.sqlite3").write_bytes(b"keep the game ledger closed")
        bank = {"pairs":4096, "winShare":{"00":.2,"10":.22,"01":.18,"11":.2},
                "contrasts":{"10-00":{"estimate_pp":2.0,"simultaneous_95_pp":[.5,3.5],
                                      "practical":True}}}
        path = d/"summary.json"
        path.write_text(json.dumps({"complete":False,"rosters":{"bid-one":bank}}))
        self.assertEqual(supplements.collect(self.run)["bidAdoption"],{"status":"unclosed"})
        path.write_text(json.dumps({"complete":True,"rosters":{"bid-one":bank,"bid-three":bank}}))
        text = self.render()
        self.assertIn("Two-roster adjusted 95% interval",text)
        self.assertIn("Three bid-only rivals",text)
        self.assertIn("[+0.50, +3.50]",text)

    def test_transfer_keeps_descriptive_sample_out_of_registered_test(self):
        d = self.run/"variant-transfer"
        d.mkdir()
        payload = {"configuration":"balanced","supportedCells":208,
              "registered":{"balancedBlocks":0,"balancedDeals":0,"excludedReceipts":43},
              "descriptive":{"balancedBlocks":1,"balancedDeals":208,"excludedReceipts":4,
                             "winShare":{"00":0.25,"10":0.26,"01":0.24,"11":0.27},
                             "contrasts":{k:{"estimate_pp":v} for k,v in
                                          [("10-00",1),("01-00",-1),("11-00",2)]}}}
        (d/"summary.json").write_text(json.dumps(payload))
        text=self.render()
        self.assertIn("registered tier has no complete inferential comparison",text)
        self.assertIn("Deadline-limited descriptive sample",text)
        self.assertIn("208 balanced deals",text)
        self.assertNotIn("Adjusted lower",text)


if __name__=="__main__":
    unittest.main()
