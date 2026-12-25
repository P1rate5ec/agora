// Matches services/agora/modules/seal/router.py. The browser sends fingerprints; content only if the member asks Agora to keep it.
import type { ProofFile } from "@/lib/evidence/proof";
import { http } from "./http";

export type RuleType = "all_of" | "k_of_n" | "inactivity";
export interface RuleIn { type: RuleType; approvers?: string[]; k?: number; not_before?: string | null; recipients?: string[]; inactive_days?: number }
export interface Rule extends RuleIn { last_check_in?: string; warned_at?: string | null }
export interface SealPerson { user_id: string; name: string; gone: boolean }
export interface SealView {
  seal_id: string; owner_id: string; owner_name: string; is_owner: boolean; kind: string; title: string;
  /** null for someone asked to open a seal that is still closed. */
  sha256: string | null;
  meta: { title?: string; note?: string; filename?: string }; created_at: string; commit_alg: string; origin: string;
  release_policy: Rule | null; released: boolean; released_at: string | null; has_ciphertext: boolean;
  timestamp: { at: string; methods: Record<string, string>; sandbox?: boolean };
  approvers: (SealPerson & { approved_at: string | null })[]; recipients: SealPerson[]; my_approval: string | null;
  can_approve: boolean; can_open: boolean; opens_after: string | null; code_kept: boolean;
}
export interface SealIn { title: string; note?: string; kind?: string; meta?: { filename?: string }; release_policy?: RuleIn | null }

const s = (id: string) => `/seal/${encodeURIComponent(id)}`;
export const seals = {
  mine: () => http.get<SealView[]>("/seal/mine"),
  shared: () => http.get<SealView[]>("/seal/shared"),
  get: (id: string) => http.get<SealView>(s(id)),
  keys: () => http.get<{ keys: { public_key: string; current: boolean; test_key?: boolean }[] }>("/seal/keys"),
  chain: () => http.get<{ length: number; head_hash: string; at: string | null; outside_timestamps: string[] }>("/seal/chain"),
  createHash: (body: SealIn & { sha256: string; commit_alg?: string; salt?: string }) => http.post<SealView>("/seal/hash", body),
  createStored: (body: SealIn & { payload_b64: string }) => http.post<SealView>("/seal/payload", body),
  approve: (id: string) => http.post<SealView>(`${s(id)}/approve`),
  takeBack: (id: string) => http.del<SealView>(`${s(id)}/approve`),
  replaceApprover: (id: string, old_user_id: string, new_user_id: string) => http.post<SealView>(`${s(id)}/approvers/replace`, { old_user_id, new_user_id }),
  checkIn: (id: string) => http.post<SealView>(`${s(id)}/check-in`),
  erase: (id: string) => http.del<void>(s(id)),
  proof: (id: string) => http.get<ProofFile>(`${s(id)}/proof`),
  payload: (id: string) => http.get<{ payload_b64: string; filename: string }>(`${s(id)}/payload`),
};
export const MAX_STORED_BYTES = 700_000;
