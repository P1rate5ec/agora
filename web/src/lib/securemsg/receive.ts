/**
 * Bring in what waits on Agora. Order matters: check, store durably, only then tell Agora to delete its copy.
 * - Signed by an accepted key and valid in every respect: stored in its conversation.
 * - From a key or person not accepted yet: kept aside here, still encrypted, until the member decides.
 * - Valid, but its time does not fit this device's clock: kept aside too, and opened by itself once the time fits.
 * - Broken, forged, replayed or already over: never shown. The member is told how many and who they claimed to be from.
 * - Anything uncertain (network, a part of the app that did not load, no room): left on Agora and tried again next time.
 */
import type { InboxItemWire, SecureApi } from "@/lib/api/securemsg";
import { oneLine } from "./base";
import { withLock } from "./db";
import { deviceFingerprint, isOffline, refreshPeople } from "./directory";
import { MAX_AGE, MAX_FUTURE, type Envelope } from "./envelope";
import { contactOf, readable } from "./trust";
import type { Conversation, HeldItem, HeldReason, StoredMessage, VaultState } from "./types";
import type { Changes, Vault } from "./vault";
import { openItem } from "./wire";

export interface SyncResult {
  received: number;
  held: number;
  /** Claimed sender -> how many messages failed the checks and were deleted unread. */
  rejected: Record<string, number>;
  /** Left on Agora: this browser already keeps too many aside from that person. */
  waiting: number;
}
const MAX_HELD_PER_PERSON = 100;
const MAX_HELD_BYTES = 20_000_000;
const MAX_PAGES = 40;

type Verdict =
  | { kind: "open"; key: string; env: Envelope; fpr: string }
  | { kind: "hold"; key: string; reason: HeldReason; fpr: string; sent?: number }
  | { kind: "drop"; key: string | null; bad: boolean };

/** What to do with one item, judged only by what this device has pinned. `now` is the time for the freshness check. */
export async function judge(vault: Vault, item: InboxItemWire, now: number): Promise<Verdict> {
  const s = vault.state;
  if (typeof item?.header?.msg !== "string" || typeof item.header.conv !== "string" || typeof item.sender_user_id !== "string") return { kind: "drop", key: null, bad: true };
  const key = await vault.messageKey(item.sender_user_id, item.header.msg);
  if (await vault.hasSeen(key)) return { kind: "drop", key, bad: false };
  const fpr = item.sender_device ? await deviceFingerprint(item.sender_device) : null;
  if (!fpr) return { kind: "drop", key: null, bad: true };
  const contact = s.contacts[item.sender_user_id];
  const pin = readable(contact, fpr);
  if (!pin) {
    const p = contact?.pins.find((x) => x.fpr === fpr);
    return { kind: "hold", key, fpr, reason: p?.state === "refused" ? "refused_key" : p ? "new_key" : "unknown_sender" };
  }
  try {
    const { env, refusal } = await openItem(s, item, pin, now);
    // A removed device's key only vouches for what was written before its removal was noticed here.
    if (pin.state === "retired" && pin.retired_at && env.sent > pin.retired_at + MAX_FUTURE) return { kind: "drop", key: null, bad: true };
    if (refusal === "time" && clockMayBeOff(env.sent, item.accepted_at, now)) return { kind: "hold", key, fpr, reason: "clock", sent: env.sent };
    if (refusal === "expired") return { kind: "drop", key, bad: false };
    return refusal ? { kind: "drop", key: null, bad: true } : { kind: "open", key, env, fpr };
  } catch (e) {
    if (isOffline(e)) throw e; // a part of the app is missing here, which says nothing about the message
    return { kind: "drop", key: null, bad: true };
  }
}
/** Written in the future, or long ago but handed in right after it was written: then a clock is wrong, not the message.
 * Agora's word for `accepted_at` can at most get a message kept aside, never shown. */
function clockMayBeOff(sent: number, accepted: unknown, now: number): boolean {
  if (sent > now + MAX_FUTURE) return true;
  const at = typeof accepted === "string" ? Date.parse(accepted) : NaN;
  return Math.abs(at - sent) <= MAX_AGE;
}
const timeFits = (sent: number, now: number) => sent <= now + MAX_FUTURE && sent >= now - MAX_AGE;

const previewText = (body: string) => body.replace(/\s+/g, " ").trim().slice(0, 120);

export function touchPreview(c: Conversation, m: StoredMessage): void {
  c.updated = Math.max(c.updated, m.received);
  c.preview = { text: previewText(m.body), from: m.from_user, at: m.received, expires_at: m.expires_at };
}

