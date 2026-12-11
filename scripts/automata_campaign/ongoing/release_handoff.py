"""Register new live releases for the campaign without deploying or changing game data."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

import model_review
import runtime

REPOSITORY_TIMEOUT = 60
RETRY_SECONDS = 1800


def live_deploy(revision, config):
    prompt = f"""Use the Render read-only deploy-list tool for workspace {config['renderWorkspace']}
and service {config['renderService']}. Return JSON with revision, deployment and status
from the latest live deployment. The expected revision is {revision}. If it differs
or the service cannot be read, return the observed values or empty strings.
Do not run shell commands, change resources, use cached results or promote a deploy."""
    with tempfile.TemporaryDirectory(prefix="aor-render-check-") as folder:
        directory = Path(folder)
        answer = directory / "live.json"
        schema = directory / "schema.json"
        keys = ("revision", "deployment", "status")
        schema.write_text(json.dumps({"type": "object", "required": list(keys),
                                      "additionalProperties": False,
                                      "properties": {key: {"type": "string"} for key in keys}}))
        # Use the existing account connection. The model only reads deploy metadata.
        result = subprocess.run(
            ["codex", "--no-daemon", "-a", "never", "-s", "read-only", "-C", str(directory),
             "exec", "--ephemeral", "--skip-git-repo-check", "--json",
             "--output-schema", str(schema), "-o", str(answer), "-"],
            input=prompt, text=True, stdout=subprocess.PIPE, check=True, timeout=240,
        )
        evidence = json.loads(answer.read_text())
        for line in result.stdout.splitlines():
            event = json.loads(line)
            item = event.get("item", {})
            if (event.get("type") == "item.completed" and item.get("type") == "mcp_tool_call"
                    and item.get("tool", "").split(".")[-1] in {
                        "list_deploys", "render_list_deploys", "mcp__codex_apps__render_list_deploys"
                    }):
                if tool_confirms(item.get("result") or {}, evidence):
                    return evidence
        raise ValueError("The scheduled check could not corroborate the deploy in the Render tool receipt.")


def tool_confirms(result, evidence):
    for item in result.get("content", ()):
        try:
            records, _ = json.JSONDecoder().raw_decode(item.get("text", "").lstrip())
        except ValueError:
            continue
        if not isinstance(records, list):
            continue
        for record in records:
            if (record.get("id") == evidence["deployment"]
                    and record.get("commit", {}).get("id") == evidence["revision"]
                    and record.get("status") == evidence["status"] == "live"):
                return True
    return False


def verified_deploy(evidence, revision):
    return (evidence["revision"] == revision and evidence["status"] == "live"
            and re.fullmatch(r"dep-[a-z0-9]+", evidence["deployment"]) is not None)


def overlay_tools(checkout, tools):
    target = checkout / "scripts/automata_campaign"
    for child in ("arena", "arena_parity", "ongoing", "callisto"):
        shutil.copytree(tools / child, target / child, dirs_exist_ok=True)
    shutil.copy2(tools / "arena.sh", target / "arena.sh")
    return target


def build(home, repo, revision, config, evidence):
    directory = home / "release-handoffs" / revision
    checkout = directory / "checkout"
    if not checkout.is_dir():
        subprocess.run(["git", "-C", repo, "fetch", "origin", "refs/heads/release"],
                       check=True, timeout=REPOSITORY_TIMEOUT)
        subprocess.run(["git", "-C", repo, "worktree", "add", "--detach", checkout, revision],
                       check=True, timeout=REPOSITORY_TIMEOUT)
    if runtime.git(checkout, "rev-parse", "HEAD") != revision:
        raise ValueError("The prepared handoff checkout does not match the verified revision.")
    agreements = (checkout / "server/src/main/kotlin/dev/aragos/aor/AgreementSession.kt").is_file()
    source = Path(config["agreementTools" if agreements else "releaseTools"])
    tools = overlay_tools(checkout, source)
    subprocess.run(["./gradlew", ":server:installDist", ":ai:jsBrowserProductionLibraryDistribution"],
                   cwd=checkout, check=True, timeout=1200)
    jdk = Path(config["jdk"])
    parity = directory / "parity"
    libs = checkout / "server/build/install/server/lib"
    js = checkout / "ai/build/dist/js/productionLibrary/aor-ai.mjs"
    candidate = checkout / "ai/build/libs/ai-jvm.jar"
    subprocess.run(
        ["python3", "-B", tools / "arena_parity/check.py", "--release-lib", libs, "--release-js", js,
         "--candidate-jar", candidate, "--output", parity, "--jdk", jdk],
        cwd=checkout, check=True, timeout=900,
    )
    if runtime.current_release(repo) != revision:
        raise ValueError("The release changed during attestation; verify the new release before registering.")
    subprocess.run(
        ["python3", "-B", tools / "ongoing/ongoing.py", "--home", home, "register", "--repo", repo,
         "--release", revision, "--server-lib", libs, "--assets", checkout / "web/public/assets/automata",
         "--jdk", jdk, "--parity", parity / "parity.json", "--attestation", parity / "attestation.json"],
        check=True, timeout=900,
    )
    inventory = json.loads((parity / "parity.json").read_text())
    capabilities = inventory["decisionTypes"] + (["agreement"] if inventory.get("agreementWrites") else [])
    record = {**evidence, "capabilities": sorted(set(capabilities)), "finished": time.time()}
    model_review.write_json(directory / "registered.json", record)


def stage_remote(home, revision, config):
    if not config.get("remoteHost"):
        return
    pack, manifest = runtime.manifest(home, revision)
    if (home / "remote-runtimes" / pack.name / "parity.json").is_file():
        return
    # Use the same source family and leased transport as registration.
    policies = json.loads((pack / "setups.json").read_text())
    source = Path(config["agreementTools" if any(site.get("agreements")
                                                for site in policies.values()) else "releaseTools"])
    subprocess.run(["python3", "-B", source / "ongoing/stage_pair_workers.py", "--home", home,
                    "--release", revision, "--host", config["remoteHost"]],
                   check=True, timeout=1500)


def check(home):
    config = json.loads((home / "handoff.json").read_text())
    queue = home / "release-handoffs"
    queue.mkdir(mode=0o700, exist_ok=True)
    with (queue / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        repo = Path((home / "repository").read_text().strip())
        revision = runtime.current_release(repo)
        directory = queue / revision
        directory.mkdir(exist_ok=True)
        active = home / "runtimes" / revision / "active"
        attempt = directory / ("remote-attempt.json" if active.is_file() else "attempt.json")
        if attempt.is_file() and time.time() - attempt.stat().st_mtime < RETRY_SECONDS:
            return
        if active.is_file():
            identity = active.read_text().strip()
            if (home / "remote-runtimes" / identity / "parity.json").is_file():
                return
            model_review.write_json(attempt, {"started": time.time()})
            stage_remote(home, revision, config)
            return
        model_review.write_json(attempt, {"started": time.time()})
        evidence = live_deploy(revision, config)
        model_review.write_json(directory / "deploy-check.json", evidence)
        if verified_deploy(evidence, revision):
            build(home, repo, revision, config, evidence)
            stage_remote(home, revision, config)
        else:
            # A healthy previous deployment is expected while Render builds the new one.
            # Check again on the next scheduled poll.
            attempt.unlink()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--verify", help="Read Render deploy metadata for a revision without building.")
    args = parser.parse_args()
    if args.verify:
        evidence = live_deploy(args.verify, json.loads((args.home / "handoff.json").read_text()))
        print(json.dumps(evidence))
        if not verified_deploy(evidence, args.verify):
            raise SystemExit(1)
    else:
        check(args.home.resolve())
