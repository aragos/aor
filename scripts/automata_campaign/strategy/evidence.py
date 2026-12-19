"""Paired first-place share and elimination risk for the larger offline campaign.

Rows are complete matched deals supplied once by the ledger. The coordinator owns
the frozen sample sizes, setup inventory, partitions and receipt uniqueness. All
effects are fractions until rendered as percentage points. String keys survive JSON.
"""
from collections import defaultdict
from math import exp, fsum, log
from statistics import NormalDist

import qualification as paired


CHECKPOINT = {
    "learner": ("learner", "hard"),
    "combined": ("combined", "hard"),
    "planning": ("combined", "learner"),
}
SCREEN_ALPHA = .025 / 228
# At each count reserve six win tests (four lineups, cheaper arm, withheld subset)
# and four Chaos tests. Never redistribute a missing comparison's error allowance.
FINAL_ALPHA = .025 / 40
CHAOS_LIMIT = .025


def _delta(arms, left, right):
    a, b = arms[left]["win"], arms[right]["win"]
    if not (0 <= a <= 1 and 0 <= b <= 1):
        raise ValueError("Each arm must report a finite first-place share from zero to one")
    return a - b


def _summary(estimate, z):
    return dict(deals=estimate.deals, better=estimate.better, worse=estimate.worse,
                gain=estimate.gain, lower=estimate.lower(z))


def _comparisons(rows, contrasts, split_counts):
    """Keep every roster separate even when comparing the same setup across lineups."""
    if not contrasts:
        raise ValueError("Specify at least one paired comparison")
    z = NormalDist().inv_cdf(1 - .05 / len(contrasts))
    groups = defaultdict(lambda: defaultdict(paired._Bank))
    for row in rows:
        count = row["count"]
        banks = groups[str(count) if split_counts else "all"]
        stratum = (count, row["roster"], row["cell"])
        sample = dict(row, cell=stratum)
        arms = row["result"]["arms"]
        for name, (left, right) in contrasts.items():
            banks[name].add(sample, _delta(arms, left, right))
    return {
        group: {name: _summary(paired._pool(bank.estimates().values()), z)
                for name, bank in banks.items()}
        for group, banks in groups.items()
    }


def compare(rows, contrasts):
    """Compare named (left, right) arm pairs with one-sided family error of 5%."""
    results = _comparisons(rows, contrasts, split_counts=False)
    if not results:
        raise ValueError("A development comparison requires completed deals")
    return results["all"]


def compare_counts(rows, contrasts):
    """Give each count its own development decision and 5% comparison family."""
    results = _comparisons(rows, contrasts, split_counts=True)
    if not results:
        raise ValueError("A development comparison requires completed deals")
    return results


def _improved(summary):
    return (summary["gain"] >= .01 and summary["lower"] is not None
            and summary["lower"] > 0)


def _purchase_choice(tests):
    if _improved(tests["combined"]) and _improved(tests["planning"]):
        return "combined"
    return "learner" if _improved(tests["learner"]) else None


def checkpoint(rows):
    """Replicate the frozen purchase policies independently at each table size."""
    counts = compare_counts(rows, CHECKPOINT)
    winners = {count: _purchase_choice(tests) for count, tests in counts.items()}
    return dict(winners=winners, counts=counts)


def _bootstrap_tail_bound(seats, estimate, floor):
    """Upper-bound P(bootstrap gain <= floor) without Monte Carlo tail noise.

    Within a setup and seat, draw n independent deals with replacement from the
    observed paired differences. The Laplace transform of that mean is the nth
    power of a histogram average. Multiply across equally weighted strata, then
    apply Markov's inequality at the normal approximation's minimizing exponent.
    Work on a log scale. This is a conservative sensitivity veto, never a route
    to passing a failed primary test. All setups here have the same seat count.
    """
    tilt = (estimate.gain - floor) / estimate.variance
    terms = []
    for histogram in seats:
        n = sum(histogram.values())
        scale = tilt / (n * len(seats))
        minimum = min(histogram)
        moment = fsum(freq * exp(scale * (minimum - gain))
                      for gain, freq in histogram.items()) / n
        terms.append(n * (scale * (floor - minimum) + log(moment)))
    return exp(min(0., fsum(terms)))


def _test(estimate, seats, alpha, floor, minimum=None):
    """Retain the normal bound and any conflicting sparse-deal sensitivity check."""
    result = _summary(estimate, NormalDist().inv_cdf(1 - alpha))
    passed = (result["lower"] is not None and result["lower"] > floor
              and (minimum is None or estimate.gain >= minimum))
    if passed and estimate.better + estimate.worse < 100:
        bound = _bootstrap_tail_bound(seats, estimate, floor)
        result["bootstrapTailBound"] = bound
        passed = bound < alpha
    return dict(result, passed=passed)


