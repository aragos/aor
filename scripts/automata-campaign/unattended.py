"""Run or rehearse the complete pinned 28-day Hard research campaign."""

import argparse
import fcntl
import json
import math
from pathlib import Path
import subprocess
import sys
import time

from campaign import COUNTS, load, remote, save
from first_block import bank, prepare as first_block
from ledger import BudgetLimit, DAY, GAME_LIMIT, Ledger, WEEK_LIMIT
from population import FAMILIES, Population, policy_id, profile
from qualification import freeze, qualify
from readiness import CPU_PYTHON, GPU_PYTHON, backup, current_release, package, stage, validate_release
from scores import estimate, review
from worker import canonical

PROBES = ("PATRONAGE", "CAPITAL", "PLAGUE", "OPENING")
WEEKS = 4
TOTAL_DAYS = 28
DISCOVERY_DAYS = 25
GENERATIONS = 64
RETRY_SECONDS = 300


class Runner:
    def __init__(self, args, ledger, bundle, layout, *, pilot):
        self.args = args
        self.root = args.output
        self.ledger = ledger
        self.bundle = bundle
        self.layout = layout
        self.pilot = pilot
        self.release = load(self.root / "bundle/baselines.json")["counts"]
        self.populations = {
            count: Population(self.release[str(count)]["policy"], count) for count in COUNTS
        }
        self.started = None
        self.week = 0
        self.until = 0
        self.next_backup = 0

    def publish(self, phase, **details):
        current = self.ledger.progress()
        previous = self.root / "status.json"
        prior = load(previous) if previous.exists() else {}
        now = int(time.time())
        spent = sum(current["spentByWeek"].values())
        value = {
            "bundle": self.bundle, "phase": phase, "updatedAt": now, "pilot": self.pilot,
            "week": self.week + 1, "deadline": self.started + TOTAL_DAYS * DAY if self.started else None,
            "remainingCampaignGames": GAME_LIMIT - spent,
            "remainingWeekGames": WEEK_LIMIT - current["spentByWeek"].get(self.week, 0),
            "lastReceiptAt": prior.get("lastReceiptAt"), **current, **details,
        }
        if value["verifiedShards"] > prior.get("verifiedShards", 0):
            value["lastReceiptAt"] = now
        elapsed = now - (self.started or now)
        if elapsed > 0 and spent:
            value["chargedGamesPerSecond"] = round(spent / elapsed, 2)
            value["secondsToGameCeilingAtMeanRate"] = round((GAME_LIMIT - spent) / (spent / elapsed))
        save(previous, value)
        print(time.strftime("%Y-%m-%d %H:%M:%S"), phase, details, flush=True)

    def checkpoint(self, *, force=False):
        if not force and (self.pilot or time.time() < self.next_backup):
            return
        try:
            backup(self.args, self.ledger)
        except (OSError, ValueError, subprocess.SubprocessError) as failure:
            save(self.root / "backup-error.json", {"time": int(time.time()), "error": str(failure)})
            self.next_backup = time.time() + RETRY_SECONDS
            return
        self.next_backup = time.time() + 3600
        (self.root / "backup-error.json").unlink(missing_ok=True)

    def evaluate(self, name, count, candidate, control, adopter, repeats, **options):
        spec = {
            "bundle": self.bundle, "count": count, "phase": name, "control": control,
            "candidate": candidate, "adopter": adopter, "released": self.release[str(count)]["policy"],
            "pilot": self.pilot, "final": False, "futures": 0,
            "extended": True, "until": self.until, **options,
        }
        first = self.ledger.reserve(name, repeats, spec)
        self.publish("sealed" if spec["final"] else "development", bank=name, windowEnds=self.until)
        rows = bank(self.args, self.ledger, self.layout, spec, first, repeats,
                    week=-1 if self.pilot else self.week)
        self.publish("sealed" if spec["final"] else "development", bank=name, completedBank=True)
        self.checkpoint()
        return rows

    def retry(self, work):
        while True:
            try:
                return work()
            except (OSError, subprocess.SubprocessError, RuntimeError) as failure:
                if isinstance(failure, BudgetLimit) or time.time() >= self.until:
                    raise
                self.publish("retrying", error=str(failure), resumesAt=int(time.time()) + RETRY_SECONDS)
                delay = min(5 if self.pilot else RETRY_SECONDS, self.until - time.time())
                if delay > 0:
                    time.sleep(delay)

    def fit(self, name, count, parent, rival):
        path = self.root / "fits" / (name + ".json")
        if path.exists():
            return load(path)
        repeats = 5 if self.pilot else math.ceil(4096 / (4 * COUNTS[count]))
        rows = self.evaluate(name + "-rollout", count, parent, parent, rival, repeats,
                             futures=2 if self.pilot else 4, pool="rollout")
        payload = canonical(rows)
        try:
            result = subprocess.check_output(
                [self.args.cpu_python, self.root / "bundle/fit.py", "cpu"], input=payload, timeout=300,
            )
        except (OSError, subprocess.SubprocessError):
            result = remote(self.args, [self.args.gpu_python, self.args.remote_root + "/bundle/fit.py", "cuda"],
                            payload, timeout=300)
        fitted = json.loads(result)
        save(path, fitted)
        return fitted

    def probes(self, directory, label):
        for count in COUNTS:
            baseline = self.release[str(count)]["policy"]
            families = (PROBES[count - 3],) if self.pilot else PROBES
            for family in families:
                path = directory / "probes" / f"{count}-{family}.json"
                if path.exists():
                    continue
                repeats = 5 if self.pilot else math.ceil(1024 / (4 * COUNTS[count]))
                name = f"{label}-{count}-probe-{family.lower()}"
                rows = self.retry(lambda: self.evaluate(
                    name, count, baseline, baseline, baseline, repeats, probe=family, pool="rollout",
                ))
                eligible = [row for row in rows if row["alternatives"]]
                strata = {}
                for row in eligible:
                    key = f'{row["configuration"]}/{row["capital"]}'
                    cell = strata.setdefault(key, {"origins": 0, "positiveAlternative": 0})
                    cell["origins"] += 1
                    cell["positiveAlternative"] += int(any(alt["gain"] > 0 for alt in row["alternatives"]))
                save(path, {
                    "deals": len(rows), "eligibleDeals": len(eligible),
                    "opportunities": sum(row["opportunities"] for row in rows),
                    "strata": strata, "games": sum(row["games"] for row in rows),
                    "criticalStrataBelow256": sum(cell["origins"] < 256 for cell in strata.values()),
                })

    def trial(self, name, count, proposal, *, reserved=None, rollout_closed=False):
        candidate = proposal["candidate"]
        control = proposal["control"]
        rival = proposal["rival"]
        report = dict(proposal)
        population = self.populations[count]
        if proposal["family"] == "expansion-fit":
            parent = population.policy(proposal["parents"][0])
            fitted = self.fit(name, count, parent, rival)
            report["fit"] = fitted
            if fitted.get("admitted") or self.pilot and "expansion" in fitted:
                candidate = dict(profile(parent), expansion=fitted["expansion"])
            report["candidate"] = candidate
        if candidate is None or policy_id(candidate) in population.records:
            report["skipped"] = "No distinct admissible candidate"
            report["candidate"] = None
            return report

        repeats = 5 if self.pilot else 2
        samples = self.evaluate(name + "-actions", count, candidate, control, rival, repeats,
                                diagnose=True, pool="screen")
        decisions = sum(row["decisions"] for row in samples)
        changes = sum(row["changed"] for row in samples)
        report["disagreement"] = {"decisions": decisions, "changed": changes}
        if not changes and not self.pilot:
            return report

        if reserved and not self.pilot:
            common = {key: value for key, value in reserved.items() if key not in ("name", "screen", "confirm")}
            def original_bank(phase):
                return bank(self.args, self.ledger, self.layout,
                            dict(common, phase=phase, pool="screen" if phase == "screen" else "confirmation",
                                 until=self.until), **reserved[phase], week=self.week)
            rows = original_bank("screen")
        else:
            screen_repeats = 5 if self.pilot else math.ceil(512 / (4 * COUNTS[count]))
            rows = self.evaluate(name + "-screen", count, candidate, control, rival,
                                 screen_repeats, pool="screen")

        report["screen"] = estimate(rows)
        if report["screen"]["gain"] <= 0 and not self.pilot:
            return report

        repeats = 5 if self.pilot else math.ceil(4096 / (4 * COUNTS[count]))
        options = dict(pool="confirmation", rolloutClosed=rollout_closed)
        rows = original_bank("confirm") if reserved and not self.pilot else self.evaluate(
            name + "-confirm", count, candidate, control, candidate, repeats, **options,
        )
        report["confirmation"] = review(rows, versus_shipped=False)
        released = population.release
        against_release = report["confirmation"]
        if policy_id(control) != policy_id(released) and report["confirmation"]["qualified"]:
            rows = self.evaluate(name + "-release", count, candidate, released, control, repeats, **options)
            against_release = review(rows, versus_shipped=False)
        report["againstRelease"] = against_release["overall"]
        report["releaseCheck"] = against_release["qualified"]
        if proposal["family"] == "recombine" and report["confirmation"]["qualified"]:
            tested = {policy_id(control), policy_id(released)}
            report["componentChecks"] = {}
            for parent in proposal["parents"]:
                if parent in tested:
                    continue
                rows = self.evaluate(name + "-component-" + parent[:12], count, candidate,
                                     population.policy(parent), control, repeats, **options)
                report["componentChecks"][parent] = review(rows, versus_shipped=False)
        return report

    def recorded_trial(self, directory, label, count, proposal, *, reserved=None, rollout_closed=False):
        path = directory / f"{label}.json"
        if not path.exists():
            report = self.retry(lambda: self.trial(
                label, count, proposal, reserved=reserved, rollout_closed=rollout_closed,
            ))
            save(path, report)
        report = load(path)
        self.populations[count].update(report)
        return report

    def opening_block(self, directory):
        plan = first_block(self.root, self.ledger, self.bundle)
        trials = plan["experiments"][:1] if self.pilot else plan["experiments"]
        for reserved in trials:
            count = reserved["count"]
            released = self.populations[count].release
            proposal = {"family": "transfer", "parents": [policy_id(released)],
                        "control": released, "candidate": reserved["candidate"], "rival": released}
            self.recorded_trial(directory, "opening-" + reserved["name"], count, proposal, reserved=reserved)

    def develop(self, directory, label):
        if self.week == 0:
            self.opening_block(directory)
        self.probes(directory, label)
        transfer = load(self.root / "bundle/baselines.json")["counts"]["4"]["policy"]["expansion"]
        misses = {}
        rounds = len(FAMILIES) if self.pilot else GENERATIONS
        for generation in range(rounds):
            if time.time() >= self.until:
                return
            family = FAMILIES[(generation + self.week) % len(FAMILIES)]
            for count, population in self.populations.items():
                if self.pilot and count != 3 + generation % len(COUNTS):
                    continue
                trial_name = f"{label}-{generation:03d}-{count}"
                proposal = population.propose(family, self.week * GENERATIONS + generation, transfer)
                group = count, family, population.champion
                missed = misses.setdefault(group, {})
                tested_parents = proposal["parents"][:1]
                if not self.pilot and sum(total >= 2 for total in missed.values()) >= 2:
                    continue
                if family == "expansion-fit" and generation >= 20:
                    continue
                try:
                    report = self.recorded_trial(directory, trial_name, count, proposal,
                                                 rollout_closed=generation >= 20)
                except BudgetLimit as limit:
                    self.publish("allocation-reached", allocation=family, message=str(limit))
                    continue
                if report.get("confirmation"):
                    missed.clear()
                elif report.get("screen"):
                    for parent in tested_parents:
                        missed[parent] = missed.get(parent, 0) + 1

    def replay(self, directory):
        paths = sorted(directory.glob("opening-*.json"), key=lambda p: (
            int(p.name.split("-")[1]), "half" in p.name,
        ))
        paths += sorted(directory.glob("week-*.json"))
        for path in paths:
            count = int(path.name.split("-")[1] if path.name.startswith("opening-") else path.stem.rsplit("-", 1)[1])
            self.populations[count].update(load(path))

    def run(self):
        complete = self.root / "completed.json"
        if complete.exists():
            print(complete.read_text(), flush=True)
            return
        try:
            stage(self.args, self.bundle)
        except (OSError, subprocess.SubprocessError):
            if self.pilot or self.ledger.progress()["startedAt"] is None:
                raise
            self.args.remote_root = f"{self.args.remote_base.rstrip('/')}/{self.bundle[:20]}"
            self.publish("worker-unavailable", host="callisto")
        if self.pilot:
            clock = self.root / "rehearsal-clock.json"
            if not clock.exists():
                save(clock, {"started": int(time.time()), "deadline": int(time.time()) + 7200})
            started = load(clock)["started"]
        else:
            started = self.ledger.start(self.bundle)
            self.started = started
        # Allocation blocks start immediately. The campaign deadlines are upper bounds.
        for week in range(1 if self.pilot else WEEKS):
            self.week = week
            self.until = (
                load(clock)["deadline"] if self.pilot else
                started + DISCOVERY_DAYS * DAY
            )
            label = f"week-{week + 1}"
            directory = self.root / "development" / label
            ended = directory / "closed.json"
            if ended.exists():
                self.replay(directory)
                continue
            if time.time() < self.until:
                try:
                    self.develop(directory, label)
                except (BudgetLimit, TimeoutError):
                    pass
                except RuntimeError:
                    if time.time() < self.until:
                        raise
            else:
                self.replay(directory)
            snapshot = {count: pop.snapshot() for count, pop in self.populations.items()}
            save(directory / "population.json", snapshot)
            save(self.root / "population.json", snapshot)
            save(ended, {"closedAt": int(time.time()), "charged": self.ledger.progress()["spentByWeek"]})
            self.checkpoint(force=not self.pilot)
        self.until = load(clock)["deadline"] if self.pilot else started + TOTAL_DAYS * DAY
        registration = freeze(self.root, self.bundle, self.populations, COUNTS, pilot=self.pilot)
        self.checkpoint(force=not self.pilot)
        try:
            outcomes = self.retry(lambda: qualify(
                self.args, registration,
                lambda name, count, candidate, control, rival, repeats, seal: self.evaluate(
                    name, count, candidate, control, rival, repeats, final=True, seal=seal,
                ), pilot=self.pilot,
            ))
        except (BudgetLimit, TimeoutError, RuntimeError) as failure:
            if self.pilot or (not isinstance(failure, BudgetLimit) and time.time() < self.until):
                raise
            outcomes = {path.stem: load(path) for path in (self.root / "sealed").glob("[3-6].json")}
            save(self.root / "incomplete-finals.json", {"error": str(failure)})
        save(complete, {"bundle": self.bundle, "pilot": self.pilot,
                        "qualifiedCounts": [key for key, result in outcomes.items() if result["qualified"]],
                        "completedCounts": list(outcomes), "registeredCounts": list(registration["finalists"]),
                        "completedAt": int(time.time())})
        self.publish("complete", result=load(complete))
        self.checkpoint(force=not self.pilot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "rehearse", "status"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--callisto", default="aragos@192.168.86.44")
    parser.add_argument("--remote-base", default="/home/aragos/aor-worker/hard-campaign")
    parser.add_argument("--cpu-python", default=str(CPU_PYTHON))
    parser.add_argument("--gpu-python", default=GPU_PYTHON)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.action == "status":
        print((args.output / "status.json").read_text())
        return
    with (args.output / "coordinator.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        bundle, layout = package(args.output)
        ledger = Ledger(args.output / "campaign.sqlite")
        pilot = args.action == "rehearse"
        if pilot and ledger.progress()["startedAt"]:
            raise ValueError("A rehearsal needs a separate campaign output directory.")
        if not pilot and ledger.progress()["startedAt"] is None:
            report = load(args.output / "rehearsal-result.json")
            if report["bundle"] != bundle or not report["pilot"] or set(report["completedCounts"]) != set("3456"):
                raise ValueError("Complete all four sealed rehearsal banks with the pinned bundle first.")
            args.checkpoint_ref = current_release()
            validate_release(args)
        Runner(args, ledger, bundle, layout, pilot=pilot).run()


if __name__ == "__main__":
    main()
