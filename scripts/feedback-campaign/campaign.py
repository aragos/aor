"""Prepare, rehearse, run, or inspect the two-host human-feedback campaign."""

import argparse
import fcntl
import gzip
import json
import math
import selectors
import shlex
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from bundle import DEFAULT_HOST, JAVA_MAIN, SSH, encoded, package, remote_directory, save, sha, stage_remote, verified
from race import Batch, COUNTS, Evidence, SETUPS, STAGES, SHARD, budget, gate, next_stage, rosters


class Worker:
    def __init__(self, host, command, log, prepare=None):
        self.host, self.command, self.log = host, command, log
        self.prepare = prepare
        self.process = None

    def evaluate(self, request):
        if self.process is None:
            if self.prepare:
                self.prepare()
            with self.log.open("ab") as errors:
                self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
        started = time.monotonic()
        self.process.stdin.write(encoded(request))
        self.process.stdin.flush()
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            if not selector.select(1800):
                raise TimeoutError(f"{self.host} timed out on {request['job']}.")
        line = self.process.stdout.readline()
        if not line:
            raise OSError(f"{self.host} stopped on {request['job']}. See {self.log}")
        reply = json.loads(line)
        rows = reply["rows"]
        expected = [d["seed"] for d in request["deals"]]
        if (reply["job"] != request["job"] or [r[0] for r in rows] != expected or
                any(len(r) != 3 or any(not isinstance(v, (int, float)) or not 0 <= v <= 1
                                       for v in r[1:]) for r in rows)):
            raise ValueError(f"Invalid paired-deal receipt from {self.host} for {request['job']}.")
        if any("control" in deal and deal["control"] != row[1] for deal, row in zip(request["deals"], rows)):
            raise ValueError("The worker disagrees with an already verified control game.")
        return rows, time.monotonic() - started

    def close(self):
        if self.process is not None:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.process = None


def command(directory, threads):
    return ["java", "-Xmx6g", f"-XX:ActiveProcessorCount={threads}", "-XX:ParallelGCThreads=2",
            "-XX:ConcGCThreads=1", "-cp", str(directory) + "/lib/*", JAVA_MAIN,
            str(directory) + "/assets", str(threads)]


