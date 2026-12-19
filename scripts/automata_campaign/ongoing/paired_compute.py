"""Evaluate immutable paired requests on bounded local and verified SSH lanes."""

import asyncio
import json
from pathlib import Path
import sys

if not Path(__file__).with_name("pool.py").is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "callisto"))
from pool import engines


class MissingReceipt(RuntimeError):
    """The failed input is available to a coordinator for deterministic local diagnosis."""
    def __init__(self, request):
        super().__init__("Arena ended before a matched terminal receipt")
        self.request = request


class PairEngine:
    def __init__(self, command, validator):
        self.command = command
        self.validator = validator
        self.process = None

    async def play(self, request):
        if self.process is None:
            self.process = await asyncio.create_subprocess_exec(
                *self.command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            )
        self.process.stdin.write(json.dumps(request, separators=(",", ":")).encode() + b"\n")
        await self.process.stdin.drain()
        line = await asyncio.wait_for(self.process.stdout.readline(), timeout=600)
        if not line:
            raise MissingReceipt(request)
        receipt = json.loads(line)
        if not self.validator(receipt, request):
            raise ValueError("Paired arena identity, intervention or outcome mismatch")
        return receipt

    async def close(self):
        if self.process is None:
            return
        process, self.process = self.process, None
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()


async def evaluate(command, jobs, lanes, config, log, validator, write):
    """Run one loop per lane. Only the coordinator writes results to the ledger."""
    workers = engines(command, log, min(lanes, len(jobs)), config,
                      engine_type=lambda cmd, _: PairEngine(cmd, validator))
    remaining = iter(jobs)

    async def run_lane(lane):
        for index, request in remaining:
            receipt = await lane.play(request)
            write(index, request, receipt)

    tasks = [asyncio.create_task(run_lane(lane)) for lane in workers]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(lane.close() for lane in workers))


def run_pairs(command, jobs, lanes, config, log, validator, write):
    asyncio.run(evaluate(command, jobs, lanes, config, log, validator, write))
