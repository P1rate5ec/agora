/**
 * One unlocked device: what the screens talk to. Private keys and message text never leave this browser except inside
 * an encrypted message to accepted keys, or in a backup the member makes and locks with a passphrase.
 *
 * Kinds of encryption: "openpgp" (the live default, message format agora-pgp/v2 in envelope.ts) and "agora-e2e/v1" (the
 * post-quantum suite in protocol.ts), offered only when GET /securemsg/config says `pq_enabled`.
 */
import type { ReportReason } from "@/lib/api/moderation";
import type { OwnDevice, SecureApi, SecureGroup, SecurePerson } from "@/lib/api/securemsg";
import { SecureError, oneLine, randomId } from "./base";
import { makeBackup } from "./backup";
import { onSignal, type TabSignal } from "./db";
import { deviceFingerprint, refreshPeople } from "./directory";
import { MAX_BODY_BYTES } from "./envelope";
import { approveDevice, createDevice, finishSetup, needPassphrase, restoreDevice, startRecovery, type CreateOptions } from "./enroll";
import { toSecureError } from "./errors";
import { acceptJoining, foldGroups, openGroup } from "./groups";
import { exportPrivate } from "./pgp";
import { SUITE as PQ_SUITE, deviceBundle, rotatePrekey, safetyNumber } from "./protocol";
import { receive, releaseHeld, type SyncResult } from "./receive";
import { pgpSafetyNumber } from "./safety";
import { retryMessage, sendMessage, type SendOptions } from "./sending";
import { acceptKeys, acceptOwn, contactOf, dismissOwnAlarm, noteDirectory, reconsider, refuseKeys, retire, setVerified, statusOf, trustedPins, wasVerified } from "./trust";
import type { Alarm, ContactStatus, Conversation, HeldItem, Pin, StoredMessage, VaultState } from "./types";
import { Vault, purgeExpired, type Loaded } from "./vault";

export type Api = SecureApi;
export const PREKEY_ROTATE_MS = 7 * 86400_000;
export { MIN_PASSPHRASE } from "./kdf";
export type { SyncResult, Loaded };

export interface ContactView {
  user_id: string;
  name: string;
  status: ContactStatus;
  /** The devices messages go to now. */
  devices: Pin[];
  /** Devices waiting for a decision. */
  fresh: Pin[];
  refused: Pin[];
  alarm: Alarm | null;
  was_verified: boolean;
  /** To compare. With a change pending it covers the new keys, as the other person's screen does. */
  safety_number: string | null;
}

export class SecureDevice {
  private listeners = new Set<() => void>();
  private off: () => void;
  /** Why this copy can no longer be used (erased or locked in another tab). */
  onGone: ((s: TabSignal) => void) | null = null;
  version = 0;

  constructor(private api: SecureApi, readonly vault: Vault) {
    this.off = onSignal(vault.owner, vault, (s) => {
      if (s === "changed") void vault.refresh().then((ok) => { if (ok) this.bump(); else this.onGone?.("erased"); }).catch(() => undefined);
      else this.onGone?.(s);
    });
  }
  static async create(o: CreateOptions): Promise<SecureDevice> { return new SecureDevice(o.api, await guard(createDevice(o))); }
  static async restore(o: Parameters<typeof restoreDevice>[0]): Promise<{ device: SecureDevice; newKey: boolean }> {
    const r = await guard(restoreDevice(o));
    return { device: new SecureDevice(o.api, r.vault), newKey: r.newKey };
  }
  static async unlock(api: SecureApi, userId: string, passphrase: string): Promise<SecureDevice> {
    await purgeExpired().catch(() => 0);
    const vault = await Vault.open(userId, passphrase);
    await guard(finishSetup(api, vault).catch((e: unknown) => { if (!vault.state.device_id) throw e; }));
    return new SecureDevice(api, vault);
  }
  /** Stop listening; the keys go with this object. */
  close(): void { this.off(); this.listeners.clear(); this.onGone = null; }

  get state(): VaultState { return this.vault.state; }
  get userId(): string { return this.state.user_id; }
  get deviceId(): string { return this.state.device_id; }

