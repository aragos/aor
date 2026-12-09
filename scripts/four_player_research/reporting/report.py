"""Write a four-player campaign report from a read-only, closed-bank ledger snapshot."""
import argparse
import contextlib
import datetime as dt
import json
import math
import os
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import campaign
import supplements
from analysis import ARMS, COMPARISONS, Z95, read_deals

NAMES = {"00": "Released Hard", "10": "Planned bid", "01": "Expansion follow-through",
         "11": "Both changes"}
ROSTERS = {
    "primary": "Three released Hard opponents",
    "replication": "Three released Hard opponents on a second independent bank",
    "mixed": "One combined-policy opponent and two released Hard opponents",
    "adopting": "Three combined-policy opponents",
    "proxy": "One scripted human-style opponent and two released Hard opponents",
}
EXTRA = {"bid_main": "Average bid effect", "follow_main": "Average follow-through effect",
         "interaction": "Interaction", "11-10": "Adding follow-through to bid",
         "11-01": "Adding bid to follow-through"}


def raw_intervals(db, stage, config, roster):
    """Marginal win-share intervals per arm use the same 16 setup strata as paired differences."""
    counts = Counter()
    sums = defaultdict(Counter)
    squares = defaultdict(Counter)
    for idx, games in read_deals(db, stage, config, roster):
        cell = idx % 16
        counts[cell] += 1
        for arm, game in zip(ARMS, games):
            value = game["winShare"]
            sums[cell][arm] += value
            squares[cell][arm] += value * value
    if len(counts) != 16 or min(counts.values()) < 2:
        return {}
    intervals = {}
    for arm in ARMS:
        means = {c: sums[c][arm] / n for c,n in counts.items()}
        mean = sum(means.values()) / 16
        se = math.sqrt(sum(max(0, squares[c][arm] / n - means[c]**2) / (n-1)
                           for c,n in counts.items())) / 16
        intervals[arm] = [max(0, mean-Z95*se), min(1, mean+Z95*se)]
    return intervals


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def utc(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).isoformat(timespec="seconds")


def snapshot(run):
    path = run / "factorial/campaign.sqlite3"
    with contextlib.closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("BEGIN")
        # Only this frozen function decides whether a bank may expose any outcome.
        data = campaign.report(db)
        data["calibrationSeconds"] = campaign.get(db, "calibration_seconds")
        data["startCalibrationUtc"] = utc(campaign.get(db,"calibration_start"))
        data["deadlineUtc"] = utc(campaign.get(db, "frozen")["deadline"])
        for name, bank in data.get("analysis", {}).items():
            stage, config = name.split("/")
            roster = stage if stage in ("mixed", "adopting", "proxy") else "released"
            bank["marginalWinShareCI95"] = raw_intervals(db, stage, config, roster)
    context = read_json(run / "run-context.json")
    data["protocol"] = {k: context[k] for k in
        ("startUtc","deadlineUtc","remoteRelease","policyVersion","modelSHA256") if k in context}
    data["protocol"]["releaseMappedAsset"] = "/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
    data["protocol"]["defaultOptionGroup"] = {"deckModification":False, "initialCard":"any",
                                            "immediateMasterArtDiscard":False}
    data["supplemental"] = supplements.collect(run)
    data["historicalControl"] = read_json(run / "historical/summary.json")
    audit = read_json(run / "audit/audit.json")
    data["verification"] = {
        "selectorParity": read_json(run / "parity/parity-summary.json"),
        "finishQuote": read_json(run / "parity/finish-parity.json"),
        "independentReplay": {k: v for k,v in audit.items() if k != "receipts"}}
    return data


def num(x):
    return f"{x:+.2f}"


def interval(values, factor=1, signed=True):
    if values is None:
        return "—"
    fmt = num if signed else lambda x: f"{x:.2f}"
    return f"[{fmt(values[0]*factor)}, {fmt(values[1]*factor)}]"


def table(header, rows):
    return ["| "+" | ".join(header)+" |", "| "+" | ".join("---" for _ in header)+" |"] + [
        "| "+" | ".join(str(v) for v in row)+" |" for row in rows]


def decision(bank, arm):
    checks = bank.get("primary_arms", {}).get(arm+"-00")
    if checks is None:
        return "Descriptive"
    if checks["practical_target"]:
        return "Positive evidence, estimate ≥1 pp"
    if checks["positive_adjusted"]:
        return "Positive evidence, estimate <1 pp"
    return "Gain unestablished"


