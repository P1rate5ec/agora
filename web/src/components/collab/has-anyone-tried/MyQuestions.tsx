"use client";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, ErrorState, SectionHeading, Skeleton, StateTag, toast } from "@/components/kit";
import { Tags } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { tally, type Question, type QuestionState } from "./client";
import { LIST, LoadMore, Problem, day, errText, usePages } from "./parts";

const STATE: Record<QuestionState, string> = {
  waiting: "Waiting for answers", released: "Tally ready", closing: "Ending", closed: "Ended", no_tally: "Ended without a tally",
};

function Tally({ q }: { q: Question }) {
  const rows: [string, number][] = [
    ["Groups that answered", q.responded ?? 0], ["Tried it", q.tried ?? 0], ["It worked", q.outcomes?.worked ?? 0],
    ["Could not reproduce it", q.outcomes?.could_not_reproduce ?? 0], ["Mixed results", q.outcomes?.mixed ?? 0],
    ["Did not try it", q.not_tried ?? 0], ["Counted, no details", q.just_counted ?? 0],
  ];
  return (
    <>
      <p style={{ margin: 0, fontSize: 18 }}><strong>{q.summary}</strong></p>
      <dl className="kv">{rows.map(([l, n]) => <div key={l}><dt>{l}</dt><dd>{n}</dd></div>)}</dl>
      {!!q.notes?.length && (
        <div>
          <SectionHeading as="h4">Notes from groups, in no order</SectionHeading>
          <ul className="stack" style={LIST}>{q.notes.map((n, i) => <li key={i} className="notice" style={{ overflowWrap: "anywhere" }}>{n}</li>)}</ul>
        </div>
      )}
    </>
  );
}

function QuestionCard({ q, onChange, onGone, onReword }: { q: Question; onChange: (q: Question) => void; onGone: () => void; onReword: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<void>) => {
    setErr(null);
    try { await fn(); } catch (e) { setErr(errText(e)); }
  };
  const open = q.status === "open";
  return (
    <li className="card stack" aria-label={q.text}>
      <div className="row">
        <StateTag tone={q.released ? "good" : "quiet"}>{STATE[q.state]}</StateTag>
        <span className="small muted">Asked {formatDay(q.created_at)}{q.ends_on && ` · ${open ? "ends" : "ended"} ${day(q.ends_on)}`}{q.updated_on && ` · tally from ${day(q.updated_on)}`}</span>
      </div>
      <p style={{ margin: 0, overflowWrap: "anywhere" }}>{q.text}</p>
      <Tags items={q.tags} label="Topics" />
      {q.released && <Tally q={q} />}
      <p className="small muted" style={{ margin: 0 }}>{q.message}</p>
      <Problem text={err} />
      <div className="row">
        {open && <button type="button" className="btn btn-sm" onClick={onReword}>Change and ask again</button>}
        {open && <ConfirmButton label="End now" danger={false} yesLabel="Yes, end it" question="Take no more answers? You cannot reopen it."
          onConfirm={() => run(async () => { onChange(await tally.close(q.id)); toast("Question ended"); })} />}
        <ConfirmButton label="Delete" yesLabel="Yes, delete" question="Delete this question and all its answers?"
          onConfirm={() => run(async () => { await tally.remove(q.id); toast("Question deleted"); onGone(); })} />
      </div>
    </li>
  );
}

export function MyQuestions({ onReword, onAsk }: { onReword: (q: Question) => void; onAsk: () => void }) {
  const list = usePages<Question>((offset) => tally.mine(offset), "mine");
  if (list.error && !list.items) return <ErrorState message={list.error} onRetry={list.reload} compact />;
  if (!list.items) return <Skeleton variant="card" count={2} />;
  if (!list.items.length) {
    return <EmptyState glyph="inquire" title="No questions yet" text="Ask what you would otherwise only find out by trying." actions={[{ label: "Ask a question", onClick: onAsk }]} />;
  }
  return (
    <>
      <ul className="stack" style={LIST} aria-label="My questions">
        {list.items.map((q) => <QuestionCard key={q.id} q={q} onChange={list.replace} onGone={() => list.drop(q.id)} onReword={() => onReword(q)} />)}
      </ul>
      <Problem text={list.error} />
      <LoadMore show={list.more} busy={list.busy} onClick={list.loadMore} />
    </>
  );
}
