from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

import campaign


def pair(control, candidate):
    base = dict(winShare=control, initialDealDigest="same", commandDigest="a", discussionDigest="b")
    return dict(control=base, candidate=dict(base, winShare=candidate), first={"selected":"bid-capital 4"})


class CampaignTest(unittest.TestCase):
    def test_ineligible_opponent_blocks_advancement(self):
        rows = [(r, json.dumps(pair(0, win))) for r, win in [("HARD", 1), ("CAPITAL", 0)] * 24]
        self.assertFalse(campaign.summarize(rows, "discovery")["passed"])

    def test_no_intervention_requires_matching_histories(self):
        receipt = pair(0, 0)
        receipt["first"] = {}
        receipt["candidate"]["commandDigest"] = "different"
        with self.assertRaisesRegex(ValueError, "without a focal"):
            campaign.inspect_pair(receipt)

    def test_rotates_seats_and_separates_seeds(self):
        cfg = dict(salt="test", setup=campaign.SETUP, market=True, version="v", bank=campaign.BANK)
        count = set()
        for phase in campaign.BANK:
            seats = []
            for _, _, req in campaign.jobs(Path("."), cfg, "LEADER", phase, ["HARD"]):
                game = req["game"]
                seats.append(game["seat"])
                self.assertNotIn(game["seed"], count)
                count.add(game["seed"])
            self.assertEqual(seats, list(range(4)) * (campaign.BANK[phase] // 4))

    def test_only_replicated_opponents_enter_later_games(self):
        with tempfile.TemporaryDirectory() as tmp, closing(campaign.ledger(Path(tmp))) as db, db:
            cfg = dict(strategies=["CAPITAL", "LEADER", "COMMODITY"])
            for strategy, passed in [("CAPITAL", True), ("LEADER", False)]:
                campaign.close_phase(db, strategy, "development", {})
                campaign.close_phase(db, strategy, "discovery", {"passed":passed})
                if passed:
                    campaign.close_phase(db, strategy, "replication", {"passed":True})
            self.assertEqual(campaign.next_bank(db, Path(tmp), cfg),
                             ("COMMODITY", "development", ["HARD", "COMMODITY", "CAPITAL"]))

    def test_only_qualifying_finalist_opens_reserved_games(self):
        with tempfile.TemporaryDirectory() as tmp, closing(campaign.ledger(Path(tmp))) as db, db:
            cfg = dict(strategies=["CAPITAL", "LEADER"])
            for s, lower in [("CAPITAL", .02), ("LEADER", .04)]:
                for phase in ["development", "discovery", "replication"]:
                    campaign.close_phase(db, s, phase, dict(passed=True, matchups={"HARD":{"lower95":lower}}))
            self.assertEqual(campaign.next_bank(db, Path(tmp), cfg), ("LEADER", "held-out", []))
            campaign.close_phase(db, "LEADER", "held-out", {})
            self.assertIsNone(campaign.next_bank(db, Path(tmp), cfg))

    def test_matching_uses_effective_setup_and_minimizes_private_data(self):
        options = [f"p1: set-option {k} {v}" for k, v in campaign.OPTIONS.items()]
        game = dict(header=dict(players=[dict(id=f"p{i}", name=f"Automated {i}" if i else "Human")
                                          for i in range(4)]), entries=options+["p1: start"], revisions=["secret"])
        cleaned = campaign.matching(game)
        self.assertEqual(cleaned["humans"], ["p0"])
        self.assertNotIn("Human", str(cleaned))
        self.assertNotIn("secret", str(cleaned))
        game["entries"].insert(0, "p1: set-option map standard")
        self.assertEqual(campaign.matching(game)["entries"], game["entries"])
        game["entries"].insert(-1, "p1: set-option map standard")
        self.assertIsNone(campaign.matching(game))


if __name__ == "__main__":
    unittest.main()
