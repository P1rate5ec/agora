"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api/http";
import { coldread, type AnswerKey, type Submission } from "@/lib/api/coldread";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, ErrorState, SectionHeading, Skeleton, toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { ReadingCard } from "./ReadingCard";
import "@/styles/desks.css";

const QUESTIONS: [AnswerKey, string][] = [["about", "What is this about?"], ["found", "What did they find?"], ["matters", "Why does it matter?"], ["confused", "What confused you?"]];
const BACK = { label: "My abstracts", href: "/cold-read?tab=mine" };

/** One of my abstracts beside what its readers understood. */
export function SubmissionScreen({ id }: { id: string }) {
  const state = useApi(() => coldread.get(id).catch((x) => {
    if (x instanceof ApiError && x.status === 404) return null;
    throw x;
  }), [id]);
  const s = state.data;
  if (state.error || !s) {
    return (
      <>
        <PageHeader title="Cold read" back={BACK} />
        {state.error ? <ErrorState message={state.error} onRetry={state.reload} />
          : s === null ? <EmptyState glyph="read" title="This abstract is not here" text="It may have been deleted." actions={[{ label: "My abstracts", href: BACK.href }]} />
          : <Skeleton variant="card" count={2} label="Loading the readings" />}
      </>
    );
  }
  return <Detail s={s} reload={state.reload} />;
}

function Detail({ s, reload }: { s: Submission; reload: () => void }) {
  const router = useRouter();
  const act = useAction();
  const me = useApi(() => coldread.me(), []);
  const [by, setBy] = useState<"reader" | "question">("reader");
  const people = s.readings.filter((r) => !r.ai);
  const aiReaders = s.readings.length - people.length;
  const does = async (fn: () => Promise<unknown>, said?: string) => {
    if (await act.run(async () => { await fn(); return true; })) { if (said) toast(said); reload(); }
  };
  const progress = s.status === "closed" ? "Closed: no more readers are asked."
    : `${people.length} of ${s.readers_wanted} readings are in. ${s.pending_readers > 0 ? `${s.pending_readers === 1 ? "1 reader has" : `${s.pending_readers} readers have`} been asked.` : "We are looking for readers."} Open until ${formatDay(s.open_until)}.`;
  return (
    <>
      <PageHeader title={s.title || "Untitled"} subtitle={progress} topBarTitle="Cold read" showTitleOnPhone showSubtitleOnPhone back={BACK} />
      <div className="stack">
        {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
        <section className="card stack">
          <SectionHeading glyph="discourse">What you wrote</SectionHeading>
          <p className="fd-text">{s.abstract}</p>
          {s.terms_missed_by_all.length > 0 && (
            <div className="stack">
              <p className="small"><strong>No reader mentioned these words of yours:</strong></p>
              <ul className="cr-terms">{s.terms_missed_by_all.map((t) => <li key={t} className="tag tag-accent">{t}</li>)}</ul>
            </div>
          )}
          <p className="small muted">{s.opened_by === 0 ? "Nobody has opened it yet." : s.opened_by === 1 ? "1 person has opened it." : `${s.opened_by} people have opened it.`} Never more than {s.max_opens} can.</p>
          {s.seal_id && <p className="small muted">The exact text and date were sealed when you handed it in, so you can show you had it that day.</p>}
        </section>

        <SectionHeading glyph="multitude" action={s.readings.length > 1 && (
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setBy(by === "reader" ? "question" : "reader")}>{by === "reader" ? "Show by question" : "Show by reader"}</button>
        )}>What readers understood</SectionHeading>
        {s.readings.length === 0 && <EmptyState compact glyph="wait" title="No readings yet" text="We tell you as soon as one arrives. It can take a day or two." />}
        {by === "reader" || s.readings.length < 2
          ? s.readings.map((r) => <ReadingCard key={r.id} r={r} questions={QUESTIONS} onChange={reload} />)
          : QUESTIONS.map(([k, q]) => (
            <section key={k} className="card stack" aria-label={q}>
              <h3>{q}</h3>
              <dl className="kv">{s.readings.map((r) => <div key={r.id}><dt>{r.ai ? "AI reader" : r.label}</dt><dd className="fd-text">{r.understood[k]}</dd></div>)}</dl>
            </section>
          ))}

        {s.readings.length > 0 && (
          <section className="card stack">
            <SectionHeading glyph="middle">In short</SectionHeading>
            {s.comparison && <><p className="fd-text">{s.comparison}</p>
              <p className="small">{s.comparison_by === "llm" ? <><span className="tag tag-ai">AI</span> <span className="muted">Written by AI from the readings. It may be wrong.</span></> : <span className="muted">A simple check of which words came back. No AI was used.</span>}</p></>}
            <div><button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void does(() => coldread.compare(s.id))}>{act.busy ? "Working…" : s.comparison ? "Compare again" : "Compare with my abstract"}</button></div>
          </section>
        )}

        {me.data?.ai_ready && aiReaders < 2 && (
          <section className="card stack">
            <SectionHeading glyph="proxy">An AI reader</SectionHeading>
            {me.data.ai_opted_in ? (
              <>
                <p className="small muted">An AI reads your abstract too and answers the same questions. It is not a person and is always marked as AI. Your text is sent to the AI only if you press the button.</p>
                <div><button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void does(() => coldread.aiReader(s.id))}>{act.busy ? "Reading…" : "Ask an AI reader"}</button></div>
              </>
            ) : <p className="small muted">AI features are off for you. <Link href="/settings/feed">Turn them on in Settings</Link> to add an AI reader.</p>}
          </section>
        )}

        <div className="row">
          {s.status === "open" && <ConfirmButton label="Stop asking" danger={false} question="Ask no more readers? You keep the readings you have." yesLabel="Stop asking" onConfirm={() => does(() => coldread.close(s.id), "No more readers will be asked.")} />}
          <ConfirmButton label="Delete" question="Delete the abstract and all its readings for good?" yesLabel="Delete" onConfirm={async () => {
            if (await act.run(async () => { await coldread.remove(s.id); return true; })) { toast("Deleted."); router.push(BACK.href); }
          }} />
        </div>
      </div>
    </>
  );
}
