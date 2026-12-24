"""Human review of sealed evidence, with separate qualification results after completion."""


def describe_fit(decision):
    text = [f"Found {decision['eligible']:,} eligible interventions in this block. "
            f"Fitted {len(decision['models'])} candidate policies."]
    split = decision["mechanism"]
    if not split:
        return text + ["No testable interaction was selected."]
    text += [f"Tested whether the preference for higher **{split['anchor']}** changes "
             f"when **{split['feature']}** increases. The held-out result was "
             f"**{split['outcome']}**. This association does not establish causality.", ""]
    for label, result in zip(split["groups"], split["check"]):
        effect = "unobserved" if result["gain"] is None else f"{100 * result['gain']:+.2f} pp"
        text.append(f"- {label.capitalize()} with {result['deals']:,} paired deals yielded {effect}.")
    if split["counterexample"]:
        text.append(f"- Counterexample in synthetic deal `{split['counterexample']['seed']}`.")
    return text


def report(db, smoke):
    lines = ["# Rehearsal only" if smoke else "# Strategy development", "",
             "Completed development blocks only. Effects are paired differences in first-place "
             "share. Independent qualification requires separate games.", ""]
    for name, bank in db.status()["banks"].items():
        if not bank["sealed"] or bank["section"] == "qualification":
            continue
        decision = db.summary(name)
        cost = f"{bank['charged']:,} executions"
        if bank["cpuReceipts"]:
            cost += f", {bank['cpuNanos'] / 1e9:,.1f} worker CPU seconds on completed deals"
        lines += [f"## [{name}](results/{name}.json)", "", cost, ""]
        if "diagnosis" in decision:
            lines.extend([f"[Paired diagnosis](results/{name}.md)", ""])
        if "models" in decision:
            if "counts" not in decision:
                lines += describe_fit(decision)
            else:
                for n, fit in sorted(decision["counts"].items()):
                    lines += [f"### {n} seats", ""]
                    if "followUp" in decision:
                        lines.append(f"Sampling emphasis is **{decision['followUp'][n]}**.")
                    lines += describe_fit(fit)
                    lines.append("")
        elif "winners" in decision:
            for n, winner in sorted(decision["winners"].items()):
                lines.append(f"- At {n} seats, {winner or 'neither policy'} cleared replication.")
        else:
            lines += ["| Seats | Contrast | Deals | Changed | Gain (pp) | Adjusted lower (pp) | Safety veto |",
                      "| ---: | --- | ---: | ---: | ---: | ---: | --- |"]
            for n, scores in sorted(decision["counts"].items()):
                for key, effect in sorted(scores.items()):
                    lower = "unknown" if effect["lower"] is None else f"{100 * effect['lower']:+.2f}"
                    lines.append(f"| {n} | {key} | {effect['deals']:,} | {effect['changed']:,} | "
                                 f"{100 * effect['gain']:+.2f} | {lower} | "
                                 f"{'Yes' if effect['unsafe'] else '—'} |")
        lines.append("")
    return "\n".join(lines)


# Predeclared, matched interventions. Each outcome is a development signal.
QUESTIONS = {
    "purchase-controls": {
        "guarded-over-learner": "Block fatal overrides",
        "adaptive-over-guarded": "Plan when at risk",
    },
    "purchase-ablation": {
        "survival": "Keep survival forecasts",
        "economy": "Keep economic forecasts",
    },
    "ablation": {
        "over-without-purchase": "Keep learned purchases with other decisions fixed",
        "over-without-black-death": "Keep Black Death timing and targeting",
        "over-without-leader": "Keep leader timing and protection",
    },
}


def _overview(summary):
    lines = ["## Where the original learner gained or lost", "",
             "First-place changes are percentage points against Hard. The two contributions "
             "divide by every matched deal, including those where both versions entered Chaos. "
             "The observed split does not predict the wins a fix would recover.", "",
             "| Seats | Pairs | Change | Only one eliminated | Both survived | "
             "Chaos, learner / Hard | Fatal overrides |",
             "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    comparison = summary["contrasts"]["learner"]
    for n, c in sorted(comparison["counts"].items()):
        columns = " | ".join(f"{100 * c[key]['mean']:+.2f}" for key in
                             ("gain", "oneEliminatedGain", "survivorGain"))
        left, right = c["left"], c["right"]
        lines.append(f"| {n} | {c['deals']:,} | {columns} | "
                     f"{left['chaos']:.2%} / {right['chaos']:.2%} | {left['fatalOverrides']:,} |")
    return lines


def diagnostics(db, final=None, *, smoke=False):
    """Distinguish outcomes selected for explanation from controlled repeat-play tests."""
    lines = ["# Automatic strategy diagnosis", ""]
    if smoke:
        lines += ["**Rehearsal only.** These small samples test the software. "
                  "They cannot support a strategy decision.", ""]
    lines += [
        "Pairing preserves the opening, focal seat, seed and opponent policies. Choices "
        "and subsequent draws can diverge. Descriptive loss groups can suggest a test. "
        "Only fresh, matched comparisons measure the effect of changing a policy.", "",
        *_overview(db.summary("replication")["diagnosis"]), "",
        "## Development evidence", "",
    ]
    tests = []
    for name, bank in db.status()["banks"].items():
        if not bank["sealed"] or bank["section"] == "qualification":
            continue
        decision = db.summary(name)
        if "diagnosis" in decision:
            lines.append(f"- [{name}](results/{name}.md)")
        if "followUp" in decision:
            focus = ", ".join(f"{n} seats ({decision['followUp'][n]})"
                              for n in sorted(decision["counts"]))
            lines.append(f"- [{name}](results/{name}.json) used these sampling priorities for {focus}.")
        for key, label in QUESTIONS.get(name, {}).items():
            for count, scores in sorted(decision["counts"].items()):
                if key not in scores:
                    continue
                effect = scores[key]
                if not effect["changed"]:
                    result = "No change in play"
                elif effect["lower"] is not None and effect["lower"] > 0:
                    result = "Positive adjusted lower bound"
                else:
                    result = "Benefit unconfirmed"
                tests.append(f"| {count} | {label} | {effect['changed']:,} | "
                             f"{100 * effect['gain']:+.2f} | {result} |")
    if tests:
        lines += ["", "## Controlled follow-ups", "",
                  "Forecast tests suppress the new features in one group without refitting. "
                  "Each estimate concerns that intervention as played. Other policies or "
                  "table sizes may respond differently.", "",
                  "| Seats | Change | Changed games | Win gain (pp) | Development result |",
                  "| ---: | --- | ---: | ---: | --- |", *tests]
    if final:
        lines += ["", "## Independent evidence", "",
                  "The controller was locked before screening. No result here steered training.", "",
                  "- [All screened setups](results/screen.md)"]
        for name in final["diagnoses"]:
            lines.append(f"- [{name}](results/{name}.md)")
    lines += ["", "See [development results](development.md) for each paired test.", ""]
    if final:
        lines.append("See [the decision](report.md) for qualification.")
    return "\n".join(lines)
