"use client";
import { useState, type FormEvent } from "react";
import { BottomSheet, EmptyState, SectionHeading, Select, SwitchRow, toast } from "@/components/kit";
import { ReportContent } from "@/components/ReportContent";
import { NowBox, StateTag } from "@/components/kit/Now";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Person, useAction } from "@/components/deals/parts";
import { PeoplePicker, type Person as Picked } from "@/components/evidence/PeoplePicker";
import { governance, type GovDispute } from "@/lib/api/governance";
import type { GroupMember } from "@/lib/api/groups";
import { getSession } from "@/lib/auth/session";
import { When } from "@/lib/format/When";
import { useApi } from "@/lib/useApi";
import { disputeKind, disputeNow, DISPUTE_KINDS } from "./words";

/** Disputes this member is part of or mediates, in every group; opening one is for the chosen group. */
export function Disputes({ groupId, members }: { groupId: string; members: GroupMember[] }) {
  const state = useApi(() => governance.disputes(), []);
  const [opening, setOpening] = useState(false);
  if (!groupId && !state.data?.length) return null;
  return (
    <div className="stack">
      {groupId ? <div><button type="button" className="btn" onClick={() => setOpening(true)}>Open a dispute</button></div> : <SectionHeading glyph="middle">Your disputes</SectionHeading>}
      <Async state={state} empty={(l) => !l.length}
        emptyState={<EmptyState glyph="middle" title="No disputes" text="If something cannot be settled by talking, the group votes first. If that does not help, a volunteer from outside steps in." />}>
        {(list) => <ul className="gov-list" aria-label="Your disputes">{list.map((d) => <Dispute key={d.id} d={d} onChange={state.reload} />)}</ul>}
      </Async>
      <Volunteer />
      {groupId && <OpenDispute groupId={groupId} members={members} open={opening} onClose={() => setOpening(false)} onDone={() => { setOpening(false); state.reload(); }} />}
    </div>
  );
}

