"""Outcome summaries from published, completed comparisons only."""
import json
from pathlib import Path
import re


# In order of relevance to the next decision. Prefer a joint test to its training rounds.
QUESTIONS = {
    "confirm": (("candidate", "The combined strategy", "Hard"),),
    "ablation": (("candidate", "The initial combination", "Hard"),
                 ("over-without-bid", "New bids", "the old bids"),
                 ("over-without-commodity", "New commodity timing", "the old timing"),
                 ("over-without-purchase", "New purchases", "Hard’s purchases")),
    "joint-cards": (("candidate", "Changing when the AI sells commodities", "the usual timing"),),
    "joint-markets": (("bid", "New bids", "the purchase strategy"),
                      ("expansion", "New expansion choices", "the purchase strategy"),
                      ("both", "Changing bids and expansion together", "the purchase strategy")),
    "purchase-ablation": (("candidate", "New purchases", "Hard"),
                          ("economy", "Economic forecasts", "purchases without them"),
                          ("survival", "Survival forecasts", "purchases without them")),
    "purchase-controls": (("guarded-over-learner", "Blocking fatal purchases", "the original learner"),
                          ("adaptive-over-guarded", "Planning near Chaos", "blocking fatal purchases alone")),
    "replication": (("learner", "The original purchase strategy", "Hard"),),
}
TRIALS = {
    "bid": ("New bids", "the previous strategy"),
    "expansion": ("New expansion choices", "the previous strategy"),
    "commodity": ("Changing when the AI sells commodities", "the usual timing"),
    "purchase": ("New purchases", "Hard"),
    "reply": ("An opponent using new bids", "Hard"),
}
STAGES = {
    "replication": "Can the original purchase strategy beat Hard again?",
    "purchase": "Which purchases help the AI win without risking elimination?",
    "markets": "Do better bids and expansion choices work together?",
    "cards": "When should the AI sell its commodity cards?",
    "reply-fit": "Can opponents learn to counter the new strategy?",
    "reply-test": "Can opponents counter the new strategy by changing their bids?",
    "ablation": "Which improvements disappear when we remove one change at a time?",
    "confirm": "Can the combined strategy beat Hard again on fresh deals?",
    "integration": "Which improvements hold up when combined?",
    "qualification": "Does the new strategy beat Hard in independent testing?",
}
REPORT_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError)


def _read(path):
    # Never include worker logs, raw exception messages, or private game records in mail.
    if path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("Invalid report file")
    return json.loads(path.read_bytes())


def _players(counts):
    sizes = [str(n) for n in sorted(counts)]
    if sizes == ["3", "4", "5", "6"]:
        return "all four table sizes"
    return (" and ".join(sizes) if len(sizes) <= 2 else
            ", ".join(sizes[:-1]) + " and " + sizes[-1]) + " players"


def _points(gain):
    return f"{100 * gain:+.2f} points"


def _note(score, minimum):
    if score.get("unsafe"):
        return "failed the safety check"
    if score.get("changed") == 0:
        return "play was identical"
    if (score.get("lower") or 0) <= 0:
        return "no clear gain" if score["gain"] >= 0 else ""
    if score["gain"] < minimum:
        return "below the 1-point target"
    return ""


def _headline(title, reference, scores, minimum):
    improved = [n for n, score in scores.items()
                if score.get("changed") != 0 and not score.get("unsafe")
                and (score.get("lower") or 0) > 0 and score["gain"] >= minimum]
    if minimum:
        if improved:
            return f"The strategy cleared the repeat test against Hard at {_players(improved)}."
        return "No table size cleared the repeat test against Hard."
    if improved:
        verb = "beat Hard" if reference == "Hard" else "helped"
        return f"{title} {verb} at {_players(improved)}."
    if any(score.get("unsafe") for score in scores.values()):
        return f"{title} failed a safety check."
    if all(score.get("changed") == 0 for score in scores.values()):
        return f"{title} left play unchanged."
    if all(score["gain"] < 0 for score in scores.values()):
        return f"{title} scored lower than {reference} at every tested table size."
    return f"{title} showed no clear improvement over {reference}."


