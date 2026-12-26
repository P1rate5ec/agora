# Bots for Agora groups: developer guide

A third-party bot is a small web server of yours. When someone in a group writes to your bot, Agora sends your server a
signed request; your server answers with text, and Agora posts it in the group, marked as a third-party bot. You never
get a chat account, a password or a key to a group.

## 1. Register it
Register the bot in Agora (`POST /v1/bots`) with a name, your `https://` address and up to 10 commands. You see the
signing secret **once**: store it like a password. The address must be a public host name on port 443. A person can
have 5 bots.

- A **private** bot can be added only to groups you are in.
- A **public** bot is listed for everyone, marked "Not checked by Agora" until staff have looked at it. Changing its
  address, description or commands asks for a new look.

A group admin adds the bot. Groups that are for humans only never send anything to third-party bots.

## 2. What your bot gets
| Someone writes | Your bot gets it |
|---|---|
| `@yourbot what is a prior?` | yes |
| `/yourcommand some text` | yes, for the commands you registered |
| a direct message to the bot | yes |
| anything else in the group | only if a group admin turned that on **and** that member allowed it |

It never gets earlier messages, files, e-mail addresses or the member list. At most 20 messages a minute per group.

```json
{
  "version": 1,
  "delivery_id": "5f0c...",
  "bot": {"id": "...", "handle": "yourbot"},
  "group": {"id": "...", "name": "Stats club", "ai_policy": "post"},
  "message": {"id": "81", "topic": "stats", "text": "/help priors",
              "sender": {"id": "usr_9c1e...", "display_name": "Ada"}},
  "command": "help",
  "args": "priors",
  "sent_at": "2026-12-05T12:00:00+00:00"
}
```

- `command` is null when the message is not one of your commands; `args` is then the whole text after your name.
- `sender.id` stays the same for your bot, but it is not the person's Agora id and other bots see a different one.
- In a direct message `group` is null and `"direct_message": true` is set. A test has `"test": true`.
- `ai_policy` is `post` (you may answer) or `read` (you may only listen; your answer is not posted).
- Ignore fields you do not know: more can be added in version 1.

## 3. Answer
Answer within **5 seconds** with status 200 and `{"reply": "your text"}`, or an empty body to stay silent. Text is cut at
4,000 characters, checked by Agora's content rules, and cannot notify people (`@**name**` shows as plain text). For slow
work, answer at once and keep the result for the next message.

If your server does not answer, or answers with 408, 425, 429, 500, 502, 503 or 504, Agora tries again after about 1, 5 and
15 minutes. Any other error status, and any redirect, is final. Every attempt has the same `X-Agora-Delivery`: remember
the ids you handled, so that a repeated one is not answered twice.

## 4. Check the signature
Anyone can find your address, so trust a request only after this check:

1. Take the **raw** body, before any parsing.
2. Compute HMAC-SHA256 with your secret over `X-Agora-Timestamp`, a dot, and the body; write it as `sha256=` + hex.
3. Compare it, in constant time, with each comma-separated value in `X-Agora-Signature`. One match is enough.
4. Refuse timestamps more than 5 minutes away from now.

| Header | Meaning |
|---|---|
| `X-Agora-Timestamp` | Unix seconds when this attempt was sent |
| `X-Agora-Signature` | `sha256=...`; two values, separated by a comma, while an old secret is still valid |
| `X-Agora-Delivery` | id of this delivery, also in the signed body as `delivery_id` |
| `X-Agora-Attempt` | 1 for the first attempt |

Both programs below are run by Agora's tests (`services/tests/bots/test_docs_examples.py`).

### Python
```python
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
```

### Node
```js
// A complete Agora bot with Node 18 or newer and no packages: checks the signature, then answers.
// Run:  AGORA_BOT_SECRET=<the secret shown once> node bot_server.mjs 8080   (put it behind https)
import { createHmac, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";

const SECRET = process.env.AGORA_BOT_SECRET;
const seen = new Set(); // delivery ids already handled

function signatureOk(headers, body) {
  const timestamp = headers["x-agora-timestamp"] ?? "";
  if (!/^\d+$/.test(timestamp) || Math.abs(Date.now() / 1000 - Number(timestamp)) > 300) return false; // maybe a replay
  const want = Buffer.from("sha256=" + createHmac("sha256", SECRET).update(`${timestamp}.`).update(body).digest("hex"));
  return (headers["x-agora-signature"] ?? "").split(",").some((s) => { // two signatures for a while after a new secret
    const given = Buffer.from(s.trim());
    return given.length === want.length && timingSafeEqual(given, want);
  });
}

function answer(event) {
  if (event.command === "help") return "Ask me anything, or type /help.";
  return `${event.message.sender.display_name}, you wrote: ${event.message.text}`;
}

createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const body = Buffer.concat(chunks); // the raw bytes: parse them only after the check
  const reply = (status, data) => res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(data));
  if (!signatureOk(req.headers, body)) return reply(401, { error: "bad signature" });
  const event = JSON.parse(body);
  if (seen.has(event.delivery_id)) return reply(200, {}); // Agora sent it again: it was handled already
  seen.add(event.delivery_id);
  reply(200, { reply: answer(event) });
}).listen(Number(process.argv[2]), "127.0.0.1");
```

## 5. Test it, change the secret, find problems
- **Test**: `POST /v1/bots/{id}/test` sends a sample request. The answer shows up in the delivery list, never in a group.
- **Delivery list**: `GET /v1/bots/{id}/deliveries` shows the last 14 days: when, how many attempts, your status code and
  what went wrong. It never holds message text or names.
- **New secret**: `POST /v1/bots/{id}/rotate-secret`. For 24 hours (choose 0 to 72) requests carry both signatures, so you
  can switch without missing anything. If the old secret leaked, use `{"overlap_hours": 0}`: it stops at once.

## 6. When a bot stops
Your bot leaves every group and gets nothing more when you turn it off or delete it, when your account is deactivated,
banned or deleted, or when Agora staff stop it. A private bot also leaves a group when you do. Deleting is final. After
you turn a bot on again, group admins have to add it again.

## 7. Your duties
You receive other people's words. Say in the description what you do with them, keep them no longer than you need, and do
not pass them on or train an AI on them without asking. Agora stops bots that break this.
