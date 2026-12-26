"use client";
import { useId, useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { TabProps } from "./CoopView";
import { coops, type GrantedLicence, type Preview, type Statement, type Version } from "./client";
import { Fingerprint, LIST, Part, Problem, useAction } from "./parts";
import { PROOF, VERSION_WORD, groupName, hundredths, licenceName, money, mySeat, percent } from "./words";
import { ReportContent } from "@/components/ReportContent";

const CURRENCIES = ["CAD", "USD", "EUR", "GBP", "CHF", "AUD"];

export function ModelsTab({ coop, changed, go }: TabProps) {
  const versions = useApi(() => coops.versions(coop.id), [coop.id]);
  const licences = useApi(() => coops.licences(coop.id), [coop.id]);
  const statements = useApi(() => coops.statements(coop.id), [coop.id]);
  const asked = () => { changed(); go("votes"); };
  const number = (id: string) => versions.data?.find((v) => v.id === id)?.version ?? "?";
  const canAsk = coop.status === "active" && !!mySeat(coop);
  return (
    <div className="stack">
      <Async state={versions} empty={(d) => !d.length} emptyState={<EmptyState title="No model yet" text="A model version appears here when a training round is finished and checked." />}>
        {(rows) => <ul className="stack" style={LIST}>{[...rows].reverse().map((v) => <VersionCard key={v.id} v={v} coop={coop} canAsk={canAsk} asked={asked} after={versions.reload} />)}</ul>}
      </Async>
      {licences.error && <Problem text={licences.error} />}
      {!!licences.data?.length && (
        <Part title="Licences given to others"><ul className="stack" style={LIST}>
          {licences.data.map((l) => <LicenceRow key={l.id} l={l} version={number(l.version_id)} canAsk={canAsk} coopId={coop.id} asked={asked} />)}
        </ul></Part>
      )}
      {statements.error && <Problem text={statements.error} />}
      {!!statements.data?.length && (
        <Part title="Income statements"><ul className="stack" style={LIST}>
          {statements.data.map((s) => <StatementRow key={s.id} s={s} version={number(s.version_id)} coop={coop} />)}
        </ul></Part>
      )}
    </div>
  );
}

function VersionCard({ v, coop, canAsk, asked, after }: { v: Version; coop: TabProps["coop"]; canAsk: boolean; asked: () => void; after: () => void }) {
  const { busy, error, act } = useAction();
  const [form, setForm] = useState<"licence" | "income" | null>(null);
  const terms = v.terms?.licence_text;
  return (
    <li><Part title={`Version ${v.version}`} actions={<StatusTag status={v.status} label={VERSION_WORD[v.status]} />}>
      <p className="small muted">Recorded on {formatDay(v.created_at)}. {PROOF[v.evidence.kind ?? ""] ?? ""}</p>
      {v.evidence.simulated && <p className="notice" role="note">Test mode: the training place was a stand-in, so no real training stands behind this version.</p>}
      <table className="small" style={{ borderCollapse: "collapse", width: "100%", maxWidth: 480 }}>
        <caption className="small muted" style={{ textAlign: "left", paddingBottom: 6 }}>Who owns this version</caption>
        <tbody>
          {Object.entries(v.shares_bps).map(([g, b]) => <tr key={g}><th scope="row" style={{ textAlign: "left", fontWeight: 400, padding: "4px 0" }}>{groupName(coop, g)}</th><td style={{ textAlign: "right" }}>{percent(b)}</td></tr>)}
          <tr><th scope="row" style={{ textAlign: "left", padding: "4px 0" }}>Together</th><td style={{ textAlign: "right" }}><strong>{percent(v.shares_total_bps)}</strong></td></tr>
        </tbody>
      </table>
      {v.status === "released" && <p className="small" style={{ overflowWrap: "anywhere" }}><strong>Licence:</strong> {licenceName(v.licence)}{terms ? `. ${terms}` : ""}</p>}
      <Fingerprint value={v.sha256} label="Fingerprint of the model" />
      <Problem text={error} />
      {v.status === "released" && (v.ip_record_id
        ? <p className="small muted">Listed in the idea and work registry.</p>
        : canAsk && <div className="row"><span className="small muted">Not listed in the idea and work registry yet.</span>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => coops.register(v.id)).then((ok) => { if (ok) after(); })}>Try again</button></div>)}
      {canAsk && v.status === "trained" && <div><ConfirmButton danger={false} label="Ask to release it" question="Open a vote to release this version? Shares and licence are fixed when it passes." yesLabel="Open the vote"
        onConfirm={async () => { if (await act(() => coops.propose(coop.id, "release_model", { version_id: v.id }))) asked(); }} /></div>}
      {canAsk && v.status === "released" && !form && (
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => setForm("licence")}>License it to someone</button>
          <button type="button" className="btn btn-sm" onClick={() => setForm("income")}>Split income</button>
        </div>
      )}
      {form === "licence" && <LicenceForm v={v} coopId={coop.id} asked={asked} close={() => setForm(null)} />}
      {form === "income" && <IncomeForm v={v} coop={coop} asked={asked} close={() => setForm(null)} />}
    </Part></li>
  );
}