/** Put an opened message in its conversation, or say why it does not fit there. Runs inside a commit: may repeat. */
export function place(s: VaultState, env: Envelope, fpr: string, now: number): { put: StoredMessage[] } | HeldReason | "bad" {
  const me = s.user_id;
  let c: Conversation | undefined;
  const known = s.convs[env.conv];
  if (env.group) {
    c = known ? s.conversations[known] : undefined;
    if (known && c?.kind !== "group") return "bad";
    if (!c || c.left) return "group";
    if (env.from.user !== me && !c.members.includes(env.from.user)) return "group";
    if (!c.title) c.title = oneLine(env.group.title) || null;
    const extra = env.group.members.filter((u) => u !== me && !c!.members.includes(u) && !(c!.joining ?? []).includes(u));
    if (extra.length) c.joining = [...(c.joining ?? []), ...extra];
  } else {
    const others = [...new Set([env.from.user, ...env.to.map((d) => d.user)])].filter((u) => u !== me);
    const other = others[0] ?? me;
    const thread = `d:${other}`;
    if (known && known !== thread) return "bad";
    c = s.conversations[thread] ??= { thread, conv: env.conv, kind: "direct", members: [other], title: null, updated: 0, unread: 0, preview: null, ttl: 0 };
    s.convs[env.conv] = thread;
  }
  const outgoing = env.from.user === me;
  const verified = outgoing || !!contactOf(s, env.from.user).verified?.fprs.includes(fpr);
  const m: StoredMessage = { id: env.msg, thread: c.thread, kind: "msg", from_user: env.from.user, body: env.body, sent: Math.min(env.sent, now), received: now,
    outgoing, expires_at: env.expires_at, fpr, verified, ...(outgoing ? { status: "sent" as const } : {}) };
  touchPreview(c, m);
  if (!outgoing) c.unread += 1;
  return { put: [m] };
}

export async function receive(api: SecureApi, vault: Vault): Promise<SyncResult> {
  const out: SyncResult = { received: 0, held: 0, rejected: {}, waiting: 0 };
  await withLock(`sync.${vault.owner}`, async () => {
    await vault.refresh();
    out.received += (await release(vault, true)).received;
    const device = vault.state.device_id;
    const asked = new Set<string>();
    let held: Totals | null = null;
    let after: string | null = null;
    for (let page = 0; page < MAX_PAGES; page++) {
      const { items, next } = await api.fetch(device, after);
      await vault.refresh();
      // Current keys of everyone in this page, once per run. In a group the conversation is what allows the question.
      const direct = new Set<string>();
      const inGroup = new Map<string, Set<string>>();
      for (const i of items) {
        if (asked.has(i.sender_user_id)) continue;
        const c = vault.state.conversations[vault.state.convs[i.header?.conv] ?? ""];
        if (c?.kind === "group") inGroup.set(c.conv, (inGroup.get(c.conv) ?? new Set()).add(i.sender_user_id));
        else direct.add(i.sender_user_id);
        asked.add(i.sender_user_id);
      }
      if (direct.size) await refreshPeople(api, vault, [...direct]);
      for (const [conv, users] of inGroup) await refreshPeople(api, vault, [...users], conv);

      const now = Date.now();
      const verdicts: { item: InboxItemWire; v: Verdict }[] = [];
      const inPage = new Set<string>();
      for (const item of items) {
        let v = await judge(vault, item, now);
        if (v.kind !== "drop" && inPage.has(v.key)) v = { kind: "drop", key: v.key, bad: false };
        if (v.key) inPage.add(v.key);
        verdicts.push({ item, v });
      }
      if (!held && verdicts.some((x) => x.v.kind !== "drop")) held = await heldTotals(vault);
      const start: Totals | null = held;
      const size = (i: InboxItemWire) => i.ciphertext.length + 2000;
      let done: string[] = [];
      let tally: SyncResult = { received: 0, held: 0, rejected: {}, waiting: 0 };
      let totals: Totals | null = start;
      await vault.commit((s) => {
        done = [];
        tally = { received: 0, held: 0, rejected: {}, waiting: 0 };
        totals = start ? { count: { ...start.count }, bytes: start.bytes } : null;
        const ch: Required<Pick<Changes, "put" | "seen" | "hold">> = { put: [], seen: [], hold: [] };
        const refuse = (item: InboxItemWire) => { tally.rejected[item.sender_user_id] = (tally.rejected[item.sender_user_id] ?? 0) + 1; done.push(item.delivery_id); };
        const hold = (item: InboxItemWire, key: string, reason: HeldReason, fpr: string, sent?: number) => {
          const u = item.sender_user_id;
          if ((totals!.count[u] ?? 0) >= MAX_HELD_PER_PERSON || totals!.bytes + size(item) > MAX_HELD_BYTES) { tally.waiting++; return; }
          totals!.count[u] = (totals!.count[u] ?? 0) + 1;
          totals!.bytes += size(item);
          // The fingerprint kept (and shown) is the one computed here from the key itself.
          const h: HeldItem = { item: { ...item, sender_device: { ...item.sender_device!, fingerprint: fpr } }, from_user: u, reason, at: now, thread: s.convs[item.header.conv] ?? null, ...(sent !== undefined ? { sent } : {}) };
          ch.hold.push({ key, item: h });
          tally.held++;
          done.push(item.delivery_id);
        };
        for (const { item, v } of verdicts) {
          if (v.kind === "drop") {
            if (v.bad) { refuse(item); continue; }
            if (v.key) ch.seen.push({ key: v.key, at: now });
            done.push(item.delivery_id);
          } else if (v.kind === "hold") hold(item, v.key, v.reason, v.fpr, v.sent);
          else {
            const p = place(s, v.env, v.fpr, now);
            if (p === "bad") { refuse(item); continue; }
            if (typeof p === "string") { hold(item, v.key, p, v.fpr); continue; }
            ch.put.push(...p.put);
            ch.seen.push({ key: v.key, at: now });
            tally.received++;
            done.push(item.delivery_id);
          }
        }
        return ch;
      });
      held = totals;
      out.received += tally.received;
      out.held += tally.held;
      out.waiting += tally.waiting;
      for (const [u, n] of Object.entries(tally.rejected)) out.rejected[u] = (out.rejected[u] ?? 0) + n;
      if (done.length) await api.ack(device, done);
      after = next;
      if (!next) break;
    }
  });
  return out;
}

