// Matches services/agora/modules/ifwevanish/router.py. With a split key, Agora only ever gets wrapped pieces.
import { http } from "./http";
import type { Envelope } from "@/lib/vault/crypto";

export type DepositState = "active" | "release_pending" | "releasable" | "released" | "cancelled";
export type Role = "company" | "member" | "agent" | "arbiter" | "beneficiary";
export type KeyMode = "threshold" | "server";
export type Can = "check_in" | "manage" | "answer_breach" | "report_gone" | "report_breach" | "withdraw_breach" | "decide"
  | "withdraw_approval" | "receive" | "leave";

export interface DepositSummary {
  id: string; title: string; state: DepositState; mode: KeyMode; your_roles: Role[]; depositor_name: string;
  next_due_at: string | null; challenge_until: string | null; cancel_at: string | null; trigger_kind: string | null;
  health: "ok" | "thin" | "broken"; needs_you: boolean;
}
export interface Trigger { kind?: "dissolution" | "missed_heartbeat" | "breach"; by?: string | null; evidence?: string; at?: string; answer?: string; closed_at?: string }
export interface DepositAgent { user_id: string; accepted: boolean; approved: boolean; ready: boolean; fingerprint?: string | null; public_key?: string | null }
export interface Recipient { user_id: string; licence_ref: string; active_until: string | null; active: boolean }
export interface Deposit {
  id: string; title: string; group_id: string | null; company_id: string; depositor_name: string; state: DepositState; mode: KeyMode;
  version: number; artifact_sha256: string; k: number; arbiter_id: string | null; heartbeat_days: number; challenge_days: number;
  last_heartbeat_at: string | null; next_due_at: string | null; trigger: Trigger; challenge_until: string | null;
  released_at: string | null; cancel_at: string | null; your_roles: Role[]; can: Can[]; names: Record<string, string>;
  health: { level: "ok" | "thin" | "broken"; reasons: string[]; agents_ready: number; agents_needed: number; agents_named: number };
  agents: DepositAgent[]; beneficiaries: Recipient[];
  /** Your own part, when you are a release agent. */
  your_agent?: { accepted: boolean; approved: boolean };
  history?: { action: string; by: string | null; at: string; user_id?: string; note?: string; kind?: string }[];
  /** The depositor only. */
  can_resplit?: boolean; has_copy?: boolean; ciphertext_location?: { uri?: string; notes?: string };
}
export interface Person { user_id: string; display_name: string }
export interface PersonKey { user_id: string; can_name: boolean; public_key: string | null; fingerprint: string | null }

export interface ShareBody { user_id: string; envelope: Envelope; fingerprint: string }
/** Either the pieces for the release agents, or the key itself for Agora to seal. */
export interface ProtectionBody { shares?: ShareBody[]; share_ref?: string; owner_envelope?: Envelope; key_b64?: string }
export interface MaterialBody { artifact_sha256: string; ciphertext_b64?: string; ciphertext_location?: { uri: string } }
export interface AgentsBody { release_agents: string[]; k: number }
export interface DepositBody extends ProtectionBody, MaterialBody, AgentsBody {
  title: string; group_id?: string; arbiter_id?: string; heartbeat_days: number; challenge_days: number;
  beneficiaries: { user_id: string; licence_ref?: string; active_until?: string }[]; client_ref: string;
}
export interface MyShare {
  envelope: Envelope | null; share_ref: string; key_changed: boolean;
  recipients: { user_id: string; public_key: string | null; fingerprint: string | null; handed_over: boolean; /** Released, and this person has all the pieces they need. */ enough?: boolean }[];
}
export interface ReleasedKey {
  mode: KeyMode; artifact_sha256: string; ciphertext_location: { uri?: string; notes?: string }; version: number; k: number; has_copy: boolean;
  key_b64?: string; share_ref?: string; shares_ready?: number; shares?: Envelope[];
}

const e = encodeURIComponent;
const at = (id: string, rest = "") => `/ifwevanish/deposits/${e(id)}${rest}`;

export const ifwevanish = {
  list: (offset = 0) => http.get<{ items: DepositSummary[]; next_offset: number | null }>("/ifwevanish/deposits", { offset }),
  get: (id: string) => http.get<Deposit>(at(id)),
  people: async (groupId?: string) => (await http.get<{ items: Person[] }>("/ifwevanish/people", { group_id: groupId || undefined })).items,
  keys: (userIds: string[]) => http.get<PersonKey[]>("/ifwevanish/people/keys", { user_ids: userIds.join(",") }),
  create: (body: DepositBody) => http.post<Deposit>("/ifwevanish/deposits", body),
  settings: (id: string, body: { title?: string; heartbeat_days?: number; challenge_days?: number; arbiter_id?: string }) => http.patch<Deposit>(at(id), body),
  newVersion: (id: string, body: ProtectionBody & MaterialBody & AgentsBody & { note?: string }) => http.post<Deposit>(at(id, "/versions"), body),
  setAgents: (id: string, body: ProtectionBody & AgentsBody) => http.put<Deposit>(at(id, "/agents"), body),
  ownerKey: (id: string) => http.get<{ envelope: Envelope; share_ref: string }>(at(id, "/owner-key")),
  addRecipient: (id: string, body: { user_id: string; licence_ref?: string; active_until?: string }) => http.post<Deposit>(at(id, "/beneficiaries"), body),
  removeRecipient: (id: string, userId: string) => http.del<Deposit>(at(id, `/beneficiaries/${e(userId)}`)),
  checkIn: (id: string) => http.post<Deposit>(at(id, "/heartbeat"), {}),
  cancel: (id: string) => http.post<Deposit>(at(id, "/cancel")),
  stopCancel: (id: string) => http.post<Deposit>(at(id, "/cancel/stop")),
  accept: (id: string) => http.post<Deposit>(at(id, "/accept")),
  leave: (id: string, role: "agent" | "arbiter" | "beneficiary") => http.post<{ left: boolean }>(at(id, "/leave"), { role }),
  reportGone: (id: string, evidence: string) => http.post<Deposit>(at(id, "/dissolution"), { evidence }),
  reportBreach: (id: string, evidence: string) => http.post<Deposit>(at(id, "/breach"), { evidence }),
  answerBreach: (id: string, answer: string) => http.post<Deposit>(at(id, "/breach/answer"), { answer }),
  withdrawBreach: (id: string) => http.post<Deposit>(at(id, "/breach/withdraw")),
  myShare: (id: string) => http.get<MyShare>(at(id, "/my-share")),
  approve: (id: string, shares: ShareBody[]) => http.post<Deposit>(at(id, "/approve-release"), { shares }),
  withdrawApproval: (id: string) => http.post<Deposit>(at(id, "/approve-release/withdraw")),
  key: (id: string) => http.get<ReleasedKey>(at(id, "/key")),
  copy: (id: string) => http.get<{ ciphertext_b64: string; artifact_sha256: string }>(at(id, "/copy")),
};
