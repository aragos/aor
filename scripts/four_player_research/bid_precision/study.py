"""Fresh direct FULL–CAP paired comparison using the original compiled bid-mechanism arena."""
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
from campaign import Arena, artifact_hashes

spec=importlib.util.spec_from_file_location("mechanism",BASE/"bid_mechanism/study.py")
mechanism=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mechanism)
atomic,check,wire,DEADLINE=mechanism.atomic,mechanism.check,mechanism.wire,mechanism.DEADLINE
FROZEN_MECHANISM="cec35077dafb8a380fabdfa920d2bd212e5e0e5c6e92975144e251b8d91d43b8"
MODEL="12b7cef88c5e98b7b55c7feb0d306f69070b8864f52d8c717166329b1778ed2e"
ARMS=("FULL","CAP")
DEALS=12288


def digest(data):
    return hashlib.sha256(wire(data).encode()).hexdigest()


def request(i,arm):
    low=((i+0x771A937)*0x5DEECE66D)% (1<<42)
    seed=(1<<42)+(low^(low>>17))
    return dict(seed=seed,seat=i%4,map=("standard","european")[i//4%2],drawThree=bool(i//8%2),
                configuration="bold",roster="released",bids=True,follow=False,arm=arm)


def identity(output):
    source=output.parent/"bid-mechanism"
    frozen=json.loads((source/"freeze.json").read_text())
    check(digest(frozen)==FROZEN_MECHANISM,"Prior mechanism freeze identity differs")
    check(wire(mechanism.identity(source))==wire(frozen),"Mechanism classpath or source differs")
    cmd=frozen["cmd"]
    check(cmd[-2]=="BidArena" and frozen["inputs"][str(Path(cmd[-1]).resolve())]==MODEL,
          "Wrong candidate class or model checkpoint")
    previous=json.loads((source/"diagnostic.json").read_text())
    check(previous["inputDigest"]==FROZEN_MECHANISM,"Prior mechanism diagnostic identity differs")
    check((source/"summary.json").is_file(),"Predecessor mechanism bank still open")
    own=artifact_hashes([HERE/"study.py",HERE/"PROTOCOL.md",source/"freeze.json",source/"diagnostic.json",
                         source/"cap-diagnostic.json"])
    return dict(protocol="paired-full-cap-v1",mechanism=FROZEN_MECHANISM,cmd=cmd,required=DEALS,
                perCell=DEALS//16,arms=ARMS,workers=2,deadline=DEADLINE,inputs=own)


def verify(output,cfg):
    previous=output.parent/"bid-mechanism"
    full=json.loads((previous/"diagnostic.json").read_text())
    caps=json.loads((previous/"cap-diagnostic.json").read_text())
    items=[(dict(mechanism.req(1,"FULL",True),trace=True), full["hardAndFullDigests"][1])]
    for c in caps:
        items.append((dict(mechanism.req(1,"CAP",True),trace=True,seed=c["seed"]), c["commandDigest"]))
    p=subprocess.run(cfg["cmd"],input="".join(wire(q)+"\n" for q,_ in items),capture_output=True,text=True,check=True)
    rows=[json.loads(line) for line in p.stdout.splitlines()]
    check(len(rows)==len(items),"Incomplete parity results")
    for (q,expected),row in zip(items,rows):
        mechanism.valid_result({k:v for k,v in q.items() if k!="trace"},row)
        check(row["replayVerified"] and row["commandDigest"]==expected,"Diagnostic history differs")
    seeds=[request(i,"FULL")["seed"] for i in range(DEALS)]
    check(len(set(seeds))==DEALS and all(1<<42<=s<1<<43 for s in seeds),"Seed bank overlaps")
    return dict(freezeSHA256=digest(cfg),uniqueScientificSeeds=len(set(seeds)),replayVerified=len(rows),
                digests=[r["commandDigest"] for r in rows],validatedCAPChanges=sum(r["bidMetrics"]["decreases"] for r in rows[1:]))


def main_finished(output):
    path=output.parent/"factorial/campaign.sqlite3"
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        row=db.execute("SELECT value FROM meta WHERE key='finished'").fetchone()
    return row is not None and json.loads(row[0]) is True


async def play(db,cfg,output):
    done=set(db.execute("SELECT idx,arm FROM games"))
    tasks=iter((i,a) for i in range(DEALS) for a in ARMS if (i,a) not in done)
    with (output/"worker.stderr").open("ab") as log:
        arenas=[Arena(cfg["cmd"],log) for _ in range(2)]
        async def worker(arena):
            for idx,arm in tasks:
                q=request(idx,arm)
                for attempt in range(3):
                    try:
                        game=await arena.game(q)
                        mechanism.valid_result(q,game)
                        break
                    except (OSError, RuntimeError, ValueError, asyncio.TimeoutError):
                        await arena.close()
                        if attempt==2: raise
                with db:
                    db.execute("INSERT INTO games VALUES(?,?,?,?)",(idx,arm,wire(game),time.time()))
        running=[asyncio.create_task(worker(a)) for a in arenas]
        try:
            await asyncio.wait_for(asyncio.gather(*running),timeout=max(0,DEADLINE-time.time()))
        except asyncio.TimeoutError:
            if time.time()<DEADLINE: raise
        finally:
            for t in running: t.cancel()
            await asyncio.gather(*running,return_exceptions=True)
            await asyncio.gather(*(a.close() for a in arenas))


def analyze(db):
    values={a:{} for a in ARMS}
    metrics={a:Counter() for a in ARMS}
    for idx,arm,raw in db.execute("SELECT idx,arm,receipt FROM games"):
        row=json.loads(raw)
        mechanism.valid_result(request(idx,arm),row)
        values[arm][idx]=row["winShare"]
        metrics[arm].update(row["bidMetrics"])
    check(all(set(table)==set(range(DEALS)) for table in values.values()),"Incomplete bank")
    d=[100*(values["FULL"][i]-values["CAP"][i]) for i in range(DEALS)]
    cells=[d[i::16] for i in range(16)]
    estimate=mean(mean(x) for x in cells)
    se=math.sqrt(sum(variance(x)/len(x) for x in cells))/16
    radius=NormalDist().inv_cdf(.975)*se
    lo,hi=estimate-radius,estimate+radius
    return dict(pairs=DEALS,games=DEALS*2,dealsPerCell=DEALS//16,
        winShare={a:mean(values[a].values()) for a in ARMS},differentWinSharePairs=sum(x!=0 for x in d),
        bidMetrics=metrics,fullMinusCap=dict(estimate_pp=estimate,se_pp=se,ci95_pp=[lo,hi],
            equivalenceWithinOnePoint=lo> -1 and hi<1,fullBetterByMoreThanOnePoint=lo>1,
            capBetterByMoreThanOnePoint=hi< -1))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","run","status"))
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    ledger=output/"games.sqlite3"
    if args.action=="status":
        n=0
        if ledger.is_file():
            with sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True) as db:
                n=db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        print(wire(dict(games=n,required=DEALS*2,closed=(output/"summary.json").is_file())))
        return
    with (output/"writer.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg=identity(output)
        freeze=output/"freeze.json"
        if args.action=="prepare" and not freeze.is_file(): atomic(freeze,cfg)
        check(wire(cfg)==wire(json.loads(freeze.read_text())),"Frozen inputs differ")
        if args.action=="prepare":
            atomic(output/"diagnostic.json",verify(output,cfg))
            return
        check(json.loads((output/"diagnostic.json").read_text())["freezeSHA256"]==digest(cfg),"Missing diagnostic")
        while time.time()<DEADLINE and not main_finished(output):
            time.sleep(min(30,max(0,DEADLINE-time.time())))
        with sqlite3.connect(ledger) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS games(idx INTEGER,arm TEXT,receipt TEXT NOT NULL,completed REAL,PRIMARY KEY(idx,arm))")
            if time.time()<DEADLINE: asyncio.run(play(db,cfg,output))
            count=db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
            if count==DEALS*2: atomic(output/"summary.json",analyze(db))
            else: atomic(output/"incomplete.json",dict(completed=count,required=DEALS*2,deadline=DEADLINE))


if __name__=="__main__": main()
