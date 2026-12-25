"use client";
import { useEffect, useState, type FormEvent } from "react";
import { overmyshoulder, type HelpRequest, type Urgency } from "@/lib/api/overmyshoulder";
import { useApi, type ApiState } from "@/lib/useApi";
import { ErrorState, Skeleton } from "@/components/kit";
import { EmptyState } from "@/components/kit/States";
import { Select } from "@/components/kit/Select";
import { message } from "./JoinCall";
import { RequestCard } from "./RequestCard";
import { HelperSetup } from "./HelperSetup";

const POLL_MS = 15_000;

function AskForm({ draft, onSent }: { draft: HelpRequest | null; onSent: () => void }) {
  const [instrument, setInstrument] = useState(draft?.instrument ?? "");
  const [problem, setProblem] = useState(draft?.problem ?? "");
  const [urgency, setUrgency] = useState<Urgency>(draft?.urgency ?? "normal");
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatus(null);
    try {
      const r = await overmyshoulder.ask(instrument.trim(), problem.trim(), urgency);
      setProblem("");
      setStatus({ ok: true, text: r.state === "unanswered" ? "Nobody who knows this is free right now. See your request below." : "Asked. We are looking for a helper." });
      onSent();
    } catch (x) {
      setStatus({ ok: false, text: message(x) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Request help">
      <div className="field">
        <label htmlFor="oms-instrument">Instrument or setup</label>
        <input id="oms-instrument" name="instrument" required maxLength={200} value={instrument} onChange={(e) => setInstrument(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="oms-problem">What is wrong?</label>
        <textarea id="oms-problem" name="problem" required maxLength={300} value={problem} onChange={(e) => setProblem(e.target.value)} />
        <span className="hint">One line. The helpers who are asked can read it, so leave out unpublished details.</span>
      </div>
      <div className="field" style={{ maxWidth: 260 }}>
        <label htmlFor="oms-urgency">How urgent?</label>
        <Select id="oms-urgency" name="urgency" value={urgency} onChange={(v) => setUrgency(v as Urgency)}
          options={[{ value: "high", label: "Urgent, I am at the bench" }, { value: "normal", label: "Today" }, { value: "low", label: "When someone is free" }]} />
      </div>
      <div><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Asking…" : "Request help"}</button></div>
      {status && <p role={status.ok ? "status" : "alert"} className={status.ok ? "small" : "alert alert-error"}>{status.text}</p>}
    </form>
  );
}

function List({ state, empty, label, onChanged, onAskAgain }: {
  state: ApiState<HelpRequest[]>;
  empty: string;
  label: string;
  onChanged: () => void;
  onAskAgain?: (r: HelpRequest) => void;
}) {
  if (state.error && !state.data) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="row" count={2} label={`Loading ${label}`} />;
  if (state.data.length === 0) return <EmptyState compact title={empty} />;
  return (
    <ul className="stack" aria-label={label} style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {state.data.map((r) => <RequestCard key={`${r.id}:${r.role}`} request={r} onChanged={onChanged} onAskAgain={onAskAgain} />)}
    </ul>
  );
}

export function OverMyShoulder() {
  const mine = useApi(() => overmyshoulder.mine(), []);
  const pings = useApi(() => overmyshoulder.pings(), []);
  const helped = useApi(() => overmyshoulder.helped(), []);
  const [draft, setDraft] = useState<{ n: number; from: HelpRequest | null }>({ n: 0, from: null });
  const { reload: reloadMine } = mine;
  const { reload: reloadPings } = pings;
  const { reload: reloadHelped } = helped;
  const changed = () => { reloadMine(); reloadPings(); reloadHelped(); };

  // Pings and acceptances arrive while the page is open.
  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState === "visible") { reloadMine(); reloadPings(); }
    }, POLL_MS);
    return () => clearInterval(t);
  }, [reloadMine, reloadPings]);

  function askAgain(r: HelpRequest) {
    setDraft((d) => ({ n: d.n + 1, from: r }));
    document.getElementById("oms-ask")?.scrollIntoView?.({ block: "start" });
  }

  // An open request comes before the form, so nobody has to look for the person who is ready to help.
  const live = !!mine.data?.some((r) => r.state === "dispatching" || r.state === "matched");
  const requests = (
    <section aria-label="My help requests" style={{ margin: "16px 0" }}>
      <h2>My help requests</h2>
      <List state={mine} label="my help requests" empty="You have not asked for help yet." onChanged={changed} onAskAgain={askAgain} />
    </section>
  );

  return (
    <>
      {!!pings.data?.length && (
        <section aria-label="Asking for your help" style={{ marginBottom: 16 }}>
          <h2>Asking for your help</h2>
          <List state={pings} label="requests asking for your help" empty="" onChanged={changed} />
        </section>
      )}
      {live && requests}
      <section className="card" aria-label="Ask for help" id="oms-ask">
        <h2>Ask for help</h2>
        <AskForm key={draft.n} draft={draft.from} onSent={changed} />
      </section>
      {!live && requests}
      <section className="card" aria-label="Helping others" style={{ marginTop: 16 }}>
        <h2>Helping others</h2>
        <HelperSetup />
      </section>
      <section aria-label="Sessions I helped with" style={{ marginTop: 16 }}>
        <h2>Sessions I helped with</h2>
        <List state={helped} label="sessions I helped with" empty="Nothing here yet." onChanged={changed} />
      </section>
    </>
  );
}
