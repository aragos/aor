"""Read final artifacts or count-only status for each separately registered study."""
import contextlib
import json
import sqlite3
from pathlib import Path


def load_json(path):
    return json.loads(path.read_text())


def metadata(path, key):
    if not path.exists():
        return None
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        table = db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone()
        if table:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return None if row is None else json.loads(row[0])
    return None


def available(closed_path, **fields):
    return {"status":"closed", "artifact":str(closed_path), **fields}


def collect(root):
    result = {}
    path = Path("reserve-pilot/SUMMARY.md")
    if (root/path).exists():
        # The signed-off report is the source of qualitative results for this mechanism screen.
        paragraphs = (root/path).read_text().strip().split("\n\n")
        result["reserve"] = available(path, findings=[p for p in paragraphs if p.startswith(
            ("Eight independently", "The bid intervention", "The retention rule"))])
    path = Path("robustness/summary.json")
    if (root/path).exists():
        result["robustness"] = available(path,summary=load_json(root/path))
    else:
        plan = metadata(root/"robustness/robustness.sqlite3","plan")
        if plan is not None:
            result["robustness"] = {"status":"skipped" if plan["tier"]==0 else "unclosed",
                                    "plannedDeals":plan["tier"]}
    path = Path("turn-learning/result.json")
    db = root / "turn-learning/study.sqlite3"
    if (root/path).exists():
        learned = load_json(root/path)
    else:
        learned = metadata(db,"result")
        path = Path("turn-learning/study.sqlite3")
    if learned is not None:
        item = result["turnLearning"] = available(path,summary=learned)
        for key in ("learned","validation"):
            source = root / f"turn-learning/{key}.json"
            closed = load_json(source) if source.exists() else metadata(db,key)
            if closed is not None:
                item[key] = closed
    path = Path("variant-transfer/summary.json")
    if (root/path).exists():
        result["variantTransfer"] = available(path,summary=load_json(root/path))
    path = Path("bid-mechanism/summary.json")
    if (root/path).is_file():
        closed = load_json(root/path)
        if closed.get("deals") == 2048 and closed.get("games") == 10240:
            result["bidMechanism"] = available(path,summary=closed)
    path = Path("bid-adoption/summary.json")
    if (root/path).is_file():
        closed = load_json(root/path)
        banks = closed.get("rosters", {})
        if closed.get("complete") and all(
            banks.get(roster, {}).get("pairs") == 4096 for roster in ("bid-one", "bid-three")
        ):
            result["bidAdoption"] = available(path,summary=closed)
    path = Path("bid-precision/summary.json")
    if (root/path).is_file():
        closed = load_json(root/path)
        if closed.get("pairs") == 12288 and closed.get("games") == 24576:
            result["bidPrecision"] = available(path,summary=closed)
    path = Path("floor-ablation/summary.json")
    if (root/path).is_file():
        closed = load_json(root/path)
        if closed.get("deals") == 4096 and closed.get("games") == 16384:
            result["floorAblation"] = available(path,summary=closed)
    examples = Path("bid-audit/readout.md")
    if (root/examples).is_file():
        result["bidExamples"] = str(examples)
    cost = Path("feasibility/FEASIBILITY.md")
    if (root/cost).is_file():
        result["costStudy"] = str(cost)
    for key in ("reserve","robustness","turnLearning","variantTransfer","bidMechanism","bidAdoption","bidPrecision","floorAblation"):
        result.setdefault(key,{"status":"unclosed"})
    return result


