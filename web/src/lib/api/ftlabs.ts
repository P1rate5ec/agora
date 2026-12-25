// Matches services/agora/modules/ftlabs/router.py and views.py: labs that adapt a language model for a group.
import { ApiError, authedFetch, http, isMock, upload } from "./http";

export type EngagementStatus = "requested" | "scoped" | "agreed" | "training" | "trained" | "accepted" | "handed_over" | "declined" | "cancelled" | "failed";
export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "removed";
export type TrainingPlace = "group_workspace" | "agora_managed";
export type Method = "lora" | "qlora" | "full";

export interface BaseModelInfo { key: string; label: string; licence: string; licence_url: string; params_b: number; test_only: boolean }
export interface LabOptions {
  /** True when training is only acted out: no real model comes out. */
  practice: boolean;
  locations: TrainingPlace[]; base_models: BaseModelInfo[]; licences: string[]; methods: Method[]; gpus: string[];
  exam_available: boolean; payments_available: boolean; ownership_available: boolean; upload_available: boolean;
}
/** `user_id` is only there for admins. */
export interface LabExpert { name: string; title: string; user_id?: string }
export interface Lab { id: string; name: string; field: string; capacity: number; description: string; free_places: number; is_team: boolean; staff: LabExpert[] }
export interface EngagementRow {
  id: string; lab_id: string; lab_name: string; group_id: string; group_name: string; goal: string; status: EngagementStatus;
  created_at: string; updated_at: string; as_group: boolean; as_staff: boolean;
}
export interface TrainingSpec {
  method: Method; base_model?: string; params_b: number; train_tokens_m: number; epochs: number; learning_rate: number; batch_size: number;
  max_seq_len: number; gpu: string; gpus: number; max_steps: number; seed?: number; max_hours: number; lora_rank?: number; lora_alpha?: number;
}
export interface Estimate { flops: number; gpu_hours: number; wall_hours: number; assumed_utilisation: number }
export interface Milestone { title: string; due?: string | null; done?: boolean }
export interface AcceptanceRule { mode: "exam" | "manual"; exam_id: string | null; exam_version?: number | null; threshold: number }
export interface Terms {
  version: number; base_model: string; training_location: TrainingPlace; plan_note: string; plan_spec: Partial<TrainingSpec>; milestones: Milestone[];
  acceptance: AcceptanceRule; price_minor: number; currency: string; sha256: string; agreed: boolean; questions: number; proposed_by: string;
}
export interface DataSource {
  id: string; descriptor: Record<string, string>; licence: string; licence_note: string; consent: { by: string; basis: string; at: string | null };
  status: "active" | "needs_confirm" | "withdrawn"; sha256: string | null; added_by: string;
  /** null in practice mode: no file is needed. */
  file_ready: boolean | null; stored_bytes: number; withdrawn_at: string | null; mine: boolean;
}
export interface ModelFile { name: string; size: number; sha256: string }
export interface JobResult { metrics?: Record<string, number | boolean>; weights_sha256?: string | null; weights_file?: string | null; files?: ModelFile[] }
export interface TrainingJob {
  id: string; status: JobStatus; progress: number; practice: boolean; attempts: number; stopping: boolean; queue_position: number | null;
  spec: Partial<TrainingSpec>; estimate: Partial<Estimate>; failure: string; source_ids: string[]; submitted_by: string;
  created_at: string | null; started_at: string | null; finished_at: string | null; model_tag: string; result: JobResult;
}
export interface JobProgress { id: string; status: JobStatus; progress: number; stopping: boolean; queue_position: number | null }
/** An exam run linked to a model by one side (group or lab). It counts once the other side confirms it. */
export interface ExamResult {
  id: string; side: "group" | "lab"; status: "waiting" | "confirmed" | "refused"; answered_by: string; answer_note: string; can_answer: boolean;
  run_id: string; job_id: string; score: number; passed: boolean; at: string; by: string; current: boolean;
}
export interface ExamChoice { id: string; title: string; version: number; questions: number; last_run_at: string | null }
export interface ExamRun { id: string; model_label: string; score: number; exam_version: number; created_at: string; passes: boolean; why_not: string }
export interface Handover {
  weights_sha256: string; owners: { name: string; share_bps: number }[]; ip_title_id: string | null; job_id: string | null;
  registration: "registered" | "unavailable" | "failed"; unlinked_sources: number; note: string; recorded_by: string; at: string;
}
export interface Card { id: string; kind: "dataset" | "model"; version: number; content: Record<string, string>; author: string; at: string }
export interface HistoryItem { kind: string; by: string; note: string; at: string }
/** What this person may do now (only decides which buttons show; the server checks every action again). */
export interface YouCan {
  is_member: boolean; is_group_admin: boolean; is_staff: boolean; plan: boolean; agree: boolean; add_data: boolean; train: boolean; stop_training: boolean;
  add_result: boolean; decide: boolean; hand_over: boolean; register: boolean; remove_files: boolean; end: boolean;
}
export interface Engagement {
  id: string; lab_id: string; lab_name: string; group_id: string; group_name: string; goal: string; status: EngagementStatus; requested_by: string;
  created_at: string; base_model: string; base_model_info: BaseModelInfo | null; training_location: TrainingPlace; team: string[];
  terms: Terms | null; plan_estimate: Estimate | null; agreed_by: string; milestones: Milestone[]; acceptance: Omit<AcceptanceRule, "exam_version">;
  price_minor: number; currency: string; deal_id: string | null; end_reason: string; files_removed_at: string | null;
  sources: DataSource[]; cards: Card[]; jobs: TrainingJob[]; evals: ExamResult[]; ready_to_accept: string[];
  accepted: { job_id: string; weights_sha256: string; by: string; at: string; mode: "exam" | "manual"; note: string } | null;
  handover: Handover[]; history: HistoryItem[]; you_can: YouCan; as_of: string;
}
export interface MySource { id: string; name: string; status: DataSource["status"]; group_name: string; engagement_status: EngagementStatus }

