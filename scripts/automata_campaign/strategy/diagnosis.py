"""Exploratory comparisons from sealed paired games, without storing trajectories.

Every confirmed deal contributes to the win decomposition. Turn-seven observations
use the intersection of the two arms' at-risk populations. Neither the explanatory
subgroups nor these nominal intervals constitute a qualification test.
"""
from collections import Counter, defaultdict
from math import sqrt
from statistics import fmean

import design
import qualification as paired
import study_design


EARLY = ("cardMisery7", "recovered7", "relief7", "stabilization7", "humanBody7",
         "holyIndulgence7", "markers7", "cash7", "misery7")
GAME = ("cardMisery", "recovered", "relief", "stabilization")
TRIGGERS = tuple(key for key in design.TRIGGERS if key != "survived")
PRIORITY = {
    "replication": (("learner", "hard"), ("combined", "hard")),
    "purchase-controls": (("guarded", "learner"), ("adaptive", "guarded")),
    "ablation": (("candidate", "hard"), ("candidate", "without-purchase"),
                 ("candidate", "without-black-death"), ("candidate", "without-leader")),
}


def _interval(estimates):
    """Match the evidence bank's equal setup, lineup and focal seat weights."""
    estimate = paired._pool(estimates)
    half = paired.NOMINAL_Z * sqrt(estimate.variance)
    return dict(mean=estimate.gain, lower=estimate.gain - half if half else None,
                upper=estimate.gain + half if half else None)


class _Arm:
    """One fixed-size set of counters per setup and roster, plus raw card and trigger counts."""

    def __init__(self):
        self.by_setup = defaultdict(Counter)
        self.card_play = Counter()
        self.triggers = Counter()
        self.losses = Counter()
        self.fatal = 0
        self.fatal_losses = 0
        self.example = None

    def add(self, row, arm, other, through):
        diag = arm["diagnostics"]
        group = self.by_setup[row["cell"]]
        group["deals"] += 1
        group["win"] += arm["win"]
        group["chaos"] += arm["score"] is None
        for key in ("turns", "opportunities", "switches", "nodes", "nanos"):
            group[key] += arm[key]
        for key in GAME:
            group[key] += diag[key]
        for key in design.CARD_MEASURES:
            self.card_play[key] += diag[key]
        if through:
            group["through"] += 1
            for key in EARLY:
                group[key] += diag[key]
        if arm["score"] is not None:
            return
        trigger = diag["trigger"]
        self.triggers[trigger] += 1
        if other["win"] > 0:
            self.losses[trigger] += 1
        if diag["fatalOverride"]:
            self.fatal += 1
            self.fatal_losses += other["win"] > 0
            if self.example is None:
                self.example = dict(seed=row["seed"], cell=row["cell"][1], roster=row["roster"],
                                    seat=row["seat"], turn=diag["chaosTurn"])

    def summary(self):
        def mean(key):
            return fmean(group[key] / group["deals"] for group in self.by_setup.values())

        through = mean("through")
        opportunities = mean("opportunities")
        return dict(win=mean("win"), chaos=mean("chaos"), turns=mean("turns"),
                    switchRate=mean("switches") / opportunities if opportunities else None,
                    nodes=mean("nodes"), nanosPerGame=mean("nanos"),
                    fullGame={key: mean(key) for key in GAME},
                    cardPlay=dict(self.card_play),
                    turn7={key: mean(key) / through if through else None for key in EARLY},
                    triggers={key: self.triggers[key] for key in TRIGGERS},
                    losses={key: self.losses[key] for key in TRIGGERS},
                    fatalOverrides=self.fatal, fatalLosses=self.fatal_losses,
                    fatalExample=self.example)


def _follow_up(left, chaos, crossing, surviving, gain):
    """Allocate exploratory samples only. An observed unsafe choice warrants a direct test."""
    def negative(interval):
        return interval["upper"] is not None and interval["upper"] < 0

    survival = (left["fatalOverrides"] or (chaos["lower"] is not None and chaos["lower"] > 0)
                or negative(crossing))
    if survival:
        return "survival"
    if negative(surviving) or negative(gain):
        return "economy"
    return "ordinary"