def _comparison(name, decision, question):
    key, title, reference = question
    scores = {n: row[key] for n, row in sorted(decision["counts"].items()) if key in row}
    if not scores:
        return None
    minimum = .01 if name == "confirm" else 0
    summary = _headline(title, reference, scores, minimum)
    details = decision.get("diagnosis", {}).get("contrasts", {}).get(key, {}).get("counts", {})
    lines = [f"First-place share compared with {reference} (percentage points)"]
    for n, score in scores.items():
        result = details.get(n, {})
        before, after = result.get("right", {}), result.get("left", {})
        change = _points(score["gain"])
        if "win" in before and "win" in after:
            change = f"{before['win']:.1%} → {after['win']:.1%} ({change})"
        note = _note(score, minimum)
        lines.append(f"• {n} players   {change}" + (f" · {note}" if note else ""))
    return summary, "\n".join(lines)


def _replication(decision):
    passed = [n for n, model in decision["winners"].items() if model]
    yield (f"At least one purchase strategy passed the repeat test at {_players(passed)}."
           if passed else "Neither purchase strategy passed the repeat test.")
    groups = decision["diagnosis"]["contrasts"]["learner"]["counts"]
    n, result = min(groups.items(), key=lambda entry: entry[1]["gain"]["mean"])
    if result["gain"]["mean"] < 0:
        yield (f"At {n} players, Chaos eliminated the original learner in "
               f"{result['left']['chaos']:.1%} of games and Hard in {result['right']['chaos']:.1%}. "
               f"Games where only one was eliminated accounted for "
               f"{_points(result['oneEliminatedGain']['mean'])} of the change in first-place share. "
               f"Games where both survived accounted for {_points(result['survivorGain']['mean'])}.")


def _questions(name, decision):
    if name in QUESTIONS:
        return QUESTIONS[name]
    # Use a fixed preference for exploratory models, never the largest observed gain.
    for key in ("adjusted", "shared", "independent"):
        if any(key in row for row in decision["counts"].values()):
            return [(key, *TRIALS[name.split("-")[0]])]
    return []


def _comparisons(status, previous):
    prior = previous.get("banks", {})
    fresh = {name for name, bank in status["banks"].items()
             if bank["sealed"] and bank["section"] != "qualification"
             and not prior.get(name, {}).get("sealed")}
    names = [name for name in QUESTIONS if name in fresh]
    if names:
        return names
    if "reply-test" in fresh:
        return ["reply-test"]
    # Prefer a later stage and round, regardless of the observed gains.
    for family in ("commodity", "expansion", "bid", "purchase"):
        trials = [name for name in fresh if re.fullmatch(f"{family}-[0-9]+-test", name)]
        if trials:
            return [max(trials, key=lambda name: int(name.split("-")[1]))]
    return []


def _findings(root, status, previous):
    names = _comparisons(status, previous)
    results, notes = [], []
    for name in names:
        try:
            decision = _read(root / "results" / (name + ".json"))["decision"]
            for question in _questions(name, decision):
                comparison = _comparison(name, decision, question)
                if comparison:
                    results.append(comparison)
            if name == "replication" and names[0] == name:
                notes.extend(_replication(decision))
        except REPORT_ERRORS:
            notes.append("A completed comparison could not be read. Check the development report.")

    if not results:
        return notes
    headline, details = results[0]
    if names[0] == "reply-test":
        notes.append("The opponent and Hard each played against copies of the new strategy.")
    others = [text for text, _ in results[1:4]]
    if others:
        notes.append("Other findings\n" + "\n".join("• " + line for line in others))
    return [headline, details, *notes, "These are preliminary results from simulated games."]