class Ledger:
    def __init__(self, state, identity, plan, rehearsal):
        self.state, self.identity, self.plan, self.rehearsal = state, identity, plan, rehearsal
        self.db = sqlite3.connect(state / "campaign.sqlite")
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS metadata(identity TEXT PRIMARY KEY, started REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS batch(stage TEXT, count INTEGER, candidate TEXT, roster TEXT,
              first INTEGER, size INTEGER, host TEXT NOT NULL, seconds REAL NOT NULL, games INTEGER NOT NULL,
              receipt BLOB NOT NULL,
              PRIMARY KEY(stage,count,candidate,roster,first));
            CREATE TABLE IF NOT EXISTS decision(count INTEGER, stage TEXT, evidence TEXT NOT NULL,
              PRIMARY KEY(count,stage));
        """)
        row = self.db.execute("SELECT identity,started FROM metadata").fetchone()
        if row is None:
            row = (identity, time.time())
            with self.db:
                self.db.execute("INSERT INTO metadata VALUES(?,?)", row)
        if row[0] != identity:
            raise ValueError("These receipts belong to a different campaign bundle.")
        self.started = row[1]
        self.done = set()
        self.stats = defaultdict(Evidence)
        self.controls = {}
        self.worker_pairs = Counter()
        self.worker_seconds = Counter()
        self.games = Counter()
        for stage, n, c, r, first, size, host, seconds, games, raw in self.db.execute("SELECT * FROM batch"):
            self.remember(Batch(stage, n, c, r, first, size), host, seconds, games, json.loads(gzip.decompress(raw)))
        self.decisions = {(n, s): json.loads(value) for n, s, value in self.db.execute("SELECT * FROM decision")}

    def request(self, batch):
        request = batch.request(self.plan, self.rehearsal)
        for deal in request["deals"]:
            key = (batch.count, batch.roster, deal["seed"])
            if key in self.controls:
                deal["control"] = self.controls[key]
        return request

    def remember(self, batch, host, seconds, games, rows):
        self.done.add(batch.key)
        self.stats[batch.bank].extend(batch, rows)
        self.worker_pairs[host] += batch.size
        self.worker_seconds[host] += seconds
        self.games[host] += games
        for seed, control, _ in rows:
            self.controls[(batch.count, batch.roster, seed)] = control

    def credit(self, batch, host, rows, seconds, games):
        if any(self.controls.get((batch.count, batch.roster, seed), control) != control
               for seed, control, _ in rows):
            raise ValueError("Independent workers disagree on the same frozen control game.")
        with self.db:
            self.db.execute("INSERT INTO batch VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (*batch.bank, batch.first, batch.size, host, seconds, games, gzip.compress(encoded(rows))))
        self.remember(batch, host, seconds, games, rows)

    def available(self, pending):
        options = []
        for n in COUNTS:
            stage, candidates = next_stage(n, self.decisions)
            if not stage:
                continue
            complete = True
            for c in candidates:
                for r in rosters(n):
                    size = budget(stage, n, r, self.rehearsal)
                    bank = (stage, n, c, r)
                    if self.stats[bank].n == size:
                        continue
                    complete = False
                    for start in range(0, size, SHARD):
                        batch = Batch(*bank, start, min(SHARD, size - start))
                        if batch.key not in self.done and batch.key not in pending:
                            # Give a ready final priority, then fill comparable banks evenly.
                            options.append(((-STAGES.index(stage), start / size, n == 6, c, r, n), batch))
                            break
            if complete:
                decision = gate(stage, n, candidates, self.stats, self.plan["wave"], self.rehearsal)
                decision["bundle"] = self.identity
                decision["decidedAt"] = time.time()
                if stage == "confirm" and decision["survivors"]:
                    winner = decision["survivors"][0]
                    manifest = json.loads((self.state.parent / "bundle/manifest.json").read_bytes())
                    decision["sealedRegistration"] = dict(
                        candidate=winner, candidateSha256=manifest[f"assets/{n}-{winner}.json"],
                        releaseSha256=manifest[f"assets/{n}-release.json"],
                        priorSha256=manifest["assets/6-prior.json"] if n == 6 else None,
                        pairs={r: budget("sealed", n, r, self.rehearsal) for r in rosters(n)},
                        wave=self.plan["wave"], bundle=self.identity,
                    )
                with self.db:
                    self.db.execute("INSERT INTO decision VALUES (?,?,?)", (n, stage, encoded(decision)))
                self.decisions[n, stage] = decision
                self.publish()
                return self.available(pending)
        return min(options, key=lambda item: item[0])[1] if options else None

    def publish(self):
        report = dict(bundle=self.identity, wave=self.plan["wave"], rehearsal=self.rehearsal,
                      started=self.started, updated=time.time(), completedShards=len(self.done),
                      completedPairs=dict(self.worker_pairs), simulatedGames=dict(self.games),
                      reusedControls=2 * sum(self.worker_pairs.values()) - sum(self.games.values()),
                      workerBusySeconds=dict(self.worker_seconds),
                      pairsPerBusyHour={h: round(n * 3600 / self.worker_seconds[h], 1)
                                        for h, n in self.worker_pairs.items() if self.worker_seconds[h]},
                      counts={str(n): {"stage": next_stage(n, self.decisions)[0] or "finished",
                                       "decisions": {s: self.decisions[n, s] for s in STAGES
                                                     if (n, s) in self.decisions}} for n in COUNTS})
        save(self.state / "status.json", report)


def reserve_wave(parent, wave, identity):
    # All wave directories share one registry. Resuming the identical sealed experiment is valid.
    with sqlite3.connect(parent / "feedback-waves.sqlite") as registry:
        registry.execute("CREATE TABLE IF NOT EXISTS wave(number INTEGER PRIMARY KEY,bundle TEXT NOT NULL)")
        registry.execute("INSERT OR IGNORE INTO wave VALUES(?,?)", (wave, identity))
        existing, = registry.execute("SELECT bundle FROM wave WHERE number=?", (wave,)).fetchone()
        if existing != identity:
            raise ValueError("Another bundle already used this wave's deal ranges. Prepare a fresh wave number.")


def run(args, identity, plan):
    rehearsal = args.action == "rehearse"
    state = args.run / ("rehearsal" if rehearsal else "live")
    state.mkdir(exist_ok=True)
    bundle = args.run / "bundle"
    if not rehearsal:
        ready = json.loads((args.run / "readiness.json").read_bytes())
        if ready["bundle"] != identity:
            raise ValueError("The referee checks refer to a different bundle.")
        reserve_wave(args.run.parent, plan["wave"], identity)
    with (state / "coordinator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        book = Ledger(state, identity, plan, rehearsal)
        workers = [Worker("mac", command(bundle, 6), state / "mac.log")]
        if not args.local:
            remote = command(remote_directory(identity), 10)
            workers.append(Worker("callisto", [*SSH, args.host, shlex.join(remote)], state / "callisto.log",
                                  lambda: stage_remote(bundle, identity, args.host)))
        deadline = time.monotonic() + args.hours * 3600 if args.hours else math.inf
        try:
            with ThreadPoolExecutor(max_workers=len(workers)) as pool:
                active = {}
                failures = Counter()
                retry_at = Counter()
                book.publish()
                while True:
                    for worker in workers:
                        if worker in (w for w, _, _ in active.values()) or time.monotonic() < retry_at[worker]:
                            continue
                        if time.monotonic() >= deadline:
                            continue
                        batch = book.available({b.key for _, b, _ in active.values()})
                        if batch:
                            job = book.request(batch)
                            games = sum(1 if "control" in d else 2 for d in job["deals"])
                            active[pool.submit(worker.evaluate, job)] = (worker, batch, games)
                    if not active:
                        if time.monotonic() >= deadline or not book.available(set()):
                            break
                        if all(failures[w] >= 2 for w in workers):
                            raise RuntimeError("All workers failed twice. Resume from the saved receipts after checking the worker logs.")
                        time.sleep(1)
                        continue
                    finished, _ = wait(active, return_when=FIRST_COMPLETED)
                    for future in finished:
                        worker, batch, games = active.pop(future)
                        try:
                            rows, seconds = future.result()
                        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                            print(str(error), file=sys.stderr, flush=True)
                            worker.close()
                            failures[worker] += 1
                            retry_at[worker] = time.monotonic() + min(120, failures[worker] * 10)
                            if all(failures[w] >= 2 for w in workers):
                                raise RuntimeError("All workers failed repeatedly. The paired batches remain resumable.") from error
                        else:
                            book.credit(batch, worker.host, rows, seconds, games)
                            failures[worker] = 0
                            book.publish()
                book.publish()
        finally:
            for worker in workers:
                worker.close()
            book.db.close()
    print((state / "status.json").resolve())


def check(args, identity, plan):
    bundle = args.run / "bundle"
    prior = {}
    worker = Worker("reference", command(bundle, 2), args.run / "check.log")
    try:
        for candidate, index in (("bid", "2"), ("bid-cards", "3")):
            for ref in plan["reference"]:
                n = ref["count"]
                request = dict(job="reference", count=n, candidate=candidate, roster="self", pilotLayout=True,
                               deals=[dict(seed=ref["seed"], setup=ref["index"] % SETUPS[n], seat=ref["seat"])])
                rows, _ = worker.evaluate(request)
                if rows[0][1:] != [ref["scores"]["0"], ref["scores"][index]]:
                    raise ValueError(f"Archived simulation parity failed for {candidate} on deal {ref['seed']}.")
                prior[candidate] = prior.get(candidate, 0) + 1
    finally:
        worker.close()
    browser = {}
    for count in COUNTS:
        for candidate in ("bid", "bid-cards"):
            result = subprocess.check_output(
                ["node", bundle / "runner/browser-parity.mjs", bundle, str(count),
                 bundle / f"assets/{count}-release.json", bundle / f"assets/{count}-{candidate}.json",
                 "true", "true"], timeout=360)
            report = json.loads(result)
            if not report["changed"]:
                raise ValueError(f"The live browser replay did not exercise {count}-{candidate}.")
            browser[f"{count}-{candidate}"] = report
    probes = json.loads(subprocess.check_output(
        ["java", "-Xmx1g", "-cp", str(bundle / "lib/*"), JAVA_MAIN, "patronage"], timeout=60))
    if {p["count"] for p in probes if p["fee"] > 0 and p["discountOnAffordableNextPurchase"]} != set(COUNTS):
        raise ValueError("Every target count requires a paid-claim decision with an affordable discounted advance.")
    save(args.run / "readiness.json", dict(bundle=identity, referencePairs=prior, browser=browser, patronage=probes))
    print((args.run / "readiness.json").resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "check", "rehearse", "run", "status"):
        p = subs.add_parser(name)
        p.add_argument("--run", type=Path, required=True)
        if name == "prepare":
            for item in ("archive", "study", "export"):
                p.add_argument("--" + item, type=Path, required=True)
            p.add_argument("--wave", type=int, default=1)
        if name in ("rehearse", "run"):
            p.add_argument("--host", default=DEFAULT_HOST)
            p.add_argument("--local", action="store_true", help="Use only the Mac for this invocation.")
            p.add_argument("--hours", type=float, help="Drain in-flight batches after this many wall-clock hours.")
    args = parser.parse_args()
    args.run = args.run.resolve()
    if args.action == "prepare":
        print(package(args))
        return
    if args.action == "status":
        for name in ("rehearsal", "live"):
            path = args.run / name / "status.json"
            if path.exists():
                info = json.loads(path.read_bytes())
                print(name, info["completedPairs"], {n: v["stage"] for n, v in info["counts"].items()})
        return
    identity, plan = verified(args.run / "bundle")
    for name in ("campaign.py", "race.py", "bundle.py"):
        if sha(Path(__file__).with_name(name).read_bytes()) != sha((args.run / "bundle/runner" / name).read_bytes()):
            raise ValueError("Use the coordinator frozen in this run's bundle/runner directory.")
    if args.action == "check":
        check(args, identity, plan)
    else:
        if args.hours is not None and (not math.isfinite(args.hours) or args.hours <= 0):
            raise ValueError("A wall-clock budget must be a positive finite number of hours.")
        run(args, identity, plan)


if __name__ == "__main__":
    main()
