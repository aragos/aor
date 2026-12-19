"""Paired training, deterministic splits and development-only diagnostics."""
import json
import unittest

import fit
import learning


def pair(seed, gain, base, other):
    arms = dict(base=dict(win=max(0., -gain)), alternative=dict(win=max(0., gain)))
    sample = dict(baseline=base, alternative=other, command="original", other="changed")
    return dict(seed=seed, result=dict(arms=arms, sample=sample))


def reversal(seed, anchor="amount"):
    """A higher bid helps only when it funds another market, with occasional exceptions."""
    funded = seed % 2
    gain = (1 if funded else -1) * (-1 if seed % 7 == 0 else 1)
    high = {anchor: 2, "funded": funded, "constant": 42}
    low = {anchor: 1, "funded": 0, "constant": 42}
    if seed % 3 == 0:
        return pair(seed, -gain, high, low)
    return pair(seed, gain, low, high)


def examples(anchor="amount", contrast=False):
    for seed in range(1400):
        row = reversal(seed, anchor)
        if contrast and fit._partition(seed) == "check":
            result = row["result"]["arms"]
            result["base"], result["alternative"] = result["alternative"], result["base"]
        yield row


class TrainingTest(unittest.TestCase):
    def test_no_eligible_origin_yields_no_candidate(self):
        missed = dict(seed=1, result=dict(sample=None))
        result = fit.train(lambda: iter([missed]), "bid")
        self.assertEqual(0, result["eligible"])
        self.assertEqual([], result["models"])

    def test_shared_context_without_action_differences_yields_no_candidate(self):
        seed = next(i for i in range(100) if fit._partition(i) == "train")
        sample = pair(seed, .5, {"tokens": 1}, {"tokens": 1})
        result = fit.train(lambda: iter([sample]), "expansion")
        self.assertEqual([], result["models"])

    def test_repeated_fits_produce_equal_finite_json(self):
        def encode():
            return json.dumps(fit.train(examples, "bid"), allow_nan=False)
        self.assertEqual(encode(), encode())

    def test_three_reweightings_fit_distinct_models(self):
        result = fit.train(examples, "bid")
        coefficients = {model["weights"]["amount"] for model in result["models"]}
        self.assertEqual(3, len(coefficients))

    def test_differencing_removes_a_shared_context_feature(self):
        trained = fit.train(examples, "bid")
        for model in trained["models"]:
            self.assertNotIn("constant", model["weights"])

    def test_check_outcomes_cannot_affect_the_models_or_the_proposed_split(self):
        expected = fit.train(examples, "bid")
        reversed_test = fit.train(lambda: examples(contrast=True), "bid")
        self.assertEqual(expected["models"], reversed_test["models"])
        self.assertEqual(expected["tuning"], reversed_test["tuning"])
        self.assertEqual(expected["mechanism"]["training"], reversed_test["mechanism"]["training"])
        self.assertEqual("reversal contradicted", reversed_test["mechanism"]["outcome"])

    def test_orients_both_signs_of_an_action_delta_before_testing_the_reversal(self):
        effect = fit.train(examples, "bid")["mechanism"]
        self.assertEqual("same reversal observed", effect["outcome"])
        self.assertEqual("funded", effect["feature"])
        self.assertGreater(effect["difference"], 1.)
        self.assertIsNotNone(effect["counterexample"])

    def test_dropping_the_underlying_signal_harms_held_out_policy_advantage(self):
        effect = fit.train(examples, "bid")["mechanism"]
        self.assertGreater(effect["fullMinusAblated"]["gain"], .1)

    def test_unsupported_diagnostic_is_inconclusive(self):
        rows = [row for row in examples("attack") if fit._partition(row["seed"]) != "check"]
        result = fit.train(lambda: iter(rows), "expansion")
        self.assertEqual("inconclusive", result["mechanism"]["outcome"])
        self.assertIsNone(result["mechanism"]["difference"])

    def test_missed_opportunities_are_counted_in_the_denominator(self):
        def with_misses():
            for row in examples("sell"):
                if row["seed"] % 5 == 0:
                    row["result"]["sample"] = None
                yield row
        result = fit.train(with_misses, "commodity")
        self.assertEqual(1120, result["eligible"])
        for split, field in (("tune", "tuning"), ("check", "check")):
            self.assertEqual(result["splits"][split]["deals"], result[field][0]["deals"])

    def test_name_control_keeps_the_command_keys_and_makes_no_mechanism_claim(self):
        def rows():
            return (pair(seed, 1., {"name.pass": 1}, {"name.N": 1}) for seed in range(1000))
        result = fit.train(rows, "names")
        self.assertEqual(["name.N", "name.pass"], list(result["models"][0]["weights"]))
        self.assertIsNone(result["mechanism"])

    def test_no_reward_signal_disables_the_override(self):
        data = [pair(seed, 0., {}, {"amount": 1}) for seed in range(1000)]
        result = fit.train(lambda: iter(data), "bid")
        self.assertTrue(all(m["threshold"] == learning.OFF for m in result["models"]))

    def test_streaming_tuner_matches_pilot_on_threshold_ties_and_losses(self):
        changes = [(.05, .5), (.005, -1.), (.2, 1.), (.01, 0.), (.01, -1.)] * 40
        tuner = fit._Thresholds()
        for score, gain in changes:
            tuner.add(score, gain)
        selected = tuner.select()
        pilot = learning._tune(changes)
        self.assertEqual(pilot["threshold"], selected["threshold"])
        self.assertEqual(pilot["switches"], selected["switches"])
        self.assertAlmostEqual(pilot["mean"], selected["gain"])


