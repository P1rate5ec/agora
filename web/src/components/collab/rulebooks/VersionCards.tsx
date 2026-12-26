"use client";
import { useState, type FormEvent } from "react";
import { useApi } from "@/lib/useApi";
import { formatAbsolute, formatDay } from "@/lib/format";
import Link from "next/link";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { rulebooks, type Overview, type Version } from "./api";
import { differences, STATUS } from "./words";
import { message, Settings, Shares } from "./parts";
import { ReportContent } from "@/components/ReportContent";

/** The rulebook in force, the shares it gives today, and research-office acknowledgements. */
export function InForce({ groupId, v, projects, admin, onChange }: { groupId: string; v: Version; projects: string[]; admin: boolean; onChange: () => void }) {
  const [project, setProject] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const now = useApi(() => rulebooks.preview(groupId, v.template, v.params, project), [groupId, v.id, project]);
  return (
    <section className="card stack" aria-labelledby="rb-active">
      <div className="spread"><h2 id="rb-active">In force: version {v.version}</h2><span className="tag">{v.template_name}</span></div>
      <Settings v={v} />
      <h3>Shares on something registered today</h3>
      {projects.length > 0 && (
        <div className="field"><label htmlFor="rb-project">Project</label>
          <Select id="rb-project" value={project} onChange={setProject} options={[{ value: "", label: "No project" }, ...projects.map((p) => ({ value: p, label: p }))]} /></div>
      )}
      {now.error ? <p role="alert" className="alert alert-error">{now.error}</p>
        : !now.data ? <p className="small muted">Working out shares…</p>
        : now.data.current ? <Shares o={now.data.current} label="Shares today" />
        : <p className="small muted">Nobody in the group can hold a share right now.</p>}
      <h3>Research office</h3>
      {v.acknowledgements.map((a) => (
        <blockquote key={a.id} style={{ margin: 0 }}>
          <p style={{ margin: 0 }}><strong>{a.office}</strong>, {formatDay(a.acknowledged_on)}: {a.statement}</p>
          <p className="small muted">{a.label} Added by {a.added_by_name}.</p>
          <div><ReportContent surface="rulebooks:acknowledgement" id={a.id} what="this statement" /></div>
          {admin && <ConfirmButton label="Remove" question="Remove this note?" yesLabel="Remove it"
            onConfirm={() => rulebooks.removeAck(groupId, a.id).then(onChange, (e) => setErr(message(e)))} />}
        </blockquote>
      ))}
      {!v.acknowledgements.length && <p className="small muted">No acknowledgement recorded.</p>}
      {admin && <AckForm groupId={groupId} rulebookId={v.id} onChange={onChange} />}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </section>
  );
}

function AckForm({ groupId, rulebookId, onChange }: { groupId: string; rulebookId: string; onChange: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    setBusy(true); setErr(null);
    try {
      await rulebooks.addAck(groupId, rulebookId, {
        office: String(fd.get("office")), statement: String(fd.get("statement")), acknowledged_on: String(fd.get("on")),
      });
      form.reset();
      onChange();
    } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  }
  return (
    <details>
      <summary>Record an acknowledgement</summary>
      <form className="stack" onSubmit={submit} aria-label="Record an acknowledgement">
        <p className="small muted">Write down what your research office told you. This is your note, not their signature.</p>
        <div className="field"><label htmlFor="rb-office">Office</label><input id="rb-office" name="office" required maxLength={200} /></div>
        <div className="field"><label htmlFor="rb-said">What they acknowledged</label><textarea id="rb-said" name="statement" required maxLength={2000} rows={3} /></div>
        <div className="field"><label htmlFor="rb-on">Date</label><input id="rb-on" name="on" type="date" required max={new Date().toISOString().slice(0, 10)} /></div>
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        <div><button className="btn btn-sm" disabled={busy}>{busy ? "Saving…" : "Save note"}</button></div>
      </form>
    </details>
  );
}

const CHOICES = [["yes", "Vote yes"], ["no", "Vote no"], ["abstain", "Abstain"]] as const;

