"""Isolated, exact one-flag four-player checkpoint ablation."""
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
from statistics import NormalDist, mean, variance
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
from campaign import Arena, artifact_hashes, validate
HELPER=BASE/"bid_mechanism/study.py"
spec=importlib.util.spec_from_file_location("mechanism",HELPER)
mechanism=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mechanism)
check,wire,atomic,DEADLINE=mechanism.check,mechanism.wire,mechanism.atomic,mechanism.DEADLINE
SIZE=4096
ARMS=("HARD","FULL","NO_FLOOR","FULL_AT_FLOOR")
CLAIMS=(("FULL","NO_FLOOR"),("NO_FLOOR","HARD"),("FULL_AT_FLOOR","FULL"))
EXTRA=(("FULL","HARD"),("FULL_AT_FLOOR","HARD"))
BASE_ARENA="f898ebeb97f04ac50e067bcdc8e8919f8d3f5802d50080669d274919b460bbe0"
BASE_SELECTOR="41d10f6557b29fe372ac183358e8b2affba48e2f01eb2a733ad759ba7cb1cba4"


def runtime(output):
    raw,external,directory,cmd,original,javac,cp,context=mechanism.setup(output)
    cmd[-2]="FloorArena"
    return external,directory,cmd,original,javac,cp,context


def substitute(src,old,new):
    check(src.count(old)==1,"Source hook missing or ambiguous: "+old)
    return src.replace(old,new)


def build(output):
    _,directory,_,_,javac,cp,_=runtime(output)
    baseline=BASE/"ReleasedHard.java"
    check(hashlib.sha256(baseline.read_bytes()).hexdigest()==BASE_SELECTOR,"Release selector source changed")
    # Copy the entire verified checkpoint constructor, never the old adapter's state projections.
    # The helper simply applies this selector to the reference worker's already projected packet.
    start=baseline.read_text().split("    public record Decision(")[0]
    start=start.replace("ReleasedHard","FloorDisabledHard")
    old='data.required("lateTokenFloor").booleanValue()'
    disabled=substitute(start,old,"false")
    check(substitute(disabled,", false);",", "+old+");")==start,"Unexpected constructor delta")
    disabled+="""
    public String choose(ReleasedHard.Decision work, int seed) {
        String raw = policy.choose(work.observation(), work.initiative(), work.finish(), seed);
        return work.responses().getOrDefault(raw,raw);
    }
}
"""
    text=(BASE/"FourPlayerArena.java").read_text()
    check(hashlib.sha256(text.encode()).hexdigest()==BASE_ARENA,"Release arena source changed")
    text=text.replace("FourPlayerArena","FloorArena")
    for before,after in (
        ("private final ReleasedHard policy;", "private final ReleasedHard policy;\n    private final FloorDisabledHard off;"),
        ("public FloorArena(ReleasedHard policy) { this.policy = policy; }",
         "public FloorArena(ReleasedHard policy, FloorDisabledHard off) { this.policy = policy; this.off = off; }"),
        ("new FloorArena(new ReleasedHard(Path.of(args[0])))",
         "new FloorArena(new ReleasedHard(Path.of(args[0])), new FloorDisabledHard(Path.of(args[0])))"),
        ("var plans = new FourPlayerPlan[4];", """var plans = new FourPlayerPlan[4];
        if (!roster.equals("released") || !configuration.equals("bold") || !bids || follow)
            throw new IllegalArgumentException("Requires released rivals and a bold bid-only proposal.");
        var ablation = new FloorPolicy(request.required("arm").asText(),trace);"""),
        ("// Verify canonical commands","""if (seat == focal) chosen = ablation.select(off,work,chosen,choiceSeed);
                // Verify canonical commands"""),
        ('result.put("planMetrics", plans[focal].metrics());',
         'result.put("planMetrics", plans[focal].metrics());\n        ablation.receipt(result);')):
        text=substitute(text,before,after)
    (directory/"classes").mkdir(parents=True,exist_ok=True)
    (directory/"FloorDisabledHard.java").write_text(disabled)
    (directory/"FloorArena.java").write_text(text)
    subprocess.run([str(javac),"--release","21","-cp",cp,"-d",str(directory/"classes"),str(directory/"FloorArena.java"),
                    str(directory/"FloorDisabledHard.java"),str(HERE/"FloorPolicy.java")],check=True)


