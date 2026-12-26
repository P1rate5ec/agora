/** In-memory mock of the IP registry: records, titles, terms, changes by consent. Same rules as the server, sample data. */
import type { Change, Contributor, Edge, IpRecord, Owner, Terms, Title, Version, Visibility } from "../ipregistry";
import { MISS, ago, fail, hash, inGroup, nameOf, namesOf, newId, nowIso, ok, type Obj, type Res } from "./evidence";

export const DISCLOSURE = "Making something public can end the chance of a patent on it, in many countries at once and for good. Taking it back to private later does not undo that. If a patent is possible, talk to a patent attorney or your institution before you publish. This is a general note, not legal advice.";
const STATEMENT = "This record is evidence of who made what and when (a content fingerprint with a timestamp). It is not a patent, not an official copyright registration, and not legal advice.";
const TITLE_STATEMENT = "This page records claims and evidence made by members. It does not settle who owns anything. It is not a patent, not an official copyright registration, and not legal advice, and it cannot override the rights of a university, employer or funder.";
const LICENSES: Record<string, string> = { "CC-BY-4.0": "Creative Commons Attribution 4.0 International", "CC0-1.0": "Creative Commons Zero 1.0 Universal (public domain dedication)", MIT: "MIT License", "Apache-2.0": "Apache License 2.0", custom: "Custom terms (see license_text)" };
const lic = (name: string, commercial: boolean | null, attribution: boolean | null, research_only: boolean | null, summary: string, official_url: string | null) => ({ name, commercial, derivatives: commercial === null ? null : true, share_alike: commercial === null ? null : false, attribution, research_only, summary, official_url });
export const CATALOGUE: Record<string, ReturnType<typeof lic>> = {
  "CC-BY-4.0": lic("Creative Commons Attribution 4.0", true, true, false, "Anyone may use and adapt it, including commercially, with credit.", "https://creativecommons.org/licenses/by/4.0/"),
  "CC-BY-NC-4.0": lic("Creative Commons Attribution-NonCommercial 4.0", false, true, false, "Use and adapt with credit, not for commercial purposes.", "https://creativecommons.org/licenses/by-nc/4.0/"),
  "CC0-1.0": lic("Creative Commons Zero 1.0 (public domain dedication)", true, false, false, "No conditions.", "https://creativecommons.org/publicdomain/zero/1.0/"),
  MIT: lic("MIT License", true, true, false, "Permissive; keep the notice.", "https://opensource.org/license/mit"),
  "Apache-2.0": lic("Apache License 2.0", true, true, false, "Permissive; keep notices; patent grant.", "https://www.apache.org/licenses/LICENSE-2.0"),
  "research-only": lic("Research use only (Agora template, not lawyer-drafted yet)", false, true, true, "Non-commercial research use only.", null),
  "commercial-field": lic("Commercial within a field of use (Agora template, not lawyer-drafted yet)", true, true, false, "Commercial use limited to the named field of use.", null),
  custom: lic("Custom text", null, null, null, "See the custom text; properties unknown.", null),
};

type R = Omit<IpRecord, "statement" | "is_owner" | "my_answer_needed" | "can_export" | "owner_name" | "waiting_contributors" | "license_name"> & { versions: Version[] };
export type T = Pick<Title, "id" | "item_kind" | "title" | "sha256" | "visibility" | "group_id" | "created_by" | "ownership_basis" | "contributor_ids" | "cosigned_by" | "patent_safe" | "created_at" | "versions"> &
  { owners: { user_id: string | null; name: string; share_bps: number; basis: string }[]; edges: Omit<Edge, "parent" | "has_consent_record" | "has_evidence">[]; terms: Terms[]; disputes: string[]; history: Obj[] };
let records: R[] = [];
export let titleRows: T[] = [];
let changes: Omit<Change, "my_answer_needed" | "people">[] = [];
const v1 = (text: string, days: number): Version => ({ version: 1, sha256: hash(text), seal_id: `seal_${text}`, note: "", at: ago(days) });
const contributor = (user_id: string | null, name: string, state: Contributor["state"], roles: string[]): Contributor => ({ user_id, name, display_name: name, state, roles, ledger_contribution_ids: [] });
const log = (t: T, kind: string, actor_id: string | null, data: Obj = {}, at = nowIso()) => { t.history.push({ id: newId("ev"), kind, actor_id, data, at }); };
const terms = (licence_key: string, version: number, o: Partial<Terms> = {}): Terms => { const c = CATALOGUE[licence_key]!; return { id: newId("tm"), version, licence_key, licence_name: c.name, summary: c.summary, official_url: c.official_url,
  text: null, properties: { ...c }, custom_text: null, active: true, created_at: ago(5), ...o }; };

