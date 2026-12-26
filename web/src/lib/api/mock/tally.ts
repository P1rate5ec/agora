/** In-memory mock of /v1/tally ("Has Anyone Tried This?"), following the module's rules: tallies are snapshots that do
 * not move while you look, one decision per group, wording warnings. */
type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
interface Row extends Obj { id: string; group_id: string; status: string; open: boolean; can_decide: boolean; ai_draft: string | null; question: string }

const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
const date = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);
let n = 0;
let questions: Obj[] = [];
let inbox: Row[] = [];
let notes: Obj[] = [];
let settings: Record<string, Obj> = {};
const GROUPS = [{ group_id: "g_bayes", name: "Bayesian Methods Reading Group", is_admin: true, ai_reads: true },
  { group_id: "g_plankton", name: "Plankton Modelling", is_admin: false, ai_reads: false }];

const question = (over: Obj): Obj => ({ id: `tq_${++n}`, tags: [], k: 3, status: "open", state: "waiting", released: false,
  message: "The tally is shown once at least 3 groups have responded, checked once a day.", created_at: ago(1), ends_on: date(29), updated_on: null, ...over });
const row = (over: Obj): Row => ({ id: `td_${++n}`, group_id: "g_bayes", question: "", tags: [], k: 3, status: "pending", open: true, can_decide: true,
  received_on: date(-1), ends_on: date(26), ai_draft: null, ai_label: null, ...over }) as Row;
const note = (over: Obj): Obj => ({ id: `tn_${++n}`, group_id: "g_bayes", text: "", author_name: "Ada Okafor", ai_ok: true, mine: true, can_edit: true, can_delete: true,
  created_at: ago(3), updated_at: ago(3), ...over });

export function resetTally(): void {
  n = 0;
  questions = [
    question({ text: "Has anyone tried running NUTS with a non-centred parameterisation on more than 10,000 groups?", tags: ["MCMC", "hierarchical models"], state: "released", released: true, created_at: ago(9),
      ends_on: date(21), updated_on: date(-1), message: "The tally changes at most once a day, and only after at least 3 more groups have answered.",
      responded: 7, tried: 5, not_tried: 1, just_counted: 1, outcomes: { worked: 1, could_not_reproduce: 3, mixed: 1 },
      notes: ["Divergences went away only after rescaling the predictors.", "Memory was the limit, not speed."], summary: "5 tried, 3 couldn't reproduce it, 1 got it to work, 1 had mixed results" }),
    question({ text: "Has anyone tried staining frozen kelp sections at 4 °C overnight?", tags: ["kelp"] }),
    question({ text: "Has anyone tried fitting a zero-inflated model to daily copepod counts?", status: "closed", state: "no_tally", created_at: ago(44), ends_on: date(-14),
      message: "This question has ended. Too few groups answered to show a tally." }),
  ];
  inbox = [
    row({ question: "Has anyone tried variational inference for spatial models with more than a million points?", tags: ["variational inference"] }),
    row({ question: "Has anyone tried simulation-based calibration on models with discrete parameters?", received_on: date(-3) }),
    row({ question: "Has anyone tried expectation propagation for survival models?", status: "counted", can_decide: false, received_on: date(-8) }),
  ];
  notes = [note({ text: "Variational inference on the reef data: fast, but the intervals were far too narrow. Went back to MCMC." }),
    note({ text: "Tried INLA for the same data, worked.", author_name: "Lin Haugen", mine: false, can_edit: false, created_at: ago(12) })];
  settings = { g_bayes: { opted_out: false, topics: ["Bayesian inference", "MCMC"], topics_only: false }, g_plankton: { opted_out: false, topics: ["plankton"], topics_only: false } };
}
resetTally();

