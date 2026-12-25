"use client";
import { useMemo, useState } from "react";
import { Select } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import type { Claim, ClaimCatalogue, ClaimKind, ClaimParams } from "@/lib/api/lookthenpay";
import { CLAIM_HELP, describeClaim, freeId, OFFERED } from "./claims";
import { ClaimList } from "./ClaimList";
import { asNumber, keeps, suggest, type Look } from "./fileCheck";

const same = (a: Pick<Claim, "kind" | "params">, b: Pick<Claim, "kind" | "params">) => a.kind === b.kind && describeClaim(a) === describeClaim(b);

/** Typed settings to claim params; a string is a message for the member. */
export function readParams(kind: ClaimKind, spec: string[], v: Record<string, string>, picked: string[]): ClaimParams | string {
  const out: ClaimParams = {};
  for (const raw of spec) {
    const optional = raw.endsWith("?");
    const key = raw.replace("?", "") as keyof ClaimParams;
    const text = (v[key] ?? "").trim();
    if (key === "columns") {
      const cols = picked.length ? picked : text.split(",").map((x) => x.trim()).filter(Boolean);
      if (cols.length) out.columns = [...new Set(cols)];
      else if (!optional) return "Name at least one column.";
      if (cols.length > 50) return "Choose at most 50 columns.";
    } else if (key === "values") {
      const values = [...new Set(text.split("\n").map((x) => x.trim()).filter(Boolean))];
      if (!values.length) return "Write at least one allowed value.";
      if (values.length > 50) return "Write at most 50 values.";
      out.values = values;
    } else if (key === "min" || key === "max") {
      if (!text) { if (optional) continue; return "Fill in the number."; }
      const n = asNumber(text.replace(/,(?=\d{3}(\D|$))/g, ""));
      if (n === null) return "Write a number, for example 1200 or 0.95.";
      if (kind.startsWith("row_count") && (!Number.isInteger(n) || n < 0)) return "The number of rows is a whole number.";
      out[key] = n;
    } else if (!text) return key === "column" ? "Choose a column." : key === "metric" ? "Write the name of the result." : "Choose one.";
    else (out as Record<string, unknown>)[key] = text;
  }
  if (kind === "column_range" && out.min === undefined && out.max === undefined) return "Fill in the lowest value, the highest value, or both.";
  if (kind === "column_range" && out.min !== undefined && out.max !== undefined && out.min > out.max) return "The lowest value is above the highest value.";
  return out;
}