export function resetIpregistry(): void {
  const rec = (id: string, owner_id: string, kind: R["kind"], title: string, days: number, o: Partial<R>): R => ({ id, owner_id, kind, title, description: "", sha256: hash(id), seal_id: `seal_${id}`,
    timestamp: { at: ago(days), methods: { local_chain: "complete" } }, license: "CC-BY-4.0", license_text: null, contributors: [], visibility: "private", group_id: null, patent_safe: false, version: 1, created_at: ago(days), versions: [v1(id, days)], ...o });
  records = [
    rec("ip_cores", "u_ada", "dataset", "Alpine soil cores 2025", 34, { description: "312 cores from 14 sites, with temperature and depth.", visibility: "public",
      contributors: [contributor("u_ada", "", "confirmed", ["Investigation"]), contributor("u_lin", "", "waiting", ["Data curation"]), contributor(null, "R. Field (no account)", "named", ["Investigation"])],
      ledger_contributions: [{ id: "lc_4", kind: "data", description: "Cleaned the 2025 temperature series.", date: ago(30).slice(0, 10), user_id: "u_ada", status: "unconfirmed" }] }),
    rec("ip_idea", "u_ada", "idea", "A sensor that lives in the soil", 3, { patent_safe: true, license: "custom", license_text: "All rights reserved for now." }),
    rec("ip_solver", "u_lin", "code", "IMEX solver", 8, { license: "MIT", contributors: [contributor("u_ada", "", "waiting", ["Validation"])] }),
    rec("ip_pub", "u_sofia", "result", "Cell counts, zero-inflated model", 60, { visibility: "public", license: "CC0-1.0" }),
  ];
  const t = (id: string, by: string, title: string, item_kind: T["item_kind"], o: Partial<T>): T => ({ id, item_kind, title, sha256: hash(id), visibility: "private", group_id: null, created_by: by, ownership_basis: "", contributor_ids: [],
    cosigned_by: [by], patent_safe: false, created_at: ago(21), versions: [v1(id, 21)], owners: [{ user_id: by, name: "", share_bps: 10000, basis: "" }], edges: [], terms: [], disputes: [],
    history: [{ id: newId("ev"), kind: "created", actor_id: by, data: {}, at: ago(21) }], ...o });
  const edge = (id: string, name: string, url: string, licence: string | null): T["edges"][number] => ({ id, parent_title_id: null, external: { name, url, kind: "dataset" }, licence, evidence: [], consent_ref: null, created_at: ago(20) });
  titleRows = [
    t("ti_model", "u_ada", "Bloom timing model", "model", { owners: [{ user_id: "u_ada", name: "", share_bps: 6000, basis: "Model and data" }, { user_id: "u_lin", name: "", share_bps: 4000, basis: "Solver" }], cosigned_by: ["u_ada", "u_lin"],
      terms: [terms("CC-BY-4.0", 1)], edges: [edge("ed_1", "Open bloom archive", "https://example.org/bloom", "CC-BY-NC-4.0"), { ...edge("ed_2", "", "", null), parent_title_id: "ti_cores", external: null }] }),
    t("ti_cores", "u_ada", "Alpine soil cores", "dataset", { visibility: "public", terms: [terms("CC-BY-4.0", 1)], owners: [{ user_id: "u_ada", name: "", share_bps: 7500, basis: "" }, { user_id: null, name: "Alpine field station", share_bps: 2500, basis: "Paid for the trip" }] }),
    t("ti_ask", "u_lin", "Solver for reaction terms", "code", { owners: [{ user_id: "u_lin", name: "", share_bps: 8000, basis: "" }, { user_id: "u_ada", name: "", share_bps: 2000, basis: "Tests" }] }),
    t("ti_out", "u_sofia", "Cell count reference set", "dataset", { visibility: "public", terms: [terms("research-only", 1)] }),
  ];
  changes = [{ id: "ch_1", title_id: "ti_model", kind: "terms", proposed_by: "u_lin", status: "open", payload: { licence_key: "CC-BY-NC-4.0" }, needed: ["u_ada", "u_lin"], agreed: ["u_lin"], created_at: ago(1) }];
}
resetIpregistry();

