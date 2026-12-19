"""Combine complementary, observed decisions when fewer authored mechanisms are available."""
from contextlib import closing
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3

from campaign import HERE, ROSTER, read
from summary import title


def mechanism(root, folder, cfg, name):
    if name.startswith(("ChallengerCombine","ChallengerFocus")):
        return None
    if name in ROSTER:
        return [], "", f"HumanStrategy.{name}.choose(work, baseline)"
    paths = [HERE/"challengers"/(name+".java"),
             root/"exploration/challengers"/(name+".java"), root/"exploration/scouts"/(name+".java")]
    path = next((p for p in paths if p.is_file()), None)
    if path is None:
        return None
    src = path.read_text()
    declaration = f"public final class {name} implements ChallengerPolicy"
    if src.count(declaration) != 1:
        return None
    # Preserve the complete self-contained mechanism as an inner class of this new policy.
    imports = re.findall(r"^import [^;]+;", src, re.M)
    body = re.sub(r"^import [^;]+;", "", src, flags=re.M).strip()
    body = body.replace(declaration, f"private static final class {name} implements ChallengerPolicy", 1)
    return imports, body, f"new {name}().apply(work, baseline)"


def alternatives(root, home, cfg):
    options = []
    for folder in [*map(Path, cfg.get("ancestors", [])), home]:
        spec = read(folder/"study.json")
        with closing(sqlite3.connect((folder/"results.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
            for name, raw in db.execute("SELECT strategy,result FROM decisions WHERE phase='discovery'"):
                matchups = json.loads(raw)["matchups"]
                hard, copies = matchups["HARD"]["gain"], matchups[name]["gain"]
                if max(hard, copies) <= 0 or name.startswith(("ChallengerCombine","ChallengerFocus")):
                    continue
                verbs = set()
                for left, right in db.execute("""SELECT DISTINCT json_extract(receipt,'$.first.hard'),
                        json_extract(receipt,'$.first.selected') FROM results WHERE strategy=?
                        AND phase='discovery' AND json_type(receipt,'$.first.selected')='text'""", (name,)):
                    verbs.update(s.split()[0] for s in (left,right) if s and s != "pass")
                rule = mechanism(root, folder, spec, name)
                if verbs and rule:
                    options.append((name, hard, copies, verbs, title(name,spec), rule))
    return options


def focus(root, home, cfg, target):
    """Isolate a public timing or action condition suggested by a closed experiment."""
    out = root/"exploration/combinations"
    out.mkdir(exist_ok=True)
    suggestions = []
    for folder in [*map(Path, cfg.get("ancestors", [])), home]:
        spec = read(folder/"study.json")
        with closing(sqlite3.connect((folder/"results.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
            for (name,) in db.execute("SELECT strategy FROM decisions WHERE phase='discovery'"):
                base = mechanism(root, folder, spec, name)
                if not base:
                    continue
                groups = {}
                deltas = []
                for raw, seed, seat in db.execute("SELECT receipt,seed,seat FROM results WHERE strategy=? "
                                                  "AND phase='discovery' AND rival='HARD'", (name,)):
                    row = json.loads(raw)
                    first = row["first"]
                    if not first:
                        continue
                    delta = row["candidate"]["winShare"] - row["control"]["winShare"]
                    deltas.append(delta)
                    turn = first["turn"] or 0
                    verb = first["hard"].split()[0]
                    guards = []
                    if turn > 0:
                        if turn <= 3:
                            guards.append(("in the first three turns", "turn >= 1 && turn <= 3"))
                        elif turn <= 6:
                            guards.append(("during turns four through six", "turn >= 4 && turn <= 6"))
                        else:
                            guards.append(("from turn seven onward", "turn >= 7"))
                    if re.fullmatch("[a-z-]+", verb):
                        guards.append((f"when Hard would {verb.replace('-', ' ')}",
                                       f'(baseline.equals("{verb}") || baseline.startsWith("{verb} "))'))
                    for guard in guards:
                        groups.setdefault(guard, []).append((delta,seed,seat))
                for (phrase, guard), observations in groups.items():
                    n = len(observations)
                    if n < 4 or len(deltas)-n < 4:
                        continue
                    total = sum(o[0] for o in observations)
                    lift = total/n - (sum(deltas)-total)/(len(deltas)-n)
                    if total <= 0 or lift < .05:
                        continue
                    identity = hashlib.sha256((name+"|"+guard).encode()).hexdigest()[:12]
                    policy = "ChallengerFocus"+identity
                    if (out/(policy+".java")).exists():
                        continue
                    witness = max(observations)
                    suggestions.append((lift,policy,base,title(name,spec),phrase,guard,witness))
    for _, name, base, label, phrase, guard, (_,seed,seat) in sorted(suggestions, key=lambda s:-s[0])[:target]:
        imports, body, expression = base
        source = "\n".join(imports) + f'''

/** Test {label} {phrase}. */
public final class {name} implements ChallengerPolicy {{
    {body}
    public String apply(ReleasedHard.Decision work, String baseline) {{
        Integer current = work.view().getTurnNumber();
        int turn = current == null ? 0 : current;
        if ({guard}) return {expression};
        return baseline;
    }}
}}
'''
        path = out/(name+".java")
        path.with_suffix(".probe.json").write_text(json.dumps(dict(seed=seed,seat=seat)))
        draft = path.with_suffix(".pending")
        draft.write_text(source)
        draft.replace(path)
    return min(target,len(suggestions))


def refill(root, home, cfg, target):
    if target <= 0:
        return
    target -= focus(root, home, cfg, (target+1)//2)
    if target <= 0:
        return
    out = root/"exploration/combinations"
    out.mkdir(exist_ok=True)
    pairs = [(a,b) for a,b in itertools.permutations(alternatives(root,home,cfg),2)
             if a[1]>0 and b[2]>0 and a[3].isdisjoint(b[3])]
    for a,b in sorted(pairs, key=lambda p: -(p[0][1]+p[1][2])):
        names = sorted([a[0],b[0]])
        identity = hashlib.sha256("/".join(names).encode()).hexdigest()[:12]
        name = "ChallengerCombine" + identity
        path = out/(name+".java")
        if path.exists():
            continue
        imports = sorted(set(a[5][0] + b[5][0]))
        body = "\n".join("    "+line for part in (a[5][1], b[5][1]) for line in part.splitlines())
        src = "\n".join(imports) + f'''

/** Combine {a[4]} with {b[4]}. */
public final class {name} implements ChallengerPolicy {{
{body}
    public String apply(ReleasedHard.Decision work, String baseline) {{
        String first = {a[5][2]};
        if (!first.equals(baseline)) return first;
        return {b[5][2]};
    }}
}}
'''
        draft = path.with_suffix(".pending")
        draft.write_text(src)
        draft.replace(path)
        target -= 1
        if target == 0:
            return
