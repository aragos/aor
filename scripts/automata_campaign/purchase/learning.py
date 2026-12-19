"""Offline purchase pilot. One row is an independent deal, including all of its paired arms."""

import math
from collections import Counter, defaultdict
from statistics import fmean


OFF = 1e100  # Finite JSON threshold, safely above any score on the bounded purchase features.
THRESHOLDS = (0, .005, .01, .02, .05, .1)
MIN_SWITCHES = 30
PENALTY = .01
OPPORTUNITY = {"followups", "unlocked", "savings", "routes", "fundedRoutes",
               "earlyRoutes", "routeValue", "futureCredit"}
A, N = "buy-advance A", "buy-advance N"
WITHHELD = ("setup", "rival", "choice", "joint")


def _deltas(option, hard):
    """A cost shared by all alternatives cancels. Hard always has advantage zero."""
    other, base = option["features"], hard["features"]
    return {key: other.get(key, 0) - base.get(key, 0) for key in other.keys() | base.keys()}


class _Ridge:
    """Streaming weighted normal equations over within-position differences, no intercept."""

    def __init__(self):
        self.gram = defaultdict(lambda: defaultdict(float))
        self.rhs = defaultdict(float)

    def add(self, delta, gain, weight):
        active = [(key, value) for key, value in delta.items() if value]
        for key, value in active:
            row = self.gram[key]
            scaled = weight * value
            self.rhs[key] += scaled * gain
            for other, x in active:
                row[other] += scaled * x

    def solve(self, exclude=()):
        """Scale by each column's L2 norm, solve by Cholesky, export in original units."""
        keys = sorted(key for key in self.gram if key not in exclude)
        scale = [math.sqrt(self.gram[key][key]) for key in keys]
        lower, y = [], []
        for i, key in enumerate(keys):
            row = []
            for j in range(i):
                cross = self.gram[key][keys[j]] / (scale[i] * scale[j])
                residual = cross - sum(a * b for a, b in zip(row, lower[j]))
                row.append(residual / lower[j][j])
            diagonal = math.sqrt(1 + PENALTY - sum(x * x for x in row))
            rhs = self.rhs[key] / scale[i] - sum(a * b for a, b in zip(row, y))
            y.append(rhs / diagonal)
            lower.append(row + [diagonal])
        for i in reversed(range(len(keys))):
            correction = sum(lower[j][i] * y[j] for j in range(i + 1, len(keys)))
            y[i] = (y[i] - correction) / lower[i][i]
        return {key: y[i] / scale[i] for i, key in enumerate(keys)}


def _training(rows):
    """Fit to the proposed slate, with equal weight per origin, including paired ties."""
    full, unseen, names = _Ridge(), _Ridge(), _Ridge()
    for result in _origins(rows, "train"):
        options = result["options"]
        if len(options) < 2:
            continue
        hard = options[0]
        weight = 1 / (len(options) - 1)
        for option in options[1:]:
            gain = option["win"] - hard["win"]
            delta = _deltas(option, hard)
            full.add(delta, gain, weight)
            if not result["hadAN"]:
                unseen.add(delta, gain, weight)
            names.add({option["command"]: 1, hard["command"]: -1}, gain, weight)
    return {"learner": full.solve(), "withoutAN": unseen.solve(),
            "withoutOpportunity": full.solve(OPPORTUNITY), "namesOnly": names.solve()}


def _origins(rows, group):
    for row in rows():
        if row["stage"] == "B" and row["group"] == group:
            yield row["result"]


def _best(options, weights, names=False):
    """Mirror the Java selector's order of operations and first-maximum tie break."""
    hard = options[0]
    top, gain = -math.inf, 0
    for option in options[1:]:
        if names:
            score = weights.get(option["command"], 0) - weights.get(hard["command"], 0)
        else:
            score = 0.
            for key, coefficient in weights.items():
                diff = option["features"].get(key, 0) - hard["features"].get(key, 0)
                score += coefficient * diff
        if score > top:
            top, gain = score, option["win"] - hard["win"]
    return top, gain


def _stats(values):
    """Nominal paired normal interval in win-share units. Keep sparse results visible."""
    n = len(values)
    if not n:
        return {"deals": 0}
    mean = fmean(values)
    better = sum(x > 0 for x in values)
    worse = sum(x < 0 for x in values)
    result = dict(deals=n, mean=mean, better=better, worse=worse)
    if n > 1:
        se = math.sqrt(math.fsum((x - mean) ** 2 for x in values) / (n * (n - 1)))
        result.update(se=se, ci95=[mean - 1.96 * se, mean + 1.96 * se])
    return result


