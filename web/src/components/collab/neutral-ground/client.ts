// Matches services/agora/modules/neutralground/router.py. A "room" on screen is a "session" in the API.
import { authedFetch, errorMessage, http, isMock, ApiError } from "@/lib/api/http";

const enc = encodeURIComponent;
const S = "/neutralground/sessions";

export type RoomStatus = "proposed" | "open" | "wiping" | "wiped" | "cancelled" | "failed";
export interface Side { group_id: string; name: string | null; mine: boolean; slot: "a" | "b" }
export interface RoomFile { item_id: string; group_id: string; name: string; sha256: string; seal_id: string | null; size: number | null; in_room: boolean; name_shared: boolean }
export type ResultStatus = "pending" | "released" | "declined" | "voided";
export interface Result {
  export_id: string; run_id: string | null; requested_by: string | null; artifact_name: string; sha256: string | null; summary: string;
  status: ResultStatus; size: number | null; size_band: string | null; downloadable: boolean; signed_by_groups: string[];
  released_at: string | null; created_at: string | null;
}
export interface Limits { max_file_bytes: number; max_timeout_s: number; timeout_s: number; max_output_files: number; memory_mb: number }
export interface Room {
  session_id: string; group_a_id: string; group_b_id: string | null; opened_by_name: string | null; purpose: string; status: RoomStatus;
  groups: Side[]; provider: string; ttl_days: number; run_approval: boolean; managed: boolean; created_at: string | null;
  expires_at: string | null; wiped_at: string | null; wipe_reason: string | null; manifest_counts: Record<string, number>;
  staged_counts: Record<string, number>; exports: Result[]; my_group_ids: string[]; i_am_admin: boolean; decides_for: string | null;
  invited: boolean; waiting_for_me: ("accept" | "approve" | "sign")[]; limits: Limits; my_manifest?: RoomFile[]; other_names?: string[];
}
export type RunStatus = "proposed" | "queued" | "running" | "succeeded" | "failed" | "timeout" | "oom" | "output_rejected" | "error"
  | "declined" | "withdrawn" | "outdated" | "voided";
export interface Run {
  run_id: string; proposed_by_group: string | null; command: string[]; program: string | null; summary: string; status: RunStatus;
  exit_code: number | null; duration_ms: number | null; timeout_s: number | null; output_files: string[] | null;
  approved_by_groups: string[]; info: { note?: string }; created_at: string | null;
}
export interface LogLine { actor_id: string | null; group_id: string | null; action: string; data: Record<string, unknown> | null; at: string }
export interface ProposeRoom { group_a_id: string; group_b_id?: string; invite_user_id?: string; purpose: string; ttl_days: number; run_approval: boolean }
export interface ProposeRun { program?: string; command?: string[]; args?: string[]; summary: string; timeout_s?: number; output_files: string[] }

export const PAGE = 50;
export const LOG_PAGE = 50;

/** The Blob is sent as the raw body (the API wants the bytes as they are). */
const inputPath = (id: string, groupId: string, name: string) => `${S}/${enc(id)}/inputs?group_id=${enc(groupId)}&name=${enc(name)}`;

export const ng = {
  rooms: (offset = 0) => http.get<Room[]>(S, { limit: PAGE, offset }),
  room: (id: string) => http.get<Room>(`${S}/${enc(id)}`),
  propose: (body: ProposeRoom) => http.post<Room>(S, body),
  accept: (id: string, groupId?: string) => http.post<Room>(`${S}/${enc(id)}/accept`, { group_id: groupId ?? null }),
  cancel: (id: string) => http.post<Partial<Room>>(`${S}/${enc(id)}/cancel`),
  list: (id: string, groupId: string, items: { name: string; sha256: string; name_shared: boolean }[]) =>
    http.post<Room>(`${S}/${enc(id)}/manifest`, { group_id: groupId, items }),
  bring: (id: string, groupId: string, name: string, file: Blob, onProgress?: (f: number) => void) =>
    http.upload<{ size: number }>(inputPath(id, groupId, name), file, onProgress),
  removeFile: (id: string, itemId: string) => http.del<Room>(`${S}/${enc(id)}/manifest/${enc(itemId)}`),
  runs: (id: string) => http.get<Run[]>(`${S}/${enc(id)}/runs`),
  proposeRun: (id: string, body: ProposeRun) => http.post<Run>(`${S}/${enc(id)}/runs`, body),
  approveRun: (runId: string) => http.post<Run>(`/neutralground/runs/${enc(runId)}/approve`),
  declineRun: (runId: string) => http.post<Run>(`/neutralground/runs/${enc(runId)}/decline`),
  askExport: (id: string, name: string, sha256: string, summary: string) =>
    http.post<Result>(`${S}/${enc(id)}/exports`, { artifact_name: name, sha256, summary }),
  sign: (exportId: string) => http.post<Result>(`/neutralground/exports/${enc(exportId)}/sign`),
  decline: (exportId: string) => http.post<Result>(`/neutralground/exports/${enc(exportId)}/decline`),
  wipe: (id: string) => http.post<Room>(`${S}/${enc(id)}/wipe`),
  log: (id: string, offset = 0) => http.get<LogLine[]>(`${S}/${enc(id)}/audit`, { limit: LOG_PAGE, offset, newest_first: true }),
};

/** The bytes of a released result. Not part of `ng`: it does not answer JSON. */
export async function resultFile(exportId: string): Promise<Blob> {
  const path = `/neutralground/exports/${enc(exportId)}/content`;
  if (isMock()) return new Blob([await http.get<string>(path)]);
  const res = await authedFetch("GET", path);
  if (!res.ok) {
    const detail = await res.json().then((b: { detail?: unknown }) => b.detail, () => undefined);
    throw new ApiError(res.status, errorMessage(res.status, detail), detail);
  }
  return res.blob();
}
