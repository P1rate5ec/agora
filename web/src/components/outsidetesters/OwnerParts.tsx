"use client";
// What the owner's admins manage: who may test, the system itself, the arbiter.
import { useId, useState } from "react";
import { outsideTesters, type EnrollmentRow, type ProgrammeDetail } from "@/lib/api/outsidetesters";
import { packTarget } from "@/lib/outsidetesters";
import { useApi } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, PeoplePicker, SendForm, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { LEFT_OUT } from "./NewProgramme";
import { ENROLLMENT, evidenceLine } from "./words";
import { ReportContent } from "@/components/ReportContent";

export function Testers({ programme: p }: { programme: ProgrammeDetail }) {
  const state = useApi(() => outsideTesters.enrollments(p.id), [p.id]);
  const act = useAct(state.reload);
  const vet = (e: EnrollmentRow, yes: boolean, note = "") => act.run(() => outsideTesters.vet(p.id, e.id, yes, note), yes ? "They can test now" : "Your answer is sent");
  return (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0} emptyState={<EmptyState k="outside" title="Nobody has asked yet" text="People who ask to test show up here with what Agora could check about them." compact />}>
      {(rows) => (
        <>
          <ul className={css.list} aria-label="Testers">
            {[...rows].sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending")).map((e) => {
              const name = e.tester_name ?? "A member";
              return (
                <li key={e.id} className={css.item} style={{ padding: "12px 0" }}>
                  <span className={css.title}>{name}</span>
                  <span className={css.sub}>{ENROLLMENT[e.status] ?? e.status}{e.note && `: ${e.note}`}</span>
                  {e.evidence.length > 0 && <ul className="small" style={{ margin: "6px 0 0", paddingLeft: 18 }}>{e.evidence.map((x) => <EvidenceItem key={x} e={x} />)}</ul>}
                  <div><ReportContent surface="outsidetesters:application" id={e.id} what="this application" /></div>
                  <div className="row" style={{ marginTop: 8 }}>
                    {e.status === "pending" && <>
                      <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} aria-label={`Let ${name} test`} onClick={() => void vet(e, true)}>Let them test</button>
                      <AskButton label="Turn down" prompt="A short reason (optional)" submitLabel="Turn down" danger onSubmit={async (t) => { await vet(e, false, t); }} />
                    </>}
                    {e.status === "approved" && <AskButton label="End access" prompt="Why? The tester reads this." submitLabel="End access" danger required onSubmit={async (t) => { await vet(e, false, t); }} />}
                  </div>
                </li>);
            })}
          </ul>
          <ErrorLine error={act.error} />
        </>)}
    </Async>
  );
}

function EvidenceItem({ e }: { e: string }) {
  const { text, doi } = evidenceLine(e);
  return <li style={{ overflowWrap: "anywhere" }}>{doi ? <a href={`https://doi.org/${encodeURI(doi)}`} target="_blank" rel="noopener noreferrer">{text}</a> : text}</li>;
}

export function SystemUpload({ programme: p, onChange }: { programme: ProgrammeDetail; onChange: (p: ProgrammeDetail) => void }) {
  const id = useId();
  const opts = useApi(() => outsideTesters.options(), []);
  const [files, setFiles] = useState<File[]>([]);
  const o = opts.data;
  return (
    <SendForm label="Add the system" submit={p.target_ready ? "Replace the system" : "Add the system"} busyLabel="Uploading…" done="The system is in place" disabled={!files.length || !o}
      onSend={async () => { onChange(await outsideTesters.setTarget(p.id, await packTarget(files, o!.max_target_bytes, o!.max_target_files))); setFiles([]); }}>
      <div className="field">
        <label htmlFor={id}>Files of the system</label>
        <input id={id} type="file" multiple aria-describedby={`${id}-h`} onChange={(e) => setFiles([...(e.target.files ?? [])])} />
        <p id={`${id}-h`} className="hint">A small Python program that runs without the internet, {Math.round((o?.max_target_bytes ?? 480_000) / 1000)} kB at most. The room runs <code>python main.py question.txt answer.txt</code>: read the question from the first file and write the answer to the second.</p>
      </div>
      {files.length > 0 && <p className="small">{files.map((f) => f.name).join(", ")}</p>}
      <p className="muted small">It is stored encrypted, runs only in the sealed room, and testers cannot download it.{p.target_ready && " A new version ends the rooms that are open now."}</p>
    </SendForm>
  );
}

export function NameArbiter({ programme: p, onChange }: { programme: ProgrammeDetail; onChange: (p: ProgrammeDetail) => void }) {
  const act = useAct();
  const [who, setWho] = useState<{ user_id: string; display_name: string } | null>(null);
  return (
    <>
      <PeoplePicker keyName={p.owner_group_id} search={(q) => outsideTesters.arbiterCandidates(p.owner_group_id, q)} searchLabel="Find an arbiter" pickLabel="Choose" picked={who?.user_id ?? null} onPick={setWho} leftOut={LEFT_OUT} />
      {who && <div style={{ marginTop: 12 }}><ConfirmButton key={who.user_id} label={`Ask ${who.display_name}`} question={`Ask ${who.display_name} to be the arbiter?`} yesLabel="Ask" danger={false} className="btn-primary"
        onConfirm={async () => { await act.run(async () => onChange(await outsideTesters.nameArbiter(p.id, who.user_id)), "The arbiter was asked"); }} /></div>}
      <ErrorLine error={act.error} />
    </>
  );
}