def _selected(pairs, threshold):
    return dict(_stats([gain if score > threshold else 0 for score, gain in pairs]),
                threshold=threshold, switches=sum(score > threshold for score, _ in pairs))


def _tune(pairs):
    """Maximize mean gain minus one SE, including missed origins. Prefer abstention on ties."""
    best, objective = _selected(pairs, OFF), 0.
    for threshold in reversed(THRESHOLDS):
        trial = _selected(pairs, threshold)
        if trial["switches"] < MIN_SWITCHES:
            continue
        value = trial["mean"] - trial["se"]
        if value > objective:
            best, objective = trial, value
    return best


def _mechanism(options, contrasts, consequences):
    """Choose one comparison per tuning deal by features alone, before reading payoffs."""
    follow = route = None
    for option in options:
        features = option["features"]
        affordable = features.get("unlocked", 0) > 0 or features.get("savings", 0) > 0
        access = features.get("routes", 0) > 0
        if affordable and not access and follow is None:
            follow = option
        if access and not affordable and route is None:
            route = option
    if follow and route:
        key = "funded" if route["features"].get("fundedRoutes", 0) > 0 else "unfunded"
        contrasts[key].append(follow["win"] - route["win"])
        # Survival and missing decisions can differ by action. Show each denominator and
        # average matched future pairs inside each deal before aggregating across deals.
        for phase in ("expansion", "nextBid"):
            pairs = [(a[phase], b[phase])
                     for a, b in zip(follow.get("outcomes", []), route.get("outcomes", []))
                     if a[phase] and b[phase]]
            for field in ("advances", "cash", "markers", "misery"):
                deltas = [a[field] - b[field] for a, b in pairs
                          if a[field] is not None and b[field] is not None]
                if deltas:
                    consequences[key, phase, field].append(fmean(deltas))


def fit(rows):
    """rows() yields the same ordered ledger on every pass. A, C and probe data stay unused."""
    models = _training(rows)
    predictions = {name: [] for name in models}
    excluded, direct = [], []
    contrasts = {"funded": [], "unfunded": []}
    bins, consequences = defaultdict(list), defaultdict(list)
    for result in _origins(rows, "tune"):
        options = result["options"]
        for name, weights in models.items():
            pair = _best(options, weights, name == "namesOnly") if len(options) > 1 else (0., 0.)
            if name == "withoutAN" and result.get("hadAN", False):
                excluded.append(pair)
            else:
                predictions[name].append(pair)
        if len(options) < 2:
            continue
        wins = {opt["command"]: opt["win"] for opt in options}
        if A in wins and N in wins:
            direct.append(wins[N] - wins[A])
        _mechanism(options, contrasts, consequences)
        score, actual = predictions["learner"][-1]
        bucket = next((x for x in (0, .01, .02, .05) if score <= x), None)
        bins[bucket].append((score, actual))

    tuning = {key: _tune(values) for key, values in predictions.items()}
    calibration = [dict(_stats([v for _, v in bins[key]]),
                        predicted=fmean(s for s, _ in bins[key]))
                   for key in (0, .01, .02, .05, None) if bins[key]]
    return dict(weights=models["learner"], threshold=tuning["learner"]["threshold"],
                tuning=tuning, calibration=calibration, nMinusA=_stats(direct),
                unseenAN=_selected(excluded, tuning["withoutAN"]["threshold"]),
                mechanism={key: _stats(values) for key, values in contrasts.items()},
                phases=[dict(route=key, phase=phase, field=field, deals=len(values), delta=fmean(values))
                        for (key, phase, field), values in sorted(consequences.items())])


def _effect(stats):
    if not stats["deals"]:
        return "unobserved"
    estimate = f'{100 * stats["mean"]:+.2f}'
    if stats["better"] + stats["worse"] < 30 or not stats.get("se"):
        return estimate + " (inconclusive)"
    low, high = stats["ci95"]
    return f"{estimate} [{100 * low:+.2f}, {100 * high:+.2f}]"