class _Comparison:
    def __init__(self):
        self.left = _Arm()
        self.right = _Arm()
        self.win = paired._Bank()
        self.chaos = paired._Bank()
        self.crossing = paired._Bank()
        self.surviving = paired._Bank()
        self.outcomes = Counter()
        self.through = 0

    def add(self, row, left, right):
        through = left["diagnostics"]["through7"] and right["diagnostics"]["through7"]
        self.through += through
        self.left.add(row, left, right, through)
        self.right.add(row, right, left, through)
        a, b = left["score"] is None, right["score"] is None
        self.outcomes[a, b] += 1
        gain = left["win"] - right["win"]
        self.win.add(row, gain)
        self.chaos.add(row, a - b)
        self.crossing.add(row, gain if a != b else 0.)
        self.surviving.add(row, gain if not (a or b) else 0.)

    def summary(self, shared):
        estimates = self.win.estimates()
        by_cell = defaultdict(list)
        for (_, cell), estimate in estimates.items():
            by_cell[cell].append(estimate.gain)
        overlap = [est for key, est in estimates.items() if key in shared]
        gain = _interval(estimates.values())
        chaos = _interval(self.chaos.estimates().values())
        crossing = _interval(self.crossing.estimates().values())
        surviving = _interval(self.surviving.estimates().values())
        left, right = self.left.summary(), self.right.summary()
        return dict(
            deals=sum(self.outcomes.values()), through7=self.through,
            bothSurvive=self.outcomes[False, False], bothChaos=self.outcomes[True, True],
            leftOnlyChaos=self.outcomes[True, False], rightOnlyChaos=self.outcomes[False, True],
            setups=len(by_cell), losingSetups=sum(fmean(g) < 0 for g in by_cell.values()),
            sharedSetups=len({cell for _, cell in shared}),
            sharedGain=_interval(overlap) if overlap else None,
            left=left, right=right, gain=gain, extraChaos=chaos,
            oneEliminatedGain=crossing, survivorGain=surviving,
            followUp=_follow_up(left, chaos, crossing, surviving, gain),
        )


def _common(groups, config):
    """Intersect actual lineups and setup options, excluding count-specific Hard routing."""
    if len(groups) < 2:
        return defaultdict(set)
    signatures = {}
    for count, comparison in groups.items():
        def signature(roster, cell):
            options = config["cells"][cell]
            return (roster, *(options.get(k) for k in study_design.FIELDS if k != "count"))

        signatures[count] = {key: signature(*key) for key in comparison.win.seats}
    common = set.intersection(*(set(group.values()) for group in signatures.values()))
    return {count: {key for key, setup in group.items() if setup in common}
            for count, group in signatures.items()}


def analyze(rows, config, contrasts):
    """One pass over a complete bank. The first comparison sets development priorities."""
    if not contrasts:
        raise ValueError("Diagnostics require a named paired comparison")
    groups = {name: defaultdict(_Comparison) for name in contrasts}
    for row in rows:
        sample = dict(row, cell=(row["roster"], row["cell"]))
        arms = row["result"]["arms"]
        for name, (left, right) in contrasts.items():
            groups[name][row["count"]].add(sample, arms[left], arms[right])
    primary = next(iter(contrasts))
    if not groups[primary]:
        raise ValueError("Diagnostics require completed deals")
    results = {}
    for name, (left, right) in contrasts.items():
        shared = _common(groups[name], config)
        counts = {str(n): comparison.summary(shared[n])
                  for n, comparison in sorted(groups[name].items())}
        results[name] = dict(left=left, right=right, counts=counts)
    return dict(primary=primary, contrasts=results,
                followUp={n: c["followUp"] for n, c in results[primary]["counts"].items()})


def _points(interval):
    if interval is None:
        return "—"
    mean = f"{100 * interval['mean']:+.2f}"
    if interval["lower"] is None:
        return mean + " [—]"
    return mean + f" [{100 * interval['lower']:+.2f}, {100 * interval['upper']:+.2f}]"


