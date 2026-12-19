"""Summarize closed evidence and the current question across the four-player campaign."""
import json
from pathlib import Path
import re
import sqlite3
from contextlib import closing

NAMES = {
    "CAPITAL":"bidding for a capital that fits the opening hand",
    "OPENING_ORDER":"undercutting common opening token bids",
    "BLACK_DEATH":"aiming Black Death where it hurts rivals most",
    "COMMODITY":"building markets before playing commodity cards",
    "LEADER":"holding leaders for an affordable advance",
    "ChallengerMarketPlacement":"choosing a peaceful market for its future commodity income",
    "ChallengerRivalBidHistory":"acting just before a rival with a predictable bid",
    "ChallengerPlagueLeader":"aiming Black Death at the score leader",
    "ChallengerUseLeaderCredit":"using a leader discount before it expires",
}


def title(name, cfg):
    if name in NAMES:
        return NAMES[name]
    if name in cfg.get("ideas", {}):
        words = cfg["ideas"][name].rstrip(".").lower().split()
        forms = {"act":"acting", "aim":"aiming", "bid":"bidding", "build":"building", "buy":"buying",
                 "cash":"cashing", "choose":"choosing", "collect":"collecting", "combine":"combining", "complete":"completing",
                 "contest":"contesting", "defer":"deferring", "hold":"holding", "keep":"keeping",
                 "outbid":"outbidding", "play":"playing", "prefer":"preferring", "protect":"protecting",
                 "redirect":"redirecting", "save":"saving", "spend":"spending", "stop":"stopping",
                 "take":"taking", "target":"targeting", "use":"using", "yield":"yielding"}
        if words[:1] == ["test"]:
            words = words[1:]
        if words and words[0] in forms:
            words[0] = forms[words[0]]
        return " ".join(words)
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.removeprefix("Challenger"))
    return words.replace("_", " ").lower()


def snapshot(home, cfg, before):
    closed = []
    labels = {}
    compared = people = 0
    decided = set()
    for folder in [*(Path(a) for a in cfg.get("ancestors", [])), home]:
        study = folder / "study.json"
        if study.is_file():
            labels.update(json.loads(study.read_text()).get("ideas", {}))
        with closing(sqlite3.connect((folder / "results.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
            for strategy, phase, raw, at in db.execute(
                "SELECT strategy,phase,result,finished FROM decisions WHERE finished<=? ORDER BY finished", (before,)
            ):
                closed.append((strategy, phase, json.loads(raw), at))
                if folder == home:
                    decided.add((strategy, phase))
            compared += db.execute("SELECT count(*) FROM results WHERE phase IN ('discovery','replication') AND finished<=?",
                                   (before,)).fetchone()[0]
            people += db.execute("SELECT count(*) FROM playtests WHERE finished<=?", (before,)).fetchone()[0]
    cfg = dict(cfg, ideas=labels | cfg.get("ideas", {}))
    discoveries = [r for r in closed if r[1]=="discovery"]
    replicated = [r for r in closed if r[1]=="replication" and r[2]["passed"]]
    confirmed = {r[0] for r in replicated}
    if confirmed:
        lead = title(replicated[-1][0], cfg)
        verdict = f"The strategy of {lead} won more often against every tested opponent in an independent repeat."
    else:
        verdict = "No strategy has consistently beaten the deployed Hard opponent yet."
    if compared:
        verdict += f" The campaign has completed {compared:,} matched comparisons on the four-player European map."
    if people:
        verdict += f" People have finished {people} fresh playtest games."
    elif confirmed:
        verdict += " Fresh human playtests are still pending."

    # Use a closed result to explain the decision, with at most one illustrative example.
    lesson = ""
    verdicts = [r for r in closed if r[1] in ("discovery", "replication")]
    if verdicts:
        strategy, phase, result, _ = verdicts[-1]
        name = title(strategy, cfg)
        hard = result["matchups"]["HARD"]["gain"]
        if phase == "replication":
            if not result["passed"]:
                lesson = f"The early gain from {name} did not hold up on fresh deals."
        elif result["passed"]:
            lesson = f"In the initial test, {name} improved first-place finishes against both Hard and other copies of the challenger."
        elif hard > 0:
            rival = ("copies of the challenger" if result["matchups"].get(strategy, {}).get("gain", 1) <= 0
                     else "a previously successful opponent")
            lesson = f"In the initial test, {name} won more often against Hard, but the gain disappeared against {rival}."
        elif hard < 0:
            lesson = f"In the initial test, {name} won less often against Hard. The campaign moved on."
        else:
            lesson = f"In the initial test, {name} produced no gain in first-place finishes against Hard."
    next_step = ""
    for s in cfg["strategies"]:
        if (s,"invalid") in decided:
            continue
        if (s,"discovery") not in decided:
            next_step = f"The current experiment tests {title(s, cfg)}."
            break
        if (s,"replication") not in decided and any(r[0]==s and r[2]["passed"] for r in discoveries):
            next_step = f"Fresh deals are testing whether the early gain from {title(s, cfg)} repeats."
            break
    if not next_step and confirmed and not people:
        next_step = "The next test of playing strength is against people after review of reserved games."
    if not next_step:
        next_step = "The batch is complete. The next round will test new ideas on the same four-player setup."
    return "\n\n".join(p for p in (verdict, lesson, next_step) if p)
