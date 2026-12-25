// Matches services/agora/modules/grantshelf/router.py. Texts are encrypted in the browser with the vault's protocol
// (src/lib/vault); the server gets ciphertext, wrapped keys and the description the lender wrote.
import { http } from "./http";
import type { EntryBody, Envelope } from "@/lib/vault/crypto";

export type Part = "full_text" | "aims_page" | "reviewer_summary";
export type Scope = "everyone" | "connections" | "field" | "career_stage";
export interface Audience { scope: Scope; fields?: string[]; career_stages?: string[] }
export interface ShelfInfo { checklist: string[]; terms: string[]; notice: string; max_content_bytes: number }
/** What anyone allowed to find it sees. Never who the lender is, unless they chose to show their pen name. */
export interface GrantCard {
  id: string; funder: string; scheme: string; year: number; field: string; outcome: "funded" | "not_funded"; score_band: string | null;
  offers: Part[];
  lender?: { pen_name: string; badges: unknown[] } | null;
}
export interface OwnGrant extends Omit<GrantCard, "lender"> { audience: Audience; show_lender: "anonymous" | "pen_name"; status: string }
export interface NewGrant {
  funder: string; scheme: string; year: number; field: string; outcome: string; score_band: string | null; audience: Audience; show_lender: string;
}
export type LoanState = "requested" | "active" | "declined" | "cancelled" | "returned" | "revoked" | "expired";
export interface Loan {
  id: string; application: GrantCard | null; part: Part; state: LoanState; message: string; terms_accepted: boolean; requested_at: string;
  expires_at: string | null; thanked: boolean; watermark_id: string | null; key_changed: boolean;
}
export interface BorrowedLoan extends Loan { terms: string[] }
export interface LentLoan extends Loan {
  borrower: { pen_name: string | null; badges: unknown[]; fields: string[]; career_stage: string | null };
  thanks_note: string | null; views: number; last_viewed_at: string | null;
}
export interface BorrowerKey { public_key: string; fingerprint: string; changed_at: string | null; recently_changed: boolean }
export interface OwnDoc { part: Part; nonce: string; owner_wrapped_key: Envelope; sha256: string; commit_alg: string; encrypted_meta: { nonce: string; ct: string }; ciphertext?: string }
export interface LoanContent { ciphertext: string; nonce: string; sha256: string; commit_alg: string; encrypted_meta: { nonce: string; ct: string };
  wrapped_key: Envelope; watermark_id: string; key_changed: boolean; expires_at: string }
export interface SearchQuery { funder?: string; scheme?: string; field?: string; year?: number }

const G = "/grantshelf";
const e = encodeURIComponent;
export const grantshelf = {
  info: () => http.get<ShelfInfo>(`${G}/redaction-checklist`),
  search: (q: SearchQuery) => http.get<GrantCard[]>(`${G}/search`, { ...q }),
  mine: () => http.get<OwnGrant[]>(`${G}/applications/mine`),
  add: (b: NewGrant) => http.post<OwnGrant>(`${G}/applications`, b),
  change: (id: string, b: Partial<Pick<NewGrant, "audience" | "show_lender" | "score_band">>) => http.patch<OwnGrant>(`${G}/applications/${e(id)}`, b),
  withdraw: (id: string) => http.del<{ ok: boolean }>(`${G}/applications/${e(id)}`),
  upload: (id: string, part: Part, { kind: _kind, ...body }: EntryBody) => {
    void _kind;
    return http.put<{ part: Part }>(`${G}/applications/${e(id)}/docs/${part}`, { ...body, redaction_confirmed: true });
  },
  /** My own part; without `content` only what is needed to pass its key on. */
  doc: (id: string, part: Part, content: boolean) => http.get<OwnDoc>(`${G}/applications/${e(id)}/docs/${part}`, { content }),
  removePart: (id: string, part: Part) => http.del<{ ok: boolean }>(`${G}/applications/${e(id)}/docs/${part}`),
  request: (id: string, part: Part, message: string) => http.post<BorrowedLoan>(`${G}/applications/${e(id)}/loans`, { part, message }),
  incoming: () => http.get<LentLoan[]>(`${G}/loans/incoming`),
  borrowed: () => http.get<BorrowedLoan[]>(`${G}/loans/mine`),
  borrowerKey: (loan: string) => http.get<BorrowerKey>(`${G}/loans/${e(loan)}/borrower-key`),
  approve: (loan: string, b: { wrapped_key: Envelope; expires_in_hours: number; recipient_fingerprint: string; acknowledge_key_change: boolean; doc_sha256: string }) =>
    http.post<LentLoan>(`${G}/loans/${e(loan)}/approve`, b),
  decline: (loan: string) => http.post<LentLoan>(`${G}/loans/${e(loan)}/decline`),
  revoke: (loan: string) => http.post<LentLoan>(`${G}/loans/${e(loan)}/revoke`),
  giveBack: (loan: string) => http.post<BorrowedLoan>(`${G}/loans/${e(loan)}/return`),
  acceptTerms: (loan: string) => http.post<BorrowedLoan>(`${G}/loans/${e(loan)}/accept-terms`),
  content: (loan: string) => http.get<LoanContent>(`${G}/loans/${e(loan)}/content`),
  history: (loan: string) => http.get<{ action: string; at: string }[]>(`${G}/loans/${e(loan)}/access-log`),
  thank: (loan: string, text: string) => http.post<{ sent: boolean }>(`${G}/loans/${e(loan)}/thanks`, { text }),
};
