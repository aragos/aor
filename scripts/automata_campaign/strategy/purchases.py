"""Automatic tests of transfer, survival and economic hypotheses on fresh deals."""
import design
from experiments import (learned_arms, measured, policy, routes, sample_plan, strongest,
                         test_plan, train)
import fit


GUARDED = dict(design.HARD, purchase="guarded")
PLANNED = ("short", "combined", "adaptive")


def cheaper(controller):
    return dict(controller, purchase="guarded") if controller["purchase"] in PLANNED else controller


async def controls(run):
    """Compare guard alone, risk-triggered planning, and the original identity controls."""
    samples = sample_plan(run.config, design.HARD, "names", deals=48_000)
    names = await run.bank("names-fit", "purchase", samples, lambda rows: fit.train(rows, "names"))
    arms = {key: dict(design.HARD, purchase=key) for key in
            ("hard", "learner", "guarded", "adaptive", "combined", "rule", "short", "locked", "basket")}
    arms.update({f"names{i}": dict(design.HARD, policies={"names": model})
                 for i, model in enumerate(names["models"])})
    spec = test_plan(run.config, arms, design.HARD, rosters=("incumbent",), limit=180_000)
    contrasts = {key: (key, "hard") for key in arms if key != "hard"}
    contrasts["guarded-over-learner"] = ("guarded", "learner")
    contrasts.update({f"{key}-over-guarded": (key, "guarded") for key in PLANNED})
    contrasts.update({f"combined-over-{key}": ("combined", key)
                      for key in ("short", "locked", "basket")})
    results = await measured(run, "purchase-controls", "purchase", spec, contrasts)

    def initial(n):
        scores = results["counts"].get(n, {})
        eligible = ["guarded"]
        for key in PLANNED:
            if strongest(scores, [key + "-over-guarded"]):
                eligible.append(key)
        return arms.get(strongest(scores, eligible, .01), design.HARD)

    # Use only controls on development setups to direct the next sample, never the screen.
    return routes(initial), results["diagnosis"]["followUp"]


async def round_of_play(run, index, trajectory, focus):
    """Intervene once on the sampled trajectory, then test recurring use against Hard."""
    name = f"purchase-{index}"
    fitted = await train(run, "purchase", name + "-fit", trajectory, "purchase",
                         deals=96_000, follow_up=focus)
    offers = learned_arms(design.HARD, "purchase", fitted)
    # The trajectory stays in the trial even when a fit fails its tuning requirement.
    arms = dict(offers, trajectory=trajectory, hard=design.HARD)
    spec = test_plan(run.config, arms, trajectory, limit=140_000)
    contrasts = {key: (key, "hard") for key in arms if key != "hard"}
    results = await measured(run, name + "-test", "purchase", spec, contrasts)
    return arms, results


def next_sample(arms, results):
    """Use a reachable challenger trajectory even when it has yet to earn adoption."""
    focus = {}
    counts = results["counts"]

    def choose(n):
        scores = counts.get(n, {})
        active = [key for key in scores if key != "trajectory" and scores[key]["changed"]]
        key = max(active, key=lambda k: (scores[k]["gain"], k), default="trajectory")
        if key == "trajectory" and policy(arms[key], n) == design.HARD:
            focus[n] = "ordinary"
            return GUARDED
        details = results["diagnosis"]["contrasts"][key]["counts"][n]
        focus[n] = details["followUp"]
        return policy(arms[key], n)

    return routes(choose), focus


def without_features(controller, prefix):
    """Suppress a feature group while holding fitted weights, thresholds and guards fixed."""
    def suppress(n):
        base = policy(controller, n)
        model = base["policies"].get("purchase")
        if model is None:
            return base
        reduced = {k: v for k, v in model["weights"].items() if not k.startswith(prefix + ".")}
        return dict(base, policies={"purchase": dict(model, weights=reduced)})
    return routes(suppress)


async def purchases(run):
    baseline, focus = await controls(run)
    first, first_result = await round_of_play(run, 1, design.HARD, focus)
    trajectory, second_focus = next_sample(first, first_result)
    for n in design.COUNTS:
        if policy(trajectory, n) == GUARDED:
            second_focus[n] = focus.get(n, "ordinary")
    second, second_result = await round_of_play(run, 2, trajectory, second_focus)

    def finalist(n):
        scores = second_result["counts"].get(n, {})
        options = [key for key in scores if "purchase" in policy(second[key], n)["policies"]]
        safer = [key for key in options if not scores[key]["unsafe"]]
        key = max(safer or options, key=lambda k: (scores[k]["gain"], k), default="trajectory")
        return policy(second[key], n)

    challenger = routes(finalist)
    arms = {"hard": design.HARD, "baseline": baseline, "candidate": challenger,
            "without-survival": without_features(challenger, "survival"),
            "without-economy": without_features(challenger, "economy")}
    spec = test_plan(run.config, arms, challenger, limit=115_000)
    contrasts = {"candidate": ("candidate", "hard"), "baseline": ("baseline", "hard"),
                 "survival": ("candidate", "without-survival"),
                 "economy": ("candidate", "without-economy")}
    result = await measured(run, "purchase-ablation", "purchase", spec, contrasts)

    def select(n):
        scores = result["counts"].get(n, {})
        key = strongest(scores, ("candidate", "baseline"), .01)
        return policy(arms.get(key, design.HARD), n)

    return routes(select)
