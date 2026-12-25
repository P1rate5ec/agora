/** In-memory mock of the contribution ledger: entries, credit and agreements, with the same rules as the server. */
import type { Agreement, AgreementVersion, Contribution, Sections } from "../ledger";
import { mockDb } from "./router";
import { MISS, ago, fail, hash, inGroup, membersOf, nameOf, namesOf, newId, nowIso, ok, type Obj, type Res } from "./evidence";

const DISCLAIMER = "This is a plain-language agreement between collaborators. It is not legal advice and may not be a legally binding contract; talk to a lawyer or your institution's research office if you need that.";
const ORDER = ["goals", "roles", "authorship", "data_sharing", "code_sharing", "changes"];
const LABELS: Record<string, string> = { goals: "Goals", roles: "Who does what", authorship: "Authorship", data_sharing: "Sharing data", code_sharing: "Sharing code", changes: "Changing or ending this agreement" };
const TEMPLATE: Sections = { goals: "What we want to achieve together, and by when:", roles: "Who does what (one line per person):",
  authorship: "How authorship order is decided and how it changes if contributions change:", data_sharing: "Who may use the data, where it is stored, what may be shared outside the group:",
  code_sharing: "Who may use the code, licence for release, who maintains it:", changes: "Changes need everyone's signature on a new version. Anyone may leave or end this agreement by telling the group." };
const ROLES = ["Conceptualization", "Data curation", "Formal analysis", "Funding acquisition", "Investigation", "Methodology", "Project administration", "Resources", "Software", "Supervision",
  "Validation", "Visualization", "Writing - original draft", "Writing - review & editing"];
const DEFAULT_MAP: Record<string, string[]> = { idea: ["Conceptualization", "Methodology"], data: ["Data curation", "Investigation"], code: ["Software"], writing: ["Writing - original draft"], analysis: ["Formal analysis"],
  review: ["Writing - review & editing", "Validation"], funding: ["Funding acquisition", "Resources"], supervision: ["Supervision", "Project administration"], other: [] };

type C = Pick<Contribution, "id" | "group_id" | "subject_id" | "user_id" | "kind" | "description" | "links" | "hashes" | "credit_roles" | "date" | "logged_at" | "corrects_id" | "retracted"> & { reviews: { user_id: string; verdict: "confirm" | "dispute"; note: string; at: string }[] };
type V = Omit<AgreementVersion, "content_sha256" | "signed_by">;
type A = Pick<Agreement, "id" | "group_id" | "title" | "status" | "current_version" | "active_version" | "created_by" | "end_reason" | "ended_by" | "ended_at"> & { versions: V[] };
let work: C[] = [];
let deals: A[] = [];
let maps: Record<string, Record<string, string[]>> = {};

const c = (id: string, user_id: string, kind: C["kind"], description: string, days: number, o: Partial<C> = {}): C => ({ id, group_id: "g_bayes", subject_id: "Bloom timing paper", user_id, kind, description, links: [], hashes: [],
  credit_roles: [], date: ago(days).slice(0, 10), logged_at: ago(days), corrects_id: null, retracted: false, reviews: [], ...o });
const ver = (version: number, status: string, by: string, sections: Sections, o: Partial<V> = {}): V => ({ version, status, sections: { ...TEMPLATE, ...sections }, authorship_order: [], parties: ["u_ada", "u_lin", "u_sofia"], signatures: [],
  change_note: "", sha256: null, seal_id: null, created_by: by, created_at: ago(20), returned: null, ...o });
