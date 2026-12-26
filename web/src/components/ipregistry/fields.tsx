"use client";
import { useState } from "react";
import { Avatar } from "@/components/kit/Avatar";
import { Select } from "@/components/kit/Select";
import { Choices, Field, State } from "@/components/evidence/parts";
import { PeoplePicker, usePeople, type Person } from "@/components/evidence/PeoplePicker";
import s from "@/components/evidence/evidence.module.css";
import type { ContributorIn, Licence, OwnerIn, PersonState, TermsIn, Visibility } from "@/lib/api/ipregistry";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";

export function PersonTag({ state }: { state: PersonState }) {
  return state === "confirmed" ? <State tone="ok" k="done">Confirmed</State> : state === "waiting" ? <State tone="quiet" k="wait">Asked, no answer yet</State> : <State tone="quiet" k="person">Name only</State>;
}

export interface Seen { visibility: Visibility; group_id: string; understood: boolean }
export const seenProblem = (v: Seen, was?: Visibility) => (v.visibility === "group" && !v.group_id ? "Choose the group." : v.visibility === "public" && was !== "public" && !v.understood ? "Read the note about patents and tick the box before making this public." : null);

/** Who can see it. Going public always shows the patent note first. */
/** `fixedGroup`: a title belongs to one group (or, when null, to none), chosen when it was made. */
export function VisibilityFields({ value, onChange, warning, was, name = "ip-vis", fixedGroup }: {
  value: Seen; onChange: (v: Seen) => void; warning: string; was?: Visibility; name?: string; fixedGroup?: string | null;
}) {
  const mine = useApi(() => groups.mine(), []);
  return (
    <div className="stack">
      <Choices legend="Who can see it?" name={name} value={value.visibility} onChange={(visibility) => onChange({ ...value, visibility, understood: false })} options={[
        { value: "private", label: "Only the people on it" }, ...(fixedGroup === null ? [] : [{ value: "group" as const, label: fixedGroup ? "Its group" : "A group", disabled: mine.data?.length === 0 }]),
        { value: "public", label: "Every member of Agora", hint: "Counts as publishing." }]} />
      {value.visibility === "group" && !fixedGroup && <Field id={`${name}-g`} label="Group"><Select id={`${name}-g`} value={value.group_id} onChange={(group_id) => onChange({ ...value, group_id })} options={(mine.data ?? []).map((g) => ({ value: g.id, label: g.name }))} /></Field>}
      {value.visibility === "public" && was !== "public" && (
        <div className="alert alert-warning stack" role="note"><strong>Before you make this public</strong><p className="flush">{warning}</p>
          <label className="check"><input type="checkbox" checked={value.understood} onChange={(e) => onChange({ ...value, understood: e.target.checked })} /> I understand, make it public</label></div>)}
    </div>
  );
}

const yes = (l: Licence) => [l.commercial === true && "commercial use", l.derivatives === true && "changes"].filter(Boolean).join(" and ");
const PLAIN_NAME: Record<string, string> = { custom: "My own words", "research-only": "Research only", "commercial-field": "Commercial, one field only" };

/** One-tap licences. Agora shows what each allows and does not recommend one. */
export function LicencePicker({ value, onChange, options, custom, onCustom, name = "ip-lic" }: {
  value: string; onChange: (k: string) => void; options: Record<string, Licence | string>; custom: string; onCustom: (t: string) => void; name?: string;
}) {
  return (
    <div className="stack">
      <Choices legend="What may others do with it?" name={name} value={value} onChange={onChange} options={Object.entries(options).map(([k, l]) => ({ value: k, label: PLAIN_NAME[k] ?? (typeof l === "string" ? l : l.name),
        hint: k === "custom" ? "Write the terms yourself." : typeof l === "string" ? undefined : `${l.summary}${yes(l) ? ` Allows ${yes(l)}.` : ""}` }))} />
      {value === "custom" && <Field id={`${name}-t`} label="Your terms" hint="Say who may use it, for what, and whether they must name you."><textarea id={`${name}-t`} rows={4} maxLength={50_000} value={custom} onChange={(e) => onCustom(e.target.value)} aria-describedby={`${name}-t-hint`} /></Field>}
      <p className="small muted flush">These are templates and short summaries, not legal advice.{typeof options[value] === "object" && (options[value] as Licence).official_url && <> <a href={(options[value] as Licence).official_url!} target="_blank" rel="noreferrer">Read the full text</a></>}</p>
    </div>
  );
}

