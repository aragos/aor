"""Paired purchase training and gate fixtures, independent of the JVM arena."""
import json
import unittest

if __package__:
    from . import learning
else:
    import learning


def option(command, win, **features):
    return {"command": command, "win": win, "features": features}


def origin(group, *options, had_an=False):
    return {"stage": "B", "group": group, "result": {"options": options, "hadAN": had_an}}


def compare(group, *wins):
    arms = ("hard", "purchase", "attack", "both") if group == "original" else (
        "hard", "purchase", "rule", "learner")
    return {"stage": "A" if group == "original" else "C", "group": group,
            "result": {"arms": {name: dict(win=win, switches=int(name != "hard"), opportunities=1)
                                for name, win in zip(arms, wins)}}}


class PurchaseLearningTest(unittest.TestCase):
    def test_fit_weights_origins_equally_even_when_different_numbers_of_choices(self):
        hard = option("pass", .5)
        rows = [origin("train", hard, option("a", 1, x=1)),
                origin("train", hard, option("b", 0, x=1), option("c", 0, x=1))]
        model = learning.fit(lambda: rows)
        self.assertEqual(0, model["weights"]["x"])

    def test_difference_model_drops_shared_features_and_uses_unscaled_coefficients(self):
        row = origin("train", option("a", 1, cost=10, time=5), option("b", 0, cost=110, time=5))
        model = learning.fit(lambda: [row])
        self.assertEqual({"cost"}, model["weights"].keys())
        self.assertAlmostEqual(-1 / 101, model["weights"]["cost"])

    def test_singular_inputs_are_regularized(self):
        row = origin("train", option("a", 0), option("b", 1, amount=1, twice=2))
        model = learning.fit(lambda: [row])
        self.assertAlmostEqual(1 / 2.01, model["weights"]["amount"])
        self.assertAlmostEqual(.5 / 2.01, model["weights"]["twice"])

    def test_final_games_and_tuning_deltas_cannot_enter_training(self):
        rows = [origin("train", option("a", 0), option("b", 1, x=1)),
                origin("tune", option("a", 1), option("b", 0, y=1)),
                compare("familiar", 1, 0, 0, 0)]
        model = learning.fit(lambda: rows)
        self.assertEqual({"x"}, model["weights"].keys())

    def test_exclusion_fit_uses_full_cooffer_flag_even_for_unsampled_moves(self):
        positive = [option("a", 0), option("b", 1, x=1)]
        negative = [option("a", 1), option("b", 0, x=1)]
        training = [origin("train", *positive), origin("train", *negative, had_an=True)]
        tune = [origin("tune", *positive), origin("tune", *negative, had_an=True)] * 40
        model = learning.fit(lambda: training + tune)
        self.assertEqual(-1, model["unseenAN"]["mean"])
        self.assertEqual(40, model["tuning"]["withoutAN"]["deals"])

    def test_abstention_is_finite_and_preserves_ineligible_deals(self):
        model = learning.fit(lambda: [origin("train"), origin("tune")])
        self.assertEqual(0, model["tuning"]["learner"]["switches"])
        self.assertEqual(1, model["tuning"]["learner"]["deals"])
        self.assertEqual(learning.OFF, json.loads(json.dumps(model, allow_nan=False))["threshold"])

    def test_threshold_skips_harmful_small_changes(self):
        pairs = [(.5, 1), (.01, -.5), (.02, -.5)] * 40
        result = learning._tune(pairs)
        self.assertAlmostEqual(1 / 3, result["mean"])
        self.assertEqual(40, result["switches"])

    def test_sparse_tuning_support_retains_hard(self):
        self.assertEqual(learning.OFF, learning._tune([(.5, 1)] * 29)["threshold"])

    def test_tie_prefers_first_alternative_regardless_of_its_outcome(self):
        options = [option("pass", 0), option("a", 0, x=1), option("b", 1, x=1)]
        self.assertEqual((.5, 0), learning._best(options, {"x": .5}))

    def test_first_mechanism_contrast_only_counts_once_per_deal(self):
        rows = [origin("tune", option("a", 0, savings=10), option("b", .5, routes=1),
                       option("c", 1, routes=1))]
        model = learning.fit(lambda: rows)
        self.assertEqual(-.5, model["mechanism"]["unfunded"]["mean"])
        self.assertEqual(0, model["mechanism"]["funded"]["deals"])

    def test_measurements_keep_only_matched_futures_then_weight_deals_equally(self):
        def future(cash):
            start = dict(cash=cash, advances=1, markers=2, misery=0) if cash is not None else None
            return {"expansion": start, "nextBid": None}

        def measured(cash):
            follow = dict(option("a", 1, unlocked=1), outcomes=[future(x) for x in cash])
            route = dict(option("b", 0, routes=1), outcomes=[future(0) for _ in cash])
            return origin("tune", follow, route)

        model = learning.fit(lambda: [measured([20, None]), measured([10, 10])])
        cash = next(r for r in model["phases"] if r["field"] == "cash")
        self.assertEqual(15, cash["delta"])

    def test_original_interaction_subtracts_both_effects(self):
        rows = [compare("original", .5, .75, .75, 0)]
        self.assertIn("Interaction | 1 | 0 | 1 | -100.00", learning.report(lambda: rows, None))

    def test_report_rejects_concentrated_loss_despite_overall_gain(self):
        rows = [compare(group, 0, 0, 0, 1) for group in ("familiar", "setup", "choice", "rival")]
        rows.append(compare("joint", 1, 0, 0, 0))
        report = learning.report(lambda: rows, learning.fit(lambda: rows))
        self.assertIn("screen missed", report)
        self.assertIn("weakest comparison was joint", report)

    def test_successful_pilot_only_recommends_review(self):
        rows = [compare(group, 0, 0, 0, 1) for group in ("familiar", *learning.WITHHELD)]
        self.assertIn("Pilot screen passed", learning.report(lambda: rows, None))


if __name__ == "__main__":
    unittest.main()
