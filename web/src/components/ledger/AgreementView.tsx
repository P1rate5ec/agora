"use client";
import { useState } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async } from "@/components/ui";
import { ErrorLine, Next, State, Technical, fileName, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { ledger, type Agreement, type AgreementVersion, type Template } from "@/lib/api/ledger";
import { download } from "@/lib/browserCrypto";
import { formatAbsolute, formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { AgreementEditor } from "./AgreementEditor";
import { AgreementState } from "./Agreements";
import { ReportContent } from "@/components/ReportContent";

const who = (a: { people: Record<string, string> }, u: string) => a.people[u] ?? "Former member";
const names = (a: { people: Record<string, string> }, ids: string[]) => ids.map((u) => who(a, u)).join(", ");

function Text({ a, v, t }: { a: Agreement; v: AgreementVersion; t: Template }) {
  const keys = [...t.order.filter((k) => k in v.sections), ...Object.keys(v.sections).filter((k) => !t.order.includes(k)).sort()];
  return (
    <div className={s.doc}>
      {keys.map((k) => <div key={k}><h3>{t.labels[k] ?? k.replace(/^x_/, "")}</h3><p>{v.sections[k]}</p>{v.sections[k] === t.sections[k] && v.status === "draft" && <p className="small muted">Not filled in yet.</p>}</div>)}
      {v.authorship_order.length > 0 && <div><h3>Order of authors</h3><ol style={{ margin: 0, paddingLeft: 20 }}>{v.authorship_order.map((u) => <li key={u}>{who(a, u)}</li>)}</ol></div>}
    </div>
  );
}

function Compare({ a }: { a: Agreement }) {
  const nums = a.versions.map((v) => v.version);
  const [from, setFrom] = useState(String(a.active_version && a.active_version !== nums.at(-1) ? a.active_version : nums.at(-2)));
  const [to, setTo] = useState(String(nums.at(-1)));
  const cur = a.versions.at(-1)?.content_sha256;
  const diff = useApi(() => ledger.diff(a.id, Number(from), Number(to)), [a.id, from, to, cur]);
  const options = a.versions.map((v) => ({ value: String(v.version), label: `Version ${v.version}` }));
  return (
    <section className="card stack" aria-label="What changed">
      <h2 className="flush">What changed</h2>
      <div className={s.two}>
        <div className="field"><label htmlFor="d-from">From</label><Select id="d-from" value={from} onChange={setFrom} options={options} /></div>
        <div className="field"><label htmlFor="d-to">To</label><Select id="d-to" value={to} onChange={setTo} options={options} /></div>
      </div>
      <Async state={diff}>
        {(d) => (
          <div className="stack">
            {!d.changed && <p className="muted flush">These two versions say the same.</p>}
            {d.sections.map((x) => (
              <div key={x.key}><h3 className={s.title} style={{ fontSize: 14 }}>{x.label}</h3>
                <ul className={s.diff}>{x.lines.map((l, i) => <li key={i} className={l.op === "same" ? undefined : s[l.op]}>{l.op !== "same" && <span className="sr-only">{l.op === "added" ? "Added: " : "Removed: "}</span>}{l.text || "\u00a0"}</li>)}</ul></div>))}
            {d.authorship_order.changed && <p className="flush">Order of authors: {names(d, d.authorship_order.from) || "none"} → {names(d, d.authorship_order.to) || "none"}</p>}
            {d.parties.joined.length > 0 && <p className="flush">New in the agreement: {names(d, d.parties.joined)}</p>}
            {d.parties.left.length > 0 && <p className="flush">No longer part of it: {names(d, d.parties.left)}</p>}
          </div>
        )}
      </Async>
    </section>
  );
}

function Sign({ a, v, onChange }: { a: Agreement; v: AgreementVersion; onChange: (a: Agreement) => void }) {
  const [read, setRead] = useState(false);
  const { busy, error, run } = useAct();
  return (
    <section className="card stack" aria-label="Your signature">
      <h2 className="flush">Your signature</h2>
      <label className="check"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> I read version {v.version} and agree to it</label>
      <p className="small muted flush">You sign exactly the text shown on this page. If anyone changes a word, your signature is not carried over.</p>
      <ErrorLine text={error} />
      <div className={s.actions}>
        <button type="button" className="btn btn-primary" disabled={!read || busy} onClick={() => void run(async () => onChange((await ledger.sign(a.id, v.version, v.content_sha256)).agreement), "Signed")}>{busy ? "Signing…" : "Sign"}</button>
        <AskButton label="Ask for changes" className="" prompt="What should change?" submitLabel="Send back" required onSubmit={(r) => run(async () => onChange(await ledger.withdraw(a.id, r)), "Sent back as a draft").then(() => undefined)} />
      </div>
    </section>
  );
}

function nextStep(a: Agreement, v: AgreementVersion): string {
  if (a.former_member) return "You signed this while you were in the group. You keep your copy; you cannot change it any more.";
  if (a.status === "ended") return `Ended by ${who(a, a.ended_by ?? "")}${a.ended_at ? ` on ${formatDay(a.ended_at)}` : ""}.${a.end_reason ? ` Reason: ${a.end_reason}` : ""} Nothing in it can change any more.`;
  if (v.status === "draft") return v.returned ? `${who(a, v.returned.by)} asked for changes${v.returned.reason ? `: "${v.returned.reason}"` : "."} Edit the draft, then ask everyone to sign.` : "Anyone in the group can edit this draft. When it is ready, ask everyone to sign.";
  if (v.status === "proposed") {
    const open = v.parties.filter((p) => !v.signed_by.includes(p));
    return a.my_turn ? "Read the text below, then sign or ask for changes." : `Waiting for ${names(a, open)}. It counts once everyone has signed.${a.active_version ? " Until then the earlier signed version counts." : ""}`;
  }
  return "Signed by everyone and locked. To change something, start a new version; it needs every signature again.";
}

export function AgreementView({ a, t, onChange }: { a: Agreement; t: Template; onChange: (a: Agreement) => void }) {
  const [editing, setEditing] = useState(false);
  const [shown, setShown] = useState<number | null>(null);
  const { busy, error, run } = useAct();
  const cur = a.versions.find((v) => v.version === a.current_version) ?? a.versions.at(-1)!;
  const v = a.versions.find((x) => x.version === shown) ?? cur;
  const live = !a.former_member && a.status !== "ended";
  const act = (fn: () => Promise<Agreement>, done: string) => run(async () => { onChange(await fn()); setShown(null); }, done).then(() => undefined);
  const copy = () => run(async () => { const d = await ledger.document(a.id, v.version); download(new Blob([d.content], { type: d.media_type }), fileName(a.title, `-v${v.version}.txt`)); });
  const { joined, left } = a.membership_changes ?? { joined: [], left: [] };
  if (editing && cur.status === "draft") return <AgreementEditor a={a} v={cur} t={t} onCancel={() => setEditing(false)} onSaved={(x) => { onChange(x); setEditing(false); }} />;
  return (
    <div className="stack">
      <section className="card stack" aria-label="Status">
        <AgreementState a={a} />
        <Next>{nextStep(a, cur)}</Next>
        {live && (joined.length > 0 || left.length > 0) && <p className="notice" role="note">The group changed since this was written.{joined.length > 0 && ` ${names(a, joined)} joined and ${joined.length === 1 ? "is" : "are"} not part of it yet.`}{left.length > 0 && ` ${names(a, left)} left.`}{cur.status === "active" ? " Start a new version to include the people who are here now." : ""}</p>}
        <ErrorLine text={error} />
        <div className={s.actions}>
          {live && cur.status === "draft" && <button type="button" className="btn" onClick={() => setEditing(true)}>Edit the draft</button>}
          {live && cur.status === "draft" && <ConfirmButton label="Ask everyone to sign" danger={false} className="" yesLabel="Ask everyone" disabled={busy} question="Send it? The text is locked until someone asks for changes." onConfirm={() => act(() => ledger.propose(a.id), "Sent to everyone")} />}
          {live && cur.status === "proposed" && !a.my_turn && <AskButton label="Take it back to change it" className="" prompt="What should change?" submitLabel="Back to draft" onSubmit={(r) => act(() => ledger.withdraw(a.id, r), "Back to draft")} />}
          {live && cur.status === "active" && <AskButton label="Start a new version" className="" prompt="What changes, in one line" submitLabel="Start" onSubmit={(r) => act(() => ledger.amend(a.id, r), "New version started")} />}
          <button type="button" className="btn" disabled={busy} onClick={() => void copy()}>Download a copy</button>
        </div>
      </section>
      {a.versions.length > 1 && (
        <div className="field" style={{ maxWidth: 360 }}><label htmlFor="ag-ver">Version shown</label>
          <Select id="ag-ver" value={String(v.version)} onChange={(x) => setShown(Number(x))} options={[...a.versions].reverse().map((x) => ({ value: String(x.version),
            label: `Version ${x.version}: ${x.status === "active" ? "in force" : x.status === "proposed" ? "waiting for signatures" : x.status === "draft" ? "draft" : "replaced"}` }))} /></div>)}
      <section className="stack" aria-label={`Text of version ${v.version}`}>
        <h2 className="flush">The text</h2>
        {v.change_note && <p className="small muted flush">What changes: {v.change_note}</p>}
        <Text a={a} v={v} t={t} />
        <div><ReportContent surface="ledger:agreement" id={a.id} what="this agreement" /></div>
      </section>
      {a.my_turn && v === cur && <Sign a={a} v={cur} onChange={onChange} />}
      {v.status !== "draft" && (
        <section className="card stack" aria-label="Signatures">
          <h2 className="flush">Signatures</h2>
          <ul className={s.people}>{v.parties.map((p) => { const sig = v.signatures.find((x) => x.user_id === p); return <li key={p} className={s.person}><span>{who(a, p)}</span>{sig ? <State tone="ok" k="done">Signed <time dateTime={sig.signed_at} title={formatAbsolute(sig.signed_at)}>{formatDay(sig.signed_at)}</time></State> : <State tone="quiet" k="wait">Not yet</State>}</li>; })}</ul>
          {v.seal_id && <p className="small muted flush">The signed text and the signatures are sealed together, so a later change would show.</p>}
          <Technical rows={[["Fingerprint of the text", v.content_sha256], ["Fingerprint of the sealed record", v.sha256]]} />
        </section>)}
      {a.versions.length > 1 && <Compare a={a} />}
      {a.can_end && (
        <section className="card stack" aria-label="End the agreement"><h2 className="flush">End this agreement</h2>
          <p className="small muted flush">Anyone who is part of it may end it. Everyone is told. The signed versions stay readable.</p>
          <div><AskButton label="End it" danger prompt="Reason (the others see it)" submitLabel="End for everyone" onSubmit={(r) => act(() => ledger.end(a.id, r), "Agreement ended")} /></div></section>)}
      <p className="small muted">{a.disclaimer}</p>
    </div>
  );
}