def sections(studies, names, num, interval, table):
    text = ["","## Supplemental experiments","",
            "Each study uses separate deals and answers a different question. The primary and replication "
            "decisions above use only their own registered samples."]
    def section(key, title):
        item = studies[key]
        text.extend(["",f"### {title}",""])
        if item["status"]=="closed":
            text.extend([f"[Study results](../{item['artifact']})",""])
        elif item["status"]=="skipped":
            text.append("The timing decision selected zero deals.")
        elif item.get("plannedDeals"):
            text.append(f"The fixed tier has {item['plannedDeals']:,} planned deals. No closed result.")
        else:
            text.append("No closed result is available.")
        return item.get("summary")
    section("reserve","Cash reserve and market retention")
    if studies["reserve"]["status"]=="closed":
        text.append("Development mechanism screen only.")
        for p in studies["reserve"]["findings"]:
            text.extend(["",p])
    result = section("bidMechanism","Bid direction and a fixed cap")
    text.append("Motivated by development observations, this separate study pairs the same 2,048 "
                "fresh deals across released Hard, the full bid planner, downward-only and upward-only "
                "adjustments, and a fixed cap of 24 when eligible. Three released Hard rivals play in every arm.")
    if result:
        contrasts = result["comparisons"]
        full = contrasts["FULL-CAP"]
        lo,hi = full["simultaneous_95_pp"]
        verdict = ("favors the full planner" if lo > 0 else "favors the fixed cap" if hi < 0
                   else "includes zero")
        text.extend(["",f"The full planner gained {num(full['estimate_pp'])} pp relative to the fixed cap. "
                    f"The simultaneous 95% interval {interval([lo,hi])} {verdict}.",""])
        comparisons = [("FULL-HARD","Full planner minus released"),("DOWN-HARD","Down only minus released"),
                       ("UP-HARD","Up only minus released"),("CAP-HARD","Fixed cap minus released"),
                       ("FULL-CAP","Full planner minus fixed cap"),("DOWN-UP","Down only minus up only")]
        text.extend(table(["Bid contrast","Paired gain (pp)","Six-comparison adjusted 95% interval (pp)"],
                          [[label,num(contrasts[k]["estimate_pp"]),interval(contrasts[k]["simultaneous_95_pp"])]
                           for k,label in comparisons]))
    result = section("bidPrecision","Independent full planner versus fixed cap")
    text.append("The five-arm bid-mechanism study motivated this separate two-arm experiment "
                "on 12,288 fresh paired deals. Its sole registered comparison is the full bid planner "
                "minus the fixed cap.")
    if result:
        s = result["fullMinusCap"]
        text.extend(["",f"The paired difference was {num(s['estimate_pp'])} pp "
                     f"(standard error {s['se_pp']:.2f} pp, 95% interval {interval(s['ci95_pp'])} pp). "
                     f"Equivalence within one point was "
                     f"{'established' if s['equivalenceWithinOnePoint'] else 'unestablished'}. "
                     f"A full planner advantage exceeding one point was "
                     f"{'established' if s['fullBetterByMoreThanOnePoint'] else 'unestablished'}."])
    result = section("floorAblation","Disabling the late-token floor")
    text.append("This architecture control compares four focal policies on 4,096 fresh paired deals against "
                "three released Hard rivals. FULL applies the bid planner. NO_FLOOR disables only the "
                "released late-token-floor flag. FULL_AT_FLOOR applies the planner only when changing that "
                "flag changes Hard’s actual bid on the same observation.")
    if result:
        text.append("")
        text.extend(table(["Policy","Focal win share"],
                    [[a,f"{100*result['winShare'][a]:.2f}%"]
                     for a in ("HARD","FULL","NO_FLOOR","FULL_AT_FLOOR")]))
        text.append("")
        contrasts = result["comparisons"]
        rows = []
        for key in ("FULL-NO_FLOOR","NO_FLOOR-HARD","FULL_AT_FLOOR-FULL"):
            s = contrasts[key]
            rows.append([key.replace("-"," minus "),num(s["estimate_pp"]),interval(s["simultaneous_95_pp"])])
        text.extend(table(["Paired contrast","Gain (pp)","Three-comparison adjusted 95% interval (pp)"],rows))
    if studies.get("bidExamples"):
        text.extend(["",f"[Bid examples from the decision audit](../{studies['bidExamples']})"])
    result = section("bidAdoption","When other seats adopt bid-only planning")
    text.append("The primary bid result motivated a separate four-arm study with 4,096 fresh paired "
                "deals per roster. One roster gives one rival the bid-only policy and the other gives "
                "it to all three rivals. The main mixed and adopting banks gave those rivals both the "
                "bid and expansion changes.")
    if result:
        rows = []
        for key, label in (("bid-one","One bid-only rival"), ("bid-three","Three bid-only rivals")):
            bank = result["rosters"][key]
            s = bank["contrasts"]["10-00"]
            rows.append([label, *(f"{100*bank['winShare'][a]:.2f}%" for a in ("00","10","01","11")),
                         num(s["estimate_pp"]), interval(s["simultaneous_95_pp"]),
                         "Yes" if s["practical"] else "No"])
        text.append("")
        text.extend(table(["Roster","Released","Bid only","Follow only","Both",
                           "Bid minus released (pp)","Two-roster adjusted 95% interval (pp)",
                           "Practical gain"],rows))
    if studies.get("costStudy"):
        text.extend(["",f"[Offline planner cost and implementation feasibility](../{studies['costStudy']})"])
    result = section("robustness","Sensitivity to planning strength")
    if result:
        text.extend([f"Each of the {result['pairs']:,} fresh deals compared nine configurations and "
                     f"switch settings against one shared released control. The control's win share was "
                     f"{100*result['baseline_win_share']:.2f}%. Bounds account for nine comparisons.",""])
        rows = []
        for k,s in result["comparisons"].items():
            config,arm = k.split("/")
            rows.append([config, names[arm],num(s["estimate_pp"]),interval(s["family_two_sided_95_pp"]),
                         num(s["family_lower_pp"]),"Yes" if s["meets_practical_target"] else "No"])
        text.extend(table(["Strength","Intervention","Gain (pp)","Simultaneous 95% interval (pp)",
                           "Adjusted lower (pp)","Practical gain"],rows))
    result = section("turnLearning","Choosing when to use a plan")
    if result:
        text.extend(["This study fits separate bid and expansion rules on 1,024 target-turn deals. "
                     "The design reserves 512 separate single-turn validation deals and 2,048 distinct "
                     "whole-game confirmation deals.",""])
        if "contrastsVs00" not in result:
            text.append(f"{result.get('status','Study closed')}. {result['wholeGameTransfer']}.")
        else:
            validation = studies["turnLearning"].get("validation",{})
            if validation:
                s = validation["gatedVs00"]
                text.append(f"Single-turn validation on {s['deals']:,} deals estimated "
                            f"{num(s['estimatePP'])} pp, nominal 95% interval {interval(s['ci95PP'])}. "
                            f"The prespecified one-sided 90% bound "
                            f"{'passed' if validation['passed'] else 'missed'} the validation gate.")
            s = result["contrastsVs00"]["11"]
            text.extend(["",f"Whole-game transfer on {s['deals']:,} deals was classified **"
                         f"{result['wholeGameTransfer']}** for the combined learned rule. "
                         f"One-sided 95% lower bound {num(s['lower95PP'])} pp. "
                         f"The +1-point practical-gain criterion "
                         f"{'was met' if result['practicalTarget'] else 'was not met'}.",""])
            rows = [[names["00"],f"{100*result['winShare']['00']:.2f}%","Reference","—"]]
            for arm,s in result["contrastsVs00"].items():
                rows.append([names[arm],f"{100*result['winShare'][arm]:.2f}%",
                             num(s["estimatePP"]),interval(s["ci95PP"])])
            text.extend(table(["Learned policy","Focal win share","Paired gain (pp)","95% interval (pp)"],rows))
    result = section("variantTransfer","Transfer across additional setup options")
    if result:
        text.extend([f"Configuration **{result['configuration']}** crossed deck modification, "
                     "initial-card restrictions and immediate Master Art discard, excluding the "
                     f"primary study's default triple. The engine accepted {result['supportedCells']} "
                     "setup-and-seat cells. Each fresh deal compared all four focal policies.",""])
        for bank in ("registered","descriptive"):
            s = result[bank]
            text.append(f"**{'Registered transfer tier' if bank=='registered' else 'Deadline-limited descriptive sample'}.** "
                        f"{s['balancedBlocks']:,} complete blocks, {s['balancedDeals']:,} balanced deals, "
                        f"{s['excludedReceipts']:,} receipts outside complete balanced blocks.")
            if s.get("contrasts"):
                text.append("")
                rows = [["Released Hard",f"{100*s['winShare']['00']:.2f}%","Reference"] +
                        (["—","—"] if bank=="registered" else [])]
                for k,c in s["contrasts"].items():
                    arm=k.split("-")[0]
                    row = [names[arm],f"{100*s['winShare'][arm]:.2f}%",num(c["estimate_pp"])]
                    if bank=="registered":
                        row.extend([interval(c["ci95_pp"]),num(c["family_lower_pp"])])
                    rows.append(row)
                text.extend(table(["Policy","Focal win share","Paired gain (pp)"]+
                                  (["95% interval (pp)","Adjusted lower (pp)"] if bank=="registered" else []),rows))
            elif bank=="registered":
                text.append("The registered tier has no complete inferential comparison.")
            text.append("")
        text.append("The descriptive stream stopped at the deadline. Game duration can influence its "
                    "sample, so these estimates carry no efficacy claim.")
    return text
