"""Play and review bounded pieces of a persistent research campaign."""
from contextlib import closing
import fcntl
import json
import re
import subprocess
import time

from . import players, store
from .referee import ROOT, JsonPipe, Referee

SOL = "gpt-6.2-sol"
ASTRA = "gpt-6.2-astra"
HARD = "released-hard"
TABLE_SIZES = (4, 5, 3, 6)

BRIEFS = (
    "Seek profitable commodity plays across turns. Predict who else the payout would finance.",
    "Look for a counter to a rival building a market concentration. Pursue your own win.",
    "Consider whether spending for another card changes who controls the final turn.",
    "Develop an independent route to victory. Change strategy when the board warrants it.",
)


def table_configuration(number):
    cycle, slot = divmod(number - 1, len(TABLE_SIZES))
    # Each size sees all four map/deal combinations in four successive visits.
    options = {
        "map": ("standard", "european")[(slot // 2 + cycle) % 2],
        "draw-three-keep-two": ("enabled", "disabled")[(slot + cycle // 2) % 2],
    }
    return TABLE_SIZES[slot], options


def roster(db, game):
    existing = db.execute("SELECT * FROM seats WHERE game=? ORDER BY seat", (game,)).fetchall()
    if existing:
        return {row["seat"]: (row["controller"], row["brief"]) for row in existing}
    name = re.fullmatch(r"table-(\d+)", game)
    number = int(name.group(1)) if name else 1
    header = json.loads(db.execute("SELECT header FROM games WHERE name=?", (game,)).fetchone()[0])
    seats = [p["id"] for p in header["players"]]
    cycle, slot = divmod(number - 1, len(TABLE_SIZES))
    first = (cycle + slot) % len(seats)
    second = (first + len(seats) // 2) % len(seats)
    assignments = {}
    for i, seat in enumerate(seats):
        if i == second:
            model = ASTRA
        elif i == first or len(seats) == 3:
            model = SOL
        else:
            model = HARD
        assignments[seat] = (model, BRIEFS[(i + cycle + slot) % len(BRIEFS)])
    with store.transaction(db):
        db.executemany("INSERT OR IGNORE INTO seats VALUES(?,?,?,?)",
                       [(game, seat, *settings) for seat, settings in assignments.items()])
    return assignments


def independent_lessons(db, game):
    # A rematch cannot borrow knowledge of the deal's original future, even indirectly.
    rows = db.execute("""WITH RECURSIVE families(game,root) AS (
                             SELECT name,name FROM games WHERE parent IS NULL UNION ALL
                             SELECT g.name,f.root FROM games g JOIN families f ON f.game=g.parent),
                         revisions AS (
                             SELECT l.*,ROW_NUMBER() OVER (PARTITION BY l.topic ORDER BY l.id DESC) AS revision
                             FROM lessons l JOIN families f ON f.game=l.game
                             WHERE f.root<>(SELECT root FROM families WHERE game=?)
                             AND EXISTS (SELECT 1 FROM positions p WHERE p.game=l.game
                                         AND json_extract(p.frame,'$.stage')='FINISHED'))
                         SELECT topic,cue,plan,counter,status FROM revisions WHERE revision=1
                         ORDER BY id DESC LIMIT 6""", (game,))
    return [dict(row) for row in rows]


def play_seat(db, ref, hard, game):
    frame = store.position(db, game)
    answered = store.pending(db, game, frame["cursor"])
    seat = next(s for s in frame["actors"] if s not in answered)
    model, brief = roster(db, game)[seat]
    ref.load(db, game, frame["cursor"])
    if model == HARD:
        pin = db.execute("SELECT version,sha256 FROM baselines WHERE game=?", (game,)).fetchone()
        request = dict(op="hard", seat=seat)
        if pin:
            request["version"] = pin["version"]
        job = ref.call(request)
        answer = hard.call(job)
        if pin and (job["policyVersion"], answer["sha256"]) != tuple(pin):
            raise ValueError("The selected Hard checkpoint differs from this game's recorded baseline")
        db.execute("INSERT OR IGNORE INTO baselines VALUES(?,?,?)", (game, job["policyVersion"], answer["sha256"]))
        return store.move(db, ref, game, frame["cursor"], seat, answer["command"], "", HARD)
    packet = store.seat_packet(db, ref, game, seat)
    lessons = independent_lessons(db, game)
    correction = None
    for _ in range(3):
        answer = players.choose(model, packet, brief, lessons, correction)
        try:
            return store.move(db, ref, game, frame["cursor"], seat, answer["command"], answer["plan"], model)
        except ValueError as error:
            if store.position(db, game)["cursor"] != frame["cursor"] or seat in store.pending(db, game, frame["cursor"]):
                raise
            correction = {"attempt": answer["command"], "referee": str(error)}
    raise ValueError(f"{model} needs a fresh decision after three rejected commands at {game}/{frame['cursor']}")


def compare_rematch(db, game, parent, cursor, evidence):
    hypothesis = db.execute("""SELECT topic,cue,plan,counter FROM lessons WHERE game=? AND cursor=?
                               AND created<=(SELECT created FROM games WHERE name=?)
                               ORDER BY id DESC LIMIT 1""", (parent, cursor, game)).fetchone()
    if hypothesis is None:
        raise ValueError(f"Rematch {game} requires its original hypothesis at {parent}/{cursor}")
    choices = db.execute("""SELECT game,seat,command FROM moves WHERE game IN (?,?) AND cursor=?
                            ORDER BY game,seat""", (game, parent, cursor))
    evidence.update(originalGame=parent, rematchGame=game, forkCursor=cursor,
                    originalHypothesis=dict(hypothesis), originalResult=store.position(db, parent),
                    choicesAtFork=[dict(choice) for choice in choices])
    fields = ("status", "cue", "plan", "counter", "evidence", "next_test", "question")
    result = players.infer(ASTRA, players.COMPARE, evidence, fields)
    with store.transaction(db):
        if db.execute("SELECT 1 FROM reviews WHERE game=?", (game,)).fetchone():
            return
        store.note(db, game, cursor, hypothesis["topic"], result["status"], result["cue"],
                   result["plan"], result["counter"], result["evidence"], result["next_test"],
                   result["question"])
        db.execute("INSERT INTO reviews VALUES(?)", (game,))


def review(db, game):
    start = db.execute("SELECT start_cursor,parent FROM games WHERE name=?", (game,)).fetchone()
    rows = db.execute("""SELECT cursor,seat,command,plan FROM moves
                         WHERE game=? AND cursor>=? AND controller<>? ORDER BY cursor,seat""",
                      (game, start["start_cursor"], HARD)).fetchall()
    if not rows:
        raise ValueError("A counterplay review requires at least one agent decision")
    # Sample the full timeline; the terminal position is included separately.
    sample = [dict(rows[i]) for i in sorted({i * (len(rows)-1) // 39 for i in range(40)})]
    evidence = {"decisions": sample, "result": store.position(db, game)}
    if start["parent"]:
        return compare_rematch(db, game, start["parent"], start["start_cursor"], evidence)
    fields = ("topic", "cursor", "seat", "cue", "plan", "counter", "evidence", "next_test", "question")
    result = players.infer(ASTRA, players.REVIEW, evidence, fields)
    cursor, seat = int(result["cursor"]), result["seat"]
    original = next((r for r in sample if r["cursor"] == cursor and r["seat"] == seat), None)
    if original is None:
        raise ValueError("Postgame review must cite a sampled decision and its acting seat")
    with store.transaction(db):
        if db.execute("SELECT 1 FROM reviews WHERE game=?", (game,)).fetchone():
            return
        store.note(db, game, cursor, result["topic"], "hypothesis", result["cue"], result["plan"],
                   result["counter"], result["evidence"], result["next_test"], result["question"])
        branch = game + "-counter"
        store.copy_prefix(db, game, cursor, branch)
        # The critic saw the finish. Only the original seat's own action is passed to its rematch.
        brief = (f"At entry {cursor}, reconsider your original choice: " + original["command"]
                 + ". Try a credible alternative if you find one, then adapt to the table.")
        db.execute("UPDATE seats SET brief=? WHERE game=? AND seat=?", (brief, branch, seat))
        db.execute("INSERT INTO reviews VALUES(?)", (game,))


def tick(db, ref, hard):
    games = db.execute("""SELECT g.name,g.parent FROM games g LEFT JOIN reviews r ON r.game=g.name
                          WHERE g.name GLOB 'table-[0-9]*' AND r.game IS NULL ORDER BY g.created""").fetchall()
    if not games:
        number = 1 + db.execute("SELECT COUNT(*) FROM games WHERE parent IS NULL AND name GLOB 'table-[0-9]*'").fetchone()[0]
        game = f"table-{number:03}"
        count, options = table_configuration(number)
        return game, store.new_game(db, ref, game, count, options=options)
    game = games[0]["name"]
    frame = store.position(db, game)
    if frame["stage"] == "FINISHED":
        review(db, game)
        return game, frame
    return game, play_seat(db, ref, hard, game)


def work(path, steps):
    from . import paired_bridge
    if paired_bridge.work(path):
        return
    # A second scheduler run can safely yield while one process is waiting for a model.
    lock = path.with_suffix(path.suffix + ".worker.lock")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with closing(store.connect(path)) as db, closing(Referee()) as ref, closing(
            JsonPipe(["node", str(ROOT / "scripts/strategy_lab/hard.mjs")])
        ) as hard:
            health = db.execute("SELECT failures,retry_at FROM worker_health WHERE id=1").fetchone()
            if health and health["retry_at"] > time.time():
                return
            for _ in range(steps):
                try:
                    game, frame = tick(db, ref, hard)
                except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
                    failures = (health["failures"] if health else 0) + 1
                    delay = min(3600, 120 * 2 ** min(failures - 1, 5))
                    detail = str(error)[-1000:]
                    db.execute("INSERT OR REPLACE INTO worker_health VALUES(1,?,?,?,?)",
                               (failures, time.time() + delay, detail, store.now()))
                    raise
                if health:
                    db.execute("DELETE FROM worker_health WHERE id=1")
                    health = None
                print(f"{store.now()} {game} {frame['stage']} entry {frame['cursor']}", flush=True)
