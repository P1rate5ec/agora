/** In-memory mock of the fine-tuning labs (shapes match services/agora/modules/ftlabs/router.py and views.py). Training is
 * acted out: every look at `/progress` moves a run forward. The seeded projects cover the member's and the lab's side. */
import type { DataSource, Engagement, Lab, TrainingJob } from "../ftlabs";
import { seedEngagements, seedLabs, termsOf } from "./ftlabsSeed";
import { mockAdmin } from "./features";

type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const ok = (out: unknown): Res => ({ hit: true, out });

let labs: Lab[] = seedLabs();
let all: Engagement[] = seedEngagements();
let n = 0;
export function resetFtlabs(): void {
  labs = seedLabs();
  all = seedEngagements();
  n = 0;
}
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_li: "Li Wei", u_mira: "Mira Castell" };
const ME = "Ada Okafor";
const HEX = (i: number) => i.toString(16).padStart(2, "0").repeat(32);

/** The buttons for this state, as views.permissions decides them. */
function permit(e: Engagement): Engagement {
  const { is_member, is_group_admin, is_staff } = e.you_can;
  const live = e.jobs.some((j) => j.status === "queued" || j.status === "running");
  const open = !["handed_over", "declined", "cancelled", "failed"].includes(e.status);
  e.you_can = {
    is_member, is_group_admin, is_staff, plan: is_staff && ["requested", "scoped", "agreed", "trained"].includes(e.status), agree: is_group_admin && e.status === "scoped",
    add_data: is_member && open && e.status !== "accepted", train: is_staff && ["agreed", "trained"].includes(e.status) && !live,
    stop_training: (is_staff || is_group_admin) && live, add_result: e.status === "trained" && e.acceptance.mode === "exam",
    decide: is_group_admin && e.status === "trained", hand_over: is_group_admin && e.status === "accepted", register: is_group_admin && e.status === "handed_over",
    remove_files: is_group_admin && e.status === "handed_over" && !e.files_removed_at, end: open && (is_staff || is_group_admin),
  };
  const passed = (j: TrainingJob) => e.acceptance.mode === "manual" || e.evals.some((v) => v.job_id === j.id && v.passed && v.current && v.status === "confirmed");
  e.ready_to_accept = e.status === "trained" ? e.jobs.filter((j) => j.status === "succeeded" && passed(j)).map((j) => j.id) : [];
  e.as_of = new Date().toISOString();
  return e;
}
function log(e: Engagement, kind: string, note = ""): Engagement {
  e.history.push({ kind, by: ME, note, at: new Date().toISOString() });
  return permit(e);
}
function finish(e: Engagement, j: TrainingJob): void {
  const sha = HEX(0xa0 + ++n);
  Object.assign(j, { status: "succeeded", progress: 100, finished_at: new Date().toISOString(), model_tag: `ftlab-${j.id}-${sha.slice(0, 12)}`,
    result: { metrics: { practice: true, steps: 500, eval_loss_before: 2.9, eval_loss_after: 1.7, improved: true }, weights_sha256: sha, weights_file: "adapter_model.safetensors",
      files: [{ name: "adapter_model.safetensors", size: 412, sha256: sha }] } });
  e.status = "trained";
  log(e, "training_done");
}
const row = (e: Engagement) => ({ id: e.id, lab_id: e.lab_id, lab_name: e.lab_name, group_id: e.group_id, group_name: e.group_name, goal: e.goal, status: e.status,
  created_at: e.created_at, updated_at: e.history.at(-1)?.at ?? e.created_at, as_group: e.you_can.is_member, as_staff: e.you_can.is_staff });
const labOut = (l: Lab) => (mockAdmin() ? l : { ...l, staff: l.staff.map(({ name, title }) => ({ name, title })) });

function labRoute(method: string, path: string, b: Obj): Res {
  if (path === "/ftlabs/labs" && method === "GET") return ok(labs.map(labOut));
  if (path === "/ftlabs/labs") {
    const l: Lab = { id: `lab_${labs.length + 1}`, name: String(b.name), field: String(b.field), capacity: Number(b.capacity), description: String(b.description ?? ""),
      free_places: Number(b.capacity), is_team: false, staff: [] };
    labs.push(l);
    return ok(l);
  }
  const [, id, what, who] = /^\/ftlabs\/labs\/([^/]+)(?:\/(staff|engagements))?(?:\/([^/]+))?$/.exec(path) ?? [];
  const lab = labs.find((l) => l.id === id);
  if (!lab) return err(404, "lab not found");
  if (method === "PATCH") return ok(Object.assign(lab, b));
  if (what === "staff" && method === "DELETE") { lab.staff = lab.staff.filter((s) => s.user_id !== who); return ok({ ok: true }); }
  if (what === "staff") {
    const s = { user_id: String(b.user_id), title: String(b.title), name: NAMES[String(b.user_id)] ?? "A member" };
    lab.staff.push(s);
    return ok({ lab_id: lab.id, ...s });
  }
  const e = structuredClone(seedEngagements()[0]!);
  Object.assign(e, { id: `fe_new_${++n}`, lab_id: lab.id, lab_name: lab.name, goal: String(b.goal), status: "requested", base_model: String(b.base_model ?? ""), terms: null, plan_estimate: null,
    milestones: [], sources: [], history: [], team: [], training_location: b.training_location, created_at: new Date().toISOString() });
  e.you_can.is_staff = false;
  all.unshift(e);
  return ok(log(e, "requested"));
}

