"""Rebuild the adaptive campaign deterministically from sealed bank decisions."""
from itertools import chain

import design
import diagnosis
import evidence
from experiments import (component, improved, learned_arms, measured, pick, policy, routes,
                         strongest, test_plan, train, trim)
from purchases import PLANNED, cheaper, purchases


async def learn(run, section, name, base, family, opponent):
    """Each count can keep its own best challenger for later factorial testing."""
    # Nine card rounds share 1.8M executions, reserving 200k for the joint comparison.
    card = family in design.CARD_FAMILIES
    fitted = await train(run, section, name + "-fit", base, family, opponent=opponent,
                         deals=50_000 if card else 99_360)
    arms = learned_arms(base, family, fitted)
    if not arms:
        return {}
    contrasts = {k: (k, "base") for k in arms}
    spec = test_plan(run.config, dict(arms, base=base), opponent,
                     limit=100_000 if card else 200_000)
    results = await measured(run, name + "-test", section, spec, contrasts)
    offers = {}
    for n, scores in results["counts"].items():
        changed = [key for key in scores if scores[key]["changed"]]
        if changed:
            best = strongest(scores, changed)
            key = best or max(changed, key=lambda k: (scores[k]["gain"], k))
            offers[n] = (policy(arms[key], n)["policies"][family], scores[key]["lower"] or 0.)
    return offers


def overlay(base, models):
    def apply(n):
        result = policy(base, n)
        for family, by_count in models.items():
            if n in by_count:
                result = component(result, family, by_count[n])
        return result
    return routes(apply)


async def explore(run, section, families, base, rounds):
    """Each phase gets a turn. Gains at any table size can earn another attempt."""
    leads = run.config["leads"]
    used = dict.fromkeys(families, 0)
    misses = dict.fromkeys(families, 0)
    priority = dict.fromkeys(families, 0.)
    models = {}
    best = base
    while True:
        ready = [f for f in families if used[f] < rounds and misses[f] < 2]
        if not ready:
            return models
        family = max(ready, key=lambda f: (used[f] == 0, priority[f], f in leads, -used[f]))
        used[family] += 1
        name = f"{family}-{used[family]}"
        offers = await learn(run, section, name, best, family, best)
        gains = {}
        for n, (model, lower) in offers.items():
            if lower > 0 or n not in models.get(family, {}):
                models.setdefault(family, {})[n] = model
            if lower > 0:
                gains[n] = model
        best = overlay(best, {family: gains})
        misses[family] = 0 if gains else misses[family] + 1
        cpu = run.cpu_seconds(name + "-fit", name + "-test")
        priority[family] = sum(max(0., lower) for _, lower in offers.values()) / max(1., cpu)


async def markets(run, base):
    models = await explore(run, "markets", design.MARKET_FAMILIES, base, rounds=3)
    if not models:
        return base
    arms = {key: overlay(base, {key: value}) for key, value in models.items()}
    if len(models) == 2:
        arms["both"] = overlay(base, models)
    contrasts = {key: (key, "base") for key in arms}
    spec = test_plan(run.config, dict(arms, base=base), arms.get("both", base))
    results = await measured(run, "joint-markets", "markets", spec, contrasts)
    return pick(arms, results["counts"], base)


async def cards(run, base):
    models = await explore(run, "cards", design.CARD_FAMILIES, base, rounds=3)
    if not models:
        return base
    candidate = overlay(base, models)
    arms = {"candidate": candidate}
    if len(models) > 1:
        arms.update({key: overlay(base, {key: value}) for key, value in models.items()})
    spec = test_plan(run.config, dict(arms, base=base), candidate)
    contrasts = {key: (key, "base") for key in arms}
    result = await measured(run, "joint-cards", "cards", spec, contrasts)
    return pick(arms, result["counts"], base)


async def reply(run, candidate):
    """Fit a bid response to a full table of copies, with the same rivals within each deal."""
    fitted = await train(run, "integration", "reply-fit", design.HARD, "bid",
                         opponent=candidate, rosters=("adopting",))
    arms = learned_arms(design.HARD, "bid", fitted)
    if not arms:
        return candidate
    contrasts = {key: (key, "hard") for key in arms}
    spec = test_plan(run.config, dict(arms, hard=design.HARD), candidate, rosters=("adopting",))
    result = await measured(run, "reply-test", "integration", spec, contrasts)
    return pick(arms, result["counts"], candidate)


def planned(controller, n):
    return policy(controller, n)["purchase"] in PLANNED


