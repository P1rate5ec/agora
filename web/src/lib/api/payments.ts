// Matches services/agora/modules/payments (router.py, plan_routes.py).
import { ApiError, authedFetch, http, isMock, request } from "./http";

export type PayMode = "simulated" | "test" | "live" | "unavailable";
export type PayMethod = "card" | "crypto";
export interface MethodInfo { id: PayMethod; mode: PayMode; available: boolean; mode_text: string }
export interface CurrencyInfo { code: string; exponent: number; min_topup_minor: number; offered: boolean }
export interface PayConfig {
  mode: PayMode; mode_text: string; paused: boolean; notice: string; max_topup_minor: number;
  methods: MethodInfo[]; currencies: CurrencyInfo[];
}
export interface Wallet {
  wallet_id: string; balance_minor: number; currency: string; owner_kind: string; owner_id: string; custodian?: string;
  low_threshold_minor: number; grace_days: number; low_since: string | null; notice?: string;
}
export interface GroupWallets {
  group_id: string; group_name: string; archived: boolean; can_manage: boolean; changes_need_vote: boolean; wallets: Wallet[];
}
export type EntryKind = "credit" | "charge" | "transfer" | "refund" | "chargeback";
export interface Entry {
  entry_id: string; transaction_id: string; kind: EntryKind; amount_minor: number; currency: string; memo: string;
  source: string; created_at: string; balance_after_minor: number;
}
export interface StatementFilter { kind?: EntryKind; direction?: "in" | "out"; since?: string; until?: string }
export interface StatementPage {
  wallet: Wallet; entries: Entry[]; next_cursor: string | null; count: number; in_minor: number; out_minor: number;
}
export type TopupState = "waiting" | "paid" | "not_completed" | "refunded" | "partly_refunded" | "disputed" | "under_review";
export interface Topup {
  checkout_id: string; wallet_id: string; amount_minor: number; currency: string; method: PayMethod; state: TopupState; status: string;
  refunded_minor: number; disputed_minor: number; dispute_state: string; mine: boolean; payer_user_id: string | null;
  contribution_id: string | null; simulated: boolean; url: string | null; created_at: string;
}
export interface CheckoutView extends Topup { owner_kind: string; group_id: string | null; mode: PayMode; /** A one-off payment: what it is for ("surveys:<id>"). */ purpose?: string | null }
export interface CheckoutStart { checkout_id: string; url: string; amount_minor: number; currency: string; simulated: boolean }
export type SplitMode = "equal" | "single" | "custom";
export type PlanStatus = "active" | "paused" | "cancelled";
export interface Plan {
  plan_id: string; group_id: string; wallet_id: string; name: string; mode: SplitMode; monthly_amount_minor: number; currency: string;
  payer_user_id: string | null; shares_bps: Record<string, number>; active: boolean; status: PlanStatus; amounts: Record<string, number>;
  left_member_ids: string[]; uncovered_minor: number; next_charge_date: string | null; created_at: string; created_by?: string;
}
export interface PlanTerms {
  name: string; mode: SplitMode; monthly_amount_minor: number; payer_user_id?: string | null; shares_bps?: Record<string, number> | null;
}
export interface PlanIn extends PlanTerms { currency: string }
export interface PlanPreview {
  amounts: Record<string, number>; total_minor: number; currency: string; next_charge_date: string; min_payment_minor: number;
  below_minimum: string[]; needs_vote: boolean;
}
export interface Proposed { status: "proposed"; proposal_id: string }
export type ShareStatus = "open" | "paid" | "waived" | "cancelled";
export interface Share {
  contribution_id: string; plan_id: string; group_id: string; wallet_id: string; period: string; user_id: string; amount_minor: number;
  status: ShareStatus; paid_by: string | null; paid_at: string | null; pool_requested: boolean; currency?: string; plan_name?: string;
  group_name?: string;
}
export interface Pool { wallet_id: string; balance_minor: number; currency: string; notice?: string }

const e = encodeURIComponent;
const clean = (f: StatementFilter) => Object.fromEntries(Object.entries(f).filter(([, v]) => v)) as Record<string, string>;
/** The answer of a change that the group's charter puts to a vote. */
export const isProposed = (x: unknown): x is Proposed => !!x && typeof x === "object" && (x as { status?: string }).status === "proposed";

