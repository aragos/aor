"""Audit stored four-player traces and five-arm bids. Supply the completed study directory."""
from collections import Counter, defaultdict
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PAIRS = (("00","10"), ("01","11"))


def digest_offsets(entries):
    digest = hashlib.sha256()
    offsets = {digest.hexdigest(): 0}
    for n, line in enumerate(entries, 1):
        digest.update((line + "\n").encode())
        offsets[digest.hexdigest()] = n
    return offsets, digest.hexdigest()


def audit(root, query):
    bank = json.loads((root / "audit/audit.json").read_text())
    events = {}
    for game in bank["receipts"]:
        for control, treatment in PAIRS:
            key = f"{control}/{treatment}"
            difference = game["comparisons"][key]
            assert difference["decision"] == "buy-tokens"
            prefix = difference["historyPrefixSHA256"]
            seed = game["seed"]
            actor = game["seat"]
            event = {"seed": seed, "seat": actor+1, "turn": difference["turn"], "prefix": prefix,
                     "comparisons": [key], "rival_bids":
                     {f"p{int(c)+1}": int(v.split()[1]) for c,v in difference["unchangedSealedRivals"].items()}}
            before = []
            after = []
            for arm in (control, treatment):
                data = json.load(gzip.open(root/"audit"/f"{seed}-{arm}.json.gz"))
                entries = data["replay"]
                rows = data["trace"]
                offsets, terminal = digest_offsets(entries)
                assert terminal == game["games"][arm]["historySHA256"] == data["commandDigest"]
                i = next(i for i, row in enumerate(rows) if row["preDigest"] == prefix)
                batch = rows[i]
                assert batch["decision"] == "buy-tokens"
                start = offsets[prefix]
                next_choice = next(step for step in rows[i+1:] if step["decision"] != "choose-turn-position")
                end = offsets[next_choice["preDigest"]]
                before.append(query(entries[:start],actor))
                actual = query(entries[:end],actor)
                selected = next(m["selected"] for m in batch["moves"] if m["seat"] == actor)
                assert selected == difference["before" if arm == control else "after"]
                actual["bid"] = int(selected.split()[1])
                actual["tie_choices"] = [e for e in entries[start:end] if "choose-turn-position" in e]
                assert len(actual["order"]) == 4 and actual["rank"] > 0
                assert before[-1]["cash"] - actual["cash"] == abs(actual["bid"])
                assert actual["pool"] - before[-1]["pool"] == min(max(0,actual["bid"]), before[-1]["stock"])
                after.append(actual)
            assert before[0] == before[1]
            ordinary, modified = after
            event.update(pre=before[0], ordinary=ordinary, modified=modified,
                         cash_spared=modified["cash"]-ordinary["cash"],
                         pool_difference=modified["pool"]-ordinary["pool"],
                         initiative_places_earlier=ordinary["rank"]-modified["rank"])
            ident = (seed,prefix)
            if ident in events:
                previous = events[ident]
                assert ordinary == previous["ordinary"] and modified == previous["modified"]
                previous["comparisons"].append(key)
            else:
                events[ident]=event
    return list(events.values())


def describe(events):
    out = {}
    for name, subset in (("lower", [e for e in events if e["modified"]["bid"] < e["ordinary"]["bid"]]),
                         ("higher", [e for e in events if e["modified"]["bid"] > e["ordinary"]["bid"]])):
        places = [e["initiative_places_earlier"] for e in subset]
        cash = [e["cash_spared"] for e in subset]
        pool = [e["pool_difference"] for e in subset]
        out[name] = {"cases":len(subset), "earlier":sum(p>0 for p in places), "same":places.count(0),
                     "later":sum(p<0 for p in places), "cash_spared":sum(cash),
                     "cash_spared_range":[min(cash), max(cash)] if cash else [],
                     "pool_difference":sum(pool)}
    return out


def metrics(root):
    summary = json.loads((root/"bid-mechanism/summary.json").read_text())
    rows = defaultdict(list)
    db = sqlite3.connect((root/"bid-mechanism/games.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)
    for arm,receipt in db.execute("select arm,receipt from games"):
        rows[arm].append(json.loads(receipt)["bidMetrics"])
    db.close()
    stats={}
    for arm,items in rows.items():
        totals = dict(sum((Counter(r) for r in items),Counter()))
        raw = summary["bidMetrics"][arm]
        assert len(items)==2048 and all(totals.get(k,0)==v for k,v in raw.items())
        records = {"cap":("eligibleCap",None), "decreases":("decreases","downwardTokens"),
                   "increases":("increases","upwardTokens")}
        stats[arm]={"decisions":raw["decisions"],"deals":len(items),
                    "any_change_deals":sum(bool(r["decreases"]+r["increases"]) for r in items)}
        for name,(key,delta) in records.items():
            stats[arm][name]={"decisions":raw[key],"deals":sum(r[key]>0 for r in items),
                "percent_bids":100*raw[key]/raw["decisions"],
                "median_per_deal":statistics.median(r[key] for r in items)}
            if delta:
                stats[arm][name]["bid_units"]=raw[delta]
                stats[arm][name]["mean_units_per_changed_bid"]=raw[delta]/raw[key] if raw[key] else None
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("study",type=Path)
    args=p.parse_args()
    root=args.study.resolve()
    source=HERE/"ReplayWindow.java"
    with tempfile.TemporaryDirectory() as tmp:
        jars=str(root/"runtime/lib/*")
        subprocess.run(["javac","--release","21","-cp",jars,"-d",tmp,source],check=True)
        with subprocess.Popen(["java","-XX:ActiveProcessorCount=1","-Xmx256m","-cp",f"{tmp}:{jars}",
                               "ReplayWindow"], stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
            def query(entries,seat):
                proc.stdin.write(json.dumps({"entries":entries,"seat":seat})+"\n")
                proc.stdin.flush()
                return json.loads(proc.stdout.readline())
            events=audit(root,query)
            proc.stdin.close()
            if proc.wait()!=0:raise RuntimeError("Replay window parser failed")
    out={"unique_prefixes":len(events), "independent_deals":len({e["seed"] for e in events}),
         "replays":32,"paired_first_bid_changes":sum(len(e["comparisons"]) for e in events),
         "bid_only_first":describe([e for e in events if "00/10" in e["comparisons"]]),
         "unique_contexts":describe(events),"first_changes":events,"five_arm_metrics":metrics(root)}
    target=root/"bid-audit"
    target.mkdir(exist_ok=True)
    (target/"summary.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":
    main()
