"""Fresh tool-free seat inference uses the installed Codex CLI and its existing sign-in."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .referee import ROOT

MOVE_FIELDS = ("command", "plan")

SEAT = """Play one seat of Age of Renaissance to maximize its own chance of first place.
Use only the enclosed seat view, public rules and your own plan. Make your own choice.
Other hands, unrevealed bids and future draws are unknown. A tied first splits the win.
Score is printed advance cost + cash - printed misery value. Income and final card play
still occur on the turn when the third deck empties or a player buys their 26th advance.
Every player with markets in a played commodity is paid. Buying tokens pays the absolute
bid; the lowest signed bid acts first. Compare the return from a market, a card and an
earlier action. Watch what rivals gain and what your next purchase needs.
Use one canonical legal command. Suggested commands are examples; a different legal quantity
or combination is allowed. Return command and a short private plan for your next decisions,
including an alternative if a rival counters. Avoid repeating the board or narrating the prompt."""
REVIEW = """Review this completed offline Age of Renaissance experiment. Identify a concrete
decision where another plan could have changed who won. Pick a recorded pre-decision cursor
from a listed agent move and its acting seat. Give an observation available at that time, a
specific plan and credible counter, what the actual evidence supports, and a next test.
A single game supplies a hypothesis. Do not treat a counterfactual as an observed outcome.
Write cue, plan and counter for players in independent future games. Use public cues and
omit player identities, private plans and information from later in this deal."""
COMPARE = """Assess the original strategy hypothesis after a matched Age of Renaissance rematch.
Use each line's recorded choices at the fork and both terminal standings. State whether the action
actually changed, which seat benefited, and whether the winner changed. Use only the supplied
evidence. Classify this position as hypothesis (no test), mixed (inconclusive), supported or
refuted. Distinguish an outcome on this deal from a prediction about fresh games. Revise the
observable cue, plan and credible counter for a player in a different game. Give a specific next
test, and include a playtest question only when a human can resolve it."""


def infer(model, instructions, payload, fields):
    schema = {"type": "object", "properties": {key: {"type": "string"} for key in fields},
              "required": list(fields), "additionalProperties": False}
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "CODEX_HOME")
           if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="aor-seat-") as directory:
        dest = Path(directory)
        (dest / "response.schema.json").write_text(json.dumps(schema), encoding="utf-8")
        args = ["codex", "--no-daemon", "-a", "never", "-s", "read-only", "-C", directory]
        for feature in ("shell_tool", "unified_exec", "multi_agent", "apps", "plugins",
                        "code_mode", "image_generation", "memories"):
            args.extend(["--disable", feature])
        args.extend(["-c", 'web_search="disabled"', "-c", 'model_reasoning_effort="medium"',
                     "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
                     "--json", "--output-schema", str(dest / "response.schema.json"),
                     "-m", model, "-o", str(dest / "reply.json"), "-"])
        run = subprocess.run(args, input="Return the requested JSON directly. Do not use tools or read files.\n" + instructions + "\n" + json.dumps(payload, separators=(",", ":")),
                             cwd=dest, env=env, capture_output=True, text=True, timeout=300)
        if run.returncode:
            raise RuntimeError(f"Codex {model} failed: {(run.stderr or run.stdout)[-1200:]}")
        for line in run.stdout.splitlines():
            event = json.loads(line)
            item = event.get("item", {})
            if item and item.get("type") not in {"agent_message", "reasoning"}:
                raise RuntimeError(f"Unrecognized seat event {event.get('type')}/{item.get('type')}; discarded the reply")
        answer = json.loads((dest / "reply.json").read_text(encoding="utf-8"))
        if set(answer) != set(fields) or not all(isinstance(s, str) for s in answer.values()):
            raise ValueError("The model returned an incomplete structured answer")
        return answer


def public_rules(decision):
    text = (ROOT / "docs/rules.md").read_text(encoding="utf-8")
    section = {
        "return-card": "3. Setup", "bid-capital": "3. Setup", "choose-capital": "3. Setup",
        "buy-tokens": "5.1 Order of Play", "choose-turn-position": "5.1 Order of Play",
        "expand": "5.6 Expansion", "purchase-advances": "5.5 Purchase",
        "play-cards": "5.4 Play Cards", "buy-card": "5.3 Buy Card",
    }.get(decision, "8. End of Game")
    match = re.search(r"^#{2,3} " + re.escape(section) + r"\s*$", text, re.MULTILINE)
    if not match:
        return ""
    remainder = text[match.end():]
    rules = re.split(r"^#{2,3} ", remainder, maxsplit=1, flags=re.MULTILINE)[0].strip()
    if decision == "purchase-advances":
        table = text.partition("### 10.1 Table")[2].partition("### 10.2 Pricing")[0]
        rules += "\n" + table.strip()
    return rules


def choose(model, packet, brief, lessons, correction=None):
    return infer(model, SEAT, {
        "position": packet, "researchBrief": brief, "earlierLessons": lessons,
        "rulesForThisDecision": public_rules(packet["decision"]),
        "rejectedChoice": correction,
    }, MOVE_FIELDS)
