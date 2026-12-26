"use client";
import { useState } from "react";
import { paperrooms, type Room } from "@/lib/api/paperrooms";
import { useFeatureOff } from "@/lib/useFeatures";
import { AiLabel } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading } from "@/components/kit";
import { Said } from "./parts";
import { useAct } from "./useAct";

const NO_SUMMARY: Record<Room["summary_state"], string> = {
  ready: "", off: "No AI summary was asked for.",
  no_abstract: "This paper has no public abstract, so there is nothing to summarise.",
  unavailable: "The AI summary is not available right now.",
};

/** The summary block: a member's own words come first, then the labelled AI text, which each reader can hide. */
export function RoomSummary({ room, onChange }: { room: Room; onChange: () => void }) {
  const act = useAct();
  const [writing, setWriting] = useState(false);
  const [showAi, setShowAi] = useState(false);
  const noAi = useFeatureOff("agents");
  const own = room.member_summary;
  const mayWrite = !room.archived && (!own || own.mine || room.is_host);
  const canAsk = !noAi && !room.archived && (room.paper.details !== "member" || room.paper.can_edit) && Boolean(room.paper.abstract);
  const run = (fn: () => Promise<unknown>, done?: string) => act.run(fn, done).then((yes) => { if (yes) onChange(); return yes; });
  const hide = (hidden: boolean) => void run(() => paperrooms.hideSummary(room.id, hidden));
  const ai = room.summary && (
    <div className="pr-ai">
      <p className="row"><AiLabel /> <span className="small muted">Written by AI from the abstract. Check it against the paper.</span></p>
      <p className="pr-text">{room.summary}</p>
    </div>
  );
  return (
    <section className="stack" aria-labelledby="sum-h">
      <SectionHeading id="sum-h" glyph="discourse">Summary</SectionHeading>
      {own && !writing && <div><p className="pr-text">{own.text}</p><p className="small muted">{own.mine ? "Written by you" : `Written by ${own.by}`}</p></div>}
      {!room.summary && !own && <p className="muted">{noAi ? "Nobody has written a summary yet." : NO_SUMMARY[room.summary_state]}</p>}
      {room.summary && (own ? (
        <><button type="button" className="btn btn-sm btn-ghost pr-flush" aria-expanded={showAi} onClick={() => setShowAi(!showAi)}>{showAi ? "Hide the AI summary" : "Show the AI summary"}</button>{showAi && ai}</>
      ) : room.summary_hidden ? <p className="muted">You hid the AI summary. <button type="button" className="btn btn-sm btn-ghost" onClick={() => hide(false)}>Show it</button></p> : ai)}
      {writing && (
        <form className="stack" aria-label="Write a summary" onSubmit={(e) => {
          e.preventDefault();
          const text = String(new FormData(e.currentTarget).get("text") ?? "").trim();
          void run(() => paperrooms.writeSummary(room.id, text), "Saved. Everyone in the room sees it.").then((yes) => { if (yes) setWriting(false); });
        }}>
          <div className="field"><label htmlFor="sum-text">Your summary</label><textarea id="sum-text" name="text" rows={5} required maxLength={3000} defaultValue={own?.text} aria-describedby="sum-hint" />
            <span id="sum-hint" className="hint">Shown to everyone in the room, with your name, in place of the AI text.</span></div>
          <div className="row"><button className="btn btn-primary btn-sm" disabled={act.busy}>{act.busy ? "Saving…" : "Save"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setWriting(false)}>Cancel</button></div>
        </form>
      )}
      {!writing && (
        <div className="row">
          {mayWrite && <button type="button" className="btn btn-sm" onClick={() => setWriting(true)}>{own ? "Edit" : "Write a summary"}</button>}
          {own && mayWrite && <ConfirmButton label="Remove" question="Remove this summary for everyone?" yesLabel="Remove" onConfirm={() => run(() => paperrooms.writeSummary(room.id, "")).then(() => undefined)} />}
          {canAsk && <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void run(() => paperrooms.regenerate(room.id))}>{act.busy ? "Working…" : room.summary ? "New AI summary" : "Ask AI for a summary"}</button>}
          {room.summary && !own && !room.summary_hidden && <button type="button" className="btn btn-sm btn-ghost" onClick={() => hide(true)}>Hide for me</button>}
        </div>
      )}
      <Said err={act.err} ok={act.ok} />
      {room.questions.length > 0 && (
        <div>
          <h3 className="pr-sub">Questions to start with {room.questions_are_ai && <AiLabel />}</h3>
          <ul className="pr-bullets">{room.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </div>
      )}
    </section>
  );
}
