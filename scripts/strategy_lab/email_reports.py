"""Deliver a scheduled digest through the signed-in Gmail connector. Receipts live in the study."""
from contextlib import closing
from datetime import datetime, timezone
from email.errors import HeaderParseError
from email.headerregistry import Address
import fcntl
from html import escape
import json
import re
import signal

from . import delivery, email_digest, reports, store
from .referee import ROOT

ROUTE = """CREATE TABLE IF NOT EXISTS report_email(
    id INTEGER PRIMARY KEY CHECK(id=1), recipient TEXT NOT NULL,
    first_slot TEXT NOT NULL, activated TEXT)"""


def route(db):
    db.execute(ROUTE)
    return db.execute("SELECT * FROM report_email WHERE id=1").fetchone()


def configure(db, recipient, at):
    try:
        address = Address(addr_spec=recipient)
    except (HeaderParseError, ValueError) as error:
        raise ValueError("Choose one plain email address for the reports") from error
    if not address.domain or not address.username or address.addr_spec != recipient or not recipient.isascii():
        raise ValueError("Choose one plain email address for the reports")
    first_slot = reports.window(at)[1].astimezone(timezone.utc).isoformat()
    route(db)
    db.execute("""INSERT INTO report_email VALUES(1,?,?,NULL) ON CONFLICT(id) DO UPDATE SET
                  recipient=excluded.recipient,first_slot=excluded.first_slot,activated=NULL
                  WHERE report_email.recipient<>excluded.recipient""", (recipient, first_slot))


class MailUnavailable(RuntimeError):
    """No message was submitted to the sender."""


class GmailSession(delivery.Chat):
    def read(self):
        reply = super().read()
        if reply.get("method") == "mcpServer/elicitation/request" and "id" in reply:
            self.send({"id": reply["id"], "result": {"action": "cancel"}})
            raise MailUnavailable("Gmail needs interactive authorization to send the reports")
        return reply


def payloads(value):
    """MCP may wrap the provider's JSON in structured content or JSON text blocks."""
    if isinstance(value, list):
        for entry in value:
            yield from payloads(entry)
    elif isinstance(value, dict):
        yield value
        for key in ("structuredContent", "content", "result", "data", "message", "messages", "emails"):
            if key in value:
                yield from payloads(value[key])
        if value.get("type") == "text":
            try:
                parsed = json.loads(value["text"])
            except (ValueError, KeyError):
                return
            yield from payloads(parsed)


