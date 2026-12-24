"""Train an advantage model from matched, single-intervention development games.

Each deal contributes at most one independent difference. A missed opportunity stays in
the policy denominator. Calibration on a sampled alternative is only a development guide.
Recurring play with a full slate of actions is measured separately, in whole games.
"""
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import math

import learning


# Orient each comparison consistently even when the incumbent chose the higher value.
ANCHOR = {"bid": "amount", "expansion": "attack", "commodity": "sell",
          "black-death": "ownLoss", "leader": "play",
          "purchase": "survival.headroom", "names": None}
SEEDS = (0, 1, 2)
PARTITIONS = ("train", "tune", "check")


def _partition(seed):
    """Split origins 60/20/20, independently of worker, cadence, arm or winner."""
    digest = hashlib.sha256(f"strategy-split/v1/{seed}".encode()).digest()
    bucket = int.from_bytes(digest[:8], "big") % 5
    return ("train", "train", "train", "tune", "check")[bucket]


def _weight(seed, origin):
    """Bayesian bootstrap. Normalizing exponential weights cancels in scaled ridge."""
    digest = hashlib.sha256(f"strategy-weight/v1/{seed}/{origin}".encode()).digest()
    uniform = (int.from_bytes(digest[:6], "big") + 0.5) / 2**48
    return -math.log(uniform)


def _example(row):
    result = row["result"]
    sample = result["sample"]
    if sample is None:
        return {}, 0.
    arms = result["arms"]
    base, other = sample["baseline"], sample["alternative"]
    delta = {k: other.get(k, 0.) - base.get(k, 0.) for k in base.keys() | other.keys()}
    return delta, arms["alternative"]["win"] - arms["base"]["win"]


def _score(weights, delta):
    """The JVM folds the exported coefficients in lexicographic key order."""
    score = 0.
    for key, coefficient in weights.items():
        score += coefficient * delta.get(key, 0.)
    return score


@dataclass
class _Effects:
    deals: int = 0
    better: int = 0
    worse: int = 0
    mean: float = 0.
    ss: float = 0.

    def add(self, gain):
        self.deals += 1
        self.better += gain > 0
        self.worse += gain < 0
        diff = gain - self.mean
        self.mean += diff / self.deals
        self.ss += diff * (gain - self.mean)

    @property
    def se(self):
        n = self.deals
        return math.sqrt(self.ss / (n * (n - 1))) if n > 1 else None

    def summary(self):
        return dict(deals=self.deals, better=self.better, worse=self.worse,
                    gain=self.mean if self.deals else None, se=self.se)


class _Thresholds:
    """Streaming form of the pilot's mean minus one standard error tuning rule."""
    def __init__(self):
        self.trials = {t: _Effects() for t in (learning.OFF, *reversed(learning.THRESHOLDS))}
        self.switches = dict.fromkeys(self.trials, 0)

    def add(self, score, gain):
        for threshold, effects in self.trials.items():
            changed = score > threshold
            self.switches[threshold] += changed
            effects.add(gain if changed else 0.)

    def select(self):
        best, objective = learning.OFF, 0.
        for threshold, effects in self.trials.items():
            if self.switches[threshold] < learning.MIN_SWITCHES:
                continue
            value = effects.mean - effects.se
            if value > objective:
                best, objective = threshold, value
        return dict(self.trials[best].summary(), threshold=best, switches=self.switches[best])


def _direction(delta, anchor):
    amount = delta.get(anchor, 0.)
    return (amount > 0) - (amount < 0)


class _Split:
    """A depth-one tree on the first fit's oriented residuals, using training rows only.

    Each split asks whether the higher-anchor action also increases another feature.
    Draws count. Pairs with no difference in the anchor cannot answer this question.
    """
    def __init__(self):
        self.residual = [_Effects(), _Effects()]
        self.actual = [_Effects(), _Effects()]

    def add(self, increases, gain, residual):
        self.residual[increases].add(residual)
        self.actual[increases].add(gain)

    def improvement(self):
        left, right = self.residual
        if min(left.deals, right.deals) < learning.MIN_SWITCHES:
            return 0.
        return ((left.mean - right.mean) ** 2 * left.deals * right.deals
                / (left.deals + right.deals))