function sourceRoute(e: Engagement, sid: string | undefined, act: string | undefined, b: Obj): Res {
  if (!sid) {
    const now = new Date().toISOString();
    const s: DataSource = { id: `ds_new_${++n}`, descriptor: b.descriptor as Record<string, string>, licence: String(b.licence), licence_note: String(b.licence_note ?? ""),
      consent: { by: ME, basis: String(b.consent_basis), at: now }, status: "active", sha256: (b.sha256 as string) ?? null, added_by: ME, file_ready: null, stored_bytes: 0,
      withdrawn_at: null, mine: true };
    e.sources.push(s);
    log(e, "source_added", s.descriptor.name);
    return ok(s);
  }
  const s = e.sources.find((x) => x.id === sid);
  if (!s) return err(404, "data source not found");
  if (act === "file") return err(409, "Practice mode: no data file is needed, and none is stored.");
  Object.assign(s, { status: "active", mine: true, consent: { by: ME, basis: String(b.consent_basis), at: new Date().toISOString() } });
  log(e, "source_confirmed", s.descriptor.name);
  return ok(s);
}

function jobRoute(e: Engagement, jid: string | undefined, act: string | undefined, b: Obj): Res {
  if (!jid) {
    if (!e.sources.some((s) => s.status === "active")) return err(409, "Register at least one data source with permission first.");
    const spec = Object.keys((b.spec as Obj) ?? {}).length ? (b.spec as Obj) : (e.terms?.plan_spec ?? {});
    const j = { ...structuredClone(seedEngagements()[2]!.jobs[0]!), id: `jb_${++n}`, status: "queued", progress: 0, spec, started_at: null, created_at: new Date().toISOString(), queue_position: 1 } as TrainingJob;
    e.jobs.push(j);
    e.status = "training";
    log(e, "training_queued");
    return ok(j);
  }
  const j = e.jobs.find((x) => x.id === jid);
  if (!j) return err(404, "training run not found");
  if (act === "exam-runs") {
    return ok(e.acceptance.mode === "manual" ? [] : [
      { id: "xr_2", model_label: j.model_tag, score: 0.86, exam_version: 2, created_at: new Date().toISOString(), passes: true, why_not: "" },
      { id: "xr_1", model_label: "first try", score: 0.61, exam_version: 2, created_at: e.created_at, passes: false, why_not: "It does not carry this model's tag." },
    ]);
  }
  if (act === "cancel") { Object.assign(j, { status: "cancelled", finished_at: new Date().toISOString(), queue_position: null }); e.status = "agreed"; log(e, "training_stopped"); return ok(j); }
  Object.assign(j, { status: "queued", progress: 0, failure: "", finished_at: null, queue_position: 1, attempts: j.attempts + 1 });
  e.status = "training";
  log(e, "training_queued");
  return ok(j);
}

