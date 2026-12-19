"""One bounded pass of the per-campaign macOS notifier. Runs independently of gameplay."""
from datetime import datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from zoneinfo import ZoneInfo

import briefing
import gmail
import health


EASTERN = ZoneInfo("America/New_York")


def save(path, value):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def read_status(root):
    try:
        data = briefing._read(root / "status.json")
        for field in ("updated", "started", "deadline", "limit", "charged"):
            if type(data[field]) not in (int, float):
                return {}
        if not all(isinstance(data[key], dict) for key in ("banks", "completedExecutions")):
            return {}
        if isinstance(data["state"], str):
            return data
    except (ValueError, KeyError, OSError, TypeError):
        pass
    return {}


def coordinator(label):
    job = f"gui/{os.getuid()}/{label}"
    result = subprocess.run(["/bin/launchctl", "print", job], text=True,
                            capture_output=True, timeout=10)
    return result.returncode == 0 and "state = running" in result.stdout


def enqueue(state, kind, subject, body, now, *, snapshot=None):
    """A stable reference lets the next invocation check Sent after an interrupted call."""
    seq = state.get("sequence", 0) + 1
    state["sequence"] = seq
    queue = state.setdefault("pending", [])
    reference = f"AoR{state['manifest'][:16]}N{seq:05d}"
    message = dict(kind=kind, reference=reference, subject=subject, body=body, created=now)
    if snapshot is not None:
        message["snapshot"] = snapshot
    queue.append(message)


def prepare(root, status, state, now, running, free_bytes):
    local = datetime.fromtimestamp(now, EASTERN)
    when = local.strftime("%b %d at %I:%M %p %Z")
    issues = health.health(root, status, state.setdefault("tracking", {}), now,
                           running=running, free_bytes=free_bytes)
    # A status heartbeat may still predate sleep or login. Require a second check for
    # liveness failures only. Explicit failures, pauses and review markers alert at once.
    waiting = state.setdefault("waiting", {})
    for key in ("coordinator", "unreadable", "heartbeat", "stalled"):
        if key not in issues:
            waiting.pop(key, None)
        elif now - waiting.setdefault(key, now) < 45:
            issues.pop(key)
    new = sorted(issues.keys() - set(state.get("active", [])))
    state["active"] = sorted(issues)
    if new:
        subject = "AoR campaign alert — " + issues[new[0]][0]
        action = "\n\n".join(". ".join(issues[k]) for k in new)
        bank = status.get("bank", "see status.json")
        body = (f"{when} · Strategy campaign\n\n{action}\n\n"
                f"Current block — {bank}\nLocal evidence on your Mac\n"
                f"{root / 'status.json'}\n{root / 'worker.err.log'}")
        enqueue(state, "alert", subject, body, now)

    if not status or waiting or "updated" not in status:
        return
    if issues and status.get("state") not in ("running", "analyzing"):
        return
    previous = state.get("previous", {})
    if status["state"] == "complete" and (root / "finished").exists():
        if not state.get("final"):
            review = (root / "review.json").is_file()
            title = "Review requested" if review else "Final results"
            action = ("Please review the offline candidate and decide whether to proceed with "
                      "release validation. No production changes have been made."
                      if review else "The campaign has ended. No candidate is awaiting release.")
            body = f"{action}\n\n" + briefing.render(root, status, previous)
            enqueue(state, "final", f"AoR strategy campaign — {title}", body, now)
            state["final"] = True
        return

    if status["state"] not in ("running", "analyzing") or "stopped" in issues:
        return
    # Use the most recent due date on wake. Do not send a burst for missed days.
    day = local.date() if local.hour >= 9 else local.date() - timedelta(days=1)
    slot = day.isoformat()
    if slot <= state.get("lastSlot", "") or day < datetime.fromtimestamp(state["enrolled"], EASTERN).date():
        return
    if any(m["kind"] == "daily" for m in state.get("pending", [])):
        return
    title = f"AoR research briefing — {day.strftime('%B %d')}"
    body = f"Strategy campaign · {when}\n\n" + briefing.render(root, status, previous)
    enqueue(state, "daily", title, body, now, snapshot=status)
    state["lastSlot"] = slot


def deliver(state, now, gateway, persist):
    """Remember intent before dispatch and reconcile a missing acknowledgement via Gmail."""
    for item in sorted(state["pending"], key=lambda m: m["kind"] == "daily"):
        # Drop superseded unsent daily mail after a terminal summary has taken its place.
        if item["kind"] == "daily" and state.get("final"):
            state["pending"].remove(item)
            persist()
            continue
        reference = item["reference"]
        receipt = None
        if "attempted" in item:
            receipt = gateway.find(reference)
            if not receipt and now - item["attempted"] < 300:
                continue
        if not receipt:
            item["attempted"] = now
            persist()
            receipt = gateway.send(item["subject"], item["body"], reference)
        if not receipt:
            raise gmail.Unavailable("No message receipt")
        state.setdefault("sent", []).append(dict(
            reference=reference, kind=item["kind"], message=receipt, sent=time.time()))
        if item["kind"] == "daily":
            state["previous"] = item["snapshot"]
        state["pending"].remove(item)
        state.pop("deliveryError", None)
        persist()


def check(directory, config):
    root = directory.parent
    path = directory / "state.json"
    manifest = config["manifest"]
    state = json.loads(path.read_bytes()) if path.exists() else dict(
        manifest=manifest, enrolled=config["enrolled"])
    if manifest != state["manifest"]:
        raise ValueError("Run and notification state disagree")
    if state.get("final") and not state.get("pending"):
        return
    now = time.time()
    if not (root / "manifest.json").is_file() or hashlib.sha256(
            (root / "manifest.json").read_bytes()).hexdigest() != manifest:
        status = dict(state="stopped", reason="The original campaign manifest is missing or changed.")
    else:
        status = read_status(root)
    running = coordinator(config["coordinator"])
    prepare(root, status, state, now, running, shutil.disk_usage(root).free)
    state["lastCheck"] = now

    def persist():
        save(path, state)

    persist()
    if state.get("pending"):
        try:
            with gmail.session(config["recipient"]) as sender:
                deliver(state, now, sender, persist)
        except Exception as error:
            # Record no message contents or private provider errors in launchd logs.
            state["deliveryError"] = dict(at=now, error=type(error).__name__)
            persist()
            print(f"Email awaiting confirmation ({type(error).__name__}). Rechecking next pass.")


def main():
    os.umask(0o077)
    directory = Path(__file__).resolve().parent
    with (directory / "monitor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check(directory, json.loads((directory / "config.json").read_bytes()))


if __name__ == "__main__":
    main()
