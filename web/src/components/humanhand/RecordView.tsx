"use client";
import { useState } from "react";
import { useApi } from "@/lib/useApi";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { StatusTag } from "@/components/ui";
import { downloadJson } from "@/components/vault/download";
import { humanhand, publicCheck, type Contribution, type Evidence, type HumanRecord } from "@/lib/api/humanhand";
import { formatAbsolute, formatDay } from "@/lib/format";
import { AiUseForm, ContributionForm } from "./ContributionForm";
import { ReportContent } from "@/components/ReportContent";

const evidenceText = (e: Evidence): string => {
  if (e.type === "ipregistry") return e.title ? `registered item: ${e.title}` : "a registered item";
  return e.label || (e.private ? "a private item" : "a reference");
};

const STATE_LABEL = { confirmed: "Confirmed", waiting: "Waiting for them to confirm", disputed: "Disputed" } as const;

export function downloadText(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** One record: confirm my part, add contributions and AI use, seal, download. `guided` walks a new record through. */
export function RecordView({ record, onChange }: { record: HumanRecord; onChange: () => void }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [journal, setJournal] = useState<{ statement_text: string; note: string } | null>(null);
  const draft = record.status === "draft";
  const open = useApi(() => (draft ? Promise.resolve(false) : publicCheck.available().catch(() => false)), [draft]);
  const mine = draft ? record.human_contributions.filter((c) => c.is_me && c.state !== "confirmed") : [];
  const run = async (fn: () => Promise<unknown>, after: () => void = onChange) => {
    setError("");
    try {
      await fn();
      after();
    } catch (err) {
      setError(err instanceof Error ? err.message : "That did not work.");
    }
  };

  const leave = () => router.push("/human-hand");
  // Someone who is only named here can no longer open the record once their last entry is gone.
  const losesAccess = (c: Contribution) => !record.can_edit && c.is_me && record.human_contributions.filter((x) => x.is_me).length === 1;
  const removable = (c: Contribution) => draft && (record.can_edit || c.is_me || c.added_by_me);
  return (
    <div className="stack">
      <p className="row">
        <StatusTag status={record.status} label={draft ? "Draft, not sealed" : `Sealed ${formatAbsolute(record.sealed_at ?? "")}`} />
        {record.version > 1 && <span className="tag">Version {record.version}</span>}
        {record.group_name && <span className="small">Group: {record.group_name}</span>}
        {record.item && <span className="small">Registered item: {record.item.title}</span>}
        <span className="small">Started by {record.created_by_name}</span>
        <ReportContent surface="humanhand:record" id={record.id} what="this record" mine={record.is_creator} />
      </p>
      {record.previous_id && <p className="small"><Link href={`/human-hand/${record.previous_id}`}>See the earlier version</Link></p>}
      {record.newer_id && <p className="notice" role="note">There is a <Link href={`/human-hand/${record.newer_id}`}>newer version</Link> of this record.</p>}
      {record.left_out > 0 && <p className="notice" role="note">{record.left_out === 1 ? "One contribution" : `${record.left_out} contributions`} by a removed account {record.left_out === 1 ? "is" : "are"} only in the earlier version.</p>}
      {error && <p role="alert" className="alert alert-error">{error}</p>}

      {mine.map((c) => (
        <section key={c.id} className="card stack" aria-label="Confirm your part">
          <h2>Confirm your part</h2>
          <p>{record.created_by_name} recorded this about you: <strong>{c.category_label}</strong>, {formatDay(`${c.happened_at}T12:00:00`)}. {c.summary}</p>
          {c.state === "disputed" && <p className="small">You disputed this{c.dispute_note ? `: ${c.dispute_note}` : "."}</p>}
          <div className="row">
            <button type="button" className="btn btn-primary" onClick={() => void run(() => humanhand.confirm(c.id))}>Yes, that is right</button>
            <AskButton label="That is not right" prompt="What is wrong?" submitLabel="Dispute" onSubmit={(why) => run(() => humanhand.dispute(c.id, why))} />
          </div>
        </section>
      ))}

      <section className="card stack" aria-labelledby="hh-people">
        <h2 id="hh-people">What people did</h2>
        {record.human_contributions.length === 0 && <p className="muted">Nothing yet.</p>}
        <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
          {record.human_contributions.map((c) => (
            <li key={c.id} className="stack">
              <div className="spread">
                <strong>{c.name}{c.is_me ? " (you)" : ""}</strong>
                <StatusTag status={c.state} label={c.state === "waiting" && c.is_me ? "Waiting for you" : STATE_LABEL[c.state]} />
              </div>
              <span className="small">{c.category_label}, {formatDay(`${c.happened_at}T12:00:00`)}</span>
              {c.summary && <span>{c.summary}</span>}
              {c.state === "disputed" && c.dispute_note && <span className="small">Their reason: {c.dispute_note}</span>}
              {c.evidence.length > 0 && <span className="small">Evidence: {c.evidence.map(evidenceText).join(", ")}</span>}
              {removable(c) && (
                <span className="row">
                  <ConfirmButton label="Remove" question={`Remove this entry about ${c.name}?`} yesLabel="Remove" onConfirm={() => run(() => humanhand.removeContribution(record.id, c.id), losesAccess(c) ? leave : onChange)} />
                </span>
              )}
              <div><ReportContent surface="humanhand:entry" id={c.id} what="this entry" mine={c.is_me || c.added_by_me} /></div>
            </li>
          ))}
        </ul>
        {draft && record.can_edit && <ContributionForm record={record} onAdded={onChange} />}
      </section>

      <section className="card stack" aria-labelledby="hh-ai">
        <h2 id="hh-ai">How AI was used</h2>
        {record.ai_involvement.length === 0 && <p className="muted">No AI use declared.</p>}
        <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
          {record.ai_involvement.map((a) => (
            <li key={a.id} className="spread">
              <span><strong>{a.agent_or_model}</strong>: {a.tasks.join(", ") || "tasks not listed"}</span>
              <ReportContent surface="humanhand:ai_use" id={a.id} what="this entry" mine={record.is_creator} />
              {draft && record.can_edit && <ConfirmButton label="Remove" question={`Remove ${a.agent_or_model}?`} yesLabel="Remove" onConfirm={() => run(() => humanhand.removeAiUse(record.id, a.id))} />}
            </li>
          ))}
        </ul>
        {draft && record.can_edit && <AiUseForm record={record} onAdded={onChange} />}
      </section>

      {draft && record.can_edit && (
        <section className="card stack" aria-labelledby="hh-seal">
          <h2 id="hh-seal">Seal the record</h2>
          {record.blockers.length > 0 ? (
            <ul aria-label="Before you can seal">{record.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
          ) : <p>Everyone has confirmed. Sealing fixes the record as it is now. Later corrections become a new version.</p>}
          <div className="row">
            <ConfirmButton label="Seal the record" danger={false} disabled={record.blockers.length > 0} className="btn-primary"
              question="Seal it? It can never be edited or deleted afterwards." yesLabel="Seal it" onConfirm={() => run(() => humanhand.seal(record.id))} />
            {record.can_delete && <ConfirmButton label="Delete draft" question="Delete this draft and everything in it?" yesLabel="Delete"
              onConfirm={() => run(() => humanhand.remove(record.id), leave)} />}
          </div>
        </section>
      )}

      <section className="card stack" aria-labelledby="hh-export">
        <h2 id="hh-export">Download</h2>
        {draft && <p className="small">A draft can be read and printed, but only a sealed record can be verified.</p>}
        <div className="row">
          {!draft && <button type="button" className="btn btn-primary" onClick={() => void run(async () => downloadJson(`human-hand-record-${record.id.slice(0, 8)}.json`, await humanhand.exportRecord(record.id)), () => {})}>Verifiable record file</button>}
          <button type="button" className="btn" onClick={() => void run(async () => { const p = await humanhand.exportPage(record.id); downloadText(p.filename, p.html, "text/html"); }, () => {})}>Page to read or print</button>
          <button type="button" className="btn" onClick={() => void run(async () => setJournal(await humanhand.journal(record.id)), () => {})}>Journal AI-use statement</button>
          <button type="button" className="btn" onClick={() => void run(async () => downloadJson(`inventorship-evidence-${record.id.slice(0, 8)}.json`, await humanhand.inventorship(record.id)), () => {})}>Evidence for a patent professional</button>
        </div>
        {journal && (
          <div className="stack">
            <label className="field"><span>Draft statement to edit</span><textarea readOnly rows={6} value={journal.statement_text} /></label>
            <p className="small">{journal.note}</p>
          </div>
        )}
        {!draft && <p className="small">{open.data ? <>Anyone you give the record file to can check it, without an account, at <Link href="/check-record">{`${window.location.host}/check-record`}</Link>.</> : <>Members can check the record file on the <Link href="/human-hand/verify">check page</Link>.</>}</p>}
        {!draft && record.can_edit && !record.newer_id && (
          <div className="row">
            <ConfirmButton label="Make a corrected version" danger={false} question="Start a new version? Others will confirm their part again." yesLabel="Start"
              onConfirm={() => run(async () => { const next = await humanhand.amend(record.id); router.push(`/human-hand/${next.id}`); }, () => {})} />
          </div>
        )}
      </section>
    </div>
  );
}