export interface Named { user_id: string | null; name: string; roles: string }
export const toContributors = (rows: Named[]): ContributorIn[] => rows.map((r) => ({ user_id: r.user_id, name: r.user_id ? "" : r.name, roles: r.roles.split(",").map((x) => x.trim()).filter(Boolean) }));

/** People with an account (they are asked to confirm) and people without one (name only). */
export function ContributorFields({ value, onChange, meId }: { value: Named[]; onChange: (v: Named[]) => void; meId?: string }) {
  const [other, setOther] = useState("");
  const add = () => { const name = other.trim(); if (name && !value.some((r) => !r.user_id && r.name.toLowerCase() === name.toLowerCase())) onChange([...value, { user_id: null, name, roles: "" }]); setOther(""); };
  return (
    <fieldset className={s.group}>
      <legend className={s.legend}>Who worked on it (optional)</legend>
      {value.length > 0 && <ul className={s.people}>{value.map((r, i) => (
        <li key={r.user_id ?? `n:${r.name}`} className="stack" style={{ gap: 6 }}>
          <span className={s.person}><Avatar name={r.name} size="sm" /><span>{r.user_id === meId ? "You" : r.name}</span><button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove ${r.name}`} onClick={() => onChange(value.filter((_, j) => j !== i))}>Remove</button></span>
          <input type="text" aria-label={`What ${r.name} did`} placeholder="What they did, for example: data, analysis" maxLength={300} value={r.roles} onChange={(e) => onChange(value.map((x, j) => (j === i ? { ...x, roles: e.target.value } : x)))} />
        </li>))}</ul>}
      <PeoplePicker label="Add a member" value={[]} exclude={value.flatMap((r) => (r.user_id ? [r.user_id] : []))} hint="They are asked to confirm. Until then only the people on the page see their name." onChange={(p) => onChange([...value, ...p.map((x) => ({ ...x, roles: "" }))])} />
      <Field id="ip-other" label="Or someone without an account"><div className={s.actions}><input id="ip-other" type="text" maxLength={200} value={other} onChange={(e) => setOther(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} style={{ flex: "1 1 160px" }} /><button type="button" className="btn btn-sm" onClick={add}>Add name</button></div></Field>
    </fieldset>
  );
}

export interface ShareRow { user_id: string | null; name: string; percent: string; basis: string }
export const bps = (p: string) => Math.round(Number(p.replace(",", ".")) * 100);
export const percent = (b: number) => `${Number((b / 100).toFixed(2))}`;
export const shareTotal = (rows: ShareRow[]) => rows.reduce((n, r) => n + (Number.isFinite(bps(r.percent)) ? bps(r.percent) : 0), 0);
export function shareProblem(rows: ShareRow[]): string | null {
  if (!rows.length) return "Add at least one owner.";
  if (rows.some((r) => !Number.isFinite(bps(r.percent)) || bps(r.percent) < 0)) return "Every share must be a number.";
  const t = shareTotal(rows);
  return t === 10_000 ? null : `The shares add up to ${percent(t)}%. They have to make 100%.`;
}
export const toOwners = (rows: ShareRow[]): OwnerIn[] => rows.map((r) => ({ user_id: r.user_id, name: r.user_id ? "" : r.name, share_bps: bps(r.percent), basis: r.basis }));

/** Claimed shares in percent. */
export function ShareFields({ value, onChange, groupId }: { value: ShareRow[]; onChange: (v: ShareRow[]) => void; groupId?: string }) {
  const [other, setOther] = useState("");
  const set = (i: number, p: Partial<ShareRow>) => onChange(value.map((r, j) => (j === i ? { ...r, ...p } : r)));
  const even = () => { const each = Math.floor(10_000 / value.length); onChange(value.map((r, i) => ({ ...r, percent: percent(i ? each : 10_000 - each * (value.length - 1)) }))); };
  const addName = () => { const name = other.trim(); if (name) onChange([...value, { user_id: null, name, percent: "0", basis: "" }]); setOther(""); };
  const total = shareTotal(value);
  return (
    <fieldset className={s.group}>
      <legend className={s.legend}>Claimed shares</legend>
      <ul className={s.people}>{value.map((r, i) => (
        <li key={r.user_id ?? `n:${r.name}${i}`} className="stack" style={{ gap: 6 }}>
          <span className={s.shareRow}><span>{r.name}{!r.user_id && <span className="muted small"> (name only)</span>}</span>
            <span className={s.actions} style={{ flexWrap: "nowrap", gap: 4 }}><input type="text" inputMode="decimal" aria-label={`Share of ${r.name} in percent`} value={r.percent} onChange={(e) => set(i, { percent: e.target.value })} style={{ width: "100%" }} />%</span></span>
          <span className={s.actions} style={{ flexWrap: "nowrap" }}><input type="text" style={{ flex: 1, minWidth: 0 }} aria-label={`Why ${r.name} has a share`} placeholder="Why (optional)" maxLength={300} value={r.basis} onChange={(e) => set(i, { basis: e.target.value })} />
            {value.length > 1 && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove ${r.name}`} onClick={() => onChange(value.filter((_, j) => j !== i))}>Remove</button>}</span>
        </li>))}</ul>
      <p className={`small flush ${total === 10_000 ? s.ok : s.warn}`} role="status">Together {percent(total)}%{total === 10_000 ? "" : ", it has to be 100%"}</p>
      {value.length > 1 && <div><button type="button" className="btn btn-sm" onClick={even}>Split evenly</button></div>}
      <PeoplePicker label="Add an owner" value={[]} groupId={groupId} exclude={value.flatMap((r) => (r.user_id ? [r.user_id] : []))} hint="They are asked to confirm their share." onChange={(p: Person[]) => onChange([...value, ...p.map((x) => ({ ...x, percent: "0", basis: "" }))])} />
      <Field id="ip-own-other" label="Or a person or institution without an account"><div className={s.actions}><input id="ip-own-other" type="text" maxLength={200} value={other} onChange={(e) => setOther(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addName(); } }} style={{ flex: "1 1 160px" }} /><button type="button" className="btn btn-sm" onClick={addName}>Add name</button></div></Field>
    </fieldset>
  );
}

