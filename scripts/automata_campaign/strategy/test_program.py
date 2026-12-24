"""Exercise full-sized plans with small, balanced, synthetic comparison receipts."""
import asyncio
from collections import Counter
from copy import deepcopy
import json
import unittest

import design
import experiments
import learning
import program
import progress
import purchases
from test_diagnosis import arm


# Seats, setups, familiar setups, selected setups maximizing final sample rounding.
INVENTORY = ((3, 64, 48, 56), (4, 60, 46, 53), (5, 56, 44, 55), (6, 48, 40, 42))


def configuration():
    cells = [dict(count=count, map="standard", drawThree=i >= familiar)
             for count, size, familiar, _ in INVENTORY for i in range(size)]
    return dict(cells=cells, leads=[], priorEligible=[64], smoke=False,
                streams=dict(offset=7, stride=9, mix=31))


def worst_mask():
    result = []
    start = 0
    for _, size, _, selected in INVENTORY:
        result.extend(range(start, start + selected))
        start += size
    return result


def fake_fit(family, abstain):
    def model(i):
        return dict(weights={family: i, "economy.tokenChange": .002, "survival.headroom": .01},
                    threshold=learning.OFF if abstain else 0.)
    if family == "names":
        return dict(models=[model(i) for i in range(3)])
    return dict(models={label: {n: model(i) for n in design.COUNTS}
                        for i, label in enumerate(("shared", "adjusted", "independent"))})


