// Matches services/agora/modules/fieldverdict/router.py. Screen: src/app/(app)/field-verdict.
import { http } from "./http";

export interface Conflict { vendor: string; source: "declared" | "email"; ends_at: string | null }
export interface Standing {
  verified_fields: string[]; conflicted_vendors: string[]; conflicts: Conflict[]; left_today: number;
  fields: { field: string; your_votes: number; live_questions: number }[];
}
export interface MyQuestion {
  id: string; field: string; status: "active" | "paused" | "retired"; is_gold: boolean; retire_at: string; created_at: string; text: string; votes: number;
}
export interface MatchUp { matchup_id: string; question_id: string; field: string; question: string; answer_a: string; answer_b: string; yours: boolean }
export type Choice = "A" | "B" | "tie";
export type SkipReason = "cannot_judge" | "unclear" | "identifies_someone";
export interface RankedModel { rank: number; rank_range: [number, number]; model: string; vendor: string; rating: number; ci: [number, number]; votes: number; voters: number }
export interface Leaderboard {
  field: string; voters: number; votes: number; published: boolean; models: RankedModel[]; waiting: string[]; min_voters: number;
  min_votes_per_model: number; computed_at: string | null; next_update_at: string | null;
}
export interface BoardSummary { field: string; published: boolean; voters: number; votes: number; models: number; computed_at: string }
export interface QuestionInput { field: string; text: string; is_gold: boolean; decoy: string }

const e = encodeURIComponent;
const F = "/fieldverdict";

export const fieldVerdict = {
  me: () => http.get<Standing>(`${F}/me`),
  makers: () => http.get<string[]>(`${F}/vendors`),
  declare: (vendor: string) => http.post<Standing>(`${F}/conflicts`, { vendor }),
  withdraw: (vendor: string) => http.post<Standing>(`${F}/conflicts/withdraw`, { vendor }),
  addQuestion: (q: QuestionInput) => http.post<unknown>(`${F}/questions`, q),
  questions: () => http.get<MyQuestion[]>(`${F}/questions/mine`),
  retire: (id: string) => http.post<unknown>(`${F}/questions/${e(id)}/retire`),
  erase: (id: string) => http.del<unknown>(`${F}/questions/${e(id)}`),
  matchUp: (field: string) => http.get<MatchUp>(`${F}/fields/${e(field)}/matchup`),
  vote: (id: string, choice: Choice) => http.post<{ left_today: number }>(`${F}/matchups/${e(id)}/vote`, { choice }),
  skip: (id: string, reason: SkipReason) => http.post<{ left_today: number }>(`${F}/matchups/${e(id)}/skip`, { reason }),
  boards: () => http.get<BoardSummary[]>(`${F}/leaderboard`),
  board: (field: string) => http.get<Leaderboard>(`${F}/leaderboard/${e(field)}`),
};
