// Shapes of the escrow API (services/agora/modules/escrow/views.py, schemas.py). Amounts are whole minor units: cents, or
// satoshis for BTC. Fields a caller may miss (an older server) are optional.

export interface MilestoneEvidence {
  sha256?: string[];
  seal_id?: string | null;
  note?: string;
  delivered_at?: string;
  rounds?: number;
  /** Earlier deliveries the buyer sent back, oldest first. */
  changes?: { note: string; at: string; delivered_at?: string | null; sha256?: string[] }[];
  changes_due?: string;
  score?: number;
  [k: string]: unknown;
}
/** What happens to a step's money once it moves: the parts, and where the payment stands. */
export interface MilestonePayout {
  psbt_id?: string;
  txid?: string;
  outcome?: string;
  status?: string;
  gross?: number;
  fee?: number;
  seller_net?: number;
  buyer_refund?: number;
  [k: string]: unknown;
}
export interface Milestone {
  id: string;
  position: number;
  amount_minor: number;
  description: string;
  condition: string;
  params?: Record<string, unknown>;
  deadline: string | null;
  state: string;
  evidence?: MilestoneEvidence | null;
  payout?: MilestonePayout;
  /** When it is paid out although the buyer says nothing; when it goes back to the buyer undelivered. */
  auto_release_at?: string | null;
  auto_refund_at?: string | null;
  /** Delivered steps: whether the agreed check passes now. */
  check?: { automatic: boolean; passed: boolean; why: string };
}
export interface DealCard {
  deliverable?: string;
  check?: { kind: string; [k: string]: unknown };
  /** `transfer_share_bps`: the part of each named title that passes to the buyer once the seller is paid. Absent: none does. */
  licence?: { terms: string; ipregistry_record_ids?: string[]; transfer_share_bps?: number };
  review_window_hours?: number;
  delivery_deadline?: string | null;
  grace_hours?: number;
  expertise?: string[];
}
export interface TermChange { field: string; before: unknown; after: unknown }
export interface DealPerson { name: string; is_agent?: boolean; active?: boolean; is_group?: boolean }
export interface CaseNote { role: string; text: string; file_hashes: string[]; yours: boolean; at: string }
export interface DealDispute {
  id: string;
  via: "arbiter" | "local" | "governance" | string;
  open: boolean;
  opened_by_role: string | null;
  opened_at: string | null;
  decide_by: string | null;
  decider: "arbiter" | "staff" | "governance" | null;
  mediator_named?: boolean;
  can_withdraw: boolean;
  resolution: { buyer_bps: number; seller_bps: number; [k: string]: unknown } | null;
  notes: CaseNote[];
}
export interface DealOffer { id: string; by_role: "buyer" | "seller"; buyer_bps: number; open_minor: number; note: string; at: string }
export interface Spend {
  psbt_id: string;
  outcome: string;
  status: string;
  milestone_ids: string[];
  needs: string[];
  signed: string[];
  any_second_key?: boolean;
  txid?: string | null;
  summary?: { outputs?: Record<string, number>; miner_fee?: number; dropped_dust?: Record<string, number> };
}
export interface SpendToSign extends Spend { psbt: string }