def message_id(response):
    for item in payloads(response):
        if item.get("isError") or item.get("error"):
            detail = json.dumps(item).lower()
            if any(reason in detail for reason in ("unauthenticated", "permission_denied", "not connected",
                                                    "insufficientpermissions", "insufficient authentication scopes",
                                                    "invalid_grant", "requires authorization", "unauthorized")):
                raise MailUnavailable("Authorize Gmail sending for this account and workspace")
            raise RuntimeError("Gmail returned an error without confirming the message")
    for item in payloads(response):
        for key in ("message_id", "messageId", "email_id", "id"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for key in ("email_ids", "message_ids", "ids"):
            values = item.get(key)
            if isinstance(values, list) and len(values) == 1 and isinstance(values[0], str):
                return values[0]
    return None


class Gmail:
    def __init__(self, chat):
        self.chat = chat
        self.thread = chat.call("thread/start", {"cwd": str(ROOT), "ephemeral": True,
                                                 "sandbox": "read-only"})["thread"]["id"]
        status = chat.call("mcpServerStatus/list", {"threadId": self.thread, "serverName": "codex_apps"})
        self.tools = {name: tool for server in status["data"] for name, tool in server["tools"].items()
                      if name.startswith("gmail.")}
        self.sender = next((name for name in ("gmail.send_email", "gmail.send_message", "gmail.send")
                            if name in self.tools), None)
        if self.sender is None:
            raise MailUnavailable("The local Codex account needs a connected Gmail send action")

    def call(self, name, args):
        return self.chat.call("mcpServer/tool/call", {"threadId": self.thread, "server": "codex_apps",
                                                       "tool": name, "arguments": args})

    def send(self, recipient, subject, body):
        schema = self.tools[self.sender]["inputSchema"]
        props = schema["properties"]
        if "to" not in props or "subject" not in props:
            raise MailUnavailable("Check the connected Gmail send action's fields before using it")
        options = props["to"].get("anyOf", [props["to"]])
        array = next((option for option in options if option.get("type") == "array"), None)
        args = {"to": [recipient] if array else recipient, "subject": subject}
        if "payload" in props:
            paragraphs = ["<br>".join(escape(line) for line in paragraph.splitlines())
                          for paragraph in body.split("\n\n") if paragraph]
            html = "\n".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
            args["payload"] = {"mime_type": "text/html", "body": {"content": html}}
            if "response_fields" in props:
                args["response_fields"] = ["id"]
        else:
            body_key = next((key for key in ("body", "body_text", "text", "content") if key in props), None)
            if body_key is None:
                raise MailUnavailable("Check the connected Gmail send action's body field before using it")
            args[body_key] = body
        if set(schema.get("required", [])) - args.keys():
            raise MailUnavailable("The Gmail send action requires additional fields")
        return message_id(self.call(self.sender, args))

    def find_sent(self, recipient, reference):
        name = next((n for n in ("gmail.search_email_ids", "gmail.search_emails", "gmail.search_messages", "gmail.search")
                     if n in self.tools), None)
        if not name:
            return None
        props = self.tools[name]["inputSchema"]["properties"]
        field = next((key for key in ("query", "q") if key in props), None)
        if field:
            return message_id(self.call(name, {field: f'in:sent to:"{recipient}" "{reference}"'}))
        return None


def send_pending(db, settings, gateway):
    recipient = settings["recipient"]
    target = "mailto:" + recipient
    rows = db.execute("""SELECT * FROM deliveries WHERE thread=? AND slot>=?
                          AND state IN ('ready','unconfirmed') ORDER BY slot""",
                      (target, settings["first_slot"])).fetchall()
    for row in rows:
        reference = "AOR" + row["client_id"].replace("-", "")
        when = datetime.fromisoformat(row["slot"]).astimezone(reports.EASTERN)
        subject = f"AoR research · {when:%b %d, %Y · %I %p %Z}"
        if row["state"] == "unconfirmed":
            receipt = gateway.find_sent(recipient, reference)
        else:
            db.execute("UPDATE deliveries SET state='unconfirmed' WHERE thread=? AND slot=?", (target, row["slot"]))
            try:
                body = re.sub(r"\*\*|`", "", row["body"])
                receipt = gateway.send(recipient, subject, f"{body}\n\nResearch report {reference}")
            except MailUnavailable:
                db.execute("UPDATE deliveries SET state='ready' WHERE thread=? AND slot=?", (target, row["slot"]))
                raise
        if receipt:
            with store.transaction(db):
                db.execute("UPDATE deliveries SET state='sent',queued_id=? WHERE thread=? AND slot=?",
                           (receipt, target, row["slot"]))
                db.execute("UPDATE report_email SET activated=COALESCE(activated,?) WHERE recipient=?",
                           (store.now(), recipient))


def check(path):
    with path.with_suffix(".email.lock").open("a") as lock, closing(store.connect(path)) as db:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        settings = route(db)
        if settings is None:
            return
        target = "mailto:" + settings["recipient"]
        delivery.prepare(db, target, datetime.now(timezone.utc), datetime.fromisoformat(settings["first_slot"]),
                         render=email_digest.render)
        pending = db.execute("""SELECT 1 FROM deliveries WHERE thread=? AND slot>=?
                                AND state IN ('ready','unconfirmed') LIMIT 1""", (target, settings["first_slot"]))
        if not pending.fetchone():
            return

        def timeout(*_):
            raise TimeoutError("Gmail did not confirm the report before the next scheduler check")
        previous = signal.signal(signal.SIGALRM, timeout)
        signal.alarm(90)
        try:
            with closing(GmailSession()) as chat:
                send_pending(db, settings, Gmail(chat))
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)
