"use client";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { LICENSES, publishing } from "@/lib/api/publishing";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, SegmentedControl, Select } from "@/components/kit";
import type { PanelProps } from "./Workspace";
import { Problem, useAct } from "./parts";

const lines = (t: string) => t.split("\n").map((x) => x.trim()).filter(Boolean);
const commas = (t: string) => t.split(",").map((x) => x.trim()).filter(Boolean);

function Facts({ m }: PanelProps) {
  const row = (k: string, v: string | string[]) => (v.length ? <div><dt>{k}</dt><dd>{Array.isArray(v) ? (v.length > 1 ? <ul>{v.map((x) => <li key={x}>{x}</li>)}</ul> : v[0]) : <span className="pub-plain">{v}</span>}</dd></div> : null);
  return (
    <section className="card stack" aria-label="Details">
      <SectionHeading>Details</SectionHeading>
      <dl className="kv">{row("Abstract", m.abstract)}{row("Keywords", m.keywords.join(", "))}{row("Licence", LICENSES.find((l) => l.value === m.license)?.label ?? m.license)}{row("Funding", m.funding)}{row("References", m.references)}</dl>
    </section>
  );
}

function Form({ m, onChange }: PanelProps) {
  const { busy, error, run } = useAct();
  const [f, setF] = useState({ title: m.title, abstract: m.abstract, format: m.format as string, license: m.license, keywords: m.keywords.join(", "), funding: m.funding.join("\n"), references: m.references.join("\n") });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => onChange(await publishing.update(m.id, { title: f.title.trim(), abstract: f.abstract.trim(), format: f.format, license: f.license, keywords: commas(f.keywords), funding: lines(f.funding), references: lines(f.references) })), "Details saved");
  };
  return (
    <form className="card stack" onSubmit={save} aria-label="Details">
      <SectionHeading>Details</SectionHeading>
      <div className="field"><label htmlFor="d-title">Title</label><input id="d-title" value={f.title} maxLength={300} required onChange={set("title")} /></div>
      <div className="field"><label htmlFor="d-abs">Abstract</label><textarea id="d-abs" rows={6} value={f.abstract} onChange={set("abstract")} /><p className="hint">A short summary. Needed before the authors can confirm.</p></div>
      <div className="field"><label htmlFor="d-key">Keywords</label><input id="d-key" value={f.keywords} onChange={set("keywords")} /><p className="hint">Separate them with commas.</p></div>
      <div className="field"><label htmlFor="d-lic">Licence</label><Select id="d-lic" value={f.license} onChange={(v) => setF({ ...f, license: v })} options={LICENSES} /></div>
      <div className="field"><span className="pub-label">Written in</span><SegmentedControl label="Written in" value={f.format} onChange={(v) => setF({ ...f, format: v })} options={[{ value: "markdown", label: "Plain text" }, { value: "latex", label: "LaTeX" }]} /></div>
      <div className="field"><label htmlFor="d-fund">Funding</label><textarea id="d-fund" rows={2} value={f.funding} onChange={set("funding")} /><p className="hint">One funder or grant per line.</p></div>
      <div className="field"><label htmlFor="d-ref">References</label><textarea id="d-ref" rows={6} value={f.references} onChange={set("references")} /><p className="hint">One per line, with the DOI if there is one.</p></div>
      {m.status === "ready" && <p className="notice" role="note">Changing these details asks every author to confirm again{m.deposits.some((d) => d.status === "package_prepared") ? ", and files prepared for another archive have to be prepared again" : ""}.</p>}
      <Problem text={error} />
      <div><button className="btn btn-primary" disabled={busy || !f.title.trim()}>{busy ? "Saving…" : "Save details"}</button></div>
    </form>
  );
}

function Withdraw({ m, onChange }: PanelProps) {
  const { busy, error, run } = useAct();
  const [reason, setReason] = useState("");
  return (
    <section className="card stack" aria-label="Withdraw this paper">
      <SectionHeading>Withdraw this paper</SectionHeading>
      <p>For a serious mistake that makes the paper wrong. It stays online, marked as withdrawn with your reason, and open reviews end. This cannot be undone.</p>
      <div className="field"><label htmlFor="d-why">Reason, shown in public</label><textarea id="d-why" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <Problem text={error} />
      <div><ConfirmButton label="Withdraw the paper" disabled={busy || reason.trim().length < 10} question="Mark this paper as withdrawn for good?" yesLabel="Withdraw it" onConfirm={async () => { await run(async () => onChange(await publishing.withdraw(m.id, reason.trim())), "The paper is marked as withdrawn"); }} /></div>
    </section>
  );
}

export function DetailsPanel(p: PanelProps) {
  const { m } = p;
  const router = useRouter();
  const { error, run } = useAct();
  return (
    <div className="stack">
      {m.can.includes("edit") ? <Form {...p} /> : <Facts {...p} />}
      {m.can.includes("withdraw") && <Withdraw {...p} />}
      {m.can.includes("delete") && (
        <section className="card stack" aria-label="Delete this draft">
          <SectionHeading>Delete this draft</SectionHeading>
          <p>Removes the text and every version for the whole group. This cannot be undone.</p>
          <Problem text={error} />
          <div><ConfirmButton label="Delete the draft" question="Delete this manuscript and all its versions?" yesLabel="Delete it" onConfirm={async () => { if (await run(() => publishing.remove(m.id), "Draft deleted")) router.push("/publishing"); }} /></div>
        </section>
      )}
    </div>
  );
}