class SimulatedRun:
    """Keep the real paired, development and final decision rules. Skip expensive games."""
    def __init__(self, *, planned=(3, 4, 5, 6), eligible=None, abstain=False, fail=()):
        self.config = configuration()
        self.planned = planned
        self.eligible = worst_mask() if eligible is None else eligible
        self.abstain = abstain
        self.fail = fail
        self.banks = {}
        self.events = []
        self.sealed = {}
        self.costs = Counter()
        self.decisions = {}

    def pin(self, name, decision):
        self.events.append(name)
        self.sealed[name] = deepcopy(decision)

    def cpu_seconds(self, *names):
        return 1.

    def summaries(self, name, spec):
        for group in spec["layout"]:
            n = group["count"]
            best = {"purchase-controls": "adaptive", "joint-markets": "both",
                    "purchase-ablation": "baseline" if n in self.planned else "candidate",
                    "joint-cards": "candidate", "ablation": "candidate",
                    "confirm": "candidate"}.get(name, "adjusted")
            for index in range(12):
                def make_arm(key):
                    inactive = (key in ("hard", "base", "trajectory")
                                or name == "confirm" and n in self.fail)
                    win = int(not inactive and index < (9 if key == best else 3))
                    if name == "purchase-controls" and n == 6 and key == "learner" and not win:
                        return dict(arm(0, "advance", fatalOverride=1), digest=key)
                    return dict(arm(win), digest=key)
                arms = {key: make_arm(key) for key in spec["arms"]}
                for seat in range(n):
                    yield dict(cell=group["ids"][0], count=n, seat=seat, withheld=False,
                               seed=index * n + seat, roster=group["roster"], result=dict(arms=arms))

    async def bank(self, name, section, spec, summarize):
        self.events.append(name)
        if name in self.banks:
            raise AssertionError(f"Unexpected repeat of {name}")
        self.banks[name] = deepcopy(spec)
        self.costs[section] += spec["size"] * spec["cost"]
        if spec["family"]:
            return fake_fit(spec["family"], self.abstain)
        if name == "screen":
            return dict(eligible=self.eligible)
        decision = summarize(lambda: self.summaries(name, spec))
        self.decisions[name] = decision
        return json.loads(json.dumps(decision, sort_keys=True))

    def rows(self, name, spec):
        self.events.append("read-" + name)
        for group in spec["layout"]:
            # At least 320 all-survivor pairs per roster for the finite-sample safety test.
            count = group["count"]
            number = len(group["ids"]) * count
            for i in range(max(4, (320 + number - 1) // number)):
                for index in group["ids"]:
                    arms = {key: arm(i % 2 if key == "candidate" else 0) for key in spec["arms"]}
                    for seat in range(count):
                        yield dict(seed=i, seat=seat, cell=index, roster=group["roster"],
                                   count=count, withheld=design.withheld(self.config["cells"][index]),
                                   result=dict(arms=arms))


class ProgramTest(unittest.TestCase):
    def test_worst_case_section_and_total_charges(self):
        run = SimulatedRun()
        asyncio.run(program.execute(run))
        for name in ("bid-3-test", "expansion-3-test", "commodity-3-test", "reply-test",
                     "black-death-3-test", "leader-3-test",
                     "purchase-2-test", "purchase-ablation", "joint-markets", "joint-cards",
                     "ablation", "confirm"):
            self.assertIn(name, run.banks)
        for name, spec in run.banks.items():
            if name != "screen" and not name.startswith("final-"):
                self.assertLessEqual(spec["size"] * spec["cost"], 200_000, name)
        for section, cost in run.costs.items():
            self.assertLessEqual(cost, design.LIMITS[section], section)
        self.assertEqual(run.costs["qualification"], 2_988_045)
        self.assertLessEqual(sum(run.costs.values()), 11_000_000)

    def test_all_counts_without_holdout_or_counter_in_development(self):
        run = SimulatedRun(eligible=[])
        asyncio.run(program.execute(run))
        self.assertEqual(run.banks["replication"]["size"], 19_200 + 168 * 120)
        for name, spec in run.banks.items():
            if name in ("replication", "screen"):
                continue
            self.assertEqual({g["count"] for g in spec["layout"]}, {3, 4, 5, 6})
            for group in spec["layout"]:
                self.assertNotEqual(group["roster"], "counter", name)
                self.assertFalse(any(design.withheld(run.config["cells"][i]) for i in group["ids"]))
                self.assertEqual(0, group["deals"] % group["count"])
                self.assertGreaterEqual(group["deals"], 2 * group["count"])

    def test_learning_second_round_samples_first_round_policy(self):
        run = SimulatedRun(eligible=[])
        asyncio.run(program.execute(run))
        first, second = (run.banks[f"purchase-{i}-fit"] for i in (1, 2))
        self.assertEqual(first["arms"]["base"], design.HARD)
        self.assertEqual(first["followUp"]["6"], "survival")
        self.assertEqual(first["followUp"]["4"], "ordinary")
        self.assertEqual(second["arms"]["base"], run.banks["purchase-1-test"]["arms"]["adjusted"])
        self.assertEqual(second["followUp"]["6"], "ordinary")

    def test_new_forecast_ablations_preserve_existing_weights(self):
        run = SimulatedRun(eligible=[])
        asyncio.run(program.execute(run))
        arms = run.banks["purchase-ablation"]["arms"]
        for key, feature in (("survival", "survival.headroom"), ("economy", "economy.tokenChange")):
            def weights(label):
                return arms[label]["byCount"]["6"]["policies"]["purchase"]["weights"]
            expected = weights("candidate").copy()
            del expected[feature]
            self.assertEqual(expected, weights("without-" + key))

    def test_confirmation_keeps_hard_only_where_it_failed(self):
        run = SimulatedRun(eligible=[], fail=(5, 6))
        asyncio.run(program.execute(run))
        candidate = run.sealed["candidate"]["controller"]["byCount"]
        self.assertEqual([n for n, p in candidate.items() if p == design.HARD], ["5", "6"])

    def test_integrated_reversion_changes_only_purchase_policy(self):
        run = SimulatedRun(eligible=[], planned=(3, 6))
        asyncio.run(program.execute(run))
        arms = run.banks["ablation"]["arms"]
        for n in design.COUNTS:
            base = experiments.policy(arms["candidate"], n)
            reverted = experiments.policy(arms["without-purchase"], n)
            self.assertEqual(reverted["purchase"], "hard")
            self.assertEqual(set(reverted["policies"]), {"bid", "commodity", "expansion", "black-death", "leader"})
            self.assertEqual(reverted["policies"], experiments.trim(base, "purchase")["policies"])

    def test_cards_compare_components_and_joint_play_on_the_same_background(self):
        run = SimulatedRun(eligible=[])
        asyncio.run(program.execute(run))
        arms = run.banks["joint-cards"]["arms"]
        self.assertEqual(set(arms), {"candidate", "base", "black-death", "leader", "commodity"})
        for n in design.COUNTS:
            combined = experiments.policy(arms["candidate"], n)
            base = experiments.policy(arms["base"], n)
            for family in design.CARD_FAMILIES:
                single = experiments.component(base, family, combined["policies"][family])
                self.assertEqual(experiments.policy(arms[family], n), single)
                removed = run.banks["ablation"]["arms"]["without-" + family]
                self.assertEqual(experiments.policy(removed, n), experiments.trim(combined, family))

    def test_leader_priority_keeps_the_other_card_experiments(self):
        run = SimulatedRun(abstain=True)
        run.config["leads"] = ["leader"]
        asyncio.run(program.cards(run, design.HARD))
        self.assertEqual(run.events[:3], ["leader-1-fit", "black-death-1-fit", "commodity-1-fit"])

    def test_black_death_samples_first_opportunity_on_every_deal(self):
        config = configuration()
        spec = experiments.sample_plan(config, design.HARD, "black-death")
        probes = [design.job(config, spec, 1, i, {})["sample"] for i in range(32)]
        self.assertEqual({0}, {p["skip"] for p in probes})
        self.assertGreater(len({p["salt"] for p in probes}), 1)

    def test_qualification_locks_all_groups_before_reading_independent_results(self):
        run = SimulatedRun(planned=(3, 6))
        result = asyncio.run(program.execute(run))
        finals = {k: v for k, v in run.banks.items() if k.startswith("final-")}
        self.assertEqual(run.events[run.events.index("candidate"):][:3], ["candidate", "screen", "selection"])
        first_read = min(i for i, name in enumerate(run.events) if name.startswith("read-"))
        self.assertEqual(run.events[run.events.index("selection") + 1:first_read], list(finals))
        self.assertEqual(run.sealed["selection"]["designs"], design.fingerprint(finals))
        self.assertEqual(result["final"]["qualified"], [3, 4, 5, 6])
        self.assertEqual(result["final"]["transfer"], [3, 4, 5, 6])
        self.assertEqual(set(result["final"]["diagnoses"]), set(finals))

    def test_extra_compute_compared_only_where_used(self):
        run = SimulatedRun(planned=(3, 6))
        asyncio.run(program.execute(run))
        planned = run.banks["final-planning"]
        self.assertEqual([g["count"] for g in planned["layout"]], [3, 6])
        self.assertEqual([g["count"] for g in run.banks["final-incumbent"]["layout"]], [4, 5])
        for name, spec in run.banks.items():
            if name.startswith("final-"):
                self.assertEqual("cheap" in spec["arms"], name == "final-planning")
                self.assertEqual(spec["opponent"], run.sealed["candidate"]["controller"])
        job = design.job(run.config, planned, 0, 0, {})
        self.assertEqual(job["arms"]["cheap"]["purchase"], "guarded")
        self.assertEqual(job["arms"]["candidate"]["purchase"], "adaptive")

    def test_no_finals_after_empty_screen(self):
        run = SimulatedRun(eligible=[])
        result = asyncio.run(program.execute(run))
        self.assertEqual(result["final"]["qualified"], [])
        self.assertEqual(run.sealed["selection"]["sizes"], {})
        self.assertEqual(run.costs["qualification"], 228 * 1_800 * 2)

    def test_failed_confirmation_cannot_spend_evaluation_reserve(self):
        run = SimulatedRun(fail=(3, 4, 5, 6))
        result = asyncio.run(program.execute(run))
        self.assertIsNone(result["final"])
        self.assertEqual(run.events[-1], "confirm")
        self.assertEqual(run.costs["qualification"], 0)

    def test_rehearsal_cannot_qualify(self):
        run = SimulatedRun()
        run.config["smoke"] = True
        result = asyncio.run(program.execute(run))
        self.assertIsNone(result["final"])
        self.assertEqual(run.events, ["replication", "sample-names", "sample-purchase",
                                      "sample-bid", "sample-expansion", "sample-black-death",
                                      "sample-leader", "sample-commodity"])
        self.assertFalse(run.sealed)
        self.assertEqual({3, 4, 5, 6}, {g["count"] for g in run.banks["replication"]["layout"]})
        self.assertEqual(run.costs["purchase"], 220)

    def test_abstaining_models_allow_guarded_followups_and_retire_after_two_misses(self):
        run = SimulatedRun(abstain=True, eligible=[])
        asyncio.run(program.execute(run))
        self.assertEqual(experiments.policy(run.banks["purchase-2-fit"]["arms"]["base"], "6"),
                         purchases.GUARDED)
        for family in ("bid", "expansion", "commodity", "black-death", "leader"):
            self.assertEqual([k for k in run.banks if k.startswith(family + "-")],
                             [family + "-1-fit", family + "-2-fit"])
        self.assertNotIn("joint-markets", run.banks)
        self.assertNotIn("joint-cards", run.banks)

    def test_summary_links_follow_ups_and_locked_independent_evidence(self):
        run = SimulatedRun(planned=(3, 6))
        final = asyncio.run(program.execute(run))["final"]
        run.status = lambda: dict(banks={name: dict(sealed=True, section="purchase")
                                        for name in run.decisions if not name.startswith("final-")})
        run.summary = run.decisions.__getitem__
        report = progress.diagnostics(run, final)
        self.assertIn("Block fatal overrides", report)
        self.assertIn("Keep survival forecasts", report)
        self.assertIn("Keep learned purchases with other decisions fixed", report)
        self.assertIn("Keep Black Death timing and targeting", report)
        self.assertIn("Keep leader timing and protection", report)
        self.assertIn("results/final-planning.md", report)

    def test_follow_up_changes_sampled_states_on_identical_origins(self):
        config = configuration()
        def samples(emphasis):
            options = dict.fromkeys(design.COUNTS, emphasis)
            spec = experiments.sample_plan(config, design.HARD, "purchase", follow_up=options)
            return [design.job(config, spec, 10, i, {}) for i in range(128)]
        risk = samples("survival")
        economy = samples("economy")
        self.assertEqual([j["seed"] for j in risk], [j["seed"] for j in economy])
        self.assertEqual({j["sample"]["focus"] for j in risk}, {"danger", "ordinary", "late"})
        self.assertEqual({j["sample"]["focus"] for j in economy}, {"economy", "ordinary", "late"})

    def test_veto_prevents_unsafe_win_gain_displacing_another_policy(self):
        good = dict(gain=.02, lower=.01, unsafe=False)
        bad = dict(gain=.09, lower=.08, unsafe=True)
        effects = {"risky": bad, "safe": good}
        self.assertEqual(experiments.strongest(effects, effects), "safe")
