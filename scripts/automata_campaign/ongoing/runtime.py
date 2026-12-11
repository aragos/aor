"""Bind reproducible research runtimes to the tested production selector for every setup."""

import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, timeout=45).strip()


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def setup_key(setup):
    return json.dumps(setup, sort_keys=True, separators=(",", ":"))


def route_examples(policies):
    """Select nearest neighboring settings across each count's actual controller boundary."""
    examples = []
    for count in range(3, 7):
        scoped = [s for s in policies.values() if s["setup"]["count"] == count]
        active = [s for s in scoped if s["market"]]
        predecessor = [s for s in scoped if not s["market"]]
        if active and predecessor:
            examples.extend(
                min(
                    ((a, b) for a in active for b in predecessor),
                    key=lambda pair: sum(
                        v != pair[1]["setup"][k] for k, v in pair[0]["setup"].items()
                    ),
                )
            )
        else:
            examples.append(scoped[0])
        represented = {site["version"] for site in examples if site["setup"]["count"] == count}
        for site in scoped:
            if site["version"] not in represented:
                examples.append(site)
                represented.add(site["version"])
    return examples


def check_route_games(cli, pack, policies):
    """Exercise each represented controller for each player count before worker activation."""
    records = []
    # These public smoke seeds are outside the ongoing campaign's upper-sixteenth namespace.
    # They are sign/legality checks and never enter an experimental bank.
    with subprocess.Popen(
        [*cli, "ResearchPair", str(pack / "assets")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as runner:
        def play(site, rule, seed):
            request = dict(game=dict(site["setup"], seed=seed, seat=0), version=site["version"],
                           market=site["market"], rule=rule)
            runner.stdin.write(setup_key(request) + "\n")
            runner.stdin.flush()
            receipt = json.loads(runner.stdout.readline())
            if any(receipt[k] != v for k, v in request.items()) or receipt["asset"] != site["asset"]:
                raise ValueError("Runtime route smoke returned a different setting or controller")
            return receipt

        try:
            for site in route_examples(policies):
                if site["version"] == "aor-hard-2026-12-11-1":
                    adopted_rule = {"family": "cash-card-surplus", "threshold": 30}
                    receipt = play(site, adopted_rule, 279133014169373)
                    if receipt["first"] or receipt["controlDigest"] != receipt["candidateDigest"]:
                        raise ValueError("Reapplying the released six-seat card rule changed play")
                    records.append(receipt)
                for repeat in range(4):
                    seed = (14 << 44) + 71 * site["setup"]["count"] + repeat
                    receipt = play(site, {"family": "card-cash-reserve", "threshold": 25}, seed)
                    if not all(n > 0 for n in receipt["incumbentBidOpportunities"]):
                        raise ValueError(
                            "Every seat must experience initiative bidding in the smoke game"
                        )
                    changed = sum(receipt["incumbentChangedBids"])
                    if bool(changed) != bool(receipt["incumbentFirstChange"]):
                        raise ValueError(
                            "Incumbent's first bid receipt disagrees with its change count"
                        )
                    records.append(receipt)
                    if bool(changed) == site["market"]:
                        break
                    if not site["market"]:
                        raise ValueError("Held-out setup changed a released predecessor bid")
                else:
                    raise ValueError(
                        "Could not witness a qualified bid change on the fixed smoke seeds"
                    )
            standard = dict(count=3, map="standard", drawThree=False, deckModification=False,
                            initialCard="any", immediateMasterArtDiscard=False, rebuiltMarkerBonus="exclude")
            offer = play(policies[setup_key(standard)], {"family": "payout-return-floor", "threshold": 15}, 690717123003)
            change = offer["first"]
            if (not change or change["decision"] != "agreement"
                    or change["ordinary"]["operation"] not in {"ACCEPT", "COUNTER"}
                    or change["candidate"]["operation"] != "DECLINE"
                    or offer["controlDiscussionDigest"] == offer["candidateDiscussionDigest"]
                    or not offer["controlAgreementCounts"].get("PROMISED_PLAY")):
                raise ValueError("Agreement experiment did not change a reply at its public prefix")
            records.append(offer)
        finally:
            runner.stdin.close()
    if runner.returncode:
        raise ValueError("Release-bound route smoke did not close cleanly")
    (pack / "route-smoke.json").write_text(json.dumps(records, sort_keys=True, indent=2) + "\n")


def share_frozen_inputs(runtimes, pack, files):
    """Reuse read-only library and asset files from published packs on the same filesystem."""
    pending = {name for name in files if name.startswith(("lib/", "assets/"))}
    for name in pending:
        path = pack / name
        path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)

    link = pack.parent / "shared-input"
    for manifest_file in runtimes.glob("*/*/manifest.json"):
        donor = manifest_file.parent
        if not re.fullmatch("[0-9a-f]{64}", donor.name):
            continue
        for name in tuple(pending):
            source = donor / name
            try:
                attributes = source.lstat()
            except FileNotFoundError:
                continue
            target = pack / name
            wanted = target.stat()
            if attributes.st_mode != wanted.st_mode or attributes.st_size != wanted.st_size:
                continue
            try:
                os.link(source, link, follow_symlinks=False)
            except OSError as error:
                if error.errno in (errno.EXDEV, errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.ENOENT):
                    continue  # The private, verified copy is already in place.
                raise
            if link.lstat().st_mode != wanted.st_mode or sha256(link) != files[name]:
                link.unlink()
                continue
            link.replace(target)
            pending.remove(name)
        if not pending:
            break


def install(home, repo, release, libs, assets, java_home, parity, attestation):
    full = git(repo, "rev-parse", "--verify", release + "^{commit}")
    proof = json.loads(attestation.read_text())
    check = json.loads(parity.read_text())
    jars = {p.name: sha256(p) for p in sorted(libs.glob("*.jar"))}
    if not jars or not list(libs.glob("server*.jar")):
        raise ValueError("Supply the built production server distribution")
    if (
        proof["release"] != full
        or proof["paritySha256"] != sha256(parity)
        or proof["libraries"] != jars
    ):
        raise ValueError(
            "Release revision, parity report or JVM distribution differs from tested artifacts"
        )
    if check.get("mismatches") != 0 or any(
        check.get("byCount", {}).get(str(n), {}).get("hostedDecisions", 0) <= 0 for n in range(3, 7)
    ):
        raise ValueError(
            "Registration requires zero-mismatch browser/hosted parity for all four seat counts"
        )
    if not check.get("agreementWrites") or not check.get("promisedPlays"):
        raise ValueError("Registration requires agreement decisions and promised plays matching the browser")
    if check.get("releaseBase") != full or not check.get("passed"):
        raise ValueError("Parity results must pass against the exact registered production release")
    for file in (HERE.parent / "arena").glob("*.java"):
        digests = {d for name, d in check["sha256"].items() if Path(name).name == file.name}
        if digests != {sha256(file)}:
            raise ValueError(
                f"Research arena source differs from approved parity evidence: {file.name}"
            )
    dest = home / "runtimes" / full
    dest.mkdir(parents=True, exist_ok=True)
    java = str((java_home / "bin/java").resolve())
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        pack = Path(tmp) / "pack"
        classes = pack / "classes"
        classes.mkdir(parents=True)
        shutil.copytree(libs, pack / "lib")
        shutil.copytree(assets, pack / "assets")
        shutil.copy2(parity, pack / "parity.json")
        shutil.copy2(attestation, pack / "attestation.json")
        subprocess.run(
            [
                java_home / "bin/javac",
                "--release",
                "21",
                "-proc:none",
                "-cp",
                str(pack / "lib/*"),
                "-d",
                str(classes),
                *sorted((HERE.parent / "arena").glob("*.java")),
                HERE / "ResearchPair.java",
                HERE / "ReviewReplay.java",
                HERE / "ProductionProbe.java",
            ],
            check=True,
        )
        cli = [
            java,
            "-XX:ActiveProcessorCount=1",
            "-XX:+UseSerialGC",
            "-Xmx384m",
            "-cp",
            str(classes) + os.pathsep + str(pack / "lib/*"),
        ]
        inventory = subprocess.check_output([*cli, "CampaignArena", "inventory"], text=True)
        setups = [
            {k: v for k, v in s.items() if k != "supported"}
            for l in inventory.splitlines()
            if (s := json.loads(l))["supported"] and s["rebuiltMarkerBonus"] == "exclude"
        ]
        records = subprocess.check_output(
            [*cli, "ProductionProbe"], text=True, input="".join(setup_key(s) + "\n" for s in setups)
        )
        policies = {setup_key(s["setup"]): s for l in records.splitlines() if (s := json.loads(l))}
        for policy in policies.values():
            policy["agreements"] = True
        if set(policies) != {setup_key(s) for s in setups}:
            raise ValueError("Production probe omitted a supported setup")
        for file, digest in {(s["path"], s["asset"]) for s in policies.values()}:
            raw = subprocess.check_output(
                ["git", "-C", str(repo), "show", f"{full}:web/public/assets/automata/{file}"]
            )
            if (
                hashlib.sha256(raw).hexdigest() != digest
                or sha256(pack / "assets" / file) != digest
            ):
                raise ValueError("Released and researcher checkpoint asset differ: " + file)
        mask = "server/src/main/resources/automata/market-bids-2026-12-07.json"
        has_mask = (
            subprocess.run(
                ["git", "-C", str(repo), "cat-file", "-e", f"{full}:{mask}"],
                stderr=subprocess.DEVNULL,
            ).returncode
            == 0
        )
        expected = (
            {setup_key(s) for s in json.loads(git(repo, "show", f"{full}:{mask}"))}
            if has_mask
            else set()
        )
        if expected.intersection(policies) != {k for k, s in policies.items() if s["market"]}:
            raise ValueError(
                "Compiled creation and decision routing disagrees with the exact released qualification mask"
            )
        check_route_games(cli, pack, policies)
        (pack / "setups.json").write_text(json.dumps(policies, sort_keys=True))
        manifest = {
            "release": full,
            "java": java,
            "files": {
                str(p.relative_to(pack)): sha256(p) for p in sorted(pack.rglob("*")) if p.is_file()
            },
        }
        (pack / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        identity = sha256(pack / "manifest.json")
        packdir = dest / identity
        with (home / "runtime-publication.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not packdir.exists():
                share_frozen_inputs(dest.parent, pack, manifest["files"])
                pack.rename(packdir)
            active = Path(tmp) / "active"
            active.write_text(identity + "\n")
            active.replace(dest / "active")
    return full


def manifest(home, release, identity=None):
    release_dir = home / "runtimes" / release
    identity = identity or (release_dir / "active").read_text().strip()
    if not re.fullmatch("[a-f0-9]{64}", identity):
        raise ValueError("Invalid runtime identifier")
    pack = release_dir / identity
    path = pack / "manifest.json"
    if sha256(path) != identity:
        raise ValueError("Frozen runtime manifest has changed")
    m = json.loads(path.read_text())
    actual = {
        str(p.relative_to(pack)): sha256(p)
        for p in sorted(pack.rglob("*"))
        if p.is_file() and p != path
    }
    if actual != m["files"] or release != m["release"]:
        raise ValueError("Frozen research runtime has changed")
    return pack, m


def incumbent_inputs(home, release, identity, setup):
    """Compare registered executable inputs across releases without using release-specific proof bytes."""
    if not re.fullmatch("[a-f0-9]{64}", identity):
        raise ValueError("Invalid runtime identifier")
    pack = home / "runtimes" / release / identity
    manifest_file = pack / "manifest.json"
    if sha256(manifest_file) != identity:
        raise ValueError("Frozen runtime manifest has changed")
    manifest = json.loads(manifest_file.read_text())
    settings = pack / "setups.json"
    if manifest["release"] != release or sha256(settings) != manifest["files"]["setups.json"]:
        raise ValueError("Frozen release or setup inventory has changed")
    policy = json.loads(settings.read_text())[setup]
    executable = {
        name: digest
        for name, digest in manifest["files"].items()
        if name.startswith("lib/") or name.startswith("classes/")
    }
    if not executable:
        raise ValueError("Frozen runtime contains no executable inputs")
    return hashlib.sha256(
        setup_key([executable, policy["version"], policy["market"], policy["asset"]]).encode()
    ).hexdigest()


def current_release(repo):
    reference = "refs/heads/release"
    result = git(repo, "ls-remote", "--exit-code", "origin", reference).split()
    if len(result) != 2 or result[1] != reference or not re.fullmatch("[0-9a-f]{40}", result[0]):
        raise ValueError("Could not establish the repository's current release")
    return result[0]
