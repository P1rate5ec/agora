// Matches services/agora/modules/travelinganalysis/router.py. Until the data owner releases a result, the requester's
// answers say nothing about runs.
import { http } from "./http";

export type ColumnType = "count" | "category" | "float" | "int" | "bool" | "text";
export interface Column { name: string; type: ColumnType; values?: string[] }
export interface Manifest {
  language: string; entrypoint: string; allow_free_text: boolean;
  output_schema: { columns: Column[]; max_rows: number; max_columns?: number; max_bytes?: number };
}
export type PackageStatus = "submitted" | "approved" | "ran" | "released" | "result_rejected" | "rejected" | "withdrawn" | "closed" | "expired";
export type Role = "requester" | "owner";
export type Step = "upload" | "review" | "run" | "release";
export interface PackageRow {
  package_id: string; title: string; status: PackageStatus; owner_group_id: string; owner_group_name: string | null;
  requester_name: string; dataset_title: string | null; viewer_role: Role; waiting_for: Role | null; next_step: Step | null;
  created_at: string; your_turn: boolean;
}
export type CellValue = string | number | boolean | null;
export interface Result {
  result_id: string; status: "pending" | "blocked" | "released" | "rejected"; columns: string[]; rows: CellValue[][] | null;
  suppressed_cells: number; violations: string[]; sha256: string | null; seal_id: string | null; decided_at: string | null;
  ran_at?: string; error?: string | null;
}
export interface CodeFile { path: string; size: number; sha256: string; text: boolean }
export interface Package extends PackageRow {
  description: string; code_sha256: string; code_files: CodeFile[]; manifest: Manifest; seal_id: string | null; min_count: number;
  review_note: string; reviewed_at: string | null; expires_at: string | null; results: Result[]; archive_uploaded: boolean;
  can_act: boolean; earlier_releases?: number; max_releases?: number;
}
export interface Dataset {
  dataset_id: string; owner_group_id: string; title: string; description: string; group_name: string | null; listed: boolean;
  mine: boolean; can_edit: boolean; ready: boolean; files?: { name: string; size: number; sha256: string }[];
}
export interface CodeText { path: string; text: string | null; truncated: boolean; hidden_characters: boolean; size: number }
export interface TravelingInfo {
  available: boolean; text: string; stand_in: boolean; languages: string[]; min_count_floor: number; max_columns: number;
  max_rows: number; max_files: number; max_file_bytes: number;
}
export interface TravelingEvent { by: "you" | "requester" | "owner" | "agora"; action: string; at: string }

const R = "/travelinganalysis";
const e = encodeURIComponent;
const pkg = (id: string, step = "") => `${R}/packages/${e(id)}${step}`;
const ds = (id: string, step = "") => `${R}/datasets/${e(id)}${step}`;
/** Raw-body uploads; exported so the API contract test can check them (they bypass `http.post`). */
export const archiveUploadPath = (id: string) => pkg(id, "/archive");
export const datasetUploadPath = (id: string, name: string) => ds(id, `/files?name=${e(name)}`);

export const traveling = {
  info: () => http.get<TravelingInfo>(`${R}/info`),
  datasets: (groupId?: string) => http.get<Dataset[]>(`${R}/datasets`, groupId ? { group_id: groupId } : undefined),
  createDataset: (body: { owner_group_id: string; title: string; description: string; listed: boolean }) =>
    http.post<Dataset>(`${R}/datasets`, body),
  updateDataset: (id: string, body: { title: string; description: string; listed: boolean }) => http.put<Dataset>(ds(id), body),
  deleteDataset: (id: string) => http.del<unknown>(ds(id)),
  addDatasetFile: (id: string, name: string, file: Blob) => http.upload<Dataset>(datasetUploadPath(id, name), file),
  removeDatasetFile: (id: string, name: string) => http.del<Dataset>(ds(id, `/files?name=${e(name)}`)),
  list: () => http.get<PackageRow[]>(`${R}/packages`),
  get: (id: string) => http.get<Package>(pkg(id)),
  submit: (body: { owner_group_id: string; title: string; description: string; data_ref: string; code_sha256: string; manifest: Manifest }) =>
    http.post<Package>(`${R}/packages`, body),
  uploadArchive: (id: string, archive: Blob, onProgress?: (f: number) => void) =>
    http.upload<unknown>(archiveUploadPath(id), archive, onProgress),
  code: (id: string, path: string) => http.get<CodeText>(pkg(id, "/code"), { path }),
  approve: (id: string, code_sha256: string, min_count: number, note: string) =>
    http.post<Package>(pkg(id, "/review"), { approve: true, code_sha256, min_count, note }),
  decline: (id: string, note: string) => http.post<Package>(pkg(id, "/review"), { approve: false, note }),
  run: (id: string) => http.post<Result>(pkg(id, "/run")),
  withdraw: (id: string) => http.post<Package>(pkg(id, "/withdraw")),
  decide: (resultId: string, release: boolean) => http.post<Result>(`${R}/results/${e(resultId)}/decide`, { release }),
  history: (id: string) => http.get<TravelingEvent[]>(pkg(id, "/audit")),
};