function Dispute({ d, onChange }: { d: GovDispute; onChange: () => void }) {
  const me = getSession()?.userId;
  const now = disputeNow(d, me);
  const a = useAction();
  const answer = (accept: boolean) => a.run(() => governance.respond(d.id, accept)).then((ok) => { if (ok) onChange(); });
  const mine = !!me && d.parties.includes(me) && d.status === "mediation" && !!d.resolution && !d.responses[me];
  return (
    <li className="card stack">
      <div className="gov-head"><h2>{disputeKind(d.subject_kind)}: {d.subject_id}</h2>
        {(now.yours || d.you_mediate) && <StateTag tone={now.yours ? "turn" : "quiet"}>{now.yours ? "Your turn" : "You mediate"}</StateTag>}</div>
      <p className="gov-text">{d.statement}</p>
      <div className="row" aria-label="People involved">{d.parties.map((p) => <Person key={p} id={p} />)}</div>
      {d.resolution && <div><p className="small muted">The mediator suggests</p><p className="gov-text">{d.resolution}</p></div>}
      <NowBox title={now.title} tone={now.yours ? "turn" : d.status === "resolved" ? "good" : "wait"} as="h3">
        <p>{now.text}</p>
        {mine && (
          <div className="row">
            <button type="button" className="btn btn-primary" disabled={a.busy} onClick={() => void answer(true)}>Accept</button>
            <ConfirmButton label="Refuse" className="" question="Refuse it? The mediation then ends without an answer." yesLabel="Refuse" onConfirm={async () => { await answer(false); }} />
          </div>
        )}
        {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
      </NowBox>
      {d.you_mediate && d.status === "mediation" && <Mediate d={d} onChange={onChange} />}
      <div><ReportContent surface="governance:dispute" id={d.id} what="this dispute" /></div>
    </li>
  );
}

function Mediate({ d, onChange }: { d: GovDispute; onChange: () => void }) {
  const notes = useApi(() => governance.notes(d.id), [d.id]);
  const [note, setNote] = useState("");
  const [text, setText] = useState("");
  const a = useAction();
  const saveNote = (e: FormEvent) => { e.preventDefault(); void a.run(() => governance.addNote(d.id, note.trim())).then((ok) => { if (ok) { setNote(""); notes.reload(); } }); };
  const send = (e: FormEvent) => { e.preventDefault(); void a.run(() => governance.proposeResolution(d.id, text.trim())).then((ok) => { if (ok) { setText(""); onChange(); } }); };
  return (
    <>
      <form className="stack" aria-label="Suggest a way out" onSubmit={send}>
        <div className="field"><label htmlFor={`gov-res-${d.id}`}>{d.resolution ? "Replace your proposal" : "Your proposal"}</label>
          <textarea id={`gov-res-${d.id}`} rows={4} maxLength={5000} required value={text} onChange={(e) => setText(e.target.value)} />
          <span className="hint">Everyone involved reads this. {d.resolution ? "Their answers so far are cleared." : "It settles the dispute if all of them accept it."}</span></div>
        <div><button type="submit" className="btn btn-primary" disabled={a.busy || !text.trim()}>Send the proposal</button></div>
      </form>
      <details className="fy-why">
        <summary><span>Your private notes{notes.data?.length ? ` (${notes.data.length})` : ""}</span></summary>
        <form className="stack fy-why-body" aria-label="Private note" onSubmit={saveNote}>
          {(notes.data ?? []).map((n) => <p key={n.id} className="gov-text small">{n.note} <span className="muted"><When at={n.created_at} /></span></p>)}
          <div className="field"><label htmlFor={`gov-note-${d.id}`}>Add a note</label>
            <textarea id={`gov-note-${d.id}`} rows={2} maxLength={5000} value={note} onChange={(e) => setNote(e.target.value)} />
            <span className="hint">Only you can read these.</span></div>
          <div><button type="submit" className="btn btn-sm" disabled={a.busy || !note.trim()}>Save note</button></div>
        </form>
      </details>
      {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
    </>
  );
}

/** The server has no route to read whether somebody volunteers, so this offers both and says what happened. */
function Volunteer() {
  const [on, setOn] = useState<boolean | null>(null);
  const a = useAction();
  const set = (active: boolean) => void a.run(() => governance.volunteer(active)).then((ok) => {
    if (ok) { setOn(active); toast(active ? "Thank you. We will ask you when a group needs someone neutral." : "We will not ask you any more."); }
  });
  return (
    <details className="fy-why">
      <summary><span>Help other groups as a mediator</span></summary>
      <div className="fy-why-body stack">
        <p className="small">A mediator listens to both sides and suggests a way out. You are only asked about people you have no ties to. It is unpaid, and it is not legal advice.</p>
        {on !== null && <SwitchRow label="Ask me to mediate" checked={on} onChange={(e) => set(e.target.checked)} />}
        {on === null && <div className="row"><button type="button" className="btn btn-sm" disabled={a.busy} onClick={() => set(true)}>Ask me to mediate</button>
          <button type="button" className="btn btn-sm btn-ghost" disabled={a.busy} onClick={() => set(false)}>Stop asking me</button></div>}
        {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
      </div>
    </details>
  );
}

function OpenDispute({ groupId, members, open, onClose, onDone }: { groupId: string; members: GroupMember[]; open: boolean; onClose: () => void; onDone: () => void }) {
  const me = getSession()?.userId ?? "";
  const [kind, setKind] = useState<string>("contribution");
  const [about, setAbout] = useState("");
  const [people, setPeople] = useState<Picked[]>([]);
  const [text, setText] = useState("");
  const a = useAction();
  // Only people in the group can be named: the group's vote is the first step.
  const outside = (id: string) => !members.some((m) => m.user_id === id && !m.is_agent);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await a.run(() => governance.openDispute({ subject_kind: kind, subject_id: about.trim(), parties: people.map((p) => p.user_id), statement: text.trim(), group_id: groupId }))) {
      setAbout(""); setPeople([]); setText("");
      onDone();
    }
  }
  return (
    <BottomSheet open={open} onClose={onClose} title="Open a dispute">
      <form className="stack" aria-label="Open a dispute" onSubmit={(e) => void submit(e)}>
        <p className="small muted">The whole group sees this and votes on it. Is there still a way to talk it over first?</p>
        <div className="field"><label htmlFor="gov-d-kind">What kind of dispute?</label><Select id="gov-d-kind" value={kind} onChange={setKind} options={DISPUTE_KINDS} /></div>
        <div className="field"><label htmlFor="gov-d-about">What is it about?</label>
          <input id="gov-d-about" value={about} onChange={(e) => setAbout(e.target.value)} required maxLength={120} placeholder="The author order of the soil paper" /></div>
        <PeoplePicker label="Who else is involved?" hint="Members of this group." groupId={groupId} value={people} onChange={setPeople}
          only={(id) => !outside(id)} exclude={[me]} />
        <div className="field"><label htmlFor="gov-d-text">What happened, and what you think is fair</label>
          <textarea id="gov-d-text" rows={5} required maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} />
          <span className="hint">The vote asks: do you agree with this?</span></div>
        {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
        <div><button type="submit" className="btn btn-primary" disabled={a.busy || !people.length || !about.trim() || !text.trim()}>{a.busy ? "Sending…" : "Send it to the group"}</button></div>
      </form>
    </BottomSheet>
  );
}
