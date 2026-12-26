"""A complete Agora bot with the Python standard library: checks the signature, then answers.

Run:  AGORA_BOT_SECRET=<the secret shown once> python bot_server.py 8080   (put it behind https)"""
import hashlib
import hmac
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = os.environ["AGORA_BOT_SECRET"]
seen: dict[str, float] = {}  # delivery ids already handled


def signature_ok(headers, body: bytes) -> bool:
    timestamp = headers.get("X-Agora-Timestamp", "")
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > 300:
        return False  # missing or older than five minutes: maybe a replay
    want = "sha256=" + hmac.new(SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    given = headers.get("X-Agora-Signature", "").split(",")  # two signatures for a while after a new secret
    return any(hmac.compare_digest(want, s.strip()) for s in given)


def answer(event: dict) -> str:
    if event["command"] == "help":
        return "Ask me anything, or type /help."
    return f"{event['message']['sender']['display_name']}, you wrote: {event['message']['text']}"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = min(int(self.headers.get("Content-Length", 0)), 100_000)
        body = self.rfile.read(length)
        if not signature_ok(self.headers, body):
            return self.reply(401, {"error": "bad signature"})
        event = json.loads(body)
        if event["delivery_id"] in seen:
            return self.reply(200, {})  # Agora sent it again: it was handled already
        seen[event["delivery_id"]] = time.time()
        self.reply(200, {"reply": answer(event)})

    def reply(self, status: int, data: dict) -> None:
        out = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
