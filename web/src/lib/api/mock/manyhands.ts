/** In-memory mock of /v1/manyhands: one study to join, one of yours that is running, one released. */
import type { DataSchema, LabRow, Mine, Results, Row, Study, StudyInput, Submission, You } from "@/components/collab/many-hands/api";
import { readRows } from "@/components/collab/many-hands/data";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
type S = Study & { mine: boolean; labs: LabRow[]; submission?: Submission };

const SCHEMA: DataSchema = { fields: {
  temp_c: { type: "number", required: true, min: 0, max: 100, help: "Temperature at first boil" },
  arm: { type: "enum", required: true, values: ["control", "treated"] },
  note: { type: "string", required: false, max_length: 200 },
} };
let studies: S[] = [];
let n = 0;
const soon = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString();

function terms(title: string, min: number): string {
  return `Many Hands collaboration terms for: ${title}\n1. The proposer is an author. Every lab that returns valid data by the deadline is an author.\n` +
    `5. At least ${min} labs must return data. Results stay blinded until release.\nThis is a shared statement of intent between labs, not legal advice.`;
}
function lab(id: string, name: string, signer: string, status: LabRow["status"]): LabRow {
  return { lab_id: id, lab_name: name, status, signed_at: soon(-3), signer_name: signer, ethics_status: "pending", ethics_ref: "", dropped_reason: "", needs_signer: false };
}
function study(over: Partial<S>): S {
  const title = over.title ?? "";
  return { id: `mh_${++n}`, mine: false, title, summary: "", protocol: "", materials: [], required_methods: [], data_schema: SCHEMA,
    status: "draft", deadline: soon(20), target_labs: 6, min_labs: 2, labs_signed: 0, proposer_name: "Lin H.", ethics_required: false,
    authorship_rule: "alphabetical_by_lab", authorship_terms: "", terms: terms(title, over.min_labs ?? 2), terms_hash: "a".repeat(64),
    protocol_version: 1, protocol_hash: "b".repeat(64), seal_id: "seal_mh", past_deadline: false, cancelled_reason: "",
    disclaimer: "Not legal advice.", you: { role: "visitor" }, labs: [], problems: [], ...over };
}

export function resetManyhands(): void {
  n = 0;
  studies = [
    study({ title: "Does soil moisture shift the boiling point reading?", summary: "A small bench test, run the same way in many labs.",
      protocol: "Heat 10 ml of the sample to boiling. Record the temperature at first boil. Three repeats per arm.", status: "recruiting",
      you: { role: "invited" }, labs: [lab("l_1", "Field Methods Lab", "Kwame A.", "accepted")] }),
    study({ mine: true, title: "Bloom timing under warming, many sites", protocol: "Count open flowers twice a week for six weeks.",
      status: "recruiting", proposer_name: "Ada Okafor", you: { role: "proposer" },
      labs: [lab("l_2", "Alpine Ecology", "Sofia R.", "submitted"), lab("l_3", "Delta Lab", "Kwame A.", "accepted")] }),
    study({ title: "Pipetting error across benches", protocol: "Pipette 100 µl of water ten times and weigh each.", status: "released",
      you: { role: "lab", lab_id: "l_4", lab_name: "Bayesian Methods Reading Group", group_id: "g_bayes", status: "submitted", signer: true,
        in_results: true, ethics_status: "pending" }, labs: [lab("l_4", "Bayesian Methods Reading Group", "Ada Okafor", "submitted")] }),
  ];
  studies[2]!.submission = { submission_id: "sub_1", sha256: "c".repeat(64), seal_id: "seal_2", late: false, rows: [{ temp_c: 99, arm: "control" }], deviations: [] };
}
resetManyhands();

const view = (s: S): Study => {
  const { mine: _m, labs, submission: _s, ...v } = s;
  void _m; void _s;
  const live = labs.filter((l) => l.status !== "dropped");
  const full = s.status === "closed" || live.length >= s.target_labs;
  return { ...v, labs_signed: live.length, release_ready: full && live.length >= s.min_labs && live.every((l) => l.status === "submitted"),
    release_reason: "waiting for labs or the deadline" };
};
const RESULTS: Results = {
  released_at: soon(-1), manuscript_id: null,
  pooled: { labs: 2, rows: 6, late_labs: [], deviations: { "Delta Lab": ["Used a 200 µl tip"] },
    fields: { temp_c: { type: "number", n: 6, mean: 99.4, sd: 0.4, min: 99, max: 100, mean_of_lab_means: 99.4 },
      arm: { type: "enum", n: 6, counts: { control: 3, treated: 3 } } },
    per_lab: { "Bayesian Methods Reading Group": { rows: 3, temp_c_mean: 99.2 }, "Delta Lab": { rows: 3, temp_c_mean: 99.6 } },
    authors: [{ user_id: "u_ada", name: "Ada Okafor", lab: "Bayesian Methods Reading Group", role: "lab" },
      { user_id: "u_kwame", name: "Kwame A.", lab: "Delta Lab", role: "lab" }, { user_id: "u_lin", name: "Lin H.", lab: "", role: "proposer" }],
    acknowledged: [] },
};

