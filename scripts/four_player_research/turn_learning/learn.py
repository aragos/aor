"""Cost-sensitive gates fitted from four observed potential outcomes per sampled training deal."""
import math
from collections import defaultdict
from statistics import NormalDist, fmean, variance


ARMS = ("00", "10", "01", "11")
FEATURES = ("turn", "epoch", "cash", "scoreMargin", "hardBid", "deltaBid", "targetCount",
            "peacefulCount", "contestedCount", "stockMarkers", "deckRemaining")
PENALTY = 0.0025


def enabled(rule, context):
    if context is None:
        return False
    if "constant" in rule:
        return rule["constant"]
    value = context[rule["feature"]]
    return value <= rule["threshold"] if rule["op"] == "le" else value > rule["threshold"]


def fit(rows):
    samples = [(context, wins) for _, context, wins in rows if context is not None]
    if not samples:
        raise ValueError("Training produced no turn contexts")
    candidates = [{"constant": False}, {"constant": True}]
    for feature in FEATURES:
        values = sorted(c[feature] for c, _ in samples)
        cuts = sorted({values[(len(values)-1)*q//4] for q in (1, 2, 3)})
        for cut in cuts:
            n_left = sum(value <= cut for value in values)
            if min(n_left, len(values) - n_left) >= 32:
                candidates.extend({"feature": feature, "op": side, "threshold": cut}
                                  for side in ("le", "gt"))
    gates = {}
    summaries = {}
    for name in ("bid", "follow"):
        impacts = []
        for context, (control, bid, follow, both) in samples:
            impact = ((bid-control)+(both-follow))/2 if name == "bid" else ((follow-control)+(both-bid))/2
            impacts.append((context, impact))
        scores = [sum(impact-PENALTY for c, impact in impacts if enabled(rule, c))/len(impacts)
                  for rule in candidates]
        chosen = scores.index(max(scores))
        gates[name] = candidates[chosen]
        summaries[name] = {"enabledTraining": sum(enabled(gates[name], c) for c, _ in impacts),
                           "penalizedMean": scores[chosen]}
    return gates, {"trainingDeals": len(rows), "reached": len(samples),
                   "candidateRulesPerHead": len(candidates), "heads": summaries}


def paired_stats(effects):
    cells = defaultdict(list)
    for idx, effect in effects:
        cells[idx % 16].append(effect)
    if len(cells) != 16 or min(map(len, cells.values())) < 2:
        raise ValueError("Complete balanced replicated strata are required for inference")
    avg = fmean(fmean(cell) for cell in cells.values())
    se = math.sqrt(sum(variance(cell) / len(cell) for cell in cells.values())) / 16
    return {"deals": len(effects), "estimatePP": 100 * avg, "sePP": 100 * se,
            "ci95PP": [100*(avg-1.959964*se), 100*(avg+1.959964*se)],
            "lower95PP": 100*(avg-NormalDist().inv_cdf(.95)*se),
            "lower90PP": 100*(avg-NormalDist().inv_cdf(.90)*se)}


def validate(rows, gate):
    effects = []
    always = []
    usage = defaultdict(int)
    for idx, context, wins in rows:
        arm = int(enabled(gate["bid"], context)) + 2*int(enabled(gate["follow"], context))
        usage[ARMS[arm]] += 1
        effects.append((idx, wins[arm] - wins[0]))
        always.append((idx, wins[3] - wins[0]))
    stats = paired_stats(effects)
    return {"gatedVs00": stats, "alwaysOnVs00": paired_stats(always),
            "gatedVsAlwaysOn": paired_stats([(i, a-b) for (i,a),(_,b) in zip(effects,always)]),
            "unreached": sum(c is None for _, c, _ in rows), "selectedArms": dict(usage),
            "passed": stats["lower90PP"] > 0}


def confirm(rows, validation):
    gains = {arm: paired_stats([(idx, wins[k] - wins[0]) for idx, _, wins in rows])
             for k, arm in enumerate(ARMS) if k}
    test = gains["11"]
    outcome = "inconclusive"
    if test["lower95PP"] > 0:
        outcome = "positive"
    elif test["ci95PP"][1] < 0:
        outcome = "harm"
    return {"winShare": {arm: fmean(wins[k] for _, _, wins in rows) for k,arm in enumerate(ARMS)},
            "contrastsVs00": gains, "wholeGameTransfer": outcome,
            "practicalTarget": outcome == "positive" and test["estimatePP"] >= 1,
            "validatedAndTransferred": outcome == "positive" and validation["passed"]}
