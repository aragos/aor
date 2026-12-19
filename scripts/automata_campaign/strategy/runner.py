"""Single writer with concurrent, restartable JVM lanes. Only sealed banks inform policy."""
import asyncio
import resource
import shutil
import sys
import time

import design
import diagnosis
import ledger
import pilot
import progress


class Paused(Exception):
    """The operator requested a drain. This does not reset the elapsed budget."""


def atomic_text(path, contents):
    temp = path.with_suffix(".pending")
    temp.write_text(contents)
    temp.replace(path)


class Campaign:
    def __init__(self, root, config, db, workers):
        self.root = root
        self.config = config
        self.db = db
        self.workers = workers
        self.model = pilot.read(root / "runtime/purchase-v1.json")
        self.manifest = pilot.digest(root / "manifest.json")
        self.results = root / "results"
        self.results.mkdir(exist_ok=True)
        self.recover_at = {}
        self.next_status = 0.

    def status(self, state, **details):
        free = shutil.disk_usage(self.root).free
        snapshot = self.db.status()
        pilot.save(self.root / "status.json", dict(
            snapshot, state=state, smoke=self.config["smoke"], freeBytes=free,
            peakCoordinatorRSS=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss *
            (1 if sys.platform == "darwin" else 1024),
            workersCoolingDown=sum(t > time.monotonic() for t in self.recover_at.values()),
            **details))
        self.next_status = time.monotonic() + 60
        return free

    def check(self):
        if (self.root / "pause").exists():
            raise Paused()
        if self.db.deadline and time.time() >= self.db.deadline:
            raise ledger.Stop("The elapsed execution budget expired")

    def cpu_seconds(self, *names):
        banks = self.db.status()["banks"]
        return sum(banks[n]["cpuNanos"] for n in names if n in banks) / 1e9

    def pin(self, name, decision):
        path = self.root / f"{name}.json"
        frozen = dict(manifest=self.manifest, **decision)
        if path.exists():
            if pilot.read(path) != frozen:
                raise ValueError(f"The frozen {name} decision changed")
        else:
            if any(key.startswith("final-") for key in self.db.status()["banks"]):
                raise ValueError(f"Original {name} decision missing after final dispatch")
            pilot.save(path, frozen)

    def rows(self, name, spec):
        return design.rows(self.db, self.config, name, spec)

    async def bank(self, name, section, spec, summarize):
        self.check()
        if section != "qualification" and spec["size"] * spec["cost"] > 200_000:
            raise ValueError("Development blocks are limited to 200,000 executions")
        self.db.register(name, section, spec)
        decision = self.db.summary(name)
        if decision is None:
            self.next_status = 0.
            await self.dispatch(name, spec)
            self.check()
            self.status("analyzing", bank=name)
            decision = summarize(lambda: self.rows(name, spec))
            self.check()
            self.db.seal(name, decision)
        pilot.save(self.results / f"{name}.json",
                   dict(manifest=self.manifest, design=design.fingerprint(spec), decision=decision))
        if "diagnosis" in decision:
            atomic_text(self.results / f"{name}.md", diagnosis.report(name, decision["diagnosis"]))
        if section != "qualification":
            smoke = self.config["smoke"]
            atomic_text(self.root / "development.md", progress.report(self.db, smoke))
            atomic_text(self.root / "diagnosis.md", progress.diagnostics(self.db, smoke=smoke))
        return decision

    async def dispatch(self, name, spec):
        offset = self.db.offset(name)
        while True:
            self.check()
            missing = iter(self.db.pending(name))
            # Claim each index once per pass. Dropped requests stay charged. Retry holes
            # only after the pass drains so a late worker cannot race its own replacement.
            async def lane(worker):
                while not (self.root / "pause").exists():
                    if time.monotonic() < self.recover_at.get(worker, 0):
                        return
                    idx = next(missing, None)
                    if idx is None:
                        return
                    if time.monotonic() >= self.next_status:
                        if self.status("running", bank=name) < 10 * 1024**3:
                            raise ledger.Stop("Preserve 10 GiB of available local disk")
                    req = design.job(self.config, spec, offset, idx, self.model)
                    try:
                        await pilot.play_reserved(
                            worker, req, (name, idx), self.db,
                            lambda: self.db.reserve(name, idx, worker.name), 600, self.root / "pause")
                    except (OSError, asyncio.TimeoutError) as error:
                        print(time.ctime(), worker.name, name, idx, error, file=sys.stderr, flush=True)
                        await worker.close()
                        if worker.name == "local":
                            raise
                        self.recover_at[worker] = time.monotonic() + 120
                        return
                    if worker.name == "local":
                        # Rejoin a previously disconnected remote while a long bank is open.
                        ready = next((w for w, t in self.recover_at.items()
                                      if t <= time.monotonic()), None)
                        if ready is not None:
                            del self.recover_at[ready]
                            tasks.add(asyncio.create_task(lane(ready)))

            tasks = {asyncio.create_task(lane(w)) for w in self.workers if w not in self.recover_at}
            try:
                while tasks:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                        tasks.remove(task)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            self.check()
            if next(iter(self.db.pending(name)), None) is None:
                return

    async def close(self):
        await asyncio.gather(*(worker.close() for worker in self.workers))
