/** In-memory mock of /v1/houseexam: one exam of the member's group with questions, drafts and two finished runs. Runs
 * move one question per read, so the progress bar can be seen working. */
import type { Comparison, ExamItem, ExamRun, ItemContent, ItemInput, ItemKind, ModelChoice, RunResult } from "../houseExam";

type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
interface Exam { id: string; group_id: string; group_name: string; title: string; version: number; store_kind: string; current_model: string; created_at: string; approved: string[] }

let exams: Exam[] = [];
let items: (ExamItem & { exam: string })[] = [];
let runs: ExamRun[] = [];
let answersOf: Record<string, Record<string, string>> = {};
let endpoints: (Obj & { id: string })[] = [];
let n = 0;

const GROUPS: Record<string, { name: string; admin: boolean }> = { g_bayes: { name: "Bayesian Methods Reading Group", admin: true }, g_plankton: { name: "Plankton Modelling", admin: false } };
const ago = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();
const content = (question: string, reference: string, kind: ItemKind, over: Partial<ItemContent> = {}): ItemContent => ({ question, reference, kind, rubric: "", tolerance: 0, relative: false, ...over });
function item(c: ItemContent, status: ExamItem["status"], over: Partial<ExamItem> = {}) {
  const it = { exam: "ex_1", id: `it_${++n}`, kind: c.kind, status, version: 1, source_kind: "manual", drafted_by_ai: false, yours: true, created_at: ago(200 - n), content: c, ...over };
  items.push(it);
  return it;
}
const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / Math.max(1, xs.length);
function run(exam: string, label: string, provider: string, name: string, scores: (number | null)[], over: Partial<ExamRun> = {}): ExamRun {
  const live = items.filter((i) => i.exam === exam && i.status === "approved");
  const results: RunResult[] = scores.map((s, i) => ({ item_id: live[i]!.id, item_version: 1, score: s, passed: s === null ? null : s >= 0.5, graded_by: s === null ? "waiting" : live[i]!.kind }));
  const r: ExamRun = { id: `run_${++n}`, exam_id: exam, exam_version: 9, model_label: label, provider, provider_name: name, status: "done", note: "", score: null, ci: [null, null],
    canary_leak: false, results, ai_grading: false, progress: { answered: results.length, total: live.length, waiting: 0 }, self_reported: false, confirmed: false, yours: true,
    created_at: ago(48 - n), finished_at: null, ...over };
  answersOf[r.id] = Object.fromEntries(live.map((i, k) => [i.id, scores[k] === 0 ? "I am not sure, but the usual choice would be a flat prior." : `${i.content!.reference}. This follows from the group's own protocol.`]));
  settle(r);
  runs.push(r);
  return r;
}
function settle(r: ExamRun): void {
  const waiting = r.results.filter((x) => x.score === null).length;
  r.progress = { ...r.progress, answered: r.results.length, waiting };
  if (r.status === "queued" || r.status === "running" || r.status === "cancelled" || r.status === "failed") return;
  r.status = waiting ? "needs_grading" : "done";
  if (waiting) return;
  const m = mean(r.results.map((x) => x.score!));
  r.score = m;
  r.ci = [Math.max(0, m - 0.22), Math.min(1, m + 0.18)];
  r.finished_at ??= ago(0);
}

export function resetHouseExam(): void {
  n = 0;
  items = [];
  runs = [];
  answersOf = {};
  endpoints = [{ id: "ep_1", provider: "endpoint:ep_1", label: "Our department's model", model: "open-model-70b", api_style: "openai", base_url: "https://models.example.org/v1", has_key: true }];
  exams = [{ id: "ex_1", group_id: "g_bayes", group_name: GROUPS.g_bayes!.name, title: "Our prior-choice questions", version: 9, store_kind: "local", current_model: "Model we use now",
    created_at: ago(400), approved: ["builtin:standard", "builtin:deep", "endpoint:ep_1", "group_server"] }];
  item(content("Which prior did we settle on for the group-level standard deviation in the 2025 reanalysis?", "Half-normal with scale 0.5", "rubric", { rubric: "Names the half-normal family and the scale." }), "approved");
  item(content("How many divergent transitions did our first run report?", "14", "numeric"), "approved");
  item(content("What effective sample size do we require per parameter?", "400", "numeric", { tolerance: 0.05, relative: true }), "approved");
  item(content("Which package do we use for simulation-based calibration?", "SBC", "exact"), "approved");
  item(content("What is the shrinkage factor in the eight schools example with our prior?", "0.62", "numeric", { tolerance: 0.02 }), "approved");
  item(content("Why did we drop the centred parameterisation?", "Funnel geometry gave divergences with few observations per group", "rubric", { rubric: "Mentions the funnel or divergences." }), "approved");
  item(content("What R-hat threshold do we report?", "1.01", "numeric"), "approved");
  item(content("Which data set did we exclude, and why?", "The 2019 pilot, because consent did not cover reuse", "rubric", { rubric: "Names the pilot and the consent reason." }), "approved");
  item(content("What was the posterior mean of the treatment effect in our re-run?", "0.31", "numeric", { tolerance: 0.01 }), "draft", { source_kind: "ai_draft", drafted_by_ai: true });
  item(content("Which reviewer comment made us change the likelihood?", "The one about heavy tails, so we moved to a Student-t likelihood", "rubric"), "draft", { source_kind: "ai_draft", drafted_by_ai: true });
  run("ex_1", "Model we use now", "builtin:standard", "Agora's built-in AI, standard", [0, 1, 0, 1, 0, 0, 1, 0]);
  run("ex_1", "New model, first look", "endpoint:ep_1", "Our department's model", [1, 1, 1, 1, 1, 1, 1, 1]);
  run("ex_1", "Careful mode", "builtin:deep", "Agora's built-in AI, most careful", [null, 1, 1, 1, 0, null, 1, null], { status: "needs_grading" });
}
resetHouseExam();