  subscribe = (fn: () => void): (() => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; };
  private bump(): void { this.version++; for (const l of [...this.listeners]) l(); }
  /** Run something that changes the archive, then tell the screens. Errors come out as plain sentences. */
  private async doing<T>(p: Promise<T>): Promise<T> {
    try {
      return await p;
    } catch (e) {
      const err = toSecureError(e);
      const now = err.code === "device_removed" ? "removed" : err.code === "device_pending" ? "pending" : null;
      if (now && this.state.device_state !== now) await this.vault.commit((s) => { s.device_state = now; }).catch(() => undefined);
      throw err;
    } finally {
      this.bump();
    }
  }

  // ---------------------------------------------------------------- conversations

  conversations(now = Date.now()): Conversation[] {
    return Object.values(this.state.conversations)
      .map((c) => (c.preview?.expires_at && c.preview.expires_at <= now ? { ...c, preview: null } : c))
      .sort((a, b) => b.updated - a.updated);
  }
  conversation(thread: string): Conversation | null { return this.state.conversations[thread] ?? null; }
  messages(thread: string, limit = 50, before?: number): Promise<{ items: Loaded[]; more: boolean }> { return this.vault.page(thread, limit, before); }
  name(user: string): string { return user === this.userId ? "You" : oneLine(this.state.contacts[user]?.name ?? "") || "Unknown member"; }

  /** The conversation with one person: always the same one. */
  async openDirect(p: Pick<SecurePerson, "user_id" | "display_name">): Promise<Conversation> {
    const thread = `d:${p.user_id}`;
    await this.doing(this.vault.commit((s) => {
      contactOf(s, p.user_id).name = p.display_name;
      if (s.conversations[thread]) return;
      const conv = randomId();
      s.conversations[thread] = { thread, conv, kind: "direct", members: [p.user_id], title: null, updated: Date.now(), unread: 0, preview: null, ttl: 0 };
      s.convs[conv] = thread;
    }));
    return this.state.conversations[thread]!;
  }
  /** Keep unsent text with the conversation, sealed like everything else. Works while the page is locking, too. */
  async saveDraft(thread: string, text: string): Promise<void> {
    const draft = text.trim() ? text.slice(0, MAX_BODY_BYTES) : undefined;
    if (this.state.conversations[thread]?.draft === draft) return;
    await this.vault.commit((s) => { const c = s.conversations[thread]; if (c) { if (draft) c.draft = draft; else delete c.draft; } });
  }
  send(thread: string, body: string, o: SendOptions = {}): Promise<StoredMessage> { return this.doing(sendMessage(this.api, this.vault, thread, body, o)); }
  retry(m: Loaded, o: SendOptions = {}): Promise<StoredMessage> { return this.doing(retryMessage(this.api, this.vault, m, o)); }
  forgetMessage(m: Loaded): Promise<void> {
    return this.doing(this.vault.commit((s) => {
      const c = s.conversations[m.thread];
      if (c?.preview && c.preview.at === m.received && c.preview.from === m.from_user) c.preview = null;
      return { drop: [m.key] };
    }));
  }
  async markRead(thread: string): Promise<void> {
    if (this.state.conversations[thread]?.unread) await this.doing(this.vault.commit((s) => { const c = s.conversations[thread]; if (c) c.unread = 0; }));
  }
  setOption(thread: string, o: { ttl?: number; muted?: boolean }): Promise<void> {
    return this.doing(this.vault.commit((s) => { const c = s.conversations[thread]; if (c) Object.assign(c, o); }));
  }
  /** Delete the messages of a conversation from this device. A group stays in the list until you leave it. */
  async clear(thread: string): Promise<void> {
    const drop = await this.vault.threadKeys(thread);
    await this.doing((async () => {
      for (let i = 0; i < drop.length; i += 500) await this.vault.commit(() => ({ drop: drop.slice(i, i + 500) }));
      await this.vault.commit((s) => {
        const c = s.conversations[thread];
        if (!c) return;
        if (c.kind === "group" && !c.left) { c.preview = null; c.unread = 0; return; }
        delete s.conversations[thread];
        for (const [k, v] of Object.entries(s.convs)) if (v === thread) delete s.convs[k];
      });
    })());
  }
  /** Erase disappearing messages whose time is up. */
  async purge(now = Date.now()): Promise<number> {
    const n = await purgeExpired(now);
    const stale = (c: Conversation) => !!c.preview?.expires_at && c.preview.expires_at <= now;
    if (Object.values(this.state.conversations).some(stale)) await this.vault.commit((s) => { for (const c of Object.values(s.conversations)) if (stale(c)) c.preview = null; });
    if (n) this.bump();
    return n;
  }

