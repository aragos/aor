"""Morning and evening reports use New York wall time across daylight-saving transitions."""
from datetime import datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


def window(at):
    if at.tzinfo is None:
        raise ValueError("A report timestamp requires a timezone")
    local = at.astimezone(EASTERN)
    end_day = local.date() - timedelta(days=local.hour < 9)
    end_hour = 9 if 9 <= local.hour < 21 else 21
    end = datetime.combine(end_day, time(end_hour), EASTERN)
    start_day = end_day - timedelta(days=end_hour == 9)
    start = datetime.combine(start_day, time(21 if end_hour == 9 else 9), EASTERN)
    return start, end


def report(db, at, live=False):
    from . import paired_bridge
    paired = paired_bridge.digest(db, at, live, prose=True)
    if paired is not None:
        return paired
    start, end = window(at)
    if live:
        start, end = end, at.astimezone(EASTERN)
    lo, hi = [v.astimezone(timezone.utc).isoformat(timespec="microseconds") for v in (start, end)]
    counts = db.execute("""SELECT m.controller,COUNT(*) AS n FROM moves m JOIN games g ON g.name=m.game
                           WHERE m.cursor>=g.start_cursor AND m.created>=? AND m.created<?
                           GROUP BY m.controller ORDER BY m.controller""", (lo, hi)).fetchall()
    lines = [f"**AoR research · {end:%b %d, %Y · %H:%M %Z}**",
             f"Window {start:%b %d %H:%M} to {end:%b %d %H:%M %Z}.",
             "Decisions recorded — " + (", ".join(f"{r['controller']} {r['n']}" for r in counts) or "0") + "."]
    lines.append("")
    games = db.execute("""SELECT name FROM games WHERE created<?
                          ORDER BY name=(SELECT name FROM games WHERE created<?
                                         AND name GLOB 'table-[0-9]*' ORDER BY created DESC LIMIT 1) DESC,
                                   created DESC LIMIT 4""", (hi, hi))
    for row in games:
        pos = db.execute("""SELECT p.frame FROM positions p JOIN games g ON p.game=g.name
                          WHERE p.game=? AND p.cursor>=g.start_cursor AND p.created<?
                          ORDER BY p.cursor DESC LIMIT 1""", (row["name"], hi)).fetchone()
        if pos:
            f = json.loads(pos["frame"])
            winners = ", ".join(s["player"] for s in f["scores"] if s["winner"])
            status = f"turn {f['turn']}, " if f["turn"] else ""
            lines.append(f"- {row['name']} at entry {f['cursor']} · {status}{f['stage']}"
                         + (f" · winner {winners}" if winners else ""))
    choice = db.execute("""SELECT m.game,m.cursor,m.seat,m.command FROM moves m JOIN games g
                           ON m.game=g.name WHERE m.controller NOT IN ('released-hard','verification-hard')
                           AND m.cursor>=g.start_cursor
                           AND m.created>=? AND m.created<? AND (m.command LIKE 'buy-advance %'
                           OR m.command LIKE 'attack %' OR m.command LIKE 'place %'
                           OR m.command='buy-expansion-card' OR m.command LIKE 'choose-capital %')
                           ORDER BY m.created DESC LIMIT 1""", (lo, hi)).fetchone()
    if choice:
        lines.extend(["", f"In {choice['game']} at entry {choice['cursor']}, "
                      f"{choice['seat']} chose `{choice['command']}`."])
    lessons = db.execute("""SELECT * FROM lessons WHERE id IN (
                               SELECT MAX(id) FROM lessons WHERE created>=? AND created<? GROUP BY topic)
                            ORDER BY id DESC""", (lo, hi)).fetchall()
    for lesson in lessons:
        lines.extend(["", f"**{lesson['topic']}** ({lesson['status']}, {lesson['game']} at {lesson['cursor']})",
                      lesson["evidence"], f"Counter to try — {lesson['counter']}",
                      f"Next test — {lesson['next_test']}"])
        if lesson["question"]:
            lines.append(f"Playtest question — {lesson['question']}")
    if not lessons:
        lines.extend(["", "No new strategy finding was recorded in this window."])
    health = db.execute("SELECT * FROM worker_health WHERE updated<?", (hi,)).fetchone()
    if health:
        retry = datetime.fromtimestamp(health["retry_at"], EASTERN)
        lines.append(f"The worker recorded {health['failures']} unsuccessful attempt(s). "
                     f"Its next retry is eligible at {retry:%b %d %H:%M %Z}.")
    return "\n".join(lines)
