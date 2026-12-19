"""Detect actionable conditions from published campaign state. No game ledger access."""
from pathlib import Path


def health(root: Path, status, tracking, now, *, running, free_bytes):
    """Return incident keys with a short diagnosis and next step. Track pool liveness."""
    if (root / "stopped").exists() or status.get("state") in {"incomplete", "failed", "stopped"}:
        reason = str(status.get("reason") or "The campaign marked itself incomplete.")[:300]
        return {"stopped": ("Campaign stopped", reason + " Inspect the status and error log before "
                            "deciding how to recover. The monitor will not restart a stopped study.")}
    if (root / "finished").exists():
        if status.get("state") != "complete" or not (root / "report.md").is_file():
            return {"missing-report": ("Final evidence missing", "Check the completion marker, "
                                       "report and final status before relying on the results.")}
        return {}
    if (root / "pause").exists() or status.get("state") == "paused":
        return {"pause": ("Campaign paused", "Check whether the pause was intentional. "
                          "The elapsed deadline continues while paused.")}
    if "updated" not in status:
        return {"unreadable": ("Status unavailable", "The campaign status is missing or invalid. "
                               "Check the coordinator and the availability of its run directory.")}
    if (status.get("needsInput") or status.get("requiresInput") or
            status["state"] in {"blocked", "needs_input", "awaiting_input", "waiting_for_review"}):
        return {"input": ("Your input is needed", str(status.get("reason") or
                          "Review the pending decision in the campaign directory.")[:300])}
    if now >= status["deadline"]:
        return {"deadline": ("Campaign deadline reached", "Check whether evaluation finished. "
                             "An incomplete run cannot qualify a change.")}
    if status["state"] == "complete" and now - status["updated"] < 120:
        return {}  # Allow the coordinator to publish the terminal marker.
    if not running:
        return {"coordinator": ("Coordinator is not running", "The login job is inactive while "
                                "the campaign is unfinished. Check launchd and the error log.")}
    age = now - status["updated"]
    if status["state"] == "analyzing":
        if age > 3600:
            return {"analysis": ("Analysis may be stuck", "One block has spent over an hour "
                                 "in analysis. Check the coordinator before intervening.")}
        tracking.pop("pools", None)
        return {}
    if age > 300:
        return {"heartbeat": ("Campaign status is stale", "There has been no status refresh "
                              "for five minutes. Check the coordinator and worker connections.")}
    if now - (status.get("lastReceipt") or status["started"]) > 600:
        return {"stalled": ("No games completed for ten minutes", "Check both worker pools "
                            "and the current block for a stall.")}
    problems = {}
    if free_bytes < 12 * 1024**3:
        problems["disk"] = ("Low disk space", "Less than 12 GiB remains on the Mac. "
                            "Make space before the campaign stops at its 10 GiB reserve.")
    pools = tracking.setdefault("pools", {})
    for pool, title in (("local", "Mac"), ("remote", "Callisto")):
        total = status["completedExecutions"].get(pool, 0)
        prior = pools.get(pool)
        if not prior or prior["games"] != total:
            pools[pool] = dict(games=total, since=now)
        elif now - prior["since"] >= 300:
            problems[pool] = (title + " workers not progressing",
                              f"No new games from {title} for five minutes. Check the worker "
                              "connection and error log. Other workers can continue.")
    retries = status.get("retryCharged", 0)
    old = tracking.get("retries")
    if old and status["updated"] > old["at"]:
        if retries - old["value"] >= 60:
            tracking["retryUntil"] = now + 300
    tracking["retries"] = dict(at=status["updated"], value=retries)
    if tracking.get("retryUntil", 0) > now:
        problems["retries"] = ("Repeated worker failures", "At least 60 extra executions were "
                               "charged between status updates. Check the error log for a pattern.")
    return problems