function engagementRoute(method: string, e: Engagement, rest: string[], b: Obj): Res {
  const [what, id, act] = rest;
  if (!what) return ok(permit(e));
  switch (what) {
    case "progress": {
      const j = e.jobs.find((x) => x.status === "queued" || x.status === "running");
      if (j?.status === "queued") Object.assign(j, { status: "running", queue_position: null, started_at: new Date().toISOString() });
      else if (j && (j.progress = Math.min(100, j.progress + 20)) >= 100) finish(e, j);
      return ok({ status: e.status, jobs: e.jobs.map((x) => ({ id: x.id, status: x.status, progress: x.progress, stopping: x.stopping, queue_position: x.queue_position })) });
    }
    case "exams": return ok([{ id: "ex_1", title: "Prior choice questions", version: 2, questions: 24, last_run_at: e.created_at }]);
    case "scope": {
      const again = !!e.terms;
      Object.assign(e, { base_model: b.base_model, training_location: b.training_location, milestones: b.milestones, price_minor: b.price_minor, currency: b.currency, status: "scoped",
        acceptance: { mode: b.acceptance_mode, exam_id: b.acceptance_exam_id || null, threshold: b.acceptance_threshold }, plan_estimate: b.plan_spec ? { flops: 1e17, gpu_hours: 1.4, wall_hours: 1.4, assumed_utilisation: 0.35 } : null });
      e.terms = { ...termsOf(e, (e.terms?.version ?? 0) + 1), plan_note: String(b.plan_note ?? ""), plan_spec: (b.plan_spec as Obj) ?? {}, proposed_by: ME };
      return ok(log(e, again ? "plan_changed" : "plan_proposed"));
    }
    case "agree":
      if (b.terms_sha256 !== e.terms?.sha256) return err(409, "The plan changed while you were reading it. Look at the new version first.");
      e.status = "agreed"; e.terms!.agreed = true; e.agreed_by = ME;
      return ok(log(e, "agreed"));
    case "end": {
      e.status = e.you_can.is_group_admin ? "cancelled" : e.status === "requested" || e.status === "scoped" ? "declined" : "failed";
      e.end_reason = String(b.note ?? "");
      return ok(log(e, e.status, e.end_reason));
    }
    case "milestones": e.milestones[Number(id)]!.done = act === "done"; return ok(permit(e));
    case "cards": {
      const kind = b.kind as "dataset" | "model";
      const c = { id: `cd_${++n}`, kind, version: e.cards.filter((x) => x.kind === kind).length + 1, content: b.content as Record<string, string>, author: ME, at: new Date().toISOString() };
      e.cards.push(c);
      log(e, `${kind}_card`);
      return ok(c);
    }
    case "sources": return sourceRoute(e, id, act, b);
    case "jobs": return jobRoute(e, id, act, b);
    case "evals":
      if (id) {
        const v = e.evals.find((x) => x.id === id);
        if (!v) return err(404, "result not found");
        Object.assign(v, { status: act === "confirm" ? "confirmed" : "refused", answered_by: ME, answer_note: String(b.note ?? ""), can_answer: false });
        log(e, act === "confirm" ? "exam_passed" : "exam_link_refused");
        return ok(v);
      }
      e.evals.push({ id: `ev_${++n}`, side: e.you_can.is_staff ? "lab" : "group", status: "waiting", answered_by: "", answer_note: "", can_answer: false,
        run_id: String(b.run_id), job_id: String(b.job_id), score: 0.86, passed: true, at: new Date().toISOString(), by: ME, current: true });
      log(e, "exam_linked");
      return ok(e.evals.at(-1));
    case "accept":
      e.accepted = { job_id: String(b.job_id), weights_sha256: String(b.weights_sha256), by: ME, at: new Date().toISOString(), mode: e.acceptance.mode, note: String(b.note ?? "") };
      e.status = "accepted";
      return ok(log(e, e.acceptance.mode === "manual" ? "accepted_manually" : "accepted"));
    case "request-changes": e.status = "agreed"; return ok(log(e, "changes_requested", String(b.note ?? "")));
    case "handover": {
      const last = e.handover.at(-1);
      if (id === "register" && last) { last.registration = "registered"; log(e, "ownership_registered"); return ok(last); }
      e.handover.push({ weights_sha256: e.accepted!.weights_sha256, owners: [{ name: e.group_name, share_bps: 10000 }], ip_title_id: null, job_id: e.accepted!.job_id, registration: "unavailable",
        unlinked_sources: 0, note: String(b.note ?? ""), recorded_by: ME, at: new Date().toISOString() });
      e.status = "handed_over";
      log(e, "handed_over");
      return ok(e.handover.at(-1));
    }
    case "remove-files": e.files_removed_at = new Date().toISOString(); return ok(log(e, "files_removed"));
    default: return method === "GET" ? err(404, "Not found") : { hit: false };
  }
}

export function ftlabsMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/ftlabs/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  if (path === "/ftlabs/options") {
    return ok({ practice: true, locations: ["agora_managed"], base_models: [], licences: ["own-work", "cc-by-4.0", "cc-by-nc-4.0", "cc0", "mit", "apache-2.0", "proprietary-licensed", "other"],
      methods: ["lora", "qlora", "full"], gpus: ["a100-80g", "h100-80g", "l40s"], exam_available: true, payments_available: false, ownership_available: true, upload_available: false });
  }
  if (path === "/ftlabs/estimate") return ok({ flops: 1e17, gpu_hours: 1.4, wall_hours: 1.4, assumed_utilisation: 0.35 });
  if (path.startsWith("/ftlabs/labs")) return labRoute(method, path, b);
  if (path === "/ftlabs/engagements") return ok(all.map(row));
  if (path === "/ftlabs/my-sources") {
    return ok(all.flatMap((e) => e.sources.filter((s) => s.mine).map((s) => ({ id: s.id, name: s.descriptor.name, status: s.status, group_name: e.group_name, engagement_status: e.status }))));
  }
  const w = /^\/ftlabs\/sources\/([^/]+)\/withdraw$/.exec(path);
  if (w) {
    for (const e of all) {
      const s = e.sources.find((x) => x.id === w[1]);
      if (!s) continue;
      Object.assign(s, { status: "withdrawn", withdrawn_at: new Date().toISOString() });
      log(e, "source_withdrawn", s.descriptor.name);
      return ok({ id: s.id, status: s.status });
    }
    return err(404, "data source not found");
  }
  const [, , , eid, ...rest] = path.split("/");
  const e = all.find((x) => x.id === eid);
  return e ? engagementRoute(method, e, rest, b) : err(404, "engagement not found");
}
