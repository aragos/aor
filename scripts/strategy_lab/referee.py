"""Local coordinator pipes. Only seat packets are passed to a language model."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


class JsonPipe:
    def __init__(self, args):
        self.args = args
        self.process = None

    def call(self, request):
        if self.process is None:
            self.process = subprocess.Popen(
                self.args, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                text=True, encoding="utf-8",
            )
        self.process.stdin.write(json.dumps(request, separators=(",", ":")) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"{self.args[0]} stopped before returning a result")
        reply = json.loads(line)
        if "error" in reply:
            raise ValueError(reply["error"])
        return reply

    def close(self):
        if self.process:
            self.process.stdin.close()
            self.process.stdout.close()
            self.process.wait()
            self.process = None


class Referee(JsonPipe):
    def __init__(self):
        super().__init__([
            "java", "-Xmx512m", "-XX:ActiveProcessorCount=2", "-cp",
            str(ROOT / "server/build/install/server/lib/*"), "dev.aragos.aor.StrategyReferee",
        ])
        self.loaded = None

    def load(self, db, game, cursor):
        if self.loaded == (game, cursor):
            return
        record = db.execute("SELECT header, seed FROM games WHERE name=?", (game,)).fetchone()
        deltas = db.execute(
            "SELECT delta FROM positions WHERE game=? AND cursor<=? ORDER BY cursor", (game, cursor)
        )
        entries = [entry for row in deltas for entry in json.loads(row["delta"])]
        reply = self.call(dict(op="restore", header=json.loads(record["header"]),
                               seed=record["seed"], entries=entries))
        if reply["cursor"] != cursor:
            raise ValueError("The stored decision cursor disagrees with its replay")
        self.loaded = game, cursor
