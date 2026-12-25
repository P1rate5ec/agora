// Matches services/agora/modules/securemsg/router.py. The server is a public-key directory plus a sealed mailbox:
// it never receives a private key or plaintext. Other people's ids travel in request bodies only, never in URLs.
import { http } from "./http";
import type { Bundle, Header, HybridSig, WrappedKey } from "@/lib/securemsg/protocol";
import type { ReportReason } from "./moderation";

export type Suite = "openpgp" | "agora-e2e/v1";
export interface SecureConfig {
  suites: Suite[]; default_suite: Suite; pq_enabled: boolean; retention_days: number; max_devices: number;
  min_expiry_seconds: number; message_format: string; max_group_members: number; recovery_wait_hours: number;
  max_device_name: number; neutral_user_id: string; max_body_bytes: number;
}
/** A device of someone, as the key directory lists it. Never a source of trust: see lib/securemsg/trust.ts. */
export interface PublicDevice { device_id: string; suite: Suite; bundle: Bundle | null; openpgp_key: string | null; fingerprint: string; added_at?: string }
export interface OwnDevice extends PublicDevice {
  state: "active" | "pending"; name: string | null; created_at: string; last_used: string | null;
  approved_by_device_id: string | null; recovery_ready_at: string | null; restored: boolean;
}
export type Proof = string | HybridSig;
export interface DeviceBody { suite: Suite; bundle?: Bundle; openpgp_key?: string; name?: string; challenge_id: string; proof: Proof }
export interface Challenge { challenge_id: string; nonce: string; expires_at: string }
export interface DirectoryInfo { display_name: string; history_seq: number; history_head: string }
export interface Directory { users: Record<string, PublicDevice[]>; info: Record<string, DirectoryInfo> }
export interface HistoryEntry {
  user_id: string; seq: number; event: "added" | "approved" | "reset" | "removed"; device_id: string; suite: Suite; fingerprint: string;
  at: number; by_device_id: string | null; by_fingerprint: string | null; statement: string | null; signature: Proof | null; prev: string; hash: string;
}
export interface SecurePerson { user_id: string; display_name: string; has_device: boolean }
export interface SecureGroup {
  conv: string; version: number; my_state: "invited" | "joined" | "declined"; owner_user_id: string;
  invited_by: { user_id: string; display_name: string } | null; created_at: string;
  members: { user_id: string; display_name: string; state: "joined" | "invited"; reachable: boolean }[];
}
export interface MessageBody {
  mode: Suite;
  header: Header;
  nonce: string;
  ciphertext: string;
  sender_device_id: string;
  deliveries: { device_id: string; wrapped_key?: WrappedKey | null }[];
  expires_in_seconds?: number;
}
export interface SendResult { id: string; expires_at: string; duplicate: boolean; skipped: { device_id: string; reason: string }[] }
export interface InboxItemWire {
  delivery_id: string; sender_user_id: string; mode: Suite; header: Header; nonce: string; ciphertext: string;
  wrapped_key: WrappedKey | null; expires_at: string; accepted_at: string;
  sender_device: (PublicDevice & { revoked_at: string | null }) | null;
}
export interface InboxPage { items: InboxItemWire[]; next: string | null; people: Record<string, { display_name: string }> }
export interface SecureReport { user_id: string; reason: ReportReason; note?: string; messages: { conv: string; msg: string; sent: number; body: string }[] }

const dev = (id: string) => `/securemsg/devices/${encodeURIComponent(id)}`;
export const securemsg = {
  config: () => http.get<SecureConfig>("/securemsg/config"),
  // ---- devices
  challenge: (purpose: "register" | "approve" | "recover") => http.post<Challenge>("/securemsg/devices/challenge", { purpose }),
  register: (body: DeviceBody) => http.post<OwnDevice>("/securemsg/devices", body),
  myDevices: () => http.get<{ devices: OwnDevice[] }>("/securemsg/devices/me"),
  renameDevice: (deviceId: string, name: string) => http.put<OwnDevice>(`${dev(deviceId)}/name`, { name }),
  renewKey: (deviceId: string, openpgp_key: string) => http.put<OwnDevice>(`${dev(deviceId)}/key`, { openpgp_key }),
  rotatePrekey: (deviceId: string, bundle: Bundle) => http.put<OwnDevice>(`${dev(deviceId)}/prekey`, { bundle }),
  approve: (body: { device_id: string; approver_device_id: string; challenge_id: string; proof: Proof }) => http.post<OwnDevice>("/securemsg/devices/approve", body),
  recover: (body: { device_id: string; challenge_id: string; proof: Proof }) => http.post<OwnDevice>("/securemsg/devices/recover", body),
  finishRecovery: (device_id: string) => http.post<OwnDevice>("/securemsg/devices/recover/finish", { device_id }),
  revoke: (deviceId: string) => http.del<{ revoked: string }>(dev(deviceId)),
  // ---- other people
  bundles: (user_ids: string[], conv?: string) => http.post<Directory>("/securemsg/bundles/query", { user_ids, ...(conv ? { conv } : {}) }),
  history: (user_id: string, after_seq = 0, conv?: string) =>
    http.post<{ entries: HistoryEntry[] }>("/securemsg/history/query", { user_id, after_seq, ...(conv ? { conv } : {}) }),
  contacts: (q = "") => http.post<{ people: SecurePerson[]; more: boolean }>("/securemsg/contacts/query", q ? { q } : {}),
  // ---- groups of 3 or more
  groups: () => http.get<{ groups: SecureGroup[] }>("/securemsg/groups"),
  createGroup: (user_ids: string[]) => http.post<SecureGroup>("/securemsg/groups", { user_ids }),
  groupAct: (action: "accept" | "decline", conv: string) => http.post<SecureGroup>(`/securemsg/groups/${action}`, { conv }),
  leaveGroup: (conv: string) => http.post<{ conv: string; left: boolean }>("/securemsg/groups/leave", { conv }),
  groupMember: (action: "invite" | "remove", conv: string, user_id: string) => http.post<SecureGroup>(`/securemsg/groups/${action}`, { conv, user_id }),
  // ---- mailbox
  send: (body: MessageBody) => http.post<SendResult>("/securemsg/messages", body),
  fetch: (device_id: string, after?: string | null, limit = 50) =>
    http.post<InboxPage>("/securemsg/inbox/fetch", { device_id, limit, ...(after ? { after } : {}) }),
  ack: (device_id: string, delivery_ids: string[]) => http.post<{ deleted: number }>("/securemsg/inbox/ack", { device_id, delivery_ids }),
  report: (body: SecureReport) => http.post<{ report_id: string }>("/securemsg/reports", body),
};
export type SecureApi = typeof securemsg;
