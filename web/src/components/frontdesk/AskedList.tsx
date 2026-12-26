"use client";
import Link from "next/link";
import { useState } from "react";
import { frontdesk, type AskedItem } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { timeAgo } from "@/components/ui";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { AnswerText } from "./AnswerText";

/** The questions I asked at other people's desks, with their answers. */
export function AskedList() {
  const state = useApi(() => frontdesk.asked(), []);
  const more = useAction();
  const drop = useAction();
  const [gone, setGone] = useState<string[]>([]);
  return (
    <Async state={state} empty={(d) => d.items.length === 0}
      emptyState={<EmptyState k="question" title="You have not asked anything yet" text="Papers with a desk have a public page. Ask there, and the answer shows up here." actions={[{ label: "Ask all of Agora", href: "/questions" }]} />}>
      {(d) => (
        <div className="stack">
          {drop.error && <p role="alert" className="alert alert-error small">{drop.error}</p>}
          {d.items.filter((q) => !gone.includes(q.question_id)).map((q) => (
            <Asked key={q.question_id} q={q} onTakeBack={async () => {
              if (await drop.run(async () => { await frontdesk.withdraw(q.slug, q.question_id); return true; })) setGone((g) => [...g, q.question_id]);
            }} />
          ))}
          {more.error && <p role="alert" className="alert alert-error small">{more.error}</p>}
          {d.more && (
            <button type="button" className="btn" disabled={more.busy} onClick={async () => {
              const next = await more.run(() => frontdesk.asked(d.items.length));
              if (next) state.setData((c) => ({ items: [...(c?.items ?? []), ...next.items], more: next.more }));
            }}>{more.busy ? "Loading…" : "Show older questions"}</button>
          )}
        </div>
      )}
    </Async>
  );
}

function Asked({ q, onTakeBack }: { q: AskedItem; onTakeBack: () => Promise<void> }) {
  return (
    <article className="card stack" aria-label={q.question}>
      <p className="small muted"><Link href={`/desk/${encodeURIComponent(q.slug)}`}>{q.title}</Link>{q.asked_at && <> · {timeAgo(q.asked_at)}</>}</p>
      <p><strong className="fd-text">{q.question}</strong></p>
      {q.answered ? <AnswerText answer={q.answer} label={q.label} by={q.answered_by} citations={q.citations} /> : <p className="small muted">{q.message}</p>}
      {q.status === "escalated" && <div><ConfirmButton label="Take back" danger={false} className="btn-sm btn-ghost" question="Delete this question?" yesLabel="Delete" onConfirm={onTakeBack} /></div>}
    </article>
  );
}
