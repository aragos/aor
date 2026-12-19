from contextlib import closing
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import campaign as c
import combinations
import explore
import remote
import summary


class ExplorationTest(unittest.TestCase):
    def test_summary_uses_only_closed_evidence_at_reporting_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cfg = dict(strategies=["CAPITAL", "LEADER"])
            with closing(c.ledger(home)) as db, db:
                closed = dict(passed=False, matchups={"HARD":{"gain":.04},"CAPITAL":{"gain":-.16}})
                db.execute("INSERT INTO decisions VALUES(?,?,?,?)", ("CAPITAL","discovery",json.dumps(closed),10))
                db.execute("INSERT INTO decisions VALUES(?,?,?,?)", ("LEADER","discovery",json.dumps(closed),20))
            text = summary.snapshot(home, cfg, 15)
            self.assertIn("gain disappeared", text)
            self.assertIn("current experiment tests holding leaders",text)
            self.assertNotIn("matchups",text)
            self.assertNotIn("0.04",text)

    def test_queue_excludes_tested_ideas_and_reconsiders_corrected_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root/"challengers"
            folder.mkdir()
            rejected = root/"exploration/deferred"
            rejected.mkdir(parents=True)
            (folder/"ChallengerTried.java").write_text("old")
            fresh = folder/"ChallengerRevision.java"
            fresh.write_text("broken")
            import hashlib
            (rejected/hashlib.sha256(fresh.read_bytes()).hexdigest()).touch()
            cfg = dict(strategies=["ChallengerTried"])
            with patch.object(c,"HERE",root):
                self.assertEqual(explore.inventory(root,cfg), [])
                fresh.write_text("fixed")
                self.assertEqual(explore.inventory(root,cfg), [fresh])

    def test_combinations_require_complementary_results_and_distinct_decisions(self):
        a = ("CAPITAL", .08, -.02, {"bid-capital"}, "bidding for capital",
             ([], "", "HumanStrategy.CAPITAL.choose(work, baseline)"))
        b = ("LEADER", -.02, .04, {"play"}, "holding a leader",
             ([], "", "HumanStrategy.LEADER.choose(work, baseline)"))
        same = ("another", -.01, .04, {"bid-capital"}, "another bid", b[-1])
        with tempfile.TemporaryDirectory() as tmp, patch.object(combinations, "alternatives", return_value=[a,b,same]), patch.object(combinations, "focus", return_value=0):
            root = Path(tmp)
            (root/"exploration").mkdir()
            combinations.refill(root,root,{},8)
            combinations.refill(root,root,{},8)
            files = list((root/"exploration/combinations").glob("*.java"))
            self.assertEqual(len(files), 1)
            self.assertIn("bidding for capital with holding a leader", files[0].read_text())

    def test_policy_failure_moves_on_to_the_next_strategy(self):
        with tempfile.TemporaryDirectory() as tmp, closing(c.ledger(Path(tmp))) as db, db:
            c.close_phase(db, "CAPITAL", "invalid", {"seed":42})
            cfg = {"strategies":["CAPITAL", "LEADER"]}
            self.assertEqual(c.next_bank(db, Path(tmp), cfg),
                             ("LEADER", "development", ["HARD", "LEADER"]))

    def test_independent_scout_proposals_are_unique(self):
        cases = list(remote.proposals())
        self.assertEqual(len(set(map(remote.candidate_name, cases))), len(cases))
        self.assertTrue(all("setup" not in case for case in cases))

    def test_successor_uses_unopened_reserve_and_drops_previously_opened_games(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root/"first"
            first.mkdir()
            cfg = dict(runtime="fixed", release="live", ancestors=[], inputs={}, exportDigest="export")
            for key in ["development/a.json", "development/b.json", "held-out/c.json"]:
                path = first/key
                path.parent.mkdir(exist_ok=True)
                c.save(path, {"entries":[]})
                cfg["inputs"][key] = c.runtime.sha256(path)
            c.save(first/"study.json",cfg)
            pack = root/"fixed"
            pack.mkdir()
            c.save(pack/"setups.json",{c.runtime.setup_key(c.SETUP):dict(version="v",market=True,asset="asset")})
            deployed=root/"release-handoffs/live"
            deployed.mkdir(parents=True)
            c.save(deployed/"registered.json",dict(revision="live",status="live"))
            c.save(root/"handoff.json",dict(jdk="/jdk"))
            (first/"classes").mkdir()
            from types import SimpleNamespace
            src=root/"ChallengerNew.java"
            src.write_text("/** A test idea. */")
            args=SimpleNamespace(previous=first,paired=root,release="live",lanes=1,export=None,challenger=[src])
            cfg["binary"]={}
            with patch.object(c,"previous_series",return_value=(cfg,[])), patch.object(c.runtime,"manifest",return_value=(pack,{})), patch.object(c.subprocess,"run"):
                target=root/"unopened"
                c.init(target,args)
                self.assertEqual(c.read(target/"study.json")["heldOut"],1)
                with closing(c.ledger(first)) as db, db:
                    db.execute("INSERT INTO results VALUES('x','held-out','fixture',0,0,0,'{}',1)")
                target=root/"opened"
                c.init(target,args)
                self.assertEqual(c.read(target/"study.json")["heldOut"],0)
                self.assertEqual(c.read(target/"study.json")["development"],2)


if __name__ == "__main__":
    unittest.main()
