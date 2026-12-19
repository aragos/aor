"""Frozen, outcome-independent four-seat purchase study design."""
import hashlib
import math
import re

LIMIT = 1_000_000
DURATION = 7 * 24 * 3600
# Each group rotates all four focal seats on each setup before repeating.
BANKS = {
    "probe": {"probe": 512},
    "A": {"original": 20_480},
    "B": {"train": 30_720, "tune": 10_240},
    "C": {"familiar": 20_480, "setup": 5120, "rival": 5120, "choice": 5120, "joint": 5120},
}
COST = {"probe": 1, "A": 4, "B": 17, "C": 4}
ARMS = {"probe": {"hard"}, "A": {"hard", "purchase", "attack", "both"},
        "C": {"hard", "purchase", "rule", "learner"}}
ORIGINAL = dict(map="european", deckModification=True, initialCard="commodity-only",
                immediateMasterArtDiscard=True, drawThree=False)


def settings(openings):
    """Use only real hosted openings and the effective controller checked by parity."""
    families = {"original": [], "familiar": [], "setup": []}
    for opening in openings:
        if opening["count"] != 4:
            continue
        version = opening["activeVersion"]
        if version not in {"aor-hard-2026-12-02-1", "aor-hard-2026-12-07-1"}:
            raise ValueError(f"Unreviewed Hard version {version}")
        cell = {key: opening[key] for key in ORIGINAL}
        original = cell == ORIGINAL
        cell.update(count=4, rebuiltMarkerBonus="exclude",
                    adopters=list(range(4)) if version == "aor-hard-2026-12-07-1" else [])
        held = cell["map"] == "standard" and cell["drawThree"]
        families["setup" if held else "familiar"].append(cell)
        if original:
            families["original"].append(cell)
    if len(families["original"]) != 1 or not all(families.values()):
        raise ValueError("Missing or ambiguous reference and transfer setups")
    return families


def request(config, stage, group, idx, model=None):
    family = {"original": "original", "joint": "setup", "setup": "setup"}.get(group, "familiar")
    cells = config["settings"][family]
    block, seat = divmod(idx, 4)
    cycle, position = divmod(block, len(cells))

    def seed(stream):
        name = f"{config['namespace']}/{stage}/{group}/{idx}/{stream}"
        return int.from_bytes(hashlib.sha256(name.encode()).digest()[:6], "big")

    result = dict(cells[position], stage=stage, group=group, seat=seat, seed=seed("game"),
                  sampleSeed=seed("sample"), targetTurn=1 + (cycle + position + seat) % 8,
                  futures=[seed(i) for i in range(4)] if stage == "B" else [])
    if stage == "C":
        result["model"] = {k: model[k] for k in ("weights", "threshold")}
    return result


def validate(req, receipt):
    stage = req["stage"]
    if stage == "B":
        options = receipt["options"]
        commands = {item["command"] for item in options}
        if len(commands) != len(options) or len(options) not in (0, 2, 3, 4):
            raise ValueError("Unexpected number of distinct fork alternatives")
        if options and receipt["turn"] < req["targetTurn"]:
            raise ValueError("Fork before requested turn")
        if any(pair <= commands for pair in ({"buy-advance I", "buy-advance R"},
                                            {"buy-advance E", "buy-advance V"})):
            raise ValueError("Reserved choice leaked into fitting")
        for option in options:
            if not math.isfinite(option["heuristic"]) or not all(
                    math.isfinite(x) for x in option["features"].values()):
                raise ValueError("Non-finite purchase evaluation")
        outcomes = options
        expected = 1 + 4 * len(options)
    else:
        arms = receipt["arms"]
        if set(arms) != ARMS[stage]:
            raise ValueError("Incomplete policy comparison")
        for arm in arms.values():
            if arm["switches"] < 0 or arm["opportunities"] < arm["switches"]:
                raise ValueError("Invalid intervention count")
            if not re.fullmatch("[a-f0-9]{64}", arm["digest"]):
                raise ValueError("Missing canonical history digest")
            if not arm["switches"] and any(arm[k] != arms["hard"][k]
                                           for k in ("win", "digest", "discussion")):
                raise ValueError("Unchanged focal policy diverged")
        outcomes = arms.values()
        expected = COST[stage]
    if receipt["executions"] != expected or any(not 0 <= x["win"] <= 1 for x in outcomes):
        raise ValueError("Invalid execution or first-place receipt")
