// Matches services/agora/modules/score/router.py.
import { http } from "./http";

export type ScoreSide = "model" | "data";
export type ScoreStatus = "proposed" | "open" | "scored" | "released" | "wiped" | "rejected" | "cancelled" | "expired" | "failed";
export interface SheetField { name: string; min: number; max: number; decimals: number }
export interface ScoreFile { name: string; sha256: string; staged: boolean }
export type Sheet = Record<string, number>;
export interface ScoreProposal {
  id: string; title: string; status: ScoreStatus; model_group_id: string; data_group_id: string;
  model_group_name: string | null; data_group_name: string | null; metrics: string[]; schema: { fields: SheetField[] };
  max_bits: number; visibility: "parties" | "public"; approved_by_groups: string[]; ready: Record<ScoreSide, boolean>;
  all_ready: boolean; my_files: ScoreFile[]; sheet: Sheet | null; sheet_sha256: string | null; signed_by_groups: string[];
  seal_id: string | null; released_at: string | null; released: boolean; attempts: number; price_minor: number;
  currency: string; deal_id: string | null; created_at: string; expires_at: string | null; proposed_by_me: boolean;
  asked_by_group: string | null; your_side: ScoreSide | null; can_act: boolean; waiting_for: ScoreSide[]; your_turn: boolean;
  /** The room is closed for everyone, but its files are not confirmed erased yet. */
  erasing: boolean;
}
export interface PublicScore { id: string; title: string; metrics: string[]; schema: { fields: SheetField[] }; sheet: Sheet; sheet_sha256: string }
export interface ScoreInfo {
  available: boolean; text: string; stand_in: boolean; entrypoint: string | null; payments: boolean; max_fields: number;
  max_decimals: number; max_files: number; max_sheets_per_pair: number; max_attempts_per_pair: number; max_file_bytes: number;
}
export interface ScoreInput {
  model_group_id: string; data_group_id: string; title: string; metrics: string[]; sheet_schema: { fields: SheetField[] };
  visibility: "parties" | "public"; price_minor: number; currency: string;
}

const P = "/score/proposals";
const at = (id: string, step = "") => `${P}/${encodeURIComponent(id)}${step}`;
/** Where a file goes (raw body). Exported so the API contract test can check it: uploads bypass `http.post`. */
export const scoreUploadPath = (id: string, groupId: string, name: string) =>
  `${at(id, "/inputs")}?group_id=${encodeURIComponent(groupId)}&name=${encodeURIComponent(name)}`;

export const score = {
  info: () => http.get<ScoreInfo>("/score/info"),
  list: () => http.get<ScoreProposal[]>(P),
  get: (id: string) => http.get<ScoreProposal>(at(id)),
  propose: (body: ScoreInput) => http.post<ScoreProposal>(P, body),
  approve: (id: string) => http.post<ScoreProposal>(at(id, "/approve")),
  reject: (id: string) => http.post<ScoreProposal>(at(id, "/reject")),
  listFiles: (id: string, group_id: string, items: { name: string; sha256: string }[]) =>
    http.post<ScoreProposal>(at(id, "/manifest"), { group_id, items }),
  uploadFile: (id: string, groupId: string, name: string, file: Blob, onProgress?: (f: number) => void) =>
    http.upload<unknown>(scoreUploadPath(id, groupId, name), file, onProgress),
  run: (id: string) => http.post<ScoreProposal>(at(id, "/run")),
  sign: (id: string, sheet_sha256: string) => http.post<ScoreProposal>(at(id, "/sign"), { sheet_sha256 }),
  wipe: (id: string) => http.post<ScoreProposal>(at(id, "/wipe")),
  publicSheet: (id: string) => http.get<PublicScore>(`/score/public/${encodeURIComponent(id)}`),
};
