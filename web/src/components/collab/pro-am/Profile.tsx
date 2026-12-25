"use client";
import { useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { Skeleton, ErrorState } from "@/components/kit";
import { CREDITS, EQUIPMENT, proam, type AmateurProfile, type Equipment } from "@/lib/api/proam";
import { formatDay } from "@/lib/format";
import type { ApiState } from "@/lib/useApi";
import { Field, Problem, useAction, words } from "./common";

type Row = Equipment & { key: number };
let seq = 0;

function Form({ p, onSaved }: { p: AmateurProfile | null; onSaved: (p: AmateurProfile) => void }) {
  const [rows, setRows] = useState<Row[]>(() => (p?.equipment ?? []).map((e) => ({ ...e, detail: e.detail ?? "", key: ++seq })));
  const [saved, setSaved] = useState(false);
  const act = useAction();
  const change = (key: number, patch: Partial<Row>) => setRows(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  async function save(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    setSaved(false);
    const ok = await act.run(async () => onSaved(await proam.saveProfile({
      skills: words(s("skills")), equipment: rows.map(({ kind, detail }) => ({ kind, detail: detail.trim() })),
      region: s("region"), bio: s("bio"), visible: fd.get("visible") === "on",
    })));
    setSaved(ok);
  }
  return (
    <form className="stack" aria-label="My amateur profile" onSubmit={save}>
      <Field id="pr-region" label="Region" hint="Country, province or city only, e.g. CA-ON. Never an address or coordinates.">
        <input id="pr-region" name="region" maxLength={40} defaultValue={p?.region} />
      </Field>
      <h2>My equipment</h2>
      {rows.length === 0 && <p className="small muted">No equipment added yet.</p>}
      {rows.map((r, i) => (
        <fieldset key={r.key} className="row" aria-label={`Equipment ${i + 1}`}>
          <Field id={`eq-${r.key}`} label="Kind"><Select id={`eq-${r.key}`} value={r.kind} onChange={(kind) => change(r.key, { kind })} options={Object.entries(EQUIPMENT).map(([value, label]) => ({ value, label }))} /></Field>
          <Field id={`eqd-${r.key}`} label="Model or details"><input id={`eqd-${r.key}`} maxLength={200} value={r.detail} onChange={(e) => change(r.key, { detail: e.target.value })} /></Field>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>Remove</button>
        </fieldset>
      ))}
      {rows.length < 30 && <div className="row"><button type="button" className="btn btn-sm" onClick={() => setRows([...rows, { key: ++seq, kind: "telescope", detail: "" }])}>Add equipment</button></div>}
      <Field id="pr-skills" label="Skills (comma separated)"><input id="pr-skills" name="skills" defaultValue={p?.skills.join(", ")} /></Field>
      <Field id="pr-bio" label="About you (optional)"><textarea id="pr-bio" name="bio" maxLength={1000} defaultValue={p?.bio} /></Field>
      <label className="check"><input type="checkbox" name="visible" defaultChecked={p?.visible ?? true} /> Show my profile to researchers looking for help</label>
      <Problem error={act.error} />
      {saved && <p role="status">Profile saved.</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : "Save profile"}</button></div>
    </form>
  );
}

/** `state.data` is null when there is no profile yet. */
export function Profile({ state }: { state: ApiState<AmateurProfile | null> }) {
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (state.loading || state.data === undefined) return <Skeleton variant="card" count={2} label="Loading your profile" />;
  const p = state.data;
  return (
    <div className="stack">
      <Form p={p} onSaved={state.setData} />
      {p && (
        <section className="stack" aria-label="My record">
          <h2>My record</h2>
          <p className="small muted">{p.accepted_count} accepted {p.accepted_count === 1 ? "piece" : "pieces"} of work ({p.tier}). There is no leaderboard.</p>
          {p.record.length === 0 ? <p className="small muted">Accepted work appears here.</p> : (
            <ul>{p.record.map((c, i) => <li key={i}>{c.title} · {c.credit_type === "unreviewed" ? "Sent, never reviewed" : CREDITS[c.credit_type] ?? c.credit_type} · {formatDay(c.at)}
              {c.note && <span className="small muted"> {c.note}</span>}</li>)}</ul>
          )}
        </section>
      )}
    </div>
  );
}