export function resetLedger(): void {
  work = [
    c("lc_1", "u_ada", "analysis", "Fitted the hierarchical model to all 14 stations and checked convergence.", 12, { links: ["https://example.org/notebooks/bloom-model"], reviews: [{ user_id: "u_lin", verdict: "confirm", note: "", at: ago(11) }] }),
    c("lc_2", "u_lin", "code", "Wrote the solver for the reaction terms.", 6),
    c("lc_3", "u_sofia", "writing", "Drafted the methods section.", 3, { reviews: [{ user_id: "u_lin", verdict: "dispute", note: "We wrote this together, please list both of us.", at: ago(2) }] }),
    c("lc_4", "u_ada", "data", "Cleaned the 2025 temperature series.", 30, { subject_id: "Temperature archive" }),
  ];
  const old = { goals: "Submit the bloom timing paper by the end of March.", roles: "Ada: model and text\nLin: solver\nSofía: methods section", authorship: "Order by contribution in the ledger. We talk first if it changes." };
  const signed = ["u_ada", "u_lin", "u_sofia"];
  deals = [
    { id: "ag_paper", group_id: "g_bayes", title: "Bloom timing paper", status: "active", current_version: 2, active_version: 1, created_by: "u_ada", end_reason: "", ended_by: null, ended_at: null, versions: [
      ver(1, "active", "u_ada", old, { authorship_order: signed, signatures: signed.map((u, i) => ({ user_id: u, signed_at: ago(19 - i) })), sha256: hash("ag1"), seal_id: "seal_ag1" }),
      ver(2, "proposed", "u_lin", { ...old, goals: "Submit the bloom timing paper by the end of May.", data_sharing: "The station data may be shared after the paper is out." },
        { authorship_order: signed, change_note: "More time, and a rule for the data", created_at: ago(2), signatures: [{ user_id: "u_lin", signed_at: ago(2) }] })] },
    { id: "ag_draft", group_id: "g_bayes", title: "Shared code", status: "draft", current_version: 1, active_version: null, created_by: "u_ada", end_reason: "", ended_by: null, ended_at: null,
      versions: [ver(1, "draft", "u_ada", {}, { created_at: ago(1), returned: { by: "u_sofia", reason: "Please say who maintains the code after June.", at: ago(1) } })] },
  ];
  maps = {};
}
resetLedger();

const statusOf = (x: C): Contribution["status"] => (work.some((y) => y.corrects_id === x.id && !y.retracted) ? "superseded" : x.reviews.some((r) => r.verdict === "dispute") ? "disputed" : x.reviews.length ? "confirmed" : "unconfirmed");
const entry = (x: C, me: string): Contribution => ({ ...x, name: nameOf(x.user_id), corrected_by: work.find((y) => y.corrects_id === x.id && !y.retracted)?.id ?? null, status: statusOf(x), mine: x.user_id === me,
  my_verdict: x.reviews.find((r) => r.user_id === me)?.verdict ?? null, reviews: x.reviews.map((r) => ({ ...r, name: nameOf(r.user_id) })) });
const counted = (x: C) => !x.retracted && statusOf(x) !== "superseded";
const mapFor = (gid: string) => ({ ...DEFAULT_MAP, ...maps[gid] });
function credit(gid: string, subject: string) {
  const rows = work.filter((x) => x.group_id === gid && x.subject_id === subject && counted(x)), use = rows.filter((x) => statusOf(x) !== "disputed");
  const authors = [...new Set(use.map((x) => x.user_id))].map((u) => {
    const own = use.filter((x) => x.user_id === u), roles = new Set(own.flatMap((x) => (x.credit_roles.length ? x.credit_roles : mapFor(gid)[x.kind] ?? [])));
    return { user_id: u, name: nameOf(u), roles: ROLES.filter((r) => roles.has(r)), contributions: own.length };
  });
  const n = (s: string) => rows.filter((x) => statusOf(x) === s).length;
  return { subject_id: subject, confirmed: n("confirmed"), unconfirmed: n("unconfirmed"), disputed: n("disputed"), authors, statement: authors.filter((a) => a.roles.length).map((a) => `${a.name}: ${a.roles.join(", ")}.`).join(" "),
    note: "Generated from the contribution ledger; disputed entries excluded. Authors should review before submission." };
}
function creditFile(gid: string, subject: string, format: string) {
  const cr = credit(gid, subject), base = `credit-${subject.replace(/\W+/g, "-")}`;
  if (format === "json") return { filename: `${base}.json`, media_type: "application/json", content: JSON.stringify(cr, null, 2) };
  if (format === "jats") return { filename: `${base}.xml`, media_type: "application/xml", content: `<?xml version="1.0" encoding="UTF-8"?>\n<contrib-group>\n${cr.authors.map((a) => `  <contrib contrib-type="author"><string-name>${a.name}</string-name>${a.roles.map((r) => `<role vocab="credit">${r}</role>`).join("")}</contrib>`).join("\n")}\n</contrib-group>\n` };
  return { filename: `${base}.txt`, media_type: "text/plain", content: `${cr.statement}\n` };
}

