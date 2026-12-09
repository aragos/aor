import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import model_review
import ongoing


class ModelReviewTest(unittest.TestCase):
    def test_pilot_alternates_sources_and_preserves_human_proposals(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(ongoing.SCHEMA)
        db.execute("INSERT INTO proposals VALUES(1,'old','{}','{}','model',2)")
        db.execute("INSERT INTO trials VALUES(1,1,'release','runtime','hard','discovery',240,10,NULL,NULL,NULL)")
        built_in = {"priority": 0}
        model = {"priority": 2}
        human = {"priority": 1}

        self.assertEqual(
            model_review.order_pilot(db, [model, built_in, human], {"started": 0}),
            [human, built_in, model],
        )

    def test_model_submission_requires_exact_durable_review(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "model-review").mkdir()
            rule = {"family": "peaceful-market", "threshold": 65, "epoch": 2}
            review = {"trial": 12, "proposal": rule, "setup": {"count": 4}, "rationale": "Review"}
            (home / "model-review/trial-12.json").write_text(json.dumps(review))
            (home / "inbox").mkdir()
            model_review.publish(home, review)
            path = home / "inbox/model-review-12.json"
            payload = json.loads(path.read_text())

            self.assertEqual(model_review.inbox_priority(home, path, payload), model_review.MODEL_PRIORITY)
            with self.assertRaisesRegex(ValueError, "differs"):
                model_review.inbox_priority(home, path, dict(payload, rule=dict(rule, epoch=3)))

    def test_rejects_expansion_income_restriction_for_card_rule(self):
        with self.assertRaisesRegex(ValueError, "minIncomeGain"):
            ongoing.validate_rule({"family": "cash-card-surplus", "threshold": 32, "minIncomeGain": 2})


if __name__ == "__main__":
    unittest.main()
