"use client";
import { useRef, useState, type FormEvent } from "react";
import { Avatar, BottomSheet } from "@/components/kit";
import { loadDraft, saveDraft } from "@/lib/drafts";

/** What the API allows (requests/router.py), the same as the phone app. */
export const NOTE_MAX = 600;

/** Three things that make a note worth answering: [button, the line it starts in the note]. */
const PROMPTS = [
  ["What caught your eye", "What caught my eye: "],
  ["What you hope for", "What I hope for: "],
  ["Time you have in mind", "Time I have in mind: "],
] as const;

/** `value` of a datetime-local input for `d`, in the member's own time zone. */
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

interface Draft { note: string; when: string }
const draftName = (userId: string) => `connect.${userId}`;
/** The request arrived: the note kept for a retry goes. */
export const forgetNote = (userId: string) => saveDraft(draftName(userId), null);

/** The connect form in a sheet: a short note, what happens after they accept, and the send button.
 * Sending a request is a human-only action on the API (an AI agent cannot send one for you). */
export function ConnectSheet({ open, name, userId, onClose, onSend }: {
  open: boolean; name: string; userId: string; onClose: () => void; onSend: (note: string, proposedTime?: string) => void;
}) {
  // What was typed is kept until the request has arrived (forgetNote): a refused or failed send loses nothing.
  const [{ note, when }, setDraft] = useState<Draft>({ note: "", when: "" });
  const [wasOpen, setWasOpen] = useState(false);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setDraft(loadDraft<Draft>(draftName(userId)) ?? { note: "", when: "" });
  }
  function change(part: Partial<Draft>) {
    const next = { note, when, ...part };
    setDraft(next);
    saveDraft(draftName(userId), next.note || next.when ? next : null);
  }
  const area = useRef<HTMLTextAreaElement>(null);
  const noteId = `note-${userId}`;
  const formId = `connect-${userId}`;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (when) onSend(note, new Date(when).toISOString());
    else onSend(note);
  }
  function start(line: string) {
    change({ note: `${note && !note.endsWith("\n") ? `${note}\n` : note}${line}`.slice(0, NOTE_MAX) });
    area.current?.focus();
  }
  return (
    <BottomSheet open={open} onClose={onClose} title={`Connect with ${name}`} initialFocus={area} width={520}
      footer={(
        <div className="dc-sheet-foot">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="submit" form={formId} className="btn btn-primary">Send request</button>
        </div>
      )}>
      <form id={formId} className="dc-connect" onSubmit={submit}>
        <div className="dc-connect-who">
          <Avatar name={name} userId={userId} size="md" />
          <span>{name}</span>
        </div>
        <div className="field">
          <label htmlFor={noteId}>Short note</label>
          <div className="dc-prompts" role="group" aria-label="Ideas for your note">
            {PROMPTS.map(([label, line]) => (
              <button key={label} type="button" className="btn btn-sm" onClick={() => start(line)}>{label}</button>
            ))}
          </div>
          <textarea id={noteId} ref={area} rows={4} maxLength={NOTE_MAX} value={note} onChange={(e) => change({ note: e.target.value })}
            placeholder="Say why you want to connect" aria-describedby={`${noteId}-n`} />
          <span id={`${noteId}-n`} className="dc-count small muted" aria-live="polite">
            {note.length > NOTE_MAX - 50 ? `${NOTE_MAX - note.length} characters left` : `Up to ${NOTE_MAX} characters, optional`}
          </span>
        </div>
        <div className="field">
          <label htmlFor={`${noteId}-t`}>Suggest a time to talk (optional)</label>
          <input id={`${noteId}-t`} type="datetime-local" min={open ? localInput(new Date()) : undefined} value={when}
            onChange={(e) => change({ when: e.target.value })} />
        </div>
        <p className="dc-connect-info small muted">
          If {name} accepts, a private intro chat opens. AI agents cannot send connect requests for you.
        </p>
      </form>
    </BottomSheet>
  );
}
