/**
 * A full backup: this device's keys, contacts (with what was verified), conversations and messages, as one file locked
 * with its own passphrase (Argon2id, then AES-256-GCM). Disappearing messages are left out on purpose. The marks of
 * messages already seen come along, so an old message cannot be shown as new after a restore.
 */
import { SecureError, b64d, b64e, randomBytes, utf8 } from "./base";
import { kdfOk, newKdf, passphraseKey, type KdfParams } from "./kdf";
import type { StoredMessage, VaultState } from "./types";
import type { Vault } from "./vault";

const FORMAT = "agora-securemsg-backup/1";
export const MAX_BACKUP_BYTES = 200_000_000;
export interface BackupData { user_id: string; made: number; state: VaultState; messages: StoredMessage[]; seen: { id: string; at: number }[] }
interface BackupFile { format: string; kdf: KdfParams; iv: string; ct: string }

export async function makeBackup(vault: Vault, passphrase: string): Promise<string> {
  const { messages, seen } = await vault.exportAll();
  const state = structuredClone(vault.state);
  for (const c of Object.values(state.conversations)) { if (c.preview?.expires_at) c.preview = null; if (c.ttl) delete c.draft; }
  const keep = messages.filter((m) => !m.expires_at).map(({ wire, key, seq, ...m }) => {
    void wire; void key; void seq;
    return m.status === "sending" ? { ...m, status: "failed" as const, error: "Not confirmed before the backup." } : m;
  });
  const data: BackupData = { user_id: state.user_id, made: Date.now(), state, messages: keep, seen };
  const kdf = newKdf();
  const iv = randomBytes(12);
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: utf8(FORMAT) }, await passphraseKey(passphrase, kdf), utf8(JSON.stringify(data)));
  return JSON.stringify({ format: FORMAT, kdf, iv: b64e(iv), ct: b64e(new Uint8Array(ct)) } satisfies BackupFile);
}

export async function openBackup(text: string, passphrase: string): Promise<BackupData> {
  let f: BackupFile;
  try {
    f = JSON.parse(text) as BackupFile;
  } catch {
    throw new SecureError("bad_backup", "This is not an Agora secure-messages backup.");
  }
  if (f?.format !== FORMAT || !kdfOk(f.kdf) || typeof f.iv !== "string" || typeof f.ct !== "string") throw new SecureError("bad_backup", "This is not an Agora secure-messages backup.");
  const key = await passphraseKey(passphrase, f.kdf);
  let plain: ArrayBuffer;
  try {
    plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64d(f.iv), additionalData: utf8(FORMAT) }, key, b64d(f.ct));
  } catch {
    throw new SecureError("wrong_passphrase", "That is not this backup's passphrase, or the file is damaged.");
  }
  return JSON.parse(new TextDecoder().decode(plain)) as BackupData;
}

export function checkBackup(d: BackupData, userId: string): void {
  if (!d || d.state?.v !== 2 || !Array.isArray(d.messages) || !Array.isArray(d.seen)) throw new SecureError("bad_backup", "This backup is damaged or from a newer version of Agora.");
  if (d.user_id !== userId || d.state.user_id !== userId) throw new SecureError("bad_backup", "This backup belongs to another Agora account. Sign in to that account to restore it.");
}
