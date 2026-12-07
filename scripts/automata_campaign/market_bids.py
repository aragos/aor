"""Run the frozen all-setup qualification for the market-bid candidate."""
import argparse
import asyncio
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from statistics import NormalDist, fmean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KEYS = ("count","map","drawThree","deckModification","initialCard","immediateMasterArtDiscard","rebuiltMarkerBonus")
STAGES = ("A","B","C","fallback")
ROSTERS = ("incumbent","adopting")
NORM = NormalDist()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(path,obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+"\n")
    tmp.replace(path)


def inventory(runner):
    import itertools
    rows = [json.loads(l) for l in subprocess.check_output(["bash",str(runner),"inventory"],text=True).splitlines()]
    domains = ((3,4,5,6),("standard","european"),(False,True),(False,True),
               ("any","no-crusades","no-events","commodity-only"),(False,True),("exclude",))
    expected = set(itertools.product(*domains))
    cells = sorted(rows,key=lambda r:tuple(r[k] for k in KEYS))
    if len(cells) != 256 or {tuple(r[k] for k in KEYS) for r in cells} != expected:
        raise ValueError("The arena inventory must contain each of the 256 public setups exactly once")
    for r in cells:
        invalid = r["count"]==6 and r["drawThree"] and r["initialCard"]=="commodity-only"
        if r["supported"]==invalid:
            raise ValueError(f"Engine inventory disagrees with independent setup predicate: {r}")
    return cells


def prepare(out,java):
    out.mkdir(parents=True,exist_ok=True)
    path = out/"manifest.json"
    if path.exists():
        raise ValueError("An immutable qualification manifest already exists")
    if not (out/"PROTOCOL.md").is_file():
        raise ValueError("Run directory must contain the final preregistration")
    runner = HERE/"arena.sh"
    classes, libraries = subprocess.check_output(["bash",str(runner),"classpath"],text=True).strip().split(":")
    runtime = out/"runtime"
    runtime.mkdir(exist_ok=True)
    shutil.copytree(classes,runtime/"classes",dirs_exist_ok=True)
    shutil.copytree(Path(libraries).parent,runtime/"lib",dirs_exist_ok=True)
    shutil.copytree(ROOT/"web/public/assets/automata",runtime/"assets",dirs_exist_ok=True)
    shutil.copytree(HERE/"arena",runtime/"source",dirs_exist_ok=True)
    shutil.copy2(__file__,out/"market_bids.py")
    shutil.copy2(runner,runtime/"arena.sh")
    files = [p for p in runtime.rglob("*") if p.is_file()] + [out/"PROTOCOL.md",out/"market_bids.py"]
    cells=inventory(runner)
    manifest = dict(created=dt.datetime.now(dt.timezone.utc).isoformat(),cells=cells,
        hashes={str(p.relative_to(out)):digest(p) for p in files}, java=str(java.resolve()),
        baseCommit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        javaVersion=subprocess.check_output([str(java),"--version"],text=True).strip())
    dump(path,manifest)
    return manifest


def check(out):
    m=json.loads((out/"manifest.json").read_text())
    if digest(Path(__file__))!=m["hashes"]["market_bids.py"]:
        raise ValueError("Run the frozen scheduler in the output directory")
    for k,v in m["hashes"].items():
        if digest(out/k)!=v:
            raise ValueError(f"Input changed since freeze: {k}")
    return m


def get(db,key):
    r=db.execute("SELECT value FROM meta WHERE key=?",(key,)).fetchone()
    return None if r is None else json.loads(r[0])


def put(db,key,v):
    with db:
        db.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   (key,json.dumps(v,sort_keys=True)))


def historical(c):
    return c["count"]==4 and not c["deckModification"] and c["initialCard"]=="any" and not c["immediateMasterArtDiscard"] and c["rebuiltMarkerBonus"]=="exclude"


def seed_for(stage,roster,cell,i):
    # Invertible within 39 bits, with a high bit that separates earlier big research banks and small seeds.
    mask=(1<<39)-1
    pos=((STAGES.index(stage)*2+ROSTERS.index(roster))*512+cell)*65536+i
    if not 0<=i<65536 or not 0<=cell<512:
        raise ValueError("Deal identity outside the reserved domain")
    v=((pos+0x3B7318125F)*0x5DEECE66D)&mask
    return (1<<39)+(v^(v>>20))


def request(c,stage,roster,cell,i,arm):
    seat=i%c["count"]
    adopters=[s for s in range(c["count"]) if s!=seat and roster=="adopting"]
    if arm: adopters.append(seat)
    return dict({k:c[k] for k in KEYS},adopters=sorted(adopters),seat=seat,
                seed=seed_for(stage,roster,cell,i))