class _Calibration:
    """Choose thresholds on tuning origins and propose one split on training origins."""

    def __init__(self, weights, anchor):
        self.weights = weights
        self.anchor = anchor
        self.tuners = [_Thresholds() for _ in weights]
        self.candidates = {key: _Split() for key in weights[0] if anchor and key != anchor}

    def observe(self, row):
        split = _partition(row["seed"])
        if split == "tune":
            delta, gain = _example(row)
            for model, tuner in zip(self.weights, self.tuners):
                tuner.add(_score(model, delta), gain)
        elif split == "train" and self.candidates:
            delta, gain = _example(row)
            sign = _direction(delta, self.anchor)
            if sign:
                residual = sign * (gain - _score(self.weights[0], delta))
                for key, candidate in self.candidates.items():
                    candidate.add(sign * delta.get(key, 0.) > 0, sign * gain, residual)

    def freeze(self):
        feature = max(self.candidates, key=lambda k: self.candidates[k].improvement(), default=None)
        split = None
        if feature and self.candidates[feature].improvement() > 0:
            split = dict(anchor=self.anchor, feature=feature,
                         training=[x.summary() for x in self.candidates[feature].actual])
        tuning = [t.select() for t in self.tuners]
        models = [dict(weights=w, threshold=t["threshold"]) for w, t in zip(self.weights, tuning)]
        return dict(tuning=tuning, models=models, mechanism=split)


class _Check:
    """Hold the split, coefficients and thresholds fixed throughout the last pass."""

    def __init__(self, decision, refit):
        self.models = decision["models"]
        self.split = decision["mechanism"]
        self.checks = [_Effects() for _ in self.models]
        self.branches = [_Effects(), _Effects()]
        self.ablation = _Effects()
        self.example = None
        if self.split:
            self.reduced = refit(self.split["feature"])

    def observe(self, row):
        delta, gain = _example(row)
        use = [_score(model["weights"], delta) > model["threshold"] for model in self.models]
        for changed, check in zip(use, self.checks):
            check.add(gain if changed else 0.)
        if not self.split:
            return
        # Keep the same threshold to isolate refitting without the selected feature.
        reduced_use = _score(self.reduced, delta) > self.models[0]["threshold"]
        self.ablation.add(gain * (use[0] - reduced_use))
        sign = _direction(delta, self.split["anchor"])
        if not sign:
            return
        increases = sign * delta.get(self.split["feature"], 0.) > 0
        self.branches[increases].add(sign * gain)
        prediction = self.split["training"][increases]["gain"]
        if self.example is None and prediction * sign * gain < 0:
            self.example = dict(seed=row["seed"], increases=increases, gain=sign * gain)

    def summary(self):
        if self.split:
            _describe(self.split, self.branches, self.example, self.ablation)
        return [x.summary() for x in self.checks]


def _evaluate(rows, group, weights, anchor, refit):
    """Calibrate every group in one ledger pass, then audit all in one more pass."""
    if not all(math.isfinite(c) for slate in weights.values() for w in slate for c in w.values()):
        raise ValueError("Training produced a nonfinite coefficient")
    calibration = {key: _Calibration(slate, anchor) for key, slate in weights.items()}
    for row in rows():
        calibration[group(row)].observe(row)
    decisions = {key: cal.freeze() for key, cal in calibration.items()}
    checks = {key: _Check(decision, refit) for key, decision in decisions.items()}
    for row in rows():
        if _partition(row["seed"]) == "check":
            checks[group(row)].observe(row)
    for key, audit in checks.items():
        decisions[key]["check"] = audit.summary()
    return decisions


def _describe(split, branches, example, ablation):
    """Exploratory within-sample associations. A feature need not cause the observed effect."""
    left, right = branches
    predicted = [x["gain"] for x in split["training"]]
    testable = all(x.se and x.better + x.worse >= learning.MIN_SWITCHES for x in branches)
    if predicted[0] * predicted[1] >= 0:
        outcome = "no reversal predicted"
    elif not testable or any(abs(x.mean) <= 1.96 * x.se for x in branches):
        outcome = "inconclusive"
    elif all(x.mean * p > 0 for x, p in zip(branches, predicted)):
        outcome = "same reversal observed"
    else:
        outcome = "reversal contradicted"
    split.update(
        groups=["unchanged or decreased", "increased"],
        contrast="Higher anchor minus lower anchor. Groups describe the feature change.",
        check=[x.summary() for x in branches], outcome=outcome, counterexample=example,
        difference=right.mean - left.mean if left.deals and right.deals else None,
        differenceSE=math.hypot(left.se, right.se) if testable else None,
        fullMinusAblated=ablation.summary(),
    )


def _training(rows, family, group):
    """Accumulate only training labels, retaining all denominators including misses."""
    if family not in ANCHOR:
        raise ValueError(f"Unknown training family {family!r}")
    shards = [defaultdict(learning._Ridge) for _ in SEEDS]
    counts = defaultdict(lambda: {part: dict(deals=0, eligible=0) for part in PARTITIONS})
    for row in rows():
        key = group(row)
        split = _partition(row["seed"])
        counts[key][split]["deals"] += 1
        if row["result"]["sample"] is None:
            continue
        counts[key][split]["eligible"] += 1
        if split == "train":
            delta, gain = _example(row)
            for seed, table in zip(SEEDS, shards):
                table[key].add(delta, gain, _weight(seed, row["seed"]))
    return counts, shards


