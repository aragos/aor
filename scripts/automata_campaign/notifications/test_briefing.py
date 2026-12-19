"""Read-only briefing regressions against compact reproductions of the campaign reports."""
import json
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import briefing
else:
    import briefing


def snapshot():
    return dict(state="running", bank="replication", completedExecutions={"local": 12, "remote": 18},
                charged=33, limit=12_000_000,
                banks={"replication": dict(completed=10, size=39_360, section="purchase", sealed=False)})


def replication():
    result = dict(gain={"mean": -.0775}, left={"chaos": .531}, right={"chaos": .279},
                  oneEliminatedGain={"mean": -.0549}, survivorGain={"mean": -.0226})
    return dict(winners={"6": None},
                counts={"6": {"learner": dict(gain=-.0775, lower=-.084)}},
                diagnosis={"contrasts": {"learner": {"counts": {"6": result}}}})


class BriefingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "results").mkdir()
        self.status = snapshot()
        (self.root / "status.json").write_text(json.dumps(self.status))

    def render(self, previous=None):
        return briefing.render(self.root, self.status, previous or {})

    def publish(self, name, decision, section="purchase"):
        self.status["banks"][name] = dict(section=section, sealed=True, size=100, completed=100)
        self.status.pop("bank", None)
        path = self.root / "results" / (name + ".json")
        path.write_text(json.dumps(dict(design="test", manifest="test", decision=decision)))

    def test_unsealed_results_wait_even_if_file_exists(self):
        self.publish("replication", replication())
        self.status = snapshot()
        text = self.render()
        self.assertIn("10 of 39,360 deals", text)
        self.assertIn("30 games completed", text)
        self.assertIn("still pending", text)
        self.assertNotIn("53.1%", text)

    def test_new_replication_includes_contributions_and_uncertainty(self):
        self.publish("replication", replication())
        text = self.render(snapshot())
        self.assertIn("6p -7.75 pp (gain unconfirmed)", text)
        self.assertIn("-5.49 pp", text)
        self.assertIn("-2.26 pp", text)
        self.assertIn("53.1% of games vs 27.9%", text)
        self.assertIn(str(self.root / "status.json"), text)

    def test_previous_briefing_is_not_repeated(self):
        self.publish("replication", replication())
        previous = dict(self.status, completedExecutions={"local": 3})
        text = self.render(previous)
        self.assertIn("+27 since the last briefing", text)
        self.assertIn("No new development results", text)
        self.assertNotIn("-7.75", text)

    def test_sampling_and_ablation_are_separate(self):
        self.publish("purchase-2-fit", dict(eligible=8810, followUp={"6": "survival", "5": "economy"}))
        self.publish("purchase-ablation", dict(counts={"6": dict(
            survival=dict(gain=.04, lower=.01, changed=20),
            economy=dict(gain=0., lower=None, changed=0),
            candidate=dict(gain=.03, lower=.02, changed=10, unsafe=True))}))
        text = self.render()
        self.assertIn("near-Chaos choices at 6 players", text)
        self.assertIn("economic choices at 5 players", text)
        self.assertIn("8,810 eligible decisions", text)
        self.assertIn("+4.00 pp", text)
        self.assertIn("unchanged play", text)
        self.assertIn("safety veto", text)

    def test_sealed_qualification_not_read_before_terminal_gate(self):
        self.publish("screen", replication(), section="qualification")
        self.publish("final-incumbent", replication(), section="qualification")
        (self.root / "evaluation.json").write_text(json.dumps(dict(qualified=[6], counts={})))
        text = self.render()
        self.assertNotIn("Chaos in 53.1%", text)
        self.assertNotIn("Review the candidate", text)

    def test_terminal_evaluation_summarizes_actual_safety_decisions(self):
        self.status.update(state="complete", reason="Independent evaluation complete.")
        (self.root / "finished").touch()
        (self.root / "report.md").touch()
        evidence = dict(qualified=[3], counts={
            "3": dict(tests={"incumbent": {"gain": .03}}, cells=[2, 4]),
            "6": dict(tests={"incumbent": {"gain": .07}}, cells=[88],
                      chaos={"counter": dict(passed=False)})})
        (self.root / "evaluation.json").write_text(json.dumps(evidence))
        text = self.render()
        self.assertIn("3 players across 2 selected setups, +3.00 pp vs Hard, qualified", text)
        self.assertIn("keep Hard, Chaos safety requirement missed", text)
        self.assertIn(str(self.root / "report.md"), text)

    def test_briefing_caps_intermediate_comparisons(self):
        for number in range(25):
            self.publish(f"bid-{number}-test", dict(counts={
                "4": {"adjusted": {"gain": .02, "lower": .003}}}), "markets")
        text = self.render()
        self.assertEqual(text.count("4p +2.00 pp"), 10)
        self.assertIn("Further comparisons", text)

    def test_unreadable_summary_cannot_leak_error_contents(self):
        self.publish("replication", {"private": "must not appear"})
        text = self.render()
        self.assertIn("could not be read", text)
        self.assertNotIn("private", text)


if __name__ == "__main__":
    unittest.main()
