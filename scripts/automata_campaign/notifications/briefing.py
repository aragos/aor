"""Plain-text daily research briefing from published, sealed campaign evidence only."""
import json
from pathlib import Path
import re


# Prioritize decisions over intermediate rounds when a day contains many completed blocks.
QUESTIONS = {
    "replication": (("learner", "Original purchase learner vs Hard"),),
    "confirm": (("candidate", "Fresh confirmation vs Hard"),),
    "purchase-ablation": (("candidate", "New purchases vs Hard"),
                          ("survival", "Keeping the survival forecasts"),
                          ("economy", "Keeping the economic forecasts")),
    "purchase-controls": (("guarded-over-learner", "Blocking fatal purchases"),
                          ("adaptive-over-guarded", "Adding planning near Chaos")),
    "ablation": (("candidate", "Combined policy vs Hard"),
                 ("over-without-purchase", "Restoring learned purchases with other choices fixed")),
    "joint-markets": (("bid", "Bidding alone"), ("expansion", "Expansion alone"),
                      ("both", "Bidding and expansion together")),
    "joint-cards": (("candidate", "Adding card play decisions"),),
}
PRIORITIES = {"ordinary": "ordinary play", "economy": "economic choices",
              "survival": "near-Chaos choices"}
STAGES = {
    "replication": "Retesting the original learner and planner at every table size.",
    "purchase": "Testing how purchases affect survival, future income and wins.",
    "markets": "Testing whether new bids and expansion choices work together.",
    "cards": "Testing commodity timing, Black Death targeting and leader play.",
    "integration": "Checking which improvements survive together against new responses.",
    "qualification": "The controller is locked. Outcomes stay private until evaluation ends.",
}


def _points(x):
    return f"{100 * x:+.2f} pp"


def _read(path):
    # Never include worker logs, raw exception messages, or private game records in mail.
    if path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("Invalid report file")
    return json.loads(path.read_bytes())


def _progress(status, previous):
    games = sum(status["completedExecutions"].values())
    before = sum(previous.get("completedExecutions", {}).values())
    delta = f" ({games - before:+,} since the last briefing)" if previous else ""
    lines = [f"{games:,} games completed{delta}. "
             f"{status['charged']:,} of {status['limit']:,} executions charged including retries."]
    name = status.get("bank")
    if status["state"] in ("running", "analyzing") and name in status["banks"]:
        block = status["banks"][name]
        lines.append(f"Current block {name} has {block['completed']:,} of {block['size']:,} deals. "
                     + STAGES.get(name, STAGES.get(block["section"], "")))
    elif status["state"] != "complete":
        lines.append(f"Campaign state is {status['state']}.")
    return lines


def _effect(score):
    if score.get("changed") == 0:
        return "unchanged play"
    value = _points(score["gain"])
    if score.get("unsafe"):
        return value + " (safety veto)"
    if score.get("lower") is None or score["lower"] <= 0:
        return value + " (gain unconfirmed)"
    return value


def _comparison(title, counts, key):
    values = [f"{n}p {_effect(scores[key])}" for n, scores in sorted(counts.items()) if key in scores]
    return f"{title} — " + ", ".join(values) + "." if values else ""


def _risk(decision):
    """Separate observed contributions without attributing the loss to a cause."""
    groups = decision["diagnosis"]["contrasts"]["learner"]["counts"]
    n, result = min(groups.items(), key=lambda entry: entry[1]["gain"]["mean"])
    if result["gain"]["mean"] >= 0:
        return ""
    left, right = result["left"], result["right"]
    return (f"At {n} players, the learner entered Chaos in {left['chaos']:.1%} of games "
            f"vs {right['chaos']:.1%} for Hard. Deals where only one entered Chaos contributed "
            f"{_points(result['oneEliminatedGain']['mean'])} to the overall change. "
            f"Deals where both survived contributed {_points(result['survivorGain']['mean'])}. "
            "These groups locate the loss without establishing its cause.")


def _sampling(name, decision):
    choices = decision["followUp"]
    groups = []
    for key, label in PRIORITIES.items():
        counts = [n for n, selected in sorted(choices.items()) if key == selected]
        if counts:
            groups.append(f"{label} at {'/'.join(counts)} players")
    return f"Purchase round {name.split('-')[1]} emphasized " + " and ".join(groups) + "."


def _highlights(name, decision):
    if name.endswith("-fit"):
        if "followUp" in decision:
            yield _sampling(name, decision)
        for n, group in sorted(decision.get("counts", {}).items()):
            split = group.get("mechanism")
            if split and split["outcome"] == "same reversal observed":
                positive = split["check"][1]["gain"] > 0
                condition = "increased" if positive else "stayed flat or decreased"
                yield (f"At {n} players, a higher {split['anchor']} helped when "
                       f"{split['feature']} {condition} and hurt in the other cases. "
                       "The association held on reserved deals. It needs a controlled test.")
        return
    counts = decision["counts"]
    if name in QUESTIONS:
        for key, title in QUESTIONS[name]:
            yield _comparison(title, counts, key)
        if name == "replication":
            yield _risk(decision)
            passed = [n for n, model in sorted(decision["winners"].items()) if model]
            yield ("Replication cleared at " + "/".join(passed) + " players." if passed
                   else "Neither original policy cleared replication at any table size.")
        return

    # Report one prespecified model per training round to avoid selecting the largest gain.
    if name.endswith("-test"):
        choices = ("adjusted", "shared", "independent")
        key = next((k for k in choices if any(k in scores for scores in counts.values())), None)
        if key:
            title = name[:-5].replace("-", " ").capitalize()
            reference = "Hard" if name.startswith(("purchase-", "reply-")) else "previous policy"
            yield _comparison(f"{title}, {key} model vs {reference}", counts, key)