def train(rows, family):
    """Read the same ordered, validated development ledger at most three times.

    All gains are fractions of a win. Each model and corresponding diagnostic use the same
    seed index. Storage is bounded by the fixed adapter feature vocabulary, regardless of
    deal count. Tuning can return the pilot's finite abstention threshold for weak evidence.
    """
    def group(_):
        return None

    splits, shards = _training(rows, family, group)
    counts = splits[None]
    learners = [table[None] for table in shards]
    eligible = sum(x["eligible"] for x in counts.values())
    result = dict(family=family, splits=counts, eligible=eligible,
                  models=[], tuning=[], check=[], mechanism=None, seeds=list(SEEDS))
    weights = [learner.solve() for learner in learners]
    if not weights[0]:
        return result

    def refit(feature):
        return learners[0].solve(exclude=(feature,))

    decisions = _evaluate(rows, group, {None: weights}, ANCHOR[family], refit)
    return dict(result, **decisions[None])


LABELS = ("shared", "adjusted", "independent")
# The joint model fits each count's deviation with the same prior precision per feature.
# An action observed rarely at a given count consequently stays closer to the pooled fit.
DEVIATION_PENALTY = .1


def _pool(shards):
    """Combine per-count normal equations without duplicating the training examples.

    For action differences x and table size n, the joint regression uses x and a copy
    of x active only for n. Column (0, key) is shared. Column (n, key) adjusts it.
    Distinct counts have zero cross-products. Add a penalty on the adjustments equal
    to 10% of each feature's pooled sum of squares before the usual scaled ridge.
    """
    shared = learning._Ridge()
    joint = learning._Ridge()
    for count, shard in sorted(shards.items()):
        for key, row in shard.gram.items():
            shared.rhs[key] += shard.rhs[key]
            joint.rhs[count, key] = shard.rhs[key]
            for other, value in row.items():
                shared.gram[key][other] += value
                joint.gram[count, key][count, other] = value
                joint.gram[count, key][0, other] = value
                joint.gram[0, other][count, key] = value
    for key, row in shared.gram.items():
        joint.rhs[0, key] = shared.rhs[key]
        for other, value in row.items():
            joint.gram[0, key][0, other] = value
        for count, shard in shards.items():
            if key in shard.gram:
                joint.gram[count, key][count, key] += DEVIATION_PENALTY * row[key]
    return shared, joint.solve()


def _average(models):
    """All bootstrap weights are positive, so every replica has the same columns."""
    return {key: math.fsum(m[key] for m in models) / len(models) for key in models[0]}


def _coefficients(shards):
    pooled, joint = _pool(shards)
    shared = pooled.solve()
    coefficients = {}
    for count, learner in shards.items():
        # Fold interactions into ordinary weights. The JVM needs no count-specific features.
        adjusted = {key: joint[0, key] + joint.get((count, key), 0.) for key in shared}
        coefficients[count] = dict(shared=shared, adjusted=adjusted, independent=learner.solve())
    return pooled, coefficients


def by_count(rows, family):
    """Compare shared, count-adjusted and independent predictions on identical deals.

    Fit each strategy on three deterministic bootstrap samples and average coefficients
    before tuning a separate abstention threshold per player count. The exploratory
    split and feature ablation use the shared predictor within each count. Empty or
    weakly supported choices retain the finite OFF threshold. All models use original
    feature units and lexicographic order. Output count keys are JSON strings.
    """
    def group(row):
        return row["count"]

    counts, shards = _training(rows, family, group)
    fits = [_coefficients({n: table[n] for n in counts}) for table in shards]
    weights = {n: [_average([sample[n][label] for _, sample in fits]) for label in LABELS]
               for n in counts}

    def refit(feature):
        return _average([pooled.solve(exclude=(feature,)) for pooled, _ in fits])

    decisions = _evaluate(rows, group, weights, ANCHOR[family], refit)
    models = {label: {} for label in LABELS}
    details = {}
    for n, splits in sorted(counts.items()):
        key = str(n)
        decision = decisions[n]
        for field in ("models", "tuning", "check"):
            decision[field] = dict(zip(LABELS, decision[field]))
        for label, model in decision["models"].items():
            models[label][key] = model
        details[key] = dict(decision, splits=splits,
                            eligible=sum(x["eligible"] for x in splits.values()),
                            bootstrap=[sample[n] for _, sample in fits])
    return dict(family=family, seeds=list(SEEDS), models=models, counts=details,
                eligible=sum(x["eligible"] for x in details.values()))