  // ---------------------------------------------------------------- mail

  async sync(): Promise<SyncResult> {
    return this.doing((async () => {
      const { groups } = await this.api.groups();
      await this.vault.commit((s) => { foldGroups(s, groups); });
      const r = await receive(this.api, this.vault);
      await this.vault.commit((s) => { s.device_state = "active"; });
      return r;
    })());
  }
  heldItems(): Promise<{ key: string; item: HeldItem }[]> { return this.vault.heldItems(); }
  /** Accept the one device that signed a message from someone Agora no longer lists for this member. */
  async trustHeldSender(user: string, fpr: string): Promise<{ received: number; rejected: number }> {
    const h = (await this.heldItems()).find((x) => x.item.from_user === user && x.item.item.sender_device?.fingerprint === fpr);
    const d = h?.item.item.sender_device;
    if (!d) return { received: 0, rejected: 0 };
    await this.vault.commit((s) => {
      const c = contactOf(s, user);
      if (!c.pins.some((p) => p.fpr === fpr)) c.pins.push({ fpr, device_id: d.device_id, suite: d.suite, openpgp_key: d.openpgp_key, bundle: d.bundle, first_seen: Date.now(), state: "retired", retired_at: Date.now() });
    });
    return this.doing(releaseHeld(this.vault));
  }
  async discardHeld(user: string): Promise<void> {
    const keys = (await this.heldItems()).filter((x) => x.item.from_user === user).map((x) => x.key);
    await this.doing(this.vault.commit(() => ({ unhold: keys, seen: keys.map((key) => ({ key, at: Date.now() })) })));
  }

  // ---------------------------------------------------------------- people and trust

  people(q = ""): Promise<{ people: SecurePerson[]; more: boolean }> { return this.api.contacts(q); }
  /** Ask Agora for someone's current keys and note any change. */
  async check(users: string[], thread?: string): Promise<void> {
    const c = thread ? this.state.conversations[thread] : undefined;
    await this.doing(refreshPeople(this.api, this.vault, users, c?.kind === "group" ? c.conv : undefined).then(() => undefined));
  }
  contact(user: string): ContactView {
    const c = this.state.contacts[user];
    const devices = trustedPins(c);
    const fresh = (c?.pins ?? []).filter((p) => p.state === "new");
    return { user_id: user, name: this.name(user), status: statusOf(c), devices, fresh, refused: (c?.pins ?? []).filter((p) => p.state === "refused"),
      alarm: c?.alarm ?? null, was_verified: wasVerified(c), safety_number: this.numberWith(user, [...devices, ...fresh]) };
  }
  private numberWith(user: string, theirs: Pin[]): string | null {
    const mine = trustedPins(this.state.contacts[this.userId]);
    if (!theirs.length || user === this.userId) return null;
    return this.state.mode === "openpgp" ? pgpSafetyNumber(this.userId, mine.map((p) => p.fpr), user, theirs.map((p) => p.fpr))
      : safetyNumber(this.userId, mine.map((p) => p.bundle!), user, theirs.map((p) => p.bundle!));
  }
  /** `shown`: the new fingerprints that were on screen. `compared`: the member compared the safety number. */
  async accept(user: string, shown: string[], compared: boolean): Promise<{ received: number; rejected: number }> {
    let ok = false;
    await this.doing(this.vault.commit((s) => { ok = acceptKeys(s, user, shown, compared, Date.now()); }));
    if (!ok) throw new SecureError("keys_changed", "Their keys changed again, or need comparing first. Look at them once more.");
    return this.doing(releaseHeld(this.vault));
  }
  refuse(user: string, shown: string[]): Promise<void> { return this.doing(this.vault.commit((s) => refuseKeys(s, user, shown))); }
  reconsider(user: string): Promise<void> { return this.doing(this.vault.commit((s) => reconsider(s, user))); }
  async verify(user: string, fprs: string[] | null): Promise<void> {
    let ok = false;
    await this.doing(this.vault.commit((s) => { ok = setVerified(s, user, fprs, Date.now()); }));
    if (!ok) throw new SecureError("keys_changed", "Their keys changed while you were comparing. Compare the new number.");
  }
  report(user: string, reason: ReportReason, note: string, messages: StoredMessage[]): Promise<{ report_id: string }> {
    return this.doing(this.api.report({ user_id: user, reason, ...(note ? { note } : {}),
      messages: messages.map((m) => ({ conv: this.state.conversations[m.thread]?.conv ?? "", msg: m.id, sent: m.sent, body: m.body })) }));
  }

