"""Narrow transport to the local Codex Gmail connector. No model or stored credentials."""
from contextlib import contextmanager
from html import escape
import json
from pathlib import Path
import signal
import subprocess


class Unavailable(RuntimeError):
    pass


def payload(result, field):
    """Only accept provider fields inside the tool result, never a transport request ID."""
    if not isinstance(result, dict) or result.get("isError") or result.get("error"):
        raise Unavailable("Gmail could not confirm the operation")
    objects = [result.get("structuredContent"), result]
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                objects.append(json.loads(item["text"]))
            except (ValueError, KeyError):
                continue
    for value in objects:
        if isinstance(value, dict) and field in value:
            return value[field]
    raise Unavailable(f"Gmail omitted {field}")


def format_body(body, reference):
    """Emphasize the takeaway and section headings. All campaign text stays plain text."""
    sections = []
    for paragraph in body.strip().split("\n\n"):
        lines = escape(paragraph).splitlines()
        if not lines:
            continue
        if not sections or len(lines) > 1:
            lines[0] = f"<strong>{lines[0]}</strong>"
        sections.append("<p>" + "<br>".join(lines) + "</p>")
    sections.append("<small>" + escape(reference) + "</small>")
    return '\n'.join(sections)


class Gateway:
    def __init__(self, process, recipient):
        self.process = process
        self.counter = 0
        self.recipient = recipient
        self.request("initialize", {"clientInfo": {"name": "aor_campaign", "version": "1"},
                                    "capabilities": {"experimentalApi": True}})
        self.write(dict(method="initialized", params={}))
        self.thread = self.request("thread/start", dict(
            cwd=str(Path.cwd()), ephemeral=True, sandbox="read-only"))["thread"]["id"]
        status = self.request("mcpServerStatus/list", dict(threadId=self.thread,
                                                         serverName="codex_apps"))
        tools = {k: v for server in status["data"] for k, v in server["tools"].items()}
        need = {"gmail.get_profile", "gmail.send_email", "gmail.search_email_ids"}
        if not need.issubset(tools):
            raise Unavailable("Gmail connector needs reconnection")
        fields = tools["gmail.send_email"]["inputSchema"].get("properties", {})
        if not {"to", "subject", "payload"}.issubset(fields):
            raise Unavailable("Unexpected Gmail send schema")
        email = payload(self.call("get_profile", {}), "email")
        if email != recipient:
            raise Unavailable("Connected Gmail account changed")

    def write(self, obj):
        self.process.stdin.write(json.dumps(obj) + "\n")
        self.process.stdin.flush()

    def request(self, method, params):
        self.counter += 1
        self.write(dict(id=self.counter, method=method, params=params))
        for line in self.process.stdout:
            reply = json.loads(line)
            if "method" in reply and "id" in reply:
                # Fail closed on any interactive request. Never answer it on the user's behalf.
                raise Unavailable("Interactive connector authorization needed")
            if reply.get("id") == self.counter:
                if "error" in reply:
                    raise Unavailable(f"Codex could not complete {method}")
                return reply["result"]
        raise Unavailable("Local connector closed the session")

    def call(self, tool, args):
        return self.request("mcpServer/tool/call", dict(
            threadId=self.thread, server="codex_apps", tool="gmail." + tool, arguments=args))

    def find(self, reference):
        query = f'in:sent to:{self.recipient} "{reference}"'
        ids = payload(self.call("search_email_ids", dict(query=query, max_results=1)), "message_ids")
        if not isinstance(ids, list) or any(not isinstance(i, str) or not i for i in ids):
            raise Unavailable("Unexpected Gmail search result")
        return ids[0] if ids else None

    def send(self, subject, body, reference):
        """Address only the verified account. Escape plain-text evidence before rendering."""
        content = format_body(body, reference)
        message = dict(to=self.recipient, subject=subject, response_fields=["id"],
                       payload=dict(mime_type="text/html", body=dict(content=content)))
        receipt = payload(self.call("send_email", message), "id")
        if not isinstance(receipt, str) or not receipt:
            raise Unavailable("Missing Gmail message ID")
        return receipt


@contextmanager
def session(recipient):
    def timeout(*_):
        raise TimeoutError("Gmail confirmation timed out")

    process = subprocess.Popen(["/opt/homebrew/bin/codex", "--no-daemon", "app-server", "--stdio"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, encoding="utf-8")
    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(75)
    try:
        yield Gateway(process, recipient)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()
