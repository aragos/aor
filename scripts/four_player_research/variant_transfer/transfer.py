"""Prepare, resume, and report the predeclared setup-variant transfer experiment."""
import argparse
import asyncio
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
from statistics import NormalDist, mean, variance
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
CHECKOUT = HERE.parents[2]
DEFAULT_RUN = HERE.parents[4] / "four-player-plan-20261206"
sys.path.insert(0, str(RESEARCH))
from campaign import Arena, artifact_hashes, get, save

ARMS = ("00", "10", "01", "11")
TIERS = (2, 4, 8, 16)
NORM = NormalDist()
SOURCE = RESEARCH / "FourPlayerArena.java"
VARIANTS = ("deckModification", "initialCard", "immediateMasterArtDiscard")
DEADLINE = 1796653663  # 2026-12-07 14:27:43 UTC

def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)

def write_json(path, value):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temp.replace(path)

def rewrite(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Frozen arena source lacks unambiguous patch site {old}")
    return text.replace(old, new)

def environment(root):
    context = json.loads((root / "run-context.json").read_text())
    env = context["process"]["EnvironmentVariables"]
    with contextlib.closing(read_only(root / "factorial/campaign.sqlite3")) as db:
        frozen = get(db, "frozen")
    runtime = [Path(env[k]).resolve() for k in ("AOR_ARENA_CLASSES", "AOR_SERVER_LIB")]
    model = CHECKOUT / "web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
    if frozen["deadline"] != DEADLINE:
        raise ValueError(f"Unexpected main deadline {frozen['deadline']}")
    for path, digest in artifact_hashes([SOURCE, model, RESEARCH/"campaign.py", RESEARCH/"analysis.py", *runtime]).items():
        if frozen["inputs"].get(path) != digest:
            raise ValueError(f"Artifact differs from frozen main experiment: {path}")
    for path in frozen["inputs"]:
        if any(Path(path).is_relative_to(p) for p in runtime) and not Path(path).exists():
            raise ValueError(f"Frozen runtime member is missing: {path}")
    classes, lib = runtime
    java = Path(env["AOR_JDK"]) / "bin/java"
    javac = java.with_name("javac")
    classpath = str(classes) + os.pathsep + str(lib / "*")
    cmd = [str(java), "-Xms48m", "-Xmx640m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-cp"]
    return frozen, model, javac, classpath, cmd

def overlay():
    baseline = SOURCE.read_text()
    if baseline.count("FourPlayerArena") != 3:
        raise ValueError("Unexpected arena class declaration or use count")
    text = baseline.replace("FourPlayerArena", "VariantArena")
    text = rewrite(text, "new RuleOptions(false, InitialCardRule.ANY, false, map, drawThree)",
        'new RuleOptions(flag(request, "deckModification"),\n'
        '            InitialCardRule.valueOf(request.required("initialCard").asText().toUpperCase(Locale.ROOT).replace(\'-\', \'_\')),\n'
        '            flag(request, "immediateMasterArtDiscard"), map, drawThree)')
    return rewrite(text, 'result.put("drawThree", drawThree);', '''result.put("drawThree", drawThree);
        var actualOptions = history.state.getRules();
        result.put("deckModification", actualOptions.getDeckModification());
        result.put("initialCard", actualOptions.getInitialCard().getCommandValue());
        result.put("immediateMasterArtDiscard", actualOptions.getImmediateMasterArtDiscard());''')

def run_one(cmd, req):
    done = subprocess.run(cmd, input=json.dumps(req) + "\n", text=True,
                          stdout=subprocess.PIPE, check=True, timeout=150)
    return json.loads(done.stdout)

def preflight(root, output):
    out = output / "overlay"
    classes = out / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    frozen, model, javac, classpath, java = environment(root)
    original_copy = out / "FourPlayerArena.java"
    original_copy.write_bytes(SOURCE.read_bytes())
    assert hashlib.sha256(original_copy.read_bytes()).hexdigest() == frozen["inputs"][str(SOURCE)]
    generated = out / "VariantArena.java"
    generated.write_text(overlay())
    subprocess.run([str(javac), "--release", "21", "-proc:none", "-cp", classpath, "-d", str(classes),
                    str(generated), str(HERE/"VariantInventory.java")], check=True)
    variant_cp = str(classes) + os.pathsep + classpath
    variant_cmd = java + [variant_cp, "VariantArena", str(model)]
    reference_cmd = java + [classpath, "FourPlayerArena", str(model)]
    inventory = []
    for line in subprocess.check_output(java + [variant_cp, "VariantInventory"], text=True).splitlines():
        map_name, draw, deck, initial, discard, supported = line.split(",")
        inventory.append(dict(map=map_name, drawThree=draw=="true", deckModification=deck=="true",
                              initialCard=initial, immediateMasterArtDiscard=discard=="true", supported=supported=="true"))
    checked = []
    # A release child process replay-verifies every terminal state in these three-variant fixtures.
    for idx, triple in enumerate([(False,"any",False), (True,"no-crusades",True), (False,"no-events",True),
                                  (True,"commodity-only",False)]):
        options = dict(zip(VARIANTS, triple))
        row = next(r for r in inventory if r["supported"] and
                   r["map"] == ("european" if idx%2 else "standard") and
                   r["drawThree"] == (idx%2 == 1) and all(r[k] == v for k,v in options.items()))
        req = dict(seed=161207501+idx, seat=idx, map=row["map"], drawThree=row["drawThree"], configuration="balanced",
                   roster="released", bids=True, follow=True, trace=True)
        result = run_one(variant_cmd, {**req, **options})
        if idx == 0:
            control = run_one(reference_cmd, req)
            if control != {k:v for k,v in result.items() if k not in VARIANTS}:
                raise ValueError("Default variant diverged from the original arena, including terminal replay")
        prefix = result["replay"][:5]
        state_options = {"deck-modification":options["deckModification"],"initial-card":options["initialCard"],
                         "immediate-master-art-discard":options["immediateMasterArtDiscard"],
                         "map":row["map"], "draw-three-keep-two":row["drawThree"]}
        expected = {"p1: set-option " + k + " " + (("enabled" if v else "disabled") if isinstance(v,bool) else v)
                    for k,v in state_options.items()}
        if set(prefix) != expected or not result["replayVerified"] or any(result[k]!=v for k,v in options.items()):
            raise ValueError(f"Replay option verification failed: {prefix}")
        checked.append({"seed":req["seed"], "replayPrefix":prefix, "commandDigest":result["commandDigest"],
                        "replayVerified":True, "defaultParity":idx==0})
    cells = []
    for i in ("any","no-crusades","no-events","commodity-only"):
        for d in (False, True):
            for m in (False, True):
                if (i,d,m) == ("any",False,False):
                    continue
                for row in inventory:
                    if row["supported"] and (row["initialCard"],row["deckModification"],row["immediateMasterArtDiscard"]) == (i,d,m):
                        for seat in range(4):
                            cells.append({**{k:v for k,v in row.items() if k!="supported"}, "seat":seat})
    assert len({json.dumps(c,sort_keys=True) for c in cells}) == len(cells)
    manifest = dict(command=variant_cmd, inventory=inventory, cells=cells, preflight=checked,
                    baseSha256=frozen["inputs"][str(SOURCE)], files=artifact_hashes(
                        [HERE/"transfer.py", HERE/"PROTOCOL.md", HERE/"VariantInventory.java", out]))
    write_json(output/"manifest.json",manifest)
    return manifest

def validate_manifest(root, output):
    frozen, model, _, cp, java = environment(root)
    m = json.loads((output/"manifest.json").read_text())
    out = output/"overlay"
    expected = artifact_hashes([out,HERE/"transfer.py",HERE/"PROTOCOL.md",HERE/"VariantInventory.java"])
    if expected != m["files"] or m["baseSha256"] != frozen["inputs"][str(SOURCE)]:
        raise ValueError("Preparation manifest no longer matches the source or executable")
    if m["command"] != java+[str(out/"classes")+os.pathsep+cp, "VariantArena", str(model)]:
        raise ValueError("Prepared command no longer matches the frozen runtime")
    return m

def request(cell, bank, idx, cfg, arm):
    base = idx if bank=="registered" else (1 << 35) + idx
    if not 0 <= idx < (1 << 35):
        raise ValueError("Variant seed index exceeds its allocated subrange")
    v = ((base + 0x122FE73) * 0x5DEECE66D) % (1 << 45)
    seed = (1 << 47) + (1 << 45) + (v ^ (v >> 19))
    return dict(**cell,seed=seed,configuration=cfg,roster="released",bids=arm[0]=="1",follow=arm[1]=="1")

def choose_plan(main, workers, n, now):
    cfg = get(main,"selected")
    if cfg not in ("guarded","balanced","bold") or not get(main,"finished"):
        raise ValueError("Main study has not finished with a selected configuration")
    frozen = get(main,"frozen")
    def rate(sql):
        rows, first, last = main.execute(sql).fetchone()
        return (rows-1)/(last-first) if rows and last>first else 0
    total = rate("SELECT count(*),min(completed),max(completed) FROM results")
    recent = rate("SELECT count(*),min(completed),max(completed) FROM (SELECT completed FROM results ORDER BY completed DESC LIMIT 4096)")
    effective = .75 * min(total,recent) * min(1, workers/frozen["workers"])
    seconds = max(0, DEADLINE-now-120)
    tier = max((t for t in TIERS if 4*t*n <= effective*seconds),default=0)
    return dict(configuration=cfg,workers=workers,tierBlocks=tier,dealsPerBlock=n,deadline=DEADLINE,
                at=now,totalGamesPerSecond=total,recentGamesPerSecond=recent,budgetGamesPerSecond=effective)

async def bank(db, output, manifest, plan, name, target):
    cells = manifest["cells"]
    present = set(db.execute("SELECT idx,arm FROM games WHERE bank=?", (name,)))
    jobs = ((idx, arm) for idx in range(target) for arm in ARMS if (idx, arm) not in present)
    with (output/"arena-stderr.log").open("ab") as log:
        async def worker():
            arena = Arena(manifest["command"],log)
            try:
                for idx, arm in jobs:
                    if time.time() >= plan["deadline"] - 10:
                        return
                    req = request(cells[idx % len(cells)],name,idx,plan["configuration"],arm)
                    for attempt in range(3):
                        try:
                            receipt = await arena.game(req)
                            break
                        except (OSError,RuntimeError,ValueError,asyncio.TimeoutError) as exc:
                            await arena.close()
                            print(f"Retrying variant {name}/{idx}/{arm}: {exc}",file=sys.stderr,flush=True)
                            if attempt==2:
                                raise
                    with db:
                        db.execute("INSERT INTO games VALUES(?,?,?,?,?)",
                                   (name,idx,arm,json.dumps(receipt,separators=(",",":")),time.time()))
            finally:
                await arena.close()
        tasks = [asyncio.create_task(worker()) for _ in range(plan["workers"])]
        try:
            await asyncio.wait_for(asyncio.gather(*tasks), max(0,plan["deadline"]-time.time()))
        except asyncio.TimeoutError:
            pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)

