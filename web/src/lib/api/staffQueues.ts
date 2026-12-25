// Staff queues of the feature modules. Each belongs to a module that may be switched off (the server then answers 404
// and GET /v1/features does not list it), so screens ask for a queue only when its module is enabled.
import type { Lab } from "./ftlabs";
import { http } from "./http";

const e = encodeURIComponent;
export interface StaffOrg { slug: string; name: string; kind: string; tagline: string; website: string; plan: string; verified: boolean; status: string; created_by: string; created_at: string | null }
export interface PlanRequest { id: string; slug: string; name: string; current_plan: string; plan: string; cycle: string; requested_by: string; created_at: string | null }
export interface FavorItem { id: string; user_id: string; kind: string; category: string; title: string; description: string; hours: number; region: string; review_reasons: string[] | null }
export interface FolkloreStatement { id: string; scope_kind: string; scope_name: string; text: string; status: string; reports: number; reasons: string[] }
export interface StaffDesk { id: string; slug: string; title: string; authors: unknown[]; doi: string | null; arxiv_id: string | null; owner_id: string; status: string; verified: boolean; report_count: number; takedown_reason: string }
export interface DeskReportedQuestion { id: string; desk_id: string; desk_title: string; text: string; answer: string; report_count: number }
export interface ProamRequest { id: string; title: string; kind: string; specs: string; safety_notes: string | null; requester_id: string; review_reasons: string[] | null; region: string; required_equipment: string[]; required_skills?: string[]; data_format?: { fields: Record<string, { unit?: string; values?: string[] }> } }
export interface PoolRequest { contribution_id: string; group_id: string; group_name: string; user_id: string; period: string; amount_minor: number; currency?: string; plan_name?: string; requested_by: string | null; requested_at: string | null; pool_balance_minor: number }
type LedgerNote = { wallet_id: string; owner_kind: string; currency: string; balance_minor: number };
export interface LedgerCheck { ok: boolean; problems: Record<string, string[]>; currency_totals: Record<string, number>; notes: Record<string, LedgerNote[]> }
export interface PaymentWebhook { id: string; provider: string; kind: string; raw_type: string; checkout_id: string | null; amount_minor: number | null; currency: string | null; status: string; attempts: number; last_error: string | null; received_at: string; detail?: string; /** Only for a refund that did not arrive: what can be done with the money. */ choices?: RefundChoice[] }
export type RefundChoice = "retry" | "paid_by_hand" | "dismiss";
export interface StaffJournal { id: string; name: string; field: string; issn: string; status: string; activation_problems: string[]; board: { user_id: string; role: string }[] }
/** `problem`: why the model cannot answer right now, in plain words ("" when it can). */
export interface VerdictModel { id: string; label: string; vendor: string; zero_retention: boolean; active: boolean; provider?: string; has_key?: boolean; problem?: string }
export interface VerdictCollection { id: string; field: string; status: "queued" | "done" | "failed"; answers: number; note: string; created_at: string }
export interface VerdictModels { models: VerdictModel[]; fields: { field: string; active_questions: number }[]; collections?: VerdictCollection[] }
export interface NewVerdictModel { label: string; vendor: string; provider: string; zero_retention: boolean; vendor_domains?: string[]; api_style?: "openai" | "anthropic"; base_url?: string; model_name?: string; api_key?: string }
export interface ReportedSurvey { id: string; title: string; description: string; status: string; reports: number; questions: unknown[]; sponsored: boolean; /** "open": the bank is checking the payment; "lost": it gave the money back. */ payment_hold?: string }
export interface ReportedTickle { target: "tickle" | "proposal" | "canon" | "evidence"; target_id: string; reports: number; reason: string; text: string; visibility: "public" | "private"; author_id: string; created_at: string }
export interface ReportedRecord { id: string; topic: string; reports: number; words: string[] }
export interface SkillVersion { version_id: string; name: string; version: string; description: string; installs: number; status: string }
export interface OperatorTask { id: string; workspace_id: string; action: string; details: Record<string, unknown> }
/** A server that may need a person: ids and states only. */
export interface WorkspaceCare { id: string; group_id: string; provider: string; state: string; since: string; nobody_left: boolean }
export type BudgetScope = "owner" | "group" | "system" | "global";
export interface AiBudget { daily_tokens: number; monthly_tokens: number; daily_usd: number; monthly_usd: number }
export interface BudgetView { budget: AiBudget; used: Record<"day" | "month", { tokens: number; usd: number }> }

