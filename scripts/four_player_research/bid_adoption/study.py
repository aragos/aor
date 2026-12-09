"""Prepare, resume and summarize the preregistered four-player bid-only adoption study."""
import argparse
import asyncio
from collections import Counter
import fcntl
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sqlite3
from statistics import NormalDist
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0,str(BASE))
from analysis import ARMS, summarize
from campaign import Arena, artifact_hashes, validate

# Use the same runtime identity and output base as the already-frozen supplementary bank.
HELPER = BASE/"bid_mechanism/study.py"
module = importlib.util.spec_from_file_location("frozen_bid_helpers", HELPER)
helpers = importlib.util.module_from_spec(module)
module.loader.exec_module(helpers)
check, atomic, wire, DEADLINE = helpers.check, helpers.atomic, helpers.wire, helpers.DEADLINE
SIZE = 4096
ROSTERS = ("bid-one", "bid-three")
DIAGNOSTIC_SEEDS = (33445566,33445567)


def request(idx, roster, arm):
    pos = ROSTERS.index(roster)*SIZE + idx
    lower = ((pos + 0x172A7CB) * 0x5DEECE66D) % (1<<43)
    seed = (1<<43) + (lower ^ (lower>>21))
    return dict(seed=seed,seat=idx%4,map=("standard","european")[idx//4%2],
                drawThree=bool(idx//8%2),configuration="bold",roster=roster,
                bids=arm[0]=="1",follow=arm[1]=="1")


def runtime(output):
    raw, external, directory, cmd, original, javac, cp, context = helpers.setup(output)
    cmd[-2] = "AdoptionArena"
    return raw, external, directory, cmd, original, javac, cp, context


def build(output):
    _, _, directory, _, _, javac, cp, _ = runtime(output)
    source = (BASE/"FourPlayerArena.java").read_text()
    check(hashlib.sha256(source.encode()).hexdigest()=="f898ebeb97f04ac50e067bcdc8e8919f8d3f5802d50080669d274919b460bbe0","Frozen arena differs")
    source = source.replace("FourPlayerArena","AdoptionArena")
    changes = {
        'case "released", "proxy" -> false;': 'case "released" -> false;',
        'case "mixed" -> i == (focal + 1) % 4;': 'case "bid-one" -> i == (focal + 1) % 4;',
        'case "adopting" -> true;': 'case "bid-three" -> true;',
        'i != focal || follow);': 'i == focal && follow);',
        'var opportunities = new TreeMap<String,Integer>();':
            'var rivalBidChanges = new int[4];\n        var opportunities = new TreeMap<String,Integer>();',
        '// Verify canonical commands': '''if (seat != focal && !chosen.equals(hard)) {
                    if (!decision.equals("buy-tokens") || plans[seat] == null)
                        throw new IllegalStateException("Unexpected rival intervention at " + decision);
                    rivalBidChanges[seat]++;
                }
                // Verify canonical commands''',
        'result.put("planMetrics", plans[focal].metrics());': '''result.put("planMetrics", plans[focal].metrics());
        result.put("rivalBidChanges", rivalBidChanges);''',
    }
    for needle,value in changes.items():
        check(source.count(needle)==1,"Ambiguous source hook at "+needle)
        source=source.replace(needle,value)
    (directory/"classes").mkdir(parents=True,exist_ok=True)
    (directory/"AdoptionArena.java").write_text(source)
    subprocess.run([str(javac),"--release","21","-cp",cp,"-d",str(directory/"classes"),str(directory/"AdoptionArena.java")],check=True)


def freeze(output):
    raw, external, directory, cmd, original, javac, _, context = runtime(output)
    own = artifact_hashes([context,HELPER,BASE/"analysis.py",HERE/"PROTOCOL.md",HERE/"study.py",
                           directory/"AdoptionArena.java",directory/"classes"])
    return dict(inputs={**external,**own},cmd=cmd,original=original,sizePerRoster=SIZE,workers=2,
                rosters=ROSTERS,arms=ARMS,release=raw["remoteRelease"],jdk=str(javac.parent.parent),
                deadline=DEADLINE)


def eligible_seats(roster,focal):
    if roster=="released": return set()
    return {(focal+1)%4} if roster=="bid-one" else set(range(4))-{focal}


def valid(request,game):
    validate(request,game)
    winners=game["winners"]
    check(winners==[i for i,s in enumerate(game["scores"]) if s is not None
                    and s==max((v for v in game["scores"] if v is not None),default=None)],"Wrong winner identities")
    check(game["winShare"]==(1/len(winners) if request["seat"] in winners else 0),"Win share mismatch")
    changes=game["rivalBidChanges"]
    allowed=eligible_seats(request["roster"],request["seat"])
    check(len(changes)==4 and all(isinstance(n,int) and n>=0 and (i in allowed or n==0)
                                  for i,n in enumerate(changes)),"Unexpected rival command change")
    modes=set(game["overrides"])
    check(modes.issubset(({"buy-tokens"} if request["bids"] else set())|
                         ({"expand"} if request["follow"] else set())), "Focal intervention outside arm")


def diagnostic(spec):
    def run(cmd,items):
        payload="".join(wire(dict(req,trace=True))+"\n" for req in items)
        p=subprocess.run(cmd,input=payload,text=True,capture_output=True,check=True)
        rows=[json.loads(x) for x in p.stdout.splitlines()]
        check(len(rows)==len(items) and all(r["replayVerified"] for r in rows),"Diagnostic replay failed")
        return rows
    paired=[dict(request(1,"bid-one",a),seed=DIAGNOSTIC_SEEDS[0],roster="released") for a in ARMS]
    original=run(spec["original"],paired)
    derived=run(spec["cmd"],paired)
    check([r["commandDigest"] for r in original]==[r["commandDigest"] for r in derived],
          "Four frozen arms did not reproduce with all Hard rivals")
    study=[dict(request(10+i,roster,arm),seed=s) for i,s in enumerate(DIAGNOSTIC_SEEDS)
           for roster in ROSTERS for arm in ("00","11")]
    stats=[]
    for req,game in zip(study,run(spec["cmd"], study)):
        valid(req,game)
        allowed=eligible_seats(req["roster"],req["seat"])
        counts=Counter()
        for batch in game["trace"]:
            for m in batch["moves"]:
                seat=m["seat"]
                if seat!=req["seat"] and m["hard"]!=m["selected"]:
                    check(seat in allowed and batch["decision"]=="buy-tokens","Wrong seat or action")
                    counts[seat]+=1
        check(set(counts)==allowed, "Diagnostic missed changes at an adopting seat")
        check([counts[i] for i in range(4)]==game["rivalBidChanges"],"Rival change counts disagree with trace")
        stats.append(dict(request=req,counts=dict(counts),digest=game["commandDigest"]))
    return dict(replayedGames=len(original)+len(derived)+len(study),releasedControlDigests=[r["commandDigest"] for r in original],
                changes=stats,freezeSHA256=hashlib.sha256(wire(spec).encode()).hexdigest())


async def collect(db,spec,output):
    keys=set(db.execute("SELECT roster,idx,arm FROM games"))
    missing=iter((roster,i,arm) for i in range(SIZE) for roster in ROSTERS for arm in ARMS if (roster,i,arm) not in keys)
    with (output/"worker.stderr").open("ab") as log:
        workers=[Arena(spec["cmd"],log) for _ in range(2)]
        async def work(arena):
            for roster,i,arm in missing:
                req=request(i,roster,arm)
                for attempt in range(3):
                    try:
                        game=await arena.game(req)
                        valid(req,game)
                        break
                    except (OSError,RuntimeError,ValueError,asyncio.TimeoutError):
                        await arena.close()
                        if attempt==2: raise
                with db:
                    db.execute("INSERT INTO games VALUES(?,?,?,?,?)",(roster,i,arm,wire(game),time.time()))
        tasks=[asyncio.create_task(work(w)) for w in workers]
        try:
            await asyncio.wait_for(asyncio.gather(*tasks),timeout=max(0,DEADLINE-time.time()))
        except asyncio.TimeoutError:
            if time.time()<DEADLINE: raise
        finally:
            for t in tasks: t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await asyncio.gather(*(w.close() for w in workers))


def report(db):
    rows={}
    complete=True
    for roster in ROSTERS:
        grouped={}
        amounts={a:0 for a in ARMS}
        for idx,arm,raw in db.execute("SELECT idx,arm,receipt FROM games WHERE roster=?",(roster,)):
            g=json.loads(raw)
            valid(request(idx,roster,arm),g)
            grouped.setdefault(idx,{})[arm]=g
            amounts[arm]+=sum(g["rivalBidChanges"])
        n=sum(len(arms) for arms in grouped.values())
        if n<SIZE*4:
            complete=False
            rows[roster]=dict(completedGames=n,requiredGames=SIZE*4)
            continue
        check(set(grouped)==set(range(SIZE)) and all(set(a)==set(ARMS) for a in grouped.values()),"Missing deal or arm")
        stats=summarize((i,[grouped[i][a] for a in ARMS]) for i in range(SIZE))
        for v in stats["contrasts"].values(): v.pop("family_lower_pp",None)
        focal=stats["contrasts"]["10-00"]
        span=NormalDist().inv_cdf(1-.05/4)*focal["se_pp"]
        focal["simultaneous_95_pp"]=[focal["estimate_pp"]-span,focal["estimate_pp"]+span]
        focal["practical"]=focal["estimate_pp"]>=1 and focal["simultaneous_95_pp"][0]>0
        rows[roster]=dict(completedGames=n,summedRivalBidChanges=amounts,**stats)
    result=dict(complete=complete,rosters=rows)
    if complete:
        one,three=[rows[r]["contrasts"]["10-00"] for r in ROSTERS]
        diff=three["estimate_pp"]-one["estimate_pp"]
        se=math.hypot(one["se_pp"],three["se_pp"])
        radius=NormalDist().inv_cdf(.975)*se
        result["threeMinusOneBidEffect"]=dict(estimate_pp=diff,pairedBankIndependentSE_pp=se,
                                               nominal_95_pp=[diff-radius,diff+radius])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","run","status"))
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    ledger=output/"games.sqlite3"
    if args.action=="status":
        counts={}
        if ledger.exists():
            with sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True) as db:
                counts=dict(db.execute("SELECT roster,COUNT(*) FROM games GROUP BY roster"))
        print(wire(dict(requiredGamesPerRoster=SIZE*4,completed=counts,closed=(output/"summary.json").exists())))
        return
    with (output/"writer.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="prepare" and not (output/"freeze.json").exists():
            build(output)
            atomic(output/"freeze.json",freeze(output))
        spec=json.loads((output/"freeze.json").read_text())
        check(wire(spec)==wire(freeze(output)),"Frozen inputs changed")
        if args.action=="prepare":
            atomic(output/"diagnostic.json",diagnostic(spec))
            return
        proof=json.loads((output/"diagnostic.json").read_text())
        check(proof["freezeSHA256"]==hashlib.sha256(wire(spec).encode()).hexdigest(),"Missing parity receipt")
        prerequisites=[output.parent/"turn-learning/result.json",output.parent/"bid-mechanism/summary.json"]
        while time.time()<DEADLINE and not all(p.is_file() for p in prerequisites):
            time.sleep(min(30,max(0,DEADLINE-time.time())))
        with sqlite3.connect(ledger) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS games(roster TEXT,idx INTEGER,arm TEXT,receipt TEXT NOT NULL,
                          completed REAL,PRIMARY KEY(roster,idx,arm))""")
            if time.time()<DEADLINE: asyncio.run(collect(db,spec,output))
            result=report(db)
            atomic(output/("summary.json" if result["complete"] else "incomplete.json"),result)


if __name__=="__main__": main()
