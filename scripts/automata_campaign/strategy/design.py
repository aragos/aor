"""Frozen bank layouts and the synthetic deal protocol for the strategy campaign."""
import hashlib
import json
import math
import re

import streams


LIMITS = dict(purchase=1_200_000, markets=3_000_000, cards=2_000_000, integration=1_800_000,
              qualification=3_000_000, retry=1_000_000)
DURATION = 14 * 86400
ROSTERS = ("incumbent", "adopting", "mixed", "counter")
CARD_FAMILIES = ("black-death", "leader", "commodity")
MARKET_FAMILIES = ("bid", "expansion")
FAMILIES = ("names", "purchase", *MARKET_FAMILIES, *CARD_FAMILIES)
COUNTS = ("3", "4", "5", "6")
DEVELOPMENT = ("incumbent", "mixed", "pressure")
HARD = {"purchase": "hard", "policies": {}}
LEARNER = dict(HARD, purchase="learner")
COMBINED = dict(HARD, purchase="combined")


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def withheld(cell):
    """The pilot held out the joint condition, not either option alone."""
    return cell["map"] == "standard" and cell["drawThree"]


def groups(config, count, deals, roster="incumbent", *, dev=False, mask=None):
    ids = [i for i, cell in enumerate(config["cells"]) if cell["count"] == count
           and not (dev and withheld(cell)) and (mask is None or i in mask)]
    if not ids or (config["smoke"] and dev and count != 4):
        return []
    if config["smoke"]:
        ids, deals = ids[:1], 2 * count
    if deals < 2 * count or deals % count:
        raise ValueError("Each setup needs balanced focal seats and repeated observations")
    return [dict(ids=ids, count=count, deals=deals, roster=roster)]


def checkpoint(config):
    return [row for count in (4, 3, 5, 6) for row in
            groups(config, count, 320 if count == 4 else 120)]


def development(config, roster_names, max_deals):
    """Distribute a ceiling evenly across counts, retaining whole balanced seat rotations.

    A repeated roster means extra training weight. Each distinct roster is one stratum,
    including when fitting against a 2:1:1 mix. Held-out openings never enter these banks.
    """
    layout = []
    for key in COUNTS:
        count = int(key)
        groups_for_count = groups(config, count, 2 * count, dev=True)
        if not groups_for_count:
            continue
        group, = groups_for_count
        rotation = count * len(group["ids"])
        cycles = max_deals // (len(COUNTS) * len(roster_names) * rotation)
        if cycles < 2:
            raise ValueError("Insufficient development budget for two complete seat rotations")
        for roster in dict.fromkeys(roster_names):
            repeats = 2 if config["smoke"] else cycles * roster_names.count(roster)
            layout.append(dict(group, deals=count * repeats, roster=roster))
    return layout


def screen(config):
    return [row for n in range(3, 7) for row in groups(config, n, 1800)]


def finals(config, eligible, roster):
    result = []
    mask = set(eligible)
    for n in range(3, 7):
        size = sum(config["cells"][i]["count"] == n for i in mask)
        if size:
            per_cell = n * math.ceil(60_000 / (n * size))
            result.extend(groups(config, n, per_cell, roster, mask=mask))
    return result


def plan(layout, arms, *, opponent=None, family=None):
    if not layout or not arms or (family and set(arms) != {"base"}):
        raise ValueError("A bank requires setups and a consistent arm design")
    return dict(layout=layout, arms=arms, opponent=opponent, family=family,
                size=sum(len(g["ids"]) * g["deals"] for g in layout),
                cost=2 if family else len(arms))


def assignment(spec, idx):
    if idx < 0:
        raise ValueError("A deal index cannot be negative")
    for group in spec["layout"]:
        length = len(group["ids"]) * group["deals"]
        if idx < length:
            cycle, seat = divmod(idx, group["count"])
            cell = group["ids"][cycle % len(group["ids"])]
            return cell, seat, group["roster"]
        idx -= length
    raise ValueError("Deal falls outside its registered bank")


def routed(policy, cell, config):
    """Only conditional use of the earlier fast policy follows its prior qualification mask."""
    if "byCount" in policy:
        count = str(config["cells"][cell]["count"])
        policy = policy["byCount"][count]
    purchase = policy["purchase"]
    if purchase == "approved":
        purchase = "learner" if cell in config["priorEligible"] else "hard"
    return dict(policy, purchase=purchase)