function mineOf(): Mine {
  return {
    proposed: studies.filter((s) => s.mine).map((s) => ({ id: s.id, title: s.title, status: s.status, deadline: s.deadline, labs_signed: s.labs.length, target_labs: s.target_labs })),
    labs: studies.filter((s) => s.you.role === "lab").map((s) => ({ study_id: s.id, lab_id: s.you.lab_id!, status: s.you.status!, lab_name: s.you.lab_name!, title: s.title,
      study_status: s.status, deadline: s.deadline, signer: !!s.you.signer })),
    invites: studies.filter((s) => s.you.role === "invited").map((s) => ({ study_id: s.id, why: "You have run boiling point assays", title: s.title, deadline: s.deadline })),
  };
}

const fail = (status: number, error: string): Result => ({ hit: true, status, error });
const ok = (out: unknown): Result => ({ hit: true, out });
/** The server's row checks, reused so mock mode refuses what the API would. */
function rowErrors(s: S, rows: Row[]) {
  const cells = rows.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, typeof v === "boolean" ? (v ? "yes" : "no") : String(v)])));
  return readRows(s.data_schema, cells).errors;
}

export function manyhandsMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Result {
  if (!path.startsWith("/manyhands/")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/manyhands/mine") return ok(mineOf());
  if (path === "/manyhands/studies" && method === "GET") {
    const offset = Number(query.offset ?? 0);
    return ok(studies.filter((s) => s.status === "recruiting" && !s.mine).slice(offset, offset + Number(query.limit ?? 50)).map(view));
  }
  if (path === "/manyhands/studies" && method === "POST") {
    const input = body as StudyInput;
    const made = study({ ...input, mine: true, proposer_name: "Ada Okafor", you: { role: "proposer" }, terms: terms(input.title, input.min_labs), terms_hash: null, protocol_hash: null, seal_id: null });
    studies.push(made);
    return ok(view(made));
  }
  const m = /^\/manyhands\/studies\/([^/]+)(?:\/(.+))?$/.exec(path);
  const s = m && studies.find((x) => x.id === m[1]);
  if (!m || !s) return fail(404, "study not found");
  const tail = m[2] ?? "";
  const myLab = () => s.labs.find((l) => l.lab_id === s.you.lab_id);
  switch (`${method} ${tail}`) {
    case "GET ": return ok(view(s));
    case "PATCH ": Object.assign(s, b); return ok(view(s));
    case "DELETE ": studies = studies.filter((x) => x !== s); return ok(undefined);
    case "POST freeze":
      if (!s.protocol.trim() || !s.deadline) return fail(400, "a protocol, the data fields and a deadline are needed before freezing");
      Object.assign(s, { status: "recruiting", terms_hash: "a".repeat(64), protocol_hash: "b".repeat(64) }); return ok(view(s));
    case "POST close-signups": s.status = "closed"; return ok(view(s));
    case "POST reopen-signups": s.status = "recruiting"; return ok(view(s));
    case "POST retry": s.problems = []; return ok(view(s));
    case "POST cancel": Object.assign(s, { status: "cancelled", cancelled_reason: String(b.reason) }); return ok(view(s));
    case "POST deadline": s.deadline = String(b.deadline); return ok(view(s));
    case "POST release": s.status = "released"; return ok({ status: "released" });
    case "POST recruit": return ok({ invited: [{ user_id: "u_sofia", name: "Sofia R.", why: "works on plant phenology" }] });
    case "POST decline": s.you = { role: "visitor" }; return ok({ status: "declined" });
    case "GET labs": return ok(s.labs);
    case "POST join": {
      const name = String(b.group_id) === "g_bayes" ? "Bayesian Methods Reading Group" : "Your lab";
      const ethics = b.ethics as { status: You["ethics_status"]; reference: string };
      const id = `l_${me}_${s.id}`;
      s.labs = [...s.labs.filter((l) => l.lab_id !== id), lab(id, name, "Ada Okafor", "accepted")];
      s.you = { role: "lab", lab_id: id, lab_name: name, group_id: String(b.group_id), status: "accepted", signer: true, can_withdraw: true,
        ethics_status: ethics.status, ethics_ref: ethics.reference };
      return ok({ lab_id: id });
    }
    case "POST ethics": s.you = { ...s.you, ethics_status: b.status as You["ethics_status"], ethics_ref: String(b.reference) }; return ok({});
    case "POST dropout": {
      const l = myLab();
      if (l) l.status = "dropped";
      s.you = { ...s.you, status: "dropped", can_withdraw: false };
      return ok({ status: "dropped" });
    }
    case "POST submissions/check": {
      const errors = rowErrors(s, b.data as Row[]);
      return ok({ ok: !errors.length, rows: (b.data as Row[]).length, errors });
    }
    case "POST submissions": {
      const l = myLab();
      if (!l || s.you.status !== "accepted") return fail(409, "this lab already submitted (sealed submissions cannot be replaced)");
      s.submission = { submission_id: "sub_new", sha256: "d".repeat(64), seal_id: "seal_new", late: false, rows: b.data as Row[], deviations: b.deviations as string[] };
      l.status = "submitted";
      s.you = { ...s.you, status: "submitted", can_withdraw: false };
      return ok({ submission_id: "sub_new" });
    }
    case "GET submissions/mine": return s.submission ? ok(s.submission) : fail(404, "no submission");
    case "GET results": return s.status === "released" ? ok(RESULTS) : fail(403, "results stay blinded until the deadline or until all labs are in");
    default: return fail(404, "not found");
  }
}
