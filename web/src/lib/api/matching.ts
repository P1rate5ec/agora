// Matches services/agora/modules/matching/router.py.
import { http } from "./http";

export interface Suggestion {
  user_id: string;
  display_name: string;
  headline?: string;
  fields: string[];
  score: number;
  why: string;
  cross_field: boolean;
  shared_methods?: string[];
  shared_topics?: string[];
  /** Network ranker only: why the person is listed. */
  shelf?: "periphery_contact" | "same_shelf" | "known_colleague" | "missing_volume";
  /** Separate, checkable reasons (only when the server has card evidence switched on). */
  evidence?: { kind: "coauthors" | "methods" | "topics" | "offers" | "wants" | "fields" | "distance"; text: string }[];
}

/** Who an answer to a matching question is for: named on match cards, used for matching only, or not used. */
export type AnswerLevel = "shown" | "matching" | "off";
export type MatchQuestion = "offers" | "wants" | "importance" | "distance";
/** How much one wish matters to the member. */
export type WishImportance = "low" | "normal" | "high";
export interface MatchAnswers {
  /** False when the server has the questions switched off: the section is then not shown at all. */
  enabled: boolean;
  offers?: string[];
  wants?: string[];
  levels?: Partial<Record<MatchQuestion, AnswerLevel>>;
  /** Every wish as written -> how much it matters. */
  importance?: Record<string, WishImportance>;
  /** How far from the member's own field to look: 1 (my own field) to 5 (as far as possible); 3 is no preference. */
  distance?: number;
  limits?: { items: number; length: number };
}

/** May co-authors recognise this member? `enabled: false`: the server does not offer the setting. */
export interface Recognition { enabled: boolean; recognised?: boolean }

/** "Show what we have in common" on match cards about the member. `enabled: false`: not offered. */
export interface Overlap { enabled: boolean; shown?: boolean }

/** "Tell me when new people fit my work". `enabled: false`: the server does not offer it. */
export interface NewFit { enabled: boolean; wanted?: boolean }

/** Why the suggestion list is empty. New reasons, facts and steps may be added: show `title`, `text` and what is known. */
export interface MatchEmptyState {
  reason: "profile_hidden" | "profile_thin" | "more_people" | "few_members" | "all_seen" | "no_fit";
  title: string;
  text: string;
  /** Further true sentences; `count` only for the member's own skips and saves. */
  facts: { kind: string; text: string; count?: number }[];
  /** Most useful first. With `path`: a page of this app. Without: an action (undo_skips, new_fit_notice, show_more, check_again). */
  steps: EmptyStateStep[];
  new_fit: NewFit;
}
export interface EmptyStateStep {
  kind: string; label: string; hint: string; path: string | null; count?: number; field?: string;
  parts?: { key: string; label: string; path: string }[];
}

export interface Collision {
  user_id: string;
  display_name: string;
  bridge: string;
  week: string;
  score?: number;
}
export interface CollisionState {
  opted_in: boolean;
  collision: Collision | null;
}

export const matching = {
  suggestions: async (limit = 20) => (await http.get<{ items: Suggestion[] }>("/matching/suggestions", { limit })).items,
  saved: async () => (await http.get<{ items: Suggestion[] }>("/matching/saved")).items,
  /** People the member already publishes with (empty unless the network ranker is on). */
  colleagues: async () => (await http.get<{ items: Suggestion[] }>("/matching/colleagues")).items,
  /** The member's own answers to the matching questions. */
  answers: () => http.get<MatchAnswers>("/matching/answers"),
  saveAnswers: (body: Partial<Pick<MatchAnswers, "offers" | "wants" | "levels" | "importance" | "distance">>) =>
    http.put<MatchAnswers>("/matching/answers", body),
  recognition: () => http.get<Recognition>("/matching/recognition"),
  setRecognition: (recognised: boolean) => http.put<Recognition>("/matching/recognition", { recognised }),
  overlap: () => http.get<Overlap>("/matching/overlap"),
  setOverlap: (shown: boolean) => http.put<Overlap>("/matching/overlap", { shown }),
  emptyState: (lang: "en" | "fr") => http.get<MatchEmptyState>("/matching/empty-state", { lang }),
  newFit: () => http.get<NewFit>("/matching/new-fit"),
  setNewFit: (wanted: boolean) => http.put<NewFit>("/matching/new-fit", { wanted }),
  /** Undo every skip that still counts; `restored` is how many people the member had skipped. */
  unskipAll: () => http.del<{ ok: boolean; restored: number }>("/matching/skips"),
  save: (userId: string) => http.post<{ ok: boolean }>(`/matching/suggestions/${encodeURIComponent(userId)}/save`),
  skip: (userId: string) => http.post<{ ok: boolean }>(`/matching/suggestions/${encodeURIComponent(userId)}/skip`),
  /** Undo a save (idempotent). */
  unsave: (userId: string) => http.del<{ ok: boolean; saved: false }>(`/matching/suggestions/${encodeURIComponent(userId)}/save`),
  /** Undo a skip (idempotent; the other person is never told). */
  unskip: (userId: string) => http.del<{ ok: boolean; skipped: false }>(`/matching/suggestions/${encodeURIComponent(userId)}/skip`),
  collision: () => http.get<CollisionState>("/matching/collision/current"),
  collisionOptIn: (on: boolean) => http.post<Record<string, unknown>>(`/matching/collision/${on ? "opt-in" : "opt-out"}`),
};