def validate(req,r):
    if any(req[k]!=r.get(k) for k in KEYS+("seat","seed")) or set(req["adopters"])!=set(r.get("adopters",[])):
        raise ValueError("Receipt identity differs from its job")
    winners=r["winners"]
    expected=1/len(winners) if req["seat"] in winners else 0
    if r["stage"]!="FINISHED" or len(r["scores"])!=req["count"] or r["winShare"]!=expected or r["steps"]<1:
        raise ValueError("Incomplete terminal receipt or incorrect tie share")
    if not r["physicalInventoryVerified"] or len(r["seatIds"])!=req["count"]:
        raise ValueError("Unverified physical inventory or incorrect table size")
    if len(r["initialDealDigest"])!=64 or len(r["capitalSetupDigest"])!=64:
        raise ValueError("Missing deterministic deal or pre-token-purchase digest")
    if any(x for seat,x in enumerate(r["changedBids"]) if seat not in req["adopters"]):
        raise ValueError("An incumbent seat changed a token bid")
    if len(r["commandDigest"])!=64:
        raise ValueError("Invalid command trace digest")


def estimate(db,stage,roster,ids,cells,z):
    # Seat-stratified means; integer index modulo count identifies the seat in both arms.
    per_cell = []
    for cell in ids:
        nseat=cells[cell]["count"]
        rows=db.execute("""SELECT a.idx % ?,count(*),avg(a.win),avg(b.win),
            sum(b.win-a.win),sum((b.win-a.win)*(b.win-a.win))
            FROM games a JOIN games b USING(stage,roster,cell,idx)
            WHERE a.stage=? AND a.roster=? AND a.cell=? AND a.arm=0 AND b.arm=1
            GROUP BY a.idx % ?""",(nseat,stage,roster,cell,nseat)).fetchall()
        if len(rows)!=nseat or min(row[1] for row in rows)<2 or len({row[1] for row in rows})!=1:
            raise ValueError("Incomplete or unbalanced paired cell")
        means=[d/n for _,n,_,_,d,_ in rows]
        var=sum(max(0,q/n-(d/n)**2)/(n-1) for _,n,_,_,d,q in rows)/nseat**2
        per_cell.append((sum(r[1] for r in rows),fmean(r[2] for r in rows),fmean(r[3] for r in rows),fmean(means),var))
    pairs=sum(r[0] for r in per_cell)
    value=100*fmean(r[3] for r in per_cell)
    se=100*math.sqrt(sum(r[4] for r in per_cell))/len(ids)
    return dict(pairs=pairs,baseline=fmean(r[1] for r in per_cell),candidate=fmean(r[2] for r in per_cell),
                estimatePP=value,sePP=se,ci95PP=[value-1.959964*se,value+1.959964*se],lowerPP=value-z*se)


def validation_plan(ids,cells):
    plan={}
    for n in range(3,7):
        group=[i for i in ids if cells[i]["count"]==n]
        if group:
            repeats=n*math.ceil(max(60,2400/len(group))/n)
            for i in group:
                plan[i]=repeats
    return plan


def plan(stage,db,cells):
    if stage=="A":
        return {i:120 for i,c in enumerate(cells) if c["supported"]}
    if stage=="B":
        return {i:720 for i in get(db,"A")["nominees"]}
    ids=get(db,"B")["selected"]
    if stage=="fallback":
        if get(db,"C").get("4",{}).get("passes"):
            return {}
        ids=[i for i in ids if historical(cells[i])]
    return validation_plan(ids,cells)


def analyze(stage,db,cells,planned):
    ids=list(planned)
    if stage in ("A","B"):
        z=NORM.inv_cdf(1-.025/len(ids)) if ids else 0
        stats={i:estimate(db,stage,"incumbent",[i],cells,z) for i in ids}
        if stage=="A":
            counts={n:fmean(v["estimatePP"] for i,v in stats.items() if cells[i]["count"]==n)
                    for n in range(3,7)}
            nominees=[i for i,s in stats.items() if historical(cells[i]) or
                      s["estimatePP"] >= (0 if counts[cells[i]["count"]]>0 else 2)]
            return dict(nominees=nominees,stats=stats,countMean=counts)
        return dict(selected=[i for i,v in stats.items() if v["estimatePP"]>=1 and v["lowerPP"]>-5],
                    individuallyPositive=[i for i,v in stats.items() if v["lowerPP"]>0],stats=stats)
    groups={}
    for n in range(3,7):
        mask=[i for i in ids if cells[i]["count"]==n]
        if mask:
            stats={r:estimate(db,stage,r,mask,cells,NORM.inv_cdf(1-.025/5)) for r in ROSTERS}
            base=stats["incumbent"]
            passes=base["estimatePP"]>=1 and base["lowerPP"]>0 and stats["adopting"]["lowerPP"]>-2.5
            groups[str(n)]=dict(passes=passes,mask=mask,rosters=stats)
    return groups