def conflicting_bids():
    """Increasing the bid helps at smaller tables and hurts at six seats."""
    for count, gain in ((3, .9), (4, .8), (5, .7), (6, -.9)):
        for i in range(700):
            seed = 4 * i + count
            row = (pair(seed, gain, {}, {"amount": 1}) if i % 2 else
                   pair(seed, -gain, {"amount": 1}, {}))
            yield dict(row, count=count)


def purchases():
    return (dict(row, count=6) for row in examples("survival.headroom"))


class ByCountTest(unittest.TestCase):
    def test_pooled_coefficients_have_independent_abstention_thresholds(self):
        models = fit.by_count(conflicting_bids, "bid")["models"]["shared"]
        self.assertEqual({"3", "4", "5", "6"}, set(models))
        self.assertEqual(models["4"]["weights"], models["6"]["weights"])
        self.assertLess(models["4"]["threshold"], learning.OFF)
        self.assertEqual(learning.OFF, models["6"]["threshold"])

    def test_count_adjustment_can_reverse_a_bid_with_shrinkage(self):
        models = fit.by_count(conflicting_bids, "bid")["models"]
        weights = models["adjusted"]["6"]["weights"]
        self.assertEqual(["amount"], list(weights))
        self.assertLess(weights["amount"], 0.)
        self.assertGreater(weights["amount"], models["independent"]["6"]["weights"]["amount"])
        self.assertLess(models["adjusted"]["6"]["threshold"], learning.OFF)

    def test_streamed_normal_equations_match_explicit_interaction_features(self):
        shards = {3: learning._Ridge(), 6: learning._Ridge()}
        joint = learning._Ridge()
        shared = learning._Ridge()
        for count, delta, gain in ((3, {"amount": 1, "reserve": 4}, .5),
                                   (3, {"reserve": 1}, -.5),
                                   (6, {"amount": -1}, 1)):
            shards[count].add(delta, gain, 1.)
            shared.add(delta, gain, 1.)
            both = {(n, key): x for n in (0, count) for key, x in delta.items()}
            joint.add(both, gain, 1.)
        for n, shard in shards.items():
            for key in shard.gram:
                penalty = fit.DEVIATION_PENALTY * shared.gram[key][key]
                joint.add({(n, key): 1.}, 0., penalty)

        pooled, adjusted = fit._pool(shards)
        self.assertEqual(shared.solve(), pooled.solve())
        self.assertEqual(joint.solve(), adjusted)

    def test_a_count_without_opportunities_cannot_borrow_another_counts_threshold(self):
        def rows():
            yield from purchases()
            yield dict(count=3, seed=2000, result=dict(sample=None))
        result = fit.by_count(rows, "purchase")
        self.assertEqual(0, result["counts"]["3"]["eligible"])
        self.assertEqual({}, result["models"]["independent"]["3"]["weights"])
        for model in result["models"].values():
            self.assertEqual(learning.OFF, model["3"]["threshold"])

    def test_no_eligible_deals_preserves_all_three_abstentions(self):
        missed = dict(count=5, seed=1, result=dict(sample=None))
        result = fit.by_count(lambda: iter([missed]), "expansion")
        self.assertEqual(0, result["eligible"])
        self.assertEqual({"shared", "adjusted", "independent"}, set(result["models"]))
        for model in result["models"].values():
            self.assertEqual({"5": {"weights": {}, "threshold": learning.OFF}}, model)

    def test_misses_remain_in_each_counts_denominators(self):
        def rows():
            for row in conflicting_bids():
                if row["seed"] % 5 == 0:
                    row["result"]["sample"] = None
                yield row
        result = fit.by_count(rows, "bid")
        self.assertEqual(2240, result["eligible"])
        for detail in result["counts"].values():
            self.assertEqual(560, detail["eligible"])
            for split, field in (("tune", "tuning"), ("check", "check")):
                for model in detail[field].values():
                    self.assertEqual(detail["splits"][split]["deals"], model["deals"])

    def test_survival_split_detects_a_reversal_and_reports_a_counterexample(self):
        mechanism = fit.by_count(purchases, "purchase")["counts"]["6"]["mechanism"]
        self.assertEqual("survival.headroom", mechanism["anchor"])
        self.assertEqual("funded", mechanism["feature"])
        self.assertEqual("same reversal observed", mechanism["outcome"])
        self.assertGreater(mechanism["fullMinusAblated"]["gain"], .1)
        self.assertIsNotNone(mechanism["counterexample"])

    def test_changed_audit_payoffs_cannot_change_fits_thresholds_or_split_proposal(self):
        def reversed_check():
            return (dict(row, count=6) for row in examples("survival.headroom", contrast=True))
        expected = fit.by_count(purchases, "purchase")["counts"]["6"]
        actual = fit.by_count(reversed_check, "purchase")["counts"]["6"]
        for field in ("bootstrap", "models", "tuning"):
            self.assertEqual(expected[field], actual[field])
        self.assertEqual(expected["mechanism"]["training"], actual["mechanism"]["training"])
        self.assertEqual("reversal contradicted", actual["mechanism"]["outcome"])

    def test_all_counts_share_three_streaming_passes(self):
        passes = []

        def rows():
            passes.append(1)
            return conflicting_bids()

        fit.by_count(rows, "bid")
        self.assertEqual(3, len(passes))

    def test_repeated_fits_produce_equal_finite_json(self):
        def encode():
            return json.dumps(fit.by_count(conflicting_bids, "bid"), allow_nan=False)
        self.assertEqual(encode(), encode())


if __name__ == "__main__":
    unittest.main()
