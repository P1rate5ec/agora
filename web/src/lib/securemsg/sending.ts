/**
 * Send one message. Who gets a copy is decided from the keys pinned on this device, never from the server's list:
 * the people in the conversation with accepted keys, and the member's own other devices they approved here.
 * The encrypted message is saved before it leaves, so after a lost connection the very same message is offered again
 * and Agora recognises it instead of delivering it twice.
 */
import type { MessageBody, SecureApi, SecureGroup } from "@/lib/api/securemsg";
import { SecureError, randomId, utf8 } from "./base";
import { refreshPeople } from "./directory";
import { MAX_BODY_BYTES, buildEnvelope } from "./envelope";
import { isTemporary, plainError, serverCode } from "./errors";
import { foldGroups } from "./groups";
import { touchPreview } from "./receive";
import { sendablePins, statusOf } from "./trust";
import type { Conversation, Pin, StoredMessage, VaultState } from "./types";
import type { Loaded, Vault } from "./vault";
import { encryptEnvelope } from "./wire";

export function nameOf(s: VaultState, user: string): string {
  return s.contacts[user]?.name ?? "This person";
}
const list = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

export interface SendOptions { ttl?: number; /** Groups: go ahead although some members cannot get it yet. */ skipMissing?: boolean }
interface Plan { conv: Conversation; targets: Pin[]; users: Map<string, string>; missed: string[]; group: SecureGroup | null }

async function plan(api: SecureApi, vault: Vault, thread: string, skipMissing: boolean): Promise<Plan> {
  const c0 = vault.state.conversations[thread];
  if (!c0) throw new SecureError("group_changed", "This conversation is no longer here.");
  if (vault.state.device_state === "removed") throw new SecureError("device_removed", "This device was removed from your account, so it cannot send. Set it up again to continue.");
  const me = vault.state.user_id;
  let group: SecureGroup | null = null;
  if (c0.kind === "group") {
    const { groups } = await api.groups();
    await vault.commit((s) => { foldGroups(s, groups); });
    group = groups.find((g) => g.conv === c0.conv) ?? null;
    const c = vault.state.conversations[thread]!;
    if (!group || c.left) throw new SecureError("group_changed", "You are not in this group any more.");
    if (c.joining?.length) throw new SecureError("group_changed", "The people in this group changed. Review that first; nothing was sent.");
    if (c.members.length < 1) throw new SecureError("group_too_small", "Nobody else is in this group.");
  }
  const notes = c0.kind === "direct" && c0.members[0] === me;
  await refreshPeople(api, vault, notes ? [me] : [...c0.members, me], group ? c0.conv : undefined);
  const s = vault.state;
  const conv = s.conversations[thread]!;
  // Invited people who have not accepted cannot get mail yet: Agora would refuse it.
  const waiting = new Set((group?.members ?? []).filter((m) => m.state !== "joined" || !m.reachable).map((m) => m.user_id));
  const people = notes ? [] : conv.members.filter((u) => !waiting.has(u));
  const changed = people.filter((u) => statusOf(s.contacts[u]) === "changed");
  if (changed.length) {
    throw new SecureError("keys_changed", `Not sent. ${list(changed.map((u) => nameOf(s, u)))} ${changed.length === 1 ? "has" : "have"} new or changed keys. Review them first.`, { users: changed });
  }
  const without = people.filter((u) => !sendablePins(s.contacts[u]).length);
  if (!notes && without.length === people.length) {
    if (conv.kind === "group") throw new SecureError("no_devices", people.length ? "Nobody in this group can receive secure messages yet." : "Nobody else has joined this group yet.", { users: without });
    const known = s.contacts[without[0]!];
    throw new SecureError("no_devices", known?.pins.length ? `${nameOf(s, without[0]!)} has no device that can receive secure messages right now. Ask them to open Secure messages.`
      : `${nameOf(s, without[0]!)} has not set up secure messages yet, or you can no longer write to each other.`, { users: without });
  }
  if (without.length && !skipMissing) {
    throw new SecureError("no_devices", `${list(without.map((u) => nameOf(s, u)))} cannot receive secure messages at the moment.`, { users: without });
  }
  const users = new Map<string, string>();
  const targets: Pin[] = [];
  for (const u of [...people, me]) for (const p of sendablePins(s.contacts[u])) {
    if (p.device_id === s.device_id || p.fpr === s.fpr || users.has(p.device_id)) continue;
    users.set(p.device_id, u);
    targets.push(p);
  }
  if (!targets.length) throw new SecureError("no_devices", "You have no other device yet. Notes to yourself need a second device.");
  return { conv, targets, users, missed: [...without, ...conv.members.filter((u) => waiting.has(u))], group };
}

