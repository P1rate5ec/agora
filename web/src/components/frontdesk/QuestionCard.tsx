"use client";
import { useState } from "react";
import { frontdesk, type Desk, type DeskQuestion } from "@/lib/api/frontdesk";
import { isEnabled } from "@/lib/release";
import { useAction } from "@/lib/useAction";
import { useFeatures } from "@/lib/useFeatures";
import { Glyph } from "@/components/Glyph";
import { ActionItem, ActionList, BottomSheet, IconButton, MoreIcon, toast } from "@/components/kit";
import { ReportReasonForm } from "@/components/ReportReasonForm";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { timeAgo } from "@/components/ui";
import { AnswerForm } from "./AnswerForm";
import { AnswerText } from "./AnswerText";
import { WhoSeesChoice } from "./WhoSees";
import { ON_PAGE_SOON, WAITING_REASONS } from "./words";

const LABELS = { desk: "The AI answered this by itself", approved: "Written by AI, approved by you or a helper", assisted: "Written with AI help, approved by you or a helper", author: "Answered by you or a helper" } as const;

/** One question with everything its author can do about it. */
export function QuestionCard({ desk, q, onChange }: { desk: Desk; q: DeskQuestion; onChange: (q: DeskQuestion) => void }) {
  const act = useAction();
  const features = useFeatures();
  const [form, setForm] = useState<{ text: string; draft?: boolean } | null>(null);
  const [sheet, setSheet] = useState<"menu" | "report" | "note" | null>(null);
  const [quotable, setQuotable] = useState(false);
  const waiting = q.status === "escalated";
  const done = q.status === "resolved" || q.status === "answered";
  // Readers are told whether an AI may see their question; a desk without AI answers has no drafts either.
  const aiHere = desk.ai_ready && Boolean(desk.ai_answers);
  const secret = q.sources.some((s) => !s.quotable);
  const run = async (fn: () => Promise<DeskQuestion>, said?: string) => {
    const r = await act.run(fn);
    if (!r) return;
    onChange(r);
    setSheet(null);
    if (said) toast(said);
  };
  return (
    <article className="card stack" aria-label={q.text}>
      <div className="spread">
        <span className="small muted">{q.asker_is_member ? "A member" : "A visitor"}{q.created_at && <> · {timeAgo(q.created_at)}</>}{q.ask_count > 1 && <> · asked {q.ask_count} times</>}</span>
        {q.status !== "hidden" && <IconButton label="More" icon={MoreIcon} onClick={() => setSheet("menu")} />}
      </div>
      <p className="fd-text"><strong>{q.text}</strong></p>
      {waiting && WAITING_REASONS[q.escalation_reason] && <p className="small muted">{WAITING_REASONS[q.escalation_reason]}</p>}
      {q.status === "dismissed" && <p className="small muted">You set this aside.{q.asker_ignored ? " This reader can no longer ask here." : ""}</p>}
      {q.status === "hidden" && <p className="small muted">Moderators removed this from the page.</p>}
      {waiting && !q.draft_answer && aiHere && !q.ai_ok && <p className="small muted">This reader was told that no AI answers here, so the AI does not see this question.</p>}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}

      {waiting && q.draft_answer && !form && (
        <div className="stack">
          <AnswerText answer={q.draft_answer} by="desk" label="Draft. The reader has not seen it." />
          <Sources q={q} />
          {(secret || q.repeats_private_note) && (
            <p role="status" className="alert alert-warning small">{q.repeats_private_note ? "This draft repeats words from a private note. Read it before you send it." : "This draft is based on a private note. Check that it gives nothing away."}</p>
          )}
        </div>
      )}
      {done && <AnswerText answer={q.answer} by={q.answered_by} label={LABELS[q.answered_by as keyof typeof LABELS] ?? ""} />}
      {done && <p className="small"><span className={`tag${q.published ? " tag-new" : ""}`}>{q.published ? "On the public page" : "Only the reader sees this"}</span></p>}

      {form ? (
        <AnswerForm desk={desk} q={q} initial={form.text} fromDraft={form.draft} onCancel={() => setForm(null)}
          onSent={(r) => { setForm(null); onChange(r); toast([done ? "Corrected. The reader sees the new answer." : "Sent to the reader.", r.published && ON_PAGE_SOON].filter(Boolean).join(" ")); }} />
      ) : (
        <div className="row">
          {waiting && q.draft_answer && (
            <>
              <button type="button" className="btn btn-primary btn-sm" disabled={act.busy} onClick={() => void run(() => frontdesk.approve(desk.id, q.id, false), "Sent to the reader.")}>Send as it is</button>
              <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => setForm({ text: q.draft_answer, draft: true })}>Edit first</button>
              <button type="button" className="btn btn-sm btn-ghost" disabled={act.busy} onClick={() => setForm({ text: "" })}>Write my own</button>
            </>
          )}
          {waiting && !q.draft_answer && <button type="button" className="btn btn-primary btn-sm" onClick={() => setForm({ text: "" })}>Answer</button>}
          {waiting && !q.draft_answer && aiHere && q.ai_ok && (
            <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void run(() => frontdesk.draft(desk.id, q.id))}>{act.busy ? "Writing…" : "Draft with AI"}</button>
          )}
          {q.status === "dismissed" && <button type="button" className="btn btn-sm" onClick={() => setForm({ text: "" })}>Answer after all</button>}
          {done && (
            <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void run(() => frontdesk.publish(desk.id, q.id, !q.published), q.published ? "Taken off. It is gone from the public page within about a minute." : `Done. ${ON_PAGE_SOON}`)}>
              {q.published ? "Take off the page" : "Show on the page"}
            </button>
          )}
          {done && <button type="button" className="btn btn-sm" onClick={() => setForm({ text: q.answer })}>Correct</button>}
        </div>
      )}

      <BottomSheet open={sheet !== null} onClose={() => setSheet(null)} title={sheet === "report" ? "Report this question" : sheet === "note" ? "Keep as a note" : "This question"}>
        {act.error && sheet !== null && <p role="alert" className="alert alert-error small">{act.error}</p>}
        {sheet === "menu" && (
          <ActionList>
            {waiting && <ActionItem glyph="shelf" onClick={() => void run(() => frontdesk.dismiss(desk.id, q.id), "Set aside.")}>Set aside without an answer</ActionItem>}
            {q.status === "resolved" && <ActionItem glyph="write" onClick={() => { setQuotable(false); setSheet("note"); }}>Keep question and answer as a note</ActionItem>}
            {q.asker_is_member && <ActionItem glyph="quiet" onClick={() => void run(() => frontdesk.ignoreAsker(desk.id, q.id, !q.asker_ignored), q.asker_ignored ? "This reader can ask again." : "This reader can no longer ask here.")}>
              {q.asker_ignored ? "Take questions from this reader again" : "Take no more questions from this reader"}</ActionItem>}
            <ActionItem glyph="report" onClick={() => setSheet("report")}>Report to moderators</ActionItem>
          </ActionList>
        )}
        {sheet === "menu" && waiting && isEnabled(features.data, "secondopinion") && <SecondOpinionButton contextKind="front_desk" contextId={q.id} />}
        {sheet === "note" && (
          <div className="stack">
            <WhoSeesChoice quotable={quotable} onChange={setQuotable} ai={Boolean(desk.ai_answers)} />
            <div><button type="button" className="btn btn-primary" disabled={act.busy} onClick={async () => {
              if (await act.run(() => frontdesk.saveNote(desk.id, q.id, quotable))) { setSheet(null); toast("Kept as a note."); }
            }}>Keep as a note</button></div>
          </div>
        )}
        {sheet === "report" && (
          <ReportReasonForm label="Report this question" onSend={(r, d) => frontdesk.reportAsker(desk.id, q.id, r, d)} onCancel={() => setSheet(null)}
            onDone={() => { setSheet(null); toast("Reported. Moderators will look at it."); }} />
        )}
      </BottomSheet>
    </article>
  );
}

/** What a draft was based on; a private note is named as private. */
function Sources({ q }: { q: DeskQuestion }) {
  if (!q.sources.length) return null;
  return (
    <ul className="cr-terms small" aria-label="Based on">
      {q.sources.map((s) => (
        <li key={s.ref} className="tag">{!s.quotable && <Glyph k="private" size="sm" label="Private note" />}[{s.ref}] {s.title}</li>
      ))}
    </ul>
  );
}
