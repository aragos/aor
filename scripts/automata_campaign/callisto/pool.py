"""Bounded local and SSH lanes for a coordinator using its frozen Engine.play validator."""
import asyncio
import json
from pathlib import PurePosixPath
import shlex


def audit_fields(payload, keys):
    """Extract optional identifiers without logging outcomes or requiring a receipt schema."""
    if not isinstance(payload, dict):
        return {}
    return {name: payload[name] for name in keys if name in payload}


def game_fields(request, keys):
    game = request.get("game") if isinstance(request, dict) else None
    return {**audit_fields(game, keys), **audit_fields(request, keys)}


class LocalLane:
    def __init__(self, engine):
        self.engine = engine
        self.lock = asyncio.Lock()

    async def play(self, request):
        # A remote fallback may share this JVM. Each request must read its own NDJSON reply.
        async with self.lock:
            try:
                return await self.engine.play(request)
            except (Exception, asyncio.CancelledError):
                await self.engine.close()
                raise

    async def close(self):
        async with self.lock:
            await self.engine.close()


class RemoteLane:
    def __init__(self, engine, fallback, number, retry_seconds, log):
        self.engine = engine
        self.fallback = fallback
        self.number = number
        self.retry_seconds = retry_seconds
        self.log = log
        self.lock = asyncio.Lock()
        self.retry_after = 0.0
        self.remote_completed = 0
        self.fallback_completed = 0

    def record(self, event, **data):
        self.log.write((json.dumps(dict(event=event, lane=self.number, **data)) + "\n").encode())
        self.log.flush()

    async def play(self, request):
        # The caller normally assigns one request at a time to each lane. This also serializes
        # explicit retries if another coordinator uses the transport concurrently.
        async with self.lock:
            clock = asyncio.get_running_loop()
            if clock.time() >= self.retry_after:
                try:
                    result = await self.engine.play(request)
                except asyncio.CancelledError:
                    await self.engine.close()
                    raise
                except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, asyncio.TimeoutError) as error:
                    await self.engine.close()
                    self.retry_after = clock.time() + self.retry_seconds
                    self.record("ssh-fallback", **game_fields(request, ("seed",)), error=str(error))
                else:
                    self.remote_completed += 1
                    if self.remote_completed == 1 or self.remote_completed % 128 == 0:
                        self.record("ssh-receipt", completed=self.remote_completed,
                                    **game_fields(request, ("seed", "seat", "adopters")),
                                    **audit_fields(result, ("commandDigest", "controlDigest", "candidateDigest")))
                    return result
            # Preserve the original identity, arm, rival assignments and seed on transport failure.
            result = await self.fallback.play(request)
            self.fallback_completed += 1
            return result

    async def close(self):
        async with self.lock:
            await self.engine.close()


def engines(local_cmd, log, local_workers, config, *, engine_type):
    """Return coordinator lanes. engine_type is Engine from the verified campaign module.

    config supplies host, worker (absolute installed executable), remote_workers (0–10)
    and optionally retry_seconds. A remote failure retries that request on one of the existing
    local JVMs. The lane probes the remote again after cooldown. This function owns no jobs.
    """
    count = config["remote_workers"]
    if type(local_workers) is not int or local_workers < 1 or type(count) is not int or not 0 <= count <= 10:
        raise ValueError("The pool needs positive local capacity and zero through ten remote slots")
    local = [LocalLane(engine_type(local_cmd, log)) for _ in range(local_workers)]
    if not count:
        return local
    host, worker = config["host"], config["worker"]
    if not host or host.startswith("-") or any(char.isspace() for char in host):
        raise ValueError("Provide an SSH host alias or user@host")
    if not PurePosixPath(worker).is_absolute():
        raise ValueError("The SSH worker must be the absolute path from its installation receipt")
    retry = float(config.get("retry_seconds", 30))
    if not 0 <= retry < float("inf"):
        raise ValueError("SSH retry delay must be a finite nonnegative number of seconds")
    command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=20",
               "-o", "ServerAliveCountMax=3", "--", host, shlex.quote(worker)]
    remote = [RemoteLane(engine_type(command, log), local[i % local_workers], i, retry, log) for i in range(count)]
    return [*local, *remote]