class Engine:
    def __init__(self,cmd,log):
        self.cmd,self.log,self.proc=cmd,log,None

    async def play(self,q):
        if self.proc is None:
            self.proc=await asyncio.create_subprocess_exec(*self.cmd,stdin=asyncio.subprocess.PIPE,
                     stdout=asyncio.subprocess.PIPE,stderr=self.log,start_new_session=True,limit=1<<20)
        self.proc.stdin.write((json.dumps(q)+"\n").encode())
        await self.proc.stdin.drain()
        raw=await asyncio.wait_for(self.proc.stdout.readline(),180)
        if not raw: raise RuntimeError("Arena terminated before a terminal receipt")
        result=json.loads(raw)
        validate(q,result)
        return result

    async def close(self):
        if self.proc:
            if self.proc.returncode is None:
                with contextlib.suppress(ProcessLookupError): self.proc.terminate()
                try:
                    await asyncio.wait_for(self.proc.wait(),3)
                except asyncio.TimeoutError:
                    with contextlib.suppress(ProcessLookupError): self.proc.kill()
                    await self.proc.wait()
            self.proc=None


async def bank(db,stage,cells,planned,engines):
    rosters=ROSTERS if stage in ("C","fallback") else ROSTERS[:1]
    total=2*sum(planned.values())*len(rosters)
    put(db,"active",dict(stage=stage,plannedGames=total,cells=len(planned)))
    done=set(db.execute("SELECT roster,cell,idx,arm FROM games WHERE stage=?",(stage,)))
    # Interleave counts/cells while retaining complete pairs across each restart.
    jobs=((r,c,i,a) for i in range(max(planned.values(),default=0))
          for c,samples in planned.items() if i<samples for r in rosters for a in (0,1)
          if (r,c,i,a) not in done)
    async def play(engine):
        for r,c,i,a in jobs:
            q=request(cells[c],stage,r,c,i,a)
            for attempt in range(3):
                try:
                    g=await engine.play(q)
                    break
                except (OSError,ValueError,RuntimeError,asyncio.TimeoutError) as ex:
                    print(f"Failed arena attempt {attempt+1} at {stage}/{r}/{c}/{i}/{a}: {ex}",file=sys.stderr,flush=True)
                    await engine.close()
                    if attempt==2: raise
            focal=q["seat"]
            db.execute("INSERT INTO games VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (stage,r,c,i,a,q["seed"],g["winShare"],g["commandDigest"],g["steps"],
                        g["turns"],g["changedBids"][focal],g["bidOpportunities"][focal],time.time(),
                        g["initialDealDigest"],g["capitalSetupDigest"]))
            db.commit()
    tasks=[asyncio.create_task(play(e)) for e in engines]
    try:
        await asyncio.gather(*tasks)
    finally:
        for t in tasks: t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
    recorded=db.execute("SELECT count(*) FROM games WHERE stage=?",(stage,)).fetchone()[0]
    if recorded!=total: raise ValueError(f"Stage {stage} expected {total} outcomes, got {recorded}")
    unmatched=db.execute("""SELECT count(*) FROM games a JOIN games b USING (stage,roster,cell,idx)
      WHERE a.stage=? AND a.arm=0 AND b.arm=1 AND
      (a.seed!=b.seed OR a.initialDigest!=b.initialDigest OR a.preTokenDigest!=b.preTokenDigest)""",(stage,)).fetchone()[0]
    if unmatched: raise ValueError(f"{unmatched} paired deals started with different opening histories")


async def run(out,manifest,db,workers):
    if workers<1: raise ValueError("At least one JVM worker is required")
    runtime=out/"runtime"
    cmd=[manifest["java"],"-Xms64m","-Xmx640m","-XX:ActiveProcessorCount=1","-XX:+UseSerialGC",
         "-cp",f"{runtime/'classes'}:{runtime/'lib'}/*","CampaignArena",str(runtime/"assets")]
    cells=manifest["cells"]
    identity=digest(out/"manifest.json")
    if get(db,"manifest") not in (None,identity):
        raise ValueError("Qualification ledger and manifest do not match")
    put(db,"manifest",identity)
    with (out/"arena.stderr").open("ab") as log:
        engines=[Engine(cmd,log) for _ in range(workers)]
        try:
            for stage in STAGES:
                if get(db,stage) is None:
                    planned=plan(stage,db,cells)
                    await bank(db,stage,cells,planned,engines)
                    result=analyze(stage,db,cells,planned)
                    put(db,stage,result)
                    dump(out/f"bank-{stage}.json",result)
                    print(f"Closed {stage} at {dt.datetime.now(dt.timezone.utc).isoformat()}",flush=True)
            put(db,"active",None)
            put(db,"finished",True)
        finally:
            await asyncio.gather(*(e.close() for e in engines))


