// Staff side of escrow (services/agora/modules/escrow/staff_routes.py). Money moves only by the partner after the
// server accepted a decision; staff who are part of a deal are refused by the server.
import type { CaseNote, DealPerson, FeeLine, FeeTotal } from "./escrowTypes";
import { http } from "./http";

const e = encodeURIComponent;
interface DealHead { deal_id: string; rail: string; currency: string; total_minor: number; fee_bps: number; buyer_id: string | null; seller_id: string; you_are_part: boolean; people?: Record<string, DealPerson> }
export interface HeldFunding extends DealHead { problems: string[]; received_minor: number | null; received_currency: string | null; held_at: string | null }
export interface EscrowDisputeRow extends DealHead {
  dispute_id: string; via: "arbiter" | "local" | "governance"; local: boolean; mediator_id: string | null; needs_split: boolean;
  undecided_minor: number; opened_at: string | null;
  /** The named arbiter still has time to decide: staff cannot overrule them before `decide_by`. */
  arbiter_waits?: boolean; decide_by?: string | null;
}
export interface StoppedPayout extends DealHead {
  milestone_id: string; position: number; amount_minor: number; state: string; escalated: boolean;
  moves: { op: "release" | "refund"; amount_minor: number; status: string; attempt: number }[]; since: string | null;
}
/** Money that had to go back to the buyer outside a step (a late or refused payment) and did not arrive. */
export interface FailedRefund extends DealHead { refund_id: string; amount_minor: number; attempt: number; since: string | null }
export interface EscrowQueue { held: HeldFunding[]; disputes: EscrowDisputeRow[]; payouts: StoppedPayout[]; refunds?: FailedRefund[] }
export interface EscrowDisputeDetail extends EscrowDisputeRow {
  title: string; statement: string | null; opened_by: string | null;
  deliverable?: string; notes?: CaseNote[];
  milestones: { position: number; description: string; amount_minor: number; state: string; delivery_note?: string; files?: string[] }[];
}
export interface StaffFee extends FeeLine { seller_id: string; seller_name: string | null; note: string | null }
export interface Split { buyer_bps: number; seller_bps: number; reason: string }

export const staffEscrow = {
  queue: () => http.get<EscrowQueue>("/escrow/staff/queue"),
  fees: (status?: string) => http.get<{ totals: FeeTotal[]; lines: StaffFee[] }>("/escrow/staff/fees", status ? { status } : {}),
  /** Admins: what happened to a fee outside Agora. */
  setFee: (id: string, status: string, invoice_ref = "", note = "") => http.post<FeeLine>(`/escrow/staff/fees/${e(id)}`, { status, invoice_ref, note }),
  dispute: (id: string) => http.get<EscrowDisputeDetail>(`/escrow/staff/disputes/${e(id)}`),
  reviewFunding: (dealId: string, accept: boolean, note: string) => http.post<unknown>(`/escrow/deals/${e(dealId)}/funding-review`, { accept, note }),
  assignMediator: (disputeId: string, mediator_id: string, reason: string) =>
    http.post<{ dispute_id: string; mediator_id: string }>(`/escrow/disputes/${e(disputeId)}/mediator`, { mediator_id, reason }),
  /** A dispute kept by escrow itself. */
  resolve: (disputeId: string, s: Split) => http.post<unknown>(`/escrow/disputes/${e(disputeId)}/resolve`, s),
  /** A dispute decided through group governance: staff apply the agreed split. */
  applySplit: (disputeId: string, s: Split) => http.post<unknown>(`/escrow/disputes/${e(disputeId)}/apply-split`, s),
  /** Admins. "by_hand": the money was returned outside this app and is only recorded here. */
  settleRefund: (id: string, action: "again" | "by_hand", note: string) => http.post<unknown>(`/escrow/staff/refunds/${e(id)}`, { action, note }),
  retryPayout: (dealId: string, milestoneId: string, reason: string) =>
    http.post<unknown>(`/escrow/deals/${e(dealId)}/milestones/${e(milestoneId)}/retry-payout`, { reason }),
};