function lines(a: string, b: string) {
  const x = a.split("\n"), y = b.split("\n"), t = Array.from({ length: x.length + 1 }, () => new Array<number>(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) t[i]![j] = x[i] === y[j] ? t[i + 1]![j + 1]! + 1 : Math.max(t[i + 1]![j]!, t[i]![j + 1]!);
  const out: { op: string; text: string }[] = [];
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { out.push({ op: "same", text: x[i++]! }); j++; }
    else if (i < x.length && (j >= y.length || t[i + 1]![j]! >= t[i]![j + 1]!)) out.push({ op: "removed", text: x[i++]! });
    else out.push({ op: "added", text: y[j++]! });
  }
  return out;
}
const label = (k: string) => LABELS[k] ?? k.replace(/^x_/, "");
const keys = (s: Sections) => [...ORDER, ...Object.keys(s).filter((k) => !ORDER.includes(k)).sort()];
const contentHash = (a: A, v: V) => hash(JSON.stringify([a.id, a.title, v.version, v.sections, v.authorship_order, [...v.parties].sort()]));
function agreement(a: A, me: string): Agreement {
  const cur = a.versions.find((v) => v.version === a.current_version)!, active = a.versions.find((v) => v.version === a.active_version), now = membersOf(a.group_id), member = now.includes(me);
  const ref = active ?? (cur.status === "proposed" ? cur : null), signed = cur.signatures.map((s) => s.user_id);
  return { ...a, disclaimer: DISCLAIMER, versions: a.versions.map((v) => ({ ...v, signed_by: v.signatures.map((s) => s.user_id), content_sha256: contentHash(a, v) })), people: namesOf([...now, a.created_by, ...a.versions.flatMap((v) => v.parties)]),
    former_member: !member, my_turn: member && a.status !== "ended" && cur.status === "proposed" && cur.parties.includes(me) && !signed.includes(me),
    can_end: member && a.status !== "ended" && (active ? active.parties.includes(me) : a.created_by === me), membership_changes: { joined: ref ? now.filter((u) => !ref.parties.includes(u)) : [], left: ref ? ref.parties.filter((u) => !now.includes(u)) : [] } };
}

