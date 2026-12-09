"""Attest a new analysis adapter without modifying any open trial's frozen runtime."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import model_review
import runtime

HERE = Path(__file__).resolve().parent


def install(home, release, refresh=False):
    original, record = runtime.manifest(home, release)
    if (original / "classes/ReviewReplay.class").is_file() and not refresh:
        return original
    with tempfile.TemporaryDirectory(dir=original.parent) as directory:
        candidate = Path(directory) / "pack"
        shutil.copytree(original, candidate, copy_function=os.link)
        # Compilation must not modify the hard-linked original class or manifest.
        for pattern in ("ReviewReplay*.class", "ResearchPair*.class"):
            for compiled in (candidate / "classes").glob(pattern):
                compiled.unlink()
        proof = candidate / "manifest.json"
        proof.unlink()
        java = Path(record["java"])
        classpath = os.pathsep.join((str(candidate / "classes"), str(candidate / "lib/*")))
        subprocess.run([java.with_name("javac"), "--release", "21", "-proc:none", "-cp", classpath,
                        "-d", candidate / "classes", HERE / "ResearchPair.java", HERE / "ReviewReplay.java"],
                       check=True)
        manifest = dict(record, files={
            str(path.relative_to(candidate)): runtime.sha256(path)
            for path in sorted(candidate.rglob("*")) if path.is_file()
        })
        proof.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")

        with closing(model_review.connect_readonly(home)) as db:
            samples = db.execute(
                """SELECT b.receipt FROM pairs b JOIN trials t ON t.id=b.trial
                   WHERE t.id IN (SELECT MAX(q.id) FROM trials q JOIN proposals p ON p.id=q.proposal
                     WHERE q.release=? AND q.closed IS NOT NULL GROUP BY json_extract(p.rule,'$.family'))
                     AND b.idx=0""", (release,),
            ).fetchall()
        if not samples:
            raise ValueError("Review replay registration requires a closed receipt from this release.")
        receipts = [json.loads(row["receipt"]) for row in samples]
        requests = [{key: r[key] for key in ("game", "market", "rule", "version")} for r in receipts]
        review = model_review.arena_receipts(candidate, manifest, requests)
        for original_receipt, replay in zip(receipts, review):
            if replay["control"]["digest"] != original_receipt["controlDigest"]:
                raise ValueError("The review adapter changed a registered incumbent replay.")
        paired = subprocess.check_output(
            [java, "-Xmx384m", "-XX:ActiveProcessorCount=1", "-cp", classpath,
             "ResearchPair", candidate / "assets"],
            text=True, input="".join(json.dumps(q) + "\n" for q in requests), timeout=240,
        )
        if [json.loads(line) for line in paired.splitlines()] != receipts:
            raise ValueError("The updated paired adapter changed a completed research receipt.")
        destination = original.parent / runtime.sha256(proof)
        if not destination.exists():
            candidate.rename(destination)
        pointer = Path(directory) / "active"
        pointer.write_text(destination.name + "\n")
        pointer.replace(original.parent / "active")
        return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    print(install(args.home.resolve(), args.release, args.refresh))
