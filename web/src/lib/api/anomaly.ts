// Matches services/agora/modules/anomaly/router.py. A match carries no user id until both sides shared their names.
import { http } from "./http";
import type { AnomalyFacts, Signature } from "../anomaly/signature";
import type { Vocabulary } from "../anomaly/normalise";
import type { ReportReason } from "./moderation";

export type AnomalyDirection = "up" | "down" | "appeared" | "missing" | "flat" | "shifted" | "unstable" | "other";
type Facts = { [K in keyof AnomalyFacts]: string | null };

export interface AnomalyEntry extends Facts {
  id: string;
  mine: boolean;
  group_id: string | null;
  /** hash_only: the words were scrambled in the browser; only the label is readable. */
  mode: "server" | "hash_only";
  label: string | null;
  free_text: string | null;
  tags: string[];
  sha256: string;
  created_at: string;
  updated_at: string;
  sealed_at: string | null;
  /** For a group's entries logged by someone else. */
  author_name: string | null;
  // Own entries only:
  seek_match?: boolean;
  compare_meaning?: boolean;
  hints?: string[];
  comparing?: "off" | "outdated" | "waiting" | "on";
}

export interface AnomalyOptions { directions: AnomalyDirection[]; meaning: boolean; wait_days: [number, number]; max_per_day: number; signature_version: number }

export type AnomalyInput = Partial<AnomalyFacts> & {
  label?: string; free_text?: string; group_id?: string | null; seek_match?: boolean; compare_meaning?: boolean;
  mode?: "server" | "hash_only"; signature?: Signature; sha256?: string;
};

export type SameFact = "system" | "quantity" | "direction" | "method" | "conditions" | "size";
export interface AnomalyMatch {
  match_id: string;
  my_entry_id: string;
  my_entry_label: string | null;
  my_consent: boolean | null;
  my_name_shared: boolean | null;
  status: "pending" | "declined" | "introduced" | "connected" | "closed";
  /** What the two entries have in common. */
  same: SameFact[];
  message: string;
  created_on: string;
  ends_on: string | null;
  introduction?: { handle: string; persona: { pen_name: string; badges?: unknown[] } | null; their_logged_on: string | null };
  person?: { user_id: string; display_name: string; request: "none" | "pending" | "connected" };
}

const id = encodeURIComponent;
const entry = (x: string) => `/anomaly/entries/${id(x)}`;
const match = (x: string) => `/anomaly/matches/${id(x)}`;

export const anomaly = {
  options: () => http.get<AnomalyOptions>("/anomaly/options"),
  vocabulary: () => http.get<Vocabulary>("/anomaly/vocabulary"),
  entries: () => http.get<AnomalyEntry[]>("/anomaly/entries"),
  entry: (entryId: string) => http.get<AnomalyEntry>(entry(entryId)),
  create: (body: AnomalyInput) => http.post<AnomalyEntry>("/anomaly/entries", body),
  update: (entryId: string, body: AnomalyInput) => http.patch<AnomalyEntry>(entry(entryId), body),
  remove: (entryId: string) => http.del<unknown>(entry(entryId)),
  matches: () => http.get<AnomalyMatch[]>("/anomaly/matches"),
  match: (matchId: string) => http.get<AnomalyMatch>(match(matchId)),
  /** Step 1: may we show each other our pen names? */
  consent: (matchId: string, consent: boolean) => http.post<AnomalyMatch>(`${match(matchId)}/consent`, { consent }),
  /** Step 2: names are shown, and a connect request is sent, once both have asked for it. */
  shareName: (matchId: string, share: boolean) => http.post<AnomalyMatch>(`${match(matchId)}/share-name`, { share }),
  end: (matchId: string) => http.post<AnomalyMatch>(`${match(matchId)}/end`),
  report: (matchId: string, reason: ReportReason, details: string) => http.post<unknown>(`${match(matchId)}/report`, { reason, details }),
};