// ---- records ----
const isParty = (r: R, me: string) => r.owner_id === me || r.contributors.some((c) => c.user_id === me);
const canSee = (r: R, me: string) => isParty(r, me) || r.visibility === "public" || (r.visibility === "group" && !!r.group_id && inGroup(r.group_id, me));
function record(r: R, me: string): IpRecord {
  const party = isParty(r, me), waiting = r.contributors.filter((c) => c.state === "waiting").length, hide = r.kind === "idea" && !party;
  const { versions, ...rest } = r;
  return { ...rest, version: versions.length, owner_name: nameOf(r.owner_id), license_name: LICENSES[r.license]!, statement: STATEMENT, waiting_contributors: waiting, sha256: hide ? null : r.sha256, seal_id: party ? r.seal_id : null,
    patent_safe: party && r.patent_safe, contributors: r.contributors.filter((c) => party || c.state !== "waiting").map((c) => ({ ...c, display_name: c.user_id ? nameOf(c.user_id) : c.name })), is_owner: r.owner_id === me, can_export: party,
    my_answer_needed: r.contributors.some((c) => c.user_id === me && c.state === "waiting"), ledger_contributions: party ? r.ledger_contributions ?? [] : [], ...(party ? { versions } : {}) };
}
const list = (rows: R[], me: string) => ok({ statement: STATEMENT, records: rows.map((r) => record(r, me)) });
const people = (rows: Obj[], owner: string, before: Contributor[] = []): Contributor[] => rows.map((c) => { const uid = (c.user_id as string) ?? null;
  return contributor(uid, String(c.name ?? ""), !uid ? "named" : uid === owner ? "confirmed" : before.find((x) => x.user_id === uid)?.state ?? "waiting", (c.roles as string[]) ?? []); });
const refusesPublic = (b: Obj, now: Visibility) => b.visibility === "public" && now !== "public" && b.acknowledge_disclosure !== true;

