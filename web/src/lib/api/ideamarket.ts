// Matches services/agora/modules/ideamarket/{router,views,terms}.py (API prefix /v1).
import { http } from "./http";

export interface IdeaTerms {
  revenue_share_pct: number; years: number; cap_minor?: number | null; credit?: boolean; note?: string;
  /** One-off payment from the builder to the originator, part of what both sign. */
  amount_minor?: number | null; currency?: string;
  /** The originator's part when everyone's credit for the result adds up to 100. */
  credit_share_pct?: number | null;
}
export interface IdeaScores { count: number; novelty?: number | null; specificity?: number | null; feasibility?: number | null; overall?: number | null }
export interface PriorArtSimilar { title: string; source: string; score: number }
export interface PriorArt { novelty: number; similar: PriorArtSimilar[]; basis?: string; checked_at?: string }
export interface Idea {
  id: string; title: string; teaser: string; fields: string[]; scores?: IdeaScores | null; prior_art?: PriorArt | null;
  /** private: only the originator knows of it. sealed: on the market. */
  status: "private" | "sealed" | "matched" | "withdrawn" | string;
  terms?: IdeaTerms | null; owner_id?: string; seal_id?: string | null; sha256?: string | null; version?: number; created_at?: string | null;
}
export interface MyScore { novelty: number; specificity: number; feasibility: number; note: string; current: boolean; updated_at: string | null }
/** GET /ideas/{id} (and POST /ideas): the card plus the gated full text. */
export interface IdeaDetailWire extends Idea {
  full_text: string | null; full_text_visible: boolean; notice?: string;
  /** For those who may read the text: with it the sealed fingerprint can be checked. */
  secret_code?: string | null;
  public_warning?: string; matching_enabled?: boolean; mine?: boolean;
  my_score?: MyScore | null; can_score?: boolean; score_block?: string | null;
}
export interface IdeaIn { title: string; teaser: string; full_text: string; fields: string[]; terms?: IdeaTerms; confirm_public_overlap?: boolean;
  /** Left out: private. Going public needs `acknowledge_disclosure`, 409 without it. */
  publish?: boolean; acknowledge_disclosure?: boolean }
export type IdeaPatch = Partial<Omit<IdeaIn, "full_text" | "publish">>;
export interface PriorArtResult extends Partial<PriorArt> { id: string; notice?: string }
export interface ScoreIn { novelty: number; specificity: number; feasibility: number; note?: string }
export type MatchStatus = "invited" | "proposed" | "accepted" | "signed" | "declined" | "withdrawn" | "expired";
export interface IdeaMatch {
  id: string; status: MatchStatus | string; idea_id: string; idea?: Idea | null; owner_id: string; builder_id: string; role: "owner" | "builder";
  pitch?: string; terms?: IdeaTerms | null; terms_by_me?: boolean; agreement?: string; agreement_sha256?: string | null;
  overlap_check?: "done" | "skipped" | "failed" | null; overlap?: unknown; overlap_available?: boolean;
  owner_signed: boolean; builder_signed: boolean; can_read_full_text: boolean; deal_id: string | null; deal_state?: string | null;
  payments_available?: boolean; expires_at?: string | null; reads?: { count: number; first_at: string | null }; created_at?: string | null; notice?: string;
}
export interface Suggested { user_id: string; why: string }

const e = encodeURIComponent;
const I = "/ideamarket/ideas";
const M = "/ideamarket/matches";
/** The server's words (services/agora/modules/ideamarket/terms.py), for the form of a new idea. */
export const PUBLIC_WARNING = "Everyone on Agora can read the title, teaser, fields and offered terms. Making something about an invention public can end the chance of a patent on it, in many countries at once and for good; taking it down later does not undo that. If a patent is possible, talk to a patent attorney or your institution first. This is a general note, not legal advice. Confirm that you have read it to go on.";
export const DEFAULT_TERMS: IdeaTerms = { revenue_share_pct: 5, years: 5 };
export const TERM_LIMITS = { pct: 25, years: 20, amountMinor: 1_000_000, currencies: ["USD", "EUR", "GBP", "CAD"] } as const;

