// Matches services/agora/modules/houseexam/router.py. Screens: src/app/(app)/house-exam. The contract test
// (src/lib/__tests__/contract.test.ts) checks every call below against the API's own description.
import { http } from "./http";

export type ItemKind = "exact" | "numeric" | "rubric";
export type RunStatus = "queued" | "running" | "needs_grading" | "done" | "failed" | "cancelled";

export interface ExamSummary {
  id: string; group_id: string; group_name: string; title: string; version: number; store_kind: "local" | "group_server";
  approved_providers: string[]; current_model: string; created_at: string | null;
  questions: { approved: number; draft: number };
  runs: { open: number; needs_grading: number; done: number; failed: number };
}
export interface ModelChoice { id: string; name: string; kind: "builtin" | "endpoint" | "group_server" | "fake"; approved: boolean; available: boolean; why_not: string }
export interface ExamDetail extends ExamSummary {
  is_admin: boolean; models: ModelChoice[]; ai_drafting: { available: boolean; why_not: string };
}
export interface ItemContent { question: string; reference: string; rubric: string; kind: ItemKind; tolerance: number; relative: boolean }
export interface ExamItem {
  id: string; kind: ItemKind; status: "draft" | "approved" | "retired"; version: number; source_kind: string; drafted_by_ai: boolean;
  yours: boolean; created_at: string | null; content?: ItemContent | null;
}
export interface RunResult { item_id: string; item_version: number; score: number | null; passed: boolean | null; graded_by: string }
export interface ExamRun {
  id: string; exam_id: string; exam_version: number; model_label: string; provider: string; provider_name: string; status: RunStatus;
  note: string; score: number | null; ci: [number | null, number | null]; canary_leak: boolean; results: RunResult[]; ai_grading: boolean;
  progress: { answered: number; total: number; waiting: number }; self_reported: boolean; confirmed: boolean; yours: boolean;
  created_at: string | null; finished_at: string | null;
}
export interface RunAnswer { item_id: string; score: number | null; graded_by: string; kind: string; content: ItemContent | null; answer: string | null }
export interface Comparison {
  verdict: "switch" | "do_not_switch" | "inconclusive"; reason: "clear" | "unclear" | "too_few_items"; mean_diff: number; ci: [number, number];
  p_value: number; items_compared: number; min_items: number; better: number; worse: number; items_left_out: number;
  changed: { item_id: string; current: number; candidate: number }[]; current: ExamRun; candidate: ExamRun;
}
export interface Endpoint { id: string; provider: string; label: string; model: string; api_style: "openai" | "anthropic"; base_url: string; has_key: boolean }
export interface EndpointInput { label: string; api_style: "openai" | "anthropic"; base_url: string; model: string; api_key: string }
export interface ItemInput { question: string; reference: string; kind: ItemKind; rubric: string; tolerance: number; relative: boolean }
export interface RunnerFile {
  bundle_id: string; digest: string; model_label: string; canary_leak: boolean;
  results: { item_id: string; score: number | null; graded_by: string; answer: string | null }[];
}

const e = encodeURIComponent;
const E = (id: string) => `/houseexam/exams/${e(id)}`;

/** The file run_exam.sh wrote, checked before it is sent. Throws a plain sentence when it is some other file. */
export function parseRunnerFile(text: string): RunnerFile {
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { throw new Error("This is not a results file. Choose the results.json that the exam runner wrote."); }
  const r = raw as Partial<RunnerFile> | null;
  if (!r || typeof r !== "object" || typeof r.bundle_id !== "string" || typeof r.digest !== "string" || !Array.isArray(r.results) || !r.results.length) {
    throw new Error("This is not a results file. Choose the results.json that the exam runner wrote.");
  }
  return {
    bundle_id: r.bundle_id, digest: r.digest, model_label: String(r.model_label ?? "").trim().slice(0, 200) || "Our own model", canary_leak: r.canary_leak === true,
    results: r.results.map((x) => ({ item_id: String(x?.item_id ?? ""), score: typeof x?.score === "number" ? x.score : null,
      graded_by: String(x?.graded_by ?? "runner").slice(0, 20), answer: typeof x?.answer === "string" ? x.answer : null })),
  };
}

