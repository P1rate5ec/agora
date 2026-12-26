/** In-memory mock of /v1/secondopinion (free answers only), enough to walk every screen. */
type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

let rows: Obj[] = [];
let expert: Obj | null = null;
let n = 0;

const ago = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();
const ahead = (h: number) => new Date(Date.now() + h * 3600_000).toISOString();
const base = (over: Obj): Obj => ({ id: `so_${++n}`, role: "requester", state: "experts", actions: ["cancel"], question: "",
  confidential: true, created_at: ago(1), step_deadline: ahead(23), review_until: null, answered_at: null, accepted: null,
  accepted_by: null, helpful: null, claimed_step: null, candidates_asked: 3, ended_why: null, answer: null, ...over });

export function resetSecondOpinion(): void {
  n = 0;
  expert = null;
  rows = [
    base({ question: "Why does my CRISPR knockout in HEK293 cells show no phenotype after puromycin selection?",
      state: "answered", actions: ["accept", "helpful", "report"], created_at: ago(30), answered_at: ago(2), review_until: ahead(70), step_deadline: null, claimed_step: "experts",
      answer: { text: "Check editing efficiency in the selected pool first (T7E1 or sequencing). Puromycin selects for the plasmid, not for the edit, so a mixed pool can easily hide the phenotype.",
        withheld: null, confidence: 0.8, references: ["doi:10.1038/nprot.2013.143"], answered_at: ago(2), step: "experts",
        responder: { user_id: "u_lin", display_name: "Lin Huang", verified: true, fields: ["CRISPR genome editing"],
          evidence: { relevant_works: 4, titles: ["CRISPR knockout screens in HEK293 cells"] } } } }),
    base({ question: "Is a mixed model right for repeated measures with uneven time points?", state: "expired", actions: [], ended_why: "no_one_available", created_at: ago(50), step_deadline: null }),
    base({ id: "so_ask", role: "candidate", state: "team", step: "team", actions: ["claim", "decline", "report"], your_status: "notified",
      question: null, teaser: "A teammate has a confidential question.", requires_confidentiality: true, step_deadline: ahead(0.4) }),
    base({ id: "so_gone", role: "helper", state: "cancelled", actions: ["report"], question: null, created_at: ago(26), step_deadline: null,
      closed_note: "The person who asked cancelled this question, so it is no longer shown." }),
  ];
}
resetSecondOpinion();

export function secondOpinionMock(method: string, path: string, body: unknown): Result {
  if (!path.startsWith("/secondopinion")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  if (path === "/secondopinion/config") return ok({ paid: false, review_hours: 72, claim_minutes: 120 });
  if (method === "POST" && path === "/secondopinion/escalations") {
    const row = base({ question: b.question, confidential: b.confidential !== false, state: "team", created_at: new Date().toISOString(), step_deadline: ahead(0.5) });
    rows.unshift(row);
    return ok(row);
  }
  if (path === "/secondopinion/escalations/mine") return ok(rows.filter((r) => r.role === "requester"));
  if (path === "/secondopinion/inbox") return ok(rows.filter((r) => r.role !== "requester"));
  if (path === "/secondopinion/expert") {
    if (method === "PUT") {
      const fields = (b.fields as string[]) ?? [];
      expert = { ...b, taken_this_week: 0, verified: true, quality: { answers: 0, acceptance_rate: null, avg_response_minutes: null },
        evidence: { n_works: 6, fields: Object.fromEntries(fields.map((f, i) => [f, { n: i ? 0 : 3, titles: [] }])) } };
      return ok(expert);
    }
    if (method === "DELETE") { expert = null; return ok(undefined); }
    return expert ? ok(expert) : err(404, "not registered as an expert");
  }
  const m = /^\/secondopinion\/escalations\/([^/]+)(?:\/(.+))?$/.exec(path);
  const row = m && rows.find((r) => r.id === decodeURIComponent(m[1]!));
  if (!m || !row) return err(404, "escalation not found");
  const act = m[2] ?? "";
  if (!act) return ok(row);
  if (act === "audit") return ok([{ action: "escalated", actor_is_you: row.role === "requester", at: row.created_at },
    { action: "step_experts", actor_is_you: false, at: row.created_at }]);
  if (act !== "report" && !(row.actions as string[]).includes(act === "approve-spend" ? "approve_spend" : act)) return err(409, "this question is no longer open");
  if (act === "claim") {
    if (row.confidential && !b.agree_confidentiality) return err(400, "agree to confidentiality to claim this question");
    Object.assign(row, { role: "helper", state: "claimed", actions: ["answer", "release", "report"], step_deadline: ahead(2),
      question: "Our confocal drifts in z over long time lapses. What would you check first?" });
  } else if (act === "decline" || act === "release") {
    rows = rows.filter((r) => r !== row);
  } else if (act === "answer") {
    Object.assign(row, { state: "answered", actions: ["report"], step_deadline: null, answered_at: new Date().toISOString(),
      answer: { text: b.text, withheld: null, confidence: b.confidence ?? null, references: b.references ?? [], answered_at: new Date().toISOString(), step: "team", responder: { user_id: "u_ada", display_name: "You" } } });
  } else if (act === "accept") {
    Object.assign(row, { state: b.accepted ? "accepted" : "rejected", accepted: b.accepted, accepted_by: "requester", actions: ["helpful", "report"], review_until: null });
  } else if (act === "helpful") {
    Object.assign(row, { helpful: b.helpful, actions: (row.actions as string[]).filter((a) => a !== "helpful") });
  } else if (act === "cancel") {
    Object.assign(row, { state: "cancelled", actions: [], step_deadline: null });
  }
  return ok(row);
}
