"""Single-setup strategy discovery, independent replication and replay of human decisions."""
import argparse
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ongoing"))
import runtime

SETUP = dict(count=4, map="european", deckModification=True, initialCard="commodity-only",
             immediateMasterArtDiscard=True, drawThree=False, rebuiltMarkerBonus="exclude")
OPTIONS = {"map": "european", "deck-modification": "enabled", "initial-card": "commodity-only",
           "immediate-master-art-discard": "enabled", "draw-three-keep-two": "disabled"}
ROSTER = ("CAPITAL", "OPENING_ORDER", "BLACK_DEATH", "COMMODITY", "LEADER")
BANK = {"discovery": 48, "replication": 160}


def dump(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def save(path, value):
    path.write_text(dump(value) + "\n")


def read(path):
    return json.loads(path.read_text())


def matching(game):
    options = {"draw-three-keep-two": "disabled"}
    for line in game["entries"]:
        if ": start" in line:
            break
        if ": set-option " in line:
            name, value = line.split(": set-option ", 1)[1].split(" ", 1)
            options[name] = value
    players = game["header"]["players"]
    humans = [p["id"] for p in players if not p["name"].startswith("Automated ")]
    if len(players) == 4 and options == OPTIONS and humans:
        # No names, archives, memberships, links or obsolete branches in research inputs.
        header = dict(game["header"], players=[dict(id=p["id"], name=p["id"]) for p in players])
        return dict(header=header, entries=game["entries"], humans=humans)


def ledger(home):
    """The caller owns the connection. Its transaction context alone does not close it."""
    db = sqlite3.connect(home / "results.sqlite3", timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS results (
          strategy TEXT, phase TEXT, rival TEXT, idx INTEGER, seed INTEGER, seat INTEGER,
          receipt TEXT NOT NULL, finished REAL, PRIMARY KEY(strategy, phase, rival, idx));
        CREATE TABLE IF NOT EXISTS decisions (
          strategy TEXT, phase TEXT, result TEXT NOT NULL, finished REAL, PRIMARY KEY(strategy, phase));
        CREATE TABLE IF NOT EXISTS playtests (
          id INTEGER PRIMARY KEY, participant TEXT, strategy TEXT, arm TEXT, seat INTEGER, seed INTEGER,
          receipt TEXT, finished REAL);
    """)
    return db


def previous_series(path):
    cfg = read(path / "study.json")
    verify(path, cfg)
    with closing(ledger(path)) as db, db:
        if next_bank(db, path, cfg) is not None:
            raise ValueError("Finish the active series before carrying its opponents forward")
        retained = [s for s in cfg["strategies"] if (outcome(db, s, "replication") or {}).get("passed")]
    return cfg, [*cfg.get("opponents", []), *retained]


def source_title(path):
    doc = re.search(r"/\*\*\s*(.*?)\s*\*/", path.read_text(), re.S)
    return " ".join(doc[1].split()) if doc else path.stem


def init(home, args):
    if home.exists():
        raise ValueError("A new campaign requires its own unused run directory")
    pack, _ = runtime.manifest(args.paired.resolve(), args.release)
    verified = read(args.paired / "release-handoffs" / args.release / "registered.json")
    if verified["revision"] != args.release or verified["status"] != "live":
        raise ValueError("Select the verified deployed benchmark")
    route = read(pack / "setups.json")[runtime.setup_key(SETUP)]
    games = {}
    for game in (read(args.export)["games"] if args.export else []):
        projected = matching(game)
        if projected:
            key = hashlib.sha256(game["id"].encode()).hexdigest()
            if key in games:
                raise ValueError("Duplicate game in export")
            games[key] = projected
    predecessor = args.previous.resolve() if args.previous else None
    ancestors, opponents, seen = [], [], set()
    if predecessor:
        previous, opponents = previous_series(predecessor)
        if previous["runtime"] != pack.name or previous["release"] != args.release:
            raise ValueError("A successor league must use the same frozen benchmark")
        ancestors = [*previous.get("ancestors", []), str(predecessor)]
        for ancestor in ancestors:
            seen.update(Path(k).stem for k in read(Path(ancestor) / "study.json")["inputs"])
        for key, digest in previous["inputs"].items():
            path = predecessor / key
            if runtime.sha256(path) != digest:
                raise ValueError("The predecessor replay has changed")
            games.setdefault(path.stem, read(path))
    if len(games) < 3:
        raise ValueError("The study needs distinct development and held-out games")
    fresh = sorted(set(games) - seen)
    held = set(fresh[:min(len(fresh), max(1, len(games) // 3))])
    strategies = [p.stem for p in args.challenger] if args.challenger else list(ROSTER)
    if predecessor and not args.challenger:
        raise ValueError("Specify the next new mechanism with --challenger")
    if (len(set(strategies)) != len(strategies) or (set(strategies) & set(opponents)) or
            any(not re.fullmatch(r"Challenger[A-Za-z0-9]+", p.stem) for p in args.challenger)):
        raise ValueError("Use a distinct ChallengerName.java for each new mechanism")
    keys = sorted(games)
    # Previously reserved games stay out of development even across later series.
    reserved = {Path(f).stem for a in ancestors for f in read(Path(a) / "study.json")["inputs"]
                if f.startswith("held-out/")}
    if predecessor:
        with closing(ledger(predecessor)) as previous_db, previous_db:
            opened = previous_db.execute("SELECT 1 FROM results WHERE phase='held-out' LIMIT 1").fetchone()
        if not opened:
            held.update(Path(f).stem for f in previous["inputs"] if f.startswith("held-out/"))
    keys = [k for k in keys if k not in reserved or k in held]
    if not set(keys) - held:
        raise ValueError("Supply at least one development game outside the reserved set")
    home.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home.parent) as temp:
        stage = Path(temp) / "campaign"
        stage.mkdir()
        for directory in ("classes", "development", "held-out"):
            (stage / directory).mkdir()
        for key in keys:
            save(stage / ("held-out" if key in held else "development") / (key + ".json"), games[key])
        jdk = Path(read(args.paired / "handoff.json")["jdk"])
        classes = stage / "classes"
        if predecessor:
            for opponent in opponents:
                if opponent.startswith("Challenger"):
                    for file in (predecessor / "classes").glob(opponent + "*.class"):
                        if file.stem == opponent or file.stem.startswith(opponent + "$"):
                            shutil.copy2(file, classes / file.name)
        sources = [HERE.parent / "arena/CampaignArena.java", *sorted(HERE.glob("*.java")), *args.challenger]
        subprocess.run([jdk / "bin/javac", "--release", "21", "-cp", f"{pack}/classes:{pack}/lib/*",
                        "-d", stage / "classes", *sources], check=True)
        if predecessor:
            for name, digest in previous["binary"].items():
                if name.startswith("HumanStrategy") or any(name.split("$")[0].split(".")[0] == s for s in opponents):
                    if runtime.sha256(classes / name) != digest:
                        raise ValueError("Retained opponent behavior must stay frozen: " + name)
        cfg = dict(setup=SETUP, release=args.release, pack=str(pack), runtime=pack.name,
                   version=route["version"], market=route["market"], jdk=str(jdk),
                   salt=secrets.token_hex(16), strategies=strategies, opponents=opponents, ancestors=ancestors, bank=BANK, lanes=args.lanes,
                   ideas={p.stem: source_title(p) for p in args.challenger},
                   development=len(keys)-len(held), heldOut=len(held), exportDigest=runtime.sha256(args.export) if args.export else previous["exportDigest"],
                   assets=route["asset"], binary={p.name:runtime.sha256(p) for p in (stage/"classes").iterdir()},
                   inputs={str(p.relative_to(stage)):runtime.sha256(p) for p in stage.glob("*/*.json")})
        save(stage / "study.json", cfg)
        ledger(stage).close()
        stage.rename(home)


def command(home, cfg, frozen=False):
    pack = Path(cfg["pack"])
    classes = f"{pack}/classes:{pack}/lib/*"
    if not frozen:
        classes = f"{home}/classes:{classes}"
    return [str(Path(cfg["jdk"]) / "bin/java"), "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx640m",
            "-cp", classes, "CampaignArena" if frozen else "HumanArena", str(pack / "assets")]


def run_game(home, cfg, request, frozen=False):
    raw = subprocess.check_output(command(home, cfg, frozen), input=dump(request)+"\n", text=True, timeout=480)
    return json.loads(raw)


def request(cfg, strategy, seed, seat, **extra):
    return dict(game=dict(cfg["setup"], seat=seat, seed=seed), version=cfg["version"],
                market=cfg["market"], strategy=strategy, **extra)


def seed_for(cfg, *parts):
    data = dump([cfg["salt"], *parts]).encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big") >> 1


def inspect_pair(receipt):
    control, candidate = receipt["control"], receipt["candidate"]
    if control["initialDealDigest"] != candidate["initialDealDigest"]:
        raise ValueError("The challenger and control received different deals")
    if not receipt["first"] and any(control[k] != candidate[k] for k in ("commandDigest", "discussionDigest")):
        raise ValueError("Arms diverged without a focal intervention")
    return candidate["winShare"] - control["winShare"]


def parity(home, cfg):
    req = request(cfg, "HARD", 45983, 1, mode="pair", rival="HARD")
    result = run_game(home, cfg, req)
    inspect_pair(result)
    original = run_game(home, cfg, dict(req["game"], adopters=list(range(4)) if cfg["market"] else []), True)
    for field in ("initialDealDigest", "commandDigest", "discussionDigest", "scores", "winShare"):
        if original[field] != result["control"][field]:
            raise ValueError("Frozen benchmark parity failed for " + field)
    save(home / "parity.json", dict(digest=original["commandDigest"], release=cfg["release"], runtime=cfg["runtime"]))


def verify(home, cfg):
    if cfg["setup"] != SETUP or not (home / "parity.json").exists():
        raise ValueError("The campaign requires the verified four-seat benchmark")
    if any(runtime.sha256(home / "classes" / name) != digest for name, digest in cfg["binary"].items()):
        raise ValueError("Campaign classes changed; start a distinct study")
    if runtime.sha256(Path(cfg["pack"]) / "manifest.json") != cfg["runtime"]:
        raise ValueError("The benchmark identity has changed")


def outcome(db, strategy, phase):
    row = db.execute("SELECT result FROM decisions WHERE strategy=? AND phase=?", (strategy, phase)).fetchone()
    return json.loads(row[0]) if row else None


def summarize(rows, phase):
    groups = {}
    for rival, raw in rows:
        receipt = json.loads(raw)
        groups.setdefault(rival, []).append(inspect_pair(receipt))
    stats = {}
    for rival, values in groups.items():
        mean = statistics.mean(values)
        error = statistics.stdev(values) / len(values)**0.5
        stats[rival] = dict(pairs=len(values), gain=mean, lower95=mean - 1.645 * error)
    passed = all(row["gain"] > 0 for row in stats.values())
    if phase == "replication":
        passed = passed and all(row["lower95"] > 0 for row in stats.values())
    return dict(passed=bool(stats) and passed, matchups=stats)


def close_phase(db, strategy, phase, result):
    with db:
        db.execute("INSERT INTO decisions VALUES(?,?,?,?)", (strategy, phase, dump(result), time.time()))


def next_bank(db, home, cfg):
    inherited = cfg.get("opponents", [])
    pool = []
    for strategy in cfg["strategies"]:
        if outcome(db, strategy, "invalid"):
            continue
        rivals = ["HARD", strategy, *inherited, *pool]
        for phase in ("development", "discovery", "replication"):
            decision = outcome(db, strategy, phase)
            if decision is None:
                return strategy, phase, rivals
            if phase != "development" and not decision["passed"]:
                break
        else:
            pool.append(strategy)
    # Open the three final games only once, for the strongest independently replicated challenger.
    if pool and cfg.get("heldOut", 1):
        best = max(pool, key=lambda s: min(m["lower95"] for m in outcome(db, s, "replication")["matchups"].values()))
        if outcome(db, best, "held-out") is None:
            return best, "held-out", []
    return None


def replay_summary(rows):
    counts = dict(games=0, changed=0, humanChanged=0, humanMatchesHard=0, humanMatchesCandidate=0,
                  forks=0, better=0, worse=0)
    for _, raw in rows:
        result = json.loads(raw)
        counts["games"] += 1
        for key in ("changed", "humanChanged", "humanMatchesHard", "humanMatchesCandidate"):
            counts[key] += result[key]
        if "position" in result:
            pos = result["position"]
            forks = result["continuations"]
            delta = forks[pos["candidate"]]["winShare"] - forks[pos["hard"]]["winShare"]
            counts["forks"] += 1
            counts["better"] += int(delta > 0)
            counts["worse"] += int(delta < 0)
    return counts


def jobs(home, cfg, strategy, phase, rivals):
    if phase in ("development", "held-out"):
        for i, path in enumerate(sorted((home / phase).glob("*.json"))):
            if runtime.sha256(path) != cfg["inputs"][str(path.relative_to(home))]:
                raise ValueError("Frozen human game changed")
            seed = seed_for(cfg, strategy, phase, path.stem)
            yield path.stem, i, request(cfg, strategy, seed, 0, mode="replay", log=read(path))
    else:
        for i in range(cfg["bank"][phase]):
            for rival in rivals:
                seed = seed_for(cfg, strategy, phase, rival, i)
                yield rival, i, request(cfg, strategy, seed, i % 4, mode="pair", rival=rival)


def work(home, cfg, budget):
    verify(home, cfg)
    with (home / "worker.lock").open("a") as lock, closing(ledger(home)) as db, db:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while budget > 0:
            bank = next_bank(db, home, cfg)
            if bank is None:
                return
            strategy, phase, rivals = bank
            rows = db.execute("SELECT rival,idx,receipt FROM results WHERE strategy=? AND phase=?",
                              (strategy, phase)).fetchall()
            done = {(r, i) for r, i, _ in rows}
            planned = list(jobs(home, cfg, strategy, phase, rivals))
            pending = [(r, i, req) for r, i, req in planned if (r, i) not in done]
            if not pending:
                receipts = [(r, raw) for r, _, raw in rows]
                result = (replay_summary(receipts) if phase in ("development", "held-out")
                          else summarize(receipts, phase))
                close_phase(db, strategy, phase, result)
                continue
            # Keep a JVM warm on each CPU. Every lane draws its next deal as soon as it finishes.
            from paired_compute import MissingReceipt, run_pairs
            batch = pending[:budget]
            def valid(receipt, req):
                if req["mode"] == "pair":
                    inspect_pair(receipt)
                return isinstance(receipt, dict)
            def record(index, req, receipt):
                r, i, _ = batch[index]
                with db:
                    db.execute("INSERT INTO results VALUES(?,?,?,?,?,?,?,?)",
                               (strategy, phase, r, i, req["game"]["seed"], req["game"]["seat"],
                                dump(receipt), time.time()))
            local_limit = cfg["lanes"]
            if (home / "capacity.json").is_file():
                local_limit = read(home / "capacity.json")["local"]
            lanes = min(local_limit, os.cpu_count() or local_limit)
            pool = {"remote_workers": 0}
            if phase in BANK and (home / "remote.json").is_file():
                pool = read(home / "remote.json")
                if (home.parent / "exploration/scouts-complete").is_file():
                    pool = dict(pool, remote_workers=10)
            with (home / "compute.jsonl").open("ab") as trace:
                try:
                    run_pairs(command(home, cfg), [(j, req) for j, (_, _, req) in enumerate(batch)],
                              lanes, pool, trace, valid, record)
                except MissingReceipt as failure:
                    req = failure.request
                    replay = subprocess.run(command(home, cfg), input=dump(req)+"\n", text=True,
                                            capture_output=True, timeout=480)
                    if not replay.returncode or f"{strategy}.apply(" not in replay.stderr:
                        raise
                    close_phase(db, strategy, "invalid",
                                dict(seed=req["game"]["seed"], phase=phase, diagnostic=replay.stderr[-4000:]))
                    continue
            budget -= len(batch)


def report(home, cfg, before, details=False):
    if not details:
        from summary import snapshot
        print(snapshot(home, cfg, before))
        return
    with closing(ledger(home)) as db, db:
        counts = db.execute("SELECT strategy,phase,count(*) FROM results WHERE finished<=? GROUP BY strategy,phase",
                            (before,)).fetchall()
        print(f"Four-player European strategy campaign against Hard {cfg['release'][:8]}. "
              f"{cfg['development']} development games and {cfg['heldOut']} reserved human games.")
        for strategy, phase, count in counts:
            print(f"{strategy.lower().replace('_',' ')} · {phase} · {count} "
                  + ("game replays" if phase in ("development", "held-out") else "matched pairs"))
        for strategy, phase, raw in db.execute("SELECT strategy,phase,result FROM decisions WHERE finished<=? ORDER BY finished",
                                                (before,)):
            print(strategy, phase, json.dumps(json.loads(raw), sort_keys=True))
        completed = db.execute("SELECT arm,count(*),avg(json_extract(receipt,'$.winShare')) FROM playtests "
                               "WHERE finished<=? GROUP BY arm", (before,)).fetchall()
        if completed:
            for arm, games, human_share in completed:
                print(f"Fresh games against {arm}: {games}, human first-place share {human_share:.1%}.")
        else:
            print("Fresh human games completed: 0.")
        pending = db.execute("SELECT count(*) FROM playtests WHERE receipt IS NULL").fetchone()[0]
        if pending:
            print(f"Human starts without terminal results: {pending}.")
        if next_bank(db, home, cfg) is None:
            print("Initial strategy series closed. Review replay examples and the opponent pool before a new series.")


def playtest(home, cfg, participant):
    verify(home, cfg)
    with closing(ledger(home)) as db, db:
        finalists = [s for s in cfg["strategies"] if outcome(db, s, "held-out") is not None]
        if not finalists:
            raise ValueError("Fresh playtests open after independent replication and held-out review")
        strategy = finalists[0]
        review = outcome(db, strategy, "held-out")
        if (not review["forks"] or review["worse"] > review["better"] or
                (review["better"] == review["worse"] and review["humanMatchesCandidate"] <= review["humanMatchesHard"])):
            raise ValueError("The held-out review does not support fresh human testing")
        db.execute("BEGIN IMMEDIATE")
        past = db.execute("SELECT arm,seat,receipt FROM playtests WHERE participant=? ORDER BY id",
                          (participant,)).fetchall()
        # Allocate the opposite arm in the second game of each pair; keep the human seat fixed.
        arms = ["HARD", strategy]
        arm = secrets.choice(arms) if len(past) % 2 == 0 else next(a for a in arms if a != past[-1][0])
        seat = (len(past) // 2) % 4
        seed = secrets.randbits(63)
        idx = db.execute("INSERT INTO playtests(participant,strategy,arm,seat,seed) VALUES(?,?,?,?,?)",
                         (participant,strategy,arm,seat,seed)).lastrowid
        db.commit()
        req = request(cfg, arm, seed, seat, mode="human")
        with subprocess.Popen(command(home, cfg), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as arena:
            try:
                arena.stdin.write(dump(req)+"\n")
                arena.stdin.flush()
                while True:
                    frame = json.loads(arena.stdout.readline())
                    if "choices" not in frame:
                        break
                    print(json.dumps(frame["view"], indent=2))
                    print("\n".join(frame["choices"]))
                    choice = input("Command > ")
                    while choice not in frame["choices"]:
                        choice = input("Choose an offered command > ")
                    arena.stdin.write(choice+"\n")
                    arena.stdin.flush()
                print("Final scores", frame["scores"])
                db.execute("UPDATE playtests SET receipt=?,finished=? WHERE id=?", (dump(frame),time.time(),idx))
            finally:
                arena.stdin.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    prepare = sub.add_parser("init")
    prepare.add_argument("--paired", required=True, type=Path)
    prepare.add_argument("--release", required=True)
    prepare.add_argument("--previous", type=Path, help="A closed predecessor study")
    prepare.add_argument("--challenger", type=Path, action="append", default=[])
    prepare.add_argument("--export", type=Path)
    prepare.add_argument("--lanes", type=int, choices=range(1, 17), default=3)
    sub.add_parser("parity")
    tick = sub.add_parser("work")
    tick.add_argument("--pairs", type=int, default=12)
    show = sub.add_parser("report")
    show.add_argument("--before", type=float, default=float("inf"))
    show.add_argument("--prose", action="store_true")
    show.add_argument("--details", action="store_true")
    human = sub.add_parser("playtest")
    human.add_argument("--participant", required=True, help="Pseudonymous participant code")
    args = parser.parse_args()
    home = args.home.resolve()
    if args.action == "init":
        init(home, args)
        return
    cfg = read(home / "study.json")
    if args.action == "work":
        work(home, cfg, args.pairs)
    elif args.action == "parity":
        parity(home, cfg)
    elif args.action == "playtest":
        playtest(home, cfg, args.participant)
    else:
        report(home, cfg, args.before, args.details)


if __name__ == "__main__":
    main()
