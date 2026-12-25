"use client";
import { useState, type FormEvent } from "react";
import { publishing, type Review } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, Select } from "@/components/kit";
import type { PanelProps } from "./Workspace";
import { PeopleSearch, Problem, ReviewCard, useAct } from "./parts";

const DUE = [{ value: "14", label: "2 weeks" }, { value: "21", label: "3 weeks" }, { value: "42", label: "6 weeks" }, { value: "84", label: "12 weeks" }];

function Reply({ review, onDone }: { review: Review; onDone: () => void }) {
  const { busy, error, run } = useAct();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const who = review.signed ? review.reviewer_name : review.reviewer_alias;
  if (!open) return <div><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Answer<span className="sr-only"> {who}</span></button></div>;
  const send = (e: FormEvent) => { e.preventDefault(); void run(async () => { await publishing.reply(review.id, text.trim()); setOpen(false); setText(""); onDone(); }, "Answer sent"); };
  return (
    <form className="stack" onSubmit={send} aria-label={`Answer ${who}`}>
      <div className="field"><label htmlFor={`reply-${review.id}`}>Your answer</label>
        <textarea id={`reply-${review.id}`} rows={5} value={text} maxLength={10000} autoFocus required onChange={(e) => setText(e.target.value)} />
        <p className="hint">It appears under the review with your name, and it becomes public with the review.</p></div>
      <Problem text={error} />
      <div className="row"><button className="btn btn-primary btn-sm" disabled={busy || !text.trim()}>Send the answer</button><button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
}

function Invite({ m, onChange, asked, reload }: PanelProps & { asked: string[]; reload: () => void }) {
  const { busy, error, run } = useAct();
  const ideas = useApi(() => publishing.suggest(m.id), [m.id, asked.length]);
  const [due, setDue] = useState("21");
  const [why, setWhy] = useState("");
  const invite = (id: string, name: string) => run(async () => { await publishing.invite(m.id, id, Number(due), why.trim()); reload(); onChange(); }, `${name} was invited`);
  const button = (id: string, name: string) => <button type="button" className="btn btn-sm" disabled={busy} onClick={() => invite(id, name)}>Invite<span className="sr-only"> {name}</span></button>;
  const authors = m.authors.map((a) => a.user_id);
  return (
    <section className="card stack" aria-label="Invite reviewers">
      <SectionHeading glyph="outside">Invite reviewers</SectionHeading>
      <p className="muted">Ask people who know the field and are not close to the authors. They may say no without a reason.</p>
      <div className="field"><label htmlFor="pub-due">Time to review</label><Select id="pub-due" value={due} onChange={setDue} options={DUE} /></div>
      <div className="field"><label htmlFor="pub-why">Why them? (optional, sent with the invitation)</label><input id="pub-why" value={why} maxLength={500} onChange={(e) => setWhy(e.target.value)} /></div>
      <Problem text={error} />
      <h3 className="pub-h">Suggested by their work</h3>
      <Async state={ideas} skeleton="row">
        {(s) => (
          <>
            {s.candidates.length ? (
              <ul className="pub-rows" aria-label="Suggested reviewers">
                {s.candidates.map((c) => <li key={c.user_id}><div className="pub-row-main"><strong>{c.display_name}</strong>{c.why && <p className="small">{c.why}</p>}{c.other_field && <p className="small muted">From another field</p>}</div>{button(c.user_id, c.display_name)}</li>)}
              </ul>
            ) : <p className="muted">No suggestions right now. Search by name below.</p>}
            {s.excluded_count > 0 && <p className="small muted">{s.excluded_count} more {s.excluded_count === 1 ? "person was" : "people were"} left out because they cannot review this paper.</p>}
          </>
        )}
      </Async>
      <PeopleSearch label="Someone else" exclude={[...authors, ...asked]} busy={busy} choose={(x) => button(x.id, x.name)} />
    </section>
  );
}

/** The open review round for the group: reviews, answers, who was asked, and inviting more people. */
export function ReviewsPanel(p: PanelProps) {
  const { m } = p;
  const { error, run } = useAct();
  const posted = !["draft", "ready"].includes(m.status);
  const reviews = useApi(() => (posted ? publishing.reviews(m.id) : Promise.resolve([])), [m.id, posted, m.round]);
  const round = useApi(() => (posted && m.me.member ? publishing.round(m.id) : Promise.resolve(null)), [m.id, posted, m.round, m.me.member]);
  if (!posted) return <EmptyState k="diagnose" title="Reviews start once the paper is public" text="Post it first. Then your group can invite people to review it in the open." />;
  const r = round.data;
  const mine = r?.invited_by_me ?? [];
  return (
    <div className="stack">
      <section className="stack" aria-label="Reviews">
        <SectionHeading glyph="diagnose">Reviews</SectionHeading>
        {r && m.status === "under_review" && <p role="status">Round {r.round}: {r.reviews_in} of {r.invited} {r.invited === 1 ? "review is" : "reviews are"} in.{r.waiting ? " Somebody may still answer or write." : " No more reviews are on their way."}</p>}
        <Async state={reviews} empty={(d) => !d.length} emptyState={<p className="muted">No review yet.</p>}>
          {(rows) => <div className="stack">{[...rows].reverse().map((x) => <ReviewCard key={x.id} review={x}>{m.me.author && <Reply review={x} onDone={reviews.reload} />}</ReviewCard>)}</div>}
        </Async>
        {m.status === "under_review" && <p className="small muted">Reviews and answers become public when the round is closed.</p>}
      </section>
      {mine.length > 0 && (
        <section className="card stack" aria-label="People you invited">
          <SectionHeading>People you invited</SectionHeading>
          <p className="small muted">Only you see this list. It does not say who answered, so that a reviewer who wants to stay anonymous can. With few reviewers you may still be able to guess; please don&rsquo;t try to find out.</p>
          <ul className="pub-rows">
            {mine.map((i) => <li key={i.user_id}><span className="pub-row-main">{i.display_name}</span>
              {i.withdrawn ? <span className="tag">Taken back</span> : m.status === "under_review" && <ConfirmButton label="Take back" danger={false} question={`Take back the invitation to ${i.display_name}? It only has an effect if they have not answered yet.`} yesLabel="Take back"
                onConfirm={async () => { await run(async () => { await publishing.uninvite(m.id, i.user_id); round.reload(); }, "Taken back, if it was still open"); }} />}</li>)}
          </ul>
          <Problem text={error} />
        </section>
      )}
      {round.error && <Problem text={round.error} />}
      {m.can.includes("invite") && r && <Invite {...p} asked={mine.filter((i) => !i.withdrawn).map((i) => i.user_id)} reload={round.reload} />}
    </div>
  );
}
