"""Summarize the campaign evidence available when a scheduled email window closed."""
from datetime import timezone

from . import campaign, players, reports


EDITOR = """Write a short Age of Renaissance campaign email for the person deciding whether to
change the released Hard bot. Use only the supplied notebook evidence. Write plain prose without
headings or formatting. The three fields together should be under 110 words.

For learned, explain the most consequential finding as a decision a player faces across games.
Use one or two sentences. Lead with new evidence when it changes the conclusion. An untried
idea is a question. Several endings from one deal are evidence on one deal. When later play
also differed, report the observed outcome without attributing it to the initial choice.
For a quiet window, summarize the best earlier finding. The email adds the quiet-window notice.

For hard_test, use evidence mentioning Hard to say whether any named strategy has demonstrated
an advantage against released Hard on independent held-out deals. Name the strongest qualifying
strategy and the player count where it worked. If trials were negative or inconclusive, say so.
Return an empty string when there is no direct held-out result. A supported idea on one deal or
a table win cannot establish an advantage. The email adds the observed record automatically.

For next_test, choose the single experiment most likely to change how Hard plays. Describe two
strategies a reader could recognize on a fresh board and what outcome would settle the choice.
Favor first-place finishes. Leave the exact provinces, bids and replay instructions to the notebook.

Omit move sequences, commands, game and seat IDs, turn numbers, cursors, model names and
score tables. Use a number only when it materially changes the conclusion. Use direct sentences."""


def hard_record(db, cutoff):
    """Count first-place outcomes once per original numbered deal that included both sides."""
    results = db.execute("""
        SELECT MAX(s.controller = :hard AND json_extract(score.value, '$.winner')) AS hard_first,
               MAX(s.controller <> :hard AND json_extract(score.value, '$.winner')) AS agent_first
        FROM games g
        JOIN positions p ON p.game = g.name AND p.cursor = (
            SELECT MAX(cursor) FROM positions WHERE game = g.name)
        JOIN json_each(p.frame, '$.scores') score
        JOIN seats s ON s.game = g.name AND s.seat = json_extract(score.value, '$.player')
        WHERE g.parent IS NULL AND g.name GLOB 'table-[0-9]*'
            AND substr(g.name, 7) NOT GLOB '*[^0-9]*'
            AND p.created < :cutoff AND json_extract(p.frame, '$.stage') = 'FINISHED'
        GROUP BY g.name
        HAVING MIN(s.controller = :hard) = 0 AND MAX(s.controller = :hard) = 1
        """, {"hard": campaign.HARD, "cutoff": cutoff}).fetchall()
    total = len(results)
    if not total:
        return "No independent deal between research agents and released Hard has finished yet."
    deals = "deal" if total == 1 else "deals"
    if all(row["hard_first"] and not row["agent_first"] for row in results):
        coverage = "the only independent deal" if total == 1 else f"all {total} independent deals"
        return f"Released Hard won {coverage} against research agents."
    wins = sum(row["agent_first"] and not row["hard_first"] for row in results)
    ties = sum(row["agent_first"] and row["hard_first"] for row in results)
    record = f"Research agents finished ahead of released Hard on {wins} of {total} independent {deals}."
    if ties:
        record += f" They shared first place with Hard on {ties}."
    return record


def render(db, at):
    from . import paired_bridge
    paired = paired_bridge.digest(db, at, prose=True)
    if paired is not None:
        return paired
    start, end = (t.astimezone(timezone.utc).isoformat(timespec="microseconds")
                  for t in reports.window(at))
    record = hard_record(db, end)
    # Keep the latest revision per topic. Named Hard comparisons remain available after newer
    # exploratory topics have filled the digest, including when a later test revises a verdict.
    notes = [dict(row) for row in db.execute("""
        WITH current AS (
            SELECT *, topic LIKE '%Hard%' OR evidence LIKE '%Hard%' AS mentions_hard
            FROM lessons WHERE id IN (
                SELECT MAX(id) FROM lessons WHERE created < :end GROUP BY topic))
        SELECT topic, status, evidence, next_test, mentions_hard, created >= :start AS new_this_window
        FROM current WHERE created >= :start OR id IN (SELECT id FROM current ORDER BY id DESC LIMIT 12)
            OR id IN (SELECT id FROM current WHERE status IN ('supported', 'refuted') ORDER BY id DESC LIMIT 3)
            OR topic LIKE '%Hard%' OR (mentions_hard AND status IN ('supported', 'refuted'))
        ORDER BY id DESC
        """, {"start": start, "end": end})]
    hard_test = ""
    if notes:
        summary = players.infer(campaign.SOL, EDITOR, {"notebook": notes, "table_record": record},
                                ("learned", "hard_test", "next_test"))
        learned = " ".join(summary["learned"].split())
        next_test = " ".join(summary["next_test"].split())
        if any(note["mentions_hard"] for note in notes):
            hard_test = " ".join(summary["hard_test"].split())
        if not learned or not next_test:
            raise ValueError("The research email needs a conclusion and a specific next test")
        if not any(note["new_this_window"] for note in notes):
            learned = "No new strategy finding this window. " + learned
    else:
        learned = "The campaign has yet to record its first strategy finding."
        next_test = ("Use the first completed game to identify a choice worth changing, then "
                     "compare both choices on fresh deals and count first-place finishes.")
    verdict = hard_test or "No strategy has shown it can consistently beat Hard."
    return (f"What we learned\n{learned}\n\n"
            f"Does anything beat Hard?\n{verdict} {record}\n\n"
            f"What's worth testing next\n{next_test}")