function agreementRoutes(method: string, path: string, b: Obj, me: string, q: Obj): Res {
  if (method === "GET" && path === "/ledger/agreements/template") return ok({ sections: TEMPLATE, labels: LABELS, order: ORDER, disclaimer: DISCLAIMER, max_section_length: 10_000, max_extra_sections: 10 });
  if (method === "GET" && path === "/ledger/agreements/signed") return ok(deals.filter((a) => a.versions.some((v) => v.signatures.some((s) => s.user_id === me))).map((a) => agreement(a, me)));
  if (method === "POST" && path === "/ledger/agreements") {
    const gid = String(b.group_id);
    if (!inGroup(gid, me)) return fail(404, "group not found");
    const a: A = { id: newId("ag"), group_id: gid, title: String(b.title), status: "draft", current_version: 1, active_version: null, created_by: me, end_reason: "", ended_by: null, ended_at: null,
      versions: [ver(1, "draft", me, (b.sections as Sections) ?? {}, { parties: membersOf(gid), authorship_order: (b.authorship_order as string[]) ?? [], created_at: nowIso() })] };
    deals.push(a);
    return ok(agreement(a, me));
  }
  const m = /^\/ledger\/agreements\/([^/]+)(?:\/(.*))?$/.exec(path);
  const a = m && deals.find((x) => x.id === decodeURIComponent(m[1]!));
  if (!m) return MISS;
  if (!a || !inGroup(a.group_id, me)) return fail(404, "agreement not found");
  const sub = m[2] ?? "", cur = a.versions.find((v) => v.version === a.current_version)!, show = () => ok(agreement(a, me));
  if (method === "GET" && !sub) return show();
  if (method === "GET" && sub === "diff") {
    const o = a.versions.find((v) => v.version === Number(q.old)), n = a.versions.find((v) => v.version === Number(q.new));
    if (!o || !n) return fail(400, "this agreement has no such version");
    const sections = keys({ ...o.sections, ...n.sections }).filter((k) => (o.sections[k] ?? "") !== (n.sections[k] ?? "")).map((k) => ({ key: k, label: label(k), lines: lines(o.sections[k] ?? "", n.sections[k] ?? "") }));
    const changed = o.authorship_order.join() !== n.authorship_order.join(), joined = n.parties.filter((p) => !o.parties.includes(p)), left = o.parties.filter((p) => !n.parties.includes(p));
    return ok({ from: o.version, to: n.version, sections, authorship_order: { changed, from: o.authorship_order, to: n.authorship_order }, parties: { joined, left }, changed: !!sections.length || changed || !!joined.length || !!left.length, people: namesOf([...o.parties, ...n.parties]) });
  }
  const doc = /^versions\/(\d+)\/document$/.exec(sub), dv = doc && a.versions.find((v) => v.version === Number(doc[1]));
  if (method === "GET" && dv) {
    const text = [a.title, `Version ${dv.version}`, "", ...keys(dv.sections).flatMap((k) => [label(k).toUpperCase(), dv.sections[k] ?? "", ""]), "SIGNATURES", ...dv.parties.map((p) => `- ${nameOf(p)}: ${dv.signatures.some((s) => s.user_id === p) ? "signed" : "not signed"}`), "", DISCLAIMER, ""].join("\n");
    return ok({ filename: `agreement-v${dv.version}.txt`, media_type: "text/plain", content: text, sealed_text: null, sha256: dv.sha256, seal_id: dv.seal_id });
  }
  if (a.status === "ended") return fail(409, "this agreement has ended");
  if (method === "PATCH" && !sub) {
    if (cur.status !== "draft") return fail(409, "only a draft can be edited");
    if (b.base_sha256 && b.base_sha256 !== contentHash(a, cur)) return fail(409, "someone else changed this draft; reload it before saving");
    if (b.title) a.title = String(b.title);
    if (b.sections) cur.sections = Object.fromEntries(Object.entries({ ...cur.sections, ...(b.sections as Sections) }).filter(([k, v]) => !k.startsWith("x_") || v.trim()));
    if (b.authorship_order) cur.authorship_order = b.authorship_order as string[];
    if (b.change_note !== undefined) cur.change_note = String(b.change_note);
    return show();
  }
  if (method !== "POST") return MISS;
  if (sub === "propose") {
    if (cur.status !== "draft") return fail(409, "only a draft can be proposed");
    Object.assign(cur, { status: "proposed", returned: null, parties: membersOf(a.group_id) });
    if (a.status === "draft") a.status = "proposed";
    return show();
  }
  if (sub === "sign") {
    if (cur.status !== "proposed" || !cur.parties.includes(me)) return fail(409, "nothing to sign");
    if (b.version !== cur.version || b.content_sha256 !== contentHash(a, cur)) return fail(409, "the text changed since you opened it; read it again before you sign");
    if (!cur.signatures.some((s) => s.user_id === me)) cur.signatures.push({ user_id: me, signed_at: nowIso() });
    const done = cur.parties.every((p) => cur.signatures.some((s) => s.user_id === p));
    if (done) {
      for (const v of a.versions) if (v.status === "active") v.status = "superseded";
      Object.assign(cur, { status: "active", sha256: hash(JSON.stringify(cur)), seal_id: newId("seal") });
      Object.assign(a, { status: "active", active_version: cur.version });
    }
    return ok({ signed: cur.signatures.length, needed: cur.parties.length, activated: done, agreement: agreement(a, me) });
  }
  if (sub === "withdraw") {
    if (cur.status !== "proposed") return fail(409, "nothing is waiting for signatures");
    Object.assign(cur, { status: "draft", signatures: [], returned: { by: me, reason: String(b.reason ?? ""), at: nowIso() } });
    if (!a.active_version) a.status = "draft";
    return show();
  }
  if (sub === "amend") {
    if (cur.status !== "active") return fail(409, "a new version is already being prepared");
    a.current_version = cur.version + 1;
    a.versions.push(ver(a.current_version, "draft", me, { ...cur.sections }, { authorship_order: [...cur.authorship_order], parties: membersOf(a.group_id), change_note: String(b.change_note ?? ""), created_at: nowIso() }));
    return show();
  }
  if (sub === "end") { Object.assign(a, { status: "ended", end_reason: String(b.reason ?? ""), ended_by: me, ended_at: nowIso() }); return show(); }
  return MISS;
}

