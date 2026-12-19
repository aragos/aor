"""Matched comparison banks and explicit per-table policy routing."""
from collections import Counter

import design
import diagnosis
import evidence
import fit
import learning


def policy(controller, count):
    """Resolve only the table size. Setup-specific masks remain with the dispatcher."""
    if "byCount" in controller:
        return controller["byCount"][count]
    return controller


def routes(select):
    return {"byCount": {count: select(count) for count in design.COUNTS}}


def improved(effect, minimum=0.):
    return (not effect.get("unsafe") and effect["gain"] >= minimum and effect["lower"] is not None
            and effect["lower"] > 0)


def strongest(effects, keys, minimum=0.):
    winners = [k for k in keys if k in effects and improved(effects[k], minimum)]
    return max(winners, key=lambda k: (effects[k]["lower"], k), default=None)


def component(base, family, model):
    return dict(base, policies={**base["policies"], family: model})


def trim(base, family):
    return dict(base, policies={k: v for k, v in base["policies"].items() if k != family})


def learned_arms(base, family, fitted):
    """Unsuccessful fits abstain locally. Never substitute another count's weights."""
    arms = {}
    for label, models in sorted(fitted["models"].items()):
        active = {n: m for n, m in models.items() if m["threshold"] != learning.OFF}
        if active:
            arms[label] = routes(lambda n: component(policy(base, n), family, active[n])
                                 if n in active else policy(base, n))
    return arms


def sample_plan(config, base, family, opponent=None, *, deals=99_360, follow_up=None,
                rosters=("incumbent", "incumbent", "mixed", "pressure")):
    spec = design.plan(design.development(config, rosters, deals), {"base": base},
                       family=family, opponent=opponent or base)
    if family == "purchase":
        spec["followUp"] = (follow_up if follow_up is not None
                            else dict.fromkeys(design.COUNTS, "ordinary"))
    return spec


async def train(run, section, name, base, family, **options):
    spec = sample_plan(run.config, base, family, **options)
    def summarize(rows):
        results = fit.by_count(rows, family)
        if "followUp" in spec:
            results["followUp"] = spec["followUp"]
        return results
    return await run.bank(name, section, spec, summarize)


def test_plan(config, arms, opponent, *, rosters=design.DEVELOPMENT, limit=200_000):
    layout = design.development(config, rosters, limit // len(arms))
    return design.plan(layout, arms, opponent=opponent)


def compare(rows, contrasts):
    changes = Counter()

    def observe():
        for row in rows:
            arms = row["result"]["arms"]
            for name, (left, right) in contrasts.items():
                if arms[left]["digest"] != arms[right]["digest"]:
                    changes[str(row["count"]), name] += 1
            yield row

    counts = evidence.compare_counts(observe(), contrasts)
    for count, effects in counts.items():
        for key, effect in effects.items():
            effect["changed"] = changes[count, key]
    return {"counts": counts}


async def measured(run, name, section, spec, contrasts, decide=None):
    """Seal evidence and diagnosis together. Retrying analysis consumes no game budget."""
    def summarize(rows):
        outcome = decide(rows()) if decide else compare(rows(), contrasts)
        summary = diagnosis.analyze(rows(), run.config, contrasts)
        if decide is None:
            # Do not let a visible safety failure crowd out a safer alternative.
            # This veto never replaces the independent test.
            for n, scores in outcome["counts"].items():
                for key, effect in scores.items():
                    findings = summary["contrasts"][key]["counts"][n]
                    lower = findings["extraChaos"]["lower"]
                    effect["unsafe"] = contrasts[key][1] == "hard" and (
                        (lower is not None and lower >= evidence.CHAOS_LIMIT)
                        or findings["left"]["fatalOverrides"] > 0)
        return dict(outcome, diagnosis=summary)

    return await run.bank(name, section, spec, summarize)


def pick(arms, results, fallback, *, minimum=0.):
    def choose(n):
        key = strongest(results.get(n, {}), arms, minimum)
        return policy(arms.get(key, fallback), n)
    return routes(choose)
