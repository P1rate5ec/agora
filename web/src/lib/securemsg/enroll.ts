/**
 * Making this browser one of the member's devices: new keys, their own key, or a restored backup, and approving a new
 * device from one already in use. The server hands out a random number (challenge); every signed statement around it is
 * written here, so the server can never get a signature over text of its choosing.
 */
import type { OwnDevice, Proof, SecureApi, Suite } from "@/lib/api/securemsg";
import { SecureError, b64e, randomBytes, sha256Hex, utf8 } from "./base";
import { checkBackup, type BackupData } from "./backup";
import { MIN_PASSPHRASE } from "./kdf";
import { makeKey, type MadeKey } from "./pgp";
import { deviceBundle, newDevice, type DeviceState } from "./protocol";
import { contactOf } from "./trust";
import { probeStorage, withLock } from "./db";
import { isTemporary, toSecureError } from "./errors";
import type { VaultState } from "./types";
import { readHeader, Vault } from "./vault";
import { prove } from "./wire";

export interface DeviceKeys { mode: Suite; fpr: string; pgp?: { privateKey: string; publicKey: string }; pq?: DeviceState }

export async function newKeys(mode: Suite, userId: string, own?: MadeKey, oldPq?: DeviceState): Promise<DeviceKeys> {
  if (mode === "openpgp") {
    const k = own ?? await makeKey();
    return { mode, fpr: k.fpr, pgp: { privateKey: k.privateKey, publicKey: k.publicKey } };
  }
  const pq = oldPq ?? newDevice(userId);
  return { mode, pq, fpr: await pqFingerprint(pq) };
}
async function pqFingerprint(pq: DeviceState): Promise<string> {
  const b = deviceBundle(pq);
  return (await sha256Hex(utf8(b.ik_ed25519 + b.ik_mldsa65))).toUpperCase();
}

/** Ask for the challenge before anything else: this is where Agora may insist on a fresh sign-in. */
export async function askNonce(api: SecureApi, purpose: "register" | "approve" | "recover"): Promise<{ id: string; nonce: string }> {
  const c = await api.challenge(purpose);
  if (!/^[A-Za-z0-9_-]{43}$/.test(c.nonce)) throw new SecureError("server", "Agora sent something unexpected. Try again later.");
  return { id: c.challenge_id, nonce: c.nonce };
}
const signer = (k: DeviceKeys) => ({ mode: k.mode, ...(k.pgp ? { pgp: k.pgp } : {}), ...(k.pq ? { pq: k.pq } : {}) });

export async function registerKeys(api: SecureApi, userId: string, k: DeviceKeys, name: string, ch: { id: string; nonce: string }): Promise<OwnDevice> {
  const proof: Proof = await prove(signer(k), ["agora-securemsg/register/v1", userId, k.mode, k.fpr, ch.nonce].join("|"));
  const dev = await api.register({ suite: k.mode, ...(k.mode === "openpgp" ? { openpgp_key: k.pgp!.publicKey } : { bundle: deviceBundle(k.pq!) }),
    ...(name ? { name } : {}), challenge_id: ch.id, proof });
  if (dev.fingerprint && dev.fingerprint !== k.fpr) throw new SecureError("server", "Agora stored a different key than this device made. Nothing was set up here.");
  return dev;
}

export async function approveDevice(api: SecureApi, s: VaultState, target: { device_id: string; fingerprint: string }): Promise<OwnDevice> {
  const ch = await askNonce(api, "approve");
  const proof = await prove(s, ["agora-securemsg/approve/v1", s.user_id, s.device_id, s.fpr, target.device_id, target.fingerprint, ch.nonce].join("|"));
  return api.approve({ device_id: target.device_id, approver_device_id: s.device_id, challenge_id: ch.id, proof });
}
export async function startRecovery(api: SecureApi, s: VaultState): Promise<OwnDevice> {
  const ch = await askNonce(api, "recover");
  const proof = await prove(s, ["agora-securemsg/recover/v1", s.user_id, s.device_id, s.fpr, ch.nonce].join("|"));
  return api.recover({ device_id: s.device_id, challenge_id: ch.id, proof });
}

function ownPin(s: VaultState): void {
  const c = contactOf(s, s.user_id);
  c.pins = c.pins.filter((p) => p.fpr !== s.fpr);
  c.pins.unshift({ fpr: s.fpr, device_id: s.device_id, suite: s.mode, openpgp_key: s.pgp?.publicKey ?? null, bundle: s.pq ? deviceBundle(s.pq) : null,
    first_seen: s.created, state: "trusted" });
}
export function freshState(userId: string, k: DeviceKeys, dev: Pick<OwnDevice, "device_id" | "state">): VaultState {
  const now = Date.now();
  const s: VaultState = {
    v: 2, mode: k.mode, user_id: userId, device_id: dev.device_id, device_state: dev.state, created: now, fpr: k.fpr, names_key: b64e(randomBytes(32)),
    ...(k.pgp ? { pgp: k.pgp } : {}), ...(k.pq ? { pq: { ...k.pq, device_id: dev.device_id }, prekey_rotated: now } : {}),
    contacts: {}, conversations: {}, convs: {}, next_seq: 1, prefs: { idle_minutes: 15 }, backup_at: null,
  };
  ownPin(s);
  return s;
}

export interface CreateOptions {
  api: SecureApi; userId: string; mode: Suite; passphrase: string; name?: string;
  /** The nameless copy of the member's own key (pgp.importKey), after they saw what will be published. */
  ownKey?: MadeKey;
}
/** The keys are stored here before Agora hears of them. So a lost connection or a closed tab never leaves a device on the
 * account that nobody holds the key of: unlocking finishes the same device (`finishSetup`). */