export interface PlanIn {
  milestones: { title: string; due: string | null }[]; acceptance_mode: "exam" | "manual"; acceptance_exam_id: string; acceptance_threshold: number;
  price_minor: number; currency: string; base_model: string; training_location: TrainingPlace; plan_note: string; plan_spec: TrainingSpec | null;
}
export interface SourceIn { descriptor: Record<string, string>; licence: string; licence_note: string; consent_basis: string; sha256: string | null }

const e = encodeURIComponent;
const at = (id: string) => `/ftlabs/engagements/${e(id)}`;

export const ftlabs = {
  options: () => http.get<LabOptions>("/ftlabs/options"),
  estimate: (spec: TrainingSpec) => http.post<Estimate>("/ftlabs/estimate", { spec }),
  labs: () => http.get<Lab[]>("/ftlabs/labs"),
  request: (labId: string, b: { group_id: string; goal: string; base_model: string; training_location: TrainingPlace }) =>
    http.post<Engagement>(`/ftlabs/labs/${e(labId)}/engagements`, b),
  mine: () => http.get<EngagementRow[]>("/ftlabs/engagements"),
  get: (id: string) => http.get<Engagement>(at(id)),
  progress: (id: string) => http.get<{ status: EngagementStatus; jobs: JobProgress[] }>(`${at(id)}/progress`),
  propose: (id: string, plan: PlanIn) => http.post<Engagement>(`${at(id)}/scope`, plan),
  agree: (id: string, terms_sha256: string) => http.post<Engagement>(`${at(id)}/agree`, { terms_sha256 }),
  end: (id: string, note: string) => http.post<Engagement>(`${at(id)}/end`, { note }),
  milestone: (id: string, index: number, done: boolean) => http.post<Engagement>(`${at(id)}/milestones/${index}/${done ? "done" : "open"}`),
  addCard: (id: string, kind: Card["kind"], content: Record<string, string>) => http.post<{ id: string }>(`${at(id)}/cards`, { kind, content }),
  addSource: (id: string, s: SourceIn) => http.post<DataSource>(`${at(id)}/sources`, s),
  confirmSource: (id: string, sid: string, consent_basis: string) => http.post<DataSource>(`${at(id)}/sources/${e(sid)}/confirm`, { consent_basis }),
  sendFile: (id: string, sid: string, file: Blob) => {
    const form = new FormData();
    form.append("file", file, "data.txt");
    return upload<DataSource>(`${at(id)}/sources/${e(sid)}/file`, form);
  },
  mySources: () => http.get<MySource[]>("/ftlabs/my-sources"),
  withdraw: (sid: string) => http.post<{ id: string; status: string }>(`/ftlabs/sources/${e(sid)}/withdraw`),
  /** An empty spec means: the settings of the agreed plan. */
  train: (id: string, spec: TrainingSpec | null) => http.post<TrainingJob>(`${at(id)}/jobs`, { spec: spec ?? {} }),
  stop: (id: string, jid: string) => http.post<TrainingJob>(`${at(id)}/jobs/${e(jid)}/cancel`),
  retry: (id: string, jid: string) => http.post<TrainingJob>(`${at(id)}/jobs/${e(jid)}/retry`),
  exams: (id: string) => http.get<ExamChoice[]>(`${at(id)}/exams`),
  examRuns: (id: string, jid: string) => http.get<ExamRun[]>(`${at(id)}/jobs/${e(jid)}/exam-runs`),
  addResult: (id: string, run_id: string, job_id: string) => http.post<{ passed: boolean; score: number }>(`${at(id)}/evals`, { run_id, job_id }),
  answerResult: (id: string, resultId: string, confirm: boolean, note = "") =>
    http.post<{ status: string }>(`${at(id)}/evals/${e(resultId)}/${confirm ? "confirm" : "refuse"}`, { note }),
  accept: (id: string, b: { job_id: string; weights_sha256: string; note: string }) => http.post<Engagement>(`${at(id)}/accept`, b),
  requestChanges: (id: string, note: string) => http.post<Engagement>(`${at(id)}/request-changes`, { note }),
  handOver: (id: string, b: { weights_sha256: string; note: string }) => http.post<Handover>(`${at(id)}/handover`, b),
  register: (id: string) => http.post<Handover>(`${at(id)}/handover/register`),
  removeFiles: (id: string) => http.post<Engagement>(`${at(id)}/remove-files`),
  /** One file of a finished model. Needs the member's sign-in, so it is fetched and saved rather than linked. */
  file: async (id: string, jid: string, name: string): Promise<Blob> => {
    if (isMock()) return new Blob([`Practice file: ${name}`]);
    const res = await authedFetch("GET", `${at(id)}/jobs/${e(jid)}/files/${e(name)}`);
    if (!res.ok) throw new ApiError(res.status, res.status === 404 ? "This file is not available any more." : "Could not download the file. Try again.");
    return res.blob();
  },
};
