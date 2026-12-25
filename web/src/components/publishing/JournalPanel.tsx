"use client";
import Link from "next/link";
import { useState } from "react";
import { publishing, type Submission } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, Select } from "@/components/kit";
import type { PanelProps } from "./Workspace";
import { dayText, Doi, Problem, useAct } from "./parts";
import { SUBMISSION } from "./words";

const DECISION = { accept: "Accepted", reject: "Not accepted", revise: "Asked for a revision" } as const;

export function Decisions({ rows }: { rows: Submission["decisions"] }) {
  return <>{rows.map((d, i) => <div key={i} className="pub-reply"><p className="small muted">{DECISION[d.decision]} by {d.editor_name}, {dayText(d.date)}</p><p className="pub-plain">{d.reasoning}</p></div>)}</>;
}

function next(s: Submission, m: PanelProps["m"]): string {
  const waiting = s.consents.filter((c) => !c.agreed).map((c) => c.name);
  if (s.status === "selected") return "The editors are reading it. They decide in writing and you get a message.";
  if (s.status === "revise") return m.status === "reviewed" && m.versions.length > 1 && !m.versions.at(-1)!.doi ? `Almost there: post version ${m.versions.length} first. Every author confirms it, one of them posts it, then you can send it back here.` : "The editors want changes. Write a revision, run another review round, post the new version, then send it back to them here.";
  if (s.status === "accepted") return waiting.length ? `Before it is published, every author has to agree. Waiting for ${waiting.join(", ")}.` : "Every author agreed. The editor in chief can publish it now.";
  if (s.status === "published") return "It is part of the journal now.";
  if (s.status === "rejected") return "You can improve it and send a new version, or choose another journal.";
  return "It is no longer with this journal.";
}

function One({ s, m, onChange, reload }: { s: Submission; m: PanelProps["m"]; onChange: PanelProps["onChange"]; reload: () => void }) {
  const { busy, error, run } = useAct();
  const after = () => { reload(); onChange(); };
  const newer = m.versions.length > 1 && m.status === "reviewed" && !!m.versions.at(-1)?.doi;
  const open = ["selected", "revise", "accepted"].includes(s.status);
  return (
    <article className="card stack" aria-label={s.journal_name}>
      <div className="spread"><h3 className="pub-h"><Link href={`/publishing/journals/${encodeURIComponent(s.journal_id)}`}>{s.journal_name}</Link></h3><span className="tag">{SUBMISSION[s.status]}</span></div>
      {s.origin === "editor" && open && <p className="small muted">An editor of this journal picked your paper. You decide whether it goes ahead.</p>}
      <p>{next(s, m)}</p>
      {s.status === "accepted" && s.i_agreed && <p role="status">You agreed.</p>}
      <Decisions rows={s.decisions} />
      {s.doi && <p><Doi doi={s.doi} isTest={s.is_test} /></p>}
      <Problem text={error} />
      {m.me.author && open && (
        <div className="row">
          {s.status === "accepted" && !s.i_agreed && <ConfirmButton label="I agree to publish it there" danger={false} className="btn-primary btn-sm" question={`Agree that "${s.journal_name}" publishes this version with your name?`} yesLabel="I agree" onConfirm={async () => { await run(async () => { await publishing.consent(s.journal_id, s.id); after(); }, "Your agreement is recorded"); }} />}
          {s.status === "revise" && newer && <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => run(async () => { await publishing.resubmit(s.journal_id, s.id); after(); }, "Sent back to the editors")}>Send version {m.versions.length} back</button>}
          <ConfirmButton label="Withdraw from this journal" question={`Take the paper back from "${s.journal_name}"?`} yesLabel="Take it back" onConfirm={async () => { await run(async () => { await publishing.withdrawFromJournal(s.journal_id, s.id); after(); }, "The journal was told"); }} />
        </div>
      )}
    </article>
  );
}

/** Sending a reviewed paper to a journal, and what the editors said. */
export function JournalPanel({ m, onChange }: PanelProps) {
  const { busy, error, run } = useAct();
  const list = useApi(() => publishing.submissions(m.id), [m.id, m.status]);
  const can = m.can.includes("submit_journal");
  const journals = useApi(() => (can ? publishing.journals().then((r) => r.filter((j) => j.status === "active")) : Promise.resolve([])), [can]);
  const [to, setTo] = useState("");
  return (
    <div className="stack">
      {can && (
        <section className="card stack" aria-label="Send to a journal">
          <SectionHeading glyph="edition">Send to a journal</SectionHeading>
          <p className="muted">One journal at a time can consider it. The editors see your posted paper, its reviews and the automatic checks.</p>
          {journals.data?.length === 0 ? <p>No journal is open right now.</p> : (
            <>
              <div className="field"><label htmlFor="j-to">Journal</label><Select id="j-to" value={to} onChange={setTo} options={[{ value: "", label: journals.loading ? "Loading…" : "Choose a journal", disabled: true }, ...(journals.data ?? []).map((j) => ({ value: j.id, label: `${j.name} (${j.field})` }))]} /></div>
              {to && <p className="small"><Link href={`/publishing/journals/${encodeURIComponent(to)}`}>Read its rules and see its editors</Link></p>}
              <Problem text={error ?? journals.error} />
              <div><button type="button" className="btn btn-primary" disabled={busy || !to} onClick={() => run(async () => { await publishing.submit(to, m.id); list.reload(); onChange(); }, "Sent to the journal")}>Send it</button></div>
            </>
          )}
        </section>
      )}
      <Async state={list}>{(rows) => rows.length ? <div className="stack">{rows.map((s) => <One key={s.id} s={s} m={m} onChange={onChange} reload={list.reload} />)}</div> : <p className="muted">No journal has this paper yet.</p>}</Async>
    </div>
  );
}