interface Totals { count: Record<string, number>; bytes: number }
async function heldTotals(vault: Vault): Promise<Totals> {
  const count: Record<string, number> = {};
  let bytes = 0;
  for (const { item } of await vault.heldItems()) {
    count[item.from_user] = (count[item.from_user] ?? 0) + 1;
    bytes += item.item.ciphertext.length + 2000;
  }
  return { count, bytes };
}

/** After the member decided (accepted keys, a group, a person): judge what was kept aside again. The freshness check
 * uses the time each message arrived here, so waiting for a decision does not make it too old. */
export function releaseHeld(vault: Vault): Promise<{ received: number; rejected: number }> {
  return withLock(`sync.${vault.owner}`, async () => {
    await vault.refresh();
    return release(vault, false);
  });
}
/** `clockOnly`: just those whose time fits now. Runs under the sync lock. */
async function release(vault: Vault, clockOnly: boolean): Promise<{ received: number; rejected: number }> {
  const out = { received: 0, rejected: 0 };
  const now = Date.now();
  for (const { key, item: h } of await vault.heldItems()) {
    const clock = h.reason === "clock";
    if (clock ? h.sent === undefined || !timeFits(h.sent, now) : clockOnly) continue;
    const v = await judge(vault, h.item, clock ? now : h.at);
    if (v.kind === "hold") {
      // Accepted, but now something else keeps it here: remember the reason that counts.
      const { reason, sent } = v;
      if (reason !== h.reason) await vault.commit(() => ({ hold: [{ key, item: { ...h, reason, ...(sent !== undefined ? { sent } : {}) } }] }));
      continue;
    }
    let got: "in" | "bad" | "wait" | "gone" = "gone";
    await vault.commit((s) => {
      got = "gone";
      if (v.kind === "drop") { got = v.bad ? "bad" : "gone"; return { unhold: [key], ...(v.key ? { seen: [{ key: v.key, at: now }] } : {}) }; }
      if (v.env.expires_at !== null && v.env.expires_at <= now) return { unhold: [key], seen: [{ key, at: now }] };
      const p = place(s, v.env, v.fpr, now);
      if (p === "bad") { got = "bad"; return { unhold: [key] }; }
      if (typeof p === "string") { got = "wait"; return p === h.reason ? {} : { hold: [{ key, item: { ...h, reason: p } }] }; }
      got = "in";
      return { put: p.put, seen: [{ key, at: now }], unhold: [key] };
    });
    if ((got as string) === "in") out.received++;
    if ((got as string) === "bad") out.rejected++;
  }
  return out;
}
