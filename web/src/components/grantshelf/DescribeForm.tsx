"use client";
import { useState, type FormEvent } from "react";
import { grantshelf, type Audience, type OwnGrant, type Scope } from "@/lib/api/grantshelf";
import { Select, SwitchRow } from "@/components/kit";
import { message, SCOPES, STAGES } from "./shared";

/** What strangers can find: the description, who may find it, and whether the pen name shows. With `grant`: change it. */
export function DescribeForm({ grant, onDone, onCancel }: { grant?: OwnGrant; onDone: (g: OwnGrant) => void; onCancel?: () => void }) {
  const [scope, setScope] = useState<Scope>(grant?.audience.scope ?? "everyone");
  const [stages, setStages] = useState<string[]>(grant?.audience.career_stages ?? []);
  const [pen, setPen] = useState(grant?.show_lender === "pen_name");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const id = grant?.id ?? "new";

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    setErr(null);
    if (scope === "career_stage" && !stages.length) { setErr("Choose at least one career stage"); return; }
    const audience: Audience = scope === "career_stage" ? { scope, career_stages: stages }
      : scope === "field" ? { scope, fields: grant?.audience.fields ?? [] } : { scope };
    const common = { audience, show_lender: pen ? "pen_name" : "anonymous", score_band: s("score_band") || null };
    setBusy(true);
    try {
      onDone(grant ? await grantshelf.change(grant.id, common)
        : await grantshelf.add({ ...common, funder: s("funder"), scheme: s("scheme"), year: Number(s("year")), field: s("field"), outcome: s("outcome") }));
    } catch (x) {
      setErr(message(x));
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={save} aria-label={grant ? "Change who can find it" : "Describe your application"}>
      {!grant && (
        <>
          <p className="small muted">This description is not encrypted: people search in it.</p>
          <div className="grant-fields">
            <div className="field"><label htmlFor="ga-funder">Funder</label><input id="ga-funder" name="funder" type="text" required maxLength={200} /></div>
            <div className="field"><label htmlFor="ga-scheme">Scheme</label><input id="ga-scheme" name="scheme" type="text" required maxLength={200} /></div>
            <div className="field"><label htmlFor="ga-year">Year</label><input id="ga-year" name="year" type="number" required min={1990} max={new Date().getFullYear() + 1} /></div>
            <div className="field"><label htmlFor="ga-field">Field</label><input id="ga-field" name="field" type="text" required maxLength={200} /></div>
            <div className="field"><label htmlFor="ga-outcome">Outcome</label>
              <Select id="ga-outcome" name="outcome" options={[{ value: "funded", label: "Funded" }, { value: "not_funded", label: "Not funded" }]} /></div>
          </div>
        </>
      )}
      <div className="field"><label htmlFor={`gb-${id}`}>Score or rank (optional)</label>
        <input id={`gb-${id}`} name="score_band" type="text" maxLength={100} defaultValue={grant?.score_band ?? ""} placeholder="For example: top 20%" /></div>
      <div className="field"><label htmlFor={`gs-${id}`}>Who can find it</label>
        <Select id={`gs-${id}`} value={scope} onChange={(v) => setScope(v as Scope)} options={Object.entries(SCOPES).map(([value, label]) => ({ value, label }))} /></div>
      {scope === "career_stage" && (
        <fieldset className="stack">
          <legend className="small">Career stages</legend>
          {Object.entries(STAGES).map(([k, label]) => (
            <label key={k} className="check"><input type="checkbox" checked={stages.includes(k)} onChange={() => setStages((x) => (x.includes(k) ? x.filter((y) => y !== k) : [...x, k]))} /> <span>{label}</span></label>
          ))}
        </fieldset>
      )}
      <SwitchRow label="Show my pen name" hint="Only if you have a pen name. Otherwise it says the lender stays anonymous. Your real name never shows." checked={pen} onChange={(e) => setPen(e.target.checked)} />
      <p role="note" className="alert alert-warning small">Anonymous has limits. Funder, scheme, year and outcome together can point to you, above all for small schemes or published award lists
        {scope === "connections" ? ", and your connections will know that one of their connections lent it" : ""}.</p>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        <button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : grant ? "Save" : "Continue"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