export const ideaMarket = {
  list: (q: { field?: string; mine?: boolean; q?: string; for_me?: boolean; sort?: string; cursor?: number } = {}) =>
    http.get<{ items: Idea[]; next_cursor?: number | null; notice?: string; matching_enabled?: boolean }>(I,
      { field: q.field, mine: q.mine ? 1 : undefined, q: q.q || undefined, for_me: q.for_me ? 1 : undefined, sort: q.sort, cursor: q.cursor || undefined }),
  get: (id: string) => http.get<IdeaDetailWire>(`${I}/${e(id)}`),
  create: (b: IdeaIn) => http.post<IdeaDetailWire>(I, b),
  edit: (id: string, b: IdeaPatch) => http.patch<IdeaDetailWire>(`${I}/${e(id)}`, b),
  withdraw: (id: string) => http.post<Idea>(`${I}/${e(id)}/withdraw`),
  publish: (id: string, acknowledge_disclosure: boolean) => http.post<Idea>(`${I}/${e(id)}/publish`, { acknowledge_disclosure }),
  /** After a withdrawal this makes it public again and needs the acknowledgement; after a match it does not. */
  reopen: (id: string, acknowledge_disclosure = false) => http.post<Idea>(`${I}/${e(id)}/reopen`, { acknowledge_disclosure }),
  report: (id: string, reason: string, details: string) => http.post<{ report_id: string }>(`${I}/${e(id)}/report`, { reason, details }),
  /** Does the public part repeat words of the sealed text? `copied` is the first passage, or null. */
  leakCheck: (publicText: string, full_text: string) => http.post<{ copied: string | null }>("/ideamarket/leak-check", { public: publicText, full_text }),
  priorArt: (id: string) => http.post<PriorArtResult>(`${I}/${e(id)}/prior-art`),

  score: (id: string, s: ScoreIn) => http.post<{ id: string; scores: IdeaScores }>(`${I}/${e(id)}/scores`, s),
  removeScore: (id: string) => http.del<{ removed: boolean }>(`${I}/${e(id)}/scores`),
  /** Originator: every score with its note, without names. */
  scoresReceived: (id: string) => http.get<{ items: MyScore[] }>(`${I}/${e(id)}/scores`),
  scoresGiven: () => http.get<{ items: { idea: Idea; score: MyScore }[] }>("/ideamarket/scores/mine"),

  builders: (id: string) => http.get<{ items: Suggested[] }>(`${I}/${e(id)}/builders`),
  invite: (id: string, user_id: string) => http.post<IdeaMatch>(`${I}/${e(id)}/invite`, { user_id }),
  interest: (id: string, pitch: string) => http.post<IdeaMatch>(`${I}/${e(id)}/interest`, { pitch }),

  matches: (idea_id?: string) => http.get<{ items: IdeaMatch[] }>(M, { mine: 1, idea_id }),
  match: (mid: string) => http.get<IdeaMatch>(`${M}/${e(mid)}`),
  accept: (mid: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/accept`),
  decline: (mid: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/decline`),
  stepBack: (mid: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/withdraw`),
  /** Either side before both have signed; voids the signatures given so far. */
  changeTerms: (mid: string, terms: IdeaTerms) => http.post<IdeaMatch>(`${M}/${e(mid)}/terms`, { terms }),
  /** `agreement_sha256`: of the text on the signer's screen; 409 when it has changed since. */
  sign: (mid: string, agreement_sha256: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/sign`, { agreement_sha256 }),
  /** Overlap check: builder only, allowed only after both sides signed (409 before). */
  overlap: (mid: string, existing_work: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/overlap`, { existing_work }),
  /** Opens the Deal Card for the amount both signed. */
  deal: (mid: string) => http.post<IdeaMatch>(`${M}/${e(mid)}/deal`),
};