/** The open vote: what it changes, when it closes, your vote, and withdrawing it. */
export function OpenVote({ groupId, pending, active, onChange }: { groupId: string; pending: Version; active: Version | null; onChange: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const vote = useApi(() => rulebooks.vote(pending.proposal_id!), [pending.proposal_id]);
  async function cast(choice: "yes" | "no" | "abstain") {
    setBusy(true); setErr(null);
    try {
      await rulebooks.castVote(pending.proposal_id!, choice);
      vote.reload();
      onChange();
    } catch (e) { setErr(message(e)); } finally { setBusy(false); }
  }
  const diff = active ? differences(active, pending) : [];
  return (
    <section className="card stack" aria-labelledby="rb-vote">
      <h2 id="rb-vote">Vote open: version {pending.version}</h2>
      <p className="small muted">Proposed by {pending.proposed_by_name}. Nothing changes unless the group&rsquo;s vote passes.</p>
      {active ? (
        <ul aria-label="What this vote would change">
          {diff.map((d) => <li key={d.label}><strong>{d.label}:</strong> {d.before} → {d.after}</li>)}
          {!diff.length && <li>Same settings as the version in force.</li>}
        </ul>
      ) : <Settings v={pending} />}
      {vote.error ? <p role="alert" className="alert alert-error">{vote.error}</p> : vote.data && (
        <>
          <p>Closes {formatAbsolute(vote.data.closes_at)}, or sooner once everyone has voted.</p>
          {vote.data.my_vote ? <p role="status">You voted {vote.data.my_vote}. Waiting for the others.</p> : (
            <div className="row" role="group" aria-label="Your vote">
              <span>Your vote is needed:</span>
              {CHOICES.map(([c, label]) => <button key={c} className="btn btn-sm" disabled={busy} onClick={() => cast(c)}>{label}</button>)}
            </div>
          )}
        </>
      )}
      <p className="small"><Link href="/governance">See this vote in Governance</Link></p>
      <div><ReportContent surface="governance:proposal" id={pending.proposal_id} what="this proposal" /></div>
      {pending.can_withdraw && <div><ConfirmButton label="Withdraw proposal" question="Withdraw it? The vote can then change nothing." yesLabel="Withdraw"
        onConfirm={() => rulebooks.withdraw(groupId, pending.id).then(onChange, (e) => setErr(message(e)))} /></div>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </section>
  );
}

/** Every version, newest first, and a comparison of any two. */
export function History({ o, onPage, offset }: { o: Overview; offset: number; onPage: (offset: number) => void }) {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const rows = [...o.history].reverse();
  const from = o.history.find((v) => v.id === a);
  const to = o.history.find((v) => v.id === b);
  const options = [{ value: "", label: "Choose a version" }, ...rows.map((v) => ({ value: v.id, label: `Version ${v.version} (${STATUS[v.status]})` }))];
  const diff = from && to ? differences(from, to) : null;
  return (
    <section className="card stack" aria-labelledby="rb-history">
      <h2 id="rb-history">History</h2>
      <ol aria-label="Versions" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {rows.map((v) => (
          <li key={v.id}>
            <details>
              <summary>Version {v.version}: {v.template_name}, {STATUS[v.status].toLowerCase()} ({formatDay(v.created_at)}, proposed by {v.proposed_by_name})</summary>
              <Settings v={v} />
            </details>
          </li>
        ))}
      </ol>
      {(offset > 0 || offset + o.history.length < o.total) && (
        <div className="row">
          <button className="btn btn-sm" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - o.page_size))}>Newer</button>
          <button className="btn btn-sm" disabled={offset + o.history.length >= o.total} onClick={() => onPage(offset + o.page_size)}>Older</button>
        </div>
      )}
      {o.history.length > 1 && (
        <>
          <h3>Compare two versions</h3>
          <div className="field"><label htmlFor="rb-from">From</label><Select id="rb-from" value={a} onChange={setA} options={options} /></div>
          <div className="field"><label htmlFor="rb-to">To</label><Select id="rb-to" value={b} onChange={setB} options={options} /></div>
          {diff && (diff.length ? (
            <ul aria-label="Differences">{diff.map((d) => <li key={d.label}><strong>{d.label}:</strong> {d.before} → {d.after}</li>)}</ul>
          ) : <p>No differences.</p>)}
        </>
      )}
    </section>
  );
}