def screen(rows):
    """Record every frozen setup, including those removed by the risk screen."""
    banks = defaultdict(paired._Bank)
    for row in rows:
        if row["roster"] != "incumbent":
            raise ValueError("Screening requires incumbent opponents")
        banks[row["count"]].add(row, _delta(row["result"]["arms"], "candidate", "hard"))
    summaries, cells, eligible = {}, {}, []
    for count, bank in banks.items():
        estimates = bank.estimates()
        summaries[str(count)] = _summary(paired._pool(estimates.values()), paired.NOMINAL_Z)
        for cell, estimate in estimates.items():
            test = _test(estimate, bank.seats[cell], SCREEN_ALPHA, -.05, minimum=.01)
            cells[str(cell)] = dict(test, count=count)
            if test["passed"]:
                eligible.append(cell)
    return dict(eligible=sorted(eligible), cells=cells, descriptive=summaries)


def select(rows):
    """Return setup IDs only. Use screen() when persisting all setup evidence."""
    return screen(rows)["eligible"]


def _risk_upper(rate, deals):
    """Invert the one-sided Bernoulli Chernoff bound for one discordance direction.

    For an observed rate q below the true mean p the tail is bounded by
    exp(-deals * KL(q || p)). Spend half the Chaos test's allowance per direction.
    Keep the conservative endpoint, including for a sample with no observed events.
    """
    target = log(2 / FINAL_ALPHA) / deals
    low, high = rate, 1.
    for _ in range(60):
        p = (low + high) / 2
        if p == low or p == high:
            break
        divergence = (1 - rate) * log((1 - rate) / (1 - p))
        if rate:
            divergence += rate * log(rate / p)
        if divergence < target:
            low = p
        else:
            high = p
    return high


def _chaos_test(bank):
    """Bound candidate-only Chaos minus Hard-only Chaos on independent paired deals.

    A pair with both players eliminated contributes zero. The setup averages weight
    each cell equally. Each deal therefore has weight at most 1/effective, where
    effective is the total sample size in the balanced final design. Convexity of
    each log moment generating function in its argument, then concavity in the
    Bernoulli probability, give the same Chernoff bound with that effective size
    even when different setups have different event probabilities.
    """
    cells = bank.estimates().values()
    effective = len(cells) * min(c.deals for c in cells)
    candidate_only = fsum(c.better / c.deals for c in cells) / len(cells)
    hard_only = fsum(c.worse / c.deals for c in cells) / len(cells)
    hard_only_lower = 1 - _risk_upper(1 - hard_only, effective)
    upper = _risk_upper(candidate_only, effective) - hard_only_lower
    return dict(deals=sum(c.deals for c in cells),
                candidateOnly=sum(c.better for c in cells), hardOnly=sum(c.worse for c in cells),
                gain=candidate_only - hard_only, upper=upper, passed=upper < CHAOS_LIMIT)


def _final_count(banks, cheap, chaos):
    estimates = paired._final_tests(banks, selected=None)
    incumbent = banks["incumbent"]
    if cheap is not None:
        estimates["cheap"] = paired._pool(cheap.estimates().values())
    tests = {}
    for key, estimate in estimates.items():
        if key == "withheld":
            groups = (incumbent.seats[cell] for cell in sorted(incumbent.withheld))
        else:
            groups = (cheap if key == "cheap" else banks[key]).seats.values()
        seats = [histogram for group in groups for histogram in group]
        floor = -.025 if key in ("adopting", "mixed", "counter") else 0.
        tests[key] = _test(estimate, seats, FINAL_ALPHA, floor,
                           minimum=.01 if key == "incumbent" else None)
    safety = {roster: _chaos_test(chaos[roster]) for roster in paired.ROSTERS}
    return dict(cells=sorted(incumbent.seats), tests=tests, chaos=safety)


def final(rows):
    """Require all four win and safety tests plus any compute comparison per count."""
    banks = defaultdict(lambda: defaultdict(paired._Bank))
    chaos = defaultdict(lambda: defaultdict(paired._Bank))
    cheap = defaultdict(paired._Bank)
    includes_cheap = {}
    for row in rows:
        count, roster = row["count"], row["roster"]
        arms = row["result"]["arms"]
        if roster == "incumbent":
            expected = includes_cheap.setdefault(count, "cheap" in arms)
            if ("cheap" in arms) != expected:
                raise ValueError("The cheaper arm must use every incumbent deal or none per count")
            if expected:
                cheap[count].add(row, _delta(arms, "candidate", "cheap"))
        elif "cheap" in arms:
            raise ValueError("The cheaper arm belongs only on incumbent deals")
        banks[count][roster].add(row, _delta(arms, "candidate", "hard"))
        excess = (arms["candidate"]["score"] is None) - (arms["hard"]["score"] is None)
        chaos[count][roster].add(row, excess)
    counts, qualified, transfer = {}, [], []
    for count in sorted(banks):
        details = _final_count(banks[count], cheap.get(count), chaos[count])
        counts[str(count)] = details
        tests = details["tests"]
        safe = all(test["passed"] for test in details["chaos"].values())
        if safe and all(test["passed"] for name, test in tests.items() if name != "withheld"):
            qualified.append(count)
            if "withheld" in tests and tests["withheld"]["passed"]:
                transfer.append(count)
    return dict(qualified=qualified, transfer=transfer, counts=counts)


