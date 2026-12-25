"use client";
import { useState } from "react";
import { raceradar, type Alert } from "@/lib/api/raceradar";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { toast } from "@/components/kit";
import { CardHead } from "@/components/discovery/parts";
import { Async, EmptyState, Tags } from "@/components/ui";

export function Alerts({ groupId }: { groupId: string }) {
  const [dismissed, setDismissed] = useState(false);
  const [offset, setOffset] = useState(0);
  const state = useApi(() => raceradar.alerts(groupId, dismissed, offset), [groupId, dismissed, offset]);

  async function mark(a: Alert, value: boolean) {
    try {
      await raceradar.dismiss(a.id, value);
      state.reload();
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
  }

  return (
    <>
      <Async state={state} empty={(d) => d.total === 0} emptyState={
        <EmptyState k="compete" title={dismissed ? "Nothing set aside" : "No alerts"}
          text={dismissed ? "Alerts you mark as not relevant appear here." : "When a new preprint looks close to one of your drafts, it shows up here. No alert does not mean nobody is working on it."} />}>
        {(d) => (
          <>
            <ul className="mp-list" aria-label="Alerts">
              {d.alerts.map((a) => (
                <li key={a.id} className="card mp-card">
                  <CardHead title={a.paper.url ? <a href={a.paper.url} target="_blank" rel="noopener noreferrer">{a.label}</a> : a.label} />
                  <p className="mp-meta">
                    {[a.paper.authors?.slice(0, 4).join(", "), a.paper.year, `found ${formatDay(a.created_at)}`].filter(Boolean).join(" · ")}
                  </p>
                  {a.unreadable ? <p className="small">Agora changed how it protects drafts after this was found, so its details are gone. Set it aside, then add your draft again.</p>
                    : <p className="mp-why">Close to your draft <strong>{a.draft_label || "without a name"}</strong></p>}
                  {a.why.length > 0 && <><p className="small muted">Words the preprint shares with it:</p><Tags items={a.why} label="Shared words" /></>}
                  <div className="mp-acts">
                    <button type="button" className="btn btn-sm" onClick={() => mark(a, !a.dismissed)}>
                      {a.dismissed ? "Bring back" : "Not relevant"}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
            {d.total > 20 && (
              <div className="row">
                <button type="button" className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(offset - 20)}>Newer</button>
                <button type="button" className="btn btn-sm" disabled={offset + 20 >= d.total} onClick={() => setOffset(offset + 20)}>Older</button>
              </div>
            )}
            <p className="notice">{d.disclaimer}</p>
          </>
        )}
      </Async>
      <label className="check small">
        <input type="checkbox" checked={dismissed} onChange={(e) => { setDismissed(e.target.checked); setOffset(0); }} />
        Show the ones marked “not relevant”
      </label>
    </>
  );
}
