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
