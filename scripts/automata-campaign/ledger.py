"""Persist deal reservations, immutable shard specifications, attempts and verified results."""

from contextlib import closing
import gzip
import json
import sqlite3
import time

from worker import canonical, identity

REPETITION_LIMIT = 1_000_000
ROSTERS = ("shipped", "market", "mixed", "prior")
GAME_LIMIT = 24_000_000
WEEK_LIMIT = 6_000_000
FINAL_RESERVE = 1_200_000
POOL_FRACTIONS = {"screen": .25, "confirmation": .50, "rollout": .25}
DAY = 86400
MULTIPLIER = 1664525
INCREMENT = 1013904223
MODULUS = 2**31


class BudgetLimit(RuntimeError):
    """The bank has reached a predeclared game allocation."""


def world_key(seed):
    return ((seed % MODULUS - INCREMENT) * pow(MULTIPLIER, -1, MODULUS)) % MODULUS


def world_seed(key):
    return (key * MULTIPLIER + INCREMENT) % MODULUS - MODULUS


class DealLayout:
    """Recover stable setup indexes from the actual JVM's repetition-zero bank."""

    def __init__(self, layout):
        self.layout = layout
        keys = set()
        for count, worlds in layout.items():
            configurations = {row["configuration"] for row in worlds}
            expected = 56 if count == "6" else 64
            if len(configurations) != expected or len(worlds) != 4 * expected:
                raise ValueError(f"Unexpected setup matrix for {count} seats.")
            for row in worlds:
                rival = ROSTERS.index(row["roster"])
                key = world_key(row["seed"])
                index = (key - (rival // 2) * REPETITION_LIMIT * 512) // 2
                if not 0 <= index < 256 or key % 2 != rival % 2 or row["seed"] >= 0:
                    raise ValueError("The evaluator no longer uses the registered deal mapping.")
                if key in keys or row["seat"] != (index + rival) % int(count):
                    raise ValueError("The evaluator repeats a deal or uses a different seat rotation.")
                keys.add(key)
        if set(layout) != {"3", "4", "5", "6"}:
            raise ValueError("A deal layout must cover three through six seats.")

    def expected(self, job):
        count = job["count"]
        worlds = self.layout[str(count)]
        if job["pilot"]:
            small = set(list(dict.fromkeys(row["configuration"] for row in worlds))[:2])
            worlds = [row for row in worlds if row["configuration"] in small]
        return {
            world_seed(world_key(row["seed"]) + 512 * repetition): (
                row["configuration"],
                row["roster"],
                (row["seat"] + repetition) % count,
            )
            for row in worlds
            if job["final"] or job.get("extended") or row["roster"] in ROSTERS[:2]
            for repetition in range(job["first"], job["first"] + job["repeats"])
        }

    def validate(self, job, payload):
        receipt = json.loads(gzip.decompress(payload))
        if receipt["job"] != identity(job):
            raise ValueError("The receipt belongs to a different shard.")
        expected = self.expected(job)
        if len(receipt["rows"]) != len(expected):
            raise ValueError("The receipt does not cover the complete shard.")
        games = 0
        for row in receipt["rows"]:
            configuration, roster, seat = expected.pop(row["seed"], (None, None, None))
            if (row["configuration"], row["roster"]) != (configuration, roster):
                raise ValueError("The receipt contains an unexpected world or roster.")
            if job["futures"] or job.get("probe") or job.get("diagnose"):
                played = row["games"]
                limit = 4 if job.get("probe") else max(1, 4 * job["futures"])
                if type(played) is not int or not 1 <= played <= limit:
                    raise ValueError("A rollout exceeds its terminal game reservation.")
                games += played
            else:
                if row["seat"] != seat or any(not 0 <= row[field] <= 1 for field in ("control", "candidate")):
                    raise ValueError("The receipt contains an invalid seat or win share.")
                games += 2
        return games


class Ledger:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db:
            db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS history (
                    source TEXT NOT NULL, first INTEGER NOT NULL, stop INTEGER NOT NULL,
                    PRIMARY KEY (source, first, stop)
                );
                CREATE TABLE IF NOT EXISTS campaign (
                    id TEXT PRIMARY KEY, bundle TEXT NOT NULL, start INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bank (
                    name TEXT PRIMARY KEY, first INTEGER NOT NULL, stop INTEGER NOT NULL,
                    specification BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS job (
                    id TEXT PRIMARY KEY, spec BLOB NOT NULL, receipt BLOB
                );
                CREATE TABLE IF NOT EXISTS attempt (
                    id INTEGER PRIMARY KEY, job TEXT NOT NULL REFERENCES job(id),
                    host TEXT NOT NULL, week INTEGER NOT NULL, charged INTEGER NOT NULL,
                    credited INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def start(self, bundle, now=None):
        """Only the launch operation starts the 28-day clock, once per ledger."""
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO campaign VALUES ('long', ?, ?)", (bundle, now or int(time.time())))
            registered, start = db.execute("SELECT bundle, start FROM campaign WHERE id='long'").fetchone()
            if bundle != registered:
                raise ValueError("This campaign clock belongs to a different package.")
            db.commit()
        return start

    def import_history(self, source, specs):
        ranges = {(spec["first"], spec["first"] + spec["repeats"]) for spec in specs}
        if not ranges or any(not 0 <= first < stop <= REPETITION_LIMIT for first, stop in ranges):
            raise ValueError(f"Invalid or missing historical deal ranges in {source}.")
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            for first, stop in sorted(ranges):
                if db.execute("SELECT 1 FROM bank WHERE first < ? AND stop > ?", (stop, first)).fetchone():
                    raise ValueError(f"Historical ranges from {source} overlap a new allocation.")
                db.execute("INSERT OR IGNORE INTO history VALUES (?, ?, ?)", (source, first, stop))
            db.commit()

    def reserve(self, name, repeats, specification):
        if not 0 < repeats <= REPETITION_LIMIT:
            raise ValueError("Reserve a positive repetition range within the evaluator's domain.")
        pin = canonical(specification)
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT first, stop, specification FROM bank WHERE name=?", (name,)).fetchone()
            if old:
                if old[1] - old[0] != repeats or old[2] != pin:
                    raise ValueError(f"Deal bank {name} already has different immutable inputs.")
                return old[0]
            first = 0
            for low, high in db.execute("SELECT first, stop FROM history UNION SELECT first, stop FROM bank ORDER BY 1"):
                if first + repeats <= low:
                    break
                first = max(first, high)
            if first + repeats > REPETITION_LIMIT:
                raise ValueError("The evaluator's fresh repetition domain is exhausted.")
            db.execute("INSERT INTO bank VALUES (?, ?, ?, ?)", (name, first, first + repeats, pin))
            db.commit()
        return first

    def charge(self, job, host, maximum, week):
        key = identity(job)
        if not -1 <= week <= 3 or maximum <= 0:
            raise ValueError("Invalid attempt budget or campaign week.")
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            total, weekly = db.execute(
                "SELECT COALESCE(SUM(charged), 0), COALESCE(SUM(CASE WHEN week=? THEN charged END), 0) FROM attempt WHERE week >= 0",
                (week,),
            ).fetchone()
            if week >= 0:
                monthly = GAME_LIMIT if job["final"] else GAME_LIMIT - FINAL_RESERVE
                weekly_limit = WEEK_LIMIT - (FINAL_RESERVE if week == 3 and not job["final"] else 0)
                if total + maximum > monthly or weekly + maximum > weekly_limit:
                    raise BudgetLimit("The campaign or weekly game allowance was reached.")
                pool = job.get("pool")
                if pool in POOL_FRACTIONS:
                    used = db.execute(
                        """SELECT COALESCE(SUM(charged), 0) FROM attempt JOIN job
                           ON attempt.job=job.id WHERE week=? AND json_extract(spec, '$.pool')=?""",
                        (week, pool),
                    ).fetchone()[0]
                    fraction = POOL_FRACTIONS[pool]
                    if pool == "confirmation" and job.get("rolloutClosed"):
                        used += db.execute(
                            """SELECT COALESCE(SUM(charged), 0) FROM attempt JOIN job ON attempt.job=job.id
                               WHERE week=? AND json_extract(spec, '$.pool')='rollout'""",
                            (week,),
                        ).fetchone()[0]
                        fraction += POOL_FRACTIONS["rollout"]
                    if used + maximum > int(weekly_limit * fraction):
                        raise BudgetLimit(f"The weekly {pool} allocation was reached.")
            db.execute("INSERT OR IGNORE INTO job VALUES (?, ?, NULL)", (key, canonical(job)))
            if db.execute("SELECT receipt FROM job WHERE id=?", (key,)).fetchone()[0] is not None:
                raise ValueError("The shard already has a verified receipt.")
            attempt = db.execute(
                "INSERT INTO attempt (job, host, week, charged) VALUES (?, ?, ?, ?)",
                (key, host, week, maximum),
            ).lastrowid
            db.commit()
            return attempt

    def lookup(self, job):
        key = identity(job)
        with closing(self.connect()) as db:
            row = db.execute("SELECT receipt FROM job WHERE id=?", (key,)).fetchone()
            attempts = db.execute(
                "SELECT id, host FROM attempt WHERE job=? ORDER BY id DESC", (key,)
            ).fetchall()
        return row[0] if row else None, attempts

    def credit(self, job, attempt, payload, games):
        key = identity(job)
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT receipt FROM job WHERE id=?", (key,)).fetchone()
            if existing and existing[0] is not None:
                return existing[0]
            row = db.execute("SELECT charged FROM attempt WHERE id=? AND job=?", (attempt, key)).fetchone()
            if not row or not 0 < games <= row[0]:
                raise ValueError("A receipt must match a charged attempt and its game reservation.")
            db.execute("UPDATE job SET receipt=? WHERE id=?", (payload, key))
            db.execute("UPDATE attempt SET charged=?, credited=1 WHERE id=?", (games, attempt))
            db.commit()
        return payload

    def progress(self):
        with closing(self.connect()) as db:
            return {
                "startedAt": db.execute("SELECT MIN(start) FROM campaign").fetchone()[0],
                "bankCount": db.execute("SELECT COUNT(*) FROM bank").fetchone()[0],
                "verifiedShards": db.execute("SELECT COUNT(receipt) FROM job").fetchone()[0],
                "pendingShards": db.execute("SELECT COUNT(*) FROM job WHERE receipt IS NULL").fetchone()[0],
                "spentByWeek": dict(db.execute(
                    "SELECT week, SUM(charged) FROM attempt WHERE week >= 0 GROUP BY week"
                )),
                "verifiedByHost": dict(db.execute(
                    "SELECT host, COUNT(*) FROM attempt WHERE credited=1 GROUP BY host"
                )),
            }

    def status(self):
        with closing(self.connect()) as db:
            return {
                "historicalRanges": db.execute("SELECT COUNT(*) FROM history").fetchone()[0],
                "startedAt": db.execute("SELECT MIN(start) FROM campaign").fetchone()[0],
                "banks": db.execute("SELECT name, first, stop FROM bank ORDER BY name").fetchall(),
                "attempts": dict(db.execute("SELECT host, COUNT(*) FROM attempt GROUP BY host")),
                "creditedGames": db.execute("SELECT COALESCE(SUM(charged), 0) FROM attempt WHERE credited=1").fetchone()[0],
                "chargedGames": db.execute("SELECT COALESCE(SUM(charged), 0) FROM attempt").fetchone()[0],
            }