export const houseExam = {
  list: () => http.get<ExamSummary[]>("/houseexam/exams"),
  storage: (groupId: string) => http.get<{ local: boolean; group_server: boolean }>(`/houseexam/storage/${e(groupId)}`),
  create: (group_id: string, title: string, store: "local" | "group_server" = "local") => http.post<{ id: string }>("/houseexam/exams", { group_id, title, store }),
  get: (id: string) => http.get<ExamDetail>(E(id)),
  rename: (id: string, title: string) => http.patch<unknown>(E(id), { title }),
  /** This run's model is the one the group uses now. */
  useNow: (id: string, runId: string) => http.patch<unknown>(E(id), { current_run_id: runId }),
  remove: (id: string) => http.del<unknown>(E(id)),
  approve: (id: string, providers: string[]) => http.put<unknown>(`${E(id)}/providers`, { approved_providers: providers }),

  items: (id: string, status: "draft" | "approved" | "retired", offset = 0) => http.get<ExamItem[]>(`${E(id)}/items`, { status, offset, limit: PAGE }),
  addItem: (id: string, item: ItemInput) => http.post<ExamItem>(`${E(id)}/items`, item),
  keep: (id: string, k: { question: string; answer: string; correct: boolean; correction: string }) => http.post<ExamItem>(`${E(id)}/keep`, k),
  draft: (id: string, text: string) => http.post<ExamItem[]>(`${E(id)}/draft`, { material: [{ kind: "our notes", text }] }),
  review: (id: string, itemId: string, approve: boolean, edits?: ItemInput) =>
    http.post<ExamItem>(`${E(id)}/items/${e(itemId)}/review`, edits ? { approve, edits } : { approve }),
  retire: (id: string, itemId: string) => http.post<unknown>(`${E(id)}/items/${e(itemId)}/retire`),

  endpoints: (id: string) => http.get<Endpoint[]>(`${E(id)}/endpoints`),
  addEndpoint: (id: string, ep: EndpointInput) => http.post<Endpoint>(`${E(id)}/endpoints`, ep),
  checkEndpoint: (id: string, epId: string) => http.post<{ ok: boolean; message: string }>(`${E(id)}/endpoints/${e(epId)}/check`),
  removeEndpoint: (id: string, epId: string) => http.del<unknown>(`${E(id)}/endpoints/${e(epId)}`),

  runs: (id: string) => http.get<ExamRun[]>(`${E(id)}/runs`),
  /** `marker`: the built-in AI that marks written answers (it reads the questions too, so it is part of the consent), or "". */
  run: (id: string, provider: string, model_label: string, marker: string) =>
    http.post<ExamRun>(`${E(id)}/runs`, { provider, consent_providers: [...new Set([provider, marker].filter(Boolean))], model_label, ai_grading: marker !== "" }),
  answers: (id: string, runId: string, waiting: boolean, offset = 0) =>
    http.get<{ total: number; items: RunAnswer[] }>(`${E(id)}/runs/${e(runId)}/answers`, { waiting, offset, limit: 20 }),
  grade: (id: string, runId: string, itemId: string, score: number) => http.post<ExamRun>(`${E(id)}/runs/${e(runId)}/items/${e(itemId)}/grade`, { score }),
  cancel: (id: string, runId: string) => http.post<ExamRun>(`${E(id)}/runs/${e(runId)}/cancel`),
  retry: (id: string, runId: string) => http.post<ExamRun>(`${E(id)}/runs/${e(runId)}/retry`),
  confirm: (id: string, runId: string) => http.post<ExamRun>(`${E(id)}/runs/${e(runId)}/confirm`),
  compare: (id: string, current: string, candidate: string) => http.get<Comparison>(`${E(id)}/compare`, { current, candidate }),

  download: (id: string) => http.post<Record<string, unknown>>(`${E(id)}/runner-bundle`),
  upload: (id: string, file: RunnerFile) => http.post<ExamRun>(`${E(id)}/runner-results`, file),
};
export const PAGE = 50;