export interface TermsForm { key: string; field: string; until: string; text: string; commercial: string; derivatives: string }
export const emptyTerms: TermsForm = { key: "CC-BY-4.0", field: "", until: "", text: "", commercial: "", derivatives: "" };
export function termsProblem(t: TermsForm): string | null {
  return t.key === "commercial-field" && !t.field.trim() ? "Name the field in which it may be used." : t.key === "custom" && !t.text.trim() ? "Write your terms." : null;
}
export function toTerms(t: TermsForm): TermsIn {
  const said = Object.fromEntries((["commercial", "derivatives"] as const).filter((k) => t[k]).map((k) => [k, t[k] === "yes"]));
  return { licence_key: t.key, field_of_use: t.key === "commercial-field" ? t.field.trim() : null, expires_on: t.until || null, custom_text: t.key === "custom" ? t.text : null, declared: t.key === "custom" && Object.keys(said).length ? said : null };
}
export function TermsFields({ value: v, onChange, licences }: { value: TermsForm; onChange: (v: TermsForm) => void; licences: Record<string, Licence> }) {
  const ask = (k: "commercial" | "derivatives", label: string) => <Field id={`ip-d-${k}`} label={label}><Select id={`ip-d-${k}`} value={v[k]} onChange={(x) => onChange({ ...v, [k]: x })} options={[{ value: "", label: "Not said" }, { value: "yes", label: "Yes" }, { value: "no", label: "No" }]} /></Field>;
  return (
    <div className="stack">
      <LicencePicker name="ip-terms" value={v.key} onChange={(key) => onChange({ ...v, key })} options={licences} custom={v.text} onCustom={(text) => onChange({ ...v, text })} />
      {v.key === "commercial-field" && <Field id="ip-field" label="Field of use" hint="For example: plant breeding."><input id="ip-field" type="text" maxLength={300} value={v.field} onChange={(e) => onChange({ ...v, field: e.target.value })} aria-describedby="ip-field-hint" /></Field>}
      {v.key === "custom" && <div className={s.two}>{ask("commercial", "Commercial use allowed?")}{ask("derivatives", "Changes allowed?")}</div>}
      <Field id="ip-until" label="Ends on (optional)"><input id="ip-until" type="date" min={new Date().toISOString().slice(0, 10)} value={v.until} onChange={(e) => onChange({ ...v, until: e.target.value })} /></Field>
    </div>
  );
}
export { usePeople };
