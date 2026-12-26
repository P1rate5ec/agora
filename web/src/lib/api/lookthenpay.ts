// Matches services/agora/modules/lookthenpay/{router,listings,views,claims}.py (API prefix /v1).
import { authedFetch, http, isMock } from "./http";

export type ClaimKind = "row_count_at_least" | "row_count_at_most" | "columns_include" | "rows_complete" | "no_missing_values"
  | "column_range" | "column_type" | "allowed_values" | "unique_values" | "no_formulas" | "format_is" | "sha256_equals"
  | "metric_at_least" | "metric_at_most";
export type ClaimParams = {
  min?: number; max?: number; columns?: string[]; column?: string; type?: string; values?: string[]; format?: string; sha256?: string; metric?: string;
};
export interface Claim { id: string; kind: ClaimKind; params: ClaimParams; /** One plain sentence, from the server. */ text?: string }
export interface ClaimCatalogue {
  /** `params` ending in "?" are optional. */
  claims: { kind: ClaimKind; label: string; params: string[] }[];
  formats: { value: string; label: string }[];
  types: { value: string; label: string }[];
  max_claims: number;
  kinds: string[];
  currencies: string[];
  max_price_minor: number;
  notice: string;
}
export interface Descriptor { description?: string; kind?: string; licence?: string; file_name?: string; file_size?: number; format?: string }
export interface Listing {
  id: string; seller_id: string; title: string; descriptor: Descriptor; assertions: Claim[]; artifact_sha256: string;
  price_minor: number; currency: string; state: "listed" | "withdrawn"; revision: number; created_at: string | null;
  mine?: boolean; my_purchase_id?: string | null;
}
export interface ListingIn { title: string; descriptor: Descriptor; assertions: Claim[]; artifact_sha256: string; price_minor: number; currency: string }

export type PurchaseState = "awaiting_deposit" | "deposited" | "exchanged" | "exchange_failed" | "refunded" | "cancelled" | "expired";
export type MoneyState = "none" | "waiting" | "held" | "sending" | "paid_out" | "refunded" | "disputed" | "stopped";
export type NextStep = "hand_over" | "wait_for_file" | "pay" | "wait_for_payment" | "check" | "wait_for_decision" | "retry" | "download" | "done";
export interface Purchase {
  id: string; listing_id: string; buyer_id: string; seller_id: string; role: "buyer" | "seller"; state: PurchaseState;
  deal_id: string | null; arbiter_id?: string | null; results: Record<string, boolean>; title: string; descriptor: Descriptor; assertions: Claim[];
  artifact_sha256: string; price_minor: number; currency: string; money: MoneyState; turn: string; next: NextStep; can_stop: boolean;
  package: { sha256: string | null; size: number | null; available: boolean };
  history: { at: string; step: string }[]; expires_at: string | null; created_at: string | null;
  upload?: { key_received: boolean; received: number; max_bytes: number; chunk_bytes?: number };
}
export interface Page<T> { items: T[]; next_cursor: number | null }
export interface FundOut { deal_id: string; state: string; checkout_url?: string | null }

const e = encodeURIComponent;
const L = "/lookthenpay";

export const lookThenPay = {
  claims: () => http.get<ClaimCatalogue>(`${L}/claims`),
  listings: (q: { q?: string; kind?: string; mine?: boolean; sort?: string; cursor?: number; limit?: number } = {}) =>
    http.get<Page<Listing>>(`${L}/listings`, { q: q.q || undefined, kind: q.kind || undefined, mine: q.mine || undefined, sort: q.sort, cursor: q.cursor || undefined, limit: q.limit }),
  listing: (id: string) => http.get<Listing>(`${L}/listings/${e(id)}`),
  create: (b: ListingIn) => http.post<Listing>(`${L}/listings`, b),
  edit: (id: string, b: Partial<ListingIn>) => http.patch<Listing>(`${L}/listings/${e(id)}`, b),
  withdraw: (id: string) => http.post<Listing>(`${L}/listings/${e(id)}/withdraw`),
  relist: (id: string) => http.post<Listing>(`${L}/listings/${e(id)}/relist`),
  remove: (id: string) => http.del<{ deleted: boolean }>(`${L}/listings/${e(id)}`),
  report: (id: string, reason: string, details: string) => http.post<{ report_id: string }>(`${L}/listings/${e(id)}/report`, { reason, details }),
  /** `revision`: the one on the buyer's screen; 409 when the seller has changed the listing since. */
  buy: (id: string, revision: number) => http.post<Purchase>(`${L}/listings/${e(id)}/purchase`, { revision }),

  purchases: (q: { role?: "buyer" | "seller"; listing_id?: string; cursor?: number } = {}) =>
    http.get<Page<Purchase>>(`${L}/purchases`, { role: q.role, listing_id: q.listing_id, cursor: q.cursor || undefined }),
  purchase: (id: string) => http.get<Purchase>(`${L}/purchases/${e(id)}`),
  deposit: (id: string, key_b64: string) => http.post<Purchase>(`${L}/purchases/${e(id)}/deposit`, { key_b64 }),
  fund: (id: string) => http.post<FundOut>(`${L}/purchases/${e(id)}/fund`),
  check: (id: string) => http.post<Purchase>(`${L}/purchases/${e(id)}/check`),
  stop: (id: string) => http.post<Purchase>(`${L}/purchases/${e(id)}/abandon`),
  key: (id: string) => http.get<{ key_b64: string }>(`${L}/purchases/${e(id)}/key`),
  received: (id: string) => http.post<Purchase>(`${L}/purchases/${e(id)}/received`),

  /** The encrypted file in pieces the server accepts, then the proof that it opens to the listed file. */
  upload: async (id: string, file: Blob, chunk: number, onProgress?: (fraction: number) => void): Promise<Purchase> => {
    const step = Math.max(1, chunk);
    for (let at = 0; at < file.size; at += step) {
      const piece = file.slice(at, at + step);
      await http.upload<{ received: number }>(`${L}/purchases/${e(id)}/file?offset=${at}`, piece, (f) => onProgress?.((at + f * piece.size) / file.size));
    }
    return http.post<Purchase>(`${L}/purchases/${e(id)}/file/finish`);
  },
  /** The encrypted file, exactly as it was checked. */
  file: async (id: string): Promise<Blob> => {
    if (process.env.AGORA_MOCK_BUILD !== "0" && isMock()) return (await import("./mock/lookthenpay")).mockPackage(id);
    const res = await authedFetch("GET", `${L}/purchases/${e(id)}/file`);
    if (!res.ok) throw new Error(res.status === 409 ? "This file is no longer available for download." : "Could not download the file. Try again.");
    return res.blob();
  },
};