export function createDevice(o: CreateOptions): Promise<Vault> {
  needPassphrase(o.passphrase);
  return setUpAlone(o.userId, async () => {
    const ch = await askNonce(o.api, "register"); // Agora may ask for a fresh sign-in: before anything is made
    const keys = await newKeys(o.mode, o.userId, o.ownKey);
    const vault = await Vault.create({ ...freshState(o.userId, keys, { device_id: "", state: "pending" }), new_name: o.name ?? "" }, o.passphrase);
    await finishSetup(o.api, vault, ch);
    return vault;
  });
}
/** One set-up at a time in this browser, never over an existing one, and only where it can be stored. */
function setUpAlone<T>(userId: string, fn: () => Promise<T>): Promise<T> {
  return withLock(`setup.${userId}`, async () => {
    await probeStorage();
    if (await readHeader(userId)) throw new SecureError("already_set_up", "Secure messages are already set up in this browser. Reload this page to unlock them.");
    return fn();
  });
}
/** Tell Agora about keys that are already stored here. A lost answer is asked for again: the same key gives the same
 * device. If Agora refuses the key, nothing is left behind; if it cannot be reached, the next unlock tries again. */
export async function finishSetup(api: SecureApi, vault: Vault, ch?: { id: string; nonce: string }): Promise<void> {
  const s = vault.state;
  if (s.device_id) return Vault.relabel(s.user_id, s.device_id);
  const keys: DeviceKeys = { mode: s.mode, fpr: s.fpr, ...(s.pgp ? { pgp: s.pgp } : {}), ...(s.pq ? { pq: s.pq } : {}) };
  let dev: OwnDevice;
  try {
    dev = await registerKeys(api, s.user_id, keys, s.new_name ?? "", ch ?? await askNonce(api, "register"));
  } catch (e) {
    const err = toSecureError(e);
    if (isTemporary(e)) throw new SecureError("offline", "Could not reach Agora. Your keys are kept in this browser: unlock them to finish.");
    if (err.code !== "reauth" && err.code !== "offline") await Vault.erase(s.user_id);
    throw err;
  }
  await vault.commit((x) => {
    x.device_id = dev.device_id;
    x.device_state = dev.state;
    if (x.pq) x.pq = { ...x.pq, device_id: dev.device_id };
    delete x.new_name;
    ownPin(x);
  });
  await Vault.relabel(s.user_id, dev.device_id);
}
export function needPassphrase(p: string): void {
  if (p.length < MIN_PASSPHRASE) throw new SecureError("weak_passphrase", `Use a passphrase of at least ${MIN_PASSPHRASE} characters.`);
}
/** Save locally. If that fails, take the device just registered back off the account rather than leave a dead one. */
async function seal(api: SecureApi, s: VaultState, passphrase: string, isNew: boolean, fill?: (v: Vault) => Promise<void>): Promise<Vault> {
  try {
    return await Vault.create(s, passphrase, fill);
  } catch (e) {
    if (isNew) await api.revoke(s.device_id).catch(() => undefined);
    throw e;
  }
}

export interface Restored { vault: Vault; newKey: boolean }
/** Bring a full backup back. With its key still on the account this browser simply becomes that device again. If the
 * key was removed meanwhile, the messages and contacts come back under a new key, which then needs approving. */
export function restoreDevice(o: RestoreOptions): Promise<Restored> {
  needPassphrase(o.passphrase);
  checkBackup(o.data, o.userId);
  return setUpAlone(o.userId, () => restore(o));
}
interface RestoreOptions { api: SecureApi; userId: string; data: BackupData; passphrase: string; name?: string }
async function restore(o: RestoreOptions): Promise<Restored> {
  const { state, messages, seen } = o.data;
  const old: DeviceKeys = { mode: state.mode, fpr: state.fpr, ...(state.pgp ? { pgp: state.pgp } : {}), ...(state.pq ? { pq: state.pq } : {}) };
  let dev: OwnDevice;
  let keys = old;
  let newKey = false;
  try {
    dev = await registerKeys(o.api, o.userId, old, o.name ?? "", await askNonce(o.api, "register"));
  } catch (e) {
    const code = (e as { detail?: { code?: string } }).detail?.code;
    if (code !== "key_removed" && code !== "key_expired") throw e;
    keys = await newKeys(state.mode, o.userId);
    dev = await registerKeys(o.api, o.userId, keys, o.name ?? "", await askNonce(o.api, "register"));
    newKey = true;
  }
  const s: VaultState = { ...freshState(o.userId, keys, dev), names_key: state.names_key, contacts: structuredClone(state.contacts),
    conversations: structuredClone(state.conversations), convs: { ...state.convs }, prefs: state.prefs, backup_at: newKey ? null : o.data.made ?? null };
  if (newKey) for (const p of contactOf(s, o.userId).pins) if (p.fpr === old.fpr) p.state = "retired";
  ownPin(s);
  s.next_seq = 1;
  const vault = await seal(o.api, s, o.passphrase, !dev.restored, async (v) => {
    const now = Date.now();
    const live = messages.filter((m) => !m.expires_at || m.expires_at > now);
    for (let i = 0; i < live.length; i += 200) await v.commit(() => ({ put: live.slice(i, i + 200) }));
    const marks = seen.map((x) => ({ key: x.id, at: x.at }));
    for (let i = 0; i < marks.length; i += 1000) await v.commit(() => ({ seen: marks.slice(i, i + 1000) }));
  });
  return { vault, newKey };
}

/** Is this browser set up for this member? Reads only the sealed record's label, no crypto. */
export async function savedDevice(userId: string): Promise<{ mode: string; device_id: string } | null> {
  const h = await readHeader(userId);
  return h ? { mode: h.mode, device_id: h.device_id } : null;
}