def result_rows(db,cells):
    A,B,C,F=[get(db,s) for s in STAGES]
    released={i for group in [*C.values(),*F.values()] if group["passes"] for i in group["mask"]}
    direct=set(B["individuallyPositive"])
    bmask=set(B["selected"])
    seen=set(A["nominees"])
    for i,c in enumerate(cells):
        status="unsupported" if not c["supported"] else (
            "screened-out" if i not in seen else "cell-check-failed" if i not in bmask else
            "count-check-failed" if i not in released else "direct-gain" if i in direct else "group-gain")
        a=A["stats"].get(str(i),{})
        b=B["stats"].get(str(i),{})
        yield dict(**c,eligible=i in released,evidence=status,screenPP=a.get("estimatePP"),
                   cellPP=b.get("estimatePP"),cellLowerPP=b.get("lowerPP"))


def publish(out,db,cells):
    import csv
    rows=list(result_rows(db,cells))
    path=out/"cells.csv"
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",newline="") as fp:
        writer=csv.DictWriter(fp,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)
    dump(out/"qualified-settings.json",[{k:r[k] for k in KEYS} for r in rows if r["eligible"]])
    lines=["# Market bid qualification","","Whole-game focal win share against frozen Hard opponents and "
           "fully adopting bid-only opponents. Differences and one-sided adjusted lower bounds are percentage "
           "points. The independently frozen routing mask receives an equal weight per setup and seat.","",
           "| Bank | Seats | Routed candidate cells | Pairs per roster | Released gain (lower) | Adopting gain (lower) | Pass |",
           "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for stage in ("C","fallback"):
        for n,group in get(db,stage).items():
            a=group["rosters"]["incumbent"]; b=group["rosters"]["adopting"]
            lines.append(f"| {stage} | {n} | {len(group['mask'])} | {a['pairs']:,} | "
                         f"{a['estimatePP']:+.2f} ({a['lowerPP']:+.2f}) | "
                         f"{b['estimatePP']:+.2f} ({b['lowerPP']:+.2f}) | {group['passes']} |")
    lines.extend(["","[Per-cell qualification and routing decisions](cells.csv) · "
                  "[Machine-readable routing mask](qualified-settings.json) · [Frozen protocol](PROTOCOL.md)"])
    (out/"QUALIFICATION.md").write_text("\n".join(lines)+"\n")


def status(db):
    now=time.time()
    rows=list(db.execute("SELECT stage,count(*),min(completed),max(completed) FROM games GROUP BY stage"))
    recent=db.execute("SELECT min(completed),max(completed),count(*) FROM (SELECT completed FROM games ORDER BY rowid DESC LIMIT 4096)").fetchone()
    return dict(time=dt.datetime.now(dt.timezone.utc).isoformat(),active=get(db,"active"),
                closed=[s for s in STAGES if get(db,s) is not None],games={s:n for s,n,_,_ in rows},
                gamesPerHour=round(3600*(recent[2]-1)/(recent[1]-recent[0]),1)
                if recent[2]>1 and recent[1]>recent[0] else None,
                secondsSinceLast=round(now-max(row[3] for row in rows)) if rows else None,
                finished=bool(get(db,"finished")))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","run","status","report"))
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--java",type=Path,default=Path(shutil.which("java") or "java"))
    p.add_argument("--workers",type=int,default=8)
    a=p.parse_args()
    out=a.output.resolve()
    if a.action=="prepare":
        prepare(out,a.java)
        return
    ledger=out/"qualification.sqlite3"
    if a.action in ("status","report"):
        with contextlib.closing(sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True)) as db:
            if a.action=="status": print(json.dumps(status(db),indent=2))
            elif get(db,"finished"): publish(out,db,json.loads((out/"manifest.json").read_text())["cells"])
            else: raise ValueError("The final routing mask requires all four stage closures")
        return
    with (out/"writer.lock").open("a") as lock, contextlib.closing(sqlite3.connect(ledger)) as db:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        manifest=check(out)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
           CREATE TABLE IF NOT EXISTS games(stage TEXT,roster TEXT,cell INTEGER,idx INTEGER,arm INTEGER,
             seed INTEGER,win REAL,digest TEXT,steps INTEGER,turns INTEGER,overrides INTEGER,
             opportunities INTEGER,completed REAL,initialDigest TEXT,preTokenDigest TEXT,UNIQUE(stage,roster,cell,idx,arm));""")
        asyncio.run(run(out,manifest,db,a.workers))
        publish(out,db,manifest["cells"])


if __name__=="__main__":
    main()