def summary(db, name, manifest, plan):
    cells = manifest["cells"]
    # Only a consecutive, balanced prefix is admissible; a slow game can leave holes at the deadline.
    limit = 0
    for idx, n in db.execute("SELECT idx,count(*) FROM games WHERE bank=? GROUP BY idx ORDER BY idx",(name,)):
        if idx!=limit or n!=4:
            break
        limit += 1
    blocks = limit // len(cells)
    n = blocks * len(cells)
    total = db.execute("SELECT count(*) FROM games WHERE bank=?", (name,)).fetchone()[0]
    result = dict(receipts=total,balancedBlocks=blocks,balancedDeals=n,excludedReceipts=total-4*n)
    if n==0 or (name=="registered" and blocks != plan["tierBlocks"]):
        return result
    wins = {a: [0.0]*n for a in ARMS}
    for idx,arm,raw in db.execute("SELECT idx,arm,result FROM games WHERE bank=? AND idx<?",(name,n)):
        req = request(cells[idx%len(cells)],name,idx,plan["configuration"],arm)
        r = json.loads(raw)
        if any(r.get(k)!=v for k,v in req.items()):
            raise ValueError(f"Variant receipt identity changed: {name}/{idx}/{arm}")
        wins[arm][idx] = r["winShare"]
    result["winShare"] = {arm:mean(values) for arm,values in wins.items()}
    result["contrasts"] = {}
    for arm in ARMS[1:]:
        paired = [100.0*(a-b) for a,b in zip(wins[arm],wins["00"])]
        samples = [paired[i::len(cells)] for i in range(len(cells))]
        cell_means = [mean(values) for values in samples]
        effect = mean(cell_means)
        stats = {"estimate_pp":effect}
        if name=="registered":
            se = math.sqrt(sum(variance(s)/len(s) for s in samples)) / len(samples)
            lower = effect - NORM.inv_cdf(1-.05/3)*se
            stats.update(se_pp=se, ci95_pp=[effect-NORM.inv_cdf(.975)*se,effect+NORM.inv_cdf(.975)*se],
                         family_lower_pp=lower, meets_practical_target=lower>0 and effect>=1)
        stats["byOption_pp"] = {
            k: {str(v):mean(x for x,cell in zip(cell_means,cells) if cell[k]==v)
                for v in sorted({cell[k] for cell in cells})}
            for k in (*VARIANTS,"drawThree","map","seat")}
        result["contrasts"][arm+"-00"] = stats
    return result

