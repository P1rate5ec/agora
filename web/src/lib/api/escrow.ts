// Matches services/agora/modules/escrow (router.py, case_routes.py). Payments are a sandbox until they are switched on.
import { http } from "./http";
import type { EscrowDisputeDetail } from "./staffEscrow";
import type {
  AuditEntry, Deal, DealIn, DealOptions, DealRow, EvidencePack, FeeLine, FeeTotal, FundOut, FundingVote, PracticePage, Receipt, SpendToSign, TermsIn,
} from "./escrowTypes";

export type * from "./escrowTypes";

/** Card currencies the API accepts (escrow/compliance.py); Bitcoin deals are always in satoshis. */
export const CARD_CURRENCIES = ["USD", "EUR", "GBP", "CAD"] as const;
export const SATS_PER_BTC = 100_000_000;
const e = encodeURIComponent;
const d = (id: string) => `/escrow/deals/${e(id)}`;
const m = (id: string, mid: string) => `${d(id)}/milestones/${e(mid)}`;
type Out = Record<string, unknown>;

export const escrow = {
  options: () => http.get<DealOptions>("/escrow/options"),
  /** Agora's fees on your own card sales. */
  fees: () => http.get<{ totals: FeeTotal[]; lines: FeeLine[] }>("/escrow/fees"),
  list: () => http.get<DealRow[]>("/escrow/deals"),
  get: (id: string) => http.get<Deal>(d(id)),
  /** Open disputes staff named you to decide. */
  mediatorCases: () => http.get<EscrowDisputeDetail[]>("/escrow/disputes/mine"),
  create: (body: DealIn) => http.post<Deal>("/escrow/deals", body),
  /** Before payment only; both signatures fall away and the exact differences are kept. */
  changeTerms: (id: string, body: TermsIn) => http.patch<Deal>(`${d(id)}/terms`, body),
  audit: (id: string) => http.get<AuditEntry[]>(`${d(id)}/audit`),
  receipts: (id: string) => http.get<Receipt[]>(`${d(id)}/receipts`),
  evidencePack: (id: string) => http.get<EvidencePack>(`${d(id)}/evidence-pack`),
  propose: (id: string) => http.post<Deal>(`${d(id)}/propose`),
  /** `digest`: the version of the terms on the signer's screen; the server refuses a signature on an older one. */
  sign: (id: string, digest?: string) => http.post<Deal>(`${d(id)}/sign`, digest ? { terms_digest: digest } : {}),
  cancel: (id: string, reason = "") => http.post<Deal>(`${d(id)}/cancel`, { reason }),
  fund: (id: string, voteId?: string) => http.post<FundOut>(`${d(id)}/fund`, voteId ? { vote_id: voteId } : {}),
  /** Dev and test servers only (404 elsewhere): the page that stands in for the payment partner. */
  practice: (id: string) => http.get<PracticePage>(`${d(id)}/practice-payment`),
  practicePay: (id: string, outcome: "paid" | "failed") => http.post<PracticePage>(`${d(id)}/practice-payment`, { outcome }),
  fundingVote: (id: string) => http.post<FundingVote>(`${d(id)}/funding-vote`),
  checkFunding: (id: string) => http.post<Deal>(`${d(id)}/check-funding`),
  setPubkey: (id: string, pubkey: string, payoutAddress?: string) =>
    http.post<Deal>(`${d(id)}/pubkey`, { pubkey, ...(payoutAddress ? { payout_address: payoutAddress } : {}) }),
  setPayoutAddress: (id: string, address: string) => http.post<Deal>(`${d(id)}/payout-address`, { payout_address: address }),
  sellerAccount: (id: string, body: { country: string; return_url: string; refresh_url: string }) =>
    http.post<{ deal_id: string; account: string; onboarding_url?: string | null }>(`${d(id)}/seller-account`, body),
  start: (id: string) => http.post<Deal>(`${d(id)}/start`),
  deliver: (id: string, mid: string, note: string, fileHashes: string[] = [], sealId?: string) =>
    http.post<Deal>(`${m(id, mid)}/deliver`, { note, file_hashes: fileHashes, ...(sealId ? { seal_id: sealId } : {}) }),
  approve: (id: string, mid: string) => http.post<Deal>(`${m(id, mid)}/approve`),
  requestChanges: (id: string, mid: string, note: string) => http.post<Deal>(`${m(id, mid)}/request-changes`, { note }),
  releaseOnCheck: (id: string, mid: string) => http.post<Deal>(`${m(id, mid)}/release-on-check`),
  retryPayout: (id: string, mid: string) => http.post<Deal>(`${m(id, mid)}/retry-payout`),
  // Bitcoin payments that need two signatures
  spend: (id: string, spendId: string) => http.get<SpendToSign>(`${d(id)}/spends/${e(spendId)}`),
  signSpend: (id: string, spendId: string, psbt: string) => http.post<Deal>(`${d(id)}/spends/${e(spendId)}/sign`, { psbt }),
  rebuildSpend: (id: string, spendId: string) => http.post<Deal>(`${d(id)}/spends/${e(spendId)}/rebuild`),
  recoverDeposit: (id: string) => http.post<Deal>(`${d(id)}/recover-deposit`),
  // disputes and agreements
  dispute: (id: string, statement: string, fileHashes: string[] = []) =>
    http.post<Out>(`${d(id)}/dispute`, { statement, file_hashes: fileHashes }),
  disputeNote: (id: string, statement: string, fileHashes: string[] = []) =>
    http.post<Deal>(`${d(id)}/dispute/notes`, { statement, file_hashes: fileHashes }),
  withdrawDispute: (id: string) => http.post<Deal>(`${d(id)}/dispute/withdraw`),
  offerSplit: (id: string, buyerBps: number, note: string) => http.post<Deal>(`${d(id)}/settlement`, { buyer_bps: buyerBps, note }),
  acceptOffer: (id: string, offerId: string) => http.post<Deal>(`${d(id)}/settlement/accept`, { offer_id: offerId }),
  withdrawOffer: (id: string) => http.post<Deal>(`${d(id)}/settlement/withdraw`),
  // the arbiter
  nameArbiter: (id: string, userId: string) => http.post<Out>(`${d(id)}/arbiter`, { arbiter_id: userId }),
  drawArbiters: (id: string) => http.post<{ candidates: string[] }>(`${d(id)}/arbiter/draw`),
  strikeArbiter: (id: string, userId: string) => http.post<Out>(`${d(id)}/arbiter/strike`, { candidate_id: userId }),
  arbiterRespond: (id: string, accept: boolean, pubkey?: string) =>
    http.post<Out>(`${d(id)}/arbiter/respond`, { accept, ...(pubkey ? { pubkey } : {}) }),
  arbiterDecide: (id: string, outcome: "pay_seller" | "refund_buyer" | "split", buyerBps?: number) =>
    http.post<Out>(`${d(id)}/arbiter/decide`, { outcome, ...(outcome === "split" ? { buyer_bps: buyerBps } : {}) }),
};
