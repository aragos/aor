"""The NDJSON transport can fail independently of the scientific validator."""
import asyncio
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

if __package__:
    from . import pilot
else:
    import pilot


class FramingTest(unittest.IsolatedAsyncioTestCase):
    async def read(self, data):
        stream = asyncio.StreamReader(limit=128)
        stream.feed_data(data)
        stream.feed_eof()
        return await pilot.read_response(stream, "test")

    async def test_jvm_logging_does_not_consume_another_attempt(self):
        with redirect_stderr(StringIO()):
            answer = await self.read(b'[0.001s][warning][os,thread] diagnostics\n{"executions":2}\n')
        self.assertEqual(answer, {"executions": 2})

    async def test_diagnostic_limit_cannot_hide_a_broken_worker(self):
        with redirect_stderr(StringIO()), self.assertRaises(pilot.MalformedResponse):
            await self.read(b'[0.123s][warning][os] diagnostics\n' * 9 + b'{}\n')

    async def test_corrupt_frame_cannot_be_skipped_for_a_plausible_following_line(self):
        for frame in (b'[0.005?', b'{"a":', b'\xff', b"[]", b"null", b'{"x":NaN}',
                      b'{"x":1,"x":2}', b"x" * 130):
            with self.subTest(frame=frame), self.assertRaises(pilot.MalformedResponse):
                await self.read(frame + b'\n{"executions":2}\n')

    async def test_unterminated_json_is_not_a_receipt(self):
        with self.assertRaises(pilot.MalformedResponse):
            await self.read(b'{"executions":2}')


class RecoveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.book = pilot.Ledger(self.db, "study", banks={"risk": {"test": 1}}, costs={"risk": 2})
        self.requests = self.root / "requests"

    async def simulate(self, body, validator, host="local"):
        code = """
import json, sys
from pathlib import Path
requests = Path(sys.argv[1])
for text in sys.stdin:
    job = json.loads(text)
    fresh = not requests.exists()
    with requests.open('a') as out:
        out.write(text)
""" + body
        worker = pilot.Worker(host, [sys.executable, "-B", "-u", "-c", code, str(self.requests)],
                              validator)
        try:
            with redirect_stderr(StringIO()):
                await pilot.run_bank(self.root, {}, self.book, [worker], "risk", {},
                                     lambda *args: dict(seed=765))
        finally:
            await worker.close()

    async def verify_recovery(self, host):
        await self.simulate("""
    if fresh:
        print('[0.003s]invalid')
        print('{"executions":2,"stale":true}')
    else:
        print('{"executions":2,"stale":false}')
""", lambda *_: None, host)
        self.assertEqual([json.loads(s) for s in self.requests.read_text().splitlines()],
                         [{"seed": 765}] * 2)
        self.assertEqual(self.book.spent, 4)
        self.assertEqual(list(self.book.records()), [
            ("risk", "test", 0, {"executions": 2, "stale": False})])

    async def test_fresh_local_worker_replays_request_and_discards_stale_stdout(self):
        await self.verify_recovery("local")

    async def test_fresh_remote_worker_replays_request_and_discards_stale_stdout(self):
        await self.verify_recovery("remote")

    async def test_bad_structure_restarts_before_reusing_a_worker(self):
        await self.simulate("""
    print('{}' if fresh else '{"executions":2}')
""", lambda req, result: result["executions"])
        self.assertEqual(self.book.spent, 4)
        self.assertFalse(self.book.pending("risk"))

    async def test_four_bad_replies_exhaust_only_the_per_deal_allowance(self):
        with self.assertRaisesRegex(pilot.Stop, "Four unsuccessful"):
            await self.simulate("    print('not-json')", lambda *_: None)
        self.assertEqual(self.book.spent, 8)
        self.assertEqual(list(self.book.records()), [])

    async def test_semantic_mismatch_stays_fatal(self):
        def reject(job, result):
            raise ValueError("Wrong seed")
        with self.assertRaisesRegex(ValueError, "Wrong seed"):
            await self.simulate("    print('{}')", reject)
        self.assertEqual(self.book.spent, 2)
        self.assertEqual(list(self.book.records()), [])