def ready(root):
    with contextlib.closing(read_only(root/"factorial/campaign.sqlite3")) as main:
        m = bool(get(main,"finished"))
    path = root/"robustness/robustness.sqlite3"
    r = False
    if path.is_file():
        with contextlib.closing(read_only(path)) as d:
            p = get(d,"plan")
            r = bool(get(d,"finished") or (p is not None and p["tier"]==0))
    return m and r

def run(root, output, workers):
    if not ready(root):
        raise RuntimeError("Variant scheduler requires completion or a recorded timing skip in the preceding studies")
    manifest = validate_manifest(root,output)
    with contextlib.closing(sqlite3.connect(output/"transfer.sqlite3")) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS games(bank TEXT,idx INTEGER,arm TEXT,result TEXT,completed REAL,
               PRIMARY KEY(bank,idx,arm));""")
        identity = dict(main=str(root), workers=workers, manifest=hashlib.sha256((output/"manifest.json").read_bytes()).hexdigest())
        if get(db,"identity") not in (None,identity):
            raise ValueError("Variant experiment identity changed on resume")
        if not get(db,"plan"):
            with contextlib.closing(read_only(root/"factorial/campaign.sqlite3")) as main:
                plan = choose_plan(main,workers,len(manifest["cells"]),time.time())
            with db:
                db.executemany("INSERT INTO meta VALUES(?,?)", [(k,json.dumps(v,sort_keys=True)) for k,v in
                                                             (("identity",identity),("plan",plan))])
        plan = get(db,"plan")
        if get(db,"finished"):
            return
        target = plan["tierBlocks"]*len(manifest["cells"])
        if time.time() < DEADLINE-10 and target:
            asyncio.run(bank(db,output,manifest,plan,"registered",target))
        registered = db.execute("SELECT count(*) FROM games WHERE bank='registered'").fetchone()[0]
        if time.time() < DEADLINE-10 and registered==4*target:
            asyncio.run(bank(db,output,manifest,plan,"descriptive",1<<35))
        report = {name:summary(db,name,manifest,plan) for name in ("registered","descriptive")}
        report.update(plan=plan,configuration=plan["configuration"],supportedCells=len(manifest["cells"]),
                      readyAt=time.time(),status="deadline" if time.time()>=DEADLINE-10 else "complete")
        write_json(output/"summary.json",report)
        save(db,"finished",True)

def inspect(output):
    m = json.loads((output/"manifest.json").read_text())
    status = dict(cells=len(m["cells"]),verifiedFixtures=len(m["preflight"]), modelCheck="frozen")
    if (output/"transfer.sqlite3").exists():
        with contextlib.closing(read_only(output/"transfer.sqlite3")) as db:
            status.update(plan=get(db,"plan"),finished=bool(get(db,"finished")),
                          receipts=dict(db.execute("SELECT bank,count(*) FROM games GROUP BY bank")))
    return status

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","run","status"))
    p.add_argument("--root",type=Path,default=DEFAULT_RUN,help="Directory containing run-context.json and the primary banks")
    p.add_argument("--output",type=Path,help="Defaults to ROOT/variant-transfer")
    p.add_argument("--workers",type=int,default=6)
    args=p.parse_args()
    if args.workers<1:
        p.error("worker count must be positive")
    root=args.root.resolve()
    output=(args.output or root/"variant-transfer").resolve()
    if args.action!="status":
        output.mkdir(parents=True,exist_ok=True)
        with (output/"writer.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if args.action=="run":
                run(root,output,args.workers)
            elif (output/"manifest.json").exists():
                validate_manifest(root,output)
            else:
                preflight(root,output)
    print(json.dumps(inspect(output),indent=2))

if __name__=="__main__":
    main()