function recordRoutes(method: string, path: string, b: Obj, me: string, q: Obj): Res {
  if (path === "/ipregistry/records" && method === "GET") return list(records.filter((r) => r.owner_id === me), me);
  if (path === "/ipregistry/records" && method === "POST") {
    if (refusesPublic(b, "private")) return fail(409, DISCLOSURE);
    const at = nowIso(), sha = String(b.sha256);
    const r: R = { id: newId("ip"), owner_id: me, kind: b.kind as R["kind"], title: String(b.title), description: String(b.description ?? ""), sha256: sha, seal_id: newId("seal"), timestamp: { at, methods: { local_chain: "complete" } }, license: String(b.license),
      license_text: (b.license_text as string) ?? null, contributors: people((b.contributors as Obj[]) ?? [], me), visibility: b.visibility as Visibility, group_id: (b.group_id as string) ?? null, patent_safe: !!b.patent_safe, version: 1, created_at: at,
      versions: [{ version: 1, sha256: sha, seal_id: newId("seal"), note: "", at }] };
    records.unshift(r);
    return ok(record(r, me));
  }
  if (path === "/ipregistry/records/shared") return list(records.filter((r) => r.owner_id !== me && isParty(r, me)), me);
  if (path === "/ipregistry/public") {
    const words = String(q.q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    return list(records.filter((r) => r.visibility === "public" && (!q.kind || r.kind === q.kind) && (!q.license || r.license === q.license) && words.every((w) => `${r.title} ${r.description}`.toLowerCase().includes(w))).slice(Number(q.offset ?? 0)), me);
  }
  const m = /^\/ipregistry\/records\/([^/]+)(?:\/(.*))?$/.exec(path);
  if (!m) return MISS;
  const r = records.find((x) => x.id === decodeURIComponent(m[1]!)), sub = m[2] ?? "";
  if (!r || !canSee(r, me)) return fail(404, "record not found");
  if (method === "GET" && !sub) return ok(record(r, me));
  if (method === "GET" && sub === "export") return isParty(r, me) ? ok({ format: "agora-ip-record/v1", exported_at: nowIso(), statement: STATEMENT, purpose: "Prepared for review by a patent attorney or other adviser. Agora does not file anything.", record: record(r, me), proof: null, earlier_proofs: [], how_to_verify: "" }) : fail(403, "only the owner and contributors can export");
  if (method === "POST" && (sub === "confirm" || sub === "leave")) {
    const c = r.contributors.find((x) => x.user_id === me);
    if (!c) return fail(403, "you are not listed on this record");
    if (sub === "leave") { r.contributors = r.contributors.filter((x) => x !== c); return ok(); }
    c.state = "confirmed";
    return ok(record(r, me));
  }
  if (r.owner_id !== me) return fail(404, "record not found");
  if (method === "DELETE") { records = records.filter((x) => x !== r); return ok(); }
  if (method === "POST" && sub === "versions") {
    if (r.sha256 === b.sha256) return fail(422, "this is the same file as the newest version");
    r.sha256 = String(b.sha256);
    r.timestamp = { at: nowIso(), methods: { local_chain: "complete" } };
    r.versions = [...r.versions, { version: r.versions.length + 1, sha256: r.sha256, seal_id: newId("seal"), note: String(b.note ?? ""), at: nowIso() }];
    return ok(record(r, me));
  }
  if (method === "PATCH" && sub === "visibility") {
    if (refusesPublic(b, r.visibility)) return fail(409, DISCLOSURE);
    Object.assign(r, { visibility: b.visibility, group_id: b.group_id ?? r.group_id });
    return ok(record(r, me));
  }
  if (method === "PATCH" && !sub) {
    const { acknowledge_disclosure: yes, ...rest } = b;
    const reworded = (["title", "description", "license_text"] as const).some((k) => b[k] !== undefined && (b[k] ?? "") !== (r[k] ?? ""));
    if (r.visibility === "public" && reworded && yes !== true) return fail(409, DISCLOSURE);
    b = rest;
    if (b.contributors) b.contributors = people(b.contributors as Obj[], me, r.contributors);
    Object.assign(r, Object.fromEntries(Object.entries(b).filter(([, v]) => v !== undefined && v !== null)));
    return ok(record(r, me));
  }
  return MISS;
}

// ---- titles ----
const required = (t: T) => new Set([...t.owners.flatMap((o) => (o.user_id ? [o.user_id] : [])), ...t.contributor_ids]);
const party = (t: T, me: string) => t.created_by === me || required(t).has(me);
export const seesTitle = (t: T, me: string) => party(t, me) || t.visibility === "public" || (!!t.group_id && inGroup(t.group_id, me));
export function title(t: T, me: string): Title {
  const need = required(t), p = party(t, me), waiting = [...need].filter((u) => !t.cosigned_by.includes(u));
  const status = t.disputes.length ? "disputed" : waiting.length ? "asserted" : "confirmed";
  const owners: Owner[] = t.owners.map((o) => { const state = !o.user_id ? "named" : t.cosigned_by.includes(o.user_id) ? "confirmed" : "waiting";
    return state === "waiting" && !p ? { user_id: null, name: "", display_name: "Someone who has not confirmed yet", share_bps: o.share_bps, basis: "", state } : { ...o, display_name: o.user_id ? nameOf(o.user_id) : o.name, state }; });
  const { edges, terms: all, disputes, history: _h, ...rest } = t;
  void _h;
  return { ...rest, seal_id: p ? `seal_${t.id}` : null, created_by_name: nameOf(t.created_by), owners, status, status_label: { asserted: "asserted, not confirmed", confirmed: "co-signed by all listed owners and contributors", disputed: "disputed" }[status],
    awaiting_cosign: p ? waiting : [], awaiting_count: waiting.length, terms: all.find((x) => x.active) ?? null, version: t.versions.length, statement: TITLE_STATEMENT, people: namesOf([...need, t.created_by]),
    derived_from: edges.map((e) => { const par = titleRows.find((x) => x.id === e.parent_title_id); const vis = !!par && seesTitle(par, me);
      return { ...e, parent: par ? { title: vis ? par.title : "A private item on Agora", item_kind: par.item_kind, visible: vis } : null, has_consent_record: !!e.consent_ref, has_evidence: e.evidence.length > 0, evidence: p ? e.evidence : [], consent_ref: p ? e.consent_ref : null }; }),
    is_party: p, is_owner: t.owners.some((o) => o.user_id === me), is_creator: t.created_by === me, my_answer_needed: need.has(me) && !t.cosigned_by.includes(me), i_am_listed: need.has(me), i_object: disputes.includes(me), patent_safe: p && t.patent_safe };
}
const showChange = (c: (typeof changes)[number], me: string): Change => ({ ...c, my_answer_needed: c.status === "open" && c.needed.includes(me) && !c.agreed.includes(me), people: namesOf([...c.needed, c.proposed_by, ...(c.payload.owners ?? []).flatMap((o) => (o.user_id ? [o.user_id] : []))]) });
function apply(t: T, c: (typeof changes)[number]): void {
  const p = c.payload;
  if (c.kind === "public") { t.visibility = "public"; log(t, "visibility_changed", c.proposed_by, { to: "public" }); }
  if (c.kind === "terms") { for (const x of t.terms) x.active = false; t.terms.push(terms(p.licence_key!, t.terms.length + 1, { created_at: nowIso(), custom_text: p.custom_text ?? null, text: p.custom_text ?? null, properties: { ...CATALOGUE[p.licence_key!], field_of_use: p.field_of_use ?? null, expires_on: p.expires_on ?? null } })); log(t, "terms_attached", c.proposed_by, { version: t.terms.length, licence_key: p.licence_key }); }
  if (c.kind === "owners") { t.owners = p.owners!.map((o) => ({ user_id: o.user_id ?? null, name: o.name ?? "", share_bps: o.share_bps, basis: o.basis ?? "" })); t.contributor_ids = p.contributor_ids ?? []; t.cosigned_by = [...new Set([...t.cosigned_by, ...c.agreed])]; log(t, "owners_changed", c.proposed_by); }
  if (c.kind === "transfer") {
    const from = t.owners.find((o) => o.user_id === c.proposed_by)!, to = t.owners.find((o) => o.user_id === p.to_user_id);
    from.share_bps -= p.share_bps!;
    if (to) to.share_bps += p.share_bps!; else t.owners.push({ user_id: p.to_user_id!, name: "", share_bps: p.share_bps!, basis: "Transfer" });
    t.owners = t.owners.filter((o) => o.share_bps > 0);
    t.cosigned_by = [...new Set([...t.cosigned_by, p.to_user_id!])];
    log(t, "transfer", c.proposed_by, { from_owner: c.proposed_by, to_owner: p.to_user_id, share_bps: p.share_bps });
  }
  c.status = "done";
}
function propose(t: T, me: string, kind: Change["kind"], payload: Change["payload"]): (typeof changes)[number] | string {
  if (kind !== "transfer" && changes.some((c) => c.title_id === t.id && c.kind === kind && c.status === "open")) return "a change like this is already waiting for an answer";
  const needed = kind === "transfer" ? [me, payload.to_user_id!] : [...new Set([me, ...t.owners.flatMap((o) => (o.user_id && t.cosigned_by.includes(o.user_id) ? [o.user_id] : []))])];
  const c = { id: newId("ch"), title_id: t.id, kind, proposed_by: me, status: "open" as Change["status"], payload, needed, agreed: [me], created_at: nowIso() };
  changes.unshift(c);
  if (needed.length === 1) apply(t, c);
  return c;
}

function titleRoutes(method: string, path: string, b: Obj, me: string, q: Obj): Res {
  if (path === "/ipregistry/licences") return ok({ licences: CATALOGUE, note: "Plain summaries, not legal advice. Agora does not say which licence you should choose." });
  if (path === "/ipregistry/changes") return ok({ changes: changes.filter((c) => c.status === "open" && c.needed.includes(me)).map((c) => ({ ...showChange(c, me), item: title(titleRows.find((t) => t.id === c.title_id)!, me) })) });
  const cm = /^\/ipregistry\/changes\/([^/]+)\/(agree|refuse)$/.exec(path);
  if (cm) {
    const c = changes.find((x) => x.id === cm[1]);
    if (!c || !c.needed.includes(me)) return fail(404, "change not found");
    if (c.status !== "open") return fail(409, "this change is no longer open");
    if (cm[2] === "agree" && c.kind === "public" && b.acknowledge_disclosure !== true) return fail(409, DISCLOSURE);
    if (cm[2] === "refuse") c.status = c.proposed_by === me ? "withdrawn" : "declined";
    else { c.agreed = [...new Set([...c.agreed, me])]; if (c.needed.every((u) => c.agreed.includes(u))) apply(titleRows.find((t) => t.id === c.title_id)!, c); }
    return ok(showChange(c, me));
  }
  const out = (rows: T[]) => ok({ titles: rows.map((t) => title(t, me)), statement: TITLE_STATEMENT });
  if (path === "/ipregistry/titles" && method === "GET") return out(titleRows.filter((t) => party(t, me)));
  if (path === "/ipregistry/titles/public") return out(titleRows.filter((t) => t.visibility === "public" && (!q.kind || t.item_kind === q.kind) && t.title.toLowerCase().includes(String(q.q ?? "").toLowerCase())).slice(Number(q.offset ?? 0)));
  if (path === "/ipregistry/titles" && method === "POST") {
    if (refusesPublic(b, "private")) return fail(409, DISCLOSURE);
    const at = nowIso(), owners = (b.owners as T["owners"]).map((o) => ({ user_id: o.user_id ?? null, name: o.name ?? "", share_bps: o.share_bps, basis: o.basis ?? "" }));
    if (owners.reduce((n, o) => n + o.share_bps, 0) !== 10000) return fail(422, "shares must add up to 100 percent");
    const t: T = { id: newId("ti"), item_kind: b.item_kind as T["item_kind"], title: String(b.title), sha256: String(b.sha256), visibility: b.visibility as Visibility, group_id: (b.group_id as string) ?? null, created_by: me, ownership_basis: String(b.ownership_basis ?? ""),
      contributor_ids: (b.contributor_ids as string[]) ?? [], cosigned_by: [me], patent_safe: !!b.patent_safe, created_at: at, versions: [{ version: 1, sha256: String(b.sha256), seal_id: newId("seal"), note: "", at }], owners, edges: [], terms: [], disputes: [], history: [] };
    log(t, "created", me);
    titleRows.unshift(t);
    return ok(title(t, me));
  }
  const im = /^\/ipregistry\/items\/([^/]+)\/trail(\/export)?$/.exec(path);
  if (im) {
    const t = titleRows.find((x) => x.id === im[1]), r = records.find((x) => x.id === im[1]);
    if (!(t && seesTitle(t, me)) && !(r && canSee(r, me))) return fail(404, "item not found");
    const made = (t ?? r)!, by = t ? t.created_by : r!.owner_id;
    const trail = [...made.versions.map((v) => ({ at: v.at, source: "seal", kind: "sealed", actor_id: by, ref: { version: v.version } })),
      ...(t ? t.history.map((h) => ({ at: h.at as string, source: "registry", kind: h.kind as string, actor_id: h.actor_id as string, ref: h.data as Obj })) : [{ at: r!.created_at, source: "registry", kind: "record_registered", actor_id: by, ref: {} }])].sort((x, y) => x.at.localeCompare(y.at));
    return ok({ trail, people: namesOf(trail.map((x) => x.actor_id)), statement: "A time shows a file existed unchanged by then. It does not prove who made it or who owns it." });
  }
  const m = /^\/ipregistry\/titles\/([^/]+)(?:\/(.*))?$/.exec(path);
  if (!m) return MISS;
  const t = titleRows.find((x) => x.id === decodeURIComponent(m[1]!)), sub = m[2] ?? "";
  if (!t || !seesTitle(t, me)) return fail(404, "title not found");
  const show = (extra: Obj = {}) => ok({ ...title(t, me), ...extra }), owner = t.owners.some((o) => o.user_id === me);
  if (method === "GET") {
    if (!sub) return show();
    if (sub === "terms") return ok({ terms: [...t.terms].reverse().filter((x) => x.active || party(t, me)) });
    if (sub === "history") return ok({ history: t.history, people: namesOf(t.history.map((h) => String(h.actor_id))) });
    if (sub === "changes") return ok({ changes: changes.filter((c) => c.title_id === t.id && (party(t, me) || c.needed.includes(me))).map((c) => showChange(c, me)) });
    return MISS;
  }
  if (method === "POST" && sub === "cosign") { if (!required(t).has(me)) return fail(403, "you are not listed on this title"); t.cosigned_by = [...new Set([...t.cosigned_by, me])]; log(t, "cosigned", me); return show(); }
  if (method === "POST" && sub === "leave") {
    if (!required(t).has(me)) return fail(403, "you are not listed on this title");
    t.owners = t.owners.map((o) => (o.user_id === me ? { ...o, user_id: null, name: "Someone who took their name off" } : o)); t.contributor_ids = t.contributor_ids.filter((u) => u !== me); log(t, "left_list", me);
    return ok();
  }
  if (method === "POST" && sub === "objections") return party(t, me) ? fail(409, "you are part of this title; use dispute instead") : ok({ sent: true });
  if (method === "POST" && sub === "dispute") { t.disputes = [...new Set([...t.disputes, me])]; log(t, "disputed", me, { statement: b.statement }); return show(); }
  if (method === "POST" && sub === "dispute/withdraw") { t.disputes = t.disputes.filter((u) => u !== me); log(t, "dispute_closed", me, { outcome: "withdrawn" }); return show(); }
  if (method === "DELETE" && !sub) { if (t.cosigned_by.some((u) => u !== me)) return fail(409, "others rely on this title, so it stays; you can make it private instead"); titleRows = titleRows.filter((x) => x !== t); return ok(); }
  if (!owner) return fail(403, "only the title's owners can do this");
  if (method === "DELETE" && sub.startsWith("derived-from/")) { t.edges = t.edges.filter((e) => e.id !== sub.split("/")[1]); log(t, "derived_from_removed", me); return ok(); }
  if (method === "PATCH") {
    if (refusesPublic(b, t.visibility) || (t.visibility === "public" && b.title && b.title !== t.title && b.acknowledge_disclosure !== true)) return fail(409, DISCLOSURE);
    if (b.title) t.title = String(b.title);
    if (b.patent_safe !== undefined) t.patent_safe = !!b.patent_safe;
    if (b.visibility === "public" && t.visibility !== "public") { const c = propose(t, me, "public", {}); return typeof c === "string" ? fail(409, c) : show({ change: showChange(c, me) }); }
    if (b.visibility) t.visibility = b.visibility as Visibility;
    return show({ change: null });
  }
  if (method !== "POST") return MISS;
  if (sub === "versions") { if (t.sha256 === b.sha256) return fail(422, "this is the same file as the newest version"); t.sha256 = String(b.sha256); t.versions = [...t.versions, { version: t.versions.length + 1, sha256: t.sha256, seal_id: newId("seal"), note: String(b.note ?? ""), at: nowIso() }]; t.cosigned_by = [me]; log(t, "version_added", me, { version: t.versions.length }); return show(); }
  if (sub === "derived-from") {
    const e = { id: newId("ed"), parent_title_id: (b.parent_title_id as string) ?? null, external: (b.external as Edge["external"]) ?? null, licence: (b.licence as string) ?? null, evidence: (b.evidence as string[]) ?? [], consent_ref: (b.consent_ref as string) ?? null, created_at: nowIso() };
    t.edges.push(e); log(t, "derived_from_added", me);
    return ok(e);
  }
  if (sub === "terms" && t.visibility === "public" && String(b.custom_text ?? "").trim() && b.acknowledge_disclosure !== true) return fail(409, DISCLOSURE);
  const kind = ({ terms: "terms", transfers: "transfer", owners: "owners" } as const)[sub as "terms"];
  if (!kind) return MISS;
  const c = propose(t, me, kind, b as Change["payload"]);
  return typeof c === "string" ? fail(409, c) : ok(kind === "terms" ? { change: c.status === "open" ? showChange(c, me) : null } : showChange(c, me));
}

export function ipregistryMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Res {
  if (!path.startsWith("/ipregistry/")) return MISS;
  const b = { ...((body ?? {}) as Obj) };
  if (path === "/ipregistry/settings") return ok({ titles_enabled: true, kinds: ["idea", "dataset", "code", "result"], licenses: LICENSES, disclosure_warning: DISCLOSURE, statement: STATEMENT });
  const r = recordRoutes(method, path, b, me, query);
  return r.hit ? r : titleRoutes(method, path, b, me, query);
}
