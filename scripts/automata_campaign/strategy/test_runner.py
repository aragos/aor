"""Exercise real scheduler, ledger and recovery with deterministic in-memory workers."""
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import campaign
import design
import ledger
import pilot
import experiments
import runner
from test_diagnosis import arm


# Two rotations at a four-seat table. Replication plays three arms, each probe plays two.
REHEARSAL_DEALS = 8 * (1 + len(design.FAMILIES))
REHEARSAL_EXECUTIONS = 8 * (3 + 2 * len(design.FAMILIES))


def config():
    return dict(smoke=True, priorEligible=[], leads=[],
                streams=dict(mix=33, stride=5, offset=70214),
                cells=[dict(count=4, map="standard", drawThree=False)])


def receipt(job):
    arms = dict(job["arms"])
    if "sample" in job:
        arms["alternative"] = arms["base"]
    result = dict(seed=job["seed"], executions=len(arms), sample=None, cpuNanos=123,
                  arms={k: dict(arm(1.), switches=0, opportunities=0, steps=10, nodes=0,
                                maxNanos=0, nanos=0, digest="a" * 64, discussion="")
                        for k in arms})
    design.validate(job, result)
    return result


class Lane:
    def __init__(self, action, name="local"):
        self.action = action
        self.name = name
        self.calls = []

    async def play(self, job):
        self.calls.append(job["seed"])
        self.action(job)
        return receipt(job)

    async def close(self):
        pass


class RunnerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "runtime").mkdir()
        pilot.save(self.root / "manifest.json", config())
        pilot.save(self.root / "runtime/purchase-v1.json", {})

    def execute(self, *lanes):
        with closing(sqlite3.connect(self.root / "ledger.sqlite3")) as conn:
            book = ledger.Ledger(conn, "sha", design.LIMITS, design.DURATION)
            run = runner.Campaign(self.root, config(), book, lanes)
            asyncio.run(campaign.supervise(run))
        return pilot.read(self.root / "status.json")

    def test_drained_campaign_restarts_without_duplicate_dispatch(self):
        pause = self.root / "pause"
        first = Lane(lambda job: pause.touch())
        paused = self.execute(first)
        pause.unlink()
        second = Lane(lambda job: None)
        finished = self.execute(second)
        self.assertEqual("paused", paused["state"])
        self.assertEqual(finished["deadline"], paused["deadline"])
        self.assertEqual("complete", finished["state"])
        self.assertEqual(REHEARSAL_DEALS, len(set(first.calls + second.calls)))
        self.assertEqual(REHEARSAL_EXECUTIONS, finished["charged"])
        self.assertFalse((self.root / "review.json").exists())

    def test_diagnostics_are_regenerated_from_sealed_evidence(self):
        self.execute(Lane(lambda job: None))
        path = self.root / "results/replication.md"
        original = path.read_text()
        self.assertIn("learner minus hard", original)
        self.assertIn("Black Death", original)
        path.unlink()
        self.execute(Lane(lambda _: self.fail("Unexpected new work")))
        self.assertEqual(original, path.read_text())
        summary = (self.root / "diagnosis.md").read_text()
        self.assertIn("results/replication.md", summary)
        self.assertIn("Only one eliminated", summary)
        self.assertIn("4 seats (ordinary)", summary)
        self.assertNotIn("6 seats (ordinary)", summary)
        self.assertIn("diagnosis.md", (self.root / "report.md").read_text())

    def test_remote_disconnect_reclaims_seed_locally_and_charges_retry(self):
        def disconnect(job):
            raise ConnectionError("simulated shutdown")
        remote = Lane(disconnect, name="remote")
        local = Lane(lambda job: None)
        finished = self.execute(remote, local)
        self.assertIn(remote.calls[0], local.calls)
        self.assertEqual(3, finished["retryCharged"])
        self.assertEqual(REHEARSAL_EXECUTIONS, finished["completedExecutions"]["local"])

    def test_corrupt_reply_reissues_the_same_seed_with_a_new_reservation(self):
        def corrupt_first(job):
            if len(lane.calls) == 1:
                raise pilot.MalformedResponse("invalid worker JSON")

        lane = Lane(corrupt_first)
        finished = self.execute(lane)
        self.assertEqual(lane.calls[0], lane.calls[1])
        self.assertEqual(finished["retryCharged"], 3)
        self.assertEqual(finished["charged"], REHEARSAL_EXECUTIONS + 3)
        self.assertEqual(finished["completedExecutions"], {"local": REHEARSAL_EXECUTIONS})

    def test_indefinitely_corrupt_worker_stops_at_four_charged_attempts(self):
        def corrupt(job):
            raise pilot.MalformedResponse("invalid reply")

        lane = Lane(corrupt)
        with self.assertRaisesRegex(ledger.Stop, "Four unsuccessful attempts"):
            self.execute(lane)
        self.assertEqual(lane.calls, [lane.calls[0]] * 4)
        status = pilot.read(self.root / "status.json")
        self.assertEqual("incomplete", status["state"])
        self.assertEqual(12, status["charged"])
        self.assertEqual(9, status["retryCharged"])
        self.assertEqual({}, status["completedExecutions"])

    def test_repeated_corrupt_remote_replies_leave_the_deal_for_local_recovery(self):
        def corrupt(job):
            raise pilot.MalformedResponse("broken remote")

        remote = Lane(corrupt, name="remote")
        local = Lane(lambda job: None)
        status = self.execute(remote, local)
        self.assertEqual([remote.calls[0]] * 2, remote.calls)
        self.assertIn(remote.calls[0], local.calls)
        self.assertEqual(6, status["retryCharged"])
        self.assertEqual({"local": REHEARSAL_EXECUTIONS}, status["completedExecutions"])

    def test_invalid_result_stops_without_producing_review(self):
        def reject(job):
            raise ValueError("mismatched receipt")
        with self.assertRaisesRegex(ValueError, "mismatched"):
            self.execute(Lane(reject))
        self.assertTrue((self.root / "stopped").exists())
        self.assertFalse((self.root / "finished").exists())

    def test_restarting_after_closed_banks_never_redispatches(self):
        self.execute(Lane(lambda job: None))
        lane = Lane(lambda job: self.fail("Repeated a sealed deal"))
        self.execute(lane)
        self.assertEqual([], lane.calls)

    def test_pin_rejects_changed_controller(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            book = ledger.Ledger(conn, "sha", design.LIMITS, design.DURATION)
            run = runner.Campaign(self.root, config(), book, [])
            run.pin("candidate", design.HARD)
            with self.assertRaisesRegex(ValueError, "changed"):
                run.pin("candidate", design.COMBINED)

    def test_missing_selection_prevents_final_recovery(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            book = ledger.Ledger(conn, "sha", design.LIMITS, design.DURATION)
            book.register("final-incumbent", "qualification", {"size": 3, "cost": 2})
            run = runner.Campaign(self.root, config(), book, [])
            with self.assertRaisesRegex(ValueError, "missing"):
                run.pin("selection", {"eligible": [1]})


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        c = config()
        spec = experiments.sample_plan(c, design.HARD, "bid")
        self.job = design.job(c, spec, 123, 0, {})
        self.result = receipt(self.job)

    def test_missing_diagnostic_counter_rejected(self):
        del self.result["arms"]["alternative"]["diagnostics"]["cardMisery7"]
        with self.assertRaisesRegex(ValueError, "diagnostics"):
            design.validate(self.job, self.result)

    def test_impossible_card_totals_rejected_even_when_a_probe_misses(self):
        for change in (dict(selfHits=1), dict(blackDeathPlays=1, avoidableSelfHarm=1),
                       dict(unfundedCredit=1), dict(protectedLeaders=1, protectionPaid=1),
                       dict(leaderPlays=1, protectedLeaders=1), dict(protectionPaid=5)):
            with self.subTest(change=change):
                for arm in self.result["arms"].values():
                    arm["diagnostics"].update(dict.fromkeys(design.CARD_MEASURES, 0), **change)
                with self.assertRaisesRegex(ValueError, "card play diagnostics"):
                    design.validate(self.job, self.result)

    def test_contradictory_elimination_rejected(self):
        self.result["arms"]["base"]["score"] = None
        with self.assertRaisesRegex(ValueError, "survival"):
            design.validate(self.job, self.result)

    def test_wrong_seed(self):
        with self.assertRaisesRegex(ValueError, "seed"):
            design.validate(self.job, dict(self.result, seed=9876))

    def test_miss_cannot_change_terminal_result(self):
        self.result["arms"]["alternative"]["win"] = 0.
        with self.assertRaisesRegex(ValueError, "Missed"):
            design.validate(self.job, self.result)

    def test_nonfinite_feature_is_never_eligible_for_training(self):
        self.result["arms"]["alternative"]["digest"] = "b" * 64
        sample = dict(command="a", other="b", baseline={}, alternative=dict(x=float("nan")))
        with self.assertRaisesRegex(ValueError, "finite"):
            design.validate(self.job, dict(self.result, sample=sample))

    def test_masked_fast_learner_outside_passing_setup_keeps_hard(self):
        phase = dict(design.LEARNER, purchase="approved")
        self.assertEqual(design.HARD, design.routed(phase, 10, config()))

    def test_masked_fast_learner_inside_passing_setup_keeps_learner(self):
        phase = dict(design.LEARNER, purchase="approved")
        self.assertEqual(design.LEARNER, design.routed(phase, 10, dict(config(), priorEligible=[10])))
