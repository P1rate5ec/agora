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
  evidence?: { kind: "coauthors" | "methods" | "topics" | "offers" | "wants" | "fields"; text: string }[];
}

/** Who an answer to a matching question is for: named on match cards, used for matching only, or not used. */
export type AnswerLevel = "shown" | "matching" | "off";
export interface MatchAnswers {
  /** False when the server has the questions switched off: the section is then not shown at all. */
  enabled: boolean;
  offers?: string[];
  wants?: string[];
  levels?: { offers: AnswerLevel; wants: AnswerLevel };
  limits?: { items: number; length: number };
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
  /** The member's own answers to the two matching questions. */
  answers: () => http.get<MatchAnswers>("/matching/answers"),
  saveAnswers: (body: { offers?: string[]; wants?: string[]; levels?: Partial<Record<"offers" | "wants", AnswerLevel>> }) =>
    http.put<MatchAnswers>("/matching/answers", body),
  save: (userId: string) => http.post<{ ok: boolean }>(`/matching/suggestions/${encodeURIComponent(userId)}/save`),
  skip: (userId: string) => http.post<{ ok: boolean }>(`/matching/suggestions/${encodeURIComponent(userId)}/skip`),
  /** Undo a save (idempotent). */
  unsave: (userId: string) => http.del<{ ok: boolean; saved: false }>(`/matching/suggestions/${encodeURIComponent(userId)}/save`),
  /** Undo a skip (idempotent; the other person is never told). */
  unskip: (userId: string) => http.del<{ ok: boolean; skipped: false }>(`/matching/suggestions/${encodeURIComponent(userId)}/skip`),
  collision: () => http.get<CollisionState>("/matching/collision/current"),
  collisionOptIn: (on: boolean) => http.post<Record<string, unknown>>(`/matching/collision/${on ? "opt-in" : "opt-out"}`),
};
