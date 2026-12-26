"use client";
import { useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, ErrorState, SectionHeading, Select, Skeleton, StateTag, toast } from "@/components/kit";
import { useFeatureOff } from "@/lib/useFeatures";
import { AiLabel, Tags } from "@/components/ui";
import { AnswerForm } from "./AnswerForm";
import { tally, type InboxItem, type MyGroup } from "./client";
import { LIST, LoadMore, Problem, day, gone, usePages } from "./parts";

const DECIDED = { answered: "Your group answered", counted: "Your group was counted", silent: "Your group stays silent", pending: "Not answered" };
const REASONS = [{ value: "harassment", label: "Aimed at a person or a lab" }, { value: "spam", label: "Spam" }, { value: "hate", label: "Hate" },
  { value: "sexual", label: "Sexual content" }, { value: "scam", label: "Scam" }, { value: "violence", label: "Violence or danger" }, { value: "other", label: "Something else" }];

function ReportForm({ item, onDone }: { item: InboxItem; onDone: () => void }) {
  const [reason, setReason] = useState("harassment");
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await tally.report(item.id, reason, details.trim());
      toast("Sent to the moderators");
      onDone();
    } catch (x) { setErr(gone(x)); } finally { setBusy(false); }
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Report this question">
      <p className="small muted" style={{ margin: 0 }}>Agora&rsquo;s moderators see the question and who asked it. They do not see your name or your group.</p>
      <div className="field"><label htmlFor={`${item.id}-reason`}>What is wrong?</label>
        <Select id={`${item.id}-reason`} value={reason} onChange={setReason} options={REASONS} /></div>
      <div className="field"><label htmlFor={`${item.id}-details`}>Details (optional)</label>
        <textarea id={`${item.id}-details`} rows={2} maxLength={500} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
      <Problem text={err} />
      <div className="row"><button className="btn btn-sm btn-danger" disabled={busy}>{busy ? "Sending…" : "Send report"}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onDone}>Cancel</button></div>
    </form>
  );
}

function Draft({ item, aiReads, onChange }: { item: InboxItem; aiReads: boolean; onChange: (i: InboxItem) => void }) {
  const [busy, setBusy] = useState(false);
  const [say, setSay] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const noAi = useFeatureOff("agents");
  if (noAi && !item.ai_draft) return null;
  if (!aiReads && !item.ai_draft) return <p className="small muted" style={{ margin: 0 }}>No AI help here: your group&rsquo;s AI setting does not let AI read its content.</p>;
  async function ask() {
    setBusy(true);
    setErr(null);
    setSay(null);
    try {
      const out = await tally.draft(item.id);
      if (out.draft_state !== "ready") setSay(out.draft_message);
      onChange(out);
    } catch (e) { setErr(gone(e)); } finally { setBusy(false); }
  }
  return (
    <div className="stack">
      {item.ai_draft && (
        <section className="notice stack" aria-label="AI draft">
          <div className="row"><AiLabel /><strong>Draft from your group&rsquo;s notes</strong></div>
          <p style={{ margin: 0, whiteSpace: "pre-wrap", color: "var(--text)", overflowWrap: "anywhere" }}>{item.ai_draft}</p>
          <p className="small" style={{ margin: 0 }}>Only your group sees this. It may be wrong, and nothing is sent until one of you answers.</p>
        </section>
      )}
      <div><button type="button" className="btn btn-sm" disabled={busy} onClick={ask}>{busy ? "Reading your notes…" : item.ai_draft ? "Draft again with AI" : "Look in our notes with AI"}</button></div>
      <p role="status" className="small" style={{ margin: 0 }}>{say}</p>
      <Problem text={err} />
    </div>
  );
}

