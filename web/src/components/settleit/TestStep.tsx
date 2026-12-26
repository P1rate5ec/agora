"use client";
import { useState, type FormEvent } from "react";
import { settleit, type Dispute, type SettleTest } from "@/lib/api/settleit";
import { ConfirmButton } from "@/components/Confirm";
import { nameOf, useAction } from "./parts";

export function outcomeTitle(d: Dispute, key: string): string {
  if (key === "supports_a") return d.you === "A" ? "Supports you" : `Supports ${d.names.A}`;
  if (key === "supports_b") return d.you === "B" ? "Supports you" : `Supports ${d.names.B}`;
  if (key === "inconclusive") return "Inconclusive";
  return "Another result";
}

export function TestText({ d, t }: { d: Dispute; t: SettleTest }) {
  return (
    <div className="stack">
      <div><h3>How it runs</h3><p className="settle-pre">{t.protocol}</p></div>
      <div>
        <h3>What each result means</h3>
        <dl className="settle-claim">
          {Object.entries(t.outcomes).map(([k, v]) => <div key={k}><dt className="small muted">{outcomeTitle(d, k)}</dt><dd>{v}</dd></div>)}
        </dl>
      </div>
    </div>
  );
}

function TestForm({ d, from, reload, onDone }: { d: Dispute; from: SettleTest | null; reload: () => void; onDone: () => void }) {
  const [protocol, setProtocol] = useState(from?.protocol ?? "");
  const [forA, setForA] = useState(from?.outcomes.supports_a ?? "");
  const [forB, setForB] = useState(from?.outcomes.supports_b ?? "");
  const [extra, setExtra] = useState<string[]>(Object.entries(from?.outcomes ?? {}).filter(([k]) => !["supports_a", "supports_b", "inconclusive"].includes(k)).map(([, v]) => v));
  const [unclear, setUnclear] = useState(from?.outcomes.inconclusive ?? "");
  const { run, busy, problem } = useAction(reload);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const criteria: Record<string, string> = { supports_a: forA.trim(), supports_b: forB.trim() };
    extra.filter((x) => x.trim()).forEach((x, i) => { criteria[`other_${i + 1}`] = x.trim(); });
    if (await run(() => settleit.propose(d.id, { protocol: protocol.trim(), success_criteria: criteria, inconclusive_criteria: unclear.trim() }))) onDone();
  }
  const area = (id: string, label: string, value: string, set: (v: string) => void, max: number, hint?: string, min?: number) => (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea id={id} rows={id === "si-protocol" ? 4 : 2} required maxLength={max} minLength={min} value={value} onChange={(e) => set(e.target.value)} />
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Propose a test">
      {area("si-protocol", "How the test runs", protocol, setProtocol, 10000, "Materials, steps, how many runs, how it is measured.", 10)}
      {area("si-a", `The result that would support ${d.you === "A" ? "you" : d.names.A}`, forA, setForA, 1000)}
      {area("si-b", `The result that would support ${d.you === "B" ? "you" : d.names.B}`, forB, setForB, 1000)}
      {extra.map((x, i) => (
        <div key={i} className="stack">
          {area(`si-x${i}`, `Another possible result ${i + 1}`, x, (v) => setExtra(extra.map((y, j) => (j === i ? v : y))), 1000)}
          <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => setExtra(extra.filter((_, j) => j !== i))}>Remove result {i + 1}</button></div>
        </div>
      ))}
      {extra.length < 4 && <div><button type="button" className="btn btn-sm" onClick={() => setExtra([...extra, ""])}>Add another possible result</button></div>}
      {area("si-unclear", "What counts as inconclusive", unclear, setUnclear, 3000, "Agree this now, so nobody argues about it later.", 3)}
      {problem}
      <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : from ? "Send new version" : "Propose this test"}</button></div>
    </form>
  );
}

export function TestStep({ d, reload }: { d: Dispute; reload: () => void }) {
  const t = d.page!.proposed_test;
  const sealed = d.page!.agreed_test;
  const [editing, setEditing] = useState(false);
  const { run, problem } = useAction(reload);
  const canPropose = d.actions.includes("propose_test");
  if (sealed) {
    return (
      <section className="card stack" aria-labelledby="si-test">
        <h2 id="si-test">The sealed test</h2>
        <p className="notice">{d.you === "runner" ? "Both sides signed this version." : "You both signed this version."} It cannot be changed.</p>
        <TestText d={d} t={sealed} />
        {sealed.sealed_sha256 && <details><summary>Fingerprint of the sealed record</summary><p className="small muted settle-hash">{sealed.sealed_sha256}</p></details>}
      </section>
    );
  }
  if (!t && !canPropose) return null;
  return (
    <section className="card stack" aria-labelledby="si-test">
      <h2 id="si-test">{t ? `Proposed test, version ${t.version}` : "Propose the test"}</h2>
      {t && !editing && (
        <>
          <p className="small muted">Proposed by {nameOf(d, t.proposed_by)}. Signed by: {t.signed_by.length ? t.signed_by.map((s) => nameOf(d, s)).join(", ") : "nobody yet"}.</p>
          <TestText d={d} t={t} />
          {problem}
          <div className="row">
            {d.actions.includes("sign") && (
              <ConfirmButton label={`Sign version ${t.version}`} danger={false} className="btn-primary"
                question={t.signed_by.length ? "Signing seals this test and both claims for good. Sign?" : "Sign this version, with both claims as they are now?"} yesLabel="Sign"
                onConfirm={async () => { await run(() => settleit.sign(d.id, t.version, t.agreement)); }} />
            )}
            {d.actions.includes("unsign") && <button type="button" className="btn" onClick={() => void run(() => settleit.unsign(d.id))}>Take back my signature</button>}
            {canPropose && <button type="button" className="btn" onClick={() => setEditing(true)}>Suggest changes</button>}
          </div>
        </>
      )}
      {(!t || editing) && canPropose && <TestForm d={d} from={t} reload={reload} onDone={() => setEditing(false)} />}
      {t && editing && <div><button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>Keep version {t.version}</button></div>}
    </section>
  );
}
