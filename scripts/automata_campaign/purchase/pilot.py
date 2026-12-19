"""Single-writer offline coordinator. Run this file from the frozen runtime directory."""
import argparse
import asyncio
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import sys
import time
import zlib

if __package__:
    from . import learning
    from .protocol import BANKS, COST, DURATION, LIMIT, request, validate
else:
    import learning
    from protocol import BANKS, COST, DURATION, LIMIT, request, validate


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temp.replace(path)


class Stop(Exception):
    """An incomplete bank can never count as a completed evaluation."""


class Ledger:
    """Reserve the maximum before dispatch. A lost attempt stays fully charged."""
    def __init__(self, db, manifest, *, banks=None, costs=COST, limit=LIMIT):
        self.banks = banks
        self.costs = costs
        self.limit = limit
        self.db = db
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS run(manifest TEXT PRIMARY KEY, started REAL, model TEXT);
            CREATE TABLE IF NOT EXISTS attempts(
                stage TEXT, cohort TEXT, idx INTEGER, worker TEXT, started REAL,
                charged INTEGER, finished REAL, result BLOB);
            CREATE UNIQUE INDEX IF NOT EXISTS completed ON attempts(stage,cohort,idx)
                WHERE finished IS NOT NULL;
            CREATE INDEX IF NOT EXISTS retries ON attempts(stage,cohort,idx);
            CREATE INDEX IF NOT EXISTS counts ON attempts(stage,cohort,worker,charged,finished)
                WHERE finished IS NOT NULL;
        """)
        row = db.execute("SELECT manifest,started FROM run").fetchone()
        if row is None:
            row = (manifest, time.time())
            with db:
                db.execute("INSERT INTO run VALUES (?,?,NULL)", row)
        if row[0] != manifest:
            raise ValueError("This ledger belongs to a different pilot")
        self.started = row[1]
        self.deadline = self.started + DURATION
        self.spent = db.execute("SELECT coalesce(sum(charged),0) FROM attempts").fetchone()[0]

    def reserve(self, key, worker):
        cost = self.costs[key[0]]
        if self.spent + cost > self.limit or time.time() >= self.deadline:
            raise Stop("Execution allowance or deadline reached")
        count = self.db.execute("SELECT count(*) FROM attempts WHERE stage=? AND cohort=? AND idx=?",
                                key).fetchone()[0]
        if count >= 4:
            raise Stop(f"Four unsuccessful attempts on {key}")
        with self.db:
            attempt = self.db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,NULL,NULL)",
                                      (*key, worker, time.time(), cost))
        self.spent += cost
        return attempt.lastrowid, cost

    def finish(self, attempt, result):
        rowid, reserved = attempt
        payload = zlib.compress(json.dumps(result, separators=(",", ":"), allow_nan=False).encode(), 1)
        if not 1 <= result["executions"] <= reserved:
            raise ValueError("The receipt must fit its reservation")
        with self.db:
            saved = self.db.execute("""UPDATE attempts SET charged=?,finished=?,result=?
                WHERE rowid=? AND finished IS NULL""",
                (result["executions"], time.time(), payload, rowid))
            if not saved.rowcount:
                raise ValueError("Attempt was already closed")
        self.spent -= reserved - result["executions"]

    @property
    def plan(self):
        return BANKS if self.banks is None else self.banks

    def pending(self, stage):
        done = set(self.db.execute("""SELECT cohort,idx FROM attempts
            WHERE stage=? AND finished IS NOT NULL""", (stage,)))
        return [(stage, group, idx) for group, size in self.plan[stage].items()
                for idx in range(size) if (group, idx) not in done]

    def records(self, bank=None):
        sql = "SELECT stage,cohort,idx,result FROM attempts WHERE finished IS NOT NULL"
        if bank is not None:
            sql += " AND stage=?"
        cursor = self.db.execute(sql + " ORDER BY stage,cohort,idx", () if bank is None else (bank,))
        for stage, group, idx, result in cursor:
            yield stage, group, idx, json.loads(zlib.decompress(result))

    def rows(self):
        for stage, group, idx, result in self.records():
            yield dict(stage=stage, group=group, idx=idx, seat=idx % 4, result=result)

    def model(self):
        model = self.db.execute("SELECT model FROM run").fetchone()[0]
        if model is None:
            if self.pending("B"):
                raise ValueError("Cannot fit before the training bank closes")
            model = json.dumps(learning.fit(self.rows), allow_nan=False, sort_keys=True)
            with self.db:
                self.db.execute("UPDATE run SET model=?", (model,))
        return json.loads(model)

    def status(self, state):
        totals = self.db.execute("""SELECT stage,cohort,worker,count(*),sum(charged),max(finished)
             FROM attempts WHERE finished IS NOT NULL GROUP BY stage,cohort,worker""")
        counts, workers, last = {}, {}, 0
        for stage, group, worker, n, executions, finished in totals:
            counts[group] = counts.get(group, 0) + n
            workers[worker] = workers.get(worker, 0) + executions
            last = max(last, finished)
        return dict(state=state, started=self.started, deadline=self.deadline, updated=time.time(),
                    lastReceipt=last, charged=self.spent, limit=self.limit, completedDeals=counts,
                    completedExecutions=workers, plan=self.plan)


class MalformedResponse(ConnectionError):
    """An unusable frame. A retry must start a fresh process and charge a new attempt."""


# Some JDK startup warnings go to stdout before the logging configuration takes effect.
# Never search arbitrary text for JSON or skip a damaged reply to consume the next one.
JVM_LOG = re.compile(rb"^\[\d+\.\d+s\]\[(?:warning|info|error)\s*\]\[[\w, ]+\] ")


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


async def read_response(stream, name):
    for _ in range(9):
        try:
            line = await stream.readline()
        except ValueError as exc:
            raise MalformedResponse("Worker response exceeds the line limit") from exc
        if not line:
            raise MalformedResponse("Worker closed before receipt")
        if not line.endswith(b"\n"):
            raise MalformedResponse(f"Truncated response ({len(line)} bytes)")
        if JVM_LOG.match(line):
            print(time.ctime(), name, "JVM diagnostic", repr(line[:160]), file=sys.stderr, flush=True)
            continue
        try:
            result = json.loads(line.decode("utf-8"), object_pairs_hook=unique_fields,
                                parse_constant=invalid_constant)
        except (ValueError, RecursionError) as exc:
            raise MalformedResponse(
                f"Invalid worker JSON ({len(line)} bytes, prefix {line[:64]!r}): {exc}") from exc
        if not isinstance(result, dict):
            raise MalformedResponse("Expected a JSON object from the worker")
        return result
    raise MalformedResponse("Too many JVM diagnostics before receipt")


class Worker:
    def __init__(self, name, command, validator=validate):
        self.validator = validator
        self.name, self.command = name, command
        self.process = None

    async def play(self, req):
        if not self.process:
            self.process = await asyncio.create_subprocess_exec(
                *self.command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                limit=2**20)
        self.process.stdin.write(json.dumps(req, allow_nan=False).encode() + b"\n")
        await self.process.stdin.drain()
        result = await read_response(self.process.stdout, self.name)
        try:
            self.validator(req, result)
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise MalformedResponse(f"Invalid receipt structure: {exc}") from exc
        return result

    async def close(self):
        if self.process:
            process, self.process = self.process, None
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 3)
            except asyncio.TimeoutError:
                if process.returncode is None:
                    process.kill()
                # A buffered overlong frame can keep wait() blocked until stdout drains.
                await process.stdout.read()
                await process.wait()


async def play_reserved(worker, job, key, ledger, reserve, timeout, pause):
    """Retry only broken transport frames. Semantic validation failures stay fatal.

    Both ledgers enforce their own cost, deadline and four-attempt cap in reserve().
    Reuse the exact job. Never accept a buffered response from the previous process.
    """
    restarted = False
    while not pause.exists():
        handle = reserve()
        try:
            remaining = min(timeout, ledger.deadline - time.time())
            receipt = await asyncio.wait_for(worker.play(job), remaining)
        except MalformedResponse as exc:
            print(time.ctime(), worker.name, key, "seed", job["seed"], exc,
                  file=sys.stderr, flush=True)
            await worker.close()
            if restarted and worker.name == "remote":
                # Let remaining lanes recover this gap if even a fresh remote is unhealthy.
                raise
            restarted = True
            continue
        ledger.finish(handle, receipt)
        return


def commands(root, config, entry="PurchasePilot"):
    runtime = root / "runtime"
    local = [config["java"], "-Xms64m", "-Xmx600m", "-XX:ActiveProcessorCount=1",
             "-XX:+UseSerialGC", "-Xlog:all=warning:stderr", "-cp", f"{runtime}/classes:{runtime}/lib/*",
             entry, str(runtime / "assets")]
    yield "local", local
    remote = root / "remote.json"
    if remote.exists():
        host = read(remote)["host"]
        receipt = read(root / "callisto/installed.json")
        if receipt["manifestSha256"] != digest(root / "manifest.json"):
            raise ValueError("Callisto has a different pilot manifest")
        bundle = receipt["bundle"]
        command = [f"{bundle}/slot-java", f"{bundle}/runtime/classes:{bundle}/runtime/lib/*",
                   "-Xlog:all=warning:stderr", entry, f"{bundle}/runtime/assets"]
        yield "remote", ["ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=8",
                         "-oServerAliveInterval=20", "-oServerAliveCountMax=3",
                         "--", host, shlex.join(command)]


async def verify(root, config):
    """Require an exact replay and identical fork labels on every configured machine."""
    fixture = read(root / "runtime/four.json")
    game = dict(fixture["request"], stage="probe", group="probe", targetTurn=1, futures=[])
    # Use a separate, non-training deal for fork verification.
    results = {}
    for name, command in commands(root, config):
        worker = Worker(name, command)
        try:
            receipt = await asyncio.wait_for(worker.play(game), 180)
            arm = receipt["arms"]["hard"]
            if any(arm[k] != fixture[k] for k in ("digest", "discussion", "win")):
                raise ValueError("Purchase referee differs from the hosted reference")
            for idx in range(8):
                fork = request(config, "B", "verification", idx)
                sibling = await asyncio.wait_for(worker.play(fork), 180)
                if sibling["options"]:
                    break
            else:
                raise ValueError("Verification must include an eligible purchase")
            if "local" in results and results["local"] != sibling:
                raise ValueError("Cross-host purchase fork differs")
            results[name] = sibling
        finally:
            await worker.close()
    save(root / "verified.json", dict(manifest=digest(root / "manifest.json"),
         machines=list(results), digest=fixture["digest"], forkIdx=idx, fork=results["local"]))


async def run_bank(root, config, ledger, workers, stage, model, build=request):
    pending = iter(ledger.pending(stage))
    heartbeat = 0

    async def lane(worker):
        nonlocal heartbeat
        for key in pending:
            if (root / "pause").exists():
                return
            if time.time() >= heartbeat:
                if shutil.disk_usage(root).free < 10 * 1024**3:
                    raise Stop("Preserve 10 GiB of local disk")
                save(root / "status.json", ledger.status(stage))
                heartbeat = time.time() + 60
            job = build(config, *key, model)
            try:
                await play_reserved(worker, job, key, ledger,
                                    lambda: ledger.reserve(key, worker.name), 240, root / "pause")
            except (OSError, asyncio.TimeoutError) as error:
                print(time.ctime(), key, worker.name, error, file=sys.stderr, flush=True)
                await worker.close()
                if time.time() >= ledger.deadline:
                    raise Stop("Study deadline reached") from error
                if worker.name != "remote":
                    raise
                # Outstanding reservations stay charged. Local lanes reclaim gaps after the pass.
                return

    tasks = [asyncio.create_task(lane(worker)) for worker in workers]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def check_probe(root, ledger):
    count = BANKS["probe"]["probe"]
    opportunities = sum(json.loads(zlib.decompress(result))["arms"]["hard"]["opportunities"] > 0
                        for result, in ledger.db.execute(
                            "SELECT result FROM attempts WHERE stage='probe' AND finished IS NOT NULL"))
    elapsed = ledger.db.execute(
        "SELECT max(finished)-min(started) FROM attempts WHERE stage='probe'").fetchone()[0]
    projected = elapsed / count * sum(COST[k] * sum(v.values()) for k, v in BANKS.items())
    save(root / "probe.json", dict(deals=count, eligible=opportunities, seconds=elapsed,
         projectedHours=projected / 3600, freeBytes=shutil.disk_usage(root).free))
    if opportunities < count / 2:
        raise Stop("Fewer than half the probe deals offer a purchase choice")
    if projected > DURATION:
        raise Stop("Probe throughput cannot support the frozen pilot within seven days")


async def run(root, config, ledger, local, remote):
    verified = read(root / "verified.json")
    hosts = list(commands(root, config))
    if (verified["manifest"] != digest(root / "manifest.json")
            or verified["machines"] != [host for host, _ in hosts]):
        raise ValueError("Run verify on the configured workers first")
    workers = [Worker(host, command) for host, command in hosts
               for _ in range(local if host == "local" else remote)]
    model = None
    try:
        for stage in BANKS:
            if stage == "C":
                model = ledger.model()
                save(root / "model.json", model)
            while ledger.pending(stage):
                if (root / "pause").exists():
                    save(root / "status.json", ledger.status("paused"))
                    return
                await run_bank(root, config, ledger, workers, stage, model)
            if stage == "probe":
                check_probe(root, ledger)
            save(root / "status.json", ledger.status(f"{stage} complete"))
    finally:
        await asyncio.gather(*(worker.close() for worker in workers))
    report = root / "report.md"
    temp = report.with_suffix(".pending")
    temp.write_text(learning.report(ledger.rows, model))
    temp.replace(report)
    save(root / "status.json", ledger.status("complete"))
    (root / "finished").touch()


def check(root):
    config = read(root / "manifest.json")
    files = {str(f.relative_to(root)) for f in (root / "runtime").rglob("*") if f.is_file()
             and "__pycache__" not in f.parts}
    if files != set(config["hashes"]) or any(
            digest(root / name) != expected for name, expected in config["hashes"].items()):
        raise ValueError("Frozen pilot changed")
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "run", "status"])
    parser.add_argument("--local", type=int, default=8, choices=range(1, 11))
    parser.add_argument("--remote", type=int, default=10, choices=range(11))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    os.umask(0o077)
    if args.action == "status":
        print((root / "status.json").read_text())
        return
    with (root / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "run" and any((root / f).exists() for f in ("finished", "pause", "stopped")):
            return
        config = check(root)
        if args.action == "verify":
            asyncio.run(verify(root, config))
            return
        with closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
            ledger = Ledger(db, digest(root / "manifest.json"))
            try:
                asyncio.run(run(root, config, ledger, args.local, args.remote))
            except (Stop, ValueError) as exc:
                save(root / "status.json", ledger.status(f"Incomplete: {exc}"))
                (root / "stopped").touch()
                raise


if __name__ == "__main__":
    main()
