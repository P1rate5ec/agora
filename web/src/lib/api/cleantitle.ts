// Matches services/agora/modules/cleantitle/router.py: what an item was declared to be built from, checked against a planned use.
import { http } from "./http";

export type Purpose = "research" | "commercial" | "redistribution";
export const PURPOSE_LABEL: Record<Purpose, string> = { research: "Research", commercial: "Commercial use", redistribution: "Sharing it onwards" };
export interface Finding { code: string; severity: "conflict" | "warning" | "info"; message: string; next_step: string; depth: number;
  upstream: { title?: string; item_kind?: string; licence?: string | null; status?: string; title_id?: string | null };
  links: { label: string; title_id?: string; url?: string }[] }
export interface Report {
  report_id: string; item_id: string; item_title: string; item_kind: string; status: "clean" | "warnings" | "conflicts"; summary: string; checked_at: string;
  intended_use: { purpose: Purpose; field: string | null; on: string; derivative: boolean }; findings: Finding[];
  upstream: { title: string; item_kind: string; licence?: string | null; depth: number; title_id?: string | null; external?: { url?: string } }[];
  statement: string; out_of_date: boolean; out_of_date_reasons: string[]; mine: boolean; can_open_item: boolean; deal_id: string | null; report_sha256: string; seal_id: string | null;
}
const p = (id: string) => `/cleantitle/reports/${encodeURIComponent(id)}`;
export const cleantitle = {
  check: (body: { item_id: string; purpose: Purpose; field?: string; on?: string; derivative: boolean }) => http.post<Report>("/cleantitle/check", body),
  mine: () => http.get<{ reports: Report[]; statement: string }>("/cleantitle/reports"),
  report: (id: string) => http.get<Report>(p(id)),
  remove: (id: string) => http.del<void>(p(id)),
  forItem: (id: string) => http.get<{ reports: Report[]; statement: string }>(`/cleantitle/items/${encodeURIComponent(id)}/reports`),
  attach: (id: string, deal_id: string) => http.post<Report>(`${p(id)}/attach`, { deal_id }),
};
