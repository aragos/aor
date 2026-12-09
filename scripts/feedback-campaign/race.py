"""Frozen rules for choosing the next batch and qualifying one challenger per table size."""

import bisect
import math
from dataclasses import dataclass
from statistics import NormalDist


COUNTS = (4, 5, 6)
CANDIDATES = ("bid", "bid-cards")
ROSTERS = ("script", "trace", "self", "prior")
STAGES = ("screen", "confirm", "sealed")
SETUPS = {4: 64, 5: 64, 6: 56}
SHARD = 64


def rosters(count):
    return ROSTERS if count == 6 else ROSTERS[:3]


def budget(stage, count, roster, rehearsal):
    if rehearsal:
        return 2
    if stage == "screen":
        return 256
    if stage == "confirm":
        return 1440 if count == 6 else 1024
    return 8192 if roster in ("script", "trace") else 16384


def seed_for(wave, stage, count, roster, index, excluded, rehearsal):
    """One bijection over all wave/stage/seat-count/roster/deal coordinates; arms share deals."""
    if not 1 <= wave <= 512 or not 0 <= index < 16384:
        raise ValueError("The deal coordinate exceeds the reserved positive seed space.")
    phase = STAGES.index(stage) + (3 if rehearsal else 0)
    code = (((phase * 4 + count - 4) * 4 + ROSTERS.index(roster)) << 14) + index
    # Each wave has a separate interval. Future exclusions cannot move seeds into a prior wave.
    start = (wave - 1) << 22
    rank = start + ((code * 0x1E35A7BD + 0x2B53EB19) & 0x1FFFFF) + 1
    earlier = bisect.bisect_right(excluded, start)
    seed = rank
    while True:
        adjusted = rank + bisect.bisect_right(excluded, seed) - earlier
        if adjusted >= start + (1 << 22):
            raise ValueError("The historical exclusions exhausted this wave's seed interval.")
        if adjusted == seed:
            return seed
        seed = adjusted


@dataclass(frozen=True)
class Batch:
    stage: str
    count: int
    candidate: str
    roster: str
    first: int
    size: int

    @property
    def bank(self):
        return (self.stage, self.count, self.candidate, self.roster)

    @property
    def key(self):
        return "/".join(map(str, (*self.bank, self.first)))

    def request(self, plan, rehearsal):
        setups = SETUPS[self.count]
        schedules = plan["schedules"][str(self.count)]
        deals = []
        for i in range(self.first, self.first + self.size):
            rotation, position = divmod(i, setups)
            # Coprime strides permute every supported setup, including both opening variants.
            setup = (position * 17 + 11 * STAGES.index(self.stage) + 7 * ROSTERS.index(self.roster)) % setups
            deal = dict(seed=seed_for(plan["wave"], self.stage, self.count, self.roster,
                                      i, plan["excludedSeeds"], rehearsal),
                        seat=(position + rotation + ROSTERS.index(self.roster)) % self.count, setup=setup)
            if self.roster == "trace":
                # Rotate contributors equally, then rotate schedules within each contributor.
                # Use a distinct rotation each setup cycle so a trace visits different variants.
                participant = (position // self.count + position % self.count + rotation // self.count) % len(schedules)
                histories = schedules[participant]
                sequence = position % self.count + i // (self.count * len(schedules)) + rotation
                deal["bids"] = histories[sequence % len(histories)]
            deals.append(deal)
        return dict(job=self.key, count=self.count, candidate=self.candidate, roster=self.roster, deals=deals)


class Evidence:
    def __init__(self):
        self.n = 0
        self.total = 0.0
        self.squares = 0.0

    def extend(self, batch, rows):
        sign = -1 if batch.roster in ("script", "trace") else 1
        for _, control, candidate in rows:
            delta = sign * (candidate - control)
            self.n += 1
            self.total += delta
            self.squares += delta * delta

    def result(self):
        if self.n < 2:
            raise ValueError("A paired estimate requires at least two independent deals.")
        mean = self.total / self.n
        se = math.sqrt(max(0, self.squares - self.total * mean) / (self.n * (self.n - 1)))
        return dict(pairs=self.n, gain=mean, se=se)


def estimate(by_bank, stage, count, candidate):
    results = {r: by_bank[(stage, count, candidate, r)].result() for r in rosters(count)}
    scripted, recorded = results["script"], results["trace"]
    results["humanStyle"] = dict(pairs=scripted["pairs"] + recorded["pairs"],
                                 gain=(scripted["gain"] + recorded["gain"]) / 2,
                                 se=math.hypot(scripted["se"], recorded["se"]) / 2)
    return results


def gate(stage, count, candidates, by_bank, wave, rehearsal):
    metrics = {c: estimate(by_bank, stage, count, c) for c in candidates}
    guards = ("self", "prior") if count == 6 else ("self",)
    if stage == "screen":
        def plausible(scores):
            def upper(metric):
                return scores[metric]["gain"] + 1.96 * scores[metric]["se"]
            return upper("humanStyle") > 0 and all(upper(g) >= -.01 for g in guards)
        survivors = [c for c in candidates if plausible(metrics[c]) or rehearsal or (count == 6 and c == "bid")]
    elif stage == "confirm":
        eligible = [c for c in candidates if rehearsal or (metrics[c]["humanStyle"]["gain"] > 0 and
                    all(metrics[c][g]["gain"] >= -.01 for g in guards))]
        survivors = sorted(eligible, key=lambda c: -metrics[c]["humanStyle"]["gain"])[:1]
    else:
        # One finalist per count and wave. Repeated weekly readings never re-open the sealed deals.
        alpha = .05 / (len(COUNTS) * wave * (wave + 1))
        z = NormalDist().inv_cdf(1 - alpha)
        scores = metrics[candidates[0]]
        for score in scores.values():
            score["lower"] = score["gain"] - z * score["se"]
        passes = (scores["humanStyle"]["gain"] >= .02 and scores["humanStyle"]["lower"] > 0
                  and all(scores[r]["lower"] >= -.025 for r in ("script", "trace"))
                  and all(scores[g]["lower"] >= -.01 for g in guards))
        return dict(candidate=candidates[0], metrics=metrics, alpha=alpha,
                    eligibleForHumanPlaytest=passes and not rehearsal, rehearsal=rehearsal)
    return dict(survivors=survivors, metrics=metrics)


def next_stage(count, decisions):
    candidates = CANDIDATES
    for stage in STAGES:
        decision = decisions.get((count, stage))
        if decision is None:
            return stage, candidates
        candidates = decision.get("survivors", ())
        if not candidates:
            break
    return None, ()
