"use client";
import { useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, EmptyState, ErrorState, Skeleton, SwitchRow, toast } from "@/components/kit";
import { ListInput } from "@/components/ListInput";
import { Tags } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { tally, type GroupNote, type GroupSettings, type MyGroup } from "./client";
import { LIST, LoadMore, Problem, errText, usePages } from "./parts";
import { ReportContent } from "@/components/ReportContent";

function NoteForm({ group, note, onSaved, onCancel }: { group: MyGroup; note?: GroupNote; onSaved: (n: GroupNote) => void; onCancel?: () => void }) {
  const id = note ? `hat-note-${note.id}` : "hat-note-new";
  const [text, setText] = useState(note?.text ?? "");
  const [aiOk, setAiOk] = useState(note?.ai_ok ?? group.ai_reads);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) { setErr("Write something first."); return; }
    setBusy(true);
    setErr(null);
    try {
      const saved = note ? await tally.editNote(note.id, text.trim(), aiOk) : await tally.addNote(group.group_id, text.trim(), aiOk);
      if (!note) setText("");
      toast({ message: "Note saved", tone: "success" });
      onSaved(saved);
    } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={note ? "Change note" : "Add a note"} noValidate>
      <div className="field"><label htmlFor={id}>What you tried and what happened</label>
        <textarea id={id} rows={3} maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} required /></div>
      <label className="check"><input type="checkbox" checked={aiOk} onChange={(e) => setAiOk(e.target.checked)} />
        <span>Our group&rsquo;s AI may read this note{!group.ai_reads && " (AI is off in this group now)"}</span></label>
      <Problem text={err} />
      <div className="row"><button className="btn btn-sm btn-primary" disabled={busy}>{busy ? "Saving…" : "Save note"}</button>
        {onCancel && <button type="button" className="btn btn-sm btn-ghost" onClick={onCancel}>Cancel</button>}</div>
    </form>
  );
}

function NoteRow({ group, note, onChange, onGone }: { group: MyGroup; note: GroupNote; onChange: (n: GroupNote) => void; onGone: () => void }) {
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (editing) return <li className="card"><NoteForm group={group} note={note} onSaved={(n) => { setEditing(false); onChange(n); }} onCancel={() => setEditing(false)} /></li>;
  return (
    <li className="card stack" aria-label={`Note by ${note.author_name ?? "a former member"}`}>
      <p style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{note.text}</p>
      <div><ReportContent surface="tally:note" id={note.id} what="this note" mine={note.mine} /></div>
      <p className="small muted" style={{ margin: 0 }}>{note.mine ? "You" : note.author_name ?? "A former member"} · {formatDay(note.created_at)} · {note.ai_ok ? "AI may read it" : "Not for AI"}</p>
      <Problem text={err} />
      {(note.can_edit || note.can_delete) && <div className="row">
        {note.can_edit && <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Change</button>}
        {note.can_delete && <ConfirmButton label="Delete" question="Delete this note for the whole group?" yesLabel="Yes, delete"
          onConfirm={async () => { try { await tally.removeNote(note.id); onGone(); } catch (e) { setErr(errText(e)); } }} />}
      </div>}
    </li>
  );
}

export function GroupNotes({ group }: { group: MyGroup }) {
  const list = usePages<GroupNote>((offset) => tally.notes(group.group_id, offset), group.group_id);
  return (
    <section className="stack" aria-label="Our notes">
      <div className="card stack">
        <CardTitle as="h2">Our notes on what we tried</CardTitle>
        <p className="small muted" style={{ margin: 0 }}>Only members of {group.name} see these notes. They help you, and your group&rsquo;s AI if you allow it, to answer questions.</p>
        <NoteForm key={group.group_id} group={group} onSaved={() => void list.reload()} />
      </div>
      {list.error && !list.items ? <ErrorState message={list.error} onRetry={list.reload} compact />
        : !list.items ? <Skeleton variant="row" count={2} />
        : !list.items.length ? <EmptyState glyph="write" title="No notes yet" text="Failed attempts are worth writing down too." compact />
        : <ul className="stack" style={LIST} aria-label="Notes">{list.items.map((n) => <NoteRow key={n.id} group={group} note={n} onChange={list.replace} onGone={() => list.drop(n.id)} />)}</ul>}
      {list.items && <Problem text={list.error} />}
      <LoadMore show={list.more} busy={list.busy} onClick={list.loadMore} />
    </section>
  );
}

function SettingsForm({ start, onSaved }: { start: GroupSettings; onSaved: () => void }) {
  const [on, setOn] = useState(!start.opted_out);
  const [topics, setTopics] = useState(start.topics);
  const [only, setOnly] = useState(start.topics_only);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await tally.saveSettings(start.group_id, { opted_out: !on, topics, topics_only: only });
      toast({ message: "Settings saved", tone: "success" });
      onSaved();
    } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Group settings">
      <SwitchRow label="Our group gets questions" hint="Turning this off also removes the questions that still wait." checked={on} onChange={(e) => setOn(e.target.checked)} />
      <ListInput id="hat-topics" label="Topics we can answer" value={topics} onChange={setTopics} max={30} />
      <SwitchRow label="Match on these topics only" hint="Off: your group's name and description are used too. Askers never see any of it." checked={only} onChange={(e) => setOnly(e.target.checked)} />
      {on && only && !topics.length && <p className="notice" role="note">Without topics, your group gets no questions.</p>}
      <Problem text={err} />
      <div><button className="btn btn-sm btn-primary" disabled={busy}>{busy ? "Saving…" : "Save settings"}</button></div>
    </form>
  );
}

export function GroupSettingsCard({ group, onSaved }: { group: MyGroup; onSaved: () => void }) {
  const state = useApi(() => tally.settings(group.group_id), [group.group_id]);
  const s = state.data;
  return (
    <section className="card stack" aria-label="Settings">
      <CardTitle as="h2">Questions to {group.name}</CardTitle>
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} compact />
        : !s ? <Skeleton variant="field" count={2} />
        : s.can_edit ? <SettingsForm key={group.group_id} start={s} onSaved={() => { state.reload(); onSaved(); }} />
        : <>
          <p style={{ margin: 0 }}>{s.opted_out ? "Your group gets no questions." : `Your group gets questions close to its ${s.topics_only ? "topics" : "name, description and topics"}.`}</p>
          <Tags items={s.topics} label="Topics we can answer" />
          <p className="small muted" style={{ margin: 0 }}>A group admin can change this.</p>
        </>}
    </section>
  );
}
