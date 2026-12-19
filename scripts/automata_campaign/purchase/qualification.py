"""Deal-paired tests for the frozen purchase policy and the separate planning study.

The coordinator checks the fixed bank sizes and uniqueness before calling select or report.
A cell is one supported count/setup combination. All statistical calculations use win-share
units until rendering. No opponent roster, count or planning comparison shares a test deal.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import ceil, fsum, sqrt
from statistics import NormalDist, fmean


if __package__:
    from .study_design import COUNTS, ROSTERS
else:
    from study_design import COUNTS, ROSTERS

PLANNING_ARMS = ("hard", "learner", "plan", "combined")
# Keep the registered denominators even when no setup survives for a count.
RISK_Z = NormalDist().inv_cdf(1 - .025 / 228)
FINAL_Z = NormalDist().inv_cdf(1 - .025 / (4 * 5))
NOMINAL_Z = NormalDist().inv_cdf(.975)


@dataclass(frozen=True)
class Estimate:
    deals: int
    gain: float
    variance: float  # Variance of the estimated mean, not of individual deals.
    better: int
    worse: int

    def lower(self, z):
        return self.gain - z * sqrt(self.variance) if self.variance > 0 else None

    def clears(self, z, floor):
        lower = self.lower(z)
        return lower is not None and lower > floor

    def interval(self):
        if not self.variance:
            return f"{100 * self.gain:+.2f} (inconclusive)"
        half = NOMINAL_Z * sqrt(self.variance)
        return (f"{100 * self.gain:+.2f} "
                f"[{100 * (self.gain - half):+.2f}, {100 * (self.gain + half):+.2f}]")

    def bound(self, z):
        lower = self.lower(z)
        return "unavailable" if lower is None else f"{100 * lower:+.3f}"


def _seat(frequencies):
    """A small histogram retains exact tie outcomes without storing each full receipt."""
    n = sum(frequencies.values())
    if n < 2:
        raise ValueError("Each focal seat needs at least two independent deals")
    mean = fsum(x * count for x, count in frequencies.items()) / n
    ss = fsum((x - mean) ** 2 * count for x, count in frequencies.items())
    # Repeating one fractional outcome can introduce tiny floating-point residuals.
    variance = ss / (n * (n - 1)) if len(frequencies) > 1 else 0.
    return Estimate(n, mean, variance,
                    sum(count for x, count in frequencies.items() if x > 0),
                    sum(count for x, count in frequencies.items() if x < 0))


def _pool(estimates):
    """Combine independent, equally weighted seats within cells or cells within a count."""
    parts = list(estimates)
    if not parts:
        raise ValueError("No paired comparisons to aggregate")
    return Estimate(sum(x.deals for x in parts), fmean(x.gain for x in parts),
                    fsum(x.variance for x in parts) / len(parts) ** 2,
                    sum(x.better for x in parts), sum(x.worse for x in parts))


class _Bank:
    """Stream one paired contrast, stratified by setup and seat."""

    def __init__(self):
        self.seats = {}
        self.withheld = set()

    def add(self, row, delta):
        cell = row["cell"]
        if cell not in self.seats:
            self.seats[cell] = [Counter() for _ in range(row["count"])]
            if row["withheld"]:
                self.withheld.add(cell)
        if (cell in self.withheld) != row["withheld"]:
            raise ValueError("A setup cannot change holdout status between deals")
        self.seats[cell][row["seat"]][delta] += 1

    def estimates(self):
        cells = {}
        for cell, seats in self.seats.items():
            results = [_seat(seat) for seat in seats]
            if len({s.deals for s in results}) != 1:
                raise ValueError(f"Unbalanced seat assignments for setup {cell}")
            cells[cell] = _pool(results)
        return cells


def _eligible(result):
    return result.gain >= .01 and result.clears(RISK_Z, -.05)


def _difference(arms):
    return arms["learner"]["win"] - arms["hard"]["win"]


def select(rows):
    """Return the ordered setup IDs that clear the independent risk screen."""
    bank = _Bank()
    for row in rows():
        if row["stage"] == "risk":
            bank.add(row, _difference(row["result"]["arms"]))
    return sorted(cell for cell, result in bank.estimates().items() if _eligible(result))


def _risk_lines(risk):
    yield "## Transfer before setup selection"
    yield ""
    yield ("The same four-player weights were tested against incumbent opponents at every "
           "table size. Estimates here include all tested setups, even those that failed "
           "the risk screen. Only the four-player model was fitted.")
    yield ""
    yield "| Seats | Setups | Paired deals | Gain (pp) | Eligible | Of those, positive bound |"
    yield "| ---: | ---: | ---: | ---: | ---: | ---: |"
    for count, cells in sorted(risk.items()):
        result = _pool(cells.values())
        eligible = [x for x in cells.values() if _eligible(x)]
        positive = sum(x.clears(RISK_Z, 0) for x in eligible)
        yield (f"| {count} | {len(cells)} | {result.deals:,} | {result.interval()} | "
               f"{len(eligible)} | {positive} |")
    yield ""
    yield ("Eligibility requires at least +1 pp and an adjusted lower bound above −5 pp. "
           "A setup can clear this harm check without individual evidence of improvement. "
           "Only eligible setups enter the separate final evaluation.")
    yield ""


def _cell_lines(risk):
    yield "## Setup risk checks"
    yield ""
    yield ("IDs are zero-based positions in the frozen playable setup inventory. "
           "A skipped setup stays on Hard regardless of the final group result.")
    yield ""
    yield "| ID | Seats | Deals | Gain (pp) | Adjusted lower (pp) | Next step |"
    yield "| ---: | ---: | ---: | ---: | ---: | --- |"
    for count, cells in sorted(risk.items()):
        for cell, result in sorted(cells.items()):
            decision = "Evaluate" if _eligible(result) else "Skip"
            yield (f"| {cell} | {count} | {result.deals} | {result.interval()} | "
                   f"{result.bound(RISK_Z)} | {decision} |")
    yield ""


def _final_tests(banks, selected):
    """Each roster tests the same selected setups. Withheld is an incumbent subset."""
    results = {}
    if set(banks) != set(ROSTERS):
        raise ValueError("A final comparison requires all four opponent rosters")
    incumbent = banks["incumbent"]
    expected = set(incumbent.seats) if selected is None else selected
    for roster in ROSTERS:
        bank = banks[roster]
        if set(bank.seats) != expected or bank.withheld != incumbent.withheld:
            raise ValueError("Final rosters must use the same frozen setups and holdouts")
        cells = bank.estimates()
        results[roster] = _pool(cells.values())
        if roster == "incumbent" and bank.withheld:
            results["withheld"] = _pool(cells[i] for i in bank.withheld)
    return results


def _passes(roster, result):
    if roster == "incumbent":
        return result.gain >= .01 and result.clears(FINAL_Z, 0)
    return result.clears(FINAL_Z, 0 if roster == "withheld" else -.025)


def _final_lines(final, risk):
    yield "## Independent qualification"
    yield ""
    yield ("Each count needs an estimated gain of at least +1 pp with an adjusted lower bound "
           "above zero against incumbents. Against adopting, mixed and counter lineups, "
           "each bound must exceed −2.5 pp. These decisions apply to the selected group "
           "as a whole. A transfer finding also requires a positive adjusted lower bound "
           "on the selected Standard draw-three subset against incumbents.")
    yield ""
    for count in COUNTS:
        selected = {i for i, x in risk[count].items() if _eligible(x)} if count in risk else None
        if count not in final:
            reason = "independent results pending"
            if selected is not None and not selected:
                reason = "no setups cleared risk"
            yield f"**{count} seats** — {reason}."
            yield ""
            continue
        banks = final[count]
        tests = _final_tests(banks, selected)
        passed = all(_passes(key, tests[key]) for key in ROSTERS)
        decision = "passes" if passed else "fails"
        if "withheld" not in tests:
            finding = "Transfer is inconclusive because no withheld setups qualified for testing."
        elif passed and _passes("withheld", tests["withheld"]):
            finding = "Transfer supported on the selected withheld setups."
        else:
            finding = "Transfer unestablished."
        yield f"### {count} seats"
        yield ""
        yield (f"The group of {len(banks['incumbent'].seats)} selected setups {decision} "
               f"the four-roster gate. {finding}")
        yield ""
        yield "| Roster or subset | Pairs | Better | Worse | Gain (pp) | Adjusted lower (pp) | Test |"
        yield "| --- | ---: | ---: | ---: | ---: | ---: | --- |"
        for key in (*ROSTERS, "withheld"):
            if key in tests:
                estimate = tests[key]
                gate = "Pass" if _passes(key, estimate) else "Miss"
                yield (f"| {key} | {estimate.deals:,} | {estimate.better:,} | {estimate.worse:,} | "
                       f"{estimate.interval()} | {estimate.bound(FINAL_Z)} | {gate} |")
        yield ""


def _effects(arms):
    hard, learner, plan, combined = (arms[key]["win"] for key in PLANNING_ARMS)
    return {
        "Learner minus Hard": learner - hard,
        "Plan minus Hard": plan - hard,
        "Combined minus learner": combined - learner,
        "Combined minus plan": combined - plan,
        "Combined minus Hard": combined - hard,
        "Mean effect of planning": ((plan - hard) + (combined - learner)) / 2,
        "Mean effect of learning": ((learner - hard) + (combined - plan)) / 2,
        "Interaction": (combined - learner) - (plan - hard),
    }


@dataclass
class _Cost:
    """Per-arm totals and a single latency sample per planning deal."""
    switches: int = 0
    opportunities: int = 0
    nodes: int = 0
    nanos: int = 0
    peaks: list = field(default_factory=list)

    def add(self, arm):
        self.switches += arm["switches"]
        self.opportunities += arm["opportunities"]
        self.nodes += arm["nodes"]
        self.nanos += arm["nanos"]
        self.peaks.append(arm["maxNanos"])

    def line(self, name):
        per_deal = self.nanos / len(self.peaks) / 1e6
        peak = sorted(self.peaks)[ceil(.95 * len(self.peaks)) - 1] / 1e6
        rate = f"{self.switches / self.opportunities:.1%}" if self.opportunities else "—"
        return (f"| {name} | {self.switches:,} / {self.opportunities:,} | {rate} | "
                f"{self.nodes:,} | {per_deal:.3f} | {peak:.3f} |")


def _plan_lines(planning, costs):
    yield "## Four-player planning experiment"
    yield ""
    yield ("These exploratory contrasts use fresh deals across all four-player setups. "
           "Plan scores purchase sequences by discounts, income and stabilization costs. "
           "Combined scores the same search space by accumulated learned advantages. "
           "The interaction compares their gains over Hard and the learner, respectively. "
           "Plan changes both valuation and search relative to Hard. "
           "Compute each contrast within deal before calculating uncertainty.")
    yield ""
    yield "| Contrast | Deals | Better | Worse | Gain (pp) |"
    yield "| --- | ---: | ---: | ---: | ---: |"
    for name, bank in planning.items():
        result = _pool(bank.estimates().values())
        yield (f"| {name} | {result.deals:,} | {result.better:,} | {result.worse:,} | "
               f"{result.interval()} |")
    yield ""
    yield "| Arm | Switches / eligible purchases | Rate | Nodes | Mean added ms/game | p95 peak ms |"
    yield "| --- | ---: | ---: | ---: | ---: | ---: |"
    for name in PLANNING_ARMS:
        yield costs[name].line(name)
    yield ""
    yield ("Switches count departures from Hard on the arm's own trajectory. Timings cover "
           "extra focal purchase work in the simulation JVM, excluding ordinary Hard costs. "
           "The peak column gives the 95th percentile of each game's slowest extra decision. "
           "Browser latency, network waits and time until the next human decision remain unmeasured.")
    yield ""


def report(rows):
    """Summarize complete banks in one pass. Hold only histograms and planning peak times."""
    risk = defaultdict(_Bank)
    final = defaultdict(lambda: defaultdict(_Bank))
    planning, costs = defaultdict(_Bank), defaultdict(_Cost)
    for row in rows():
        arms = row["result"]["arms"]
        stage = row["stage"]
        if stage == "risk":
            risk[row["count"]].add(row, _difference(arms))
        elif stage == "final":
            final[row["count"]][row["roster"]].add(row, _difference(arms))
        elif stage == "planning":
            for contrast, delta in _effects(arms).items():
                planning[contrast].add(row, delta)
            for name in PLANNING_ARMS:
                costs[name].add(arms[name])
        else:
            raise ValueError(f"Unrecognized qualification stage {stage}")

    lines = ["# Purchase policy evaluation", "",
             "Gains measure the focal seat’s share of first place in percentage points (pp). "
             "Tied winners split one win. The estimates weight setups equally and seats equally "
             "within each setup. Brackets show nominal 95% paired normal intervals. A zero "
             "variance estimate cannot pass a gate. Only simulation results are included. "
             "No controller changes automatically.", ""]
    screened = {count: bank.estimates() for count, bank in risk.items()}
    if final or risk:
        lines.extend(_final_lines(final, screened))
        lines += ["Adjusted lower bounds are one-sided paired normal approximations. "
                  "Bonferroni allocates 2.5% across 228 setup tests and 2.5% across 16 final "
                  "rosters and four withheld tests. Decisions use unrounded estimates.", ""]
    if risk:
        lines.extend(_risk_lines(screened))
    if planning:
        lines.extend(_plan_lines(planning, costs))
    if risk:
        lines.extend(_cell_lines(screened))
    return "\n".join(lines)