def freeze(output):
    external,rt,cmd,original,javac,_,context=runtime(output)
    data=json.loads(Path(cmd[-1]).read_text())
    check(data["lateTokenFloor"] is True and data["weights"]["action.buy-card"]==100000,
          "Incorrect released floor or cash-card parameter")
    inputs=artifact_hashes([HERE/"study.py",HERE/"PROTOCOL.md",HERE/"FloorPolicy.java",rt/"classes",
        rt/"FloorArena.java",rt/"FloorDisabledHard.java",BASE/"ReleasedHard.java",
        BASE.parent.parent/"ai/src/commonMain/kotlin/dev/aragos/aor/ai/CheckpointPolicy.kt",HELPER,context])
    return dict(size=SIZE,arms=ARMS,workers=2,cmd=cmd,original=original,deadline=DEADLINE,inputs={**external,**inputs},
                releaseFloor=data["lateTokenFloor"],offFloor=False,cashCardWeight=data["weights"]["action.buy-card"])


def request(i,a):
    low=((i+0x6F3126)*0x5DEECE66D)%(1<<41)
    return dict(seed=(1<<41)+(low^(low>>17)),seat=i%4,map=("standard","european")[i//4%2],
                drawThree=bool(i//8%2),configuration="bold",roster="released",bids=True,follow=False,arm=a)


def valid(req,g):
    validate(req,g)
    m=g["floorMetrics"]
    check(not (set(g["overrides"])-{"buy-tokens"}) and m["observedBids"]==g["opportunities"].get("buy-tokens",0),
          "Unexpected repeated, missing, or nonbid intervention")
    check(m["changesAtFloor"]+m["changesOutsideFloor"]==g["overrides"].get("buy-tokens",0),"Change counts differ")
    arm=req["arm"]
    check(m["actualFloor"]>=m["changesAtFloor"],"Changed more bids than eligible floor decisions")
    if arm=="HARD": check(g["overrides"]=={},"HARD differs from release")
    if arm=="NO_FLOOR": check(m["changesAtFloor"]==m["actualFloor"] and m["changesOutsideFloor"]==0,"Invalid flag disable")
    if arm=="FULL_AT_FLOOR": check(m["changesAtFloor"]==m["fullChangesAtFloor"] and m["changesOutsideFloor"]==0,"Bad gating")
    if arm=="FULL": check((m["changesAtFloor"],m["changesOutsideFloor"])==(m["fullChangesAtFloor"],m["fullChangesOutsideFloor"]),"Bad FULL")
    winners=g["winners"]
    check(g["winShare"]==(1/len(winners) if req["seat"] in winners else 0.),"Win share differs")


def verify(cfg):
    def run(cmd,inputs):
        data="".join(wire(dict(q,trace=True))+"\n" for q in inputs)
        p=subprocess.run(cmd,input=data,text=True,capture_output=True,check=True)
        games=[json.loads(line) for line in p.stdout.splitlines()]
        check(len(games)==len(inputs) and all(g["replayVerified"] for g in games),"Unverified game")
        return games
    jobs=[dict(request(i,a),seed=s) for i,s in ((1,33445566),(9,33445567)) for a in ARMS]
    refjobs=[{k:(a!="HARD" if k=="bids" else v) for k,v in q.items() if k!="arm"}
             for q in jobs for a in [q["arm"]] if a in ("HARD","FULL")]
    old=run(cfg["original"],refjobs)
    new=run(cfg["cmd"],jobs)
    check([g["commandDigest"] for g in old]==[g["commandDigest"] for g in new if g["arm"] in ("HARD","FULL")],
          "Baseline/full failed to reproduce previously verified simulator")
    counts=Counter()
    bidRows=Counter()
    nonBid=0
    for q,g in zip(jobs,new):
        valid(q,g)
        nonBid+=g["nonBidParity"]
        for row in g["bidTrace"]:
            hard,off,full,chosen=[row[k] for k in ("hard","off","full","selected")]
            if hard!=off: check(hard==30 and off<30 and row["turn"]>=4,"Wrong actual-floor inequality")
            expected=dict(HARD=hard,FULL=full,NO_FLOOR=off,FULL_AT_FLOOR=full if off!=hard else hard)
            check(chosen==expected[g["arm"]],"Wrong exact command")
            counts[g["arm"]]+=hard!=off
            bidRows[g["arm"]]+=1
    check(all(counts[a]>0 and bidRows[a]>counts[a] for a in ARMS) and nonBid>0,"No actual-floor contrast coverage")
    seeds=[request(i,"HARD")["seed"] for i in range(SIZE)]
    check(len(set(seeds))==SIZE and all((1<<41)<=s<(1<<42) for s in seeds),"Invalid fresh seed bank")
    return dict(freezeSHA256=hashlib.sha256(wire(cfg).encode()).hexdigest(),verifiedGames=len(old)+len(new),
                totalBidChecks=bidRows,actualFloorChecks=counts,nonBidParity=nonBid,
                baselineAndFullDigests=[g["commandDigest"] for g in old])


async def play(db,cfg,output):
    done=set(db.execute("SELECT idx,arm FROM games"))
    jobs=iter((i,a) for i in range(SIZE) for a in ARMS if (i,a) not in done)
    with (output/"worker.stderr").open("ab") as log:
        workers=[Arena(cfg["cmd"],log) for _ in range(2)]
        async def worker(arena):
            for i,a in jobs:
                req=request(i,a)
                for attempt in range(3):
                    try:
                        game=await arena.game(req)
                        valid(req,game)
                        break
                    except (OSError,RuntimeError,ValueError,asyncio.TimeoutError):
                        await arena.close()
                        if attempt==2: raise
                with db: db.execute("INSERT INTO games VALUES(?,?,?,?)",(i,a,wire(game),time.time()))
        tasks=[asyncio.create_task(worker(w)) for w in workers]
        try:
            await asyncio.wait_for(asyncio.gather(*tasks),max(0,DEADLINE-time.time()))
        except asyncio.TimeoutError:
            if time.time()<DEADLINE: raise
        finally:
            for t in tasks: t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await asyncio.gather(*(w.close() for w in workers))


def analyze(db):
    tables={a:{} for a in ARMS}
    metrics={a:Counter() for a in ARMS}
    for i,a,raw in db.execute("SELECT idx,arm,receipt FROM games"):
        game=json.loads(raw)
        valid(request(i,a),game)
        tables[a][i]=game["winShare"]
        metrics[a].update(game["floorMetrics"])
    check(all(set(t)==set(range(SIZE)) for t in tables.values()),"Missing parents")
    comparisons={}
    for a,b in CLAIMS+EXTRA:
        delta=[100*(tables[a][i]-tables[b][i]) for i in range(SIZE)]
        cells=[delta[i::16] for i in range(16)]
        value=mean(mean(s) for s in cells)
        se=math.sqrt(sum(variance(s)/len(s) for s in cells))/16
        def bounds(alpha):
            span=NormalDist().inv_cdf(1-alpha/2)*se
            return [value-span,value+span]
        entry=dict(estimate_pp=value,se_pp=se,ci95_pp=bounds(.05),differentWinShares=sum(v!=0 for v in delta))
        if (a,b) in CLAIMS: entry["simultaneous_95_pp"]=bounds(.05/len(CLAIMS))
        comparisons[a+"-"+b]=entry
    return dict(deals=SIZE,games=4*SIZE,parentsPerCell=SIZE//16,primary="FULL-NO_FLOOR",comparisons=comparisons,
                winShare={a:mean(t.values()) for a,t in tables.items()},floorMetrics=metrics)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","run","status"))
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    ledger=out/"games.sqlite3"
    if args.action=="status":
        n=0
        if ledger.exists():
            with sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True) as db: n=db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        print(wire(dict(games=n,target=4*SIZE,closed=(out/"summary.json").is_file())))
        return
    with (out/"writer.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="prepare" and not (out/"freeze.json").is_file():
            build(out)
            atomic(out/"freeze.json",freeze(out))
        cfg=json.loads((out/"freeze.json").read_text())
        check(wire(cfg)==wire(freeze(out)),"Frozen artifact identity differs")
        if args.action=="prepare":
            atomic(out/"diagnostic.json",verify(cfg))
            return
        proof=json.loads((out/"diagnostic.json").read_text())
        check(proof["freezeSHA256"]==hashlib.sha256(wire(cfg).encode()).hexdigest(),"Unverified ablation")
        with sqlite3.connect(ledger) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS games(idx INTEGER,arm TEXT,receipt TEXT NOT NULL,completed REAL,PRIMARY KEY(idx,arm))")
            if time.time()<DEADLINE: asyncio.run(play(db,cfg,out))
            n=db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
            if n==SIZE*4: atomic(out/"summary.json",analyze(db))
            else: atomic(out/"incomplete.json",dict(completed=n,required=SIZE*4,deadline=DEADLINE))


if __name__=="__main__": main()