export interface Deal {
  id: string;
  state: string;
  outcome?: string | null;
  title: string;
  description?: string;
  purpose?: string;
  rail: string;
  currency: string;
  total_minor: number;
  fee_bps?: number;
  buyer_id: string | null;
  buyer_group_id?: string | null;
  seller_id: string;
  created_by?: string;
  buyer_signed?: boolean;
  seller_signed?: boolean;
  dispute_id?: string | null;
  arbiter?: { user_id: string; status: string } | null;
  network?: string | null;
  address?: string | null;
  descriptor?: string | null;
  pubkeys?: { buyer: string | null; seller: string | null; arbiter: string | null; agora?: string | null };
  key_mode?: string | null;
  card?: DealCard | null;
  milestones?: Milestone[];
  your_role?: string;
  notice?: string;
  terms_digest?: string;
  last_change?: { by_role: string | null; at: string; changes: TermChange[] } | null;
  people?: Record<string, DealPerson>;
  created_at?: string | null;
  updated_at?: string | null;
  payout_ready?: boolean;
  kyc_cleared?: boolean;
  payment_open?: boolean;
  payout_address_set?: { buyer: boolean; seller: boolean };
  your_payout_address?: string | null;
  deposit?: { seen_minor: number; confirmed_minor: number; checked_at: string } | null;
  keys_fixed?: boolean;
  open_minor?: number;
  contested?: boolean;
  chargeback?: { status: string; amount_minor: number } | null;
  dispute?: DealDispute | null;
  settlement?: DealOffer | null;
  spends?: Spend[];
  arbiter_draw?: { candidates: string[]; available: string[]; you_struck: string | null | undefined; done: boolean } | null;
  initiated_by_agent?: string | null;
  /** A buying group's vote on paying: only its admins see it. `fits`: it is about today's terms. */
  funding_vote?: FundingVote | null;
  /** How Agora's fee is collected: billed separately, split off by the partner at payment, or taken from the payout. */
  fee_mode?: "invoice" | "application" | "taken";
  /** The seller's own fee lines. */
  fees?: FeeLine[];
}
export type DealRow = Pick<Deal, "id" | "title" | "state" | "total_minor" | "currency" | "rail" | "buyer_id" | "seller_id" | "your_role" | "outcome"
  | "buyer_group_id" | "updated_at"> & { with_name?: string; your_turn?: boolean };

export interface MilestoneIn { amount_minor: number; description: string; condition?: string; params?: Record<string, unknown>; deadline?: string | null }
export interface DealIn {
  seller_id: string;
  title: string;
  description?: string;
  purpose?: string;
  currency?: string;
  rail?: "card" | "crypto";
  buyer_id?: string;
  buyer_group_id?: string;
  card?: DealCard;
  arbiter_id?: string;
  milestones: MilestoneIn[];
}
export type TermsIn = Partial<Pick<DealIn, "title" | "description" | "purpose" | "currency" | "card" | "milestones">>;
export interface DealOptions {
  card_currencies: string[];
  rails: string[];
  bitcoin_network: string;
  fee_bps: number;
  max_deal_minor: number;
  identity_check_from_minor: number;
  max_milestones: number;
  purposes: string[];
  conditions: string[];
  review_window_hours: number;
  grace_hours: number;
  arbiter_days: number;
  max_change_rounds: number;
  /** Whether a deal can also hand over ownership of registered work here. */
  title_transfer?: boolean;
}
/** POST .../fund. Card: `checkout_url` (hosted page) and/or `client_secret` (processor's payment form). Bitcoin:
 * `address` to pay `amount_minor` satoshis to. A buying group's wallet pays at once (`state` is "funded"). */
export interface FundOut {
  deal_id: string;
  state: string;
  rail: string;
  amount_minor: number;
  currency: string;
  address?: string | null;
  checkout_url?: string | null;
  client_secret?: string | null;
  kyc_required?: boolean;
  notice?: string;
}
export interface PracticePage {
  deal_id: string; title: string; amount_minor: number; currency: string; state: string; your_role: "buyer" | "seller"; payable: boolean; payout_ready: boolean;
}
export interface FundingVote { id: string; status?: string; fits?: boolean; tally?: Record<string, unknown>; [k: string]: unknown }
export interface AuditEntry {
  action: string;
  from: string | null;
  to: string | null;
  by?: string;
  actor_id?: string | null;
  yours?: boolean;
  data?: Record<string, unknown>;
  at?: string | null;
}
export interface FeeLine {
  id: string; deal_id: string; milestone_id: string; amount_minor: number; currency: string; status: string; mode: string;
  invoice_ref: string | null; at: string | null; changed_at: string | null; deal_title?: string;
}
export interface FeeTotal { currency: string; status: string; amount_minor: number; count: number }
export interface Receipt {
  kind: "funding" | "release" | "refund" | string;
  amount_minor: number;
  fee_minor: number;
  /** Card: Agora's fee is billed to the seller separately; the amount arrives in full. */
  fee_invoiced?: boolean;
  currency: string;
  status: string;
  milestone_id: string | null;
  ref: string | null;
  network_fee_minor?: number;
  at: string | null;
}
export type EvidencePack = Record<string, unknown>;