const summary = (x: Exam) => {
  const its = items.filter((i) => i.exam === x.id), rs = runs.filter((r) => r.exam_id === x.id);
  const c = (s: string) => rs.filter((r) => r.status === s).length;
  const { approved, ...rest } = x;
  return { ...rest, approved_providers: approved, canary: "AGORA-CANARY-mock", questions: { approved: its.filter((i) => i.status === "approved").length, draft: its.filter((i) => i.status === "draft").length },
    runs: { open: c("queued") + c("running"), needs_grading: c("needs_grading"), done: c("done"), failed: c("failed") } };
};
function models(x: Exam): ModelChoice[] {
  const closed = x.group_id === "g_plankton" ? "this group is set to people only, so no AI may see its questions. A group admin can change that in the group's settings" : "";
  const rows: [string, string, ModelChoice["kind"]][] = [["builtin:fast", "Agora's built-in AI, fast", "builtin"], ["builtin:standard", "Agora's built-in AI, standard", "builtin"], ["builtin:deep", "Agora's built-in AI, most careful", "builtin"],
    ...(x.group_id === "g_bayes" ? endpoints.map((p) => [`endpoint:${p.id}`, String(p.label), "endpoint"] as [string, string, "endpoint"]) : [])];
  return [...rows.map(([id, name, kind]) => ({ id, name, kind, approved: x.approved.includes(id), available: !closed, why_not: closed })),
    { id: "group_server", name: "A model on our own server", kind: "group_server" as const, approved: x.approved.includes("group_server"), available: true, why_not: "" }];
}
/** One question further. */
function step(r: ExamRun): void {
  if (r.status !== "queued" && r.status !== "running") return;
  const live = items.filter((i) => i.exam === r.exam_id && i.status === "approved");
  r.status = "running";
  const next = live[r.results.length];
  if (next) {
    const score = next.kind === "rubric" && !r.ai_grading ? null : 1;
    r.results = [...r.results, { item_id: next.id, item_version: 1, score, passed: score === null ? null : true, graded_by: score === null ? "waiting" : next.kind }];
    (answersOf[r.id] ??= {})[next.id] = next.content!.reference;
  }
  if (r.results.length >= live.length) r.status = "done";
  settle(r);
}
function compare(a: ExamRun, b: ExamRun): Comparison {
  const A = Object.fromEntries(a.results.map((x) => [x.item_id, x.score!])), B = Object.fromEntries(b.results.map((x) => [x.item_id, x.score!]));
  const common = Object.keys(A).filter((k) => k in B);
  const d = common.map((k) => B[k]! - A[k]!), m = mean(d), clear = common.length >= 5 && Math.abs(m) > 0.4;
  return { verdict: clear ? (m > 0 ? "switch" : "do_not_switch") : "inconclusive", reason: common.length < 5 ? "too_few_items" : clear ? "clear" : "unclear", mean_diff: m,
    ci: [m - 0.3, Math.min(1, m + 0.3)], p_value: clear ? 0.03 : 0.4, items_compared: common.length, min_items: 5, better: d.filter((x) => x > 0).length, worse: d.filter((x) => x < 0).length,
    items_left_out: 0, changed: common.filter((k) => (A[k]! >= 0.5) !== (B[k]! >= 0.5)).map((k) => ({ item_id: k, current: A[k]!, candidate: B[k]! })), current: a, candidate: b };
}

