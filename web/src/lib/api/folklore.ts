// Matches services/agora/modules/folklore/router.py (The Folklore File). Staff actions live in staffQueues.
import { http } from "./http";

export const SCOPE_KINDS = ["field", "method", "instrument", "process", "venue", "funder", "organisation"] as const;
export type ScopeKind = (typeof SCOPE_KINDS)[number];
export interface Scope { kind: string; name: string }
export interface Entry { id: string; scope: Scope; text: string; confirmations: string; last_confirmed: string | null; reported?: boolean }
export type StatementStatus = "pending" | "visible" | "stale" | "hidden" | "taken_down" | "withdrawn" | "expired";
export interface Statement {
  id: string; scope: Scope; text: string; status: StatementStatus; confirmations: string | null;
  enough_insiders: boolean | null; can_withdraw: boolean;
}
export interface ReviewAsk { review_id: string; scope: Scope; text: string; reconfirm: boolean }
export type Vote = "confirm" | "dispute" | "abstain";

const e = encodeURIComponent;
export const folklore = {
  scopes: () => http.get<{ scopes: string[]; kinds: string[]; min_confirmations: number }>("/folklore/scopes"),
  entries: (q = "", scope_kind = "", offset = 0) =>
    http.get<Entry[]>("/folklore/entries", { q: q || undefined, scope_kind: scope_kind || undefined, offset: offset || undefined }),
  mine: () => http.get<Statement[]>("/folklore/statements/mine"),
  reviews: () => http.get<ReviewAsk[]>("/folklore/reviews"),
  submit: (scope_kind: ScopeKind, scope_name: string, text: string) =>
    http.post<{ id: string; status: string }>("/folklore/statements", { scope_kind, scope_name, text }),
  withdraw: (id: string) => http.post<{ status: string }>(`/folklore/statements/${e(id)}/withdraw`),
  vote: (reviewId: string, vote: Vote) => http.post<{ recorded: boolean }>(`/folklore/reviews/${e(reviewId)}`, { vote }),
  report: (id: string, reason: string) => http.post<{ reported: boolean }>(`/folklore/entries/${e(id)}/report`, { reason }),
};