function LicenceForm({ v, coopId, asked, close }: { v: Version; coopId: string; asked: () => void; close: () => void }) {
  const id = useId();
  const [who, setWho] = useState("");
  const [terms, setTerms] = useState("");
  const { busy, error, setError, act } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!who.trim() || !terms.trim()) return setError("Say who gets the licence and on what terms.");
    if (await act(() => coops.propose(coopId, "license_outsider", { version_id: v.id, licensee: who.trim(), terms: terms.trim() }))) asked();
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label={`License version ${v.version}`} noValidate>
      <div className="field"><label htmlFor={`${id}-w`}>Who gets it</label><input id={`${id}-w`} type="text" maxLength={300} value={who} onChange={(e) => setWho(e.target.value)} /></div>
      <div className="field"><label htmlFor={`${id}-t`}>Terms</label><textarea id={`${id}-t`} rows={3} maxLength={4000} value={terms} onChange={(e) => setTerms(e.target.value)} /></div>
      <p className="small muted">The groups vote on this. Passing it records the decision; you still sign the real agreement outside Agora.</p>
      <Problem text={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>Put it to a vote</button><button type="button" className="btn btn-ghost" onClick={close}>Close</button></div>
    </form>
  );
}

function IncomeForm({ v, coop, asked, close }: { v: Version; coop: TabProps["coop"]; asked: () => void; close: () => void }) {
  const id = useId();
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("CAD");
  const [period, setPeriod] = useState("");
  const [preview, setPreview] = useState<{ p: Preview; minor: number; currency: string } | null>(null);
  const { busy, error, setError, act } = useAction();
  const read = () => {
    const minor = hundredths(amount);
    if (minor === null || minor < 1) { setError("Give an amount like 1200 or 1200.50."); return null; }
    return minor;
  };
  async function show() {
    const minor = read();
    if (minor !== null) await act(async () => setPreview({ p: await coops.previewSplit(coop.id, v.id, minor), minor, currency }));
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    const minor = read();
    if (minor === null) return;
    if (await act(() => coops.propose(coop.id, "distribute_revenue", { version_id: v.id, amount_minor: minor, currency, period: period.trim() }))) asked();
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label={`Split income of version ${v.version}`} noValidate>
      <p className="small muted">This works out who should get what. Agora moves no money.</p>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div className="field"><label htmlFor={`${id}-a`}>Amount</label><input id={`${id}-a`} type="text" inputMode="decimal" value={amount} onChange={(e) => { setAmount(e.target.value); setPreview(null); }} /></div>
        <div className="field"><label htmlFor={`${id}-c`}>Currency</label><Select id={`${id}-c`} value={currency} onChange={(x) => { setCurrency(x); setPreview(null); }} options={CURRENCIES.map((x) => ({ value: x, label: x }))} /></div>
      </div>
      <div className="field"><label htmlFor={`${id}-p`}>For which period (optional)</label><input id={`${id}-p`} type="text" maxLength={64} value={period} onChange={(e) => setPeriod(e.target.value)} /></div>
      {preview && <div role="status"><Lines p={preview.p} currency={preview.currency} total={preview.minor} coop={coop} /></div>}
      <Problem text={error} />
      <div className="row">
        <button type="button" className="btn" disabled={busy} onClick={() => void show()}>Show the split</button>
        <button type="submit" className="btn btn-primary" disabled={busy}>Put it to a vote</button>
        <button type="button" className="btn btn-ghost" onClick={close}>Close</button>
      </div>
    </form>
  );
}

function Lines({ p, currency, total, coop }: { p: Preview; currency: string; total: number; coop: TabProps["coop"] }) {
  return (
    <ul className="small" style={LIST}>
      {p.lines.map((l) => <li key={l.group_id} className="spread"><span>{groupName(coop, l.group_id)} ({percent(l.share_bps)})</span><span>{money(l.amount_minor, currency)}</span></li>)}
      <li className="spread"><span>Kept by the co-op</span><span>{money(p.reserve_minor, currency)}</span></li>
      <li className="spread"><strong>Together</strong><strong>{money(total, currency)}</strong></li>
    </ul>
  );
}

function LicenceRow({ l, version, canAsk, coopId, asked }: { l: GrantedLicence; version: number | string; canAsk: boolean; coopId: string; asked: () => void }) {
  const { error, act } = useAction();
  return (
    <li className="stack">
      <div className="spread"><strong style={{ overflowWrap: "anywhere" }}>{l.licensee}, version {version}</strong><StatusTag status={l.ended ? "closed" : "active"} label={l.ended ? "Ended" : "Running"} /></div>
      <p className="small" style={{ overflowWrap: "anywhere" }}>{l.terms}</p>
      <div><ReportContent surface="coopmodel:licence" id={l.id} what="this licence" /></div>
      <Problem text={error} />
      {canAsk && !l.ended && <div><ConfirmButton label="Ask to end it" question="Open a vote to end this licence?" yesLabel="Open the vote"
        onConfirm={async () => { if (await act(() => coops.propose(coopId, "end_license", { license_id: l.id }))) asked(); }} /></div>}
    </li>
  );
}

function StatementRow({ s, version, coop }: { s: Statement; version: number | string; coop: TabProps["coop"] }) {
  return (
    <li className="stack">
      <strong>{s.period || formatDay(s.created_at)}, version {version}</strong>
      <Lines p={s} currency={s.currency} total={s.amount_minor} coop={coop} />
      <p className="small muted">A calculation only. No money was moved.</p>
    </li>
  );
}