export function houseExamMock(method: string, path: string, body: unknown, _me: string, query: Record<string, unknown> = {}): Result {
  if (!path.startsWith("/houseexam/")) return { hit: false };
  const ok = (out: unknown): Result => ({ hit: true, out });
  const no = (status: number, error: string): Result => ({ hit: true, status, error });
  const b = (body ?? {}) as Obj;
  const seg = path.split("/").slice(2).map(decodeURIComponent);
  if (seg[0] === "storage") return ok({ local: true, group_server: seg[1] === "g_bayes" });
  if (seg.length === 1) {
    if (method === "GET") return ok(exams.map(summary));
    const g = GROUPS[String(b.group_id)];
    const x: Exam = { id: `ex_${++n}`, group_id: String(b.group_id), group_name: g?.name ?? "My group", title: String(b.title), version: 1, store_kind: String(b.store ?? "local"), current_model: "", created_at: ago(0), approved: [] };
    exams = [x, ...exams];
    return ok(summary(x));
  }
  const x = exams.find((i) => i.id === seg[1]);
  if (!x) return no(404, "exam not found");
  const [, , what, id] = seg;
  if (!what) {
    if (method === "GET") return ok({ ...summary(x), is_admin: GROUPS[x.group_id]?.admin ?? true, models: models(x), ai_drafting: { available: x.group_id === "g_bayes", why_not: x.group_id === "g_bayes" ? "" : "opt_in" } });
    if (method === "DELETE") { exams = exams.filter((i) => i !== x); return ok({ deleted: true }); }
    if (b.title) x.title = String(b.title);
    if (b.current_run_id) x.current_model = runs.find((r) => r.id === b.current_run_id)?.model_label ?? "";
    return ok(summary(x));
  }
  if (what === "providers") { x.approved = b.approved_providers as string[]; return ok(summary(x)); }
  if (what === "items") {
    if (method === "GET") return ok(items.filter((i) => i.exam === x.id && i.status === query.status).slice(Number(query.offset ?? 0), Number(query.offset ?? 0) + Number(query.limit ?? 100)));
    if (!id) { const c = b as unknown as ItemInput; return ok(item(content(c.question, c.reference, c.kind, c), "draft", { exam: x.id } as Partial<ExamItem>)); }
    const it = items.find((i) => i.id === id);
    if (!it) return no(404, "item not found");
    if (seg[4] === "retire") it.status = "retired";
    else if (b.approve) { it.status = "approved"; if (b.edits) { it.content = { ...it.content!, ...(b.edits as object) }; it.kind = it.content.kind; it.version++; } }
    else items = items.filter((i) => i !== it);
    return ok(it);
  }
  if (what === "keep") return ok(item(content(String(b.question), String(b.correct ? b.answer : b.correction), "rubric", { rubric: "Matches the reference answer in substance." }), "approved", { exam: x.id, source_kind: "keep_as_test" } as Partial<ExamItem>));
  if (what === "draft") return ok([1, 2].map((k) => item(content(`Drafted question ${k} from your notes`, "The answer in your notes", "rubric"), "draft", { exam: x.id, source_kind: "ai_draft", drafted_by_ai: true } as Partial<ExamItem>)));
  if (what === "endpoints") {
    if (method === "GET") return ok(endpoints);
    if (method === "DELETE") { endpoints = endpoints.filter((p) => p.id !== id); x.approved = x.approved.filter((p) => p !== `endpoint:${id}`); return ok({ removed: true }); }
    if (seg[4] === "check") return ok({ ok: true, message: "It answers." });
    const { api_key, ...rest } = b;
    const p = { ...rest, id: `ep_${++n}`, provider: `endpoint:ep_${n}`, has_key: Boolean(api_key) };
    endpoints = [...endpoints, p];
    return ok(p);
  }
  if (what === "compare") {
    const [p, q] = [runs.find((r) => r.id === query.current), runs.find((r) => r.id === query.candidate)];
    return p && q ? ok(compare(p, q)) : no(404, "run not found");
  }
  if (what === "runner-bundle") return ok({ bundle_id: "bu_1", exam_id: x.id, digest: "d".repeat(64), canary: "AGORA-CANARY-mock", items: items.filter((i) => i.exam === x.id && i.status === "approved").map((i) => ({ id: i.id, ...i.content })) });
  if (what === "runner-results") return ok(run(x.id, String(b.model_label), "group_server", "A model on our own server", (b.results as { score: number | null }[]).map((r) => r.score), { self_reported: true }));
  if (what === "runs") {
    if (method === "GET" && !id) { const mine = runs.filter((r) => r.exam_id === x.id); mine.forEach(step); return ok(mine); }
    if (!id) {
      const m = models(x).find((c) => c.id === b.provider);
      const r = run(x.id, String(b.model_label || m?.name), String(b.provider), m?.name ?? "", [], { status: "queued", ai_grading: b.ai_grading === true, created_at: ago(0) });
      return ok(r);
    }
    const r = runs.find((i) => i.id === id);
    if (!r) return no(404, "run not found");
    if (seg[4] === "answers") {
      const rows = r.results.filter((i) => query.waiting !== true || i.score === null);
      return ok({ total: rows.length, items: rows.slice(Number(query.offset ?? 0)).slice(0, 20).map((i) => ({ ...i, kind: items.find((k) => k.id === i.item_id)?.kind ?? "", content: items.find((k) => k.id === i.item_id)?.content ?? null, answer: answersOf[r.id]?.[i.item_id] ?? null })) });
    }
    if (seg[4] === "items") {
      const score = Number(b.score);
      r.results = r.results.map((i) => (i.item_id === seg[5] ? { ...i, score, passed: score >= 0.5, graded_by: "person" } : i));
      settle(r);
    } else if (seg[4] === "cancel") r.status = "cancelled";
    else if (seg[4] === "retry") { r.status = "queued"; r.note = ""; }
    else if (seg[4] === "confirm") r.confirmed = true;
    return ok(r);
  }
  return no(404, "Not Found");
}