  // ---------------------------------------------------------------- groups

  async groups(): Promise<SecureGroup[]> {
    const { groups } = await this.doing(this.api.groups());
    await this.doing(this.vault.commit((s) => { foldGroups(s, groups); }));
    return groups;
  }
  async startGroup(users: string[], title: string): Promise<Conversation> {
    const g = await this.doing(this.api.createGroup([...new Set(users)]));
    const extra = g.members.filter((m) => m.user_id !== this.userId && !users.includes(m.user_id));
    if (extra.length) throw new SecureError("group_changed", "Agora added someone you did not choose, so this group was not opened here.");
    let c: Conversation | null = null;
    await this.doing(this.vault.commit((s) => { c = openGroup(s, g, users, title.trim().slice(0, 80) || null); foldGroups(s, [...this.others(s, g.conv), g]); }));
    return c!;
  }
  /** Groups other than `conv` as they are known here, so folding one fresh answer does not mark the rest as left. */
  private others(s: VaultState, conv: string): SecureGroup[] {
    return Object.values(s.conversations).filter((c) => c.kind === "group" && !c.left && c.conv !== conv).map((c) => ({
      conv: c.conv, version: c.version ?? 1, my_state: "joined" as const, owner_user_id: c.owner ?? "", invited_by: null, created_at: "",
      members: [...c.members, ...(c.joining ?? [])].map((u) => ({ user_id: u, display_name: s.contacts[u]?.name ?? "", state: "joined" as const, reachable: true })) }));
  }
  /** Join after seeing exactly these people. */
  async joinGroup(g: SecureGroup): Promise<Conversation> {
    const seen = g.members.map((m) => m.user_id);
    const now = await this.doing(this.api.groupAct("accept", g.conv));
    await this.doing(this.vault.commit((s) => { openGroup(s, now, seen, null); foldGroups(s, [...this.others(s, g.conv), now]); }));
    await this.doing(releaseHeld(this.vault));
    return this.state.conversations[`g:${g.conv}`]!;
  }
  async declineGroup(conv: string): Promise<void> { await this.doing(this.api.groupAct("decline", conv)); }
  async leaveGroup(thread: string): Promise<void> {
    const c = this.state.conversations[thread];
    if (!c) return;
    await this.doing(this.api.leaveGroup(c.conv));
    await this.doing(this.vault.commit((s) => { const x = s.conversations[thread]; if (x) x.left = true; }));
  }
  async changeMember(thread: string, action: "invite" | "remove", user: string): Promise<void> {
    const c = this.state.conversations[thread]!;
    const g = await this.doing(this.api.groupMember(action, c.conv, user));
    await this.doing(this.vault.commit((s) => { foldGroups(s, [...this.others(s, c.conv), g]); if (action === "invite") acceptJoining(s, thread, [user]); }));
  }
  async acceptMembers(thread: string, shown: string[]): Promise<void> {
    await this.doing(this.vault.commit((s) => acceptJoining(s, thread, shown)));
    await this.doing(releaseHeld(this.vault));
  }

  // ---------------------------------------------------------------- my devices

