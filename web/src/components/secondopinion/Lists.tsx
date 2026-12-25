"use client";
import Link from "next/link";
import { secondopinion, type Escalation } from "@/lib/api/secondopinion";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { STATE_LABELS } from "./labels";

function Rows({ rows, label }: { rows: Escalation[]; label: string }) {
  return (
    <ul className="stack so-list" aria-label={label}>
      {rows.map((r) => (
        <li key={r.id} className="card stack">
          <Link href={`/second-opinion/${encodeURIComponent(r.id)}`} className="so-title">{r.question ?? r.teaser}</Link>
          <div className="row small muted">
            <StatusTag status={r.state} label={STATE_LABELS[r.state]} />
            {r.role === "candidate" && r.state !== "closed" && <span>{r.step === "team" ? "A teammate is asking" : "Asked as a verified expert"}</span>}
            {r.created_at && <span><When at={r.created_at} /></span>}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function MyQuestions({ onAsk }: { onAsk: () => void }) {
  const list = useApi(() => secondopinion.mine(), []);
  return (
    <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="answer" title="No questions yet" text="Stuck on something? Ask a teammate or a verified expert." actions={[{ label: "Ask a question", onClick: onAsk }]} />}>
      {(rows) => <Rows rows={rows} label="My questions" />}
    </Async>
  );
}

export function ToHelp({ onProfile }: { onProfile: () => void }) {
  const list = useApi(() => secondopinion.inbox(), []);
  return (
    <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="answer" title="Nothing waiting for you" text="Teammates' questions show here. To also be asked as an expert, set up your expert profile." actions={[{ label: "Expert profile", onClick: onProfile }]} />}>
      {(rows) => {
        const live = rows.filter((r) => r.role === "helper" ? r.state === "claimed" : r.state !== "closed");
        const past = rows.filter((r) => !live.includes(r));
        return (
          <div className="stack">
            {live.length > 0 ? <Rows rows={live} label="Waiting for you" /> : <p className="muted">Nothing waiting for you right now.</p>}
            {past.length > 0 && (
              <details>
                <summary>Earlier ({past.length})</summary>
                <Rows rows={past} label="Earlier" />
              </details>
            )}
          </div>
        );
      }}
    </Async>
  );
}
