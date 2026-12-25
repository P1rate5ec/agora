"use client";
import { useState, type FormEvent } from "react";
import { frontdesk, type Desk, type Note, type NoteInput, type NoteKind } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, CardTitle, SectionHeading, Select, toast } from "@/components/kit";
import { Async, EmptyState } from "@/components/ui";
import { KIND_LABELS } from "./words";
import { WhoSees, WhoSeesChoice } from "./WhoSees";
import "@/styles/desks.css";

const EMPTY: NoteInput = { title: "", body: "", kind: "other", quotable: false };

/** What the paper left out. Two groups that cannot be mixed up: notes readers may see, and private ones. */
export function Notes({ desk }: { desk: Desk }) {
  const state = useApi(() => frontdesk.notes(desk.id), [desk.id]);
  const [open, setOpen] = useState<Note | "new" | null>(null);
  const act = useAction();
  const saved = (n: Note) => {
    state.setData((c) => [n, ...(c ?? []).filter((x) => x.id !== n.id)]);
    setOpen(null);
    toast(n.quotable ? "Saved. Readers may see this note." : "Saved as a private note.");
  };
  async function remove(n: Note) {
    if (await act.run(async () => { await frontdesk.deleteNote(desk.id, n.id); return true; })) state.setData((c) => (c ?? []).filter((x) => x.id !== n.id));
  }
  return (
    <div className="stack">
      <div className="spread">
        <p className="small muted">Settings, doses, dead ends: what you would tell a colleague.</p>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen("new")}>Write a note</button>
      </div>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <Async state={state} empty={(n) => n.length === 0}
        emptyState={<EmptyState k="write" title="No notes yet" text="New notes are private until you say otherwise." />}>
        {(notes) => (
          <div className="stack">
            {[true, false].map((quotable) => {
              const group = notes.filter((n) => n.quotable === quotable);
              return group.length > 0 && (
                <section key={String(quotable)} className="stack">
                  <SectionHeading glyph={quotable ? "view" : "private"}>{quotable ? "Readers may see" : "Private"} ({group.length})</SectionHeading>
                  {group.map((n) => (
                    <article key={n.id} className={`card stack fd-note${quotable ? " is-quotable" : ""}`} aria-label={n.title}>
                      <div>
                        <CardTitle>{n.title}</CardTitle>
                        <WhoSees quotable={quotable} />
                      </div>
                      <p className="fd-text">{n.body}</p>
                      <div className="spread">
                        <span className="tag">{KIND_LABELS[n.kind] ?? "Other"}</span>
                        <span className="row">
                          <button type="button" className="btn btn-sm" onClick={() => setOpen(n)}>Edit</button>
                          <ConfirmButton label="Delete" question="Delete this note?" yesLabel="Delete" onConfirm={() => remove(n)} />
                        </span>
                      </div>
                    </article>
                  ))}
                </section>
              );
            })}
          </div>
        )}
      </Async>
      <BottomSheet open={open !== null} onClose={() => setOpen(null)} title={open === "new" ? "Write a note" : "Edit note"}>
        {open !== null && <NoteForm desk={desk} note={open === "new" ? null : open} onSaved={saved} />}
      </BottomSheet>
    </div>
  );
}

function NoteForm({ desk, note, onSaved }: { desk: Desk; note: Note | null; onSaved: (n: Note) => void }) {
  const [v, setV] = useState<NoteInput>(note ? { title: note.title, body: note.body, kind: note.kind, quotable: note.quotable } : EMPTY);
  const act = useAction();
  const opening = note !== null && !note.quotable && v.quotable;
  async function submit(e: FormEvent) {
    e.preventDefault();
    const n = await act.run(() => (note ? frontdesk.editNote(desk.id, note.id, v) : frontdesk.addNote(desk.id, v)));
    if (n) onSaved(n);
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={note ? "Edit note" : "New note"}>
      <div className="field">
        <label htmlFor="fd-n-title">Title</label>
        <input id="fd-n-title" value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} required maxLength={200} />
      </div>
      <div className="field">
        <label htmlFor="fd-n-body">Note</label>
        <textarea id="fd-n-body" rows={6} value={v.body} onChange={(e) => setV({ ...v, body: e.target.value })} required maxLength={8000} />
      </div>
      <div className="field">
        <label htmlFor="fd-n-kind">Kind</label>
        <Select id="fd-n-kind" value={v.kind} onChange={(k) => setV({ ...v, kind: k as NoteKind })} options={Object.entries(KIND_LABELS).map(([value, label]) => ({ value, label }))} />
      </div>
      <WhoSeesChoice quotable={v.quotable} onChange={(quotable) => setV({ ...v, quotable })} ai={Boolean(desk.ai_answers)} />
      {opening && <p role="status" className="alert alert-warning small">This note was private. After you save, readers may see its words.</p>}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : v.quotable ? "Save: readers may see it" : "Save as private"}</button></div>
    </form>
  );
}
