"""Freeze, validate, run and summarize the five-arm supplementary bid-mechanism bank."""
import argparse
import asyncio
import collections
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from statistics import NormalDist, mean, variance
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0,str(BASE))
from campaign import Arena, artifact_hashes, validate

SIZE = 2048
ARMS = ("HARD","FULL","DOWN","UP","CAP")
PRIMARY = (("FULL","HARD"),("DOWN","HARD"),("UP","HARD"),("CAP","HARD"),("FULL","CAP"),("DOWN","UP"))
OTHER = (("DOWN","CAP"),("FULL","DOWN"),("FULL","UP"))
DEADLINE = dt.datetime.fromisoformat("2026-12-07T14:27:43+00:00").timestamp()
DIAGNOSTIC = 833445569


def check(ok, message):
    if not ok:
        raise ValueError(message)


def wire(data):
    return json.dumps(data, separators=(",",":"), sort_keys=True, allow_nan=False)


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+"\n")
    tmp.replace(path)


def setup(output):
    context = output.parent / "run-context.json"
    raw = json.loads(context.read_text())
    env = raw["process"]["EnvironmentVariables"]
    java = Path(env["AOR_JDK"])/"bin/java"
    model = BASE.parent.parent / "web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
    libraries = Path(env["AOR_SERVER_LIB"]).resolve()
    shared = Path(env["AOR_ARENA_CLASSES"]).resolve()
    runtime = output / "runtime"
    cmd = [str(java),"-Xms64m","-Xmx640m","-XX:ActiveProcessorCount=1","-XX:+UseSerialGC",
           "-cp",f"{runtime}/classes:{shared}:{libraries}/*","BidArena",str(model)]
    original = [*cmd[:-2],"FourPlayerArena",str(model)]
    with sqlite3.connect((output.parent/"factorial/campaign.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        frozen = json.loads(db.execute("SELECT value FROM meta WHERE key='frozen'").fetchone()[0])
    shared_hashes = artifact_hashes([BASE/"FourPlayerArena.java",BASE/"FourPlayerPlan.java",shared,libraries,model,BASE/"campaign.py"])
    check(all(frozen["inputs"].get(k) == v for k,v in shared_hashes.items()),"Main runtime identity changed")
    return raw, shared_hashes, runtime, cmd, original, Path(env["AOR_JDK"])/"bin/javac", f"{shared}:{libraries}/*", context


def build(output):
    raw, external, runtime, cmd, original, javac, cp, context = setup(output)
    arena = (BASE/"FourPlayerArena.java").read_text()
    check(hashlib.sha256(arena.encode()).hexdigest()=="f898ebeb97f04ac50e067bcdc8e8919f8d3f5802d50080669d274919b460bbe0","Main arena changed")
    arena = arena.replace("FourPlayerArena","BidArena")
    edits = {
        "var plans = new FourPlayerPlan[4];": """var plans = new FourPlayerPlan[4];
        if (!roster.equals("released") || !configuration.equals("bold") || !bids || follow) {
            throw new IllegalArgumentException("Bid study requires released rivals and bold bid-only settings");
        }
        var mechanism = new BidPolicy(request.required("arm").asText(), trace);""",
        "// Verify canonical commands": """if (seat == focal) chosen = mechanism.choose(work.view(), work.observation(), hard, chosen);
                // Verify canonical commands""",
        'result.put("planMetrics", plans[focal].metrics());': 'result.put("planMetrics", plans[focal].metrics());\n        mechanism.receipt(result);',
    }
    for before,after in edits.items():
        check(arena.count(before)==1, "Ambiguous arena hook")
        arena=arena.replace(before,after)
    (runtime/"classes").mkdir(parents=True,exist_ok=True)
    (runtime/"BidArena.java").write_text(arena)
    subprocess.run([str(javac),"--release","21","-cp",cp,"-d",str(runtime/"classes"),
                    str(HERE/"BidPolicy.java"),str(runtime/"BidArena.java")],check=True)


def identity(output):
    raw, external, runtime, cmd, original, javac, cp, context = setup(output)
    hashes = {**external, **artifact_hashes([HERE/"study.py",HERE/"BidPolicy.java",HERE/"PROTOCOL.md",
                                             runtime/"classes",runtime/"BidArena.java",context])}
    return dict(inputs=hashes,workerCount=1,arms=ARMS,size=SIZE,deadline=DEADLINE,cmd=cmd,original=original,
                release=raw["remoteRelease"],jdk=str(javac.parent.parent),python=sys.version.split()[0])


def req(idx, arm, diagnostic=False):
    low = ((idx + 0x21B9D7) * 0x5DEECE66D) % (1<<44)
    seed = (1<<44) + (low ^ (low>>19))
    return dict(seed=DIAGNOSTIC if diagnostic else seed,seat=idx%4,map=("standard","european")[idx//4%2],
                drawThree=bool(idx//8%2),configuration="bold",roster="released",bids=True,follow=False,arm=arm)


def audit(output, spec):
    def replay(cmd, inputs):
        data = "".join(json.dumps(dict(r,trace=True))+"\n" for r in inputs)
        p = subprocess.run(cmd,input=data,capture_output=True,text=True,check=True)
        rows = [json.loads(line) for line in p.stdout.splitlines()]
        check(len(rows)==len(inputs) and all(r["replayVerified"] for r in rows),"Unverified diagnostic")
        return rows
    arms = [req(1,a,True) for a in ARMS]
    base = {k:v for k,v in arms[0].items() if k!="arm"}
    originals = replay(spec["original"],[dict(base,bids=False),base])
    variants = replay(spec["cmd"],arms)
    check([r["commandDigest"] for r in variants[:2]]==[r["commandDigest"] for r in originals],"Hard/full parity failure")
    for r in variants:
        check(all(d=="buy-tokens" for d in r["overrides"]), "Invalid nonbid override")
        for row in r["bidTrace"]:
            h,p,sel = row["hard"],row["proposed"],row["selected"]
            eligible = h>=30 and row["turn"]>=4 and row["cash"]>=50 and row["stock"]>=30 and row["offered24"]
            expected = dict(HARD=h,FULL=p,DOWN=min(h,p),UP=max(h,p),CAP=24 if eligible else h)
            check(row["cap"]==eligible and sel==expected[r["arm"]],"Wrong intervention")
    return dict(seed=DIAGNOSTIC, replayVerifiedGames=7, hardAndFullDigests=[r["commandDigest"] for r in originals],
                bidMetrics={r["arm"]:r["bidMetrics"] for r in variants}, inputDigest=hashlib.sha256(wire(spec).encode()).hexdigest())


def valid_result(request, result):
    validate(request,result)
    counts=result["bidMetrics"]
    check(not (set(result["overrides"])-{"buy-tokens"}), "A nonbid changed")
    check(counts["increases"]+counts["decreases"]==result["overrides"].get("buy-tokens",0),"Incorrect bid change totals")
    check(counts["decisions"]==result["opportunities"].get("buy-tokens",0),"Lost bid decision")
    arm=request["arm"]
    if arm in ("HARD","UP"): check(counts["decreases"]==0,"Forbidden decrease")
    if arm in ("HARD","DOWN","CAP"): check(counts["increases"]==0,"Forbidden increase")
    if arm=="CAP": check(counts["decreases"]==counts["eligibleCap"],"Missed eligible cap")
    winners=result["winners"]
    expected=1/len(winners) if request["seat"] in winners else 0.0
    check(result["winShare"]==expected and len(result["scores"])==4,"Incomplete terminal scoring")


async def collect(db, spec, output):
    existing=set(db.execute("SELECT idx,arm FROM games"))
    with (output/"worker.stderr").open("ab") as log:
        arena=Arena(spec["cmd"],log)
        try:
            for idx in range(SIZE):
                for arm in ARMS:
                    if (idx,arm) in existing: continue
                    request=req(idx,arm)
                    seconds=DEADLINE-time.time()
                    if seconds<=0: return
                    try:
                        game=await asyncio.wait_for(arena.game(request),timeout=seconds)
                    except asyncio.TimeoutError:
                        if time.time()>=DEADLINE: return
                        raise
                    valid_result(request,game)
                    with db:
                        db.execute("INSERT INTO games VALUES(?,?,?,?)",(idx,arm,wire(game),time.time()))
        finally:
            await arena.close()


def summarize(db):
    columns={a:{} for a in ARMS}
    metrics={a:collections.Counter() for a in ARMS}
    for idx,arm,payload in db.execute("SELECT idx,arm,receipt FROM games"):
        r=json.loads(payload)
        valid_result(req(idx,arm), r)
        columns[arm][idx]=r["winShare"]
        metrics[arm].update(r["bidMetrics"])
    check(all(len(c)==SIZE and set(c)==set(range(SIZE)) for c in columns.values()),"Incomplete study")
    normal=NormalDist()
    results={}
    for left,right in PRIMARY+OTHER:
        diff=[100*(columns[left][i]-columns[right][i]) for i in range(SIZE)]
        strata=[diff[i::16] for i in range(16)]
        value=mean(mean(s) for s in strata)
        se=math.sqrt(sum(variance(s)/len(s) for s in strata))/16
        def interval(alpha):
            radius=normal.inv_cdf(1-alpha/2)*se
            return [value-radius,value+radius]
        entry=dict(estimate_pp=value,paired_se_pp=se,nominal_95_pp=interval(.05))
        if (left,right) in PRIMARY: entry["simultaneous_95_pp"]=interval(.05/len(PRIMARY))
        results[left+"-"+right]=entry
    return dict(deals=SIZE,games=SIZE*len(ARMS),dealsPerStratum=SIZE//16,
                winShare={a:mean(columns[a].values()) for a in ARMS}, comparisons=results,bidMetrics=metrics)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["prepare","run","status"])
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    ledger=output/"games.sqlite3"
    if args.action=="status":
        if not ledger.exists():
            print("0 / 10240 receipts");return
        with sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True) as db:
            count=db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        print(wire(dict(completed=count,total=SIZE*len(ARMS),closed=(output/"summary.json").exists())))
        return
    with (output/"writer.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="prepare" and not (output/"freeze.json").exists():
            build(output)
            atomic(output/"freeze.json",identity(output))
        frozen=json.loads((output/"freeze.json").read_text())
        check(wire(frozen)==wire(identity(output)),"Frozen study inputs differ")
        if args.action=="prepare":
            atomic(output/"diagnostic.json",audit(output,frozen))
            return
        proof=json.loads((output/"diagnostic.json").read_text())
        check(proof["inputDigest"]==hashlib.sha256(wire(frozen).encode()).hexdigest(),"Missing diagnostic parity")
        with sqlite3.connect(ledger) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS games(idx INTEGER,arm TEXT,receipt TEXT NOT NULL,completed REAL,PRIMARY KEY(idx,arm))")
            asyncio.run(collect(db,frozen,output))
            if db.execute("SELECT COUNT(*) FROM games").fetchone()[0]==SIZE*len(ARMS):
                atomic(output/"summary.json",summarize(db))
            else:
                atomic(output/"incomplete.json",{"deadline":DEADLINE,"completed":db.execute("SELECT COUNT(*) FROM games").fetchone()[0]})


if __name__=="__main__": main()
