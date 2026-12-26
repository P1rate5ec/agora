// Matches services/agora/modules/vault/recovery_router.py. Only ciphertext, wrapped shares and public keys go here:
// the recovery key, shares in the clear and the identity private key never leave the device.
import { http } from "./http";
import type { Envelope } from "@/lib/vault/crypto";
import type { BackupBody } from "@/lib/crypto/recovery";

export interface BackupCopy extends Omit<BackupBody, "version"> { key_fingerprint: string | null; created_at: string; updated_at: string }
export interface StoredBackup extends BackupBody {
  /** Which vault key it holds; null for an old backup nobody can place. */
  key_fingerprint: string | null;
  created_at: string;
  updated_at: string;
  /** Backups of earlier vault keys, newest first. Each opens only with the recovery key made for it. */
  previous: (BackupCopy & { replaced_at: string })[];
  /** Signed in recently enough to replace or delete it. */
  can_change: boolean;
}
/** `expected_key_check`: of the backup being replaced, so one the member has not seen is never lost. */
export interface NewBackup extends BackupBody { key_fingerprint: string; expected_key_check?: string }
export interface ContactShare { contact_id: string; envelope: Envelope; recipient_fingerprint: string; acknowledge_key_change?: boolean }
export interface RecoveryContacts {
  threshold: number | null;
  matches_backup: boolean;
  updated_at: string | null;
  contacts: { contact_id: string; display_name: string; can_help?: boolean; key_changed?: boolean }[];
  /** Signed in recently enough to choose or remove them. */
  can_change?: boolean;
}
export interface HeldShare { owner_id: string; display_name: string; threshold: number; since: string }
export interface RecoveryRequest {
  id: string;
  status: "open" | "completed" | "cancelled" | "expired";
  threshold: number;
  temp_public_key: string;
  created_at: string;
  release_at: string;
  expires_at: string;
  approvals: number;
  released: boolean;
  contacts: { contact_id: string; display_name: string; state: "pending" | "approved" | "declined" }[];
  shares: Envelope[];
}
export interface IncomingRequest {
  id: string;
  owner_id: string;
  display_name: string;
  created_at: string;
  expires_at: string;
  temp_public_key: string;
  my_envelope: Envelope;
}
const e = encodeURIComponent;

export const vaultBackup = {
  putBackup: (body: NewBackup) => http.put<StoredBackup>("/vault/keys/me/backup", body),
  getBackup: () => http.get<StoredBackup>("/vault/keys/me/backup"),
  deleteBackup: () => http.del<{ deleted: boolean }>("/vault/keys/me/backup"),
  deleteEarlierBackups: () => http.del<{ deleted: boolean }>("/vault/keys/me/backup/previous"),
  putContacts: (threshold: number, shares: ContactShare[]) =>
    http.put<RecoveryContacts>("/vault/recovery/contacts", { threshold, shares }),
  getContacts: () => http.get<RecoveryContacts>("/vault/recovery/contacts"),
  deleteContacts: () => http.del<{ deleted: boolean }>("/vault/recovery/contacts"),
  held: () => http.get<HeldShare[]>("/vault/recovery/held"),
  /** Stop being someone's trusted contact: my piece is deleted and they are told. */
  stopHolding: (owner: string) => http.del<{ held: boolean }>(`/vault/recovery/held/${e(owner)}`),
  createRequest: (temp_public_key: string) => http.post<RecoveryRequest>("/vault/recovery/requests", { temp_public_key }),
  myRequest: () => http.get<RecoveryRequest | null>("/vault/recovery/requests/mine"),
  incoming: () => http.get<IncomingRequest[]>("/vault/recovery/requests/incoming"),
  cancel: (id: string) => http.post<RecoveryRequest>(`/vault/recovery/requests/${e(id)}/cancel`),
  complete: (id: string) => http.post<RecoveryRequest>(`/vault/recovery/requests/${e(id)}/complete`),
  approve: (id: string, envelope: Envelope) => http.post<{ request_id: string; decision: string }>(`/vault/recovery/requests/${e(id)}/approve`, { envelope }),
  decline: (id: string) => http.post<{ request_id: string; decision: string }>(`/vault/recovery/requests/${e(id)}/decline`),
};