function Item({ item, aiReads, onChange }: { item: InboxItem; aiReads: boolean; onChange: (i: InboxItem) => void }) {
  const [mode, setMode] = useState<"" | "answer" | "report">("");
  const [err, setErr] = useState<string | null>(null);
  const decide = async (choice: "count" | "silent") => {
    setErr(null);
    try {
      onChange(await tally.respond(item.id, { choice }));
      toast(choice === "count" ? "Your group is counted" : "Your group stays silent");
    } catch (e) { setErr(gone(e)); }
  };
  return (
    <li className="card stack" aria-label={item.question}>
      <div className="row">
        <StateTag tone={item.status === "pending" && item.open ? "turn" : "quiet"}>{item.status === "pending" && item.open ? "Waiting for your group" : DECIDED[item.status]}</StateTag>
        <span className="small muted">Arrived {day(item.received_on)}{item.ends_on && ` · ${item.open ? "ends" : "ended"} ${day(item.ends_on)}`}</span>
      </div>
      <p style={{ margin: 0, overflowWrap: "anywhere" }}>{item.question}</p>
      <Tags items={item.tags} label="Topics" />
      {item.can_decide && item.status === "pending" && <Draft item={item} aiReads={aiReads} onChange={onChange} />}
      <Problem text={err} />
      {mode === "answer" ? <AnswerForm item={item} onDone={(i) => { setMode(""); onChange(i); }} onCancel={() => setMode("")} />
        : mode === "report" ? <ReportForm item={item} onDone={() => setMode("")} />
        : (
          <div className="row">
            {item.can_decide && <>
              <button type="button" className={`btn btn-sm${item.status === "pending" ? " btn-primary" : ""}`} onClick={() => setMode("answer")}>{item.status === "silent" ? "Answer after all" : "Answer"}</button>
              <ConfirmButton label="Just count us" danger={false} yesLabel="Yes, count us" question="Add your group to the count without details? This cannot be taken back." onConfirm={() => decide("count")} />
              {item.status === "pending" && <button type="button" className="btn btn-sm" onClick={() => decide("silent")}>Stay silent</button>}
            </>}
            {item.open && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setMode("report")}>Report</button>}
          </div>
        )}
      {item.can_decide && <p className="small muted" style={{ margin: 0 }}>The asker sees totals only, and only after at least {item.k} groups answered.{item.status === "silent" && " You can still answer while the question is open."}</p>}
    </li>
  );
}

export function GroupInbox({ group, onDecided }: { group: MyGroup; onDecided: () => void }) {
  const list = usePages<InboxItem>((offset) => tally.inbox(group.group_id, offset), group.group_id);
  if (list.error && !list.items) return <ErrorState message={list.error} onRetry={list.reload} compact />;
  if (!list.items) return <Skeleton variant="card" count={2} />;
  const change = (i: InboxItem) => {
    const before = list.items?.find((x) => x.id === i.id)?.status;
    list.replace(i);
    if (before !== i.status) onDecided();
  };
  const waiting = list.items.filter((i) => i.status === "pending" && i.open);
  const rest = list.items.filter((i) => !waiting.includes(i));
  const show = (items: InboxItem[], label: string) => (
    <ul className="stack" style={LIST} aria-label={label}>{items.map((i) => <Item key={i.id} item={i} aiReads={group.ai_reads} onChange={change} />)}</ul>
  );
  return (
    <div className="stack">
      {waiting.length ? <>
        <p className="notice" role="note">Any member can decide for the group, once per question. The asker is not told that you were asked, and you are not told who asks. Your
          group gets questions close to its name, description or topics. Answers are left out of the tally if the asker belongs to the group that answers, and each person counts once.</p>
        {show(waiting, "Waiting for your group")}
      </> : group.opted_out ? <EmptyState glyph="inquire" title="Your group gets no questions" text="A group admin turned them off. They can be turned on again under Our group." compact />
        : <EmptyState glyph="inquire" title="Nothing is waiting" text="Questions close to your group's work appear here." compact />}
      {!!rest.length && <><SectionHeading>Decided</SectionHeading>{show(rest, "Decided")}</>}
      <Problem text={list.error} />
      <LoadMore show={list.more} busy={list.busy} onClick={list.loadMore} />
    </div>
  );
}