def _verdict(root):
    if not (root / "finished").is_file() or not (root / "report.md").is_file():
        return ["The final report is still pending."]
    if not (root / "evaluation.json").is_file():
        if (root / "review.json").is_file():
            return ["Review requested. Check the final report because the evaluation is missing."]
        return ["Keep Hard. The campaign ended before independent testing."]
    final = _read(root / "evaluation.json")
    qualified = final["qualified"]
    headline = (f"Review requested for {_players(qualified)}." if qualified else
                "Keep Hard at every table size.")
    lines = ["First-place share against Hard on selected setups (percentage points)"]
    for n in ("3", "4", "5", "6"):
        result = final["counts"].get(n)
        if not result:
            lines.append(f"• {n} players   Keep Hard. No independent result.")
            continue
        effect = result["tests"]["incumbent"]
        if int(n) in qualified:
            verdict = "Qualified for review"
        elif any(not test["passed"] for test in result["chaos"].values()):
            verdict = "Keep Hard. The risk of elimination failed the safety check"
        else:
            verdict = "Keep Hard. Performance fell short"
        count = len(result["cells"])
        setups = "setup" if count == 1 else "setups"
        lines.append(f"• {n} players   {verdict}. "
                     f"{_points(effect['gain'])} across {count} {setups}.")
    action = ("Review the selected setups before deciding whether to start release checks. "
              if qualified else "")
    return [headline, "\n".join(lines), action + "The live game is unchanged."]


def _current(status):
    name = status.get("bank")
    block = status["banks"].get(name)
    if not block:
        return []
    question = STAGES.get(name, STAGES.get(block["section"], "Testing the next strategy."))
    done, total = block["completed"], block["size"]
    progress = (f"{done:,} of {total:,} deals complete" +
                (f" ({done / total:.0%})" if total else ""))
    if status["state"] == "analyzing":
        progress = "Analyzing the completed games."
    elif block["section"] == "qualification":
        progress = "Current test only · " + progress
    if block["section"] == "qualification":
        progress += "\nResults stay private until all independent tests finish."
    elif block["section"] == "integration":
        progress += "\nOnly confirmed improvements advance to independent testing."
    return [question, progress]


def _progress(status, previous):
    games = sum(status["completedExecutions"].values())
    before = sum(previous.get("completedExecutions", {}).values())
    delta = f" ({games - before:+,} since the last briefing)" if previous else ""
    return (f"{games:,} games completed{delta}. "
            f"{status['charged'] / status['limit']:.1%} of the budget used, including retries.")


def _daily(root, status, previous):
    sections = _findings(root, status, previous)
    current = _current(status)
    if sections:
        if current:
            sections.append("Now testing\n" + "\n".join(current))
        return sections

    sections = current or ["The next comparison is still pending."]
    name = status.get("bank")
    if not previous and name == "replication" and (root / "manifest.json").is_file():
        prior = _read(root / "manifest.json")
        counts = [prior["cells"][i]["count"] for i in prior["priorEligible"]]
        history = ", ".join(f"{counts.count(n)} at {n} players" for n in range(3, 7))
        sections.append(f"The earlier purchase study qualified {len(counts)} setups ({history}).")
    elif current and status["banks"][name]["section"] != "qualification":
        sections.append("No new comparison has finished since the last briefing." if previous
                        else "The first comparison is still pending.")
    return sections


def render(root: Path, status: dict, previous: dict) -> str:
    """The opening sentence doubles as the subject. Only delivered mail advances previous."""
    root = Path(root)
    if status.get("smoke"):
        return "Rehearsal only. Small samples cannot establish strategy strength.\n"
    complete = status["state"] == "complete"
    if complete:
        try:
            sections = _verdict(root)
        except REPORT_ERRORS:
            sections = ["Check the final report for the decision. The summary could not be read."]
    else:
        sections = _daily(root, status, previous)
    sections.append(_progress(status, previous))
    report = root / ("report.md" if complete else "development.md")
    if report.is_file():
        sections.append(f"Full report on your Mac\n{report}")
    return "\n\n".join(sections) + "\n"