def headline(data):
    primary = data.get("analysis", {}).get("primary/"+str(data["selected"]))
    if primary is None:
        return "The primary bank has no completed comparison."
    if primary["pairs"] < 256:
        return f"The primary bank finished with {primary['pairs']:,} paired deals, below the 256-deal minimum for a strength claim."
    positive = [a for a in ARMS[1:] if primary["primary_arms"][a+"-00"]["positive_adjusted"]]
    if not positive:
        return f"Across {primary['pairs']:,} primary deals, none of the three changes established a gain against released Hard at the preregistered family-wise threshold."
    claims = []
    for arm in positive:
        contrast = primary["contrasts"][arm+"-00"]
        tail = "met" if contrast["estimate_pp"] >= 1 else "fell below"
        claims.append(f"{NAMES[arm]} gained {contrast['estimate_pp']:.2f} percentage points "
                      f"(adjusted lower bound {contrast['family_lower_pp']:.2f}) and {tail} "
                      "the +1-point practical target.")
    return " ".join(claims)


def arm_table(bank, formal):
    rows = []
    for arm in ARMS:
        share = bank["winShare"][arm]
        limits = bank["marginalWinShareCI95"].get(arm)
        share_cell = f"{share*100:.2f}% {interval(limits,100,False)}"
        if arm == "00":
            row = [NAMES[arm], share_cell, "Reference", "—"]
            rows.append(row+(["—","Reference"] if formal else []))
            continue
        delta = bank["contrasts"][arm+"-00"]
        row = [NAMES[arm], share_cell, num(delta["estimate_pp"]), interval(delta.get("ci95_pp"))]
        if formal:
            row.extend([num(delta["family_lower_pp"]) if "family_lower_pp" in delta else "—",
                        decision(bank,arm)])
        rows.append(row)
    return table(["Policy", "Focal win share and 95% interval (%)", "Paired gain (pp)", "95% interval (pp)"] +
                 (["Adjusted lower (pp)", "Decision"] if formal else []), rows)


def comparisons(data):
    text = []
    for stage, roster in ROSTERS.items():
        bank = data.get("analysis", {}).get(stage+"/"+str(data["selected"]))
        if not bank:
            continue
        name = "Independent replication" if stage == "replication" else stage.capitalize()
        formal = stage in ("primary","replication")
        text.extend(["", f"## {name}", "",
                     f"{roster}. Each of the four arms played the same {bank['pairs']:,} deals.",""])
        text.extend(arm_table(bank,formal))
        if stage == "replication":
            primary = data.get("analysis", {}).get("primary/"+str(data["selected"]), {})
            both = [NAMES[a] for a in ARMS[1:] if
                    all(b.get("primary_arms",{}).get(a+"-00",{}).get("positive_adjusted")
                        for b in [primary,bank])]
            text.extend(["", "Positive adjusted bounds on both independent banks for "+
                         ", ".join(both)+"." if both else
                         "No arm has a positive adjusted lower bound on both independent banks."])
        if stage == "proxy":
            text.extend(["","The focal seat played against a scripted bidding and card-buying policy. "
                         "This comparison measures transfer to that script."])
        text.extend(["", "### Factorial effects", ""])
        text.extend(table(["Paired contrast", "Estimate (pp)", "Nominal 95% interval (pp)"],
                          [[label, num(bank["contrasts"][key]["estimate_pp"]),
                            interval(bank["contrasts"][key].get("ci95_pp"))] for key,label in EXTRA.items()]))
        text.extend(["", "### Changes from released decisions", ""])
        rows = []
        for arm in ARMS[1:]:
            count = bank["trajectoryDifferences"].get(arm, 0)
            changed = bank["overrides"].get(arm, {})
            metrics = bank["planMetrics"].get(arm, {})
            rows.append([NAMES[arm], f"{count:,}/{bank['pairs']:,} ({100*count/bank['pairs']:.1f}%)",
                         changed.get("buy-tokens",0),changed.get("expand",0),
                         metrics.get("attemptedMarketsObservedOwned",0)])
        text.extend(table(["Policy","Deals with changed history","Bid overrides",
                           "Expansion overrides","Attempted markets later observed owned"],rows))
    return text