function checkBody(body: string): string {
  const text = body.replace(/\s+$/, "");
  if (!text.trim()) throw new SecureError("empty", "Write a message first.");
  if (utf8(text).length > MAX_BODY_BYTES) throw new SecureError("too_long", "This message is too long. Split it into parts.");
  return text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "\uFFFD");
}

export async function sendMessage(api: SecureApi, vault: Vault, thread: string, body: string, o: SendOptions = {}): Promise<StoredMessage> {
  const text = checkBody(body);
  const p = await plan(api, vault, thread, !!o.skipMissing);
  const s = vault.state;
  const sent = Date.now();
  const ttl = o.ttl ?? p.conv.ttl;
  const env = buildEnvelope({
    conv: p.conv.conv, msg: randomId(), from: { user: s.user_id, device: s.device_id, fpr: s.fpr },
    to: p.targets.map((t) => ({ user: p.users.get(t.device_id)!, device: t.device_id, fpr: t.fpr })),
    sent, expires_at: ttl ? sent + ttl * 1000 : null,
    group: p.group ? { title: p.conv.title ?? "", members: [s.user_id, ...p.conv.members], version: p.group.version } : null, body: text,
  });
  const wire = await encryptEnvelope(s, env, p.targets);
  const m: StoredMessage = { id: env.msg, thread, kind: "msg", from_user: s.user_id, body: text, sent, received: sent, outgoing: true, expires_at: env.expires_at,
    fpr: s.fpr, verified: true, status: "sending", wire, ...(p.missed.length ? { missed: p.missed } : {}) };
  const key = await vault.messageKey(s.user_id, env.msg);
  await vault.commit((st) => {
    const c = st.conversations[thread];
    if (c) { touchPreview(c, m); delete c.draft; }
    return { put: [m], seen: [{ key, at: sent }] };
  });
  return deliver(api, vault, m, wire);
}

async function deliver(api: SecureApi, vault: Vault, m: StoredMessage, wire: MessageBody): Promise<StoredMessage> {
  let done: StoredMessage;
  try {
    const r = await api.send(wire);
    const { wire: w, error: e, ...rest } = m;
    void w; void e;
    const s = vault.state;
    const full = new Set((r.skipped ?? []).map((x) => x.device_id));
    // Someone missed it only if none of their devices got it.
    const byUser = new Map<string, boolean>();
    for (const [u, c] of Object.entries(s.contacts)) for (const p of c.pins) {
      if (u !== s.user_id && wire.deliveries.some((d) => d.device_id === p.device_id)) byUser.set(u, (byUser.get(u) ?? false) || !full.has(p.device_id));
    }
    const missed = [...new Set([...(m.missed ?? []), ...[...byUser].filter(([, ok]) => !ok).map(([u]) => u)])];
    done = { ...rest, status: "sent", server_expires_at: r.expires_at, ...(missed.length ? { missed } : {}) };
  } catch (e) {
    const { wire: w, ...rest } = m;
    void w;
    const again = serverCode(e) === "unknown_device" ? "Someone's devices changed while this was being sent. Try again." : plainError(e);
    done = { ...rest, status: "failed", error: again, ...(isTemporary(e) ? { wire } : {}) };
  }
  await vault.commit(() => ({ put: [done] }));
  return done;
}

/** Offer a failed message again. With nothing changed it is the very same encrypted message; otherwise it is written
 * anew for the keys accepted now, and the failed copy goes away. */
export async function retryMessage(api: SecureApi, vault: Vault, m: Loaded, o: SendOptions = {}): Promise<StoredMessage> {
  if (m.expires_at && m.expires_at <= Date.now()) throw new SecureError("empty", "This message has already disappeared.");
  if (m.wire) {
    const p = await plan(api, vault, m.thread, true);
    const now = new Set(p.targets.map((t) => t.device_id));
    if (m.wire.deliveries.length === now.size && m.wire.deliveries.every((d) => now.has(d.device_id)) && Date.now() - m.sent < 86400_000) {
      return deliver(api, vault, { ...m, status: "sending" }, m.wire);
    }
  }
  const ttl = m.expires_at ? Math.max(60, Math.round((m.expires_at - m.sent) / 1000)) : 0;
  const out = await sendMessage(api, vault, m.thread, m.body, { ...o, ttl });
  await vault.commit(() => ({ drop: [m.key] }));
  return out;
}
