"""A private SQLite study. Committed positions are engine deltas; seat plans belong to their owner."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import secrets
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS games(
    name TEXT PRIMARY KEY, header TEXT NOT NULL, seed INTEGER NOT NULL,
    parent TEXT REFERENCES games(name), start_cursor INTEGER NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS positions(
    game TEXT NOT NULL REFERENCES games(name), cursor INTEGER NOT NULL,
    delta TEXT NOT NULL, frame TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(game,cursor));
CREATE TABLE IF NOT EXISTS moves(
    game TEXT NOT NULL, cursor INTEGER NOT NULL, seat TEXT NOT NULL, command TEXT NOT NULL,
    plan TEXT NOT NULL, controller TEXT NOT NULL, created TEXT NOT NULL,
    PRIMARY KEY(game,cursor,seat), FOREIGN KEY(game,cursor) REFERENCES positions(game,cursor));
CREATE TABLE IF NOT EXISTS lessons(
    id INTEGER PRIMARY KEY, topic TEXT NOT NULL, game TEXT NOT NULL, cursor INTEGER NOT NULL,
    status TEXT NOT NULL, cue TEXT NOT NULL, plan TEXT NOT NULL, counter TEXT NOT NULL,
    evidence TEXT NOT NULL, next_test TEXT NOT NULL, question TEXT NOT NULL, created TEXT NOT NULL,
    FOREIGN KEY(game,cursor) REFERENCES positions(game,cursor));
CREATE TABLE IF NOT EXISTS seats(
    game TEXT NOT NULL REFERENCES games(name), seat TEXT NOT NULL,
    controller TEXT NOT NULL, brief TEXT NOT NULL, PRIMARY KEY(game,seat));
CREATE TABLE IF NOT EXISTS reviews(game TEXT PRIMARY KEY REFERENCES games(name));
CREATE TABLE IF NOT EXISTS baselines(
    game TEXT PRIMARY KEY REFERENCES games(name), version TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS worker_health(
    id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL, retry_at REAL NOT NULL,
    detail TEXT NOT NULL, updated TEXT NOT NULL);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def connect(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def position(db, game, cursor=None):
    if cursor is None:
        row = db.execute(
            "SELECT frame FROM positions WHERE game=? ORDER BY cursor DESC LIMIT 1", (game,)
        ).fetchone()
    else:
        row = db.execute("SELECT frame FROM positions WHERE game=? AND cursor=?", (game, cursor)).fetchone()
    if row is None:
        raise ValueError(f"Unknown game or decision boundary: {game} at {cursor}")
    return json.loads(row["frame"])


def put_position(db, game, entries, frame):
    db.execute("INSERT INTO positions VALUES(?,?,?,?,?)",
               (game, frame["cursor"], json.dumps(entries), json.dumps(frame), now()))


def new_game(db, ref, name, players, seed=None, options=None, prefix=None):
    seed = secrets.randbits(63) if seed is None else seed
    ref.loaded = None
    if prefix is None:
        created = ref.call(dict(op="create", players=players, seed=seed, options=options or {}))
        header, entries, frame = created["header"], created["entries"], created["frame"]
    else:
        header, entries = prefix
        # Seat names are not needed to study a historical position.
        header = {**header, "players": [{"id": p["id"], "name": p["id"]} for p in header["players"]]}
        frame = ref.call(dict(op="restore", seed=seed, header=header, entries=entries))
    with transaction(db):
        db.execute("INSERT INTO games VALUES(?,?,?,?,?,?)",
                   (name, json.dumps(header), seed, None, frame["cursor"], now()))
        put_position(db, name, entries, frame)
    ref.loaded = name, frame["cursor"]
    return frame


def copy_prefix(db, source, cursor, name):
    frame = position(db, source, cursor)
    db.execute("""INSERT INTO games SELECT ?,header,seed,name,?,? FROM games WHERE name=?""",
               (name, cursor, now(), source))
    db.execute("""INSERT INTO positions SELECT ?,cursor,delta,frame,created FROM positions
                  WHERE game=? AND cursor<=?""", (name, source, cursor))
    db.execute("""INSERT INTO moves SELECT ?,cursor,seat,command,plan,controller,created
                  FROM moves WHERE game=? AND cursor<?""", (name, source, cursor))
    db.execute("INSERT INTO seats SELECT ?,seat,controller,brief FROM seats WHERE game=?", (name, source))
    db.execute("INSERT INTO baselines SELECT ?,version,sha256 FROM baselines WHERE game=?", (name, source))
    return frame


def fork(db, source, cursor, name):
    with transaction(db):
        return copy_prefix(db, source, cursor, name)


def pending(db, game, cursor):
    return {r["seat"]: r["command"] for r in db.execute(
        "SELECT seat,command FROM moves WHERE game=? AND cursor=?", (game, cursor)
    )}


def seat_packet(db, ref, game, seat, full=False):
    frame = position(db, game)
    cursor = frame["cursor"]
    if seat in pending(db, game, cursor):
        raise ValueError("This seat has already answered this sealed decision")
    ref.load(db, game, cursor)
    packet = ref.call(dict(op="view", seat=seat, full=full))
    previous = db.execute("""SELECT plan FROM moves WHERE game=? AND seat=? AND cursor<?
                             ORDER BY cursor DESC LIMIT 1""", (game, seat, cursor)).fetchone()
    packet["ownPlan"] = previous["plan"] if previous else ""
    return packet


def move(db, ref, game, cursor, seat, command, plan, controller):
    if not isinstance(command, str) or not command.strip() or not isinstance(plan, str):
        raise ValueError("A move requires a text command and a text plan")
    with transaction(db):
        frame = position(db, game)
        prior = db.execute("SELECT command,plan,controller FROM moves WHERE game=? AND cursor=? AND seat=?",
                           (game, cursor, seat)).fetchone()
        if prior and tuple(prior) == (command, plan, controller):
            return frame
        if prior or frame["cursor"] != cursor:
            raise ValueError("Stale decision or conflicting submission; read the current position")
        answers = pending(db, game, cursor)
        answers[seat] = command
        ref.load(db, game, cursor)
        # If the commit fails after the referee advanced, the next request restores the durable prefix.
        ref.loaded = None
        result = ref.call(dict(op="submit", commands=answers))
        stamp = now()
        db.execute("INSERT INTO moves VALUES(?,?,?,?,?,?,?)",
                   (game, cursor, seat, command, plan, controller, stamp))
        if result["entries"]:
            put_position(db, game, result["entries"], result["frame"])
    ref.loaded = game, result["frame"]["cursor"]
    return result["frame"]


def note(db, game, cursor, topic, status, cue, plan, counter, evidence, next_test, question=""):
    if status not in {"hypothesis", "mixed", "supported", "refuted"}:
        raise ValueError("A lesson needs a recognized evidence status")
    if not all(isinstance(s, str) and s.strip() for s in (topic, cue, plan, counter, evidence, next_test)):
        raise ValueError("A lesson needs a topic, cue, plan, counter, evidence and next test")
    position(db, game, cursor)
    db.execute("""INSERT INTO lessons(topic,game,cursor,status,cue,plan,counter,evidence,next_test,
                  question,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
               (topic, game, cursor, status, cue, plan, counter, evidence, next_test, question, now()))
