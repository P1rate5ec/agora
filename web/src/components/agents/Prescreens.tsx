"use client";
// Two assistants exchange a few questions so both people can see whether a talk would be useful.
import { useEffect, useState } from "react";
import { agents } from "@/lib/api";
import type { Candidate } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { formatAbsolute } from "@/lib/format";
import { Card, Outcome, PeopleSearch, useRun } from "./shared";
import { ReportContent } from "@/components/ReportContent";

const POLL_MS = 2500;

export function Prescreens({ openId }: { openId: string | null }) {
  const list = useApi(() => agents.prescreens());
  const [picked, setPicked] = useState<Candidate[]>([]);
  const [shown, setShown] = useState<string | null>(openId);
  const { busy, error, done, run } = useRun();
  return (
    <Card title="Compare notes before a talk" note="Your assistant and theirs ask each other a few questions. You both get your own short report. No one is contacted.">
      <PeopleSearch label="With whom?" search={agents.prescreenPeople} picked={picked} onChange={setPicked} />
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy || !picked.length} onClick={() => void run(async () => {
          const p = await agents.prescreen(picked[0]!.user_id, 3);
          setPicked([]);
          setShown(p.id);
          list.reload();
        })}>{busy ? "Starting…" : "Start"}</button>
      </div>
      <Outcome error={error} done={done} />
      {shown && <Report key={shown} id={shown} onSettled={list.reload} />}
      <Async state={list} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">None yet.</p>}>
        {(rows) => (
          <ul className="plain stack">
            {rows.map((p) => (
              <li key={p.id} className="spread">
                <span className="small">With {p.with_name}, {formatAbsolute(p.created_at)}</span>
                <button type="button" className="btn btn-sm" aria-label={`${shown === p.id ? "Close" : "Read"} the report with ${p.with_name}`}
                  onClick={() => setShown(shown === p.id ? null : p.id)}>{shown === p.id ? "Close" : "Read"}</button>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </Card>
  );
}

function Report({ id, onSettled }: { id: string; onSettled: () => void }) {
  const q = useApi(() => agents.readPrescreen(id), [id]);
  const running = q.data?.status === "running";
  const reload = q.reload;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [running, reload]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- the list refreshes once, when the exchange ends
  useEffect(() => { if (q.data && q.data.status !== "running") onSettled(); }, [q.data?.status]);
  return (
    <Async state={q}>
      {(p) => (
        <div className="stack notice" role="region" aria-label={`Report with ${p.with_name}`}>
          {p.status === "running" ? <p className="flush" role="status">The two assistants are talking. This takes a moment.</p>
            : p.status === "failed" ? <p className="alert alert-error flush">{p.error ?? "It did not finish. Try again later."}</p>
              : (
                <>
                  {p.report?.worth_it != null && <p className="flush"><strong>{p.report.worth_it ? "Looks worth a talk." : "Probably not much to talk about yet."}</strong></p>}
                  {p.report?.text && <p className="flush" style={{ whiteSpace: "pre-wrap" }}>{p.report.text}</p>}
                  <details>
                    <summary>Read the exchange</summary>
                    <ul className="plain stack">
                      {(p.turns ?? []).map((t, i) => <li key={i}><strong>{t.speaker === "mine" ? "Your assistant" : `${p.with_name}'s assistant`} (AI):</strong> {t.text}</li>)}
                    </ul>
                  </details>
                  <div className="row"><ReportContent surface="agents:prescreen" id={p.id} what="what the assistants said" /></div>
                </>
              )}
        </div>
      )}
    </Async>
  );
}