function ClaimForm({ cat, look, onAdd, onClose }: { cat: ClaimCatalogue; look: Look | null; onAdd: (c: Pick<Claim, "kind" | "params">) => string | null; onClose: () => void }) {
  const [kind, setKind] = useState<ClaimKind>("row_count_at_least");
  const [v, setV] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<string[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const spec = cat.claims.find((c) => c.kind === kind)?.params ?? [];
  const set = (k: string) => (x: string) => { setErr(null); setV((old) => ({ ...old, [k]: x })); };
  const columns = look?.columns ?? [];
  const has = (k: string) => spec.some((s) => s.replace("?", "") === k);
  const optional = (k: string) => spec.includes(`${k}?`);
  function add() {
    const params = readParams(kind, spec, v, picked);
    const problem = typeof params === "string" ? params : onAdd({ kind, params });
    if (problem) setErr(problem); else onClose();
  }
  const number = (k: "min" | "max", label: string) => has(k) && (
    <div className="field"><label htmlFor={`cl-${k}`}>{label}{optional(k) ? " (optional)" : ""}</label>
      <input id={`cl-${k}`} inputMode="decimal" autoComplete="off" value={v[k] ?? ""} onChange={(e) => set(k)(e.target.value)} /></div>);
  return (
    <div className="card stack" role="group" aria-label="Add a claim">
      <div className="field"><label htmlFor="cl-kind">What do you promise?</label>
        <Select id="cl-kind" value={kind} onChange={(x) => { setKind(x as ClaimKind); setV({}); setPicked([]); setErr(null); }}
          options={cat.claims.filter((c) => OFFERED.includes(c.kind)).map((c) => ({ value: c.kind, label: c.label }))} />
        <span className="hint">{CLAIM_HELP[kind]}</span></div>
      {has("columns") && (columns.length ? (
        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}><legend>Columns{optional("columns") ? " (optional)" : ""}</legend>
          <div className="deal-checks">{columns.map((c, i) => (
            <label key={i} className="check"><input type="checkbox" checked={picked.includes(c)} onChange={(e) => { setErr(null); setPicked(e.target.checked ? [...picked, c] : picked.filter((x) => x !== c)); }} /> <span>{c}</span></label>))}</div></fieldset>
      ) : (
        <div className="field"><label htmlFor="cl-columns">Columns, separated by commas{optional("columns") ? " (optional)" : ""}</label>
          <input id="cl-columns" autoComplete="off" value={v.columns ?? ""} onChange={(e) => set("columns")(e.target.value)} /></div>))}
      {has("column") && (
        <div className="field"><label htmlFor="cl-column">Column</label>
          {columns.length ? <Select id="cl-column" value={v.column ?? ""} onChange={set("column")} placeholder="Choose a column" options={columns.map((c) => ({ value: c, label: c }))} />
            : <input id="cl-column" autoComplete="off" value={v.column ?? ""} onChange={(e) => set("column")(e.target.value)} />}</div>)}
      {has("metric") && <div className="field"><label htmlFor="cl-metric">Name of the result</label><input id="cl-metric" autoComplete="off" value={v.metric ?? ""} onChange={(e) => set("metric")(e.target.value)} /></div>}
      {has("type") && <div className="field"><label htmlFor="cl-type">Every value is</label><Select id="cl-type" value={v.type ?? ""} onChange={set("type")} placeholder="Choose a type" options={cat.types} /></div>}
      {has("format") && <div className="field"><label htmlFor="cl-format">Type of file</label><Select id="cl-format" value={v.format ?? ""} onChange={set("format")} placeholder="Choose a type" options={cat.formats} /></div>}
      {has("values") && <div className="field"><label htmlFor="cl-values">Allowed values, one per line</label><textarea id="cl-values" rows={4} value={v.values ?? ""} onChange={(e) => set("values")(e.target.value)} /></div>}
      {number("min", kind.startsWith("row_count") ? "Number of rows" : "Lowest value")}
      {number("max", kind.startsWith("row_count") ? "Number of rows" : "Highest value")}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row"><button type="button" className="btn btn-primary btn-sm" onClick={add}>Add this claim</button><button type="button" className="btn btn-sm btn-ghost" onClick={onClose}>Cancel</button></div>
    </div>
  );
}

/** The promises of a listing, tested against the chosen file on this device when there is one. */
export function ClaimBuilder({ cat, claims, onChange, look, sha256 }: { cat: ClaimCatalogue; claims: Claim[]; onChange: (c: Claim[]) => void; look: Look | null; sha256: string }) {
  const [adding, setAdding] = useState(false);
  const results = useMemo(() => (look ? Object.fromEntries(claims.map((c) => [c.id, keeps(c, look, sha256)])) : undefined), [claims, look, sha256]);
  const offers = useMemo(() => (look ? suggest(look) : []), [look]).filter((s) => !claims.some((c) => same(c, s)));
  const full = claims.length >= cat.max_claims;
  const add = (c: Pick<Claim, "kind" | "params">): string | null => {
    if (claims.some((x) => same(x, c))) return "This claim is already on the list.";
    onChange([...claims, { id: freeId(claims), kind: c.kind, params: c.params }]);
    return null;
  };
  const failed = results ? Object.values(results).filter((r) => r === false).length : 0;
  return (
    <div className="stack">
      {claims.length > 0 && (
        <ClaimList claims={claims.map((c) => ({ ...c, text: undefined }))} results={results} label="Your claims" words={["Your file passes", "Your file fails"]}
          action={(c) => <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove: ${describeClaim(c)}`} onClick={() => onChange(claims.filter((x) => x.id !== c.id))}>Remove</button>} />)}
      {failed > 0 && <p role="alert" className="alert alert-error">Your file does not keep {failed === 1 ? "one of these claims" : `${failed} of these claims`}. A sale would end with the buyer&apos;s money returned. Remove or change it.</p>}
      {offers.length > 0 && !full && (
        <div className="stack" role="group" aria-label="Suggested claims">
          <p className="small muted" style={{ margin: 0 }}>True for the file you chose. Tap to promise it:</p>
          <div className="deal-chips">{offers.map((s) => <button key={describeClaim(s)} type="button" className="btn btn-sm" onClick={() => add(s)}><span aria-hidden="true">+</span> {describeClaim(s)}</button>)}</div>
        </div>)}
      {adding ? <ClaimForm cat={cat} look={look} onAdd={add} onClose={() => setAdding(false)} />
        : full ? <p className="small muted">A listing can make at most {cat.max_claims} claims.</p>
          : <div><button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Write a claim</button></div>}
    </div>
  );
}