const warn = (text: string) => (/\b[A-Z][a-z]+,? \(?(19|20)\d\d\b|et al/.test(text)
  ? [{ code: "paper", message: "This seems to name a paper. Describe the method, material or conditions instead, for example “this antibody at 1:1000 on frozen tissue”." }] : []);

export function tallyMock(method: string, path: string, body: unknown, _me: string, query: Record<string, unknown> = {}): Result {
  if (!path.startsWith("/tally/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  const page = (rows: unknown[]) => { const o = Number(query.offset ?? 0); return ok(rows.slice(o, o + Number(query.limit ?? 50))); };
  const [, , kind, id = "", action] = path.split("/").map(decodeURIComponent);
  const is = (m: string, k: string, a?: string) => method === m && kind === k && action === a;

  if (is("POST", "questions") && id === "check-wording") return ok({ warnings: warn(String(b.text)) });
  if (is("POST", "questions") && !id) {
    if (b.replaces) questions = questions.filter((q) => q.id !== b.replaces);
    const q = question({ text: b.text, tags: b.tags ?? [], k: b.k ?? 3, created_at: ago(0), ends_on: date(30),
      message: `The tally is shown once at least ${String(b.k ?? 3)} groups have responded, checked once a day.` });
    questions.unshift(q);
    return ok(q);
  }
  if (is("GET", "questions") && !id) return page(questions);
  if (kind === "questions") {
    const q = questions.find((x) => x.id === id);
    if (!q) return err(404, "question not found");
    if (is("GET", "questions")) return ok(q);
    if (is("DELETE", "questions")) { questions = questions.filter((x) => x !== q); return ok({ deleted: true }); }
    if (is("POST", "questions", "close")) {
      Object.assign(q, { status: "closed", state: "closing", ends_on: date(0) });
      if (!q.released) q.message = "No more answers are taken. If enough groups answered, the tally appears within a day.";
      return ok(q);
    }
  }
  if (is("GET", "groups") && !id) {
    return ok(GROUPS.map((g) => ({ ...g, opted_out: settings[g.group_id]!.opted_out, waiting: inbox.filter((i) => i.group_id === g.group_id && i.status === "pending").length })));
  }
  if (kind === "groups") {
    const g = GROUPS.find((x) => x.group_id === id);
    if (!g) return err(403, "not a member of this group");
    if (is("GET", "groups", "inbox")) return page(inbox.filter((i) => i.group_id === id).sort((x, y) => Number(y.status === "pending") - Number(x.status === "pending")));
    if (action === "settings") {
      if (method === "PUT") {
        Object.assign(settings[id]!, b);
        if (b.opted_out) inbox = inbox.filter((i) => i.group_id !== id || !i.can_decide);
      }
      return ok({ group_id: id, ...settings[id], can_edit: g.is_admin, ai_reads: g.ai_reads });
    }
    if (is("GET", "groups", "notes")) return page(notes.filter((x) => x.group_id === id));
    if (is("POST", "groups", "notes")) {
      const x = note({ group_id: id, text: b.text, ai_ok: b.ai_ok, created_at: ago(0) });
      notes.unshift(x);
      return ok(x);
    }
  }
  if (kind === "notes") {
    const x = notes.find((y) => y.id === id);
    if (!x) return err(404, "note not found");
    if (method === "PUT") return ok(Object.assign(x, b));
    if (method === "DELETE") { notes = notes.filter((y) => y !== x); return ok({ deleted: true }); }
  }
  if (kind === "inbox") {
    const d = inbox.find((x) => x.id === id);
    if (!d) return err(404, "inbox item not found");
    if (action === "check-wording") return ok({ warnings: warn(String(b.text)) });
    if (action === "report") return ok({ reported: true });
    if (action === "draft") {
      const found = d.question.includes("variational inference");
      if (found) Object.assign(d, { ai_draft: "Your notes say you tried variational inference on the reef data. It was fast, but the intervals were too narrow, so you went back to MCMC.", ai_label: "Draft by your group's AI" });
      return ok({ ...d, draft_state: found ? "ready" : "no_notes",
        draft_message: found ? "Written by AI from your group's notes." : "No draft: none of the notes your group lets AI read looks close to this question." });
    }
    if (action === "respond") {
      if (!d.can_decide) return err(409, "your group already decided on this question");
      const silent = b.choice === "silent";
      return ok(Object.assign(d, { status: silent ? "silent" : b.choice === "count" ? "counted" : "answered", can_decide: silent, ai_draft: silent ? d.ai_draft : null }));
    }
  }
  return err(404, `Mock: no route for ${method} ${path}`);
}
