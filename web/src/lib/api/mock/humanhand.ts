/** Mock of services/agora/modules/humanhand/router.py: one draft waiting for me and one sealed record. */
import sample from "@/lib/humanhand/sample.json";

type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
interface Entry extends Obj { id: string; name: string; state: string; is_me: boolean }
interface Rec extends Obj { id: string; title: string; status: string; version: number; human_contributions: Entry[]; ai_involvement: Obj[] }

const CATEGORIES: Record<string, string> = {
  conception: "Conception of the problem or idea", experimental_design: "Experimental or study design", key_decision: "Key decision",
  ai_output_selection: "Selection or rejection of AI outputs", interpretation: "Interpretation of results",
  writing_editing: "Writing and editing", correction: "Correction of an AI agent",
};
const STATEMENT = "Evidence only.";
let records: Rec[] = [];
let n = 0;

const entry = (over: Obj): Entry => ({ id: `hhe_${++n}`, category: "conception", category_label: CATEGORIES.conception, name: "Ada Okafor", happened_at: "2026-11-01",
  summary: "", evidence: [], state: "confirmed", dispute_note: "", is_me: true, added_by_me: true, ...over } as Entry);
const record = (over: Obj): Rec => ({ id: `hh_${++n}`, title: "", item: null, group_id: null, group_name: null, created_by_name: "You", status: "draft",
  sealed_at: null, record_sha256: null, has_seal: false, version: 1, previous_id: null, newer_id: null, can_edit: true, is_creator: true, can_delete: true, left_out: 0,
  can_import_ai: false, human_contributions: [], ai_involvement: [], statement: STATEMENT, ...over } as Rec);

export function resetHumanhand(): void {
  n = 0;
  records = [
    record({ title: "Plankton bloom forecast", created_by_name: "Lin H.", is_creator: false, can_delete: false, human_contributions: [
      entry({ state: "waiting", added_by_me: false, category: "key_decision", category_label: CATEGORIES.key_decision, summary: "Chose which buoy data to leave out." })],
      ai_involvement: [{ id: "hha_1", agent_or_model: "Group assistant", tasks: ["literature search"], source: "declared" }] }),
    record({ title: "Plankton study", status: "sealed", sealed_at: "2026-11-30T10:00:00+00:00", record_sha256: sample.content_sha256,
      human_contributions: [entry({ summary: "Posed the question." })] }),
  ];
}
resetHumanhand();

const view = (r: Rec): Obj => {
  const blockers = r.status === "sealed" ? [] : !r.human_contributions.length ? ["Add at least one human contribution."]
    : r.human_contributions.filter((c) => c.state !== "confirmed").map((c) => (c.state === "disputed" ? `${c.name} disputes an entry. Remove or replace it.` : `${c.name} has not confirmed their part yet.`));
  return { ...r, blockers };
};

export function humanhandMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/humanhand/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out: unknown): Res => ({ hit: true, out });
  const missing: Res = { hit: true, status: 404, error: "record not found" };
  const [, , a, id, c, d, e] = path.split("/");
  if (a === "categories") return ok({ categories: CATEGORIES, statement: STATEMENT });
  if (a === "pickables") return ok({ groups: [{ id: "g_mock", name: "Ocean lab", members: [{ id: "u_lin", name: "Lin H." }] }], connections: [{ id: "u_lin", name: "Lin H." }],
    titles: [{ id: "t_mock", title: "Buoy dataset" }], seals: [{ id: "s_mock", kind: "vault entry", sealed_at: "2026-11-02T09:00:00Z" }] });
  if (a === "verify" && id === "key") return ok({ algorithm: "ed25519", public_key: sample.signature.public_key });
  if (a === "verify") {
    const known = b.content_sha256 === sample.content_sha256;
    return ok({ known, signature_ok: known && b.signature === sample.signature.signature, superseded: false, sealed_at: known ? "2026-11-30T10:00:00+00:00" : null,
      public_key: known ? sample.signature.public_key : null, has_timestamp: false, timestamp: null });
  }
  if (a === "entries") {
    const r = records.find((x) => x.human_contributions.some((h) => h.id === id));
    const h = r?.human_contributions.find((x) => x.id === id);
    if (!r || !h) return missing;
    h.state = c === "confirm" ? "confirmed" : "disputed";
    h.dispute_note = c === "dispute" ? b.reason : "";
    return ok(h);
  }
  if (!id) {
    if (method === "GET") return ok({ records: records.map(view), statement: STATEMENT });
    const r = record({ title: b.title, group_id: b.group_id ?? null, group_name: b.group_id ? "Ocean lab" : null });
    records = [r, ...records];
    return ok(view(r));
  }
  const r = records.find((x) => x.id === id);
  if (!r) return missing;
  if (!c) {
    if (method === "DELETE") { records = records.filter((x) => x !== r); return ok({ deleted: true }); }
    return ok(view(r));
  }
  if (c === "entries") {
    if (method === "DELETE") { r.human_contributions = r.human_contributions.filter((h) => h.id !== d); return ok({ removed: true }); }
    const other = typeof b.user_id === "string";
    const h = entry({ ...b, name: other ? "Lin H." : "Ada Okafor", is_me: !other, state: other ? "waiting" : "confirmed", category_label: CATEGORIES[String(b.category)] });
    r.human_contributions.push(h);
    return ok(h);
  }
  if (c === "ai-uses") {
    if (d === "import") return ok({ imported: [] });
    if (method === "DELETE") { r.ai_involvement = r.ai_involvement.filter((x) => x.id !== d); return ok({ removed: true }); }
    const use = { id: `hha_${++n + 1}`, source: "declared", ...b };
    r.ai_involvement.push(use);
    return ok(use);
  }
  if (c === "seal") { Object.assign(r, { status: "sealed", sealed_at: new Date().toISOString(), record_sha256: sample.content_sha256 }); return ok(view(r)); }
  if (c === "amend") {
    const next = record({ ...r, id: `hh_${++n}`, status: "draft", sealed_at: null, version: r.version + 1, previous_id: r.id });
    r.newer_id = next.id;
    records = [next, ...records];
    return ok(view(next));
  }
  if (c === "export" && d === "record") return ok(sample);
  if (c === "export" && d === "page") return ok({ filename: "human-hand-record.html", html: "<!doctype html><p>Sample record</p>" });
  if (c === "export" && d === "journal") return ok({ statement_text: "AI tools were used to assist with: literature search.", note: "Draft for the authors to edit." });
  if (c === "export" && d === "inventorship") return ok({ format: "agora-inventorship-evidence/v1", record: view(r) });
  void e;
  return { hit: false };
}