def _findings(root, status, previous):
    prior = previous.get("banks", {})
    fresh = [name for name, bank in status["banks"].items()
             if bank["sealed"] and bank["section"] != "qualification"
             and not prior.get(name, {}).get("sealed")]
    if not fresh:
        return ["No new development results were sealed since the last briefing." if previous else
                "The first completed development results are still pending."]

    quantity = "one completed block" if len(fresh) == 1 else f"{len(fresh)} completed blocks"
    lines = [f"New development results from {quantity}",
             "Changes in first-place share are in percentage points (pp). A gain is unconfirmed "
             "when the adjusted lower bound is missing or at most zero. "
             "Development results alone cannot qualify a policy."]
    priority = list(QUESTIONS) + ["purchase-1-fit", "purchase-2-fit"]
    highlights = []
    fits = 0
    for name in dict.fromkeys(priority + sorted(fresh, reverse=True)):
        if name not in fresh or not re.fullmatch("[a-z0-9-]+", name):
            continue
        try:
            decision = _read(root / "results" / (name + ".json"))["decision"]
            if name.endswith("-fit"):
                fits += decision["eligible"]
            highlights.extend(line for line in _highlights(name, decision) if line)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            highlights.append(f"The published summary for {name} could not be read.")
    if fits:
        lines.append(f"Training sampled {fits:,} eligible decisions.")
    lines.extend("• " + text for text in highlights[:10])
    if len(highlights) > 10:
        lines.append("Further comparisons are in development.md.")
    return lines


def _verdict(root):
    if not (root / "evaluation.json").is_file():
        return ["The campaign ended before independent evaluation. Keep Hard."]
    final = _read(root / "evaluation.json")
    qualified = final["qualified"]
    lines = ["Independent decision"]
    for n, result in sorted(final["counts"].items()):
        effect = result["tests"]["incumbent"]
        if int(n) in qualified:
            verdict = "qualified for human review"
        elif any(not test["passed"] for test in result["chaos"].values()):
            verdict = "keep Hard, Chaos safety requirement missed"
        else:
            verdict = "keep Hard, performance requirement missed"
        lines.append(f"• {n} players across {len(result['cells'])} selected setups, "
                     f"{_points(effect['gain'])} vs Hard, {verdict}.")
    lines.append("Review the candidate before any release. Production is unchanged." if qualified
                 else "No player count qualified. Production is unchanged.")
    return lines


def render(root: Path, status: dict, previous: dict) -> str:
    """Compare status snapshots from this run. Pass {} until the first successful briefing."""
    root = Path(root)
    lines = _progress(status, previous)
    paths = ["status.json", "diagnosis.md", "development.md"]
    if status.get("smoke"):
        lines.insert(0, "Rehearsal only. Small samples cannot establish strategy strength.")
    elif status["state"] == "complete":
        if (root / "finished").is_file() and (root / "report.md").is_file():
            try:
                lines.extend(["", *_verdict(root)])
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                lines.append("Check report.md for the final decision.")
            paths.extend(["report.md", "review.json"])
        else:
            lines.append("The final report has yet to be published.")
    if (not previous and not status.get("smoke") and status.get("bank") == "replication"
            and (root / "manifest.json").is_file()):
        prior = _read(root / "manifest.json")
        cells = prior["cells"]
        counts = [cells[i]["count"] for i in prior["priorEligible"]]
        history = ", ".join(f"{counts.count(n)} at {n} players" for n in range(3, 7))
        lines.extend(["", "Starting evidence from the completed purchase study",
                      f"The original learner passed independent testing on {len(counts)} "
                      f"selected setups ({history}).",
                      "The new campaign tests whether earlier recovery and better timing of "
                      "investments can help at larger tables."])
    lines.extend(["", *_findings(root, status, previous)])
    if status["state"] in ("running", "analyzing"):
        name = status.get("bank", "")
        section = status["banks"].get(name, {}).get("section")
        if name == "replication":
            lines.append("Next, isolate the effects of avoiding fatal purchases and planning near Chaos.")
        elif section == "purchase" and name != "purchase-ablation":
            lines.append("The next purchase comparison will test repeated play on fresh deals.")
        elif section in ("markets", "cards"):
            lines.append("Later comparisons will remove one strategy at a time to isolate its effect.")
        elif section == "integration":
            lines.append("Only a confirmed improvement can advance to independent screening.")
    lines.extend(["", "Evidence on your Mac"])
    lines.extend(str(root / name) for name in paths if (root / name).is_file())
    return "\n".join(lines) + "\n"
