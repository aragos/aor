"""Regression checks for market-bid routing, holdouts and deal-level uncertainty."""
import sqlite3
import unittest
from unittest.mock import patch

import market_bids as campaign


def setup(count, initial="any", bonus="exclude"):
    return dict(count=count, map="standard", drawThree=False, deckModification=False,
                initialCard=initial, immediateMasterArtDiscard=False, rebuiltMarkerBonus=bonus,
                supported=True)


class QualificationTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE games(stage TEXT, roster TEXT, cell INTEGER, idx INTEGER, arm INTEGER,
                               win REAL, PRIMARY KEY(stage,roster,cell,idx,arm));
        """)

    def test_screen_keeps_four_player_historical_settings(self):
        cells = [setup(i) for i in (3, 4, 5, 6)] + [setup(4, "no-events")]
        with patch.object(campaign, "estimate", return_value={"estimatePP": -3.0}):
            result = campaign.analyze("A", self.db, cells, dict.fromkeys(range(5), 120))
        self.assertEqual([1], result["nominees"])

    def test_paired_seat_effects_match_known_contrast_and_standard_error(self):
        # Three seats each see +1, 0, -1 and +1 over four independent paired worlds.
        for idx in range(12):
            control, treatment = ((0,1), (0,0), (1,0), (0,1))[idx//3]
            self.db.executemany("INSERT INTO games VALUES ('B','incumbent',0,?,?,?)",
                                ((idx, 0, control), (idx, 1, treatment)))
        result = campaign.estimate(self.db, "B", "incumbent", [0], [setup(3)], 2)
        self.assertEqual(25, result["estimatePP"])
        self.assertAlmostEqual(100*(11/144)**0.5, result["sePP"])

    def test_adopting_roster_keeps_every_rival_unchanged(self):
        c = setup(5)
        control = campaign.request(c,"C","adopting",17,8,0)
        challenger = campaign.request(c,"C","adopting",17,8,1)
        self.assertEqual(3,control["seat"])
        self.assertEqual(control["seed"],challenger["seed"])
        self.assertEqual([0,1,2,4],control["adopters"])
        self.assertEqual([0,1,2,3,4],challenger["adopters"])

    def test_fallback_only_uses_historical_cells_that_passed_cell_check(self):
        cells = [setup(4), {**setup(4), "drawThree":True}, setup(4,"no-events")]
        campaign.put(self.db,"C",{"4":{"passes":False}})
        campaign.put(self.db,"B",{"selected":[1,2]})
        self.assertEqual({1:2400},campaign.plan("fallback",self.db,cells))

    def test_holdouts_never_reuse_a_seed_across_banks_or_rosters(self):
        seeds = [campaign.seed_for(s,r,c,i) for s in campaign.STAGES
                 for r in campaign.ROSTERS for c in (0,127,255) for i in (0,99,2400)]
        self.assertEqual(len(seeds),len(set(seeds)))


if __name__ == "__main__":
    unittest.main()