def ablations(candidate):
    arms = {"hard": design.HARD, "candidate": candidate}
    for family in (*design.MARKET_FAMILIES, *design.CARD_FAMILIES):
        if any(family in policy(candidate, n)["policies"] for n in design.COUNTS):
            arms["without-" + family] = routes(lambda n: trim(policy(candidate, n), family))
    # Revert both the legacy planner and any newly trained purchase scorer.
    arms["without-purchase"] = routes(
        lambda n: dict(trim(policy(candidate, n), "purchase"), purchase="hard"))
    if any(planned(candidate, n) for n in design.COUNTS):
        arms["cheap"] = routes(lambda n: cheaper(policy(candidate, n)))
    return arms


async def integrate(run, candidate):
    rival = await reply(run, candidate)
    arms = ablations(candidate)
    spec = test_plan(run.config, arms, rival, rosters=("incumbent", "adopting", "mixed"))
    contrasts = {key: (key, "hard") for key in arms if key != "hard"}
    contrasts.update({f"over-{key}": ("candidate", key)
                      for key in arms if key not in ("candidate", "hard")})
    results = await measured(run, "ablation", "integration", spec, contrasts)

    def choose(n):
        scores = results["counts"].get(n, {})
        key = strongest(scores, (k for k in arms if k != "hard"), .01)
        if key is None:
            return design.HARD
        if (policy(arms[key], n) == policy(candidate, n) and planned(candidate, n)
                and improved(scores["cheap"], .01) and not improved(scores["over-cheap"])):
            key = "cheap"
        return policy(arms[key], n)

    selected = routes(choose)
    if all(p == design.HARD for p in selected["byCount"].values()):
        return None
    confirm = test_plan(run.config, dict(hard=design.HARD, candidate=selected), selected,
                        rosters=("incumbent", "adopting", "mixed", "pressure"))
    results = await measured(run, "confirm", "integration", confirm,
                             {"candidate": ("candidate", "hard")})
    locked = pick({"candidate": selected}, results["counts"], design.HARD, minimum=.01)
    return locked if any(p != design.HARD for p in locked["byCount"].values()) else None


def final_plans(config, selected, arms):
    """Only tables adding compute pay for the extra comparator."""
    candidate = arms["candidate"]
    plans = {}
    for roster in design.ROSTERS:
        layout = design.finals(config, selected, roster)
        if not layout:
            continue
        if roster == "incumbent":
            deep = [g for g in layout if planned(candidate, str(g["count"]))]
            if deep:
                fast = routes(lambda n: cheaper(policy(candidate, n)))
                plans["final-planning"] = design.plan(deep, dict(arms, cheap=fast), opponent=candidate)
                layout = [g for g in layout if g not in deep]
        if layout:
            plans["final-" + roster] = design.plan(layout, arms, opponent=candidate)
    return plans


async def qualify(run, candidate):
    """The screen can only narrow the frozen policy. Open all final receipts together."""
    arms = dict(hard=design.HARD, candidate=candidate)
    plan = design.plan(design.screen(run.config), arms)
    run.pin("candidate", dict(controller=candidate, digest=design.fingerprint(candidate)))
    contrasts = {"candidate": ("candidate", "hard")}
    risk = await measured(run, "screen", "qualification", plan, contrasts, evidence.screen)
    selected = risk["eligible"]
    final = final_plans(run.config, selected, arms)
    run.pin("selection", dict(eligible=selected, sizes={k: v["size"] for k, v in final.items()},
                              designs=design.fingerprint(final)))
    for name, spec in final.items():
        await run.bank(name, "qualification", spec, lambda _: {"closed": True})
    rows = chain.from_iterable(run.rows(name, spec) for name, spec in final.items())
    result = evidence.final(rows)
    result["diagnoses"] = {}
    for name, spec in final.items():
        pairs = dict(contrasts)
        if "cheap" in spec["arms"]:
            pairs["computation"] = ("candidate", "cheap")
        result["diagnoses"][name] = diagnosis.analyze(run.rows(name, spec), run.config, pairs)
    return result


async def rehearse(run):
    """Small real games exercise the protocol. No selection or qualification is possible."""
    for family in design.FAMILIES:
        await train(run, "purchase", "sample-" + family, design.HARD, family,
                    rosters=("incumbent",))
    return dict(reason="Smoke exercise only. No candidate may qualify.", final=None)


async def execute(run):
    spec = design.plan(design.checkpoint(run.config),
                       dict(hard=design.HARD, learner=design.LEARNER, combined=design.COMBINED))
    await measured(run, "replication", "purchase", spec, evidence.CHECKPOINT, evidence.checkpoint)
    if run.config["smoke"]:
        return await rehearse(run)
    base = await purchases(run)
    if all(p == design.HARD for p in base["byCount"].values()):
        return dict(reason="No count cleared the purchase comparisons.", final=None)
    markets_policy = await markets(run, base)
    complete_policy = await cards(run, markets_policy)
    candidate = await integrate(run, complete_policy)
    if candidate is None:
        return dict(reason="No new controller cleared integration.", final=None)
    return dict(reason="Independent evaluation complete.", final=await qualify(run, candidate))
