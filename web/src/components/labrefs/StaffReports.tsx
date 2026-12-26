"use client";
import { useState } from "react";
import { labrefs, type StaffThread } from "@/lib/api/labrefs";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { PlainList, Said } from "@/components/paperrooms/parts";
import { useAct } from "@/components/paperrooms/useAct";
import { AnswersView } from "./ConversationPage";

const SIDE = { candidate: "The asker", member: "The person who answers" } as const;
const day = (d: string) => formatDay(`${d}T12:00:00`);

/** Reported conversations. Reading one needs a reason, which is recorded; nothing here says who anybody is. */
export function StaffReports() {
  const state = useApi(() => labrefs.staffReported(), []);
  return (
    <Async state={state} empty={(d) => d.length === 0} emptyState={<EmptyState k="protect" title="No reported conversations" text="Only conversations a member reported can be read here." />}>
      {(rows) => <PlainList label="Reported conversations">{rows.map((r) => <Row key={r.id} id={r.id} on={r.reported_on} status={r.status} reload={state.reload} />)}</PlainList>}
    </Async>
  );
}

function Row({ id, on, status, reload }: { id: string; on: string; status: string; reload: () => void }) {
  const act = useAct();
  const [t, setT] = useState<StaffThread | null>(null);
  const [reason, setReason] = useState("");
  const [bar, setBar] = useState("");
  const fine = reason.trim().length >= 10;
  return (
    <li className="card stack">
      <p>Reported {day(on)} · {status === "open" ? "still running" : "ended"}</p>
      <div className="field"><label htmlFor={`sr-${id}`}>Your reason</label><input id={`sr-${id}`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-describedby={`sr-${id}-h`} />
        <span id={`sr-${id}-h`} className="hint">At least 10 characters. It is recorded with your name.</span></div>
      {!t && <div><button type="button" className="btn btn-sm" disabled={!fine || act.busy} onClick={() => void act.run(async () => setT(await labrefs.staffRead(id, reason.trim())))}>Read it</button></div>}
      {t && (
        <>
          <p>About {t.lab_name}</p>
          {t.answers && <AnswersView a={t.answers} />}
          <ul className="stack pr-list" aria-label="Messages">{t.messages.map((m, i) => <li key={i} className="lr-msg"><p className="pr-text">{m.body}</p><p className="small muted">{SIDE[m.role]} · {day(m.day)}</p></li>)}</ul>
          <div className="field"><label htmlFor={`sb-${id}`}>Stop someone from using References</label>
            <Select id={`sb-${id}`} value={bar} onChange={setBar} options={[{ value: "", label: "Nobody" }, { value: "candidate", label: SIDE.candidate }, { value: "member", label: SIDE.member }]} /></div>
          <div><button type="button" className="btn btn-sm btn-danger" disabled={!fine || act.busy} onClick={() => void act.run(() => labrefs.staffClose(id, reason.trim(), (bar || null) as "candidate" | "member" | null), "Done.").then((yes) => { if (yes) reload(); })}>End the conversation</button></div>
        </>
      )}
      <Said err={act.err} ok={act.ok} />
    </li>
  );
}