def _model_lines(model, counts):
    yield "## B. Can shared features improve a single purchase?"
    yield ""
    yield ("Each deal contributes equally to the fit. The labels compare sampled alternatives "
           "against Hard, averaging paired futures within each deal. Gains describe those "
           "alternatives under a Hard continuation. The tuning deals helped select thresholds.")
    yield ""
    yield "| Split | Deals | At least two options |"
    yield "| --- | ---: | ---: |"
    for split in ("train", "tune"):
        yield f"| {split} | {counts[split]} | {counts[split, 'eligible']} |"
    yield ""
    yield "| Evaluator | Deals | Threshold (pp) | Switched | Gain vs Hard (pp) |"
    yield "| --- | ---: | ---: | ---: | ---: |"
    for name, label in (("learner", "Shared"), ("withoutOpportunity", "Omit opportunity features"),
                        ("namesOnly", "Commands alone"), ("withoutAN", "Exclude A/N co-offers"),
                        ("unseenAN", "Apply that fit on excluded co-offers")):
        fit = model["unseenAN"] if name == "unseenAN" else model["tuning"][name]
        cutoff = "off" if fit["threshold"] == OFF else f'{100 * fit["threshold"]:g}'
        yield f'| {label} | {fit["deals"]} | {cutoff} | {fit["switches"]} | {_effect(fit)} |'
    yield ""
    yield ("The last two rows use a diagnostic fit that excluded every simultaneous offer of "
           "The Heavens (A) and Written Record (N) from training and threshold selection. "
           "Only the shared evaluator goes to C. An off threshold always uses Hard.")
    yield ""
    yield "### What did the sampled alternatives reveal?"
    yield ""
    yield "| Paired action contrast on tuning deals | Deals | Gain (pp) |"
    yield "| --- | ---: | ---: |"
    direct = model["nMinusA"]
    yield f'| Written Record minus The Heavens | {direct["deals"]} | {_effect(direct)} |'
    mechanism = model["mechanism"]
    for group in ("unfunded", "funded"):
        item = mechanism[group]
        yield f'| Follow-up minus {group} route | {item["deals"]} | {_effect(item)} |'
    yield ""
    yield ("Compare the first option unlocking an affordable purchase or a saving with the "
           "first option opening a route. Omit options doing both. The prediction is that "
           "follow-ups help more against unfunded routes. The strata may also differ on other facts.")
    unfunded, funded = mechanism["unfunded"], mechanism["funded"]
    if all(s["deals"] and s["better"] + s["worse"] >= 30 for s in mechanism.values()):
        estimate = 100 * (unfunded["mean"] - funded["mean"])
        half = 196 * math.hypot(unfunded["se"], funded["se"])
        yield (f"Unfunded minus funded difference {estimate:+.2f} pp "
               f"[{estimate - half:+.2f}, {estimate + half:+.2f}].")
    else:
        yield "Too few discordant deals to assess the predicted difference."
    yield ""
    if model["phases"]:
        yield ("Mean changes from choosing the follow-up instead of the route. Only futures "
               "with both measurements enter each deal average. Missing decisions and "
               "eliminations can change which deals contribute.")
        yield ""
        yield "| Route | First decision in | Quantity | Paired deals | Mean change |"
        yield "| --- | --- | --- | ---: | ---: |"
        for entry in model["phases"]:
            phase = "Expansion" if entry["phase"] == "expansion" else "Next token bid"
            yield (f'| {entry["route"]} | {phase} | {entry["field"]} | {entry["deals"]} | '
                   f'{entry["delta"]:+.2f} |')
        yield ""
    yield "### Highest-scoring alternative before applying the threshold"
    yield ""
    yield "| Tuning deals | Mean predicted gain (pp) | Observed gain (pp) |"
    yield "| ---: | ---: | ---: |"
    for entry in model["calibration"]:
        yield f'| {entry["deals"]} | {100 * entry["predicted"]:+.2f} | {_effect(entry)} |'
    yield ""


def _arms(deals, names):
    yield "| Arm | First-place share | Deals with a switch | Switches | Opportunities |"
    yield "| --- | ---: | ---: | ---: | ---: |"
    for name in names:
        share = fmean(d[name]["win"] for d in deals)
        changed = sum(d[name]["switches"] > 0 for d in deals)
        switches = sum(d[name]["switches"] for d in deals)
        opportunities = sum(d[name]["opportunities"] for d in deals)
        yield f"| {name} | {share:.2%} | {changed} | {switches} | {opportunities} |"
    yield ""


def _contrast(deals, arm, reference="hard"):
    return _stats([d[arm]["win"] - d[reference]["win"] for d in deals])


def _comparisons(estimates):
    yield "| Contrast | Deals | Better | Worse | Gain (pp) |"
    yield "| --- | ---: | ---: | ---: | ---: |"
    for name, stats in estimates.items():
        if stats["deals"]:
            yield (f'| {name} | {stats["deals"]} | {stats["better"]} | {stats["worse"]} | '
                   f'{_effect(stats)} |')
    yield ""