def verification(data):
    lines = ["", "## Historical positive control", ""]
    h = data["historicalControl"]
    if h:
        lines.append(f"The older four-player policy was replayed on {h['pairs']:,} "
                     "paired deals under the historical evaluator. The changes here are card buying and "
                     "a late-token floor. These arms are distinct from the new planning experiment.")
        lines.append("")
        lines.extend(table(["Historical arm", "Focal win share", "Paired gain (pp)", "95% interval (pp)"],
            [[label, f"{100*h['focal_win_fraction'][i]:.2f}%",
              num(h["contrasts_pp"][key]["estimate"]) if key else "Reference",
              interval(h["contrasts_pp"][key]["paired_95_wald"]) if key else "—"]
             for i,label,key in (("0","Historical release",None),("1","Cash card","card"),
                                 ("2","Token floor","floor"),("3","Both changes","both"))]))
    else:
        lines.append("Historical-control results unavailable.")
    lines.extend(["","## Verification",""])
    v = data["verification"]
    parity, finish, audit = (v[k] for k in ("selectorParity","finishQuote","independentReplay"))
    if parity:
        lines.append(f"- Browser and JVM released selectors compared on {parity['decisions']:,} "
                     f"decisions over {len(parity['fixtures'])} map fixtures, "
                     f"with {parity['mismatches']} mismatches.")
    if finish:
        lines.append(f"- Synthetic finish-purchase fixture gave JVM choice {finish['jvm']} "
                     f"and browser choice {finish['js']}.")
    if audit:
        lines.append(f"- The independent referee replayed {audit['games']} audit games from "
                     f"{audit['deals']} deals. The first-divergence checks recorded "
                     f"{audit['comparisonsWithChange'].get('buy-tokens',0)} token-bid and "
                     f"{audit['comparisonsWithChange'].get('expand',0)} expansion changes. "
                     f"The synthetic tied-first check {'passed' if audit['syntheticSplitTieCheck'] else 'failed'}.")
    if not any((parity, finish, audit)):
        lines.append("Verification receipts unavailable.")
    return lines


def markdown(data):
    text = ["# Four-player automata experiment", "", headline(data), ""]
    cfg = data["selected"]
    status = "Finished" if data["finished"] else "Deadline reached" if data["deadline_reached"] else "Running"
    games = data["completed_games"]
    time_span = (f"{utc(min(r['first'] for r in games))} to {utc(max(r['last'] for r in games))}"
                 if games else "No completed four-arm campaign games yet")
    p = data["protocol"]
    text.extend([f"**{status}.** Campaign window {p.get('startUtc',data['startCalibrationUtc'])} to "
                 f"{p.get('deadlineUtc',data['deadlineUtc'])}. Report snapshot {data['as_of_utc']}. "
                 f"The factorial ledger contains {sum(r['games'] for r in games):,} game receipts. "
                 f"Receipt timestamps span {time_span}.", "",
                 f"Released policy `{p.get('policyVersion','unrecorded')}` at "
                 f"`{p.get('remoteRelease','unrecorded')}`. "
                 + (f"Development selected **{cfg}**." if cfg else "Development selection is pending."), "",
                 "## Evidence available", ""])
    rows = []
    for stage in campaign.STAGES:
        counted = sum(r["games"] for r in games if r["stage"]==stage)
        target = (data.get("targets") or {}).get(stage)
        closed = any(key.startswith(stage+"/") for key in data.get("analysis",{}))
        label = ("Complete" if closed else "Skipped" if target==0 else
                 "Incomplete at deadline" if data["deadline_reached"] and counted else
                 "In progress" if counted else "Not started")
        denom = target * 4 * (3 if stage=="development" else 1) if target is not None else None
        rows.append([stage, f"{counted:,}", f"{denom:,}" if denom is not None else "Pending", label])
    text.extend(table(["Bank","Recorded games","Planned games","Status"], rows))
    text.extend(["", f"The matched release artifact is `{p['releaseMappedAsset']}` "
                 f"with SHA-256 `{p.get('modelSHA256','unrecorded')}`. "
                 "The primary setup uses the printed deck, unrestricted initial cards and ordinary "
                 "Master Art discard timing. Both maps and both opening draw options are represented."])
    text.extend(["","The deal schedule balances four focal seats, two maps and two "
                 "opening options. Win share credits tied winners fractionally. Gains and contrasts are "
                 "percentage-point differences paired within deal and averaged equally across the 16 setup "
                 "cells. Marginal intervals describe each arm's win share. Paired intervals describe the difference. "
                 "Both are approximate two-sided 95% intervals. Primary and replication decisions use one-sided "
                 "Bonferroni bounds over the three candidates. A practical gain requires an estimate of at least "
                 "+1 point and a positive adjusted lower bound. Replication uses its own seeds and stands separately."])
    text.extend(comparisons(data))
    text.extend(verification(data))
    text.extend(supplements.sections(data["supplemental"], NAMES, num, interval, table))
    text.extend(["","The [machine-readable report](results.json) includes setup counts, all development configurations, "
                 "action changes, and policy diagnostics for completed banks."])
    return "\n".join(text)+"\n"


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as tmp:
        tmp.write(content)
    os.replace(tmp.name,path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",required=True,type=Path,help="Directory containing factorial/, historical/ and parity/")
    args = parser.parse_args()
    run = args.run.resolve()
    data = snapshot(run)
    out = run / "report"
    out.mkdir(exist_ok=True)
    atomic_write(out/"results.json",json.dumps(data,indent=2)+"\n")
    atomic_write(out/"results.md",markdown(data))
    print(out/"results.md")


if __name__ == "__main__":
    main()
