// Matches services/agora/modules/favorloops/router.py.
import { http } from "@/lib/api/http";

export const CATEGORIES = [
  { value: "code_review", label: "Code review" },
  { value: "proofreading", label: "Proofreading" },
  { value: "skill", label: "A skill or some advice" },
  { value: "instrument_time", label: "Instrument time" },
  { value: "compute", label: "Computing time" },
  { value: "reagent", label: "Spare supplies (described only)" },
  { value: "other", label: "Something else" },
] as const;
export const categoryLabel = (c: string) => CATEGORIES.find((x) => x.value === c)?.label ?? "Something else";

export type Kind = "offer" | "need";
export type ItemStatus = "draft" | "open" | "paused" | "review" | "reserved" | "used" | "withdrawn" | "rejected";
export interface Item {
  id: string; kind: Kind; category: string; title: string; description: string; tags: string[]; hours: number;
  region: string; remote_ok: boolean; status: ItemStatus; review_reasons: string[]; expires_at: string | null; lapsed: boolean;
}
export interface ItemBody {
  category: string; title: string; description: string; tags: string[]; hours: number; region: string; remote_ok: boolean;
}

export interface Listing { title: string; description: string; category: string; hours: number; remote_ok: boolean; region: string }
export type LegStatus = "pending" | "done" | "failed";
export interface Leg {
  id: string; giver_id: string | null; receiver_id: string | null; giver_name: string; receiver_name: string; status: LegStatus;
  category: string; gives: string; gets_for_receiver: string; offer: Listing | null; need: Listing | null;
  you_give: boolean; you_get: boolean; can_confirm: boolean; can_fail: boolean; note: string; assist_id: string | null;
  assist_missing: string | null;
}
export type LoopStatus = "proposed" | "active" | "completed" | "declined" | "expired" | "cancelled";
export interface Loop {
  id: string; status: LoopStatus; size: number; legs: Leg[]; started: boolean; my_answer: boolean | null; accepted_count: number;
  respond_by: string | null; finish_by: string | null; can_leave: boolean; can_message: boolean; created_at: string;
}
export interface LoopNote { id: string; mine: boolean; name: string; body: string; created_at: string }

export const ITEM_PAGE = 100;
export const LOOP_PAGE = 20;
export const MIN_NOTE = 40;

const e = encodeURIComponent;
const base = "/favorloops";
export const favorApi = {
  items: (limit: number) => http.get<Item[]>(`${base}/items/mine`, { limit }),
  add: (body: ItemBody & { kind: Kind }) => http.post<Item>(`${base}/items`, body),
  edit: (id: string, body: ItemBody) => http.patch<Item>(`${base}/items/${e(id)}`, body),
  approve: (id: string) => http.post<Item>(`${base}/items/${e(id)}/approve`),
  pause: (id: string) => http.post<Item>(`${base}/items/${e(id)}/pause`),
  resume: (id: string) => http.post<Item>(`${base}/items/${e(id)}/resume`),
  remove: (id: string) => http.del<Item>(`${base}/items/${e(id)}`),
  loops: (limit: number) => http.get<Loop[]>(`${base}/loops/mine`, { limit }),
  loop: (id: string) => http.get<Loop>(`${base}/loops/${e(id)}`),
  respond: (id: string, accept: boolean) => http.post<Loop>(`${base}/loops/${e(id)}/respond`, { accept }),
  leave: (id: string) => http.post<Loop>(`${base}/loops/${e(id)}/leave`),
  confirm: (legId: string, status: "done" | "failed", note: string) => http.post<Loop>(`${base}/legs/${e(legId)}/confirm`, { status, note }),
  sendThanks: (legId: string) => http.post<Loop>(`${base}/legs/${e(legId)}/assist`),
  notes: (loopId: string) => http.get<LoopNote[]>(`${base}/loops/${e(loopId)}/messages`),
  write: (loopId: string, body: string) => http.post<LoopNote[]>(`${base}/loops/${e(loopId)}/messages`, { body }),
};
