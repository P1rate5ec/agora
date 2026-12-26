/** In-memory mock of /v1/fieldverdict: a verified ecologist with match-ups to judge, own questions and two rankings. */
import type { Conflict, Leaderboard, MatchUp, MyQuestion } from "../fieldVerdict";

type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
const day = (d: number) => new Date(Date.now() + d * 86400_000).toISOString();

let pairs: MatchUp[] = [];
let questions: MyQuestion[] = [];
let conflicts: Conflict[] = [];
let left = 60;
let voted = 12;
let n = 0;

const PAIRS: [string, string, string][] = [
  ["Our plankton tow has a clogged mesh in half of the casts. Can we still use the abundance estimates?",
    "Yes, if you correct for the volume filtered. Compare flow-meter readings between clogged and clean casts, then model filtered volume as an offset.\n\n1. Flag casts where flow dropped by more than 20%.\n2. Refit without them and compare.\n3. Report both.",
    "No. Once a mesh clogs, small species are over-sampled and there is no way to recover the true abundance. Discard the casts."],
  ["What is a sensible minimum number of replicate mesocosms for detecting a 20% change in chlorophyll?",
    "It depends on the variance between tanks. With a coefficient of variation near 15%, about 9 per treatment gives 80% power; with 25% it is closer to 25.",
    "Three replicates are standard in the literature and will be enough."],
  ["How should we treat zeros in a sediment eDNA table before an ordination?",
    "Zeros are a mix of true absences and missed detections. Use an occupancy model if you have technical replicates, or a Hellinger transform if you only need the ordination.",
    "Replace all zeros with 0.5, then log-transform and run a principal component analysis."],
];
const BOARD: Leaderboard = {
  field: "ecology", voters: 41, votes: 1264, published: true, min_voters: 30, min_votes_per_model: 30, computed_at: day(-0.3), next_update_at: day(0.7), waiting: ["Lab Model Mini"],
  models: [
    { rank: 1, rank_range: [1, 2], model: "Northwind Large", vendor: "Northwind", rating: 1112, ci: [1071, 1158], votes: 412, voters: 41 },
    { rank: 2, rank_range: [1, 2], model: "Harbour 4", vendor: "Harbour AI", rating: 1084, ci: [1040, 1125], votes: 398, voters: 40 },
    { rank: 3, rank_range: [3, 4], model: "Open Reef 70B", vendor: "Reef Collective", rating: 968, ci: [921, 1010], votes: 377, voters: 39 },
    { rank: 4, rank_range: [3, 4], model: "Northwind Small", vendor: "Northwind", rating: 936, ci: [890, 981], votes: 351, voters: 38 },
  ],
};

export function resetFieldVerdict(): void {
  n = 0;
  left = 60;
  voted = 12;
  conflicts = [];
  pairs = PAIRS.map(([question, answer_a, answer_b], i) => ({ matchup_id: `mu_${i + 1}`, question_id: `fq_m${i + 1}`, field: "ecology", question, answer_a, answer_b, yours: false }));
  questions = [
    { id: "fq_1", field: "ecology", status: "active", is_gold: false, retire_at: day(61), created_at: day(-29), votes: 7, text: "How would you correct a mark-recapture estimate when some tags fall off?" },
    { id: "fq_2", field: "ecology", status: "paused", is_gold: false, retire_at: day(40), created_at: day(-50), votes: 2, text: "Is the approach in our draft defensible?" },
    { id: "fq_3", field: "ecology", status: "retired", is_gold: true, retire_at: day(-5), created_at: day(-95), votes: 11, text: "Which statistic compares community composition between two sites?" },
  ];
}
resetFieldVerdict();

const standing = () => ({ verified_fields: ["ecology", "statistics"], conflicted_vendors: conflicts.map((c) => c.vendor.toLowerCase()), conflicts, left_today: left,
  fields: [{ field: "ecology", your_votes: voted, live_questions: 14 }, { field: "statistics", your_votes: 0, live_questions: 0 }] });

export function fieldVerdictMock(method: string, path: string, body: unknown): Result {
  if (!path.startsWith("/fieldverdict/") || path.startsWith("/fieldverdict/admin/")) return { hit: false };
  const ok = (out: unknown): Result => ({ hit: true, out });
  const no = (status: number, error: string): Result => ({ hit: true, status, error });
  const b = (body ?? {}) as Obj;
  const [a, id, act] = path.split("/").slice(2).map(decodeURIComponent);
  if (a === "me") return ok(standing());
  if (a === "vendors") return ok(["Harbour AI", "Northwind", "Reef Collective"]);
  if (a === "conflicts") {
    const same = (c: Conflict) => c.vendor.toLowerCase() === String(b.vendor).toLowerCase();
    if (id === "withdraw") conflicts = conflicts.map((c) => (same(c) ? { ...c, ends_at: day(90) } : c));
    else conflicts = [...conflicts.filter((c) => !same(c)), { vendor: String(b.vendor), source: "declared", ends_at: null }];
    return ok(standing());
  }
  if (a === "questions") {
    if (id === "mine") return ok(questions);
    if (method === "DELETE") { questions = questions.filter((q) => q.id !== id); return ok({ deleted: true }); }
    if (act === "retire") { questions = questions.map((q) => (q.id === id ? { ...q, status: "retired" } : q)); return ok({ id, status: "retired" }); }
    const q: MyQuestion = { id: `fq_new${++n}`, field: String(b.field), status: "active", is_gold: b.is_gold === true, retire_at: day(90), created_at: day(0), votes: 0, text: String(b.text) };
    questions = [q, ...questions];
    return ok(q);
  }
  if (a === "fields") { const next = pairs.find((p) => p.field === id); return next ? ok(next) : no(404, "no matchup available in this field right now"); }
  if (a === "matchups") {
    if (!pairs.some((p) => p.matchup_id === id)) return no(409, "this match-up is no longer open");
    pairs = pairs.filter((p) => p.matchup_id !== id);
    left--;
    if (act === "vote") voted++;
    return ok({ matchup_id: id, left_today: left });
  }
  if (a === "leaderboard") {
    if (!id) return ok([{ field: "ecology", published: true, voters: 41, votes: 1264, models: 4, computed_at: BOARD.computed_at }, { field: "statistics", published: false, voters: 11, votes: 96, models: 0, computed_at: BOARD.computed_at }]);
    return ok(id === "ecology" ? BOARD : { ...BOARD, field: id, voters: 11, votes: 96, published: false, models: [], waiting: [] });
  }
  return no(404, "Not Found");
}
