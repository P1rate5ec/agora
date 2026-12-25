/** The projects the fine-tuning labs mock starts with: a plan to agree, a model to check, one in training on the lab's side. */
import type { Engagement, Lab, Terms, YouCan } from "../ftlabs";

const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
const SHA = "7c".repeat(32);
const SPEC = { method: "lora" as const, base_model: "Open 7B research model", params_b: 7, train_tokens_m: 1.5, epochs: 3, learning_rate: 0.0002, batch_size: 8, max_seq_len: 1024, gpu: "a100-80g", gpus: 1,
  max_steps: 500, max_hours: 24, lora_rank: 16, lora_alpha: 32 };
const EST = { flops: 1.3e17, gpu_hours: 0.32, wall_hours: 0.32, assumed_utilisation: 0.35 };
const NONE: YouCan = { is_member: true, is_group_admin: true, is_staff: false, plan: false, agree: false, add_data: false, train: false, stop_training: false, add_result: false, decide: false,
  hand_over: false, register: false, remove_files: false, end: false };

export const seedLabs = (): Lab[] => [
  { id: "lab_1", name: "Biology lab", field: "Cell biology", capacity: 3, free_places: 2, is_team: false, description: "Models that read microscopy notes and protocols.",
    staff: [{ name: "Sofía Ramírez", title: "Training lead", user_id: "u_sofia" }] },
  { id: "lab_2", name: "Statistics lab", field: "Applied statistics", capacity: 2, free_places: 0, is_team: true, description: "Models that help choose and check statistical methods.",
    staff: [{ name: "Ada Okafor", title: "Expert", user_id: "u_ada" }, { name: "Lin Haoran", title: "Expert", user_id: "u_lin" }] },
];

export function termsOf(e: Engagement, version: number): Terms {
  return { version, base_model: e.base_model, training_location: e.training_location, plan_note: "", plan_spec: SPEC, milestones: e.milestones, price_minor: e.price_minor, currency: e.currency,
    acceptance: { ...e.acceptance, exam_version: e.acceptance.exam_id ? 2 : null }, sha256: version.toString(16).padStart(2, "0").repeat(32), agreed: false, questions: e.acceptance.exam_id ? 24 : 0, proposed_by: "Sofía Ramírez" };
}

function base(over: Partial<Engagement>): Engagement {
  const e: Engagement = {
    id: "fe_1", lab_id: "lab_1", lab_name: "Biology lab", group_id: "g_bayes", group_name: "Bayesian Methods Reading Group", goal: "", status: "scoped", requested_by: "Ada Okafor", created_at: ago(9),
    base_model: "Open 7B research model", base_model_info: null, training_location: "agora_managed", team: ["Sofía Ramírez"], terms: null, plan_estimate: EST, agreed_by: "",
    milestones: [{ title: "Clean the notes", due: ago(-6).slice(0, 10), done: false }, { title: "First trained model", due: ago(-14).slice(0, 10), done: false }],
    acceptance: { mode: "exam", exam_id: "ex_1", threshold: 0.8 }, price_minor: 0, currency: "USD", deal_id: null, end_reason: "", files_removed_at: null,
    sources: [], cards: [], jobs: [], evals: [], ready_to_accept: [], accepted: null, handover: [], history: [{ kind: "requested", by: "Ada Okafor", note: "", at: ago(9) }], you_can: { ...NONE }, as_of: ago(0), ...over,
  };
  e.terms = { ...termsOf(e, 1), agreed: e.status !== "scoped", plan_note: "Two short passes over your notes, then the exam. We send the model only after it passes." };
  return e;
}
const source = (id: string, name: string, mine: boolean) => ({ id, descriptor: { name, kind: "Text", records: "1,840" }, licence: "own-work", licence_note: "", sha256: SHA, added_by: "Ada Okafor",
  consent: { by: "Ada Okafor", basis: "Everyone in the group agreed at our meeting on the first of the month.", at: ago(6) }, status: "active" as const, file_ready: null, stored_bytes: 0, withdrawn_at: null, mine });
const job = (id: string) => ({ id, attempts: 1, practice: true, stopping: false, queue_position: null, spec: SPEC, estimate: EST, failure: "", source_ids: ["ds_1"], submitted_by: "Sofía Ramírez", created_at: ago(1),
  started_at: ago(0.9), finished_at: null, model_tag: "", result: {}, status: "running" as const, progress: 40 });

export const seedEngagements = (): Engagement[] => [
  base({ goal: "Answer questions about choosing priors, in the style of our weekly notes.", history: [
    { kind: "requested", by: "Ada Okafor", note: "", at: ago(9) }, { kind: "plan_proposed", by: "Sofía Ramírez", note: "", at: ago(2) }], you_can: { ...NONE, agree: true, add_data: true, end: true } }),
  base({ id: "fe_2", goal: "Summarise plankton survey logs into one clear paragraph.", status: "trained", agreed_by: "Ada Okafor", sources: [source("ds_1", "Survey logs 2024", true)],
    jobs: [{ ...job("jb_a"), status: "succeeded", progress: 100, finished_at: ago(0.5), model_tag: "ftlab-jb_a-7c7c7c7c7c7c", result: { weights_sha256: SHA, weights_file: "adapter_model.safetensors",
      metrics: { practice: true, steps: 500, eval_loss_before: 2.9, eval_loss_after: 1.7, improved: true }, files: [{ name: "adapter_model.safetensors", size: 412, sha256: SHA }] } }],
    history: [{ kind: "requested", by: "Ada Okafor", note: "", at: ago(9) }, { kind: "plan_proposed", by: "Sofía Ramírez", note: "", at: ago(8) }, { kind: "agreed", by: "Ada Okafor", note: "", at: ago(7) },
      { kind: "source_added", by: "Ada Okafor", note: "Survey logs 2024", at: ago(6) }, { kind: "training_queued", by: "Sofía Ramírez", note: "", at: ago(1) }, { kind: "training_done", by: "", note: "", at: ago(0.5) }],
    you_can: { ...NONE, add_data: true, add_result: true, decide: true, end: true } }),
  base({ id: "fe_3", lab_id: "lab_2", lab_name: "Statistics lab", group_id: "g_plankton", group_name: "Plankton watchers", goal: "Flag counts in our tables that look like typing errors.", status: "training",
    requested_by: "Mira Castell", agreed_by: "Mira Castell", team: ["Ada Okafor"], sources: [{ ...source("ds_2", "Count tables", false), added_by: "Mira Castell", consent: { by: "Mira Castell", basis: "We counted these ourselves.", at: ago(4) } }],
    jobs: [job("jb_b")], you_can: { ...NONE, is_member: false, is_group_admin: false, is_staff: true, stop_training: true, end: true } }),
  base({ id: "fe_4", lab_id: "lab_2", lab_name: "Statistics lab", group_id: "g_plankton", group_name: "Plankton watchers", goal: "Explain our sampling design to new volunteers.", status: "requested", requested_by: "Mira Castell",
    team: [], plan_estimate: null, base_model: "", milestones: [], you_can: { ...NONE, is_member: false, is_group_admin: false, is_staff: true, plan: true, end: true } }),
].map((e) => (e.status === "requested" ? { ...e, terms: null } : e));
