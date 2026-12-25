/** In-memory mock of /v1/rulebooks (and the vote and ledger calls its screen makes) for the group g_bayes. */
type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

const PEOPLE = [["u_ada", "Ada Okafor"], ["u_lin", "Lin Haoran"], ["u_sofia", "Sofia Marin"]] as const;
const STATEMENT = "A rulebook is an agreement between the members of this group about default shares. It is not law, not legal advice.";
const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString();

let versions: Obj[] = [];
let titles: Obj[] = [];
let myVote: string | null = null;
let n = 0;

function version(v: number, template: string, params: Obj, status: string, extra: Obj = {}): Obj {
  const names: Obj = { equal: "Equal shares", by_contribution: "By contribution", lab_owned: "Lab-owned with named inventors", funder_first: "Funder or employer first" };
  return { id: `rb_${v}`, group_id: "g_bayes", version: v, template, template_name: names[template], params, status,
    proposal_id: `prop_rb_${v}`, proposed_by_name: "Ada Okafor", created_at: day(-30 + v), can_withdraw: status === "proposed",
    acknowledgements: [], ...extra };
}

export function resetRulebooks(): void {
  n = 0;
  myVote = null;
  versions = [
    version(1, "equal", { objection_days: 14, exit_rule: "keep_existing", notice: "" }, "superseded"),
    version(2, "by_contribution", { objection_days: 10, exit_rule: "keep_existing", notice: "", kind_weights: { code: 2 } }, "active"),
  ];
  titles = [{
    id: "t_1", title: "Prior sensitivity scripts", item_kind: "code", status: "asserted", created_by_name: "Lin Haoran", version: 2,
    objection_until: day(6), window_open: true, dispute_id: null,
    owners: [{ user_id: "u_lin", name: "Lin Haoran", share_bps: 6000 }, { user_id: "u_ada", name: "Ada Okafor", share_bps: 4000 }],
    awaiting_cosign: ["Ada Okafor"], contributors: [], my_objection: false, objections: [],
  }];
}
resetRulebooks();

function split(total: number, basis: string): Obj[] {
  const each = Math.floor(total / PEOPLE.length);
  return PEOPLE.map(([id, name], i) => ({ user_id: id, name, share_bps: each + (i < total - each * PEOPLE.length ? 1 : 0), basis }));
}

function owners(template: string, p: Obj, subject: unknown): Obj {
  const notes = (template === "by_contribution" || template === "funder_first") && !subject ? ["no project chosen, so no ledger entries were counted"] : [];
  if (template === "lab_owned") return { owners: [{ user_id: null, name: p.lab_name, share_bps: 10000 }], contributors: PEOPLE.map(([user_id, name]) => ({ user_id, name })), notes };
  const funder = template === "funder_first" ? Number(p.funder_bps) : 0;
  return { owners: [...(funder ? [{ user_id: null, name: p.funder_name, share_bps: funder }] : []), ...split(10000 - funder, template)], contributors: [], notes };
}

export function rulebooksMock(method: string, path: string, body: unknown): Result {
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  const b = (body ?? {}) as Obj;
  const clean = path.split("?")[0]!;
  const vote = /^\/governance\/proposals\/prop_rb_\d+(\/vote)?$/.exec(clean);
  if (vote) {
    if (method === "POST") myVote = String(b.choice);
    return ok({ status: "open", closes_at: day(3), my_vote: myVote });
  }
  if (method === "GET" && clean === "/ledger/groups/g_bayes/contributions") return ok([{ subject_id: "Sensitivity study" }]);
  const title = /^\/rulebooks\/titles\/([^/]+)\/object$/.exec(clean);
  if (title) {
    const t = titles.find((x) => x.id === title[1]);
    if (!t) return err(404, "title not found");
    const list = t.objections as Obj[];
    if (method === "DELETE") {
      for (const o of list) if (o.mine) o.withdrawn = true;
      t.my_objection = false;
      return ok({ ok: true });
    }
    const opened = t.status !== "disputed";
    list.push({ name: "Ada Okafor", mine: true, reason: b.reason, at: day(0) + list.length, withdrawn: false });
    Object.assign(t, { my_objection: true, status: "disputed" });
    return ok({ dispute_opened: opened });
  }
  const m = /^\/rulebooks\/groups\/([^/]+)(\/.*)?$/.exec(clean);
  if (!m) return { hit: false };
  const rest = m[2] ?? "";
  const mine = m[1] === "g_bayes";
  const active = mine ? versions.find((v) => v.status === "active") ?? null : null;
  const pending = mine ? versions.find((v) => v.status === "proposed") ?? null : null;
  if (rest === "" && method === "GET") {
    const history = mine ? versions : [];
    return ok({ active, pending, history, total: history.length, page_size: 50, my_role: "admin", statement: STATEMENT });
  }
  if (rest === "/preview" && method === "POST") {
    return ok({ current: active ? owners(String(active.template), active.params as Obj, b.subject_id) : null,
      proposed: owners(String(b.template), b.params as Obj, b.subject_id), statement: STATEMENT });
  }
  if (rest === "/titles") return ok({ available: true, items: mine ? titles : [], total: mine ? titles.length : 0, page_size: 20 });
  if (rest === "/propose") {
    if (pending) return err(409, "a rulebook vote is already open for this group; wait for it or withdraw it");
    myVote = null;
    const v = version(versions.length + 1, String(b.template), b.params as Obj, "proposed");
    versions.push(v);
    return ok(v);
  }
  const act = /^\/rulebooks\/([^/]+)\/(withdraw|acknowledgements)$/.exec(rest);
  if (act) {
    const v = versions.find((x) => x.id === act[1]);
    if (!v) return err(404, "rulebook not found");
    if (act[2] === "withdraw") { v.status = "withdrawn"; return ok(v); }
    (v.acknowledgements as Obj[]).push({ id: `ack_${++n}`, ...b, added_by_name: "Ada Okafor", label: "Recorded by a group member. Agora has not checked it." });
    return ok({ id: `ack_${n}` });
  }
  const ack = /^\/acknowledgements\/([^/]+)$/.exec(rest);
  if (ack) {
    for (const v of versions) v.acknowledgements = (v.acknowledgements as Obj[]).filter((a) => a.id !== ack[1]);
    return ok({ ok: true });
  }
  return { hit: false };
}
