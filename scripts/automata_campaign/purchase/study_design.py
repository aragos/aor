"""Fixed purchase replication, transfer and planning design, independent of measured outcomes."""
from collections import Counter
import hashlib
import math
import re

PILOT_SHA = "c1ea8e0fc9c20a8ccd955267c5f7bddc5791431264109240843691a313b07aa0"
LIMIT = 650_000
COST = {"planning": 4, "risk": 2, "final": 2}
COUNTS = (4, 3, 5, 6)
ROSTERS = ("incumbent", "adopting", "mixed", "counter")
FIELDS = ("count", "map", "drawThree", "deckModification", "initialCard",
          "immediateMasterArtDiscard", "rebuiltMarkerBonus")
MARKET = "aor-hard-2026-12-07-1"
SURPLUS = "aor-hard-2026-12-11-1"
BASE = {3: "aor-hard-2026-12-02-1", 4: "aor-hard-2026-12-02-1",
        5: "aor-hard-2026-11-30-1", 6: "aor-hard-2026-12-01-1"}
RISK_PAIRS = 720
PLAN_DEALS = 160
FINAL_MINIMUM = 7200


def cells(openings):
    """Keep the verified hosted version for each cell, independent of experimental rosters."""
    def key(row):
        return tuple(row[k] for k in FIELDS)

    if (Counter(r["count"] for r in openings) != {3: 64, 4: 60, 5: 56, 6: 48}
            or len({key(r) for r in openings}) != len(openings)):
        raise ValueError("The preregistration requires 228 distinct, playable hosted setups")
    inventory = []
    for row in sorted(openings, key=key):
        count = row["count"]
        version = row["activeVersion"]
        if version not in {BASE[count], MARKET, SURPLUS} or row["rebuiltMarkerBonus"] != "exclude":
            raise ValueError("Unsupported roster or rule combination")
        inventory.append(dict(zip(FIELDS, key(row)), activeVersion=version,
                              adopters=list(range(count)) if version == MARKET else [],
                              cardSurplus=version == SURPLUS))
    return inventory


def by_count(inventory, eligible):
    return {n: [i for i in eligible if inventory[i]["count"] == n] for n in COUNTS}


def cohort(stage, count, roster):
    return f"{stage}-{count}-{roster}"


def first_banks(inventory):
    counts = Counter(row["count"] for row in inventory)
    return {"planning": {cohort("planning", 4, "incumbent"): counts[4] * PLAN_DEALS},
            "risk": {cohort("risk", n, "incumbent"): counts[n] * RISK_PAIRS for n in COUNTS}}


def finals(selected):
    result = {}
    for count, mask in selected.items():
        if mask:
            blocks = max(120 // count, math.ceil(FINAL_MINIMUM / (count * len(mask))))
            for roster in ROSTERS:
                result[cohort("final", count, roster)] = len(mask) * count * blocks
    return result


def seed(namespace, group, idx):
    """Match java.util.Random's 48-bit effective seed space."""
    key = f"{namespace}/{group}/{idx}".encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:6], "big")


def check_streams(config, excluded):
    """Check even the largest possible final for every count before collecting evidence."""
    seen = set(excluded)
    n_excluded = len(seen)
    inventory = config["cells"]
    groups = {g: size for bank in first_banks(inventory).values() for g, size in bank.items()}
    counts = Counter(r["count"] for r in inventory)
    for n in COUNTS:
        maximum = max(finals({n: range(size)})[cohort("final", n, "incumbent")]
                      for size in range(1, counts[n] + 1))
        for roster in ROSTERS:
            groups[cohort("final", n, roster)] = maximum
    total = sum(COST[g.split("-")[0]] * size for g, size in groups.items())
    if total > LIMIT:
        raise ValueError("The study cannot fit the execution budget")
    for group, size in groups.items():
        for idx in range(size):
            value = seed(config["namespace"], group, idx)
            if value in seen:
                raise ValueError("Deal seed collision before study initialization")
            seen.add(value)
    return dict(streams=sum(groups.values()), worstCaseGames=total, excluded=n_excluded)


def assignment(config, stage, group, idx):
    bank, n, roster = group.split("-")
    count = int(n)
    if bank != stage or roster not in ROSTERS:
        raise ValueError("Deal roster does not match this bank")
    pool = config["selected"] if stage == "final" else config["all"]
    indices = pool[count]
    block, seat = divmod(idx, count)
    return indices[block % len(indices)], seat, roster


def job(config, stage, group, idx, model):
    cell, seat, roster = assignment(config, stage, group, idx)
    return dict(config["cells"][cell], stage=stage, roster=roster, seat=seat, cell=cell,
                model=model, seed=seed(config["namespace"], group, idx))


def rows(ledger, config, bank=None):
    for stage, group, idx, result in ledger.records(bank):
        cell, seat, roster = assignment(config, stage, group, idx)
        setting = config["cells"][cell]
        yield dict(stage=stage, roster=roster, count=setting["count"], seat=seat, cell=cell,
                   withheld=setting["map"] == "standard" and setting["drawThree"], result=result)


def validate(req, result):
    expected = {"hard", "learner"}
    if req["stage"] == "planning":
        expected.update(("plan", "combined"))
    arms = result["arms"]
    if set(arms) != expected or result["executions"] != len(expected):
        raise ValueError("All matched arms must complete together")
    for name, arm in arms.items():
        if (not 0 <= arm["win"] <= 1 or not 0 <= arm["switches"] <= arm["opportunities"]
                or not 0 <= arm["maxNanos"] <= arm["nanos"] or arm["steps"] <= 0
                or not 0 <= arm["nodes"] <= 64 * arm["opportunities"]
                or not re.fullmatch("[a-f0-9]{64}", arm["digest"])):
            raise ValueError(f"Invalid receipt for {name}")
        if name in ("hard", "learner") and arm["nodes"]:
            raise ValueError("Search cannot enter the frozen transfer comparison")
        if not arm["switches"] and any(arm[k] != arms["hard"][k]
                                        for k in ("digest", "discussion", "win")):
            raise ValueError("Unchanged focal decisions diverged")