  /** All my devices, and whether this browser sends them copies. Notes changes of the active ones. */
  async myDevices(): Promise<(OwnDevice & { trust: "this" | "trusted" | "new" | "refused" | "pending" })[]> {
    const { devices } = await this.doing(this.api.myDevices());
    const me = devices.find((d) => d.device_id === this.deviceId);
    await this.doing(refreshPeople(this.api, this.vault, [this.userId]).then(() => undefined));
    const state = me ? me.state : "removed";
    if (state !== this.state.device_state) await this.doing(this.vault.commit((s) => { s.device_state = state; }));
    // The fingerprint shown (and compared, and signed) is the one computed here from the key itself.
    const own = await Promise.all(devices.map(async (d) => ({ ...d, fingerprint: (await deviceFingerprint(d)) ?? "" })));
    return own.map((d) => {
      const p = this.state.contacts[this.userId]?.pins.find((x) => x.fpr === d.fingerprint);
      const trust = d.device_id === this.deviceId ? "this" : d.state === "pending" ? "pending" : p?.state === "trusted" ? "trusted" : p?.state === "refused" ? "refused" : "new";
      return { ...d, trust };
    });
  }
  /** After comparing the fingerprint on both screens. Signs for my contacts and lets that device have my messages. */
  async approve(d: OwnDevice): Promise<void> {
    if (!d.fingerprint || (await guard(deviceFingerprint(d))) !== d.fingerprint) throw new SecureError("keys_changed", "This device's key is not the one that was shown. Look at the list again.");
    await this.doing(approveDevice(this.api, this.state, d)); // its answer is not needed: the key checked above is the one kept
    await this.doing(this.vault.commit((s) => {
      noteDirectory(s, s.user_id, { devices: [...trustedPins(s.contacts[s.user_id]).map(asDevice), d], unusable: [], hist: null, endorsed: new Set(), reset: false, broken: false, name: null }, Date.now());
      acceptOwn(s, d.fingerprint);
    }));
  }
  /** Agora showed a different past of my own devices than this browser remembers. */
  get ownAlarm(): boolean { return this.state.contacts[this.userId]?.alarm === "history"; }
  dismissOwnAlarm(): Promise<void> { return this.doing(this.vault.commit(dismissOwnAlarm)); }
  /** An active device of mine that this browser does not know yet, after comparing its fingerprint. */
  async acceptOwnDevice(fpr: string): Promise<void> {
    let ok = false;
    await this.doing(this.vault.commit((s) => { ok = acceptOwn(s, fpr); }));
    if (!ok) throw new SecureError("keys_changed", "Your devices changed in the meantime. Look at the list again.");
    await this.doing(releaseHeld(this.vault));
  }
  async revoke(deviceId: string): Promise<void> {
    await this.doing(this.api.revoke(deviceId));
    await this.doing(this.vault.commit((s) => {
      const c = contactOf(s, s.user_id);
      if (deviceId === s.device_id) s.device_state = "removed";
      for (const p of c.pins) if (p.device_id === deviceId && p.state !== "refused") retire(p, Date.now());
    }));
  }
  rename(deviceId: string, name: string): Promise<OwnDevice> { return this.doing(this.api.renameDevice(deviceId, name)); }
  recover(): Promise<OwnDevice> { return this.doing(startRecovery(this.api, this.state)); }
  finishRecovery(): Promise<OwnDevice> { return this.doing(this.api.finishRecovery(this.deviceId)); }

  /** Post-quantum mode: a fresh signed prekey about weekly. Nothing to do for OpenPGP. */
  async rotateIfDue(now = Date.now()): Promise<boolean> {
    const s = this.state;
    if (s.mode !== PQ_SUITE || !s.pq || now - (s.prekey_rotated ?? 0) < PREKEY_ROTATE_MS) return false;
    const next = rotatePrekey(s.pq);
    await this.vault.commit((x) => { x.pq = next; x.prekey_rotated = now; }); // keep the secret before publishing the key
    await this.doing(this.api.rotatePrekey(this.deviceId, deviceBundle(next)));
    return true;
  }

  // ---------------------------------------------------------------- settings

  setIdleMinutes(n: number): Promise<void> { return this.doing(this.vault.commit((s) => { s.prefs.idle_minutes = n; })); }
  async backup(passphrase: string): Promise<string> {
    needPassphrase(passphrase);
    const text = await makeBackup(this.vault, passphrase);
    await this.doing(this.vault.commit((s) => { s.backup_at = Date.now(); }));
    return text;
  }
  /** Only the OpenPGP key, for another program. */
  exportKey(passphrase: string): Promise<string> {
    needPassphrase(passphrase);
    if (!this.state.pgp) throw new SecureError("bad_key", "This device does not use an OpenPGP key.");
    return exportPrivate(this.state.pgp.privateKey, passphrase);
  }
  async changePassphrase(old: string, next: string): Promise<void> {
    needPassphrase(next);
    await this.doing(Vault.changePassphrase(this.userId, old, next));
  }
}
const asDevice = (p: Pin) => ({ device_id: p.device_id, suite: p.suite, bundle: p.bundle, openpgp_key: p.openpgp_key, fingerprint: p.fpr });
async function guard<T>(p: Promise<T>): Promise<T> {
  try { return await p; } catch (e) { throw toSecureError(e); }
}
