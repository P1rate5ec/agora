// Agent passports, spending limits, spend approvals and standing terms (/v1/passport).
import { config } from "@/lib/config";
import { moneyText, plainAmount } from "@/lib/money";
import { http } from "./http";

export type OwnerDisplay = "name" | "pen_name";
export type PassportState = "shared" | "withdrawn" | "stopped";
export interface TestResult { kind: string; name: string; result: string; evidence_ref: string; agent_version: string; at: string }
export interface Passport {
  passport_version: number; issuer: string; agent_id: string; name: string; is_ai: true; kind: string; status: "active" | "paused" | "revoked";
  created_at: string | null; owner: { kind: string; name: string; badges?: unknown[] };
  permissions: { scopes: string[]; groups_may_post_count: number; never: string[] };
  tests_passed: TestResult[]; tests_failed: TestResult[];
  track_record: { actions: number; approvals_granted: number; approvals_refused: number; approvals_pending: number; reports_upheld: number };
  issued_at: string; valid_until: string; notice: string; signature?: Record<string, unknown>;
}
export interface AllowanceIn {
  per_tx_minor: number; per_day_minor: number; per_month_minor: number; purposes: string[]; counterparties: string[] | null; currency: string; enabled: boolean;
}
export interface Allowance extends AllowanceIn {
  agent_id: string; spent_today_minor: number; spent_month_minor: number; left_today_minor: number; left_month_minor: number;
  day_resets_at: string; month_resets_at: string; purpose_labels: string[]; people: { user_id: string; name: string }[] | null;
}
export interface MyAgent {
  agent_id: string; name: string; kind: "outside" | "agora"; status: "active" | "paused" | "revoked"; passport_state: PassportState; created_at: string;
  owner_display: OwnerDisplay; share_url: string; approvals_waiting: number; allowance: Allowance | null;
}
export interface Overview { pen_name: string | null; agents: MyAgent[] }
export interface Preview { state: PassportState; owner_display: OwnerDisplay; passport: Passport; can: string[]; groups: { group_id: string; name: string }[] }
export interface Spend {
  id: string; amount_minor: number; currency: string; purpose: string; purpose_label: string; to_name: string | null; at: string;
  approved_by_you: boolean; released: boolean; released_at: string | null; counts_today: boolean; counts_this_month: boolean;
}
export type ApprovalState = "waiting" | "approved" | "used" | "declined" | "expired" | "agent_stopped";
export interface SpendApproval {
  id: string; agent_id: string; agent_name: string; state: ApprovalState; amount_minor: number; currency: string; purpose: string; purpose_label: string;
  to_name: string | null; reason: string | null; created_at: string; decided_at: string | null; expires_at: string;
}
export interface SpendOptions { currencies: { currency: string; purposes: { value: string; label: string }[] }[] }
export type Verdict = "valid" | "not_a_passport" | "altered" | "unknown_key" | "withdrawn" | "stopped" | "expired";
export interface Checked {
  valid: boolean; verdict: Verdict; message: string; signature_ok: boolean; changed: string[]; test_key: boolean;
  card: { agent_id: string; name: string; owner: { kind: string; name: string }; issued_at: string; valid_until: string } | null;
}
export type TermsKind = "user" | "group" | "agent";
export interface Offer { request_type: string; description: string; price_minor: number; currency: string; response_hours: number; limits: Record<string, unknown> }
export interface MyTerms { subject_kind: TermsKind; subject_id: string; name: string; published: boolean; offers: Offer[]; updated_at: string | null }
export interface Terms { subject_kind: TermsKind; subject_id: string; offers: Offer[]; updated_at: string | null; notice: string }

export const PAGE = 20;
const e = encodeURIComponent;
const agent = (id: string) => `/passport/agents/${e(id)}`;
const termsPath = (kind: TermsKind, id: string) => `/passport/terms/${kind}/${e(id)}`;

export const passport = {
  agents: () => http.get<Overview>("/passport/agents"),
  preview: (id: string) => http.get<Preview>(`${agent(id)}/preview`),
  withdraw: (id: string) => http.post<Preview>(`${agent(id)}/withdraw`),
  share: (id: string) => http.post<Preview>(`${agent(id)}/share`),
  setOwnerDisplay: (id: string, owner_display: OwnerDisplay) => http.put<{ owner_display: OwnerDisplay }>(`${agent(id)}/prefs`, { owner_display }),
  /** The public, signed document. */
  get: (id: string) => http.get<Passport>(`/passport/${e(id)}`),
  check: (doc: Record<string, unknown>) => http.post<Checked>("/passport/verify", { passport: doc }),
  spendOptions: () => http.get<SpendOptions>("/passport/spend-options"),
  setAllowance: (id: string, body: AllowanceIn) => http.put<Allowance>(`${agent(id)}/allowance`, body),
  spends: (id: string, offset = 0, limit = PAGE) => http.get<Spend[]>(`${agent(id)}/spends`, { limit, offset }),
  release: (id: string, spendId: string) => http.post<Allowance>(`${agent(id)}/spends/${e(spendId)}/release`),
  waiting: () => http.get<SpendApproval[]>("/passport/approvals", { waiting: true, limit: 200 }),
  approvals: (offset = 0, limit = PAGE) => http.get<SpendApproval[]>("/passport/approvals", { limit, offset }),
  approve: (id: string) => http.post<SpendApproval>(`/passport/approvals/${e(id)}/approve`),
  reject: (id: string) => http.post<SpendApproval>(`/passport/approvals/${e(id)}/reject`),
  takeBack: (id: string) => http.post<SpendApproval>(`/passport/approvals/${e(id)}/take-back`),
  myTerms: () => http.get<MyTerms[]>("/passport/terms"),
  terms: (kind: TermsKind, id: string) => http.get<Terms>(termsPath(kind, id)),
  publishTerms: (kind: TermsKind, id: string, offers: Offer[]) => http.put<Terms>(termsPath(kind, id), { offers }),
  withdrawTerms: (kind: TermsKind, id: string) => http.del<void>(termsPath(kind, id)),
};

export const money = (minor: number, currency: string): string => (currency ? moneyText(minor, currency) : plainAmount(minor, ""));

/** "12", "12.5" or "12,50" -> minor units; null when it is not an amount of money. */
export function parseMoney(text: string): number | null {
  const m = /^(\d{1,8})(?:[.,](\d{1,2}))?$/.exec(text.trim());
  return m ? Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0")) : null;
}

/** The agent id in a passport link, only when the link leads to this Agora (never fetched from anywhere else). */
export function agentIdInLink(text: string, apiUrl = config.apiUrl): string | "elsewhere" | null {
  let u: URL;
  try {
    u = new URL(text.trim());
  } catch {
    return null;
  }
  const m = /\/v1\/passport\/([^/]+)\/?$/.exec(u.pathname);
  let id: string | null = null;
  try {
    id = m ? decodeURIComponent(m[1]!) : null;
  } catch { /* a broken escape is not a passport link */ }
  if (!id) return null;
  return u.origin === new URL(apiUrl, "http://x").origin ? id : "elsewhere";
}