export const staffQueues = {
  orgs: (show: "unverified" | "suspended" | "all") => http.get<StaffOrg[]>("/business/admin/orgs", { show }),
  setOrg: (slug: string, change: { verified?: boolean; status?: "active" | "suspended" }, reason: string) => http.post<unknown>(`/business/admin/orgs/${e(slug)}/status`, { ...change, reason }),
  planRequests: () => http.get<PlanRequest[]>("/business/admin/plan-requests"),
  setPlan: (slug: string, plan: string, cycle: string, reason: string) => http.post<unknown>(`/business/admin/orgs/${e(slug)}/plan`, { plan, cycle, reason }),
  rejectPlan: (requestId: string, reason: string) => http.post<unknown>(`/business/admin/plan-requests/${e(requestId)}/reject`, { reason }),
  reportedTickles: () => http.get<ReportedTickle[]>("/tickles/moderation/queue"),
  moderateTickle: (target: string, target_id: string, action: "keep" | "remove", reason: string) => http.post<unknown>(`/tickles/moderation/${action}`, { target, target_id, reason }),
  reportedRecords: () => http.get<ReportedRecord[]>("/settleit/moderation/reported"),
  moderateRecord: (id: string, action: "keep" | "take_down", reason: string) => http.post<unknown>(`/settleit/moderation/${e(id)}`, { action, reason }),
  favors: () => http.get<FavorItem[]>("/favorloops/review"),
  reviewFavor: (id: string, approve: boolean) => http.post<unknown>(`/favorloops/review/${e(id)}`, { approve }),
  folklore: (status: "hidden" | "taken_down") => http.get<FolkloreStatement[]>("/folklore/admin/statements", { status }),
  moderateFolklore: (id: string, action: "takedown" | "restore") => http.post<unknown>(`/folklore/admin/statements/${e(id)}`, { action }),
  desks: (show: "unverified" | "reported" | "taken_down") => http.get<StaffDesk[]>("/frontdesk/staff/desks", { show }),
  deskQuestions: () => http.get<DeskReportedQuestion[]>("/frontdesk/staff/questions"),
  verifyDesk: (id: string) => http.post<unknown>(`/frontdesk/desks/${e(id)}/verify`),
  takeDownDesk: (id: string, reason: string) => http.post<unknown>(`/frontdesk/desks/${e(id)}/takedown`, { reason }),
  restoreDesk: (id: string) => http.post<unknown>(`/frontdesk/desks/${e(id)}/restore`),
  hideDeskQuestion: (deskId: string, id: string) => http.post<unknown>(`/frontdesk/desks/${e(deskId)}/questions/${e(id)}/hide`),
  proam: () => http.get<ProamRequest[]>("/proam/review-queue"),
  reviewProam: (id: string, accept: boolean, note: string) => http.post<unknown>(`/proam/review-queue/${e(id)}`, { accept, note }),
  webhooks: (status: "dead" | "held") => http.get<PaymentWebhook[]>("/payments/admin/webhooks", { status }),
  retryWebhook: (id: string) => http.post<PaymentWebhook>(`/payments/admin/webhooks/${e(id)}/retry`),
  resolveWebhook: (id: string, action: "credit_reported" | RefundChoice, note: string) => http.post<PaymentWebhook>(`/payments/admin/webhooks/${e(id)}/resolve`, { action, note }),
  poolRequests: () => http.get<PoolRequest[]>("/payments/admin/pool-requests"),
  decidePool: (id: string, approve: boolean, note: string) => http.post<unknown>(`/payments/admin/pool-requests/${e(id)}/decide`, { approve, note }),
  ledgerCheck: () => http.get<LedgerCheck>("/payments/admin/ledger-check"),
  journals: () => http.get<StaffJournal[]>("/publishing/admin/journals"),
  createJournal: (name: string, field: string) => http.post<StaffJournal>("/publishing/journals", { name, field }),
  addBoard: (id: string, user_id: string, role: string) => http.post<StaffJournal>(`/publishing/journals/${e(id)}/board`, { user_id, role }),
  activateJournal: (id: string, issn: string) => http.post<StaffJournal>(`/publishing/journals/${e(id)}/activate`, issn ? { issn } : {}),
  verdictModels: () => http.get<VerdictModels>("/fieldverdict/admin/models"),
  addVerdictModel: (m: NewVerdictModel) => http.post<unknown>("/fieldverdict/admin/models", m),
  changeVerdictModel: (id: string, change: { active?: boolean; zero_retention?: boolean }) => http.patch<VerdictModel>(`/fieldverdict/admin/models/${e(id)}`, change),
  collectVerdicts: (field: string) => http.post<{ answers_created: number; queued?: number; problems?: string[] }>(`/fieldverdict/admin/fields/${e(field)}/collect`),
  rotateVerdicts: () => http.post<{ retired: number }>("/fieldverdict/admin/rotate"),
  reportedSurveys: () => http.get<ReportedSurvey[]>("/surveys/moderation/queue"),
  moderateSurvey: (id: string, action: "restore" | "remove", note: string) => http.post<unknown>(`/surveys/${e(id)}/moderate`, { action, note }),
  skills: () => http.get<SkillVersion[]>("/signedskills/skills"),
  revokeSkill: (versionId: string, reason: string) => http.post<unknown>(`/signedskills/versions/${e(versionId)}/revoke`, { reason }),
  operatorTasks: async () => (await http.get<{ tasks: OperatorTask[] }>("/workspaces/admin/operator-tasks")).tasks,
  completeTask: (id: string, r: { status: string; main_ip?: string; instance_ref?: string; sealed_credentials?: string }) => http.post<unknown>(`/workspaces/admin/operator-tasks/${e(id)}/complete`, r),
  workspacesNeedingCare: async () => (await http.get<{ workspaces: WorkspaceCare[] }>("/workspaces/admin/attention")).workspaces,
  endWorkspace: (id: string, reason: string) => http.post<unknown>(`/workspaces/admin/workspaces/${e(id)}/end`, { reason }),
  poolGrant: (workspace_id: string, amount_minor: number, reason: string) => http.post<{ ok: boolean }>("/workspaces/pool/grant", { workspace_id, amount_minor, reason }),
  labs: () => http.get<Lab[]>("/ftlabs/labs"),
  createLab: (l: { name: string; field: string; capacity: number; description: string }) => http.post<Lab>("/ftlabs/labs", l),
  updateLab: (labId: string, l: { capacity: number; description: string }) => http.patch<Lab>(`/ftlabs/labs/${e(labId)}`, l),
  addLabStaff: (labId: string, user_id: string, title: string) => http.post<unknown>(`/ftlabs/labs/${e(labId)}/staff`, { user_id, title }),
  removeLabStaff: (labId: string, user_id: string) => http.del<unknown>(`/ftlabs/labs/${e(labId)}/staff/${e(user_id)}`),
  budget: (scope: BudgetScope, id: string) => http.get<BudgetView>(`/agents/budgets/${scope}/${e(id)}`),
  setBudget: (scope: BudgetScope, id: string, b: Partial<AiBudget>) => http.put<AiBudget>(`/agents/budgets/${scope}/${e(id)}`, b),
};