export function ledgerMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Res {
  if (!path.startsWith("/ledger/")) return MISS;
  const b = (body ?? {}) as Obj;
  if (path.startsWith("/ledger/agreements")) return agreementRoutes(method, path, b, me, query);
  if (method === "POST" && path === "/ledger/contributions") {
    const fix = b.corrects_id ? work.find((x) => x.id === b.corrects_id) : null;
    const row = c(newId("lc"), me, b.kind as C["kind"], String(b.description ?? ""), 0, { group_id: String(b.group_id), subject_id: String(b.subject_id), links: (b.links as string[]) ?? [], hashes: (b.hashes as string[]) ?? [],
      credit_roles: (b.credit_roles as string[]) ?? [], corrects_id: fix?.id ?? null, ...(b.date ? { date: String(b.date) } : {}) });
    work.push(row);
    return ok(entry(row, me));
  }
  const cm = /^\/ledger\/contributions\/([^/]+)\/(review|retract)$/.exec(path);
  if (cm && method === "POST") {
    const x = work.find((y) => y.id === cm[1]);
    if (!x) return fail(404, "contribution not found");
    if (cm[2] === "retract") { if (x.user_id !== me) return fail(403, "only the author can take an entry back"); x.retracted = true; return ok({ retracted: true }); }
    if (x.user_id === me) return fail(403, "you cannot review your own entry");
    x.reviews = [...x.reviews.filter((r) => r.user_id !== me), { user_id: me, verdict: b.verdict as "confirm", note: String(b.note ?? ""), at: nowIso() }];
    return ok({ contribution_id: x.id, verdict: b.verdict });
  }
  const m = /^\/ledger\/groups\/([^/]+)\/([a-z-]+)(?:\/(.+))?$/.exec(path);
  if (!m) return MISS;
  const gid = decodeURIComponent(m[1]!), sid = query.subject_id as string | undefined;
  if (!inGroup(gid, me)) return fail(404, "group not found");
  if (method === "PUT" && m[2] === "credit-mapping") { (maps[gid] ??= {})[m[3]!] = b.roles as string[]; return ok({ mapping: mapFor(gid) }); }
  if (method !== "GET") return MISS;
  const rows = work.filter((x) => x.group_id === gid && (!sid || x.subject_id === sid));
  if (m[2] === "contributions") return ok(rows.map((x) => entry(x, me)).sort((x, y) => (query.order === "newest" ? y.date.localeCompare(x.date) : x.date.localeCompare(y.date))));
  if (m[2] === "subjects") return ok([...new Set(rows.map((x) => x.subject_id))].map((s) => { const r = rows.filter((x) => x.subject_id === s && counted(x)); return { subject_id: s, label: s, entries: r.length,
    unconfirmed: r.filter((x) => statusOf(x) === "unconfirmed").length, disputed: r.filter((x) => statusOf(x) === "disputed").length, last_date: r.map((x) => x.date).sort().pop() ?? "" }; }));
  if (m[2] === "agreements") return ok(deals.filter((a) => a.group_id === gid).map((a) => agreement(a, me)));
  if (m[2] === "credit-mapping") return ok({ roles: ROLES, mapping: mapFor(gid), can_edit: mockDb().members[gid]?.find((x) => x.user_id === me)?.role === "admin" });
  if (m[2] === "credit") return ok(credit(gid, sid ?? decodeURIComponent(m[3] ?? "")));
  if (m[2] === "credit-export") return ok(creditFile(gid, sid ?? "", String(query.format ?? "text")));
  if (m[2] === "summary") return ok({ entries: rows.length });
  return MISS;
}