def _line(name, summary):
    lower = summary["lower"]
    bound = "unavailable" if lower is None else f"{100 * lower:+.3f}"
    decision = "Pass" if summary.get("passed") else "Miss"
    if "passed" not in summary:
        decision = "Development"
    return (f"| {name} | {summary['deals']:,} | {summary['better']:,} | "
            f"{summary['worse']:,} | {100 * summary['gain']:+.3f} | {bound} | {decision} |")


def _chaos_lines(safety):
    yield ("| Opponents | Deals | Candidate only | Hard only | Excess Chaos (pp) | "
           "Upper (pp) | Decision |")
    yield "| --- | ---: | ---: | ---: | ---: | ---: | --- |"
    for roster in paired.ROSTERS:
        result = safety[roster]
        decision = "Pass" if result["passed"] else "Miss"
        yield (f"| {roster} | {result['deals']:,} | {result['candidateOnly']:,} | "
               f"{result['hardOnly']:,} | {100 * result['gain']:+.3f} | "
               f"{100 * result['upper']:+.3f} | {decision} |")


def report(checkpoint, final):
    """Render unrounded decisions after receipt aggregation or a JSON round trip."""
    header = ["| Comparison | Deals | Better | Worse | Gain (pp) | Lower (pp) | Decision |",
              "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    lines = ["# Campaign evidence", "",
             "Win gains are changes in simulated first-place share in percentage points. "
             "Tied winners split one win. Each paired deal contributes once. Seats receive "
             "equal weight within setups and setups receive equal weight within a count.",
             "", "## Purchase checkpoint", ""]
    lines.extend(["The three development comparisons share a 5% one-sided error allowance "
                  "at each table size. A count can succeed or fail independently.", ""])
    for count, winner in sorted(checkpoint["winners"].items()):
        choice = f"**{winner}**" if winner else "neither policy"
        lines.append(f"- At {count} seats, {choice} cleared the checkpoint.")
    lines.extend(["", *header])
    for count, tests in sorted(checkpoint["counts"].items()):
        for name, (left, right) in CHECKPOINT.items():
            lines.append(_line(f"{count} seats, {left} minus {right}", tests[name]))
    lines.extend(["", "## Independent evaluation", "",
                  "Setup screening spends 0.025 across 228 tests. Final one-sided bounds "
                  "spend 0.025 across 24 win and 16 Chaos tests even when some are unavailable. "
                  "Win tests use paired normal bounds. Zero variance is inconclusive. "
                  "For fewer than 100 differing win outcomes "
                  "a conservative stratified bootstrap check can veto a pass.", "",
                  "A selected group needs at least +1 point and a positive lower bound "
                  "against incumbents. Each other lineup requires a lower bound above "
                  "−2.5 points. Extra compute requires a positive bound over the cheaper "
                  "arm when included. Transfer also requires a positive bound against "
                  "incumbents on the selected withheld setups.", "",
                  "Every lineup also needs an upper bound on excess Chaos strictly below "
                  f"+{100 * CHAOS_LIMIT:g} points. This measures the candidate's elimination "
                  "rate minus Hard's. The two counts show how often only one arm entered Chaos. "
                  "Each direction gets half the test allowance for a finite-sample Chernoff "
                  "bound, including when neither arm ever enters Chaos.", ""])
    for count in sorted(paired.COUNTS):
        details = final["counts"].get(str(count))
        if details is None:
            lines.extend([f"**{count} seats** have no independent result. Keep Hard.", ""])
            continue
        decision = "Qualifies for review" if count in final["qualified"] else "Keep Hard"
        finding = "Transfer supported" if count in final["transfer"] else "Transfer unestablished"
        lines.extend([f"### {count} seats", "",
                      f"{decision} for the group of {len(details['cells'])} selected setups. "
                      f"{finding}.", "", *header])
        for name in (*paired.ROSTERS, "cheap", "withheld"):
            if name in details["tests"]:
                lines.append(_line(name, details["tests"][name]))
        lines.extend(["", *_chaos_lines(details["chaos"]), ""])
    lines.append("These group decisions apply only to the selected setups. The results "
                 "do not establish strength against people or authorize deployment.")
    return "\n".join(lines) + "\n"
