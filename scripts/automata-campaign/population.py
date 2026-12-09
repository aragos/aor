"""Deterministic per-count parents and evidence from the campaign's immutable reports."""

import random

from campaign import BASE
from worker import identity

FAMILIES = ("transfer", "market", "initiative", "recombine", "expansion-fit")
ARCHIVE_LIMIT = 8


def profile(policy):
    return BASE if policy in ("market", "shipped") else policy


def policy_id(policy):
    return identity("shipped" if policy == "shipped" else profile(policy))


class Population:
    def __init__(self, released, count):
        self.release = released
        self.count = count
        self.records = {}
        self.active = [self.record(released, "release", [], None)]
        for policy in ("shipped", "market"):
            key = self.record(policy, "ancestor", [], None)
            if key not in self.active:
                self.active.append(key)
        self.champion = policy_id(released)
        self.stale = 0

    def record(self, policy, family, parents, evidence):
        key = policy_id(policy)
        self.records.setdefault(key, {
            "policy": policy, "count": self.count, "family": family, "parents": parents,
            "evidence": evidence,
        })
        return key

    def update(self, report):
        if report.get("candidate") is None:
            return
        key = self.record(report["candidate"], report["family"], report["parents"], report)
        confirmed = report.get("confirmation")
        eligible = (
            confirmed and confirmed["qualified"] and report.get("releaseCheck", True)
            and all(result["qualified"] for result in report.get("componentChecks", {}).values())
        )
        if eligible:
            self.champion = key
            self.stale = 0
        else:
            self.stale += 1
        if confirmed or (report.get("screen") or {}).get("gain", 0) > 0:
            required = dict.fromkeys((policy_id(self.release), self.champion))
            ordered = dict.fromkeys((*required, key, *self.active))
            self.active = list(ordered)[:ARCHIVE_LIMIT]

    def policy(self, key):
        return self.records[key]["policy"]

    def propose(self, family, generation, transfer):
        parent = self.champion
        if self.stale >= 6:
            alternatives = [key for key in self.active if key != self.champion]
            if alternatives:
                parent = alternatives[(generation + self.stale) % len(alternatives)]
        incumbent = profile(self.policy(parent))
        choices = [key for key in self.active if key != parent]
        alternate = choices[generation % len(choices)] if choices else parent
        rng = random.Random((self.count * 1_001 + generation) * 7_919)

        if family == "transfer":
            weights = transfer if not incumbent["expansion"] else [
                coefficient * (.5 if generation % 2 else 1.5) for coefficient in incumbent["expansion"]
            ]
            candidate = dict(incumbent, expansion=weights)
        elif family == "market":
            radius = .08 + .04 * (generation % 5)
            candidate = dict(incumbent, **{
                key: round(min(2.0, max(.25, incumbent[key] + rng.choice((-1, 1)) * radius)), 6)
                for key in ("markerScale", "commodityScale")
            })
        elif family == "initiative":
            step = .013 + .011 * (generation % 6)
            shift = incumbent["earlyShift"] + rng.choice((-1, 1)) * step
            candidate = dict(incumbent, earlyShift=round(min(.25, max(-.25, shift)), 6))
        elif family == "recombine":
            donor = profile(self.policy(alternate))
            candidate = dict(incumbent, expansion=donor["expansion"], earlyShift=donor["earlyShift"])
        else:
            candidate = None
        return {"family": family, "candidate": candidate, "parents": list(dict.fromkeys((parent, alternate))),
                "control": self.policy(self.champion), "rival": self.policy(alternate)}

    def snapshot(self):
        return {"champion": self.champion, "active": self.active, "archive": self.records, "stale": self.stale}