def _pair(result, key):
    if not result["through7"]:
        return "—"
    return " / ".join(f"{result[arm]['turn7'][key]:.2f}" for arm in ("left", "right"))


def _hypotheses(n, result):
    left, right = result["left"], result["right"]
    lines = []
    example = left["fatalExample"]
    if example:
        lines.append(f"At {n} seats, {left['fatalOverrides']:,} overrides of safe Hard purchases "
                     f"caused immediate Chaos. The other version placed first in "
                     f"{left['fatalLosses']:,} of those games, including ties. Check setup "
                     f"{example['cell']}, seat {example['seat']}, seed `{example['seed']}`, "
                     f"turn {example['turn']}. Compare a guard alone.")
    if (result["followUp"] == "survival"
            and (not example or sum(left["losses"].values()) > left["fatalLosses"])):
        losses = left["losses"]
        total = sum(losses.values())
        cards = losses["cards"] + losses["finalCards"]
        line = f"**{n} seats** · "
        if total:
            line += f"Card play delivered the last step in {cards:,} of {total:,} selected losses. "
        if losses["stabilization"] > cards:
            line += "Retest while reserving enough cash to stabilize."
        elif result["through7"] and left["turn7"]["recovered7"] < right["turn7"]["recovered7"]:
            line += ("The first policy recovered fewer spaces by turn seven in the matched "
                     "subset. Test earlier access to relief on fresh deals.")
        else:
            line += "Test reserves for damage from remaining cards on fresh deals."
        lines.append(line)
    upper = result["survivorGain"]["upper"]
    if result["followUp"] == "economy" or (upper is not None and upper < 0):
        lines.append(f"At {n} seats, test whether earlier token access converts into markets "
                     "and income before the game ends.")
    return lines


