"""Crash-safe accounting and frozen, sequential banks for a single campaign writer."""
import json
import math
import time
import zlib


class Stop(Exception):
    """The campaign cannot safely dispatch or accept further games."""


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _schema(db, settings):
    """Create the entire schema and immutable header together, only in an empty file."""
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if tables and tables != {"campaign", "banks", "attempts", "workers"}:
        raise ValueError("Expected an empty database or a strategy campaign ledger")
    db.executescript("""
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = FULL;
        PRAGMA foreign_keys = ON;
    """)
    if tables:
        row = db.execute("SELECT settings,started FROM campaign WHERE id=1").fetchone()
        if row is None or row[0] != settings:
            raise ValueError("Cannot change the manifest, limits or duration of a campaign")
        return row[1]
    db.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE campaign(
            id INTEGER PRIMARY KEY CHECK (id = 1), settings TEXT NOT NULL, started REAL);
        CREATE TABLE banks(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, section TEXT NOT NULL,
            plan TEXT NOT NULL, size INTEGER NOT NULL, cost INTEGER NOT NULL, summary TEXT,
            attempts INTEGER NOT NULL DEFAULT 0, retries INTEGER NOT NULL DEFAULT 0,
            cpu_nanos INTEGER NOT NULL DEFAULT 0, cpu_receipts INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0 CHECK (completed <= size));
        CREATE TABLE attempts(
            id INTEGER PRIMARY KEY, bank INTEGER NOT NULL REFERENCES banks(id),
            idx INTEGER NOT NULL, worker TEXT NOT NULL, started REAL NOT NULL,
            finished REAL, result BLOB, CHECK ((result IS NULL) = (finished IS NULL)));
        CREATE INDEX reservations ON attempts(bank, idx);
        CREATE UNIQUE INDEX receipts ON attempts(bank, idx)
            WHERE finished IS NOT NULL;
        CREATE TABLE workers(
            worker TEXT PRIMARY KEY, games INTEGER NOT NULL, last_receipt REAL NOT NULL);
    """)
    db.execute("INSERT INTO campaign(id,settings) VALUES (1,?)", (settings,))
    return None


class Ledger:
    """The caller owns the SQLite connection and exclusive campaign lock.

    One deal has one durable address (bank, index). Its first reservation costs its section
    the full number of executions. Replacement attempts cost the retry reserve that same
    amount, even if interrupted. Bank and worker totals commit with the corresponding rows,
    so polling and reopening need not decode or scan millions of receipts.
    """

    def __init__(self, db, manifest, limits, duration):
        if "retry" not in limits or any(type(n) is not int or n < 0 for n in limits.values()):
            raise ValueError("Execution limits must be nonnegative integers including retry")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Campaign duration must be positive finite seconds")
        settings = _encode(dict(manifest=manifest, limits=limits, duration=duration))
        with db:
            self.started = _schema(db, settings)
        self.db = db
        self.limits = dict(limits)
        self.duration = duration

    @property
    def deadline(self):
        """Elapsed time includes pauses and restarts but excludes preparation."""
        return None if self.started is None else self.started + self.duration

    def _check_time(self, now):
        if self.deadline is not None and now >= self.deadline:
            raise Stop("Campaign deadline reached")

    def register(self, name, section, plan):
        """Fix the entire bank before dispatch, including its controller and sample size."""
        if section == "retry" or section not in self.limits:
            raise ValueError(f"Invalid campaign section {section}")
        size, cost = plan.get("size"), plan.get("cost")
        if any(type(value) is not int or value < 1 for value in (size, cost)):
            raise ValueError("Bank size and cost must be positive integers")
        frozen = _encode(plan)
        row = self.db.execute("SELECT section,plan FROM banks WHERE name=?", (name,)).fetchone()
        if row:
            if tuple(row) != (section, frozen):
                raise ValueError(f"Frozen bank {name} changed")
            return
        if self.db.execute("SELECT 1 FROM banks WHERE summary IS NULL").fetchone():
            raise ValueError("Seal the preceding bank before starting another")
        planned, = self.db.execute(
            "SELECT coalesce(sum(size*cost),0) FROM banks WHERE section=?", (section,)
        ).fetchone()
        if planned + size * cost > self.limits[section]:
            raise Stop(f"Bank {name} exceeds the {section} allocation")
        with self.db:
            self.db.execute("INSERT INTO banks(name,section,plan,size,cost) VALUES (?,?,?,?,?)",
                            (name, section, frozen, size, cost))

    def _bank(self, name):
        row = self.db.execute(
            "SELECT id,size,cost,completed FROM banks WHERE name=?", (name,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown campaign bank {name}")
        return row

    def offset(self, name):
        """Number of distinct deals in all earlier banks, independent of retries."""
        bank = self._bank(name)[0]
        return self.db.execute("SELECT coalesce(sum(size),0) FROM banks WHERE id<?",
                               (bank,)).fetchone()[0]

    def pending(self, name):
        """Yield gaps without keeping a read transaction open during worker dispatch."""
        bank, size, _, completed = self._bank(name)
        if completed == size:
            return
        for start in range(0, size, 2048):
            end = min(start + 2048, size)
            finished = self.db.execute(
                """SELECT idx FROM attempts WHERE bank=? AND idx>=? AND idx<?
                   AND finished IS NOT NULL""", (bank, start, end))
            done = {row[0] for row in finished}
            yield from (idx for idx in range(start, end) if idx not in done)

    def _check_retry(self, cost):
        used, = self.db.execute("SELECT sum(retries*cost) FROM banks").fetchone()
        if used + cost > self.limits["retry"]:
            raise Stop("Campaign retry allocation exhausted")

    def reserve(self, name, idx, worker):
        """Return a committed attempt ID. A replacement supersedes the previous handle."""
        bank, size, cost, _ = self._bank(name)
        if type(idx) is not int or not 0 <= idx < size:
            raise ValueError(f"Deal index outside {name}")
        attempts, finished = self.db.execute(
            "SELECT count(*),max(finished) FROM attempts WHERE bank=? AND idx=?", (bank, idx)
        ).fetchone()
        if finished is not None:
            raise ValueError(f"Deal {name}/{idx} already completed")
        if attempts >= 4:
            raise Stop(f"Four unsuccessful attempts on {name}/{idx}")
        if attempts:
            self._check_retry(cost)
        now = time.time()
        self._check_time(now)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.started is None:
                self.db.execute("UPDATE campaign SET started=?", (now,))
            handle = self.db.execute(
                "INSERT INTO attempts(bank,idx,worker,started) VALUES (?,?,?,?)",
                (bank, idx, worker, now)).lastrowid
            self.db.execute("UPDATE banks SET attempts=attempts+1,retries=retries+? WHERE id=?",
                            (int(attempts > 0), bank))
        if self.started is None:
            self.started = now
        return handle

    def finish(self, handle, result):
        """Accept exactly one complete receipt for the most recent attempt on the deal."""
        row = self.db.execute(
            """SELECT a.bank,a.worker,b.cost FROM attempts a JOIN banks b ON b.id=a.bank
               WHERE a.id=? AND a.finished IS NULL AND NOT EXISTS (
                   SELECT 1 FROM attempts newer
                   WHERE newer.bank=a.bank AND newer.idx=a.idx AND newer.id>a.id)""",
            (handle,)).fetchone()
        if row is None:
            raise ValueError("Unknown, superseded or already completed attempt")
        bank, worker, cost = row
        if type(result.get("executions")) is not int or result["executions"] != cost:
            raise ValueError("Receipt must match the exact execution count of its bank")
        cpu = result.get("cpuNanos")
        if cpu is not None and (type(cpu) is not int or cpu < 0):
            raise ValueError("CPU time must be nonnegative integer nanoseconds")
        payload = zlib.compress(_encode(result).encode(), 1)
        now = time.time()
        self._check_time(now)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("UPDATE attempts SET finished=?,result=? WHERE id=?",
                            (now, payload, handle))
            self.db.execute(
                """UPDATE banks SET completed=completed+1, cpu_nanos=cpu_nanos+?,
                   cpu_receipts=cpu_receipts+? WHERE id=?""",
                (cpu or 0, int(cpu is not None), bank))
            self.db.execute(
                """INSERT INTO workers VALUES (?,?,?)
                   ON CONFLICT(worker) DO UPDATE SET games=games+excluded.games,
                   last_receipt=excluded.last_receipt""", (worker, cost, now))

    def records(self, name):
        bank = self._bank(name)[0]
        rows = self.db.execute(
            "SELECT idx,result FROM attempts WHERE bank=? AND finished IS NOT NULL ORDER BY idx",
            (bank,))
        for idx, raw in rows:
            yield idx, json.loads(zlib.decompress(raw))

    def seal(self, name, summary):
        """Finalize once after all deals. Replaying the identical decision is safe."""
        bank, size, _, completed = self._bank(name)
        if completed != size:
            raise ValueError(f"Cannot seal incomplete bank {name}")
        if not isinstance(summary, dict):
            raise ValueError("A sealed decision must be a JSON object")
        frozen = _encode(summary)
        with self.db:
            saved = self.db.execute(
                "UPDATE banks SET summary=? WHERE id=? AND (summary IS NULL OR summary=?)",
                (frozen, bank, frozen))
            if not saved.rowcount:
                raise ValueError(f"Sealed decision for {name} changed")

    def summary(self, name):
        row = self.db.execute("SELECT summary FROM banks WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row and row[0] is not None else None

    def status(self):
        banks = {}
        spent = dict.fromkeys(self.limits, 0)
        totals = self.db.execute(
            """SELECT name,section,size,cost,attempts,retries,completed,cpu_nanos,cpu_receipts,
               summary IS NOT NULL FROM banks ORDER BY id""")
        for name, section, size, cost, attempts, retries, done, cpu, samples, sealed in totals:
            spent[section] += (attempts - retries) * cost
            spent["retry"] += retries * cost
            banks[name] = dict(section=section, size=size, cost=cost, attempts=attempts,
                               retries=retries, completed=done, sealed=bool(sealed),
                               cpuNanos=cpu, cpuReceipts=samples, charged=attempts * cost)
        workers = self.db.execute("SELECT worker,games,last_receipt FROM workers").fetchall()
        return dict(started=self.started, deadline=self.deadline, updated=time.time(),
                    lastReceipt=max((w[2] for w in workers), default=0),
                    charged=sum(spent.values()), limit=sum(self.limits.values()),
                    limits=dict(self.limits), retryCharged=spent["retry"], spentBySection=spent,
                    cpuNanos=sum(b["cpuNanos"] for b in banks.values()),
                    cpuReceipts=sum(b["cpuReceipts"] for b in banks.values()),
                    banks=banks, plan={k: b["size"] for k, b in banks.items()},
                    completedDeals={k: b["completed"] for k, b in banks.items()},
                    completedExecutions={w[0]: w[1] for w in workers})
