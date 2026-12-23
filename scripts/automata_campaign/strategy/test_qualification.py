"""Offline coordinator regression tests using the pinned training scripts and synthetic replies."""
import asyncio
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import freeze


SOURCE = os.getenv("AOR_FROZEN_STRATEGY")


class Lane:
    name = "local"

    def __init__(self, pause=None):
        self.pause = pause
        self.calls = []

    async def play(self, request):
        import design

        self.calls.append(request)
        if self.pause:
            self.pause.touch()
        diag = dict.fromkeys(design.MEASURES, 0)
        diag.update(trigger="survived", through7=1)
        hard = dict(diagnostics=diag, win=0., score=500, turns=8, switches=0,
                    opportunities=2, nodes=0, nanos=0, maxNanos=0, steps=300,
                    digest="a" * 64, discussion="")
        # Finite nonzero variance at each count. Distinct results for the candidate.
        candidate = dict(hard, win=float(len(self.calls) % 5 != 0), switches=1, digest="b" * 64)
        result = dict(arms=dict(hard=hard, candidate=candidate), seed=request["seed"],
                      executions=2)
        design.validate(request, result)
        return result

    async def close(self):
        pass


@unittest.skipUnless(SOURCE, "Point AOR_FROZEN_STRATEGY at the completed December campaign")
class QualificationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        source = Path(SOURCE).resolve()
        cls.prior = freeze.manifest(source, freeze.CAMPAIGN)
        runtime = Path(tmp.name) / "run/runtime"
        freeze.historical_inputs(source, cls.prior, runtime)
        cls.addClassCleanup(sys.path.__delitem__, slice(0, 2))
        cls.candidate = freeze.candidate_from(source)
        cls.streams = freeze.fresh_deals(
            cls.prior, source.parent / "purchase-pilot-20261217",
            source.parent / "purchase-qualification-20261218", range(228))

    def setUp(self):
        import pilot

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "runtime").mkdir()
        self.config = dict(smoke=False, release="test", digest=freeze.CONTROLLER,
                           controller=self.candidate, streams=self.streams,
                           cells=[dict(count=4, map="standard", drawThree=True,
                                       rebuiltMarkerBonus="include")])
        pilot.save(self.root / "manifest.json", self.config)
        pilot.save(self.root / "runtime/purchase-v1.json", {})

    def test_disjoint_stream_intervals(self):
        import streams

        old = self.prior["streams"]
        first = self.streams["first"]
        self.assertGreaterEqual(first, old["capacity"])
        self.assertLessEqual(first + self.streams["capacity"], streams.SPACE)
        self.assertEqual(self.streams["offset"],
                         (old["offset"] + first * old["stride"]) & streams.MASK)
        self.assertEqual((old["stride"], old["mix"]),
                         (self.streams["stride"], self.streams["mix"]))

    def test_registered_comparisons(self):
        import design
        import program

        config = dict(self.config, cells=self.prior["cells"])
        arms = dict(hard=design.HARD, candidate=self.candidate)
        screen = design.plan(design.screen(config), arms)
        self.assertEqual(228 * 1800, screen["size"])
        plans = program.final_plans(config, range(228), arms)
        self.assertEqual({"final-" + r for r in design.ROSTERS}, set(plans))
        for name, plan in plans.items():
            self.assertEqual(self.candidate, plan["opponent"])
            self.assertEqual(arms, plan["arms"])
            for group in plan["layout"]:
                self.assertEqual(name, "final-" + group["roster"])
                self.assertEqual(0, group["deals"] % group["count"])
                self.assertGreaterEqual(group["deals"] * len(group["ids"]), 60_000)
        games = 2 * (screen["size"] + sum(plan["size"] for plan in plans.values()))
        self.assertLessEqual(games, design.LIMITS["qualification"])

    @staticmethod
    def finals(config, eligible, roster):
        import design

        return design.groups(config, 4, 800, roster, mask=set(eligible))

    def run_fixture(self, worker):
        import campaign
        import design
        import ledger
        import pilot
        import runner

        with closing(sqlite3.connect(self.root / "ledger.sqlite3")) as db:
            limits = {k: design.LIMITS[k] for k in ("qualification", "retry")}
            book = ledger.Ledger(db, pilot.digest(self.root / "manifest.json"), limits, design.DURATION)
            run = runner.Campaign(self.root, self.config, book, [worker])
            with patch.object(design, "finals", self.finals):
                asyncio.run(campaign.supervise(run))
        return pilot.read(self.root / "status.json")

    def test_resume_preserves_allocation_and_frozen_controller(self):
        import pilot

        pause = self.root / "pause"
        first = Lane(pause)
        initial = self.run_fixture(first)
        pause.unlink()
        resumed = Lane()
        status = self.run_fixture(resumed)
        self.assertEqual("paused", initial["state"])
        self.assertEqual("complete", status["state"])
        self.assertEqual(initial["deadline"], status["deadline"])
        self.assertEqual(10_000, status["charged"])
        calls = first.calls + resumed.calls
        self.assertEqual(5_000, len({job["seed"] for job in calls}))
        self.assertEqual({"include"}, {job["rebuiltMarkerBonus"] for job in calls})
        review = pilot.read(self.root / "review.json")
        self.assertEqual(self.candidate, review["controller"])
        self.assertEqual({"0": self.config["cells"][0]}, review["routes"])

    def test_audit_accepts_exact_paired_evidence(self):
        import audit
        import design
        import pilot

        self.run_fixture(Lane())
        sha = pilot.digest(self.root / "manifest.json")
        uri = (self.root / "ledger.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            with patch.object(design, "finals", self.finals):
                decision = audit.decisions(conn, self.config, self.root, sha)
        result = audit.verify_routes(self.root, self.config, sha, decision)
        self.assertEqual(1, result["routes"])
        self.assertEqual([4], result["qualified"])

    def test_audit_rejects_an_extra_route(self):
        import audit
        import pilot

        self.run_fixture(Lane())
        sha = pilot.digest(self.root / "manifest.json")
        review = pilot.read(self.root / "review.json")
        review["routes"]["1"] = self.config["cells"][0]
        pilot.save(self.root / "review.json", review)
        decision = pilot.read(self.root / "evaluation.json")
        with self.assertRaisesRegex(ValueError, "proposal"):
            audit.verify_routes(self.root, self.config, sha, decision)

    def test_failed_final_excludes_proposal(self):
        import evidence

        with patch.object(evidence, "CHAOS_LIMIT", 0):
            self.run_fixture(Lane())
        self.assertFalse((self.root / "review.json").exists())
        self.assertIn("Keep Hard", (self.root / "report.md").read_text())


if __name__ == "__main__":
    unittest.main()
