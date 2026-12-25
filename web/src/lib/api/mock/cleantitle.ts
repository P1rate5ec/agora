/** In-memory mock of Clean Title: walks the mock titles' declared sources, one level deep. */
import type { Finding, Purpose, Report } from "../cleantitle";
import { MISS, ago, fail, hash, newId, nowIso, ok, type Obj, type Res } from "./evidence";
import { CATALOGUE, seesTitle, title, titleRows } from "./ipregistry";

const STATEMENT = "This report covers only what members declared on Agora: the upstream items, licences and consent records linked to this item. It cannot detect undeclared training data or false declarations. It is not legal advice, does not say who owns anything, and is not a patent or official copyright registration; it cannot override the rights of a university, employer or funder.";
type Row = Report & { by: string; basis: string };
let reports: Row[] = [];
export function resetCleantitle(): void { reports = []; }
const mark = (id: string) => { const t = titleRows.find((x) => x.id === id); return t ? hash(JSON.stringify([t.sha256, t.terms.length, t.edges.map((e) => e.id)])) : ""; };
const TEXT: Record<string, [Finding["severity"], string, string]> = {
  non_commercial: ["conflict", "Upstream terms forbid commercial use (e.g. CC BY-NC).", "Ask the owners for a commercial licence, or replace this source."],
  research_only: ["conflict", "Upstream terms allow research use only; the intended use is commercial or redistribution.", "Ask the owners for separate permission, or replace this source."],
  missing_licence: ["conflict", "No licence is declared for this upstream item.", "Ask its owners for terms, or look up the licence and add it to the source."],
  missing_consent_record: ["warning", "Upstream dataset has no consent record linked.", "If the data is about people, link the consent or ethics record. If not, say so in the source."],
  attribution: ["info", "Upstream terms require attribution.", "Name this source wherever the item is used or published."],
  nothing_declared: ["info", "No sources are declared for this item, so there was nothing to check.", "If it was built on other data, code or models, declare them and check again."],
};
function build(id: string, purpose: Purpose, b: Obj, me: string): Row {
  const t = title(titleRows.find((x) => x.id === id)!, me), findings: Finding[] = [];
  const add = (code: string, upstream: Finding["upstream"], links: Finding["links"]) => { const [severity, message, next_step] = TEXT[code]!; findings.push({ code, severity, message, next_step, depth: 1, upstream, links }); };
  const upstream = t.derived_from.map((e) => {
    const par = e.parent_title_id ? titleRows.find((x) => x.id === e.parent_title_id) : null, licence = par ? par.terms.find((x) => x.active)?.licence_key ?? null : e.licence, name = e.parent?.title ?? e.external?.name ?? "";
    const up = { title: name, item_kind: par?.item_kind ?? "dataset", licence, title_id: par?.id ?? null }, links = par ? [{ label: "Open the item", title_id: par.id }] : e.external?.url ? [{ label: "Open the source", url: e.external.url }] : [];
    const c = licence ? CATALOGUE[licence] : null;
    if (purpose !== "research") { if (!c) add("missing_licence", up, links); else if (c.research_only) add("research_only", up, links); else if (c.commercial === false && purpose === "commercial") add("non_commercial", up, links); }
    if (c?.attribution) add("attribution", up, links);
    if (!e.has_consent_record && up.item_kind === "dataset") add("missing_consent_record", up, links);
    return { ...up, depth: 1 };
  });
  if (!upstream.length) add("nothing_declared", { title: t.title, title_id: id }, [{ label: "Open the item", title_id: id }]);
  const n = (s: string) => findings.filter((f) => f.severity === s).length, status = n("conflict") ? "conflicts" : n("warning") ? "warnings" : "clean";
  const summary = n("conflict") ? `${n("conflict")} ${n("conflict") === 1 ? "conflict" : "conflicts"} with this use` : n("warning") ? `${n("warning")} ${n("warning") === 1 ? "point" : "points"} to check, no conflict found` : upstream.length ? "No conflict found in what was declared" : "Nothing to check: no sources are declared";
  return { report_id: newId("rep"), item_id: id, item_title: t.title, item_kind: t.item_kind, status, summary, checked_at: nowIso(), intended_use: { purpose, field: (b.field as string) || null, on: String(b.on ?? nowIso().slice(0, 10)), derivative: b.derivative !== false },
    findings, upstream, statement: STATEMENT, out_of_date: false, out_of_date_reasons: [], mine: true, can_open_item: true, deal_id: null, report_sha256: hash(id + summary), seal_id: "seal_ct", by: me, basis: mark(id) };
}
const show = (r: Row, me: string): Report => { const stale = r.basis !== mark(r.item_id); const { by, basis: _b, ...rest } = r; void _b; return { ...rest, mine: by === me, out_of_date: stale, out_of_date_reasons: stale ? ["The item's terms changed."] : [] }; };

export function cleantitleMock(method: string, path: string, body: unknown, me: string): Res {
  if (!path.startsWith("/cleantitle/")) return MISS;
  const b = (body ?? {}) as Obj;
  if (!reports.length && titleRows.some((t) => t.id === "ti_model")) reports = [{ ...build("ti_model", "research", {}, "u_ada"), report_id: "rep_old", checked_at: ago(6), basis: "older" }];
  if (method === "POST" && path === "/cleantitle/check") {
    const t = titleRows.find((x) => x.id === b.item_id);
    if (!t || !seesTitle(t, me)) return fail(404, "title not found");
    const r = build(t.id, b.purpose as Purpose, b, me);
    reports.unshift(r);
    return ok(show(r, me));
  }
  const all = (rows: Row[]) => ok({ reports: rows.map((r) => show(r, me)), statement: STATEMENT });
  if (path === "/cleantitle/reports") return all(reports.filter((r) => r.by === me));
  const im = /^\/cleantitle\/items\/([^/]+)\/reports$/.exec(path);
  if (im) return all(reports.filter((r) => r.item_id === im[1]));
  const m = /^\/cleantitle\/reports\/([^/]+)(\/attach)?$/.exec(path);
  const r = m && reports.find((x) => x.report_id === m[1]);
  if (!m) return MISS;
  if (!r) return fail(404, "report not found");
  if (method === "GET") return ok(show(r, me));
  if (method === "DELETE") { if (r.deal_id) return fail(409, "this report is part of a deal and stays"); reports = reports.filter((x) => x !== r); return ok(); }
  if (m[2]) { if (show(r, me).out_of_date) return fail(409, "the item changed since this check; run it again first"); r.deal_id = String(b.deal_id); return ok(show(r, me)); }
  return MISS;
}