def job(config, spec, offset, idx, model):
    cell, seat, roster = assignment(spec, idx)
    seed = streams.seed(config, offset + idx)
    arms = {name: routed(policy, cell, config) for name, policy in spec["arms"].items()}
    req = dict(config["cells"][cell], seat=seat, cell=cell, roster=roster, arms=arms,
               model=model, seed=seed, trace=False)
    if spec["opponent"] is not None:
        req["opponent"] = routed(spec["opponent"], cell, config)
    if spec["family"]:
        # Hash instead of using index or seat bits of the deal seed to sample an opportunity.
        salt = int.from_bytes(hashlib.sha256(str(seed).encode()).digest()[:4], "big") >> 1
        family = spec["family"]
        focus = "ordinary"
        if family == "purchase":
            # Independent hash bits choose the sampling stratum, skip and alternative.
            # These preferences never filter repeated-play comparisons or qualification.
            emphasis = spec["followUp"][str(req["count"])]
            focuses = {
                "survival": ("ordinary", "late", "danger", "danger"),
                "economy": ("ordinary", "late", "economy", "economy"),
                "ordinary": ("ordinary", "ordinary", "late", "danger"),
            }
            focus = focuses[emphasis][salt % 4]
            salt //= 4
        breadth = {"black-death": 1, "leader": 3, "commodity": 3, "bid": 8, "expansion": 16, "names": 12,
                   "purchase": 24 if focus == "ordinary" else 4}[family]
        req["sample"] = dict(family=family, focus=focus, skip=salt % breadth, salt=salt // breadth)
    return req


def rows(db, config, name, spec):
    offset = db.offset(name)
    for idx, result in db.records(name):
        cell, seat, roster = assignment(spec, idx)
        opening = config["cells"][cell]
        yield dict(idx=idx, seed=streams.seed(config, offset + idx), cell=cell, seat=seat,
                   count=opening["count"], withheld=withheld(opening), roster=roster, result=result)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def validate(req, result):
    """Reject partial or misrouted games before consuming their reservation."""
    sampling = "sample" in req
    expected = {"base", "alternative"} if sampling else set(req["arms"])
    arms = result["arms"]
    if (result["seed"] != req["seed"] or set(arms) != expected
            or type(result["executions"]) is not int or result["executions"] != len(expected)):
        raise ValueError("Wrong seed or incomplete matched comparison")
    cpu = result.get("cpuNanos")
    if cpu is not None and (type(cpu) is not int or cpu < 0):
        raise ValueError("Invalid CPU usage")
    for name, arm in arms.items():
        if (not number(arm["win"]) or not 0 <= arm["win"] <= 1
                or any(type(arm[k]) is not int or arm[k] < 0 for k in
                       ("switches", "opportunities", "steps", "nanos", "maxNanos", "nodes"))
                or not arm["steps"] or arm["switches"] > arm["opportunities"]
                or arm["maxNanos"] > arm["nanos"]
                or not re.fullmatch("[0-9a-f]{64}", arm["digest"])
                or not isinstance(arm["discussion"], str)):
            raise ValueError(f"Invalid {name} receipt")
        validate_diagnostics(arm)
    if not sampling:
        return
    sample = result["sample"]
    if sample is None:
        if any(arms["base"][k] != arms["alternative"][k] for k in ("win", "digest", "discussion", "diagnostics", "score", "turns")):
            raise ValueError("Missed opportunities must replay identically")
        return
    if (not sample["command"] or not sample["other"] or sample["command"] == sample["other"]
            or arms["base"]["digest"] == arms["alternative"]["digest"]):
        raise ValueError("A sampled alternative must change the selected command")
    for key in ("baseline", "alternative"):
        values = sample[key]
        if not isinstance(values, dict) or not all(number(x) for x in values.values()):
            raise ValueError("Expected finite features for both sampled actions")

TRIGGERS = ("survived", "cards", "finalCards", "advance", "stabilization", "other")
CARD_MEASURES = ("blackDeathPlays", "selfHits", "avoidableSelfHarm", "leaderPlays",
                 "unfundedCredit", "protectedLeaders", "protectionPaid")
MEASURES = CARD_MEASURES + ("chaosTurn", "fatalOverride", "through7", "cardMisery7", "recovered7", "relief7",
            "stabilization7", "humanBody7", "holyIndulgence7", "markers7", "cash7", "misery7",
            "cardMisery", "recovered", "relief", "stabilization")


def validate_diagnostics(arm):
    """A missing score cannot silently become an elimination or an artificial survival."""
    stats = arm["diagnostics"]
    if (not isinstance(stats, dict) or stats.get("trigger") not in TRIGGERS
            or any(type(stats.get(k)) is not int or stats[k] < 0 for k in MEASURES)
            or any(stats[k] > 1 for k in ("fatalOverride", "through7", "humanBody7",
                                          "holyIndulgence7"))):
        raise ValueError("Missing or invalid per-game diagnostics")
    if not (stats["avoidableSelfHarm"] <= stats["selfHits"] <= stats["blackDeathPlays"]
            and stats["unfundedCredit"] <= stats["leaderPlays"]
            and stats["protectedLeaders"] <= min(stats["leaderPlays"], stats["protectionPaid"])
            and bool(stats["protectedLeaders"]) == bool(stats["protectionPaid"])):
        raise ValueError("Inconsistent card play diagnostics")
    eliminated = arm["score"] is None
    if (type(arm["turns"]) is not int or arm["turns"] < 1
            or (not eliminated and not number(arm["score"]))
            or eliminated != (stats["trigger"] != "survived")
            or eliminated != bool(stats["chaosTurn"])
            or stats["chaosTurn"] > arm["turns"] or (eliminated and arm["win"])
            or bool(stats["through7"]) != (arm["turns"] >= 7 and not 0 < stats["chaosTurn"] <= 7)
            or stats["markers7"] > 25 or stats["misery7"] > 26
            or (0 < stats["chaosTurn"] <= 7 and stats["misery7"] != 26)
            or (stats["fatalOverride"] and stats["trigger"] != "advance")
            or any(stats[k + "7"] > stats[k] for k in
                   ("cardMisery", "recovered", "relief", "stabilization"))
            or stats["relief7"] > stats["recovered7"] or stats["relief"] > stats["recovered"]):
        raise ValueError("Inconsistent survival evidence in game receipt")