export const payments = {
  config: () => http.get<PayConfig>("/payments/config"),
  myWallets: () => http.get<Wallet[]>("/payments/me/wallets"),
  groupWallets: (groupId: string) => http.get<GroupWallets>(`/payments/groups/${e(groupId)}/wallets`),
  /** Opens (makes on first look) the wallet of one currency. */
  myWallet: (currency: string) => http.get<Wallet>("/payments/me/wallet", { currency }),
  groupWallet: (groupId: string, currency: string) => http.get<Wallet>(`/payments/groups/${e(groupId)}/wallet`, { currency }),
  pool: () => http.get<Pool>("/payments/pool"),
  statement: (walletId: string, f: StatementFilter = {}, cursor?: string, limit = 25) =>
    http.get<StatementPage>(`/payments/wallets/${e(walletId)}/statement`, { ...clean(f), cursor, limit }),
  /** The CSV as text (the browser cannot send the sign-in token with a plain link). */
  statementCsv: async (walletId: string, f: StatementFilter = {}): Promise<string> => {
    const path = `/payments/wallets/${e(walletId)}/statement.csv`;
    if (isMock()) return request<string>("GET", path, { query: clean(f) });
    const res = await authedFetch("GET", path, { query: clean(f) });
    if (!res.ok) throw new ApiError(res.status, "The file could not be made. Try again.");
    return res.text();
  },
  topups: (walletId: string) => http.get<Topup[]>(`/payments/wallets/${e(walletId)}/topups`),
  topUp: (walletId: string, amount_minor: number, method: PayMethod) =>
    http.post<CheckoutStart>(`/payments/wallets/${e(walletId)}/checkout`, { amount_minor, method }),
  lowBalance: (walletId: string, threshold_minor: number, grace_days: number) =>
    http.put<Wallet>(`/payments/wallets/${e(walletId)}/low-balance`, { threshold_minor, grace_days }),
  checkout: (id: string) => http.get<CheckoutView>(`/payments/checkouts/${e(id)}`),
  checkCheckout: (id: string) => http.post<CheckoutView>(`/payments/checkouts/${e(id)}/check`),
  cancelCheckout: (id: string) => http.post<CheckoutView>(`/payments/checkouts/${e(id)}/cancel`),
  simulate: (id: string, outcome: "paid" | "expired") => http.post<CheckoutView>(`/payments/checkouts/${e(id)}/simulate`, { outcome }),
  plans: (groupId: string) => http.get<Plan[]>(`/payments/groups/${e(groupId)}/plans`),
  previewPlan: (groupId: string, body: PlanIn) => http.post<PlanPreview>(`/payments/groups/${e(groupId)}/plans/preview`, body),
  createPlan: (groupId: string, body: PlanIn) => http.post<Plan | Proposed>(`/payments/groups/${e(groupId)}/plans`, body),
  changePlan: (planId: string, body: Partial<PlanTerms> & { active?: boolean }) => http.patch<Plan | Proposed>(`/payments/plans/${e(planId)}`, body),
  cancelPlan: (planId: string) => http.del<{ status: string } | Proposed>(`/payments/plans/${e(planId)}`),
  shares: (groupId: string) => http.get<Share[]>(`/payments/groups/${e(groupId)}/contributions`),
  myShares: () => http.get<Share[]>("/payments/me/contributions"),
  openMonth: (groupId: string) => http.post<{ opened: number; period: string }>(`/payments/groups/${e(groupId)}/contributions/open`),
  payShare: (id: string, method: PayMethod) => http.post<CheckoutStart>(`/payments/contributions/${e(id)}/checkout`, { method }),
  payShareFromWallet: (id: string) => http.post<Share>(`/payments/contributions/${e(id)}/pay-from-wallet`),
  waiveShare: (id: string) => http.post<Share>(`/payments/contributions/${e(id)}/waive`),
  askPool: (id: string) => http.post<Share>(`/payments/contributions/${e(id)}/cover-from-pool`),
};