/** Scheduled jobs staff can start by hand (each also runs on its own in the worker). All are safe to run twice. */
export const STAFF_JOBS: { module: string; path: string; label: string; does: string; role: "admin" | "moderator" }[] = [
  { module: "anomaly", path: "/anomaly/jobs/find-matches", label: "Anomaly Drawer: find matches", does: "Looks for entries that describe the same odd result and proposes matches.", role: "admin" },
  { module: "coldread", path: "/coldread/maintenance", label: "Cold reads: maintenance", does: "Expires reading invitations nobody took up and invites new readers.", role: "admin" },
  { module: "favorloops", path: "/favorloops/run", label: "Favor loops: find loops", does: "Looks for closed loops among open offers and needs and invites the people in them.", role: "admin" },
  { module: "folklore", path: "/folklore/admin/maintenance", label: "Folklore: re-check entries", does: "Recounts confirmations and asks reviewers again about old entries.", role: "moderator" },
  { module: "paperrooms", path: "/paperrooms/clubs/run-due", label: "Paper rooms: schedule clubs", does: "Schedules the next meeting of every reading club that is due.", role: "admin" },
  { module: "raceradar", path: "/raceradar/admin/run-daily", label: "Race radar: daily run", does: "Checks for new preprints and overlapping topics and tells the groups concerned.", role: "admin" },
  { module: "workspaces", path: "/workspaces/admin/tick", label: "Workspaces: advance", does: "Moves every workspace to its next due step. This can start or stop paid servers that are due.", role: "admin" },
  { module: "workspaces", path: "/workspaces/mesh/policy/sync", label: "Workspaces: network rules", does: "Sends the current access rules to the private network.", role: "admin" },
];
export const runStaffJob = (path: string) => http.post<unknown>(path);

export { QUEUE_MODULES, type QueueModule } from "@/lib/staffModules";