def _factorial(deals):
    yield "## A. Which part of the original combination helped?"
    yield ""
    yield ("Purchase buys Written Record ahead of The Heavens. Attack substitutes Seville "
           "for Belgrade. The interaction subtracts the two individual gains from the combined gain.")
    yield ""
    yield from _arms(deals, ("hard", "purchase", "attack", "both"))
    yield from _comparisons({
        "Purchase minus Hard": _contrast(deals, "purchase"),
        "Attack minus Hard": _contrast(deals, "attack"),
        "Both minus Hard": _contrast(deals, "both"),
        "Interaction": _stats([d["both"]["win"] - d["purchase"]["win"]
                               - d["attack"]["win"] + d["hard"]["win"] for d in deals]),
    })


def _recurring(groups):
    """The calling coordinator checks completion against the frozen plan before reporting."""
    familiar = groups["familiar"]
    withheld = [d for group in WITHHELD for d in groups[group]]
    deals = familiar + withheld
    overall = _contrast(deals, "learner")
    transfer = _contrast(withheld, "learner")
    comparisons = {group: _contrast(groups[group], "learner")
                   for group in ("familiar", *WITHHELD)}
    if not all(x["deals"] for x in comparisons.values()):
        yield "Missing C groups. Defer the spending decision."
        return
    worst = min(comparisons, key=lambda key: comparisons[key]["mean"])
    passed = (any(d["learner"]["switches"] for d in deals)
              and overall["mean"] >= .01 and transfer["mean"] > 0
              and comparisons[worst]["mean"] >= -.05)
    if passed:
        yield "**Pilot screen passed.** Review the cost and simpler controls before qualification."
    else:
        yield "**Pilot screen missed.** Retain Hard. Review the contrasts before further spending."
    yield ""
    yield (f'The recurring learner gained {_effect(overall)} pp overall and {_effect(transfer)} pp '
           f'on withheld deals against Hard. The weakest comparison was {worst} '
           f'({_effect(comparisons[worst])} pp).')
    yield ""
    yield ("The screen requires changed play, at least +1 pp overall, a positive estimate on "
           "withheld deals and no listed group below −5 pp. It cannot authorize a release "
           "or establish strength against people.")
    yield ""
    yield "## C. Does the learned evaluator help across a whole game?"
    yield ""
    yield from _arms(deals, ("hard", "purchase", "rule", "learner"))
    yield from _comparisons({
        "Learner minus Hard": overall,
        "Purchase minus Hard": _contrast(deals, "purchase"),
        "Rule minus Hard": _contrast(deals, "rule"),
        "Learner minus purchase": _contrast(deals, "learner", "purchase"),
        "Learner minus rule": _contrast(deals, "learner", "rule"),
    })
    yield "### Learner minus Hard by challenge"
    yield ""
    yield from _comparisons({"Withheld pooled": transfer, **comparisons})
    for group in ("choice", "joint"):
        changed = sum(d["learner"]["switches"] > 0 for d in groups[group])
        eligible = sum(d["learner"]["opportunities"] > 0 for d in groups[group])
        yield (f'The {group} restriction allowed choices in {eligible} of {len(groups[group])} '
               f'deals and the learner switched in {changed}.')
    yield ""


def report(rows, model):
    """Return a Markdown review of completed banks, including unchanged deals."""
    original, groups, counts = [], defaultdict(list), Counter()
    for row in rows():
        result = row["result"]
        if row["stage"] == "A":
            original.append(result["arms"])
        if row["stage"] == "B":
            counts[row["group"]] += 1
            counts[row["group"], "eligible"] += len(result["options"]) >= 2
        if row["stage"] == "C":
            groups[row["group"]].append(result["arms"])
    lines = ["# Four-player purchase pilot", ""]
    if groups:
        lines.extend(_recurring(groups))
    else:
        lines += ["Recurring play has yet to be assessed.", ""]
    if original:
        lines.extend(_factorial(original))
    if model:
        lines.extend(_model_lines(model, counts))
    lines += ["## Reading the estimates", "",
              "One observation per paired deal. Ties split first place. All gains use percentage "
              "points (pp). Brackets give nominal 95% paired normal intervals without adjustment "
              "for model selection or multiple comparisons. Fewer than 30 discordant deals or "
              "zero sample variance suppress the interval. The pilot includes no human games.", ""]
    return "\n".join(lines)