def _card_play(comparison):
    """Keep the play counts visible as either policy can change how often it plays a card."""
    def rate(total, plays):
        return f"{total:,} ({total / plays:.1%})" if plays else "—"

    lines = ["", "Card use by the focal player across all deals. Counts are raw. Percentages "
             "use all Black Death plays or all leader plays in that row.", "",
             "| Seats | Policy | Black Death | Self-hits | Avoidable | Leaders | Unfunded "
             "credit | Protected | Gross protection |",
             "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for n, outcome in sorted(comparison["counts"].items()):
        for side in ("left", "right"):
            plays = outcome[side]["cardPlay"]
            events, leaders = plays["blackDeathPlays"], plays["leaderPlays"]
            lines.append(f"| {n} | {comparison[side]} | {events:,} | "
                         f"{rate(plays['selfHits'], events)} | "
                         f"{rate(plays['avoidableSelfHarm'], events)} | {leaders:,} | "
                         f"{rate(plays['unfundedCredit'], leaders)} | "
                         f"{rate(plays['protectedLeaders'], leaders)} | "
                         f"${plays['protectionPaid']:,} |")
    lines += ["", "A self-hit costs the player markers or tokens. It counts as avoidable "
              "when another offered area would cost fewer of one type and no more of the "
              "other, while costing each active rival at least as many of both. Unfunded "
              "credit flags ordinary leader plays with a discount on an unowned advance, "
              "no rebate and no eligible discounted purchase affordable immediately. "
              "Later income or other strategic benefits can justify either play."]
    return lines


def _details(comparison):
    counts = sorted(comparison["counts"].items())
    lines = [
        f"### {comparison['left']} minus {comparison['right']}", "",
        "| Seats | Deals | First place | Change (pp) | Losing setups | Shared setups (pp) | "
        "Chaos | Extra Chaos (pp) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for n, c in counts:
        left, right = c["left"], c["right"]
        lines.append(f"| {n} | {c['deals']:,} | {left['win']:.2%} / {right['win']:.2%} | "
                     f"{_points(c['gain'])} | {c['losingSetups']}/{c['setups']} | "
                     f"{c['sharedSetups']} · {_points(c['sharedGain'])} | "
                     f"{left['chaos']:.1%} / {right['chaos']:.1%} | {_points(c['extraChaos'])} |")
    lines += _card_play(comparison)
    lines += ["", "First-place contributions use **all** deals as the denominator. "
              "Two eliminations contribute zero.", "",
              "| Seats | Only one eliminated | Contribution (pp) | Both survive | "
              "Contribution (pp) |",
              "| ---: | ---: | ---: | ---: | ---: |"]
    for n, c in counts:
        lines.append(f"| {n} | {c['leftOnlyChaos']:,} / {c['rightOnlyChaos']:,} | "
                     f"{_points(c['oneEliminatedGain'])} | {c['bothSurvive']:,} | "
                     f"{_points(c['survivorGain'])} |")
    lines += ["", "Through turn seven, among deals where both versions were still active. "
              "Means show spaces moved on the misery track, ownership proportions, markers "
              "and cash. Recovery includes relief.", "",
              "| Seats | Pairs | Card damage | Recovery | Relief | Human Body | Holy Indulgence "
              "| Markers | Cash |",
              "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for n, c in counts:
        keys = ("cardMisery7", "recovered7", "relief7", "humanBody7", "holyIndulgence7",
                "markers7", "cash7")
        values = " | ".join(_pair(c, key) for key in keys)
        lines.append(f"| {n} | {c['through7']:,} | {values} |")
    lines += ["", "Eliminations where the other version earned first-place credit. "
              "These raw counts describe selected losses. The final trigger may follow "
              "many earlier choices.", "",
              "| Seats | Cards | Final cards | Purchase | Stabilization | Other |",
              "| ---: | ---: | ---: | ---: | ---: | ---: |"]
    for n, c in counts:
        triggers = " | ".join(f"{c['left']['losses'][k]:,} / {c['right']['losses'][k]:,}"
                              for k in TRIGGERS)
        lines.append(f"| {n} | {triggers} |")
    suggestions = [s for n, c in counts for s in _hypotheses(n, c)]
    if suggestions:
        lines += ["", *("- " + s for s in suggestions)]
    return lines


def _controls(name, contrasts):
    """Expose the comparison that motivates a follow-up alongside its measured cost."""
    if name not in ("purchase-1-test", "purchase-2-test", "purchase-ablation", "final-planning"):
        return []
    lines = ["", "### Additional comparisons", "",
             "Planning nodes and measured JVM decision time are means per game for each "
             "arm. Timings depend on the host and exclude the incumbent's base decision.", "",
             "| Comparison | Seats | First place (pp) | Extra Chaos (pp) | Planning nodes "
             "| Time (ms) | Suggested test |", "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for _, pair in sorted(contrasts.items()):
        for n, c in sorted(pair["counts"].items()):
            left, right = c["left"], c["right"]
            lines.append(f"| {pair['left']} minus {pair['right']} | {n} | "
                         f"{_points(c['gain'])} | {_points(c['extraChaos'])} | "
                         f"{left['nodes']:.1f} / {right['nodes']:.1f} | "
                         f"{left['nanosPerGame'] / 1e6:.3f} / {right['nanosPerGame'] / 1e6:.3f} | "
                         f"{c['followUp']} |")
    return lines


def report(name, summary):
    """Render priority contrasts from the sealed summary, including after JSON reload."""
    lines = [f"## Diagnostics for {name}", "",
             "Each pair follows the heading order. Tied winners share first place. Effects give "
             "equal weight to setups and lineups, then seats. Shared setups have the same "
             "options and lineups at all compared counts.", "",
             "Intervals are nominal paired 95% estimates. A dash means no comparison or "
             "zero variance. These exploratory patterns cannot establish a cause or qualify "
             "a policy."]
    contrasts = summary["contrasts"]
    primary = summary["primary"]
    chosen = [primary]
    for pair in PRIORITY.get(name, ()):
        for key, c in contrasts.items():
            if key != primary and (c["left"], c["right"]) == pair:
                chosen.append(key)
    for key in chosen:
        lines += ["", *_details(contrasts[key])]
    lines += _controls(name, contrasts)
    return "\n".join(lines) + "\n"
